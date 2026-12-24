# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Editable harness surface definitions, immutable-core guards, and diversity metrics."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Mapping, Sequence

IMMUTABLE_CORE_PATHS: tuple[str, ...] = (
    "tools/core/author_integrity.py",
    "tools/core/verify_all.py",
    "tools/orchestration/qa_policy.py",
    "AGENTS.md",
)
_CORE_LOCKED_FILES: frozenset[str] = frozenset({
    "tools/core/author_integrity.py",
    "tools/core/verify_all.py",
    "tools/orchestration/qa_policy.py",
})
_CORE_LOCKED_FILES_LOWER: frozenset[str] = frozenset(p.lower() for p in _CORE_LOCKED_FILES)
_PREFIX_BOUNDARY_RE = re.compile(r"^##\s+2\.\s+RECOMMENDED\b", re.MULTILINE)
_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_SCRIPT_REF_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])((?:tools|scripts)/[A-Za-z0-9_./-]+\.(?:py|sh|ps1|js|mjs|ts))"
)
_FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", re.DOTALL)


class SurfaceViolationError(ValueError):
    """Raised when a harness surface violates immutable, budget, trigger, or path bounds."""


@dataclass(frozen=True)
class HarnessSurface:
    """Compact summary contract representing an editable harness surface."""

    name: str
    always_on_max: int
    immutable_paths: tuple[str, ...] = IMMUTABLE_CORE_PATHS
    mean_line_jaccard: float = 0.0


@dataclass(frozen=True)
class SurfaceSpec:
    """Explicit editable surface specification with caps and root scoping."""

    name: str
    always_on_paths: tuple[str, ...]
    skill_roots: tuple[str, ...]
    script_roots: tuple[str, ...]
    always_on_max: int = 8192
    immutable_paths: tuple[str, ...] = IMMUTABLE_CORE_PATHS


def _normalize_rel_path(raw: str) -> str:
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise SurfaceViolationError("Invalid surface path: empty or contains NUL")
    posix = raw.replace("\\", "/").strip()
    if posix.startswith("/") or _WIN_DRIVE_RE.match(posix):
        raise SurfaceViolationError(f"Absolute path rejected in surface: {posix}")
    parts = [p for p in posix.split("/") if p != ""]
    if not parts or any(p in (".", "..") for p in parts):
        raise SurfaceViolationError(f"Path traversal rejected in surface: {posix}")
    return "/".join(parts)


def _agents_prefix(text: str) -> str:
    match = _PREFIX_BOUNDARY_RE.search(text)
    if match is None:
        return text
    return text[: match.start()]


def _check_immutable_edit(norm_path: str, base_tree: Mapping[str, str], content: str, immutable: frozenset[str]) -> None:
    norm_lower = norm_path.lower()
    immutable_lower = frozenset(p.lower() for p in immutable)
    if norm_lower in _CORE_LOCKED_FILES_LOWER:
        raise SurfaceViolationError(f"Cannot modify immutable core path: {norm_path}")
    if norm_lower == "agents.md":
        base_key = next((k for k in base_tree if k.lower() == "agents.md"), None)
        if base_key is not None and _agents_prefix(content) != _agents_prefix(base_tree[base_key]):
            raise SurfaceViolationError("Cannot modify immutable AGENTS.md §0-§1.1 prefix")
        return
    if norm_lower in immutable_lower:
        raise SurfaceViolationError(f"Cannot modify immutable path: {norm_path}")


def read_surface(base_tree: Mapping[str, str], overlay: Mapping[str, str] | None = None) -> dict[str, str]:
    """Read a surface using omitted-is-inherited semantics without mutating inputs."""
    merged: dict[str, str] = {}
    for key, value in base_tree.items():
        merged[_normalize_rel_path(key)] = str(value)
    if overlay:
        for key, value in overlay.items():
            merged[_normalize_rel_path(key)] = str(value)
    return merged


def write_surface(spec: SurfaceSpec, base_tree: Mapping[str, str], edits: Mapping[str, str]) -> dict[str, str]:
    """Validate candidate edits against immutable guards and surface invariants fail-closed."""
    normalized_base = read_surface(base_tree)
    immutable = frozenset(_normalize_rel_path(p) for p in spec.immutable_paths)
    normalized_edits: dict[str, str] = {}
    for raw_path, raw_content in edits.items():
        norm_path = _normalize_rel_path(raw_path)
        content = str(raw_content)
        _check_immutable_edit(norm_path, normalized_base, content, immutable)
        normalized_edits[norm_path] = content
    candidate = {**normalized_base, **normalized_edits}
    validate_surface(spec, candidate)
    return candidate


def _parse_frontmatter(path: str, content: str) -> dict[str, str]:
    match = _FRONTMATTER_RE.match(content)
    if match is None:
        raise SurfaceViolationError(f"Skill missing YAML frontmatter: {path}")
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        fields[k.strip()] = v.strip().strip("\"'")
    if not fields.get("name") or not fields.get("description"):
        raise SurfaceViolationError(f"Skill frontmatter requires non-empty name and description: {path}")
    return fields


def _in_roots(path: str, roots: tuple[str, ...]) -> bool:
    return any(path == r or path.startswith(r + "/") for r in roots)


def _check_skill_and_script_closure(
    tree: dict[str, str],
    always_on_paths: tuple[str, ...],
    skill_roots: tuple[str, ...],
    script_roots: tuple[str, ...],
    always_on_text: str,
) -> tuple[int, int]:
    skills_count = 0
    scripts_count = 0
    for path in sorted(tree):
        if _in_roots(path, script_roots):
            scripts_count += 1
        if path.endswith(".md") and _in_roots(path, skill_roots):
            fm = _parse_frontmatter(path, tree[path])
            skill_name = fm["name"]
            pattern = rf"(?<![A-Za-z0-9_-]){re.escape(skill_name)}(?![A-Za-z0-9_-])"
            if re.search(pattern, always_on_text) is None:
                raise SurfaceViolationError(f"Skill missing verbatim trigger in always-on text: {skill_name}")
            skills_count += 1
        if path in always_on_paths or (path.endswith(".md") and _in_roots(path, skill_roots)):
            for ref in _SCRIPT_REF_RE.findall(tree[path]):
                norm_ref = _normalize_rel_path(ref)
                if norm_ref not in tree:
                    raise SurfaceViolationError(f"Referenced script missing from surface tree: {norm_ref} (from {path})")
    return skills_count, scripts_count


def validate_surface(surface: HarnessSurface | SurfaceSpec, tree: Mapping[str, str]) -> dict[str, int]:
    """Validate path safety, always-on cap, skill frontmatter/triggers, and script closure."""
    if surface.always_on_max < 0:
        raise SurfaceViolationError("always_on_max must be non-negative")
    normalized = read_surface(tree)
    if isinstance(surface, SurfaceSpec):
        always_on_paths = tuple(_normalize_rel_path(p) for p in surface.always_on_paths)
        skill_roots = tuple(_normalize_rel_path(p) for p in surface.skill_roots)
        script_roots = tuple(_normalize_rel_path(p) for p in surface.script_roots)
    else:
        always_on_paths = ("AGENTS.md",) if "AGENTS.md" in normalized else ()
        skill_roots = ("skills",)
        script_roots = ("scripts", "tools/harness")

    always_on_text = "\n".join(normalized[p] for p in always_on_paths if p in normalized)
    always_on_chars = sum(len(normalized[p]) for p in always_on_paths if p in normalized)
    if always_on_chars > surface.always_on_max:
        raise SurfaceViolationError(
            f"Always-on text ({always_on_chars} chars) exceeds always_on_max ({surface.always_on_max})"
        )
    skills_count, scripts_count = _check_skill_and_script_closure(
        normalized, always_on_paths, skill_roots, script_roots, always_on_text
    )
    return {
        "files": len(normalized),
        "always_on_chars": always_on_chars,
        "skills": skills_count,
        "scripts": scripts_count,
    }


def _line_set(tree: Mapping[str, str]) -> frozenset[str]:
    lines: set[str] = set()
    for path in sorted(tree):
        for raw_line in str(tree[path]).splitlines():
            stripped = raw_line.strip()
            if stripped:
                lines.add(f"{path}::{stripped}")
    return frozenset(lines)


def diversity(trees: Sequence[Mapping[str, str]]) -> float:
    """Compute mean pairwise line-Jaccard distance (0.0 for <2 or identical trees)."""
    if len(trees) < 2:
        return 0.0
    sets = [_line_set(t) for t in trees]
    distances: list[float] = []
    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            union = sets[i] | sets[j]
            if not union:
                distances.append(0.0)
            else:
                inter = sets[i] & sets[j]
                distances.append(1.0 - (len(inter) / len(union)))
    return sum(distances) / len(distances)
