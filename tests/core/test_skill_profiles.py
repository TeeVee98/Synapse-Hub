#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_skill_profiles.py — Unit Tests for 4 Core Capability Profiles & Skill Filtering
"""

import tools
import os
import sys
import unittest
import json
import subprocess
from tests.helpers.cli_harness import run_cli_inprocess

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import skill_profiles


class TestSkillProfiles(unittest.TestCase):
    """Verifies profile modularization, filtering, and CLI outputs."""

    def test_list_profiles_contains_four_core_capability_profiles(self):
        profiles = skill_profiles.list_profiles()
        core_keys = ["core-web-qa", "perf-and-load", "api-security", "enterprise-rbt"]
        for key in core_keys:
            self.assertIn(key, profiles, f"Profile '{key}' must be present in skills_manifest.json")
            p = profiles[key]
            self.assertGreater(p["skill_count"], 0, f"Profile '{key}' must contain skills")
            self.assertIsInstance(p["skills"], list)

    def test_filter_skills_by_profile(self):
        web_skills = skill_profiles.filter_skills(profile_key="core-web-qa")
        web_ids = [s["id"] for s in web_skills]
        self.assertIn("clean-pom-crafter", web_ids)
        self.assertIn("playwright-live-interaction", web_ids)
        self.assertIn("failure-autopsy-and-healing", web_ids)

        perf_skills = skill_profiles.filter_skills(profile_key="perf-and-load")
        perf_ids = [s["id"] for s in perf_skills]
        self.assertIn("backend-load-and-stress-patterns", perf_ids)
        self.assertIn("web-vitals-and-performance-profiler", perf_ids)

        api_skills = skill_profiles.filter_skills(profile_key="api-security")
        api_ids = [s["id"] for s in api_skills]
        self.assertIn("api-spec-to-e2e-matrix", api_ids)
        self.assertIn("security-dast-sentinel", api_ids)

        rbt_skills = skill_profiles.filter_skills(profile_key="enterprise-rbt")
        rbt_ids = [s["id"] for s in rbt_skills]
        self.assertIn("rbt-manual-testing", rbt_ids)
        self.assertIn("wcag-audit-patterns", rbt_ids)

        manual_skills = skill_profiles.filter_skills(profile_key="manual-qa")
        manual_ids = [s["id"] for s in manual_skills]
        self.assertIn("review-spec", manual_ids)
        self.assertIn("rbt-manual-testing", manual_ids)
        self.assertIn("gherkin-to-suite", manual_ids)
        self.assertIn("tot-exploratory-testing", manual_ids)
        self.assertIn("manual-qa-and-rtm-bridge", manual_ids)

    def test_four_core_capability_profiles_cover_all_52_skills(self):
        """Verifies that 100% of the 52 skills are covered across the 4 core profiles with zero orphaned skills."""
        manifest = skill_profiles.load_manifest()
        all_skills = {s["id"] for s in manifest.get("skills", [])}
        self.assertEqual(len(all_skills), 52, "Catalog must declare exactly 52 skills")

        core_keys = ["core-web-qa", "perf-and-load", "api-security", "enterprise-rbt"]
        union_skills = set()
        for k in core_keys:
            skills = manifest["profiles"][k]["skills"]
            self.assertGreater(len(skills), 0)
            union_skills.update(skills)

        # Assert 100% coverage
        self.assertEqual(union_skills, all_skills, f"Orphaned skills detected: {all_skills - union_skills}")

        # Assert no skill has empty profiles list
        for s in manifest.get("skills", []):
            self.assertTrue(len(s.get("profiles", [])) > 0, f"Skill {s['id']} has empty profiles list")

    def test_skill_domain_paths_all_resolve(self):
        """Verifies that every skill in the manifest resolves to an existing SKILL.md on disk."""
        manifest = skill_profiles.load_manifest()
        missing = []
        for skill in manifest.get("skills", []):
            skill_path = skill.get("path", "")
            full_path = os.path.join(REPO_ROOT, skill_path)
            if not os.path.isfile(full_path):
                missing.append(f"{skill['id']}: {skill_path}")
        self.assertEqual(
            len(missing), 0,
            "The following skill SKILL.md paths do not resolve on disk:\n" + "\n".join(missing),
        )

    def test_filter_skills_by_description_query(self):
        """Verifies search matching against skill description field."""
        results = skill_profiles.filter_skills(query="BOLA")
        self.assertTrue(any(s["id"] == "security-dast-sentinel" for s in results))

    def test_filter_skills_case_insensitive_profile_key(self):
        """Verifies profile lookup is resilient to case differences."""
        skills = skill_profiles.filter_skills(profile_key="CORE-WEB-QA")
        self.assertGreater(len(skills), 0)

    def test_filter_skills_unknown_profile_raises_value_error(self):
        with self.assertRaises(ValueError):
            skill_profiles.filter_skills(profile_key="non-existent-profile-xyz")

    def test_filter_skills_by_query_and_category(self):
        results = skill_profiles.filter_skills(query="playwright")
        self.assertTrue(any("playwright" in s["id"] for s in results))

        cat_results = skill_profiles.filter_skills(category="verification_and_resilience")
        self.assertTrue(len(cat_results) > 0)
        self.assertTrue(all(s["category"] == "verification_and_resilience" for s in cat_results))

    def test_cli_skills_command_execution(self):
        cmd = [sys.executable, tools.resolve_tool_path("cli.py"), "skills", "--list-profiles"]
        res = run_cli_inprocess(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=REPO_ROOT)
        self.assertEqual(res.returncode, 0)
        self.assertIn("core-web-qa", res.stdout)
        self.assertIn("perf-and-load", res.stdout)
        self.assertIn("api-security", res.stdout)
        self.assertIn("enterprise-rbt", res.stdout)

    def test_cli_skills_profile_json_format(self):
        cmd = [sys.executable, tools.resolve_tool_path("cli.py"), "skills", "-p", "api-security", "--format", "json"]
        res = run_cli_inprocess(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=REPO_ROOT)
        self.assertEqual(res.returncode, 0)
        data = json.loads(res.stdout)
        self.assertIsInstance(data, list)
        ids = [item["id"] for item in data]
        self.assertIn("api-spec-to-e2e-matrix", ids)


class TestCoreDefaultProfileAndOverlapDisambiguation(unittest.TestCase):
    """4-scenario TDD suite for Option 1: Core-by-default client deployment & overlap routing precision."""

    def test_core_default_positive_12_core_skills_selenium_and_filtered_install(self):
        import tempfile
        from tools.core import setup_project as sp

        profiles = skill_profiles.list_profiles()
        self.assertEqual(profiles["core"]["skill_count"], 12)
        for must_have in (
            "clean-pom-crafter",
            "systematic-debugging",
            "verification-before-completion",
            "senior-code-review",
            "security-dast-sentinel",
            "api-spec-to-e2e-matrix",
        ):
            self.assertIn(must_have, profiles["core"]["skills"])
        self.assertIn("selenium", profiles)
        self.assertGreaterEqual(profiles["selenium"]["skill_count"], 6)

        self.assertEqual(sp._resolve_active_profile("auto", {"framework": "Unknown", "language": "Go"}), "core")
        self.assertEqual(sp._resolve_active_profile("auto", {"framework": "Selenium Java", "language": "Java"}), "selenium")
        self.assertEqual(sp._resolve_active_profile("full", {"framework": "Unknown", "language": "Go"}), "full")

        with tempfile.TemporaryDirectory(prefix="core_opt1_") as tmpdir:
            res = sp.install_codex_skills(tmpdir, profile="core")
            # 12 core domain skills + 7 workflow skills = 19 (not all 59!)
            self.assertEqual(len(res.installed_skills), 19, f"Expected 19 skills for core, got {len(res.installed_skills)}")
            self.assertIn("clean-pom-crafter", res.installed_skills)
            self.assertIn("systematic-debugging", res.installed_skills)
            self.assertNotIn("katalon-cli-runner", res.installed_skills)
            self.assertNotIn("actor-qa-swarm", res.installed_skills)

            sync_res = sp.auto_sync_codex_skills_if_stale(tmpdir)
            self.assertEqual(sync_res["reason"], "up_to_date")
            self.assertFalse(sync_res["synced"])

    def test_core_default_negative_unknown_profile_and_routing_disambiguation(self):
        from tools.core import skill_router

        with self.assertRaises(ValueError):
            skill_profiles.filter_skills(profile_key="does-not-exist-opt1")

        # Previously missed EN prompt colliding between systematic-debugging and failure-autopsy-and-healing
        ev = skill_router.evaluate_skill_first_trigger(
            "Investigate root cause of unexpected test crash step by step before patching anything",
            repo_root=REPO_ROOT,
        )
        self.assertTrue(ev["is_triggered"])
        self.assertEqual(ev["recommended_skill"], "systematic-debugging")

    def test_core_default_boundary_full_opt_in_and_auto_empty_repo(self):
        import tempfile
        from tools.core import setup_project as sp

        with tempfile.TemporaryDirectory(prefix="full_opt1_") as tmpdir:
            res_full = sp.install_codex_skills(tmpdir, profile="full")
            self.assertGreaterEqual(len(res_full.installed_skills), 57)

        with tempfile.TemporaryDirectory(prefix="auto_opt1_") as tmpdir:
            res_auto = sp.install_codex_skills(tmpdir, profile="auto")
            # Empty repo with no detected framework resolves to lean 'core' (19 skills)
            self.assertEqual(len(res_auto.installed_skills), 19)

    def test_core_default_cli_and_resilience_real_eval_10_of_10(self):
        cmd = [sys.executable, os.path.join(REPO_ROOT, "benchmarks", "qa_eval", "skill_agent_real_eval.py"), "--gate", "--json"]
        proc = run_cli_inprocess(cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["passed_gate"])
        self.assertEqual(payload["composite_score_10"], 10.0)
        self.assertEqual(payload["en_top1_pct"], 100.0)
        self.assertEqual(payload["vi_top1_pct"], 100.0)


class TestComposableProfiles(unittest.TestCase):
    """4-scenario TDD tests for comma-separated composable skills profiles."""

    def test_positive_composable_profile_unions_skills_and_deploys_cleanly(self):
        import tempfile
        from tools.core import setup_project as sp

        core_ids = sp._resolve_profile_skill_ids("core")
        manual_ids = sp._resolve_profile_skill_ids("manual-qa")
        combo_ids = sp._resolve_profile_skill_ids("core,manual-qa")
        self.assertIsNotNone(core_ids)
        self.assertIsNotNone(manual_ids)
        self.assertIsNotNone(combo_ids)
        self.assertEqual(combo_ids, core_ids | manual_ids)
        self.assertGreater(len(combo_ids), len(core_ids))
        self.assertIn("clean-pom-crafter", combo_ids)
        self.assertIn("rbt-manual-testing", combo_ids)

        resolved_auto = sp._resolve_active_profile(
            "auto,manual-qa", {"framework": "Playwright", "language": "TypeScript"}
        )
        self.assertEqual(resolved_auto, "playwright,manual-qa")

        with tempfile.TemporaryDirectory() as tmp_dir:
            deploy = sp.install_codex_skills(tmp_dir, profile="core,manual-qa")
            self.assertEqual(len(deploy.installed_skills), len(combo_ids) + 7)
            self.assertIn("rbt-manual-testing", deploy.installed_skills)
            self.assertIn("clean-pom-crafter", deploy.installed_skills)
            manifest_path = os.path.join(tmp_dir, ".agents", "skills", ".synapse-managed.json")
            with open(manifest_path, "r", encoding="utf-8") as mf:
                manifest = json.load(mf)
            self.assertEqual(manifest["profile"], "core,manual-qa")
            self.assertEqual(
                manifest["skills_digest"],
                sp.compute_codex_skills_digest(profile="core,manual-qa"),
            )
            sync_res = sp.auto_sync_codex_skills_if_stale(tmp_dir)
            self.assertFalse(sync_res["synced"])
            self.assertEqual(sync_res["reason"], "up_to_date")

    def test_negative_composable_profile_rejects_unknown_or_empty_spec(self):
        import argparse
        from tools.core import setup_project as sp

        with self.assertRaises(argparse.ArgumentTypeError):
            sp._validate_profile_cli_arg("core,nonexistent-profile-xyz")
        with self.assertRaises(argparse.ArgumentTypeError):
            sp._validate_profile_cli_arg("   ")
        with self.assertRaises(argparse.ArgumentTypeError):
            sp._validate_profile_cli_arg(",,,")

    def test_boundary_composable_profile_deduplicates_and_collapses_full(self):
        from tools.core import setup_project as sp

        self.assertEqual(sp._validate_profile_cli_arg(" core , manual-qa , core "), "core,manual-qa")
        self.assertEqual(sp._validate_profile_cli_arg("core,full"), "full")
        self.assertIsNone(sp._resolve_profile_skill_ids("core,full"))
        self.assertEqual(
            sp._resolve_active_profile("auto,core", {"framework": "Generic", "language": "Unknown"}),
            "core",
        )

    def test_cli_setup_accepts_composable_profile_and_rejects_invalid_combo(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            setup_script = os.path.join(REPO_ROOT, "tools", "core", "setup_project.py")
            ok_proc = run_cli_inprocess(
                [
                    sys.executable,
                    setup_script,
                    tmp_dir,
                    "--profile",
                    "core,manual-qa",
                    "--dry-run",
                    "--no-browser",
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(ok_proc.returncode, 0, ok_proc.stderr)
            self.assertIn("CORE,MANUAL-QA", ok_proc.stdout)

            bad_proc = run_cli_inprocess(
                [
                    sys.executable,
                    setup_script,
                    tmp_dir,
                    "--profile",
                    "core,invalid-profile-xyz",
                    "--dry-run",
                    "--no-browser",
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertNotEqual(bad_proc.returncode, 0)
            self.assertIn("invalid-profile-xyz", bad_proc.stderr)


if __name__ == "__main__":
    unittest.main()
