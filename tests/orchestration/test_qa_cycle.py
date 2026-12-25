# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Tests for v8.0.0 M50 closed-loop cycle orchestration and qa cycle/gate CLI routes."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.orchestration import qa_platform, qa_policy
from tools.orchestration.qa_cycle import Cycle, CycleBudget, cycle_status, resume_cycle, run_cycle
from tools.orchestration.qa_merge import RunBundle
from tools.orchestration.qa_policy import CandidateEvidence, ReleasePolicy
from tools.orchestration.qa_sync import ReplicaState
from tools.orchestration.qa_view import QualityView

_NOW = "2026-12-23T02:00:00Z"
_FRESH = "2026-12-23T01:59:00Z"
_SHA = "1" * 40
_DIGEST = "2" * 64


def _policy() -> ReleasePolicy:
    return ReleasePolicy(
        project="demo",
        required_environments=("staging",),
        critical_cases=("case_a",),
        allowed_targets=("staging",),
        max_staleness_s=300,
    )


def _evidence(build_sha: str = _SHA, *, verdict: str = "passed", recorded_utc: str = _FRESH) -> CandidateEvidence:
    return CandidateEvidence(
        project="demo",
        build_sha=build_sha,
        source_ref="refs/heads/main",
        artifact_digest=_DIGEST,
        target="staging",
        attempt="1",
        recorded_utc=recorded_utc,
        environments_passed=("staging",),
        critical_results=(("case_a", "passed" if verdict == "passed" else "failed"),),
        run_bundle=RunBundle(
            manifest_id="m1", received=1, missing=0, verdict=verdict, workers=("w1",), attempts=(),
        ),
        replica_state=ReplicaState(
            project="demo", cursor="5", watermark=5, pending=0, conflicts=0, lag_ms=0, stale=False,
        ),
        quality_view=QualityView(project="demo", watermark="5", incomplete=0, stale=False),
        review_approved=True,
    )


def test_positive_cycle_completes_and_resumes_across_restart(tmp_path: Path) -> None:
    policy = _policy()
    calls: list[tuple[str, int]] = []

    def provider(sha: str, attempt: int) -> CandidateEvidence:
        calls.append((sha, attempt))
        return _evidence(build_sha=sha)

    paused = run_cycle(
        tmp_path,
        cycle_id="cyc-001",
        project="demo",
        build_sha=_SHA,
        target="staging",
        policy=policy,
        evidence_provider=provider,
        stop_after_stage="review",
        now_utc=_NOW,
    )
    assert isinstance(paused, Cycle)
    assert paused.state == "paused"
    assert paused.cursor == "review"
    assert paused.steps_completed == ("plan", "execute", "review")
    assert paused.draft_promoted is False

    resumed = resume_cycle(
        tmp_path,
        cycle_id="cyc-001",
        policy=policy,
        evidence_provider=provider,
        now_utc=_NOW,
    )
    assert resumed.state == "completed"
    assert resumed.cursor == "evaluate_gate"
    assert resumed.decision == "ALLOW"
    assert resumed.draft_promoted is False
    assert resumed.steps_completed == (
        "plan",
        "execute",
        "review",
        "evaluate_gate",
    )
    assert resumed.steps_skipped == (
        "remediate_optional",
        "track_defects",
        "regression_proof",
    )
    assert len(resumed.stage_receipts) == 7
    ledger = tmp_path / ".synapse/runtime/qa/cycles/cycles.jsonl"
    assert ledger.is_file() and b"\r\n" not in ledger.read_bytes()

    # With explicit remediation and defect-write authority, all 7 stages execute
    full = run_cycle(
        tmp_path,
        cycle_id="cyc-full-001",
        project="demo",
        build_sha=_SHA,
        target="staging",
        policy=policy,
        evidence_provider=provider,
        budget=CycleBudget(allow_remediation=True, allow_defect_writes=True),
        now_utc=_NOW,
    )
    assert full.state == "completed"
    assert full.steps_skipped == ()
    assert len(full.steps_completed) == 7
    rmap = dict(full.stage_receipts)
    assert rmap["plan"].startswith("policy:")
    assert rmap["execute"] == f"build:{_SHA[:12]}"
    assert rmap["review"] == "review:checked:demo"
    assert rmap["remediate_optional"] == "remediation:authorized:demo"
    assert rmap["regression_proof"] == "remediation:authorized:demo"
    assert rmap["track_defects"] == "defects:authorized:demo"
    assert rmap["evaluate_gate"] == "decision:ALLOW"
    assert dict(resumed.stage_receipts)["remediate_optional"] == "skipped_by_budget"
    assert dict(resumed.stage_receipts)["plan"].startswith("policy:")


def test_negative_cycle_repeat_failure_draft_promotion_and_stale_sha(tmp_path: Path) -> None:
    policy = _policy()

    # Draft promotion is strictly forbidden
    with pytest.raises(ValueError, match="draft promotion"):
        run_cycle(
            tmp_path,
            cycle_id="cyc-no-draft",
            project="demo",
            build_sha=_SHA,
            target="staging",
            policy=policy,
            evidence_provider=lambda sha, _a: _evidence(build_sha=sha),
            budget=CycleBudget(allow_draft_promotion=True),
            now_utc=_NOW,
        )

    # Repeat failures stop the loop safely without runaway retries
    stopped = run_cycle(
        tmp_path,
        cycle_id="cyc-fail",
        project="demo",
        build_sha=_SHA,
        target="staging",
        policy=policy,
        evidence_provider=lambda sha, _a: _evidence(build_sha=sha, verdict="failed"),
        budget=CycleBudget(max_attempts=3, max_repeat_failures=2),
        now_utc=_NOW,
    )
    assert stopped.state == "stopped_repeat_failure"
    assert stopped.decision == "DENY"
    assert stopped.repeat_failures == 2
    assert "evaluate_gate" in stopped.steps_completed
    assert ("evaluate_gate", "stopped:DENY") in stopped.stage_receipts
    assert stopped.draft_promoted is False
    assert cycle_status(tmp_path, cycle_id="cyc-fail")["state"] == "stopped_repeat_failure"

    # Stale / mismatched SHA evidence cannot yield ALLOW
    mismatched = run_cycle(
        tmp_path,
        cycle_id="cyc-stale-sha",
        project="demo",
        build_sha=_SHA,
        target="staging",
        policy=policy,
        evidence_provider=lambda _sha, _a: _evidence(build_sha="9" * 40),
        now_utc=_NOW,
    )
    assert mismatched.decision == "DENY"
    assert "build_sha_mismatch" in mismatched.reasons


def test_cli_cycle_and_gate_routes_read_only_and_invalid_args(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(qa_policy, "_utc_now", lambda: _NOW)
    assert cycle_status(tmp_path)["cycles"] == 0
    assert qa_platform.main(["cycle", "--action", "status", "--json"]) == 0
    c_out = json.loads(capsys.readouterr().out)
    assert c_out["cycles"] == 0
    assert qa_platform.main(["gate", "--action", "status", "--json"]) == 0
    g_out = json.loads(capsys.readouterr().out)
    assert g_out["decisions"] == 0
    assert not (tmp_path / ".synapse").exists()

    # Missing required evidence/bindings returns exit code 2
    assert qa_platform.main(["gate", "--action", "evaluate", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)

    # Evaluate via JSON files and verify decision binding
    ev_path = tmp_path / "evidence.json"
    pol_path = tmp_path / "policy.json"
    pol_path.write_text(
        json.dumps({"project": "demo", "required_environments": ["staging"], "critical_cases": ["case_a"]}),
        encoding="utf-8",
    )
    ev_path.write_text(
        json.dumps({
            "project": "demo",
            "build_sha": _SHA,
            "source_ref": "refs/heads/main",
            "artifact_digest": _DIGEST,
            "target": "staging",
            "attempt": "1",
            "recorded_utc": _FRESH,
            "environments_passed": ["staging"],
            "critical_results": [["case_a", "passed"]],
            "review_approved": True,
        }),
        encoding="utf-8",
    )
    # Shadow ALLOW decision is recorded but NOT authorizable by verify-decision
    assert (
        qa_platform.main([
            "gate", "--action", "evaluate",
            "--policy", str(pol_path),
            "--evidence", str(ev_path),
            "--shadow",
            "--json",
        ])
        == 0
    )
    shadow_dec = json.loads(capsys.readouterr().out)
    assert shadow_dec["outcome"] == "ALLOW" and shadow_dec["shadow"] is True
    assert (
        qa_platform.main([
            "gate", "--action", "verify-decision",
            "--decision-id", shadow_dec["decision_id"],
            "--build-sha", _SHA,
            "--artifact-digest", _DIGEST,
            "--target", "staging",
            "--destination", "staging",
            "--json",
        ])
        == 2
    )
    shadow_ver = json.loads(capsys.readouterr().out)
    assert shadow_ver["allowed"] is False
    assert shadow_ver["reason"] == "shadow_decision_not_authorizable"

    # Non-shadow ALLOW decision passes verify-decision
    assert (
        qa_platform.main([
            "gate", "--action", "evaluate",
            "--policy", str(pol_path),
            "--evidence", str(ev_path),
            "--json",
        ])
        == 0
    )
    dec = json.loads(capsys.readouterr().out)
    assert dec["outcome"] == "ALLOW" and dec["shadow"] is False

    assert (
        qa_platform.main([
            "gate", "--action", "verify-decision",
            "--decision-id", dec["decision_id"],
            "--build-sha", _SHA,
            "--artifact-digest", _DIGEST,
            "--target", "staging",
            "--destination", "staging",
            "--json",
        ])
        == 0
    )
    ver = json.loads(capsys.readouterr().out)
    assert ver["allowed"] is True

    # Advancing deterministic clock past the 300s freshness threshold yields HOLD
    monkeypatch.setattr(qa_policy, "_utc_now", lambda: "2026-12-23T02:04:01Z")
    assert (
        qa_platform.main([
            "gate", "--action", "evaluate",
            "--policy", str(pol_path),
            "--evidence", str(ev_path),
            "--shadow",
            "--json",
        ])
        == 0
    )
    stale_dec = json.loads(capsys.readouterr().out)
    assert stale_dec["outcome"] == "HOLD" and "stale_evidence" in stale_dec["reasons"]


def test_w3_06_cli_cycle_start_resume_and_gate_flag_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """W3-06 (RC-048): CLI cycle start/resume, fail-closed empty workspace, skipped gated stages, and gate flag binding."""
    from tools.orchestration import qa_platform

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(qa_policy, "_utc_now", lambda: _NOW)

    # Negative: cycle start missing required flags fails closed (exit 2)
    assert qa_platform.main(["cycle", "--action", "start", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)

    # Negative: cycle start with invalid max_attempts=0 fails closed (exit 2)
    assert qa_platform.main([
        "cycle", "--action", "start", "--project", "demo", "--cycle-id", "c-bad",
        "--build-sha", _SHA, "--target", "staging", "--max-attempts", "0", "--json",
    ]) == 2
    assert "error" in json.loads(capsys.readouterr().out)

    # Negative/Resilience: empty workspace cycle start never fabricates ALLOW (fails closed DENY, exit 1)
    assert qa_platform.main([
        "cycle", "--action", "start", "--project", "demo", "--cycle-id", "c-empty",
        "--build-sha", _SHA, "--target", "staging", "--json",
    ]) == 1
    empty_cyc = json.loads(capsys.readouterr().out)
    assert empty_cyc["decision"] == "DENY"
    assert "remediate_optional" in empty_cyc["steps_skipped"]
    assert "track_defects" in empty_cyc["steps_skipped"]
    assert "regression_proof" in empty_cyc["steps_skipped"]

    # Negative: resume unknown cycle fails closed (exit 2)
    assert qa_platform.main(["cycle", "--action", "resume", "--cycle-id", "does-not-exist", "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)

    # Boundary: stop_after_stage on disabled gated stage pauses without marking it completed
    paused_gate = run_cycle(
        tmp_path,
        cycle_id="c-pause-skip",
        project="demo",
        build_sha=_SHA,
        target="staging",
        policy=_policy(),
        evidence_provider=lambda sha, _a: _evidence(build_sha=sha),
        stop_after_stage="remediate_optional",
        now_utc=_NOW,
    )
    assert paused_gate.state == "paused"
    assert "remediate_optional" not in paused_gate.steps_completed
    assert "remediate_optional" in paused_gate.steps_skipped

    # Positive: CLI cycle start & resume with configured policy/evidence JSON files
    pol_path = tmp_path / "policy.json"
    ev_path = tmp_path / "evidence.json"
    pol_path.write_text(
        json.dumps({"project": "demo", "required_environments": ["staging"], "critical_cases": ["case_a"]}),
        encoding="utf-8",
    )
    ev_path.write_text(
        json.dumps({
            "project": "demo",
            "build_sha": _SHA,
            "source_ref": "refs/heads/main",
            "artifact_digest": _DIGEST,
            "target": "staging",
            "attempt": "1",
            "recorded_utc": _FRESH,
            "environments_passed": ["staging"],
            "critical_results": [["case_a", "passed"]],
            "review_approved": True,
        }),
        encoding="utf-8",
    )
    monkeypatch.setenv("SYNAPSE_QA_POLICY_PATH", str(pol_path))
    monkeypatch.setenv("SYNAPSE_QA_EVIDENCE_PATH", str(ev_path))
    assert qa_platform.main([
        "cycle", "--action", "start", "--project", "demo", "--cycle-id", "c-live",
        "--build-sha", _SHA, "--target", "staging", "--json",
    ]) == 0
    live_cyc = json.loads(capsys.readouterr().out)
    assert live_cyc["decision"] == "ALLOW" and live_cyc["state"] == "completed"
    assert live_cyc["steps_skipped"] == ["remediate_optional", "track_defects", "regression_proof"]

    # CLI resume on completed cycle returns persisted state cleanly
    assert qa_platform.main(["cycle", "--action", "resume", "--cycle-id", "c-live", "--json"]) == 0
    res_cyc = json.loads(capsys.readouterr().out)
    assert res_cyc["cycle_id"] == "c-live" and res_cyc["decision"] == "ALLOW"

    # Positive: CLI gate evaluate populates omitted evidence fields from flags
    ev_min = tmp_path / "evidence_min.json"
    ev_min.write_text(
        json.dumps({
            "recorded_utc": _FRESH,
            "environments_passed": ["staging"],
            "critical_results": [["case_a", "passed"]],
            "review_approved": True,
        }),
        encoding="utf-8",
    )
    assert qa_platform.main([
        "gate", "--action", "evaluate",
        "--policy", str(pol_path),
        "--evidence", str(ev_min),
        "--project", "demo",
        "--build-sha", _SHA,
        "--artifact-digest", _DIGEST,
        "--source-ref", "refs/heads/main",
        "--target", "staging",
        "--attempt", "7",
        "--json",
    ]) == 0
    bound_dec = json.loads(capsys.readouterr().out)
    assert bound_dec["build_sha"] == _SHA
    assert bound_dec["artifact_digest"] == _DIGEST
    assert bound_dec["source_ref"] == "refs/heads/main"
    assert bound_dec["target"] == "staging"
    assert bound_dec["attempt"] == "7"
    assert bound_dec["outcome"] == "ALLOW"

    # Negative: conflicting CLI flags fail closed (exit 2)
    for flag, bad_val in (
        ("--build-sha", "9" * 40),
        ("--artifact-digest", "8" * 64),
        ("--source-ref", "refs/heads/other"),
        ("--target", "prod"),
        ("--attempt", "99"),
        ("--project", "other"),
    ):
        assert qa_platform.main([
            "gate", "--action", "evaluate",
            "--policy", str(pol_path),
            "--evidence", str(ev_path),
            flag, bad_val,
            "--json",
        ]) == 2
        assert "error" in json.loads(capsys.readouterr().out)


def test_w5_02b_frozen_dtos_defaults_and_canonical_cycle_json(tmp_path: Path) -> None:
    """W5-02b (RC-050): Kill surviving qa_cycle mutants on frozen DTOs, defaults, and canonical JSON writers."""
    from dataclasses import FrozenInstanceError
    import tools.orchestration.qa_cycle as qc

    budget = CycleBudget()
    assert (budget.allow_remediation, budget.allow_defect_writes, budget.allow_draft_promotion) == (False, False, False)
    with pytest.raises(FrozenInstanceError):
        budget.max_attempts = 9  # type: ignore[misc]

    cyc = Cycle(cycle_id="c1", state="paused", cursor="plan", decision="HOLD", project="caf\u00e9")
    assert cyc.draft_promoted is False
    with pytest.raises(FrozenInstanceError):
        cyc.state = "completed"  # type: ignore[misc]

    jpath = tmp_path / "cyc.json"
    qc._atomic_write_json(jpath, {"z": "caf\u00e9", "a": 1})
    assert jpath.read_text(encoding="utf-8") == '{"a":1,"z":"caf\\u00e9"}'

    qc._persist_cycle(tmp_path, cyc)
    ledger = (tmp_path / ".synapse/runtime/qa/cycles/cycles.jsonl").read_text(encoding="utf-8")
    assert ledger.endswith("\n") and '"caf\\u00e9"' in ledger
    assert ledger.index('"attempt"') < ledger.index('"cycle_id"')
    loaded = qc._load_cycle(tmp_path, "c1")
    assert loaded.draft_promoted is False and loaded.project == "caf\u00e9"
    # Malformed stage_receipts entry of length 2 string or wrong length list is skipped
    cyc_file = tmp_path / ".synapse/runtime/qa/cycles/c1.json"
    raw_c = json.loads(cyc_file.read_text(encoding="utf-8"))
    raw_c["stage_receipts"] = [["only-one"], "ab", ["plan", "ok"]]
    cyc_file.write_text(json.dumps(raw_c), encoding="utf-8")
    assert qc._load_cycle(tmp_path, "c1").stage_receipts == (("plan", "ok"),)


def test_m28_positive_durable_cycle_single_effect_and_resume(tmp_path: Path) -> None:
    from dataclasses import FrozenInstanceError
    import tools.orchestration.qa_cycle as qc
    import tools.orchestration.qa_workflow_bridge as qwb

    principal = qwb.WorkflowPrincipal(workflow="qa_cycle", rights=frozenset({"execute", "read"}))
    wt_dig = qwb.compute_worktree_digest(tmp_path)
    effects: list[str] = []

    def _dispatch(stage: str, intent_id: str) -> str:
        cur_idx = len(effects)
        persisted, _ = qc._load_durable(tmp_path, "dur-1")
        assert persisted.status == "running"
        assert persisted.checkpoints[cur_idx].status == "dispatched"
        assert persisted.checkpoints[cur_idx].stage == stage
        effects.append(f"{stage}:{intent_id}")
        return f"eff-{stage}"

    r1 = qc.start_durable_cycle(
        tmp_path,
        cycle_id="dur-1",
        project="shop",
        build_sha=_SHA,
        candidate_sha="cand-28",
        principal=principal,
        expected_worktree_digest=wt_dig,
        grant_digest="g" * 64,
        stages=("plan", "execute", "review"),
        dispatcher=_dispatch,
    )
    assert r1.status == "completed"
    assert r1.cursor == 3
    assert r1.candidate_sha == "cand-28"
    assert len(r1.evidence_digest) == 64
    assert len(effects) == 3
    with pytest.raises(FrozenInstanceError):
        r1.status = "mut"  # type: ignore[misc]

    # Resuming twice after completion performs ZERO extra dispatches
    r2 = qc.resume_durable_cycle(
        tmp_path,
        cycle_id="dur-1",
        principal=principal,
        expected_worktree_digest=wt_dig,
        grant_digest="g" * 64,
        dispatcher=_dispatch,
    )
    r3 = qc.resume_durable_cycle(
        tmp_path,
        cycle_id="dur-1",
        principal=principal,
        expected_worktree_digest=wt_dig,
        grant_digest="g" * 64,
        dispatcher=_dispatch,
    )
    assert r2.status == "completed" and r3.status == "completed"
    assert r2.cursor == 3 and r3.cursor == 3
    assert len(effects) == 3


def test_m28_negative_drift_and_missing_right_block_continuation(tmp_path: Path) -> None:
    import tools.orchestration.qa_cycle as qc
    import tools.orchestration.qa_workflow_bridge as qwb

    principal = qwb.WorkflowPrincipal(workflow="qa_cycle", rights=frozenset({"execute"}))
    readonly = qwb.WorkflowPrincipal(workflow="qa_view", rights=frozenset({"read"}))
    wt_dig = qwb.compute_worktree_digest(tmp_path)
    calls: list[str] = []

    def _disp(stage: str, intent_id: str) -> str:
        calls.append(stage)
        return f"eff-{stage}"

    paused = qc.start_durable_cycle(
        tmp_path,
        cycle_id="dur-blk",
        project="shop",
        build_sha=_SHA,
        candidate_sha="c28",
        principal=principal,
        expected_worktree_digest=wt_dig,
        grant_digest="g1" * 32,
        stages=("plan", "execute"),
        crash_at=("execute", "before_dispatch"),
        dispatcher=_disp,
    )
    assert paused.status == "interrupted"
    assert paused.cursor == 1
    assert calls == ["plan"]

    # Missing execute right raises PermissionError
    with pytest.raises(PermissionError):
        qc.resume_durable_cycle(
            tmp_path, cycle_id="dur-blk", principal=readonly,
            expected_worktree_digest=wt_dig, grant_digest="g1" * 32, dispatcher=_disp,
        )

    # Changed grant_digest blocks continuation and persists blocked_grant_drift on disk
    bad_grant = qc.resume_durable_cycle(
        tmp_path, cycle_id="dur-blk", principal=principal,
        expected_worktree_digest=wt_dig, grant_digest="g9" * 32, dispatcher=_disp,
    )
    assert bad_grant.status == "blocked_grant_drift"
    assert qc._load_durable(tmp_path, "dur-blk")[0].status == "blocked_grant_drift"
    assert calls == ["plan"]

    # Changed worktree file blocks continuation
    (tmp_path / "dirty.txt").write_text("changed\n", encoding="utf-8")
    bad_wt = qc.resume_durable_cycle(
        tmp_path, cycle_id="dur-blk", principal=principal,
        expected_worktree_digest=wt_dig, grant_digest="g1" * 32, dispatcher=_disp,
    )
    assert bad_wt.status == "blocked_worktree_drift"
    assert qc._load_durable(tmp_path, "dur-blk")[0].status == "blocked_worktree_drift"
    assert calls == ["plan"]

    # Changed build_sha blocks continuation
    cur_wt = qwb.compute_worktree_digest(tmp_path)
    (tmp_path / "dirty.txt").unlink()
    assert cur_wt != wt_dig
    bad_sha = qc.resume_durable_cycle(
        tmp_path, cycle_id="dur-blk", principal=principal,
        expected_worktree_digest=wt_dig, grant_digest="g1" * 32,
        build_sha="f" * 40, dispatcher=_disp,
    )
    assert bad_sha.status == "blocked_build_drift"
    assert calls == ["plan"]


def test_m28_boundary_crash_before_after_dispatch_and_after_receipt(tmp_path: Path) -> None:
    import tools.orchestration.qa_cycle as qc
    import tools.orchestration.qa_workflow_bridge as qwb

    principal = qwb.WorkflowPrincipal(workflow="qa_cycle", rights=frozenset({"execute"}))
    wt_dig = qwb.compute_worktree_digest(tmp_path)

    # 1. crash before_dispatch -> resume dispatches execute once
    c1_calls: list[str] = []
    r1 = qc.start_durable_cycle(
        tmp_path, cycle_id="cr-before", project="shop", build_sha=_SHA, candidate_sha="c1",
        principal=principal, expected_worktree_digest=wt_dig, grant_digest="a" * 64,
        stages=("plan", "execute"), crash_at=("execute", "before_dispatch"),
        dispatcher=lambda st, iid: (c1_calls.append(st) or f"out-{st}"),
    )
    assert r1.status == "interrupted" and c1_calls == ["plan"]
    assert qc._load_durable(tmp_path, "cr-before")[0].status == "interrupted"
    assert qc._load_durable(tmp_path, "cr-before")[0].cursor == 1
    r1a = qc.resume_durable_cycle(
        tmp_path, cycle_id="cr-before", principal=principal,
        expected_worktree_digest=wt_dig, grant_digest="a" * 64,
        dispatcher=lambda st, iid: (c1_calls.append(st) or f"out-{st}"),
    )
    r1b = qc.resume_durable_cycle(
        tmp_path, cycle_id="cr-before", principal=principal,
        expected_worktree_digest=wt_dig, grant_digest="a" * 64,
        dispatcher=lambda st, iid: (c1_calls.append(st) or f"out-{st}"),
    )
    assert r1a.status == "completed" and r1b.status == "completed"
    assert c1_calls == ["plan", "execute"]

    # 2. crash after_dispatch -> observed effect reconciles WITHOUT replaying execute!
    c2_calls: list[str] = []
    r2 = qc.start_durable_cycle(
        tmp_path, cycle_id="cr-after", project="shop", build_sha=_SHA, candidate_sha="c2",
        principal=principal, expected_worktree_digest=wt_dig, grant_digest="b" * 64,
        stages=("plan", "execute"), crash_at=("execute", "after_dispatch"),
        dispatcher=lambda st, iid: (c2_calls.append(st) or f"out-{st}"),
    )
    assert r2.status == "interrupted" and c2_calls == ["plan", "execute"]
    assert qc._load_durable(tmp_path, "cr-after")[0].status == "interrupted"
    # Without observed effect, reconciliation holds as uncertain (zero replay!)
    r2_hold = qc.resume_durable_cycle(
        tmp_path, cycle_id="cr-after", principal=principal,
        expected_worktree_digest=wt_dig, grant_digest="b" * 64,
        dispatcher=lambda st, iid: (c2_calls.append(st) or f"out-{st}"),
    )
    assert r2_hold.status == "uncertain_effect" and c2_calls == ["plan", "execute"]
    assert qc._load_durable(tmp_path, "cr-after")[0].status == "uncertain_effect"
    # Verify crash_at after_dispatch persisted "dispatched" checkpoint before dispatcher ran
    assert qc._load_durable(tmp_path, "cr-after")[0].checkpoints[1].status == "dispatched"
    # With observed effect digest, stage commits cleanly without second dispatch and persists before next stage
    r2_ok = qc.resume_durable_cycle(
        tmp_path, cycle_id="cr-after", principal=principal,
        expected_worktree_digest=wt_dig, grant_digest="b" * 64,
        observed_effects={"execute": "out-execute"},
        dispatcher=lambda st, iid: (c2_calls.append(st) or f"out-{st}"),
    )
    assert r2_ok.status == "completed" and c2_calls == ["plan", "execute"]
    assert qc._load_durable(tmp_path, "cr-after")[0].checkpoints[1].output_digest == "out-execute"

    # Verify commit_observed persists checkpoint to disk before dispatching subsequent stage
    c_obs_calls: list[str] = []
    qc.start_durable_cycle(
        tmp_path, cycle_id="cr-obs", project="shop", build_sha=_SHA, candidate_sha="co",
        principal=principal, expected_worktree_digest=wt_dig, grant_digest="d" * 64,
        stages=("plan", "execute", "review"), crash_at=("execute", "after_dispatch"),
        dispatcher=lambda st, iid: (c_obs_calls.append(st) or f"out-{st}"),
    )
    def _obs_disp(st: str, iid: str) -> str:
        if st == "review":
            mid, _ = qc._load_durable(tmp_path, "cr-obs")
            assert mid.status == "running"
            assert mid.checkpoints[1].status == "committed"
            assert mid.checkpoints[1].output_digest == "out-execute"
        c_obs_calls.append(st)
        return f"out-{st}"
    r_obs = qc.resume_durable_cycle(
        tmp_path, cycle_id="cr-obs", principal=principal,
        expected_worktree_digest=wt_dig, grant_digest="d" * 64,
        observed_effects={"execute": "out-execute"},
        dispatcher=_obs_disp,
    )
    assert r_obs.status == "completed" and c_obs_calls == ["plan", "execute", "review"]

    # 3. crash after_receipt -> resume records zero duplicate effects
    c3_calls: list[str] = []
    r3 = qc.start_durable_cycle(
        tmp_path, cycle_id="cr-rcpt", project="shop", build_sha=_SHA, candidate_sha="c3",
        principal=principal, expected_worktree_digest=wt_dig, grant_digest="c" * 64,
        stages=("plan", "execute"), crash_at=("execute", "after_receipt"),
        dispatcher=lambda st, iid: (c3_calls.append(st) or f"out-{st}"),
    )
    assert r3.status == "interrupted" and c3_calls == ["plan", "execute"]
    assert qc._load_durable(tmp_path, "cr-rcpt")[0].status == "interrupted"
    assert qc._load_durable(tmp_path, "cr-rcpt")[0].cursor == 2
    r3_done = qc.resume_durable_cycle(
        tmp_path, cycle_id="cr-rcpt", principal=principal,
        expected_worktree_digest=wt_dig, grant_digest="c" * 64,
        dispatcher=lambda st, iid: (c3_calls.append(st) or f"out-{st}"),
    )
    assert r3_done.status == "completed" and c3_calls == ["plan", "execute"]


def test_m28_resilience_stage_intent_reconciliation_and_missing_cycle(tmp_path: Path) -> None:
    from dataclasses import FrozenInstanceError
    import tools.orchestration.qa_cycle as qc
    import tools.orchestration.qa_workflow_bridge as qwb

    principal = qwb.WorkflowPrincipal(workflow="qa_cycle", rights=frozenset({"execute"}))
    wt_dig = qwb.compute_worktree_digest(tmp_path)
    intent = qwb.StageIntent(
        cycle_id="x1", stage="execute", intent_id="int-1",
        worktree_digest=wt_dig, grant_digest="g" * 64, output_digest="", status="dispatched",
    )
    with pytest.raises(FrozenInstanceError):
        intent.status = "mut"  # type: ignore[misc]
    cp = qc.StageCheckpoint(stage="plan", intent_id="int-0", status="pending")
    with pytest.raises(FrozenInstanceError):
        cp.status = "mut"  # type: ignore[misc]
    # Direct reconcile_stage_intent enforces execute right and drift checks
    ro = qwb.WorkflowPrincipal(workflow="viewer", rights=frozenset({"read"}))
    with pytest.raises(PermissionError):
        qwb.reconcile_stage_intent(tmp_path, intent, principal=ro, expected_worktree_digest=wt_dig, expected_grant_digest="g" * 64)
    g_drift = qwb.reconcile_stage_intent(tmp_path, intent, principal=principal, expected_worktree_digest=wt_dig, expected_grant_digest="x" * 64)
    assert g_drift == {"action": "blocked_grant_drift", "replay_allowed": False, "output_digest": ""}
    w_drift = qwb.reconcile_stage_intent(tmp_path, intent, principal=principal, expected_worktree_digest="y" * 24, expected_grant_digest="g" * 64)
    assert w_drift == {"action": "blocked_worktree_drift", "replay_allowed": False, "output_digest": ""}
    # Canonical digest is Unicode-safe and key-sorted
    import hashlib
    from dataclasses import asdict
    expected_raw = json.dumps(
        {
            "cycle_id": "c",
            "build_sha": "caf\u00e9",
            "candidate_sha": "s",
            "status": "completed",
            "cursor": 1,
            "checkpoints": [asdict(cp)],
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    assert qc._durable_digest("c", "caf\u00e9", "s", "completed", 1, (cp,)) == hashlib.sha256(expected_raw).hexdigest()

    rec_unc = qwb.reconcile_stage_intent(
        tmp_path, intent, principal=principal, expected_worktree_digest=wt_dig, expected_grant_digest="g" * 64,
    )
    assert rec_unc["action"] == "hold_uncertain" and rec_unc["replay_allowed"] is False

    rec_done = qwb.reconcile_stage_intent(
        tmp_path, intent, principal=principal, expected_worktree_digest=wt_dig, expected_grant_digest="g" * 64,
        observed_effect_digest="eff-ok",
    )
    assert rec_done["action"] == "commit_observed" and rec_done["replay_allowed"] is False
    assert rec_done["output_digest"] == "eff-ok"

    pending = qwb.StageIntent(
        cycle_id="x1", stage="execute", intent_id="int-2",
        worktree_digest=wt_dig, grant_digest="g" * 64, output_digest="", status="pending",
    )
    rec_pend = qwb.reconcile_stage_intent(
        tmp_path, pending, principal=principal, expected_worktree_digest=wt_dig, expected_grant_digest="g" * 64,
    )
    assert rec_pend["action"] == "dispatch" and rec_pend["replay_allowed"] is True

    committed = qwb.StageIntent(
        cycle_id="x1", stage="execute", intent_id="int-3",
        worktree_digest=wt_dig, grant_digest="g" * 64, output_digest="done-1", status="committed",
    )
    rec_com = qwb.reconcile_stage_intent(
        tmp_path, committed, principal=principal, expected_worktree_digest=wt_dig, expected_grant_digest="g" * 64,
    )
    assert rec_com["action"] == "skip_committed" and rec_com["replay_allowed"] is False

    with pytest.raises(KeyError):
        qc.resume_durable_cycle(
            tmp_path, cycle_id="missing-cyc", principal=principal,
            expected_worktree_digest=wt_dig, grant_digest="g" * 64,
            dispatcher=lambda st, iid: "x",
        )


def test_m57_independent_e2e_exam_journey_proof() -> None:
    from dataclasses import asdict, FrozenInstanceError
    from tools.orchestration import qa_cycle as qc, qa_policy as qp

    sha = "a" * 40
    frozen = qp.freeze_support_contract(sha, required_capabilities=("manual_offline",))
    verified = qp.verify_support_contract(frozen, observed_required={"manual_offline": True}, candidate_sha=sha)
    ok_rows = [
        {"journey": "manual_offline", "candidate_sha": sha, "status": "passed", "evidence_verified": True, "ai_required": False},
        {"journey": "automation_interrupted_resume", "candidate_sha": sha, "status": "passed", "evidence_verified": True},
        {"journey": "qa_lead_evidence_gap_retest", "candidate_sha": sha, "status": "passed", "evidence_verified": True},
    ]
    proof = qc.evaluate_independent_e2e_exam(verified, ok_rows, candidate_sha=sha)
    assert proof.status == "passed"
    assert proof.completed == 3
    assert proof.hold_reasons == ()
    with pytest.raises(FrozenInstanceError):
        proof.completed = 0  # type: ignore[misc]

    # Negative: wrong build, revoked grant, lost runner, critique disagreement, unverified evidence
    bad_rows = [
        {"journey": "manual_offline", "candidate_sha": sha, "status": "passed", "evidence_verified": True, "ai_required": True},
        {"journey": "automation_interrupted_resume", "candidate_sha": "b" * 40, "status": "passed", "grant_revoked": True, "runner_lost_unrecovered": True, "evidence_verified": False},
        {"journey": "qa_lead_evidence_gap_retest", "candidate_sha": sha, "status": "failed", "critique_disagreement": True, "evidence_verified": True},
    ]
    bad = qc.evaluate_independent_e2e_exam(frozen, bad_rows, candidate_sha=sha)
    assert bad.status == "hold"
    assert bad.completed == 0
    for code in (
        "support_contract_not_verified",
        "manual_offline_required_ai",
        "wrong_build:automation_interrupted_resume",
        "grant_revoked:automation_interrupted_resume",
        "runner_lost:automation_interrupted_resume",
        "unverified_evidence:automation_interrupted_resume",
        "critique_disagreement:qa_lead_evidence_gap_retest",
        "journey_not_passed:qa_lead_evidence_gap_retest",
    ):
        assert code in bad.hold_reasons

    # Boundary: empty journeys and partial 2/3
    empty = qc.evaluate_independent_e2e_exam(verified, [], candidate_sha=sha)
    assert empty.status == "hold" and empty.completed == 0
    partial = qc.evaluate_independent_e2e_exam(verified, ok_rows[:2], candidate_sha=sha)
    assert partial.status == "hold" and partial.completed == 2
    assert "missing_journey:qa_lead_evidence_gap_retest" in partial.hold_reasons

    # Verify desktop/qc_reports.py exports pure summarize_journey_proof cleanly (zero cryptography import)
    import ast
    from pathlib import Path as _Path

    src = (_Path(__file__).resolve().parents[2] / "desktop" / "qc_reports.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn_nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "summarize_journey_proof"]
    assert len(fn_nodes) == 1
    assert [a.arg for a in fn_nodes[0].args.args] == ["proof"]
    assert '"summarize_journey_proof"' in src
    assert asdict(proof)["completed"] == 3
