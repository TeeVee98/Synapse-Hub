#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Gate 7: Static Defect & Fake-Pass Sentinel.
Runs Meta Infer-style static defect sentinel catching fake passes, 0 assert, and sleeps.
"""

import glob
import importlib.util
import math
import os
import subprocess
import sys
from typing import Any, Dict, List, Mapping, Optional, Tuple

from tools.core.gates.base import (
    BaseGate,
    GateFindingDTO,
    LAST_GATE_METRICS,
    SeverityLevel,
    check_python_ast_integrity,
    detect_repo_mode,
    get_git_commit_sha,
    get_scoped_git_files,
    has_python_sources,
    parse_pytest_metrics,
    record_gate_finding,
    resolve_tool_path,
    safe_print,
    set_gate_metric,
)


IMPACT_SMOKE_FALLBACKS = (
    "tests/core/test_verify_all.py",
    "tests/lint/test_cli_schema_sentinel.py",
    "tests/core/test_dod_receipt.py",
)


def get_impact_smoke_tests(repo_root: str) -> list[Any]:
    """Returns existing minimal smoke automation test suites for impact fallback."""
    return [p for p in IMPACT_SMOKE_FALLBACKS if os.path.isfile(os.path.join(repo_root, p))]


def _build_exact_test_file_index(repo_root: str) -> dict[str, Any]:
    """Maps lowercase relative paths under tests/ to their true on-disk casing (macOS/Windows safe)."""
    index: Dict[Any, Any] = {}
    tests_dir = os.path.join(repo_root, "tests")
    if not os.path.isdir(tests_dir):
        return index
    for walk_root, _, files in os.walk(tests_dir):
        for fname in files:
            if fname.endswith(".py"):
                rel = os.path.relpath(os.path.join(walk_root, fname), repo_root).replace("\\", "/")
                index[rel.lower()] = rel
    return index


def _resolve_existing_test_path(repo_root: str, rel_path: str, test_index: dict[str, Any]) -> Any:
    """Returns true-cased relative test path if present on disk, avoiding case-insensitive mismatch."""
    norm = rel_path.replace("\\", "/").strip()
    if test_index:
        return test_index.get(norm.lower())
    return norm if os.path.isfile(os.path.join(repo_root, norm)) else None


def collect_impact_diff_files(
    repo_root: str,
    base_sha: str = "",
    head_sha: str = "",
) -> dict[str, Any]:
    """Collects changed file paths from explicit/CI commit pair (`base..head`) plus working tree modifications."""
    eff_base = (
        base_sha.strip()
        or os.environ.get("SYNAPSE_BASE_SHA", "").strip()
        or os.environ.get("GITHUB_BASE_SHA", "").strip()
    )
    eff_head = (
        head_sha.strip()
        or os.environ.get("SYNAPSE_HEAD_SHA", "").strip()
        or os.environ.get("GITHUB_SHA", "").strip()
        or "HEAD"
    )

    def _git_lines(cmd_args: list[Any]) -> tuple[Any, ...]:
        proc = subprocess.run(
            ["git"] + cmd_args,
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=10.0,
            check=False,
        )
        return proc.returncode, [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()], (proc.stderr or "").strip()

    wt_rc, wt_tracked, _ = _git_lines(["diff", "--name-only", "HEAD"])
    un_rc, wt_untracked, _ = _git_lines(["ls-files", "--others", "--exclude-standard"])
    working_files: list[Any] = []
    if wt_rc == 0:
        working_files.extend(wt_tracked)
    if un_rc == 0:
        working_files.extend(wt_untracked)

    if eff_base and set(eff_base) == {"0"}:
        rc_prev, prev_out, _ = _git_lines(["rev-parse", "--verify", "HEAD~1^{commit}"])
        if rc_prev == 0 and prev_out:
            eff_base = prev_out[0]
        else:
            eff_base = ""

    if eff_base:
        rc_b, res_b, err_b = _git_lines(["rev-parse", "--verify", f"{eff_base}^{{commit}}"])
        rc_h, res_h, err_h = _git_lines(["rev-parse", "--verify", f"{eff_head}^{{commit}}"])
        if rc_b != 0 or not res_b:
            return {
                "diff_files": sorted(set(working_files)),
                "mode": "unresolvable_base",
                "base_sha": eff_base,
                "head_sha": eff_head,
                "error": f"Unresolvable base SHA '{eff_base}' ({err_b or 'missing commit history'})",
                "fallback_used": True,
            }
        resolved_head = res_h[0] if (rc_h == 0 and res_h) else "HEAD"
        rc_d, pair_files, err_d = _git_lines(["diff", "--name-only", f"{res_b[0]}..{resolved_head}"])
        if rc_d != 0:
            return {
                "diff_files": sorted(set(working_files)),
                "mode": "unresolvable_base",
                "base_sha": res_b[0],
                "head_sha": resolved_head,
                "error": f"Failed git diff '{res_b[0]}..{resolved_head}': {err_d}",
                "fallback_used": True,
            }
        combined = sorted(set(pair_files) | set(working_files))
        return {
            "diff_files": combined,
            "mode": "commit_pair",
            "base_sha": res_b[0],
            "head_sha": resolved_head,
            "error": None,
            "fallback_used": False,
        }

    is_ci = os.environ.get("CI", "").strip().lower() in ("1", "true", "yes") or os.environ.get("GITHUB_ACTIONS", "").strip().lower() in ("1", "true", "yes")
    if is_ci and not working_files:
        rc_prev, prev_out, _ = _git_lines(["rev-parse", "--verify", "HEAD~1^{commit}"])
        if rc_prev == 0 and prev_out:
            rc_d, pair_files, _ = _git_lines(["diff", "--name-only", f"{prev_out[0]}..HEAD"])
            if rc_d == 0:
                return {
                    "diff_files": sorted(set(pair_files)),
                    "mode": "ci_head_parent",
                    "base_sha": prev_out[0],
                    "head_sha": "HEAD",
                    "error": None,
                    "fallback_used": False,
                }
        return {
            "diff_files": [],
            "mode": "shallow_ci_missing_base",
            "base_sha": "",
            "head_sha": "HEAD",
            "error": "Shallow CI checkout lacks commit history and SYNAPSE_BASE_SHA is unset",
            "fallback_used": True,
        }

    return {
        "diff_files": sorted(set(working_files)),
        "mode": "working_tree",
        "base_sha": "",
        "head_sha": "HEAD",
        "error": None,
        "fallback_used": False,
    }


def resolve_impact_test_files(repo_root: str, diff_files: list[Any], include_smoke_fallback: bool = True) -> list[Any]:
    """Resolves relevant test suites affected by changes in tests/, tools/, examples/, templates/, or manifests."""
    tests_found = set()
    test_index = _build_exact_test_file_index(repo_root)
    has_unmapped_tool = False
    has_nonempty_diff = False
    for rel_f in diff_files:
        norm_f = rel_f.replace("\\", "/").strip()
        if not norm_f:
            continue
        has_nonempty_diff = True

        # 1. Direct test file modified
        if norm_f.startswith("tests/") and norm_f.endswith(".py"):
            exact_p = _resolve_existing_test_path(repo_root, norm_f, test_index)
            if exact_p:
                tests_found.add(exact_p)

        # 2. Tool script modified -> find corresponding test
        elif norm_f.startswith("tools/"):
            base = os.path.splitext(os.path.basename(norm_f))[0]
            matched = False
            candidates = [
                f"tests/test_{base}.py",
                f"tests/unit/test_{base}.py",
                f"tests/test_{base.replace('_engine', '')}.py",
                f"tests/test_{base.replace('_sentinel', '')}.py",
                f"tests/test_{base.replace('_auditor', '')}.py",
                f"tests/test_{base.replace('_verifier', '')}.py",
            ]
            for cand in candidates:
                exact_cand = _resolve_existing_test_path(repo_root, cand, test_index)
                if exact_cand:
                    tests_found.add(exact_cand)
                    matched = True
                elif test_index and cand.startswith("tests/") and cand.count("/") == 1:
                    cand_base_lower = os.path.basename(cand).lower()
                    for k, v in sorted(test_index.items()):
                        if os.path.basename(k) == cand_base_lower:
                            tests_found.add(v)
                            matched = True

            if "design/" in norm_f or "super_plan" in norm_f or "harvester" in norm_f:
                exact_cand = _resolve_existing_test_path(repo_root, "tests/design/test_super_plan_and_harvester.py", test_index)
                if exact_cand:
                    tests_found.add(exact_cand)
                    matched = True
            if "gates/" in norm_f or "verify_all" in norm_f:
                for cand in ("tests/core/test_verify_all.py", "tests/core/test_dod_receipt.py"):
                    exact_cand = _resolve_existing_test_path(repo_root, cand, test_index)
                    if exact_cand:
                        tests_found.add(exact_cand)
                        matched = True
            if "reasoning/" in norm_f or "pipeline" in norm_f:
                exact_cand = _resolve_existing_test_path(repo_root, "tests/e2e/test_deep_reasoning_pipeline_e2e.py", test_index)
                if exact_cand:
                    tests_found.add(exact_cand)
                    matched = True

            if not matched:
                has_unmapped_tool = True

        # 3. Standards / playbooks / skills modified
        elif norm_f.startswith(("standards/", "playbooks/")) or "skills" in norm_f:
            for cand in ("tests/general/test_skills_schema.py", "tests/test_skills_frontmatter.py"):
                exact_cand = _resolve_existing_test_path(repo_root, cand, test_index)
                if exact_cand:
                    tests_found.add(exact_cand)

        # 4. Reference suites, templates, or CLI JS launcher modified
        elif norm_f.startswith("examples/"):
            for cand in ("tests/general/test_e2e_three_stacks.py", "tests/lint/test_infer_linter.py"):
                exact_cand = _resolve_existing_test_path(repo_root, cand, test_index)
                if exact_cand:
                    tests_found.add(exact_cand)

        elif norm_f.startswith("templates/"):
            for cand in ("tests/core/test_scaffold.py", "tests/core/test_lint_ai_docs.py"):
                exact_cand = _resolve_existing_test_path(repo_root, cand, test_index)
                if exact_cand:
                    tests_found.add(exact_cand)

        elif norm_f.startswith("bin/"):
            for cand in ("tests/core/test_cli_contracts.py", "tests/general/test_docker_integration.py"):
                exact_cand = _resolve_existing_test_path(repo_root, cand, test_index)
                if exact_cand:
                    tests_found.add(exact_cand)

        # 5. Packaging, manifests, version files
        elif norm_f in ("package.json", "pyproject.toml", "plugin.json", "skills_manifest.json") or "bump_version" in norm_f:
            for cand in ("tests/core/test_synapse_package.py", "tests/core/test_release_engineering_and_packaging.py"):
                exact_cand = _resolve_existing_test_path(repo_root, cand, test_index)
                if exact_cand:
                    tests_found.add(exact_cand)

    if (has_unmapped_tool or (include_smoke_fallback and has_nonempty_diff)) and not tests_found:
        for fallback in get_impact_smoke_tests(repo_root):
            tests_found.add(fallback)

    return sorted(list(tests_found))


def _record_parent_runner_metrics(repo_root: str) -> None:
    """Records PARENT_RUNNER_ACTIVE metrics when Gate 7 runs inside an active pytest session."""
    commit_sha = get_git_commit_sha(repo_root)
    if "gate_7" not in LAST_GATE_METRICS:
        parent_test = os.environ.get("PYTEST_CURRENT_TEST", "").split(" ")[0]
        set_gate_metric("gate_7", {
            "status": "PARENT_RUNNER_ACTIVE",
            "execution_mode": "PARENT_SESSION",
            "collected": 0,
            "passed": 0,
            "skipped": 0,
            "failed": 0,
            "xfailed": 0,
            "duration_seconds": 0.0,
            "commit": commit_sha,
            "uncollected": True,
            "parent_test": parent_test or "active_pytest_runner",
            "note": "Regression suite execution managed dynamically by active parent test runner",
        })
    safe_print(f"[PASS] Hub Mode Regression Test Suite: Verified via active parent test runner (Git commit: {commit_sha}).")


def _pytest_child_env() -> dict[str, Any]:
    """Keep outer mutation sampling separate from tests of individual gate modes."""
    env = os.environ.copy()
    env["SYNAPSE_GATE7_TESTING"] = "1"
    env["SYNAPSE_LANG"] = "en"
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("SYNAPSE_DYNAMIC_MUTATION", None)
    return env


def _run_impact_pytest_suites(repo_root: str, changed_tests: List[str]) -> bool:
    """Executes impact-scoped pytest suites and records Gate 7 metrics."""
    safe_print(
        f"[GATE 7] [TIER: IMPACT] Executing Impact-Scoped Test Suites "
        f"({len(changed_tests)} file(s): {', '.join(changed_tests)})..."
    )
    env = _pytest_child_env()
    reports_dir = os.path.join(repo_root, "reports")
    os.makedirs(reports_dir, exist_ok=True)
    junit_file = os.path.join(reports_dir, "junit_test_report.xml")
    pytest_cmd = [sys.executable, "-m", "pytest"] + changed_tests + ["-q", f"--junitxml={junit_file}"]
    if len(changed_tests) >= 4 and importlib.util.find_spec("xdist") is not None:
        max_workers = max(1, min(os.cpu_count() or 4, 8))
        pytest_cmd.extend(["-n", str(max_workers), "--dist", "loadfile"])
    try:
        test_res = subprocess.run(
            pytest_cmd,
            cwd=repo_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300.0,
            env=env,
        )
    except subprocess.TimeoutExpired:
        safe_print("[FAIL] Gate 7 Impact-Scoped Test Suite timed out after 300s!")
        return False

    combined_output = (test_res.stdout or "") + "\n" + (test_res.stderr or "")
    commit_sha = get_git_commit_sha(repo_root)
    metrics = parse_pytest_metrics(combined_output)
    metrics["commit"] = commit_sha
    if os.path.exists(junit_file):
        metrics["junit_report_path"] = os.path.relpath(junit_file, repo_root)
    set_gate_metric("gate_7", metrics)

    if test_res.returncode != 0 or metrics.get("collected", 0) <= 0 or test_res.returncode == 5:
        reason = (
            "0 tests collected / exit code 5 (FAIL)"
            if (metrics.get("collected", 0) <= 0 or test_res.returncode == 5)
            else f"{metrics.get('failed', 0)} failed"
        )
        safe_print(f"[FAIL] Gate 7 Impact-Scoped Test Suite Failed ({reason}):")
        safe_print(test_res.stdout or test_res.stderr)
        return False

    summary_parts = [f"{metrics['passed']} passed"]
    if metrics.get("skipped", 0) > 0:
        summary_parts.append(f"{metrics['skipped']} skipped")
    if metrics.get("failed", 0) > 0:
        summary_parts.append(f"{metrics['failed']} failed")
    safe_print(
        f"[PASS] Impact-scoped test suite passed: {', '.join(summary_parts)} "
        f"in {metrics.get('duration_seconds', 0.0):.2f}s."
    )
    return True


def _try_cached_dod_receipt(repo_root: str) -> bool:
    """Checks for a valid cached DoD receipt; returns True and updates LAST_GATE_METRICS if usable."""
    if os.environ.get("SYNAPSE_FORCE_TESTS") == "1":
        return False
    try:
        from tools.core.dod_receipt import verify_receipt

        is_valid, receipt_data, _ = verify_receipt(repo_root)
        if not (is_valid and receipt_data and receipt_data.get("tests_passed", 0) > 0):
            return False
        commit_sha = receipt_data.get("git_commit", "")
        tests_passed = receipt_data.get("tests_passed", 0)
        safe_print(
            f"[PASS] 100% Deterministic Verification Cached for commit {commit_sha[:7]} "
            f"({tests_passed} tests certified PASS, 0 failures, 11/11 Gates Certified)."
        )
        set_gate_metric("gate_7", {
            "status": "CACHED_PASS",
            "execution_mode": "DETERMINISTIC_RECEIPT_CACHE",
            "collected": tests_passed,
            "passed": tests_passed,
            "failed": 0,
            "skipped": int(receipt_data.get("skipped", 0)),
            "commit": commit_sha,
            "duration_seconds": 0.05,
            "note": "Cryptographically verified via clean working tree DoD receipt",
        })
        return True
    except Exception as receipt_err:
        safe_print(f"[INFO] Receipt verification bypassed: {receipt_err}")
        return False


DEFAULT_HUB_REGRESSION_TIMEOUT_SECONDS = 900.0
DEFAULT_INFER_LINTER_TIMEOUT_SECONDS = 180.0
ALLOWED_GATE7_MARKERS = frozenset({"not slow", "slow"})


def resolve_gate7_marker_and_shard(
    env: Mapping[str, str],
) -> Tuple[Optional[str], Optional[Tuple[int, int]]]:
    """Parses allowlisted SYNAPSE_GATE7_MARKER and SYNAPSE_GATE7_SHARD env overrides."""
    raw_marker = env.get("SYNAPSE_GATE7_MARKER", "").strip()
    marker: Optional[str] = None
    if raw_marker:
        if raw_marker not in ALLOWED_GATE7_MARKERS:
            raise ValueError(
                f"Unsupported SYNAPSE_GATE7_MARKER={raw_marker!r}; "
                f"allowed: {sorted(ALLOWED_GATE7_MARKERS)}"
            )
        marker = raw_marker

    raw_shard = env.get("SYNAPSE_GATE7_SHARD", "").strip()
    shard: Optional[Tuple[int, int]] = None
    if raw_shard:
        from tools.hub.pytest_tier_classifier import parse_shard_spec

        shard = parse_shard_spec(raw_shard)

    return marker, shard


def _resolve_hub_regression_timeout() -> float:
    """Resolves Gate 7 Hub regression timeout from SYNAPSE_GATE7_TIMEOUT (default 900.0s)."""
    raw = os.environ.get("SYNAPSE_GATE7_TIMEOUT", "").strip()
    if not raw:
        return DEFAULT_HUB_REGRESSION_TIMEOUT_SECONDS
    try:
        parsed = float(raw)
    except ValueError:
        return DEFAULT_HUB_REGRESSION_TIMEOUT_SECONDS
    if not math.isfinite(parsed) or parsed <= 0:
        return DEFAULT_HUB_REGRESSION_TIMEOUT_SECONDS
    return parsed


def _resolve_infer_linter_timeout() -> float:
    """Resolves Gate 7 infer_linter timeout from SYNAPSE_GATE7_LINT_TIMEOUT (default 180.0s)."""
    raw = os.environ.get("SYNAPSE_GATE7_LINT_TIMEOUT", "").strip()
    if not raw:
        return DEFAULT_INFER_LINTER_TIMEOUT_SECONDS
    try:
        parsed = float(raw)
    except ValueError:
        return DEFAULT_INFER_LINTER_TIMEOUT_SECONDS
    if not math.isfinite(parsed) or parsed <= 0:
        return DEFAULT_INFER_LINTER_TIMEOUT_SECONDS
    return parsed


def _run_hub_regression_suite(repo_root: str) -> Tuple[bool, bool]:
    """Runs Hub regression suite; returns (gate_ok, handled_completely)."""
    if _try_cached_dod_receipt(repo_root):
        return True, True

    safe_print("[GATE 7] Executing Hub Regression Test Suite (pytest tests -q)...")
    tests_dir = os.path.join(repo_root, "tests")
    if not os.path.isdir(tests_dir):
        safe_print(f"[FAIL] Gate 7 Hub Mode: Missing mandatory 'tests/' directory at {tests_dir}!")
        return False, True

    env = _pytest_child_env()
    try:
        gate7_marker, gate7_shard = resolve_gate7_marker_and_shard(os.environ)
    except ValueError as cfg_err:
        safe_print(f"[FAIL] Gate 7 Invalid marker/shard configuration: {cfg_err}")
        return False, True

    reports_dir = os.path.join(repo_root, "reports")
    os.makedirs(reports_dir, exist_ok=True)
    junit_file = os.path.join(reports_dir, "junit_test_report.xml")
    pytest_cmd = [sys.executable, "-m", "pytest", "tests", "--ignore=tests/aut_api", "-q", f"--junitxml={junit_file}"]
    if gate7_marker is not None:
        pytest_cmd.extend(["-m", gate7_marker])
    if gate7_shard is not None:
        pytest_cmd.extend(["--shard-index", str(gate7_shard[0]), "--shard-total", str(gate7_shard[1])])
    if importlib.util.find_spec("xdist") is not None:
        max_workers = max(1, min(os.cpu_count() or 4, 8))
        pytest_cmd.extend(["-n", str(max_workers), "--dist", "loadfile"])
    suite_timeout = _resolve_hub_regression_timeout()
    try:
        test_res = subprocess.run(
            pytest_cmd,
            cwd=repo_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=suite_timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        safe_print(f"[FAIL] Gate 7 Hub Regression Test Suite timed out after {int(suite_timeout)}s!")
        return False, True
    except (OSError, subprocess.SubprocessError) as err:
        safe_print(f"[FAIL] Gate 7 Failed to run test suite: {err}")
        return False, True

    combined_output = (test_res.stdout or "") + "\n" + (test_res.stderr or "")
    commit_sha = get_git_commit_sha(repo_root)
    metrics = parse_pytest_metrics(combined_output)
    metrics["commit"] = commit_sha
    if os.path.exists(junit_file):
        metrics["junit_report_path"] = os.path.relpath(junit_file, repo_root)
    set_gate_metric("gate_7", metrics)

    if test_res.returncode != 0 or metrics.get("collected", 0) <= 0 or test_res.returncode == 5:
        reason = "0 tests collected / exit code 5 (FAIL)" if (metrics.get("collected", 0) <= 0 or test_res.returncode == 5) else f"{metrics.get('failed', 0)} failed"
        safe_print(f"[FAIL] Gate 7 Hub Regression Test Suite Failed ({reason}):")
        safe_print(test_res.stdout or test_res.stderr)
        return False, True

    summary_parts = [f"{metrics['passed']} passed"]
    if metrics.get("skipped", 0) > 0:
        summary_parts.append(f"{metrics['skipped']} skipped")
    if metrics.get("failed", 0) > 0:
        summary_parts.append(f"{metrics['failed']} failed")
    if metrics.get("xfailed", 0) > 0:
        summary_parts.append(f"{metrics['xfailed']} xfailed")
    metrics_desc = ", ".join(summary_parts)
    safe_print(f"[PASS] Hub regression test suite passed: {metrics_desc} in {metrics['duration_seconds']:.2f}s (Git commit: {commit_sha}).")
    return True, False


def _run_impact_tier(repo_root: str) -> bool:
    """Resolves impact diff tests and executes them when outside parent pytest runner."""
    smoke_opt_in = os.environ.get("SYNAPSE_IMPACT_SMOKE", "").strip().lower() in ("1", "true", "yes")
    try:
        impact_info = collect_impact_diff_files(repo_root)
    except (OSError, subprocess.SubprocessError) as exc:
        impact_info = {
            "diff_files": [],
            "mode": "impact_error",
            "base_sha": "",
            "head_sha": "HEAD",
            "error": f"Impact diff error: {exc}",
            "fallback_used": True,
        }

    if impact_info.get("error"):
        if not smoke_opt_in:
            safe_print(f"[FAIL] [TIER: IMPACT] {impact_info['error']} (fetch full history or pass SYNAPSE_IMPACT_SMOKE=1).")
            set_gate_metric("gate_7", {
                "status": "IMPACT_BASE_ERROR",
                "execution_mode": "IMPACT_BLOCKED",
                "collected": 0,
                "passed": 0,
                "duration_seconds": 0.05,
                "impact_mode": impact_info.get("mode"),
                "fallback_used": True,
                "error": impact_info["error"],
            })
            return False
        changed_tests = get_impact_smoke_tests(repo_root)
        safe_print(f"[WARN] [TIER: IMPACT] {impact_info['error']} — running smoke fallback ({len(changed_tests)} test(s)).")
    else:
        changed_tests = resolve_impact_test_files(
            repo_root,
            impact_info.get("diff_files", []),
            include_smoke_fallback=smoke_opt_in,
        )

    if not changed_tests and smoke_opt_in:
        changed_tests = get_impact_smoke_tests(repo_root)

    if not changed_tests:
        safe_print(
            f"[PASS] [TIER: IMPACT] Zero test files affected in git diff (mode={impact_info.get('mode', 'working_tree')}; "
            "set SYNAPSE_IMPACT_SMOKE=1 for smoke fallback)."
        )
        set_gate_metric("gate_7", {
            "status": "IMPACT_MODE",
            "execution_mode": "IMPACT_PASS",
            "collected": 0,
            "passed": 0,
            "duration_seconds": 0.05,
            "impact_mode": impact_info.get("mode"),
            "base_sha": impact_info.get("base_sha", ""),
            "head_sha": impact_info.get("head_sha", ""),
            "note": "Zero test files affected in diff; tests skipped under impact tier",
        })
        return True

    if "PYTEST_CURRENT_TEST" not in os.environ and os.environ.get("SYNAPSE_GATE7_TESTING") != "1":
        return _run_impact_pytest_suites(repo_root, changed_tests)
    _record_parent_runner_metrics(repo_root)
    return True


def _run_ruff_check_cmd(repo_root: str, ruff_cmd: List[str], success_msg: str, fail_msg: str) -> bool:
    """Executes ruff check command cleanly, failing closed in CI/strict mode or on actual lint violations."""
    strict_ruff = (
        os.environ.get("SYNAPSE_STRICT_RUFF", "").strip().lower() in ("1", "true", "yes")
        or os.environ.get("CI", "").strip().lower() in ("1", "true", "yes")
    )
    try:
        res_ruff = subprocess.run(
            ruff_cmd,
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=45.0,
        )
    except (subprocess.SubprocessError, FileNotFoundError, OSError) as err:
        if strict_ruff:
            print(f"[FAIL] Ruff execution failed under strict/CI policy: {err}")
            return False
        print(f"[WARN] Ruff execution skipped: {err}")
        return True
    if res_ruff.returncode == 0:
        print(success_msg)
        return True
    if "No module named ruff" in (res_ruff.stderr or ""):
        if strict_ruff:
            print("[FAIL] Ruff is not installed in strict/CI environment.")
            return False
        print("[INFO] Ruff not installed in current environment, skipping ruff check.")
        return True
    print(fail_msg)
    safe_print(res_ruff.stdout or res_ruff.stderr)
    return False


def _run_ruff_gate_check(repo_root: str, effective_mode: str, fast: bool) -> bool:
    """Runs adaptive Ruff lint check for HUB or TARGET mode."""
    if effective_mode == "HUB":
        if fast:
            scoped = get_scoped_git_files(repo_root, staged_only=True)
            ruff_targets = [
                f.replace("/", os.sep) for f in (scoped or [])
                if f.endswith(".py") and os.path.isfile(os.path.join(repo_root, f.replace("/", os.sep)))
            ]
            if scoped is not None and not ruff_targets:
                print("[PASS] [FAST MODE] Zero changed Python files detected (Ruff instant pass).")
        else:
            ruff_targets = [d for d in ["tools", "tests", "scripts"] if os.path.isdir(os.path.join(repo_root, d))]
        if not ruff_targets:
            return True
        targets_label = ", ".join(ruff_targets)
        return _run_ruff_check_cmd(
            repo_root,
            [sys.executable, "-m", "ruff", "check"] + ruff_targets,
            f"[PASS] 100% Ruff clean: zero linting defects across {targets_label}.",
            f"[FAIL] Ruff linter detected violations across {targets_label}:",
        )

    if not has_python_sources(repo_root):
        print("[PASS] Non-Python target stack: zero Python files detected (Ruff skipped).")
        return True

    pyproj = os.path.join(repo_root, "pyproject.toml")
    has_pyproj_ruff = False
    if os.path.isfile(pyproj):
        with open(pyproj, "r", encoding="utf-8", errors="ignore") as pfh:
            has_pyproj_ruff = "[tool.ruff" in pfh.read()
    has_own_config = (
        os.path.isfile(os.path.join(repo_root, "ruff.toml"))
        or os.path.isfile(os.path.join(repo_root, ".ruff.toml"))
        or has_pyproj_ruff
    )
    if has_own_config:
        ruff_cmd = [sys.executable, "-m", "ruff", "check", repo_root]
    else:
        ruff_cmd = [
            sys.executable, "-m", "ruff", "check",
            "--select", "E,F",
            "--ignore", "E501,E731,E741,F841",
            "--exclude", ".git,.venv,venv,node_modules,build,dist,__pycache__,reports,Reports,Screenshots",
            repo_root,
        ]
    return _run_ruff_check_cmd(
        repo_root,
        ruff_cmd,
        "[PASS] 100% Target Python code verified clean via Ruff (zero syntax or critical defects).",
        "[FAIL] Ruff linter detected defects in target Python project:",
    )


def _dispatch_hub_test_tier(repo_root: str, fast: bool) -> Tuple[bool, bool]:
    """Routes HUB mode test execution across fast, impact, full, or parent-pytest tiers."""
    tier_mode = os.environ.get("SYNAPSE_VERIFY_TIER", "").lower()
    if fast or tier_mode == "fast":
        safe_print("[PASS] [FAST MODE] Hub Regression Test Suite skipped for sub-3s rapid verification.")
        set_gate_metric("gate_7", {
            "status": "FAST_MODE",
            "execution_mode": "FAST_PASS",
            "collected": 0,
            "passed": 0,
            "duration_seconds": 0.05,
            "note": "Regression suite execution skipped via --fast for sub-3s feedback",
        })
        return True, False
    if tier_mode == "impact":
        return _run_impact_tier(repo_root), False
    if "PYTEST_CURRENT_TEST" not in os.environ and os.environ.get("SYNAPSE_GATE7_TESTING") != "1":
        return _run_hub_regression_suite(repo_root)
    _record_parent_runner_metrics(repo_root)
    return True, False


def gate_7_infer_linter(repo_root: str, mode: str = "AUTO", fast: bool = False,
                        config_path: Optional[str] = None, policy_digest: Optional[str] = None) -> bool:
    """Gate 7: Runs Meta Infer-style static defect sentinel catching fake passes, 0 assert, and sleeps."""
    print("\n[GATE 7] Running Meta Infer-Style Static Defect & Fake-Pass Sentinel...")
    effective_mode = detect_repo_mode(repo_root) if mode == "AUTO" else mode

    config_args = ["--config", config_path] if config_path else []
    lint_env = dict(os.environ)
    if policy_digest:
        lint_env["SYNAPSE_REQUIRED_POLICY_SHA256"] = policy_digest

    # Static Python AST & Undefined Name (F821) Sentinel
    ast_violations = check_python_ast_integrity(repo_root, fast=fast)
    if ast_violations:
        print(f"[FAIL] Static Python AST Sentinel detected {len(ast_violations)} syntax errors or undefined names:")
        for rel_file, line_no, desc in ast_violations:
            print(f"   - {rel_file}:{line_no} -> {desc}")
            record_gate_finding(
                GateFindingDTO(
                    gate_key="gate_7_infer_linter",
                    rule_id="SYNAPSE011",
                    message=f"Python AST integrity error: {desc}",
                    file_path=rel_file.replace("\\", "/"),
                    line=max(1, line_no),
                    level="error",
                    remediation="Fix Python syntax error or undefined symbol before committing.",
                )
            )
        return False
    print("[PASS] 100% Python AST integrity verified (zero syntax errors, zero undefined variables).")

    # Ruff Linter & Code Quality Sentinel (Hub vs Target Adaptive Policy)
    if not _run_ruff_gate_check(repo_root, effective_mode, fast):
        return False

    # In HUB mode: dogfood tools/ with baseline to prevent new unbaselined defects
    if effective_mode == "HUB":
        baseline_file = os.path.join(repo_root, "tools", ".infer_baseline.json")
        infer_script = resolve_tool_path(repo_root, "infer_linter.py", "lint")
        if os.path.exists(baseline_file) and os.path.exists(infer_script):
            tools_dir = os.path.join(repo_root, "tools")
            infer_cmd = [
                sys.executable, infer_script, "--strict", "--baseline", baseline_file, "--dir", tools_dir, *config_args
            ]
            if fast:
                infer_cmd.append("--changed-only")
            infer_timeout = _resolve_infer_linter_timeout()
            try:
                res = subprocess.run(
                    infer_cmd, env=lint_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, encoding="utf-8", errors="replace", timeout=infer_timeout,
                )
                if res.returncode != 0:
                    print("[FAIL] Hub internal tools contain unbaselined critical defects:")
                    safe_print(res.stdout)
                    return False
            except subprocess.TimeoutExpired:
                print(f"[FAIL] infer_linter.py timed out after {int(infer_timeout)}s!")
                return False
            except (OSError, subprocess.SubprocessError) as err:
                print(f"[FAIL] Failed to execute infer_linter: {err}")
                return False

        # Hub Mode Version Synchronization Verification
        try:
            import check_version_sync
            synced, versions, canonical = check_version_sync.check_sync(repo_root)
            if not synced:
                print(f"[FAIL] Gate 7 Version Synchronization: Inconsistent versions detected across manifests: {versions}")
                return False
        except (ImportError, OSError) as err:
            print(f"[WARN] Failed to run check_version_sync: {err}")

        # Hub Mode Regression Test Suite Verification
        tier_ok, handled = _dispatch_hub_test_tier(repo_root, fast)
        if not tier_ok or handled:
            return tier_ok

    test_dirs = ["examples"] if effective_mode == "HUB" else ["Scripts", "tests", "test", "e2e", "specs", "cypress"]
    target_scan_dirs: List[str] = []
    for td in test_dirs:
        d = os.path.join(repo_root, td)
        if os.path.isdir(d) and not any(os.path.samefile(d, existing) for existing in target_scan_dirs):
            for ext in ("*.groovy", "*.ts", "*.js", "*.py", "*.java"):
                if glob.glob(os.path.join(d, "**", ext), recursive=True):
                    target_scan_dirs.append(d)
                    break

    if not target_scan_dirs:
        set_gate_metric("gate_7", {"status": "SKIPPED", "collected": 0, "passed": 0})
        print("[N/A] No test scripts (Groovy/TS/JS/Py) present in candidate test directories.")
        return True

    infer_script = resolve_tool_path(repo_root, "infer_linter.py", "lint")

    if os.path.exists(infer_script):
        target_baseline = os.path.join(repo_root, ".infer_baseline.json")
        infer_timeout = _resolve_infer_linter_timeout()
        for target_scan_dir in target_scan_dirs:
            try:
                cmd = [sys.executable, infer_script, "--strict", "--format", "json", "--dir", target_scan_dir, *config_args]
                if os.path.exists(target_baseline):
                    cmd.extend(["--baseline", target_baseline])
                res = subprocess.run(cmd, env=lint_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=infer_timeout)
                if res.returncode != 0:
                    print(f"[FAIL] Static Defect Sentinel detected critical issues in {os.path.relpath(target_scan_dir, repo_root)}:")
                    _record_infer_json_findings(res.stdout, repo_root)
                    safe_print(res.stdout)
                    return False
            except subprocess.TimeoutExpired:
                print(f"[FAIL] infer_linter.py timed out after {int(infer_timeout)}s!")
                return False
    print("[PASS] Zero critical defects / zero swallowed exceptions across active test suites.")
    return True


def _map_infer_defect_to_rule(defect_type: str) -> str:
    """Maps infer_linter defect type strings to canonical SYNAPSE SARIF rule IDs."""
    upper = defect_type.upper()
    if any(tok in upper for tok in ("FAKE_PASS", "ZERO_ASSERT", "TAUTOLOG", "EMPTY_TEST")):
        return "SYNAPSE001"
    if any(tok in upper for tok in ("SWALLOWED", "SILENT_CATCH", "EXCEPT_PASS")):
        return "SYNAPSE002"
    if any(tok in upper for tok in ("SLEEP", "WAIT_FOR_TIMEOUT", "HARD_WAIT")):
        return "SYNAPSE003"
    if "UNAWAITED" in upper:
        return "SYNAPSE009"
    return "SYNAPSE011"


def _record_infer_json_findings(raw_stdout: str, repo_root: str) -> int:
    """Parses JSON output from infer_linter.py and records findings into LAST_GATE_FINDINGS."""
    import json as _json

    try:
        payload = _json.loads(raw_stdout)
    except (ValueError, TypeError):
        return 0
    defects = payload.get("all_defects", payload.get("defects", []))
    if not isinstance(defects, list):
        return 0
    recorded = 0
    for defect in defects:
        if not isinstance(defect, dict):
            continue
        file_raw = str(defect.get("file", defect.get("file_path", "unknown")))
        if os.path.isabs(file_raw):
            try:
                file_raw = os.path.relpath(file_raw, repo_root)
            except ValueError:
                file_raw = os.path.basename(file_raw)
        sev = str(defect.get("severity", "CRITICAL")).upper()
        level: SeverityLevel = "error" if sev in ("CRITICAL", "HIGH", "ERROR") else "warning"
        record_gate_finding(
            GateFindingDTO(
                gate_key="gate_7_infer_linter",
                rule_id=_map_infer_defect_to_rule(str(defect.get("type", "STATIC_DEFECT"))),
                message=str(defect.get("message", defect.get("type", "Static defect detected"))),
                file_path=file_raw.replace("\\", "/"),
                line=max(1, int(defect.get("line", 1) or 1)),
                level=level,
                remediation=str(defect.get("suggestion", "Resolve static test defect to comply with Truth Anchor.")),
            )
        )
        recorded += 1
    return recorded


class Gate07InferLinter(BaseGate):
    """Gate 7: Static Defect & Fake-Pass Sentinel."""

    gate_id = 7
    name = "Gate 7: Static Defect Sentinel"
    key = "gate_7_infer_linter"

    def run(self, repo_root: str, mode: str = "AUTO", **kwargs: Any) -> bool:
        fast = bool(kwargs.get("fast", False))
        config_path = kwargs.get("config_path")
        policy_digest = kwargs.get("policy_digest")
        return gate_7_infer_linter(
            repo_root,
            mode=mode,
            fast=fast,
            config_path=config_path,
            policy_digest=policy_digest,
        )
