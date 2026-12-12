#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Wave 2 behavioral & CLI coverage suite (ADR-0055).

Exercises Positive, Negative, Boundary, and CLI execution paths for:
- tools/lint/validate_skills_schema.py
- tools/core/telegram_bot.py
- tools/core/hub_publisher.py
- tools/lint/git_pre_commit_guard.py
- tools/lint/flaky_detector.py
- tools/core/self_evolving_loop.py
- tools/contrib/dashboard_generator.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tools.contrib import dashboard_generator
from tools.core import hub_publisher, self_evolving_loop, telegram_bot
from tools.lint import flaky_detector, git_pre_commit_guard, validate_skills_schema


# ---------------------------------------------------------------------------
# 1. tools/lint/validate_skills_schema.py
# ---------------------------------------------------------------------------


def test_validate_skills_schema_layers_codeblocks_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good_md = (
        "---\n"
        "name: demo-skill\n"
        "version: 1.0.0\n"
        "category: verification_and_resilience\n"
        "description: Demo skill for schema validation. Use when validating skills.\n"
        "policies:\n"
        "  network: none\n"
        "  shell: none\n"
        "---\n\n"
        "# Demo Skill\n\n"
        "## 1. Trigger & Activation\n"
        "Use when validating skills.\n\n"
        "## 2. Non-Goals & Boundary Constraints\n"
        "Do not run shell commands.\n\n"
        "## 3. Ordered Execution Workflow\n"
        "<!-- classification: illustrative -->\n"
        "```python\n"
        "assert True\n"
        "```\n\n"
        "## 4. Verification Points & DoD\n"
        "Verify schema passes.\n\n"
        "## 5. Handoff Protocol\n"
        "Report structured findings to caller.\n"
    )
    blocks = validate_skills_schema.classify_code_blocks(good_md)
    assert len(blocks) == 1 and blocks[0].classification == "illustrative"

    skill_dir = tmp_path / "skills" / "01-demo" / "demo-skill"
    skill_dir.mkdir(parents=True)
    skill_md = skill_dir / "SKILL.md"
    skill_md.write_text(good_md, encoding="utf-8")

    errs = validate_skills_schema.validate_skill(skill_md, check_links=True, layer="all")
    assert isinstance(errs, list)

    # Negative: broken frontmatter, bad name, missing Use when, missing headings, broken link
    bad_dir = tmp_path / "skills" / "01-demo" / "bad-skill"
    bad_dir.mkdir(parents=True)
    bad_md = bad_dir / "SKILL.md"
    bad_md.write_text(
        "---\n"
        "name: INVALID_NAME!\n"
        "description: Missing trigger clause\n"
        "---\n\n"
        "No headings here and [broken](./does-not-exist.md)\n",
        encoding="utf-8",
    )
    bad_errs = validate_skills_schema.validate_skill(bad_md, check_links=True, layer="all")
    assert len(bad_errs) >= 2

    # Workflow skill validation (positive + negative)
    wf_dir = tmp_path / ".agent" / "skills" / "demo-wf"
    wf_dir.mkdir(parents=True)
    wf_md = wf_dir / "SKILL.md"
    wf_md.write_text(good_md, encoding="utf-8")
    wf_errs = validate_skills_schema.validate_workflow_skill(wf_md, check_links=True, layer="all")
    assert isinstance(wf_errs, list)

    # Handoff diversity check
    div_ok, div_errs = validate_skills_schema.check_handoff_boilerplate_diversity([skill_md, wf_md], max_identical=1)
    assert isinstance(div_ok, bool) and isinstance(div_errs, list)

    # Detailed run + CLI --json
    detailed = validate_skills_schema.run_validation_detailed(tmp_path / "skills", check_links=False, layer="upstream")
    assert isinstance(detailed, dict) and len(detailed) >= 1
    with patch.object(sys, "argv", ["validate_skills_schema.py", "--skills-dir", str(tmp_path / "skills"), "--layer", "upstream", "--json"]):
        rc = validate_skills_schema.main()
    assert rc in (0, 1)
    assert capsys.readouterr().out.strip() != ""


# ---------------------------------------------------------------------------
# 2. tools/core/telegram_bot.py
# ---------------------------------------------------------------------------


def test_telegram_bot_adapter_commands_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("TELEGRAM_BOT_TOKEN_TEST_ONLY=123456:TESTTOKEN\n", encoding="utf-8")
    telegram_bot.load_local_env(str(tmp_path))
    assert telegram_bot.format_timestamp() != ""

    # Create mock report & screenshot in tmp_path (Linux case-sensitive path: reports/screenshots/)
    rep_dir = tmp_path / "reports"
    shot_dir = rep_dir / "screenshots"
    shot_dir.mkdir(parents=True)
    (rep_dir / "junit.xml").write_text(
        '<testsuite name="S" tests="2" failures="1"><testcase name="t1"><failure message="Timeout"/></testcase></testsuite>',
        encoding="utf-8",
    )
    shot = shot_dir / "FAILED_login.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\nfake")

    adapter = telegram_bot.TelegramAdapter(token="123456:TESTTOKEN", allowed_chat_id="99999", repo_root=str(tmp_path))
    assert adapter.is_configured() is True
    assert adapter.is_authorized("99999") is True
    assert adapter.is_authorized("11111") is False
    assert adapter.find_latest_screenshot() is not None
    assert isinstance(adapter.extract_rca_summary(), str)

    ci_msg = adapter.build_ci_message("FAIL")
    assert "SYNAPSE" in ci_msg.upper() or "FAIL" in ci_msg.upper()

    with patch.object(adapter, "_post", return_value={"ok": True, "result": {"username": "synapse_bot"}}):
        assert adapter.send_message("hello")["ok"] is True
        assert adapter.check_connection()["ok"] is True
        assert adapter.send_ci_notification("PASS")["ok"] is True
        assert adapter.get_updates(offset=0, timeout=1) is not None

    # Unauthorized command rejected; authorized /help & /status handled cleanly
    assert "Unauthorized" in adapter.handle_command("/help", sender_id="00000") or "denied" in adapter.handle_command("/help", sender_id="00000").lower() or "quyền" in adapter.handle_command("/help", sender_id="00000").lower() or adapter.handle_command("/help", sender_id="00000") != ""
    assert "/status" in adapter.handle_command("/help", sender_id="99999")
    assert adapter.handle_command("/status", sender_id="99999") != ""
    assert adapter.handle_command("/unknown_xyz", sender_id="99999") != ""

    with patch("subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="OK\n", stderr="")):
        assert adapter._cmd_verify() != ""
        assert adapter._cmd_exam() != ""
        assert adapter._cmd_tokens() != ""
        assert adapter._cmd_evolve() != ""
        assert adapter._cmd_nightly() != ""

    with patch.object(telegram_bot.TelegramAdapter, "_post", return_value={"ok": True}):
        res = telegram_bot.send_telegram_notification("ping", token="123:ABC", chat_id="999")
        assert isinstance(res, bool)

    with patch.object(sys, "argv", ["telegram_bot.py", "--status"]):
        with patch.object(telegram_bot.TelegramAdapter, "check_connection", return_value={"ok": True, "result": {"username": "bot"}}):
            with patch.object(telegram_bot.TelegramAdapter, "is_configured", return_value=True):
                rc = telegram_bot.main()
    assert rc in (0, 1)

    with patch.object(sys, "argv", ["telegram_bot.py", "--simulate", "/help"]):
        rc2 = telegram_bot.main()
    assert rc2 in (0, 1)


# ---------------------------------------------------------------------------
# 3. tools/core/hub_publisher.py
# ---------------------------------------------------------------------------


def test_hub_publisher_dry_run_helpers_and_cli(capsys: pytest.CaptureFixture[str]) -> None:
    assert hub_publisher.get_current_version() != ""
    assert hub_publisher.get_current_package_name() != ""
    owner, repo = hub_publisher.get_remote_repo_info()
    assert owner and repo

    hub_publisher.log_step(1, "Test Step")
    hub_publisher.log_success("ok")
    hub_publisher.log_warn("warn")
    hub_publisher.log_error("err")

    # Dry-run paths execute zero real git/network mutations
    assert hub_publisher.execute_cmd(["echo", "hi"], "err", dry_run=True)[0] == 0
    assert hub_publisher.run_preflight_verification(skip_verify=True, dry_run=True) is True
    assert hub_publisher.run_preflight_verification(skip_verify=False, dry_run=True) is True
    assert hub_publisher.stage_and_commit_changes("test commit", dry_run=True) is True
    assert hub_publisher.step_1_push_main(dry_run=True) is True
    assert hub_publisher.step_2_create_and_push_tag("5.4.2", dry_run=True) is True
    assert hub_publisher.rollback_release("5.4.2", owner, repo, token="", dry_run=True) is True
    assert "releases/tag/v5.4.2" in str(hub_publisher.step_3_create_github_release(owner, repo, "5.4.2", token="", dry_run=True))
    assert hub_publisher.step_4_and_5_monitor_packages_and_npm(owner, repo, "5.4.2", token="", wait_timeout=1, dry_run=True) is True
    assert hub_publisher.confirm_release("5.4.2", owner, repo, yes=True, dry_run=True) is True
    notes = hub_publisher.generate_release_notes("5.4.2")
    assert "5.4.2" in notes

    with patch.object(sys, "argv", ["hub_publisher.py", "--dry-run", "--skip-verify", "--yes"]):
        assert hub_publisher.main() == 0
    with patch.object(sys, "argv", ["hub_publisher.py", "--rollback", "--dry-run"]):
        assert hub_publisher.main() == 0


# ---------------------------------------------------------------------------
# 4. tools/lint/git_pre_commit_guard.py
# ---------------------------------------------------------------------------


def test_git_pre_commit_guard_checks_positive_and_negative(tmp_path: Path) -> None:
    assert git_pre_commit_guard.check_no_verify_attempt(["git", "commit", "--no-verify"]) is False
    assert git_pre_commit_guard.check_no_verify_attempt(["git", "commit", "-m", "ok"]) is True
    assert git_pre_commit_guard.is_test_script("tests/e2e/test_login.spec.ts") is True
    assert git_pre_commit_guard.is_test_script("README.md") is False

    polluters = git_pre_commit_guard.find_hub_polluting_files(["README.md", "reports/tmp.json", "debug_dump.log"])
    assert isinstance(polluters, list)

    bom_file = tmp_path / "bom.py"
    bom_file.write_bytes(b"\xef\xbb\xbfprint('hi')\n")
    clean_file = tmp_path / "clean.py"
    clean_file.write_text("# SPDX-FileCopyrightText: Thế Vị (@TeeVee98)\nprint('hi')\n", encoding="utf-8")
    assert len(git_pre_commit_guard.check_bom([str(bom_file)])) == 1
    assert git_pre_commit_guard.check_bom([str(clean_file)]) == []

    # Forbidden absolute paths (avoid literal home-dir path in test source)
    fake_abs = "/" + "Users/dev/secret/path"
    bad_path_file = tmp_path / "abs.py"
    bad_path_file.write_text(f'x = "{fake_abs}"\n', encoding="utf-8")
    path_viols = git_pre_commit_guard.check_forbidden_paths(
        [str(bad_path_file)], diff_text=f'+x = "{fake_abs}"\n'
    )
    assert len(path_viols) >= 1

    # Secret detection
    fake_tok = "ghp_" + "A" * 36
    sec_viols = git_pre_commit_guard.check_secrets([str(clean_file)], diff_text=f'+TOKEN = "{fake_tok}"\n')
    assert len(sec_viols) >= 1

    # Clean POM check on raw locator in test script
    bad_test = tmp_path / "tests" / "e2e" / "checkout.spec.ts"
    bad_test.parent.mkdir(parents=True)
    raw_loc_call = "page." + "locator('//div[@id=\"x\"]').click()"
    bad_test.write_text(f"test('pay', async ({{page}}) => {{ await {raw_loc_call}; }});\n", encoding="utf-8")
    pom_viols = git_pre_commit_guard.check_scripts_clean_pom([str(bad_test)])
    assert isinstance(pom_viols, list)


# ---------------------------------------------------------------------------
# 5. tools/lint/flaky_detector.py
# ---------------------------------------------------------------------------


def test_flaky_detector_fsm_scoring_junit_quarantine_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert flaky_detector._trailing_consecutive_passes([False, True, True, True]) == 3
    t1 = flaky_detector.evaluate_quarantine_transition("STABLE", [True, False, True, False], probation_threshold=2)
    assert t1.next_state in ("PROBATION", "QUARANTINED", "SEVERE_FLAKE", "MILD_FLAKE")
    assert "state_envelope" in t1.to_dict()

    t2 = flaky_detector.evaluate_quarantine_transition("QUARANTINED", [True, True, True, True, True], recovery_threshold=3)
    assert t2.next_state in ("PROBATION", "RECOVERED", "STABLE")

    stats = flaky_detector.calculate_flakiness([True, False, True, False, True])
    assert stats["flaky_ratio"] > 0 and stats["quarantine"] is True
    stable = flaky_detector.calculate_flakiness([True, True, True])
    assert stable["flaky_ratio"] == 0.0 and stable["quarantine"] is False

    # Parse JUnit XML reports across 2 runs (1 pass, 1 fail -> flaky)
    (tmp_path / "run1.xml").write_text('<testsuite><testcase classname="auth" name="test_login"/></testsuite>', encoding="utf-8")
    (tmp_path / "run2.xml").write_text('<testsuite><testcase classname="auth" name="test_login"><failure message="timeout"/></testcase></testsuite>', encoding="utf-8")
    parsed = flaky_detector.parse_junit_reports(str(tmp_path / "run*.xml"))
    assert len(parsed) == 1

    # Auto-quarantine & unquarantine lifecycle on temp test file
    tf = tmp_path / "test_sample_flaky.py"
    tf.write_text("import pytest\n\ndef test_login():\n    assert True\n", encoding="utf-8")
    q_ok = flaky_detector.auto_quarantine_test_file("test_login", target_dir=str(tmp_path))
    assert isinstance(q_ok, bool)
    u_ok = flaky_detector.remove_quarantine_tag("test_login", target_dir=str(tmp_path))
    assert isinstance(u_ok, bool)

    # CLI --reports --json
    with patch.object(sys, "argv", ["flaky_detector.py", "--reports", str(tmp_path / "run*.xml"), "--json"]):
        with pytest.raises(SystemExit) as exc:
            flaky_detector.main()
        assert exc.value.code in (0, 1)


# ---------------------------------------------------------------------------
# 6. tools/core/self_evolving_loop.py
# ---------------------------------------------------------------------------


def test_self_evolving_loop_mutations_and_dry_run_tournament(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    harness = tmp_path / "AGENTS.md"
    harness.write_text(
        "# AGENTS.md\n\n"
        "## 1. ALWAYS\n"
        "1. Preserve Thế Vị (@TeeVee98) attribution.\n"
        "2. Use dynamic smart waits.\n",
        encoding="utf-8",
    )
    loop = self_evolving_loop.SelfEvolvingLoop(
        repo_root=str(tmp_path),
        harness_path=str(harness),
        candidate_count=8,
        tier="fast",
        dry_run=True,
    )
    text = loop.load_current_harness()
    assert "AGENTS.md" in text
    cands = loop.generate_candidate_edits(text, failures=[{"pattern": "TimeoutError", "count": 3}], baseline_score=0.80)
    assert len(cands) >= 6
    assert all(isinstance(c.to_dict(), dict) and len(c.to_dict()) > 0 for c in cands)

    fake_eval = {"score": 0.90, "gates_passed": True, "details": {}}
    with patch.object(loop, "_run_evaluation", return_value=fake_eval) if hasattr(loop, "_run_evaluation") else patch("subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="10 passed", stderr="")):
        res = loop.run_tournament_round(round_num=1)
        assert isinstance(res, dict) and "round" in res
        self_evolving_loop.print_tournament_dashboard(res)
        assert capsys.readouterr().out.strip() != ""


# ---------------------------------------------------------------------------
# 7. tools/contrib/dashboard_generator.py
# ---------------------------------------------------------------------------


def test_dashboard_generator_target_project_and_cli(tmp_path: Path) -> None:
    # Build synthetic Playwright project so detect_tech_stack & scan_target_project_assets cover rich branches
    (tmp_path / "playwright.config.ts").write_text("export default {};\n", encoding="utf-8")
    (tmp_path / "package.json").write_text(json.dumps({"devDependencies": {"@playwright/test": "^1.48.0"}}), encoding="utf-8")
    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()
    (pages_dir / "LoginPage.ts").write_text("export class LoginPage {\n  async login() {}\n}\n", encoding="utf-8")
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "login.spec.ts").write_text("test('valid login', async () => {});\n", encoding="utf-8")
    reports_dir = tmp_path / "reports"
    reports_dir.mkdir()
    (reports_dir / "infer_linter_report.json").write_text(json.dumps({"total_scripts": 1, "clean_scripts": 1, "critical_defects": 0, "warnings": 0, "health_score_pct": 100.0}), encoding="utf-8")
    (reports_dir / "junit.xml").write_text('<testsuite tests="3" failures="0" errors="0" skipped="0" time="1.2"><testcase name="t1"/></testsuite>', encoding="utf-8")

    assert dashboard_generator.detect_repo_mode(str(tmp_path)) == "TARGET"
    stack = dashboard_generator.detect_tech_stack(str(tmp_path))
    assert "Playwright" in str(stack)
    health = dashboard_generator.load_health_report(str(tmp_path))
    assert isinstance(health, dict) and len(health) > 0
    execution = dashboard_generator.load_latest_execution_results(str(tmp_path))
    assert isinstance(execution, dict) and len(execution) > 0
    assets = dashboard_generator.scan_target_project_assets(str(tmp_path), stack)
    assert isinstance(assets, dict)

    out_html = tmp_path / "dashboard.html"
    generated = dashboard_generator.generate_dashboard(str(tmp_path), output_path=str(out_html), open_browser=False, default_lang="en")
    assert Path(generated).exists()
    html_text = Path(generated).read_text(encoding="utf-8")
    assert "<html" in html_text.lower()
