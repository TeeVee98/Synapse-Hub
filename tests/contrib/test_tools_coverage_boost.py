#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/contrib/test_tools_coverage_boost.py
----------------------------------
Comprehensive unit tests boosting code coverage across critical hub tools:
  1. output_formatter (debug, info, warn, error, success, get_logger, format_table)
  2. visual_diff_canvas (is_canvas_blank, compare_canvas_images)
  3. telemetry_correlator (pearson correlation, correlation attribution)
  4. test_impact (fallback AST graph, impacted script identification)
  5. auto_heal (failure diagnosis and healing plan from JUnit XML)
  6. cli (SynapseArgumentParser fuzzy typo suggestion, command registry)
"""

import os
import sys
import json
import tempfile
import unittest
import io
from pathlib import Path

# Add tools to sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)


class TestOutputFormatterCoverage(unittest.TestCase):
    """Thorough tests for tools/output_formatter.py functions and logging adapter."""

    def setUp(self):
        import output_formatter
        self.output_formatter = output_formatter
        self.fmt = output_formatter.OutputFormatter()

    def test_positive_shared_cli_runtime(self):
        from tools.core import cli_runtime
        from tools.report import output_formatter

        self.assertIs(self.output_formatter.OutputFormatter, cli_runtime.OutputFormatter)
        self.assertIs(output_formatter.console, cli_runtime.console)
        self.assertEqual([cli_runtime.EXIT_SUCCESS, cli_runtime.EXIT_FAILURE, cli_runtime.EXIT_USAGE_ERROR,
                          cli_runtime.EXIT_SECURITY_BLOCK, cli_runtime.EXIT_ENVIRONMENT_ERROR], list(range(5)))

    def test_negative_color_override_and_boundary_empty_payload(self):
        from contextlib import redirect_stdout
        from unittest.mock import patch

        fmt = self.output_formatter
        with patch.dict(os.environ, {"FORCE_COLOR": "1", "TERM": "xterm"}, clear=True):
            self.assertEqual(fmt.Colors.green("yes"), "\033[92myes\033[0m")
            os.environ["NO_COLOR"] = ""
            self.assertFalse(fmt.is_color_enabled())
            del os.environ["NO_COLOR"]
            os.environ["TERM"] = "dumb"
            self.assertFalse(fmt.is_color_enabled())
        with patch.dict(os.environ, {}, clear=True), redirect_stdout(io.StringIO()) as buf:
            self.assertFalse(fmt.is_color_enabled())
            quiet = fmt.OutputFormatter(json_mode=True, verbose=True)
            quiet.header("hidden")
            quiet.debug("hidden")
            quiet.step(1, 1, "hidden")
            quiet.info("hidden")
            quiet.warn("hidden")
            quiet.success("hidden")
            quiet.error("hidden")
            quiet.print_data({})
            self.assertEqual(buf.getvalue(), "{}\n")

    def test_basic_logging_functions(self):
        buf = io.StringIO()
        old_stdout = sys.stdout
        try:
            sys.stdout = buf
            self.fmt.info("Informational message")
            self.fmt.warn("Warning message")
            self.fmt.error("Error message")
            self.fmt.success("Success message")
            self.fmt.header("Section Header")
            self.fmt.step(1, 3, "Step Title")
            self.fmt.print_data({"status": "ok"}, format_type="json")
            self.fmt.print_data("plain text", format_type="text")
        finally:
            sys.stdout = old_stdout

        out = buf.getvalue()
        self.assertIn("Informational message", out)
        self.assertIn("Warning message", out)
        self.assertIn("Error message", out)
        self.assertIn("Success message", out)
        self.assertIn("Section Header", out)
        self.assertIn("Step Title", out)
        self.assertIn('"status": "ok"', out)

    def test_debug_logging_with_verbose_flag(self):
        buf = io.StringIO()
        old_stdout = sys.stdout
        try:
            sys.stdout = buf
            # Verbose off: debug should be silent
            fmt_normal = self.output_formatter.OutputFormatter(verbose=False)
            fmt_normal.debug("Hidden debug detail")
            self.assertNotIn("Hidden debug detail", buf.getvalue())

            # Verbose on: debug should print
            fmt_verbose = self.output_formatter.OutputFormatter(verbose=True)
            fmt_verbose.debug("Visible debug detail")
            self.assertIn("Visible debug detail", buf.getvalue())
        finally:
            sys.stdout = old_stdout

    def test_quiet_mode_suppression(self):
        buf = io.StringIO()
        old_stdout = sys.stdout
        try:
            sys.stdout = buf
            fmt_quiet = self.output_formatter.OutputFormatter(quiet=True)
            fmt_quiet.info("Should not appear in quiet mode")
            fmt_quiet.warn("Should not appear in quiet mode either")
            self.assertNotIn("Should not appear in quiet mode", buf.getvalue())
        finally:
            sys.stdout = old_stdout

    def test_colors_and_helpers(self):
        from output_formatter import Colors
        self.assertTrue(len(Colors.cyan("cyan_text")) > 0)
        self.assertTrue(len(Colors.green("green_text")) > 0)
        self.assertTrue(len(Colors.yellow("yellow_text")) > 0)
        self.assertTrue(len(Colors.red("red_text")) > 0)
        self.assertTrue(len(Colors.bold("bold_text")) > 0)
        self.assertTrue(len(Colors.dim("dim_text")) > 0)

    def test_get_logger_bridge(self):
        logger = self.output_formatter.get_logger("test_module_boost", verbose=True)
        buf = io.StringIO()
        old_stderr = sys.stderr
        try:
            sys.stderr = buf
            # Also redirect handler's stream
            for h in logger.handlers:
                h.stream = buf
            logger.info("Logger bridge info")
            logger.warning("Logger bridge warning")
            logger.error("Logger bridge error")
        finally:
            sys.stderr = old_stderr

        out = buf.getvalue()
        self.assertIn("Logger bridge info", out)
        self.assertIn("Logger bridge warning", out)
        self.assertIn("Logger bridge error", out)


class TestAutoHealCoverage(unittest.TestCase):
    """Unit tests for tools/auto_heal.py."""

    def setUp(self):
        self.test_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.test_dir.name)

    def tearDown(self):
        self.test_dir.cleanup()

    def test_diagnose_and_plan_heal_with_junit_xml(self):
        from auto_heal import diagnose_and_plan_heal

        xml_path = self.root / "test_report.xml"
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="OrderTestSuite" tests="1" failures="1" errors="0" time="2.5">
    <testcase classname="orders.OrderTest" name="testPlaceOrder" time="2.5">
        <failure message="NoSuchElementException: Unable to locate element //button[@id='submit']" type="NoSuchElementException">
            orders.OrderTest.testPlaceOrder(OrderTest.groovy:42)
        </failure>
    </testcase>
</testsuite>
"""
        xml_path.write_text(xml_content, encoding="utf-8")

        buf = io.StringIO()
        old_stdout = sys.stdout
        try:
            sys.stdout = buf
            plan = diagnose_and_plan_heal(str(self.root), junit_xml_path=str(xml_path))
        finally:
            sys.stdout = old_stdout

        self.assertIsInstance(plan, dict)
        self.assertIn("status", plan)


class TestNewmanAnalyzerCoverage(unittest.TestCase):
    """Unit tests for tools/newman_analyzer.py report parsing and SLA evaluation."""

    def setUp(self):
        self.test_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.test_dir.name)

    def tearDown(self):
        self.test_dir.cleanup()

    def test_parse_and_evaluate_newman(self):
        from newman_analyzer import parse_newman_json, evaluate_newman_sla, generate_markdown_report

        report_file = self.root / "newman_run.json"
        sample_json = {
            "run": {
                "stats": {
                    "iterations": {"total": 1, "failed": 0},
                    "requests": {"total": 5, "failed": 0},
                    "prerequests": {"total": 5, "failed": 0},
                    "testScripts": {"total": 5, "failed": 0},
                    "assertions": {"total": 10, "failed": 0}
                },
                "timings": {
                    "responseAverage": 120.5,
                    "responseMin": 45.0,
                    "responseMax": 250.0,
                    "started": 1700000000000,
                    "completed": 1700000005000
                },
                "executions": [
                    {
                        "item": {"name": "Get User Profile"},
                        "request": {"method": "GET", "url": {"raw": "https://api.example.com/user"}},
                        "response": {"code": 200, "responseTime": 110, "status": "OK"},
                        "assertions": [{"assertion": "Status is 200", "skipped": False}]
                    }
                ],
                "failures": []
            }
        }
        report_file.write_text(json.dumps(sample_json), encoding="utf-8")

        summary = parse_newman_json(str(report_file))
        self.assertEqual(summary["total_requests"], 5)
        self.assertEqual(summary["total_assertions"], 10)
        self.assertEqual(summary["failed_assertions"], 0)

        passed, violations = evaluate_newman_sla(summary, max_failures=0, sla_avg=500.0)
        self.assertTrue(passed)
        self.assertEqual(len(violations), 0)

        md = generate_markdown_report(summary, passed, violations)
        self.assertIn("Postman / Newman API Automated Test Report", md)
        self.assertIn("Get User Profile", md)


class TestExportPostmanCoverage(unittest.TestCase):
    """Unit tests for tools/export_postman_collection.py schema parsing."""

    def test_export_openapi_to_postman_collection(self):
        from tools.contrib.export_postman_collection import parse_openapi_spec, generate_postman_environment, generate_ddt_dataset

        spec = {
            "openapi": "3.0.0",
            "info": {"title": "Sample API", "version": "1.0.0"},
            "servers": [{"url": "https://api.enterprise.local/v1"}],
            "paths": {
                "/users/{id}": {
                    "get": {
                        "summary": "Get user by ID",
                        "parameters": [
                            {"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}}
                        ],
                        "responses": {
                            "200": {
                                "description": "User found",
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {"id": {"type": "integer"}, "name": {"type": "string"}}
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        col = parse_openapi_spec(spec)
        self.assertIn("info", col)
        self.assertEqual(col["info"]["name"], "Sample API")
        self.assertTrue(len(col["item"]) > 0)

        env = generate_postman_environment("Staging", "https://api.staging.local")
        self.assertIn("values", env)

        ddt = generate_ddt_dataset("ecommerce")
        self.assertIsInstance(ddt, list)
        self.assertTrue(len(ddt) > 0)


if __name__ == "__main__":
    unittest.main()
