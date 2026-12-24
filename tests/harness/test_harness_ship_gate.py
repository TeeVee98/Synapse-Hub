# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-42 integration tests for M75 human-gated harness promotion in qa_policy and /ship."""
from __future__ import annotations

from dataclasses import asdict, FrozenInstanceError
import json
from pathlib import Path
import pytest

from tools.harness import promotion_bridge as pb
from tools.orchestration import qa_policy, workflow_cli

_KEY = b"synapse-hub-v90-ship-gate-key-01"


def _eligibility(outcome: str = "ALLOW", policy_hash: str = "pol-v90", digest: str = "") -> qa_policy.ShipEligibility:
    return qa_policy.ShipEligibility(
        decision_id="dec-ship-1",
        candidate_digest=digest,
        outcome=outcome,
        reasons=("policy_satisfied",) if outcome == "ALLOW" else ("stale_evidence",),
        build_sha="abc123",
        target="staging",
        policy_hash=policy_hash,
        published=False,
    )


def _valid_draft(policy_hash: str = "pol-v90") -> pb.PromotionDraft:
    return pb.create_promotion_draft(
        {"tools/harness/helper.py": "def ok() -> bool:\n    return True\n"},
        policy_hash=policy_hash,
        source_sha="sha-1",
        current_source_sha="sha-1",
        solo_receipt_digest="rcpt-1",
        hmac_key=_KEY,
    )


def test_m75_tc42_evaluate_promotion_blocks_adverse_drafts_and_allows_approved() -> None:
    draft = _valid_draft()
    elig = _eligibility(digest=draft.candidate_digest)

    ok = qa_policy.evaluate_promotion(
        draft, elig, hmac_key=_KEY, expected_candidate_digest=draft.candidate_digest,
        human_approved=True, approver="release-owner",
    )
    assert isinstance(ok, qa_policy.GovernedShip)
    assert ok.allowed is True
    assert ok.human_approved is True
    assert ok.decision_id == "dec-ship-1"
    assert ok.reasons == ("approved_draft_only",)
    with pytest.raises(FrozenInstanceError):
        ok.allowed = False  # type: ignore[misc]

    # Missing human release-owner approval
    no_human = qa_policy.evaluate_promotion(draft, elig, hmac_key=_KEY, human_approved=False, approver="")
    assert no_human.allowed is False and "human_approval_required" in no_human.reasons
    blank_approver = qa_policy.evaluate_promotion(draft, elig, hmac_key=_KEY, human_approved=True, approver="   ")
    assert blank_approver.allowed is False and "human_approval_required" in blank_approver.reasons

    # Tampered HMAC
    bad_hmac = qa_policy.evaluate_promotion(draft, elig, hmac_key=b"wrong-key-value-123456", human_approved=True, approver="owner")
    assert bad_hmac.allowed is False and "hmac_mismatch" in bad_hmac.reasons

    # Stale candidate_digest
    stale = qa_policy.evaluate_promotion(
        draft, elig, hmac_key=_KEY, expected_candidate_digest="stale-digest",
        human_approved=True, approver="owner",
    )
    assert stale.allowed is False and "candidate_digest_mismatch" in stale.reasons

    # Policy hash mismatch
    bad_pol = qa_policy.evaluate_promotion(
        draft, _eligibility(policy_hash="other-pol", digest=draft.candidate_digest),
        hmac_key=_KEY, human_approved=True, approver="owner",
    )
    assert bad_pol.allowed is False and "policy_hash_mismatch" in bad_pol.reasons

    # Eligibility HOLD/DENY blocks promotion
    hold = qa_policy.evaluate_promotion(
        draft, _eligibility(outcome="HOLD", digest=draft.candidate_digest),
        hmac_key=_KEY, human_approved=True, approver="owner",
    )
    assert hold.allowed is False and "ship_eligibility_not_allow" in hold.reasons

    # Unreviewed plugin/hook draft blocked
    plugin_draft = pb.PromotionDraft(
        draft_id="promo-plug",
        candidate_digest=draft.candidate_digest,
        policy_hash="pol-v90",
        receipt_hmac=draft.receipt_hmac,
        changed_files=(".codex/hooks.json",),
        contains_executable_plugin_or_hook=True,
        source_sha="sha-1",
        solo_receipt_digest="rcpt-1",
        draft_only=False,
    )
    plug_res = qa_policy.evaluate_promotion(plugin_draft, elig, hmac_key=_KEY, human_approved=True, approver="owner")
    assert plug_res.allowed is False
    assert "executable_plugin_or_hook" in plug_res.reasons
    assert "not_draft_only" in plug_res.reasons

    # Missing HMAC key fails closed
    no_key = qa_policy.evaluate_promotion(draft, elig, hmac_key=b"", human_approved=True, approver="owner")
    assert no_key.allowed is False and "invalid_hmac_key" in no_key.reasons


def test_m75_tc42_ship_blocks_without_cleanup_or_publish_side_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draft = _valid_draft()
    draft_path = tmp_path / "draft.json"
    draft_path.write_text(json.dumps(asdict(draft)), encoding="utf-8")

    harvest_called = {"flag": False}

    def fake_verify(abs_root: str, receipt_path: str, requested_plan: str | None = None):
        return True, {"snapshot_digest": draft.candidate_digest, "plan_path": requested_plan}

    def fake_harvest(*args, **kwargs):
        harvest_called["flag"] = True
        return {"workflow": "ship", "passed": True}

    monkeypatch.setattr(workflow_cli, "_verify_ship_review_receipt", fake_verify)
    monkeypatch.setattr(
        workflow_cli,
        "_ship_verification",
        lambda *args, **kwargs: {"skipped": False, "passed": True, "status": "VERIFIED"},
    )
    monkeypatch.setattr(workflow_cli, "_harvest_ship_plan", fake_harvest)
    monkeypatch.setenv("SYNAPSE_PROMOTION_HMAC_KEY", _KEY.decode("ascii"))

    # Blocked when missing approver — zero cleanup/harvest/publish
    res_block = workflow_cli.run_ship_workflow(
        repo_root=str(tmp_path),
        skip_verify=True,
        dry_run=False,
        cleanup_worktrees=["wt-should-not-clean"],
        promotion_draft_path=str(draft_path),
    )
    assert res_block["passed"] is False
    assert harvest_called["flag"] is False
    assert res_block["governed_ship"]["allowed"] is False
    assert "human_approval_required" in res_block["governed_ship"]["reasons"]

    # Blocked when policy_hash does not match eligibility
    from datetime import datetime, timezone

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    elig_path = tmp_path / "policy_in.json"
    elig_path.write_text(json.dumps({
        "policy": {"project": "demo", "required_environments": ["staging"], "require_review_approval": False},
        "evidence": {
            "project": "demo", "build_sha": "abc", "source_ref": "main",
            "artifact_digest": draft.candidate_digest, "target": "staging",
            "recorded_utc": now_iso,
            "environments_passed": ["staging"], "review_approved": True,
        },
    }), encoding="utf-8")
    res_pol = workflow_cli.run_ship_workflow(
        repo_root=str(tmp_path),
        skip_verify=True,
        require_approval=True,
        approver="owner",
        release_policy_input=str(elig_path),
        promotion_draft_path=str(draft_path),
    )
    assert res_pol["passed"] is False
    assert harvest_called["flag"] is False
    assert "policy_hash_mismatch" in res_pol["governed_ship"]["reasons"]

    # Allowed when HMAC, digest, policy_hash, and human approval all match
    pol = qa_policy.policy_from_dict({"project": "demo", "required_environments": ["staging"], "require_review_approval": False})
    matching_draft = _valid_draft(policy_hash=pol.policy_hash())
    matching_path = tmp_path / "draft_ok.json"
    matching_path.write_text(json.dumps(asdict(matching_draft)), encoding="utf-8")
    elig_path.write_text(json.dumps({
        "policy": {"project": "demo", "required_environments": ["staging"], "require_review_approval": False},
        "evidence": {
            "project": "demo", "build_sha": "abc", "source_ref": "main",
            "artifact_digest": matching_draft.candidate_digest, "target": "staging",
            "recorded_utc": now_iso,
            "environments_passed": ["staging"], "review_approved": True,
        },
    }), encoding="utf-8")
    res_ok = workflow_cli.run_ship_workflow(
        repo_root=str(tmp_path),
        skip_verify=True,
        require_approval=True,
        approver="owner",
        release_policy_input=str(elig_path),
        promotion_draft_path=str(matching_path),
    )
    assert res_ok["passed"] is True
    assert harvest_called["flag"] is True
    assert res_ok["governed_ship"]["allowed"] is True
    assert res_ok["governed_ship"]["human_approved"] is True
