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
        "remediate_optional",
        "track_defects",
        "regression_proof",
        "evaluate_gate",
    )
    ledger = tmp_path / ".synapse/runtime/qa/cycles/cycles.jsonl"
    assert ledger.is_file() and b"\r\n" not in ledger.read_bytes()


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
    dec = json.loads(capsys.readouterr().out)
    assert dec["outcome"] == "ALLOW" and dec["shadow"] is True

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
