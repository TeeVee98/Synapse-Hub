#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_fact_forcing_gate.py — Regression Test Suite for QA Fact-Forcing Gate
-------------------------------------------------------------------------------
Verifies that fact_forcing_gate accurately detects:
  1. Clean POM violations (deep Page Class inheritance, raw selectors in test scripts).
  2. Static sleeps (time.sleep, Thread.sleep, waitForTimeout).
  3. Swallowed exceptions and fake passes.
  4. Allows 100% compliant Clean POM code.
"""

import unittest
from tools.hub.fact_forcing_gate import (
    classify_target,
    evaluate_content,
    TARGET_PAGE_CLASS,
    TARGET_TEST_SCRIPT,
    TARGET_CONFIG,
)


class TestFactForcingGate(unittest.TestCase):

    def test_target_classification(self):
        self.assertEqual(classify_target("pages/login_page.py"), TARGET_PAGE_CLASS)
        self.assertEqual(classify_target("src/pages/checkout_page.ts"), TARGET_PAGE_CLASS)
        self.assertEqual(classify_target("tests/test_auth_flow.py"), TARGET_TEST_SCRIPT)
        self.assertEqual(classify_target("tests/e2e/login.spec.ts"), TARGET_TEST_SCRIPT)
        self.assertEqual(classify_target("package.json"), TARGET_CONFIG)

    def test_deep_inheritance_rejection(self):
        content = "class LoginPage(AdminDashboardPage):\n    pass\n"
        ok, errs = evaluate_content(content, "pages/login_page.py")
        self.assertFalse(ok)
        self.assertTrue(any("Clean POM Flat Architecture" in e for e in errs))

    def test_valid_page_class_allowed(self):
        content = "class LoginPage(BasePage):\n    def login(self):\n        pass\n"
        ok, errs = evaluate_content(content, "pages/login_page.py")
        self.assertTrue(ok)
        self.assertEqual(len(errs), 0)

    def test_raw_selectors_in_test_script_rejected(self):
        content = "def test_example(page):\n    page.locator('//button[@id=\"submit\"]').click()\n"
        ok, errs = evaluate_content(content, "tests/test_example.py")
        self.assertFalse(ok)
        self.assertTrue(any("Raw page.locator" in e for e in errs))

    def test_static_sleep_rejected(self):
        content = "def test_example(login_page):\n    time.sleep(5)\n    login_page.submit()\n"
        ok, errs = evaluate_content(content, "tests/test_example.py")
        self.assertFalse(ok)
        self.assertTrue(any("time.sleep" in e for e in errs))

    def test_clean_pom_test_script_allowed(self):
        content = (
            "def test_login(login_page):\n"
            "    login_page.login_with_credentials('AUTO_user_123', 'secret')\n"
            "    assert login_page.is_logged_in()\n"
        )
        ok, errs = evaluate_content(content, "tests/test_login.py")
        self.assertTrue(ok)
        self.assertEqual(len(errs), 0)

    def test_check_loop_pre_hook_and_cli_subcommands(self):
        """Covers check_loop_pre_hook circuit breaker (4 consecutive calls) and main() CLI check/verify-content/pre-hook."""
        from contextlib import redirect_stdout
        import io
        import os
        import sys
        import tempfile
        from unittest.mock import patch
        import tools.hub.fact_forcing_gate as mod

        with tempfile.TemporaryDirectory() as tmpdir:
            # 1. Loop pre-hook allows 1..3 calls and trips on 4th consecutive identical call
            for i in range(3):
                ok, msg = mod.check_loop_pre_hook("Edit", "tests/a.py", tmpdir)
                self.assertTrue(ok, f"Call {i + 1} should pass: {msg}")
            ok4, msg4 = mod.check_loop_pre_hook("Edit", "tests/a.py", tmpdir)
            self.assertFalse(ok4)
            self.assertIn("Infinite tool loop", msg4)

            # Different file resets streak
            ok_reset, _ = mod.check_loop_pre_hook("Edit", "tests/b.py", tmpdir)
            self.assertTrue(ok_reset)

            # 2. CLI check: clean file -> exit 0, bad file -> exit 1, missing -> exit 1
            clean_file = os.path.join(tmpdir, "test_ok.py")
            with open(clean_file, "w", encoding="utf-8") as fh:
                fh.write("def test_ok(p):\n    assert p.ready()\n")
            bad_file = os.path.join(tmpdir, "test_bad.py")
            with open(bad_file, "w", encoding="utf-8") as fh:
                fh.write("import time\ndef test_bad():\n    time.sleep(2)\n")

            for argv, expected_code in (
                (["fact_forcing_gate.py", "check", "--target", clean_file], 0),
                (["fact_forcing_gate.py", "check", "--target", bad_file], 1),
                (["fact_forcing_gate.py", "check", "--target", os.path.join(tmpdir, "missing.py")], 1),
                (["fact_forcing_gate.py", "verify-content", "--target", "tests/test_x.py", "--content-file", clean_file], 0),
                (["fact_forcing_gate.py", "verify-content", "--target", "tests/test_x.py", "--content-file", bad_file], 1),
                (["fact_forcing_gate.py", "verify-content", "--target", "tests/test_x.py", "--content-file", os.path.join(tmpdir, "nope.py")], 1),
            ):
                buf = io.StringIO()
                with patch.object(sys, "argv", argv), redirect_stdout(buf):
                    with self.assertRaises(SystemExit) as cm:
                        mod.main()
                self.assertEqual(cm.exception.code, expected_code, f"argv={argv} out={buf.getvalue()}")

            # 3. CLI pre-hook: safe file edit -> exit 0, destructive bash -> exit 3
            with patch.object(mod, "REPO_ROOT", tmpdir):
                buf = io.StringIO()
                with patch.object(sys, "argv", ["fact_forcing_gate.py", "pre-hook", "--tool", "Edit", "--file-path", "tests/test_clean.py"]), redirect_stdout(buf):
                    with self.assertRaises(SystemExit) as cm:
                        mod.main()
                self.assertEqual(cm.exception.code, 0)

                buf = io.StringIO()
                with patch.object(sys, "argv", ["fact_forcing_gate.py", "pre-hook", "--tool", "Bash", "--command", "rm -rf /"]), redirect_stdout(buf):
                    with self.assertRaises(SystemExit) as cm:
                        mod.main()
                self.assertEqual(cm.exception.code, 3)


if __name__ == "__main__":
    unittest.main()
