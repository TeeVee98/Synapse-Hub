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
