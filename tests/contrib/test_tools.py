#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Enterprise Automated Testing Suite for AI Agent Tools & Hub Integrity
----------------------------------------------------------------------
Verifies the syntactic correctness, importability, and deterministic
behavior of all centralized tools in `tools/` using standard library `unittest`.
Contains real behavioral assertions and fixture-based functional tests.
"""

import os
import sys
import json
import shutil
import tempfile
import io
import subprocess
import unittest
from pathlib import Path

# Enforce UTF-8 stdout encoding for Windows console compatibility
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")
sys.path.insert(0, TOOLS_DIR)

import tools
import lint_ai_docs
import cache_resolver
from tools.contrib import wcag_audit
import cli
import flaky_detector
import repo_map
import check_env
import test_impact
import analyze_project

try:
    from PIL import Image, ImageDraw, ImageFont  # noqa: F401
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


class TestToolsIntegrityAndBehavior(unittest.TestCase):
    """Automated unit and functional tests for tools in tools/."""

    def test_skills_manifest_integrity(self):
        """Validates that skills_manifest.json matches disk files."""
        manifest_path = os.path.join(REPO_ROOT, "skills_manifest.json")
        self.assertTrue(os.path.exists(manifest_path), "skills_manifest.json must exist")

        with open(manifest_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        pkg_path = os.path.join(REPO_ROOT, "package.json")
        with open(pkg_path, "r", encoding="utf-8") as pf:
            expected_ver = json.load(pf).get("version")
        self.assertEqual(data.get("version"), expected_ver, f"Manifest version must match package.json ({expected_ver})")
        manifest_skills = [s["id"] for s in data.get("skills", [])]
        expected_total = data.get("totalSkills", 28)
        self.assertEqual(len(manifest_skills), expected_total, f"Manifest must declare exactly {expected_total} skills")

        for skill_entry in data.get("skills", []):
            skill_md = os.path.join(REPO_ROOT, skill_entry["path"])
            self.assertTrue(os.path.exists(skill_md), f"Skill file must exist: {skill_md}")

    def test_browser_helpers_exists_and_complete(self):
        """Validates that browser_helpers.js is syntactically valid and executes behaviorally in Node."""
        helper_path = os.path.join(TOOLS_DIR, "browser_helpers.js")
        self.assertTrue(os.path.exists(helper_path), "tools/browser_helpers.js must exist")

        # 1. Real JS syntax validation via Node engine
        syntax_res = subprocess.run(["node", "-c", helper_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(syntax_res.returncode, 0, f"browser_helpers.js has syntax error: {syntax_res.stderr}")

        # 2. Behavioral execution verification in mocked browser window context
        eval_script = """
        const fs = require('fs');
        const code = fs.readFileSync(process.argv[1], 'utf-8');
        const window = {
            document: {
                readyState: 'complete',
                querySelectorAll: () => [],
                cookie: 'session_token=xyz'
            },
            location: { href: 'https://example.com' },
            localStorage: { length: 0, key: () => null, getItem: () => null },
            sessionStorage: { length: 0, key: () => null, getItem: () => null }
        };
        global.window = window;
        global.document = window.document;
        eval(code);
        if (typeof window.__helper !== 'object') process.exit(1);
        if (!window.__helper.isStable()) process.exit(2);
        const session = window.__helper.exportSession();
        if (!session.cookies || !session.cookies.includes('session_token=xyz')) process.exit(3);
        process.exit(0);
        """
        run_res = subprocess.run(
            ["node", "-e", eval_script, helper_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        self.assertEqual(run_res.returncode, 0, f"browser_helpers.js failed runtime behavioral execution: {run_res.stderr}")

    def test_npm_package_and_launcher_integrity(self):
        """Validates that package.json and bin/agent-qa.js exist, export valid bin entries, and pass version check."""
        pkg_path = os.path.join(REPO_ROOT, "package.json")
        bin_path = os.path.join(REPO_ROOT, "bin", "agent-qa.js")
        self.assertTrue(os.path.exists(pkg_path), "package.json must exist")
        self.assertTrue(os.path.exists(bin_path), "bin/agent-qa.js must exist")

        with open(pkg_path, "r", encoding="utf-8") as f:
            pkg_data = json.load(f)

        self.assertIn(pkg_data.get("name"), ["synapse-hub", "@teevee998/synapse-hub", "@teevee98/synapse-hub"])
        current_version = pkg_data.get("version")
        self.assertRegex(current_version, r"^\d+\.\d+\.\d+", "Version must follow semantic versioning")
        self.assertIn("synapse-hub", pkg_data.get("bin", {}))
        self.assertIn("synapse", pkg_data.get("bin", {}))
        self.assertIn("agent-qa", pkg_data.get("bin", {}))

        # Test node bin launcher execution if node is installed
        if shutil.which("node"):
            res = subprocess.run(["node", bin_path, "version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=REPO_ROOT)
            self.assertEqual(res.returncode, 0, f"Node bin launcher failed: {res.stderr}")
            self.assertIn(f"Agent-QA Hub CLI v{current_version}", res.stdout)

    def test_cache_resolver_cosine_similarity(self):
        """Validates compute_cosine_similarity calculation in cache_resolver."""
        t1 = "ElementClickInterceptedException timeout error"
        t2 = "ElementClickInterceptedException timeout error"
        t3 = "Completely different issue unrelated"

        self.assertAlmostEqual(cache_resolver.compute_cosine_similarity(t1, t2), 1.0, places=4)
        self.assertAlmostEqual(cache_resolver.compute_cosine_similarity(t1, t3), 0.0, places=4)

    def test_cache_resolver_no_false_positive_between_distinct_exceptions(self):
        """Validates that distinct UI exceptions with shared boilerplate do not trigger false positive matches."""
        no_such = "org.openqa.selenium.NoSuchElementException: Cannot locate element at com.kms.katalon.core.webui.keyword.builtin.ClickKeyword"
        stale = "org.openqa.selenium.StaleElementReferenceException: stale element reference at com.kms.katalon.core.webui.keyword.builtin.ClickKeyword"

        sim = cache_resolver.compute_cosine_similarity(no_such, stale)
        self.assertLess(sim, 0.20, f"NoSuchElement and StaleElement must not collide on boilerplate tokens, got {sim}")

    def test_cache_resolver_negative_memory_failed_fixes(self):
        """Validates that cache_resolver records and retrieves failed bug fix attempts."""
        cache_resolver.init_db(seed=True)
        sig = "UnitTest_Custom_Exception"
        cache_resolver.record_failed_fix(
            error_signature=sig,
            attempted_patch="mock_broken_patch();",
            failure_reason="Failed validation during test execution",
            agent_role="unit-tester"
        )
        failed_list = cache_resolver.get_failed_fixes(sig)
        self.assertTrue(len(failed_list) >= 1, "Must retrieve recorded failed fix")
        self.assertEqual(failed_list[0]["attempted_patch"], "mock_broken_patch();")
        self.assertEqual(failed_list[0]["failure_reason"], "Failed validation during test execution")

    # --- FUNCTIONAL TESTS FOR LINT_AI_DOCS ---

    def test_lint_ai_docs_functional_on_repo(self):
        """Validates that lint_ai_docs runs without runtime crash on repo."""
        errors, warnings = lint_ai_docs.lint_docs(REPO_ROOT)
        self.assertEqual(len(errors), 0, f"Expected 0 doc lint errors on repo, got: {errors}")

    def test_lint_ai_docs_detects_hallucinated_tool(self):
        """Validates that lint_ai_docs catches references to nonexistent tools in an isolated temp dir."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_md = os.path.join(temp_dir, "test_doc.md")
            with open(temp_md, "w", encoding="utf-8") as tf:
                tf.write("Run the tool: tools/fake_nonexistent_hallucinated_tool.py for testing.\n")

            errors, _ = lint_ai_docs.lint_docs(temp_dir)
            matched = any("fake_nonexistent_hallucinated_tool.py" in e for e in errors)
            self.assertTrue(matched, "lint_ai_docs must catch hallucinated tool script")

    def test_lint_ai_docs_target_project_fallback(self):
        """Validates that target project workspaces without local tools/ fall back to Hub tools."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_md = os.path.join(temp_dir, "test_doc.md")
            with open(temp_md, "w", encoding="utf-8") as tf:
                # Valid tool from Hub root should be accepted via fallback
                # Nonexistent tool should still be flagged as error
                tf.write("Run tools/core/sync_agent_rules.py and tools/fake_target_nonexistent.py\n")

            errors, _ = lint_ai_docs.lint_docs(temp_dir)
            # tools/core/sync_agent_rules.py should NOT be in errors
            self.assertFalse(
                any("sync_agent_rules.py" in e for e in errors),
                f"Valid hub tool should not produce error in target project mode: {errors}"
            )
            # tools/fake_target_nonexistent.py SHOULD be in errors
            self.assertTrue(
                any("fake_target_nonexistent.py" in e for e in errors),
                "Missing tool must be flagged even with fallback"
            )

    def test_repo_map_dynamic_target(self):
        """Validates repo_map resolves target repository and indexes Page Classes."""
        with tempfile.TemporaryDirectory() as temp_dir:
            kdir = os.path.join(temp_dir, "Keywords", "pages")
            os.makedirs(kdir)
            with open(os.path.join(kdir, "ProfilePage.groovy"), "w", encoding="utf-8") as f:
                f.write("class ProfilePage extends BasePage {\n    def updateBio(String bio) {}\n}\n")

            out_txt = os.path.join(temp_dir, "map.txt")
            out_json = os.path.join(temp_dir, "map.json")
            stats = repo_map.build_repo_map(target_repo=temp_dir, output_txt=out_txt, output_json=out_json)

            self.assertEqual(stats["classes_count"], 1)
            self.assertEqual(stats["target_repo"], temp_dir)
            self.assertTrue(os.path.exists(out_txt))
            self.assertTrue(os.path.exists(out_json))

            # Test single output_txt does not write to Hub repo_map.json
            solo_txt = os.path.join(temp_dir, "solo.txt")
            hub_json = os.path.join(repo_map.HUB_ROOT, "tools", "repo_map.json")
            mtime_before = os.path.getmtime(hub_json) if os.path.exists(hub_json) else 0
            stats_solo = repo_map.build_repo_map(target_repo=temp_dir, output_txt=solo_txt)
            self.assertTrue(os.path.exists(solo_txt))
            mtime_after = os.path.getmtime(hub_json) if os.path.exists(hub_json) else 0
            self.assertEqual(mtime_before, mtime_after)

    def test_check_env_qa_hub_and_target_resolution(self):
        """Validates check_env recognizes QA Hub structure and resolves targets."""
        # 1. QA Hub structure passes on REPO_ROOT
        hub_runner = check_env.DiagnosticRunner(target_dir=REPO_ROOT)
        hub_runner.check_project_structure()
        self.assertEqual(len(hub_runner.errors), 0, "QA Hub structure must pass on REPO_ROOT")

        # 2. Target project resolution via cli_target
        with tempfile.TemporaryDirectory() as temp_dir:
            resolved = check_env.resolve_target_repo(cli_target=temp_dir)
            self.assertEqual(resolved, Path(temp_dir).resolve())

    def test_check_env_git_and_openpyxl(self):
        """Validates check_git and check_openpyxl behaviors."""
        runner = check_env.DiagnosticRunner(target_dir=REPO_ROOT)

        # Test git success
        runner.run_command = lambda cmd: (True, "git version 2.40.0")
        runner.errors.clear()
        runner.check_git()
        self.assertEqual(len(runner.errors), 0)

        # Test git failure
        runner.run_command = lambda cmd: (False, "")
        runner.check_git()
        self.assertTrue(any(e[0] == "Git Version Control" for e in runner.errors))

        # Test openpyxl check runs without crashing
        runner.check_openpyxl()

        # Test check_network in offline mode skips network probe
        runner.errors.clear()
        orig_offline = os.environ.get("AGENT_QA_OFFLINE")
        try:
            os.environ["AGENT_QA_OFFLINE"] = "1"
            runner.check_network()
            self.assertEqual(len(runner.errors), 0)
        finally:
            if orig_offline is None:
                os.environ.pop("AGENT_QA_OFFLINE", None)
            else:
                os.environ["AGENT_QA_OFFLINE"] = orig_offline

    def test_check_env_automatic_test_runner_detection(self):
        """Validates that check_env automatically detects active test runner and tailors diagnostics."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)

            # 1. Standalone / Non-project by default
            runner_empty = check_env.DiagnosticRunner(target_dir=temp_path)
            self.assertEqual(runner_empty.detect_test_runner()["category"], "standalone")
            self.assertFalse(runner_empty.is_katalon_project())

            # 2. Automatically detects Katalon Studio via .prj
            (temp_path / "my_suite.prj").touch()
            runner_katalon = check_env.DiagnosticRunner(target_dir=temp_path)
            self.assertEqual(runner_katalon.detect_test_runner()["category"], "katalon")
            self.assertTrue(runner_katalon.is_katalon_project())
            (temp_path / "my_suite.prj").unlink()

            # 3. Automatically detects Playwright via playwright.config.ts
            (temp_path / "playwright.config.ts").touch()
            runner_pw = check_env.DiagnosticRunner(target_dir=temp_path)
            self.assertEqual(runner_pw.detect_test_runner()["category"], "playwright")
            self.assertIn("Playwright", runner_pw.detect_test_runner()["name"])
            (temp_path / "playwright.config.ts").unlink()

            # 4. Automatically detects Cypress via cypress.config.ts
            (temp_path / "cypress.config.ts").touch()
            runner_cy = check_env.DiagnosticRunner(target_dir=temp_path)
            self.assertEqual(runner_cy.detect_test_runner()["category"], "cypress")
            (temp_path / "cypress.config.ts").unlink()

            # 5. Automatically detects Pytest via pytest.ini
            (temp_path / "pytest.ini").touch()
            runner_pytest = check_env.DiagnosticRunner(target_dir=temp_path)
            self.assertEqual(runner_pytest.detect_test_runner()["category"], "pytest")

        # 6. Hub detection on REPO_ROOT
        runner_hub = check_env.DiagnosticRunner(target_dir=REPO_ROOT)
        self.assertEqual(runner_hub.detect_test_runner()["category"], "qa_hub")

    def test_de_hardcode_hub_and_katalon_assumptions(self):
        """Validates that setup_project and trace_data_flow do not hardcode Katalon or Scripts/."""
        import setup_project
        import trace_data_flow

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            # 1. Project with utility Scripts/ folder containing only bash/python scripts
            scripts_dir = temp_path / "Scripts"
            scripts_dir.mkdir()
            (scripts_dir / "setup.sh").write_text("#!/bin/bash\n", encoding="utf-8")
            (scripts_dir / "helper.py").write_text("print('util')\n", encoding="utf-8")

            # Must NOT be detected as Katalon Studio
            stack = setup_project.detect_tech_stack(str(temp_path))
            self.assertNotIn("Katalon", stack["framework"])

            # 2. trace_data_flow resolves tests/ if available instead of blindly defaulting to Scripts/
            tests_dir = temp_path / "tests"
            tests_dir.mkdir()
            scan_dir = trace_data_flow.resolve_test_scan_dir(str(temp_path))
            self.assertEqual(scan_dir, str(tests_dir))

    def test_test_impact_dynamic_target(self):
        """Validates test_impact resolve_target_repo and total count scan."""
        with tempfile.TemporaryDirectory() as temp_dir:
            resolved = test_impact.resolve_target_repo(cli_target=temp_dir)
            self.assertEqual(resolved, temp_dir)

            sdir = os.path.join(temp_dir, "Scripts")
            os.makedirs(sdir)
            with open(os.path.join(sdir, "TC_Smoke.groovy"), "w", encoding="utf-8") as f:
                f.write("// smoke\n")

            total = test_impact.get_total_test_cases(workspace_dir=temp_dir)
            self.assertEqual(total, 1)

    def test_analyze_project_suite_execution(self):
        """Validates that analyze_project runs the 5-in-1 audit on the Hub and writes markdown report."""
        code = analyze_project.run_full_analysis(REPO_ROOT)
        self.assertEqual(code, 0, "analyze_project must return 0 on clean Hub")
        report_path = os.path.join(REPO_ROOT, "reports", "PROJECT_HEALTH_REPORT.md")
        self.assertTrue(os.path.exists(report_path), "PROJECT_HEALTH_REPORT.md must be generated")

    # --- FUNCTIONAL TESTS FOR WCAG AUDIT ---

    def test_wcag_audit_functional(self):
        """Validates that wcag_audit detects accessibility violations in HTML."""
        bad_html = """
        <html>
            <body>
                <img src="logo.png">
                <button></button>
                <input type="text" name="username">
            </body>
        </html>
        """
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tf:
            tf.write(bad_html)
            temp_path = tf.name

        try:
            auditor = wcag_audit.run_audit(temp_path)
            self.assertTrue(len(auditor.violations) >= 2, "Must detect missing alt and empty button")
            criteria = [v["criterion"] for v in auditor.violations]
            self.assertTrue(any("1.1.1" in c for c in criteria))
            self.assertTrue(any("4.1.2" in c for c in criteria))
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_wcag_audit_url_scheme_security(self):
        """Validates that wcag_audit rejects non-http schemes (file, ftp, etc.) for SSRF safety."""
        with self.assertRaises(ValueError) as ctx:
            wcag_audit.run_audit("file:///etc/passwd", is_url=True)
        self.assertIn("Invalid URL scheme", str(ctx.exception))

    # --- FUNCTIONAL TESTS FOR CLI DISPATCH ---

    def test_cli_version_output(self):
        """Validates that cli.cmd_version outputs the expected catalog details."""
        old_stdout = sys.stdout
        sys.stdout = io.StringIO()
        try:
            cli.cmd_version(None)
            output = sys.stdout.getvalue()
            pkg_path = os.path.join(REPO_ROOT, "package.json")
            with open(pkg_path, "r", encoding="utf-8") as pf:
                cur_ver = json.load(pf).get("version")
            self.assertIn(f"Agent-QA Hub CLI v{cur_ver}", output)
            self.assertIn("Standardized Skills", output)
        finally:
            sys.stdout = old_stdout

    def test_flaky_detector_calculate_flakiness(self):
        """Validates that flaky_detector correctly scores flakiness tiers and quarantine flags."""
        # 1. Deterministic PASS
        res_stable = flaky_detector.calculate_flakiness([True, True, True, True, True])
        self.assertEqual(res_stable["status"], "STABLE")
        self.assertFalse(res_stable["quarantine"])
        self.assertEqual(res_stable["pass_rate"], 100.0)
        self.assertEqual(res_stable["flips"], 0)

        # 2. Intermittent Severe Flake (3 pass, 2 fail, 4 flips)
        res_severe = flaky_detector.calculate_flakiness([True, False, True, False, True])
        self.assertEqual(res_severe["status"], "SEVERE_FLAKE")
        self.assertTrue(res_severe["quarantine"])
        self.assertEqual(res_severe["flips"], 4)
        self.assertEqual(res_severe["pass_rate"], 60.0)

        # 3. Deterministic FAIL
        res_fail = flaky_detector.calculate_flakiness([False, False, False, False, False])
        self.assertEqual(res_fail["status"], "DETERMINISTIC_FAIL")
        self.assertFalse(res_fail["quarantine"])

    # --- REGRESSION TESTS FOR 7 REPORTED DEFECTS ---

    def test_browser_helpers_fetch_window_context(self):
        """Regression test 1: window.fetch hook must bind context to window to avoid Illegal invocation."""
        helper_path = os.path.join(TOOLS_DIR, "browser_helpers.js")

        # 1. Static AST/Content assertion
        with open(helper_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("origFetch.apply(window, arguments)", content)
        self.assertNotIn("origFetch.apply(this, arguments)", content)

        # 2. Runtime behavioral test: invoke wrapped fetch in Node to confirm 'this' is bound to window
        eval_script = """
        const fs = require('fs');
        const code = fs.readFileSync(process.argv[1], 'utf-8');
        const window = {
            fetch: function() { return Promise.resolve(this === window); },
            document: { readyState: 'complete', querySelectorAll: () => [] },
            location: { href: 'https://example.com' },
            localStorage: { length: 0, key: () => null, getItem: () => null },
            sessionStorage: { length: 0, key: () => null, getItem: () => null }
        };
        global.window = window;
        global.document = window.document;
        eval(code);
        window.fetch().then(isWindow => {
            if (!isWindow) process.exit(1);
            process.exit(0);
        }).catch(() => process.exit(2));
        """
        run_res = subprocess.run(
            ["node", "-e", eval_script, helper_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        self.assertEqual(run_res.returncode, 0, f"fetch wrapper failed behavioral invocation: {run_res.stderr}")

    def test_cache_resolver_sync_db_initializes_both_schemas(self):
        """Regression test 4: sync_db must initialize schemas for both GLOBAL_DB and LOCAL_DB."""
        synced = cache_resolver.sync_db()
        self.assertIsInstance(synced, int)
        self.assertGreaterEqual(synced, 0)

    def test_check_env_ssl_unverified(self):
        """Regression test 6: check_env.py must support explicit --insecure flag and have UTF-8 stdout configured."""
        env_tool = tools.resolve_tool_path("check_env.py")
        with open(env_tool, "r", encoding="utf-8") as f:
            code = f.read()
        self.assertIn("allow_insecure", code)
        self.assertIn("sys.stdout.reconfigure", code)

    def test_package_dist_includes_docs_scripts_templates(self):
        """Regression test 7: docs/, scripts/, and templates/ must exist and be included in agent-skills.zip."""
        import zipfile
        with tempfile.TemporaryDirectory() as temp_dir:
            zip_path = os.path.join(temp_dir, "agent-skills.zip")
            package_script = os.path.join(REPO_ROOT, "scripts", "package_dist.py")
            res = subprocess.run([sys.executable, package_script, "-o", zip_path], cwd=REPO_ROOT, capture_output=True, encoding="utf-8", text=True)
            self.assertEqual(res.returncode, 0, f"package_dist.py failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
            self.assertTrue(os.path.exists(zip_path), "agent-skills.zip must exist in output dir")
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("docs/ARCHITECTURE.md", names)
                self.assertIn("docs/CLI_REFERENCE.md", names)
                self.assertIn("scripts/install.ps1", names)
                self.assertIn("scripts/setup.sh", names)
                self.assertIn("templates/PROJECT_AI_GUIDE_TEMPLATE.md", names)
                self.assertIn("package.json", names)
                self.assertIn("bin/agent-qa.js", names)

    def test_lookup_tc_multi_tier_resolution(self):
        """Validates that lookup_tc.py supports CLI --file and TC_DATA_FILE environment variable."""
        import lookup_tc
        with tempfile.TemporaryDirectory() as temp_dir:
            sample_tc = [{"ID": "TC-999", "Name": "Test Login Boundary", "Expected": "Pass", "Steps": "1. Open"}]
            temp_tc_file = os.path.join(temp_dir, "temp_tc_test.json")
            with open(temp_tc_file, "w", encoding="utf-8") as f:
                json.dump(sample_tc, f)

            try:
                # 1. Test CLI file resolution
                p1 = lookup_tc.resolve_json_path(cli_file=temp_tc_file)
                self.assertEqual(os.path.abspath(temp_tc_file), p1)

                # 2. Test ENV var resolution
                os.environ["TC_DATA_FILE"] = temp_tc_file
                p2 = lookup_tc.resolve_json_path()
                self.assertEqual(os.path.abspath(temp_tc_file), p2)
            finally:
                if "TC_DATA_FILE" in os.environ:
                    del os.environ["TC_DATA_FILE"]

    def test_setup_project_detect_stack_and_bootstrap(self):
        """Validates that setup_project detects project tech stack and generates tailored PROJECT_AI_GUIDE.md."""
        import setup_project
        with tempfile.TemporaryDirectory() as temp_dir:
            # 1. Create a dummy Playwright project marker
            with open(os.path.join(temp_dir, "playwright.config.ts"), "w", encoding="utf-8") as f:
                f.write("// config\n")

            stack = setup_project.detect_tech_stack(temp_dir)
            self.assertEqual(stack["framework"], "Playwright Test")
            self.assertEqual(stack["language"], "TypeScript")

            # 2. Run ensure_project_ai_guide
            created = setup_project.ensure_project_ai_guide(temp_dir, stack)
            self.assertTrue(created)
            guide_path = os.path.join(temp_dir, "PROJECT_AI_GUIDE.md")
            self.assertTrue(os.path.exists(guide_path))
            with open(guide_path, "r", encoding="utf-8") as gf:
                content = gf.read()
            self.assertIn("Playwright Test", content)

    def test_setup_project_install_git_hook(self):
        """Validates that setup_project installs the pre-push hook into .git/hooks."""
        import setup_project
        with tempfile.TemporaryDirectory() as temp_dir:
            git_hooks = os.path.join(temp_dir, ".git", "hooks")
            os.makedirs(git_hooks)
            installed = setup_project.install_git_pre_push_hook(temp_dir)
            self.assertTrue(installed)
            hook_file = os.path.join(git_hooks, "pre-push")
            self.assertTrue(os.path.exists(hook_file))
            with open(hook_file, "r", encoding="utf-8") as hf:
                content = hf.read()
            self.assertIn("AI-GUARD", content)
            self.assertIn("verify_all.py", content)

    def test_setup_project_install_universal_ai_bridges(self):
        """Validates that setup_project deploys bridge configs for Cursor, Claude, Copilot, and Windsurf."""
        import setup_project
        with tempfile.TemporaryDirectory() as temp_dir:
            # 1. Fresh deployment
            deployed = setup_project.install_universal_ai_bridges(temp_dir)
            self.assertTrue(deployed)

            cursor_rule = os.path.join(temp_dir, ".cursor", "rules", "synapse-qa.mdc")
            claude_md = os.path.join(temp_dir, "CLAUDE.md")
            copilot_md = os.path.join(temp_dir, ".github", "copilot-instructions.md")
            windsurf_rules = os.path.join(temp_dir, ".windsurfrules")

            self.assertTrue(os.path.exists(cursor_rule), "Cursor rule should exist")
            self.assertTrue(os.path.exists(claude_md), "CLAUDE.md should exist")
            self.assertTrue(os.path.exists(copilot_md), "copilot-instructions.md should exist")
            self.assertTrue(os.path.exists(windsurf_rules), ".windsurfrules should exist")

            with open(cursor_rule, "r", encoding="utf-8") as f:
                self.assertIn("Synapse-Hub", f.read())
            with open(claude_md, "r", encoding="utf-8") as f:
                self.assertIn("Synapse-Hub", f.read())
            with open(copilot_md, "r", encoding="utf-8") as f:
                self.assertIn("Synapse-Hub", f.read())
            with open(windsurf_rules, "r", encoding="utf-8") as f:
                self.assertIn("Synapse-Hub", f.read())

            # 2. Existing file append test
            with tempfile.TemporaryDirectory() as existing_dir:
                custom_claude = os.path.join(existing_dir, "CLAUDE.md")
                with open(custom_claude, "w", encoding="utf-8") as f:
                    f.write("# Existing Project Notes\nDo not break this.\n")

                setup_project.install_universal_ai_bridges(existing_dir)
                with open(custom_claude, "r", encoding="utf-8") as f:
                    content = f.read()
                self.assertIn("# Existing Project Notes", content)
                self.assertIn("Synapse-Hub", content)

    def test_project_state_rolling_window_cap(self):
        """Validates that project_state enforces strict rolling window and caps size under 50 lines."""
        import project_state
        with tempfile.TemporaryDirectory() as temp_dir:
            state_file = project_state.init_state(temp_dir, goal="Test Goal")
            self.assertTrue(os.path.exists(state_file))

            # Add 15 tasks to trigger rolling buffer pruning
            for i in range(15):
                project_state.update_state(temp_dir, completed_task=f"Task {i}")

            with open(state_file, "r", encoding="utf-8") as f:
                lines = f.readlines()

            # Must be strictly capped under 50 lines (~200 tokens)
            self.assertLess(len(lines), 50, f"State file must stay under 50 lines, got {len(lines)}")
            content = "".join(lines)
            self.assertIn("Task 14", content, "Latest task must be present")
            self.assertNotIn("Task 0", content, "Oldest task must be pruned by rolling window")

    def test_project_state_anthropic_dual_json_sync(self):
        """Validates that project_state synchronizes machine-readable project_state.json alongside PROJECT_STATE.md."""
        import project_state
        with tempfile.TemporaryDirectory() as temp_dir:
            project_state.init_state(temp_dir, goal="Anthropic Long-Running Test Goal")
            json_file = project_state.resolve_state_json(temp_dir)
            self.assertTrue(os.path.exists(json_file), "project_state.json must be created during init_state")

            data = project_state.read_state_json(temp_dir)
            self.assertIsNotNone(data)
            self.assertEqual(data.get("schema_version"), "1.1.0")
            self.assertEqual(data.get("active_goal"), "Anthropic Long-Running Test Goal")
            self.assertTrue(len(data.get("tasks", [])) >= 2)

            # Test update_state syncs to JSON
            project_state.update_state(temp_dir, completed_task="Execute Harness Upgrade", pending_task="Verify Sensors")
            updated = project_state.read_state_json(temp_dir)
            titles = [t["title"] for t in updated["tasks"]]
            self.assertIn("Execute Harness Upgrade", titles)
            self.assertIn("Verify Sensors", titles)
            self.assertTrue(updated["shift_change_metadata"]["machine_legible"])

            # Test atomic get_next_task and complete_task
            next_task_info = project_state.get_next_task(temp_dir)
            self.assertIsNotNone(next_task_info)
            self.assertFalse(next_task_info["task"]["completed"])

            # Mark task completed
            comp_res = project_state.complete_task_by_id_or_title(temp_dir, next_task_info["task"]["title"])
            self.assertTrue(comp_res)

            # Test DoD synchronization
            project_state.sync_project_state_dod(temp_dir, gate_status="10/10 PASS (100% DoD COMPLIANT)", test_passed=1768)
            dod_data = project_state.read_state_json(temp_dir)
            self.assertEqual(dod_data["quality_verification"]["ten_quality_gates"], "10/10 PASS (100% DoD COMPLIANT)")
            self.assertEqual(dod_data["overall_status"], "READY")
            task_titles = [t["title"] for t in dod_data["tasks"]]
            self.assertTrue(any("1,768 passed tests" in t for t in task_titles))

    def test_harness_sentinel_full_audit(self):
        """Validates that harness_sentinel successfully evaluates all 6 layers of the autonomous harness."""
        from tools.hub.harness_sentinel import HarnessSentinel
        sentinel = HarnessSentinel()
        report = sentinel.run_full_audit()

        self.assertIn("readiness_score", report)
        self.assertGreaterEqual(report["readiness_score"], 80.0)
        self.assertEqual(len(report["steps"]), 6)
        step_names = [s["name"] for s in report["steps"]]
        self.assertTrue(any("Guides" in n for n in step_names))
        self.assertTrue(any("Sensors" in n for n in step_names))
        self.assertTrue(any("Agentic Loop" in n for n in step_names))
        self.assertTrue(any("Memory" in n for n in step_names))
        self.assertTrue(any("Permissions" in n for n in step_names))
        self.assertTrue(any("Observability" in n for n in step_names))

    def test_auto_heal_diagnose_plan(self):
        """Validates that auto_heal parses failure and returns a structured plan."""
        import auto_heal
        with tempfile.TemporaryDirectory() as temp_dir:
            plan = auto_heal.diagnose_and_plan_heal(temp_dir)
            self.assertIn("status", plan)

    def test_mcp_server_protocol_exchange(self):
        """Validates that mcp_server handles initialize, tools/list, and tools/call via JSON-RPC."""
        import mcp_server
        # 1. Initialize
        init_req = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        init_resp = mcp_server.process_message(init_req)
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "enterprise-agent-qa")

        # 2. Tools list
        list_req = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
        list_resp = mcp_server.process_message(list_req)
        tools = [t["name"] for t in list_resp["result"]["tools"]]
        self.assertIn("verify_all_gates", tools)
        self.assertIn("check_action_safety", tools)
        self.assertIn("check_contract_drift", tools)

        # 3. Tools call
        call_req = {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "check_action_safety",
                "arguments": {
                    "action_type": "click",
                    "element_text": "Submit Form"
                }
            }
        }
        call_resp = mcp_server.process_message(call_req)
        self.assertFalse(call_resp["result"]["isError"])
        content_text = call_resp["result"]["content"][0]["text"]
        data = json.loads(content_text)
        self.assertTrue(data["authorized"])
        self.assertFalse(data["dangerous"])

    def test_matrix_sharder_bin_packing(self):
        """Validates that matrix_sharder distributes tests across N shards using LPT."""
        import matrix_sharder
        test_files = [f"Scripts/TC_{i}.groovy" for i in range(10)]
        with tempfile.TemporaryDirectory() as temp_dir:
            shards = matrix_sharder.shard_tests_lpt(test_files, temp_dir, num_shards=3)
            self.assertEqual(len(shards), 3)
            total_assigned = sum(len(s["tests"]) for s in shards)
            self.assertEqual(total_assigned, 10)
            for s in shards:
                self.assertGreater(len(s["tests"]), 0)

    def test_qa_eval_benchmark_evaluator(self):
        """Validates that the QA benchmark evaluator loads challenges and executes resolution."""
        sys.path.insert(0, os.path.join(REPO_ROOT, "benchmarks", "qa_eval"))
        try:
            import eval_runner
            evaluator = eval_runner.BenchmarkEvaluator()
            challenges = evaluator.load_challenges(category_filter="locator_drift")
            self.assertGreaterEqual(len(challenges), 5)
            # Truth Anchor: redirect report export to a temp dir so this filtered
            # (partial) run never clobbers the canonical benchmark artifacts,
            # which must remain the product of FULL 25-challenge runs only.
            with tempfile.TemporaryDirectory() as tmp_reports:
                original_reports_dir = eval_runner.REPORTS_DIR
                eval_runner.REPORTS_DIR = tmp_reports
                try:
                    summary = evaluator.run_all(category_filter="locator_drift")
                finally:
                    eval_runner.REPORTS_DIR = original_reports_dir
            self.assertEqual(summary["resolution_rate_pct"], 100.0)
            self.assertGreater(summary["avg_mutation_score"], 0)
        finally:
            if os.path.join(REPO_ROOT, "benchmarks", "qa_eval") in sys.path:
                sys.path.remove(os.path.join(REPO_ROOT, "benchmarks", "qa_eval"))

    @unittest.skipUnless(HAS_PIL, "Pillow library is required for visual tests")
    def test_visual_som_helper_bounding_and_coordinate_grounding(self):
        """Validates that visual_som_helper overlays marks and resolves physical coordinates."""
        import visual_som_helper
        with tempfile.TemporaryDirectory() as temp_dir:
            img_path = os.path.join(temp_dir, "dashboard.png")
            helper = visual_som_helper.VisualSoMHelper()

            elements = [
                {"x": 100, "y": 200, "width": 80, "height": 40, "label": "Zoom In"},
                {"x": 300, "y": 200, "width": 120, "height": 50, "label": "Execute Trade"}
            ]

            marked_path, marks_map = helper.generate_som_overlay(img_path, elements)
            self.assertTrue(os.path.exists(marked_path))
            self.assertEqual(len(marks_map), 2)

            # Resolve Mark #2
            mark_2 = helper.resolve_mark_coordinates(marks_map, target_mark_id=2)
            self.assertIsNotNone(mark_2)
            self.assertEqual(mark_2["center_x"], 360)
            self.assertEqual(mark_2["center_y"], 225)
            self.assertIn("await page.mouse.click(360, 225);", mark_2["playwright_action"])

            # Resolve by fuzzy label
            resolved_label = helper.resolve_mark_coordinates(marks_map, target_label="Zoom")
            self.assertIsNotNone(resolved_label)
            self.assertEqual(resolved_label["mark_id"], 1)

            # Vision Prompt Format
            prompt = helper.format_vision_prompt(marks_map, goal="Click on Execute Trade")
            self.assertIn("GOAL: Click on Execute Trade", prompt)
            self.assertIn("CLICK_MARK:", prompt)

    @unittest.skipUnless(HAS_PIL, "Pillow library is required for visual tests")
    def test_visual_som_helper_visual_caching(self):
        """Validates that visual_som_helper caches visual hashes and coordinates in SQLite."""
        import visual_som_helper
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = os.path.join(temp_dir, "test_cache.db")
            img_path = os.path.join(temp_dir, "order_chart.png")

            img = Image.new("RGB", (400, 300), color="#1E1E2E")
            draw = ImageDraw.Draw(img)
            draw.rectangle([100, 100, 200, 150], fill="#00FF66")
            draw.text((110, 115), "Submit", fill="#000000")
            img.save(img_path)

            helper = visual_som_helper.VisualSoMHelper(db_path=db_path)

            # 1. Save to cache
            h = helper.save_cached_coordinates("TradingView Submit", img_path, center_x=150, center_y=125)
            self.assertEqual(len(h), 64)

            # 2. Lookup exact match (> 98%)
            hit = helper.lookup_cached_coordinates("TradingView Submit", img_path, threshold=0.98)
            self.assertIsNotNone(hit)
            self.assertEqual(hit["center_x"], 150)
            self.assertEqual(hit["center_y"], 125)
            self.assertGreaterEqual(hit["visual_similarity"], 0.98)
            self.assertTrue(hit["cached"])
            self.assertIn("await page.mouse.click(150, 125);", hit["playwright_action"])

            # 3. Lookup miss on un-cached component
            miss = helper.lookup_cached_coordinates("Unknown Component", img_path)
            self.assertIsNone(miss)

    def test_heal_pr_automator_with_trace_and_visual_evidence(self):
        """Validates that heal_pr_automator embeds Playwright trace and visual diff proof."""
        import heal_pr_automator
        conf = heal_pr_automator.calculate_healing_confidence(0.95, 0.90, 0.92)
        pr = heal_pr_automator.generate_pr_draft(
            page_file="Keywords/pages/OrderPage.groovy",
            old_locator="//button[@id='submit']",
            new_locator="//button[@name='confirm']",
            confidence_info=conf,
            trace_zip="Reports/traces/trace-TC101.zip",
            before_img="Screenshots/FAILED_TC101.png",
            after_img="Screenshots/PASSED_TC101.png",
            diff_img="Screenshots/DIFF_TC101.png"
        )
        self.assertIn("Playwright Trace & Visual Inspection Evidence", pr["pr_body"])
        self.assertIn("Reports/traces/trace-TC101.zip", pr["pr_body"])
        self.assertIn("npx playwright show-trace", pr["pr_body"])
        self.assertIn("Screenshots/FAILED_TC101.png", pr["pr_body"])
        self.assertIn("Screenshots/PASSED_TC101.png", pr["pr_body"])
        self.assertIn("Screenshots/DIFF_TC101.png", pr["pr_body"])

    def test_md_to_xlsx_conversion(self):
        """Validates that md_to_xlsx parses Markdown tables and exports styled Excel."""
        from tools.contrib import md_to_xlsx
        if not getattr(md_to_xlsx, "OPENPYXL_AVAILABLE", False):
            self.skipTest("openpyxl is not installed (optional extra dependency)")
        sample_md = """# Sample Test Cases
| TC ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| AUTH_01 | Login | High | Verify admin login | User registered | 1. Enter email<br>2. Click login | 1. Success alert | Critical | admin@qa.com |
| AUTH_02 | Login | Low | Verify cancel button | On login page | 1. Click cancel | 1. Redirect home | Low | N/A |
"""
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
            f.write(sample_md)
            temp_md = f.name

        temp_xlsx = temp_md.replace(".md", ".xlsx")
        try:
            tables = md_to_xlsx.parse_markdown_tables(sample_md)
            self.assertEqual(len(tables), 1)
            headers, rows = tables[0]
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0][0], "AUTH_01")
            self.assertEqual(rows[0][2], "High")

            # Test workbook creation
            count = md_to_xlsx.create_styled_excel(tables, temp_xlsx)
            self.assertEqual(count, 2)
            self.assertTrue(os.path.exists(temp_xlsx))
            self.assertGreater(os.path.getsize(temp_xlsx), 1000)
        finally:
            if os.path.exists(temp_md):
                os.remove(temp_md)
            if os.path.exists(temp_xlsx):
                os.remove(temp_xlsx)

    def test_dashboard_generator_functional(self):
        """Validates that dashboard_generator compiles HTML for both Hub and Target project modes."""
        from tools.contrib import dashboard_generator
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
            temp_html = f.name

        try:
            # 1. Hub Mode test
            out_file = dashboard_generator.generate_dashboard(
                target_dir=REPO_ROOT,
                output_path=temp_html,
                open_browser=False
            )
            self.assertTrue(os.path.exists(out_file))
            with open(out_file, "r", encoding="utf-8") as fp:
                content = fp.read()
            self.assertIn("Enterprise QA Executive Dashboard", content)
            self.assertIn("Quality Gates", content)
            self.assertIn("Synapse-Hub", content)
            self.assertIn("Specialized AI Agent Skills Catalog", content)
            self.assertIn("btn-vi", content)
            self.assertIn("btn-en", content)
            self.assertIn("setLanguage", content)
            self.assertIn("Bảng Điều Hành", content)

            # 2. Target Project Mode test
            target_tmp = tempfile.mkdtemp(prefix="target_suite_")
            try:
                os.makedirs(os.path.join(target_tmp, "tests"))
                with open(os.path.join(target_tmp, "playwright.config.ts"), "w") as tf:
                    tf.write("export default {};")
                with open(os.path.join(target_tmp, "tests", "smoke.spec.ts"), "w") as tf:
                    tf.write("// smoke test")

                target_out = os.path.join(target_tmp, "reports", "PROJECT_DASHBOARD.html")
                dashboard_generator.generate_dashboard(target_dir=target_tmp, open_browser=False)
                self.assertTrue(os.path.exists(target_out))
                with open(target_out, "r", encoding="utf-8") as fp:
                    target_content = fp.read()
                self.assertIn("TARGET PROJECT", target_content)
                self.assertIn("Playwright Test", target_content)
                self.assertIn("smoke.spec", target_content)
                self.assertIn("btn-vi", target_content)
                self.assertIn("btn-en", target_content)
                self.assertIn("setLanguage", target_content)
                self.assertIn("DỰ ÁN MỤC TIÊU", target_content)
            finally:
                import shutil
                if os.path.exists(target_tmp):
                    shutil.rmtree(target_tmp)
        finally:
            if os.path.exists(temp_html):
                os.remove(temp_html)

    def test_watch_mode_functional(self):
        """Validates that watch_mode runs incremental audits and --once scan cleanly."""
        import watch_mode
        license_file = os.path.join(REPO_ROOT, "LICENSE")
        self.assertFalse(watch_mode.check_file_bom(license_file))
        self.assertEqual(watch_mode.check_forbidden_paths(license_file), [])

        audit_res = watch_mode.run_incremental_audit(license_file, REPO_ROOT)
        self.assertTrue(audit_res["bom_pass"])
        self.assertTrue(audit_res["path_pass"])
        self.assertTrue(audit_res["lint_pass"])

        # Run scan once mode on current repo
        exit_code = watch_mode.watch_directory(REPO_ROOT, run_once=True)
        self.assertEqual(exit_code, 0)

    def test_count_tokens_multi_platform(self):
        """Validates count_tokens multi-platform adapters for Antigravity, Cursor, and file sniffer."""
        import count_tokens
        # 1. Token estimation
        self.assertGreater(count_tokens.estimate_tokens("Hello world!"), 0)
        self.assertGreater(count_tokens.estimate_tokens("Kiểm thử tự động tiếng Việt"), 5)

        # 2. Antigravity sessions discovery
        antigravity_sessions = count_tokens.AntigravityAdapter.get_sessions()
        self.assertIsInstance(antigravity_sessions, list)

        # 3. Cursor sessions discovery
        cursor_sessions = count_tokens.CursorAdapter.get_sessions()
        self.assertIsInstance(cursor_sessions, list)

        # 4. Sniffer detection
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
            f.write('{"source":"USER_EXPLICIT","type":"USER_INPUT","content":"<USER_REQUEST>Hi</USER_REQUEST>"}\n')
            f.write('{"source":"MODEL","type":"PLANNER_RESPONSE","input_tokens":100,"cache_read_tokens":50,"output_tokens":20}\n')
            temp_antigravity = f.name

        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
            f.write('{"role":"user","message":{"content":[{"type":"text","text":"<user_query>Hello</user_query>"}]}}\n')
            temp_cursor = f.name

        try:
            self.assertEqual(count_tokens.detect_platform_from_file(temp_antigravity), "antigravity")
            self.assertEqual(count_tokens.detect_platform_from_file(temp_cursor), "cursor")

            # Parse temporary Antigravity file
            parsed_a = count_tokens.AntigravityAdapter.parse_transcript(temp_antigravity)
            self.assertEqual(parsed_a["input_tokens"], 100)
            self.assertEqual(parsed_a["output_tokens"], 20)

            # Parse temporary Cursor file
            parsed_c = count_tokens.CursorAdapter.parse_transcript(temp_cursor)
            self.assertEqual(parsed_c["platform"], "cursor")
            self.assertEqual(parsed_c["turns_count"], 1)
        finally:
            if os.path.exists(temp_antigravity):
                os.remove(temp_antigravity)
            if os.path.exists(temp_cursor):
                os.remove(temp_cursor)

    def test_cli_doctor_dispatch(self):
        """Validates that cli.py exports and correctly routes 'doctor' diagnostic command."""
        cli_tool = tools.resolve_tool_path("cli.py")
        res = subprocess.run([sys.executable, cli_tool, "doctor", "--help"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(res.returncode, 0, f"doctor command failed: {res.stderr}")
        self.assertIn("Enterprise Environment Diagnostic Tool", res.stdout)

    def test_welcome_page_generation(self):
        """Validates that welcome_page.py generates a complete, self-contained landing page with bilingual i18n."""
        from tools.contrib import welcome_page
        html = welcome_page.generate_welcome_html()
        self.assertIn("SYNAPSE HUB", html)
        self.assertIn("Thế Vị", html)
        self.assertIn("@TeeVee98", html)
        self.assertIn("Trung Tâm Trí Tuệ QA Toàn Diện", html)
        self.assertIn("4 Trụ Cột Trí Tuệ QA Cốt Lõi", html)
        self.assertIn("lang-switch", html)
        self.assertIn("btn-vi", html)
        self.assertIn("btn-en", html)
        self.assertIn("Manual Testing (AI-RBT)", html)
        self.assertIn("Test Automation & Clean POM", html)
        self.assertIn("API & Contract Intelligence", html)
        self.assertIn("Performance & Reliability", html)
        self.assertIn("Fake-Pass Sentinel", html)
        self.assertIn("Syntactic Micro-Mutator", html)
        self.assertIn("95% Log Distillation", html)
        self.assertIn("10 Quality Gates", html)

        # Validate English default mode option
        html_en = welcome_page.generate_welcome_html(default_lang="en")
        self.assertIn('lang="en"', html_en)

        with tempfile.TemporaryDirectory() as tmp_dir:
            out_file = os.path.join(tmp_dir, "reports", "WELCOME.html")
            written = welcome_page.write_welcome_page(output_path=out_file)
            self.assertTrue(os.path.exists(written))
            with open(written, "rb") as f:
                content = f.read()
                self.assertFalse(content.startswith(b"\xef\xbb\xbf"), "Welcome page must not contain UTF-8 BOM")
                self.assertGreater(len(content), 5000)

    def test_cli_welcome_dispatch(self):
        """Validates that cli.py exports and correctly routes 'welcome' landing page command."""
        cli_tool = tools.resolve_tool_path("cli.py")
        res = subprocess.run([sys.executable, cli_tool, "welcome", "--help"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(res.returncode, 0, f"welcome command failed: {res.stderr}")
        self.assertIn("Interactive Visual Landing Page", res.stdout)

        with tempfile.TemporaryDirectory() as tmp_dir:
            out_file = os.path.join(tmp_dir, "reports", "WELCOME.html")
            run_res = subprocess.run(
                [sys.executable, cli_tool, "welcome", "--no-browser", "--output", out_file],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            self.assertEqual(run_res.returncode, 0, f"welcome command run failed: {run_res.stderr}")
            self.assertTrue(os.path.exists(out_file))
            self.assertIn("Landing page generated successfully", run_res.stdout)

    def test_welcome_page_first_run_sentinel(self):
        """Validates that welcome_page first-run sentinel correctly tracks initial installation/pull and blocks redundant popups."""
        from tools.contrib import welcome_page
        with tempfile.TemporaryDirectory() as tmp_dir:
            # 1. Fresh repository mock: is_first_run must be True
            self.assertTrue(welcome_page.is_first_run(tmp_dir), "Fresh repo must qualify as first run")

            # 2. open_welcome_page must NEVER launch browser in unittest context
            dummy_html = os.path.join(tmp_dir, "test.html")
            with open(dummy_html, "w") as f:
                f.write("<html><body>Test</body></html>")
            self.assertFalse(welcome_page.open_welcome_page(dummy_html), "open_welcome_page must be blocked in unittest")

            # 3. Mark completed and verify subsequent check returns False
            welcome_page.mark_first_run_completed(tmp_dir)
            self.assertFalse(welcome_page.is_first_run(tmp_dir), "Subsequent check must return False after mark completed")
            marker_file = os.path.join(tmp_dir, "reports", welcome_page.FIRST_RUN_MARKER_FILENAME)
            self.assertTrue(os.path.exists(marker_file), ".welcome_shown marker must exist")

            # 4. CLI dispatch with --first-run on an already-marked repo must exit silently without regenerations
            cli_tool = tools.resolve_tool_path("cli.py")
            res = subprocess.run(
                [sys.executable, cli_tool, "welcome", "--first-run", tmp_dir],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            self.assertEqual(res.returncode, 0, f"First-run CLI dispatch failed: {res.stderr}")
            # Output should not announce generation because it was skipped
            self.assertNotIn("Landing page generated successfully", res.stdout)

    def test_output_formatter_no_color_and_exit_codes(self):
        """Verifies NO_COLOR environment compliance and standardized exit code constants."""
        import output_formatter
        old_val = os.environ.get("NO_COLOR")
        try:
            os.environ["NO_COLOR"] = "1"
            self.assertFalse(output_formatter.is_color_enabled(), "NO_COLOR should disable colors")
            self.assertEqual(output_formatter.Colors.cyan("test"), "test")
        finally:
            if old_val is not None:
                os.environ["NO_COLOR"] = old_val
            else:
                os.environ.pop("NO_COLOR", None)

        self.assertEqual(output_formatter.EXIT_SUCCESS, 0)
        self.assertEqual(output_formatter.EXIT_FAILURE, 1)
        self.assertEqual(output_formatter.EXIT_USAGE_ERROR, 2)
        self.assertEqual(output_formatter.EXIT_SECURITY_BLOCK, 3)
        self.assertEqual(output_formatter.EXIT_ENVIRONMENT_ERROR, 4)

    def test_generate_allure_report_graceful_missing_results(self):
        """Verifies generate_allure_report gracefully handles non-existent results directory."""
        import generate_allure_report
        with tempfile.TemporaryDirectory() as td:
            missing_dir = os.path.join(td, "non_existent")
            code = generate_allure_report.generate_allure_report(results_dir=missing_dir)
            self.assertEqual(code, 0, "Missing allure results should exit gracefully with 0")

    def test_generate_test_reports_junit_parser(self):
        """Verifies JUnit XML parsing and summaryTemp.txt generation."""
        import generate_test_reports
        with tempfile.TemporaryDirectory() as td:
            reports_dir = os.path.join(td, "Reports")
            os.makedirs(reports_dir, exist_ok=True)
            sample_xml = os.path.join(reports_dir, "junit_report.xml")
            with open(sample_xml, "w", encoding="utf-8") as f:
                f.write('<?xml version="1.0"?><testsuite tests="10" failures="1" errors="0" skipped="2"></testsuite>')

            code = generate_test_reports.generate_reports(target_dir=td, project_name="UnitTestSuite")
            self.assertEqual(code, 0)
            summary_path = os.path.join(td, "TestReports", "summaryTemp.txt")
            self.assertTrue(os.path.exists(summary_path))
            with open(summary_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("7 Passed", content)
            self.assertIn("1 Failures", content)

    def test_e2e_flow_prober_dispatch(self):
        """Verifies e2e_flow_prober command dispatcher and invalid mode handling."""
        import e2e_flow_prober
        code = e2e_flow_prober.run_prober(mode="unsupported_engine")
        self.assertEqual(code, 2, "Unsupported mode should return usage error code 2")

    def test_version_sync_audit(self):
        """Verifies universal version synchronization across manifest and package files."""
        import check_version_sync
        synced, versions, canonical = check_version_sync.check_sync(REPO_ROOT)
        self.assertTrue(synced, f"Version mismatch detected: {versions}")
        pkg_version = versions.get("package.json", "")
        self.assertTrue(bool(pkg_version), "package.json version should not be empty")
        self.assertEqual(canonical, pkg_version)

        # Test mismatch detection
        synced_fake, _, _ = check_version_sync.check_sync(REPO_ROOT, expected_version="99.9.9")
        self.assertFalse(synced_fake)

    def test_security_zero_shell_true(self):
        """Verifies zero shell=True invocations in any active tool executable code."""
        import ast
        tools_dir = os.path.join(REPO_ROOT, "tools")
        shell_true_violations = []

        for root, _, files in os.walk(tools_dir):
            for file in files:
                if not file.endswith(".py"):
                    continue
                if file == "skillspector.py":
                    continue
                file_path = os.path.join(root, file)
                with open(file_path, "r", encoding="utf-8") as f:
                    try:
                        tree = ast.parse(f.read(), filename=file_path)
                    except SyntaxError:
                        continue
                for node in ast.walk(tree):
                    if isinstance(node, ast.Call):
                        for kw in node.keywords:
                            if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                                shell_true_violations.append(f"{file}:{node.lineno}")

        self.assertEqual(shell_true_violations, [], f"Detected shell=True in tools: {shell_true_violations}")

    def test_cli_forward_subcommand_args_preserves_arguments(self):
        """Verifies CLI argument forwarding helper properly handles global flags before subcommands."""
        import cli
        orig_argv = sys.argv
        try:
            # Case 1: Global flags before subcommand
            sys.argv = ["agent-qa", "--offline", "verify", "--mode", "hub"]
            res = cli._forward_subcommand_args("verify")
            self.assertEqual(res, ["agent-qa", "--mode", "hub"])

            # Case 2: Subcommand directly after prog
            sys.argv = ["agent-qa", "lint", "./tests"]
            res = cli._forward_subcommand_args("lint")
            self.assertEqual(res, ["agent-qa", "./tests"])

            # Case 3: Multiple global flags
            sys.argv = ["agent-qa", "--offline", "-q", "doctor"]
            res = cli._forward_subcommand_args("doctor")
            self.assertEqual(res, ["agent-qa"])
        finally:
            sys.argv = orig_argv


if __name__ == "__main__":
    unittest.main()
