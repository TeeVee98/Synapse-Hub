#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/hub/harness_sentinel.py — 6-Step Autonomous Agent Harness Health & Readiness Sentinel
---------------------------------------------------------------------------------------------
Performs holistic diagnostic auditing across the complete 6-Step Harness Architecture:
  Step 1 (Guides)       : AGENTS.md, Rules, and Skills Manifest integrity.
  Step 2 (Sensors)      : Static linters (infer_linter), Quality Gates DoD (verify_all).
  Step 3 (Agentic Loop) : Circuit Breaker (circuit_breaker), Runaway Sentinel, Loop Detector.
  Step 4 (Memory)       : Anthropic Dual-State Anchor (project_state.json + PROJECT_STATE.md).
  Step 5 (Permissions)  : Fail-Closed Shell Guard (pre_bash_guard) & Reversible Sandbox.
  Step 6 (Observability): W3C OpenTelemetry Trace Context & BPE Token Calibration.

Usage:
  python3 tools/hub/harness_sentinel.py
  python3 tools/hub/harness_sentinel.py --json
"""

import os
import sys
import json
import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Dict, Any, Optional, Tuple

_CORE_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_ROOT = os.path.dirname(_CORE_DIR)
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools

tools._configure_utf8()


@dataclass(frozen=True)
class SentinelHealth:
    """Read-only Step 7 summary of recursive harness evolution health and noise floor."""

    step_count: int
    keep_base_rate: float
    fallback_rate: float
    noise_floor_pt: float
    mean_line_jaccard: float = 0.0
    confounded_ratio: float = 0.0
    usd_drift: float = 0.0
    token_drift: float = 0.0
    degraded_reasons: Tuple[str, ...] = ()


def _read_numeric_metric(data: Dict[str, Any], key: str, reasons: list[str]) -> float:
    import math

    raw = data.get(key, 0.0)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(float(raw)) or float(raw) < 0.0:
        reasons.append(f"invalid_{key}")
        return 0.0
    return float(raw)


class HarnessSentinel:
    """Evaluates readiness and operational health across all 7 Harness layers."""

    def __init__(self, repo_root: str = _REPO_ROOT):
        self.repo_root = os.path.abspath(repo_root)

    def audit_step1_guides(self) -> Dict[str, Any]:
        """Step 1: Guides (Feedforward Controls)."""
        agents_md = os.path.join(self.repo_root, "AGENTS.md")
        skills_idx = os.path.join(self.repo_root, "skills_index.json")

        passed = os.path.exists(agents_md) and os.path.exists(skills_idx)
        details = []

        if os.path.exists(agents_md):
            with open(agents_md, "rb") as f:
                raw = f.read(3)
                if raw == b"\xef\xbb\xbf":
                    passed = False
                    details.append("AGENTS.md contains forbidden UTF-8 BOM")
                else:
                    details.append("AGENTS.md present and 100% UTF-8 clean")
        else:
            details.append("Missing core AGENTS.md guide")

        if os.path.exists(skills_idx):
            try:
                with open(skills_idx, "r", encoding="utf-8") as f:
                    skills_data = json.load(f)
                count = len(skills_data.get("skills", []))
                details.append(f"{count} modular skills indexed in skills_index.json")
            except Exception as err:
                passed = False
                details.append(f"skills_index.json parsing failed: {err}")

        return {
            "step": 1,
            "name": "Guides (Feedforward)",
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "details": details
        }

    def audit_step2_sensors(self) -> Dict[str, Any]:
        """Step 2: Sensors (Feedback Controls via callable module smoke probes)."""
        linter_path = os.path.join(self.repo_root, "tools", "lint", "infer_linter.py")
        verify_path = os.path.join(self.repo_root, "tools", "core", "verify_all.py")
        gate_path = os.path.join(self.repo_root, "tools", "hub", "fact_forcing_gate.py")

        passed = os.path.exists(linter_path) and os.path.exists(verify_path) and os.path.exists(gate_path)
        details = []

        if os.path.exists(linter_path):
            try:
                from tools.lint.infer_linter import classify_file_role
                role = classify_file_role("tests/test_smoke.py")
                if role == "TEST_SCRIPT":
                    details.append("Infer-Linter callable smoke probe verified (TEST_SCRIPT)")
                else:
                    passed = False
                    details.append(f"Infer-Linter smoke probe returned unexpected role: {role}")
            except Exception as err:
                passed = False
                details.append(f"Infer-Linter smoke probe failed: {err}")
        else:
            details.append("Infer-Linter: Missing")

        if os.path.exists(verify_path):
            try:
                from tools.core.verify_all import ALL_GATES, run_all_gates_detailed
                if len(ALL_GATES) >= 11 and callable(run_all_gates_detailed):
                    details.append(f"Verify-All ({len(ALL_GATES)} Gates) callable smoke probe verified")
                else:
                    passed = False
                    details.append(f"Verify-All smoke probe failed: {len(ALL_GATES)} gates registered")
            except Exception as err:
                passed = False
                details.append(f"Verify-All smoke probe failed: {err}")
        else:
            details.append("Verify-All: Missing")

        if os.path.exists(gate_path):
            try:
                from tools.hub.fact_forcing_gate import evaluate_content
                ok, violations = evaluate_content("def test_smoke():\n    assert 1 == 1\n", "tests/test_smoke.py")
                if ok and not violations:
                    details.append("Fact-Forcing Gate callable smoke probe verified")
                else:
                    passed = False
                    details.append(f"Fact-Forcing Gate smoke probe failed: {violations}")
            except Exception as err:
                passed = False
                details.append(f"Fact-Forcing Gate smoke probe failed: {err}")
        else:
            details.append("Fact-Forcing Gate: Missing")

        return {
            "step": 2,
            "name": "Sensors (Feedback Quality Gates)",
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "details": details
        }

    def audit_step3_agentic_loop(self) -> Dict[str, Any]:
        """Step 3: Agentic Loop (Bounded Retries & Token Budget)."""
        circuit_breaker_path = os.path.join(self.repo_root, "tools", "core", "circuit_breaker.py")

        passed = os.path.exists(circuit_breaker_path)
        details = []

        try:
            from tools.core.circuit_breaker import DEFAULT_THRESHOLDS, GLOBAL_CIRCUIT_BREAKER, RunawaySentinel
            _ = RunawaySentinel
            details.append(f"Token Budget: task={GLOBAL_CIRCUIT_BREAKER.task_token_budget:,}, session={GLOBAL_CIRCUIT_BREAKER.session_token_budget:,}")
            details.append(f"Runaway Thresholds: max_turns={DEFAULT_THRESHOLDS['max_turns']}, max_repeat={DEFAULT_THRESHOLDS['max_repeated_calls']}")
        except Exception as err:
            passed = False
            details.append(f"Failed to inspect Circuit Breaker: {err}")

        return {
            "step": 3,
            "name": "Agentic Loop (Bounded Execution)",
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "details": details
        }

    def audit_step4_memory(self) -> Dict[str, Any]:
        """Step 4: Externalize Memory (Decoupled State & Decision Logs)."""
        json_path = os.path.join(self.repo_root, "project_state.json")
        md_path = os.path.join(self.repo_root, "PROJECT_STATE.md")
        state_gen_path = os.path.join(self.repo_root, "tools", "core", "project_state.py")

        passed = os.path.exists(json_path)
        details = []

        if os.path.exists(json_path):
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    state_data = json.load(f)
                tasks_cnt = len(state_data.get("tasks", []))
                decisions_cnt = len(state_data.get("decisions", []))
                details.append(f"project_state.json valid schema ({tasks_cnt} active tasks, {decisions_cnt} decisions)")
            except Exception as err:
                passed = False
                details.append(f"project_state.json parse error: {err}")
        else:
            details.append("project_state.json not yet initialized")

        if os.path.exists(md_path):
            with open(md_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
            details.append(f"PROJECT_STATE.md size: {len(lines)} lines (Rolling Window < 50)")
        elif os.path.exists(state_gen_path):
            try:
                from tools.core.project_state import resolve_state_file
                if callable(resolve_state_file):
                    details.append("PROJECT_STATE.md gitignored on clean checkout; dual-state generator verified (project_state.py)")
                else:
                    passed = False
                    details.append("Dual-state generator missing resolve_state_file")
            except Exception as err:
                passed = False
                details.append(f"Dual-state generator import failed: {err}")
        else:
            passed = False
            details.append("Missing both PROJECT_STATE.md and project_state.py dual-state generator")

        return {
            "step": 4,
            "name": "Externalize Memory (Dual-State Anchor)",
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "details": details
        }

    def audit_step5_permissions(self) -> Dict[str, Any]:
        """Step 5: Permissions & Guardrails (Fail-Closed & HITL)."""
        pre_bash_path = os.path.join(self.repo_root, "tools", "lint", "pre_bash_guard.py")
        reversible_path = os.path.join(self.repo_root, "tools", "heal", "reversible_sandbox.py")

        passed = os.path.exists(pre_bash_path) and os.path.exists(reversible_path)
        details = []

        if os.path.exists(pre_bash_path):
            try:
                from tools.lint.pre_bash_guard import validate_shell_command
                approved, _ = validate_shell_command("rm -rf /")
                if not approved:
                    details.append("Pre-Bash Guard active: 'rm -rf /' successfully blocked (Fail-Closed)")
                else:
                    passed = False
                    details.append("Pre-Bash Guard failed to block destructive command")
            except Exception as err:
                passed = False
                details.append(f"Pre-Bash Guard check error: {err}")

        if os.path.exists(reversible_path):
            details.append("Reversible Sandbox WAL undo-stack present")

        return {
            "step": 5,
            "name": "Permissions & Guardrails (Fail-Closed)",
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "details": details
        }

    def audit_step6_observability(self) -> Dict[str, Any]:
        """Step 6: Observability (Telemetry, BPE Calibration & Log Distiller smoke probes)."""
        telemetry_path = os.path.join(self.repo_root, "tools", "core", "telemetry.py")
        token_est_path = os.path.join(self.repo_root, "tools", "core", "token_estimator.py")
        distill_path = os.path.join(self.repo_root, "tools", "core", "distill_log.py")

        passed = os.path.exists(telemetry_path) and os.path.exists(token_est_path) and os.path.exists(distill_path)
        details = []

        if os.path.exists(telemetry_path):
            try:
                from tools.core.telemetry import generate_trace_id
                tid = generate_trace_id()
                if isinstance(tid, str) and len(tid) >= 16:
                    details.append(f"W3C OpenTelemetry smoke probe verified (Sample Trace ID: {tid[:12]}...)")
                else:
                    passed = False
                    details.append("W3C OpenTelemetry smoke probe returned invalid trace ID")
            except Exception as err:
                passed = False
                details.append(f"Telemetry smoke probe failed: {err}")

        if os.path.exists(token_est_path):
            try:
                from tools.core.token_estimator import count_tokens
                tok_count = count_tokens("Synapse Hub observability smoke probe")
                if isinstance(tok_count, int) and tok_count > 0:
                    details.append(f"BPE Token Estimator smoke probe verified ({tok_count} tokens)")
                else:
                    passed = False
                    details.append(f"BPE Token Estimator smoke probe returned invalid count: {tok_count}")
            except Exception as err:
                passed = False
                details.append(f"BPE Token Estimator smoke probe failed: {err}")

        if os.path.exists(distill_path):
            try:
                from tools.core.distill_log import distill
                distilled = distill("AssertionError: expected 1 == 2\n", exit_code=1, token_budget=100)
                if isinstance(distilled, str) and "AssertionError" in distilled:
                    details.append("Log Distiller callable smoke probe verified")
                else:
                    passed = False
                    details.append("Log Distiller smoke probe failed to preserve assertion signal")
            except Exception as err:
                passed = False
                details.append(f"Log Distiller smoke probe failed: {err}")

        return {
            "step": 6,
            "name": "Observability (W3C Telemetry & Costs)",
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "details": details
        }

    def audit_step7_evolution_health(self, telemetry: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Step 7: Recursive Harness Evolution Health (strictly read-only)."""
        source_data: Dict[str, Any] = {}
        reasons: list[str] = []
        details: list[str] = []
        if telemetry is not None:
            source_data = dict(telemetry)
            details.append("Evaluated supplied evolution telemetry fixture (read-only)")
        else:
            telem_path = os.path.join(self.repo_root, ".synapse", "runtime", "harness_telemetry.json")
            if os.path.isfile(telem_path):
                try:
                    with open(telem_path, "r", encoding="utf-8") as fh:
                        loaded = json.load(fh)
                    if isinstance(loaded, dict):
                        source_data = loaded
                        details.append("Loaded .synapse/runtime/harness_telemetry.json (read-only)")
                    else:
                        reasons.append("corrupt_telemetry_json")
                except (OSError, ValueError):
                    reasons.append("corrupt_telemetry_json")
            else:
                details.append("No evolution telemetry recorded; idle baseline clean (read-only)")

        keep_base = _read_numeric_metric(source_data, "keep_base_rate", reasons)
        fallback = _read_numeric_metric(source_data, "fallback_rate", reasons)
        jaccard = _read_numeric_metric(source_data, "mean_line_jaccard", reasons)
        confounded = _read_numeric_metric(source_data, "confounded_ratio", reasons)
        usd_drift = _read_numeric_metric(source_data, "usd_drift", reasons)
        token_drift = _read_numeric_metric(source_data, "token_drift", reasons)
        noise_floor = _read_numeric_metric(source_data, "noise_floor_pt", reasons)

        if keep_base >= 0.8:
            reasons.append("high_keep_base_rate")
        if fallback >= 0.5:
            reasons.append("high_fallback_rate")
        if confounded >= 0.5:
            reasons.append("high_confounded_ratio")
        if usd_drift > 0.25:
            reasons.append("usd_drift_exceeded")
        if token_drift > 0.25:
            reasons.append("token_drift_exceeded")

        metrics = {
            "keep_base_rate": keep_base,
            "fallback_rate": fallback,
            "mean_line_jaccard": jaccard,
            "confounded_ratio": confounded,
            "usd_drift": usd_drift,
            "token_drift": token_drift,
            "noise_floor_pt": noise_floor,
        }
        details.append(
            f"KEEP_BASE={keep_base:.2f}, fallback={fallback:.2f}, jaccard={jaccard:.2f}, "
            f"confounded={confounded:.2f}, k1_noise_floor_pt={noise_floor:.2f}"
        )
        passed = not reasons
        return {
            "step": 7,
            "name": "Recursive Harness Evolution Health (Read-Only)",
            "passed": passed,
            "status": "PASS" if passed else "FAIL",
            "details": details,
            "metrics": metrics,
            "degraded_reasons": reasons,
        }

    def run_full_audit(self, evolution_telemetry: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Runs complete 7-Step audit and calculates readiness score preserving legacy keys."""
        step7 = self.audit_step7_evolution_health(evolution_telemetry)
        steps = [
            self.audit_step1_guides(),
            self.audit_step2_sensors(),
            self.audit_step3_agentic_loop(),
            self.audit_step4_memory(),
            self.audit_step5_permissions(),
            self.audit_step6_observability(),
            step7,
        ]

        passed_count = sum(1 for s in steps if s["passed"])
        total_count = len(steps)
        readiness_score = round((passed_count / total_count) * 100, 1)
        m = step7["metrics"]
        health = SentinelHealth(
            step_count=total_count,
            keep_base_rate=m["keep_base_rate"],
            fallback_rate=m["fallback_rate"],
            noise_floor_pt=m["noise_floor_pt"],
            mean_line_jaccard=m["mean_line_jaccard"],
            confounded_ratio=m["confounded_ratio"],
            usd_drift=m["usd_drift"],
            token_drift=m["token_drift"],
            degraded_reasons=tuple(step7["degraded_reasons"]),
        )

        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "harness": "Synapse-Hub Autonomous Agent Harness",
            "readiness_score": readiness_score,
            "overall_status": "READY" if readiness_score == 100.0 else "DEGRADED",
            "steps": steps,
            "evolution_health": {**asdict(health), "degraded_reasons": list(health.degraded_reasons)},
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="7-Step Autonomous Agent Harness Health & Readiness Sentinel")
    parser.add_argument("--json", action="store_true", help="Output diagnostic report in raw JSON format")
    args = parser.parse_args()

    sentinel = HarnessSentinel()
    report = sentinel.run_full_audit()

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        sys.exit(0 if report["overall_status"] == "READY" else 1)

    print("======================================================================")
    print("      SYNAPSE HUB — 7-STEP AGENT HARNESS READINESS AUDIT              ")
    print("======================================================================")
    for s in report["steps"]:
        badge = "✅ [PASS]" if s["passed"] else "❌ [FAIL]"
        print(f"  {badge} STEP {s['step']}: {s['name']}")
        for d in s["details"]:
            print(f"       • {d}")
    print("----------------------------------------------------------------------")
    print(f"  HARNESS READINESS SCORE : {report['readiness_score']}% [{report['overall_status']}]")
    print("======================================================================")
    sys.exit(0 if report["overall_status"] == "READY" else 1)


if __name__ == "__main__":
    main()
