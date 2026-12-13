#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario TDD tests for M9: Skill Client-Mode portability and progressive-disclosure token budgets."""

import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "tools" / "lint"))

import validate_skills_schema


class TestSkillClientPortability(unittest.TestCase):
    """Tests validate_client_mode_portability() across Positive, Negative, Boundary, and CLI/Resilience cases."""

    def _write_skill(self, root: Path, domain: str, skill_id: str, body: str) -> None:
        sdir = root / "skills" / domain / skill_id
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "SKILL.md").write_text(
            f"---\nname: {skill_id}\ndescription: Use when testing {skill_id}\n---\n\n{body}\n",
            encoding="utf-8",
        )

    def test_portability_positive_dual_cli_and_within_token_cap(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._write_skill(
                root,
                "01-web-automation",
                "sample-portable-skill",
                "Run `python3 tools/core/verify_all.py` in Hub mode or `agent-qa verify` in Client-Project Mode (`SYNAPSE_MODE=client`).",
            )
            report = validate_skills_schema.validate_client_mode_portability(root, max_tokens_per_skill=3200)
            self.assertTrue(report.passed, f"Expected portable skill to pass, got: {report.findings}")
            self.assertEqual(report.checked_skills, 1)
            self.assertEqual(report.findings, ())

    def test_portability_negative_raw_python_tools_without_client_fallback(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._write_skill(
                root,
                "06-healing-and-resilience",
                "hub-only-skill",
                "Run `python tools/heal/auto_heal.py --fix` directly.",
            )
            report = validate_skills_schema.validate_client_mode_portability(root, max_tokens_per_skill=3200)
            self.assertFalse(report.passed)
            self.assertEqual(len(report.findings), 1)
            finding = report.findings[0]
            self.assertEqual(finding.skill_id, "hub-only-skill")
            self.assertTrue(finding.missing_client_mode_fallback)
            self.assertFalse(finding.token_budget_exceeded)
            self.assertIn("tools/heal/auto_heal.py", finding.raw_tool_refs)

    def test_portability_boundary_exact_token_ceiling_and_empty_dir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            empty_report = validate_skills_schema.validate_client_mode_portability(root, max_tokens_per_skill=3200)
            self.assertTrue(empty_report.passed)
            self.assertEqual(empty_report.checked_skills, 0)

            # Oversized skill > 3,200 est tokens (> 12,800 chars)
            self._write_skill(
                root,
                "02-test-design",
                "oversized-skill",
                "Client mode uses `agent-qa verify`.\n" + ("word " * 3000),
            )
            big_report = validate_skills_schema.validate_client_mode_portability(root, max_tokens_per_skill=3200)
            self.assertFalse(big_report.passed)
            self.assertEqual(len(big_report.findings), 1)
            self.assertTrue(big_report.findings[0].token_budget_exceeded)
            self.assertGreater(big_report.findings[0].est_tokens, 3200)

    def test_portability_cli_and_resilience_frozen_and_bilingual_bench_gate(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._write_skill(root, "01-web-automation", "ok-skill", "Use `agent-qa verify` in client mode.")
            r1 = validate_skills_schema.validate_client_mode_portability(root)
            r2 = validate_skills_schema.validate_client_mode_portability(root)
            self.assertEqual(r1, r2)
            with self.assertRaises(FrozenInstanceError):
                r1.passed = False  # type: ignore[misc]

        schema_script = REPO_ROOT / "tools" / "lint" / "validate_skills_schema.py"
        s_proc = subprocess.run(
            [sys.executable, str(schema_script), "--check-portability", "--json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(s_proc.returncode, 0, s_proc.stderr)
        s_payload = json.loads(s_proc.stdout)
        self.assertTrue(s_payload["passed"])
        self.assertTrue(s_payload["portability"]["passed"])
        self.assertEqual(s_payload["portability"]["checked_skills"], 51)

        bench_script = REPO_ROOT / "benchmarks" / "qa_eval" / "bilingual_vi_intent_bench.py"
        proc = subprocess.run(
            [sys.executable, str(bench_script), "--json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertGreaterEqual(payload["top1_accuracy_pct"], 95.0)
        self.assertGreaterEqual(payload["macro_precision_pct"], 95.0)
        self.assertGreaterEqual(payload["macro_recall_pct"], 95.0)
        self.assertLess(payload["expected_calibration_error"], 0.05)
        self.assertEqual(payload["homonym_fpr_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
