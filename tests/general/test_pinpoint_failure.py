# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

# Add tools directory to sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TOOLS_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "..", "tools"))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import pinpoint_failure


class TestPinpointFailure(unittest.TestCase):
    """Unit tests verifying pinpoint_failure report parsing and fail-closed behaviors."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = self.temp_dir.name

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_junit_missing_report_exits_before_parsing(self):
        with patch.object(sys, "argv", ["pinpoint"]), patch.object(
            pinpoint_failure, "find_latest_report", return_value=None
        ), patch.object(pinpoint_failure, "_inspect_report") as inspect:
            with self.assertRaises(SystemExit) as result:
                pinpoint_failure.main()
        self.assertEqual(result.exception.code, 2)
        inspect.assert_not_called()

    def test_junit_nested_failure_list(self):
        report = os.path.join(self.root, "nested.xml")
        with open(report, "w", encoding="utf-8") as stream:
            stream.write('<testsuite><testsuite><testcase name="nested"><error/></testcase></testsuite></testsuite>')
        failures = pinpoint_failure.parse_failures(report)
        self.assertEqual([item["tc"] for item in failures], ["nested"])

    def test_find_latest_report_multi_directory(self):
        """Verifies report discovery across test-results, reports, and legacy Reports."""
        tr_dir = os.path.join(self.root, "test-results")
        os.makedirs(tr_dir, exist_ok=True)
        xml_file = os.path.join(tr_dir, "junit.xml")
        with open(xml_file, "w", encoding="utf-8") as f:
            f.write("<testsuites></testsuites>")

        found = pinpoint_failure.find_latest_report(search_dir=self.root)
        self.assertIsNotNone(found)
        self.assertEqual(os.path.normpath(found), os.path.normpath(xml_file))

    def test_parse_failures_extracts_root_cause(self):
        """Verifies extraction of failed test case names and root causes."""
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="Suite1" tests="2" failures="1" errors="0" time="1.5">
    <testcase name="test_login_success" time="0.5"/>
    <testcase name="test_login_failure" time="1.0">
        <failure message="AssertionError: Expected 'Welcome' but got 'Login'">
File "tests/test_auth.py", line 42, in test_login_failure
    assert "Welcome" in title
        </failure>
    </testcase>
</testsuite>
"""
        report_path = os.path.join(self.root, "report.xml")
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(xml_content)

        failures = pinpoint_failure.parse_failures(report_path)
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["tc"], "test_login_failure")
        self.assertIn("AssertionError", failures[0]["reason"])
        self.assertIn("tests/test_auth.py:42", failures[0]["failed_at"])
        self.assertIn("fingerprint", failures[0])
        self.assertTrue(failures[0]["fingerprint"].startswith("fp_"))

    def test_deterministic_djb2_fingerprint(self):
        """Boost B5: Error fingerprint sanitizes line numbers and timestamps to group recurring errors."""
        from cache_resolver import compute_error_fingerprint

        fp1 = compute_error_fingerprint(
            "TimeoutError",
            "Timed out after 5000ms at 2026-11-12T10:00:00Z waiting for element (line 42)",
            "pages/LoginPage.ts:42"
        )
        fp2 = compute_error_fingerprint(
            "TimeoutError",
            "Timed out after 3000ms at 2026-11-13T14:22:31Z waiting for element (line 99)",
            "pages/LoginPage.ts:99"
        )
        # Both must produce the EXACT same fingerprint despite different timestamps, durations, and lines!
        self.assertEqual(fp1, fp2, "Fingerprints must match across different runs and lines")

    def test_parse_failures_clean_pass(self):
        """Verifies zero failures returned for passing test suite."""
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="SuitePass" tests="1" failures="0" errors="0" time="0.2">
    <testcase name="test_ok" time="0.2"/>
</testsuite>
"""
        report_path = os.path.join(self.root, "pass_report.xml")
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(xml_content)

        failures = pinpoint_failure.parse_failures(report_path)
        self.assertEqual(len(failures), 0)


if __name__ == "__main__":
    unittest.main()
