# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""Project-bound linter policy."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any, Mapping

RULES = frozenset("""
    EXCESSIVE_HARD_DELAY HARD_DELAY_ANTI_PATTERN FAKE_PASS_NO_ASSERTION NO_ASSERTION_IN_TEST
    SWALLOWED_EXCEPTION ORPHAN_DATA_RISK TAUTOLOGICAL_ASSERTION EMPTY_TEST_SCRIPT CLEAN_POM_VIOLATION
    UNAWAITED_ASYNC_ASSERTION DANGLING_ASSERTION_NO_MATCHER
""".split())
NAME = re.compile(r"(?:[A-Za-z_][A-Za-z_0-9]*\.)*[A-Za-z_][A-Za-z_0-9]*\*?")


@dataclass(frozen=True)
class FilePolicy:
    patterns: tuple[str, ...] = ()
    ignored: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ProjectPolicy:
    root: Path
    scopes: dict[str, FilePolicy]

    def for_file(self, path: Path) -> FilePolicy:
        rel = path.resolve().relative_to(self.root)
        scopes = [self.scopes[d.as_posix()] for d in reversed(rel.parents) if d.as_posix() in self.scopes]
        return FilePolicy(tuple(dict.fromkeys(p for s in scopes for p in s.patterns)),
                          frozenset(r for s in scopes for r in s.ignored))


def read_config(root: Path, explicit: Path | None = None) -> dict[str, Any]:
    candidates = [explicit] if explicit else [root / "synapse.config.json", root / ".synapse.json"]
    for path in candidates:
        if explicit or path.exists():
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise ValueError(f"Invalid configuration {path}: {error}") from error
            if not isinstance(value, dict):
                raise ValueError(f"Expected object in {path}")
            return value
    return {}


def _strings(value: object, field: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(s, str) for s in value):
        raise ValueError(f"{field} must be a list of strings")
    return value


def _directory(value: object) -> str:
    if not isinstance(value, str) or ":" in value or "\0" in value:
        raise ValueError("Invalid directory")
    parts = [p for p in value.replace("\\", "/").split("/") if p]
    if not parts or value.startswith(("/", "\\")) or any(p in (".", "..") for p in parts):
        raise ValueError("Expected project-relative directory")
    return "/".join(parts)


def _patterns(config: dict[str, Any]) -> tuple[str, ...]:
    names = _strings(config.get("custom_assertion_patterns", []), "custom_assertion_patterns")
    if len(names) > 128 or any(len(n) > 128 or not NAME.fullmatch(n) for n in names):
        raise ValueError("Invalid custom_assertion_patterns")
    return tuple(names)


def _rules(value: object) -> frozenset[str]:
    rules = frozenset(_strings(value, "ignore_rules"))
    if rules - RULES:
        raise ValueError(f"Unknown ignore_rules: {sorted(rules - RULES)}")
    return rules


def compile_policy(root: Path, cfg: dict[str, Any]) -> ProjectPolicy:
    if not isinstance(cfg, dict):
        raise ValueError("infer_linter must be an object")
    _strings(cfg.get("exclude_paths", []), "exclude_paths")
    disabled = _strings(cfg.get("disabled_rules", []), "disabled_rules")
    scopes = {".": FilePolicy(_patterns(cfg), frozenset(s.upper() for s in disabled))}
    mapping = cfg.get("ignore_rules", {})
    overrides = cfg.get("overrides", [])
    if not isinstance(mapping, dict) or not isinstance(overrides, list):
        raise ValueError("Expected ignore_rules object and overrides array")
    for key, rules in mapping.items():
        path = _directory(key)
        if path in scopes:
            raise ValueError("Duplicate ignore_rules directory")
        scopes[path] = FilePolicy(ignored=_rules(rules))
    seen = set()
    for item in overrides:
        if not isinstance(item, dict) or item.keys() - {"directory", "custom_assertion_patterns", "ignore_rules"}:
            raise ValueError("Invalid overrides entry")
        path = _directory(item.get("directory"))
        if path in seen:
            raise ValueError("Duplicate overrides directory")
        seen.add(path)
        ignored = scopes.get(path, FilePolicy()).ignored | _rules(item.get("ignore_rules", []))
        scopes[path] = FilePolicy(_patterns(item), ignored)
    return ProjectPolicy(root.resolve(), scopes)


def resolve_policy(root: Path, path: Path, config: Mapping[str, object]) -> FilePolicy:
    """Resolve an editor snapshot. Batch scans use the compiled project policy."""
    options = config.get("infer_linter", {})
    if not isinstance(options, dict):
        raise ValueError("infer_linter must be an object")
    return compile_policy(root, options).for_file(path)
