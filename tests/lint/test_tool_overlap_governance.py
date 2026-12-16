#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario TDD Suite for M2: Tool Catalog Tiering & Anti-Overlap Governance."""

from dataclasses import FrozenInstanceError
import io
import json
import os
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import tools.lint.cli_schema_sentinel as css
from tools.lint.cli_schema_sentinel import ToolOverlapFindingDTO, detect_tool_overlaps
from tools.report.generate_tool_catalog import (
    build_catalog,
    generate_tool_index,
    infer_tool_risk_and_cli_metadata,
)


class TestToolOverlapGovernance(unittest.TestCase):
    def test_tool_overlap_positive(self):
        """Positive: catalog metadata includes surface_tier/canonical_group/superseded_by, TOOL_INDEX < 12KB, distinct tools have 0 overlaps."""
        meta = infer_tool_risk_and_cli_metadata(
            os.path.join(REPO_ROOT, "tools", "orchestration", "worktree_manager.py"),
            "worktree_manager.py",
        )
        self.assertIn("surface_tier", meta)
        self.assertIn(meta["surface_tier"], ("core_front_door", "internal_specialist"))
        self.assertIn("canonical_group", meta)
        self.assertIn("superseded_by", meta)

        catalog = build_catalog()
        self.assertEqual(catalog["total_tools"], 166)
        first = catalog["tools"][0]
        self.assertIn("surface_tier", first)
        self.assertIn("canonical_group", first)

        idx = generate_tool_index(catalog)
        idx_bytes = len(json.dumps(idx, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        self.assertLess(idx_bytes, 12 * 1024)

        # Stopwords & <= 2 char tokens must be filtered out
        toks = css._extract_overlap_tokens(
            {"file": "tools/core/a.py", "description": "for the tools synapse hub of in to"}
        )
        self.assertEqual(toks, set())

        with tempfile.TemporaryDirectory() as tmpdir:
            cat_path = os.path.join(tmpdir, "TOOL_CATALOG.json")
            with open(cat_path, "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "tools": [
                            {
                                "file": "tools/core/a.py",
                                "category": "Quality Gates",
                                "description": "Validates UTF-8 encoding and BOM bytes across source files",
                                "superseded_by": None,
                            },
                            {
                                "file": "tools/perf/b.py",
                                "category": "Performance Testing",
                                "description": "Profiles HTTP latency percentiles and throughput under load",
                                "superseded_by": None,
                            },
                        ]
                    },
                    fh,
                )
            findings = detect_tool_overlaps(cat_path, threshold=0.72)
            self.assertEqual(findings, [])

    def test_tool_overlap_negative(self):
        """Negative: near-duplicate ungrouped tools trigger ToolOverlapFindingDTO; DTO is frozen."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cat_path = os.path.join(tmpdir, "TOOL_CATALOG.json")
            with open(cat_path, "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "tools": [
                            {
                                "file": "tools/core/alpha_guard.py",
                                "category": "Quality Gates",
                                "description": "Scans python files for swallowed exceptions and hard sleep delays",
                                "superseded_by": None,
                            },
                            {
                                "file": "tools/lint/beta_guard.py",
                                "category": "Quality Gates",
                                "description": "Scans python files for swallowed exceptions and hard sleep delays",
                                "superseded_by": None,
                            },
                        ]
                    },
                    fh,
                )
            findings = detect_tool_overlaps(cat_path, threshold=0.72)
            self.assertEqual(len(findings), 1)
            finding = findings[0]
            self.assertIsInstance(finding, ToolOverlapFindingDTO)
            self.assertGreaterEqual(finding.similarity_score, 0.72)
            self.assertEqual(finding.shared_group, "Quality Gates")
            self.assertIn("alpha_guard", finding.canonical_tool)
            self.assertIn("beta_guard", finding.overlapping_tool)
            with self.assertRaises(FrozenInstanceError):
                finding.similarity_score = 0.0  # type: ignore[misc]

            # If one tool declares superseded_by, it is already consolidated -> no finding
            with open(cat_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            data["tools"][1]["superseded_by"] = "tools/core/alpha_guard.py"
            with open(cat_path, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            self.assertEqual(detect_tool_overlaps(cat_path, threshold=0.72), [])

    def test_tool_overlap_boundary(self):
        """Boundary: empty tools list returns []; missing catalog raises FileNotFoundError; bad threshold raises ValueError."""
        with self.assertRaises(FileNotFoundError):
            detect_tool_overlaps("/nonexistent/path/TOOL_CATALOG.json")

        with tempfile.TemporaryDirectory() as tmpdir:
            empty_cat = os.path.join(tmpdir, "empty.json")
            with open(empty_cat, "w", encoding="utf-8") as fh:
                json.dump({"tools": []}, fh)
            self.assertEqual(detect_tool_overlaps(empty_cat), [])
            with self.assertRaises(ValueError):
                detect_tool_overlaps(empty_cat, threshold=1.5)
            with self.assertRaises(ValueError):
                detect_tool_overlaps(empty_cat, threshold=0.0)

    def test_tool_overlap_cli_and_resilience(self):
        """CLI & Resilience: cli_schema_sentinel.py --check-overlap --json emits structured overlap report."""
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = css.main(["--check-overlap", "--json"])
        self.assertEqual(rc, 0)
        in_proc = json.loads(buf.getvalue())
        self.assertEqual(in_proc["status"], "PASS")
        self.assertEqual(in_proc["overlap_count"], 0)

        sentinel = os.path.join(REPO_ROOT, "tools", "lint", "cli_schema_sentinel.py")
        proc = run_cli_inprocess(
            [sys.executable, sentinel, "--check-overlap", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["status"], "PASS")
        self.assertIn("overlap_count", payload)
        self.assertIn("overlaps", payload)
        self.assertEqual(payload["overlap_count"], 0)

    def test_cross_category_overlap_and_verify_all_gate(self):
        """M2: cross-category near-duplicates are caught and verify_all exposes run_tool_overlap_gate."""
        import tools.core.verify_all as verify_all

        with tempfile.TemporaryDirectory() as tmpdir:
            cat_path = os.path.join(tmpdir, "TOOL_CATALOG.json")
            with open(cat_path, "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "tools": [
                            {
                                "file": "tools/core/duplicate_probe.py",
                                "category": "Core Platform",
                                "description": "Validates OpenAPI contract responses against schema rules",
                                "superseded_by": None,
                            },
                            {
                                "file": "tools/api/duplicate_probe_v2.py",
                                "category": "API & Contracts",
                                "description": "Validates OpenAPI contract responses against schema rules",
                                "superseded_by": None,
                            },
                        ]
                    },
                    fh,
                )
            with self.assertRaises(ValueError):
                detect_tool_overlaps(cat_path, threshold=0.80, cross_category_threshold=1.2)
            findings = detect_tool_overlaps(cat_path, threshold=0.80, cross_category_threshold=0.85)
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0].shared_group, "cross-category")

            # Passing catalog yields clean overlap gate verdict in verify_all
            with open(cat_path, "w", encoding="utf-8") as fh:
                json.dump({"tools": []}, fh)
            os.makedirs(os.path.join(tmpdir, "tools"), exist_ok=True)
            os.replace(cat_path, os.path.join(tmpdir, "tools", "TOOL_CATALOG.json"))
            self.assertTrue(hasattr(verify_all, "run_tool_overlap_gate"))
            ok, msg = verify_all.run_tool_overlap_gate(tmpdir)
            self.assertTrue(ok)
            self.assertEqual(msg, "")

            # Duplicate catalog blocks run_tool_overlap_gate cleanly
            with open(os.path.join(tmpdir, "tools", "TOOL_CATALOG.json"), "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "tools": [
                            {
                                "file": "tools/core/dup_a.py",
                                "category": "Quality Gates",
                                "description": "Checks UTF8 byte order marks across files",
                                "superseded_by": None,
                            },
                            {
                                "file": "tools/lint/dup_b.py",
                                "category": "Quality Gates",
                                "description": "Checks UTF8 byte order marks across files",
                                "superseded_by": None,
                            },
                        ]
                    },
                    fh,
                )
            bad_ok, bad_msg = verify_all.run_tool_overlap_gate(tmpdir)
            self.assertFalse(bad_ok)
            self.assertIn("dup_a", bad_msg)


if __name__ == "__main__":
    unittest.main()
