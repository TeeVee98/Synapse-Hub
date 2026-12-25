# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Tests for v8.0.0 M49 deterministic release policy evaluation and replay."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tools.orchestration.qa_lifecycle import RetestReceipt
from tools.orchestration.qa_merge import RunBundle
from tools.orchestration.qa_policy import (
    CandidateEvidence,
    Decision,
    PolicyException,
    ReleasePolicy,
    ReleaseReceipt,
    evaluate_release_policy,
    evaluate_ship_eligibility,
    gate_status,
    load_decision,
    load_policy_with_pack,
    persist_decision,
    replay_adjudicated_builds,
    sign_policy_exception,
    verify_decision_for_destination,
    verify_rc_evidence_manifest,
)
from tools.orchestration.qa_sync import ReplicaState
from tools.orchestration.qa_view import QualityView

_NOW = "2026-12-23T02:00:00Z"
_FRESH = "2026-12-23T01:58:00Z"
_STALE = "2026-12-23T00:30:00Z"
_SHA = "a" * 40
_DIGEST = "b" * 64
_KEY = b"synapse-release-policy-key-32byt"


def _base_policy(**overrides: Any) -> ReleasePolicy:
    data: dict[str, Any] = {
        "project": "demo",
        "policy_version": "v1",
        "required_environments": ("staging",),
        "critical_cases": ("case_checkout", "case_login"),
        "allowed_targets": ("staging", "npm", "pypi", "vscode", "release"),
        "max_staleness_s": 300,
        "require_review_approval": True,
        "max_open_severe_issues": 0,
    }
    data.update(overrides)
    return ReleasePolicy(**data)


def _base_evidence(**overrides: Any) -> CandidateEvidence:
    bundle = RunBundle(
        manifest_id="man-1",
        received=2,
        missing=0,
        verdict="passed",
        workers=("worker-1",),
        attempts=(),
    )
    replica = ReplicaState(
        project="demo",
        cursor="10",
        watermark=10,
        pending=0,
        conflicts=0,
        lag_ms=0,
        stale=False,
    )
    view = QualityView(project="demo", watermark="10", incomplete=0, stale=False)
    data: dict[str, Any] = {
        "project": "demo",
        "build_sha": _SHA,
        "source_ref": "refs/heads/main",
        "artifact_digest": _DIGEST,
        "target": "staging",
        "attempt": "1",
        "recorded_utc": _FRESH,
        "environments_passed": ("staging",),
        "critical_results": (("case_checkout", "passed"), ("case_login", "passed")),
        "run_bundle": bundle,
        "replica_state": replica,
        "quality_view": view,
        "retest_receipts": (),
        "open_severe_issues": 0,
        "review_approved": True,
        "tampered": False,
        "override_requested": False,
        "exceptions": (),
        "evidence_links": ("runs/r1.json",),
    }
    data.update(overrides)
    return CandidateEvidence(**data)


def test_positive_allow_is_deterministic_and_persists_cleanly(tmp_path: Path) -> None:
    policy = _base_policy()
    evidence = _base_evidence()

    d1 = evaluate_release_policy(policy, evidence, now_utc=_NOW)
    d2 = evaluate_release_policy(policy, evidence, now_utc=_NOW)
    assert isinstance(d1, Decision)
    assert d1 == d2
    assert d1.outcome == "ALLOW"
    assert d1.build_sha == _SHA
    assert d1.policy_hash == policy.policy_hash()
    assert d1.binding_digest
    assert d1.reasons == ("policy_satisfied",)

    # Read-only status on empty workspace creates no .synapse files
    empty = gate_status(tmp_path)
    assert empty["decisions"] == 0
    assert not (tmp_path / ".synapse").exists()

    saved = persist_decision(tmp_path, d1)
    assert saved.is_file()
    loaded = load_decision(tmp_path, d1.decision_id)
    assert loaded == d1
    assert gate_status(tmp_path, project="demo")["allow_count"] == 1

    receipt = verify_decision_for_destination(
        d1,
        expected_build_sha=_SHA,
        expected_artifact_digest=_DIGEST,
        expected_target="staging",
        expected_policy_hash=policy.policy_hash(),
        destination="staging",
    )
    assert isinstance(receipt, ReleaseReceipt)
    assert receipt.allowed is True

    mismatch = verify_decision_for_destination(
        d1,
        expected_build_sha="c" * 40,
        expected_artifact_digest=_DIGEST,
        expected_target="staging",
        expected_policy_hash=policy.policy_hash(),
        destination="staging",
    )
    assert mismatch.allowed is False
    assert mismatch.reason == "decision_binding_mismatch"


@pytest.mark.parametrize(
    ("ev_overrides", "expected_outcome", "expected_reason"),
    [
        ({"artifact_digest": ""}, "DENY", "missing_binding"),
        ({"target": "prod-unlisted"}, "DENY", "disallowed_target"),
        ({"tampered": True}, "DENY", "tampered_evidence"),
        ({"override_requested": True}, "DENY", "override_rejected"),
        ({"open_severe_issues": 1}, "DENY", "severe_issue_open"),
        (
            {"critical_results": (("case_checkout", "failed"), ("case_login", "passed"))},
            "DENY",
            "critical_case_failed",
        ),
        (
            {
                "retest_receipts": (
                    RetestReceipt(issue_key="DEMO-1", fix_sha=_SHA, run_id="r1", outcome="reopened"),
                )
            },
            "DENY",
            "retest_reopened",
        ),
        (
            {
                "run_bundle": RunBundle(
                    manifest_id="m", received=1, missing=0, verdict="failed", workers=("w1",), attempts=(),
                )
            },
            "DENY",
            "run_bundle_failed",
        ),
        ({"environments_passed": ()}, "HOLD", "missing_environment"),
        ({"recorded_utc": _STALE}, "HOLD", "stale_evidence"),
        ({"review_approved": False}, "HOLD", "missing_review_approval"),
        ({"critical_results": (("case_checkout", "passed"),)}, "HOLD", "critical_case_missing"),
        (
            {
                "run_bundle": RunBundle(
                    manifest_id="m", received=1, missing=1, verdict="blocked", workers=("w1",), attempts=(),
                )
            },
            "HOLD",
            "incomplete_shards",
        ),
        (
            {
                "replica_state": ReplicaState(
                    project="demo", cursor="9", watermark=10, pending=1, conflicts=0, lag_ms=50, stale=False,
                )
            },
            "HOLD",
            "replica_not_synced",
        ),
        (
            {"quality_view": QualityView(project="demo", watermark="10", incomplete=1, stale=False)},
            "HOLD",
            "quality_view_incomplete",
        ),
        (
            {
                "retest_receipts": (
                    RetestReceipt(issue_key="DEMO-2", fix_sha=_SHA, run_id="r2", outcome="blocked_for_review"),
                )
            },
            "HOLD",
            "retest_blocked",
        ),
    ],
)
def test_negative_and_hold_paths_fail_closed(
    ev_overrides: dict[str, Any],
    expected_outcome: str,
    expected_reason: str,
) -> None:
    d = evaluate_release_policy(_base_policy(), _base_evidence(**ev_overrides), now_utc=_NOW)
    assert d.outcome == expected_outcome
    assert expected_reason in d.reasons


def test_boundary_signed_exceptions_cannot_waive_tamper_or_expired_waiver() -> None:
    policy = _base_policy()
    valid_exc = PolicyException(
        exception_id="EXC-1",
        reason_code="missing_environment",
        build_sha=_SHA,
        target="staging",
        approved_by="release-owner",
        expires_utc="2026-12-24T00:00:00Z",
    )
    signed_valid = PolicyException(**{**valid_exc.__dict__, "signature": sign_policy_exception(valid_exc, _KEY)})
    allowed = evaluate_release_policy(
        policy,
        _base_evidence(environments_passed=(), exceptions=(signed_valid,)),
        now_utc=_NOW,
        exception_key=_KEY,
    )
    assert allowed.outcome == "ALLOW"
    assert "EXC-1" in allowed.exceptions_applied

    # Expired exception rejected
    expired_exc = PolicyException(
        exception_id="EXC-EXP",
        reason_code="missing_environment",
        build_sha=_SHA,
        target="staging",
        approved_by="release-owner",
        expires_utc="2026-12-22T00:00:00Z",
    )
    signed_exp = PolicyException(**{**expired_exc.__dict__, "signature": sign_policy_exception(expired_exc, _KEY)})
    held = evaluate_release_policy(
        policy,
        _base_evidence(environments_passed=(), exceptions=(signed_exp,)),
        now_utc=_NOW,
        exception_key=_KEY,
    )
    assert held.outcome == "HOLD"
    assert "exception_expired" in held.reasons

    # Tampered evidence CANNOT be waived even by a validly signed exception
    tamper_exc = PolicyException(
        exception_id="EXC-NOPE",
        reason_code="tampered_evidence",
        build_sha=_SHA,
        target="staging",
        approved_by="release-owner",
        expires_utc="2026-12-24T00:00:00Z",
    )
    signed_tamper = PolicyException(**{**tamper_exc.__dict__, "signature": sign_policy_exception(tamper_exc, _KEY)})
    denied = evaluate_release_policy(
        policy,
        _base_evidence(tampered=True, exceptions=(signed_tamper,)),
        now_utc=_NOW,
        exception_key=_KEY,
    )
    assert denied.outcome == "DENY"
    assert "tampered_evidence" in denied.reasons


def test_adapters_policy_pack_and_rc_evidence_manifest(tmp_path: Path) -> None:
    from tools.core.policy_pack import GATES

    parent = {
        "pack_version": "1.0.0",
        "quality_gates": {
            "mutation_min_score": 85,
            "gates": {g: True for g in GATES},
        },
    }
    child = {"version": "1.0.0", "extends": "base_pack.json"}
    (tmp_path / "base_pack.json").write_text(json.dumps(parent), encoding="utf-8")
    cfg = tmp_path / "synapse.config.json"
    cfg.write_text(json.dumps(child), encoding="utf-8")

    policy = load_policy_with_pack(tmp_path, cfg, project="demo")
    assert policy.policy_pack_digest
    assert policy.min_mutation_score == 85.0
    assert len(policy.policy_hash()) == 64

    # Missing RC manifest returns False
    assert verify_rc_evidence_manifest(tmp_path, {"run_attempt": "1"}, "1") is False


def test_replay_30_adjudicated_builds_with_zero_false_allows() -> None:
    policy = _base_policy()
    cases: list[tuple[CandidateEvidence, str]] = []
    # 20 clean allows (including 10 consecutive shadow builds)
    for i in range(20):
        cases.append((_base_evidence(attempt=str(i + 1), build_sha=f"{i:040x}"), "ALLOW"))
    # 10 known rejects / holds
    reject_specs = [
        {"artifact_digest": ""},
        {"tampered": True},
        {"override_requested": True},
        {"open_severe_issues": 2},
        {"critical_results": (("case_checkout", "failed"), ("case_login", "passed"))},
        {"environments_passed": ()},
        {"recorded_utc": _STALE},
        {"review_approved": False},
        {"critical_results": (("case_checkout", "passed"),)},
        {
            "run_bundle": RunBundle(
                manifest_id="m", received=1, missing=1, verdict="blocked", workers=("w1",), attempts=(),
            )
        },
    ]
    for idx, spec in enumerate(reject_specs):
        exp = "DENY" if idx < 5 else "HOLD"
        cases.append((_base_evidence(attempt=f"rej-{idx}", build_sha=f"{100 + idx:040x}", **spec), exp))

    summary = replay_adjudicated_builds(policy, cases, now_utc=_NOW, shadow=True)
    assert summary["total"] == 30
    assert summary["known_rejects"] == 10
    assert summary["false_allows"] == 0
    assert summary["matched"] == 30
    assert summary["shadow_consecutive_clean"] >= 10


def test_w0_01_empty_exception_key_and_shadow_allow_fail_closed() -> None:
    policy = _base_policy()
    forged_exc = PolicyException(
        exception_id="EXC-FORGE",
        reason_code="critical_case_failed",
        build_sha=_SHA,
        target="staging",
        approved_by="attacker",
        expires_utc="2026-12-24T00:00:00Z",
        signature="forged-sig",
    )
    failing_evidence = _base_evidence(
        critical_results=(("case_checkout", "failed"), ("case_login", "passed")),
        exceptions=(forged_exc,),
    )

    denied = evaluate_release_policy(policy, failing_evidence, now_utc=_NOW, exception_key=b"")
    assert denied.outcome == "DENY"
    assert "EXC-FORGE" not in denied.exceptions_applied
    assert "exception_key_missing" in denied.reasons
    assert "critical_case_failed" in denied.reasons

    ship = evaluate_ship_eligibility(policy, failing_evidence, now_utc=_NOW, exception_key=b"")
    assert ship.outcome == "DENY"
    assert "exception_key_missing" in ship.reasons

    # Shadow ALLOW decisions must never authorize a destination
    shadow_allow = evaluate_release_policy(policy, _base_evidence(), now_utc=_NOW, shadow=True)
    assert shadow_allow.outcome == "ALLOW"
    shadow_receipt = verify_decision_for_destination(
        shadow_allow,
        expected_build_sha=_SHA,
        expected_artifact_digest=_DIGEST,
        expected_target="staging",
        expected_policy_hash=policy.policy_hash(),
        destination="staging",
    )
    assert shadow_receipt.allowed is False
    assert shadow_receipt.reason == "shadow_decision_not_authorizable"

    # Non-shadow ALLOW decision verifies optional attempt/source_ref and rejects empty bindings
    real_allow = evaluate_release_policy(policy, _base_evidence(), now_utc=_NOW, shadow=False)
    ok_receipt = verify_decision_for_destination(
        real_allow,
        expected_build_sha=_SHA,
        expected_artifact_digest=_DIGEST,
        expected_target="staging",
        expected_policy_hash=policy.policy_hash(),
        destination="staging",
        expected_attempt="1",
        expected_source_ref="refs/heads/main",
    )
    assert ok_receipt.allowed is True

    bad_attempt = verify_decision_for_destination(
        real_allow,
        expected_build_sha=_SHA,
        expected_artifact_digest=_DIGEST,
        expected_target="staging",
        expected_policy_hash=policy.policy_hash(),
        destination="staging",
        expected_attempt="2",
        expected_source_ref="refs/heads/main",
    )
    assert bad_attempt.allowed is False
    assert bad_attempt.reason == "decision_binding_mismatch"

    bad_ref = verify_decision_for_destination(
        real_allow,
        expected_build_sha=_SHA,
        expected_artifact_digest=_DIGEST,
        expected_target="staging",
        expected_policy_hash=policy.policy_hash(),
        destination="staging",
        expected_attempt="1",
        expected_source_ref="refs/heads/other",
    )
    assert bad_ref.allowed is False
    assert bad_ref.reason == "decision_binding_mismatch"

    empty_binding = verify_decision_for_destination(
        real_allow,
        expected_build_sha="",
        expected_artifact_digest=_DIGEST,
        expected_target="staging",
        expected_policy_hash=policy.policy_hash(),
        destination="staging",
    )
    assert empty_binding.allowed is False
    assert empty_binding.reason == "decision_binding_mismatch"


def test_resilience_unsigned_exception_and_invalid_hmac_rejected() -> None:
    policy = _base_policy()
    unsigned = PolicyException(
        exception_id="EXC-UNSIGNED",
        reason_code="missing_environment",
        build_sha=_SHA,
        target="staging",
        approved_by="release-owner",
        expires_utc="2026-12-24T00:00:00Z",
        signature="",
    )
    held_unsigned = evaluate_release_policy(
        policy,
        _base_evidence(environments_passed=(), exceptions=(unsigned,)),
        now_utc=_NOW,
        exception_key=_KEY,
    )
    assert held_unsigned.outcome == "HOLD"
    assert "exception_unsigned" in held_unsigned.reasons

    bad_sig = PolicyException(**{**unsigned.__dict__, "signature": "0" * 64})
    held_bad = evaluate_release_policy(
        policy,
        _base_evidence(environments_passed=(), exceptions=(bad_sig,)),
        now_utc=_NOW,
        exception_key=_KEY,
    )
    assert held_bad.outcome == "HOLD"
    assert "exception_invalid_signature" in held_bad.reasons


def test_w1_05_evidence_from_dict_preserves_nested_fields_and_ship_mismatch_denies(tmp_path: Path) -> None:
    """W1-05 (RC-047): Preserve linked evidence, reject missing recorded_utc, deny mismatched ship bindings."""
    from tools.orchestration import qa_policy, workflow_cli

    policy = _base_policy()
    base_raw: dict[str, Any] = {
        "project": "demo",
        "build_sha": _SHA,
        "source_ref": "refs/heads/main",
        "artifact_digest": _DIGEST,
        "target": "staging",
        "attempt": "1",
        "recorded_utc": _NOW,
        "environments_passed": ["staging"],
        "critical_results": [["case_checkout", "passed"], ["case_login", "passed"]],
        "review_approved": True,
    }

    # 1. Missing recorded_utc must NOT fabricate _utc_now()
    no_ts = qa_policy.evidence_from_dict({k: v for k, v in base_raw.items() if k != "recorded_utc"})
    assert no_ts.recorded_utc == ""
    held_no_ts = evaluate_release_policy(policy, no_ts, now_utc=_NOW)
    assert held_no_ts.outcome == "HOLD" and "stale_evidence" in held_no_ts.reasons

    # 2. Nested replica_state, quality_view, retest_receipts, and exceptions are preserved
    ev_rep = qa_policy.evidence_from_dict({
        **base_raw,
        "replica_state": {"cursor": "1", "pending": 2, "conflicts": 0, "lag_ms": 100, "project": "demo", "watermark": 3, "stale": True},
    })
    assert ev_rep.replica_state is not None and ev_rep.replica_state.stale is True
    assert "replica_not_synced" in evaluate_release_policy(policy, ev_rep, now_utc=_NOW).reasons

    ev_qv = qa_policy.evidence_from_dict({
        **base_raw,
        "quality_view": {"project": "demo", "watermark": "5", "incomplete": 2, "stale": True},
    })
    assert ev_qv.quality_view is not None and ev_qv.quality_view.incomplete == 2
    qv_dec = evaluate_release_policy(policy, ev_qv, now_utc=_NOW)
    assert "quality_view_stale" in qv_dec.reasons and "quality_view_incomplete" in qv_dec.reasons

    ev_rr = qa_policy.evidence_from_dict({
        **base_raw,
        "retest_receipts": [{"issue_key": "QA-9", "fix_sha": _SHA, "run_id": "r-9", "outcome": "reopened"}],
    })
    assert len(ev_rr.retest_receipts) == 1 and ev_rr.retest_receipts[0].outcome == "reopened"
    rr_dec = evaluate_release_policy(policy, ev_rr, now_utc=_NOW)
    assert rr_dec.outcome == "DENY" and "retest_reopened" in rr_dec.reasons

    ev_exc = qa_policy.evidence_from_dict({
        **base_raw,
        "exceptions": [{
            "exception_id": "EXC-W105",
            "reason_code": "missing_environment",
            "build_sha": _SHA,
            "target": "staging",
            "approved_by": "owner",
            "expires_utc": "2026-12-24T00:00:00Z",
            "signature": "",
        }],
    })
    assert len(ev_exc.exceptions) == 1 and ev_exc.exceptions[0].exception_id == "EXC-W105"
    assert "exception_unsigned" in evaluate_release_policy(policy, ev_exc, now_utc=_NOW, exception_key=_KEY).reasons

    # 3. workflow_cli._evaluate_ship_release_policy marks tampered=True on mismatched digest or target
    bad_digest_file = tmp_path / "ship_bad_digest.json"
    bad_digest_file.write_text(json.dumps({
        "policy": {"project": "demo", "required_environments": ["staging"], "allowed_targets": ["staging", "npm"]},
        "evidence": {**base_raw, "artifact_digest": "f" * 64, "target": "staging"},
    }), encoding="utf-8")
    res_dig = workflow_cli._evaluate_ship_release_policy(
        str(bad_digest_file), "staging", {"snapshot_digest": "e" * 64}, {"passed": True},
    )
    assert res_dig["outcome"] == "DENY" and "tampered_evidence" in res_dig["reasons"]

    bad_target_file = tmp_path / "ship_bad_target.json"
    bad_target_file.write_text(json.dumps({
        "policy": {"project": "demo", "required_environments": ["staging"], "allowed_targets": ["staging", "npm"]},
        "evidence": {**base_raw, "artifact_digest": "e" * 64, "target": "staging"},
    }), encoding="utf-8")
    res_tgt = workflow_cli._evaluate_ship_release_policy(
        str(bad_target_file), "npm", {"snapshot_digest": "e" * 64}, {"passed": True},
    )
    assert res_tgt["outcome"] == "DENY" and "tampered_evidence" in res_tgt["reasons"]

    # 4. Defaults on minimal nested dicts and matching/omitted ship policy fields
    ev_defaults = qa_policy.evidence_from_dict({
        **base_raw,
        "replica_state": {"cursor": "1", "project": "demo"},
        "quality_view": {"project": "demo", "watermark": "1"},
        "retest_receipts": [{"issue_key": "QA-1", "fix_sha": _SHA, "run_id": "r1", "outcome": "verified"}],
    })
    assert ev_defaults.replica_state is not None
    assert (ev_defaults.replica_state.pending, ev_defaults.replica_state.conflicts, ev_defaults.replica_state.lag_ms, ev_defaults.replica_state.watermark) == (0, 0, 0, 0)
    assert ev_defaults.replica_state.stale is False
    assert ev_defaults.quality_view is not None
    assert ev_defaults.quality_view.incomplete == 0 and ev_defaults.quality_view.stale is False
    assert (ev_defaults.retest_receipts[0].passed_cases, ev_defaults.retest_receipts[0].failed_cases, ev_defaults.retest_receipts[0].missing_cases) == (0, 0, 0)

    from datetime import datetime, timezone

    live_now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ok_match_file = tmp_path / "ship_ok_match.json"
    ok_match_file.write_text(json.dumps({
        "policy": {"project": "demo", "required_environments": ["staging"], "allowed_targets": ["staging"]},
        "evidence": {**base_raw, "recorded_utc": live_now, "artifact_digest": "e" * 64, "target": "staging"},
    }), encoding="utf-8")
    res_ok = workflow_cli._evaluate_ship_release_policy(
        str(ok_match_file), "staging", {"snapshot_digest": "e" * 64}, {"passed": True},
    )
    assert res_ok["outcome"] == "ALLOW"

    omitted_dig_file = tmp_path / "ship_omit_dig.json"
    omitted_dig_file.write_text(json.dumps({
        "policy": {"project": "demo", "required_environments": ["staging"], "allowed_targets": ["staging"]},
        "evidence": {k: v for k, v in {**base_raw, "recorded_utc": live_now}.items() if k != "artifact_digest"},
    }), encoding="utf-8")
    res_omit = workflow_cli._evaluate_ship_release_policy(
        str(omitted_dig_file), "staging", {"snapshot_digest": "e" * 64}, {"passed": True},
    )
    assert res_omit["outcome"] == "ALLOW" and res_omit["candidate_digest"] == "e" * 64


def test_w5_02b_frozen_dtos_canonical_digests_and_utc_parsing() -> None:
    """W5-02b (RC-050): Kill all 20 surviving qa_policy mutants on frozen DTOs, defaults, canonical JSON, and timezone parsing."""
    from dataclasses import FrozenInstanceError, asdict
    import hashlib
    import tools.orchestration.qa_policy as qp

    exc = PolicyException(
        exception_id="EXC-1", reason_code="missing_environment",
        build_sha=_SHA, target="staging", approved_by="caf\u00e9", expires_utc=_NOW,
    )
    with pytest.raises(FrozenInstanceError):
        exc.target = "prod"  # type: ignore[misc]

    pol = ReleasePolicy(project="caf\u00e9")
    assert pol.require_review_approval is True
    with pytest.raises(FrozenInstanceError):
        pol.project = "other"  # type: ignore[misc]
    expected_pol_json = json.dumps(asdict(pol), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    assert pol.policy_hash() == hashlib.sha256(expected_pol_json.encode("utf-8")).hexdigest()

    ev = CandidateEvidence(
        project="demo", build_sha=_SHA, source_ref="main",
        artifact_digest=_DIGEST, target="staging", attempt="1", recorded_utc=_FRESH,
    )
    assert (ev.review_approved, ev.tampered, ev.override_requested) == (False, False, False)
    with pytest.raises(FrozenInstanceError):
        ev.tampered = True  # type: ignore[misc]

    dec = Decision(build_sha=_SHA, policy_hash="p", outcome="ALLOW", reasons=())
    assert dec.shadow is False
    with pytest.raises(FrozenInstanceError):
        dec.outcome = "DENY"  # type: ignore[misc]

    elig = qp.ShipEligibility(decision_id="d1", candidate_digest="c", outcome="ALLOW", reasons=())
    assert elig.published is False
    with pytest.raises(FrozenInstanceError):
        elig.published = True  # type: ignore[misc]

    gov = qp.GovernedShip(decision_id="d1", allowed=True, human_approved=True, reasons=())
    with pytest.raises(FrozenInstanceError):
        gov.allowed = False  # type: ignore[misc]

    gate_r = qp.GateReceipt(attempt="1", expected="ALLOW", observed="ALLOW", matched=True)
    assert gate_r.shadow is True
    with pytest.raises(FrozenInstanceError):
        gate_r.matched = False  # type: ignore[misc]

    rel_r = qp.ReleaseReceipt(decision_id="d1", destination="staging", allowed=True)
    with pytest.raises(FrozenInstanceError):
        rel_r.allowed = False  # type: ignore[misc]

    # Naive UTC timestamp parses identically to explicit Z suffix
    assert qp._parse_utc("2026-12-23T02:00:00") == qp._parse_utc("2026-12-23T02:00:00Z")
    # _exception_payload uses sorted ASCII canonical JSON
    assert qp._exception_payload(exc) == (
        b'{"approved_by":"caf\\u00e9","build_sha":"' + _SHA.encode("ascii")
        + b'","exception_id":"EXC-1","expires_utc":"' + _NOW.encode("ascii")
        + b'","reason_code":"missing_environment","target":"staging"}'
    )


def test_m56_support_contract_freeze_verify_and_reclassification_guard() -> None:
    from dataclasses import FrozenInstanceError
    from tools.orchestration import qa_policy as qp
    from tools.orchestration.qa_workflow_bridge import compute_support_surface_binding

    frozen = qp.freeze_support_contract(
        _SHA,
        required_capabilities=("manual_offline", "report_export"),
        optional_capabilities=("computer_use", "manual_offline"),
        supported_platforms=("windows_x64", "macos_arm64"),
        supported_providers=("codex_cli",),
    )
    assert frozen.status == "frozen"
    assert frozen.enabled_count == 3
    assert frozen.optional_capabilities == ("computer_use",)
    assert frozen.frozen_digest == compute_support_surface_binding(
        _SHA, ("manual_offline", "report_export"), ("computer_use",), ("windows_x64", "macos_arm64"),
    )
    with pytest.raises(FrozenInstanceError):
        frozen.status = "verified"  # type: ignore[misc]

    ok = qp.verify_support_contract(
        frozen,
        observed_required={"manual_offline": True, "report_export": True},
        candidate_sha=_SHA,
    )
    assert ok.status == "verified"
    assert ok.hold_reasons == ()

    # Negative: dropping a failed required capability post-measurement is rejected
    reclass = qp.verify_support_contract(
        frozen,
        observed_required={"manual_offline": True, "report_export": False},
        candidate_sha=_SHA,
        proposed_required=("manual_offline",),
    )
    assert reclass.status == "rejected_scope_alteration"
    assert "post_measurement_reclassification_rejected" in reclass.hold_reasons
    assert "required_failed:report_export" in reclass.hold_reasons

    # Negative: candidate SHA drift keeps contract on hold
    drift = qp.verify_support_contract(
        frozen,
        observed_required={"manual_offline": True, "report_export": True},
        candidate_sha="0" * 40,
    )
    assert drift.status == "hold"
    assert "candidate_sha_mismatch" in drift.hold_reasons

    # Boundary: empty capabilities, lost manual mode, and suspended AdoptionDecision
    empty = qp.freeze_support_contract("", required_capabilities=(), manual_mode_guaranteed=False, adoption_decision={"status": "suspend"})
    assert empty.status == "hold"
    assert "missing_candidate_sha" in empty.hold_reasons
    assert "empty_required_capabilities" in empty.hold_reasons
    assert "manual_mode_not_guaranteed" in empty.hold_reasons
    assert "adoption_suspended" in empty.hold_reasons


def _make_all_release_receipts(sha: str) -> dict[str, dict[str, object]]:
    return {
        "BaselineReceipt": {"candidate_sha": sha, "status": "passed", "valid_rows": 100},
        "ControlTrial": {"candidate_sha": sha, "status": "passed", "verified_tasks": 30},
        "ReviewQueue": {"candidate_sha": sha, "status": "passed", "reviewed": 30},
        "SelectionTrial": {"candidate_sha": sha, "status": "passed", "missed_critical": 0},
        "BuildReport": {"candidate_sha": sha, "status": "passed", "reconciled": True},
        "SyncReceiptView": {"candidate_sha": sha, "status": "passed", "disputed": 0},
        "NetworkDecision": {"candidate_sha": sha, "status": "approved", "verdict": "ALLOW"},
        "AdoptionDecision": {"candidate_sha": sha, "status": "continue", "continue_studio": True},
        "RollbackDrill": {"candidate_sha": sha, "status": "passed", "recovery_minutes": 15},
    }


def test_m60_release_record_go_hold_and_separate_authorizations() -> None:
    from dataclasses import FrozenInstanceError
    from tools.orchestration import qa_policy as qp

    _all_receipts = _make_all_release_receipts

    ok = qp.build_release_record(
        candidate_sha=_SHA,
        receipts=_all_receipts(_SHA),
        support_matrix={"windows_x64": "supported"},
        owners={"qa_lead": "alice", "service_owner": "bob"},
        qa_lead_approved=True,
        service_owner_approved=True,
        network_approved=False,
        connector_approved=True,
        rollback_ref="tag:v9.9.0",
        verified_utc="2026-12-25T10:00:00Z",
        expires_utc="2027-01-25T10:00:00Z",
        follow_up_utc="2026-12-27T10:00:00Z",
        waivers=("minor-doc-note",),
        now_utc="2026-12-25T12:00:00Z",
    )
    assert ok.status == "ready"
    assert ok.decision == "RECOMMEND_GO"
    assert ok.authorized is True
    assert ok.read_only is True
    assert ok.network_authorized is False
    assert ok.connector_authorized is True
    with pytest.raises(FrozenInstanceError):
        ok.authorized = False  # type: ignore[misc]

    # Green receipts without human sign-offs MUST stay HOLD
    no_sign = qp.build_release_record(
        candidate_sha=_SHA,
        receipts=_all_receipts(_SHA),
        support_matrix={"windows_x64": "supported"},
        owners={"qa_lead": "alice"},
        qa_lead_approved=False,
        service_owner_approved=False,
        rollback_ref="tag:v9.9.0",
        verified_utc="2026-12-25T10:00:00Z",
        expires_utc="2027-01-25T10:00:00Z",
        follow_up_utc="2026-12-27T10:00:00Z",
        now_utc="2026-12-25T12:00:00Z",
    )
    assert no_sign.authorized is False and no_sign.decision == "HOLD"
    assert "missing_qa_lead_approval" in no_sign.blockers
    assert "missing_service_owner_approval" in no_sign.blockers

    # Negative: AdoptionDecision HOLD + SHA mismatch + expired + explicit denial
    hold_recs = _all_receipts(_SHA)
    hold_recs["AdoptionDecision"] = {"candidate_sha": _SHA, "status": "hold"}
    hold_recs["BuildReport"] = {"candidate_sha": "0" * 40, "status": "passed", "reconciled": False}
    hold_recs["SelectionTrial"] = {"candidate_sha": _SHA, "status": "passed", "missed_critical": 1}
    hold_recs["SyncReceiptView"] = {"candidate_sha": _SHA, "status": "passed", "disputed": 1}
    hold_recs["RollbackDrill"] = {"candidate_sha": _SHA, "status": "passed", "recovery_minutes": 45}
    held = qp.build_release_record(
        candidate_sha=_SHA,
        receipts=hold_recs,
        support_matrix={"windows_x64": "supported"},
        owners={"qa_lead": "alice"},
        qa_lead_approved=True,
        service_owner_approved=True,
        rollback_ref="tag:v9.9.0",
        verified_utc="2026-12-25T10:00:00Z",
        expires_utc="2026-12-24T10:00:00Z",
        follow_up_utc="2026-12-27T10:00:00Z",
        now_utc="2026-12-25T12:00:00Z",
    )
    assert held.authorized is False and held.decision == "HOLD"
    for b in (
        "receipt_not_ready:AdoptionDecision",
        "sha_mismatch:BuildReport",
        "build_report_unreconciled",
        "selection_missed_critical",
        "sync_disputed_items",
        "rollback_recovery_too_slow",
        "release_record_expired",
    ):
        assert b in held.blockers

    denied = qp.build_release_record(
        candidate_sha=_SHA,
        receipts=_all_receipts(_SHA),
        support_matrix={"windows_x64": "supported"},
        owners={"qa_lead": "alice"},
        qa_lead_approved=True,
        service_owner_approved=True,
        rollback_ref="tag:v9.9.0",
        verified_utc="2026-12-25T10:00:00Z",
        expires_utc="2027-01-25T10:00:00Z",
        follow_up_utc="2026-12-27T10:00:00Z",
        explicit_denial=True,
        now_utc="2026-12-25T12:00:00Z",
    )
    assert denied.authorized is False and denied.decision == "DENY" and denied.status == "denied"

    # Boundary: empty receipts
    empty = qp.build_release_record(
        candidate_sha="",
        receipts={},
        support_matrix={},
        owners={},
        qa_lead_approved=False,
        service_owner_approved=False,
    )
    assert empty.authorized is False and empty.decision == "HOLD"
    assert "missing_receipt:BaselineReceipt" in empty.blockers
    assert "missing_support_matrix" in empty.blockers
    assert "missing_owners" in empty.blockers


def test_build_release_record_default_now_utc() -> None:
    """Verify build_release_record works without TypeError when now_utc is omitted."""
    from tools.orchestration import qa_policy as qp

    expired = qp.build_release_record(
        candidate_sha=_SHA,
        receipts=_make_all_release_receipts(_SHA),
        support_matrix={"windows_x64": "supported"},
        owners={"qa_lead": "alice"},
        qa_lead_approved=True,
        service_owner_approved=True,
        rollback_ref="tag:v9.9.0",
        verified_utc="2020-01-01T00:00:00Z",
        expires_utc="2020-01-02T00:00:00Z",
        follow_up_utc="2020-01-03T00:00:00Z",
    )
    assert expired.authorized is False and expired.decision == "HOLD"
    assert "release_record_expired" in expired.blockers

    active = qp.build_release_record(
        candidate_sha=_SHA,
        receipts=_make_all_release_receipts(_SHA),
        support_matrix={"windows_x64": "supported"},
        owners={"qa_lead": "alice"},
        qa_lead_approved=True,
        service_owner_approved=True,
        rollback_ref="tag:v9.9.0",
        verified_utc="2026-01-01T00:00:00Z",
        expires_utc="2099-01-01T00:00:00Z",
        follow_up_utc="2099-01-02T00:00:00Z",
    )
    assert active.authorized is True and active.decision == "RECOMMEND_GO"
    assert "release_record_expired" not in active.blockers
