#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tests/core/test_skill_consolidation_parity.py — Skill Consolidation Parity & Integrity Suite
---------------------------------------------------------------------------------------
Covers 4 mandatory verification scenarios for the 52-skill catalog after consolidation:
  1. Positive: 52 domain skills present with merged healing, lifecycle, CI/CD, and debt capabilities.
  2. Negative: Retired skill IDs and directories removed with zero dangling router/catalog refs.
  3. Boundary: 52/52 SHA-256 lockfile parity, AGENTS.md alignment, and 0 collision findings.
  4. CLI/Resilience: validate_skills_schema, check_version_sync, and skillspector --strict exit 0.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import re
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tools.hub.skill_canonical_digest as scd
from tools.hub.skill_canonical_digest import (
    TOTAL_REGISTERED_SKILLS,
    validate_lockfile_integrity,
)
from tools.core.skill_utterances_registry import SKILL_ROUTE_SPECS
from tools.lint.skill_collision_guard import SkillCollisionGuard

RETIRED_SKILLS = (
    "self-healing-locator",
    "playwright-webapp-testing",
    "github-actions-templates",
    "gitlab-ci-templates",
    "jenkins-pipeline-templates",
    "bats-testing-patterns",
    "technical-debt-harvester",
    "code-refactoring-refactor-clean",
)


class TestSkillConsolidationParity(unittest.TestCase):
    """Verifies consolidated 52-skill catalog, merged content, and zero regressions."""

    def test_positive_consolidated_skills_and_merged_capabilities(self) -> None:
        """Positive: 52 domain skills + merged healing, lifecycle, CI/CD, and debt capabilities."""
        index_data = json.loads((REPO_ROOT / "skills_index.json").read_text(encoding="utf-8"))
        manifest_data = json.loads((REPO_ROOT / "skills_manifest.json").read_text(encoding="utf-8"))

        self.assertEqual(TOTAL_REGISTERED_SKILLS, 52)
        self.assertEqual(len(index_data["skills"]), 52)
        self.assertEqual(len(manifest_data["skills"]), 52)
        self.assertEqual(len(SKILL_ROUTE_SPECS), 59)
        self.assertIn("formal-contract-verification", {skill["id"] for skill in manifest_data["skills"]})

        healing_dir = REPO_ROOT / "skills" / "06-healing-and-resilience" / "failure-autopsy-and-healing"
        healing_text = (healing_dir / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue((healing_dir / "examples" / "aom_diff_sample.json").is_file())
        self.assertIn("heuristic_locator_matcher.py", healing_text)
        self.assertIn("live_visual_healer.py", healing_text)

        e2e_dir = REPO_ROOT / "skills" / "01-web-automation" / "e2e-testing-patterns"
        e2e_text = (e2e_dir / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue((e2e_dir / "examples" / "server_lifecycle_playwright.py").is_file())
        self.assertIn("SYNAPSE_HEALTH_TOKEN", e2e_text)

        ci_dir = REPO_ROOT / "skills" / "09-ci-and-devops" / "ci-cd-pipeline-templates"
        ci_text = (ci_dir / "SKILL.md").read_text(encoding="utf-8")
        for sample in (
            "matrix_test_pipeline.yml",
            "jmeter_perf_pipeline.yml",
            "sample_gitlab_ci.yml",
            "jmeter_gitlab_ci.yml",
            "Jenkinsfile.example",
        ):
            self.assertTrue((ci_dir / "examples" / sample).is_file(), f"Missing CI example {sample}")
        self.assertIn("GitHub Actions", ci_text)
        self.assertIn("GitLab CI", ci_text)
        self.assertIn("Jenkins", ci_text)

        audit_text = (REPO_ROOT / "skills" / "08-code-quality" / "repo-quality-audit" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("shortcut:", audit_text)
        self.assertIn("debt_harvester.py", audit_text)

    def test_negative_retired_skills_and_dangling_refs_absent(self) -> None:
        """Negative: retired skill dirs and IDs must not appear in catalogs or core routers."""
        skill_dirs = {p.parent.name for p in (REPO_ROOT / "skills").glob("*/*/SKILL.md")}
        for retired in RETIRED_SKILLS:
            self.assertNotIn(retired, skill_dirs, f"Retired directory still exists: {retired}")

        index_ids = {s["id"] for s in json.loads((REPO_ROOT / "skills_index.json").read_text(encoding="utf-8"))["skills"]}
        manifest_ids = {
            s["id"] for s in json.loads((REPO_ROOT / "skills_manifest.json").read_text(encoding="utf-8"))["skills"]
        }
        lock_ids = set(json.loads((REPO_ROOT / "skills-lock.json").read_text(encoding="utf-8"))["skills"].keys())
        route_ids = {s.skill_id for s in SKILL_ROUTE_SPECS}

        for retired in RETIRED_SKILLS:
            self.assertNotIn(retired, index_ids)
            self.assertNotIn(retired, manifest_ids)
            self.assertNotIn(retired, lock_ids)
            self.assertNotIn(retired, route_ids)

        core_files = (
            REPO_ROOT / "tools" / "core" / "rules_router.py",
            REPO_ROOT / "tools" / "core" / "onboarding_wizard.py",
            REPO_ROOT / "tools" / "core" / "skill_router.py",
        )
        for cf in core_files:
            content = cf.read_text(encoding="utf-8")
            for retired in RETIRED_SKILLS:
                pat = rf"(?<![a-z0-9-]){re.escape(retired)}(?![a-z0-9-])"
                self.assertIsNone(re.search(pat, content), f"Dangling ref '{retired}' in {cf.name}")

    def test_boundary_lockfile_agents_md_and_collision_guard(self) -> None:
        """Boundary: 52/52 SHA-256 lockfile parity, AGENTS.md count alignment, 0 collisions."""
        ok, msg = validate_lockfile_integrity(str(REPO_ROOT), enforce_content_hash=True)
        self.assertTrue(ok, msg)
        self.assertIn("52/52 skills verified", msg)

        agents_txt = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("52 Modular Skills", agents_txt)
        self.assertNotIn("57 Modular Skills", agents_txt)

        guard = SkillCollisionGuard(skills_dir=str(REPO_ROOT / "skills"), threshold=0.75, warn_threshold=0.50)
        descs = guard.load_descriptions()
        self.assertEqual(len(descs), 52)
        passed, findings = guard.audit()
        self.assertTrue(passed, f"Collision guard failed: {findings}")
        self.assertEqual(findings, [])

    def test_cli_resilience_schema_version_sync_and_skillspector(self) -> None:
        """CLI/Resilience: schema validator, version sync, and SkillSpector exit 0."""
        commands = (
            [sys.executable, "tools/lint/validate_skills_schema.py", "--layer", "all", "--check-links"],
            [sys.executable, "tools/hub/check_version_sync.py"],
            [sys.executable, "tools/hub/skillspector.py", "--scan-skills", "--strict", "--format", "json"],
        )
        for cmd in commands:
            res = run_cli_inprocess(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(res.returncode, 0, f"Command failed {cmd}: {res.stdout}\n{res.stderr}")
            if "--format" in cmd:
                payload = json.loads(res.stdout)
                self.assertEqual(payload["total_findings"], 0)

    def test_verify_skill_consolidation_parity_contract(self) -> None:
        """Contract: positive parity, ValueError on non-positive count, boundary mismatch."""
        spec_cls = getattr(scd, "SkillConsolidationSpecDTO", None)
        result_cls = getattr(scd, "CatalogParityResultDTO", None)
        verify_fn = getattr(scd, "verify_skill_consolidation_parity", None)
        self.assertIsNotNone(spec_cls)
        self.assertIsNotNone(result_cls)
        self.assertIsNotNone(verify_fn)

        spec = spec_cls(
            source_skill_id="self-healing-locator",
            action="MERGE",
            target_skill_id="failure-autopsy-and-healing",
            preserved_tools=("heuristic_locator_matcher.py",),
            preserved_examples=("aom_diff_sample.json",),
        )
        self.assertEqual(spec.action, "MERGE")
        with self.assertRaises(FrozenInstanceError):
            spec.action = "DELETE"

        ok_res = verify_fn(52, 8, repo_root=str(REPO_ROOT))
        self.assertIsInstance(ok_res, result_cls)
        self.assertEqual(ok_res.domain_skill_count, 52)
        self.assertEqual(ok_res.workflow_skill_count, 8)
        self.assertTrue(ok_res.lockfile_verified)
        self.assertEqual(ok_res.router_route_count, 59)
        self.assertEqual(ok_res.broken_doc_links, 0)
        self.assertIsNone(ok_res.error_code)
        with self.assertRaises(FrozenInstanceError):
            ok_res.domain_skill_count = 0

        ok_default = verify_fn(52, 8)
        self.assertIsNone(ok_default.error_code)

        boundary_one = verify_fn(1, 8, repo_root=str(REPO_ROOT))
        self.assertEqual(boundary_one.error_code, "COUNT_MISMATCH")

        mismatch = verify_fn(51, 8, repo_root=str(REPO_ROOT))
        self.assertEqual(mismatch.error_code, "COUNT_MISMATCH")

        with self.assertRaises(ValueError):
            verify_fn(0, 8, repo_root=str(REPO_ROOT))


if __name__ == "__main__":
    unittest.main()
