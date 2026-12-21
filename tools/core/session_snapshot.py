#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/core/session_snapshot.py — Fail-Open <=1.5KB SessionStart Workspace Snapshot & 24KB Rule-Cap Sentinel.

Clean-room Python 3.10+ stdlib implementation inspired by agy-fast:
  - Runs in <50ms with a 250ms scan circuit-breaker and fail-open behavior.
  - Uses hardened read-only git flags (--no-optional-locks, core.fsmonitor=false, diff.external=, gpg.program=false).
  - Skips depth-2 scans and OS/user folders when workspace is $HOME or filesystem root.
  - Pure-stat (<1ms) check flagging workspace rule files exceeding Antigravity's 24,000 B silent truncation cap.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import logging
import os
import subprocess
import io
import sys
import time
from typing import Dict, List, Optional, Sequence, Tuple

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.context.output_budget import truncate_utf8_bytes

_logger = logging.getLogger(__name__)

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        sys.stderr.write("")
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        sys.stderr.write("")

ANTIGRAVITY_RULE_FILE_MAX_BYTES: int = 24_000
MAX_SNAPSHOT_BYTES: int = 1_500
DEFAULT_SCAN_TIMEOUT_MS: int = 250
DEFAULT_GIT_TIMEOUT_MS: int = 800

_WORKSPACE_RULE_FILES: Tuple[str, ...] = ("AGENTS.md", "GEMINI.md", "CLAUDE.md")
_WORKSPACE_RULE_DIRS: Tuple[str, ...] = (".agent/rules", ".agents/rules", ".gemini/rules")

_HARDENED_GIT_BASE_ARGS: Tuple[str, ...] = (
    "--no-optional-locks",
    "-c",
    "core.fsmonitor=false",
    "-c",
    "core.quotePath=false",
    "-c",
    "diff.external=",
    "-c",
    "gpg.program=false",
    "-c",
    "gpg.openpgp.program=false",
    "-c",
    "gpg.ssh.program=false",
    "-c",
    "gpg.x509.program=false",
    "--no-pager",
)

_DEFAULT_IGNORE_DIRS = frozenset(
    {
        "node_modules",
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "dist",
        "build",
        "target",
        ".next",
        ".nuxt",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "coverage",
        "playwright-report",
        "test-results",
    }
)

_ALWAYS_SKIP_DIRS = frozenset(
    {
        "appdata",
        "application data",
        "application support",
        "program files",
        "program files (x86)",
        "programdata",
        "$recycle.bin",
        "onedrive",
        "icloud drive",
        "system32",
        "winsxs",
    }
)

_HOME_ROOT_SKIP_DIRS = frozenset(
    {
        "desktop",
        "documents",
        "downloads",
        "pictures",
        "photos",
        "movies",
        "videos",
        "music",
        "library",
        "applications",
        "public",
        "favorites",
        "contacts",
        "links",
        "saved games",
        "dropbox",
        "google drive",
        "trash",
        "proc",
        "sys",
        "dev",
        "mnt",
        "media",
        "run",
        "volumes",
        "private",
        "system",
        "windows",
        "users",
    }
)

_SKIP_FILES = frozenset({".ds_store", "thumbs.db", "desktop.ini", "ntuser.dat", "ntuser.ini"})


@dataclass(frozen=True)
class OversizedRuleFileDTO:
    """Descriptor for a workspace rule file exceeding Antigravity's silent byte truncation cap."""

    rel_path: str
    size_bytes: int
    truncated_bytes: int

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class WorkspaceSnapshotDTO:
    """Compact SessionStart workspace snapshot bounded to <= 1,500 UTF-8 bytes."""

    workspace_dir: str
    snapshot_text: str
    byte_length: int
    elapsed_ms: float
    oversized_rules: Tuple[OversizedRuleFileDTO, ...] = ()
    timed_out: bool = False

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def _normalize_path_key(path_str: str) -> str:
    resolved = os.path.abspath(path_str)
    trimmed = resolved.rstrip(os.sep) or resolved
    if os.name == "nt" or sys.platform == "darwin":
        return trimmed.lower()
    return trimmed


def is_home_or_system_root(workspace_dir: str) -> bool:
    """Returns True when workspace_dir is filesystem root, /Users|/home, or current user's $HOME."""
    resolved = os.path.abspath(workspace_dir)
    if os.path.dirname(resolved) == resolved:
        return True
    lower_posix = resolved.replace("\\", "/").rstrip("/").lower()
    if lower_posix in ("/users", "/home"):
        return True

    ws_keys = {_normalize_path_key(resolved)}
    try:
        real_ws = os.path.realpath(resolved)
        ws_keys.add(_normalize_path_key(real_ws))
        if os.path.dirname(real_ws) == real_ws:
            return True
    except OSError:
        real_ws = resolved

    candidates: List[str] = []
    for env_key in ("HOME", "USERPROFILE"):
        val = os.environ.get(env_key, "").strip()
        if val and os.path.isabs(val):
            candidates.append(val)
    if not candidates:
        home_fallback = os.path.expanduser("~")
        if home_fallback and os.path.isabs(home_fallback):
            candidates.append(home_fallback)

    for cand in candidates:
        if _normalize_path_key(cand) in ws_keys:
            return True
        try:
            if _normalize_path_key(os.path.realpath(cand)) in ws_keys:
                return True
        except OSError:
            continue
    return False


def detect_oversized_rule_files(
    workspace_dir: str,
    limit_bytes: int = ANTIGRAVITY_RULE_FILE_MAX_BYTES,
) -> List[OversizedRuleFileDTO]:
    """Pure-stat (<1ms) detector flagging workspace rule files exceeding limit_bytes."""
    if not workspace_dir or not os.path.isdir(workspace_dir):
        return []
    if is_home_or_system_root(workspace_dir):
        return []
    cap = max(1, int(limit_bytes))
    candidates: List[str] = list(_WORKSPACE_RULE_FILES)

    for rel_dir in _WORKSPACE_RULE_DIRS:
        abs_dir = os.path.join(workspace_dir, rel_dir)
        if not os.path.isdir(abs_dir):
            continue
        try:
            names = sorted(n for n in os.listdir(abs_dir) if n.lower().endswith(".md"))[:16]
        except OSError:
            continue
        for name in names:
            candidates.append(f"{rel_dir}/{name}")

    oversized: List[OversizedRuleFileDTO] = []
    for rel_path in candidates:
        full_path = os.path.join(workspace_dir, rel_path)
        try:
            st = os.stat(full_path)
        except OSError:
            continue
        if not os.path.isfile(full_path):
            continue
        if st.st_size > cap:
            oversized.append(
                OversizedRuleFileDTO(
                    rel_path=rel_path,
                    size_bytes=st.st_size,
                    truncated_bytes=st.st_size - cap,
                )
            )

    oversized.sort(key=lambda item: (-item.size_bytes, item.rel_path))
    return oversized


def format_rule_limit_notice(
    oversized: Sequence[OversizedRuleFileDTO],
    limit_bytes: int = ANTIGRAVITY_RULE_FILE_MAX_BYTES,
) -> Optional[str]:
    """Formats a single-line warning when workspace rule files exceed Antigravity's 24,000 B cap."""
    if not oversized:
        return None
    top = oversized[0]
    size_kb = top.size_bytes / 1024.0
    trunc_kb = top.truncated_bytes / 1024.0
    extra = f" (+{len(oversized) - 1} more)" if len(oversized) > 1 else ""
    return (
        f"[synapse rule-limit] {top.rel_path} is {size_kb:.1f}KB "
        f"(>{limit_bytes}B cap; tail ~{trunc_kb:.1f}KB silently truncated{extra} — split rule file)."
    )


def _find_git_entry(workspace_dir: str) -> Optional[str]:
    cur = os.path.abspath(workspace_dir)
    while True:
        candidate = os.path.join(cur, ".git")
        if os.path.lexists(candidate):
            return candidate
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _run_hardened_git(workspace_dir: str, extra_args: Sequence[str], timeout_ms: int) -> Optional[str]:
    timeout_s = max(0.05, float(timeout_ms) / 1000.0)
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        proc = subprocess.run(
            ["git", *_HARDENED_GIT_BASE_ARGS, *extra_args],
            cwd=workspace_dir,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def _build_git_summary(workspace_dir: str, git_timeout_ms: int) -> Optional[str]:
    if not _find_git_entry(workspace_dir):
        return None
    status_out = _run_hardened_git(workspace_dir, ("status", "--porcelain=v1", "--branch"), git_timeout_ms)
    log_out = _run_hardened_git(workspace_dir, ("log", "-n", "3", "--format=%h %s"), git_timeout_ms)
    if status_out is None and log_out is None:
        return None

    branch = "HEAD"
    dirty_items: List[str] = []
    if status_out is not None:
        lines = [ln for ln in status_out.splitlines() if ln.strip()]
        for ln in lines:
            if ln.startswith("## "):
                body = ln[3:].strip()
                if body.startswith("No commits yet on "):
                    branch = body[len("No commits yet on ") :].split("...")[0].strip() or "HEAD"
                else:
                    branch = body.split("...")[0].strip() or "HEAD"
            else:
                dirty_items.append(ln.strip())

    parts = [f"Git: branch `{branch}`"]
    if status_out is None:
        parts.append("Working tree: unknown")
    elif not dirty_items:
        parts.append("Working tree: clean")
    else:
        shown = [item[:80] for item in dirty_items[:6]]
        more = f" (+{len(dirty_items) - len(shown)} more)" if len(dirty_items) > len(shown) else ""
        parts.append(f"Modified ({len(dirty_items)}): {', '.join(shown)}{more}")

    if log_out:
        commits = [ln.strip()[:72] for ln in log_out.splitlines() if ln.strip()][:3]
        if commits:
            parts.append("Recent commits:\n" + "\n".join(f"  - {c}" for c in commits))
    return "\n".join(parts)


def _should_skip_entry(name: str, is_dir: bool, is_home_root: bool) -> bool:
    lower = name.lower()
    if lower in _SKIP_FILES or lower.startswith("ntuser.dat"):
        return True
    if is_dir:
        if name.startswith(".") or lower in _DEFAULT_IGNORE_DIRS or lower in _ALWAYS_SKIP_DIRS:
            return True
        if is_home_root and lower in _HOME_ROOT_SKIP_DIRS:
            return True
    return False


def _build_layout_summary(
    workspace_dir: str,
    is_home_root: bool,
    deadline_monotonic: float,
) -> Tuple[Optional[str], bool]:
    timed_out = False
    if time.monotonic() >= deadline_monotonic:
        # Keep timeout metadata without injecting a placeholder into an empty session.
        return None, True

    try:
        entries = list(os.scandir(workspace_dir))
    except OSError:
        return None, False

    filtered = [
        e for e in entries if not _should_skip_entry(e.name, e.is_dir(follow_symlinks=False), is_home_root)
    ]
    if not filtered:
        return None, False

    filtered.sort(key=lambda e: (0 if e.is_dir(follow_symlinks=False) else 1, e.name.lower()))
    shown = filtered[:16]
    lines: List[str] = []

    if is_home_root:
        for entry in shown:
            suffix = "/" if entry.is_dir(follow_symlinks=False) else ""
            lines.append(f"  {entry.name[:32]}{suffix}")
        if len(filtered) > len(shown):
            lines.append(f"  ... (+{len(filtered) - len(shown)} more)")
        return "Layout (1 level):\n" + "\n".join(lines), False

    for entry in shown:
        if time.monotonic() >= deadline_monotonic:
            timed_out = True
            lines.append("  ... (scan timed out)")
            break
        if not entry.is_dir(follow_symlinks=False):
            lines.append(f"  {entry.name[:32]}")
            continue
        sub_names: List[str] = []
        try:
            children = sorted(
                (
                    c
                    for c in os.scandir(entry.path)
                    if not _should_skip_entry(c.name, c.is_dir(follow_symlinks=False), False)
                ),
                key=lambda c: (0 if c.is_dir(follow_symlinks=False) else 1, c.name.lower()),
            )
            for child in children[:6]:
                sub_names.append(child.name + ("/" if child.is_dir(follow_symlinks=False) else ""))
            if len(children) > 6:
                sub_names.append(f"+{len(children) - 6}")
        except OSError:
            sub_names = []
        sub_str = f" [{', '.join(sub_names)}]" if sub_names else ""
        lines.append(f"  {entry.name}/{sub_str}")

    if len(filtered) > len(shown) and not timed_out:
        lines.append(f"  ... (+{len(filtered) - len(shown)} more)")
    return "Layout (2 levels):\n" + "\n".join(lines), timed_out


def _detect_project_scripts(workspace_dir: str) -> Optional[str]:
    scripts: List[str] = []
    pkg_json = os.path.join(workspace_dir, "package.json")
    if os.path.isfile(pkg_json):
        try:
            with open(pkg_json, "r", encoding="utf-8", errors="replace") as fh:
                data = json.load(fh)
            raw_scripts = data.get("scripts") if isinstance(data, dict) else None
            if isinstance(raw_scripts, dict):
                for key in list(raw_scripts.keys())[:8]:
                    scripts.append(str(key))
        except (OSError, json.JSONDecodeError) as exc:
            _logger.debug("Skipped package.json script parse in %s: %s", workspace_dir, exc)

    if os.path.isfile(os.path.join(workspace_dir, "pyproject.toml")) and "pytest" not in scripts:
        scripts.append("pytest")
    if not scripts:
        return None
    return "Scripts: " + ", ".join(scripts[:8])


def build_workspace_snapshot(
    workspace_dir: str,
    max_bytes: int = MAX_SNAPSHOT_BYTES,
    scan_timeout_ms: int = DEFAULT_SCAN_TIMEOUT_MS,
    git_timeout_ms: int = DEFAULT_GIT_TIMEOUT_MS,
) -> Optional[WorkspaceSnapshotDTO]:
    """Builds a fail-open <= max_bytes workspace snapshot with hardened git, layout, scripts, and rule-cap check."""
    if not workspace_dir or not os.path.isdir(workspace_dir):
        return None

    start = time.monotonic()
    deadline = start + max(0.0, float(scan_timeout_ms) / 1000.0)
    home_root = is_home_or_system_root(workspace_dir)
    oversized = tuple(detect_oversized_rule_files(workspace_dir))

    sections: List[str] = []
    if not home_root:
        git_block = _build_git_summary(workspace_dir, git_timeout_ms)
        if git_block:
            sections.append(git_block)

    layout_block, timed_out = _build_layout_summary(workspace_dir, home_root, deadline)
    if layout_block:
        sections.append(layout_block)

    if not home_root:
        scripts_block = _detect_project_scripts(workspace_dir)
        if scripts_block:
            sections.append(scripts_block)

    rule_notice = format_rule_limit_notice(oversized)
    if rule_notice:
        sections.append(rule_notice)

    if not sections:
        elapsed = round((time.monotonic() - start) * 1000.0, 2)
        return WorkspaceSnapshotDTO(
            workspace_dir=os.path.abspath(workspace_dir),
            snapshot_text="",
            byte_length=0,
            elapsed_ms=elapsed,
            oversized_rules=oversized,
            timed_out=timed_out,
        )

    header = f"[Synapse Workspace Snapshot: {os.path.basename(os.path.abspath(workspace_dir))}]"
    raw_text = "\n".join([header, *sections])
    capped_text = truncate_utf8_bytes(raw_text, max(64, int(max_bytes)))
    if rule_notice and rule_notice not in capped_text:
        notice_b = len(rule_notice.encode("utf-8")) + 1
        head_budget = max(64, int(max_bytes) - notice_b)
        body_without_notice = "\n".join([header, *[s for s in sections if s != rule_notice]])
        capped_text = f"{truncate_utf8_bytes(body_without_notice, head_budget)}\n{rule_notice}"
        if len(capped_text.encode("utf-8")) > int(max_bytes):
            capped_text = truncate_utf8_bytes(capped_text, int(max_bytes))

    elapsed = round((time.monotonic() - start) * 1000.0, 2)
    return WorkspaceSnapshotDTO(
        workspace_dir=os.path.abspath(workspace_dir),
        snapshot_text=capped_text,
        byte_length=len(capped_text.encode("utf-8")),
        elapsed_ms=elapsed,
        oversized_rules=oversized,
        timed_out=timed_out,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Fail-Open SessionStart Workspace Snapshot & Rule-Cap Sentinel")
    parser.add_argument("--cwd", default=os.getcwd(), help="Target workspace directory")
    parser.add_argument("--max-bytes", type=int, default=MAX_SNAPSHOT_BYTES, help="Max UTF-8 snapshot bytes")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    snap = build_workspace_snapshot(args.cwd, max_bytes=args.max_bytes)
    if snap is None:
        if args.json:
            print(json.dumps({"snapshot_text": "", "byte_length": 0}))
        return 0
    if args.json:
        print(json.dumps(snap.to_dict(), ensure_ascii=False))
    else:
        print(snap.snapshot_text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
