# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Routing and monitoring contracts for the consolidated GitHub Actions workflows."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

from tools.hub import hub_publisher as hp
from tools.hub.package_release import MANDATORY_ARCHIVE_ENTRIES

DIRECTORY = Path(__file__).resolve().parents[2] / ".github/workflows"
TARGET = hp.ReleaseMonitorTargetDTO("owner", "repo", "1.0.0")
TAG = "v1.0.0"
PUSH = {"head_branch": TAG, "event": "push", "status": "completed", "conclusion": "success"}


def workflow(name):
    return yaml.load((DIRECTORY / f"{name}.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def test_positive_release_owner_and_archive():
    paths = [p for p in DIRECTORY.iterdir() if p.suffix in {".yml", ".yaml"}]
    names = {
        "_reusable_verify_suite": "Release / Verification",
        "auto_translate_vi": "Docs / Vietnamese Translation",
        "build_binaries": "Release / Binaries",
        "build_desktop": "Build / Synapse QA Desktop",
        "ci_auto_heal": "CI / Failure Recovery",
        "ci_quality_gates": "CI / Quality Gates",
        "copilot-setup-steps": "Copilot Setup Steps",
        "deploy_docs": "Docs / Deploy",
        "docker": "Release / Docker",
        "lockfile_cve_refresh": "Security / Dependency Updates",
        "nightly_evolution": "QA / Nightly Checks",
        "release": "Release / Publish",
        "security_audit": "Security / Audit",
        "validate_skills": "CI / Skills & Tests",
        "weekly_qa_radar": "QA / Scheduled Reviews",
    }
    assert len(paths) == 15
    assert {p.stem: workflow(p.stem)["name"] for p in paths} == names
    assert ".github/workflows/release.yml" in MANDATORY_ARCHIVE_ENTRIES
    release = workflow("release")
    assert release["on"]["push"] == {"tags": ["v*"]}
    recovery = workflow("ci_auto_heal")["on"]
    assert set(recovery) == {"workflow_dispatch"}
    assert set(recovery["workflow_dispatch"]["inputs"]) == {"run_id", "dry_run", "source_attempt"}
    inputs = release["on"]["workflow_dispatch"]["inputs"]
    assert inputs["mode"]["options"] == ["release", "npm", "pypi", "vscode", "release-pr"]
    assert inputs["publish"]["default"] == "false"


def test_negative_manual_success_cannot_mask_a_failed_tag():
    manual = dict(PUSH, event="workflow_dispatch")
    failed = dict(PUSH, conclusion="failure")
    runs = {"release.yml": [manual, dict(PUSH, head_branch="v2"), failed]}
    assert hp.resolve_release_workflow_run(runs, TAG, TARGET) == failed
    assert hp.resolve_release_workflow_run({"release.yml": [manual]}, TAG, TARGET) is None


@pytest.mark.parametrize("runs", [[], [dict(PUSH, status="queued")], [dict(PUSH, head_branch="other")]])
def test_boundary_absent_or_pending_tag_has_no_terminal_result(runs):
    with patch.object(hp, "_fetch_workflow_runs", return_value=runs) as fetch:
        assert hp._poll_release_workflow_status(TARGET, TAG, "") is None
        fetch.assert_called_once_with("owner", "repo", "release.yml", "")


def test_cli_monitor_queries_only_push_runs_and_handles_invalid_entries():
    response = MagicMock()
    payload = {"workflow_runs": [None, dict(PUSH, event="workflow_dispatch", conclusion="failure"), PUSH]}
    response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
    with patch.object(hp.urllib.request, "urlopen", return_value=response) as request:
        assert hp._poll_release_workflow_status(TARGET, TAG, "test") == "success"
        request.assert_called_once()
        assert "event=push" in request.call_args.args[0].full_url


@pytest.mark.parametrize(("name", "routes"), [
    ("nightly_evolution", [("nightly-evolution", "evolution", "0 0 * * *"), ("nightly-mutation", "mutation", "0 2 * * *")]),
    ("weekly_qa_radar", [
        ("scan-and-verify", "radar", "0 2 * * 1"),
        ("skill-canary-audit", "canary", "0 4 1 * *"),
        ("replay", "lint-corpus", "17 4 * * 1"),
    ]),
])
def test_resilience_independent_schedules_and_manual_tasks(name, routes):
    data = workflow(name)
    assert data["permissions"] == {"contents": "read"}
    assert data["on"]["schedule"] == [{"cron": cron} for _, _, cron in routes]
    assert data["on"]["workflow_dispatch"]["inputs"]["task"]["options"] == [task for _, task, _ in routes]
    for job, task, cron in routes:
        guard = data["jobs"][job]["if"]
        assert f"github.event.schedule == '{cron}'" in guard
        assert f"inputs.task == '{task}'" in guard
        assert guard.count("github.event.schedule") == guard.count("inputs.task") == 1


def test_negative_recovery_cannot_cross_workflow_boundaries():
    jobs = workflow("ci_auto_heal")["jobs"]
    assert jobs["resolve"]["permissions"] == {"contents": "read", "actions": "read"}
    assert "github.ref == 'refs/heads/main'" in jobs["resolve"]["if"]
    assert "github-actions[bot]" in jobs["resolve"]["if"]
    assert "scripts/recovery_request.py" in jobs["resolve"]["steps"][-1]["run"]
    for job, route in (("analyze-and-heal", "heal"), ("inspect", "inspect"), ("recover-release", "release")):
        assert jobs[job]["needs"] == "resolve"
        assert f"needs.resolve.outputs.{route} == 'true'" in jobs[job]["if"]
        assert jobs["resolve"]["outputs"][route] == "${{ steps.target.outputs." + route + " }}"
    assert jobs["recover"]["needs"] == "inspect"
    assert jobs["publish-auto-heal-pr"]["needs"] == ["analyze-and-heal"]


def test_positive_lockfile_and_fast_gates_have_one_owner_per_route():
    validation = workflow("validate_skills")["jobs"]
    audit = workflow("security_audit")
    assert set(audit["on"]) == {"workflow_call", "workflow_dispatch", "schedule"}
    assert audit["on"]["schedule"] == [{"cron": "0 2 * * 1"}]
    assert validation["security-audit"]["uses"] == "./.github/workflows/security_audit.yml"
    assert validation["security-audit"]["permissions"] == {"contents": "read", "security-events": "write"}
    assert validation["security-audit"]["if"] == "needs.preflight.outputs.audit == 'true'"
    assert "github.ref == 'refs/heads/main'" in validation["preflight"]["outputs"]["audit"]
    assert "github.base_ref == 'main'" in validation["preflight"]["outputs"]["audit"]
    assert str(validation["preflight"]).count("lockfile_hash_auditor.py --check") == 1
    for key in ("static-checks", "skills-matrix", "security-audit"):
        assert validation[key]["needs"] == "preflight"
        assert "lockfile_hash_auditor.py" not in str(validation[key])
    for key in ("static-checks", "skills-matrix"):
        assert "pip install --require-hashes -r requirements.lock" in str(validation[key])
    fast, = [s for s in validation["static-checks"]["steps"] if "verify_all.py" in s.get("run", "")]
    assert fast["if"] == "needs.preflight.outputs.audit == 'false'"
    steps = audit["jobs"]["security-audit"]["steps"]
    lock, = [s for s in steps if "lockfile_hash_auditor.py" in s.get("run", "")]
    assert lock["if"] == "inputs.verified_lock_sha != github.sha"
    assert validation["security-audit"]["with"]["verified_lock_sha"] == "${{ needs.preflight.outputs.sha }}"
    assert str(steps).count("verify_all.py --mode hub --fast --sarif-out") == 1
    assert "github/codeql-action/upload-sarif@" in str(steps)
    assert "generate_sbom.py" in str(steps) and "security_scanner.py" in str(steps)


def test_boundary_required_check_rejects_unexpected_skips():
    gate = workflow("validate_skills")["jobs"]["validate-skills"]
    assert gate["if"] == "${{ always() }}"
    step, = gate["steps"]
    assert step["env"]["AUDIT_REQUIRED"] == "${{ needs.preflight.outputs.audit }}"
    assert step["env"]["AUDIT_RESULT"] == "${{ needs.security-audit.result }}"
    assert 'case "$AUDIT_REQUIRED:$AUDIT_RESULT" in' in step["run"]
    assert 'true:success|false:skipped) exit 0' in step["run"]
    assert 'exit 1' in step["run"]
    for key in ("PREFLIGHT_RESULT", "STATIC_RESULT", "MATRIX_RESULT"):
        assert f'test "${key}" = success' in step["run"]

@pytest.mark.parametrize("name", ["ci_quality_gates", "release"])
def test_only_eligible_failures_dispatch_once_after_all_jobs(name):
    jobs = workflow(name)["jobs"]
    dispatch = jobs["request-recovery"]
    assert set(dispatch["needs"]) == set(jobs) - {"request-recovery"}
    assert dispatch["permissions"] == {"actions": "write"}
    guard = " ".join(dispatch["if"].split())
    assert guard.startswith("failure() && !cancelled() &&")
    assert "contains(needs.*.result, 'failure')" in guard
    if name == "release":
        assert "github.event_name == 'push'" in guard and "github.run_attempt == 1" in guard
        assert "startsWith(github.ref, 'refs/tags/v')" in guard
    else:
        for term in ("github.event.pull_request.head.repo.full_name == github.repository",
                     "github.base_ref == 'main'", "!inputs.benchmark_only || inputs.release_candidate",
                     "auto-heal/", "copilot/", "github-actions[bot]", "Copilot"):
            assert term in guard
    step, = dispatch["steps"]
    assert "uses" not in step
    assert "gh workflow run ci_auto_heal.yml" in step["run"]
    assert "--ref main" in step["run"]
    assert 'run_id="$GITHUB_RUN_ID"' in step["run"]
    assert 'source_attempt="$GITHUB_RUN_ATTEMPT"' in step["run"]


def test_w0_02_release_policy_verifies_destination_on_built_artifact_digests():
    reusable = workflow("_reusable_verify_suite")
    reusable_outputs = reusable["on"]["workflow_call"]["outputs"]
    assert "artifact_digest" in reusable_outputs
    receipt_job_outputs = reusable["jobs"]["coverage-and-receipt"]["outputs"]
    assert "artifact_digest" in receipt_job_outputs
    emit_step = [s for s in reusable["jobs"]["coverage-and-receipt"]["steps"] if s.get("id") == "emit-receipt"][0]
    assert "artifact_digest=" in emit_step["run"]
    assert "asdict(decision)" in emit_step["run"]

    release = workflow("release")
    jobs = release["jobs"]
    for job_name in ("verify-npm", "verify-and-build-sdist-wheel", "verify-vscode"):
        outputs = jobs[job_name].get("outputs", {})
        for key in ("decision_id", "decision_outcome", "policy_hash", "artifact_digest"):
            assert key in outputs, f"{job_name} missing output {key}"
        job_text = json.dumps(jobs[job_name])
        assert "artifact_digest=hashlib.sha256(os.environ['GITHUB_SHA']" not in job_text
        assert "verify_decision_for_destination" in job_text

    # Single-channel publish guards must require decision_outcome == 'ALLOW' in addition to result == 'success'
    assert "needs.verify-npm.outputs.decision_outcome == 'ALLOW'" in jobs["publish-github-packages"]["if"]
    assert "needs.verify-npm.outputs.decision_outcome == 'ALLOW'" in jobs["publish-npm"]["if"]
    assert "needs.verify-and-build-sdist-wheel.outputs.decision_outcome == 'ALLOW'" in jobs["publish-pypi"]["if"]
    assert "needs.verify-vscode.outputs.decision_outcome == 'ALLOW'" in jobs["publish-vscode"]["if"]

    # Every publish job must invoke verify_decision_for_destination before publishing
    for pub_job in (
        "publish-github-packages",
        "publish-npm",
        "publish-pypi",
        "publish-vscode",
        "create-release",
        "publish-homebrew",
    ):
        assert "verify_decision_for_destination" in json.dumps(jobs[pub_job]), (
            f"{pub_job} must invoke verify_decision_for_destination before publishing"
        )
        assert "shadow=False" in json.dumps(jobs[pub_job]) or "shadow\": False" in json.dumps(jobs[pub_job])
