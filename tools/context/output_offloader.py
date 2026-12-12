# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
# -*- coding: utf-8 -*-
"""Output Offloader Engine (tools/context/output_offloader.py).

Inspired by AgentScope 2.0's offload protocol and agy-fast's hardened spill engine:
Automatically offloads large tool outputs, verbose test traces, and console
logs to local disk storage when size exceeds threshold, returning a structured
reference pointer and bounded head/tail excerpts to preserve LLM context budget.

Hardened Spill Guarantees:
  - Private 0o700 directory and exclusive O_CREAT|O_EXCL 0o600 spill files on POSIX.
  - Non-symlink + owner-UID + realpath TOCTOU containment before writing.
  - Hard 2 MiB per-file payload cap and 20-file FIFO + 24h TTL rotation.
  - Two-phase reserve_secure_spill() honoring SYNAPSE_SPILL=0 kill switch.

Author: Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
License: MIT
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import stat
import io
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.context.output_budget import DEFAULT_INLINE_MAX_BYTES, _slice_utf8_head

if TYPE_CHECKING:
    from tools.context.content_store import ContentStore
    from tools.context.token_telemetry import TokenTelemetryStore

_logger = logging.getLogger(__name__)

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError) as exc:
        _logger.debug("stdio utf-8 reconfigure skipped: %s", exc)
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, OSError) as exc:
        _logger.debug("stdio utf-8 reconfigure skipped: %s", exc)

SPILL_MAX_FILE_BYTES: int = 2 * 1024 * 1024
SPILL_MAX_FILES: int = 20
SPILL_TTL_SECONDS: float = 24.0 * 60.0 * 60.0
SPILL_MIN_BODY_BYTES: int = 400
SPILL_MAX_FOOTER_SHARE: float = 0.35
_SPILL_FILENAME_RE = re.compile(r"^spill-\d+-[a-z0-9_-]+-[0-9a-f]+\.txt$")
_OFFLOAD_FILENAME_RE = re.compile(r"^offload_[A-Za-z0-9_-]+\.log$")
_DISABLED_VALUES = frozenset({"0", "off", "false", "no"})


def _is_spill_enabled() -> bool:
    raw = os.environ.get("SYNAPSE_SPILL", "").strip().lower()
    if not raw:
        return True
    return raw not in _DISABLED_VALUES


def _has_control_chars(path_str: str) -> bool:
    return any(ch in path_str for ch in ("\n", "\r", "\x00"))


def _format_byte_size(num_bytes: int) -> str:
    safe = max(0, int(num_bytes))
    if safe < 1024:
        return f"{safe} B"
    if safe < 1024 * 1024:
        return f"{safe / 1024.0:.1f} KB"
    return f"{safe / (1024.0 * 1024.0):.2f} MB"


def _format_spill_footer(file_path: str, byte_length: int) -> str:
    return (
        f"\n... [Full output saved: {file_path} ({_format_byte_size(byte_length)}); "
        "inspect with read_file(StartLine, EndLine) or context_search]"
    )


def _cap_spill_payload(raw_content: str, max_bytes: int = SPILL_MAX_FILE_BYTES) -> Tuple[str, int, bool]:
    limit = max(1, int(max_bytes))
    raw_bytes = len(raw_content.encode("utf-8", errors="replace"))
    if raw_bytes <= limit:
        return raw_content, raw_bytes, False
    cap_note = f"\n... [spill capped at 2 MiB; original {raw_bytes} bytes]\n"
    note_bytes = len(cap_note.encode("utf-8"))
    if limit <= note_bytes:
        sliced = _slice_utf8_head(raw_content, limit)
        return sliced, len(sliced.encode("utf-8")), True
    sliced = _slice_utf8_head(raw_content, limit - note_bytes)
    payload = f"{sliced}{cap_note}"
    return payload, len(payload.encode("utf-8")), True


def _is_owned_by_current_user(st: os.stat_result) -> bool:
    if os.name == "nt" or not hasattr(os, "getuid"):
        return True
    return st.st_uid == os.getuid()


def _verify_real_owned_dir(dir_path: str) -> bool:
    try:
        st = os.lstat(dir_path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        return False
    return _is_owned_by_current_user(st)


def _ensure_safe_spill_dir(target_dir: str) -> Optional[str]:
    if not target_dir or _has_control_chars(target_dir):
        return None
    abs_dir = os.path.abspath(target_dir)
    parent = os.path.dirname(abs_dir)

    # Reject immediately if target already exists as a symlink, non-dir, or wrong UID.
    try:
        st = os.lstat(abs_dir)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            return None
        if not _is_owned_by_current_user(st):
            return None
    except FileNotFoundError:
        try:
            os.makedirs(parent, exist_ok=True)
            os.mkdir(abs_dir, 0o700)
        except FileExistsError:
            if not _verify_real_owned_dir(abs_dir):
                return None
        except OSError:
            return None
    except OSError:
        return None

    if not _verify_real_owned_dir(abs_dir):
        return None
    if os.name != "nt":
        try:
            os.chmod(abs_dir, 0o700)
        except OSError:
            return None

    try:
        real_dir = os.path.realpath(abs_dir)
        real_parent = os.path.realpath(parent)
    except OSError:
        return None
    if os.path.dirname(real_dir) != real_parent or os.path.basename(real_dir) != os.path.basename(abs_dir):
        return None
    if not _verify_real_owned_dir(real_dir):
        return None
    return real_dir


def rotate_spill_files(
    spill_dir: str,
    keep_file_name: str,
    now_s: Optional[float] = None,
    max_files: int = SPILL_MAX_FILES,
    ttl_seconds: float = SPILL_TTL_SECONDS,
    pattern: re.Pattern[str] = _SPILL_FILENAME_RE,
) -> None:
    """Rotates spill files by TTL eviction and newest-first FIFO cap without touching unrelated files."""
    try:
        entries = os.listdir(spill_dir)
    except OSError:
        return

    current_ts = time.time() if now_s is None else float(now_s)
    cutoff = current_ts - max(1.0, float(ttl_seconds))
    survivors: List[Tuple[float, str, str]] = []

    for name in entries:
        if not pattern.match(name):
            continue
        full_path = os.path.join(spill_dir, name)
        try:
            st = os.lstat(full_path)
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            continue
        if name != keep_file_name and st.st_mtime < cutoff:
            try:
                os.unlink(full_path)
            except OSError:
                _logger.debug("Skipped unlink of expired spill file %s", full_path)
            continue
        survivors.append((st.st_mtime, name, full_path))

    limit = max(1, int(max_files))
    if len(survivors) <= limit:
        return

    survivors.sort(
        key=lambda item: (
            0 if item[1] == keep_file_name else 1,
            -item[0],
            item[1],
        )
    )
    for _mtime, name, full_path in survivors[limit:]:
        if name == keep_file_name:
            continue
        try:
            os.unlink(full_path)
        except OSError:
            _logger.debug("Skipped unlink of rotated spill file %s", full_path)


def _write_exclusive_spill_file(real_spill_dir: str, file_name: str, payload: str) -> Optional[str]:
    target = os.path.join(real_spill_dir, file_name)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd: Optional[int] = None
    try:
        fd = os.open(target, flags, 0o600)
        encoded = payload.encode("utf-8", errors="replace")
        os.write(fd, encoded)
        if os.name != "nt" and hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        os.close(fd)
        fd = None
        return target
    except OSError:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                _logger.debug("Failed closing spill fd for %s", target)
            try:
                os.unlink(target)
            except OSError:
                _logger.debug("Failed removing partial spill file %s", target)
        return None


@dataclass(frozen=True)
class SpillReservationDTO:
    """Two-phase spill reservation holding budget geometry and single-use commit closure."""

    spill_dir: str
    candidate_path: str
    footer_text: str
    footer_bytes: int
    payload_bytes: int
    capped: bool
    _tool_name: str = field(default="tool", repr=False, compare=False)
    _file_name: str = field(default="", repr=False, compare=False)
    _payload: str = field(default="", repr=False, compare=False)
    _committed: List[bool] = field(default_factory=lambda: [False], repr=False, compare=False)

    def commit(self) -> Optional[str]:
        """Atomically writes the spill file once, enforces 0o700/0o600 + rotation, and returns footer."""
        if self._committed[0]:
            return None
        self._committed[0] = True
        real_dir = _ensure_safe_spill_dir(self.spill_dir)
        if real_dir is None:
            return None
        written = _write_exclusive_spill_file(real_dir, self._file_name, self._payload)
        if written is None:
            return None
        rotate_spill_files(real_dir, self._file_name)
        return _format_spill_footer(self.candidate_path, self.payload_bytes)


def _resolve_default_spill_dir() -> Optional[str]:
    custom = os.environ.get("SYNAPSE_CACHE_DIR", "").strip()
    if custom:
        if _has_control_chars(custom):
            return None
        return os.path.join(os.path.abspath(custom), "spills")
    home = os.path.expanduser("~")
    if not home or _has_control_chars(home):
        return None
    return os.path.join(os.path.abspath(home), ".synapse", "cache", "spills")


def reserve_secure_spill(
    tool_name: str,
    raw_content: str,
    available_body_bytes: int,
    total_max_bytes: int = DEFAULT_INLINE_MAX_BYTES,
    spill_dir: Optional[str] = None,
) -> Optional[SpillReservationDTO]:
    """Phase 1 spill reservation: validates kill switch, caps payload <= 2 MiB, checks footer share."""
    if not _is_spill_enabled():
        return None
    target_dir = spill_dir if spill_dir is not None else _resolve_default_spill_dir()
    if not target_dir or _has_control_chars(target_dir):
        return None

    safe_tool = re.sub(r"[^a-z0-9_-]", "_", (tool_name or "tool").lower()).strip("_") or "tool"
    payload, payload_bytes, capped = _cap_spill_payload(raw_content, SPILL_MAX_FILE_BYTES)
    ts_ms = int(time.time() * 1000)
    rand_hex = secrets.token_hex(6)
    file_name = f"spill-{ts_ms}-{safe_tool}-{rand_hex}.txt"
    abs_dir = os.path.abspath(target_dir)
    candidate_path = os.path.join(abs_dir, file_name)
    footer_text = _format_spill_footer(candidate_path, payload_bytes)
    footer_bytes = len(footer_text.encode("utf-8"))

    if (
        available_body_bytes - footer_bytes < SPILL_MIN_BODY_BYTES
        or footer_bytes > int(total_max_bytes * SPILL_MAX_FOOTER_SHARE)
    ):
        return None

    return SpillReservationDTO(
        spill_dir=abs_dir,
        candidate_path=candidate_path,
        footer_text=footer_text,
        footer_bytes=footer_bytes,
        payload_bytes=payload_bytes,
        capped=capped,
        _tool_name=safe_tool,
        _file_name=file_name,
        _payload=payload,
    )


@dataclass(frozen=True)
class OffloadedArtifactRef:
    """Immutable metadata descriptor pointing to an offloaded artifact on disk."""

    artifact_id: str
    file_path: str
    total_bytes: int
    total_lines: int
    head_excerpt: str
    tail_excerpt: str
    source_handle: Optional[str] = None
    digest_preview: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_context_summary(self) -> str:
        """Renders a compact, LLM-friendly context reference string."""
        lines = [
            f"[OFFLOADED_OUTPUT artifact_id='{self.artifact_id}']",
            f"Note: Output exceeded threshold ({self.total_bytes:,} bytes, {self.total_lines:,} lines).",
            f"Saved to: {self.file_path}",
        ]
        if self.source_handle:
            lines.append(f"Indexed Handle: {self.source_handle}")
        if self.digest_preview:
            lines.extend(["[SHAPE_DIGEST]", self.digest_preview])
        else:
            lines.extend(["--- Head Excerpt (First 5 lines) ---", self.head_excerpt])
            if self.tail_excerpt:
                lines.extend(["--- Tail Excerpt (Last 5 lines) ---", self.tail_excerpt])
        if self.source_handle:
            lines.append(
                f"--- Use context_search(source='{self.source_handle}') or context_slicer/read_file on file_path ---"
            )
        else:
            lines.append("--- Use context_slicer or read_file on file_path to inspect full details ---")
        return "\n".join(lines)


class OutputOffloader:
    """Manages threshold detection and safe atomic offloading of tool outputs."""

    DEFAULT_THRESHOLD_BYTES: int = 2048  # 2 KB
    DEFAULT_STORAGE_DIR: str = "scratch/offload"

    def __init__(
        self,
        storage_dir: Optional[str] = None,
        threshold_bytes: int = DEFAULT_THRESHOLD_BYTES,
        content_store: Optional["ContentStore"] = None,
        telemetry_store: Optional["TokenTelemetryStore"] = None,
        session_id: str = "default",
        worktree: str = "",
        digest_budget_bytes: int = 384,
        auto_store: bool = False,
        max_files: int = SPILL_MAX_FILES,
        ttl_seconds: float = SPILL_TTL_SECONDS,
    ) -> None:
        self.storage_dir = os.path.abspath(storage_dir or self.DEFAULT_STORAGE_DIR)
        self.threshold_bytes = max(128, threshold_bytes)
        self.content_store = content_store
        self.telemetry_store = telemetry_store
        self.session_id = session_id or "default"
        self.worktree = worktree or self.storage_dir
        self.digest_budget_bytes = max(64, int(digest_budget_bytes))
        self.max_files = max(1, int(max_files))
        self.ttl_seconds = max(1.0, float(ttl_seconds))
        os.makedirs(self.storage_dir, exist_ok=True)
        if os.name != "nt":
            try:
                os.chmod(self.storage_dir, 0o700)
            except OSError as exc:
                _logger.debug("chmod skipped on offload dir %s: %s", self.storage_dir, exc)
        if auto_store:
            self._attach_default_stores()

    def _attach_default_stores(self) -> None:
        if self.content_store is None:
            try:
                from tools.context.content_store import ContentStore

                self.content_store = ContentStore(db_path=os.path.join(self.worktree, ".synapse", "context_store.db"))
            except Exception as exc:
                _logger.debug("Default ContentStore attachment skipped: %s", exc)
        if self.telemetry_store is None:
            try:
                from tools.context.token_telemetry import TokenTelemetryStore

                self.telemetry_store = TokenTelemetryStore(db_path=os.path.join(self.worktree, ".synapse", "telemetry.db"))
            except Exception as exc:
                _logger.debug("Default TokenTelemetryStore attachment skipped: %s", exc)

    def should_offload(self, content: str) -> bool:
        """Determines whether content exceeds the threshold for inline inclusion."""
        return len(content.encode("utf-8", errors="replace")) > self.threshold_bytes

    def process_output(
        self,
        raw_output: str,
        source_command: str = "tool_execution",
        query: str = "",
    ) -> Tuple[bool, str, Optional[OffloadedArtifactRef]]:
        """Processes raw tool output with atomic private write, rotation, ContentStore indexing, and telemetry."""
        if not raw_output:
            return False, "", None

        raw_bytes = raw_output.encode("utf-8", errors="replace")
        if len(raw_bytes) <= self.threshold_bytes:
            return False, raw_output, None

        capped_text, _capped_bytes, _was_capped = _cap_spill_payload(raw_output, SPILL_MAX_FILE_BYTES)
        content_hash = hashlib.sha256(raw_bytes).hexdigest()[:12]
        unique_token = uuid.uuid4().hex[:6]
        safe_prefix = "".join(c if c.isalnum() or c in "-_" else "_" for c in source_command[:16]).strip("_")
        safe_prefix = safe_prefix or "cmd"

        artifact_id = f"offload_{safe_prefix}_{content_hash}_{unique_token}"
        file_name = f"{artifact_id}.log"
        target_path = os.path.join(self.storage_dir, file_name)
        temp_path = f"{target_path}.tmp.{uuid.uuid4().hex}"

        with open(temp_path, "w", encoding="utf-8", errors="replace", newline="\n") as f:
            f.write(capped_text)
        if os.name != "nt":
            try:
                os.chmod(temp_path, 0o600)
            except OSError as exc:
                _logger.debug("chmod skipped on offload file %s: %s", temp_path, exc)
        os.replace(temp_path, target_path)
        rotate_spill_files(
            self.storage_dir,
            keep_file_name=file_name,
            max_files=self.max_files,
            ttl_seconds=self.ttl_seconds,
            pattern=_OFFLOAD_FILENAME_RE,
        )

        source_handle: Optional[str] = None
        if self.content_store is not None:
            try:
                receipt = self.content_store.index_text(
                    session_id=self.session_id,
                    worktree=self.worktree,
                    label=f"{source_command}:{artifact_id}",
                    content=raw_output,
                    kind="content",
                    content_type="text",
                )
                source_handle = receipt.source_handle
            except Exception as exc:
                _logger.debug("ContentStore indexing skipped during offload: %s", exc)

        digest_preview = ""
        try:
            from tools.context.shape_digest import ShapeDigestEngine

            digest = ShapeDigestEngine().compute_digest(
                raw_output,
                query=query or source_command,
                budget_bytes=self.digest_budget_bytes,
            )
            if digest is not None:
                digest_preview = digest.digest_text
        except Exception as exc:
            _logger.debug("ShapeDigest preview skipped during offload: %s", exc)

        lines = raw_output.splitlines()
        total_lines = len(lines)
        head_lines = [ln[:160] + ("..." if len(ln) > 160 else "") for ln in lines[:5]]
        tail_lines = (
            [ln[:160] + ("..." if len(ln) > 160 else "") for ln in lines[-5:]]
            if total_lines > 5
            else []
        )

        ref = OffloadedArtifactRef(
            artifact_id=artifact_id,
            file_path=target_path,
            total_bytes=len(raw_bytes),
            total_lines=total_lines,
            head_excerpt="\n".join(head_lines),
            tail_excerpt="\n".join(tail_lines),
            source_handle=source_handle,
            digest_preview=digest_preview,
        )
        summary = ref.to_context_summary()

        if self.telemetry_store is not None:
            try:
                self.telemetry_store.record_context_saving(
                    session_id=self.session_id,
                    tool_name=source_command,
                    raw_bytes=len(raw_bytes),
                    returned_bytes=len(summary.encode("utf-8", errors="replace")),
                )
            except Exception as exc:
                _logger.debug("TokenTelemetry context saving record skipped: %s", exc)

        return True, summary, ref
