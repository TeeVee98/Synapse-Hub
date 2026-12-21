#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Deep unit tests for tools/setup_project.py (Stack Detection, AI Guide & Rule Deployment)
"""

import hashlib
import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import tools.core.setup_project as sp


class TestSetupProjectDeep(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="setup_proj_test_")

    def tearDown(self):
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_detect_tech_stack_katalon(self):
        # Create a dummy .prj file
        (Path(self.temp_dir) / "MyProj.prj").write_text("<project></project>", encoding="utf-8")
        stack = sp.detect_tech_stack(self.temp_dir)
        self.assertTrue("Katalon" in stack["framework"])
        self.assertEqual(stack["language"], "Groovy")

    def test_detect_tech_stack_playwright(self):
        p_dir = tempfile.mkdtemp(prefix="pw_")
        try:
            (Path(p_dir) / "playwright.config.ts").write_text("export default {}", encoding="utf-8")
            stack = sp.detect_tech_stack(p_dir)
            self.assertTrue("Playwright" in stack["framework"])
            self.assertEqual(stack["language"], "TypeScript")
        finally:
            if os.path.exists(p_dir):
                shutil.rmtree(p_dir)

    def test_detect_tech_stack_cypress(self):
        c_dir = tempfile.mkdtemp(prefix="cy_")
        try:
            (Path(c_dir) / "cypress.config.js").write_text("module.exports = {}", encoding="utf-8")
            stack = sp.detect_tech_stack(c_dir)
            self.assertTrue("Cypress" in stack["framework"])
            self.assertEqual(stack["language"], "JavaScript")
        finally:
            if os.path.exists(c_dir):
                shutil.rmtree(c_dir)

    def test_detect_tech_stack_pytest(self):
        py_dir = tempfile.mkdtemp(prefix="pytest_")
        try:
            (Path(py_dir) / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
            stack = sp.detect_tech_stack(py_dir)
            self.assertEqual(stack["framework"], "Pytest")
            self.assertEqual(stack["language"], "Python")
        finally:
            if os.path.exists(py_dir):
                shutil.rmtree(py_dir)

    def test_detect_tech_stack_negative_dependencies_and_empty_boundary(self):
        root = Path(self.temp_dir)
        self.assertEqual(sp._resolve_active_profile("auto", sp.detect_tech_stack(root)), "core")
        for folder in ("node_modules/pkg", "app/node_modules/pkg", ".venv/lib", "venv/lib",
                       ".git/hooks", "build/lib", "dist/runtime", ".agents/skills"):
            dep = root / folder / "driver.py"
            dep.parent.mkdir(parents=True)
            dep.write_text("import selenium.webdriver", encoding="utf-8")
            self.assertEqual(sp._resolve_active_profile("auto", sp.detect_tech_stack(root)), "core", folder)
        (root / "pytest.ini").touch()
        self.assertEqual(sp.detect_tech_stack(root)["framework"], "Pytest")

    def test_detect_tech_stack_negative_non_imports_and_invalid_source(self):
        root = Path(self.temp_dir)
        (root / "helpers.py").write_text("import pathlib", encoding="utf-8")
        self.assertEqual(sp._resolve_active_profile("auto", sp.detect_tech_stack(root)), "core")
        (root / "notes.py").write_text(
            '# import selenium\nhelp_text = "from selenium import webdriver"\nimport selenium_helpers\n',
            encoding="utf-8")
        (root / "incomplete.py").write_text("from selenium import (", encoding="utf-8")
        (root / "requirements.txt").write_text("# selenium\nselenium-tools==1.2\n", encoding="utf-8")
        self.assertEqual(sp._resolve_active_profile("auto", sp.detect_tech_stack(root)), "core")

    def test_detect_tech_stack_negative_linked_dependency(self):
        root = Path(self.temp_dir)
        (root / "linked.py").write_text("import selenium", encoding="utf-8")
        # Model a file link even on Windows hosts without symlink privileges.
        with patch.object(Path, "is_symlink", autospec=True, side_effect=lambda p: p.name == "linked.py"):
            self.assertEqual(sp._resolve_active_profile("auto", sp.detect_tech_stack(root)), "core")

    def test_detect_tech_stack_positive_nested_imports_and_cli_profile(self):
        root = Path(self.temp_dir)
        for i in range(15):
            (root / f"module_{i}.py").touch()
        tests = root / "tests"
        tests.mkdir()
        for source in ("from selenium.webdriver import Chrome", "import selenium as se",
                       "import os, selenium.webdriver", "from selenium import webdriver"):
            (tests / "driver.py").write_text(source, encoding="utf-8")
            stack = sp.detect_tech_stack(root)
            self.assertEqual(stack["framework"], "Selenium WebDriver", source)
            self.assertEqual(sp._resolve_active_profile("auto", stack), "selenium")

    def test_detect_tech_stack_positive_requirements(self):
        root = Path(self.temp_dir)
        for spec in ("selenium", "Selenium>=4.20.0", "  selenium [extra] == 4.0", "selenium; python_version > '3'"):
            (root / "requirements.txt").write_text(spec, encoding="utf-8")
            self.assertEqual(sp.detect_tech_stack(root)["framework"], "Selenium WebDriver", spec)

    def test_ensure_project_ai_guide(self):
        stack_info = {
            "name": "AcmePlatform",
            "framework": "Playwright Test",
            "language": "TypeScript",
            "page_dir": "src/pages",
            "test_dir": "tests",
            "run_cmd": "npx playwright test"
        }
        created = sp.ensure_project_ai_guide(self.temp_dir, stack_info, profile="standard")
        self.assertTrue(created)
        guide_file = os.path.join(self.temp_dir, "PROJECT_AI_GUIDE.md")
        self.assertTrue(os.path.exists(guide_file))
        with open(guide_file, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("AcmePlatform", content)

        # Second call does not overwrite existing guide
        created_again = sp.ensure_project_ai_guide(self.temp_dir, stack_info)
        self.assertFalse(created_again)

    def test_install_git_pre_push_hook(self):
        # Non-git directory -> skips safely
        self.assertFalse(sp.install_git_pre_push_hook(self.temp_dir))

        # Git directory -> installs hook
        git_dir = os.path.join(self.temp_dir, ".git")
        os.makedirs(git_dir, exist_ok=True)
        installed = sp.install_git_pre_push_hook(self.temp_dir)
        self.assertTrue(installed)
        hook_path = os.path.join(git_dir, "hooks", "pre-push")
        self.assertTrue(os.path.exists(hook_path))

    def test_resolve_target_repo(self):
        # Resolves explicit target
        res = sp.resolve_target_repo(cli_target=self.temp_dir)
        self.assertEqual(res, os.path.abspath(self.temp_dir))

        # Rejects self (Hub)
        with self.assertRaises(SystemExit):
            sp.resolve_target_repo(cli_target=sp.HUB_ROOT)

    def test_install_universal_ai_bridges_ide_selective(self):
        # 1. Cursor selective: installs only .cursor/rules/synapse-qa.mdc
        c_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, c_dir)
        sp.install_universal_ai_bridges(c_dir, ide="cursor")
        self.assertTrue(os.path.exists(os.path.join(c_dir, ".cursor", "rules", "synapse-qa.mdc")))
        self.assertFalse(os.path.exists(os.path.join(c_dir, "CLAUDE.md")))
        self.assertFalse(os.path.exists(os.path.join(c_dir, ".windsurfrules")))

        # 2. Claude selective: installs only CLAUDE.md
        cl_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cl_dir)
        sp.install_universal_ai_bridges(cl_dir, ide="claude")
        self.assertTrue(os.path.exists(os.path.join(cl_dir, "CLAUDE.md")))
        self.assertFalse(os.path.exists(os.path.join(cl_dir, ".cursor")))
        self.assertFalse(os.path.exists(os.path.join(cl_dir, ".windsurfrules")))

        # 3. Windsurf selective: installs only .windsurfrules
        w_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, w_dir)
        sp.install_universal_ai_bridges(w_dir, ide="windsurf")
        self.assertTrue(os.path.exists(os.path.join(w_dir, ".windsurfrules")))
        self.assertFalse(os.path.exists(os.path.join(w_dir, ".cursor")))
        self.assertFalse(os.path.exists(os.path.join(w_dir, "CLAUDE.md")))

        # 4. Codex selective: installs only AGENTS.md and .codex/config.toml
        cx_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cx_dir)
        sp.install_universal_ai_bridges(cx_dir, ide="codex")
        self.assertTrue(os.path.exists(os.path.join(cx_dir, "AGENTS.md")))
        self.assertTrue(os.path.exists(os.path.join(cx_dir, ".codex", "config.toml")))
        self.assertFalse(os.path.exists(os.path.join(cx_dir, "CLAUDE.md")))
        self.assertFalse(os.path.exists(os.path.join(cx_dir, ".cursor")))
        self.assertFalse(os.path.exists(os.path.join(cx_dir, ".windsurfrules")))
        agents_txt = (Path(cx_dir) / "AGENTS.md").read_text(encoding="utf-8")
        toml_txt = (Path(cx_dir) / ".codex" / "config.toml").read_text(encoding="utf-8")
        self.assertIn("synapse_verify", agents_txt)
        self.assertIn("[mcp_servers.synapse-hub]", toml_txt)

    def test_codex_negative_hub_guard_and_boundary_empty_target(self):
        """Negative & Boundary: rejects Hub root target and handles empty target/CLI dry-run safely."""
        with self.assertRaises(ValueError):
            sp.install_codex_skills(sp.HUB_ROOT)

        # Boundary: empty target directory without pre-existing .agents or .codex succeeds cleanly
        empty_dir = tempfile.mkdtemp(prefix="codex_empty_")
        self.addCleanup(shutil.rmtree, empty_dir)
        res = sp.install_codex_skills(empty_dir, profile="auto")
        self.assertGreater(len(res.installed_skills), 0)
        self.assertEqual(res.skipped_existing, [])

    def test_install_codex_skills_merge_idempotency_and_uninstall(self):
        """Codex skills deployment exports valid SKILL.md files, merges idempotently, and cleans up safely."""

        # Pre-existing custom AGENTS.md, .codex/config.toml, and custom user skill
        custom_agents = Path(self.temp_dir) / "AGENTS.md"
        custom_agents.write_text("# Team Rules\nKeep API tests fast.\n", encoding="utf-8")
        codex_dir = Path(self.temp_dir) / ".codex"
        codex_dir.mkdir(parents=True, exist_ok=True)
        custom_toml = codex_dir / "config.toml"
        custom_toml.write_text('model = "gpt-5-codex"\n', encoding="utf-8")
        custom_skill_dir = Path(self.temp_dir) / ".agents" / "skills" / "custom-user-skill"
        custom_skill_dir.mkdir(parents=True, exist_ok=True)
        (custom_skill_dir / "SKILL.md").write_text("---\nname: custom-user-skill\ndescription: Custom\n---\n", encoding="utf-8")

        sp.install_universal_ai_bridges(self.temp_dir, ide="codex")
        res1 = sp.install_codex_skills(self.temp_dir, profile="full")
        self.assertGreaterEqual(len(res1.installed_skills), 57)
        self.assertIn("custom-user-skill", res1.skipped_existing)

        # Verify exported SKILL.md starts cleanly with YAML frontmatter '---'
        pom_skill = Path(self.temp_dir) / ".agents" / "skills" / "clean-pom-crafter" / "SKILL.md"
        solo_skill = Path(self.temp_dir) / ".agents" / "skills" / "solo" / "SKILL.md"
        self.assertTrue(pom_skill.is_file())
        self.assertTrue(solo_skill.is_file())
        self.assertTrue(solo_skill.read_text(encoding="utf-8").lstrip().startswith("---"))

        # Verify idempotent second run does not duplicate MCP or AGENTS sections
        sp.install_universal_ai_bridges(self.temp_dir, ide="codex")
        agents_after = custom_agents.read_text(encoding="utf-8")
        toml_after = custom_toml.read_text(encoding="utf-8")
        self.assertIn("Keep API tests fast.", agents_after)
        self.assertEqual(agents_after.count("SYNAPSE-HUB CLIENT AI BRIDGE TEMPLATE"), 1)
        self.assertIn('model = "gpt-5-codex"', toml_after)
        self.assertEqual(toml_after.count("[mcp_servers.synapse-hub]"), 1)

        # Uninstall cleans Synapse-managed skills and Synapse-templated Codex files, preserving user custom assets
        ret = sp.uninstall_setup(self.temp_dir)
        self.assertEqual(ret, 0)
        self.assertTrue((custom_skill_dir / "SKILL.md").is_file(), "Custom user skill must be preserved")
        self.assertFalse(pom_skill.exists(), "Synapse-managed skill should be removed on uninstall")
        self.assertTrue(custom_agents.is_file(), "Custom user-authored AGENTS.md should not be deleted")
        self.assertTrue(custom_toml.is_file(), "Custom user-authored .codex/config.toml should not be deleted")

        # Pure Synapse-created dir gets AGENTS.md and .codex/config.toml cleanly removed on uninstall
        pure_dir = tempfile.mkdtemp(prefix="codex_pure_")
        self.addCleanup(shutil.rmtree, pure_dir)
        sp.install_universal_ai_bridges(pure_dir, ide="codex")
        sp.install_codex_skills(pure_dir, profile="auto")
        self.assertEqual(sp.uninstall_setup(pure_dir), 0)
        self.assertFalse((Path(pure_dir) / "AGENTS.md").exists())
        self.assertFalse((Path(pure_dir) / ".codex" / "config.toml").exists())

    def test_uninstall_cleans_managed_claude_and_windsurf_workflows_only(self):
        """Uninstall removes Synapse-managed .claude/commands and .windsurf/workflows while preserving user files."""
        import io
        from unittest import mock

        # Direct helper negative/boundary checks: missing dir returns 0; non-string/blank/missing entries ignored cleanly
        self.assertEqual(sp._cleanup_managed_workflow_dir(self.temp_dir, os.path.join(".claude", "commands"), "Claude"), 0)

        custom_claude_cmd = Path(self.temp_dir) / ".claude" / "commands" / "custom-team.md"
        custom_claude_cmd.parent.mkdir(parents=True, exist_ok=True)
        custom_claude_cmd.write_text("# Custom team command\n", encoding="utf-8")

        custom_ws_wf = Path(self.temp_dir) / ".windsurf" / "workflows" / "custom-wf.md"
        custom_ws_wf.parent.mkdir(parents=True, exist_ok=True)
        custom_ws_wf.write_text("# Custom windsurf workflow\n", encoding="utf-8")

        sp.install_universal_ai_bridges(self.temp_dir, ide="all")
        managed_claude = Path(self.temp_dir) / ".claude" / "commands" / "solo.md"
        managed_ws = Path(self.temp_dir) / ".windsurf" / "workflows" / "solo.md"
        self.assertTrue(managed_claude.is_file())
        self.assertTrue(managed_ws.is_file())

        # Inject non-string, whitespace, and non-existent entries into manifest to verify boundary guards
        claude_manifest = Path(self.temp_dir) / ".claude" / "commands" / ".synapse-managed.json"
        m_data = json.loads(claude_manifest.read_text(encoding="utf-8"))
        m_data["files"] = [123, "   ", "nonexistent.md", *m_data["files"]]
        claude_manifest.write_text(json.dumps(m_data), encoding="utf-8")

        err_buf = io.StringIO()
        with mock.patch("sys.stderr", err_buf):
            removed_claude = sp._cleanup_managed_workflow_dir(self.temp_dir, os.path.join(".claude", "commands"), "Claude")
        self.assertGreaterEqual(removed_claude, 1)
        self.assertEqual(err_buf.getvalue(), "", "Non-empty .claude/commands must not trigger rmdir error")
        self.assertFalse(managed_claude.exists(), "Managed .claude/commands/solo.md must be removed")
        self.assertFalse(claude_manifest.exists())
        self.assertTrue(custom_claude_cmd.is_file(), "Custom user .claude/commands file must be preserved")

        err_buf2 = io.StringIO()
        with mock.patch("sys.stderr", err_buf2):
            ret = sp.uninstall_setup(self.temp_dir)
        self.assertEqual(ret, 0)
        self.assertEqual(err_buf2.getvalue(), "", "Non-empty .windsurf/workflows must not trigger rmdir error")
        self.assertFalse(managed_ws.exists(), "Managed .windsurf/workflows/solo.md must be removed on uninstall")
        self.assertFalse((Path(self.temp_dir) / ".windsurf" / "workflows" / ".synapse-managed.json").exists())
        self.assertTrue(custom_ws_wf.is_file(), "Custom user .windsurf/workflows file must be preserved")

        # Pure workspace removes empty .claude and .windsurf parent dirs cleanly
        pure_ide_dir = tempfile.mkdtemp(prefix="ide_pure_")
        self.addCleanup(shutil.rmtree, pure_ide_dir)
        sp.install_universal_ai_bridges(pure_ide_dir, ide="all")
        self.assertEqual(sp.uninstall_setup(pure_ide_dir), 0)
        self.assertFalse((Path(pure_ide_dir) / ".claude").exists())
        self.assertFalse((Path(pure_ide_dir) / ".windsurf").exists())

    def test_git_hooks_are_portable_and_uninstall_restores_backup(self):
        """P0-5: Installed git hooks must not leak machine absolute paths and uninstall must restore original hooks."""
        git_dir = Path(self.temp_dir) / ".git"
        hooks_dir = git_dir / "hooks"
        hooks_dir.mkdir(parents=True)
        orig_hook = hooks_dir / "pre-push"
        orig_hook.write_text("#!/bin/sh\necho 'original husky hook'\n", encoding="utf-8")

        self.assertTrue(sp.install_git_pre_push_hook(self.temp_dir))
        self.assertTrue(sp.install_git_post_merge_hook(self.temp_dir))

        pre_push_txt = orig_hook.read_text(encoding="utf-8")
        post_merge_txt = (hooks_dir / "post-merge").read_text(encoding="utf-8")
        hub_root_norm = sp.HUB_ROOT.replace("\\", "/")

        self.assertNotIn(hub_root_norm, pre_push_txt, "pre-push hook leaked Hub machine absolute path")
        self.assertNotIn(hub_root_norm, post_merge_txt, "post-merge hook leaked Hub machine absolute path")
        self.assertNotIn("tools/core/welcome_page.py", post_merge_txt, "post-merge references non-existent welcome_page path")

        # Install client artifacts then uninstall
        sp.install_universal_ai_bridges(self.temp_dir, ide="all")
        sp.ensure_synapse_config(self.temp_dir)
        sp.project_state.init_state(self.temp_dir)

        ret = sp.uninstall_setup(self.temp_dir)
        self.assertEqual(ret, 0)
        self.assertTrue(orig_hook.exists(), "Original pre-push hook must be restored from backup")
        self.assertIn("original husky hook", orig_hook.read_text(encoding="utf-8"))
        self.assertFalse((hooks_dir / "post-merge").exists())
        self.assertFalse((Path(self.temp_dir) / "CLAUDE.md").exists())
        self.assertFalse((Path(self.temp_dir) / "synapse.config.json").exists())
        self.assertFalse((Path(self.temp_dir) / "PROJECT_STATE.md").exists())

    def test_codex_skills_auto_sync_on_stale_digest_and_mcp_startup(self):
        """Auto-sync refreshes managed .agents/skills/ when digest drifts while preserving custom skills and clean MCP stdio."""
        import io
        import json
        import sys
        from unittest import mock

        # Negative: Hub root and unmanaged workspace must never be touched
        hub_res = sp.auto_sync_codex_skills_if_stale(sp.HUB_ROOT)
        self.assertFalse(hub_res["synced"])
        self.assertEqual(hub_res["reason"], "hub_root_skipped")

        unmanaged_res = sp.auto_sync_codex_skills_if_stale(self.temp_dir)
        self.assertFalse(unmanaged_res["synced"])
        self.assertEqual(unmanaged_res["reason"], "not_managed")
        self.assertFalse((Path(self.temp_dir) / ".agents").exists())

        # Positive: initial install persists skills_digest; immediate auto-sync is a fast no-op
        custom_skill = Path(self.temp_dir) / ".agents" / "skills" / "team-custom-skill" / "SKILL.md"
        custom_skill.parent.mkdir(parents=True, exist_ok=True)
        custom_skill.write_text("---\nname: team-custom-skill\ndescription: Custom\n---\n", encoding="utf-8")

        sp.install_codex_skills(self.temp_dir, profile="auto")
        manifest_path = Path(self.temp_dir) / ".agents" / "skills" / ".synapse-managed.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertTrue(manifest.get("skills_digest"))
        self.assertEqual(manifest["skills_digest"], sp.compute_codex_skills_digest(profile=manifest["profile"]))

        noop_res = sp.auto_sync_codex_skills_if_stale(self.temp_dir)
        self.assertFalse(noop_res["synced"])
        self.assertEqual(noop_res["reason"], "up_to_date")

        # Boundary: opt-out env var skips sync even when digest is stale
        manifest["skills_digest"] = "stale_digest_v0"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        super_plan_skill = Path(self.temp_dir) / ".agents" / "skills" / "super-plan" / "SKILL.md"
        super_plan_skill.write_text("---\nname: super-plan\n---\nOUTDATED\n", encoding="utf-8")

        # Record the exact old release bytes as the installed ownership baseline.
        manifest["baselines"]["super-plan/SKILL.md"] = hashlib.sha256(super_plan_skill.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        with mock.patch.dict(os.environ, {"SYNAPSE_AUTO_SYNC_SKILLS": "0"}):
            disabled_res = sp.auto_sync_codex_skills_if_stale(self.temp_dir)
            self.assertFalse(disabled_res["synced"])
            self.assertEqual(disabled_res["reason"], "disabled_by_env")
            self.assertIn("OUTDATED", super_plan_skill.read_text(encoding="utf-8"))

        # Positive: MCP stdio startup auto-syncs stale skills silently without polluting stdout
        from tools.mcp import mcp_server

        fake_stdout = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"SYNAPSE_AUTO_SYNC_SKILLS": "1"}),
            mock.patch.object(os, "getcwd", return_value=self.temp_dir),
            mock.patch.object(sys, "stdin", io.StringIO("")),
            mock.patch.object(sys, "stdout", fake_stdout),
        ):
            mcp_server.run_stdio_server()

        self.assertEqual(fake_stdout.getvalue(), "", "Auto-sync must never write to MCP JSON-RPC stdout")
        refreshed_txt = super_plan_skill.read_text(encoding="utf-8")
        self.assertNotIn("OUTDATED", refreshed_txt)
        self.assertTrue(refreshed_txt.lstrip().startswith("---"))
        self.assertTrue(custom_skill.is_file(), "Custom user skill must remain untouched")
        updated_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(
            updated_manifest["skills_digest"],
            sp.compute_codex_skills_digest(profile=updated_manifest["profile"]),
        )

        # Negative: corrupt manifest JSON is recovered/handled cleanly without crash
        manifest_path.write_text("{corrupt json", encoding="utf-8")
        recovered_res = sp.auto_sync_codex_skills_if_stale(self.temp_dir)
        self.assertFalse(recovered_res["synced"])
        self.assertEqual(recovered_res["reason"], "invalid_manifest")
        self.assertEqual(manifest_path.read_text(), "{corrupt json")
        self.assertTrue(custom_skill.is_file())

        # Positive & Boundary: digest detects supporting files, ignores .DS_Store/*.tmp, and distinguishes paths/boundaries
        skill_src = Path(self.temp_dir) / "src_skill"
        (skill_src / "examples").mkdir(parents=True, exist_ok=True)
        (skill_src / "SKILL.md").write_text("---\nname: demo\n---\n", encoding="utf-8")
        (skill_src / "examples" / "worked_case.md").write_text("case v1\n", encoding="utf-8")
        d1 = sp.compute_codex_skills_digest([("demo", str(skill_src))])

        # Ignored junk files must not change digest
        (skill_src / ".DS_Store").write_text("junk", encoding="utf-8")
        (skill_src / "examples" / "scratch.tmp").write_text("tmp", encoding="utf-8")
        self.assertEqual(d1, sp.compute_codex_skills_digest([("demo", str(skill_src))]))

        # Content change in worked_case.md updates digest
        (skill_src / "examples" / "worked_case.md").write_text("case v2\n", encoding="utf-8")
        d2 = sp.compute_codex_skills_digest([("demo", str(skill_src))])
        self.assertNotEqual(d1, d2, "Skills digest must detect changes in examples/worked_case.md")

        # File rename with identical bytes must change digest (rel_path included)
        (skill_src / "examples" / "worked_case_renamed.md").write_text("case v2\n", encoding="utf-8")
        (skill_src / "examples" / "worked_case.md").unlink()
        d3 = sp.compute_codex_skills_digest([("demo", str(skill_src))])
        self.assertNotEqual(d2, d3, "Skills digest must include relative paths")

        # Boundary ambiguity check: ('ab', 'c') vs ('a', 'bc')
        s_a = Path(self.temp_dir) / "split_a"
        s_b = Path(self.temp_dir) / "split_b"
        s_a.mkdir(parents=True, exist_ok=True)
        s_b.mkdir(parents=True, exist_ok=True)
        (s_a / "ab").write_bytes(b"c")
        (s_b / "a").write_bytes(b"bc")
        self.assertNotEqual(
            sp.compute_codex_skills_digest([("demo", str(s_a))]),
            sp.compute_codex_skills_digest([("demo", str(s_b))]),
        )

    def test_m18_idempotent_claude_windsurf_workflow_deployment_preserves_user_files(self):
        """M18: install_universal_ai_bridges deploys all 7 Claude/Windsurf workflows and preserves custom user files on 2nd run."""
        workflows = ("super-plan", "solo", "review", "debug", "manual", "ship", "teamwork")
        self.assertTrue(sp.install_universal_ai_bridges(self.temp_dir, ide="all"))

        for wf in workflows:
            c_file = Path(self.temp_dir) / ".claude" / "commands" / f"{wf}.md"
            w_file = Path(self.temp_dir) / ".windsurf" / "workflows" / f"{wf}.md"
            self.assertTrue(c_file.is_file(), f"Missing deployed Claude command: {c_file}")
            self.assertTrue(w_file.is_file(), f"Missing deployed Windsurf workflow: {w_file}")

        custom_claude = Path(self.temp_dir) / ".claude" / "commands" / "team-custom-cmd.md"
        custom_windsurf = Path(self.temp_dir) / ".windsurf" / "workflows" / "team-custom-wf.md"
        custom_claude.write_text("# My custom Claude command v1\n", encoding="utf-8")
        custom_windsurf.write_text("# My custom Windsurf workflow v1\n", encoding="utf-8")

        # 2nd deployment must preserve custom files and update/retain managed workflows idempotently
        self.assertTrue(sp.install_universal_ai_bridges(self.temp_dir, ide="all"))
        self.assertEqual(custom_claude.read_text(encoding="utf-8"), "# My custom Claude command v1\n")
        self.assertEqual(custom_windsurf.read_text(encoding="utf-8"), "# My custom Windsurf workflow v1\n")
        for wf in workflows:
            self.assertTrue((Path(self.temp_dir) / ".claude" / "commands" / f"{wf}.md").is_file())
            self.assertTrue((Path(self.temp_dir) / ".windsurf" / "workflows" / f"{wf}.md").is_file())

    def test_uninstall_preserves_preexisting_claude_windsurf_and_copilot_instructions(self):
        """Uninstall removes only Synapse bridge blocks or Synapse-created files while preserving pre-existing user instructions."""
        claude_path = Path(self.temp_dir) / "CLAUDE.md"
        windsurf_path = Path(self.temp_dir) / ".windsurfrules"
        copilot_path = Path(self.temp_dir) / ".github" / "copilot-instructions.md"
        copilot_path.parent.mkdir(parents=True, exist_ok=True)

        orig_claude = "# Project Claude Notes\nUse strict typing.\n"
        orig_windsurf = "# Project Windsurf Rules\nKeep tests deterministic.\n"
        orig_copilot = "# Project Copilot Rules\nPrefer stdlib helpers.\n"
        claude_path.write_text(orig_claude, encoding="utf-8")
        windsurf_path.write_text(orig_windsurf, encoding="utf-8")
        copilot_path.write_text(orig_copilot, encoding="utf-8")

        self.assertTrue(sp.install_universal_ai_bridges(self.temp_dir, ide="all"))
        claude_deployed = claude_path.read_text(encoding="utf-8")
        self.assertTrue(claude_deployed.startswith(orig_claude + "\n" + sp._MD_BRIDGE_START + "\n"))
        self.assertIn("SYNAPSE-HUB CLIENT AI BRIDGE TEMPLATE", claude_deployed)
        self.assertIn("SYNAPSE-HUB CLIENT AI BRIDGE TEMPLATE", windsurf_path.read_text(encoding="utf-8"))
        self.assertIn("SYNAPSE-HUB CLIENT AI BRIDGE TEMPLATE", copilot_path.read_text(encoding="utf-8"))

        # Boundary: pre-existing file already ending with blank line does not get extra blank lines; footer after END is preserved
        blank_ended = Path(self.temp_dir) / "EXTRA.md"
        blank_ended.write_text("# Header\n\n", encoding="utf-8")
        sp._deploy_or_append_bridge(
            src_path=os.path.join(sp.HUB_ROOT, "templates", "ai_bridges", "CLAUDE.md"),
            dst_path=str(blank_ended),
            marker="Synapse-Hub",
            label_created="Extra",
            label_appended="Extra",
            deployed=[],
        )
        self.assertTrue(blank_ended.read_text(encoding="utf-8").startswith("# Header\n\n" + sp._MD_BRIDGE_START + "\n"))
        empty_existing = Path(self.temp_dir) / "EMPTY.md"
        empty_existing.write_text("", encoding="utf-8")
        sp._deploy_or_append_bridge(
            src_path=os.path.join(sp.HUB_ROOT, "templates", "ai_bridges", "CLAUDE.md"),
            dst_path=str(empty_existing),
            marker="Synapse-Hub",
            label_created="Empty",
            label_appended="Empty",
            deployed=[],
        )
        self.assertTrue(empty_existing.read_text(encoding="utf-8").startswith(sp._MD_BRIDGE_START + "\n"))
        self.assertEqual(
            sp._strip_managed_bridge_block(f"{sp._MD_BRIDGE_START}\nbridge\n{sp._MD_BRIDGE_END}\n\n# Footer\n", sp._MD_BRIDGE_START, sp._MD_BRIDGE_END),
            "# Footer\n",
        )
        self.assertIsNone(
            sp._strip_managed_bridge_block(f"{sp._MD_BRIDGE_START}\nunclosed bridge\n", sp._MD_BRIDGE_START, sp._MD_BRIDGE_END),
        )

        self.assertEqual(sp.uninstall_setup(self.temp_dir), 0)
        self.assertEqual(claude_path.read_text(encoding="utf-8"), orig_claude)
        self.assertEqual(windsurf_path.read_text(encoding="utf-8"), orig_windsurf)
        self.assertEqual(copilot_path.read_text(encoding="utf-8"), orig_copilot)

        # Negative/Boundary: standalone non-Synapse files and legacy un-bracketed appended files are never deleted whole
        non_synapse_dir = tempfile.mkdtemp(prefix="non_synapse_bridges_")
        self.addCleanup(shutil.rmtree, non_synapse_dir)
        ns_root = Path(non_synapse_dir)
        (ns_root / ".github").mkdir(parents=True, exist_ok=True)
        ns_ws = ns_root / ".windsurfrules"
        ns_cp = ns_root / ".github" / "copilot-instructions.md"
        ns_cl = ns_root / "CLAUDE.md"
        ns_ws.write_text("# Team Windsurf\n", encoding="utf-8")
        ns_cp.write_text("# Team Copilot\n", encoding="utf-8")
        ns_cl.write_text("# Team Claude\n\nSYNAPSE-HUB CLIENT AI BRIDGE TEMPLATE\n", encoding="utf-8")

        self.assertEqual(sp.uninstall_setup(non_synapse_dir), 0)
        self.assertTrue(ns_ws.is_file(), "Non-Synapse .windsurfrules must never be deleted")
        self.assertTrue(ns_cp.is_file(), "Non-Synapse .github/copilot-instructions.md must never be deleted")
        self.assertTrue(ns_cl.is_file(), "Pre-existing CLAUDE.md with legacy un-bracketed marker must not be deleted whole")

        # Pure Synapse-created files (no pre-existing user content) ARE removed on uninstall
        pure_dir = tempfile.mkdtemp(prefix="pure_bridges_")
        self.addCleanup(shutil.rmtree, pure_dir)
        self.assertTrue(sp.install_universal_ai_bridges(pure_dir, ide="all"))
        self.assertEqual(sp.uninstall_setup(pure_dir), 0)
        self.assertFalse((Path(pure_dir) / "CLAUDE.md").exists())
        self.assertFalse((Path(pure_dir) / ".windsurfrules").exists())
        self.assertFalse((Path(pure_dir) / ".github" / "copilot-instructions.md").exists())

    def test_uninstall_preserves_post_setup_edits_empty_files_and_crlf(self):
        """Uninstall preserves user additions to setup-created files, pre-existing empty files, and CRLF line endings."""
        # 1. Setup creates new CLAUDE.md, .windsurfrules, .github/copilot-instructions.md; user appends custom instructions after setup
        created_dir = tempfile.mkdtemp(prefix="post_setup_user_edit_")
        self.addCleanup(shutil.rmtree, created_dir)
        c_root = Path(created_dir)
        self.assertTrue(sp.install_universal_ai_bridges(created_dir, ide="all"))

        rel_targets = (
            ("CLAUDE.md", "\n\n## Post-Setup Team Rules\nKeep fixtures isolated.\n"),
            (".windsurfrules", "\n\n## Post-Setup Windsurf Rules\nUse strict types.\n"),
            (".github/copilot-instructions.md", "\n\n## Post-Setup Copilot Rules\nVerify exit codes.\n"),
        )
        for rel, addition in rel_targets:
            p = c_root / rel
            p.write_text(p.read_text(encoding="utf-8") + addition, encoding="utf-8")

        self.assertEqual(sp.uninstall_setup(created_dir), 0)
        for rel, addition in rel_targets:
            p = c_root / rel
            self.assertTrue(p.is_file(), f"{rel} with user post-setup instructions must not be deleted")
            self.assertIn(addition.strip(), p.read_text(encoding="utf-8"))
            self.assertNotIn("SYNAPSE-HUB CLIENT AI BRIDGE TEMPLATE", p.read_text(encoding="utf-8"))

        # 1b. If user edited inside the setup-created template itself, uninstall leaves the file untouched
        edited_inside_dir = tempfile.mkdtemp(prefix="edited_inside_")
        self.addCleanup(shutil.rmtree, edited_inside_dir)
        self.assertTrue(sp.install_universal_ai_bridges(edited_inside_dir, ide="claude"))
        edited_claude = Path(edited_inside_dir) / "CLAUDE.md"
        edited_claude.write_text(edited_claude.read_text(encoding="utf-8").replace("Client Mode", "Custom Team Mode"), encoding="utf-8")
        self.assertEqual(sp.uninstall_setup(edited_inside_dir), 0)
        self.assertTrue(edited_claude.is_file())
        self.assertIn("Custom Team Mode", edited_claude.read_text(encoding="utf-8"))

        # 2. Pre-existing empty (0-byte) files must remain present and empty after install + uninstall
        empty_dir = tempfile.mkdtemp(prefix="empty_existing_")
        self.addCleanup(shutil.rmtree, empty_dir)
        e_root = Path(empty_dir)
        (e_root / ".github").mkdir(parents=True, exist_ok=True)
        for rel in ("CLAUDE.md", ".windsurfrules", ".github/copilot-instructions.md"):
            (e_root / rel).write_bytes(b"")

        self.assertTrue(sp.install_universal_ai_bridges(empty_dir, ide="all"))
        self.assertEqual(sp.uninstall_setup(empty_dir), 0)
        for rel in ("CLAUDE.md", ".windsurfrules", ".github/copilot-instructions.md"):
            p = e_root / rel
            self.assertTrue(p.is_file(), f"Pre-existing empty {rel} must not be deleted on uninstall")
            self.assertEqual(p.read_bytes(), b"")

        # 3. Pre-existing CRLF files must retain byte-for-byte CRLF endings after install + uninstall
        crlf_dir = tempfile.mkdtemp(prefix="crlf_existing_")
        self.addCleanup(shutil.rmtree, crlf_dir)
        r_root = Path(crlf_dir)
        (r_root / ".github").mkdir(parents=True, exist_ok=True)
        crlf_samples = {
            "CLAUDE.md": b"# Team Claude\r\nLine 2\r\n",
            ".windsurfrules": b"# Team Windsurf\r\nLine 2\r\n",
            ".github/copilot-instructions.md": b"# Team Copilot\r\nLine 2\r\n",
        }
        for rel, raw in crlf_samples.items():
            (r_root / rel).write_bytes(raw)

        self.assertTrue(sp.install_universal_ai_bridges(crlf_dir, ide="all"))
        self.assertEqual(sp.uninstall_setup(crlf_dir), 0)
        for rel, raw in crlf_samples.items():
            self.assertEqual((r_root / rel).read_bytes(), raw, f"CRLF line endings must be preserved for {rel}")

    def test_uninstall_restores_exact_trailing_newline_counts(self):
        """Uninstall restores byte-for-byte original trailing newlines (0, 1, multiple LF/CRLF, and newline-only)."""
        samples = {
            "CLAUDE.md": b"# No trailing newline",
            ".windsurfrules": b"# Three LF trailing newlines\n\n\n",
            ".github/copilot-instructions.md": b"# Three CRLF trailing newlines\r\n\r\n\r\n",
            "AGENTS.md": b"\n\n",
        }
        (Path(self.temp_dir) / ".github").mkdir(parents=True, exist_ok=True)
        for rel, raw in samples.items():
            (Path(self.temp_dir) / rel).write_bytes(raw)

        self.assertTrue(sp.install_universal_ai_bridges(self.temp_dir, ide="all"))
        self.assertEqual(sp.uninstall_setup(self.temp_dir), 0)
        for rel, raw in samples.items():
            self.assertEqual((Path(self.temp_dir) / rel).read_bytes(), raw, f"Exact trailing bytes changed for {rel}")

    def test_setup_uninstall_dry_run_makes_zero_disk_changes(self):
        """setup --uninstall --dry-run previews revert actions without modifying or deleting any file."""
        import hashlib
        import io
        import subprocess
        import sys
        from unittest import mock

        git_hooks = Path(self.temp_dir) / ".git" / "hooks"
        git_hooks.mkdir(parents=True, exist_ok=True)
        (git_hooks / "pre-push").write_text("#!/bin/sh\necho 'user hook'\n", encoding="utf-8")
        (Path(self.temp_dir) / "CLAUDE.md").write_text("# User Claude\n", encoding="utf-8")

        self.assertEqual(
            sp.run_setup(self.temp_dir, dry_run=False, profile="core", no_global=True, no_git_hook=False, no_browser=True, ide="all"),
            0,
        )

        def _snapshot(root: Path) -> dict[str, str]:
            snap: dict[str, str] = {}
            for p in sorted(root.rglob("*")):
                if p.is_file():
                    snap[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
            return snap

        before = _snapshot(Path(self.temp_dir))

        out_buf = io.StringIO()
        with mock.patch("sys.stdout", out_buf):
            ret = sp.uninstall_setup(self.temp_dir, dry_run=True)
        self.assertEqual(ret, 0)
        self.assertIn("DRY-RUN", out_buf.getvalue())
        self.assertEqual(_snapshot(Path(self.temp_dir)), before)

        # CLI contract: setup --uninstall --dry-run must NOT mutate disk
        proc = subprocess.run(
            [sys.executable, str(Path(sp.HUB_ROOT) / "tools" / "core" / "setup_project.py"), "--uninstall", "--dry-run", "--target", self.temp_dir],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("DRY-RUN", proc.stdout)
        self.assertEqual(_snapshot(Path(self.temp_dir)), before)

    def test_m2_refresh_installed_assets_and_bridge_update_positive(self):
        """Positive: Refreshes delimited bridge blocks, managed skills/workflows, and git hooks while preserving user edits."""
        claude_md = Path(self.temp_dir) / "CLAUDE.md"
        claude_md.write_text("# Team Header\n", encoding="utf-8")
        git_hooks = Path(self.temp_dir) / ".git" / "hooks"
        git_hooks.mkdir(parents=True, exist_ok=True)
        (git_hooks / "pre-push").write_text("#!/bin/sh\necho 'team hook'\n", encoding="utf-8")

        sp.install_universal_ai_bridges(self.temp_dir, ide="all")
        sp.install_codex_skills(self.temp_dir, profile="core")
        sp.install_git_pre_push_hook(self.temp_dir)
        sp.install_git_post_merge_hook(self.temp_dir)

        # Simulate stale bridge block + user footer + stale pre-push version + orphan managed skill
        orig_text = claude_md.read_text(encoding="utf-8")
        start_idx = orig_text.index(sp._MD_BRIDGE_START)
        end_idx = orig_text.index(sp._MD_BRIDGE_END) + len(sp._MD_BRIDGE_END)
        stale_claude = orig_text[:start_idx] + f"{sp._MD_BRIDGE_START}\nSTALE BRIDGE v1.0.0\n{sp._MD_BRIDGE_END}\n\n# User Footer\n"
        claude_md.write_text(stale_claude, encoding="utf-8")

        pre_push_path = git_hooks / "pre-push"
        pre_push_path.write_text(
            pre_push_path.read_text(encoding="utf-8").replace("Pre-Push Quality Gate", "Pre-Push Quality Gate (v0.0.1-stale) #"),
            encoding="utf-8",
        )

        # Inject an obsolete managed skill and a custom user skill
        orphan_skill = Path(self.temp_dir) / ".agents" / "skills" / "obsolete-hub-skill"
        orphan_skill.mkdir(parents=True, exist_ok=True)
        (orphan_skill / "SKILL.md").write_text("---\nname: obsolete-hub-skill\n---\n", encoding="utf-8")
        custom_skill = Path(self.temp_dir) / ".agents" / "skills" / "my-custom-skill"
        custom_skill.mkdir(parents=True, exist_ok=True)
        (custom_skill / "SKILL.md").write_text("---\nname: my-custom-skill\n---\n", encoding="utf-8")

        manifest_path = Path(self.temp_dir) / ".agents" / "skills" / ".synapse-managed.json"
        m_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        m_data["baselines"]["obsolete-hub-skill/SKILL.md"] = hashlib.sha256((orphan_skill / "SKILL.md").read_bytes()).hexdigest()
        m_data["skills"].append("obsolete-hub-skill")
        m_data["skills_digest"] = "stale_digest"
        manifest_path.write_text(json.dumps(m_data), encoding="utf-8")

        res = sp.refresh_installed_assets(self.temp_dir, hub_version=sp._resolve_hub_pkg_version())
        self.assertIsInstance(res, sp.ClientAssetRefreshResultDTO)
        self.assertIn("Claude Code (refreshed CLAUDE.md)", res.refreshed_bridges)
        self.assertIn("obsolete-hub-skill", res.pruned_skills)
        self.assertTrue(res.hooks_updated)

        updated_claude = claude_md.read_text(encoding="utf-8")
        self.assertIn("# Team Header", updated_claude)
        self.assertIn("# User Footer", updated_claude)
        self.assertNotIn("STALE BRIDGE v1.0.0", updated_claude)
        self.assertIn("SYNAPSE-HUB CLIENT AI BRIDGE TEMPLATE", updated_claude)
        self.assertFalse(orphan_skill.exists(), "Orphaned Synapse-managed skill must be pruned")
        self.assertTrue((custom_skill / "SKILL.md").is_file(), "Custom user skill must be preserved")
        self.assertIn("team hook", pre_push_path.read_text(encoding="utf-8"))
        self.assertNotIn("v0.0.1-stale", pre_push_path.read_text(encoding="utf-8"))

    def test_m2_refresh_installed_assets_negative_hub_root_and_unmanaged(self):
        """Negative: Refuses to mutate HUB_ROOT and leaves unmanaged directories untouched."""
        cur_ver = sp._resolve_hub_pkg_version()
        hub_res = sp.refresh_installed_assets(sp.HUB_ROOT, hub_version=cur_ver)
        self.assertEqual(hub_res.refreshed_bridges, [])
        self.assertEqual(hub_res.pruned_skills, [])
        self.assertFalse(hub_res.hooks_updated)

        unmanaged = tempfile.mkdtemp(prefix="unmanaged_refresh_")
        self.addCleanup(shutil.rmtree, unmanaged)
        res_empty = sp.refresh_installed_assets(unmanaged, hub_version=cur_ver)
        self.assertEqual(res_empty.refreshed_bridges, [])
        self.assertEqual(os.listdir(unmanaged), [])

    def test_m2_orphan_workflow_prune_and_crlf_boundary(self):
        """Boundary: Prunes obsolete managed workflows while preserving custom files and CRLF bridge endings."""
        sp.install_universal_ai_bridges(self.temp_dir, ide="claude")
        cmds_dir = Path(self.temp_dir) / ".claude" / "commands"
        orphan_cmd = cmds_dir / "obsolete-cmd.md"
        custom_cmd = cmds_dir / "custom-user-cmd.md"
        orphan_cmd.write_text("# old managed cmd\n", encoding="utf-8")
        custom_cmd.write_text("# user cmd\n", encoding="utf-8")
        mf_path = cmds_dir / ".synapse-managed.json"
        mf_data = json.loads(mf_path.read_text(encoding="utf-8"))
        mf_data["baselines"]["obsolete-cmd.md"] = hashlib.sha256(orphan_cmd.read_bytes()).hexdigest()
        mf_data["files"].append("obsolete-cmd.md")
        mf_path.write_text(json.dumps(mf_data), encoding="utf-8")

        windsurf_path = Path(self.temp_dir) / ".windsurfrules"
        windsurf_path.write_bytes(b"# Team Windsurf\r\n")
        sp.install_universal_ai_bridges(self.temp_dir, ide="windsurf")
        ws_txt = windsurf_path.read_bytes()
        windsurf_path.write_bytes(ws_txt.replace(b"SYNAPSE-HUB CLIENT AI BRIDGE TEMPLATE", b"OLD_WINDSURF_TEMPLATE"))

        res = sp.refresh_installed_assets(self.temp_dir, hub_version=sp._resolve_hub_pkg_version())
        self.assertFalse(orphan_cmd.exists())
        self.assertTrue(custom_cmd.is_file())
        self.assertIn("Windsurf (refreshed .windsurfrules)", res.refreshed_bridges)
        ws_after = windsurf_path.read_bytes()
        self.assertIn(b"\r\n", ws_after)
        self.assertNotIn(b"OLD_WINDSURF_TEMPLATE", ws_after)

    def test_m2_refresh_installed_assets_idempotent_resilience(self):
        """Resilience: Repeated refresh_installed_assets() calls are idempotent and produce empty delta on second run."""
        (Path(self.temp_dir) / "CLAUDE.md").write_text("# Team\n", encoding="utf-8")
        sp.install_universal_ai_bridges(self.temp_dir, ide="all")
        sp.install_codex_skills(self.temp_dir, profile="auto")

        cur_ver = sp._resolve_hub_pkg_version()
        first = sp.refresh_installed_assets(self.temp_dir, hub_version=cur_ver)
        second = sp.refresh_installed_assets(self.temp_dir, hub_version=cur_ver)
        self.assertEqual(second.refreshed_bridges, [])
        self.assertEqual(second.pruned_skills, [])
        self.assertEqual(second.hub_version, cur_ver)
        self.assertIsInstance(first, sp.ClientAssetRefreshResultDTO)


if __name__ == "__main__":
    unittest.main()


def test_channel_update_positive(tmp_path, monkeypatch):
    hub = tmp_path / "hub"
    client = tmp_path / "client"
    client.mkdir()
    templates = hub / "templates/ai_bridges"
    templates.mkdir(parents=True)
    monkeypatch.setattr(sp, "HUB_ROOT", str(hub))
    monkeypatch.setattr(sp, "TEMPLATES_DIR", str(templates.parent))
    source = templates / "CLAUDE.md"
    source.write_text("Synapse-Hub release one\n")
    sp.install_universal_ai_bridges(str(client), ide="claude")
    target = client / "CLAUDE.md"
    assert target.read_bytes() == source.read_bytes()
    source.write_text("Synapse-Hub release two\n")
    result = sp.reconcile_assets(client, str(hub), "5.1.1")
    assert "CLAUDE.md" in result.changed
    assert result.conflicts == result.failures == ()
    assert target.read_bytes() == source.read_bytes()
    assert sp.reconcile_assets(client, str(hub), "5.1.1").changed == ()


def test_channel_update_boundary(tmp_path):
    rule = tmp_path / ".cursor/rules/synapse-qa.mdc"
    rule.parent.mkdir(parents=True)
    rule.write_bytes(b"Team rules\r\n")
    assert sp.reconcile_assets(tmp_path, sp.HUB_ROOT, "5.1.1").changed == ()
    assert rule.read_bytes() == b"Team rules\r\n"
    sp.install_universal_ai_bridges(str(tmp_path), ide="cursor")
    assert rule.read_bytes() == b"Team rules\r\n"
    report = sp.reconcile_assets(tmp_path, sp.HUB_ROOT, "5.1.1")
    assert ".cursor/rules/synapse-qa.mdc" in report.conflicts
    assert rule.read_bytes() == b"Team rules\r\n"


def test_channel_update_negative(tmp_path, monkeypatch):
    hub = tmp_path / "hub"
    client = tmp_path / "client"
    client.mkdir()
    skill = hub / "skills/domain/demo"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("version one\n")
    (skill / "extra.txt").write_text("support one")
    monkeypatch.setattr(sp, "HUB_ROOT", str(hub))
    sp.install_codex_skills(str(client))
    target = client / ".agents/skills/demo"
    (target / "SKILL.md").write_bytes(b"local skill\r\n")
    (target / "notes").write_bytes(b"private")
    shutil.rmtree(skill)
    result = sp.reconcile_assets(client, str(hub), "5.1.1")
    assert ".agents/skills/demo/SKILL.md" in result.conflicts
    assert (target / "SKILL.md").read_bytes() == b"local skill\r\n"
    assert (target / "notes").read_bytes() == b"private"
    assert not (target / "extra.txt").exists()


def test_channel_update_cli_resilience(tmp_path):
    import subprocess
    import sys
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "core.hooksPath", ".local-hooks"], check=True)
    hooks = tmp_path / ".local-hooks"
    hooks.mkdir()
    post = hooks / "post-merge"
    post.write_text("#!/bin/sh\necho team\n")
    assert sp.install_git_post_merge_hook(str(tmp_path))
    assert sp.install_git_pre_push_hook(str(tmp_path))
    first = post.read_bytes()
    assert b"echo team" in first and b"Synapse-Hub" in first
    assert (hooks / "pre-push").is_file()
    assert sp.install_git_post_merge_hook(str(tmp_path)) and post.read_bytes() == first
    settings = tmp_path / ".claude/settings.local.json"
    settings.parent.mkdir()
    settings.write_text('{"permissions":{"allow":[]},"hooks":{"SessionStart":[]}}')
    sp.register_session_hook(settings, "claude")
    data = json.loads(settings.read_text())
    handler = data["hooks"]["SessionStart"][0]["hooks"][0]
    assert sys.executable in handler["command"] and "session_start.py" in handler["command"]
    assert data["permissions"] == {"allow": []}
    sp.register_session_hook(settings, "claude")
    assert json.loads(settings.read_text()) == data


def test_channel_update_owned_assets_matrix(tmp_path):
    root = tmp_path.resolve()
    target = root / "files/nested"
    manager = sp._OwnedAssets(root, "receipt.json")
    manager.apply("files/nested", b"one")
    assert target.read_bytes() == b"one"
    manager.save(owner="fixture")
    assert set(json.loads((root / "receipt.json").read_bytes())["baselines"]) == {"files/nested"}
    manager = sp._OwnedAssets(root, "receipt.json")
    manager.apply("files/nested", b"one")
    assert manager.changed == []
    manager.apply("files/nested", b"two")
    assert target.read_bytes() == b"two"
    manager.save()
    target.write_text("user")
    manager.apply("files/nested", b"three")
    manager.apply("files/nested", None)
    assert target.read_text() == "user" and manager.conflicts == ["files/nested"] * 2
    target.write_bytes(b"two")
    manager.apply("files/nested", None)
    assert not target.exists() and manager.baselines == {}
    manager.apply("../outside.txt", b"bad")
    manager.apply("files", b"not a directory")
    assert manager.conflicts[-2:] == ["../outside.txt", "files"]
    (root / "receipt.json").write_text("[]")
    import pytest
    with pytest.raises(ValueError):
        sp._OwnedAssets(root, "receipt.json")


def test_channel_update_plugin_registration(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    assert sp.inject_antigravity_global_plugin(session_hook=True)
    plugin = home / ".gemini/config/plugins/synapse-hub"
    receipt = json.loads((plugin / ".synapse-owner.json").read_bytes())
    assert receipt["owner"] == str(Path(sp.HUB_ROOT).resolve())
    assert receipt["version"] == json.loads((plugin / "plugin.json").read_bytes())["version"]
    assert "ai-agents/hooks/session_start.py" in receipt["baselines"]
    assert "assets/logo.svg" in receipt["baselines"]
    assert (plugin / "assets" / "logo.svg").is_file()
    assert (plugin / "assets" / "logo.svg").read_bytes() == (
        Path(sp.HUB_ROOT) / "website" / "public" / "logo.svg"
    ).read_bytes()
    assert json.loads((plugin / "plugin.json").read_bytes())["logo"] == "assets/logo.svg"
    path = plugin / "hooks.json"
    data = json.loads(path.read_bytes())
    assert list(data) == ["synapse-auto-updater"]
    entry = data["synapse-auto-updater"]["SessionStart"][0]
    assert entry["type"] == "command" and "--host antigravity" in entry["command"]
    data["team"] = {"enabled": False}
    data["synapse-auto-updater"]["enabled"] = False
    path.write_text(json.dumps(data))
    sp.register_session_hook(path, "antigravity")
    assert json.loads(path.read_bytes()) == data
    license_file = plugin / "README.md"
    license_file.write_text("team content")
    assert not sp.inject_antigravity_global_plugin()
    assert license_file.read_text() == "team content"


def test_setup_slice_positive_scoped_operations(tmp_path, capsys):
    import ast
    for operation in (sp.run_setup, sp.uninstall_setup, sp._refresh_assets):
        tree = ast.parse(Path(sp.__file__).read_text("utf8"))
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == operation.__name__)
        assert node.end_lineno - node.lineno + 1 <= 100
    assert sp.run_setup(str(tmp_path), dry_run=True, ide="codex") == 0
    assert "Would export Codex skills" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())


def test_setup_slice_negative_interrupted_replace(tmp_path):
    import pytest
    path = tmp_path / "notes"
    path.write_bytes(b"original")
    before = path.stat().st_mode
    with patch.object(sp.os, "replace", side_effect=OSError("interrupted")), pytest.raises(OSError, match="interrupted"):
        sp._replace_bytes(path, b"replacement")
    assert path.read_bytes() == b"original"
    assert path.stat().st_mode == before
    assert list(tmp_path.iterdir()) == [path]


def test_setup_slice_boundary_and_cli_preview(tmp_path, capsys):
    notes = tmp_path / "AGENTS.md"
    notes.write_bytes(b"personal\r\n")
    for ide in ("windsurf", "claude"):
        assert sp.run_setup(str(tmp_path), dry_run=True, ide=ide) == 0
        assert "Would export Codex skills" not in capsys.readouterr().out
    assert sp.uninstall_setup(str(tmp_path), dry_run=True) == 0
    assert notes.read_bytes() == b"personal\r\n"
    assert list(tmp_path.iterdir()) == [notes]


def test_setup_slice_resilience_hook_and_notes(tmp_path):
    hooks = tmp_path / ".git/hooks"
    hooks.mkdir(parents=True)
    hook = hooks / "pre-push"
    hook.write_bytes(b"#!/bin/sh\n# original\n")
    original = hook.read_bytes()
    assert sp.install_git_pre_push_hook(str(tmp_path))
    assert hook.read_bytes() != original
    assert sp.uninstall_setup(str(tmp_path), dry_run=True) == 0
    assert hook.read_bytes() != original
    assert sp.uninstall_setup(str(tmp_path)) == 0
    assert hook.read_bytes() == original


def test_setup_slice_managed_cursor_refresh(tmp_path, monkeypatch):
    target = tmp_path / "target"
    target.mkdir()
    monkeypatch.chdir(tmp_path)
    key = ".cursor/rules/synapse-qa.mdc"
    owned = sp._OwnedAssets(str(target), ".synapse-assets.json")
    owned.apply(key, b"old rule")
    owned.save()
    with patch.object(sp, "HUB_ROOT", str(target)):
        assert not sp._refresh_assets(str(target)).refreshed_bridges
        assert (target / key).read_bytes() == b"old rule"
    result = sp._refresh_assets(str(target))
    assert result.target_dir == str(target)
    assert result.refreshed_bridges == [f"Cursor (refreshed {key})"]
    assert (target / key).read_bytes() == (Path(sp.TEMPLATES_DIR) / "ai_bridges/cursor_synapse_qa.mdc").read_bytes()
    assert not sp._refresh_assets(str(target)).refreshed_bridges
    assert not sp._refresh_assets(str(tmp_path)).refreshed_bridges


def test_setup_slice_count_and_default_apply(tmp_path, capsys):
    guide = tmp_path / "PROJECT_AI_GUIDE.md"
    rule = tmp_path / ".cursor/rules/synapse-qa.mdc"
    rule.parent.mkdir(parents=True)
    for path in (rule, guide):
        path.write_bytes(b"fixture")
    assert sp.uninstall_setup(str(tmp_path)) == 0
    assert "Cleaned 2 configuration files/hooks" in capsys.readouterr().out
    assert not rule.exists() and not guide.exists()


def test_setup_slice_project_asset_order(tmp_path, monkeypatch):
    calls = []
    for owner, name in [(sp, "ensure_project_ai_guide"), (sp.project_state, "init_state"),
                        (sp, "ensure_synapse_config"), (sp, "install_universal_ai_bridges")]:
        monkeypatch.setattr(owner, name, lambda *a, label=name, **kw: calls.append(label))
    with patch.object(sp.analyze_project, "run_full_analysis", return_value=3):
        with patch.object(sp, "install_codex_skills") as codex:
            assert sp.run_setup(str(tmp_path), ide="claude", no_git_hook=True) == 3
            codex.assert_not_called()
    assert calls == ["ensure_project_ai_guide", "init_state", "ensure_synapse_config", "install_universal_ai_bridges"]


def _setup_slice_plugin(tmp_path, monkeypatch, assets):
    root = tmp_path / "hub"
    tools = root / "tools"
    tools.mkdir(parents=True)
    (root / "plugin.json").write_text('{"version":"1.0.0"}', encoding="utf-8")
    for relative in assets:
        path = tools / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
    monkeypatch.setattr(sp, "HUB_ROOT", str(root))
    home = tmp_path / "home"
    ok = sp.inject_antigravity_global_plugin(home_dir=home)
    return ok, home / ".gemini/config/plugins/synapse-hub"


def test_setup_slice_plugin_positive_cli(tmp_path, monkeypatch):
    ok, plugin = _setup_slice_plugin(tmp_path, monkeypatch, ["core/cli.py", "uv.lock"])
    assert ok
    for name in ("core/cli.py", "uv.lock"):
        assert (plugin / "tools" / name).read_bytes() == b"fixture"


def test_setup_slice_plugin_negative_runtime_assets(tmp_path, monkeypatch):
    names = ["repo_map.txt", "repo_map.json", "repo_map.txt.lock", "repo_map.json.lock"]
    ok, plugin = _setup_slice_plugin(tmp_path, monkeypatch, names)
    assert ok
    receipt = json.loads((plugin / ".synapse-owner.json").read_bytes())
    for name in names:
        assert not (plugin / "tools" / name).exists()
        assert "tools/" + name not in receipt["baselines"]


def test_setup_slice_plugin_boundary_similar_names(tmp_path, monkeypatch):
    ok, plugin = _setup_slice_plugin(tmp_path, monkeypatch, ["repo_map.py", "repo_map.txt.example"])
    assert ok
    assert (plugin / "tools/repo_map.py").is_file()
    assert (plugin / "tools/repo_map.txt.example").is_file()


def test_setup_slice_plugin_resilience_disappearing_lock(tmp_path, monkeypatch):
    read = Path.read_bytes

    def during_release(path):
        if path.name == "repo_map.txt.lock":
            raise FileNotFoundError(path)
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", during_release)
    ok, plugin = _setup_slice_plugin(tmp_path, monkeypatch, ["repo_map.txt.lock", "cli.py"])
    assert ok
    assert (plugin / "tools/cli.py").is_file()


def test_setup_slice_positive_negative_boundary_cli_managed_paths(tmp_path, capsys):
    skills = tmp_path / ".agents" / "skills"
    folder = skills / "owned"
    folder.mkdir(parents=True)
    manifest = skills / ".synapse-managed.json"
    for ids in (None, ["owned", "../other"], ["."], [".."], [""], ["a/b"], ["a\\b"]):
        manifest.write_text(json.dumps({"skills": ids}), encoding="utf-8")
        assert sp._uninstall_assets(str(tmp_path), True) == 0
        assert "Could not clean" in capsys.readouterr().err
        assert folder.is_dir() and manifest.is_file()
    manifest.write_text(json.dumps({"skills": ["owned", "missing"]}), encoding="utf-8")
    assert sp._uninstall_assets(str(tmp_path), True) == 1
    assert "Would clean 1" in capsys.readouterr().out
    assert folder.is_dir() and manifest.is_file()
    assert sp._managed_skill_ids({"skills": []}) == []
    assert sp._managed_skill_ids({"skills": ["owned"]}) == ["owned"]


def test_setup_slice_plugin_inventory_boundary(tmp_path):
    (tmp_path / ".agents/skills/sample").mkdir(parents=True)
    skill = tmp_path / ".agents/skills/sample/SKILL.md"
    skill.write_bytes(b"example")
    assert sp._plugin_package_files(tmp_path) == {"skills/sample/SKILL.md": skill}


def _skill_removal_fixture(tmp_path):
    root = tmp_path / ".agents/skills"
    folder = root / "owned"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_bytes(b"original")
    (folder / "guide.md").write_bytes(b"guide")
    baselines = {"owned/" + f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in folder.iterdir()}
    manifest = {"skills": ["owned"], "baselines": baselines, "managed_by": "synapse-hub"}
    (root / ".synapse-managed.json").write_text(json.dumps(manifest))
    return folder


def test_skill_removal_positive_preserves_edits_and_extra(tmp_path):
    folder = _skill_removal_fixture(tmp_path)
    (folder / "SKILL.md").write_bytes(b"edited")
    (folder / "local").write_bytes(b"personal")
    assert sp.uninstall_setup(str(tmp_path)) == 0
    assert (folder / "SKILL.md").is_file()
    assert (folder / "SKILL.md").read_bytes() == b"edited"
    assert (folder / "local").read_bytes() == b"personal"
    assert not (folder / "guide.md").exists()
    assert sp.uninstall_setup(str(tmp_path)) == 0
    assert "owned" in sp.install_codex_skills(str(tmp_path), "core").skipped_existing
    assert (folder / "SKILL.md").read_bytes() == b"edited"


def test_skill_removal_negative_bad_manifest_is_atomic(tmp_path):
    folder = _skill_removal_fixture(tmp_path)
    manifest = folder.parent / ".synapse-managed.json"
    data = json.loads(manifest.read_text())
    guide = tmp_path / "PROJECT_AI_GUIDE.md"
    guide.write_bytes(b"important")
    for key in ("../user", "other/file", "owned/../notes", "owned/a\\b", "owned//file", "owned/x:y"):
        bad = dict(data["baselines"])
        bad[key] = "0" * 64
        manifest.write_text(json.dumps(dict(data, baselines=bad)))
        assert sp.uninstall_setup(str(tmp_path)) != 0
        assert guide.read_bytes() == b"important" and (folder / "guide.md").is_file()
    manifest.write_text(json.dumps(data))
    (folder / "link").symlink_to(guide)
    assert sp.uninstall_setup(str(tmp_path)) != 0
    assert guide.read_bytes() == b"important" and manifest.is_file()


def test_skill_removal_boundary_legacy_and_empty(tmp_path):
    folder = _skill_removal_fixture(tmp_path)
    manifest = folder.parent / ".synapse-managed.json"
    manifest.write_text(json.dumps({"skills": ["owned"]}))
    assert sp.uninstall_setup(str(tmp_path)) == 0
    assert (folder / "SKILL.md").is_file()
    assert not manifest.exists()
    assert hasattr(sp, "plan_skill_removal")
    assert sp.plan_skill_removal(tmp_path).unchanged == ()


def test_skill_removal_cli_dry_run_and_stale_plan(tmp_path):
    import pytest
    from dataclasses import FrozenInstanceError
    folder = _skill_removal_fixture(tmp_path)
    assert hasattr(sp, "plan_skill_removal")
    plan = sp.plan_skill_removal(tmp_path)
    assert plan.unchanged == ("owned/SKILL.md", "owned/guide.md")
    assert plan.preserved == () and plan.conflicts == ()
    assert sp.apply_skill_removal(tmp_path, plan, dry_run=True) == plan
    assert (folder / "SKILL.md").is_file()
    with pytest.raises(FrozenInstanceError):
        plan.conflicts = ("changed",)
    (folder / "guide.md").write_bytes(b"edit")
    with pytest.raises(ValueError, match="changed"):
        sp.apply_skill_removal(tmp_path, plan, dry_run=False)
    assert (folder / "SKILL.md").is_file()
    assert sp.plan_skill_removal(tmp_path).conflicts == ("owned/guide.md",)
    assert sp.uninstall_setup(str(tmp_path), dry_run=True) == 0
    assert (folder / "SKILL.md").is_file()


def test_skill_removal_nested_packages_and_foreign_manifest(tmp_path):
    import pytest
    folder = _skill_removal_fixture(tmp_path)
    manifest = folder.parent / ".synapse-managed.json"
    data = json.loads(manifest.read_text())
    manifest.write_text(json.dumps(dict(data, managed_by="external")))
    with pytest.raises(ValueError, match="manifest"):
        sp.plan_skill_removal(tmp_path)
    nested = folder / "agents/openai.yaml"
    nested.parent.mkdir()
    nested.write_bytes(b"policy")
    data["baselines"]["owned/agents/openai.yaml"] = hashlib.sha256(b"policy").hexdigest()
    manifest.write_text(json.dumps(data))
    assert sp.uninstall_setup(str(tmp_path)) == 0
    assert not folder.exists() and not folder.parent.exists()
    assert tmp_path.is_dir()


def test_skill_removal_rejects_linked_ancestors(tmp_path):
    import pytest
    root = tmp_path / "original"
    folder = _skill_removal_fixture(root)
    alias = tmp_path / "alias"
    alias.mkdir()
    (alias / ".agents").symlink_to(root / ".agents", target_is_directory=True)
    with pytest.raises(ValueError, match="Linked"):
        sp.plan_skill_removal(alias)
    manifest = folder.parent / ".synapse-managed.json"
    moved = tmp_path / "copy"
    manifest.rename(moved)
    manifest.symlink_to(moved)
    with pytest.raises(ValueError, match="Linked"):
        sp.plan_skill_removal(root)


def test_antigravity_logo_validation_and_packaging_contract(tmp_path):
    """4-scenario contract for Antigravity plugin logo validation in verify_antigravity."""
    import subprocess
    import sys
    from tools.hub import validate_host_interop as vhi

    # 1. Positive: real repo root passes with valid assets/logo.svg
    real_res = vhi.verify_antigravity(str(Path(sp.HUB_ROOT)))
    assert real_res["verdict"] == "VERIFIED_PASS", real_res["issues"]
    assert json.loads((Path(sp.HUB_ROOT) / "plugin.json").read_text(encoding="utf-8")).get("logo") == "assets/logo.svg"

    _MISSING = object()

    def _make_fake_repo(name: str, logo_val, create_file=None) -> Path:
        root = tmp_path / name
        (root / ".agents" / "skills").mkdir(parents=True)
        (root / "tools" / "core").mkdir(parents=True)
        (root / "tools" / "core" / "rules_router.py").write_text(
            "import json\nprint(json.dumps({'ok': True}))\n", encoding="utf-8"
        )
        manifest = {"name": "synapse-hub", "version": "1.0.0"}
        if logo_val is not _MISSING:
            manifest["logo"] = logo_val
        (root / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
        (root / "agentskills.json").write_text("{}", encoding="utf-8")
        if create_file:
            target = root / create_file
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>", encoding="utf-8")
        return root

    # 2. Negative: missing logo, URL logo, path traversal, and missing file
    for label, logo_val, create_file in (
        ("missing_field", _MISSING, None),
        ("url_logo", "https://example.com/logo.svg", None),
        ("abs_path", "/etc/logo.svg", None),
        ("traversal", "../escape.svg", None),
        ("missing_file", "assets/logo.svg", None),
    ):
        res = vhi.verify_antigravity(str(_make_fake_repo(label, logo_val, create_file)))
        assert res["verdict"] == "FAILED", f"Expected FAILED for {label}"
        assert any("logo" in issue.lower() for issue in res["issues"]), (label, res["issues"])

    # 3. Boundary: unsupported extension and empty string
    for label, logo_val, create_file in (
        ("empty_str", "", None),
        ("non_str", 123, None),
        ("bad_ext", "assets/logo.bmp", "assets/logo.bmp"),
    ):
        res = vhi.verify_antigravity(str(_make_fake_repo(label, logo_val, create_file)))
        assert res["verdict"] == "FAILED", f"Expected FAILED for {label}"
        assert any("logo" in issue.lower() for issue in res["issues"]), (label, res["issues"])

    # 4. Resilience / CLI: validate_host_interop.py --json reports Antigravity VERIFIED_PASS
    cli_res = subprocess.run(
        [sys.executable, str(Path(sp.HUB_ROOT) / "tools" / "hub" / "validate_host_interop.py"), "--json"],
        cwd=str(Path(sp.HUB_ROOT)),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert cli_res.returncode == 0, cli_res.stdout + cli_res.stderr
    payload = json.loads(cli_res.stdout)
    ag = next(h for h in payload["hosts"] if h["host_name"] == "Google Antigravity")
    assert ag["verdict"] == "VERIFIED_PASS", ag["issues"]
