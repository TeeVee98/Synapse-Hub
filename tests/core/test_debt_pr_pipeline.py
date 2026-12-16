#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario TDD Suite for M5: Automated Tech-Debt & Evolution Cleanup PR Pipeline."""

from contextlib import redirect_stdout
from dataclasses import FrozenInstanceError
import io
import json
import os
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import tools.core.debt_harvester as dh
from tools.core.debt_harvester import DebtCleanupPRPayloadDTO, build_cleanup_pr_payload


class TestDebtPRPipeline(unittest.TestCase):
    def test_debt_pr_pipeline_positive(self):
        """Positive: builds bounded DebtCleanupPRPayloadDTO from shortcut markers and nightly workflow creates PRs."""
        with tempfile.TemporaryDirectory() as tmpdir:
            sample = os.path.join(tmpdir, "module_a.py")
            with open(sample, "w", encoding="utf-8") as fh:
                fh.write("# shortcut: linear scan <= 50 items, upgrade to index\nx = 1\n")

            payload = build_cleanup_pr_payload(tmpdir, max_items=1, date_slug="custom-slug")
            self.assertIsInstance(payload, DebtCleanupPRPayloadDTO)
            self.assertEqual(payload.branch_name, "chore/harness-debt-custom-slug")
            self.assertIn("custom-slug", payload.pr_title)
            self.assertEqual(payload.items_count, 1)
            self.assertEqual(payload.target_files, ["module_a.py"])
            self.assertIn("module_a.py:1", payload.pr_body)
            self.assertIn("linear scan", payload.pr_body)
            with self.assertRaises(FrozenInstanceError):
                payload.items_count = 99  # type: ignore[misc]

        wf_path = os.path.join(REPO_ROOT, ".github", "workflows", "nightly_evolution.yml")
        with open(wf_path, "r", encoding="utf-8") as fh:
            wf_text = fh.read()
        self.assertNotIn("git push origin main", wf_text)
        self.assertIn("gh pr create", wf_text)
        self.assertIn("chore/harness-debt-", wf_text)
        self.assertIn("debt_harvester.py", wf_text)

    def test_debt_pr_pipeline_negative(self):
        """Negative: missing repo_root raises FileNotFoundError; non-positive max_items raises ValueError."""
        with self.assertRaises(FileNotFoundError):
            build_cleanup_pr_payload("/nonexistent/repo_dir")
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(ValueError):
                build_cleanup_pr_payload(tmpdir, max_items=0)
            with self.assertRaises(ValueError):
                build_cleanup_pr_payload(tmpdir, max_items=-3)

    def test_debt_pr_pipeline_boundary(self):
        """Boundary: clean repo returns 0 items; > max_items entries are truncated to max_items with deduplicated target_files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            empty_res = build_cleanup_pr_payload(tmpdir, max_items=10, date_slug="20261201")
            self.assertEqual(empty_res.items_count, 0)
            self.assertEqual(empty_res.target_files, [])
            self.assertIn("No shortcut debt", empty_res.pr_body)

            sample = os.path.join(tmpdir, "many.py")
            with open(sample, "w", encoding="utf-8") as fh:
                for idx in range(5):
                    fh.write(f"# shortcut: item {idx} <= 10, upgrade later\n")
            bounded = build_cleanup_pr_payload(tmpdir, max_items=2, date_slug="20261201")
            self.assertEqual(bounded.items_count, 2)
            self.assertEqual(bounded.target_files, ["many.py"])

    def test_debt_pr_pipeline_cli_and_resilience(self):
        """CLI & Resilience: debt_harvester --format pr-body --json emits valid JSON both in-process and via CLI."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "demo.py"), "w", encoding="utf-8") as fh:
                fh.write("# shortcut: cache <= 100, upgrade to LRU\n")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = dh.run_cli([tmpdir, "--format", "pr-body", "--json"])
            self.assertEqual(rc, 0)
            in_proc = json.loads(buf.getvalue())
            self.assertEqual(in_proc["items_count"], 1)
            self.assertTrue(in_proc["branch_name"].startswith("chore/harness-debt-"))

            txt_buf = io.StringIO()
            with redirect_stdout(txt_buf):
                txt_rc = dh.run_cli([tmpdir, "--format", "pr-body"])
            self.assertEqual(txt_rc, 0)
            self.assertIn("Automated Harness & Tech-Debt Digest", txt_buf.getvalue())

            script = os.path.join(REPO_ROOT, "tools", "core", "debt_harvester.py")
            proc = run_cli_inprocess(
                [sys.executable, script, tmpdir, "--format", "pr-body", "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            cli_data = json.loads(proc.stdout)
            self.assertEqual(cli_data["items_count"], 1)
            self.assertIn("pr_body", cli_data)

    def test_m5_nightly_workflow_payload_and_gitignore_parity(self):
        """M5: nightly workflow consumes /tmp/debt_pr_payload.json and .gitignore allows reports/DEBT_LEDGER.md."""
        wf_path = os.path.join(REPO_ROOT, ".github", "workflows", "nightly_evolution.yml")
        with open(wf_path, "r", encoding="utf-8") as fh:
            wf_text = fh.read()
        self.assertIn("/tmp/debt_pr_payload.json", wf_text)
        self.assertIn("/tmp/debt_pr_body.md", wf_text)
        self.assertIn("reports/DEBT_LEDGER.md", wf_text)
        self.assertIn('--body-file /tmp/debt_pr_body.md', wf_text)

        gi_path = os.path.join(REPO_ROOT, ".gitignore")
        with open(gi_path, "r", encoding="utf-8") as fh:
            gi_lines = [line.strip() for line in fh.readlines()]
        self.assertIn("!reports/DEBT_LEDGER.md", gi_lines)


if __name__ == "__main__":
    unittest.main()
