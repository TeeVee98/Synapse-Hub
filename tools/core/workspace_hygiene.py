#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/core/workspace_hygiene.py — Allowlisted Workspace Hygiene Cleaner & Runtime Path Resolver.

Provides:
  1. `resolve_runtime_artifact_path`: canonical `.synapse/runtime/<artifact>` resolver with
     strict traversal validation and optional read-only fallback to legacy root paths.
  2. `prune_workspace_clutter`: allowlisted, git-tracked-safe cleaner for untracked build,
     report, and runtime lock artifacts (dry-run by default).
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import io
import json
import os
from pathlib import Path
import shutil
import subprocess  # Safe fixed-argv git ls-files query (owner:@TeeVee98 review:2027-06-30)  # nosec B404
import sys
from typing import List, Optional, Set, Tuple

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except OSError:  # synapse-ignore: SWALLOWED_EXCEPTION
        sys.stdout.flush()
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except OSError:  # synapse-ignore: SWALLOWED_EXCEPTION
        sys.stderr.flush()

RUNTIME_SUBDIR = Path(".synapse") / "runtime"

_DIST_GLOBS: Tuple[str, ...] = (
    "dist",
    "build",
    "synapse_hub.egg-info",
    "agent_qa.egg-info",
    "synapse_hub-*",
    "synapse-hub-*",
)

_REPORT_PATHS: Tuple[str, ...] = (
    "reports/mutation",
    "reports/seven-workflow-closure",
    "reports/solo_swarm_event_stream.jsonl",
    "reports/agent_runs",
    "reports/perf",
    "reports/sanity",
    "jmeter.log",
)

_RUNTIME_LOCK_GLOBS: Tuple[str, ...] = (
    "repo_map.json",
    "repo_map.txt",
    "decisions.tsv",
    "PROJECT_STATE.md",
    "decisions.tsv.lock",
    "project_state.json.lock",
    "PROJECT_STATE.md.lock",
    "repo_map.json.lock",
    "repo_map.txt.lock",
    "tools/repo_map.json",
    "tools/repo_map.txt",
    "tools/memory_cache.db",
    "tools/test_cache_tmp.*.json",
    ".agent/workflows/*.bak",
    ".agents/workflows/*.bak",
    ".synapse/pilot-*",
    ".synapse/readme-evidence",
    ".sandbox_snapshots",
    ".agent_memory",
)


@dataclass(frozen=True)
class HygienePruneRequestDTO:
    repo_root: str
    prune_dist: bool = True
    prune_reports: bool = True
    prune_runtime_locks: bool = True
    dry_run: bool = True


@dataclass(frozen=True)
class HygienePruneResultDTO:
    success: bool
    dry_run: bool
    reclaimed_bytes: int
    removed_paths: Tuple[str, ...]
    skipped_tracked_paths: Tuple[str, ...]
    error_code: Optional[str] = None


def _ensure_within_base(base: Path, candidate: Path, label: str) -> Path:
    resolved_base = base.resolve()
    resolved_candidate = candidate.resolve()
    try:
        resolved_candidate.relative_to(resolved_base)
    except ValueError as exc:
        raise ValueError(f"Path traversal rejected for {label}: {candidate}") from exc
    return resolved_candidate


def resolve_runtime_artifact_path(
    repo_root: str,
    artifact_name: str,
    legacy_relpath: Optional[str] = None,
    for_read: bool = False,
) -> Path:
    """Resolve canonical `.synapse/runtime/<artifact_name>` path with optional legacy read fallback."""
    if not repo_root or not str(repo_root).strip():
        raise ValueError("repo_root must be non-empty.")
    if not artifact_name or not str(artifact_name).strip():
        raise ValueError("artifact_name must be non-empty.")

    root_path = Path(repo_root).resolve()
    raw_artifact = Path(artifact_name)
    if raw_artifact.is_absolute() or ".." in raw_artifact.parts:
        raise ValueError(f"Path traversal rejected for artifact_name: {artifact_name}")

    runtime_base = root_path / RUNTIME_SUBDIR
    canonical = _ensure_within_base(runtime_base, runtime_base / raw_artifact, "artifact_name")

    if for_read and not canonical.exists() and legacy_relpath is not None and legacy_relpath.strip():
        raw_legacy = Path(legacy_relpath)
        if raw_legacy.is_absolute() or ".." in raw_legacy.parts:
            raise ValueError(f"Path traversal rejected for legacy_relpath: {legacy_relpath}")
        legacy_candidate = _ensure_within_base(root_path, root_path / raw_legacy, "legacy_relpath")
        if legacy_candidate.exists():
            return legacy_candidate

    return canonical


def _list_git_tracked_relpaths(root: Path) -> Set[str]:
    if not (root / ".git").exists():
        return set()
    git_exe = shutil.which("git")
    if not git_exe:
        return set()
    proc = subprocess.run(  # Fixed-argv git ls-files check (owner:@TeeVee98 review:2027-06-30)  # nosec B603
        [git_exe, "ls-files"],
        cwd=str(root),
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    if proc.returncode != 0:
        return set()
    return {line.strip().replace("\\", "/") for line in proc.stdout.splitlines() if line.strip()}


def _is_path_tracked(rel_posix: str, tracked: Set[str]) -> bool:
    if rel_posix in tracked:
        return True
    prefix = rel_posix.rstrip("/") + "/"
    return any(item.startswith(prefix) for item in tracked)


def _measure_path_bytes(target: Path) -> int:
    if target.is_file() or target.is_symlink():
        return target.stat().st_size if target.exists() else 0
    total = 0
    for dirpath, _dirnames, filenames in os.walk(target):
        for fname in filenames:
            fpath = Path(dirpath) / fname
            if fpath.is_file():
                total += fpath.stat().st_size
    return total


def _collect_allowlisted_candidates(root: Path, request: HygienePruneRequestDTO) -> List[Path]:
    patterns: List[str] = []
    if request.prune_dist:
        patterns.extend(_DIST_GLOBS)
    if request.prune_reports:
        patterns.extend(_REPORT_PATHS)
    if request.prune_runtime_locks:
        patterns.extend(_RUNTIME_LOCK_GLOBS)

    seen: Set[str] = set()
    found: List[Path] = []
    for pattern in patterns:
        matches = list(root.glob(pattern))
        for match in sorted(matches):
            resolved = _ensure_within_base(root, match, pattern)
            rel_posix = resolved.relative_to(root).as_posix()
            if rel_posix not in seen and resolved.exists():
                seen.add(rel_posix)
                found.append(resolved)
    return found


def prune_workspace_clutter(request: HygienePruneRequestDTO) -> HygienePruneResultDTO:
    """Prune strictly allowlisted, git-untracked build/report/lock artifacts idempotently."""
    if not request.repo_root or not str(request.repo_root).strip():
        raise ValueError("repo_root must be a non-empty existing directory.")
    root = Path(request.repo_root).resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"repo_root does not exist or is not a directory: {request.repo_root}")

    tracked = _list_git_tracked_relpaths(root)
    candidates = _collect_allowlisted_candidates(root, request)

    removed: List[str] = []
    skipped_tracked: List[str] = []
    reclaimed_bytes = 0

    for target in candidates:
        rel_posix = target.relative_to(root).as_posix()
        if _is_path_tracked(rel_posix, tracked):
            skipped_tracked.append(rel_posix)
            continue

        size = _measure_path_bytes(target)
        reclaimed_bytes += size
        removed.append(rel_posix)

        if not request.dry_run:
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            else:
                target.unlink()

    return HygienePruneResultDTO(
        success=True,
        dry_run=request.dry_run,
        reclaimed_bytes=reclaimed_bytes,
        removed_paths=tuple(removed),
        skipped_tracked_paths=tuple(skipped_tracked),
        error_code=None,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Safe allowlisted Synapse Hub workspace hygiene cleaner (dry-run by default)."
    )
    parser.add_argument("--repo-root", default=os.getcwd(), help="Target repository root directory.")
    parser.add_argument("--apply", action="store_true", help="Apply deletions (default is dry-run).")
    parser.add_argument("--dry-run", action="store_true", help="Report reclaimable artifacts without deleting.")
    parser.add_argument("--no-dist", action="store_true", help="Skip dist/build/egg-info artifacts.")
    parser.add_argument("--no-reports", action="store_true", help="Skip reports/mutation and log artifacts.")
    parser.add_argument("--no-locks", action="store_true", help="Skip runtime locks and temp cache artifacts.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    dry_run = True if args.dry_run or not args.apply else False
    req = HygienePruneRequestDTO(
        repo_root=args.repo_root,
        prune_dist=not args.no_dist,
        prune_reports=not args.no_reports,
        prune_runtime_locks=not args.no_locks,
        dry_run=dry_run,
    )
    try:
        result = prune_workspace_clutter(req)
    except ValueError as exc:
        err = HygienePruneResultDTO(
            success=False,
            dry_run=dry_run,
            reclaimed_bytes=0,
            removed_paths=(),
            skipped_tracked_paths=(),
            error_code="INVALID_REPO_ROOT",
        )
        if args.json:
            payload = asdict(err)
            payload["message"] = str(exc)
            print(json.dumps(payload, indent=2))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(asdict(result), indent=2))
    else:
        mode_tag = "DRY-RUN" if result.dry_run else "APPLIED"
        mb = result.reclaimed_bytes / (1024 * 1024)
        print(
            f"[{mode_tag}] Workspace hygiene: {len(result.removed_paths)} targets, "
            f"{mb:.2f} MB reclaimable/reclaimed, {len(result.skipped_tracked_paths)} tracked skipped."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
