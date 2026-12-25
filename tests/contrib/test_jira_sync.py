#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/contrib/test_jira_sync.py
-----------------------
Unit and integration tests for Jira / Xray / Zephyr synchronization engine:
1. JiraConfig resolution and auth header construction.
2. Markdown testcase extraction.
3. JUnit XML metrics parser.
4. Mock Jira REST API integration (pull, push, create-bug, import-exec).
5. Attachment upload via multipart/form-data.
"""

import os
import sys
import json
import time
import socket
import unittest
import tempfile
from threading import Thread
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

from tools.contrib.jira_sync import (
    JiraConfig,
    JiraClient,
    parse_markdown_testcases,
    parse_junit_xml,
    pull_story,
    push_tests_from_file,
    create_bug_report
)


class MockJiraHandler(BaseHTTPRequestHandler):
    """Mock HTTP server simulating Jira Cloud/Server REST API endpoints."""

    def log_message(self, format, *args):
        pass

    def send_json(self, status: int, data: dict):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/rest/api/2/myself":
            self.send_json(200, {
                "name": "qa_tester",
                "displayName": "QA Tester",
                "emailAddress": "qa@example.com"
            })
            return

        if self.path.startswith("/rest/api/2/issue/KAN-1"):
            self.send_json(200, {
                "key": "KAN-1",
                "fields": {
                    "summary": "Forgot Password Feature",
                    "description": "User clicks forgot password and receives email.",
                    "issuetype": {"name": "Story"},
                    "status": {"name": "To Do"},
                    "priority": {"name": "High"}
                }
            })
            return

        self.send_error(404, "Endpoint not found")

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)

        if self.path == "/rest/api/2/issue":
            payload = json.loads(body.decode("utf-8")) if body else {}
            summary = payload.get("fields", {}).get("summary", "New Issue")
            self.send_json(201, {
                "id": "10001",
                "key": "KAN-99",
                "self": "http://127.0.0.1/rest/api/2/issue/KAN-99"
            })
            return

        if "/attachments" in self.path:
            # Multipart upload endpoint
            self.send_json(200, [{
                "id": "20001",
                "filename": "screenshot.png",
                "size": length
            }])
            return

        self.send_error(404, "Endpoint not found")


class ThreadingServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


class TestJiraSync(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # Bind ephemeral port
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(("127.0.0.1", 0))
        cls.port = s.getsockname()[1]
        s.close()

        cls.server = ThreadingServer(("127.0.0.1", cls.port), MockJiraHandler)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.mock_url = f"http://127.0.0.1:{cls.port}"
        time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_jira_config_auth_headers(self):
        """Verifies Basic Auth (Cloud) and Bearer (PAT) header construction."""
        cfg_basic = JiraConfig(
            base_url="https://test.atlassian.net",
            email="user@test.com",
            api_token="secret_token"
        )
        headers_basic = cfg_basic.get_auth_headers()
        self.assertIn("Authorization", headers_basic)
        self.assertTrue(headers_basic["Authorization"].startswith("Basic "))

        cfg_pat = JiraConfig(
            base_url="https://jira.enterprise.local",
            pat="pat_token_123"
        )
        headers_pat = cfg_pat.get_auth_headers()
        self.assertEqual(headers_pat["Authorization"], "Bearer pat_token_123")

    def test_parse_markdown_testcases(self):
        """Tests table-based test case parsing from Markdown."""
        sample_md = """
# Test Specification
| Test ID | Summary | Steps | Expected |
|---|---|---|---|
| TC-01 | Login with valid credentials | 1. Enter email, 2. Enter pass | Dashboard shown |
| TC-02 | Login with wrong password | 1. Enter email, 2. Enter wrong pass | Error shown |
"""
        cases = parse_markdown_testcases(sample_md)
        self.assertEqual(len(cases), 2)
        self.assertEqual(cases[0]["id"], "TC-01")
        self.assertEqual(cases[0]["summary"], "Login with valid credentials")
        self.assertEqual(cases[1]["id"], "TC-02")

    def test_parse_junit_xml(self):
        """Tests parsing JUnit XML reports into structured metrics."""
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="E2E_Suite" tests="2" failures="1" errors="0" time="4.5">
  <testcase classname="auth.spec" name="test_login_success" time="1.2"/>
  <testcase classname="auth.spec" name="test_login_fail" time="3.3">
    <failure message="Timeout waiting for selector">Error: Timeout</failure>
  </testcase>
</testsuite>
"""
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as f:
            f.write(xml_content)
            temp_xml = f.name

        try:
            metrics = parse_junit_xml(temp_xml)
            self.assertEqual(metrics["tests"], 2)
            self.assertEqual(metrics["failures"], 1)
            self.assertEqual(metrics["time"], 4.5)
            self.assertEqual(len(metrics["cases"]), 2)
            self.assertEqual(metrics["cases"][0]["status"], "PASSED")
            self.assertEqual(metrics["cases"][1]["status"], "FAILED")
        finally:
            if os.path.exists(temp_xml):
                os.remove(temp_xml)

    def test_client_test_connection_live_mock(self):
        """Tests test_connection() against mock Jira server."""
        cfg = JiraConfig(base_url=self.mock_url, email="test@ex.com", api_token="tok")
        client = JiraClient(cfg)
        res = client.test_connection()
        self.assertEqual(res.get("name"), "qa_tester")

    def test_pull_story_mock(self):
        """Tests pulling story requirement into Markdown file."""
        cfg = JiraConfig(base_url=self.mock_url, email="test@ex.com", api_token="tok")
        client = JiraClient(cfg)

        with tempfile.TemporaryDirectory() as tmpdir:
            md_path = pull_story(client, "KAN-1", out_dir=tmpdir)
            self.assertTrue(os.path.isfile(md_path))
            with open(md_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("Forgot Password Feature", content)
            self.assertIn("KAN-1", content)

    def test_push_tests_and_create_bug(self):
        """Tests push_tests_from_file and create_bug_report with mock server."""
        cfg = JiraConfig(base_url=self.mock_url, email="test@ex.com", api_token="tok", project_key="KAN")
        client = JiraClient(cfg)

        sample_md = """
| ID | Summary | Expected |
|---|---|---|
| TC-10 | Check reset link | Link valid |
"""
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
            f.write(sample_md)
            temp_md = f.name

        with tempfile.NamedTemporaryFile("w", suffix=".png", delete=False) as f:
            f.write("fake-png-content")
            temp_png = f.name

        try:
            # 1. Push test
            created = push_tests_from_file(client, temp_md, story_key="KAN-1")
            self.assertEqual(len(created), 1)
            self.assertEqual(created[0].get("key"), "KAN-99")

            # 2. Create bug
            bug_res = create_bug_report(
                client,
                summary="Null pointer on submit",
                trace="NullPointerException at line 42",
                screenshot_path=temp_png,
                suite_name="AuthSuite"
            )
            self.assertEqual(bug_res.get("key"), "KAN-99")
        finally:
            if os.path.exists(temp_md):
                os.remove(temp_md)
            if os.path.exists(temp_png):
                os.remove(temp_png)

    def test_dry_run_guarantee(self):
        """Verifies dry-run never makes real HTTP requests."""
        cfg = JiraConfig(base_url="http://invalid-non-existent-domain-12345.xyz")
        client = JiraClient(cfg, dry_run=True)

        res = client.create_issue("Test Summary", "Test Desc", "Bug")
        self.assertEqual(res.get("key"), "QA-DRYRUN")
        self.assertTrue(res.get("dry_run"))

    def test_m38_positive_parameterized_unicode_skipped_round_trip(self):
        """M38 positive: parameterized case, partial execution, Unicode, and skipped round-trip cleanly."""
        from desktop.qc_intake import export_portable_junit_xml, import_portable_execution
        from tools.contrib.jira_sync import ExecutionMapping, map_execution_exchange

        reviewed = [
            {"case_id": "TC-01", "external_key": "EXT-01", "title": "Đăng nhập thành công"},
            {"case_id": "TC-02", "external_key": "EXT-02", "title": "Thanh toán"},
            {"case_id": "TC-03", "external_key": "EXT-03", "title": "Chưa chạy"},
            {"case_id": "SAME-ID", "external_key": "SAME-ID", "title": "Same id"},
        ]
        results = [
            {"name": "TC-01[chrome]", "classname": "auth", "status": "PASSED", "time": 1.2},
            {"name": "TC-01[firefox]", "classname": "auth", "status": "FAILED", "time": 0.8, "message": "Assertion lỗi"},
            {"name": "TC-02", "classname": "pay", "status": "SKIPPED", "time": 0.0, "message": "Blocked env"},
            {"name": "SAME-ID"},
        ]
        xml_text = export_portable_junit_xml(results)
        self.assertIn('failures="1"', xml_text)
        self.assertIn('skipped="1"', xml_text)
        self.assertIn('time="2.0"', xml_text)
        self.assertIn('classname="auth"', xml_text)
        self.assertIn('classname="manual"', xml_text)
        self.assertIn("<skipped", xml_text)
        self.assertIn("Assertion lỗi", xml_text)
        self.assertIn('<failure message="Assertion lỗi">Assertion lỗi</failure>', xml_text)

        mapping = import_portable_execution(
            xml_text,
            reviewed,
            candidate_sha="sha-m38",
            evidence_digest="a" * 64,
        )
        self.assertIsInstance(mapping, ExecutionMapping)
        with self.assertRaises(Exception):
            mapping.status = "tampered"  # type: ignore[misc]
        self.assertEqual(mapping.candidate_sha, "sha-m38")
        self.assertEqual(mapping.evidence_digest, "a" * 64)
        self.assertEqual(mapping.matched, 4)
        self.assertEqual(mapping.skipped, 1)
        self.assertEqual(mapping.unmatched, 1)
        self.assertEqual(mapping.duplicates, ())
        self.assertEqual(mapping.portable_fallback, True)
        self.assertEqual([e["status"] for e in mapping.entries], ["PASSED", "FAILED", "SKIPPED", "PASSED"])

        # Round-trip via Path and <testsuites> wrapper
        from pathlib import Path
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as f:
            f.write("<testsuites>" + xml_text.replace('<?xml version="1.0" encoding="utf-8"?>', "") + "</testsuites>")
            wrapped_path = Path(f.name)
        try:
            wrapped = import_portable_execution(wrapped_path, reviewed, candidate_sha="sha-wrap", evidence_digest="a" * 64)
            self.assertEqual(wrapped.matched, 4)
            self.assertEqual(wrapped.skipped, 1)
        finally:
            if wrapped_path.exists():
                wrapped_path.unlink()

        direct = map_execution_exchange(
            reviewed,
            {"cases": results, "skipped": 1},
            candidate_sha="sha-m38",
            evidence_digest="a" * 64,
            provider="jira_tm",
        )
        self.assertEqual(direct.status, "mapped")
        self.assertEqual(direct.portable_fallback, False)
        self.assertEqual(direct.provider, "jira_tm")

    def test_m38_negative_missing_plugin_and_duplicate_keys(self):
        """M38 negative: missing TM plugin disables only that connector; duplicate keys flagged not overwritten."""
        from tools.contrib.jira_sync import map_execution_exchange, probe_jira_tm_capability

        class _NoPluginClient:
            def request(self, _endpoint, method="GET", **_kw):
                raise RuntimeError("Jira API Error [404] Not Found")

        cap = probe_jira_tm_capability(_NoPluginClient())
        self.assertFalse(cap["enabled"])
        self.assertEqual(cap["connector"], "jira_tm")
        self.assertTrue(cap["portable_fallback"])
        self.assertEqual(cap["reason"], "unsupported_or_missing_plugin")

        # Duplicate external keys never silently overwrite
        reviewed = [
            {"case_id": "TC-A", "external_key": "DUP-1", "title": "First"},
            {"case_id": "TC-B", "external_key": "DUP-1", "title": "Second"},
        ]
        res = map_execution_exchange(
            reviewed,
            {"cases": [{"name": "DUP-1", "status": "PASSED", "time": 0.1}], "skipped": 0},
            candidate_sha="sha-dup",
            evidence_digest="b" * 64,
            capability_verified=False,
        )
        self.assertEqual(res.duplicates, ("DUP-1",))
        self.assertEqual(res.status, "duplicate_keys_detected")
        self.assertTrue(res.portable_fallback)

    def test_m38_boundary_empty_junit_and_skipped_xml_parsing(self):
        """M38 boundary: parse_junit_xml detects skipped elements and handles empty suites."""
        from desktop.qc_intake import import_portable_execution

        xml_body = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<testsuite name="s" tests="3" failures="1" errors="0" time="0.5">'
            '<testcase classname="c" name="TC-1" time="0.5"/>'
            '<testcase classname="c" name="TC-2" time="0.0"><skipped message="env offline">skip trace</skipped></testcase>'
            '<testcase classname="c" name="TC-3" time="0.0"><failure message="boom">fail trace</failure></testcase>'
            '</testsuite>'
        )
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as f:
            f.write(xml_body)
            path = f.name
        try:
            parsed = parse_junit_xml(path)
            self.assertEqual(parsed["tests"], 3)
            self.assertEqual(parsed["skipped"], 0)
            self.assertEqual(parsed["cases"][0]["status"], "PASSED")
            self.assertEqual(parsed["cases"][1]["status"], "SKIPPED")
            self.assertEqual(parsed["cases"][1]["message"], "env offline")
            self.assertEqual(parsed["cases"][1]["trace"], "skip trace")
            self.assertEqual(parsed["cases"][2]["status"], "FAILED")
            self.assertEqual(parsed["cases"][2]["trace"], "fail trace")
        finally:
            if os.path.exists(path):
                os.remove(path)

        empty_res = import_portable_execution(
            '<testsuite name="empty" tests="0" failures="0" errors="0" time="0"/>',
            [],
            candidate_sha="sha-empty",
            evidence_digest="c" * 64,
        )
        self.assertEqual(empty_res.matched, 0)
        self.assertEqual(empty_res.unmatched, 0)
        self.assertEqual(empty_res.skipped, 0)
        self.assertEqual(empty_res.status, "empty")

    def test_m38_resilience_capability_probe_success_and_forbidden(self):
        """M38 contract: probe_jira_tm_capability returns enabled=True on 200 and False on 403."""
        from tools.contrib.jira_sync import probe_jira_tm_capability

        class _OkClient:
            def request(self, _endpoint, method="GET", **_kw):
                return {"serverTitle": "Jira", "versionNumbers": [9, 12, 0]}

        class _DeniedClient:
            def request(self, _endpoint, method="GET", **_kw):
                raise RuntimeError("Jira API Error [403] Forbidden")

        class _TimeoutClient:
            def request(self, _endpoint, method="GET", **_kw):
                raise RuntimeError("network timeout")

        ok = probe_jira_tm_capability(_OkClient())
        self.assertTrue(ok["enabled"])
        self.assertFalse(ok["portable_fallback"])
        denied = probe_jira_tm_capability(_DeniedClient())
        self.assertFalse(denied["enabled"])
        self.assertTrue(denied["portable_fallback"])
        self.assertEqual(denied["reason"], "unsupported_or_missing_plugin")
        timed = probe_jira_tm_capability(_TimeoutClient())
        self.assertFalse(timed["enabled"])
        self.assertEqual(timed["reason"], "probe_failed")


if __name__ == "__main__":
    unittest.main()
