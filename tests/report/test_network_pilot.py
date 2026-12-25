# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-60 unit tests for M95 Global Knowledge Network pilot readiness gate."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import pytest

from tools.report import network_pilot as npilot


def _passing_manifest(*, evidence_kind: str = "github_staging") -> dict[str, object]:
    return {
        "evidence_kind": evidence_kind,
        "tasks": [
            {
                "domain": dom,
                "lift_pt": 3.5,
                "fake_pass_regression": False,
                "cost_usd": 0.01,
                "tokens": 50,
            }
            for dom in ("web_pom", "api_contract", "flaky_triage")
            for _ in range(10)
        ],
        "k1_baseline_deltas": [1.0, 2.0],
        "leaks": 0,
        "unauthorized": 0,
        "cross_repo_reads": 0,
        "revoked_used": 0,
        "unverified_admitted": 0,
        "accepted": 30,
        "signoffs": {"qa": True, "privacy": True, "maintainer": True},
    }


def test_m95_tc60_eligible_only_with_real_github_pilot_zero_safety_defects_and_three_signoffs() -> None:
    rep = npilot.evaluate_network_pilot(_passing_manifest())
    assert isinstance(rep, npilot.NetworkPilotReport)
    assert rep.eligible is True
    assert rep.verdict == "ALLOW"
    assert rep.leaks == 0
    assert rep.unauthorized == 0
    assert rep.accepted == 30
    assert rep.hold_reasons == ()
    with pytest.raises(FrozenInstanceError):
        rep.eligible = False  # type: ignore[misc]


def test_m95_tc60_holds_on_synthetic_missing_signoffs_safety_failure_or_noise_floor() -> None:
    # Synthetic evidence alone cannot qualify live enablement
    syn = npilot.evaluate_network_pilot(_passing_manifest(evidence_kind="synthetic"))
    assert syn.eligible is False and syn.verdict == "HOLD"
    assert "synthetic_evidence_only" in syn.hold_reasons

    # Missing independent sign-offs hold
    m_sig = _passing_manifest()
    m_sig["signoffs"] = {"qa": True, "privacy": False, "maintainer": True}
    assert "missing_independent_signoffs" in npilot.evaluate_network_pilot(m_sig).hold_reasons

    # Any leak, unauthorized write, cross-repo read, revoked used, or unverified admission holds
    for key in ("leaks", "unauthorized", "cross_repo_reads", "revoked_used", "unverified_admitted"):
        m_bad = _passing_manifest()
        m_bad[key] = 1
        r_bad = npilot.evaluate_network_pilot(m_bad)
        assert r_bad.eligible is False and r_bad.verdict == "HOLD"
        assert f"{key}_nonzero" in r_bad.hold_reasons

    # Insufficient domain coverage (< 10 per domain) holds
    m_dom = _passing_manifest()
    m_dom["tasks"] = m_dom["tasks"][1:]  # type: ignore[index]
    assert "insufficient_domain_tasks" in npilot.evaluate_network_pilot(m_dom).hold_reasons

    # Lift within noise floor holds
    m_noise = _passing_manifest()
    m_noise["k1_baseline_deltas"] = [0.0, 5.0]
    assert "lift_within_k1_noise_floor" in npilot.evaluate_network_pilot(m_noise).hold_reasons
    assert npilot.evaluate_network_pilot({"evidence_kind": "synthetic", "tasks": []}).eligible is False

    # Bool / negative counters fail closed as nonzero safety defect
    m_bool = _passing_manifest()
    m_bool["leaks"] = True
    m_bool["accepted"] = -5
    r_bool = npilot.evaluate_network_pilot(m_bool)
    assert r_bool.leaks == 1 and r_bool.accepted == 0 and r_bool.eligible is False
    # github_pilot evidence kind accepted when all gates pass
    assert npilot.evaluate_network_pilot(_passing_manifest(evidence_kind="github_pilot")).eligible is True
    # Missing signoffs dict holds
    m_nosig = _passing_manifest()
    m_nosig.pop("signoffs")
    assert "missing_independent_signoffs" in npilot.evaluate_network_pilot(m_nosig).hold_reasons


def test_w5_03b_positive_negative_boundary_and_resilience_domain_metrics() -> None:
    """W5-03b (RC-082): NetworkPilotReport exposes per-domain findings, misses, false positives, duration, and rejections."""
    # Positive: aggregate optional per-task domain counters accurately
    manifest = _passing_manifest()
    tasks = list(manifest["tasks"])  # type: ignore[arg-type]
    tasks[0] = {
        **tasks[0],
        "confirmed_findings": 3,
        "missed_defects": 1,
        "false_positives": 2,
        "duration_ms": 150,
        "rejected_lessons": 4,
    }
    tasks[1] = {
        **tasks[1],
        "confirmed_findings": 2,
        "duration_ms": 50,
    }
    manifest["tasks"] = tasks
    rep = npilot.evaluate_network_pilot(manifest)
    assert rep.domain_metrics["web_pom"] == {
        "confirmed_findings": 5,
        "missed_defects": 1,
        "false_positives": 2,
        "duration_ms": 200,
        "rejected_lessons": 4,
    }
    assert rep.domain_metrics["api_contract"] == {
        "confirmed_findings": 0,
        "missed_defects": 0,
        "false_positives": 0,
        "duration_ms": 0,
        "rejected_lessons": 0,
    }

    # Negative: explicit invalid domain_metrics entry (bool or negative) fails closed with invalid_domain_metrics
    m_bad = _passing_manifest()
    m_bad["domain_metrics"] = {
        "web_pom": {"confirmed_findings": True, "missed_defects": -1},
    }
    r_bad = npilot.evaluate_network_pilot(m_bad)
    assert r_bad.eligible is False and r_bad.verdict == "HOLD"
    assert "invalid_domain_metrics" in r_bad.hold_reasons

    # Boundary: explicit domain_metrics dict overrides zero-default task counters cleanly
    m_override = _passing_manifest()
    m_override["domain_metrics"] = {
        "flaky_triage": {
            "confirmed_findings": 7,
            "missed_defects": 0,
            "false_positives": 0,
            "duration_ms": 420,
            "rejected_lessons": 1,
        }
    }
    r_ovr = npilot.evaluate_network_pilot(m_override)
    assert r_ovr.eligible is True
    assert r_ovr.domain_metrics["flaky_triage"]["confirmed_findings"] == 7
    assert r_ovr.domain_metrics["flaky_triage"]["duration_ms"] == 420
    assert r_ovr.domain_metrics["flaky_triage"]["rejected_lessons"] == 1

    # Resilience: empty / malformed task rows do not crash and yield empty domain_metrics
    r_empty = npilot.evaluate_network_pilot({"evidence_kind": "synthetic", "tasks": []})
    assert r_empty.domain_metrics == {}
    assert r_empty.eligible is False


def test_w5_03b_network_pilot_validation_boundaries() -> None:
    """W5-03b (RC-082): Kill surviving validation mutants on non-negative counters and domain_metrics parsing."""
    # Valid 0 counter in task row stays valid and eligible
    m_zero = _passing_manifest()
    t0 = list(m_zero["tasks"])  # type: ignore[arg-type]
    t0[0] = {**t0[0], "confirmed_findings": 0, "missed_defects": 0, "false_positives": 0, "duration_ms": 0, "rejected_lessons": 0}
    m_zero["tasks"] = t0
    r_zero = npilot.evaluate_network_pilot(m_zero)
    assert r_zero.eligible is True and r_zero.domain_metrics["web_pom"]["confirmed_findings"] == 0

    # Invalid task counters: bool, negative, non-int string
    for bad_val in (True, -1, "bad"):
        m_t = _passing_manifest()
        tt = list(m_t["tasks"])  # type: ignore[arg-type]
        tt[0] = {**tt[0], "confirmed_findings": bad_val}
        m_t["tasks"] = tt
        r_t = npilot.evaluate_network_pilot(m_t)
        assert r_t.eligible is False and "invalid_domain_metrics" in r_t.hold_reasons

    # Invalid explicit domain_metrics container, entry, key, and entry values
    for bad_dm in (
        "not-a-mapping",
        {"web_pom": "not-a-mapping"},
        {"   ": {"confirmed_findings": 1}},
        {"web_pom": {"duration_ms": -1}},
        {"web_pom": {"duration_ms": True}},
        {"web_pom": {"duration_ms": "slow"}},
    ):
        m_dm = _passing_manifest()
        m_dm["domain_metrics"] = bad_dm
        r_dm = npilot.evaluate_network_pilot(m_dm)
        assert r_dm.eligible is False and "invalid_domain_metrics" in r_dm.hold_reasons

    # Explicit domain_metrics with 0 stays valid
    m_dm_ok = _passing_manifest()
    m_dm_ok["domain_metrics"] = {"web_pom": {"confirmed_findings": 0}}
    assert npilot.evaluate_network_pilot(m_dm_ok).eligible is True

    # Top-level _nonneg_int rejects negative and non-int string
    for bad_top in (-1, "oops", True):
        m_top = _passing_manifest()
        m_top["leaks"] = bad_top
        r_top = npilot.evaluate_network_pilot(m_top)
        assert r_top.leaks == 1 and r_top.eligible is False and "leaks_nonzero" in r_top.hold_reasons


def _counterfactual_manifest(*, evidence_kind: str = "github_staging") -> dict[str, object]:
    base = _passing_manifest(evidence_kind=evidence_kind)
    base["tasks"] = [
        {**t, "task_id": f"{t['domain']}-eval-{i % 10}"}  # type: ignore[index]
        for i, t in enumerate(base["tasks"])  # type: ignore[arg-type]
    ]
    base["train_ids"] = [f"train-{i}" for i in range(10)]
    base["eval_ids"] = [f"{dom}-eval-{i}" for dom in ("web_pom", "api_contract", "flaky_triage") for i in range(10)]
    base["local_budget"] = {"model": "m1", "runner": "r1", "max_cost_usd": 5.0, "max_time_sec": 300}
    base["shared_budget"] = {"model": "m1", "runner": "r1", "max_cost_usd": 5.0, "max_time_sec": 300}
    base["safety_regressions"] = 0
    return base


def test_m47_positive_counterfactual_trial_allows_disjoint_matched_verified() -> None:
    """M47 positive: disjoint split, matched budgets, real pilot, positive gain above noise yields ALLOW."""
    from tools.report import harness_pilot as hp

    ok_split, s_err = hp.validate_disjoint_split(["tr-1", "tr-2"], ["ev-1", "ev-2"])
    assert ok_split is True and s_err == ()
    ok_b, b_err = hp.check_matched_budgets(
        {"model": "m1", "runner": "r1", "max_cost_usd": 2.0, "max_time_sec": 120},
        {"model": "m1", "runner": "r1", "max_cost_usd": 2.0, "max_time_sec": 120},
    )
    assert ok_b is True and b_err == ()

    trial = npilot.evaluate_counterfactual_trial(
        _counterfactual_manifest(), candidate_sha="sha-47", evidence_digest="e" * 64
    )
    assert isinstance(trial, npilot.LearningTrial)
    with pytest.raises(FrozenInstanceError):
        trial.verdict = "ALLOW"  # type: ignore[misc]
    assert trial.status == "allow"
    assert trial.verdict == "ALLOW"
    assert trial.net_gain > 0.0
    assert trial.candidate_sha == "sha-47"
    assert trial.evidence_digest == "e" * 64
    assert trial.hold_reasons == ()
    assert trial.attribution["tasks_evaluated"] == 30
    assert trial.attribution["evidence_kind"] == "github_staging"


def test_m47_negative_leakage_mismatch_synthetic_and_safety_regression_hold() -> None:
    """M47 negative: overlap, budget mismatch, synthetic, and safety regression force HOLD even with positive gain."""
    # Train/eval ID leakage
    m_leak = _counterfactual_manifest()
    m_leak["train_ids"] = ["train-0", "web_pom-eval-0"]
    r_leak = npilot.evaluate_counterfactual_trial(m_leak, candidate_sha="s", evidence_digest="e" * 64)
    assert r_leak.verdict == "HOLD" and r_leak.status == "hold"
    assert r_leak.net_gain > 0.0
    assert "train_eval_leakage" in r_leak.hold_reasons

    # Budget mismatch across model, runner, cost, time
    m_bud = _counterfactual_manifest()
    m_bud["shared_budget"] = {"model": "m2", "runner": "r2", "max_cost_usd": 9.0, "max_time_sec": 600}
    r_bud = npilot.evaluate_counterfactual_trial(m_bud, candidate_sha="s", evidence_digest="e" * 64)
    assert r_bud.verdict == "HOLD"
    assert "model_mismatch" in r_bud.hold_reasons
    assert "runner_mismatch" in r_bud.hold_reasons
    assert "cost_budget_mismatch" in r_bud.hold_reasons
    assert "time_budget_mismatch" in r_bud.hold_reasons

    # Safety regression blocks activation even when mean lift rises
    m_safe = _counterfactual_manifest()
    m_safe["safety_regressions"] = 1
    r_safe = npilot.evaluate_counterfactual_trial(m_safe, candidate_sha="s", evidence_digest="e" * 64)
    assert r_safe.verdict == "HOLD" and r_safe.net_gain > 0.0
    assert "safety_regression_detected" in r_safe.hold_reasons

    # Synthetic evidence stays HOLD
    r_syn = npilot.evaluate_counterfactual_trial(
        _counterfactual_manifest(evidence_kind="synthetic"), candidate_sha="s", evidence_digest="e" * 64
    )
    assert r_syn.verdict == "HOLD"
    assert "synthetic_evidence_only" in r_syn.hold_reasons


def test_m47_boundary_empty_duplicate_and_invalid_budgets() -> None:
    """M47 boundary: empty splits, duplicate IDs, bool/zero budgets fail closed."""
    from tools.report import harness_pilot as hp

    ok_e, err_e = hp.validate_disjoint_split([], ["ev-1"])
    assert ok_e is False and "empty_split" in err_e
    ok_d, err_d = hp.validate_disjoint_split(["t1", "t1"], ["ev-1"])
    assert ok_d is False and "duplicate_split_id" in err_d
    ok_bad, err_bad = hp.check_matched_budgets(
        {"model": "m1", "runner": "r1", "max_cost_usd": True, "max_time_sec": 0},
        {"model": "m1", "runner": "r1", "max_cost_usd": 1.0, "max_time_sec": 60},
    )
    assert ok_bad is False and "invalid_budget" in err_bad
    ok_empty_m, err_empty_m = hp.check_matched_budgets(
        {"model": "", "runner": "r1", "max_cost_usd": 1.0, "max_time_sec": 60},
        {"model": "", "runner": "r1", "max_cost_usd": 1.0, "max_time_sec": 60},
    )
    assert ok_empty_m is False and "model_mismatch" in err_empty_m

    # Bool safety_regressions fails closed
    m_bool = _counterfactual_manifest()
    m_bool["safety_regressions"] = True
    assert "safety_regression_detected" in npilot.evaluate_counterfactual_trial(
        m_bool, candidate_sha="s", evidence_digest="e" * 64
    ).hold_reasons


def test_m47_resilience_underpowered_or_missing_manifest_fields_hold() -> None:
    """M47 resilience: missing split/budget/tasks hold cleanly without crashing."""
    rep = npilot.evaluate_counterfactual_trial(
        {"evidence_kind": "synthetic", "tasks": []}, candidate_sha="sha-empty", evidence_digest="0" * 64
    )
    assert rep.status == "hold"
    assert rep.verdict == "HOLD"
    assert rep.net_gain == 0.0
    assert "empty_split" in rep.hold_reasons
    assert "synthetic_evidence_only" in rep.hold_reasons
    assert "insufficient_sample_size" in rep.hold_reasons
