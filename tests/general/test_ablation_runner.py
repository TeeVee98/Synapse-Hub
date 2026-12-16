#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Consolidated ablation runner and publication contract tests."""

from __future__ import annotations

import json
import sys
import pytest
from benchmarks.qa_eval import ablation_runner
from benchmarks.qa_eval.ablation_runner import (
    load_all_challenges,
    DeterministicAblationEngine,
    AblationBenchmarkHarness,
    calculate_cost_flash,
)
import re
from pathlib import Path


# === Consolidated from tests/general/test_ablation_runner.py ===

class TestAblationDataset:
    def test_load_all_challenges_has_100_vectors(self):
        challenges = load_all_challenges()
        assert len(challenges) == 100, f"Expected exactly 100 challenges, but found {len(challenges)}"

    def test_all_challenges_have_required_schema_fields(self):
        challenges = load_all_challenges()
        required_keys = {"id", "name", "category", "difficulty", "failure_vector", "expected_resolution"}
        for c in challenges:
            missing = required_keys - set(c.keys())
            assert not missing, f"Challenge {c.get('id')} missing keys: {missing}"

    def test_cost_calculation_gemini_flash(self):
        cost = calculate_cost_flash(prompt_tokens=1_000_000, completion_tokens=1_000_000)
        assert cost == 0.375


class TestDeterministicAblationEngine:
    @pytest.fixture
    def sample_challenge(self):
        return {
            "id": "QA-CHALLENGE-TEST",
            "name": "Mock Challenge",
            "category": "locator_drift",
            "difficulty": "MEDIUM",
            "failure_vector": {
                "type": "LOCATOR_DRIFT",
                "broken_locator": "button.submit",
                "dom_snapshot": "<button id='submit-order' data-testid='submit-order-btn'>Submit</button>",
            },
            "expected_resolution": {
                "healed_locator": "[data-testid='submit-order-btn']",
                "strategy": "AOM_ROLE_OR_TESTID",
            },
        }

    def test_c0_unassisted_baseline(self, sample_challenge):
        engine = DeterministicAblationEngine()
        out = engine.evaluate_c0(sample_challenge)
        assert out["tier"] == "C0"
        assert out["prompt_tokens"] >= 400

    def test_c2_kills_fake_pass_tautology(self):
        engine = DeterministicAblationEngine()
        tautology_challenge = {
            "id": "QA-TAUTOLOGY-TEST",
            "name": "Tautology",
            "category": "fake_pass_tautology",
            "failure_vector": {"code_snippet": "assert true == true;"},
            "expected_resolution": {"healed_code": "assert response.status == 200;"},
        }
        out_c0 = engine.evaluate_c0(tautology_challenge)
        out_c2 = engine.evaluate_c2(tautology_challenge)
        assert out_c0["false_pass"] is True
        assert out_c2["false_pass"] is False
        assert out_c2["status"] == "FAILED"

    def test_c3_slashes_context_window(self, sample_challenge):
        engine = DeterministicAblationEngine()
        out_c2 = engine.evaluate_c2(sample_challenge)
        out_c3 = engine.evaluate_c3(sample_challenge)
        assert out_c3["prompt_tokens"] < out_c2["prompt_tokens"] * 0.35
        assert out_c3["latency_sec"] < out_c2["latency_sec"]

    def test_c5_monolith_incurs_complexity_tax(self, sample_challenge):
        engine = DeterministicAblationEngine()
        out_c3 = engine.evaluate_c3(sample_challenge)
        out_c5 = engine.evaluate_c5(sample_challenge)
        assert out_c5["latency_sec"] > out_c3["latency_sec"] * 5
        assert out_c5["total_tokens"] > out_c3["total_tokens"] * 4


class TestAblationHarness:
    def test_pareto_classification(self):
        harness = AblationBenchmarkHarness()
        mock_summary = {
            "C0": {"pass_rate_pct": 5.0, "mean_latency_sec": 1.60, "mean_cost_usd": 0.00018, "hidr_pct": 0.0},
            "C1": {"pass_rate_pct": 64.0, "mean_latency_sec": 1.93, "mean_cost_usd": 0.00022, "hidr_pct": 0.0},
            "C2": {"pass_rate_pct": 88.0, "mean_latency_sec": 2.00, "mean_cost_usd": 0.00022, "hidr_pct": 0.0},
            "C3": {"pass_rate_pct": 100.0, "mean_latency_sec": 0.68, "mean_cost_usd": 0.00004, "hidr_pct": 0.0},
            "C4": {"pass_rate_pct": 100.0, "mean_latency_sec": 3.83, "mean_cost_usd": 0.00015, "hidr_pct": 0.0},
            "C5": {"pass_rate_pct": 100.0, "mean_latency_sec": 15.28, "mean_cost_usd": 0.00063, "hidr_pct": 0.0},
        }
        pareto = harness._classify_pareto(mock_summary)
        assert pareto["C3"]["is_pareto_optimal"] is True
        assert pareto["C4"]["is_pareto_optimal"] is False
        assert pareto["C5"]["is_pareto_optimal"] is False
        mock_summary["C4"]["mean_cost_usd"] = 0.00001
        assert harness._classify_pareto(mock_summary)["C4"]["is_pareto_optimal"] is True

    def test_positive_partial_replay_report_uses_same_evidence(self, monkeypatch, tmp_path):
        monkeypatch.setattr(ablation_runner, "REPORTS_DIR", str(tmp_path))
        harness = AblationBenchmarkHarness()
        harness.challenges = [
            {
                "id": "match",
                "category": "locator_drift",
                "failure_vector": {"dom_snapshot": "<button data-testid='submit'>Go</button>"},
                "expected_resolution": {"healed_locator": "[data-testid='submit']"},
            },
            {"id": "unknown", "category": "unmapped", "failure_vector": {}},
        ]
        result = harness.run_all(["C3"])
        published = json.loads((tmp_path / "ablation_results.json").read_text(encoding="utf-8"))
        report = (tmp_path / "ABLATION_REPORT.md").read_text(encoding="utf-8")
        assert result == published
        assert result["evidence_mode"] == "deterministic_replay"
        assert result["total_challenges"] == 2
        assert result["summary"]["C3"]["total_passed"] == 1
        assert result["summary"]["C3"]["pass_rate_pct"] == 50.0
        assert result["summary"]["C3"]["mean_tokens_per_task"] > 0
        assert "| C3 |" in report
        assert "| C0 |" not in report
        assert "50.0%" in report
        assert "Estimated" in report

    @pytest.mark.parametrize("challenge", [
        {"category": "unmapped", "failure_vector": {}},
        {"category": "locator_drift", "failure_vector": {
            "dom_snapshot": "<button data-testid='wrong'>Go</button>"},
         "expected_resolution": {"healed_locator": "[data-testid='target']"}},
        {"category": "locator_drift", "failure_vector": {
            "dom_snapshot": "<i data-testid='x'></i><i data-testid='x'></i>"},
         "expected_resolution": {"healed_locator": "[data-testid='x']"}},
        {"category": "negative_control", "failure_vector": {},
         "expected_resolution": {"strategy": "REPORT_AUT_DEFECT"}},
        {"category": "fake_pass_tautology", "failure_vector": {
            "code_snippet": "assert x == x"}, "expected_resolution": {"healed_code": "assert x == 1"}},
    ])
    def test_negative_replay_requires_candidate_evidence(self, challenge):
        engine = DeterministicAblationEngine()
        for tier in ("c2", "c3", "c4", "c5"):
            verdict = getattr(engine, f"evaluate_{tier}")(challenge)
            assert verdict["status"] != "PASSED"
            assert verdict["resolved"] is False

    def test_boundary_empty_dataset_and_null_input(self):
        engine = DeterministicAblationEngine()
        assert engine.evaluate_c3({"category": None, "failure_vector": None})["status"] == "UNSUPPORTED"
        harness = AblationBenchmarkHarness()
        harness.challenges = []
        with pytest.raises(ValueError, match="No replay challenges"):
            harness.run_all(["C3"])

    def test_cli_live_mode_requires_receipts(self, monkeypatch, capsys, tmp_path):
        monkeypatch.setattr(ablation_runner, "REPORTS_DIR", str(tmp_path))
        monkeypatch.setattr(sys, "argv", ["ablation_runner.py", "--mode", "live", "--json"])
        assert ablation_runner.main() == 2
        message = json.loads(capsys.readouterr().out)
        assert message["status"] == "UNSUPPORTED"
        assert "receipts" in message["error"]
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.parametrize(("dom", "selector", "status"), [
        ("<div id='plain' data-testid='specific'></div>", "#plain", "PASSED"),
        ("<div id='bad.value'></div>", "#bad.value", "FAILED"),
        ("<div id='also'><div id='also'>", "#also", "FAILED"),
        (" ", "#any", "UNSUPPORTED"),
        ("<div id='exists'>", None, "UNSUPPORTED"),
    ])
    def test_locator_replay_observes_supported_attributes(self, dom, selector, status):
        verdict = DeterministicAblationEngine().evaluate_c0({
            "category": "locator_drift",
            "failure_vector": {"dom_snapshot": dom},
            "expected_resolution": {"healed_locator": selector},
        })
        assert verdict["status"] == status
        assert verdict["harness_defect"] is False

    def test_invalid_replay_tier_does_not_write_reports(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(ablation_runner, "REPORTS_DIR", str(tmp_path))
        monkeypatch.setattr(ablation_runner, "load_all_challenges", lambda: [])
        monkeypatch.setattr(sys, "argv", ["ablation_runner.py", "--json"])
        assert ablation_runner.main() == 2
        assert json.loads(capsys.readouterr().out)["status"] == "ERROR"
        assert not list(tmp_path.iterdir())

    @pytest.mark.parametrize("reports_unknown_declaration", [False, True])
    def test_malformed_dom_snapshot_stays_unresolved(self, monkeypatch, reports_unknown_declaration):
        if reports_unknown_declaration:
            # Newer CPython reports a marked section through unknown_decl and continues.
            def report_marked_section(parser, start):
                end = parser.rawdata.index(">", start)
                parser.unknown_decl(parser.rawdata[start + 3:end - 1])
                return end + 1

            monkeypatch.setattr(ablation_runner._LocatorSnapshot, "parse_html_declaration", report_marked_section)
        verdict = DeterministicAblationEngine().evaluate_c3({
            "category": "locator_drift",
            "failure_vector": {"dom_snapshot": "<![invalid]><div id='target'></div>"},
            "expected_resolution": {"healed_locator": "#target"},
        })
        assert verdict["status"] == "UNSUPPORTED"
        assert verdict["resolved"] is False


# === Consolidated from tests/general/test_ablation_publication.py ===

REPORTS = Path(__file__).resolve().parents[2] / "benchmarks" / "qa_eval" / "reports"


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
