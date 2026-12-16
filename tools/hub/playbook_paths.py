#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/hub/playbook_paths.py — Dual-Mode Path Resolver for Playbook & Schema Consolidation.

Bridges legacy top-level directories (`standards/`, `testing/`, `automation/`,
`test-design/`, `requirement/`, `schemas/`, `integrations/`) to their consolidated
Phase-3 targets (`playbooks/*`, `docs/schemas/`, `templates/ci/`) so callers work
seamlessly across both layouts during minor/major deprecation windows.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Tuple


@dataclass(frozen=True)
class PlaybookResolutionDTO:
    logical_key: str
    resolved_path: str
    source_layout: str  # "consolidated" | "legacy"
    exists: bool


# Mapping: logical_key -> (consolidated_rel_dir, legacy_rel_dir)
PLAYBOOK_PATH_MAP: Dict[str, Tuple[str, str]] = {
    "standards": ("playbooks/standards", "standards"),
    "testing": ("playbooks/testing", "testing"),
    "automation": ("playbooks/automation", "automation"),
    "test-design": ("playbooks/test-design", "test-design"),
    "requirement": ("playbooks/requirement", "requirement"),
    "schemas": ("docs/schemas", "schemas"),
    "integrations": ("templates/ci", "integrations/ci-cd/ci"),
}


def _validate_subpath(base: Path, subpath: str) -> Path:
    stripped = subpath.strip()
    if not stripped:
        return base.resolve()
    raw = Path(stripped)
    if raw.is_absolute():
        raise ValueError(f"Path traversal rejected for subpath: {subpath}")
    resolved_base = base.resolve()
    resolved_target = (resolved_base / raw).resolve()
    try:
        resolved_target.relative_to(resolved_base)
    except ValueError as exc:
        raise ValueError(f"Path traversal rejected for subpath: {subpath}") from exc
    return resolved_target


def resolve_playbook_path(
    repo_root: str,
    logical_key: str,
    subpath: str = "",
) -> PlaybookResolutionDTO:
    """Resolve logical playbook/schema key preferring consolidated layout with legacy fallback."""
    if not str(repo_root).strip():
        raise ValueError("repo_root must be non-empty.")
    if logical_key not in PLAYBOOK_PATH_MAP:
        raise KeyError(f"Unknown playbook logical_key: '{logical_key}'. Valid keys: {sorted(PLAYBOOK_PATH_MAP)}")

    root = Path(repo_root).resolve()
    consolidated_rel, legacy_rel = PLAYBOOK_PATH_MAP[logical_key]

    cons_target = _validate_subpath(root / consolidated_rel, subpath)
    if cons_target.exists():
        return PlaybookResolutionDTO(
            logical_key=logical_key,
            resolved_path=str(cons_target),
            source_layout="consolidated",
            exists=True,
        )

    legacy_target = _validate_subpath(root / legacy_rel, subpath)
    if legacy_target.exists():
        return PlaybookResolutionDTO(
            logical_key=logical_key,
            resolved_path=str(legacy_target),
            source_layout="legacy",
            exists=True,
        )

    return PlaybookResolutionDTO(
        logical_key=logical_key,
        resolved_path=str(cons_target),
        source_layout="consolidated",
        exists=False,
    )


def resolve_playbook_relpath(
    repo_root: str,
    logical_key: str,
    subpath: str = "",
) -> str:
    """Return repo-relative POSIX path resolved by `resolve_playbook_path`."""
    res = resolve_playbook_path(repo_root=repo_root, logical_key=logical_key, subpath=subpath)
    root = Path(repo_root).resolve()
    return Path(res.resolved_path).resolve().relative_to(root).as_posix()
