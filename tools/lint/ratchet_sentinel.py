#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/lint/ratchet_sentinel.py — Monotonic Quality Ratchet (Invariant 11 Sensor)
--------------------------------------------------------------------------------
Inspired by PostHog semgrep_ratchet.py and UNICEF ADT-Studio INVARIANTS.md.
Enforces Invariant 11 (The Ratchet Invariant / Hashimoto Principle: Rules only grow,
debt only shrinks).
Two-sided ratchet:
  1. Fails on regression (findings > baseline, or score < baseline).
  2. Fails on stale baseline (findings < baseline without --update).
  3. Locks in verified improvements when invoked with --update.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import sys
from typing import Any, Dict, List, Mapping, Optional, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools

tools._configure_utf8()


def parse_defects_report(data: Any) -> Dict[str, int]:
    """Normalize file counts and the supported lists of findings."""
    source = "list"
    if isinstance(data, dict):
        if isinstance(data.get("files"), dict):
            data = data["files"]
        elif isinstance(data.get("details"), list):
            source, data = "details", data["details"]
        elif isinstance(data.get("defects"), list):
            source, data = "defects", data["defects"]
        else:
            metadata = {"metric", "updated_at", "total", "critical_defects", "warnings"}
            data = {key: value for key, value in data.items() if key not in metadata}

    if isinstance(data, dict):
        return {path: int(count) if isinstance(count, (int, float)) else len(count)
                for path, count in data.items()}

    counts: Dict[str, int] = {}
    if isinstance(data, list):
        fallback = "defects" if source == "defects" else "unknown"
        for item in data:
            if isinstance(item, dict):
                path = item.get("file") or item.get("path") or fallback
            elif source == "details":
                continue
            else:
                path = str(item)
            counts[path] = counts.get(path, 0) + 1
    return counts


def parse_score_report(data: Any) -> float:
    """Extracts floating point score from score reports."""
    if isinstance(data, (int, float)):
        return float(data)
    if isinstance(data, dict):
        for key in ("score", "mutation_score", "coverage", "pct", "health_score"):
            if key in data and isinstance(data[key], (int, float)):
                return float(data[key])
    raise ValueError(f"Unable to extract numerical score from report data: {data}")


def _write_baseline(path: str, metric: str, **values: Any) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with open(path, "w", encoding="utf-8") as stream:
        json.dump({"metric": metric, "updated_at": timestamp, **values}, stream, indent=2)


def evaluate_ratchet(
    findings_path: str,
    baseline_path: str = "reports/ratchet_baseline.json",
    metric: str = "defects",
    update: bool = False,
    min_score: Optional[float] = None,
) -> Tuple[Dict[str, Any], int]:
    """Compare findings with the baseline and persist only verified improvements."""
    def report(
        status: str, message: str, previous: float = 0, current: float = 0, *,
        ratcheted: bool = False, regressions: Optional[Mapping[str, float]] = None,
        improvements: Optional[Mapping[str, float]] = None, delta: Optional[float] = None,
    ) -> Tuple[Dict[str, Any], int]:
        return {
            "status": status,
            "metric": metric,
            "baseline_total": previous,
            "current_total": current,
            "delta": current - previous if delta is None else delta,
            "ratcheted": ratcheted,
            "regressions": regressions or {},
            "improvements": improvements or {},
            "message": message,
        }, int(status != "PASS")

    if not os.path.isfile(findings_path):
        return report("FAIL_REGRESSION", f"Findings file not found at: {findings_path}")
    try:
        with open(findings_path, encoding="utf-8") as stream:
            findings = json.load(stream)
    except (OSError, ValueError, RecursionError) as exc:
        return report("FAIL_REGRESSION", f"Malformed findings JSON: {exc}")

    baseline = None
    if os.path.isfile(baseline_path):
        try:
            with open(baseline_path, encoding="utf-8") as stream:
                baseline = json.load(stream)
        except (OSError, ValueError, RecursionError) as exc:
            return report("FAIL_REGRESSION", f"Malformed baseline JSON: {exc}")
        if not isinstance(baseline, dict):
            return report("FAIL_REGRESSION", "Malformed baseline JSON: expected an object.")

    if metric == "defects":
        files = parse_defects_report(findings)
        current: float = sum(files.values())
    elif metric in ("mutation-score", "coverage"):
        try:
            current = parse_score_report(findings)
        except ValueError as exc:
            return report("FAIL_REGRESSION", str(exc))
        if not math.isfinite(current):
            return report("FAIL_REGRESSION", "Expected a finite score.")
        if min_score is not None and current < min_score:
            return report(
                "FAIL_REGRESSION", f"Current score {current}% is below minimum required score {min_score}%.",
                min_score, current, delta=round(current - min_score, 2),
                regressions={"minimum_score": round(min_score - current, 2)},
            )
    else:
        return report("FAIL_REGRESSION", f"Unsupported metric: '{metric}'. Supported: defects, mutation-score, coverage.")

    if baseline is None:
        if not update:
            return report(
                "FAIL_STALE_BASELINE",
                f"Baseline file does not exist at '{baseline_path}'. Run with --update to initialize the ratchet baseline.",
                0 if metric == "defects" else 0.0, current,
            )
        if metric == "defects":
            _write_baseline(baseline_path, metric, total=current, files=files)
            message = f"Baseline initialized with {current} defect(s) across {len(files)} file(s)."
        else:
            _write_baseline(baseline_path, metric, score=current)
            message = f"Baseline initialized with {metric} score of {current}%."
        return report("PASS", message, current, current, ratcheted=True)

    if metric != "defects":
        try:
            previous = float(baseline.get("score", 0.0))
        except (ValueError, TypeError, OverflowError) as exc:
            return report("FAIL_REGRESSION", f"Invalid baseline score: {exc}")
        if not math.isfinite(previous):
            return report("FAIL_REGRESSION", "Expected a finite baseline score.")
        delta = round(current - previous, 2)
        if current < previous:
            return report(
                "FAIL_REGRESSION", f"Score regressed from {previous}% to {current}% (delta: {delta}%).",
                previous, current, delta=delta, regressions={"score_drop": round(previous - current, 2)},
            )
        if current == previous:
            return report("PASS", f"Score matches baseline ({current}%).", previous, current)
        gains = {"score_gain": delta}
        if update:
            _write_baseline(baseline_path, metric, score=current)
            message = f"Baseline ratcheted up to {current}%. Locked in improvement."
        else:
            message = (f"Baseline is stale! Score improved from {previous}% to {current}%. "
                       "Run with --update to lock in the higher baseline.")
    else:
        old = baseline.get("files")
        if not isinstance(old, dict):
            old = parse_defects_report(baseline)
        previous = int(baseline.get("total", sum(old.values())))
        delta = current - previous
        increases = {}
        gains = {}
        for path in dict.fromkeys([*files, *old]):
            change = files.get(path, 0) - int(old.get(path, 0))
            if change > 0:
                increases[path] = change
            elif change < 0:
                gains[path] = -change
        if increases:
            return report(
                "FAIL_REGRESSION",
                f"Quality regression detected! Findings increased by {sum(increases.values())} in {len(increases)} file(s).",
                previous, current, regressions=increases, improvements=gains,
            )
        if not gains:
            return report("PASS", "Ratchet check passed: findings match baseline.", previous, current, delta=0)
        resolved = sum(gains.values())
        if update:
            _write_baseline(baseline_path, metric, total=current, files={k: v for k, v in files.items() if v > 0})
            message = f"Baseline ratcheted down successfully! Locked in {resolved} resolved defect(s)."
        else:
            message = (f"Baseline is stale! {resolved} defect(s) resolved. "
                       "Run with --update to lock in the improved ratchet baseline.")

    return report("PASS" if update else "FAIL_STALE_BASELINE", message, previous, current,
                  delta=delta, ratcheted=update, improvements=gains)


def build_parser() -> argparse.ArgumentParser:
    """Builds CLI argument parser for ratchet_sentinel."""
    parser = argparse.ArgumentParser(
        description="Monotonic Quality Ratchet (Invariant 11 / Hashimoto Principle Sensor)"
    )
    parser.add_argument("--findings", required=True, type=str, help="Path to current findings JSON report")
    parser.add_argument(
        "--baseline",
        type=str,
        default="reports/ratchet_baseline.json",
        help="Path to persistent baseline JSON (default: reports/ratchet_baseline.json)",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="Ratchet down the baseline to lock in newly resolved debt",
    )
    parser.add_argument(
        "--metric",
        type=str,
        choices=["defects", "mutation-score", "coverage"],
        default="defects",
        help="Target metric type to evaluate (default: defects)",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=None,
        help="Enforce minimum absolute threshold alongside monotonicity",
    )
    parser.add_argument("--json", action="store_true", help="Output pure JSON report to stdout")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    report, exit_code = evaluate_ratchet(
        findings_path=args.findings,
        baseline_path=args.baseline,
        metric=args.metric,
        update=args.update,
        min_score=args.min_score,
    )

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = report["status"]
        if status == "PASS":
            print(f"[PASS] {report['message']}")
            print(f"Metric: {report['metric']} | Baseline: {report['baseline_total']} | Current: {report['current_total']}")
        elif status == "FAIL_STALE_BASELINE":
            print(f"[WARN/STALE] {report['message']}")
            print(f"Baseline: {report['baseline_total']} -> Current: {report['current_total']} (Delta: {report['delta']})")
        else:
            print(f"[FAIL_REGRESSION] {report['message']}")
            if report.get("regressions"):
                print("Regressions detected:")
                for target, diff in report["regressions"].items():
                    print(f"  - {target}: +{diff}")

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
