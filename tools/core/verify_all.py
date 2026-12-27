#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Enterprise Multi-Project DoD Verifier (One Command Quality Gate Orchestrator)."""

import argparse
import concurrent.futures
from dataclasses import asdict, dataclass
from pathlib import Path
from datetime import datetime
import html as html_lib
import io
import json
import logging
import os
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.policy_pack import selected_policy
from tools.core.gates.base import (
    ACTIVE_CONFIG,
    GateExecutionContext,
    NON_STRICT_PASS_STATUSES,
    ScopedGitFilesCache,
    ThreadLocalStdoutProxy,
    clear_gate_findings,
    get_gate_findings_snapshot,
    set_thread_stdout,
)

from tools.core.gates import (
    ALL_GATES, BOM_EXTENSIONS, FORBIDDEN_PATH_PATTERNS, LAST_GATE_METRICS,
    MOJIBAKE_INDICATORS, PARALLEL_STATIC_GATE_KEYS, REPO_ROOT, SCRIPT_DIR,
    BaseGate, Gate01UTF8, Gate02Portability, Gate03CleanPOM, Gate04AIDocs,
    Gate05Blacklist, Gate06Credentials, Gate07InferLinter, Gate08Mutation,
    Gate09Collisions, Gate10PerfSLA, Gate11TokenReduction, GateResult,
    check_python_ast_integrity,
    detect_repo_mode, gate_0_author_integrity, gate_1_bom_check,
    gate_2_path_portability, gate_3_clean_pom, gate_4_ai_docs_lint,
    gate_5_cleanup_blacklist, gate_6_credential_security, gate_7_infer_linter,
    gate_8_micro_mutator, gate_9_skill_collision, gate_10_performance_sla,
    gate_11_token_reduction,
    get_git_commit_sha, get_scoped_git_files, has_python_sources,
    is_page_class_path, load_synapse_config, parse_pytest_metrics,
    parse_pytest_output, print_header, resolve_target_repo, resolve_tool_path,
    safe_print, verify_engine_preflight,
)

logger = logging.getLogger("synapse.verify_all")

__all__ = (
    "ALL_GATES", "BOM_EXTENSIONS", "FORBIDDEN_PATH_PATTERNS", "LAST_GATE_METRICS",
    "MOJIBAKE_INDICATORS", "PARALLEL_STATIC_GATE_KEYS", "REPO_ROOT", "SCRIPT_DIR",
    "BaseGate", "GateExecutionContext", "Gate01UTF8", "Gate02Portability", "Gate03CleanPOM", "Gate04AIDocs",
    "Gate05Blacklist", "Gate06Credentials", "Gate07InferLinter", "Gate08Mutation",
    "Gate09Collisions", "Gate10PerfSLA", "Gate11TokenReduction", "GateResult", "check_python_ast_integrity",
    "detect_repo_mode", "gate_0_author_integrity", "gate_1_bom_check",
    "gate_2_path_portability", "gate_3_clean_pom", "gate_4_ai_docs_lint",
    "gate_5_cleanup_blacklist", "gate_6_credential_security", "gate_7_infer_linter",
    "gate_8_micro_mutator", "gate_9_skill_collision", "gate_10_performance_sla",
    "gate_11_token_reduction",
    "get_git_commit_sha", "get_scoped_git_files", "has_python_sources",
    "is_page_class_path", "load_synapse_config", "parse_pytest_metrics",
    "parse_pytest_output", "print_header", "resolve_target_repo", "resolve_tool_path",
    "safe_print", "verify_engine_preflight", "format_gates_junit", "run_all_gates", "run_all_gates_detailed", "main",
    "ThreadSafeGateExecutionDTO", "execute_gate_isolated",
)


@dataclass(frozen=True)
class ThreadSafeGateExecutionDTO:
    """Isolated execution outcome for a single quality gate running inside a worker thread."""
    gate_key: str
    passed: bool
    captured_log: str
    duration_sec: float


def execute_gate_isolated(
    gate_key: str,
    gate_fn: Any,
    repo_root: str,
    mode: str,
    buffer: io.StringIO,
    gate_name: str = "",
) -> ThreadSafeGateExecutionDTO:
    """Executes a static DoD gate writing exclusively to a thread-local StringIO without mutating sys.stdout."""
    t0 = time.perf_counter()
    set_thread_stdout(buffer)
    try:
        passed = bool(gate_fn(repo_root, mode=mode))
    except Exception as exc:
        label = gate_name or gate_key
        buffer.write(f"\n[ERROR in {label}]: {exc}\n")
        passed = False
    finally:
        set_thread_stdout(None)
    return ThreadSafeGateExecutionDTO(
        gate_key=gate_key,
        passed=passed,
        captured_log=buffer.getvalue(),
        duration_sec=round(time.perf_counter() - t0, 4),
    )


def format_gates_junit(gate_results: List[Tuple[str, bool, str]], repo_root: str, gate_metrics: Optional[Dict[str, Any]] = None) -> str:
    """Formats 11 DoD Quality Gates result into JUnit XML testsuite."""
    metrics_map = gate_metrics if gate_metrics is not None else LAST_GATE_METRICS
    total, failures = len(gate_results), len([g for g in gate_results if not g[1]])
    skipped = sum(reason.startswith("SKIPPED") for _, _, reason in gate_results)
    lines = ['<?xml version="1.0" encoding="utf-8"?>', f'<testsuite name="synapse-quality-gates" tests="{total}" failures="{failures}" skipped="{skipped}" errors="0">']
    for name, success, reason in gate_results:
        cname, tname = "synapse.quality_gates", html_lib.escape(name.split(":")[0].strip().replace(" ", "_"), quote=True)
        g7 = metrics_map.get("gate_7", {}) if ("gate_7" in name.lower() or "static defect" in name.lower()) else None
        g8 = metrics_map.get("gate_8", {}) if ("gate_8" in name.lower() or "mutation" in name.lower() or "assertion" in name.lower()) else None
        g10 = metrics_map.get("gate_10", {}) if ("gate_10" in name.lower() or "performance" in name.lower() or "sla" in name.lower()) else None
        time_attr = f' time="{g7["duration_seconds"]:.2f}"' if (g7 and g7.get("duration_seconds")) else ""
        lines.append(f'  <testcase classname="{cname}" name="{tname}"{time_attr}>')
        if reason.startswith("SKIPPED"):
            lines.append(f'    <skipped message="{html_lib.escape(reason, quote=True)}"/>')
        elif g7:
            lines.append("    <properties>")
            for k in ("status", "execution_mode", "collected", "passed", "skipped", "failed", "xfailed", "commit", "uncollected", "parent_test", "note"):
                if k in g7 and g7[k] is not None:
                    lines.append(f'      <property name="{k}" value="{html_lib.escape(str(g7[k]), quote=True)}"/>')
            lines.append("    </properties>")
            sha = html_lib.escape(str(g7.get("commit", "unknown")), quote=True)
            if g7.get("uncollected") or g7.get("status") == "PARENT_RUNNER_ACTIVE":
                lines.append(f'    <system-out>Hub regression test suite {"passed" if success else "failed"}: {html_lib.escape(str(g7.get("note", "")))} (Git commit: {sha}).</system-out>')
            else:
                summary = [f"{g7.get('passed', 0)} passed"] + [f"{g7[ek]} {ek}" for ek in ("skipped", "failed", "xfailed", "errors") if g7.get(ek, 0) > 0]
                lines.append(f'    <system-out>Hub regression test suite {"passed" if success else "failed"}: {html_lib.escape(", ".join(summary))} in {g7.get("duration_seconds", 0.0):.2f}s (Git commit: {sha}).</system-out>')
        elif g8:
            lines.append("    <properties>")
            for k in ("mode", "measurement_kind", "static_assertion_sensitivity_score", "dynamic_mutation_score", "mutation_score", "killed", "survived", "timed_out", "invalid_syntax", "total_mutants", "valid_mutants"):
                if k in g8 and g8[k] is not None:
                    lines.append(f'      <property name="{k}" value="{html_lib.escape(str(g8[k]), quote=True)}"/>')
            lines.append("    </properties>")
        elif g10:
            lines.append("    <properties>")
            for k in ("execution_mode", "evaluation_type", "is_fresh_measurement", "is_stale", "staleness_reason", "generated_at", "commit", "sla_p95_ms", "max_error_rate_pct"):
                if k in g10 and g10[k] is not None:
                    lines.append(f'      <property name="{k}" value="{html_lib.escape(str(g10[k]), quote=True)}"/>')
            lines.append("    </properties>")
        if not success:
            lines.append(f'    <failure message="Quality Gate Failed: {html_lib.escape(str(name), quote=True)}">{html_lib.escape(str(name))} failed in repository {html_lib.escape(str(repo_root))} ({html_lib.escape(str(reason))})</failure>')
        lines.append("  </testcase>")
    lines.append("</testsuite>")
    return "\n".join(lines)


def run_tool_overlap_gate(repo_root: str) -> Tuple[bool, str]:
    """Validates TOOL_CATALOG.json for duplicate/overlapping active tools in Hub mode."""
    catalog_path = os.path.join(repo_root, "tools", "TOOL_CATALOG.json")
    if not os.path.isfile(catalog_path):
        return True, ""
    from tools.lint.cli_schema_sentinel import detect_tool_overlaps

    findings = detect_tool_overlaps(catalog_path)
    if not findings:
        return True, ""
    preview = "; ".join(
        f"{f.canonical_tool} <-> {f.overlapping_tool} ({f.similarity_score})" for f in findings[:5]
    )
    return False, f"Detected {len(findings)} overlapping tool(s): {preview}"


def _run_hub_invariant_preflight(repo_root: str, output_format: str) -> Optional[str]:
    """Runs invariant_checker preflight in Hub mode (in-process fast path with subprocess fallback)."""
    invariant_script = resolve_tool_path(repo_root, "invariant_checker.py", "lint")
    if not os.path.exists(invariant_script):
        return None
    try:
        import importlib.util

        mod_name = ".".join(("tools", "lint", "invariant_checker"))
        mod = sys.modules.get(mod_name)
        if mod is None:
            spec = importlib.util.spec_from_file_location(mod_name, invariant_script)
            if spec is None or spec.loader is None:
                raise ImportError(f"Cannot load spec for {invariant_script}")
            mod = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = mod
            spec.loader.exec_module(mod)
        evaluate_invariants = mod.evaluate_invariants

        report, exit_code = evaluate_invariants(repo_root=repo_root)
        if exit_code == 0:
            return None
        viols = report.get("violations", []) if isinstance(report, dict) else []
        summary = (
            "; ".join(f"Rule {v.get('rule')} ({v.get('file', '?')}): {v.get('message', '')}" for v in viols[:3])[:280]
            if viols else f"exit code {exit_code}"
        )
        if output_format == "text":
            print(f"\n[DoD BLOCKED] Pre-flight Invariant Sentinel failed: Architectural Invariants Violated ({summary}).")
            safe_print(json.dumps(report, indent=2))
        return f"Pre-flight Invariant Sentinel failed: {summary}"
    except ImportError as imp_err:
        logger.debug("In-process invariant_checker import unavailable; using subprocess fallback: %s", imp_err)
    except Exception as inv_err:
        if output_format == "text":
            safe_print(f"[DoD BLOCKED] Invariant checker preflight failed: {inv_err}")
        return f"Invariant checker preflight failed: {inv_err}"

    try:
        inv_res = subprocess.run(
            [sys.executable, invariant_script, "--json"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60.0,
        )
    except Exception as inv_err:
        if output_format == "text":
            safe_print(f"[DoD BLOCKED] Invariant checker preflight failed: {inv_err}")
        return f"Invariant checker preflight failed: {inv_err}"
    if inv_res.returncode != 0:
        detail = (inv_res.stdout or "").strip() or (inv_res.stderr or "").strip()
        summary = f"exit code {inv_res.returncode}"
        if detail:
            try:
                parsed_inv = json.loads(detail)
                viols = parsed_inv.get("violations", []) if isinstance(parsed_inv, dict) else []
                if viols:
                    summary = "; ".join(
                        f"Rule {v.get('rule')} ({v.get('file', '?')}): {v.get('message', '')}"
                        for v in viols[:3]
                    )[:280]
                else:
                    summary = detail.splitlines()[0][:240]
            except (ValueError, TypeError):
                summary = detail.splitlines()[0][:240]
        if output_format == "text":
            print(f"\n[DoD BLOCKED] Pre-flight Invariant Sentinel failed: Architectural Invariants Violated ({summary}).")
            if detail:
                safe_print(detail)
        return f"Pre-flight Invariant Sentinel failed: {summary}"
    return None


def _emit_preflight_failure(
    error_doc: Dict[str, Any],
    repo_root: str,
    output_format: str,
    sarif_out: Optional[str],
    gate_label: str,
) -> None:
    """Emits structured output for early preflight failures across json, junit, and sarif modes."""
    if _emit_sarif(error_doc, repo_root, sarif_out, output_format):
        return
    if output_format == "json":
        print(json.dumps(error_doc, indent=2))
    elif output_format == "junit":
        print(format_gates_junit([(gate_label, False, "FAIL")], repo_root))


def _evaluate_single_gate(
    g_key: str,
    name: str,
    gate_fn: Any,
    repo_root: str,
    effective_mode: str,
    gate_toggles: Dict[str, Any],
    parallel: bool,
    parallel_outputs: Dict[str, Tuple[bool, str]],
    quiet: bool,
) -> Tuple[bool, str]:
    """Executes or resolves one gate and returns (success, tri_status)."""
    if gate_toggles.get(g_key) is False:
        tag = name.split(":")[0].upper()
        if effective_mode.lower() == "hub":
            if not quiet:
                print(f"\n[{tag}] Disabled by configuration (FAIL: Disabling quality gates in Hub mode violates Invariant 11)")
            return False, "FAIL_SKIPPED_BY_CONFIG"
        if not quiet:
            print(f"\n[{tag}] Disabled by configuration (SKIPPED)")
        return True, "SKIPPED_BY_CONFIG"

    if parallel and g_key in parallel_outputs:
        success, out_text = parallel_outputs[g_key]
        if not quiet and out_text:
            sys.stdout.write(out_text)
            sys.stdout.flush()
    else:
        success = gate_fn(repo_root, mode=effective_mode)

    metric_alias = {
        "gate_4_ai_docs_lint": "gate_4",
        "gate_7_infer_linter": "gate_7",
        "gate_8_micro_mutator": "gate_8",
        "gate_9_skill_collision": "gate_9",
        "gate_10_performance_sla": "gate_10",
        "gate_11_token_reduction": "gate_11",
    }.get(g_key, g_key)
    recorded_meta = LAST_GATE_METRICS.get(metric_alias) or LAST_GATE_METRICS.get(g_key) or {}
    recorded_status = str(recorded_meta.get("status", "")) if isinstance(recorded_meta, dict) else ""
    if not success:
        return False, "FAIL"
    if recorded_status in NON_STRICT_PASS_STATUSES:
        return True, recorded_status
    return True, "PASS"


def _emit_nonfast_dod_artifacts(
    repo_root: str,
    effective_mode: str,
    strict_passed_cnt: int,
    heuristic_cnt: int,
    skipped_cnt: int,
    summary_dict: Dict[str, int],
    tier: Optional[str] = None,
) -> None:
    """Updates project_state on full primary runs, or writes runtime snapshot in worktrees/scoped tiers."""
    g7 = LAST_GATE_METRICS.get("gate_7", {})
    test_cnt = g7.get("passed")
    gate_status = f"{strict_passed_cnt} PASS / {heuristic_cnt} HEURISTIC / {skipped_cnt} SKIPPED"
    effective_tier = (tier or os.environ.get("SYNAPSE_VERIFY_TIER") or "").strip().lower()
    is_scoped_tier = effective_tier in ("impact", "fast")

    try:
        from tools.core.project_state import (
            _resolve_project_name,
            is_ephemeral_worktree,
            read_state_json,
            sync_project_state_dod,
        )

        in_worktree = is_ephemeral_worktree(repo_root)
        skip_tracked_sync = (
            os.environ.get("SYNAPSE_SKIP_PROJECT_STATE_SYNC", "").strip().lower() in ("1", "true", "yes")
            or (bool(os.environ.get("PYTEST_CURRENT_TEST")) and os.path.abspath(repo_root) == os.path.abspath(REPO_ROOT))
        )
        if in_worktree or is_scoped_tier or skip_tracked_sync:
            rt_dir = os.path.join(repo_root, ".synapse", "runtime")
            os.makedirs(rt_dir, exist_ok=True)
            rt_payload = {
                "project": _resolve_project_name(repo_root, read_state_json(repo_root)),
                "tier": effective_tier or "full",
                "in_worktree": in_worktree,
                "gate_status": gate_status,
                "test_passed": test_cnt,
                "timestamp": datetime.now().isoformat(),
            }
            with open(os.path.join(rt_dir, "verify_state.json"), "w", encoding="utf-8") as rf:
                json.dump(rt_payload, rf, indent=2)
        else:
            sync_project_state_dod(
                repo_root,
                gate_status=gate_status,
                test_passed=test_cnt,
            )
    except Exception as sync_err:
        logger.debug("Automatic dual-state synchronization bypassed: %s", sync_err)

    if effective_mode != "HUB" or skipped_cnt or heuristic_cnt:
        return
    try:
        from tools.core.dod_receipt import create_receipt

        commit_sha = get_git_commit_sha(repo_root)
        if commit_sha and test_cnt > 0:
            create_receipt(
                repo_root=repo_root,
                commit_sha=commit_sha,
                tests_passed=test_cnt,
                gates_passed=strict_passed_cnt,
                mode=effective_mode,
                summary=summary_dict,
            )
    except Exception as receipt_err:
        logger.debug("DoD receipt creation bypassed: %s", receipt_err)


def _emit_sarif(res_doc: Dict[str, Any], repo_root: str, sarif_out: Optional[str], output_format: str) -> bool:
    """Export successful scans and preflight failures through the same SARIF writer."""
    if sarif_out or output_format == "sarif":
        from tools.report.sarif_exporter import export_verify_report_to_sarif

        effective_sarif_path = sarif_out or os.path.join(repo_root, "reports", "synapse_quality.sarif")
        sarif_meta = export_verify_report_to_sarif(res_doc, effective_sarif_path, repo_root=repo_root)
        res_doc["sarif_path"] = sarif_meta.output_path
        if output_format == "sarif":
            with open(sarif_meta.output_path, "r", encoding="utf-8") as sf:
                print(sf.read())
            return True
    return False


def _run_parallel_gates(
    gates: List[Tuple[str, str, Any]],
    gate_toggles: Dict[str, Any],
    repo_root: str,
    effective_mode: str,
    fast: bool,
    static_gate8: bool,
) -> Dict[str, Tuple[bool, str]]:
    """Executes eligible independent gates concurrently using isolated thread-local stdout buffers."""
    effective_parallel_keys = set(PARALLEL_STATIC_GATE_KEYS)
    if fast:
        effective_parallel_keys.update({"gate_7_infer_linter", "gate_10_performance_sla", "gate_11_token_reduction"})
        if static_gate8:
            effective_parallel_keys.add("gate_8_micro_mutator")

    static_gates = [(gk, n, fn) for gk, n, fn in gates if gk in effective_parallel_keys and gate_toggles.get(gk) is not False]
    if not static_gates:
        return {}

    parallel_outputs: Dict[str, Tuple[bool, str]] = {}
    original_stdout = sys.stdout
    sys.stdout = ThreadLocalStdoutProxy(original_stdout)
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(static_gates), 8)) as ex:
            futs = {
                ex.submit(execute_gate_isolated, gk, fn, repo_root, effective_mode, io.StringIO(), n): gk
                for gk, n, fn in static_gates
            }
            for fut in concurrent.futures.as_completed(futs):
                dto = fut.result()
                parallel_outputs[dto.gate_key] = (dto.passed, dto.captured_log)
    finally:
        sys.stdout = original_stdout
    return parallel_outputs


def _execute_gates_with_cache(
    gates: List[Tuple[str, str, Any]],
    gate_toggles: Dict[str, Any],
    repo_root: str,
    effective_mode: str,
    output_format: str,
    effective_parallel: bool,
    fast: bool,
    static_gate8: bool,
) -> Tuple[bool, List[Tuple[str, bool, str]]]:
    """Executes all configured quality gates under a shared git-scope cache."""
    all_passed = True
    gate_results: List[Tuple[str, bool, str]] = []
    with ScopedGitFilesCache():
        parallel_outputs = (
            _run_parallel_gates(
                gates, gate_toggles, repo_root, effective_mode,
                fast=fast, static_gate8=static_gate8,
            )
            if effective_parallel else {}
        )
        old_stdout = sys.stdout if output_format in ("json", "junit", "sarif") else None
        if old_stdout:
            sys.stdout = io.StringIO()
        try:
            for g_key, name, gate_fn in gates:
                success, tri_status = _evaluate_single_gate(
                    g_key, name, gate_fn, repo_root, effective_mode,
                    gate_toggles, effective_parallel, parallel_outputs, bool(old_stdout),
                )
                gate_results.append((name, success, tri_status))
                all_passed = all_passed and success
        finally:
            if old_stdout:
                sys.stdout = old_stdout
    return all_passed, gate_results


def _apply_tier_override(tier: Optional[str], fast: bool) -> bool:
    """Applies CLI tier override to fast flag and SYNAPSE_VERIFY_TIER env var."""
    if not tier:
        return fast
    tier_lower = tier.lower()
    if tier_lower == "fast":
        return True
    if tier_lower == "impact":
        os.environ["SYNAPSE_VERIFY_TIER"] = "impact"
        return fast
    if tier_lower == "full":
        os.environ["SYNAPSE_VERIFY_TIER"] = "full"
        return False
    return fast


def _format_gate_breakdown(strict_passed_cnt: int, heuristic_cnt: int, skipped_cnt: int) -> str:
    """Format the successful text summary while omitting empty categories."""
    detail_parts = [f"{strict_passed_cnt} PASS"]
    if heuristic_cnt > 0:
        detail_parts.append(f"{heuristic_cnt} HEURISTIC")
    if skipped_cnt > 0:
        detail_parts.append(f"{skipped_cnt} SKIPPED")
    return ", ".join(detail_parts)


def _execute_gates_without_state_sync(
    gates: List[Tuple[str, str, Any]],
    gate_toggles: Dict[str, Any],
    repo_root: str,
    effective_mode: str,
    output_format: str,
    effective_parallel: bool,
    fast: bool,
    static_gate8: bool,
) -> Tuple[bool, List[Tuple[str, bool, str]]]:
    """Runs gates with tracked PROJECT_STATE synchronization disabled to prevent nested write drift."""
    prev_skip_state_sync = os.environ.get("SYNAPSE_SKIP_PROJECT_STATE_SYNC")
    os.environ["SYNAPSE_SKIP_PROJECT_STATE_SYNC"] = "1"
    try:
        return _execute_gates_with_cache(
            gates, gate_toggles, repo_root, effective_mode, output_format, effective_parallel, fast, static_gate8=static_gate8
        )
    finally:
        if prev_skip_state_sync is None:
            os.environ.pop("SYNAPSE_SKIP_PROJECT_STATE_SYNC", None)
        else:
            os.environ["SYNAPSE_SKIP_PROJECT_STATE_SYNC"] = prev_skip_state_sync


def _persist_gate_report(repo_root: str, res_doc: Dict[str, Any], report_path: Optional[str], *, scoped: bool) -> None:
    """Label the report and archive only full Hub runs written to the default location."""
    active_tier = os.environ.get("SYNAPSE_VERIFY_TIER", "").lower()
    full_suite = not (scoped or active_tier in ("impact", "fast"))
    res_doc["verification_scope"] = "full" if full_suite else "scoped"
    target_report_path = report_path or os.path.join(repo_root, "reports", "verify_all_report.json")
    try:
        os.makedirs(os.path.dirname(os.path.abspath(target_report_path)), exist_ok=True)
        with open(target_report_path, "w", encoding="utf-8") as vf:
            json.dump(res_doc, vf, indent=2)
        if res_doc["mode"] == "HUB" and full_suite and not report_path and "PYTEST_CURRENT_TEST" not in os.environ:
            from tools.dashboard._portal_history import record_quality

            try:
                record_quality(Path(repo_root), res_doc)
            except OSError as error:
                logger.warning("Quality history unavailable (%s)", type(error).__name__)
    except (OSError, TypeError) as err:
        logger.debug("Could not persist %s: %s", target_report_path, err)


def run_all_gates_detailed(repo_root: str, mode: str = "AUTO", test_cmd: str = "", scoped_test_cmd: str = "", changed_only: bool = False, output_format: str = "text", config_path: Optional[str] = None, fast: bool = False, parallel: bool = False, live_sample: bool = False, tier: Optional[str] = None, report_path: Optional[str] = None, sarif_out: Optional[str] = None) -> Tuple[int, Dict[str, Any]]:
    """Programmatic entrypoint returning (exit_code, result_dict) in memory for all 11 DoD Quality Gates."""
    clear_gate_findings()
    LAST_GATE_METRICS.clear()
    root = Path(repo_root).resolve()
    selected = Path(config_path).absolute() if config_path else root / "synapse.config.json"
    if not config_path and not selected.exists() and (root / ".synapse.json").exists():
        selected = root / ".synapse.json"
    try:
        governed = selected_policy(root, selected)
        if governed:
            cfg = governed[0]
        elif config_path or selected.exists():
            cfg = json.loads(selected.read_text(encoding="utf-8"))
            config_path = str(selected)
        else:
            cfg = {}
        if not isinstance(cfg, dict) or not isinstance(cfg.get("quality_gates", {}), dict):
            raise ValueError("Configuration and quality_gates must be JSON objects")
        toggles = cfg.get("quality_gates", {}).get("gates", {})
        if not isinstance(toggles, dict) or any(not isinstance(v, bool) for v in toggles.values()):
            raise ValueError("quality_gates.gates must map gate names to booleans")
        token = ACTIVE_CONFIG.set((str(root), cfg))
        try:
            effective_mode = detect_repo_mode(repo_root) if mode.upper() == "AUTO" else mode.upper()
        finally:
            ACTIVE_CONFIG.reset(token)
    except (ValueError, OSError, RecursionError) as exc:
        error: Dict[str, Any] = {
            "error": str(exc), "gates": [], "all_passed": False, "return_code": 2,
            "summary": {"total": 11, "failed": 1, "passed": 0, "skipped": 0},
            "findings": [{
                "gate_key": "configuration", "rule_id": "SYNAPSE012", "level": "error",
                "file_path": selected.relative_to(root).as_posix() if selected.is_relative_to(root) else "synapse.config.json",
                "message": "Configuration rejected. Verify the policy pack and its protected digest.",
            }],
        }
        if _emit_sarif(error, repo_root, sarif_out, output_format):
            return 2, error
        if output_format == "json":
            print(json.dumps(error))
        elif output_format == "junit":
            print(format_gates_junit([("Configuration", False, "FAIL")], repo_root))
        else:
            print(f"Invalid policy: {exc}")
        return 2, error

    def performance_gate(directory: str, mode: str, fast: bool = False) -> bool:
        scope = ACTIVE_CONFIG.set((str(root), cfg))
        try:
            if fast:
                try:
                    return gate_10_performance_sla(directory, mode=mode, fast=fast)
                except TypeError:
                    return gate_10_performance_sla(directory, mode=mode)
            return gate_10_performance_sla(directory, mode=mode)
        finally:
            ACTIVE_CONFIG.reset(scope)

    lint_options: Dict[str, Any] = {}
    if governed or config_path:
        lint_options["config_path"] = str(selected)
    if governed:
        lint_options["policy_digest"] = governed[1].digest

    prev_verify_tier = os.environ.get("SYNAPSE_VERIFY_TIER")
    try:
        fast = _apply_tier_override(tier, fast)

        effective_changed = changed_only or fast
        gate_toggles = cfg.get("quality_gates", {}).get("gates", {})

        if output_format == "text":
            tier_label = f" TIER:{tier.upper()}" if tier else ""
            suffix = f" [{effective_mode}{tier_label} FAST MODE]" if fast else f" [{effective_mode}{tier_label} MODE]"
            print_header(f"ENTERPRISE AUTOMATION - ONE-COMMAND DoD VERIFICATION{suffix}")
            print(f"Target Repository: {repo_root}\nOperational Mode : {effective_mode}")
            if fast:
                print("Execution Speed  : FAST (Sub-3s targeted feedback loop)")
            elif tier and tier.lower() == "impact":
                print("Execution Tier   : IMPACT (Test impact-scoped feedback loop)")
            if parallel:
                print("Concurrency Mode : PARALLEL (ThreadPoolExecutor for independent static gates)")

        if not verify_engine_preflight(repo_root, mode=effective_mode, silent=True):
            if output_format == "text":
                print("\n[DoD BLOCKED] Pre-flight Engine Integrity Guard failed: Author Attribution / MIT License Violated.")
                print("   Under MIT License, original author copyright notice to 'Thế Vị (@TeeVee98)' must be preserved.")
            err_doc: Dict[str, Any] = {
                "timestamp": datetime.now().isoformat(),
                "target": repo_root,
                "mode": effective_mode,
                "all_passed": False,
                "return_code": 1,
                "summary": {"total": 11, "passed": 0, "skipped": 0, "failed": 1},
                "gates": [],
                "error": "Pre-flight Engine Integrity Guard failed",
            }
            _emit_preflight_failure(err_doc, repo_root, output_format, sarif_out, "Pre-flight Engine Integrity Guard")
            return 1, err_doc

        preflight_error = _run_hub_invariant_preflight(repo_root, output_format) if effective_mode == "HUB" else None
        if preflight_error:
            inv_doc: Dict[str, Any] = {
                "timestamp": datetime.now().isoformat(),
                "target": repo_root,
                "mode": effective_mode,
                "all_passed": False,
                "return_code": 1,
                "summary": {"total": 11, "passed": 0, "skipped": 0, "failed": 1},
                "gates": [],
                "error": preflight_error,
            }
            _emit_preflight_failure(inv_doc, repo_root, output_format, sarif_out, "Pre-flight Invariant Sentinel")
            return 1, inv_doc

        overlap_ok, overlap_msg = run_tool_overlap_gate(repo_root) if effective_mode == "HUB" else (True, "")
        if not overlap_ok:
            if output_format == "text":
                safe_print(f"\n[DoD BLOCKED] Tool Overlap Governance failed: {overlap_msg}")
            ov_doc: Dict[str, Any] = {
                "timestamp": datetime.now().isoformat(),
                "target": repo_root,
                "mode": effective_mode,
                "all_passed": False,
                "return_code": 1,
                "summary": {"total": 11, "passed": 0, "skipped": 0, "failed": 1},
                "gates": [],
                "error": overlap_msg,
            }
            _emit_preflight_failure(ov_doc, repo_root, output_format, sarif_out, "Tool Overlap Governance")
            return 1, ov_doc

        ctx = GateExecutionContext(
            repo_root=repo_root,
            mode=effective_mode,
            fast=fast,
            test_cmd=test_cmd,
            scoped_test_cmd=scoped_test_cmd,
            changed_only=effective_changed,
            live_sample=live_sample,
            config_path=lint_options.get("config_path"),
            policy_digest=lint_options.get("policy_digest"),
            config=cfg if (governed or config_path) else None,
        )

        def _make_gate_runner(gate_obj: BaseGate) -> Any:
            if gate_obj.key == "gate_7_infer_linter":
                return lambda r, mode: gate_7_infer_linter(r, mode=mode, fast=ctx.fast, **lint_options)
            if gate_obj.key == "gate_8_micro_mutator":
                return lambda r, mode: gate_8_micro_mutator(
                    r, mode=mode, test_cmd=ctx.test_cmd, scoped_test_cmd=ctx.scoped_test_cmd,
                    changed_only=ctx.changed_only, fast=ctx.fast, live_sample=ctx.live_sample,
                    **({"config": cfg} if (governed or config_path) else {}),
                )
            if gate_obj.key == "gate_10_performance_sla":
                return lambda r, mode: performance_gate(r, mode=mode, fast=ctx.fast)
            return lambda r, mode, _g=gate_obj: _g.run(r, mode=mode, fast=ctx.fast)

        gates = [(g.key, g.name, _make_gate_runner(g)) for g in ALL_GATES]

        all_passed, gate_results = _execute_gates_without_state_sync(
            gates, gate_toggles, repo_root, effective_mode, output_format, parallel or fast, fast, static_gate8=(not test_cmd and not live_sample)
        )

        strict_passed_cnt = sum(1 for _, p, s in gate_results if p and s == "PASS")
        heuristic_cnt = sum(1 for _, p, s in gate_results if p and s == "HEURISTIC_PASS")
        skipped_cnt = sum(1 for _, _, s in gate_results if s.startswith("SKIPPED"))
        failed_cnt = sum(1 for _, p, s in gate_results if not p or s.startswith("FAIL"))

        gates_json: List[Dict[str, Any]] = []
        for index, (name, success_flag, status) in enumerate(gate_results, 1):
            gate: Dict[str, Any] = {
                "name": name,
                "passed": status == "PASS",
                "non_blocking": bool(success_flag),
                "status": status,
            }
            metrics = LAST_GATE_METRICS.get(f"gate_{index}")
            if metrics and status != "SKIPPED_BY_CONFIG":
                gate["metrics"] = metrics
            gates_json.append(gate)
        overall_ok = all_passed and failed_cnt == 0
        exit_code = 0 if overall_ok else 1
        if not overall_ok:
            verification_completeness = "FAILED"
        elif fast:
            verification_completeness = "PARTIAL_FAST_TIER"
        elif skipped_cnt or heuristic_cnt:
            verification_completeness = "PARTIAL_VERIFICATION"
        else:
            verification_completeness = "FULL_DOD"
        summary_dict: Dict[str, Any] = {
            "total": len(gates),
            "passed": strict_passed_cnt,
            "strict_passed": strict_passed_cnt,
            "heuristic": heuristic_cnt,
            "skipped": skipped_cnt,
            "failed": failed_cnt,
        }
        findings_snapshot = [f.to_dict() for f in get_gate_findings_snapshot()]
        res_doc: Dict[str, Any] = {
            "timestamp": datetime.now().isoformat(), "target": repo_root, "mode": effective_mode,
            "git_commit": get_git_commit_sha(repo_root), "all_passed": overall_ok,
            "verification_completeness": verification_completeness,
            "return_code": exit_code,
            "summary": summary_dict,
            "gates": gates_json,
            "findings": findings_snapshot,
        }
        if governed:
            res_doc["policy"] = {**asdict(governed[1]), "gates": gate_toggles}
        for k, outk in (("gate_7", "pytest_metrics"), ("gate_8", "assertion_and_mutation_metrics"), ("gate_10", "performance_metrics"), ("gate_11", "token_reduction_metrics")):
            if k in LAST_GATE_METRICS:
                res_doc[outk] = LAST_GATE_METRICS[k]
        _persist_gate_report(repo_root, res_doc, report_path, scoped=bool(effective_changed or scoped_test_cmd))

        if _emit_sarif(res_doc, repo_root, sarif_out, output_format):
            return exit_code, res_doc

        if output_format == "json":
            print(json.dumps(res_doc, indent=2))
            return exit_code, res_doc

        if output_format == "junit":
            print(format_gates_junit(gate_results, repo_root, gate_metrics=LAST_GATE_METRICS))
            return exit_code, res_doc

        print("\n" + "=" * 70)
        if overall_ok:
            if not fast:
                _emit_nonfast_dod_artifacts(
                    repo_root, effective_mode,
                    strict_passed_cnt, heuristic_cnt, skipped_cnt, summary_dict,
                    tier=tier,
                )

            breakdown_str = _format_gate_breakdown(strict_passed_cnt, heuristic_cnt, skipped_cnt)
            if fast:
                print(f"[PARTIAL PASS - FAST TIER: {breakdown_str} | Regression Suite Not Run]")
                print("   Fast static feedback succeeded. Run full 'verify_all.py --mode hub' before CI/CD release.\n" + "=" * 70 + "\n")
            else:
                print(f"[{verification_completeness}] {breakdown_str}")
            return 0, res_doc

        # Invalidate any cached receipt on gate failure
        try:
            from tools.core.dod_receipt import invalidate_receipt
            invalidate_receipt(repo_root)
        except Exception as inv_err:
            logger.debug("DoD receipt invalidation error: %s", inv_err)

        print(f"{strict_passed_cnt} PASS, {heuristic_cnt} HEURISTIC, {skipped_cnt} SKIPPED")
        print(f"[DoD BLOCKED] {failed_cnt} OF {len(gates)} QUALITY GATES FAILED.\n" + "=" * 70 + "\n")
        return 1, res_doc
    finally:
        if prev_verify_tier is None:
            os.environ.pop("SYNAPSE_VERIFY_TIER", None)
        else:
            os.environ["SYNAPSE_VERIFY_TIER"] = prev_verify_tier


def run_all_gates(repo_root: str, mode: str = "AUTO", test_cmd: str = "", scoped_test_cmd: str = "", changed_only: bool = False, output_format: str = "text", config_path: Optional[str] = None, fast: bool = False, parallel: bool = False, live_sample: bool = False, tier: Optional[str] = None, sarif_out: Optional[str] = None) -> int:
    """Programmatic entrypoint to execute all 11 DoD Quality Gates with config and format support."""
    rc, _ = run_all_gates_detailed(
        repo_root,
        mode=mode,
        test_cmd=test_cmd,
        scoped_test_cmd=scoped_test_cmd,
        changed_only=changed_only,
        output_format=output_format,
        config_path=config_path,
        fast=fast,
        parallel=parallel,
        live_sample=live_sample,
        tier=tier,
        sarif_out=sarif_out,
    )
    return rc


def main() -> int:
    parser = argparse.ArgumentParser(description="Enterprise DoD Verification Sentinel")
    parser.add_argument("target", nargs="?", default=None, help="Target repository path to verify")
    parser.add_argument("--repo", "--path", dest="repo_path", default=None, help="Target repository path")
    parser.add_argument("--mode", choices=["auto", "hub", "target"], default="auto", help="Execution mode")
    parser.add_argument("--format", choices=["text", "json", "junit", "sarif"], default="text", help="Output report format")
    parser.add_argument("--sarif-out", default=None, help="Optional path to also write OASIS SARIF v2.1.0 report")
    parser.add_argument("--config", help="Path to synapse.config.json")
    parser.add_argument("--test-cmd", default="", help="Optional test command for Gate 8 dynamic mutation")
    parser.add_argument("--scoped-test-cmd", default="", help="Scoped dynamic test command for Gate 8")
    parser.add_argument("--changed-only", "--pr", action="store_true", dest="changed_only", help="Scope Gate 8 to git diff")
    parser.add_argument("--live-sample", "--dynamic-mutation", action="store_true", dest="live_sample", default=False, help="Run live sample dynamic mutation on representative test suite (cvss_calculator)")
    parser.add_argument("--tier", choices=["fast", "impact", "full"], default=None, help="Tiered Quality Gate execution profile: fast (<3s), impact (affected tests), full (11 Gates DoD)")
    parser.add_argument("--fast", "-f", action="store_true", default=False, help="Enable fast verification mode (<3s)")
    parser.add_argument("--parallel", "-p", action="store_true", default=False, help="Parallelize static gates")
    args = parser.parse_args()

    try:
        repo_root = resolve_target_repo(cli_target=args.target, cli_repo=args.repo_path)
    except FileNotFoundError as e:
        print(f"[ERROR] {e}")
        return 1
    return run_all_gates(repo_root, mode=args.mode, test_cmd=args.test_cmd, scoped_test_cmd=args.scoped_test_cmd, changed_only=args.changed_only, output_format=args.format, config_path=args.config, fast=args.fast, parallel=args.parallel, live_sample=args.live_sample, tier=args.tier, sarif_out=args.sarif_out)


if __name__ == "__main__":
    sys.exit(main())
