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
