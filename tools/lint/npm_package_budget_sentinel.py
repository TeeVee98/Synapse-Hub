#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/lint/npm_package_budget_sentinel.py — NPM Package Footprint & Hygiene Budget Sentinel
--------------------------------------------------------------------------------------------
Deterministic CI and local sensor that inspects `npm pack --dry-run --json`, enforces
tarball/unpacked/file-count budgets, blocks forbidden vendored or generated artifacts,
and computes the static AST runtime import boundary for Phase-2 core/extras ratcheting.
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import os
import shutil
import subprocess
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

def _ensure_utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper) and (stream.encoding or "").lower() != "utf-8":
            stream.reconfigure(encoding="utf-8")


_ensure_utf8_streams()

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)


@dataclass(frozen=True)
class PackageBudgetConfig:
    profile: str
    max_tarball_bytes: int
    max_unpacked_bytes: int
    max_file_count: int
    forbidden_substrings: Tuple[str, ...]
    required_prefixes: Tuple[str, ...]


@dataclass(frozen=True)
class TarballFileEntry:
    path: str
    size_bytes: int


@dataclass(frozen=True)
class TarballInspectionReport:
    package_name: str
    version: str
    tarball_bytes: int
    unpacked_bytes: int
    file_count: int
    top_dir_bytes: Dict[str, int]
    forbidden_matches: Tuple[str, ...]
    missing_required_prefixes: Tuple[str, ...]
    passed: bool
    violations: Tuple[str, ...]


@dataclass(frozen=True)
class RuntimeBoundaryAuditReport:
    traced_commands: Tuple[str, ...]
    core_tool_modules: Tuple[str, ...]
    non_core_tool_modules: Tuple[str, ...]
    non_core_bytes: int
    estimated_p2_unpacked_bytes: int


@dataclass(frozen=True)
class PackageNegationAuditReport:
    total_negations: int
    stale_negations: Tuple[str, ...]
    duplicate_negations: Tuple[str, ...]
    core_profile_conflicts: Tuple[str, ...]
    passed: bool


# Reviewed standalone client entry points. All other Hub modules remain private.
CLIENT_HUB_FILES = frozenset({
    "tools/hub/brain_indexer.py",
    "tools/hub/count_tokens.py",
    "tools/hub/db_sandbox.py",
    "tools/hub/distill_skill.py",
    "tools/hub/rule_harvester.py",
    "tools/hub/skill_vault.py",
    "tools/hub/task_memory_manager.py",
    "tools/hub/watch_mode.py",
})

DEFAULT_FORBIDDEN_SUBSTRINGS: Tuple[str, ...] = (
    "node_modules/",
    "playwright-report/",
    "test-results/",
    "allure-results/",
    "allure-report/",
    "__pycache__/",
    ".cache/",
    ".DS_Store",
    ".synapse/",
    "docs/",
    "examples/practices/",
    "tools/TOOLS_RUNBOOK.md",
    "repo_map.json",
    "repo_map.txt",
)

DEFAULT_REQUIRED_PREFIXES: Tuple[str, ...] = (
    "bin/",
    "tools/",
    "skills/",
    "templates/",
    ".agent/skills/",
    "examples/playwright-crm-suite/",
)

# All profiles use decimal MB. Their artifact and runtime path policies differ.
_MB = 1_000_000
_MAX_TARBALL_BYTES = 5 * _MB
_MAX_UNPACKED_BYTES = 20 * _MB
_MAX_FILES = 1_200

BUDGET_PROFILES: Dict[str, PackageBudgetConfig] = {
    "p0": PackageBudgetConfig(
        profile="p0",
        max_tarball_bytes=_MAX_TARBALL_BYTES,
        max_unpacked_bytes=_MAX_UNPACKED_BYTES,
        max_file_count=_MAX_FILES,
        forbidden_substrings=("node_modules/", "playwright-report/", "test-results/", "__pycache__/", ".DS_Store"),
        required_prefixes=("bin/", "tools/", "skills/"),
    ),
    "p1": PackageBudgetConfig(
        profile="p1",
        max_tarball_bytes=_MAX_TARBALL_BYTES,
        max_unpacked_bytes=_MAX_UNPACKED_BYTES,
        max_file_count=_MAX_FILES,
        forbidden_substrings=DEFAULT_FORBIDDEN_SUBSTRINGS,
        required_prefixes=DEFAULT_REQUIRED_PREFIXES,
    ),
    "p2": PackageBudgetConfig(
        profile="p2",
        max_tarball_bytes=_MAX_TARBALL_BYTES,
        max_unpacked_bytes=_MAX_UNPACKED_BYTES,
        max_file_count=_MAX_FILES,
        forbidden_substrings=DEFAULT_FORBIDDEN_SUBSTRINGS + (
            "tools/catalogs/",
            "tools/hub/",
        ),
        required_prefixes=DEFAULT_REQUIRED_PREFIXES,
    ),
}

DEFAULT_CORE_COMMANDS: Tuple[str, ...] = (
    "setup",
    "lint",
    "fix",
    "doctor",
    "verify",
    "new",
    "skills",
    "solo",
    "review",
    "super-plan",
)

CORE_ENTRYPOINT_FILES: Tuple[str, ...] = (
    "tools/core/cli.py",
    "tools/core/setup_project.py",
    "tools/core/scaffold.py",
    "tools/core/verify_all.py",
    "tools/lint/infer_linter.py",
    "tools/core/skill_profiles.py",
    "tools/core/skill_router.py",
    "tools/orchestration/solo_runner.py",
    "tools/orchestration/plan_review_auditor.py",
    "tools/design/super_plan_engine.py",
)

CORE_RUNTIME_SUBPROCESS_ENTRIES: Tuple[str, ...] = (
    "tools/core/cli.py",
    "tools/core/debug_crumbs.py",
    "tools/core/session_snapshot.py",
    "tools/hub/sync_schemas.py",
    "tools/design/mechanical_ui_gate.py",
    "tools/lint/lint_ai_docs.py",
    "tools/lint/skill_collision_guard.py",
    "tools/lint/validate_skills_schema.py",
    "tools/report/github_pr_annotator.py",
    "tools/report/sarif_exporter.py",
    "tools/security/cvss_calculator.py",
)

# Research harnesses and prompt optimizers are opt-in (ADR-0070). Shared
# dependencies imported by core entrypoints always promote to "core".
EXPERIMENTAL_TOOL_MODULES: FrozenSet[str] = frozenset({
    "tools/ai/agent_aut_harness.py",
    "tools/ai/textgrad_optimizer.py",
    "tools/context/benchmark_swarm_context.py",
    "tools/context/distill_corpus_benchmark.py",
    "tools/context/paired_provider_benchmark.py",
    "tools/heal/assertion_optimizer.py",
    "tools/lint/benchmark_decontaminator.py",
    "tools/lint/mipro_assertion_tuner.py",
    "tools/orchestration/browsergym_eval.py",
    "tools/orchestration/synapse_qa_bench.py",
    "tools/orchestration/typed_prompt_signatures.py",
})


def inspect_npm_pack_payload(
    repo_root: Path,
    timeout_seconds: float = 30.0,
) -> Tuple[str, str, int, int, List[TarballFileEntry]]:
    """Executes `npm pack --dry-run --json` in repo_root without mutating workspace files."""
    if not repo_root.is_dir():
        raise RuntimeError(f"Repository root directory does not exist: {repo_root}")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")

    npm_bin = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm_bin:
        raise RuntimeError("npm executable not found on PATH")

    try:
        proc = subprocess.run(
            [npm_bin, "pack", "--dry-run", "--json"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"Failed executing npm pack --dry-run --json: {exc}") from exc

    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"npm pack --dry-run --json failed (exit {proc.returncode}): {detail}")

    try:
        parsed = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Malformed JSON from npm pack --dry-run --json: {exc}") from exc

    if not isinstance(parsed, list) or not parsed or not isinstance(parsed[0], dict):
        raise RuntimeError("Unexpected JSON payload structure from npm pack --dry-run --json")

    record = parsed[0]
    package_name = str(record.get("name") or "")
    version = str(record.get("version") or "")
    tarball_bytes = int(record.get("size") or 0)
    unpacked_bytes = int(record.get("unpackedSize") or 0)
    raw_files = record.get("files")
    if not isinstance(raw_files, list):
        raise RuntimeError("Missing 'files' array in npm pack JSON payload")

    entries: List[TarballFileEntry] = []
    for item in raw_files:
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            norm_path = item["path"].replace("\\", "/")
            entries.append(TarballFileEntry(path=norm_path, size_bytes=int(item.get("size") or 0)))

    return package_name, version, tarball_bytes, unpacked_bytes, entries


def evaluate_package_budget(
    package_name: str,
    version: str,
    tarball_bytes: int,
    unpacked_bytes: int,
    entries: Sequence[TarballFileEntry],
    budget: PackageBudgetConfig,
) -> TarballInspectionReport:
    """Evaluates packed tarball metrics and file list against size ceilings, forbidden paths, and required prefixes."""
    if not package_name or not package_name.strip():
        raise ValueError("package_name must be a non-empty string")
    if budget.max_tarball_bytes <= 0 or budget.max_unpacked_bytes <= 0 or budget.max_file_count <= 0:
        raise ValueError("Budget thresholds (max_tarball_bytes, max_unpacked_bytes, max_file_count) must be positive")

    violations: List[str] = []
    top_dir_bytes: Dict[str, int] = {}
    forbidden_matches: List[str] = []
    normalized_paths: List[str] = []

    for entry in entries:
        norm = entry.path.replace("\\", "/")
        normalized_paths.append(norm)
        top = norm.split("/", 1)[0] if "/" in norm else "<root>"
        top_dir_bytes[top] = top_dir_bytes.get(top, 0) + entry.size_bytes
        if any(token in norm and not (token == "tools/hub/" and norm in CLIENT_HUB_FILES)
               for token in budget.forbidden_substrings):
            forbidden_matches.append(norm)

    file_count = len(entries)
    if file_count == 0:
        violations.append("Packed archive file list is empty (fail-closed)")
    if tarball_bytes <= 0:
        violations.append(f"tarball_bytes must be positive, got {tarball_bytes}")
    if unpacked_bytes <= 0:
        violations.append(f"unpacked_bytes must be positive, got {unpacked_bytes}")
    if tarball_bytes > budget.max_tarball_bytes:
        violations.append(
            f"tarball_bytes {tarball_bytes} exceeds {budget.profile} budget {budget.max_tarball_bytes}"
        )
    if unpacked_bytes > budget.max_unpacked_bytes:
        violations.append(
            f"unpacked_bytes {unpacked_bytes} exceeds {budget.profile} budget {budget.max_unpacked_bytes}"
        )
    if file_count > budget.max_file_count:
        violations.append(
            f"file_count {file_count} exceeds {budget.profile} budget {budget.max_file_count}"
        )
    if forbidden_matches:
        violations.append(
            f"Detected {len(forbidden_matches)} forbidden artifact path(s): {', '.join(forbidden_matches[:5])}"
        )

    missing_required = [
        prefix
        for prefix in budget.required_prefixes
        if not any(path.startswith(prefix) for path in normalized_paths)
    ]
    if missing_required:
        violations.append(f"Missing required runtime prefixes: {', '.join(missing_required)}")

    sorted_top_dirs = dict(sorted(top_dir_bytes.items(), key=lambda kv: (-kv[1], kv[0])))
    return TarballInspectionReport(
        package_name=package_name,
        version=version,
        tarball_bytes=tarball_bytes,
        unpacked_bytes=unpacked_bytes,
        file_count=file_count,
        top_dir_bytes=sorted_top_dirs,
        forbidden_matches=tuple(sorted(forbidden_matches)),
        missing_required_prefixes=tuple(missing_required),
        passed=(len(violations) == 0),
        violations=tuple(violations),
    )


def _import_names(source: Path, package: str) -> Set[str]:
    """Collect module names, including relative imports and literal import_module calls."""
    from importlib.util import resolve_name

    tree = ast.parse(source.read_bytes(), filename=str(source))
    names: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(item.name for item in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            names.add(base)
            names.update(f"{base}.{item.name}" for item in node.names)
        if isinstance(node, ast.Call) and node.args:
            fn = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
            arg = node.args[0]
            if fn in ("import_module", "__import__") and isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                names.add(arg.value)
    return names


def _module_index(paths: Sequence[str]) -> Dict[str, str]:
    """Support domain, shorthand and legacy bare imports using the same physical files."""
    domain_dirs = {p.split("/", 2)[1] for p in paths if p.startswith("tools/") and p.count("/") >= 2}
    index: Dict[str, str] = {}
    for path in paths:
        module = path[:-3].replace("/", ".").removesuffix(".__init__")
        index[module] = path
        index[module.removeprefix("tools.")] = path
        if not path.endswith("/__init__.py"):
            stem = Path(path).stem
            if stem not in domain_dirs:
                index.setdefault(stem, path)
                index.setdefault("tools." + stem, path)
    return index


def audit_runtime_boundary(
    repo_root: Path,
    core_commands: Optional[Sequence[str]] = None,
    *, entrypoints: Optional[Sequence[str]] = None,
) -> RuntimeBoundaryAuditReport:
    """Computes static AST import closure of core CLI commands to produce the P2 core-vs-extras tools boundary manifest."""
    traced = tuple(core_commands) if core_commands else DEFAULT_CORE_COMMANDS
    tools_dir = repo_root / "tools"
    all_tool_files: Dict[str, int] = {}
    if tools_dir.is_dir():
        for py_file in sorted(tools_dir.rglob("*.py")):
            if "__pycache__" in py_file.parts:
                continue
            rel = py_file.relative_to(repo_root).as_posix()
            all_tool_files[rel] = py_file.stat().st_size

    seeds = CORE_ENTRYPOINT_FILES if entrypoints is None else entrypoints
    if entrypoints is not None:
        missing = set(seeds).difference(all_tool_files)
        if missing:
            raise FileNotFoundError(f"Missing runtime entrypoints: {sorted(missing)}")
    modules = _module_index(list(all_tool_files))
    visited = set(seeds).intersection(all_tool_files)
    queue = deque(sorted(visited))
    while queue:
        current = queue.popleft()
        package = current.rsplit("/", 1)[0].replace("/", ".")
        names = _import_names(repo_root / current, package)
        names.add(package)
        for name in names:
            dep = modules.get(name)
            if dep and dep not in visited:
                visited.add(dep)
                queue.append(dep)

    core_modules = tuple(sorted(visited))
    non_core_modules = tuple(sorted(m for m in all_tool_files if m not in visited))
    core_bytes = sum(all_tool_files[m] for m in core_modules)
    non_core_bytes = sum(all_tool_files[m] for m in non_core_modules)
    non_tools_runtime_overhead_bytes = 1_750_000
    estimated_p2_unpacked_bytes = core_bytes + non_tools_runtime_overhead_bytes

    return RuntimeBoundaryAuditReport(
        traced_commands=traced,
        core_tool_modules=core_modules,
        non_core_tool_modules=non_core_modules,
        non_core_bytes=non_core_bytes,
        estimated_p2_unpacked_bytes=estimated_p2_unpacked_bytes,
    )


def _read_core_profile_cli_scripts(profile_path: Path) -> Set[str]:
    """Extracts Python script paths from tools/TOOL_CORE_PROFILE.json if readable."""
    if not profile_path.is_file():
        return set()
    try:
        profile_data = json.loads(profile_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    cli_entries = profile_data.get("categories", {}).get("cli", {}) if isinstance(profile_data, dict) else {}
    if not isinstance(cli_entries, dict):
        return set()
    scripts: Set[str] = set()
    for cmd in cli_entries:
        parts = str(cmd).split()
        if len(parts) >= 2 and parts[1].endswith(".py"):
            scripts.add(parts[1].replace("\\", "/"))
    return scripts


def _default_core_profile_seeds(tools_dir: Path, modules: Set[str]) -> List[str]:
    """Collects default ADR-0070 core seed modules restricted to files present in modules."""
    seeds: Set[str] = set(CORE_ENTRYPOINT_FILES) | set(CORE_RUNTIME_SUBPROCESS_ENTRIES)
    seeds.update(p for p in modules if p.endswith("/__init__.py"))
    seeds.update(_read_core_profile_cli_scripts(tools_dir / "TOOL_CORE_PROFILE.json"))
    if tools_dir.resolve() == Path(__file__).resolve().parent.parent:
        try:
            import tools as tools_pkg

            merged = getattr(tools_pkg, "_MERGED_IMPORTS", {})
            if isinstance(merged, dict):
                seeds.update(str(name).replace(".", "/") + ".py" for name in merged.values())
        except ImportError:
            return sorted(seeds & modules)
    return sorted(seeds & modules)


def classify_tool_install_profiles(
    repo_root: Path,
    entrypoints: Optional[Sequence[str]] = None,
) -> Dict[str, str]:
    """Classifies every Python file under tools/ into ADR-0070 core/optional/experimental profiles."""
    tools_dir = repo_root / "tools"
    if not tools_dir.is_dir():
        return {}
    modules: Set[str] = {
        py_file.relative_to(repo_root).as_posix()
        for py_file in tools_dir.rglob("*.py")
        if "__pycache__" not in py_file.parts
    }
    if not modules:
        return {}

    seed_list = _default_core_profile_seeds(tools_dir, modules) if entrypoints is None else sorted(set(entrypoints))
    audit = audit_runtime_boundary(repo_root, entrypoints=seed_list)
    core_set = set(audit.core_tool_modules)
    return {
        mod: "core" if mod in core_set else ("experimental" if mod in EXPERIMENTAL_TOOL_MODULES else "optional")
        for mod in sorted(modules)
    }


def audit_package_negations(repo_root: Path) -> PackageNegationAuditReport:
    """Audits package.json `files` negations for stale targets, duplicates, and core-profile conflicts."""
    root = repo_root.resolve()
    pkg_path = root / "package.json"
    if not pkg_path.is_file():
        raise FileNotFoundError(f"package.json not found at {pkg_path}")

    pkg_data = json.loads(pkg_path.read_text(encoding="utf-8"))
    raw_files = pkg_data.get("files", [])
    if not isinstance(raw_files, list):
        raise ValueError("package.json 'files' must be a list.")

    negations = [entry for entry in raw_files if isinstance(entry, str) and entry.startswith("!")]
    seen: Set[str] = set()
    duplicates: List[str] = []
    stale: List[str] = []

    for entry in negations:
        if entry in seen and entry not in duplicates:
            duplicates.append(entry)
        seen.add(entry)
        rel_target = entry[1:]
        if "*" not in rel_target and not (root / rel_target).exists():
            stale.append(rel_target)

    core_targets: Set[str] = set()
    profile_path = root / "tools" / "TOOL_CORE_PROFILE.json"
    if profile_path.is_file():
        profile_data = json.loads(profile_path.read_text(encoding="utf-8"))
        cli_cmds = profile_data.get("categories", {}).get("cli", [])
        if isinstance(cli_cmds, list):
            for cmd in cli_cmds:
                parts = str(cmd).split()
                if len(parts) >= 2 and parts[1].endswith(".py"):
                    core_targets.add(parts[1].replace("\\", "/"))

    negated_exact = {entry[1:].replace("\\", "/") for entry in negations if "*" not in entry}
    conflicts = sorted(core_targets.intersection(negated_exact))

    passed = not stale and not duplicates and not conflicts
    return PackageNegationAuditReport(
        total_negations=len(negations),
        stale_negations=tuple(sorted(stale)),
        duplicate_negations=tuple(sorted(duplicates)),
        core_profile_conflicts=tuple(conflicts),
        passed=passed,
    )


def format_report_dict(
    report: TarballInspectionReport,
    boundary: Optional[RuntimeBoundaryAuditReport] = None,
) -> Dict[str, object]:
    """Serializes inspection and optional P2 boundary audit reports to a JSON-ready dictionary."""
    payload: Dict[str, object] = {
        "package_name": report.package_name,
        "version": report.version,
        "tarball_bytes": report.tarball_bytes,
        "unpacked_bytes": report.unpacked_bytes,
        "file_count": report.file_count,
        "top_dir_bytes": report.top_dir_bytes,
        "forbidden_matches": list(report.forbidden_matches),
        "missing_required_prefixes": list(report.missing_required_prefixes),
        "passed": report.passed,
        "violations": list(report.violations),
    }
    if boundary is not None:
        payload["runtime_boundary_audit"] = {
            "traced_commands": list(boundary.traced_commands),
            "core_tool_modules_count": len(boundary.core_tool_modules),
            "non_core_tool_modules_count": len(boundary.non_core_tool_modules),
            "core_tool_modules": list(boundary.core_tool_modules),
            "non_core_bytes": boundary.non_core_bytes,
            "estimated_p2_unpacked_bytes": boundary.estimated_p2_unpacked_bytes,
        }
    return payload


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint for npm package budget verification and P2 runtime boundary auditing."""
    parser = argparse.ArgumentParser(
        prog="npm-package-budget-sentinel",
        description="Inspects npm pack dry-run payload against size ceilings and artifact hygiene budgets.",
    )
    parser.add_argument("--check", action="store_true", help="Enforce budget gate (exit 1 on failure)")
    parser.add_argument(
        "--profile",
        choices=sorted(BUDGET_PROFILES.keys()),
        default="p2",
        help="Ratchet budget profile to enforce (default: p2)",
    )
    parser.add_argument(
        "--repo-root",
        default=_REPO_ROOT,
        help="Repository root containing package.json (default: current hub root)",
    )
    parser.add_argument(
        "--audit-runtime-boundary",
        action="store_true",
        help="Include static AST core-vs-non-core tools import boundary audit for P2 planning",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit structured JSON output")
    args = parser.parse_args(list(argv) if argv is not None else None)

    repo_root = Path(args.repo_root).resolve()
    budget = BUDGET_PROFILES[args.profile]
    try:
        pkg_name, version, tar_bytes, unpacked_bytes, entries = inspect_npm_pack_payload(repo_root)
        report = evaluate_package_budget(pkg_name, version, tar_bytes, unpacked_bytes, entries, budget)
        boundary = audit_runtime_boundary(repo_root) if args.audit_runtime_boundary else None
    except (RuntimeError, ValueError) as exc:
        err_out: Dict[str, object] = {"passed": False, "error": str(exc), "profile": args.profile}
        if args.as_json:
            print(json.dumps(err_out, indent=2))
        else:
            print(f"[FAIL] npm package budget sentinel error: {exc}", file=sys.stderr)
        return 1

    output = format_report_dict(report, boundary=boundary)
    if args.as_json:
        print(json.dumps(output, indent=2))
    else:
        status_label = "PASS" if report.passed else "FAIL"
        print(
            f"[{status_label}] {report.package_name}@{report.version} ({budget.profile}): "
            f"tarball={report.tarball_bytes:,} B | unpacked={report.unpacked_bytes:,} B | files={report.file_count}"
        )
        for violation in report.violations:
            print(f"  - VIOLATION: {violation}")
        if boundary is not None:
            print(
                f"  [P2 BOUNDARY] core={len(boundary.core_tool_modules)} modules | "
                f"non_core={len(boundary.non_core_tool_modules)} modules ({boundary.non_core_bytes:,} B) | "
                f"est_p2_unpacked={boundary.estimated_p2_unpacked_bytes:,} B"
            )

    if args.check and not report.passed:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
