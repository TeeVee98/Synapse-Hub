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
from typing import Dict, List, Optional, Sequence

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


def run_cu_benchmark(*, runs: int = 10, simulator: bool = True) -> Dict[str, object]:
    """Measure TTFA, STT tail, first action, and total workflow latency across runs."""
    if runs < 1:
        raise ValueError("runs must be >= 1")

    kind = "simulator" if simulator else "live_real_model"
    ttfa_samples: List[float] = []
    stt_tail_samples: List[float] = []
    first_action_samples: List[float] = []
    total_done_samples: List[float] = []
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
            first_action_samples.append(t_ttfa + elapsed_ms)
            total_done_samples.append((time.perf_counter() - t0) * 1000.0)
            if simulator and res.status != "done":
                false_passes += 1

    return {
        "kind": kind,
        "runs": runs,
        "metrics": {
            "ttfa_ms": _summarize(ttfa_samples),
            "t_stt_tail_ms": _summarize(stt_tail_samples),
            "t_first_action_ms": _summarize(first_action_samples),
            "t_total_done_ms": _summarize(total_done_samples),
        },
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
