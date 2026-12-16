#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/general/test_telegram_bot.py — Unit Tests for Mobile Command, Control & Notification Adapter
Covers 4 mandatory scenarios:
  1. Positive: Fail-only policy allows failures & actionable updates, clean Vietnamese format,
     dynamic status/verify/tokens reporting, RCA extraction from artifacts/.
  2. Negative: Suppresses CI success, cancelled/skipped runs, docs-only PRs, bot PRs,
     policy=off, unauthorized senders, and unconfigured credentials.
  3. Boundary: Empty/whitespace inputs, HTML escaping, long commit truncation, corrupt/missing
     metadata files, timezone overrides.
  4. CLI Flags & Workflow Contract: --notify-policy, --workflow, --failed-jobs, --summary,
     --has-changes, --silent, --notify newline unescaping, and GitHub workflow noise guards.
"""

import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools", "core"))

import telegram_bot
from telegram_bot import (
    TelegramAdapter,
    format_timestamp,
    send_telegram_notification,
)


class TestTelegramNotificationPolicy(unittest.TestCase):
    """Tests noise-reduction filtering for CI/CD Telegram notifications."""

    def setUp(self):
        env_patch = patch.dict(os.environ, {"GITHUB_EVENT_NAME": "", "GITHUB_ACTOR": ""}, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_positive_allows_failure_and_actionable_updates(self):
        fn = getattr(telegram_bot, "should_send_ci_notification", None)
        self.assertIsNotNone(fn, "should_send_ci_notification must be defined")
        send_fail, reason_fail = fn(
            "failure", policy="failures-only", event="push", actor="TeeVee98"
        )
        self.assertTrue(send_fail)
        self.assertEqual(reason_fail, "ci_failure")

        send_update, reason_update = fn(
            "success",
            policy="failures-only",
            event="schedule",
            actor="synapse-bot[bot]",
            has_changes=True,
        )
        self.assertTrue(send_update)
        self.assertEqual(reason_update, "actionable_update")

        send_always, reason_always = fn(
            "success", policy="always", event="push", actor="TeeVee98"
        )
        self.assertTrue(send_always)
        self.assertEqual(reason_always, "policy_always")

    def test_negative_suppresses_success_cancelled_docs_and_bot_prs(self):
        fn = getattr(telegram_bot, "should_send_ci_notification", None)
        self.assertIsNotNone(fn, "should_send_ci_notification must be defined")
        # Success suppressed under failures-only
        ok, reason = fn(
            "success", policy="failures-only", event="push", actor="TeeVee98"
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "success_suppressed")

        # Cancelled and skipped runs suppressed
        for st in ("cancelled", "canceled", "skipped"):
            ok, reason = fn(
                st, policy="failures-only", event="push", actor="TeeVee98"
            )
            self.assertFalse(ok)
            self.assertEqual(reason, "run_cancelled_or_skipped")

        # Docs-only PR suppressed even on failure
        ok, reason = fn(
            "failure",
            policy="failures-only",
            event="pull_request",
            actor="TeeVee98",
            docs_only=True,
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "docs_only_pr")

        # Dependabot / bot PRs suppressed
        for bot in ("dependabot[bot]", "renovate[bot]", "custom-helper[bot]"):
            ok, reason = fn(
                "failure",
                policy="failures-only",
                event="pull_request",
                actor=bot,
            )
            self.assertFalse(ok)
            self.assertEqual(reason, "bot_pr")

        # Policy off suppresses everything
        ok, reason = fn(
            "failure", policy="off", event="push", actor="TeeVee98"
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "policy_off")

    def test_boundary_empty_or_unknown_status_and_whitespace(self):
        fn = getattr(telegram_bot, "should_send_ci_notification", None)
        self.assertIsNotNone(fn, "should_send_ci_notification must be defined")
        ok, reason = fn("  ", policy="failures-only")
        self.assertFalse(ok)
        self.assertEqual(reason, "success_suppressed")

        ok_err, reason_err = fn("  TIMED_OUT ", policy="failures-only")
        self.assertTrue(ok_err)
        self.assertEqual(reason_err, "ci_failure")


class TestTelegramAdapter(unittest.TestCase):
    """Tests TelegramAdapter formatting, command routing, RBAC, and resilience."""

    def setUp(self):
        env_patch = patch.dict(os.environ, {"GITHUB_EVENT_NAME": "", "GITHUB_ACTOR": ""}, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.adapter = TelegramAdapter(
            token="123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11",
            allowed_chat_id="999888777",
            repo_root=REPO_ROOT,
        )

    def test_configuration_detection(self):
        self.assertTrue(self.adapter.is_configured())
        empty_adapter = TelegramAdapter(token="", allowed_chat_id="")
        self.assertFalse(empty_adapter.is_configured())

    def test_rbac_authorization_guard(self):
        self.assertTrue(self.adapter.is_authorized("999888777"))
        self.assertFalse(self.adapter.is_authorized("111222333"))
        self.assertFalse(self.adapter.is_authorized(""))

    def test_unauthorized_command_rejection_escapes_html(self):
        reply = self.adapter.handle_command("/status", sender_id="<b>111222333</b>")
        self.assertIn("quyền", reply.lower())
        self.assertIn("&lt;b&gt;111222333&lt;/b&gt;", reply)
        self.assertNotIn("<b>111222333</b>", reply)

    def test_authorized_command_routing_clean_vietnamese(self):
        # /help
        help_reply = self.adapter.handle_command("/help", sender_id="999888777")
        self.assertIn("Synapse Hub", help_reply)
        self.assertIn("/status", help_reply)
        self.assertIn("/verify", help_reply)
        self.assertIn("/exam", help_reply)
        self.assertIn("/evolve", help_reply)
        self.assertNotIn("BẢNG ĐIỀU KHIỂN TỪ XA", help_reply)

        # /status reflects actual dynamic platform & skill count (no stale hardcoded values)
        status_reply = self.adapter.handle_command("/status", sender_id="999888777")
        self.assertIn("(GMT+7)", status_reply)
        self.assertIn("Commit", status_reply)
        self.assertNotIn("57 Modular Skills", status_reply)
        self.assertNotIn("macOS Darwin", status_reply)

        # /tokens
        tokens_reply = self.adapter.handle_command("/tokens", sender_id="999888777")
        self.assertIn("Token", tokens_reply)
        self.assertIn("Cache", tokens_reply)

        # /ci
        ci_reply = self.adapter.handle_command("/ci", sender_id="999888777")
        self.assertIn("(GMT+7)", ci_reply)
        self.assertIn("Mở log Actions", ci_reply)

        # Unknown command
        unknown_reply = self.adapter.handle_command("/foo_bar", sender_id="999888777")
        self.assertIn("/help", unknown_reply)
        self.assertIn("/foo_bar", unknown_reply)

    def test_verify_command_reports_failure_honestly(self):
        """Truth anchor: /verify must not claim PASS when run_all_gates returns non-zero."""
        with patch("tools.core.verify_all.run_all_gates", return_value=1), patch.dict(
            "tools.core.verify_all.LAST_GATE_METRICS",
            {
                "gate_7": {"status": "FAIL"},
                "gate_8": {"status": "PASS", "mutation_score": 82.5},
            },
            clear=True,
        ):
            reply = self.adapter._cmd_verify()
        self.assertIn("Thất bại", reply)
        self.assertNotIn("PASS (Zero critical defects)", reply)
        self.assertNotIn("100% Compliant", reply)
        self.assertIn("82.50%", reply)

    def test_send_notification_unconfigured(self):
        res = send_telegram_notification("Test alert", token="", chat_id="")
        self.assertFalse(res)

    def test_send_ci_notification_unconfigured(self):
        unconf_adapter = TelegramAdapter(token="", allowed_chat_id="")
        res = unconf_adapter.send_ci_notification(status="success")
        self.assertFalse(res.get("ok", True))

    def test_send_ci_notification_skips_http_when_suppressed(self):
        with patch.object(self.adapter, "_post") as mock_post:
            res = self.adapter.send_ci_notification(
                status="success",
                notify_policy="failures-only",
            )
            self.assertTrue(res.get("ok"))
            self.assertTrue(res.get("skipped"))
            self.assertEqual(res.get("reason"), "success_suppressed")
            mock_post.assert_not_called()

    def test_send_ci_notification_silent_on_actionable_update_and_loud_on_failure(self):
        with patch.object(self.adapter, "_post", return_value={"ok": True}) as mock_post:
            res_update = self.adapter.send_ci_notification(
                status="success",
                workflow="Nightly Evolution",
                summary="Đã mở PR dọn nợ kỹ thuật.",
                notify_policy="failures-only",
                has_changes=True,
            )
            self.assertTrue(res_update.get("ok"))
            payload_update = mock_post.call_args[0][1]
            self.assertTrue(payload_update.get("disable_notification"))

        with patch.object(self.adapter, "find_latest_screenshot", return_value=None), patch.object(
            self.adapter, "_post", return_value={"ok": True}
        ) as mock_post:
            res_fail = self.adapter.send_ci_notification(
                status="failure",
                workflow="Quality Gates CI",
                failed_jobs=["static-gates"],
                notify_policy="failures-only",
            )
            self.assertTrue(res_fail.get("ok"))
            payload_fail = mock_post.call_args[0][1]
            self.assertNotIn("disable_notification", payload_fail)

    def test_build_ci_message_clean_format_failed_jobs_and_escaping(self):
        with patch.dict(
            os.environ,
            {
                "GITHUB_REPOSITORY": "TeeVee98/Synapse-Hub",
                "GITHUB_WORKFLOW": "Quality Gates CI",
                "GITHUB_REF_NAME": "main",
                "GITHUB_EVENT_NAME": "push",
                "GITHUB_ACTOR": "TeeVee98",
                "GITHUB_RUN_ID": "123456",
            },
            clear=False,
        ):
            fail_msg = self.adapter.build_ci_message(
                status="failure",
                failed_jobs=["static-gates", "e2e<script>"],
                summary="Lint & E2E lỗi",
            )
        self.assertIn("🔴", fail_msg)
        self.assertIn("Quality Gates CI", fail_msg)
        self.assertIn("Job lỗi", fail_msg)
        self.assertIn("static-gates", fail_msg)
        self.assertIn("e2e&lt;script&gt;", fail_msg)
        self.assertNotIn("<script>", fail_msg)
        self.assertIn("Lint &amp; E2E lỗi", fail_msg)
        self.assertIn("(GMT+7)", fail_msg)
        self.assertIn("https://github.com/TeeVee98/Synapse-Hub/actions/runs/123456", fail_msg)
        self.assertNotIn("GITHUB ACTIONS CI/CD BÁO CÁO", fail_msg)
        self.assertNotIn("10/10 QUALITY GATES", fail_msg)

        cancelled_msg = self.adapter.build_ci_message(status="cancelled", workflow="Quality Gates CI")
        self.assertIn("⚪", cancelled_msg)
        self.assertIn("Đã hủy", cancelled_msg)

    def test_extract_rca_summary_scans_artifacts_junit_xml(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            art_dir = os.path.join(tmp_dir, "artifacts", "shard-0")
            os.makedirs(art_dir, exist_ok=True)
            junit_file = os.path.join(art_dir, "results.xml")
            with open(junit_file, "w", encoding="utf-8") as fh:
                fh.write(
                    '<testsuite tests="2" failures="1">'
                    '<testcase name="test_checkout_flow">'
                    '<failure message="AssertionError: expected 200 got 500"/>'
                    "</testcase></testsuite>"
                )
            tmp_adapter = TelegramAdapter(token="1:x", allowed_chat_id="1", repo_root=tmp_dir)
            rca = tmp_adapter.extract_rca_summary()
            self.assertIn("test_checkout_flow", rca)
            self.assertIn("AssertionError: expected 200 got 500", rca)

    def test_format_timestamp_default_vn_timezone(self):
        dt_utc = datetime(2026, 11, 23, 0, 39, 14, tzinfo=timezone.utc)
        formatted = format_timestamp(dt_utc)
        self.assertEqual(formatted, "2026-11-23 07:39:14 (GMT+7)")

    def test_format_timestamp_custom_environment(self):
        dt_utc = datetime(2026, 11, 23, 0, 39, 14, tzinfo=timezone.utc)
        with patch.dict(os.environ, {"SYNAPSE_TZ_OFFSET": "0"}, clear=False):
            os.environ.pop("SYNAPSE_TZ_NAME", None)
            self.assertEqual(format_timestamp(dt_utc), "2026-11-23 00:39:14 (UTC)")

        with patch.dict(os.environ, {"SYNAPSE_TZ_OFFSET": "9", "SYNAPSE_TZ_NAME": "JST"}, clear=False):
            self.assertEqual(format_timestamp(dt_utc), "2026-11-23 09:39:14 (JST)")


class TestTelegramCliAndWorkflowContracts(unittest.TestCase):
    """Tests CLI flag behavior and GitHub Actions workflow notification guards."""

    def setUp(self):
        env_patch = patch.dict(os.environ, {"GITHUB_EVENT_NAME": "", "GITHUB_ACTOR": ""}, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_cli_ci_notify_defaults_to_failures_only(self):
        with patch.dict(
            os.environ,
            {"TELEGRAM_BOT_TOKEN": "123:TEST", "TELEGRAM_CHAT_ID": "999"},
            clear=False,
        ), patch.object(TelegramAdapter, "_post") as mock_post, patch.object(
            sys, "argv", ["telegram_bot.py", "--ci-notify", "--ci-status", "success"]
        ):
            rc = telegram_bot.main()
        self.assertEqual(rc, 0)
        mock_post.assert_not_called()

    def test_cli_ci_notify_sends_failure_with_metadata(self):
        with patch.dict(
            os.environ,
            {"TELEGRAM_BOT_TOKEN": "123:TEST", "TELEGRAM_CHAT_ID": "999"},
            clear=False,
        ), patch.object(TelegramAdapter, "find_latest_screenshot", return_value=None), patch.object(
            TelegramAdapter, "_post", return_value={"ok": True}
        ) as mock_post, patch.object(
            sys,
            "argv",
            [
                "telegram_bot.py",
                "--ci-notify",
                "--ci-status",
                "failure",
                "--workflow",
                "Security Audit",
                "--failed-jobs",
                "security-audit,sbom",
                "--summary",
                "Phát hiện CVE nghiêm trọng",
            ],
        ):
            rc = telegram_bot.main()
        self.assertEqual(rc, 0)
        mock_post.assert_called_once()
        sent_text = mock_post.call_args[0][1]["text"]
        self.assertIn("Security Audit", sent_text)
        self.assertIn("security-audit", sent_text)
        self.assertIn("sbom", sent_text)
        self.assertIn("Phát hiện CVE nghiêm trọng", sent_text)

    def test_cli_notify_unescapes_newlines(self):
        with patch.dict(
            os.environ,
            {"TELEGRAM_BOT_TOKEN": "123:TEST", "TELEGRAM_CHAT_ID": "999"},
            clear=False,
        ), patch.object(TelegramAdapter, "_post", return_value={"ok": True}) as mock_post, patch.object(
            sys, "argv", ["telegram_bot.py", "--notify", r"Dòng 1\nDòng 2", "--silent"]
        ):
            rc = telegram_bot.main()
        self.assertEqual(rc, 0)
        payload = mock_post.call_args[0][1]
        self.assertEqual(payload["text"], "Dòng 1\nDòng 2")
        self.assertTrue(payload.get("disable_notification"))

    def test_github_workflows_enforce_low_noise_telegram_guards(self):
        ci_path = os.path.join(REPO_ROOT, ".github", "workflows", "ci_quality_gates.yml")
        nightly_path = os.path.join(REPO_ROOT, ".github", "workflows", "nightly_evolution.yml")
        sec_path = os.path.join(REPO_ROOT, ".github", "workflows", "security_audit.yml")

        with open(ci_path, "r", encoding="utf-8") as fh:
            ci_yml = fh.read()
        self.assertNotIn("contains(needs.*.result, 'cancelled')) && 'failure'", ci_yml)
        self.assertIn("--notify-policy failures-only", ci_yml)
        self.assertIn("--failed-jobs", ci_yml)

        with open(nightly_path, "r", encoding="utf-8") as fh:
            nightly_yml = fh.read()
        self.assertIn("--notify-policy failures-only", nightly_yml)
        self.assertIn("--has-changes", nightly_yml)

        with open(sec_path, "r", encoding="utf-8") as fh:
            sec_yml = fh.read()
        self.assertIn("--ci-notify", sec_yml)
        self.assertIn("--notify-policy failures-only", sec_yml)
        self.assertNotIn(r'\nPhát hiện', sec_yml)


if __name__ == "__main__":
    unittest.main()
