#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_verify_all.py — Unit Tests for 10 Quality Gates Sentinel
"""

import io
import json
import os
import sys
import unittest
from unittest.mock import patch
import tempfile
import subprocess

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

import verify_all


class TestVerifyAllGates(unittest.TestCase):
    """Tests individual Quality Gate sentinels in verify_all."""

    def test_detect_repo_mode_hub(self):
        mode = verify_all.detect_repo_mode(REPO_ROOT)
        self.assertEqual(mode, "HUB")

    def test_detect_repo_mode_client(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mode = verify_all.detect_repo_mode(tmpdir)
            self.assertEqual(mode, "TARGET")

    def test_gate_1_bom_clean(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            clean_file = os.path.join(tmpdir, "clean.groovy")
            with open(clean_file, "wb") as f:
                f.write("class CleanPage {}".encode("utf-8"))
            self.assertTrue(verify_all.gate_1_bom_check(tmpdir, mode="TARGET"))

    def test_gate_1_bom_detected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bom_file = os.path.join(tmpdir, "bom.groovy")
            with open(bom_file, "wb") as f:
                f.write(b"\xef\xbb\xbfclass BomPage {}")
            self.assertFalse(verify_all.gate_1_bom_check(tmpdir, mode="TARGET"))

    def test_gate_2_path_portability_clean(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            clean_file = os.path.join(tmpdir, "script.py")
            with open(clean_file, "w", encoding="utf-8") as f:
                f.write("import os\npath = os.path.join('.', 'data')\n")
            self.assertTrue(verify_all.gate_2_path_portability(tmpdir, mode="TARGET"))

    def test_gate_2_path_portability_forbidden(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_file = os.path.join(tmpdir, "bad_script.py")
            forbidden_sample = "".join(["C:", "\\Users\\", "Administrator\\", "secret"])
            with open(bad_file, "w", encoding="utf-8") as f:
                f.write(f'hardcoded_path = "{forbidden_sample}"\n')
            self.assertFalse(verify_all.gate_2_path_portability(tmpdir, mode="TARGET"))

    def test_gate_2_path_portability_quoted_users_and_home_paths(self):
        bad_users = "".join(["/", "Users", "/developer/project"])
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_file = os.path.join(tmpdir, "bad_quoted.py")
            with open(bad_file, "w", encoding="utf-8") as f:
                f.write(f'DEV_PATH = "{bad_users}"\n')
            self.assertFalse(verify_all.gate_2_path_portability(tmpdir, mode="TARGET"))

        bad_home = "".join(["/", "home", "/jenkins/build"])
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_file = os.path.join(tmpdir, "bad_home.py")
            with open(bad_file, "w", encoding="utf-8") as f:
                f.write(f"HOME_PATH = '{bad_home}'\n")
            self.assertFalse(verify_all.gate_2_path_portability(tmpdir, mode="TARGET"))

    def test_pre_commit_guard_scans_python_files(self):
        from git_pre_commit_guard import check_forbidden_paths
        secret_path = "".join(["/", "Users", "/developer/secret"])
        with tempfile.NamedTemporaryFile(suffix=".py", mode="w", delete=False) as tf:
            tf.write(f'SECRET_DIR = "{secret_path}"\n')
            tf_path = tf.name
        try:
            violations = check_forbidden_paths([tf_path])
            self.assertGreater(len(violations), 0, "Pre-commit guard must flag forbidden paths in .py files")
        finally:
            if os.path.exists(tf_path):
                os.unlink(tf_path)

    def test_gate_5_cleanup_blacklist_clean(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self.assertTrue(verify_all.gate_5_cleanup_blacklist(tmpdir, mode="CLIENT"))

    def test_gate_5_cleanup_blacklist_detected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            leak_file = os.path.join(tmpdir, "run_debug.txt")
            with open(leak_file, "w", encoding="utf-8") as f:
                f.write("temporary log")
            self.assertFalse(verify_all.gate_5_cleanup_blacklist(tmpdir, mode="CLIENT"))

    def test_gate_6_credential_security_clean(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            clean_file = os.path.join(tmpdir, "config.py")
            with open(clean_file, "w", encoding="utf-8") as f:
                f.write("AUTH_HEADER = 'Bearer ' + os.environ.get('TOKEN', '')\n")
            self.assertTrue(verify_all.gate_6_credential_security(tmpdir, mode="CLIENT"))

    def test_gate_6_credential_security_forbidden(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            leak_file = os.path.join(tmpdir, "secrets.py")
            priv_key = "".join(["-----BEGIN ", "RSA ", "PRIVATE ", "KEY-----"])
            with open(leak_file, "w", encoding="utf-8") as f:
                f.write(f'KEY = "{priv_key}\\nMIICXAIBAAKCAQEA0"\n')
            self.assertFalse(verify_all.gate_6_credential_security(tmpdir, mode="CLIENT"))

    def test_gate_10_performance_sla_fail_closed_when_no_reports_in_client_mode(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self.assertFalse(verify_all.gate_10_performance_sla(tmpdir, mode="CLIENT"))
            self.assertTrue(verify_all.gate_10_performance_sla(tmpdir, mode="HUB"))
            self.assertEqual(verify_all.LAST_GATE_METRICS.get("gate_10", {}).get("status"), "SKIPPED_NO_LOAD_ARTIFACT")

    def test_gate_10_performance_sla_passes_on_good_run(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            perf_dir = os.path.join(tmpdir, "Reports", "perf")
            os.makedirs(perf_dir, exist_ok=True)
            jtl_file = os.path.join(perf_dir, "results.jtl")
            with open(jtl_file, "w", encoding="utf-8") as f:
                f.write("timeStamp,elapsed,label,responseCode,responseMessage,threadName,dataType,success,failureMessage,bytes,sentBytes,grpThreads,allThreads,URL,Latency,IdleTime,Connect\n")
                f.write("1700000000000,120,GET /api/v1/items,200,OK,Thread 1-1,text,true,,1024,256,1,1,http://api.local/items,110,0,10\n")
                f.write("1700000000100,150,GET /api/v1/items,200,OK,Thread 1-1,text,true,,1024,256,1,1,http://api.local/items,140,0,10\n")
            self.assertTrue(verify_all.gate_10_performance_sla(tmpdir, mode="CLIENT"))

    def test_gate_10_performance_sla_fails_on_sla_breach(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            perf_dir = os.path.join(tmpdir, "Reports", "perf")
            os.makedirs(perf_dir, exist_ok=True)
            jtl_file = os.path.join(perf_dir, "results.jtl")
            with open(jtl_file, "w", encoding="utf-8") as f:
                f.write("timeStamp,elapsed,label,responseCode,responseMessage,threadName,dataType,success,failureMessage,bytes,sentBytes,grpThreads,allThreads,URL,Latency,IdleTime,Connect\n")
                # Exceeds default SLA P95 of 500ms
                f.write("1700000000000,1500,POST /api/v1/orders,500,Internal Error,Thread 1-1,text,false,Timeout,1024,256,1,1,http://api.local/orders,1490,0,10\n")
            self.assertFalse(verify_all.gate_10_performance_sla(tmpdir, mode="CLIENT"))

    def test_gate_5_heapsnapshot_exempt_in_reports_perf(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            perf_dir = os.path.join(tmpdir, "Reports", "perf")
            os.makedirs(perf_dir, exist_ok=True)
            allowed_heap = os.path.join(perf_dir, "test.heapsnapshot")
            with open(allowed_heap, "w", encoding="utf-8") as f:
                f.write("{}")
            self.assertTrue(verify_all.gate_5_cleanup_blacklist(tmpdir, mode="CLIENT"))

            # Rogue heap snapshot in repo root must fail
            rogue_heap = os.path.join(tmpdir, "leak.heapsnapshot")
            with open(rogue_heap, "w", encoding="utf-8") as f:
                f.write("{}")
            self.assertFalse(verify_all.gate_5_cleanup_blacklist(tmpdir, mode="CLIENT"))

    def test_format_gates_junit(self):
        results = [
            ("Gate 1: BOM Check", True, "Passed"),
            ("Gate 2: Path Portability", False, "1 path violation detected"),
        ]
        xml = verify_all.format_gates_junit(results, REPO_ROOT)
        self.assertIn('<testsuite name="synapse-quality-gates" tests="2" failures="1"', xml)
        self.assertIn('<failure message="Quality Gate Failed: Gate 2: Path Portability">', xml)

    def test_format_gates_junit_xml_escaping(self):
        """Verifies that format_gates_junit produces well-formed XML even with ampersands and special characters."""
        import xml.etree.ElementTree as ET
        results = [
            ("Gate 1: UTF-8 No BOM", True, "Passed"),
            ("Gate 3: Clean POM & Flat Architecture", False, "Found raw locators in tests/test_login.py & tests/test_home.py <unsupported>"),
        ]
        metrics = {
            "gate_7": {
                "status": "FAILED",
                "note": "Regression & smoke tests failed: <foo> & <bar>",
                "parent_test": "test_auth & test_session",
                "commit": "abcdef1234567890",
                "passed": 1001,
                "failed": 2,
            }
        }
        xml = verify_all.format_gates_junit(results, "/path/to/repo & stuff", gate_metrics=metrics)
        root = ET.fromstring(xml)
        self.assertEqual(root.tag, "testsuite")
        testcases = root.findall("testcase")
        self.assertEqual(len(testcases), 2)
        failure = testcases[1].find("failure")
        self.assertIsNotNone(failure)
        self.assertIn("Gate 3: Clean POM & Flat Architecture", failure.attrib["message"])

    @pytest.mark.xdist_group("repo_root_verify")
    def test_verify_all_json_format_purity(self):
        """Verifies that run_all_gates with output_format='json' emits strictly parseable JSON to stdout."""
        old_stdout = sys.stdout
        sys.stdout = io.StringIO()
        try:
            code = verify_all.run_all_gates(REPO_ROOT, mode="HUB", output_format="json")
            output = sys.stdout.getvalue().strip()
        finally:
            sys.stdout = old_stdout

        failed_gates = []
        try:
            parsed_preview = json.loads(output)
            failed_gates = [
                g.get("name") for g in parsed_preview.get("gates", [])
                if g.get("status") not in ("PASS", "SKIPPED", "HEURISTIC_PASS", "SKIPPED_NO_LOAD_ARTIFACT")
            ]
        except Exception:
            failed_gates = [output[:300]]
        self.assertEqual(code, 0, f"All gates should pass in HUB mode; failed_gates={failed_gates}")
        self.assertTrue(output.startswith("{"), f"JSON output must start with '{{', got: {output[:50]}")
        self.assertTrue(output.endswith("}"), f"JSON output must end with '}}', got: {output[-50:]}")
        parsed = json.loads(output)
        self.assertIn("all_passed", parsed)
        self.assertEqual(len(parsed["gates"]), 11)
        self.assertIn("git_commit", parsed)
        self.assertTrue(len(parsed["git_commit"]) >= 7)


    def test_get_scoped_git_files(self):
        """Verifies get_scoped_git_files retrieves repository diff or handles non-git directory."""
        files = verify_all.get_scoped_git_files(REPO_ROOT, staged_only=False)
        self.assertIsInstance(files, list)

        files_staged = verify_all.get_scoped_git_files(REPO_ROOT, staged_only=True)
        self.assertIsInstance(files_staged, list)

        # Non-git directory test returns None or empty
        with tempfile.TemporaryDirectory() as tmpdir:
            res = verify_all.get_scoped_git_files(tmpdir)
            self.assertTrue(res is None or res == [])

    def test_gates_fast_mode_scoped(self):
        """Verifies Gate 1, Gate 2, Gate 6 in fast=True mode run without error and pass on clean scope."""
        self.assertTrue(verify_all.gate_1_bom_check(REPO_ROOT, mode="HUB", fast=True))
        self.assertTrue(verify_all.gate_2_path_portability(REPO_ROOT, mode="HUB", fast=True))
        self.assertTrue(verify_all.gate_6_credential_security(REPO_ROOT, mode="HUB", fast=True))

    def test_gates_fast_mode_truth_anchor_falsification(self):
        """Verifies that fast=True catches violations in scoped files (Truth Anchor)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create a mock git repo in tmpdir
            subprocess.run(["git", "init"], cwd=tmpdir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=tmpdir, stdout=subprocess.PIPE, check=True)
            subprocess.run(["git", "config", "user.email", "test@test.local"], cwd=tmpdir, stdout=subprocess.PIPE, check=True)

            # 1. Staged BOM file should fail Gate 1
            bom_file = os.path.join(tmpdir, "bad.py")
            with open(bom_file, "wb") as f:
                f.write(b"\xef\xbb\xbfprint('bad')\n")
            subprocess.run(["git", "add", "bad.py"], cwd=tmpdir, stdout=subprocess.PIPE, check=True)
            self.assertFalse(verify_all.gate_1_bom_check(tmpdir, mode="TARGET", fast=True))

            # 2. Staged absolute machine path should fail Gate 2
            path_file = os.path.join(tmpdir, "bad_path.py")
            forbidden_sample = "".join(["C:", "\\Users\\", "Administrator\\", "secret"])
            with open(path_file, "w", encoding="utf-8") as f:
                f.write(f'hardcoded_path = "{forbidden_sample}"\n')
            subprocess.run(["git", "add", "bad_path.py"], cwd=tmpdir, stdout=subprocess.PIPE, check=True)
            self.assertFalse(verify_all.gate_2_path_portability(tmpdir, mode="TARGET", fast=True))

            # 3. Staged hardcoded token should fail Gate 6
            sec_file = os.path.join(tmpdir, "bad_secret.py")
            with open(sec_file, "w", encoding="utf-8") as f:
                f.write('GITHUB_TOKEN = "ghp_' + 'A' * 36 + '"\n')
            subprocess.run(["git", "add", "bad_secret.py"], cwd=tmpdir, stdout=subprocess.PIPE, check=True)
            self.assertFalse(verify_all.gate_6_credential_security(tmpdir, mode="TARGET", fast=True))

    def test_preflight_failure_emits_valid_json_with_error_details(self):
        """Negative: preflight failure in json mode still emits parseable JSON with diagnostic error details."""
        old_stdout = sys.stdout
        sys.stdout = io.StringIO()
        try:
            with patch.object(
                verify_all,
                "_run_hub_invariant_preflight",
                return_value="Pre-flight Invariant Sentinel failed: synthetic violation",
            ):
                code, doc = verify_all.run_all_gates_detailed(REPO_ROOT, mode="HUB", output_format="json")
            output = sys.stdout.getvalue().strip()
        finally:
            sys.stdout = old_stdout

        self.assertEqual(code, 1)
        self.assertTrue(output.startswith("{") and output.endswith("}"), f"Expected JSON stdout, got: {output!r}")
        parsed = json.loads(output)
        self.assertFalse(parsed["all_passed"])
        self.assertIn("synthetic violation", parsed["error"])
        self.assertEqual(parsed["error"], doc["error"])

    @pytest.mark.xdist_group("repo_root_verify")
    def test_parallel_run_all_gates_json_thread_safe(self):
        """Regression (P1-5): --parallel must never corrupt sys.stdout across threads and must emit clean JSON."""
        import concurrent.futures
        from tools.core.gates.base import ThreadLocalStdoutProxy

        # 1. Stress-test 6 concurrent isolated gate executions without cross-thread stdout bleeding
        orig = sys.stdout
        sys.stdout = ThreadLocalStdoutProxy(orig)
        try:
            def _noisy_gate(idx):
                def _fn(r, mode="HUB"):
                    print(f"GATE_{idx}_LINE_1")
                    print(f"GATE_{idx}_LINE_2")
                    return True
                return _fn

            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
                futs = [
                    ex.submit(verify_all.execute_gate_isolated, f"g_{i}", _noisy_gate(i), REPO_ROOT, "HUB", io.StringIO())
                    for i in range(6)
                ]
                dtos = [f.result() for f in futs]
            for i, dto in enumerate(dtos):
                self.assertTrue(dto.passed)
                self.assertIn(f"GATE_{i}_LINE_1", dto.captured_log)
                for j in range(6):
                    if j != i:
                        self.assertNotIn(f"GATE_{j}_LINE_1", dto.captured_log)
        finally:
            sys.stdout = orig

        # 2. Verify run_all_gates(parallel=True, output_format="json", fast=True) produces pure JSON
        captured = io.StringIO()
        sys.stdout = captured
        try:
            code = verify_all.run_all_gates(REPO_ROOT, mode="HUB", output_format="json", fast=True, parallel=True)
            out = captured.getvalue().strip()
        finally:
            sys.stdout = orig

        self.assertIs(sys.stdout, orig)
        self.assertEqual(code, 0, f"Parallel fast HUB gates should pass, output={out[:200]}")
        parsed = json.loads(out)
        self.assertTrue(parsed["all_passed"])
        self.assertEqual(parsed["verification_scope"], "scoped")
        self.assertEqual(len(parsed["gates"]), 11)

    def test_resolve_impact_test_files_preserves_disk_casing(self):
        """Regression: macOS/Windows case-insensitive FS must still return true disk casing for pytest."""
        from tools.core.gates.gate_07_infer_linter import resolve_impact_test_files

        # Live repo: tools/TOOL_CATALOG.json must resolve to lowercase tests/runtime/test_tool_catalog.py
        resolved_live = resolve_impact_test_files(REPO_ROOT, ["tools/TOOL_CATALOG.json"], include_smoke_fallback=False)
        self.assertEqual(resolved_live, ["tests/runtime/test_tool_catalog.py"])

        # Isolated tempdir: uppercase candidate matches lowercase on-disk file via true disk casing
        with tempfile.TemporaryDirectory() as tmpdir:
            tests_dir = os.path.join(tmpdir, "tests")
            os.makedirs(tests_dir, exist_ok=True)
            real_test = os.path.join(tests_dir, "test_foobar.py")
            with open(real_test, "w", encoding="utf-8") as fh:
                fh.write("def test_ok():\n    assert True\n")
            resolved_tmp = resolve_impact_test_files(tmpdir, ["tools/FooBar.py"], include_smoke_fallback=False)
            self.assertEqual(resolved_tmp, ["tests/test_foobar.py"])

    def test_m16_commit_pair_base_head_impact_and_ci_checkout_history(self):
        """M16: base..head selects identical tests on clean checkouts, surfaces missing base SHA, reports 0 on unrelated diff, and CI configures full history."""
        from tools.core.gates.gate_07_infer_linter import (
            LAST_GATE_METRICS,
            collect_impact_diff_files,
            gate_7_infer_linter,
            resolve_impact_test_files,
        )

        # 1. Verify CI workflow checks out full history and wires base/head env into verify_all
        ci_yml = os.path.join(REPO_ROOT, ".github", "workflows", "ci_quality_gates.yml")
        with open(ci_yml, "r", encoding="utf-8") as fh:
            ci_txt = fh.read()
        self.assertIn("fetch-depth: 0", ci_txt)
        self.assertIn("SYNAPSE_BASE_SHA", ci_txt)
        self.assertIn("SYNAPSE_HEAD_SHA", ci_txt)

        # 2. Fixture repo: dirty pre-commit vs clean post-commit base..head select identical affected tests
        with tempfile.TemporaryDirectory() as tmpdir:
            subprocess.run(["git", "init", "-q"], cwd=tmpdir, check=True)
            subprocess.run(["git", "config", "user.email", "qa@synapse.local"], cwd=tmpdir, check=True)
            subprocess.run(["git", "config", "user.name", "Synapse QA"], cwd=tmpdir, check=True)
            os.makedirs(os.path.join(tmpdir, "tools"), exist_ok=True)
            os.makedirs(os.path.join(tmpdir, "tests"), exist_ok=True)
            with open(os.path.join(tmpdir, "tools", "alpha.py"), "w", encoding="utf-8") as f:
                f.write("def run():\n    return 1\n")
            with open(os.path.join(tmpdir, "tests", "test_alpha.py"), "w", encoding="utf-8") as f:
                f.write("def test_alpha():\n    assert True\n")
            with open(os.path.join(tmpdir, "README.md"), "w", encoding="utf-8") as f:
                f.write("# Init\n")
            subprocess.run(["git", "add", "."], cwd=tmpdir, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=tmpdir, check=True)
            base_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tmpdir, text=True).strip()

            # Pre-commit dirty edit
            with open(os.path.join(tmpdir, "tools", "alpha.py"), "w", encoding="utf-8") as f:
                f.write("def run():\n    return 2\n")
            pre_info = collect_impact_diff_files(tmpdir)
            pre_tests = resolve_impact_test_files(tmpdir, pre_info["diff_files"], include_smoke_fallback=False)
            self.assertEqual(pre_tests, ["tests/test_alpha.py"])

            # Post-commit clean checkout diffing base..head
            subprocess.run(["git", "add", "."], cwd=tmpdir, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "change alpha"], cwd=tmpdir, check=True)
            head_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tmpdir, text=True).strip()

            post_info = collect_impact_diff_files(tmpdir, base_sha=base_sha, head_sha=head_sha)
            post_tests = resolve_impact_test_files(tmpdir, post_info["diff_files"], include_smoke_fallback=False)
            self.assertEqual(post_info["mode"], "commit_pair")
            self.assertEqual(post_tests, pre_tests)

            # 3. Unrelated docs commit selects 0 affected tests explicitly
            with open(os.path.join(tmpdir, "README.md"), "w", encoding="utf-8") as f:
                f.write("# Updated notes\n")
            subprocess.run(["git", "add", "."], cwd=tmpdir, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "docs only"], cwd=tmpdir, check=True)
            docs_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tmpdir, text=True).strip()
            docs_info = collect_impact_diff_files(tmpdir, base_sha=head_sha, head_sha=docs_sha)
            docs_tests = resolve_impact_test_files(tmpdir, docs_info["diff_files"], include_smoke_fallback=False)
            self.assertEqual(docs_info["diff_files"], ["README.md"])
            self.assertEqual(docs_tests, [])

            # 4. Missing/unresolvable base SHA surfaces explicit error & blocks gate_7 without smoke fallback
            bad_info = collect_impact_diff_files(tmpdir, base_sha="deadbeef" * 5, head_sha=docs_sha)
            self.assertEqual(bad_info["mode"], "unresolvable_base")
            self.assertIsNotNone(bad_info["error"])
            self.assertTrue(bad_info["fallback_used"])

            orig_tier = os.environ.get("SYNAPSE_VERIFY_TIER")
            orig_base = os.environ.get("SYNAPSE_BASE_SHA")
            orig_head = os.environ.get("SYNAPSE_HEAD_SHA")
            from unittest.mock import patch
            try:
                LAST_GATE_METRICS.clear()
                os.environ["SYNAPSE_VERIFY_TIER"] = "impact"
                os.environ["SYNAPSE_BASE_SHA"] = "deadbeef" * 5
                os.environ["SYNAPSE_HEAD_SHA"] = docs_sha
                os.environ.pop("SYNAPSE_IMPACT_SMOKE", None)
                with patch("check_version_sync.check_sync", return_value=(True, {}, "1.0.0")):
                    passed = gate_7_infer_linter(tmpdir, mode="HUB", fast=False)
                self.assertFalse(passed)
                self.assertEqual(LAST_GATE_METRICS.get("gate_7", {}).get("status"), "IMPACT_BASE_ERROR")
            finally:
                for k, v in (
                    ("SYNAPSE_VERIFY_TIER", orig_tier),
                    ("SYNAPSE_BASE_SHA", orig_base),
                    ("SYNAPSE_HEAD_SHA", orig_head),
                ):
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

    def test_verify_all_complete_run_hub_mode(self):
        """Validates that static Gates 1-7 pass on the QA Hub."""
        gates = [
            verify_all.gate_1_bom_check,
            verify_all.gate_2_path_portability,
            verify_all.gate_3_clean_pom,
            verify_all.gate_4_ai_docs_lint,
            verify_all.gate_5_cleanup_blacklist,
            verify_all.gate_6_credential_security,
            verify_all.gate_7_infer_linter,
        ]
        for gate in gates:
            res = gate(REPO_ROOT, mode="HUB")
            self.assertTrue(res, f"Gate {gate.__name__} failed in HUB mode")

    def test_gate_7_hub_mode_fails_on_regression_test_failure(self):
        """Validates that Gate 7 in HUB mode returns False when pytest regression suite fails."""
        from unittest.mock import MagicMock, patch
        mock_res = MagicMock()
        mock_res.returncode = 1
        mock_res.stdout = "1 failed, 500 passed in 10s"
        mock_res.stderr = ""

        clean_env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_CURRENT_TEST", "SYNAPSE_GATE7_TESTING")}
        with patch.dict(os.environ, clean_env, clear=True), \
             patch("subprocess.run", return_value=mock_res):
            res = verify_all.gate_7_infer_linter(REPO_ROOT, mode="HUB")
            self.assertFalse(res, "Gate 7 must return False when regression test suite fails")

    def test_verify_all_resolve_target_repo(self):
        """Validates resolve_target_repo across explicit args, env vars, and default Hub."""
        hub_resolved = verify_all.resolve_target_repo()
        self.assertEqual(hub_resolved, REPO_ROOT)

        with tempfile.TemporaryDirectory() as temp_dir:
            self.assertEqual(verify_all.resolve_target_repo(cli_target=temp_dir), temp_dir)
            self.assertEqual(verify_all.resolve_target_repo(cli_repo=temp_dir), temp_dir)

        with self.assertRaises(FileNotFoundError):
            verify_all.resolve_target_repo(cli_target="Z:\\NonExistent\\Path\\12345")

        with tempfile.TemporaryDirectory() as temp_dir:
            os.environ["TARGET_PROJECT_DIR"] = temp_dir
            try:
                self.assertEqual(verify_all.resolve_target_repo(), temp_dir)
            finally:
                os.environ.pop("TARGET_PROJECT_DIR", None)

    def test_verify_all_complete_run_target_mode(self):
        """Validates that all gates pass on a compliant Target Project."""
        with tempfile.TemporaryDirectory() as temp_dir:
            scripts_dir = os.path.join(temp_dir, "Scripts")
            os.makedirs(scripts_dir, exist_ok=True)
            with open(os.path.join(scripts_dir, "TC_Smoke.groovy"), "w", encoding="utf-8") as f:
                f.write("LoginPage.navigate()\nLoginPage.submitCredentials('user')\nLoginPage.waitForToast()\nLoginPage.assertValid()\n")

            gates = [
                verify_all.gate_1_bom_check,
                verify_all.gate_2_path_portability,
                verify_all.gate_3_clean_pom,
                verify_all.gate_4_ai_docs_lint,
                verify_all.gate_5_cleanup_blacklist,
                verify_all.gate_6_credential_security,
                verify_all.gate_7_infer_linter,
            ]
            for gate in gates:
                res = gate(temp_dir, mode="TARGET")
                self.assertTrue(res, f"Gate {gate.__name__} failed in TARGET mode")


if __name__ == "__main__":
    unittest.main()


def test_positive_client_discovery_and_cli_negative_link(tmp_path, monkeypatch):
    from pathlib import Path
    import pytest
    root = tmp_path / "client"
    nested = root / "docs" / "nested"
    nested.mkdir(parents=True)
    monkeypatch.delenv("TARGET_PROJECT_DIR", raising=False)
    monkeypatch.chdir(nested)
    assert verify_all.resolve_target_repo() == str(nested)
    for marker in (".git", ".synapse.json", "synapse.config.json"):
        path = root / marker
        path.write_text("{}")
        assert verify_all.resolve_target_repo() == str(root)
        path.unlink()
    (root / ".git").mkdir()
    (root / "README.md").write_text("[Receipt](missing.md)")
    cmd = [sys.executable, str(Path(REPO_ROOT) / "tools/lint/lint_ai_docs.py")]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert result.returncode == 1 and "missing.md" in result.stdout
    assert str(root) in result.stdout
    (root / "missing.md").write_text("Receipt")
    assert subprocess.run(cmd, capture_output=True).returncode == 0
    monkeypatch.setenv("TARGET_PROJECT_DIR", str(tmp_path))
    assert verify_all.resolve_target_repo() == str(tmp_path)
    assert verify_all.resolve_target_repo(cli_repo=root) == str(root)
    with pytest.raises((NotADirectoryError, FileNotFoundError)):
        verify_all.resolve_target_repo(cli_repo=root / "README.md")
    monkeypatch.setenv("TARGET_PROJECT_DIR", str(tmp_path / "absent"))
    with pytest.raises(FileNotFoundError):
        verify_all.resolve_target_repo()


def test_boundary_partial_hub_identity_is_client(tmp_path):
    root = tmp_path / "tools" / "core"
    root.mkdir(parents=True)
    (root / "verify_all.py").touch()
    assert verify_all.detect_repo_mode(str(tmp_path)) == "TARGET"


def test_lint_docs_cli_invalid_directory_reports_error(tmp_path, monkeypatch, capsys):
    import pytest
    from tools.lint import lint_ai_docs
    absent = str(tmp_path / "absent")
    cmd = [sys.executable, os.path.join(REPO_ROOT, "tools/lint/lint_ai_docs.py"), "--repo", absent]
    result = subprocess.run(cmd, capture_output=True, text=True)
    assert result.returncode == 1
    assert "not an existing directory" in result.stderr and absent in result.stderr
    assert "Traceback" not in result.stderr
    monkeypatch.setattr(sys, "argv", cmd[1:])
    with pytest.raises(SystemExit) as stopped:
        lint_ai_docs.main()
    assert stopped.value.code == result.returncode
    assert absent in capsys.readouterr().err


def test_resolve_target_repo_stops_before_user_home_markers(tmp_path, monkeypatch):
    """Unmarked scratch folders under HOME must not resolve up to HOME config markers."""
    fake_home = tmp_path / "home"
    scratch = fake_home / "scratch" / "nested"
    scratch.mkdir(parents=True)
    (fake_home / ".synapse.json").write_text("{}")

    monkeypatch.delenv("TARGET_PROJECT_DIR", raising=False)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    monkeypatch.chdir(scratch)

    assert verify_all.resolve_target_repo() == str(scratch)


def test_emit_nonfast_dod_artifacts_skips_project_state_for_impact_and_worktree(tmp_path, monkeypatch):
    """Impact runs and ephemeral worktrees must write runtime verify_state.json instead of mutating project_state.json."""
    monkeypatch.delenv("SYNAPSE_SKIP_PROJECT_STATE_SYNC", raising=False)
    primary = tmp_path / "PrimaryHub"
    primary.mkdir()
    ps_path = primary / "project_state.json"
    original_content = json.dumps({"schema_version": "1.1.0", "project": "PrimaryHub", "tasks": []}, indent=2)
    ps_path.write_text(original_content, encoding="utf-8")

    verify_all.LAST_GATE_METRICS["gate_7"] = {"passed": 42}
    # 1. tier="impact" on primary repo leaves project_state.json untouched
    verify_all._emit_nonfast_dod_artifacts(
        str(primary), "HUB", 9, 1, 1, {"passed": 9}, tier="impact",
    )
    assert ps_path.read_text(encoding="utf-8") == original_content
    rt_file = primary / ".synapse" / "runtime" / "verify_state.json"
    assert rt_file.is_file()
    rt_data = json.loads(rt_file.read_text(encoding="utf-8"))
    assert rt_data["project"] == "PrimaryHub"
    assert rt_data["tier"] == "impact"
    assert rt_data["in_worktree"] is False

    # 2. Ephemeral worktree even without tier="impact" leaves project_state.json untouched
    wt = primary / ".synapse" / "worktrees" / "branch-1797856935"
    wt.mkdir(parents=True)
    wt_ps = wt / "project_state.json"
    wt_ps.write_text(original_content, encoding="utf-8")
    verify_all._emit_nonfast_dod_artifacts(
        str(wt), "HUB", 9, 1, 1, {"passed": 9}, tier="full",
    )
    assert wt_ps.read_text(encoding="utf-8") == original_content
    wt_rt = json.loads((wt / ".synapse" / "runtime" / "verify_state.json").read_text(encoding="utf-8"))
    assert wt_rt["in_worktree"] is True
    assert wt_rt["project"] == "PrimaryHub"

    # 3. Full run on primary repo still updates project_state.json
    verify_all._emit_nonfast_dod_artifacts(
        str(primary), "HUB", 11, 0, 0, {"passed": 11}, tier="full",
    )
    updated = json.loads(ps_path.read_text(encoding="utf-8"))
    assert updated["project"] == "PrimaryHub"
    assert any("42 passed tests" in t["title"] for t in updated["tasks"])


@pytest.mark.parametrize("counts, expected", [
    ((11, 0, 0), "11 PASS"),
    ((10, 1, 0), "10 PASS, 1 HEURISTIC"),
    ((10, 0, 1), "10 PASS, 1 SKIPPED"),
    ((0, 3, 8), "0 PASS, 3 HEURISTIC, 8 SKIPPED"),
])
def test_gate_breakdown(counts, expected):
    assert verify_all._format_gate_breakdown(*counts) == expected
