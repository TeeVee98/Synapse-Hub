# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
# -*- coding: utf-8 -*-
"""Output Offloader Engine (tools/context/output_offloader.py).

Inspired by AgentScope 2.0's offload protocol:
Automatically offloads large tool outputs, verbose test traces, and console
logs to local disk storage when size exceeds threshold, returning a structured
reference pointer and bounded head/tail excerpts to preserve LLM context budget.

Author: Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
License: MIT
"""

from __future__ import annotations

import hashlib
import logging
import os
import sys
import uuid
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any, Dict, Optional, Tuple

if TYPE_CHECKING:
    from tools.context.content_store import ContentStore
    from tools.context.token_telemetry import TokenTelemetryStore

_logger = logging.getLogger(__name__)

# Enforce UTF-8 stdout/stderr encoding
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, OSError) as exc:
        _logger.debug("stdio utf-8 reconfigure skipped: %s", exc)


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
    ) -> None:
        self.storage_dir = os.path.abspath(storage_dir or self.DEFAULT_STORAGE_DIR)
        self.threshold_bytes = max(128, threshold_bytes)
        self.content_store = content_store
        self.telemetry_store = telemetry_store
        self.session_id = session_id or "default"
        self.worktree = worktree or self.storage_dir
        self.digest_budget_bytes = max(64, int(digest_budget_bytes))
        os.makedirs(self.storage_dir, exist_ok=True)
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
        """Processes raw tool output.

        If size exceeds threshold, atomically saves to storage_dir, optionally indexes
        into ContentStore with ShapeDigest preview, records telemetry, and returns:
            (was_offloaded=True, context_summary, OffloadedArtifactRef)
        Otherwise returns:
            (was_offloaded=False, raw_output, None)
        """
        if not raw_output:
            return False, "", None

        raw_bytes = raw_output.encode("utf-8", errors="replace")
        if len(raw_bytes) <= self.threshold_bytes:
            return False, raw_output, None

        content_hash = hashlib.sha256(raw_bytes).hexdigest()[:12]
        unique_token = uuid.uuid4().hex[:6]
        safe_prefix = "".join(c if c.isalnum() or c in "-_" else "_" for c in source_command[:16]).strip("_")
        safe_prefix = safe_prefix or "cmd"

        artifact_id = f"offload_{safe_prefix}_{content_hash}_{unique_token}"
        file_name = f"{artifact_id}.log"
        target_path = os.path.join(self.storage_dir, file_name)
        temp_path = f"{target_path}.tmp.{uuid.uuid4().hex}"

        with open(temp_path, "w", encoding="utf-8", errors="replace") as f:
            f.write(raw_output)
        os.replace(temp_path, target_path)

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
