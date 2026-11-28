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

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_CLI = REPO_ROOT / "tools" / "orchestration" / "workflow_cli.py"


def test_workflow_cli_positive(tmp_path: Path) -> None:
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
    (ship_repo / "reports" / "code_review_receipt.json").write_text(
        json.dumps({"verdict": "APPROVED", "passed": True, "must_fix_count": 0}),
        encoding="utf-8",
    )
    ephemeral_plan = ship_repo / ".synapse" / "plans" / "demo-upgrade.md"
    ephemeral_plan.write_text(
        "# Standard Plan: Demo Upgrade\n\n## 1. Affected Files & Blast Radius\n- `app.py`\n\n## 3. Atomic Milestones\n- **Node ID:** `M1`\n- **Write Set:** `['app.py']`\n",
        encoding="utf-8",
    )
    ship_res = run_ship_workflow(
        repo_root=str(ship_repo),
        plan_path=".synapse/plans/demo-upgrade.md",
        review_receipt_path="reports/code_review_receipt.json",
        skip_verify=True,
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


def test_workflow_cli_boundary_and_dry_run(tmp_path: Path) -> None:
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

    cwd_dbg = run_debug_workflow(target_dir="", error_signature="")
    assert cwd_dbg["target_dir"] == str(Path(".").resolve())

    dry_repo = tmp_path / "dry_ship"
    (dry_repo / "reports").mkdir(parents=True)
    (dry_repo / ".synapse" / "plans").mkdir(parents=True)
    dry_plan = dry_repo / ".synapse" / "plans" / "dry-plan.md"
    dry_plan.write_text(
        "# Standard Plan: Dry Plan\n\n## 3. Atomic Milestones\n- **Node ID:** `M1`\n- **Write Set:** `['a.py']`\n",
        encoding="utf-8",
    )
    (dry_repo / "reports" / "code_review_receipt.json").write_text(
        json.dumps({"verdict": "APPROVED", "passed": True, "must_fix_count": 0}),
        encoding="utf-8",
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
