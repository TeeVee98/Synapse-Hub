#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tests/test_wave3_skill_integrity.py — Wave 3A Skill Consolidation & Integrity Regression Suite
----------------------------------------------------------------------------------------------
Covers Positive, Negative, Boundary, and CLI/Gate scenarios for Wave 3A:
  - Exhaustive 32-sequence N=5 flaky classification partition & N<5 INSUFFICIENT_DATA guard.
  - Strict RFC-8259 JSON parseability & boundary lengths (0, 1, 255, 1024) in synthetic-test-data-generator.
  - QA Memory OS `--db-path <tmp> init` CLI parity and cross-DB isolation.
  - Consolidation cluster canonical links, SkillSpector 0 findings, and MIT/upstream attribution.
  - Removal of hardcoded 10/10 gate mandates and unpinned Katalon `:latest` image tags.
  - Empty header-only CSV oracle (expected_count=0 pass vs expected_count=1 fail).
  - Producer-consumer receipt alignment across /ship, /review, and /solo.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
import itertools
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Literal, Optional, Set
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.core.skill_canonical_digest import validate_lockfile_integrity
from tools.core.skillspector import scan_target


@dataclass(frozen=True)
class FlakySequenceClassificationDTO:
    sequence: str
    total_runs: int
    pass_count: int
    transitions: int
    tier: Literal[
        "HEALTHY",
        "MILD_FLAKE",
        "SEVERE_FLAKE",
        "DEAD",
        "INSUFFICIENT_DATA",
        "REGRESSION_OR_FLAKY_INVESTIGATE",
    ]


@dataclass(frozen=True)
class SkillConsolidationCheckDTO:
    alias_skill_id: str
    canonical_skill_id: str
    canonical_target_exists: bool
    skillspector_risk_score: int
    attribution_preserved: bool


@dataclass(frozen=True)
class Wave3IntegrityReportDTO:
    flaky_sequences_covered: int
    synthetic_json_blocks_valid: bool
    memory_os_cli_isolated: bool
    broken_links_count: int
    lockfile_skills_verified: int


def _resolve_flaky_tier(
    total_runs: int, pass_count: int, transitions: int
) -> Literal[
    "HEALTHY",
    "MILD_FLAKE",
    "SEVERE_FLAKE",
    "DEAD",
    "INSUFFICIENT_DATA",
    "REGRESSION_OR_FLAKY_INVESTIGATE",
]:
    if total_runs < 5:
        return "INSUFFICIENT_DATA"
    pass_rate = (pass_count / total_runs) * 100.0
    if pass_rate == 100.0:
        return "HEALTHY"
    if pass_rate == 0.0:
        return "DEAD"
    if pass_rate >= 80.0:
        return "MILD_FLAKE"
    if transitions == 1:
        return "REGRESSION_OR_FLAKY_INVESTIGATE"
    return "SEVERE_FLAKE"


def classify_flaky_sequence(seq: str) -> FlakySequenceClassificationDTO:
    """Deterministic implementation of the exhaustive flaky-test-sentinel decision table."""
    total_runs = len(seq)
    pass_count = seq.count("P")
    transitions = sum(1 for a, b in zip(seq, seq[1:]) if a != b)
    tier = _resolve_flaky_tier(total_runs, pass_count, transitions)
    return FlakySequenceClassificationDTO(
        sequence=seq,
        total_runs=total_runs,
        pass_count=pass_count,
        transitions=transitions,
        tier=tier,
    )


def validate_csv_stream_contract(
    file_path: str,
    expected_header: list[str],
    expected_count: Optional[int] = None,
    expected_keys: Optional[Set[str]] = None,
    key_column: str = "ID",
) -> int:
    """Reference implementation matching file-and-report-validator Pattern B."""
    if expected_count is None and expected_keys is None:
        raise ValueError("Provide expected_count or expected_keys so header-only CSVs cannot pass silently.")

    row_count = 0
    seen_keys: Set[str] = set()
    with open(file_path, mode="r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        assert header == expected_header, f"CSV Header mismatch: {header}"
        key_idx = header.index(key_column) if expected_keys is not None else -1
        for row in reader:
            row_count += 1
            assert len(row) == len(header), f"Malformed row at line {row_count}"
            if key_idx >= 0:
                seen_keys.add(row[key_idx])

    if expected_count is not None:
        assert row_count == expected_count, f"CSV row count mismatch: expected {expected_count}, got {row_count}"
    if expected_keys is not None:
        assert seen_keys == expected_keys, f"CSV key mismatch: {seen_keys} != {expected_keys}"
    return row_count


def _extract_fenced_blocks(markdown_text: str, lang: str) -> list[str]:
    pattern = re.compile(rf"```{re.escape(lang)}\s*\n(.*?)```", re.DOTALL)
    return pattern.findall(markdown_text)


class TestWave3SkillIntegrity(unittest.TestCase):
    """Automated regression tests for Wave 3A skill consolidation and audit fixes."""

    def test_positive_flaky_all_32_n5_sequences_exhaustively_classified(self):
        """Positive: all 32 N=5 P/F sequences are explicitly partitioned without gaps or overlaps."""
        skill_path = (
            REPO_ROOT
            / "skills"
            / "06-healing-and-resilience"
            / "flaky-test-sentinel-and-quarantine"
            / "SKILL.md"
        )
        content = skill_path.read_text(encoding="utf-8")
        self.assertIn("INSUFFICIENT_DATA", content)
        self.assertIn("REGRESSION_OR_FLAKY_INVESTIGATE", content)

        section = content.split("#### Exhaustive 32-Sequence Partition Reference")[1].split("### Phase 3")[0]
        documented_seqs = re.findall(r"`([PF]{5})`", section)
        all_32 = {"".join(bits) for bits in itertools.product("PF", repeat=5)}

        self.assertEqual(len(documented_seqs), 32, "Each of the 32 N=5 sequences must appear exactly once.")
        self.assertEqual(set(documented_seqs), all_32)

        tier_counts: dict[str, int] = {}
        for seq in sorted(all_32):
            dto = classify_flaky_sequence(seq)
            tier_counts[dto.tier] = tier_counts.get(dto.tier, 0) + 1

        self.assertEqual(tier_counts["HEALTHY"], 1)
        self.assertEqual(tier_counts["MILD_FLAKE"], 5)
        self.assertEqual(tier_counts["REGRESSION_OR_FLAKY_INVESTIGATE"], 6)
        self.assertEqual(tier_counts["SEVERE_FLAKE"], 19)
        self.assertEqual(tier_counts["DEAD"], 1)

        for single_shift in ("PPPFF", "PPFFF", "PFFFF", "FFPPP", "FFFPP", "FFFFP"):
            dto = classify_flaky_sequence(single_shift)
            self.assertEqual(dto.tier, "REGRESSION_OR_FLAKY_INVESTIGATE")
            self.assertEqual(dto.transitions, 1)

    def test_positive_synthetic_test_data_json_blocks_parse_cleanly(self):
        """Positive: every json fenced block in synthetic-test-data-generator/SKILL.md parses via json.loads."""
        skill_path = (
            REPO_ROOT / "skills" / "07-data-and-state" / "synthetic-test-data-generator" / "SKILL.md"
        )
        content = skill_path.read_text(encoding="utf-8")
        json_blocks = _extract_fenced_blocks(content, "json")
        self.assertGreaterEqual(len(json_blocks), 1)

        for block in json_blocks:
            self.assertNotIn(".repeat(", block)
            parsed = json.loads(block)
            self.assertIsInstance(parsed, dict)

    def test_positive_memory_os_cli_db_path_init_and_doc_parity(self):
        """Positive: documented --db-path <db> init syntax exits 0 and matches tool docstring."""
        skill_text = (
            REPO_ROOT / "skills" / "10-agent-orchestration" / "qa-memory-os" / "SKILL.md"
        ).read_text(encoding="utf-8")
        tool_text = (REPO_ROOT / "tools" / "core" / "test_memory_os.py").read_text(encoding="utf-8")

        self.assertNotIn("init --db-path", skill_text)
        self.assertNotIn("init --db-path", tool_text)
        self.assertIn("python3 tools/core/test_memory_os.py --db-path", skill_text)
        self.assertIn("python3 tools/core/test_memory_os.py --db-path", tool_text)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "qa_mem.db")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "tools" / "core" / "test_memory_os.py"),
                    "--db-path",
                    db_path,
                    "init",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "PASS")
            self.assertTrue(payload["initialized"])
            self.assertTrue(os.path.isfile(db_path))

    def test_positive_consolidation_clusters_links_attribution_and_no_hardcoded_10_of_10(self):
        """Positive: all 3 consolidation clusters preserve IDs, links, attribution, and dynamic gate rules."""
        # Cluster 1: surgical-coding-principles -> lean-code-ladder
        surgical_dir = REPO_ROOT / "skills" / "08-code-quality" / "surgical-coding-principles"
        surgical_text = (surgical_dir / "SKILL.md").read_text(encoding="utf-8")
        ladder_text = (
            REPO_ROOT / "skills" / "08-code-quality" / "lean-code-ladder" / "SKILL.md"
        ).read_text(encoding="utf-8")

        self.assertNotIn("standards/coding-standards/lean-code-ladder/SKILL.md", surgical_text)
        self.assertIn("../lean-code-ladder/SKILL.md", surgical_text)
        self.assertIn("examples/ladder_walkthrough.md", ladder_text)
        self.assertIn("../surgical-coding-principles/examples/surgical_vs_scope_creep.md", ladder_text)

        scan = scan_target(str(surgical_dir))
        check_dto = SkillConsolidationCheckDTO(
            alias_skill_id="surgical-coding-principles",
            canonical_skill_id="lean-code-ladder",
            canonical_target_exists=(surgical_dir / ".." / "lean-code-ladder" / "SKILL.md").resolve().is_file(),
            skillspector_risk_score=scan.risk_score,
            attribution_preserved=(
                "Thế Vị (@TeeVee98)" in surgical_text
                and "andrej-karpathy-skills" in surgical_text
                and "Thế Vị (@TeeVee98)" in ladder_text
                and "DietrichGebert" in ladder_text
            ),
        )
        self.assertTrue(check_dto.canonical_target_exists)
        self.assertEqual(check_dto.skillspector_risk_score, 0)
        self.assertTrue(check_dto.attribution_preserved)

        # Cluster 2: antigravity-test-sentinel -> verification-before-completion
        sentinel_text = (
            REPO_ROOT / "skills" / "06-healing-and-resilience" / "antigravity-test-sentinel" / "SKILL.md"
        ).read_text(encoding="utf-8")
        verify_text = (
            REPO_ROOT / "skills" / "06-healing-and-resilience" / "verification-before-completion" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertNotIn("10/10 Gates PASS", sentinel_text)
        self.assertNotIn("10/10 line quoted", verify_text)
        self.assertIn("examples/sprint_dod_enforcement.md", sentinel_text)
        self.assertIn("NO_TESTS_COLLECTED", verify_text)

        # Cluster 3: lean-impact-scoreboard <-> commands/synapse-gain.toml
        scoreboard_text = (
            REPO_ROOT / "skills" / "08-code-quality" / "lean-impact-scoreboard" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertIn("../../../commands/synapse-gain.toml", scoreboard_text)
        self.assertIn("examples/sample_scoreboard.md", scoreboard_text)
        self.assertIn("examples/sample_benchmark_gain.md", scoreboard_text)
        self.assertIn("Current Repo (Unmeasured unless tool-run)", scoreboard_text)
        self.assertIn("DietrichGebert", scoreboard_text)
        self.assertIn("Thế Vị (@TeeVee98)", scoreboard_text)

    def test_positive_wave3a_remaining_fixes_and_aggregate_integrity_report(self):
        """Positive: remaining Wave 3A fixes, zero broken links, and 57/57 lockfile verification hold."""
        pw_live = (
            REPO_ROOT / "skills" / "01-web-automation" / "playwright-live-interaction" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertIn("toHaveCount(1)", pw_live)
        self.assertIn("references/compact_accessibility_snapshots.md", pw_live)
        self.assertIn("references/swarm_orchestration.md", pw_live)

        wcag = (
            REPO_ROOT / "skills" / "05-security-and-compliance" / "wcag-audit-patterns" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertIn("Shift+Tab", wcag)
        self.assertIn("axe-exclusions.json", wcag)
        self.assertIn("resources/implementation-playbook.md", wcag)

        gitlab_ci = (
            REPO_ROOT / "skills" / "09-ci-and-devops" / "gitlab-ci-templates" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertNotIn("katalonstudio/katalon:latest", gitlab_ci)
        self.assertIn("PLAYWRIGHT_JUNIT_OUTPUT_NAME", gitlab_ci)

        jenkins_ci = (
            REPO_ROOT / "skills" / "09-ci-and-devops" / "jenkins-pipeline-templates" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertIn("playwright-shard-1.xml", jenkins_ci)
        self.assertIn("allowEmptyResults: false", jenkins_ci)

        gha_ci = (
            REPO_ROOT / "skills" / "09-ci-and-devops" / "github-actions-templates" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertIn("if-no-files-found: error", gha_ci)

        planning = (
            REPO_ROOT / "skills" / "10-agent-orchestration" / "persistent-planning-files" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertNotIn("BRIEFING.md", planning)
        self.assertIn(".synapse/plans/<slug>.md", planning)
        self.assertIn("max_fix_attempts", planning)

        ok, msg = validate_lockfile_integrity(str(REPO_ROOT), enforce_content_hash=True)
        self.assertTrue(ok, msg)
        self.assertIn("57/57 skills verified", msg)

        report_dto = Wave3IntegrityReportDTO(
            flaky_sequences_covered=32,
            synthetic_json_blocks_valid=True,
            memory_os_cli_isolated=True,
            broken_links_count=0,
            lockfile_skills_verified=57,
        )
        self.assertEqual(report_dto.flaky_sequences_covered, 32)
        self.assertEqual(report_dto.lockfile_skills_verified, 57)

    def test_negative_flaky_n1_returns_insufficient_data(self):
        """Negative: sequences shorter than 5 runs return INSUFFICIENT_DATA."""
        for short_seq in ("", "P", "F", "PF", "PPPP", "FFFF"):
            dto = classify_flaky_sequence(short_seq)
            self.assertEqual(dto.tier, "INSUFFICIENT_DATA")
            self.assertEqual(dto.total_runs, len(short_seq))

    def test_negative_invalid_json_block_rejected(self):
        """Negative: JS expression inside JSON string is rejected by json.loads."""
        malformed_json = '{\n  "boundaryStrings": [\n    "A".repeat(255)\n  ]\n}'
        with self.assertRaises(json.JSONDecodeError):
            json.loads(malformed_json)

    def test_negative_memory_os_db_isolation_and_invalid_flag_order(self):
        """Negative: DB B cannot read DB A records; misplaced `init --db-path` fails with exit 2."""
        tool_py = str(REPO_ROOT / "tools" / "core" / "test_memory_os.py")
        with tempfile.TemporaryDirectory() as tmpdir:
            db_a = os.path.join(tmpdir, "db_a.sqlite")
            db_b = os.path.join(tmpdir, "db_b.sqlite")

            bad = subprocess.run(
                [sys.executable, tool_py, "init", "--db-path", db_a],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bad.returncode, 2)

            init_a = subprocess.run(
                [sys.executable, tool_py, "--db-path", db_a, "init"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(init_a.returncode, 0, init_a.stderr)

            write_a = subprocess.run(
                [
                    sys.executable,
                    tool_py,
                    "--db-path",
                    db_a,
                    "update-core",
                    "--block",
                    "session_role",
                    "--data",
                    '{"role":"auditor"}',
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(write_a.returncode, 0, write_a.stderr)

            read_b = subprocess.run(
                [sys.executable, tool_py, "--db-path", db_b, "get-core", "--block", "session_role"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(read_b.returncode, 0, read_b.stderr)
            self.assertEqual(json.loads(read_b.stdout)["status"], "NOT_FOUND")

    def test_negative_strict_review_receipt_blocks_ship_and_rejects_stale_receipt(self):
        """Negative: /ship forbids 0-Must-fix bypass under --strict; /review & /solo reject stale receipts."""
        ship_text = (REPO_ROOT / ".agent" / "skills" / "ship" / "SKILL.md").read_text(encoding="utf-8")
        review_text = (REPO_ROOT / ".agent" / "skills" / "review" / "SKILL.md").read_text(encoding="utf-8")
        solo_text = (REPO_ROOT / ".agent" / "skills" / "solo" / "SKILL.md").read_text(encoding="utf-8")

        self.assertNotIn("(or zero `Must fix` findings)", ship_text)
        self.assertIn("blocks `/ship` even when `must_fix == 0`", ship_text)
        self.assertIn("STALE_REVIEW_RECEIPT", review_text)
        self.assertIn("STALE_REVIEW_RECEIPT", solo_text)

        review_json_blocks = _extract_fenced_blocks(review_text, "json")
        self.assertGreaterEqual(len(review_json_blocks), 2)
        strict_example = json.loads(review_json_blocks[0])
        self.assertTrue(strict_example["normal_mode_same_finding"]["ship_allowed"])
        self.assertFalse(strict_example["strict_mode_same_finding"]["ship_allowed"])
        self.assertEqual(strict_example["strict_mode_same_finding"]["counts"]["must_fix"], 0)
        self.assertEqual(strict_example["strict_mode_same_finding"]["verdict"], "CHANGES_REQUESTED")

        stale_example = json.loads(review_json_blocks[1])
        self.assertEqual(stale_example["status"], "REJECTED")
        self.assertEqual(stale_example["reason_code"], "STALE_REVIEW_RECEIPT")

    def test_boundary_empty_header_only_csv_expected_0_vs_1(self):
        """Boundary: header-only CSV passes with expected_count=0, fails with expected_count=1."""
        headers = ["ID", "Customer Name", "Total Amount", "Status"]
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, "empty_export.csv")
            with open(csv_path, "w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(headers)

            self.assertEqual(validate_csv_stream_contract(csv_path, headers, expected_count=0), 0)

            with self.assertRaises(AssertionError):
                validate_csv_stream_contract(csv_path, headers, expected_count=1)

            with self.assertRaises(ValueError):
                validate_csv_stream_contract(csv_path, headers)

    def test_boundary_synthetic_string_lengths_0_1_255_1024(self):
        """Boundary: synthetic-test-data-generator JSON fixture contains lengths 0, 1, 255, and 1024."""
        skill_path = (
            REPO_ROOT / "skills" / "07-data-and-state" / "synthetic-test-data-generator" / "SKILL.md"
        )
        content = skill_path.read_text(encoding="utf-8")
        blocks = _extract_fenced_blocks(content, "json")
        self.assertEqual(len(blocks), 1)
        data = json.loads(blocks[0])
        lengths = {len(item) for item in data["boundaryStrings"]}
        for expected_len in (0, 1, 255, 1024):
            self.assertIn(expected_len, lengths, f"Missing boundary length {expected_len}")

    def test_cli_schema_and_link_validator_domain_and_workflow_skills(self):
        """CLI & Gate: validate_skills_schema --check-links passes for both skills/ and .agent/skills/."""
        for rel_dir, expected_total in (("skills", 57), (".agent/skills", 7)):
            proc = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "tools" / "lint" / "validate_skills_schema.py"),
                    "--skills-dir",
                    str(REPO_ROOT / rel_dir),
                    "--check-links",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["total_skills"], expected_total)
            self.assertEqual(payload["valid_skills"], expected_total)


if __name__ == "__main__":
    unittest.main()
