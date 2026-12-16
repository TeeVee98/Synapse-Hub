#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Consolidated unit tests for Synapse Hub Core DoD Quality Gates (Gates 1, 3, 4, 5, 6, 8, 9)."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from tools.core.gates.gate_01_utf8 import Gate01UTF8, gate_1_bom_check
from tools.core.gates.gate_03_clean_pom import Gate03CleanPOM, gate_3_clean_pom
from unittest.mock import patch, MagicMock
from tools.core.gates.gate_04_ai_docs import Gate04AIDocs, gate_4_ai_docs_lint
from tools.core.gates.gate_05_blacklist import Gate05Blacklist, gate_5_cleanup_blacklist
from tools.core.gates.gate_06_credentials import Gate06Credentials, gate_6_credential_security
from tools.core.gates.gate_08_mutation import Gate08Mutation, gate_8_micro_mutator
from tools.core.gates.base import LAST_GATE_METRICS, clear_gate_findings, get_gate_findings_snapshot
from tools.core.gates.gate_09_collisions import Gate09Collisions, gate_9_skill_collision


# === Consolidated from tests/gates/test_gate_01_utf8.py ===

class TestGate01UTF8(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="synapse_test_gate1_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_clean_utf8_file_passes(self):
        file_path = os.path.join(self.temp_dir, "clean.py")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write("# Clean UTF-8 file\nx = 42\n")

        self.assertTrue(gate_1_bom_check(self.temp_dir, mode="TARGET"))
        gate = Gate01UTF8()
        res = gate.execute(self.temp_dir, mode="TARGET")
        self.assertTrue(res.passed)

    def test_utf8_with_bom_fails(self):
        file_path = os.path.join(self.temp_dir, "with_bom.py")
        with open(file_path, "wb") as f:
            f.write(b"\xef\xbb\xbf# UTF-8 with BOM\nx = 42\n")

        self.assertFalse(gate_1_bom_check(self.temp_dir, mode="TARGET"))
        gate = Gate01UTF8()
        res = gate.execute(self.temp_dir, mode="TARGET")
        self.assertFalse(res.passed)

    def test_mojibake_encoding_fails(self):
        file_path = os.path.join(self.temp_dir, "mojibake.md")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write("Some text with corrupted characters: \u00c3\u00a1\n")

        self.assertFalse(gate_1_bom_check(self.temp_dir, mode="TARGET"))

    def test_nested_base_py_and_js_with_bom_are_not_exempt(self):
        src_dir = os.path.join(self.temp_dir, "src")
        os.makedirs(src_dir, exist_ok=True)
        with open(os.path.join(src_dir, "base.py"), "wb") as f:
            f.write(b"\xef\xbb\xbfclass Page: pass\n")
        self.assertFalse(gate_1_bom_check(self.temp_dir, mode="TARGET"))
        os.remove(os.path.join(src_dir, "base.py"))
        with open(os.path.join(src_dir, "app.js"), "wb") as f:
            f.write(b"\xef\xbb\xbfconsole.log('hi');\n")
        self.assertFalse(gate_1_bom_check(self.temp_dir, mode="TARGET"))


# === Consolidated from tests/gates/test_gate_03_clean_pom.py ===

class TestGate03CleanPOM(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="synapse_test_gate3_")
        self.tests_dir = os.path.join(self.temp_dir, "tests")
        os.makedirs(self.tests_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_clean_pom_script_passes(self):
        script_path = os.path.join(self.tests_dir, "login_test.spec.ts")
        with open(script_path, "w", encoding="utf-8") as f:
            f.write("""
            test("user can log in", async ({ page }) => {
                const loginPage = new LoginPage(page);
                await loginPage.navigate();
                await loginPage.loginWithCredentials("admin", "secret");
            });
            """)

        self.assertTrue(gate_3_clean_pom(self.temp_dir, mode="TARGET"))
        gate = Gate03CleanPOM()
        res = gate.execute(self.temp_dir, mode="TARGET")
        self.assertTrue(res.passed)

    def test_raw_xpath_in_script_fails(self):
        script_path = os.path.join(self.tests_dir, "dirty_test.spec.ts")
        with open(script_path, "w", encoding="utf-8") as f:
            f.write("""
            test("dirty test with xpath", async ({ page }) => {
                await page.locator("//button[@id='submit']").click();
            });
            """)

        self.assertFalse(gate_3_clean_pom(self.temp_dir, mode="TARGET"))
        gate = Gate03CleanPOM()
        res = gate.execute(self.temp_dir, mode="TARGET")
        self.assertFalse(res.passed)

    def test_find_test_object_fails(self):
        script_path = os.path.join(self.tests_dir, "dirty_katalon.groovy")
        with open(script_path, "w", encoding="utf-8") as f:
            f.write("""
            WebUI.click(findTestObject('Object Repository/btn_Login'))
            """)

        self.assertFalse(gate_3_clean_pom(self.temp_dir, mode="TARGET"))

    def test_flat_architecture_rejects_deep_page_inheritance_and_supports_fast_mode(self):
        pages_dir = os.path.join(self.temp_dir, "pages")
        os.makedirs(pages_dir, exist_ok=True)
        with open(os.path.join(pages_dir, "BasePage.ts"), "w", encoding="utf-8") as f:
            f.write("export class BasePage {}\n")
        with open(os.path.join(pages_dir, "LoginPage.ts"), "w", encoding="utf-8") as f:
            f.write("export class LoginPage extends BasePage {}\n")
        with open(os.path.join(self.tests_dir, "ok.spec.ts"), "w", encoding="utf-8") as f:
            f.write('/* page.locator("#commented-only") */\nconst ok = true;\n')
        # Depth 1 passes and multiline comment does not false-positive
        self.assertTrue(gate_3_clean_pom(self.temp_dir, mode="TARGET", fast=False))

        # Depth 2 (AdminLoginPage -> LoginPage -> BasePage) violates Flat Architecture
        with open(os.path.join(pages_dir, "AdminLoginPage.ts"), "w", encoding="utf-8") as f:
            f.write("export class AdminLoginPage extends LoginPage {}\n")
        self.assertFalse(gate_3_clean_pom(self.temp_dir, mode="TARGET", fast=False))

    def test_multiline_chained_locator_in_test_script_fails(self):
        script_path = os.path.join(self.tests_dir, "multiline_dirty.spec.ts")
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(
                'test("multiline bypass", async ({ page }) => {\n'
                '  await page\n'
                '    .locator("#submit-btn")\n'
                '    .click();\n'
                '});\n'
            )
        self.assertFalse(gate_3_clean_pom(self.temp_dir, mode="TARGET", fast=False))

    def test_multiline_semantic_locator_in_test_script_fails(self):
        script_path = os.path.join(self.tests_dir, "multiline_semantic.spec.ts")
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(
                'test("multiline semantic", async ({ page }) => {\n'
                '  await page\n'
                '    .getByRole("button", { name: "Save" })\n'
                '    .click();\n'
                '});\n'
            )
        self.assertFalse(gate_3_clean_pom(self.temp_dir, mode="TARGET", fast=False))


# === Consolidated from tests/gates/test_gate_04_ai_docs.py ===

class TestGate04AIDocs(unittest.TestCase):
    def test_gate_04_wrapper(self):
        gate = Gate04AIDocs()
        self.assertEqual(gate.gate_id, 4)
        self.assertEqual(gate.name, "Gate 4: AI Documentation Linter")
        self.assertEqual(gate.key, "gate_4_ai_docs_lint")

    @patch("tools.core.gates.gate_04_ai_docs.resolve_tool_path")
    @patch("subprocess.run")
    def test_gate_04_subprocess_pass(self, mock_run, mock_resolve):
        with tempfile.TemporaryDirectory() as tmpdir:
            mock_resolve.return_value = "/mock/tools/lint_ai_docs.py"
            with patch("os.path.exists", return_value=True):
                mock_proc = MagicMock()
                mock_proc.returncode = 0
                mock_proc.stdout = "OK"
                mock_proc.stderr = ""
                mock_run.return_value = mock_proc

                self.assertTrue(gate_4_ai_docs_lint(tmpdir, mode="TARGET"))
                gate = Gate04AIDocs()
                res = gate.execute(tmpdir, mode="TARGET")
                self.assertTrue(res.passed)

    @patch("tools.core.gates.gate_04_ai_docs.resolve_tool_path")
    @patch("subprocess.run")
    def test_gate_04_subprocess_fail(self, mock_run, mock_resolve):
        with tempfile.TemporaryDirectory() as tmpdir:
            mock_resolve.return_value = "/mock/tools/lint_ai_docs.py"
            with patch("os.path.exists", return_value=True):
                mock_proc = MagicMock()
                mock_proc.returncode = 1
                mock_proc.stdout = "Drift detected"
                mock_proc.stderr = "Error"
                mock_run.return_value = mock_proc

                self.assertFalse(gate_4_ai_docs_lint(tmpdir, mode="TARGET"))

    @patch("tools.core.gates.gate_04_ai_docs.resolve_tool_path")
    @patch("subprocess.run")
    def test_gate_04_hub_pins_cwd_and_records_sarif_finding_on_drift(self, mock_run, mock_resolve):
        with tempfile.TemporaryDirectory() as tmpdir:
            clear_gate_findings()
            mock_resolve.side_effect = lambda root, name, dom="": f"/mock/tools/{name}"
            ok_proc = MagicMock(returncode=0, stdout="OK", stderr="")
            fail_proc = MagicMock(returncode=1, stdout="Schema drift in syn_schema", stderr="")
            mock_run.side_effect = [ok_proc, fail_proc, ok_proc]
            with patch("os.path.exists", return_value=True):
                self.assertFalse(gate_4_ai_docs_lint(tmpdir, mode="HUB"))
            self.assertGreaterEqual(mock_run.call_count, 2)
            for call in mock_run.call_args_list:
                self.assertEqual(call.kwargs.get("cwd"), tmpdir)
            findings = [f for f in get_gate_findings_snapshot() if f.gate_key == "gate_4_ai_docs_lint"]
            self.assertTrue(len(findings) >= 1)


# === Consolidated from tests/gates/test_gate_05_blacklist.py ===

class TestGate05Blacklist(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="synapse_test_gate5_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_clean_workspace_passes(self):
        file_path = os.path.join(self.temp_dir, "normal_file.txt")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write("Clean file\n")

        self.assertTrue(gate_5_cleanup_blacklist(self.temp_dir, mode="TARGET"))
        gate = Gate05Blacklist()
        res = gate.execute(self.temp_dir, mode="TARGET")
        self.assertTrue(res.passed)

    def test_debug_output_fails(self):
        bad_file = os.path.join(self.temp_dir, "debug_output.txt")
        with open(bad_file, "w", encoding="utf-8") as f:
            f.write("Debug info\n")

        self.assertFalse(gate_5_cleanup_blacklist(self.temp_dir, mode="TARGET"))
        gate = Gate05Blacklist()
        res = gate.execute(self.temp_dir, mode="TARGET")
        self.assertFalse(res.passed)

    def test_heapsnapshot_exempt_in_reports_perf(self):
        perf_dir = os.path.join(self.temp_dir, "Reports", "perf")
        os.makedirs(perf_dir, exist_ok=True)
        exempt_file = os.path.join(perf_dir, "heap.heapsnapshot")
        with open(exempt_file, "w", encoding="utf-8") as f:
            f.write("Heap snapshot data")

        self.assertTrue(gate_5_cleanup_blacklist(self.temp_dir, mode="TARGET"))

    def test_recursive_nested_temp_file_fails_and_records_sarif(self):
        clear_gate_findings()
        nested_dir = os.path.join(self.temp_dir, "src", "nested")
        os.makedirs(nested_dir, exist_ok=True)
        nested_tmp = os.path.join(nested_dir, "leftover.tmp")
        with open(nested_tmp, "w", encoding="utf-8") as f:
            f.write("stale temp\n")
        self.assertFalse(gate_5_cleanup_blacklist(self.temp_dir, mode="TARGET"))
        findings = [f for f in get_gate_findings_snapshot() if f.gate_key == "gate_5_cleanup_blacklist"]
        self.assertTrue(len(findings) >= 1)
        self.assertEqual(findings[0].line, 1)

        from tools.core.gates.gate_05_blacklist import clean_blacklisted_files

        removed = clean_blacklisted_files(self.temp_dir)
        self.assertEqual(removed, 1)
        self.assertFalse(os.path.exists(nested_tmp))

    def test_reports_batch_and_pruned_dirs_handling(self):
        reports_dir = os.path.join(self.temp_dir, "Reports")
        os.makedirs(reports_dir, exist_ok=True)
        batch_file = os.path.join(reports_dir, "batch_01.properties")
        with open(batch_file, "w", encoding="utf-8") as f:
            f.write("k=v\n")
        self.assertFalse(gate_5_cleanup_blacklist(self.temp_dir, mode="TARGET"))
        os.remove(batch_file)

        pruned = os.path.join(self.temp_dir, "node_modules")
        os.makedirs(pruned, exist_ok=True)
        with open(os.path.join(pruned, "ignored.tmp"), "w", encoding="utf-8") as f:
            f.write("vendor temp\n")
        self.assertTrue(gate_5_cleanup_blacklist(self.temp_dir, mode="TARGET"))

    def test_debug_crumbs_nonzero_and_exception_fail_closed_with_sarif(self):
        tools_core = os.path.join(self.temp_dir, "tools", "core")
        os.makedirs(tools_core, exist_ok=True)
        with open(os.path.join(tools_core, "debug_crumbs.py"), "w", encoding="utf-8") as f:
            f.write("raise SystemExit(0)\n")

        clear_gate_findings()
        with patch("tools.core.gates.gate_05_blacklist.subprocess.run", return_value=MagicMock(returncode=1, stdout="", stderr="")):
            self.assertFalse(gate_5_cleanup_blacklist(self.temp_dir, mode="TARGET"))
        findings = [f for f in get_gate_findings_snapshot() if f.gate_key == "gate_5_cleanup_blacklist"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].line, 1)

        clear_gate_findings()
        with patch("tools.core.gates.gate_05_blacklist.subprocess.run", side_effect=OSError("spawn failed")):
            self.assertFalse(gate_5_cleanup_blacklist(self.temp_dir, mode="TARGET"))
        findings_err = [f for f in get_gate_findings_snapshot() if f.gate_key == "gate_5_cleanup_blacklist"]
        self.assertEqual(len(findings_err), 1)
        self.assertEqual(findings_err[0].line, 1)


# === Consolidated from tests/gates/test_gate_06_credentials.py ===

class TestGate06Credentials(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="synapse_test_gate6_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_clean_codebase_passes(self):
        file_path = os.path.join(self.temp_dir, "config.py")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write("import os\nDB_PASS = os.getenv('DB_PASSWORD')\n")

        self.assertTrue(gate_6_credential_security(self.temp_dir, mode="TARGET"))
        gate = Gate06Credentials()
        res = gate.execute(self.temp_dir, mode="TARGET")
        self.assertTrue(res.passed)

    def test_hardcoded_aws_key_fails(self):
        file_path = os.path.join(self.temp_dir, "aws_secret.py")
        # Build token dynamically to prevent self-scan detection in this test file
        aws_token = "AKIA" + "IOSFODNN7EXAMPLE"
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(f"AWS_KEY = '{aws_token}'\n")

        self.assertFalse(gate_6_credential_security(self.temp_dir, mode="TARGET"))
        gate = Gate06Credentials()
        res = gate.execute(self.temp_dir, mode="TARGET")
        self.assertFalse(res.passed)

    def test_unprotected_password_in_glbl_fails(self):
        profiles_dir = os.path.join(self.temp_dir, "Profiles")
        os.makedirs(profiles_dir, exist_ok=True)
        glbl_file = os.path.join(profiles_dir, "default.glbl")
        with open(glbl_file, "w", encoding="utf-8") as f:
            f.write("""<GlobalVariableEntity>
                <description></description>
                <initValue>'secret'</initValue>
                <name>PASSWORD</name>
                <protected>false</protected>
            </GlobalVariableEntity>""")

        self.assertFalse(gate_6_credential_security(self.temp_dir, mode="TARGET"))

    def test_env_db_uri_openssh_key_and_high_entropy_secret_fail(self):
        from tools.core.gates.gate_06_credentials import compute_shannon_entropy

        self.assertGreater(compute_shannon_entropy("aB9xK2mQ7pL4vR8wZ3nJ6cT1"), 4.2)
        self.assertLess(compute_shannon_entropy("aaaaaaaaaaaaaaaaaaaaaaaa"), 1.0)

        # 1. Unignored .env with DB URI
        db_uri = "post" + "gres://admin:Sup3rS3cret!@db.internal:5432/app"
        with open(os.path.join(self.temp_dir, ".env"), "w", encoding="utf-8") as f:
            f.write(f"DATABASE_URL={db_uri}\n")
        self.assertFalse(gate_6_credential_security(self.temp_dir, mode="TARGET"))
        os.remove(os.path.join(self.temp_dir, ".env"))

        # 2. .pem file with OPENSSH private key header
        key_hdr = "-----BEGIN " + "OPENSSH PRIVATE KEY-----"
        with open(os.path.join(self.temp_dir, "deploy.pem"), "w", encoding="utf-8") as f:
            f.write(f"{key_hdr}\nabc\n")
        self.assertFalse(gate_6_credential_security(self.temp_dir, mode="TARGET"))
        os.remove(os.path.join(self.temp_dir, "deploy.pem"))

        # 3. High-entropy assigned API secret literal
        rand_secret = "aB9xK2mQ7pL4vR8wZ3nJ6cT1yF5hD0"
        with open(os.path.join(self.temp_dir, "app.py"), "w", encoding="utf-8") as f:
            f.write(f'CLIENT_SECRET = "{rand_secret}"\n')
        self.assertFalse(gate_6_credential_security(self.temp_dir, mode="TARGET"))


# === Consolidated from tests/gates/test_gate_08_mutation.py ===

class TestGate08Mutation(unittest.TestCase):
    def test_gate_08_class_wrapper(self):
        gate = Gate08Mutation()
        self.assertEqual(gate.gate_id, 8)
        self.assertEqual(gate.name, "Gate 8: Assertion Sensitivity & Syntactic Mutation Sentinel")
        self.assertEqual(gate.key, "gate_8_micro_mutator")

    def test_gate_8_hub_mode_no_modified_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("subprocess.run") as mock_run:
                mock_run.return_value.stdout = "README.md\ndocs/test.md\n"
                mock_run.return_value.returncode = 0

                res = gate_8_micro_mutator(tmpdir, mode="HUB", changed_only=True)
                self.assertTrue(res)
                self.assertEqual(LAST_GATE_METRICS.get("gate_8", {}).get("mode"), "DYNAMIC_SCOPED")

    @patch("tools.core.gates.gate_08_mutation.resolve_tool_path")
    @patch("subprocess.run")
    def test_gate_8_target_mode_execution(self, mock_run, mock_resolve):
        with tempfile.TemporaryDirectory() as tmpdir:
            mock_resolve.return_value = "/mock/tools/micro_mutator.py"
            with patch("os.path.exists", return_value=True), patch("os.path.isdir", return_value=True):
                mock_proc = MagicMock()
                mock_proc.returncode = 0
                mock_proc.stdout = '{"mutation_score": 85.0, "killed": 17, "total_mutants": 20}'
                mock_proc.stderr = ""
                mock_run.return_value = mock_proc

                gate = Gate08Mutation()
                res = gate.execute(tmpdir, mode="TARGET")
                self.assertTrue(res.passed)


# === Consolidated from tests/gates/test_gate_09_collisions.py ===

class TestGate09Collisions(unittest.TestCase):
    def test_gate_09_class_wrapper(self):
        gate = Gate09Collisions()
        self.assertEqual(gate.gate_id, 9)
        self.assertEqual(gate.name, "Gate 9: Tier-2 Skill Routing & Collision Guard")
        self.assertEqual(gate.key, "gate_9_skill_collision")

    def test_gate_09_target_mode_skips_when_no_skills(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # When target project has no .agents/skills/ and no skills_manifest.json, Gate 9 skips
            real_exists = os.path.exists
            def side_effect(path):
                norm = path.replace("\\", "/")
                if norm.endswith(".agents/skills") or norm.endswith("skills_manifest.json"):
                    return False
                return real_exists(path)

            with patch("os.path.exists", side_effect=side_effect):
                LAST_GATE_METRICS.pop("gate_9", None)
                res = gate_9_skill_collision(tmpdir, mode="TARGET")
                self.assertTrue(res)
                self.assertEqual(LAST_GATE_METRICS.get("gate_9", {}).get("status"), "SKIPPED")

    @patch("tools.core.gates.gate_09_collisions.resolve_tool_path")
    @patch("subprocess.run")
    def test_gate_09_hub_mode_executes(self, mock_run, mock_resolve):
        with tempfile.TemporaryDirectory() as tmpdir:
            mock_resolve.return_value = "/mock/tools/skill_collision_guard.py"
            with patch("os.path.exists", return_value=True):
                mock_proc = MagicMock()
                mock_proc.returncode = 0
                mock_proc.stdout = "All skills clean"
                mock_proc.stderr = ""
                mock_run.return_value = mock_proc

                with patch("tools.hub.skill_canonical_digest.validate_lockfile_integrity", return_value=(True, "Lockfile valid")):
                    gate = Gate09Collisions()
                    res = gate.execute(tmpdir, mode="HUB")
                    self.assertTrue(res.passed)
            for call in mock_run.call_args_list:
                self.assertEqual(call.kwargs.get("cwd"), tmpdir)

    @patch("tools.core.gates.gate_09_collisions.resolve_tool_path")
    @patch("subprocess.run")
    def test_gate_09_collision_failure_records_sarif_finding(self, mock_run, mock_resolve):
        with tempfile.TemporaryDirectory() as tmpdir:
            clear_gate_findings()
            mock_resolve.side_effect = lambda root, name, dom="": f"/mock/tools/{name}"
            ok_proc = MagicMock(returncode=0, stdout="OK", stderr="")
            fail_proc = MagicMock(returncode=1, stdout="CRITICAL COLLISION between skill_a and skill_b", stderr="")
            mock_run.side_effect = [ok_proc, fail_proc]
            with patch("os.path.exists", return_value=True):
                self.assertFalse(gate_9_skill_collision(tmpdir, mode="HUB"))
            findings = [f for f in get_gate_findings_snapshot() if f.gate_key == "gate_9_skill_collision"]
            self.assertTrue(len(findings) >= 1)
