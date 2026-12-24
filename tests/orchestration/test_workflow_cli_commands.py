#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario Battery for /debug, /manual, /ship, and /teamwork CLI Workflow Orchestration."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_CLI = REPO_ROOT / "tools" / "orchestration" / "workflow_cli.py"



def _simulate_complete_dod(monkeypatch):
    from tools.core import verify_all

    monkeypatch.setattr(verify_all, "run_all_gates_detailed", lambda **kwargs: (
        0, {"all_passed": True, "verification_completeness": "FULL_DOD", "summary": {"skipped": 0}},
    ))


def test_workflow_cli_positive(tmp_path: Path, monkeypatch) -> None:
    """Positive: Each of the 4 workflow runners orchestrates underlying Hub tools cleanly."""
    from tools.orchestration.workflow_cli import (
        run_debug_workflow,
        run_manual_workflow,
        run_ship_workflow,
        run_teamwork_workflow,
    )

    dbg_dir = tmp_path / "dbg_proj"
    dbg_dir.mkdir()
    dbg_res = run_debug_workflow(
        target_dir=str(dbg_dir),
        error_signature="AssertionError: expected status 200 got 500",
        test_cmd=f"{sys.executable} -c \"import sys; sys.exit(0)\"",
        flaky_runs=2,
    )
    assert dbg_res["workflow"] == "debug"
    assert dbg_res["passed"] is True
    assert dbg_res["status"] == "TRIAGED"
    assert dbg_res["target_dir"] == str(dbg_dir.resolve())
    assert str(dbg_res["error_fingerprint"]).startswith("fp_")
    assert dbg_res["cache_lookup"]["enabled"] is True
    assert isinstance(dbg_res["cache_lookup"]["known_failed_fixes"], list)
    assert dbg_res["flaky_triage"]["source"] == "repeat_runs"
    assert dbg_res["flaky_triage"]["pass_rate"] == 100.0
    assert isinstance(dbg_res["auto_heal_diagnosis"], dict)

    junit_file = dbg_dir / "junit.xml"
    junit_file.write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        '<testsuite name="s" tests="1" failures="1">'
        '<testcase classname="a" name="test_fail">'
        '<failure message="ValueError: boom at app.py:12">File "app.py", line 12\nValueError: boom</failure>'
        '</testcase></testsuite>',
        encoding="utf-8",
    )
    xml_dbg = run_debug_workflow(
        target_dir=str(dbg_dir),
        junit_xml=str(junit_file),
        query_cache=False,
    )
    assert xml_dbg["status"] == "TRIAGED"
    assert xml_dbg["junit_failures_count"] == 1
    assert xml_dbg["cache_lookup"]["enabled"] is False
    assert xml_dbg["flaky_triage"]["source"] == "historical_telemetry"

    hist_dbg = run_debug_workflow(
        target_dir=str(dbg_dir),
        error_signature="TimeoutError",
        test_cmd="pytest tests/nonexistent.py",
        flaky_runs=0,
    )
    assert hist_dbg["flaky_triage"]["source"] == "historical_telemetry"

    man_dir = tmp_path / "manual_proj"
    man_dir.mkdir()
    (man_dir / "brd.md").write_text(
        "# Feature: User Checkout Authentication\n\n"
        "## Actor & Preconditions\n"
        "- As a registered customer with an active account\n"
        "- Precondition: User has email/password credentials registered.\n\n"
        "## Business Rules & Acceptance Criteria\n"
        "- AC-01: User submits registered email and matching password; system returns HTTP 200 and issues session token.\n"
        "- AC-02: System must reject malformed email format or password shorter than 8 chars with HTTP 400.\n"
        "- AC-03: System must reject expired OTP code and lock login after 5 failed attempts with HTTP 429.\n",
        encoding="utf-8",
    )
    (man_dir / "tc.md").write_text(
        "<!-- synapse-linter-profile: auth-payment -->\n"
        "# Manual Test Suite: Checkout Authentication\n\n"
        "| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| TC-01 | AC-01 | Auth | High | Login with registered email and password | Active customer account seeded | 1. Enter email and password 2. Click Sign In | HTTP 200 returned and session cookie set | P0 | `user_01@example.com` / `Str0ng!Pass9` | Yes | UI+API | @smoke @happy @req-ac-01 |\n"
        "| TC-02 | AC-02 | Auth | High | Reject empty email and null password boundary | User on /login page | 1. Leave email and password empty 2. Click Sign In | HTTP 400 returned with required field error | P0 | `email=\"\"`, `password=\"\"` | Yes | API | @negative @boundary @req-ac-02 |\n"
        "| TC-03 | AC-02 | Auth | High | Reject malformed email and 7-char password | User on /login page | 1. Enter invalid email and 7-char password 2. Submit | HTTP 400 invalid email and min length 8 error | P1 | `bad-email`, `Abc123!` | Yes | API | @negative @boundary @req-ac-02 |\n"
        "| TC-04 | AC-02 | Auth | Medium | Reject 255+ char Unicode IME email input | User on /login page | 1. Paste 260-char Unicode string into email 2. Submit | HTTP 400 validation error without 500 | P1 | 260-char Unicode payload | Yes | API | @negative @boundary @unicode @req-ac-02 |\n"
        "| TC-05 | AC-02 | Security | High | Block SQL injection in password and email | User on /login page | 1. Enter SQLi string in email 2. Click Sign In | HTTP 400 returned, zero DB error leaked | P1 | `' OR 1=1 --` | Yes | API | @security @req-ac-02 |\n"
        "| TC-06 | AC-03 | Auth | Critical | Reject expired OTP and lock after 5 attempts | Account with expired OTP | 1. Submit wrong OTP 5 times 2. Attempt 6th | HTTP 429 returned and locked for 15 minutes | P0 | `otp=000000` x5 | Yes | API | @negative @security @req-ac-03 |\n",
        encoding="utf-8",
    )
    man_res = run_manual_workflow(
        repo_root=str(man_dir),
        spec_path="brd.md",
        target_path="tc.md",
        fields_csv="email,otp",
        mode="audit",
    )
    assert man_res["workflow"] == "manual"
    assert man_res["passed"] is True
    assert "email" in man_res["checklist_fields"]
    assert "otp" in man_res["checklist_fields"]
    assert man_res["checklist_fields"]["email"]["code"] == "email"
    assert isinstance(man_res["goldfish_brd"], dict)

    man_full = run_manual_workflow(
        repo_root=str(man_dir),
        spec_path="brd.md",
        target_path="tc.md",
        mode="full",
        milestone_id="M2",
    )
    assert man_full["mode"] == "full"
    assert man_full["manual_red"]["status"] == "CERTIFIED_RED"
    assert man_full["manual_green"]["passed"] is True
    assert man_full["spec_mutation"]["passed"] is True
    assert man_full["passed"] is True

    ship_repo = tmp_path / "ship_proj"
    (ship_repo / "reports").mkdir(parents=True)
    (ship_repo / ".synapse" / "plans").mkdir(parents=True)
    (ship_repo / "docs" / "adr").mkdir(parents=True)
    ephemeral_plan = ship_repo / ".synapse" / "plans" / "demo-upgrade.md"
    ephemeral_plan.write_text(
        "# Standard Plan: Demo Upgrade\n\n## 1. Affected Files & Blast Radius\n- `app.py`\n\n## 3. Atomic Milestones\n- **Node ID:** `M1`\n- **Write Set:** `['app.py']`\n",
        encoding="utf-8",
    )
    from tools.orchestration.plan_review_auditor import CallerCompatibilityDTO, sign_and_write_review_receipt

    sign_and_write_review_receipt(
        receipt_path=str(ship_repo / "reports" / "code_review_receipt.json"),
        repo_root=str(ship_repo),
        verdict="APPROVED",
        passed=True,
        target_scope="uncommitted",
        files_changed=0,
        must_fix_count=0,
        should_fix_count=0,
        nice_to_have_count=0,
        plan_reconciliation=None,
        solo_provenance=None,
        caller_compatibility=CallerCompatibilityDTO((), (), (), (), True),
    )
    _simulate_complete_dod(monkeypatch)
    ship_res = run_ship_workflow(
        repo_root=str(ship_repo),
        plan_path=".synapse/plans/demo-upgrade.md",
        review_receipt_path="reports/code_review_receipt.json",
    )
    assert ship_res["workflow"] == "ship"
    assert ship_res["passed"] is True
    assert ship_res["review_gate"]["verdict"] == "APPROVED"
    assert isinstance(ship_res["debt_harvest"], dict)
    assert ship_res["plan_harvest"]["cleaned_up_plan"] is True
    assert not ephemeral_plan.exists()

    tw_res = run_teamwork_workflow(repo_root=str(tmp_path / "tw_proj"), check_health=True)
    assert tw_res["workflow"] == "teamwork"
    assert tw_res["passed"] is True
    assert tw_res["broker_health"]["status"] == "PASS"


def test_workflow_cli_negative_fail_closed(tmp_path: Path) -> None:
    """Negative: Unapproved /ship receipt, missing spec, and missing teamwork plan fail closed safely."""
    from tools.orchestration.workflow_cli import (
        run_manual_workflow,
        run_ship_workflow,
        run_teamwork_workflow,
    )

    missing_ship = run_ship_workflow(repo_root=str(tmp_path), skip_verify=True)
    assert missing_ship["passed"] is False

    blocked_repo = tmp_path / "blocked_ship"
    (blocked_repo / "reports").mkdir(parents=True)
    (blocked_repo / ".synapse" / "plans").mkdir(parents=True)
    kept_plan = blocked_repo / ".synapse" / "plans" / "keep-me.md"
    kept_plan.write_text("# Keep Me\n", encoding="utf-8")
    (blocked_repo / "reports" / "code_review_receipt.json").write_text(
        json.dumps({"verdict": "CHANGES_REQUESTED", "passed": False, "must_fix_count": 2}),
        encoding="utf-8",
    )
    blocked_res = run_ship_workflow(
        repo_root=str(blocked_repo),
        plan_path=".synapse/plans/keep-me.md",
        skip_verify=True,
    )
    assert blocked_res["passed"] is False
    assert blocked_res["review_gate"]["verdict"] == "CHANGES_REQUESTED"
    assert kept_plan.exists()

    man_missing = run_manual_workflow(repo_root=str(tmp_path), spec_path="missing_brd.md", mode="audit")
    assert man_missing["passed"] is False

    man_bad_mode = run_manual_workflow(repo_root=str(tmp_path), mode="unsupported_mode")
    assert man_bad_mode["passed"] is False

    (tmp_path / "only_brd.md").write_text("# BRD\n- AC-01: Valid check.\n", encoding="utf-8")
    man_missing_tc = run_manual_workflow(
        repo_root=str(tmp_path),
        spec_path="only_brd.md",
        target_path="missing_tc.md",
        mode="audit",
    )
    assert man_missing_tc["passed"] is False

    man_red_nospec = run_manual_workflow(repo_root=str(tmp_path), spec_path=None, mode="red")
    assert "manual_red" not in man_red_nospec

    tw_missing = run_teamwork_workflow(repo_root=str(tmp_path), plan_path="missing_plan.md")
    assert tw_missing["passed"] is False


def test_workflow_cli_boundary_and_dry_run(tmp_path: Path, monkeypatch) -> None:
    """Boundary: Empty debug error, /ship dry-run preservation, and root-cleanup protection."""
    from tools.orchestration.workflow_cli import run_debug_workflow, run_ship_workflow

    clean_dir = tmp_path / "clean_dbg"
    clean_dir.mkdir()
    empty_dbg = run_debug_workflow(target_dir=str(clean_dir), error_signature="", query_cache=True)
    assert empty_dbg["workflow"] == "debug"
    assert empty_dbg["passed"] is True
    assert empty_dbg["status"] == "CLEAN_NO_FAILURES"
    assert empty_dbg["target_dir"] == str(clean_dir.resolve())
    assert empty_dbg["cache_lookup"]["solution"] is None
    assert empty_dbg["cache_lookup"]["known_failed_fixes"] == []

    monkeypatch.chdir(clean_dir)
    cwd_dbg = run_debug_workflow(target_dir="", error_signature="")
    assert cwd_dbg["target_dir"] == str(clean_dir.resolve())

    dry_repo = tmp_path / "dry_ship"
    (dry_repo / "reports").mkdir(parents=True)
    (dry_repo / ".synapse" / "plans").mkdir(parents=True)
    dry_plan = dry_repo / ".synapse" / "plans" / "dry-plan.md"
    dry_plan.write_text(
        "# Standard Plan: Dry Plan\n\n## 3. Atomic Milestones\n- **Node ID:** `M1`\n- **Write Set:** `['a.py']`\n",
        encoding="utf-8",
    )
    from tools.orchestration.plan_review_auditor import CallerCompatibilityDTO, sign_and_write_review_receipt

    sign_and_write_review_receipt(
        receipt_path=str(dry_repo / "reports" / "code_review_receipt.json"),
        repo_root=str(dry_repo),
        verdict="APPROVED",
        passed=True,
        target_scope="uncommitted",
        files_changed=0,
        must_fix_count=0,
        should_fix_count=0,
        nice_to_have_count=0,
        plan_reconciliation=None,
        solo_provenance=None,
        caller_compatibility=CallerCompatibilityDTO((), (), (), (), True),
    )
    dry_res = run_ship_workflow(
        repo_root=str(dry_repo),
        plan_path=".synapse/plans/dry-plan.md",
        cleanup_worktrees=[str(dry_repo)],
        dry_run=True,
        skip_verify=True,
    )
    assert dry_res["passed"] is True
    assert dry_plan.exists()
    assert dry_repo.exists()


def test_w0_06_project_state_not_dirtied_by_auto_heal_or_verify_all(tmp_path: Path, monkeypatch) -> None:
    """Resilience: auto_heal dry-run/skip guard and verify_all keep project_state.json untouched."""
    from tools.core import verify_all
    from tools.heal import auto_heal

    state_file = REPO_ROOT / "project_state.json"
    before_bytes = state_file.read_bytes()

    target = tmp_path / "proj"
    target.mkdir()
    target_state = target / "project_state.json"
    sentinel = '{"project":"sentinel","overall_status":"READY"}\n'
    target_state.write_text(sentinel, encoding="utf-8")

    # 1. dry_run=True prevents auto_heal from modifying project_state.json
    auto_heal.diagnose_and_plan_heal(
        target_dir=str(target),
        failure_info={"error_signature": "AssertionError: boom", "test_name": "t_demo"},
        dry_run=True,
    )
    assert target_state.read_text(encoding="utf-8") == sentinel

    # 2. SYNAPSE_SKIP_PROJECT_STATE_SYNC=1 protects both auto_heal and verify_all
    monkeypatch.setenv("SYNAPSE_SKIP_PROJECT_STATE_SYNC", "1")
    auto_heal.diagnose_and_plan_heal(
        target_dir=str(target),
        failure_info={"error_signature": "AssertionError: boom2", "test_name": "t_demo2"},
        dry_run=False,
    )
    assert target_state.read_text(encoding="utf-8") == sentinel

    verify_all._emit_nonfast_dod_artifacts(
        repo_root=str(target),
        effective_mode="HUB",
        strict_passed_cnt=11,
        heuristic_cnt=0,
        skipped_cnt=0,
        summary_dict={"passed": 11},
        tier="full",
    )
    assert target_state.read_text(encoding="utf-8") == sentinel
    assert (target / ".synapse" / "runtime" / "verify_state.json").is_file()

    # 3. Calling auto_heal on HUB_ROOT under pytest must not dirty tracked project_state.json
    monkeypatch.delenv("SYNAPSE_SKIP_PROJECT_STATE_SYNC", raising=False)
    assert auto_heal._should_skip_project_state_update(str(target), False) is False
    assert auto_heal._should_skip_project_state_update(str(REPO_ROOT), False) is True
    auto_heal.diagnose_and_plan_heal(
        target_dir=str(REPO_ROOT),
        failure_info={"error_signature": "AssertionError: pytest-guard", "test_name": "t_guard"},
        dry_run=False,
    )
    assert state_file.read_bytes() == before_bytes

    # 4. Non-hub target without dry_run or skip env still invokes update_state and sync_project_state_dod
    update_calls: list[str] = []
    monkeypatch.setattr(auto_heal.project_state, "update_state", lambda **kw: update_calls.append(str(kw.get("target_dir"))))
    auto_heal.diagnose_and_plan_heal(
        target_dir=str(target),
        failure_info={"error_signature": "AssertionError: normal-call", "test_name": "t_norm"},
        dry_run=False,
    )
    assert update_calls == [str(target)]

    sync_calls: list[str] = []
    import tools.core.project_state as ps_mod
    monkeypatch.setattr(ps_mod, "sync_project_state_dod", lambda root, **kw: sync_calls.append(str(root)))
    verify_all._emit_nonfast_dod_artifacts(
        repo_root=str(target),
        effective_mode="HUB",
        strict_passed_cnt=11,
        heuristic_cnt=0,
        skipped_cnt=0,
        summary_dict={"passed": 11},
        tier="full",
    )
    assert sync_calls == [str(target)]

    sync_calls.clear()
    verify_all._emit_nonfast_dod_artifacts(
        repo_root=str(REPO_ROOT),
        effective_mode="HUB",
        strict_passed_cnt=11,
        heuristic_cnt=0,
        skipped_cnt=0,
        summary_dict={"passed": 11},
        tier="full",
    )
    assert sync_calls == []
    assert state_file.read_bytes() == before_bytes

    # 5. run_all_gates_detailed sets SYNAPSE_SKIP_PROJECT_STATE_SYNC=1 during gate execution and restores env
    import os
    seen_env: list[tuple[str | None, bool]] = []

    def _fake_exec(*args, **kwargs):
        seen_env.append((os.environ.get("SYNAPSE_SKIP_PROJECT_STATE_SYNC"), bool(kwargs.get("static_gate8"))))
        return True, []

    monkeypatch.setattr(verify_all, "_execute_gates_with_cache", _fake_exec)
    monkeypatch.setattr(verify_all, "verify_engine_preflight", lambda *a, **kw: True)
    verify_all.run_all_gates_detailed(
        repo_root=str(target),
        mode="TARGET",
        test_cmd="pytest -q",
        fast=True,
        output_format="json",
        report_path=str(target / "rep.json"),
    )
    assert seen_env == [("1", False)]
    assert "SYNAPSE_SKIP_PROJECT_STATE_SYNC" not in os.environ

    monkeypatch.setenv("SYNAPSE_SKIP_PROJECT_STATE_SYNC", "yes")
    seen_env.clear()
    verify_all.run_all_gates_detailed(
        repo_root=str(target),
        mode="TARGET",
        fast=True,
        output_format="json",
        report_path=str(target / "rep2.json"),
    )
    assert seen_env == [("1", True)]
    assert os.environ.get("SYNAPSE_SKIP_PROJECT_STATE_SYNC") == "yes"


def test_workflow_cli_json_entrypoints(tmp_path: Path) -> None:
    """CLI Contract: Subcommands debug, manual, ship, teamwork emit valid JSON and respond to --help."""
    cases = [
        (["debug", "--error", "TimeoutError waiting for selector", "--target-dir", str(tmp_path), "--json"], 0, "debug"),
        (["manual", "--fields", "email,otp", "--repo-root", str(tmp_path), "--json"], 0, "manual"),
        (["ship", "--repo-root", str(tmp_path), "--dry-run", "--json"], 1, "ship"),
        (["teamwork", "--check-health", "--repo-root", str(tmp_path / "tw"), "--json"], 0, "teamwork"),
    ]
    for argv, expected_rc, expected_wf in cases:
        proc = subprocess.run(
            [sys.executable, str(WORKFLOW_CLI), *argv],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == expected_rc, f"{argv} stderr={proc.stderr} stdout={proc.stdout}"
        payload = json.loads(proc.stdout)
        assert payload["workflow"] == expected_wf

        help_proc = subprocess.run(
            [sys.executable, str(WORKFLOW_CLI), argv[0], "--help"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert help_proc.returncode == 0


def test_m4_ship_gate_rejects_unsigned_corrupt_stale_or_foreign_receipts(tmp_path: Path, monkeypatch) -> None:
    """M4 Red/Green: Ship blocks unsigned, list-JSON, bad-type, stale 1-byte diff, and cross-repo receipts with 0 side effects."""
    from tools.orchestration.plan_review_auditor import (
        CallerCompatibilityDTO,
        sign_and_write_review_receipt,
    )
    from tools.orchestration.workflow_cli import run_ship_workflow

    monkeypatch.setenv("SYNAPSE_RECEIPT_HMAC_KEY", "m4-ship-gate-test-secret-key")

    def _make_git_repo(name: str) -> Path:
        repo = tmp_path / name
        repo.mkdir(parents=True)
        subprocess.run(["git", "init"], cwd=str(repo), capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=str(repo), capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=str(repo), capture_output=True, check=True)
        (repo / "app.py").write_text("X = 1\n", encoding="utf-8")
        (repo / ".synapse" / "plans").mkdir(parents=True)
        (repo / ".synapse" / "plans" / "p.md").write_text(
            "# Plan\n## 3. Atomic Milestones\n- **Node ID:** `M1`\n- **Write Set:** `['app.py']`\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "add", "."], cwd=str(repo), capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), capture_output=True, check=True)
        (repo / "app.py").write_text("X = 2\n", encoding="utf-8")
        return repo

    harvest_calls: list[str] = []
    cleanup_calls: list[str] = []

    def _spy_harvest(*_a, **_kw):
        harvest_calls.append("harvest")
        return True, "ok", {}

    def _spy_cleanup(*_a, **_kw):
        cleanup_calls.append("cleanup")
        return {"active_count": 0, "removed": [], "skipped": []}

    import tools.design.plan_harvester as ph_mod
    import tools.orchestration.workflow_cli as wf_mod

    monkeypatch.setattr(ph_mod, "harvest_plan", _spy_harvest)
    monkeypatch.setattr(wf_mod, "_cleanup_ship_worktrees", _spy_cleanup)

    repo_a = _make_git_repo("repo_a")
    rcpt_a = repo_a / "reports" / "code_review_receipt.json"
    rcpt_a.parent.mkdir(parents=True, exist_ok=True)

    # 1. Unsigned / missing HMAC
    rcpt_a.write_text(json.dumps({"verdict": "APPROVED", "passed": True, "must_fix_count": 0}), encoding="utf-8")
    res_unsigned = run_ship_workflow(repo_root=str(repo_a), plan_path=".synapse/plans/p.md", skip_verify=True)
    assert res_unsigned["passed"] is False

    # 2. JSON root is a list instead of dict
    rcpt_a.write_text("[]", encoding="utf-8")
    res_list = run_ship_workflow(repo_root=str(repo_a), plan_path=".synapse/plans/p.md", skip_verify=True)
    assert res_list["passed"] is False

    # 3. Invalid field types
    rcpt_a.write_text(
        json.dumps({"receipt_version": 2, "verdict": "APPROVED", "passed": "yes", "must_fix_count": "0", "receipt_hmac": "a" * 64}),
        encoding="utf-8",
    )
    res_bad_types = run_ship_workflow(repo_root=str(repo_a), plan_path=".synapse/plans/p.md", skip_verify=True)
    assert res_bad_types["passed"] is False

    # 4. Valid signed v2 receipt -> 1-byte post-review change must block even with skip_verify=True
    sign_and_write_review_receipt(
        receipt_path=str(rcpt_a),
        repo_root=str(repo_a),
        verdict="APPROVED",
        passed=True,
        target_scope="uncommitted",
        files_changed=1,
        must_fix_count=0,
        should_fix_count=0,
        nice_to_have_count=0,
        plan_reconciliation=None,
        solo_provenance=None,
        caller_compatibility=CallerCompatibilityDTO((), (), (), (), True),
    )
    (repo_a / "app.py").write_text("X = 3\n", encoding="utf-8")
    res_stale = run_ship_workflow(repo_root=str(repo_a), plan_path=".synapse/plans/p.md", skip_verify=True)
    assert res_stale["passed"] is False

    # 5. Receipt from repo_b copied into repo_a must be rejected due to repo_identity / snapshot mismatch
    repo_b = _make_git_repo("repo_b")
    sign_and_write_review_receipt(
        receipt_path=str(rcpt_a),
        repo_root=str(repo_b),
        verdict="APPROVED",
        passed=True,
        target_scope="uncommitted",
        files_changed=1,
        must_fix_count=0,
        should_fix_count=0,
        nice_to_have_count=0,
        plan_reconciliation=None,
        solo_provenance=None,
        caller_compatibility=CallerCompatibilityDTO((), (), (), (), True),
    )
    res_foreign = run_ship_workflow(repo_root=str(repo_a), plan_path=".synapse/plans/p.md", skip_verify=True)
    assert res_foreign["passed"] is False

    # Verify ZERO harvest or cleanup calls occurred across all blocked gates
    assert len(harvest_calls) == 0
    assert len(cleanup_calls) == 0

    # 6. Fresh matching receipt passes gate (and CLI exits 1 on blocked vs 0 on valid)
    sign_and_write_review_receipt(
        receipt_path=str(rcpt_a),
        repo_root=str(repo_a),
        verdict="APPROVED",
        passed=True,
        target_scope="uncommitted",
        files_changed=1,
        must_fix_count=0,
        should_fix_count=0,
        nice_to_have_count=0,
        plan_reconciliation=None,
        solo_provenance=None,
        caller_compatibility=CallerCompatibilityDTO((), (), (), (), True),
    )
    _simulate_complete_dod(monkeypatch)
    res_ok = run_ship_workflow(repo_root=str(repo_a), plan_path=".synapse/plans/p.md")
    assert res_ok["passed"] is True
    assert len(harvest_calls) == 1
    assert len(cleanup_calls) == 1


def test_m5_teamwork_blocks_overlap_and_escapes_before_side_effects(tmp_path: Path, monkeypatch) -> None:
    """M5 Red/Green: Canonical write-set validation blocks alias/containment/escape before worktree/broker dispatch."""
    from tools.orchestration.autogen_qa_broker import ActorQaBroker
    from tools.orchestration.workflow_cli import run_teamwork_workflow
    from tools.orchestration.worktree_manager import WorktreeManager

    manifest = tmp_path / "shards.json"
    manifest.write_text(json.dumps(["tests/a.py", "tests/b.py"]), encoding="utf-8")

    # 1. Alias overlap: src/lib.py vs ./src/lib.py with valid manifest & worktree_branch -> 0 side effects
    wt_calls: list[str] = []
    msg_calls: list[str] = []
    orig_wt = WorktreeManager.create_worktree
    orig_send = ActorQaBroker.send_message

    def _spy_wt(self, branch_name: str, *a, **kw):
        wt_calls.append(branch_name)
        return orig_wt(self, branch_name, *a, **kw)

    def _spy_send(self, *a, **kw):
        msg_calls.append("msg")
        return orig_send(self, *a, **kw)

    monkeypatch.setattr(WorktreeManager, "create_worktree", _spy_wt)
    monkeypatch.setattr(ActorQaBroker, "send_message", _spy_send)

    alias_plan = tmp_path / "alias_overlap.md"
    alias_plan.write_text(
        "### Milestone 1 [PARALLEL_OK]\n"
        "- **Node ID:** `M1`\n"
        "- **Write Set:** `['src/lib.py']`\n"
        "### Milestone 2 [PARALLEL_OK]\n"
        "- **Node ID:** `M2`\n"
        "- **Write Set:** `['./src/lib.py']`\n",
        encoding="utf-8",
    )
    res_alias = run_teamwork_workflow(
        repo_root=str(tmp_path),
        plan_path=str(alias_plan),
        manifest_path=str(manifest),
        worktree_branch="wt-blocked",
    )
    assert res_alias["passed"] is False
    assert len(wt_calls) == 0
    assert len(msg_calls) == 0

    # 2. Directory/subpath containment overlap (src vs src/lib.py)
    dir_plan = tmp_path / "dir_overlap.md"
    dir_plan.write_text(
        "### Milestone 1 [PARALLEL_OK]\n"
        "- **Node ID:** `M1`\n"
        "- **Write Set:** `['src']`\n"
        "### Milestone 2 [PARALLEL_OK]\n"
        "- **Node ID:** `M2`\n"
        "- **Write Set:** `['src/lib.py']`\n",
        encoding="utf-8",
    )
    res_dir = run_teamwork_workflow(repo_root=str(tmp_path), plan_path=str(dir_plan), manifest_path=str(manifest))
    assert res_dir["passed"] is False
    assert len(wt_calls) == 0
    assert len(msg_calls) == 0

    # 3. Root-escaping path (../outside.py) blocked before side effects
    esc_plan = tmp_path / "escape.md"
    esc_plan.write_text(
        "### Milestone 1 [PARALLEL_OK]\n"
        "- **Node ID:** `M1`\n"
        "- **Write Set:** `['../outside.py']`\n",
        encoding="utf-8",
    )
    res_esc = run_teamwork_workflow(repo_root=str(tmp_path), plan_path=str(esc_plan), manifest_path=str(manifest))
    assert res_esc["passed"] is False
    assert len(wt_calls) == 0
    assert len(msg_calls) == 0

    # 4. Disjoint write sets dispatch cleanly and separate dispatch_status from worker completion
    disjoint_plan = tmp_path / "disjoint.md"
    disjoint_plan.write_text(
        "### Milestone 1 [PARALLEL_OK]\n"
        "- **Node ID:** `M1`\n"
        "- **Write Set:** `['src/a.py']`\n"
        "### Milestone 2 [PARALLEL_OK]\n"
        "- **Node ID:** `M2`\n"
        "- **Write Set:** `['src/b.py']`\n",
        encoding="utf-8",
    )
    res_ok = run_teamwork_workflow(
        repo_root=str(tmp_path),
        plan_path=str(disjoint_plan),
        manifest_path=str(manifest),
        shard_count=2,
    )
    assert res_ok["passed"] is True
    assert len(msg_calls) == 2
    assert res_ok["shard_dispatch"]["dispatch_status"] == "DISPATCHED"
    assert res_ok["shard_dispatch"]["worker_completion_verified"] is False

    # 5. Broker health alone never asserts worker completion
    res_health = run_teamwork_workflow(repo_root=str(tmp_path / "health_only"), check_health=True)
    assert res_health["passed"] is True
    assert res_health["broker_health"]["worker_completion_verified"] is False
    assert res_health.get("worker_completion_verified") is False


def test_m6_manual_mode_input_and_phase_requirements(tmp_path: Path) -> None:
    """M6 Red/Green: /manual rejects missing inputs per mode, keeps checklist lookup distinct, and requires all 3 full phases."""
    brd = tmp_path / "brd.md"
    brd.write_text(
        "# BRD\n- AC-01: User logs in with email and password.\n",
        encoding="utf-8",
    )
    tc_good = tmp_path / "tc_good.md"
    tc_good.write_text(
        "# Suite\n\n"
        "| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| TC-01 | AC-01 | Auth | High | Login happy path | Active user | 1. Enter email and password 2. Submit | HTTP 200 session created | P0 | `a@b.com` / `Str0ng!Pass` | Yes | API | @smoke @req-ac-01 |\n"
        "| TC-02 | AC-01 | Auth | High | Reject empty email | On login | 1. Leave email empty 2. Submit | HTTP 400 required email error | P0 | `email=\"\"` | Yes | API | @negative @boundary @req-ac-01 |\n"
        "| TC-03 | AC-01 | Auth | High | Reject 7-char short password | On login | 1. Enter 7-char password 2. Submit | HTTP 400 min length password error | P1 | `Abc123!` | Yes | API | @negative @boundary @req-ac-01 |\n",
        encoding="utf-8",
    )
    tc_bad = tmp_path / "tc_bad.md"
    tc_bad.write_text("# Empty suite\nNo table here.\n", encoding="utf-8")

    # 1. Negative CLI: --mode full with both missing -> exit != 0, missing inputs/phases reported
    p_both = subprocess.run(
        [sys.executable, str(WORKFLOW_CLI), "manual", "--repo-root", str(tmp_path), "--mode", "full", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_both.returncode != 0
    d_both = json.loads(p_both.stdout)
    assert d_both["passed"] is False
    assert d_both.get("missing_phases")

    # 2. Negative CLI: --mode full missing target -> exit != 0
    p_no_target = subprocess.run(
        [sys.executable, str(WORKFLOW_CLI), "manual", "--repo-root", str(tmp_path), "--spec", "brd.md", "--mode", "full", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_no_target.returncode != 0
    assert json.loads(p_no_target.stdout)["passed"] is False

    # 3. Negative CLI: --mode full missing spec -> exit != 0
    p_no_spec = subprocess.run(
        [sys.executable, str(WORKFLOW_CLI), "manual", "--repo-root", str(tmp_path), "--target", "tc_good.md", "--mode", "full", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_no_spec.returncode != 0
    assert json.loads(p_no_spec.stdout)["passed"] is False

    # 4. Negative CLI: broken spec path -> exit != 0
    p_broken = subprocess.run(
        [sys.executable, str(WORKFLOW_CLI), "manual", "--repo-root", str(tmp_path), "--spec", "nope.md", "--target", "tc_good.md", "--mode", "full", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_broken.returncode != 0

    # 5. Checklist-only query returns dedicated lookup status and passes
    p_chk = subprocess.run(
        [sys.executable, str(WORKFLOW_CLI), "manual", "--repo-root", str(tmp_path), "--fields", "email,otp", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_chk.returncode == 0
    d_chk = json.loads(p_chk.stdout)
    assert d_chk["passed"] is True
    assert d_chk.get("status") == "CHECKLIST_LOOKUP_ONLY"

    # 6. Full mode with failing target populates all 3 phases and exits non-zero
    p_bad_full = subprocess.run(
        [sys.executable, str(WORKFLOW_CLI), "manual", "--repo-root", str(tmp_path), "--spec", "brd.md", "--target", "tc_bad.md", "--mode", "full", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_bad_full.returncode != 0
    d_bad_full = json.loads(p_bad_full.stdout)
    assert "manual_red" in d_bad_full
    assert "manual_green" in d_bad_full
    assert "spec_mutation" in d_bad_full
    assert d_bad_full["passed"] is False

    # 7. Full mode with valid spec + target populates all 3 phases and exits 0
    p_ok_full = subprocess.run(
        [sys.executable, str(WORKFLOW_CLI), "manual", "--repo-root", str(tmp_path), "--spec", "brd.md", "--target", "tc_good.md", "--mode", "full", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_ok_full.returncode == 0, p_ok_full.stdout
    d_ok_full = json.loads(p_ok_full.stdout)
    assert d_ok_full["passed"] is True
    assert d_ok_full["manual_red"]["status"] == "CERTIFIED_RED"
    assert d_ok_full["manual_green"]["passed"] is True
    assert d_ok_full["spec_mutation"]["passed"] is True


def test_teamwork_eligibility_boundary_and_negative_before_side_effects(tmp_path, monkeypatch):
    from tools.orchestration import autogen_qa_broker, worktree_manager
    from tools.orchestration.workflow_cli import run_teamwork_workflow

    def unexpected(*args, **kwargs):
        raise AssertionError("Preflight must finish before creating worktrees or opening the broker")

    monkeypatch.setattr(worktree_manager.WorktreeManager, "create_worktree", unexpected)
    monkeypatch.setattr(autogen_qa_broker, "ActorQaBroker", unexpected)
    plan = tmp_path / "team.md"
    node = "### Milestone 1 [PARALLEL_OK]\n- **Node ID:** `M1`\n"
    cases = [
        (node.replace(" [PARALLEL_OK]", "") + "- **Write Set:** `['a.py']`\n", None, "Plan has no"),
        (node, None, "nonempty Write Set"),
        (node + "- **Write Set:** `['a.py', broken]`\n", None, "nonempty Write Set"),
        (node + "- **Write Set:** `[]`\n", None, "nonempty Write Set"),
        (node + "- **Write Set:** `['a.py']`\n", "missing.json", "manifest not found"),
    ]
    for content, manifest, error in cases:
        plan.write_text(content, encoding="utf-8")
        result = run_teamwork_workflow(
            repo_root=str(tmp_path), plan_path="team.md",
            manifest_path=manifest, worktree_branch="preflight",
        )
        assert result["passed"] is False
        assert result["dispatch_status"] == "NOT_DISPATCHED"
        assert error in result["error"]
        if error == "nonempty Write Set":
            assert result["dag_partition"]["overlaps"][0]["nodes"] == ["M1"]


def test_debug_repeat_runs_in_target_and_bounds_classification(tmp_path):
    import shlex

    from tools.orchestration.workflow_cli import run_debug_workflow

    runner = tmp_path / "repeat.py"
    runner.write_text(
        "from pathlib import Path\n"
        "marker = Path('seen')\n"
        "if marker.exists():\n"
        "    raise SystemExit(0)\n"
        "marker.touch()\n"
        "raise SystemExit(1)\n",
        encoding="utf-8",
    )
    kwargs = {
        "target_dir": str(tmp_path), "error_signature": "fixture",
        "test_cmd": f"{shlex.quote(sys.executable)} repeat.py", "query_cache": False,
    }
    single = run_debug_workflow(**kwargs, flaky_runs=1)
    assert single["flaky_triage"]["status"] == "INSUFFICIENT_OBSERVATIONS"
    assert single["flaky_triage"]["failures"] == 1
    assert (tmp_path / "seen").exists()
    (tmp_path / "seen").unlink()
    repeated = run_debug_workflow(**kwargs, flaky_runs=2)
    assert repeated["flaky_triage"]["status"] == "SEVERE_FLAKE"
    assert repeated["flaky_triage"]["flips"] == 1


def test_debug_missing_runner_is_structured_cli_error(tmp_path):
    result = subprocess.run(
        [sys.executable, str(WORKFLOW_CLI), "debug", "--target-dir", str(tmp_path),
         "--test-cmd", str(tmp_path / "absent-runner"), "--flaky-runs", "2", "--no-cache", "--json"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["status"] == "REPEAT_RUN_ERROR"
    assert payload["flaky_triage"]["status"] == "RUN_ERROR"
    assert payload["flaky_triage"]["total"] == 0


def test_debug_timeout_preserves_runner_error_without_classifying(tmp_path, monkeypatch):
    from tools.lint import flaky_detector
    from tools.orchestration.workflow_cli import run_debug_workflow

    def timed_out(cmd, timeout, cwd=None):
        assert cwd == str(tmp_path.resolve())
        assert timeout == 60
        return -1, "", "Execution timed out", 10.0

    monkeypatch.setattr(flaky_detector, "run_command", timed_out)
    result = run_debug_workflow(str(tmp_path), test_cmd="test-runner", flaky_runs=2)
    assert result["passed"] is False
    assert result["error"] == "Execution timed out"
    assert result["flaky_triage"]["total"] == 0


def test_manual_lookup_unknown_and_partial_fields_cli(tmp_path):
    from tools.orchestration.workflow_cli import run_manual_workflow

    unknown = "no_such_field_xyz"
    for fields, expected_status, matches, invalid, passed in (
        ("e-mail", "CHECKLIST_LOOKUP_ONLY", {"email"}, [], True),
        (unknown, "CHECKLIST_NO_MATCH", set(), [unknown], False),
        (f"email,{unknown}", "CHECKLIST_PARTIAL_MATCH", {"email"}, [unknown], False),
        ("   ", "MISSING_REQUIRED_INPUTS", set(), [], False),
        (" , , ", "MISSING_REQUIRED_INPUTS", set(), [], False),
    ):
        result = run_manual_workflow(repo_root=str(tmp_path), fields_csv=fields)
        assert result["status"] == expected_status
        assert result["passed"] is passed
        assert set(result["checklist_fields"]) == matches
        assert result["invalid_fields"] == invalid

    result = subprocess.run(
        [sys.executable, str(WORKFLOW_CLI), "manual", "--fields", unknown, "--json"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 1
    assert json.loads(result.stdout)["invalid_fields"] == [unknown]


def test_m6_debug_pytest_no_collection_is_runner_error(tmp_path):
    from tools.orchestration.workflow_cli import run_debug_workflow

    payload = run_debug_workflow(
        str(tmp_path), test_cmd=f'"{sys.executable}" -m pytest -q',
        flaky_runs=2, query_cache=False,
    )
    assert payload["passed"] is False
    assert payload["flaky_triage"]["status"] == "RUN_ERROR"
    assert payload["flaky_triage"]["total"] == 0
    assert "no tests" in payload["flaky_triage"]["error"].lower()


def test_m6_debug_reports_true_failure_and_resolves_relative_junit_from_target(tmp_path):
    import shlex

    from tools.orchestration.workflow_cli import run_debug_workflow

    (tmp_path / "test_fixture.py").write_text(
        'def test_bounds():\n    assert len("fixture") == 2\n', encoding="utf-8",
    )
    (tmp_path / "result.xml").write_text(
        '<testsuite><testcase classname="test_fixture" name="test_bounds">'
        '<failure message="unexpected boundary"/></testcase></testsuite>', encoding="utf-8",
    )
    payload = run_debug_workflow(
        str(tmp_path), junit_xml="result.xml",
        test_cmd=f"{shlex.quote(sys.executable)} -m pytest -q",
        flaky_runs=2, query_cache=False,
    )
    assert payload["passed"] is True
    assert payload["junit_failures_count"] == 1
    assert payload["flaky_triage"]["status"] == "DETERMINISTIC_FAIL"
    assert payload["flaky_triage"]["failures"] == 2


def test_m6_debug_recognizes_only_pytest_infrastructure_exit_codes():
    from tools.lint.flaky_detector import pytest_run_error

    assert pytest_run_error("pytest tests", 2) == "pytest was interrupted or could not collect tests"
    assert pytest_run_error("python3 -m pytest -q", 5) == "pytest collected no tests"
    assert pytest_run_error("pytest tests", 1) is None
    assert pytest_run_error("python3 -m unittest", 5) is None
    assert pytest_run_error("custom-runner", 5) is None
    assert pytest_run_error("", 5) is None


def test_m9_teamwork_rejects_bad_manifest_and_provisioning_before_dispatch(tmp_path, monkeypatch):
    from tools.orchestration.autogen_qa_broker import ActorQaBroker
    from tools.orchestration.workflow_cli import run_teamwork_workflow
    from tools.orchestration.worktree_manager import WorktreeManager

    attempts = []
    monkeypatch.setattr(WorktreeManager, "create_worktree", lambda *a: (attempts.append("create") or False, "fixture refusal"))
    monkeypatch.setattr(ActorQaBroker, "dispatch_shards", lambda *a, **k: {"status": "PASS", "unexpected": True})

    manifest = tmp_path / "shards.json"
    for contents in ("{bad", "[]", '{"tests":"test.py"}'):
        manifest.write_text(contents, encoding="utf-8")
        result = run_teamwork_workflow(str(tmp_path), manifest_path="shards.json", worktree_branch="fixture")
        assert not result["passed"]
        assert result["dispatch_status"] == "NOT_DISPATCHED"
        assert not attempts and not (tmp_path / ".synapse/actor_broker.db").exists()

    manifest.write_text('["test_a.py", "test_b.py"]', encoding="utf-8")
    result = run_teamwork_workflow(str(tmp_path), manifest_path="shards.json", worktree_branch="fixture")
    assert not result["passed"]
    assert result["dispatch_status"] == "NOT_DISPATCHED"
    assert attempts == ["create"]
    assert not (tmp_path / ".synapse/actor_broker.db").exists()


def test_m9_teamwork_retries_do_not_duplicate_assignments(tmp_path):
    from tools.orchestration.autogen_qa_broker import ActorQaBroker
    from tools.orchestration.workflow_cli import run_teamwork_workflow

    (tmp_path / "shards.json").write_text('["test_a.py", "test_b.py"]', encoding="utf-8")
    first = run_teamwork_workflow(str(tmp_path), manifest_path="shards.json")
    retry = run_teamwork_workflow(str(tmp_path), manifest_path="shards.json")
    assert first["passed"] and retry["passed"]
    assert first["shard_dispatch"]["run_id"] == retry["shard_dispatch"]["run_id"]
    broker = ActorQaBroker(state_file=str(tmp_path / ".synapse/actor_broker.db"))
    for worker in ("worker_1", "worker_2"):
        messages = broker.fetch_messages(f"test-runner:{worker}", topic="ASSIGN_SHARD", mark_read=False)
        assert len(messages) == 1
        assert messages[0]["payload"]["run_id"] == first["shard_dispatch"]["run_id"]


def test_m9_teamwork_manifest_variants_and_frozen_preflight_items(tmp_path):
    from tools.orchestration.autogen_qa_broker import ActorQaBroker, read_shard_manifest
    from tools.orchestration.workflow_cli import run_teamwork_workflow

    manifest = tmp_path / "cases.json"
    manifest.write_text('{"test_cases":[{"path":"sample.py","label":"case"}]}', encoding="utf-8")
    items = read_shard_manifest(str(manifest))
    assert items == [{"path": "sample.py", "label": "case"}]
    first = run_teamwork_workflow(str(tmp_path), manifest_path=manifest.name, shard_count=0)
    assert first["passed"] and first["shard_dispatch"]["shard_count"] == 1
    manifest.write_text('{"tests":[{"label":"case","path":"sample.py"}]}', encoding="utf-8")
    retry = run_teamwork_workflow(str(tmp_path), manifest_path=manifest.name, shard_count=0)
    assert retry["shard_dispatch"]["run_id"] == first["shard_dispatch"]["run_id"]

    broker = ActorQaBroker(state_file=str(tmp_path / "manual.db"))
    manifest.write_text("invalid now", encoding="utf-8")
    assert broker.dispatch_shards(str(manifest), shard_count=1, preflight_items=items)["status"] == "PASS"
    assert broker.dispatch_shards(str(manifest), shard_count=1)["status"] == "FAIL"
    assert broker.dispatch_shards(str(manifest), shard_count=1, allow_mock=True)["status"] == "PASS"


def test_m9_teamwork_missing_manifest_and_changed_plan_identity(tmp_path):
    from tools.orchestration.workflow_cli import run_teamwork_workflow

    missing = run_teamwork_workflow(str(tmp_path), manifest_path="absent.json")
    assert missing["passed"] is False
    assert missing["dispatch_status"] == "NOT_DISPATCHED"

    (tmp_path / "shards.json").write_text('["sample.py"]', encoding="utf-8")
    plan = tmp_path / "parallel.md"
    heading = "### Milestone 1 [PARALLEL_OK]\n- **Node ID:** `M1`\n"
    plan.write_text(heading + "- **Write Set:** `['first.py']`\n", encoding="utf-8")
    a = run_teamwork_workflow(str(tmp_path), plan_path=plan.name, manifest_path="shards.json")
    plan.write_text(heading + "- **Write Set:** `['second.py']`\n", encoding="utf-8")
    b = run_teamwork_workflow(str(tmp_path), plan_path=plan.name, manifest_path="shards.json")
    assert a["passed"] and b["passed"]
    assert a["shard_dispatch"]["run_id"] != b["shard_dispatch"]["run_id"]


def test_m14_harvest_keeps_draft_and_reuses_persisted_memory_after_index_failure(tmp_path, monkeypatch):
    import sqlite3

    from tools.design import plan_harvester

    (tmp_path / "project_state.json").write_text("{}", encoding="utf-8")
    plans = tmp_path / ".synapse/plans"
    plans.mkdir(parents=True)
    plan = plans / "closure.md"
    plan.write_text("# Plan: Closure fixture\n\nArchitectural-Impact: High\n", encoding="utf-8")
    output = tmp_path / "docs/adr"
    real_update = plan_harvester.update_adr_readme

    def fail_index(*args):
        raise OSError("fixture index failure")

    monkeypatch.setattr(plan_harvester, "update_adr_readme", fail_index)
    ok, error, _ = plan_harvester.harvest_plan(str(plan), str(output), repo_root=str(tmp_path))
    assert not ok and "fixture index failure" in error and plan.exists()
    monkeypatch.setattr(plan_harvester, "update_adr_readme", real_update)
    ok, _, result = plan_harvester.harvest_plan(str(plan), str(output), repo_root=str(tmp_path))
    assert ok and result["cleaned_up_plan"] and not plan.exists()
    assert len(list(output.glob("ADR-*.md"))) == 1
    with sqlite3.connect(tmp_path / ".synapse/task_graph.db") as db:
        assert db.execute("SELECT COUNT(*) FROM memory_snapshots").fetchone() == (1,)
    state = json.loads((tmp_path / "project_state.json").read_text(encoding="utf-8"))
    assert len(state["plan_calibration_history"]) == 1


def test_m14_ship_reuses_only_signed_dod_evidence_for_same_scope(tmp_path, monkeypatch):
    from tools.core import verify_all
    from tools.orchestration.plan_review_auditor import CallerCompatibilityDTO, sign_and_write_review_receipt
    from tools.orchestration.workflow_cli import run_ship_workflow

    root = str(tmp_path)
    sign_and_write_review_receipt(
        str(tmp_path / "reports/code_review_receipt.json"), repo_root=root,
        verdict="APPROVED", passed=True, target_scope="uncommitted", files_changed=0,
        must_fix_count=0, should_fix_count=0, nice_to_have_count=0,
        plan_reconciliation=None, solo_provenance=None,
        caller_compatibility=CallerCompatibilityDTO((), (), (), (), True),
    )
    calls = []

    def verify(**kwargs):
        calls.append(kwargs)
        return 0, {"all_passed": True, "verification_completeness": "FULL_DOD", "summary": {"skipped": 0}}

    monkeypatch.setattr(verify_all, "run_all_gates_detailed", verify)
    path = "reports/dod.json"
    first = run_ship_workflow(root, dry_run=True, dod_evidence_out=path)
    assert first["passed"] and first["verify_summary"]["status"] == "VERIFIED"
    retry = run_ship_workflow(root, dry_run=True, dod_evidence=path)
    assert retry["passed"] and retry["verify_summary"]["status"] == "VERIFIED_REUSED"
    assert len(calls) == 1
    assert not run_ship_workflow(root, dry_run=True, dod_evidence=path, verify_tier="full")["passed"]
    artifact = tmp_path / path
    doc = json.loads(artifact.read_text(encoding="utf-8"))
    doc["hmac"] = "0" * 64
    artifact.write_text(json.dumps(doc), encoding="utf-8")
    assert not run_ship_workflow(root, dry_run=True, dod_evidence=path)["passed"]


def test_m14_ship_distinguishes_partial_dod_from_signed_proof(tmp_path, monkeypatch):
    from tools.core import verify_all
    from tools.orchestration import workflow_cli

    monkeypatch.setattr(workflow_cli, "_verify_ship_review_receipt", lambda *a: (True, {"snapshot_digest": "approved"}))
    status = {"all_passed": True, "verification_completeness": "FULL_DOD", "summary": {"skipped": 1}}
    monkeypatch.setattr(verify_all, "run_all_gates_detailed", lambda **kwargs: (0, status))
    path = "reports/incomplete-dod.json"
    result = workflow_cli.run_ship_workflow(str(tmp_path), dry_run=True, dod_evidence_out=path)
    assert result["passed"] is False
    assert result["verify_summary"]["status"] == "PARTIAL"
    assert result["verify_summary"]["passed"] is None
    assert not (tmp_path / path).exists()
    preview = workflow_cli.run_ship_workflow(str(tmp_path), dry_run=True)
    assert preview["passed"] is True
    assert preview["verify_summary"]["status"] == "PARTIAL"
    status.update(verification_completeness="PARTIAL_FAST_TIER", summary={"skipped": 0})
    fast = workflow_cli.run_ship_workflow(str(tmp_path), dry_run=True, verify_tier="fast", dod_evidence_out=path)
    assert not fast["passed"]
    assert fast["verify_summary"]["status"] == "PARTIAL"
    assert not (tmp_path / path).exists()


def test_m14_harvest_requires_existing_plan_and_preserves_read_only_preview(tmp_path):
    from tools.design.plan_harvester import harvest_plan

    output = tmp_path / "adr"
    missing = tmp_path / "missing.md"
    assert not (tmp_path / ".synapse").exists()
    assert harvest_plan(str(missing), str(output), dry_run=True, repo_root=str(tmp_path))[0] is False
    assert not (tmp_path / ".synapse").exists()
    assert harvest_plan(str(missing), str(output), repo_root=str(tmp_path))[0] is False
    assert (tmp_path / ".synapse").is_dir()
    existing = tmp_path / "plan.md"
    existing.write_text("# Plan: Simple fixture\n", encoding="utf-8")
    assert harvest_plan(str(existing), str(output), dry_run=True, repo_root=str(tmp_path))[0]
    assert not output.exists() and not (tmp_path / ".synapse/task_graph.db").exists()


def test_m14_ship_stops_on_scope_change_or_refused_cleanup(tmp_path, monkeypatch):
    from tools.core import verify_all
    from tools.orchestration import workflow_cli

    answers = iter([
        (True, {"snapshot_digest": "before"}),
        (True, {"snapshot_digest": "after"}),
    ])
    monkeypatch.setattr(workflow_cli, "_verify_ship_review_receipt", lambda *a: next(answers))

    def failure(**kwargs):
        assert kwargs["mode"] == "HUB"
        return 1, {"all_passed": False}

    def success(**kwargs):
        assert kwargs["mode"] == "HUB"
        return 0, {"all_passed": True}

    monkeypatch.setattr(verify_all, "run_all_gates_detailed", failure)
    failed = workflow_cli.run_ship_workflow(str(tmp_path), verify_mode="")
    assert failed["passed"] is False
    assert failed["verify_summary"]["skipped"] is False

    answers = iter([(True, {"snapshot_digest": "before"}), (True, {"snapshot_digest": "after"})])
    monkeypatch.setattr(verify_all, "run_all_gates_detailed", success)
    moved = workflow_cli.run_ship_workflow(str(tmp_path), verify_mode="")
    assert moved["passed"] is False
    assert "changed" in moved["error"]

    monkeypatch.setattr(workflow_cli, "_verify_ship_review_receipt", lambda *a: (True, {"snapshot_digest": "scope"}))
    unregistered = tmp_path / "unregistered"
    unregistered.mkdir()
    plan = tmp_path / ".synapse/plans/retry.md"
    plan.parent.mkdir(parents=True)
    plan.write_text("# Plan: Retry fixture\n", encoding="utf-8")
    _simulate_complete_dod(monkeypatch)
    denied = workflow_cli.run_ship_workflow(
        str(tmp_path), plan_path=str(plan), cleanup_worktrees=[str(unregistered)],
    )
    assert denied["passed"] is False
    assert denied["worktree_cleanup"]["skipped"][0]["path"] == str(unregistered.resolve())
    assert plan.exists() and unregistered.exists()
    assert not (tmp_path / "reports/skip.json").exists()
    retry = workflow_cli.run_ship_workflow(str(tmp_path), plan_path=str(plan))
    assert retry["passed"]
    assert retry["verify_summary"]["status"] == "VERIFIED"
    assert retry["verify_summary"]["passed"] is True


def test_windows_debug_positive_negative_boundary_cli(monkeypatch, tmp_path):
    """Quoted commands preserve Windows paths and empty arguments without a shell."""
    import ntpath
    from types import SimpleNamespace

    import pytest

    from tools.lint import flaky_detector

    monkeypatch.setattr(flaky_detector, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(flaky_detector, "os", SimpleNamespace(path=ntpath))
    python = r"C:\Program Files\Python\python.exe"
    pytest_exe = r"C:\QA Tools\Scripts\pytest.exe"

    def run(argv, **kwargs):
        assert kwargs["cwd"] == str(tmp_path)
        assert kwargs["timeout"] == 12
        assert not kwargs.get("shell")
        assert argv == [python, "-m", "pytest", r"tests\with space.py", r"tests\plain.py", ""]
        return subprocess.CompletedProcess(argv, 5, "no tests ran", "")

    command = f'"{python}" -m pytest "tests\\with space.py" tests\\plain.py ""'
    with monkeypatch.context() as context:
        context.setattr(flaky_detector.subprocess, "run", run)
        code, stdout, stderr, elapsed = flaky_detector.run_command(command, timeout=12, cwd=str(tmp_path))
        assert (code, stdout, stderr) == (5, "no tests ran", "")
        assert elapsed >= 0
    assert flaky_detector.pytest_run_error(command, 5) == "pytest collected no tests"
    assert flaky_detector.pytest_run_error(f'"{pytest_exe}"', 4) == "pytest usage error"
    assert flaky_detector.pytest_run_error(f'"{pytest_exe}"', 1) is None
    assert flaky_detector.pytest_run_error("  ", 5) is None
    with pytest.raises(ValueError):
        flaky_detector.run_command('  ', cwd=str(tmp_path))
    with pytest.raises(ValueError, match="must specify an executable"):
        flaky_detector.run_command('"" -m pytest', cwd=str(tmp_path))
    with pytest.raises(ValueError):
        flaky_detector.run_command('"unclosed', cwd=str(tmp_path))


def test_windows_debug_resilience_resolves_unqualified_executable_on_path(monkeypatch):
    """An explicit PATH resolution selects the virtualenv interpreter when available."""
    from types import SimpleNamespace

    from tools.lint import flaky_detector

    monkeypatch.setattr(flaky_detector, "sys", SimpleNamespace(platform="win32"))
    python = r"C:\virtual env\Scripts\python.exe"
    expected = {"python": python, "missing": None}
    calls = []
    monkeypatch.setattr("shutil.which", lambda name: expected[name])

    def run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "fixture", "")

    monkeypatch.setattr(flaky_detector.subprocess, "run", run)
    assert flaky_detector.run_command("python -m pytest")[0] == 0
    assert flaky_detector.run_command("missing -m pytest")[0] == 0
    assert flaky_detector.run_command("python")[0] == 0
    assert calls == [[python, "-m", "pytest"], ["missing", "-m", "pytest"], [python]]


def test_windows_debug_repair_preserves_posix_command_escaping(monkeypatch):
    """The Windows repair keeps POSIX escapes and executable resolution unchanged."""
    from types import SimpleNamespace

    from tools.lint import flaky_detector

    monkeypatch.setattr(flaky_detector, "sys", SimpleNamespace(platform="linux"))

    def run(argv, **kwargs):
        assert argv == ["python3", "-c", 'print("hello")']
        return subprocess.CompletedProcess(argv, 0, "hello", "")

    monkeypatch.setattr(flaky_detector.subprocess, "run", run)
    assert flaky_detector.run_command(r'python3 -c "print(\"hello\")"')[:3] == (0, "hello", "")

def test_ship_negative_incomplete_production_stops_before_harvest(tmp_path, monkeypatch):
    from unittest.mock import Mock
    from tools.core import debt_harvester, verify_all
    from tools.orchestration import workflow_cli

    monkeypatch.setattr(workflow_cli, "_verify_ship_review_receipt", lambda *args: (True, {"snapshot_digest": "current"}))
    monkeypatch.setattr(verify_all, "run_all_gates_detailed", lambda **kwargs: (
        0, {"verification_completeness": "PARTIAL_FAST_TIER", "summary": {"skipped": 0}},
    ))
    harvest = Mock(return_value={})
    monkeypatch.setattr(debt_harvester, "run_debt_harvest", harvest)
    for skip, status in ((True, "SKIPPED"), (False, "PARTIAL")):
        for proof in ("", "proof.json"):
            result = workflow_cli.run_ship_workflow(str(tmp_path), skip_verify=skip, dod_evidence_out=proof)
            assert result["passed"] is False
            assert result["verify_summary"]["status"] == status
            assert not (tmp_path / "proof.json").exists()
            harvest.assert_not_called()

def test_release_certificate_live_positive_negative_boundary_and_cli(tmp_path):
    from test_certificate_red import make_candidate, certify
    from test_certificate_green import green
    from tools.orchestration import solo_runner
    from tools.orchestration.senior_code_review import evaluate_review

    root,manifest,_=make_candidate(tmp_path)
    policy=json.loads(manifest.read_bytes())
    policy.update(critical_faults={"calc.py":[]},purple_required=["topology","behavior"])
    manifest.write_text(json.dumps(policy),encoding="utf8")
    assert certify(root)["passed"]
    (root/"calc.py").write_text("def amount():\n    return 2 if 1 < 2 else 0\n",encoding="utf8")
    passed=green(root)
    assert passed["passed"]
    opts=dict(repo_root=str(root),milestone_id="M1",target_file="calc.py")
    mutation=solo_runner.certify_mutation_phase(**opts,test_cmd="python -m pytest test_calc.py -q",sandbox_mode="host",diff_only=False)
    assert mutation["passed"]
    purple=solo_runner.certify_purple_phase(**opts)
    assert purple["passed"]
    reviewed=evaluate_review(str(root),milestone_id="M1",strict_solo=True)[1]
    assert reviewed["verdict"]=="APPROVED"
    def preview():
        cmd=[sys.executable,str(WORKFLOW_CLI),"ship","--repo-root",str(root),"--skip-verify","--dry-run","--json"]
        proc=subprocess.run(cmd,cwd=root,capture_output=True,text=True,encoding="utf8",timeout=90)
        decision=json.loads(proc.stdout)
        assert (proc.returncode==0)==decision["passed"]
        return decision
    first=preview()
    assert first["passed"] and first["review_gate"]["certificates"]["M1"]["phases"]==reviewed["certificate_chain"]["phases"]
    assert preview()["review_gate"]==first["review_gate"]
    proof=Path(passed["receipt_file"])
    proof.rename(proof.with_suffix(".held"))
    denied=preview()
    assert not denied["passed"] and "green" in denied["review_gate"]["error"]
    proof.with_suffix(".held").rename(proof)
    child=Path(mutation["receipt_file"])
    old=child.read_bytes()
    body=json.loads(old)
    body["target_paths"]=["different.py"]
    child.write_text(json.dumps(body),encoding="utf8")
    assert not preview()["passed"]
    child.write_bytes(old)
    receipt=root/"reports"/"code_review_receipt.json"
    approved=json.loads(receipt.read_bytes())
    approved.update(verdict="CHANGES_REQUESTED",passed=False)
    receipt.write_text(json.dumps(approved),encoding="utf8")
    refused=preview()
    assert not refused["passed"] and refused["review_gate"]["verdict"]=="CHANGES_REQUESTED"


def test_release_certificate_sibling_plan_mismatch_and_readonly_checks(tmp_path,monkeypatch):
    from types import SimpleNamespace
    import hashlib
    from tools.orchestration import plan_review_auditor as a,solo_contracts

    plan=tmp_path/"plan.md"
    plan.write_text("plan",encoding="utf8")
    digest=hashlib.sha256(plan.read_bytes()).hexdigest()
    key="sig"
    ids=["M1","M2"]
    def chain(node):
        return {"passed":True,"milestone":node,"plan_slug":"plan","checkpoint":"head-"+node,"phases":{"purple":"p"}}
    def approval(node):
        return {"solo_provenance":{"certificate_chain":chain(node)},"receipt_hmac":key+node}
    data=approval("M2")
    data["plan_reconciliation"]={"plan_path":str(plan)}
    policy={"plan_digest":digest,"run_id":"sample","attempt":1}
    monkeypatch.setattr(a,"parse_plan_to_dag",lambda *args,**kw:SimpleNamespace(nodes={m:object() for m in ids}))
    monkeypatch.setattr(solo_contracts,"certificate_policy_path",lambda root,m:plan)
    monkeypatch.setattr(solo_contracts,"read_certificate_policy",lambda *args:policy)
    monkeypatch.setattr(a,"reconcile_certificate_chain",lambda root,m,s:chain(m))
    monkeypatch.setattr(a,"validate_ship_review_receipt_payload",lambda doc,root:(True,{}))
    for m in ids:
        path=a.certificate_archive_dir(tmp_path,m,policy)/"review.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(approval(m)),encoding="utf8")
    def validate(doc=data, requested=None):
        return a.verify_release_certificates(doc,str(tmp_path),requested)
    assert validate()["passed"] and set(validate()["certificates"])==set(ids)
    assert validate({})=={"passed":True}
    assert not validate({},str(plan))["passed"]
    assert not validate(dict(data,receipt_hmac="wrong"))["passed"]
    assert not validate(data,"missing.md")["passed"]
    saved=path.read_bytes()
    path.write_text("[]",encoding="utf8")
    assert not validate()["passed"]
    path.write_bytes(saved)
    monkeypatch.setattr(a,"validate_ship_review_receipt_payload",lambda *a:(False,{"error":"revoked"}))
    assert not validate()["passed"]
    policy["plan_digest"]="f"*64
    assert "Plan digest" in validate()["error"]


def test_release_certificate_gate_propagates_strict_check_and_refresh(tmp_path,monkeypatch):
    from tools.orchestration import workflow_cli,plan_review_auditor as audit

    path=tmp_path/"approval.json"
    path.write_text(json.dumps({"verdict":"APPROVED"}),encoding="utf8")
    typical={"passed":True,"snapshot_digest":"snapshot","verdict":"APPROVED"}
    flag={"base":True,"strict":True}
    monkeypatch.setattr(audit,"validate_ship_review_receipt_payload",lambda *args,**kw:(flag["base"],dict(typical,passed=flag["base"])))
    visits=[]
    def verify(data,root,plan):
        visits.append((root,plan))
        return {"passed":True,"certificates":{"M1":"evidence"}} if flag["strict"] else {"passed":False,"error":"stale phase"}
    monkeypatch.setattr(audit,"verify_release_certificates",verify)
    for base, strict in [(True,True),(True,False),(False,True)]:
        flag.update(base=base,strict=strict)
        visits.clear()
        ok,detail=workflow_cli._verify_ship_review_receipt(str(tmp_path),"approval.json","scope.md")
        assert ok == (base and strict) and detail["passed"] == ok
        assert visits == ([(str(tmp_path),"scope.md")] if base else [])
        if ok:
            assert detail["certificates"]=={"M1":"evidence"}
        if base and not strict:
            assert detail["error"]=="stale phase" and detail["receipt_path"]==str(path)


def test_release_certificate_review_scope_rechecked_after_dod(tmp_path,monkeypatch):
    from tools.orchestration import workflow_cli

    visits=[]
    responses=iter([{"passed":True,"snapshot_digest":"same","certificates":{"M1":{"checkpoint":"first"}}},
                    {"passed":True,"snapshot_digest":"same","certificates":{"M1":{"checkpoint":"later"}}}])
    def verify(root,receipt,plan):
        visits.append(plan)
        return True,next(responses)
    monkeypatch.setattr(workflow_cli,"_verify_ship_review_receipt",verify)
    result=workflow_cli.run_ship_workflow(str(tmp_path),plan_path="scope.md",skip_verify=True,dry_run=True)
    assert not result["passed"] and visits==["scope.md","scope.md"]
    assert "changed" in result["error"]


def test_delivery_projection_positive_solo_and_ship_envelopes(tmp_path: Path, monkeypatch) -> None:
    """Positive: solo_runner.get_status exposes delivery_state and run_ship_workflow emits ship state_envelope."""
    from tools.orchestration import solo_runner, workflow_cli
    from tools.orchestration.plan_review_auditor import CallerCompatibilityDTO, sign_and_write_review_receipt

    red_file = tmp_path / "reports" / "tdd_red_receipt.json"
    red_file.parent.mkdir(parents=True, exist_ok=True)
    red_file.write_text(json.dumps({"status": "CERTIFIED_RED", "passed": True}), encoding="utf-8")

    solo_status = solo_runner.get_status(receipt_path=str(red_file), repo_root=str(tmp_path))
    assert solo_status["red_receipt_exists"] is True
    assert solo_status["receipt_file"] == str(red_file)
    assert solo_status["red_details"]["status"] == "CERTIFIED_RED"
    assert solo_status["delivery_state"]["current_phase"] == "CERTIFIED_RED"
    assert solo_status["delivery_state"]["state_envelope"]["machine"] == "solo_delivery"
    assert solo_status["delivery_state"]["state_envelope"]["current_state"] == "CERTIFIED_RED"

    sign_and_write_review_receipt(
        receipt_path=str(tmp_path / "reports" / "code_review_receipt.json"),
        repo_root=str(tmp_path),
        verdict="APPROVED",
        passed=True,
        target_scope="uncommitted",
        files_changed=0,
        must_fix_count=0,
        should_fix_count=0,
        nice_to_have_count=0,
        plan_reconciliation=None,
        solo_provenance=None,
        caller_compatibility=CallerCompatibilityDTO((), (), (), (), True),
    )
    _simulate_complete_dod(monkeypatch)
    ship_res = workflow_cli.run_ship_workflow(
        repo_root=str(tmp_path),
        review_receipt_path="reports/code_review_receipt.json",
    )
    assert ship_res["passed"] is True
    assert ship_res["verify_summary"]["status"] == workflow_cli.ShipDodStatus.VERIFIED.value
    assert ship_res["state_envelope"]["machine"] == "ship_workflow"
    assert ship_res["state_envelope"]["current_state"] == "shipped"
    assert ship_res["state_envelope"]["terminal"] is True
    assert ship_res["state_envelope"]["blocked_reason"] is None


def test_delivery_projection_negative_blocked_ship_envelope(tmp_path: Path, monkeypatch) -> None:
    """Negative: Blocked review gate and failed DoD gate emit non-terminal ship state_envelope with blocked_reason."""
    from tools.core import verify_all
    from tools.orchestration import workflow_cli
    from tools.orchestration.plan_review_auditor import CallerCompatibilityDTO, sign_and_write_review_receipt

    blocked_review = workflow_cli.run_ship_workflow(repo_root=str(tmp_path), skip_verify=True)
    assert blocked_review["passed"] is False
    assert blocked_review["state_envelope"]["machine"] == "ship_workflow"
    assert blocked_review["state_envelope"]["current_state"] == "review_gate"
    assert blocked_review["state_envelope"]["terminal"] is False
    assert blocked_review["state_envelope"]["blocked_reason"] is not None

    (tmp_path / "reports").mkdir(parents=True, exist_ok=True)
    sign_and_write_review_receipt(
        receipt_path=str(tmp_path / "reports" / "code_review_receipt.json"),
        repo_root=str(tmp_path),
        verdict="APPROVED",
        passed=True,
        target_scope="uncommitted",
        files_changed=0,
        must_fix_count=0,
        should_fix_count=0,
        nice_to_have_count=0,
        plan_reconciliation=None,
        solo_provenance=None,
        caller_compatibility=CallerCompatibilityDTO((), (), (), (), True),
    )
    monkeypatch.setattr(
        verify_all,
        "run_all_gates_detailed",
        lambda **kwargs: (1, {"all_passed": False, "verification_completeness": "PARTIAL", "summary": {"skipped": 0}}),
    )
    failed_dod = workflow_cli.run_ship_workflow(
        repo_root=str(tmp_path),
        review_receipt_path="reports/code_review_receipt.json",
    )
    assert failed_dod["passed"] is False
    assert failed_dod["verify_summary"]["status"] == workflow_cli.ShipDodStatus.FAILED.value
    assert failed_dod["state_envelope"]["current_state"] == "dod_gate"
    assert failed_dod["state_envelope"]["blocked_reason"] is not None


def test_delivery_projection_boundary_dod_status_enum_and_legacy_get_status(tmp_path: Path) -> None:
    """Boundary: ShipDodStatus enum matches legacy string values and solo_runner.get_status preserves 1-arg signature."""
    from tools.orchestration import solo_runner, workflow_cli

    assert workflow_cli.ShipDodStatus.SKIPPED == "SKIPPED"
    assert workflow_cli.ShipDodStatus.PARTIAL == "PARTIAL"
    assert workflow_cli.ShipDodStatus.VERIFIED_REUSED == "VERIFIED_REUSED"

    missing_receipt = tmp_path / "reports" / "missing_red.json"
    legacy_status = solo_runner.get_status(str(missing_receipt))
    assert legacy_status["red_receipt_exists"] is False
    assert legacy_status["red_details"] is None
    assert "delivery_state" in legacy_status
    assert legacy_status["delivery_state"]["state_envelope"]["machine"] == "solo_delivery"


def test_delivery_projection_cli_delivery_status_subcommand(tmp_path: Path, capsys) -> None:
    """CLI/Resilience: workflow_cli.py delivery-status --repo-root <dir> --json projects full delivery envelope."""
    from tools.orchestration import workflow_cli

    (tmp_path / "reports" / "solo_receipts").mkdir(parents=True, exist_ok=True)
    (tmp_path / "reports" / "solo_receipts" / "M5_red.json").write_text(
        json.dumps({"status": "CERTIFIED_RED", "passed": True, "milestone_id": "M5"}),
        encoding="utf-8",
    )
    rc = workflow_cli.main(["delivery-status", "--repo-root", str(tmp_path), "--milestone", "M5", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["workflow"] == "delivery-status"
    assert payload["passed"] is True
    assert payload["current_phase"] == "CERTIFIED_RED"
    assert payload["milestone_id"] == "M5"
    assert payload["state_envelope"]["machine"] == "solo_delivery"


def test_positive_workflow_slice_function_boundaries():
    import ast
    from pathlib import Path

    source = Path(__file__).resolve().parents[2] / "tools/orchestration/workflow_cli.py"
    tree = ast.parse(source.read_text("utf8"))
    spans = {n.name: n.end_lineno - n.lineno + 1 for n in tree.body if isinstance(n, ast.FunctionDef)}
    for name in ["run_ship_workflow","run_manual_workflow","_dispatch_parsed"]:
        assert spans[name] <= 100, (name, spans[name])


def test_workflow_slice_positive_negative_boundary_cli_resilience(monkeypatch, capsys):
    from argparse import Namespace
    from unittest.mock import Mock
    from tools.orchestration import workflow_cli as cli

    assert cli.main([]) == 1
    assert "usage:" in capsys.readouterr().out
    assert cli._dispatch_parsed(Namespace(subcommand="unknown")) == 1
    for command, options, expected in [
        ("debug", ["--no-cache"], {"query_cache": False}),
        ("manual", ["--mode", "full"], {"mode": "full"}),
        ("ship", ["--dry-run", "--require-approval", "--approver", "qa", "--approval-reason", "ok"],
         {"dry_run": True, "require_approval": True, "approver": "qa", "approval_reason": "ok"}),
        ("teamwork", ["--shard-count", "3"], {"shard_count": 3}),
    ]:
        result = {"workflow": command, "passed": command != "ship"}
        run = Mock(return_value=result)
        monkeypatch.setattr(cli, f"run_{command}_workflow", run)
        assert cli.main([command, "--json", *options]) == int(command == "ship")
        assert json.loads(capsys.readouterr().out) == result
        assert run.call_count == 1
        assert expected.items() <= run.call_args.kwargs.items()


def test_workflow_slice_manual_validation(tmp_path):
    from tools.orchestration.workflow_cli import run_manual_workflow

    for mode in ("green", "full", "mutation", "audit", "red"):
        failure = run_manual_workflow(str(tmp_path), mode=mode)
        assert failure["passed"] is False
        assert failure["mode"] == mode
        assert failure["error"]
    for options in ({"spec_path": "missing"}, {"target_path": "missing"}, {"openapi_path": "missing", "spec_path": "missing"}):
        failure = run_manual_workflow(str(tmp_path), **options)
        assert failure["passed"] is False
        assert "missing" in failure["error"]


def test_workflow_slice_review_counts_and_defaults(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from tools.orchestration import workflow_cli as cli, plan_review_auditor as auditor

    verdict = Mock(return_value=("APPROVED_WITH_NOTES", True, []))
    sign = Mock(return_value=SimpleNamespace(receipt_hmac="signed"))
    monkeypatch.setattr(auditor, "compute_review_verdict", verdict)
    monkeypatch.setattr(auditor, "sign_and_write_review_receipt", sign)
    audit = SimpleNamespace(passed=False, findings=[{"severity": s} for s in ("Must fix", "Should fix", "Nice to have")])
    result = cli._record_manual_review(audit, str(tmp_path), ["one", "two"])
    assert result["passed"] is False
    assert verdict.call_args.kwargs["strict"] is False
    args = sign.call_args.kwargs
    assert args["files_changed"] == 3
    assert args["passed"] is False
    assert args["caller_compatibility"].passed is True
    assert (args["must_fix_count"], args["should_fix_count"], args["nice_to_have_count"]) == (1, 1, 1)
    partial = cli._manual_lookup(str(tmp_path), "audit", ["one"], [], ["invalid"], [])
    assert partial["status"] == "CHECKLIST_PARTIAL_MATCH"
    assert cli._execute_manual_phases({}, "audit", None, [], str(tmp_path), "M1", None, False, 80) is True
    from inspect import signature
    for key in ("strict_semantic", "strict_solo", "enforce_brd_score", "run_review"):
        assert signature(cli.run_manual_workflow).parameters[key].default is False
    assert cli.run_manual_workflow(str(tmp_path))["repo_root"] == str(tmp_path)
