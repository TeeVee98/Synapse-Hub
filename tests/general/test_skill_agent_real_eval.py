#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario TDD tests for M11: Real-World 51-Skill & 15-Agent Trajectory Evaluation Arena."""

import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))


class TestSkillAgentRealEval(unittest.TestCase):
    """Tests benchmarks/qa_eval/skill_agent_real_eval.py across 4 mandatory scenarios."""

    def test_real_eval_positive_all_51_skills_and_15_agents_score_above_gate(self):
        from benchmarks.qa_eval.skill_agent_real_eval import run_real_world_skill_agent_eval

        report = run_real_world_skill_agent_eval(REPO_ROOT, min_score=9.5, min_top1_pct=95.0)
        self.assertTrue(report.passed_gate, f"Expected gate pass, blocking_defects={report.blocking_defects}")
        self.assertGreaterEqual(report.composite_score_10, 9.5)
        self.assertEqual(report.skills_total, 51)
        self.assertEqual(report.skills_portable_count, 51)
        self.assertEqual(report.agents_total, 15)
        self.assertEqual(report.agents_cassette_pass_count, 15)
        self.assertGreaterEqual(report.combined_top1_pct, 95.0)
        self.assertEqual(report.blocking_defects, ())

    def test_real_eval_negative_detects_broken_agent_and_unportable_skill(self):
        from benchmarks.qa_eval.skill_agent_real_eval import run_real_world_skill_agent_eval

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "skills" / "01-web-automation" / "broken-skill").mkdir(parents=True)
            (root / "skills" / "01-web-automation" / "broken-skill" / "SKILL.md").write_text(
                "---\nname: broken-skill\ndescription: Use when testing\n---\nRun `python tools/core/verify_all.py`.\n",
                encoding="utf-8",
            )
            (root / "skills_index.json").write_text(
                json.dumps({"skills": [{"id": "broken-skill", "domain": "01-web-automation", "path": "skills/01-web-automation/broken-skill/SKILL.md"}]}),
                encoding="utf-8",
            )
            (root / "ai-agents" / "personas").mkdir(parents=True)
            (root / "ai-agents" / "personas" / "orchestrator.md").write_text(
                "---\nname: orchestrator\nskills:\n  - missing-deleted-skill\n---\n# Broken\n",
                encoding="utf-8",
            )
            (root / "agents_manifest.json").write_text(
                json.dumps(
                    {
                        "fsm_stages": {"DISCOVERY": {"actors": ["orchestrator"], "specialist_hooks": []}},
                        "personas": [{"id": "orchestrator", "file": "ai-agents/personas/orchestrator.md"}],
                        "specialists": [],
                    }
                ),
                encoding="utf-8",
            )
            report = run_real_world_skill_agent_eval(root, min_score=9.5, min_top1_pct=95.0)
            self.assertFalse(report.passed_gate)
            self.assertLess(report.composite_score_10, 9.5)
            self.assertLess(report.pillar_scores["agent_integrity"], 10.0)
            self.assertLess(report.pillar_scores["runtime_orchestration"], 10.0)
            self.assertIn("ORTHOGONAL_AUDITOR_NOT_ENFORCED", report.blocking_defects)
            self.assertGreater(len(report.blocking_defects), 0)

            # Partial manifest (models_manifest present, synapse.config missing) must still fail orthogonal check
            (root / "models_manifest.json").write_text("{}", encoding="utf-8")
            partial_ortho = run_real_world_skill_agent_eval(root, min_score=9.5, min_top1_pct=95.0)
            self.assertIn("ORTHOGONAL_AUDITOR_NOT_ENFORCED", partial_ortho.blocking_defects)

            # Malformed entries without 'id' in skills/personas/specialists must be skipped safely without KeyError
            (root / "skills_index.json").write_text(
                json.dumps({"skills": [{"id": "broken-skill", "domain": "01-web-automation"}, {}]}),
                encoding="utf-8",
            )
            (root / "agents_manifest.json").write_text(
                json.dumps(
                    {
                        "fsm_stages": {"DISCOVERY": {"actors": ["orchestrator"], "specialist_hooks": []}},
                        "personas": [{"id": "orchestrator", "file": "ai-agents/personas/orchestrator.md"}, {}],
                        "specialists": [{}],
                    }
                ),
                encoding="utf-8",
            )
            resilient = run_real_world_skill_agent_eval(root)
            self.assertEqual(resilient.skills_total, 1)
            self.assertEqual(resilient.agents_total, 1)

    def test_real_eval_boundary_empty_repo_and_11_domain_client_manifest(self):
        from benchmarks.qa_eval.skill_agent_real_eval import run_real_world_skill_agent_eval

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            empty_report = run_real_world_skill_agent_eval(root)
            self.assertFalse(empty_report.passed_gate)
            self.assertEqual(empty_report.skills_total, 0)
            self.assertEqual(empty_report.agents_total, 0)
            self.assertIn("MISSING_CANONICAL_MANIFESTS", empty_report.blocking_defects)

            # Only one canonical manifest present must still fail closed with MISSING_CANONICAL_MANIFESTS
            (root / "skills_index.json").write_text(json.dumps({"skills": []}), encoding="utf-8")
            half_report = run_real_world_skill_agent_eval(root)
            self.assertFalse(half_report.passed_gate)
            self.assertIn("MISSING_CANONICAL_MANIFESTS", half_report.blocking_defects)

        manifest = json.loads((REPO_ROOT / "benchmarks" / "qa_eval" / "real_user_client_tasks.json").read_text(encoding="utf-8"))
        tasks = manifest.get("tasks", [])
        self.assertGreaterEqual(len(tasks), 22)
        domains = {t.get("skill_domain") for t in tasks if isinstance(t, dict)}
        self.assertEqual(len(domains), 11, f"Expected all 11 skill domains covered, got: {sorted(domains)}")

    def test_real_eval_cli_contract_json_gate_and_idempotent(self):
        from benchmarks.qa_eval.skill_agent_real_eval import run_real_world_skill_agent_eval

        r1 = run_real_world_skill_agent_eval(REPO_ROOT)
        r2 = run_real_world_skill_agent_eval(REPO_ROOT)
        self.assertEqual(r1, r2)
        with self.assertRaises(FrozenInstanceError):
            r1.passed_gate = False  # type: ignore[misc]

        script = REPO_ROOT / "benchmarks" / "qa_eval" / "skill_agent_real_eval.py"
        proc = run_cli_inprocess(
            [sys.executable, str(script), "--gate", "--json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["passed_gate"])
        self.assertGreaterEqual(payload["composite_score_10"], 9.5)
        self.assertEqual(payload["agents_cassette_pass_count"], 15)
        self.assertEqual(payload["skills_portable_count"], 51)


if __name__ == "__main__":
    unittest.main()
