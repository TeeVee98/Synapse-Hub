# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Tests for v8.0.0 M50A /ship eligibility parity with qa_policy (TC-16)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tools.orchestration import workflow_cli
from tools.orchestration.qa_policy import (
    CandidateEvidence,
    ReleasePolicy,
    evaluate_release_policy,
)

_SHA = "d" * 40
_DIGEST = "e" * 64


def _prepare_ship_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    plan_file = tmp_path / ".synapse" / "plans" / "demo-plan.md"
    plan_file.parent.mkdir(parents=True, exist_ok=True)
    plan_file.write_text("# Demo Plan\n", encoding="utf-8")
    receipt_file = tmp_path / "reports" / "code_review_receipt.json"
    receipt_file.parent.mkdir(parents=True, exist_ok=True)
    receipt_file.write_text(json.dumps({"verdict": "APPROVED"}), encoding="utf-8")

    monkeypatch.setattr(
        workflow_cli,
        "_verify_ship_review_receipt",
        lambda _root, _path, _plan=None: (True, {"approved": True, "snapshot_digest": _DIGEST}),
    )
    monkeypatch.setattr(
        workflow_cli,
        "_ship_verification",
        lambda *_a, **_kw: {"skipped": False, "passed": True, "status": "VERIFIED"},
    )
    return plan_file, receipt_file


@pytest.mark.parametrize(
    ("scenario", "ev_patch", "expected_outcome"),
    [
        ("allow", {}, "ALLOW"),
        ("confirmed_failure", {"critical_results": [["case_a", "failed"]]}, "DENY"),
        ("stale_receipt", {"recorded_utc": "2020-01-01T00:00:00Z"}, "HOLD"),
        ("incomplete_shard", {"run_bundle_missing": 1, "run_bundle_verdict": "blocked"}, "HOLD"),
        ("missing_review", {"review_approved": False}, "HOLD"),
    ],
)
def test_m50a_ship_matches_ci_policy_and_blocks_cleanup_when_not_allow(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scenario: str,
    ev_patch: dict[str, Any],
    expected_outcome: str,
) -> None:
    plan_file, receipt_file = _prepare_ship_fixture(tmp_path, monkeypatch)
    published_calls: list[str] = []
    cleanup_calls: list[str] = []

    monkeypatch.setattr(
        workflow_cli,
        "_harvest_ship_plan",
        lambda *a, **kw: (cleanup_calls.append(scenario), {"workflow": "ship", "passed": True, "published": False})[1],
    )

    from datetime import datetime, timezone

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload: dict[str, Any] = {
        "policy": {
            "project": "demo",
            "required_environments": ["staging"],
            "critical_cases": ["case_a"],
            "allowed_targets": ["staging"],
            "max_staleness_s": 300,
        },
        "evidence": {
            "project": "demo",
            "build_sha": _SHA,
            "source_ref": "refs/heads/main",
            "artifact_digest": _DIGEST,
            "target": "staging",
            "attempt": "1",
            "recorded_utc": now_iso,
            "environments_passed": ["staging"],
            "critical_results": [["case_a", "passed"]],
            "review_approved": True,
            "run_bundle_missing": 0,
            "run_bundle_verdict": "passed",
            **ev_patch,
        },
    }
    policy_input = tmp_path / f"ship_policy_{scenario}.json"
    policy_input.write_text(json.dumps(payload), encoding="utf-8")

    ship_res = workflow_cli.run_ship_workflow(
        repo_root=str(tmp_path),
        plan_path=str(plan_file.relative_to(tmp_path)),
        review_receipt_path=str(receipt_file.relative_to(tmp_path)),
        dry_run=True,
        release_policy_input=str(policy_input),
        release_target="staging",
    )

    # Independent CI/qa_policy decision on identical inputs
    from tools.orchestration.qa_merge import RunBundle

    pol = ReleasePolicy(
        project="demo",
        required_environments=("staging",),
        critical_cases=("case_a",),
        allowed_targets=("staging",),
        max_staleness_s=300,
    )
    ev_raw = payload["evidence"]
    ev = CandidateEvidence(
        project=ev_raw["project"],
        build_sha=ev_raw["build_sha"],
        source_ref=ev_raw["source_ref"],
        artifact_digest=ev_raw["artifact_digest"],
        target=ev_raw["target"],
        attempt=ev_raw["attempt"],
        recorded_utc=ev_raw["recorded_utc"],
        environments_passed=tuple(ev_raw["environments_passed"]),
        critical_results=tuple((r[0], r[1]) for r in ev_raw["critical_results"]),
        review_approved=bool(ev_raw["review_approved"]),
        run_bundle=RunBundle(
            manifest_id="m",
            received=1,
            missing=int(ev_raw["run_bundle_missing"]),
            verdict=str(ev_raw["run_bundle_verdict"]),
            workers=("w1",),
            attempts=(),
        ),
    )
    ci_dec = evaluate_release_policy(pol, ev, now_utc=now_iso)

    elig = ship_res["ship_eligibility"]
    assert elig["outcome"] == expected_outcome == ci_dec.outcome
    assert tuple(elig["reasons"]) == ci_dec.reasons
    assert published_calls == []
    assert elig["published"] is False
    if expected_outcome == "ALLOW":
        assert ship_res["passed"] is True
        assert cleanup_calls == [scenario]
    else:
        assert ship_res["passed"] is False
        assert cleanup_calls == []
        assert plan_file.is_file()
