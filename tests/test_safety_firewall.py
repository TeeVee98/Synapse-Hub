#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Unit tests for tools/safety_firewall.py
"""

import unittest
from tools.security.safety_firewall import (
    is_action_dangerous,
    inspect_and_authorize,
    detect_action_loop,
)


class TestSafetyFirewallExtended(unittest.TestCase):
    def test_is_action_dangerous_destructive_keywords(self):
        dangerous_texts = [
            "Delete All Accounts",
            "Drop Database",
            "Purge Logs",
            "Wipe All Records",
            "Destroy Infrastructure",
            "Pay $5000 Now",
        ]
        for t in dangerous_texts:
            is_dang, reason = is_action_dangerous("click", text=t)
            self.assertTrue(is_dang, f"Expected '{t}' to be marked dangerous, but got: {reason}")

    def test_is_action_dangerous_safe_texts(self):
        safe_texts = [
            "Save Changes",
            "Next Page",
            "Filter Invoices",
            "Search Products",
            "Submit Form",
        ]
        for t in safe_texts:
            is_dang, _ = is_action_dangerous("click", text=t)
            self.assertFalse(is_dang, f"Expected '{t}' to be safe")

    def test_inspect_and_authorize_modes(self):
        blocked = inspect_and_authorize("click", text="Drop Database", force=False)
        self.assertFalse(blocked["authorized"])
        self.assertFalse(blocked["bypass_granted"])

        bypassed = inspect_and_authorize("click", text="Drop Database", force=True)
        self.assertTrue(bypassed["authorized"])
        self.assertTrue(bypassed["bypass_granted"])

    def test_detect_action_loop_consecutive(self):
        actions = ["click", "click", "click", "click", "click"]
        res = detect_action_loop(actions, repeat_threshold=4)
        self.assertTrue(res["loop_detected"])
        self.assertEqual(res["type"], "consecutive_repeat")

    def test_detect_action_loop_cycle_2(self):
        actions = ["fill_username", "fill_password", "fill_username", "fill_password"]
        res = detect_action_loop(actions)
        self.assertTrue(res["loop_detected"])
        self.assertEqual(res["type"], "cycle_2")

    def test_detect_action_loop_cycle_3(self):
        actions = ["step_a", "step_b", "step_c", "step_a", "step_b", "step_c"]
        res = detect_action_loop(actions)
        self.assertTrue(res["loop_detected"])
        self.assertEqual(res["type"], "cycle_3")

    def test_detect_action_loop_no_loop(self):
        actions = ["navigate", "fill", "click", "assert_visible"]
        res = detect_action_loop(actions)
        self.assertFalse(res["loop_detected"])

    def test_safety_firewall_code_snippet_and_selector(self):
        """Validates dangerous CSS selectors and code snippet dry-run inspection."""
        from tools.security.safety_firewall import inspect_code_snippet

        d_sel, _ = is_action_dangerous("click", selector="button.btn-danger")
        self.assertTrue(d_sel)

        code_dangerous = "page.click('button.btn-danger'); page.fill('#user', 'admin');"
        inspections = inspect_code_snippet(code_dangerous, force=False)
        self.assertGreaterEqual(len(inspections), 2)
        self.assertTrue(any(not item["authorized"] for item in inspections))

        code_safe = "page.click('#submit-btn'); page.fill('#user', 'admin');"
        inspections_safe = inspect_code_snippet(code_safe, force=False)
        self.assertTrue(all(item["authorized"] for item in inspections_safe))

        # Generic destructive dispatch line & short history boundary
        disp = inspect_code_snippet("trigger_delete_all_records(); delete()", force=False)
        self.assertTrue(any(not item["authorized"] for item in disp))
        self.assertFalse(detect_action_loop(["only_one"])["loop_detected"])

    def test_safety_firewall_cli_modes(self):
        """Covers main() CLI across --history/--check-loop, --code, --file, --stdin, --json, --dry-run, and single-action."""
        from contextlib import redirect_stdout
        import io
        import json
        import sys
        import tempfile
        from unittest.mock import patch
        import tools.security.safety_firewall as mod

        # 1. Loop check CLI (JSON + text, loop detected & clear)
        buf = io.StringIO()
        with patch.object(sys, "argv", ["safety_firewall.py", "--history", '["a","b","a","b"]', "--json"]):
            with redirect_stdout(buf):
                rc = mod.main()
        self.assertEqual(rc, 1)
        self.assertTrue(json.loads(buf.getvalue())["loop_detected"])

        buf = io.StringIO()
        with patch.object(sys, "argv", ["safety_firewall.py", "--history", "step1,step2,step3", "--check-loop"]):
            with redirect_stdout(buf):
                rc = mod.main()
        self.assertEqual(rc, 0)
        self.assertIn("LOOP_CLEAR", buf.getvalue())

        # 2. --code blocked + text dry-run + --json
        buf = io.StringIO()
        with patch.object(sys, "argv", ["safety_firewall.py", "--code", "page.click('button.btn-danger')", "--dry-run"]):
            with redirect_stdout(buf):
                rc = mod.main()
        self.assertEqual(rc, 1)
        self.assertIn("[BLOCKED]", buf.getvalue())

        buf = io.StringIO()
        with patch.object(sys, "argv", ["safety_firewall.py", "--code", "page.click('#ok')", "--json"]):
            with redirect_stdout(buf):
                rc = mod.main()
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(buf.getvalue())["authorized"])

        # 3. --file & --stdin JSON payload & single-action modes
        with tempfile.TemporaryDirectory() as tmpdir:
            script = f"{tmpdir}/sample.ts"
            with open(script, "w", encoding="utf-8") as fh:
                fh.write("page.click('#save-btn');\n")
            buf = io.StringIO()
            with patch.object(sys, "argv", ["safety_firewall.py", "--file", script]):
                with redirect_stdout(buf):
                    rc = mod.main()
            self.assertEqual(rc, 0)

        buf = io.StringIO()
        fake_stdin = io.StringIO(json.dumps({"action": "click", "text": "Drop Database"}))
        with patch.object(sys, "stdin", fake_stdin), patch.object(sys, "argv", ["safety_firewall.py", "--stdin", "--json"]):
            with redirect_stdout(buf):
                rc = mod.main()
        self.assertEqual(rc, 1)
        self.assertFalse(json.loads(buf.getvalue())["authorized"])

        buf = io.StringIO()
        with patch.object(sys, "argv", ["safety_firewall.py", "--action", "click", "--text", "Drop Database", "--force", "--dry-run"]):
            with redirect_stdout(buf):
                rc = mod.main()
        self.assertEqual(rc, 0)
        self.assertIn("BYPASS", buf.getvalue())

        buf = io.StringIO()
        with patch.object(sys, "argv", ["safety_firewall.py", "--action", "click", "--text", "Drop Database"]):
            with redirect_stdout(buf):
                rc = mod.main()
        self.assertEqual(rc, 1)
        self.assertIn("BLOCKED", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
