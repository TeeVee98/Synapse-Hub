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
