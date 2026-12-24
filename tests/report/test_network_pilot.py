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
