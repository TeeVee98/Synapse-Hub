# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-43 unit tests for M77 held-out QA harness lift pilot evaluator."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import pytest

from tools.report import harness_pilot as hp


def _make_manifest(
    count: int = 30,
    *,
    lift: float = 4.0,
    fake_passes: int = 0,
    domains: tuple[str, ...] = ("web_pom", "api_contract", "flaky_triage"),
    k1_deltas: list[float] | None = None,
    include_unscored: int = 0,
) -> dict[str, object]:
    tasks: list[dict[str, object]] = []
    for i in range(count):
        tasks.append({
            "task_id": f"p-{i}",
            "domain": domains[i % len(domains)],
            "lift_pt": lift,
            "fake_pass_regression": (i < fake_passes),
            "cost_usd": 0.02,
            "tokens": 100,
        })
    for j in range(include_unscored):
        tasks.append({
            "task_id": f"u-{j}",
            "domain": domains[0],
            "lift_pt": None,
            "fake_pass_regression": False,
            "cost_usd": 0.01,
            "tokens": 50,
        })
    return {
        "tasks": tasks,
        "k1_baseline_deltas": [1.0, 2.5] if k1_deltas is None else k1_deltas,
    }


def test_m77_tc43_allow_when_30_tasks_3_domains_above_noise_and_zero_fake_pass() -> None:
    """Positive: Valid 30-task pilot manifest across 3 domains returns ALLOW."""
    report = hp.evaluate_pilot_manifest(_make_manifest(30, lift=4.0, k1_deltas=[1.0, 2.5]))
    assert isinstance(report, hp.HarnessPilotReport)
    assert report.verdict == "ALLOW"
    assert report.tasks_evaluated == 30
    assert report.k1_noise_floor_pt == pytest.approx(1.5)
    assert report.mean_lift_pt == pytest.approx(4.0)
    assert report.lift_above_noise == pytest.approx(2.5)
    assert report.fake_pass_regressions == 0
    assert report.unscored_none_count == 0
    assert report.total_cost_usd == pytest.approx(0.6)
    assert report.total_tokens == 3000
    assert report.domain_counts == {"web_pom": 10, "api_contract": 10, "flaky_triage": 10}
    assert report.hold_reasons == ()
    with pytest.raises(FrozenInstanceError):
        report.verdict = "HOLD"  # type: ignore[misc]


def test_m77_tc43_hold_on_noise_floor_small_sample_missing_domain_and_fake_pass() -> None:
    # Lift <= noise floor -> HOLD
    r_noise = hp.evaluate_pilot_manifest(_make_manifest(30, lift=1.5, k1_deltas=[1.0, 2.5]))
    assert r_noise.verdict == "HOLD"
    assert r_noise.lift_above_noise == pytest.approx(0.0)
    assert "lift_within_k1_noise_floor" in r_noise.hold_reasons

    # < 30 tasks -> HOLD
    r_small = hp.evaluate_pilot_manifest(_make_manifest(29, lift=5.0))
    assert r_small.verdict == "HOLD"
    assert "insufficient_sample_size" in r_small.hold_reasons

    # Missing required domain -> HOLD
    r_dom = hp.evaluate_pilot_manifest(_make_manifest(30, lift=5.0, domains=("web_pom", "api_contract")))
    assert r_dom.verdict == "HOLD"
    assert "missing_required_domain" in r_dom.hold_reasons

    # Fake-pass regression -> HOLD
    r_fake = hp.evaluate_pilot_manifest(_make_manifest(30, lift=5.0, fake_passes=1))
    assert r_fake.verdict == "HOLD"
    assert r_fake.fake_pass_regressions == 1
    assert "fake_pass_regression_detected" in r_fake.hold_reasons

    # Missing k=1 baseline deltas (< 2) -> HOLD
    r_nok1 = hp.evaluate_pilot_manifest(_make_manifest(30, lift=5.0, k1_deltas=[1.0]))
    assert r_nok1.verdict == "HOLD"
    assert r_nok1.k1_noise_floor_pt is None
    assert "missing_k1_noise_floor" in r_nok1.hold_reasons


def test_m77_tc43_unscored_none_excluded_and_invalid_inputs_rejected() -> None:
    manifest = _make_manifest(30, lift=4.0, include_unscored=3)
    # Include a boolean lift_pt which must be treated as unscored
    manifest["tasks"].append({"task_id": "b1", "domain": "web_pom", "lift_pt": True, "cost_usd": 0.0, "tokens": 0})  # type: ignore[attr-defined]
    r = hp.evaluate_pilot_manifest(manifest)
    assert r.tasks_evaluated == 30
    assert r.unscored_none_count == 4
    assert r.mean_lift_pt == pytest.approx(4.0)
    assert r.total_cost_usd == pytest.approx(0.63)
    assert r.total_tokens == 3150

    with pytest.raises(ValueError, match="tasks"):
        hp.evaluate_pilot_manifest({"tasks": "not-a-list"})
    with pytest.raises(ValueError, match="k1_baseline_deltas"):
        hp.evaluate_pilot_manifest({"tasks": [], "k1_baseline_deltas": "bad"})
    empty = hp.evaluate_pilot_manifest({"tasks": [], "k1_baseline_deltas": []})
    assert empty.verdict == "HOLD"
    assert empty.tasks_evaluated == 0
    assert empty.mean_lift_pt == 0.0
    assert empty.k1_noise_floor_pt is None


def test_w0_03_rejects_nan_inf_duplicate_task_id_and_simulated_tasks() -> None:
    # 1. NaN or Inf in lift_pt or k1_baseline_deltas must HOLD, never ALLOW
    nan_manifest = _make_manifest(30, lift=4.0, k1_deltas=[1.0, 2.5])
    nan_manifest["tasks"][0]["lift_pt"] = float("nan")  # type: ignore[index]
    r_nan = hp.evaluate_pilot_manifest(nan_manifest)
    assert r_nan.verdict == "HOLD"
    assert "non_finite_metric" in r_nan.hold_reasons

    inf_manifest = _make_manifest(30, lift=4.0, k1_deltas=[1.0, float("inf")])
    r_inf = hp.evaluate_pilot_manifest(inf_manifest)
    assert r_inf.verdict == "HOLD"
    assert "non_finite_metric" in r_inf.hold_reasons

    neg_inf_cost = _make_manifest(30, lift=4.0, k1_deltas=[1.0, 2.5])
    neg_inf_cost["tasks"][0]["cost_usd"] = float("-inf")  # type: ignore[index]
    r_cost_inf = hp.evaluate_pilot_manifest(neg_inf_cost)
    assert r_cost_inf.verdict == "HOLD"
    assert "non_finite_metric" in r_cost_inf.hold_reasons

    # 2. 30 duplicate task_ids must HOLD with tasks_evaluated == 1
    dup_tasks = [
        {
            "task_id": "dup-0",
            "domain": ("web_pom", "api_contract", "flaky_triage")[i % 3],
            "lift_pt": 5.0,
            "fake_pass_regression": False,
            "cost_usd": 0.01,
            "tokens": 10,
        }
        for i in range(30)
    ]
    r_dup = hp.evaluate_pilot_manifest({"tasks": dup_tasks, "k1_baseline_deltas": [1.0, 2.0]})
    assert r_dup.verdict == "HOLD"
    assert r_dup.tasks_evaluated == 1
    assert "duplicate_task_id" in r_dup.hold_reasons
    assert "insufficient_sample_size" in r_dup.hold_reasons

    # 3. Simulated/demo/probe_mode tasks cannot inflate lift or sample count
    mixed_tasks: list[dict[str, object]] = []
    for i in range(15):
        mixed_tasks.append({
            "task_id": f"sim-{i}",
            "domain": ("web_pom", "api_contract", "flaky_triage")[i % 3],
            "lift_pt": 5.0,
            "simulated": True if i < 5 else False,
            "demo": True if 5 <= i < 10 else False,
            "probe_mode": "synthetic" if i >= 10 else "",
        })
    for i in range(15):
        mixed_tasks.append({
            "task_id": f"real-{i}",
            "domain": ("web_pom", "api_contract", "flaky_triage")[i % 3],
            "lift_pt": 0.2,
        })
    r_mixed = hp.evaluate_pilot_manifest({"tasks": mixed_tasks, "k1_baseline_deltas": [0.0, 1.0]})
    assert r_mixed.verdict == "HOLD"
    assert r_mixed.tasks_evaluated == 15
    assert "simulated_tasks_excluded" in r_mixed.hold_reasons
    assert "insufficient_sample_size" in r_mixed.hold_reasons

    # Even with 30 unique real tasks, mixing in 1 simulated task forces HOLD
    plus_sim = _make_manifest(30, lift=4.0, k1_deltas=[1.0, 2.5])
    plus_sim["tasks"].append({"task_id": "extra-sim", "domain": "web_pom", "lift_pt": 9.0, "mode": "demo"})  # type: ignore[attr-defined]
    r_plus_sim = hp.evaluate_pilot_manifest(plus_sim)
    assert r_plus_sim.verdict == "HOLD"
    assert r_plus_sim.tasks_evaluated == 30
    assert "simulated_tasks_excluded" in r_plus_sim.hold_reasons


def test_resilience_top_level_simulated_and_non_mapping_entries() -> None:
    """Resilience: Top-level simulated manifest flag and malformed entries fail closed deterministically."""
    manifest = _make_manifest(30, lift=4.0, k1_deltas=[1.0, 2.5])
    manifest["simulated"] = True
    manifest["tasks"].append("bad-entry")  # type: ignore[attr-defined]
    r1 = hp.evaluate_pilot_manifest(manifest)
    r2 = hp.evaluate_pilot_manifest(manifest)
    assert r1 == r2
    assert r1.verdict == "HOLD"
    assert "simulated_tasks_excluded" in r1.hold_reasons

    # Whitespace/empty task_id or non-str task_id handled safely without crashing
    m_blank = _make_manifest(30, lift=4.0, k1_deltas=[1.0, 2.5])
    m_blank["tasks"][0]["task_id"] = "   "  # type: ignore[index]
    m_blank["tasks"][1]["task_id"] = "   "  # type: ignore[index]
    r_blank = hp.evaluate_pilot_manifest(m_blank)
    assert r_blank.verdict == "ALLOW"
    assert r_blank.tasks_evaluated == 30
