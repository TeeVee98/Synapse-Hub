#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import json
import os
import shutil
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
import unittest

import tools
from tools.orchestration.synapse_doctor import (
    check_ci_and_display_environment,
    check_filesystem_health,
    check_python_environment,
    run_doctor_diagnostics,
)


class TestSynapseDoctor(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="doctor_test_")

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_check_python_environment(self):
        res = check_python_environment()
        self.assertEqual(res["name"], "Python Runtime")
        self.assertTrue(res["passed"])
        self.assertIn("Python 3.", res["message"])

    def test_check_filesystem_health(self):
        res = check_filesystem_health(self.temp_dir)
        self.assertEqual(res["name"], "Filesystem Health")
        self.assertTrue(res["passed"])
        self.assertTrue(res["workspace_writable"])
        self.assertTrue(res["temp_writable"])

    def test_check_ci_and_display_environment(self):
        res = check_ci_and_display_environment()
        self.assertEqual(res["name"], "Display / CI Environment")
        self.assertIn("passed", res)

    def test_run_doctor_diagnostics_structure(self):
        report = run_doctor_diagnostics(self.temp_dir)
        self.assertIn("timestamp", report)
        self.assertIn("platform", report)
        self.assertEqual(report["total_checks"], 6)
        self.assertIsInstance(report["checks"], list)

    def test_positive_doctor_alias_shares_diagnostics(self):
        from tools.core import check_env

        self.assertIs(run_doctor_diagnostics, check_env.run_doctor_diagnostics)
        self.assertEqual(tools.resolve_tool_path("synapse_doctor.py"), check_env.__file__)

    def test_negative_doctor_cli_strict_outside_repository(self):
        script = tools.resolve_tool_path("check_env.py")
        result = run_cli_inprocess(
            [sys.executable, script, "--diagnostics", "--repo-root", self.temp_dir, "--strict", "--json"],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report["all_passed"])
        self.assertEqual(report["failed_count"], sum(not c["passed"] for c in report["checks"]))
        git = next(c for c in report["checks"] if c["name"] == "Git Repository")
        self.assertFalse(git["passed"])
        self.assertTrue(git["remedy"])

    def test_boundary_missing_workspace_still_checks_temp(self):
        report = check_filesystem_health(os.path.join(self.temp_dir, "absent"))
        self.assertFalse(report["workspace_writable"])
        self.assertTrue(report["temp_writable"])
        self.assertFalse(report["passed"])

    def test_cli_execution(self):
        script = tools.resolve_tool_path("synapse_doctor.py")
        res = run_cli_inprocess(
            [sys.executable, script, "--repo-root", self.temp_dir, "--json"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0)
        data = json.loads(res.stdout)
        self.assertIn("checks", data)
        self.assertEqual(len(data["checks"]), 6)


if __name__ == "__main__":
    unittest.main()
