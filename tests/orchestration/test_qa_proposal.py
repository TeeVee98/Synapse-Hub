# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario verification suite for M21 opt-in healing proposals and draft PRs."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path

import pytest

from tools.orchestration import qa_platform, qa_routes
from tools.orchestration.qa_case import canonical_project_id
from tools.orchestration.qa_locator import (
    BrokenLocatorSpec,
    DomNode,
    LocatorCandidate,
    select_locator_candidate,
)
from tools.orchestration.qa_proposal import (
    HEAL_AUTHORITIES,
    HEAL_POLICIES,
    FakeGitRemote,
    HealAuthority,
    Proposal,
    evaluate_run_healing,
    propose_repair,
)
from tools.orchestration.qa_repair import RepairTrial


def _make_verified(root: Path, idx: int = 0) -> tuple[LocatorCandidate, RepairTrial]:
    rel = f"pages/item_{idx}.page.ts"
    page = root / rel
    page.parent.mkdir(parents=True, exist_ok=True)
    old_loc = f"this.page.locator('#old-{idx}')"
    page.write_text(
        "export class ItemPage {\n"
        "  constructor(private readonly page: any) {}\n"
        f"  buy() {{ return {old_loc}; }}\n"
        "}\n",
        encoding="utf-8",
        newline="\n",
    )
    cand = select_locator_candidate(
        root,
        target=rel,
        runner="playwright",
        spec=BrokenLocatorSpec(old_locator=old_loc, role="button", name=f"Buy {idx}", context="card"),
        dom_nodes=(DomNode(f"n-{idx}", role="button", name=f"Buy {idx}", context="card"),),
    )
    assert cand.eligible is True
    trial = RepairTrial(
        patch_hash=cand.patch_hash,
        reproduced=True,
        clean_runs=2,
        verified=True,
        trial_id=f"trial-{idx}",
        target=cand.target,
        expected_signature="LocatorError:buy",
        reproduced_signature="LocatorError:buy",
        neighbors_passed=True,
        negative_control_failed=True,
        original_tree_intact=True,
        cleaned_up=True,
        evidence_complete=True,
    )
    return cand, trial


# ---------------------------------------------------------------------------
# 1. POSITIVE: Authorized draft PR, idempotent replay, local-only, qa run hook
# ---------------------------------------------------------------------------


def test_positive_authorized_draft_pr_and_idempotency(tmp_path: Path) -> None:
    assert HEAL_POLICIES == ("off", "local", "draft-pr")
    assert HEAL_AUTHORITIES == ("none", "local-only", "draft-pr")
    cand, trial = _make_verified(tmp_path)
    project_id = canonical_project_id(tmp_path)
    auth = HealAuthority(project=project_id, allow_draft_pr=True, actor="qa-bot")
    remote = FakeGitRemote()
    before_ev = {"run_id": "run-1", "status": "failed", "signature": "LocatorError:buy"}
    after_ev = {"trial_id": trial.trial_id, "clean_runs": 2, "negative_control_failed": True}

    prop = propose_repair(
        tmp_path,
        run_id="run-1",
        head_sha="abcdef1234567890",
        candidate=cand,
        trial=trial,
        policy="draft-pr",
        authority=auth,
        remote=remote,
        before_evidence=before_ev,
        after_evidence=after_ev,
    )
    assert isinstance(prop, Proposal)
    assert prop.state == "draft_pr_created"
    assert prop.draft_url is not None and prop.draft_url.startswith("https://")
    assert prop.merged is False
    assert prop.branch_name == f"qa-heal/abcdef123456/{cand.patch_hash[:12]}"
    assert "LocatorError:buy" in prop.pr_body
    assert "negative_control_failed" in prop.pr_body
    assert Path(prop.patch_path).is_file()
    patch_text = Path(prop.patch_path).read_text(encoding="utf-8")
    assert f"-  buy() {{ return {cand.old_locator}; }}\n" in patch_text
    assert f"+  buy() {{ return {cand.new_locator}; }}\n" in patch_text
    assert len(remote.branches) == 1
    assert len(remote.draft_prs) == 1
    pr_record = next(iter(remote.draft_prs.values()))
    assert pr_record["draft"] is True and pr_record["merged"] is False

    # Replay produces same single branch and draft PR (zero duplicates)
    replay = propose_repair(
        tmp_path,
        run_id="run-1",
        head_sha="abcdef1234567890",
        candidate=cand,
        trial=trial,
        policy="draft-pr",
        authority=auth,
        remote=remote,
        before_evidence=before_ev,
        after_evidence=after_ev,
    )
    assert replay.draft_url == prop.draft_url
    assert len(remote.branches) == 1
    assert len(remote.draft_prs) == 1
    ledger = tmp_path / ".synapse/runtime/qa/proposals/proposals.jsonl"
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1


def test_positive_local_policy_and_qa_run_keeps_verdict_immutable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cand, trial = _make_verified(tmp_path)
    remote = FakeGitRemote()
    prop = propose_repair(
        tmp_path,
        run_id="run-local",
        head_sha="1111222233334444",
        candidate=cand,
        trial=trial,
        policy="local",
        remote=remote,
    )
    assert prop.state == "local_patch_only"
    assert prop.draft_url is None
    assert prop.merged is False
    assert Path(prop.patch_path).is_file()
    assert len(remote.branches) == 0
    assert len(remote.draft_prs) == 0

    # End-to-end qa_platform.main(["run", ..., "--heal", "local", "--json"])
    test_file = tmp_path / "test_fail_m21.py"
    test_file.write_text("def test_fail() -> None:\n    assert 1 == 2\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    exit_code = qa_platform.main(["run", "test_fail_m21.py", "--heal", "local", "--heal-authority", "local-only", "--json"])
    captured = capsys.readouterr().out
    assert exit_code == 1
    payload = json.loads(captured)
    assert payload["status"] == "failed"
    assert "healing" in payload
    assert payload["healing"]["policy"] == "local"
    saved = tmp_path / ".synapse/runtime/qa" / f"{payload['run_id']}.json"
    saved_data = json.loads(saved.read_text(encoding="utf-8"))
    assert saved_data["status"] == "failed"
    assert "healing" not in saved_data


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Denied authority, unverified trial, foreign project, no merge
# ---------------------------------------------------------------------------


def test_negative_denied_authority_and_unverified_rejected(tmp_path: Path) -> None:
    cand, trial = _make_verified(tmp_path)
    project_id = canonical_project_id(tmp_path)
    remote = FakeGitRemote()

    # Denied authority: allow_draft_pr=False
    p_denied = propose_repair(
        tmp_path, run_id="r1", head_sha="aaaa1111bbbb2222", candidate=cand, trial=trial,
        policy="draft-pr", authority=HealAuthority(project=project_id, allow_draft_pr=False), remote=remote,
    )
    assert p_denied.state == "local_patch_only" and p_denied.draft_url is None
    assert "authority_denied" in p_denied.reasons
    assert len(remote.draft_prs) == 0

    # Foreign project authority
    p_foreign = propose_repair(
        tmp_path, run_id="r2", head_sha="aaaa1111bbbb2222", candidate=cand, trial=trial,
        policy="draft-pr", authority=HealAuthority(project="other-proj", allow_draft_pr=True), remote=remote,
    )
    assert p_foreign.state == "local_patch_only" and "authority_denied" in p_foreign.reasons
    assert len(remote.draft_prs) == 0

    # Unverified trial rejected without writing patch or calling remote
    unverified = RepairTrial(patch_hash=cand.patch_hash, reproduced=True, clean_runs=1, verified=False, trial_id="t-bad")
    p_unv = propose_repair(
        tmp_path, run_id="r3", head_sha="aaaa1111bbbb2222", candidate=cand, trial=unverified,
        policy="draft-pr", authority=HealAuthority(project=project_id, allow_draft_pr=True), remote=remote,
    )
    assert p_unv.state == "rejected_unverified" and p_unv.patch_path == ""
    assert len(remote.draft_prs) == 0

    # FakeGitRemote strictly rejects non-draft PR, defaults to draft=True, and has no merge API
    with pytest.raises(ValueError, match="draft"):
        remote.create_draft_pr("b", "t", "body", base_sha="abc", patch_hash="def", draft=False)
    default_url = remote.create_draft_pr("b2", "t2", "body2", base_sha="def", patch_hash="12345678")
    assert default_url.startswith("https://")
    assert remote.draft_prs[("def", "12345678")]["draft"] is True
    assert remote.draft_prs[("def", "12345678")]["merged"] is False
    assert not hasattr(remote, "merge_pr")

    # Disabled policy and invalid policy
    p_off = propose_repair(tmp_path, run_id="r4", head_sha="aaaa1111bbbb2222", candidate=cand, trial=trial, policy="off")
    assert p_off.state == "disabled"
    with pytest.raises(ValueError, match="policy"):
        propose_repair(tmp_path, run_id="r5", head_sha="aaaa1111bbbb2222", candidate=cand, trial=trial, policy="auto-merge")  # type: ignore[arg-type]


def test_negative_evaluate_run_healing_filters_and_validates(tmp_path: Path) -> None:
    passed = evaluate_run_healing(tmp_path, {"status": "passed", "diagnoses": []}, policy="local")
    assert passed["evaluated"] == 0 and "run_not_failed" in passed["skipped_reasons"]

    off = evaluate_run_healing(tmp_path, {"status": "failed", "diagnoses": []}, policy="off")
    assert off["evaluated"] == 0 and "healing_disabled" in off["skipped_reasons"]

    prod = evaluate_run_healing(
        tmp_path, {"status": "failed", "diagnoses": [{"category": "product"}]}, policy="local"
    )
    assert prod["evaluated"] == 0 and "no_automation_diagnosis" in prod["skipped_reasons"]

    auto = evaluate_run_healing(
        tmp_path, {"status": "failed", "diagnoses": [{"category": "automation", "cluster_id": "clu-1"}]},
        policy="draft-pr", authority_mode="none",
    )
    assert auto["evaluated"] == 1 and "isolated_runner_not_configured" in auto["skipped_reasons"]

    with pytest.raises(ValueError, match="policy"):
        evaluate_run_healing(tmp_path, {"status": "failed"}, policy="bogus")
    with pytest.raises(ValueError, match="authority"):
        evaluate_run_healing(tmp_path, {"status": "failed"}, policy="local", authority_mode="bogus")


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Empty sha/trial, missing remote, route_contract opt_in_heal
# ---------------------------------------------------------------------------


def test_boundary_empty_refs_remote_failure_and_route_contract(tmp_path: Path) -> None:
    cand, trial = _make_verified(tmp_path)
    project_id = canonical_project_id(tmp_path)
    auth = HealAuthority(project=project_id, allow_draft_pr=True)

    with pytest.raises(ValueError, match="head_sha"):
        propose_repair(tmp_path, run_id="r", head_sha="   ", candidate=cand, trial=trial, policy="local")

    no_remote = propose_repair(
        tmp_path, run_id="r", head_sha="1234567890ab", candidate=cand, trial=trial,
        policy="draft-pr", authority=auth, remote=None,
    )
    assert no_remote.state == "local_patch_only" and "remote_unavailable" in no_remote.reasons

    class _BoomRemote(FakeGitRemote):
        def create_draft_pr(self, branch_name: str, title: str, body: str, *, base_sha: str, patch_hash: str, draft: bool = True) -> str:
            raise RuntimeError("network down")

    failed_remote = propose_repair(
        tmp_path, run_id="r", head_sha="1234567890ab", candidate=cand, trial=trial,
        policy="draft-pr", authority=auth, remote=_BoomRemote(),
    )
    assert failed_remote.state == "local_patch_only" and "remote_publish_failed" in failed_remote.reasons

    contract = qa_routes.route_contract()
    assert contract["run"]["opt_in_heal"] is True
    assert contract["review"]["opt_in_heal"] is False
    assert contract["plan"]["read_only"] is True


# ---------------------------------------------------------------------------
# 4. RESILIENCE: Frozen Proposal, mismatch patch hash never accepted
# ---------------------------------------------------------------------------


def test_resilience_frozen_proposal_and_mismatched_patch_hash(tmp_path: Path) -> None:
    cand, trial = _make_verified(tmp_path)
    bad_trial = RepairTrial(patch_hash="different_hash", reproduced=True, clean_runs=2, verified=True, trial_id="t-mis")
    res = propose_repair(
        tmp_path, run_id="r", head_sha="deadbeef1234", candidate=cand, trial=bad_trial, policy="local"
    )
    assert res.state == "rejected_unverified"
    assert res.merged is False
    assert Proposal(trial_id="t", head_sha="h", draft_url=None, state="s").merged is False
    assert HealAuthority(project="p").allow_draft_pr is False
    with pytest.raises(FrozenInstanceError):
        res.merged = True  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        HealAuthority(project="p").allow_draft_pr = True  # type: ignore[misc]


def test_tc24_m23h_bind_repair_to_unchanged_source(tmp_path: Path) -> None:
    """TC-24 (M23H): Changing any unrelated line or revision blocks sandbox apply and draft creation."""
    from tools.orchestration.qa_locator import apply_candidate_to_sandbox, verify_bound_patch

    rel = "pages/bound.page.ts"
    page = tmp_path / rel
    page.parent.mkdir(parents=True, exist_ok=True)
    old_loc = "this.page.locator('#old-b')"
    page.write_text(
        "export class BoundPage {\n"
        "  // line 2 comment\n"
        "  constructor(private readonly page: any) {}\n"
        f"  pay() {{ return {old_loc}; }}\n"
        "}\n",
        encoding="utf-8",
        newline="\n",
    )
    cand = select_locator_candidate(
        tmp_path, target=rel, runner="playwright",
        spec=BrokenLocatorSpec(old_locator=old_loc, role="button", name="Pay", context="form"),
        dom_nodes=(DomNode("b1", role="button", name="Pay", context="form"),),
        base_revision="sha-base-1111",
    )
    assert cand.eligible is True and cand.span == (4, 4) and len(cand.source_digest) == 64
    trial = RepairTrial(
        patch_hash=cand.patch_hash, reproduced=True, clean_runs=2, verified=True,
        trial_id="t-bound", target=rel, expected_signature="LocatorError:b",
        reproduced_signature="LocatorError:b", neighbors_passed=True,
        negative_control_failed=True, original_tree_intact=True, cleaned_up=True, evidence_complete=True,
    )
    # Revision mismatch rejected
    rev_check = verify_bound_patch(tmp_path, cand, expected_revision="sha-other-2222")
    assert rev_check.accepted is False and rev_check.reason == "stale_base_revision"

    # Mutate ONLY an unrelated line (line 2) before apply/proposal
    modified = page.read_text(encoding="utf-8").replace("// line 2 comment", "// edited by teammate")
    page.write_text(modified, encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="Stale source binding"):
        apply_candidate_to_sandbox(tmp_path, cand)

    remote = FakeGitRemote()
    prop_stale = propose_repair(
        tmp_path, run_id="r-stale", head_sha="sha-base-1111", candidate=cand, trial=trial,
        policy="draft-pr", authority=HealAuthority(project=canonical_project_id(tmp_path), allow_draft_pr=True),
        remote=remote,
    )
    assert prop_stale.state == "rejected_stale_source"
    assert prop_stale.draft_url is None and prop_stale.patch_path == ""
    assert len(remote.draft_prs) == 0
    assert "// edited by teammate" in page.read_text(encoding="utf-8")


def test_w1_04_merged_preserved_quarantine_blocks_merge_and_trace_synced(tmp_path: Path) -> None:
    """Positive/Negative/Boundary/Resilience for W1-04 proposal & trace DB consistency."""
    from contextlib import closing
    import sqlite3
    from tools.orchestration import qa_history
    from tools.orchestration.qa_incidents import IncidentStore, SanitizerPolicy
    from tools.orchestration.qa_proposal import (
        propose_regression,
        quarantine_regression_proposals,
        record_reviewed_merge,
    )
    from tools.orchestration.qa_regression import OracleContract, validate_regression_candidate
    from tools.orchestration.qa_repair import TrialExecutionResult, TrialOutcome

    store = IncidentStore(tmp_path)
    pol = SanitizerPolicy(project="demo")
    intake = store.ingest(
        {
            "incident_id": "INC-W104-1",
            "project": "demo",
            "build": "b1",
            "contract_id": "c1",
            "shape": "api",
            "operation": "checkout.submit",
            "outcome_class": "calculation_mismatch",
            "trace_steps": ["checkout.submit"],
            "customer_inputs": {"a": "1"},
            "expected_behavior": "total_equals_110",
        },
        pol,
    )
    assert intake.accepted and intake.incident is not None
    inc = intake.incident
    oracle = OracleContract(expected_behavior="total_equals_110", expected_status=200, expected_value="110")

    def _runner(phase: str, _c: str, _id: str, _w: Path) -> TrialExecutionResult:
        if phase in ("red", "mutation"):
            return TrialExecutionResult(outcome=TrialOutcome.FAIL, failure_signature="AssertionError: mismatch")
        return TrialExecutionResult(outcome=TrialOutcome.PASS)

    proof = validate_regression_candidate(inc, oracle, red_sha="1" * 40, green_sha="2" * 40, runner=_runner)
    assert proof.verified is True

    draft = propose_regression(tmp_path, incident=inc, proof=proof, policy="local")
    assert draft.state == "local_draft_only"
    merged = record_reviewed_merge(
        tmp_path,
        incident_id=inc.incident_id,
        merged_case="tests/regressions/test_w104.py::test_ok",
        reviewer="qa-lead",
        merge_sha="f" * 40,
        requirement_id="REQ-104",
    )
    assert merged.state == "merged"

    # Trace link MUST be queryable in history.sqlite3 immediately BEFORE rebuild_index
    db_path = qa_history.index_path(tmp_path)
    assert db_path.is_file()
    with closing(sqlite3.connect(str(db_path))) as db:
        rows = qa_history.query_trace_links_db(db, project="demo", manual_case_id=inc.incident_id)
    assert len(rows) == 1 and rows[0]["case_id"] == "tests/regressions/test_w104.py::test_ok"

    # Re-proposing a merged incident must NOT overwrite merged state back to local_draft_only
    reproposed = propose_regression(tmp_path, incident=inc, proof=proof, policy="local")
    assert reproposed.state == "merged"
    assert reproposed.merged_case == "tests/regressions/test_w104.py::test_ok"
    assert "already_merged" in reproposed.reasons

    # Revoking derived artifacts removes only matching trace row from trace_links.json and history.sqlite3
    trace_file = tmp_path / ".synapse/runtime/qa/trace_links.json"
    existing_rows = json.loads(trace_file.read_text(encoding="utf-8"))
    existing_rows.append({
        "project": "demo",
        "manual_case_id": "INC-KEEP",
        "case_id": "tests/regressions/test_keep.py::test_keep",
        "requirement_id": "REQ-KEEP",
        "revision": "a" * 40,
    })
    trace_file.write_text(json.dumps(existing_rows), encoding="utf-8")
    quarantine_regression_proposals(tmp_path, incident_id=inc.incident_id, revoke_derived=True)
    kept_json = json.loads(trace_file.read_text(encoding="utf-8"))
    assert [r["manual_case_id"] for r in kept_json] == ["INC-KEEP"]
    with closing(sqlite3.connect(str(db_path))) as db:
        rows_after = qa_history.query_trace_links_db(db, project="demo", manual_case_id=inc.incident_id)
    assert rows_after == []

    # Quarantine in IncidentStore blocks record_reviewed_merge even if draft exists
    intake2 = store.ingest(
        {
            "incident_id": "INC-W104-2",
            "project": "demo",
            "build": "b1",
            "contract_id": "c2",
            "shape": "api",
            "operation": "checkout.submit",
            "outcome_class": "calculation_mismatch",
            "trace_steps": ["checkout.submit"],
            "customer_inputs": {"a": "2"},
            "expected_behavior": "total_equals_120",
        },
        pol,
    )
    assert intake2.accepted and intake2.incident is not None
    proof2 = validate_regression_candidate(
        intake2.incident,
        OracleContract(expected_behavior="total_equals_120", expected_status=200, expected_value="120"),
        red_sha="1" * 40,
        green_sha="2" * 40,
        runner=_runner,
    )
    draft2 = propose_regression(tmp_path, incident=intake2.incident, proof=proof2, policy="local")
    assert draft2.state == "local_draft_only"
    store.quarantine_incident("INC-W104-2", reason="suspected_pii")
    with pytest.raises(ValueError, match="quarantined|revoked"):
        record_reviewed_merge(
            tmp_path,
            incident_id="INC-W104-2",
            merged_case="tests/regressions/test_w104_2.py::test_no",
            reviewer="qa-lead",
            merge_sha="e" * 40,
        )


def test_w2_04_evaluate_run_healing_pipeline_and_max_drafts(tmp_path: Path) -> None:
    """W2-04 (RC-014, RC-015): positive, negative, boundary, resilience checks for healing pipeline and max_drafts_per_run."""
    from tools.orchestration.qa_repair import TrialExecutionResult, TrialOutcome

    project_id = canonical_project_id(tmp_path)
    cand0, trial0 = _make_verified(tmp_path, idx=0)
    cand1, trial1 = _make_verified(tmp_path, idx=1)

    # Negative: max_drafts_per_run=1 blocks a 2nd distinct draft PR in the same run_id
    auth_cap1 = HealAuthority(project=project_id, allow_draft_pr=True, max_drafts_per_run=1)
    remote = FakeGitRemote()
    p0 = propose_repair(tmp_path, run_id="run-cap", head_sha="aaaa1111bbbb2222", candidate=cand0, trial=trial0, policy="draft-pr", authority=auth_cap1, remote=remote)
    assert p0.state == "draft_pr_created" and len(remote.draft_prs) == 1
    p1 = propose_repair(tmp_path, run_id="run-cap", head_sha="aaaa1111bbbb2222", candidate=cand1, trial=trial1, policy="draft-pr", authority=auth_cap1, remote=remote)
    assert p1.state == "local_patch_only" and "max_drafts_per_run_exceeded" in p1.reasons
    assert len(remote.draft_prs) == 1

    # Boundary: idempotent retry of the SAME (head_sha, patch_hash) still succeeds at cap=1
    p0_dup = propose_repair(tmp_path, run_id="run-cap", head_sha="aaaa1111bbbb2222", candidate=cand0, trial=trial0, policy="draft-pr", authority=auth_cap1, remote=remote)
    assert p0_dup.state == "draft_pr_created" and p0_dup.draft_url == p0.draft_url

    # Boundary: max_drafts_per_run=0 denies even the first draft PR
    auth_zero = HealAuthority(project=project_id, allow_draft_pr=True, max_drafts_per_run=0)
    p_zero = propose_repair(tmp_path, run_id="run-zero", head_sha="aaaa1111bbbb2222", candidate=cand1, trial=trial1, policy="draft-pr", authority=auth_zero, remote=remote)
    assert p_zero.state == "local_patch_only" and "max_drafts_per_run_exceeded" in p_zero.reasons

    # Resilience: different run_id gets a fresh budget
    p_other_run = propose_repair(tmp_path, run_id="run-other", head_sha="aaaa1111bbbb2222", candidate=cand1, trial=trial1, policy="draft-pr", authority=auth_cap1, remote=remote)
    assert p_other_run.state == "draft_pr_created" and len(remote.draft_prs) == 2

    # Positive: evaluate_run_healing wires select_locator_candidate -> run_isolated_repair_trial -> propose_repair
    page2 = tmp_path / "pages/item_2.page.ts"
    old_loc2 = "this.page.locator('#old-2')"
    original_src = (
        "export class ItemPage2 {\n"
        "  constructor(private readonly page: any) {}\n"
        f"  buy() {{ return {old_loc2}; }}\n"
        "}\n"
    )
    page2.write_text(original_src, encoding="utf-8", newline="\n")

    def _ok_runner(phase: str, _ws: Path, _data: Path, _timeout: int) -> TrialExecutionResult:
        if phase == "reproduce":
            return TrialExecutionResult(outcome=TrialOutcome.FAIL, failure_signature="LocatorError:buy2", evidence_digest="d-repro")
        if phase == "negative_control":
            return TrialExecutionResult(outcome=TrialOutcome.FAIL, failure_signature="AssertionError:wrong", evidence_digest="d-neg")
        return TrialExecutionResult(outcome=TrialOutcome.PASS, evidence_digest=f"d-{phase}")

    report = {
        "run_id": "run-pipe",
        "revision": "cccc3333dddd4444",
        "status": "failed",
        "diagnoses": [{"category": "automation", "cluster_id": "clu-2"}],
    }
    target_spec = {
        "target": "pages/item_2.page.ts",
        "runner": "playwright",
        "spec": {"old_locator": old_loc2, "role": "button", "name": "Buy 2", "context": "card"},
        "dom_nodes": [{"node_id": "n-2", "role": "button", "name": "Buy 2", "context": "card"}],
        "expected_signature": "LocatorError:buy2",
    }
    remote_pipe = FakeGitRemote()
    auth_pipe = HealAuthority(project=project_id, allow_draft_pr=True, max_drafts_per_run=2)
    res = evaluate_run_healing(
        tmp_path,
        report,
        policy="draft-pr",
        authority_mode="draft-pr",
        authority=auth_pipe,
        remote=remote_pipe,
        trial_runner=_ok_runner,
        healing_targets=[target_spec],
    )
    assert res["evaluated"] == 1
    assert len(res["proposals"]) == 1
    assert res["proposals"][0]["state"] == "draft_pr_created"
    assert res["proposals"][0]["draft_url"]
    assert res["skipped_reasons"] == []
    assert "healing_targets" not in report
    assert page2.read_text(encoding="utf-8") == original_src

    # Boundary: empty healing_targets reports no_healing_targets
    res_empty = evaluate_run_healing(
        tmp_path, report, policy="local", authority_mode="local-only", trial_runner=_ok_runner, healing_targets=[],
    )
    assert res_empty["proposals"] == [] and "no_healing_targets" in res_empty["skipped_reasons"]

    # Negative: ineligible candidate and failing trial are skipped with explicit reasons
    bad_cand_target = {
        "target": "pages/item_2.page.ts",
        "runner": "playwright",
        "spec": {"old_locator": "this.page.locator('#missing')", "role": "button", "name": "Buy 2"},
        "dom_nodes": [{"node_id": "n-2", "role": "button", "name": "Buy 2"}],
        "expected_signature": "LocatorError:buy2",
    }
    res_bad = evaluate_run_healing(
        tmp_path, report, policy="local", authority_mode="local-only", trial_runner=_ok_runner, healing_targets=[bad_cand_target],
    )
    assert res_bad["proposals"] == [] and "old_locator_not_found" in res_bad["skipped_reasons"]

    def _fail_runner(phase: str, _ws: Path, _data: Path, _timeout: int) -> TrialExecutionResult:
        return TrialExecutionResult(outcome=TrialOutcome.PASS, evidence_digest=f"d-{phase}")

    res_unrepro = evaluate_run_healing(
        tmp_path, report, policy="local", authority_mode="local-only", trial_runner=_fail_runner, healing_targets=[target_spec],
    )
    assert res_unrepro["proposals"] == [] and "failure_not_reproduced" in res_unrepro["skipped_reasons"]

