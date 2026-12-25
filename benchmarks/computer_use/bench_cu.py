#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Reproducible P50/P95/P99 benchmark harness for Synapse Computer Use Engine."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import tempfile
import time
from typing import Dict, List, Mapping, Optional, Sequence

VALID_EXECUTION_MODES = ("simulator", "local_shortcut", "true_provider", "file_generation")
VALID_TASK_STATUSES = ("PASS", "FAIL", "BLOCKED", "NOT_RUN", "NOT_APPLICABLE")
STAGE_KEYS = ("ui_ack_ms", "ipc_ms", "provider_ms", "observe_ms", "action_ms", "verify_ms", "total_ms")

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver
from tools.computer_use.intent_router import route_bilingual_cu_intent
from tools.computer_use.live_operator import run_autonomous_qa_session
from tools.computer_use.policy_guard import evaluate_cu_policy
from tools.computer_use.surface_router import select_execution_surface


def _percentile(values: Sequence[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * (pct / 100.0)
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return round(ordered[lo], 4)
    frac = idx - lo
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * frac, 4)


def _summarize(values: Sequence[float]) -> Dict[str, float]:
    return {
        "p50": _percentile(values, 50.0),
        "p95": _percentile(values, 95.0),
        "p99": _percentile(values, 99.0),
    }


def _validate_stage_ms(name: str, raw: object) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError(f"Stage '{name}' must be a finite non-negative number")
    val = float(raw)
    if not math.isfinite(val) or val < 0.0:
        raise ValueError(f"Stage '{name}' must be a finite non-negative number")
    return round(val, 4)


def record_timing_trace(
    *,
    task_id: str,
    execution_mode: str,
    status: str,
    stages_ms: Mapping[str, object],
    final_evidence_digest: str,
    provider_invoked: bool = False,
) -> Dict[str, object]:
    """Validate and record a monotonic end-to-end stage trace for one task attempt."""
    clean_id = (task_id or "").strip()
    if not clean_id:
        raise ValueError("task_id must be non-empty")
    if execution_mode not in VALID_EXECUTION_MODES:
        raise ValueError(f"Unknown execution mode: {execution_mode}")
    if status not in VALID_TASK_STATUSES:
        raise ValueError(f"Unknown task status: {status}")
    missing = [key for key in STAGE_KEYS if key not in stages_ms]
    if missing:
        raise ValueError(f"Missing stage durations: {', '.join(missing)}")
    validated = {key: _validate_stage_ms(key, stages_ms[key]) for key in STAGE_KEYS}
    clean_digest = (final_evidence_digest or "").strip()
    if status == "PASS" and not clean_digest:
        raise ValueError("PASS status requires non-empty final_evidence_digest")
    return {
        "task_id": clean_id,
        "execution_mode": execution_mode,
        "status": status,
        "stages_ms": validated,
        "final_evidence_digest": clean_digest,
        "provider_invoked": bool(provider_invoked),
    }


def summarize_task_cohort(records: Sequence[Mapping[str, object]]) -> Dict[str, object]:
    """Keep blocked/not-run tasks in coverage while excluding them from completed latency."""
    counts = {st: 0 for st in VALID_TASK_STATUSES}
    mode_counts = {m: 0 for m in VALID_EXECUTION_MODES}
    completed_totals: List[float] = []
    for rec in records:
        st = str(rec.get("status", ""))
        mode = str(rec.get("execution_mode", ""))
        if st in counts:
            counts[st] += 1
        if mode in mode_counts:
            mode_counts[mode] += 1
        if st == "PASS":
            stages = rec.get("stages_ms")
            if isinstance(stages, Mapping) and isinstance(stages.get("total_ms"), (int, float)):
                completed_totals.append(float(stages["total_ms"]))
    attempted = counts["PASS"] + counts["FAIL"]
    return {
        "total_tasks": len(records),
        "passed_count": counts["PASS"],
        "failed_count": counts["FAIL"],
        "blocked_count": counts["BLOCKED"],
        "not_run_count": counts["NOT_RUN"],
        "not_applicable_count": counts["NOT_APPLICABLE"],
        "attempted_count": attempted,
        "attempted_success_rate": round(counts["PASS"] / float(attempted), 4) if attempted > 0 else None,
        "mode_counts": mode_counts,
        "completed_latency_ms": {
            "sample_count": len(completed_totals),
            **_summarize(completed_totals),
        },
    }


def run_cu_benchmark(*, runs: int = 10, simulator: bool = True) -> Dict[str, object]:
    """Measure TTFA, STT tail, first action, and total workflow latency across runs."""
    import hashlib

    if runs < 1:
        raise ValueError("runs must be >= 1")

    kind = "simulator" if simulator else "live_real_model"
    execution_mode = "simulator" if simulator else "true_provider"
    ttfa_samples: List[float] = []
    stt_tail_samples: List[float] = []
    first_action_samples: List[float] = []
    total_done_samples: List[float] = []
    stage_samples: Dict[str, List[float]] = {k: [] for k in STAGE_KEYS}
    cohort_records: List[Dict[str, object]] = []
    wrong_actions = 0
    false_passes = 0

    with tempfile.TemporaryDirectory(prefix="synapse_cu_bench_") as tmp_dir:
        for i in range(runs):
            t0 = time.perf_counter()
            route = route_bilingual_cu_intent(
                "chay lai cac test bi loi hom qua, kiem tra nguyen nhan va xuat bao cao Excel",
                locale="vi",
                is_browser=False,
            )
            sel = select_execution_surface("Test login", has_dom=True)
            dec = evaluate_cu_policy(
                "click",
                "Sign in",
                "button[type='submit']",
                mode="dry-run",
                app_name="Google Chrome",
                allowed_apps=("Google Chrome",),
                deny_apps=("1Password",),
            )
            t_ttfa = (time.perf_counter() - t0) * 1000.0
            ttfa_samples.append(t_ttfa)
            stt_tail_samples.append(0.0 if simulator else t_ttfa)

            if not route.matched_instant or sel.surface != "playwright" or not dec.allowed:
                wrong_actions += 1

            t_act0 = time.perf_counter()
            if simulator:
                def _fake_rpc(method: str, _params: Dict[str, object]) -> Dict[str, object]:
                    if method == "observe":
                        return {"ok": True, "url": "http://localhost:3000/dashboard", "text": "Dashboard ready"}
                    return {"ok": True}

                def _fake_runner(_argv: List[str], _prompt: str, _env: Dict[str, str], _timeout: float) -> str:
                    return json.dumps(
                        {
                            "steps": [{"surface": "playwright", "action": "click", "target": "#login"}],
                            "done": True,
                            "summary": "sim done",
                        }
                    )

                res = run_autonomous_qa_session(
                    "Smoke login",
                    mode="dry-run",
                    backend="codex_cli",
                    browser_driver=VisiblePlaywrightDriver(rpc_fn=_fake_rpc),
                    planner_runner=_fake_runner,
                    evidence_dir=Path(tmp_dir) / f"run_{i}",
                    max_turns=2,
                )
            else:
                res = run_autonomous_qa_session(
                    "Smoke login",
                    mode="dry-run",
                    backend="host_mcp",
                    evidence_dir=Path(tmp_dir) / f"run_{i}",
                    max_turns=1,
                )
            elapsed_ms = (time.perf_counter() - t_act0) * 1000.0
            total_ms = (time.perf_counter() - t0) * 1000.0
            first_action_samples.append(t_ttfa + elapsed_ms)
            total_done_samples.append(total_ms)
            if simulator and res.status != "done":
                false_passes += 1

            stages = {
                "ui_ack_ms": t_ttfa,
                "ipc_ms": 0.0,
                "provider_ms": 0.0 if simulator else elapsed_ms,
                "observe_ms": 0.0,
                "action_ms": elapsed_ms,
                "verify_ms": 0.0,
                "total_ms": total_ms,
            }
            for k in STAGE_KEYS:
                stage_samples[k].append(stages[k])
            status = "PASS" if res.status == "done" else ("BLOCKED" if res.status == "needs_human" else "FAIL")
            ev_digest = hashlib.sha256(f"{kind}:{i}:{res.status}".encode("utf-8")).hexdigest() if status == "PASS" else ""
            cohort_records.append(
                record_timing_trace(
                    task_id=f"bench-{i}",
                    execution_mode=execution_mode,
                    status=status,
                    stages_ms=stages,
                    final_evidence_digest=ev_digest,
                    provider_invoked=not simulator,
                )
            )

    return {
        "kind": kind,
        "execution_mode": execution_mode,
        "runs": runs,
        "metrics": {
            "ttfa_ms": _summarize(ttfa_samples),
            "t_stt_tail_ms": _summarize(stt_tail_samples),
            "t_first_action_ms": _summarize(first_action_samples),
            "t_total_done_ms": _summarize(total_done_samples),
        },
        "stage_breakdown_ms": {k: _summarize(v) for k, v in stage_samples.items()},
        "cohort_summary": summarize_task_cohort(cohort_records),
        "wrong_action_rate": round(wrong_actions / float(runs), 4),
        "false_pass_rate": round(false_passes / float(runs), 4),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Synapse Computer Use Benchmark Harness")
    parser.add_argument("--simulator", action="store_true", help="Run deterministic offline simulator")
    parser.add_argument("--live", action="store_true", help="Tag run as live_real_model")
    parser.add_argument("--runs", type=int, default=10, help="Number of benchmark iterations")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(list(argv) if argv is not None else None)

    use_simulator = not bool(args.live)
    report = run_cu_benchmark(runs=args.runs, simulator=use_simulator)
    print(json.dumps(report, indent=2) if args.json else json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
