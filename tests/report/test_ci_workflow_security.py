#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/report/test_ci_workflow_security.py — 4-Scenario CI Workflow Security & Fail-Closed Contract Suite
-------------------------------------------------------------------------------------------------
Verifies:
  1. Positive: Privilege-separated ci_auto_heal.yml (read-only analyze-and-heal -> env-gated
     publish-auto-heal-pr) with persist-credentials: false and env-only input binding.
  2. Negative: Zero raw untrusted GitHub expression interpolation in run: blocks; fail-closed
     rejection of crafted branch names, non-hex SHAs, and forbidden patch paths (.github/, ..).
  3. Boundary: Empty/overlong ref inputs and empty diff patches handled safely without crash.
  4. Resilience/CLI Contract: Full 40-hex SHA action pinning and dry-run publish suppression.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
AUTO_HEAL_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci_auto_heal.yml"

SAFE_RUN_ID_RE = re.compile(r"^[0-9]{1,20}$")
SAFE_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
SAFE_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
UNTRUSTED_SHELL_EXPR_RE = re.compile(
    r"\$\{\{\s*(?:github\.event\.|inputs\.|steps\.target\.outputs\.|steps\.heal\.outputs\.)"
)
PINNED_ACTION_SHA_RE = re.compile(r"^[^@]+@[0-9a-f]{40}$")
FORBIDDEN_PATCH_PREFIXES = (
    ".github/",
    "pyproject.toml",
    "package.json",
    "requirements.lock",
)


def _load_workflow(path: Path) -> Dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(raw, dict), f"Workflow {path} must parse as a YAML mapping"
    return raw


def _validate_target_ref(run_id: str, head_branch: str, head_sha: str) -> tuple[bool, str]:
    """Mirrors the fail-closed target validation contract enforced in ci_auto_heal.yml."""
    if not SAFE_RUN_ID_RE.fullmatch(run_id or ""):
        return False, "invalid_run_id"
    if (
        not SAFE_BRANCH_RE.fullmatch(head_branch or "")
        or ".." in head_branch
        or head_branch.endswith("/")
        or head_branch.endswith(".lock")
    ):
        return False, "invalid_head_branch"
    if not SAFE_SHA_RE.fullmatch(head_sha or ""):
        return False, "invalid_head_sha"
    return True, "ok"


def _validate_patch_paths(changed_paths: List[str]) -> tuple[bool, str]:
    """Mirrors the publish-job patch path guard rejecting workflow/manifest/traversal edits."""
    if not changed_paths:
        return False, "empty_patch"
    for rel in changed_paths:
        norm = rel.replace("\\", "/")
        while norm.startswith("./"):
            norm = norm[2:]
        if not norm or norm.startswith("/") or ".." in norm.split("/"):
            return False, f"unsafe_path:{rel}"
        for forbidden in FORBIDDEN_PATCH_PREFIXES:
            if norm == forbidden or norm.startswith(forbidden):
                return False, f"forbidden_path:{rel}"
    return True, "ok"


# ---------------------------------------------------------------------------
# 1. POSITIVE: Privilege Separation, persist-credentials: false & Env Gate
# ---------------------------------------------------------------------------


def test_positive_auto_heal_splits_readonly_heal_and_env_gated_publish() -> None:
    wf = _load_workflow(AUTO_HEAL_WORKFLOW)

    # Top-level permissions must be strictly read-only (least privilege)
    top_perms = wf.get("permissions") or {}
    assert top_perms.get("contents") == "read"
    assert "write" not in set(top_perms.values()), f"Top-level write permissions prohibited: {top_perms}"

    jobs = wf.get("jobs") or {}
    assert "analyze-and-heal" in jobs, "Untrusted analysis/healing must run in read-only 'analyze-and-heal' job"
    assert "publish-auto-heal-pr" in jobs, "PR publishing must be isolated in 'publish-auto-heal-pr' job"

    heal_job = jobs["analyze-and-heal"]
    heal_perms = heal_job.get("permissions") or top_perms
    assert "write" not in set(heal_perms.values()), f"Read-only heal job must not hold write tokens: {heal_perms}"

    # Untrusted checkout must explicitly set persist-credentials: false
    heal_steps = heal_job.get("steps") or []
    checkout_steps = [s for s in heal_steps if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkout_steps, "analyze-and-heal must checkout the failed commit"
    for step in checkout_steps:
        with_cfg = step.get("with") or {}
        assert with_cfg.get("persist-credentials") is False, (
            "Untrusted checkout in analyze-and-heal must set persist-credentials: false"
        )

    # Must not run unpinned global npm install inside workflow
    all_runs = "\n".join(str(s.get("run", "")) for j in jobs.values() for s in (j.get("steps") or []))
    assert "npm install -g @github/copilot" not in all_runs

    # Publish job must require analyze-and-heal, enforce GitHub Environment gate, and scope write perms narrowly
    pub_job = jobs["publish-auto-heal-pr"]
    needs = pub_job.get("needs")
    needs_list = [needs] if isinstance(needs, str) else list(needs or [])
    assert "analyze-and-heal" in needs_list
    assert pub_job.get("environment") == "auto-heal-publish"
    pub_perms = pub_job.get("permissions") or {}
    assert pub_perms.get("contents") == "write"
    assert pub_perms.get("pull-requests") == "write"
    assert "copilot-requests" not in pub_perms

    # Valid target ref & safe patch path pass validation
    ok_ref, reason_ref = _validate_target_ref("123456789", "fix/ci-timeout-1", "a" * 40)
    assert ok_ref is True and reason_ref == "ok"
    ok_patch, reason_patch = _validate_patch_paths(["tests/test_sample.py"])
    assert ok_patch is True and reason_patch == "ok"


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Zero Raw Shell Interpolation & Injection/Traversal Rejection
# ---------------------------------------------------------------------------


def test_negative_auto_heal_rejects_raw_shell_interpolation_and_malicious_refs() -> None:
    wf = _load_workflow(AUTO_HEAL_WORKFLOW)
    jobs = wf.get("jobs") or {}

    offending_steps: List[str] = []
    for job_name, job_def in jobs.items():
        for step in job_def.get("steps") or []:
            run_script = str(step.get("run", ""))
            if UNTRUSTED_SHELL_EXPR_RE.search(run_script):
                offending_steps.append(f"{job_name}::{step.get('name', 'unnamed')}")
    assert offending_steps == [], f"Raw untrusted GitHub expression in run: shell script: {offending_steps}"

    # Crafted injection payloads must fail closed
    for bad_branch in (
        "feat/$(id)",
        "main;rm -rf /",
        "feat/`whoami`",
        "../escape",
        "branch\ninjected",
        "main.lock",
        "bad/trailing/",
    ):
        ok, reason = _validate_target_ref("12345", bad_branch, "b" * 40)
        assert ok is False and reason == "invalid_head_branch", f"Expected rejection for {bad_branch!r}"

    for bad_run_id in ("123;id", "$(env)", "abc", ""):
        ok, reason = _validate_target_ref(bad_run_id, "main", "b" * 40)
        assert ok is False and reason == "invalid_run_id"

    for bad_sha in ("HEAD", "12345", "g" * 40, "a" * 39):
        ok, reason = _validate_target_ref("12345", "main", bad_sha)
        assert ok is False and reason == "invalid_head_sha"

    # Publish job must reject patches modifying workflows, manifests, or traversal paths
    for forbidden_path in (
        ".github/workflows/ci_auto_heal.yml",
        "../outside.py",
        "/etc/passwd",
        "pyproject.toml",
        "package.json",
        "requirements.lock",
    ):
        ok, _ = _validate_patch_paths([forbidden_path])
        assert ok is False, f"Expected patch guard rejection for {forbidden_path}"


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Empty / Overlong Inputs & Empty Diff Patch Safety
# ---------------------------------------------------------------------------


def test_boundary_auto_heal_handles_empty_overlong_refs_and_empty_patch() -> None:
    ok_empty, _ = _validate_target_ref("", "", "")
    assert ok_empty is False

    ok_128, _ = _validate_target_ref("1", "a" * 128, "0" * 40)
    assert ok_128 is True
    ok_129, _ = _validate_target_ref("1", "a" * 129, "0" * 40)
    assert ok_129 is False

    ok_empty_patch, reason_empty_patch = _validate_patch_paths([])
    assert ok_empty_patch is False and reason_empty_patch == "empty_patch"


# ---------------------------------------------------------------------------
# 4. RESILIENCE / CONTRACT: SHA-Pinned Actions & Dry-Run Publish Suppression
# ---------------------------------------------------------------------------


def test_cli_contract_auto_heal_actions_pinned_and_dry_run_blocks_publish() -> None:
    wf = _load_workflow(AUTO_HEAL_WORKFLOW)
    jobs = wf.get("jobs") or {}

    unpinned: List[str] = []
    for job_name, job_def in jobs.items():
        for step in job_def.get("steps") or []:
            uses = step.get("uses")
            if isinstance(uses, str) and not PINNED_ACTION_SHA_RE.fullmatch(uses.strip()):
                unpinned.append(f"{job_name}::{uses}")
    assert unpinned == [], f"Unpinned GitHub Actions detected: {unpinned}"

    pub_job = jobs["publish-auto-heal-pr"]
    pub_if = str(pub_job.get("if", ""))
    assert "dry_run" in pub_if, "publish-auto-heal-pr must explicitly gate against dry_run"
    assert "needs.analyze-and-heal.outputs.verified == 'true'" in pub_if
    assert "needs.analyze-and-heal.outputs.has_patch == 'true'" in pub_if


# ---------------------------------------------------------------------------
# M2: ci_quality_gates.yml Fail-Closed Staging Secrets & RC Exit Enforcement
# ---------------------------------------------------------------------------

QUALITY_GATES_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci_quality_gates.yml"


def test_positive_rc_lane_enforces_fail_closed_staging_secrets_and_always_uploads() -> None:
    wf = _load_workflow(QUALITY_GATES_WORKFLOW)
    rc_job = (wf.get("jobs") or {})["rc-evidence-lane"]
    steps = rc_job.get("steps") or []

    validate_step = next(s for s in steps if s.get("name") == "Validate Operator-Provided Release Targets")
    validate_env = validate_step.get("env") or {}
    validate_run = str(validate_step.get("run", ""))
    for required_secret in ("AUT_TEST_PASSWORD", "CRM_USER", "CRM_PASS"):
        assert required_secret in validate_env, f"RC validation step must bind {required_secret}"
        assert required_secret in validate_run, f"RC validation step must assert non-empty {required_secret}"

    exec_step = next(s for s in steps if s.get("name") == "Execute Live Staging RC Suites & Capture Artifacts")
    exec_env = exec_step.get("env") or {}
    for secret_key, secret_val in exec_env.items():
        val_str = str(secret_val)
        assert "CI_Test_Pass_2026!" not in val_str, f"Hardcoded password fallback forbidden in RC staging ({secret_key})"
        assert "123456" not in val_str, f"Hardcoded CRM fallback forbidden in RC staging ({secret_key})"
        assert "admin@example.com" not in val_str, f"Hardcoded CRM user fallback forbidden in RC staging ({secret_key})"
    assert exec_env.get("SYNAPSE_API_OFFLINE") == "0"
    assert exec_env.get("SYNAPSE_WEB_MODE") == "staging"

    upload_step = next(s for s in steps if s.get("name") == "Upload Release Candidate Manifest")
    assert upload_step.get("if") == "always()"

    # Offline jobs must explicitly declare offline fixture mode
    e2e_job = (wf.get("jobs") or {})["e2e-crm-suite"]
    e2e_exec = next(s for s in (e2e_job.get("steps") or []) if s.get("name") == "Execute Playwright Test Shard")
    assert (e2e_exec.get("env") or {}).get("SYNAPSE_WEB_MODE") == "offline"


def test_negative_every_rc_suite_nonzero_exit_fails_candidate_manifest() -> None:
    from tools.report.ci_summary_generator import validate_candidate_manifest

    wf = _load_workflow(QUALITY_GATES_WORKFLOW)
    rc_job = (wf.get("jobs") or {})["rc-evidence-lane"]
    record_step = next(
        s for s in (rc_job.get("steps") or []) if s.get("name") == "Record Candidate Evidence Manifest (Bound Producers)"
    )
    record_run = str(record_step.get("run", ""))
    assert "validate_candidate_manifest" in record_run
    assert "sys.exit(1)" in record_run

    # Verify each individual required suite failing causes validate_candidate_manifest to fail closed
    producer_names = ("api-suite", "e2e-crm-suite", "mobile-som-suite", "perf-sla-sentinel")
    for failing_suite in producer_names:
        producers = {}
        for name in producer_names:
            rc = 1 if name == failing_suite else 0
            producers[name] = {
                "status": "success" if rc == 0 else "failed",
                "mode": "device" if name == "mobile-som-suite" else "staging",
                "build_id": "a" * 40,
                "run_id": "999",
                "target_url": "https://staging.example.test",
                "artifact_path": f"reports/{name}.xml",
                "artifact_sha256": "f" * 64,
            }
        manifest = {
            "build_id": "a" * 40,
            "run_id": "999",
            "job": "rc-evidence-lane",
            "environment": "staging",
            "lane": "release-candidate",
            "producers": producers,
        }
        ok, issues = validate_candidate_manifest(
            manifest,
            expected_build_id="a" * 40,
            expected_run_id="999",
            expected_environment="staging",
            require_producers=True,
        )
        assert ok is False, f"Failing RC suite '{failing_suite}' must fail candidate manifest validation"
        assert any(failing_suite in issue for issue in issues)



def test_capacity_recovery_is_opt_in_and_limited_to_one_job():
    path = REPO_ROOT / ".github/workflows/ci_auto_heal.yml"
    assert path.is_file()
    data = _load_workflow(path)
    jobs = data["jobs"]
    assert data["permissions"]["actions"] == "read"
    assert jobs["inspect"].get("permissions", data["permissions"])["actions"] == "read"
    assert jobs["recover"]["permissions"] == {"actions": "write", "contents": "read"}
    assert "vars.MACOS_CAPACITY_RECOVERY == 'true'" in jobs["recover"]["if"]
    assert "run_attempt == 1" in jobs["inspect"]["if"]
    assert "head_repository.full_name == github.repository" in jobs["inspect"]["if"]
    assert "github.run_attempt == 1" in jobs["recover"]["if"]
    assert jobs["recover"]["needs"] == "inspect"
    assert not any("uses" in step for step in jobs["recover"]["steps"])
    commands = "\n".join(step.get("run", "") for step in jobs["recover"]["steps"])
    assert "actions/jobs/$JOB_ID/rerun" in commands and "rerun-failed-jobs" not in commands
    assert commands.count("POST") == 1
    for token in ("commits/main", "workflow_id", "run_attempt", "run_id", "head_sha", "ci_quality_gates.yml"):
        assert token in commands
    assert not UNTRUSTED_SHELL_EXPR_RE.search(commands)


def test_failure_logs_are_bound_to_completed_attempt():
    """A concurrent rerun must not redirect recovery to unfinished logs."""
    steps = _load_workflow(AUTO_HEAL_WORKFLOW)["jobs"]["analyze-and-heal"]["steps"]
    target = next(step for step in steps if step.get("id") == "target")
    assert target["env"]["WF_ATTEMPT"] == "${{ github.event.workflow_run.run_attempt }}"
    assert "jq -er '.run_attempt'" in target["run"]
    assert 'ATTEMPT="$WF_ATTEMPT"' in target["run"]
    assert '"$ATTEMPT" =~ ^[1-9][0-9]*$' in target["run"]
    assert 'echo "attempt=$ATTEMPT"' in target["run"]
    download = next(step for step in steps if "gh run view" in step.get("run", ""))
    assert download["env"]["TARGET_ATTEMPT"] == "${{ steps.target.outputs.attempt }}"
    assert 'gh run view "$TARGET_RUN_ID" --attempt "$TARGET_ATTEMPT" --log-failed' in download["run"]
