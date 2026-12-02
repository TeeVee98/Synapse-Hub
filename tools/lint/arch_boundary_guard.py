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
from dataclasses import asdict, dataclass
import json
import os
import sys
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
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
    "tools/core/git_worktree_manager.py",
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
    nodes = getattr(tree, "body", []) if top_level_only else list(ast.walk(tree))
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                items.append((alias.name, getattr(node, "lineno", 1)))
        elif isinstance(node, ast.ImportFrom) and node.module:
            items.append((node.module, getattr(node, "lineno", 1)))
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
                    tree = ast.parse(fh.read(), filename=full_path)
            except (OSError, SyntaxError):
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


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="AST Import-Layer Structural Boundary Enforcer")
    parser.add_argument("--tools-root", default=_TOOLS_ROOT, help="Path to tools/ root directory")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    violations = audit_layer_boundaries(args.tools_root)
    report = {
        "status": "PASS" if not violations else "VIOLATIONS_DETECTED",
        "tools_root": os.path.abspath(args.tools_root),
        "violations_count": len(violations),
        "violations": [v.to_dict() for v in violations],
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        if not violations:
            print("[PASS] Zero architectural layer boundary violations detected.")
        else:
            for v in violations:
                print(f"[BOUNDARY VIOLATION] {v.source_file}:{v.line_no} ({v.source_layer} -> {v.target_layer}): {v.remediation}")
    return 0 if not violations else 1


if __name__ == "__main__":
    sys.exit(main())
