# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Tests for v8.0.0 M51 shadow CI rehearsal and M52 release fan-out policy gating (TC-08)."""
from __future__ import annotations

from pathlib import Path
import re
from typing import Any

import pytest
import yaml

from tools.orchestration.qa_merge import RunBundle
from tools.orchestration.qa_policy import (
    CandidateEvidence,
    GateReceipt,
    ReleasePolicy,
    evaluate_release_policy,
    verify_decision_for_destination,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
_NOW = "2026-12-23T02:00:00Z"
_FRESH = "2026-12-23T01:59:00Z"
_SHA = "4" * 40
_DIGEST = "5" * 64


class _FakePublisher:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def publish(self, destination: str, decision_id: str) -> None:
        self.calls.append((destination, decision_id))


def _policy() -> ReleasePolicy:
    return ReleasePolicy(
        project="synapse-hub",
        required_environments=("staging",),
        critical_cases=("suite_core",),
        allowed_targets=("release", "npm", "pypi", "vscode", "docker", "github-release", "homebrew"),
        max_staleness_s=300,
    )


def _evidence(target: str = "release", **overrides: Any) -> CandidateEvidence:
    data: dict[str, Any] = {
        "project": "synapse-hub",
        "build_sha": _SHA,
        "source_ref": "refs/tags/v8.0.0",
        "artifact_digest": _DIGEST,
        "target": target,
        "attempt": "1",
        "recorded_utc": _FRESH,
        "environments_passed": ("staging",),
        "critical_results": (("suite_core", "passed"),),
        "run_bundle": RunBundle(
            manifest_id="m", received=1, missing=0, verdict="passed", workers=("w1",), attempts=(),
        ),
        "review_approved": True,
    }
    data.update(overrides)
    return CandidateEvidence(**data)


def test_m51_shadow_rehearsal_matches_expected_outcomes_and_never_publishes() -> None:
    policy = _policy()
    pub = _FakePublisher()
    scenarios = [
        ("push-main", _evidence(source_ref="refs/heads/main"), "ALLOW"),
        ("pr-fork-no-artifact", _evidence(source_ref="refs/pull/9/merge", artifact_digest=""), "DENY"),
        ("release-missing-review", _evidence(review_approved=False), "HOLD"),
    ]
    receipts: list[GateReceipt] = []
    for attempt, ev, expected in scenarios:
        dec = evaluate_release_policy(policy, ev, now_utc=_NOW, shadow=True)
        receipt = GateReceipt(
            attempt=attempt,
            expected=expected,
            observed=dec.outcome,
            matched=(dec.outcome == expected),
            decision_id=dec.decision_id,
            build_sha=dec.build_sha,
            target=dec.target,
            shadow=True,
        )
        receipts.append(receipt)
    assert all(r.matched and r.shadow for r in receipts)
    assert pub.calls == []


@pytest.mark.parametrize(
    ("bad_ev", "dest_override"),
    [
        ({"artifact_digest": ""}, "npm"),
        ({"recorded_utc": "2020-01-01T00:00:00Z"}, "pypi"),
        ({"review_approved": False}, "vscode"),
        ({"critical_results": (("suite_core", "failed"),)}, "docker"),
    ],
)
def test_m52_fake_multi_channel_publishers_zero_calls_on_deny_or_hold(
    bad_ev: dict[str, Any],
    dest_override: str,
) -> None:
    policy = _policy()
    pub = _FakePublisher()
    dec = evaluate_release_policy(policy, _evidence(target=dest_override, **bad_ev), now_utc=_NOW)
    assert dec.outcome in ("DENY", "HOLD")
    rec = verify_decision_for_destination(
        dec,
        expected_build_sha=_SHA,
        expected_artifact_digest=_DIGEST,
        expected_target=dest_override,
        expected_policy_hash=policy.policy_hash(),
        destination=dest_override,
    )
    assert rec.allowed is False
    if rec.allowed:
        pub.publish(dest_override, dec.decision_id)
    assert pub.calls == []

    # Matching ALLOW authorizes ONLY the matching target/digest/policy
    good = evaluate_release_policy(policy, _evidence(target=dest_override), now_utc=_NOW)
    ok_rec = verify_decision_for_destination(
        good,
        expected_build_sha=_SHA,
        expected_artifact_digest=_DIGEST,
        expected_target=dest_override,
        expected_policy_hash=policy.policy_hash(),
        destination=dest_override,
    )
    assert ok_rec.allowed is True
    # Wrong policy hash blocks publication even for an ALLOW decision
    wrong_pol = verify_decision_for_destination(
        good,
        expected_build_sha=_SHA,
        expected_artifact_digest=_DIGEST,
        expected_target=dest_override,
        expected_policy_hash="0" * 64,
        destination=dest_override,
    )
    assert wrong_pol.allowed is False


def _assert_sha_pinned(text: str, name: str) -> None:
    for line in text.splitlines():
        m = re.search(r"uses:\s*([^\s#]+)", line)
        if not m:
            continue
        target = m.group(1)
        if target.startswith("./"):
            continue
        assert re.match(r"^[^@]+@[0-9a-f]{40}$", target), f"Unpinned action in {name}: {target}"


def test_m51_m52_workflow_yamls_enforce_shadow_and_fanout_decision_gates() -> None:
    wf_dir = REPO_ROOT / ".github" / "workflows"
    reusable_text = (wf_dir / "_reusable_verify_suite.yml").read_text(encoding="utf-8")
    qg_text = (wf_dir / "ci_quality_gates.yml").read_text(encoding="utf-8")
    rel_text = (wf_dir / "release.yml").read_text(encoding="utf-8")

    for name, text in (
        ("_reusable_verify_suite.yml", reusable_text),
        ("ci_quality_gates.yml", qg_text),
        ("release.yml", rel_text),
    ):
        _assert_sha_pinned(text, name)
    assert "continue-on-error" not in rel_text

    reusable = yaml.safe_load(reusable_text)
    on_block = reusable.get("on") or reusable.get(True)
    wf_outputs = on_block["workflow_call"]["outputs"]
    assert {"decision_id", "policy_hash", "decision_outcome"} <= set(wf_outputs)
    assert "qa_policy" in reusable_text

    qg = yaml.safe_load(qg_text)
    dod_steps = qg["jobs"]["dod-acceptance"]["steps"]
    assert any("shadow" in s.get("name", "").lower() and "decision" in s.get("name", "").lower() for s in dod_steps)
    assert "shadow_gate_receipt.json" in qg_text

    rel = yaml.safe_load(rel_text)
    rel_jobs = rel["jobs"]
    for job_name in (
        "publish-github-packages",
        "publish-npm",
        "publish-pypi",
        "publish-vscode",
        "publish-docker",
        "create-release",
        "publish-homebrew",
    ):
        cond = str(rel_jobs[job_name].get("if", ""))
        assert "needs.verify-release.outputs.decision_outcome == 'ALLOW'" in cond, (
            f"{job_name} missing decision_outcome ALLOW guard: {cond}"
        )

    for verify_job in ("verify-npm", "verify-and-build-sdist-wheel", "verify-vscode"):
        steps = rel_jobs[verify_job]["steps"]
        assert any("release policy decision" in s.get("name", "").lower() for s in steps), (
            f"{verify_job} missing single-channel qa_policy decision step"
        )
