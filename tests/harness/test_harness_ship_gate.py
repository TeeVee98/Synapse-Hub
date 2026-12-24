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


def test_w5_03a_promotion_draft_coercion_cli_flags_and_render_qa_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """W5-03a (RC-070): Cover --promotion-draft CLI wiring, invalid_boolean_field, draft_only=False, pilot ALLOW, and render_qa_output."""
    from tools.orchestration import qa_platform, qa_routes

    draft = _valid_draft()
    # Non-dict promotion draft rejected
    bad_json = tmp_path / "bad_draft.json"
    bad_json.write_text('["not-a-dict"]', encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        workflow_cli._evaluate_ship_promotion_draft(
            str(bad_json), None, {"snapshot_digest": draft.candidate_digest},
            approver="owner", hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
        )

    # Non-boolean fields coerce fail-closed and emit invalid_boolean_field
    monkeypatch.setenv("SYNAPSE_PROMOTION_HMAC_KEY", _KEY.decode("ascii"))
    bad_bool = tmp_path / "bad_bool_draft.json"
    bad_bool.write_text(json.dumps({
        **asdict(draft),
        "contains_executable_plugin_or_hook": "yes",
        "draft_only": "nope",
    }), encoding="utf-8")
    res_bb = workflow_cli._evaluate_ship_promotion_draft(
        str(bad_bool),
        {"decision_id": "d1", "candidate_digest": draft.candidate_digest, "outcome": "ALLOW", "reasons": ["ok"], "policy_hash": draft.policy_hash},
        {"snapshot_digest": draft.candidate_digest},
        approver="owner",
        hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
    )
    assert res_bb["allowed"] is False
    assert "invalid_boolean_field" in res_bb["reasons"]
    assert "executable_plugin_or_hook" in res_bb["reasons"]
    assert "not_draft_only" in res_bb["reasons"]

    # Explicit draft_only=False blocks without invalid_boolean_field
    not_draft = tmp_path / "not_draft.json"
    not_draft.write_text(json.dumps({**asdict(draft), "draft_only": False}), encoding="utf-8")
    res_nd = workflow_cli._evaluate_ship_promotion_draft(
        str(not_draft),
        {"decision_id": "d1", "candidate_digest": draft.candidate_digest, "outcome": "ALLOW", "reasons": ["ok"], "policy_hash": draft.policy_hash},
        {"snapshot_digest": draft.candidate_digest},
        approver="owner",
        hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
    )
    assert res_nd["allowed"] is False and "not_draft_only" in res_nd["reasons"]
    assert "invalid_boolean_field" not in res_nd["reasons"]

    # CLI --promotion-draft and --promotion-hmac-key-env forwarded cleanly via main()
    captured: dict[str, object] = {}

    def _fake_run_ship(**kwargs):
        captured.update(kwargs)
        return {"workflow": "ship", "passed": True}

    monkeypatch.setattr(workflow_cli, "run_ship_workflow", _fake_run_ship)
    rc = workflow_cli.main([
        "ship", "--repo-root", str(tmp_path), "--skip-verify",
        "--promotion-draft", str(not_draft),
        "--json",
    ])
    capsys.readouterr()
    assert rc == 0
    assert captured["promotion_draft_path"] == str(not_draft)

    # qa harness pilot returns exit 0 on ALLOW manifest
    pilot_file = tmp_path / "pilot_allow.json"
    pilot_file.write_text(json.dumps({
        "tasks": [
            {"domain": dom, "lift_pt": 4.0, "fake_pass_regression": False, "cost_usd": 0.01, "tokens": 50}
            for dom in ("web_pom", "api_contract", "flaky_triage")
            for _ in range(10)
        ],
        "k1_baseline_deltas": [1.0, 2.0],
    }), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    p_rc = qa_platform.main(["harness", "pilot", "--manifest-file", "pilot_allow.json", "--json"])
    p_out = json.loads(capsys.readouterr().out)
    assert p_rc == 0 and p_out["pilot_report"]["verdict"] == "ALLOW"

    # render_qa_output formatting branches for v9.0 and status payloads
    assert "QA harness pilot  verdict=ALLOW" in qa_routes.render_qa_output(p_out)
    assert "QA harness federate  lessons=2" in qa_routes.render_qa_output({
        "federation": {"lesson_count": 2, "executables_rejected": 1, "quarantined_status": "quarantined"},
    })
    assert "QA harness promote  valid=True  draft_only=True  reasons=ok" in qa_routes.render_qa_output({
        "valid": True, "promotion_check": {"draft_only": True, "reasons": []},
    })
    assert "QA harness report  runs=3" in qa_routes.render_qa_output({
        "harness_report": {
            "runs_evaluated": 3, "fell_back_count": 0, "keep_base_count": 1,
            "unscored_none_count": 0, "k1_noise_floor_pt": 1.0, "mixed_unit_warnings": [],
        },
    })
    assert "QA harness library replay  prefix=4" in qa_routes.render_qa_output({
        "library_action": "replay",
        "replay_bound": {"prefix_size": 4, "admitted_count": 2, "confounded_count": 1, "leaked_future": 0, "deterministic": True},
    })
    assert "QA harness library list  mode=agg" in qa_routes.render_qa_output({
        "library_action": "list",
        "library": {"loop_mode": "agg", "entry_count": 5, "removed": 0, "index_exists": True},
    })
    assert "QA harness evolve  dry_run=True" in qa_routes.render_qa_output({
        "dry_run": True,
        "evolution_run": {"mode": "dry_run", "k": 1},
        "budget_ledger": {"rollouts": 4, "sessions": 3},
        "selection_verdict": {"chosen_label": "base"},
    })
    assert "QA harness inspect  valid=True" in qa_routes.render_qa_output({
        "op": "inspect", "valid": True,
        "harness_surface": {"files": 1, "always_on_chars": 100},
        "leak_verdict": {"clean": True},
        "run_identity": {"run_id": "a" * 64},
    })
    assert "QA gate  ALLOW  dec-1  reasons=ok" in qa_routes.render_qa_output({
        "decision_id": "dec-1", "outcome": "ALLOW", "reasons": ["ok"],
    })
    assert "QA dashboard  project=demo  cases=2" in qa_routes.render_qa_output({
        "project": "demo", "case_count": 2, "watermark": "5", "stale": False,
    })


def test_w5_03a_workflow_cli_promotion_draft_mutants(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """W5-03a (RC-070): Kill surviving v9.0 mutants in workflow_cli._evaluate_ship_promotion_draft and _check_ship_promotion_gates."""
    monkeypatch.setenv("SYNAPSE_PROMOTION_HMAC_KEY", _KEY.decode("ascii"))
    draft = _valid_draft()
    allow_elig = {
        "decision_id": "d1",
        "candidate_digest": draft.candidate_digest,
        "outcome": "ALLOW",
        "reasons": ["ok"],
        "policy_hash": draft.policy_hash,
    }

    # Omitted boolean keys default to contains_executable_plugin_or_hook=False, draft_only=True
    omitted_dict = asdict(draft)
    omitted_dict.pop("contains_executable_plugin_or_hook", None)
    omitted_dict.pop("draft_only", None)
    omitted_path = tmp_path / "omitted.json"
    omitted_path.write_text(json.dumps(omitted_dict), encoding="utf-8")
    res_om = workflow_cli._evaluate_ship_promotion_draft(
        str(omitted_path), allow_elig, {"snapshot_digest": draft.candidate_digest},
        approver="owner", hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
    )
    assert res_om["allowed"] is True

    # Single non-bool contains_executable_plugin_or_hook triggers invalid_boolean_field
    bad_exec = tmp_path / "bad_exec.json"
    bad_exec.write_text(json.dumps({**asdict(draft), "contains_executable_plugin_or_hook": "yes", "draft_only": True}), encoding="utf-8")
    res_be = workflow_cli._evaluate_ship_promotion_draft(
        str(bad_exec), allow_elig, {"snapshot_digest": draft.candidate_digest},
        approver="owner", hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
    )
    assert res_be["allowed"] is False and "invalid_boolean_field" in res_be["reasons"]

    # Single non-bool draft_only triggers invalid_boolean_field
    bad_do = tmp_path / "bad_do.json"
    bad_do.write_text(json.dumps({**asdict(draft), "contains_executable_plugin_or_hook": False, "draft_only": "nope"}), encoding="utf-8")
    res_bdo = workflow_cli._evaluate_ship_promotion_draft(
        str(bad_do), allow_elig, {"snapshot_digest": draft.candidate_digest},
        approver="owner", hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
    )
    assert res_bdo["allowed"] is False and "invalid_boolean_field" in res_bdo["reasons"]

    # Digest fallback: review_gate digest wins when ship_elig digest is empty
    elig_empty = {**allow_elig, "candidate_digest": ""}
    res_rg = workflow_cli._evaluate_ship_promotion_draft(
        str(omitted_path), elig_empty, {"snapshot_digest": draft.candidate_digest},
        approver="owner", hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
    )
    assert res_rg["allowed"] is True

    # Digest fallback: ship_elig digest used when review_gate snapshot_digest is empty
    res_se = workflow_cli._evaluate_ship_promotion_draft(
        str(omitted_path), allow_elig, {},
        approver="owner", hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
    )
    assert res_se["allowed"] is True

    # ship_elig=None with wrong snapshot_digest -> candidate_digest_mismatch
    res_mm = workflow_cli._evaluate_ship_promotion_draft(
        str(omitted_path), None, {"snapshot_digest": "wrong-digest"},
        approver="owner", hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
    )
    assert res_mm["allowed"] is False and "candidate_digest_mismatch" in res_mm["reasons"]

    # ship_elig=None with empty review_gate -> missing_candidate_digest
    res_miss = workflow_cli._evaluate_ship_promotion_draft(
        str(omitted_path), None, {},
        approver="owner", hmac_key_env="SYNAPSE_PROMOTION_HMAC_KEY",
    )
    assert res_miss["allowed"] is False and "missing_candidate_digest" in res_miss["reasons"]

    # _check_ship_promotion_gates returns passed=False when release_policy_input yields HOLD/DENY
    hold_pol = tmp_path / "hold_pol.json"
    hold_pol.write_text(json.dumps({
        "policy": {"project": "demo", "required_environments": ["staging"], "require_review_approval": True},
        "evidence": {
            "project": "demo", "build_sha": "abc", "source_ref": "main",
            "artifact_digest": draft.candidate_digest, "target": "staging",
            "recorded_utc": "2020-01-01T00:00:00Z", "environments_passed": [], "review_approved": False,
        },
    }), encoding="utf-8")
    ship_e, gov_s, err = workflow_cli._check_ship_promotion_gates(
        str(hold_pol), "staging", "", "SYNAPSE_PROMOTION_HMAC_KEY",
        {"snapshot_digest": draft.candidate_digest}, {"passed": True},
        approver="owner", dry_run=False,
    )
    assert ship_e is not None and ship_e["outcome"] != "ALLOW"
    assert gov_s is None
    assert err is not None and err["passed"] is False
