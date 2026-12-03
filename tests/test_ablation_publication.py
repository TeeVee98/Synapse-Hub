# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Consistency checks for the tracked replay publication."""

import json
import re
from pathlib import Path

from benchmarks.qa_eval.ablation_runner import load_all_challenges


REPORTS = Path(__file__).resolve().parents[1] / "benchmarks" / "qa_eval" / "reports"


def test_published_report_consistency():
    """Reconcile positive results, negative outcomes, the denominator boundary and CLI JSON output."""
    payload = json.loads((REPORTS / "ablation_results.json").read_text(encoding="utf-8"))
    report = (REPORTS / "ABLATION_REPORT.md").read_text(encoding="utf-8")
    assert payload["evidence_mode"] == "deterministic_replay"
    assert set(payload["estimated_metrics"]) == {"latency_sec", "total_tokens", "cost_usd"}
    assert payload["measured_metric"] == "eval_duration_sec"
    total = payload["total_challenges"]
    assert total == len(load_all_challenges())
    assert total > 0
    assert payload["timestamp"] in report

    # Positive and negative outcomes share the same denominator.
    rows = {
        parts[0]: parts[1:]
        for line in report.splitlines()
        if re.match(r"^\| C[0-5] \|", line)
        for parts in [[part.strip() for part in line.strip("|").split("|")]]
    }
    chart = dict(re.findall(r"^(C[0-5]) +([0-9.]+)%", report, re.MULTILINE))
    assert set(rows) == set(chart) == set(payload["summary"])
    for tier, summary in payload["summary"].items():
        passed = summary["total_passed"]
        unsupported = summary["total_unsupported"]

        # Boundary and CLI output checks use the declared JSON totals.
        assert 0 <= passed <= total - unsupported
        assert 0 <= unsupported <= total
        assert summary["pass_rate_pct"] == round(100 * passed / total, 1)
        assert float(chart[tier]) == summary["pass_rate_pct"]
        assert rows[tier] == [
            summary["name"], f"{passed} / {total}", str(unsupported),
            f"{summary['pass_rate_pct']:.1f}%", f"{summary['mean_latency_sec']:.3f}",
            str(summary["mean_tokens_per_task"]), f"{summary['mean_cost_usd']:.6f}",
            f"{summary['hidr_pct']:.1f}%", f"{summary['eval_duration_sec']:.3f}",
            payload["pareto_analysis"][tier]["action"],
        ]
