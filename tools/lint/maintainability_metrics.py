# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
"""Read-only, reproducible measurements of tracked Python implementation files."""
from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Sequence

BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.IfExp, ast.ExceptHandler, ast.match_case, ast.BoolOp)
SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


def _decisions(node: ast.AST) -> int:
    """Nested scopes own their decisions."""
    return int(isinstance(node, BRANCHES)) + sum(
        _decisions(child) for child in ast.iter_child_nodes(node) if not isinstance(child, SCOPES)
    )


class _Inventory(ast.NodeVisitor):
    def __init__(self) -> None:
        self.names: list[str] = []
        self.functions: list[dict[str, Any]] = []
        self.templates: set[int] = set()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.names.append(node.name)
        self.generic_visit(node)
        self.names.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.names.append(node.name)
        span = (node.end_lineno or node.lineno) - node.lineno + 1
        fingerprint = ""
        if span >= 15:
            # Ignore the declared name but preserve the signature, body and decorators.
            normalized = ast.dump(node).replace(f"name={node.name!r}", "name='<function>'", 1)
            fingerprint = hashlib.sha256(normalized.encode()).hexdigest()
        self.functions.append(dict(name=".".join(self.names), lines=span,
                                   decisions=_decisions(node), fingerprint=fingerprint))
        self.generic_visit(node)
        self.names.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str) and "<" in node.value and ">" in node.value:
            self.templates.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))


def measure_source(source: str, filename: str) -> dict[str, Any]:
    """Keep physical counts inclusive. Markup literals are a separate estimate."""
    inventory = _Inventory()
    inventory.visit(ast.parse(source, filename))
    return dict(lines=len(source.splitlines()), functions=inventory.functions,
                template_lines=len(inventory.templates))


def snapshot(sources: dict[str, str]) -> dict[str, Any]:
    modules = {name: measure_source(sources[name], name) for name in sorted(sources)}
    copies: dict[str, list[str]] = defaultdict(list)
    for path, module in modules.items():
        for func in module["functions"]:
            if func["fingerprint"]:
                copies[func["fingerprint"]].append(f"{path}:{func['name']}")
    functions = [f for m in modules.values() for f in m["functions"]]
    return dict(modules=modules, files=len(modules), functions=len(functions),
                lines=sum(m["lines"] for m in modules.values()),
                decisions=sum(f["decisions"] for f in functions),
                large_files=sum(m["lines"] > 1000 for m in modules.values()),
                large_functions=sum(f["lines"] > 100 for f in functions),
                duplicates={k: v for k, v in copies.items() if len(v) > 1})


def _git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=root, stderr=subprocess.PIPE)


def _measure_worktree(root: Path, include_new: bool) -> dict[str, Any]:
    flags = ["--cached", "--others", "--exclude-standard"] if include_new else []
    paths = _git(root, "ls-files", "-z", *flags, "--", "tools/*.py").decode().split("\0")
    return snapshot({p: (root / p).read_text("utf8") for p in paths if p})


def measure_tree(root: Path, baseline_ref: str | None = None) -> dict[str, Any]:
    """Read tracked files from disk or an immutable commit without checking it out."""
    if baseline_ref is None:
        return _measure_worktree(root, False)
    commit = _git(root, "rev-parse", "--verify", "--end-of-options", baseline_ref + "^{commit}").decode().strip()
    # Use blob IDs to preserve paths containing newlines and avoid Windows argv limits.
    records = _git(root, "ls-tree", "-rz", commit, "--", "tools").split(b"\0")
    files = {}
    for entry in records:
        if entry.endswith(b".py"):
            info, name = entry.split(b"\t", 1)
            files[name.decode()] = info.split()[-1]
    blobs = subprocess.run(["git", "cat-file", "--batch"], cwd=root, capture_output=True,
                           input=b"\n".join(files.values()), check=True)
    stream = io.BytesIO(blobs.stdout)
    sources = {}
    for path in files:
        size = int(stream.readline().split()[-1])
        sources[path] = stream.read(size).decode("utf8")
        stream.readline()
    return snapshot(sources)


HOTSPOTS = {
    "tools/orchestration/solo_cli.py": ("tools/orchestration/solo_handlers.py",),
    "tools/core/setup_project.py": (),
    "tools/lint/micro_mutator.py": ("tools/lint/mutator_generator.py", "tools/lint/mutator_reporting.py"),
    "tools/lint/infer_linter.py": (),
    "tools/orchestration/workflow_cli.py": (),
    "tools/orchestration/senior_code_review.py": (),
    "tools/orchestration/plan_dag_bridge.py": (),
}


@dataclass(frozen=True)
class RatchetResult:
    violations: tuple[str, ...]


def compare_snapshots(base: dict[str, Any], candidate: dict[str, Any]) -> RatchetResult:
    """Flag new oversized identities, growth of long functions and copied logic."""
    problems = []
    for path, module in candidate["modules"].items():
        previous = base["modules"].get(path, {})
        if module["lines"] > 1000 and previous.get("lines", 0) <= 1000:
            problems.append(f"oversized file: {path}")
        lengths = {f["name"]: f["lines"] for f in previous.get("functions", [])}
        for function in module["functions"]:
            name, size = function["name"], function["lines"]
            if size > 100 and size > lengths.get(name, 0):
                problems.append(f"oversized function: {path}:{name} ({size})")
    for digest, members in candidate["duplicates"].items():
        if len(members) > len(base["duplicates"].get(digest, [])):
            problems.append("duplicate: " + ", ".join(sorted(members)))
    return RatchetResult(tuple(sorted(problems)))


def _peak(data: dict[str, Any], paths: tuple[str, ...]) -> int:
    return max((func["decisions"] for path in paths
                for func in data["modules"].get(path, {}).get("functions", [])), default=0)


def goal_violations(original: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Apply the frozen cumulative goals separately from merge-base drift."""
    problems = []
    for metric, limit in (("large_functions", 200), ("large_files", 47)):
        if current[metric] > limit:
            problems.append(f"{metric.replace('_', ' ')}: {current[metric]} > {limit}")
    for path, helpers in HOTSPOTS.items():
        old = _peak(original, (path,))
        new = _peak(current, (path, *helpers))
        if not old or not current["modules"].get(path, {}).get("functions"):
            problems.append(f"missing measurement: {path}")
        elif new * 4 > old * 3:
            problems.append(f"branch budget: {path} ({old} to {new})")
    return sorted(problems)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--baseline-ref")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--merge-base", help="Check incremental drift against the common ancestor of HEAD and REF")
    parser.add_argument("--check", action="store_true", help="Enforce cumulative budgets against --baseline-ref")
    args = parser.parse_args(argv)
    try:
        issues: list[str] = []
        if args.check and not args.baseline_ref:
            raise ValueError("--check requires --baseline-ref")
        checking = args.check or args.merge_base is not None
        current = _measure_worktree(args.root, checking)
        report: dict[str, Any] = {"current": current}
        if args.merge_base is not None:
            ref = _git(args.root, "rev-parse", "--verify", "--end-of-options", args.merge_base + "^{commit}")
            common = _git(args.root, "merge-base", "HEAD", ref.decode().strip()).decode().strip()
            report["merge_base_ref"] = common
            report["merge_base"] = measure_tree(args.root, common)
            issues.extend(compare_snapshots(report["merge_base"], current).violations)
        if args.baseline_ref is not None:
            report["baseline"] = measure_tree(args.root, args.baseline_ref)
        if args.check:
            issues.extend(goal_violations(report["baseline"], current))
            issues.extend(compare_snapshots(report["baseline"], current).violations)
        if checking:
            report["violations"] = sorted(set(issues))
    except (OSError, ValueError, SyntaxError, subprocess.CalledProcessError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True, indent=None if args.json else 2))
    return int(bool(issues))


if __name__ == "__main__":
    raise SystemExit(main())
