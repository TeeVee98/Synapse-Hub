#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/lint/arch_boundary_guard.py — AST Import-Layer Structural Boundary Enforcer.

Enforces acyclic architectural layer boundaries across `tools/`:
  - `tools/core/gates` -> must NOT import `tools.design` or `tools.orchestration`
  - `tools/lint`       -> must NOT import `tools.design` or `tools.orchestration`
  - `tools/core`       -> top-level imports must NOT reference `tools.design` or `tools.orchestration`
"""

from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from dataclasses import asdict, dataclass
import json
import os
import io
import sys
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

_FORBIDDEN_TARGETS: Dict[str, FrozenSet[str]] = {
    "gates": frozenset({"design", "orchestration"}),
    "lint": frozenset({"design", "orchestration"}),
    "core": frozenset({"design", "orchestration"}),
    "security": frozenset({"design", "orchestration"}),
    "runtime": frozenset({"design", "orchestration"}),
    "context": frozenset({"design", "orchestration"}),
    "report": frozenset({"design", "orchestration"}),
}
_LAZY_ROUTER_ALLOWLIST: FrozenSet[str] = frozenset({
    "tools/core/cli.py",
})


@dataclass(frozen=True)
class ArchBoundaryViolationDTO:
    """Actionable structural layer violation discovered via AST import inspection."""

    source_file: str
    source_layer: str
    imported_module: str
    target_layer: str
    line_no: int
    remediation: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CycleGroupDTO:
    """Strongly connected component representing a Python import cycle."""

    nodes: List[str]
    edges: List[Tuple[str, str]]

    def to_dict(self) -> Dict[str, Any]:
        return {"nodes": list(self.nodes), "edges": [[u, v] for u, v in self.edges]}


@dataclass(frozen=True)
class AcyclicGraphAuditDTO:
    """Result of Tarjan SCC verification across tools/**/*.py."""

    modules_scanned: int
    cycle_groups: List[CycleGroupDTO]
    passed: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "modules_scanned": self.modules_scanned,
            "cycles_count": len(self.cycle_groups),
            "cycle_groups": [cg.to_dict() for cg in self.cycle_groups],
            "passed": self.passed,
        }


def _classify_source_layer(rel_path: str) -> Optional[str]:
    norm = rel_path.replace("\\", "/")
    parts = [p for p in norm.split("/") if p]
    if len(parts) < 2:
        return None
    if parts[0] == "core" and len(parts) >= 3 and parts[1] == "gates":
        return "gates"
    if parts[0] in _FORBIDDEN_TARGETS:
        return parts[0]
    return None


def _extract_target_layer(module_name: str) -> Optional[str]:
    if not module_name.startswith("tools."):
        return None
    parts = module_name.split(".")
    return parts[1] if len(parts) >= 2 else None


def _iter_imported_modules(tree: ast.AST, top_level_only: bool) -> List[Tuple[str, int]]:
    items: List[Tuple[str, int]] = []
    if top_level_only:
        for node in getattr(tree, "body", ()):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    items.append((alias.name, getattr(node, "lineno", 1)))
            elif isinstance(node, ast.ImportFrom) and node.module:
                items.append((node.module, getattr(node, "lineno", 1)))
        return items

    # Statement-block traversal: Python imports are strictly statements (never expressions),
    # so descending only statement containers finds 100% of imports while skipping expression AST nodes.
    stack: List[ast.AST] = list(getattr(tree, "body", ()))
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Import):
            for alias in node.names:
                items.append((alias.name, getattr(node, "lineno", 1)))
            continue
        if isinstance(node, ast.ImportFrom) and node.module:
            items.append((node.module, getattr(node, "lineno", 1)))
            continue
        for attr in ("body", "orelse", "finalbody"):
            children = getattr(node, attr, None)
            if children:
                stack.extend(children)
        handlers = getattr(node, "handlers", None)
        if handlers:
            for handler in handlers:
                if getattr(handler, "body", None):
                    stack.extend(handler.body)
        cases = getattr(node, "cases", None)
        if cases:
            for case in cases:
                if getattr(case, "body", None):
                    stack.extend(case.body)
    return items


def audit_layer_boundaries(tools_root: str) -> List[ArchBoundaryViolationDTO]:
    """Statically inspects AST imports in tools/ to enforce acyclic layer boundaries."""
    if not isinstance(tools_root, str) or not os.path.isdir(tools_root):
        raise FileNotFoundError(f"tools_root directory not found: {tools_root}")

    violations: List[ArchBoundaryViolationDTO] = []
    for walk_root, dirs, files in os.walk(tools_root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not d.startswith("."))
        for fname in sorted(files):
            if not fname.endswith(".py"):
                continue
            full_path = os.path.join(walk_root, fname)
            rel_path = os.path.relpath(full_path, tools_root).replace("\\", "/")
            source_layer = _classify_source_layer(rel_path)
            if not source_layer:
                continue

            forbidden = _FORBIDDEN_TARGETS.get(source_layer, frozenset())
            try:
                with open(full_path, "r", encoding="utf-8", errors="replace") as fh:
                    source_text = fh.read()
            except OSError:
                continue

            if not forbidden or not any(f"tools.{layer}" in source_text for layer in forbidden):
                continue

            try:
                tree = ast.parse(source_text, filename=full_path)
            except SyntaxError:
                continue

            top_level_only = f"tools/{rel_path}" in _LAZY_ROUTER_ALLOWLIST
            for mod_name, line_no in _iter_imported_modules(tree, top_level_only=top_level_only):
                target_layer = _extract_target_layer(mod_name)
                if target_layer and target_layer in forbidden:
                    violations.append(
                        ArchBoundaryViolationDTO(
                            source_file=f"tools/{rel_path}",
                            source_layer=source_layer,
                            imported_module=mod_name,
                            target_layer=target_layer,
                            line_no=line_no,
                            remediation=(
                                f"Move shared contract out of 'tools/{target_layer}' into 'tools/core' "
                                f"or inject an adapter so 'tools/{source_layer}' stays acyclic."
                            ),
                        )
                    )
    return violations


def audit_import_cycles(tools_root: str) -> AcyclicGraphAuditDTO:
    """Detects circular import SCCs across all Python modules under tools_root via Tarjan's algorithm."""
    if not isinstance(tools_root, str) or not os.path.isdir(tools_root):
        raise FileNotFoundError(f"tools_root directory not found: {tools_root}")

    mods: Dict[str, str] = {}
    for walk_root, dirs, files in os.walk(tools_root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not d.startswith("."))
        for fname in sorted(files):
            if not fname.endswith(".py"):
                continue
            full_path = os.path.join(walk_root, fname)
            rel_path = os.path.relpath(full_path, tools_root).replace("\\", "/")
            mod_name = "tools." + rel_path[:-3].replace("/", ".")
            if mod_name.endswith(".__init__"):
                mod_name = mod_name[:-9]
            mods[mod_name] = full_path

    graph: Dict[str, Set[str]] = defaultdict(set)
    for mod_name, full_path in sorted(mods.items()):
        try:
            with open(full_path, "r", encoding="utf-8", errors="replace") as fh:
                tree = ast.parse(fh.read(), filename=full_path)
        except (OSError, SyntaxError):
            continue
        for imported, _line in _iter_imported_modules(tree, top_level_only=False):
            if imported in mods and imported != mod_name:
                graph[mod_name].add(imported)

    index_counter = [0]
    indices: Dict[str, int] = {}
    lowlink: Dict[str, int] = {}
    stack: List[str] = []
    on_stack: Set[str] = set()
    cycle_groups: List[CycleGroupDTO] = []

    def _strongconnect(vertex: str) -> None:
        indices[vertex] = lowlink[vertex] = index_counter[0]
        index_counter[0] += 1
        stack.append(vertex)
        on_stack.add(vertex)

        for neighbor in sorted(graph.get(vertex, set())):
            if neighbor not in indices:
                _strongconnect(neighbor)
                lowlink[vertex] = min(lowlink[vertex], lowlink[neighbor])
            elif neighbor in on_stack:
                lowlink[vertex] = min(lowlink[vertex], indices[neighbor])

        if lowlink[vertex] == indices[vertex]:
            scc: List[str] = []
            while True:
                popped = stack.pop()
                on_stack.remove(popped)
                scc.append(popped)
                if popped == vertex:
                    break
            if len(scc) > 1:
                sorted_nodes = sorted(scc)
                node_set = set(sorted_nodes)
                edges = [
                    (u, v)
                    for u in sorted_nodes
                    for v in sorted(graph.get(u, set()))
                    if v in node_set
                ]
                cycle_groups.append(CycleGroupDTO(nodes=sorted_nodes, edges=edges))

    for mod_name in sorted(mods):
        if mod_name not in indices:
            _strongconnect(mod_name)

    return AcyclicGraphAuditDTO(
        modules_scanned=len(mods),
        cycle_groups=cycle_groups,
        passed=len(cycle_groups) == 0,
    )


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="AST Import-Layer Structural Boundary & Cycle Enforcer")
    parser.add_argument("--tools-root", default=_TOOLS_ROOT, help="Path to tools/ root directory")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    violations = audit_layer_boundaries(args.tools_root)
    cycle_audit = audit_import_cycles(args.tools_root)
    passed = not violations and cycle_audit.passed
    report = {
        "status": "PASS" if passed else "VIOLATIONS_DETECTED",
        "tools_root": os.path.abspath(args.tools_root),
        "violations_count": len(violations),
        "violations": [v.to_dict() for v in violations],
        "modules_scanned": cycle_audit.modules_scanned,
        "cycles_count": len(cycle_audit.cycle_groups),
        "cycle_groups": [cg.to_dict() for cg in cycle_audit.cycle_groups],
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        if passed:
            print(
                f"[PASS] Zero architectural layer boundary violations and zero import cycles "
                f"across {cycle_audit.modules_scanned} modules."
            )
        else:
            for v in violations:
                print(
                    f"[BOUNDARY VIOLATION] {v.source_file}:{v.line_no} "
                    f"({v.source_layer} -> {v.target_layer}): {v.remediation}"
                )
            for cg in cycle_audit.cycle_groups:
                print(f"[IMPORT CYCLE] SCC ({len(cg.nodes)} modules): {' -> '.join(cg.nodes)}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
