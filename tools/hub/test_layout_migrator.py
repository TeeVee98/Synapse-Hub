#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/hub/test_layout_migrator.py — AST-Safe Test Domain Subpackage Migrator & Validator.

Classifies flat `tests/test_*.py` suites into domain subpackages matching `tools/<domain>/`
and detects fragile `Path(__file__).parents[1]` / double `os.path.dirname` depth assumptions
before executing physical directory moves.
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import asdict, dataclass
import io
import json
from pathlib import Path
import sys
from typing import Dict, List, Optional, Tuple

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

KNOWN_TOOL_DOMAINS: Tuple[str, ...] = (
    "core",
    "lint",
    "orchestration",
    "mcp",
    "context",
    "security",
    "design",
    "report",
    "heal",
    "api",
    "perf",
    "manual",
    "reasoning",
    "runtime",
    "contrib",
    "transpiler",
    "alm",
    "ai",
)

_FILENAME_HINTS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("lint", ("lint", "sentinel", "mutator", "ratchet", "invariant", "guard")),
    ("orchestration", ("solo", "swarm", "review", "actor", "council", "scheduler")),
    ("mcp", ("mcp", "lsp")),
    ("security", ("security", "ssrf", "dast", "skillspector")),
    ("design", ("plan", "dag", "gherkin", "visual")),
    ("context", ("context", "slicer", "distill", "transcript", "ast_cache")),
    ("report", ("report", "sarif", "scorecard", "autopsy", "catalog")),
    ("heal", ("heal", "flaky", "locator")),
    ("api", ("api", "contract", "openapi", "graphql", "grpc")),
    ("perf", ("perf", "load", "vitals", "k6", "jmeter")),
    ("manual", ("manual", "rbt", "checklist")),
    ("core", ("cli", "project_state", "decision", "repo_map", "hygiene", "setup", "package", "sync")),
)


@dataclass(frozen=True)
class TestMigrationPlanDTO:
    __test__ = False

    repo_root: str
    domain_assignments: Dict[str, str]
    rewritten_depth_files: Tuple[str, ...]
    orphan_files: Tuple[str, ...]
    dry_run: bool = True


def _extract_tool_domain(module_name: str) -> Optional[str]:
    if not module_name.startswith("tools."):
        return None
    parts = module_name.split(".")
    if len(parts) >= 2 and parts[1] in KNOWN_TOOL_DOMAINS:
        return parts[1]
    return None


def _iter_imported_module_names(tree: ast.AST) -> List[str]:
    names: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
        elif isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
    return names


def _infer_domain_from_ast(tree: ast.AST) -> Optional[str]:
    counts: Dict[str, int] = {}
    for module_name in _iter_imported_module_names(tree):
        domain = _extract_tool_domain(module_name)
        if domain:
            counts[domain] = counts.get(domain, 0) + 1
    if not counts:
        return None
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def _infer_domain_from_filename(filename: str) -> str:
    lowered = filename.lower()
    for domain, keywords in _FILENAME_HINTS:
        if any(kw in lowered for kw in keywords):
            return domain
    return "general"


def _has_fragile_parent_depth(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        # Detect Path(__file__)...parents[1]
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute):
            if node.value.attr == "parents" and isinstance(node.slice, ast.Constant):
                if node.slice.value == 1:
                    return True
        # Detect os.path.dirname(os.path.dirname(...))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "dirname":
            if node.args and isinstance(node.args[0], ast.Call):
                inner_func = node.args[0].func
                if isinstance(inner_func, ast.Attribute) and inner_func.attr == "dirname":
                    return True
    return False


def plan_test_domain_migration(
    tests_dir: str,
    dry_run: bool = True,
) -> TestMigrationPlanDTO:
    """Classify flat `tests/test_*.py` files into domain subpackages and flag fragile parent-depth refs."""
    if not tests_dir or not str(tests_dir).strip():
        raise ValueError("tests_dir must be a non-empty existing directory.")
    root_tests = Path(tests_dir).resolve()
    if not root_tests.exists() or not root_tests.is_dir():
        raise ValueError(f"tests_dir does not exist or is not a directory: {tests_dir}")

    assignments: Dict[str, str] = {}
    depth_files: List[str] = []

    for test_file in sorted(root_tests.glob("test_*.py")):
        if not test_file.is_file():
            continue
        source = test_file.read_text(encoding="utf-8", errors="replace")
        domain: Optional[str] = None
        fragile = False
        try:
            tree = ast.parse(source, filename=test_file.name)
            domain = _infer_domain_from_ast(tree)
            fragile = _has_fragile_parent_depth(tree)
        except SyntaxError:
            domain = None
            fragile = False

        chosen_domain = domain or _infer_domain_from_filename(test_file.name)
        assignments[test_file.name] = f"{chosen_domain}/{test_file.name}"
        if fragile:
            depth_files.append(test_file.name)

    return TestMigrationPlanDTO(
        repo_root=str(root_tests.parent),
        domain_assignments=assignments,
        rewritten_depth_files=tuple(sorted(depth_files)),
        orphan_files=(),
        dry_run=dry_run,
    )


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Plan domain subpackage grouping for flat tests/test_*.py suites.")
    parser.add_argument("--tests-dir", default="tests", help="Path to tests directory.")
    parser.add_argument("--dry-run", action="store_true", help="Emit migration plan without moving files.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    try:
        plan = plan_test_domain_migration(args.tests_dir, dry_run=True)
    except ValueError as exc:
        if args.json:
            print(json.dumps({"success": False, "error_code": "INVALID_TESTS_DIR", "message": str(exc)}, indent=2))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(asdict(plan), indent=2))
    else:
        print(
            f"[DRY-RUN] Classified {len(plan.domain_assignments)} flat tests; "
            f"{len(plan.rewritten_depth_files)} require repo_root fixture / parent-depth update."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
