#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario TDD tests for M9: Skill Client-Mode portability and progressive-disclosure token budgets."""

import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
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
        s_proc = run_cli_inprocess(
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
        self.assertEqual(s_payload["portability"]["checked_skills"], 52)

        bench_script = REPO_ROOT / "benchmarks" / "qa_eval" / "bilingual_vi_intent_bench.py"
        proc = run_cli_inprocess(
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


class TestSkillDepthParity(unittest.TestCase):
    """4-scenario TDD suite for M13: Mechanical skill depth parity gate (1,500..3,200 tokens + structured depth)."""

    def _write_skill(self, root: Path, domain: str, skill_id: str, body: str, with_ref: bool = False) -> None:
        sdir = root / "skills" / domain / skill_id
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "SKILL.md").write_text(
            f"---\nname: {skill_id}\ndescription: Use when testing {skill_id}\n---\n\n{body}\n",
            encoding="utf-8",
        )
        if with_ref:
            rdir = sdir / "references"
            rdir.mkdir(exist_ok=True)
            (rdir / "playbook.md").write_text("# Playbook\nDetailed test matrix.\n", encoding="utf-8")

    def test_depth_parity_positive_all_52_hub_skills_and_valid_fixture(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            body = (
                "| Col A | Col B |\n|---|---|\n| 1 | 2 |\n\n"
                "```bash\nagent-qa verify\n```\n\n"
                + ("Enterprise verification workflow step with clear oracle assertions. " * 95)
            )
            self._write_skill(root, "01-web-automation", "deep-skill", body, with_ref=True)
            report = validate_skills_schema.validate_skill_depth_parity(root)
            self.assertTrue(report.passed, f"Expected valid fixture to pass, got: {report.findings}")
            self.assertEqual(report.checked_skills, 1)
            self.assertEqual(report.findings, ())

        hub_report = validate_skills_schema.validate_skill_depth_parity(REPO_ROOT)
        self.assertTrue(hub_report.passed, f"Expected all 52 hub skills to pass depth gate, got: {hub_report.findings}")
        self.assertEqual(hub_report.checked_skills, 52)
        self.assertEqual(hub_report.findings, ())

    def test_depth_parity_negative_rejects_thin_stub_and_missing_artifacts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._write_skill(root, "07-data-and-state", "thin-stub", "Short prose without examples or tables.")
            report = validate_skills_schema.validate_skill_depth_parity(root)
            self.assertFalse(report.passed)
            self.assertEqual(len(report.findings), 1)
            f = report.findings[0]
            self.assertEqual(f.skill_id, "thin-stub")
            self.assertTrue(f.under_min_tokens)
            self.assertFalse(f.over_max_tokens)
            self.assertTrue(f.missing_structured_artifacts)
            self.assertEqual(f.code_block_count, 0)
            self.assertEqual(f.table_count, 0)
            self.assertEqual(f.reference_count, 0)

    def test_depth_parity_boundary_exact_min_max_tokens_and_empty_dir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            empty_report = validate_skills_schema.validate_skill_depth_parity(root)
            self.assertTrue(empty_report.passed)
            self.assertEqual(empty_report.checked_skills, 0)

            header = "---\nname: edge-skill\ndescription: Use when testing edge-skill\n---\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n```bash\necho ok\n```\n"
            sdir = root / "skills" / "01-web-automation" / "edge-skill"
            sdir.mkdir(parents=True)
            skill_md = sdir / "SKILL.md"

            # Exact 1,499 tokens (5,996 chars) -> under min
            skill_md.write_text(header + ("a" * (5996 - len(header))), encoding="utf-8")
            r_under = validate_skills_schema.validate_skill_depth_parity(root, min_tokens_per_skill=1500, max_tokens_per_skill=3200)
            self.assertFalse(r_under.passed)
            self.assertTrue(r_under.findings[0].under_min_tokens)

            # Exact 1,500 tokens (6,000 chars) -> pass
            skill_md.write_text(header + ("a" * (6000 - len(header))), encoding="utf-8")
            r_min_ok = validate_skills_schema.validate_skill_depth_parity(root, min_tokens_per_skill=1500, max_tokens_per_skill=3200)
            self.assertTrue(r_min_ok.passed, f"Expected exact 1500 tokens to pass: {r_min_ok.findings}")

            # Exact 3,200 tokens (12,800 chars) -> pass
            skill_md.write_text(header + ("a" * (12800 - len(header))), encoding="utf-8")
            r_max_ok = validate_skills_schema.validate_skill_depth_parity(root, min_tokens_per_skill=1500, max_tokens_per_skill=3200)
            self.assertTrue(r_max_ok.passed, f"Expected exact 3200 tokens to pass: {r_max_ok.findings}")

            # 3,201 tokens (12,804 chars) -> over max
            skill_md.write_text(header + ("a" * (12804 - len(header))), encoding="utf-8")
            r_over = validate_skills_schema.validate_skill_depth_parity(root, min_tokens_per_skill=1500, max_tokens_per_skill=3200)
            self.assertFalse(r_over.passed)
            self.assertTrue(r_over.findings[0].over_max_tokens)

    def test_depth_parity_cli_contract_and_resilience_frozen(self):
        r1 = validate_skills_schema.validate_skill_depth_parity(REPO_ROOT)
        r2 = validate_skills_schema.validate_skill_depth_parity(REPO_ROOT)
        self.assertEqual(r1, r2)
        with self.assertRaises(FrozenInstanceError):
            r1.passed = False  # type: ignore[misc]

        schema_script = REPO_ROOT / "tools" / "lint" / "validate_skills_schema.py"
        proc = run_cli_inprocess(
            [sys.executable, str(schema_script), "--check-portability", "--check-depth", "--json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["passed"])
        self.assertTrue(payload["depth_parity"]["passed"])
        self.assertEqual(payload["depth_parity"]["checked_skills"], 52)
        self.assertEqual(payload["depth_parity"]["findings"], [])


if __name__ == "__main__":
    unittest.main()


def test_explicit_codex_positive_exports(tmp_path):
    from tools.core import setup_project as sp
    for profile, count in (("core", 21), ("full", 61)):
        result = sp.install_codex_skills(str(tmp_path), profile)
        assert len(set(result.installed_skills)) == len(result.installed_skills) == count
        root = Path(result.target_dir)
        policies = {p.parents[1].name: p for p in root.glob("*/agents/openai.yaml")}
        assert set(policies) == {"teamwork", "ship", "release-qa"}
        for name, path in policies.items():
            assert (root / name / "SKILL.md").is_file()
            assert [line for line in path.read_text().splitlines() if not line.startswith("#")] == [
                "policy:", "  allow_implicit_invocation: false"]


def test_explicit_codex_negative_no_overwrite(tmp_path):
    from tools.core import setup_project as sp
    path = tmp_path / ".agents/skills/ship/agents/openai.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("custom")
    result = sp.install_codex_skills(str(tmp_path), "core")
    assert "ship" in result.skipped_existing and path.read_text() == "custom"
    assert (path.parents[2] / "teamwork/agents/openai.yaml").is_file()


def test_explicit_codex_boundary_metadata_only(tmp_path):
    from tools.core import setup_project as sp
    result = sp.install_codex_skills(str(tmp_path), "core")
    package = Path(result.target_dir) / "ship"
    path = package / "agents/openai.yaml"
    assert path.is_file()
    old = sp.compute_codex_skills_digest([("ship", str(package))])
    path.write_text("changed")
    assert sp.compute_codex_skills_digest([("ship", str(package))]) != old


def test_explicit_codex_cli_global_sync(tmp_path):
    from tools.core import host_sync
    (tmp_path / ".codex").mkdir()
    report = host_sync.sync_global_hosts(home_dir=tmp_path, hosts=["codex"])
    assert report.hosts[0].status == "synced"
    for name in ("teamwork", "ship", "release-qa"):
        assert (tmp_path / ".agents/skills" / name / "agents/openai.yaml").exists()
    assert host_sync.sync_global_hosts(home_dir=tmp_path, hosts=["codex"]).hosts[0].status == "up_to_date"
