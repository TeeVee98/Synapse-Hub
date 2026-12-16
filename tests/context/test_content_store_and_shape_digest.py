#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario TDD Suite for M1: Dual-Index FTS5 ContentStore & ShapeDigestEngine."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
import os
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
import unittest

WORKTREE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if WORKTREE_ROOT not in sys.path:
    sys.path.insert(0, WORKTREE_ROOT)

from tools.context.content_store import (
    ChunkRecordDTO,
    ContentSearchHitDTO,
    ContentStore,
    ContentStoreIndexReceiptDTO,
    _levenshtein,
    _trim_utf8,
)
from tools.context.shape_digest import (
    ShapeDigestEngine,
    ShapeDigestResultDTO,
    _rank_strings,
)


class TestContentStoreAndShapeDigest(unittest.TestCase):
    """Covers Positive, Negative, Boundary, and Resilience/CLI scenarios for M1."""

    def test_positive_dual_fts5_chunking_memory_and_shape_digest(self) -> None:
        """Positive: Markdown fence chunking, Porter+Trigram+Typo+Memory search, and JSON/Drain digests."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # 1. Auto-memory file inside worktree
            agents_md = os.path.join(tmpdir, "AGENTS.md")
            with open(agents_md, "w", encoding="utf-8") as fh:
                fh.write("# Workspace Rules\n\nAlways use getByTestId locators in CheckoutPage.\n")

            db_path = os.path.join(tmpdir, "context_store.db")
            store = ContentStore(db_path=db_path)

            md_doc = (
                "# Auth\n\n"
                "## Login Flow\n\n"
                "Handles user authentication and session refresh tokens.\n\n"
                "```python\n"
                "def verify_login_token(token_id: str) -> bool:\n"
                "    return locator_helper.getByTestId('submit-btn').is_visible()\n"
                "```\n\n"
                "## Error Handling\n\n"
                "Throws ERR_CONNECTION_REFUSED when upstream gateway stalls.\n"
            )
            chunks = store.chunk_content(md_doc, kind="md", max_bytes=260)
            self.assertGreaterEqual(len(chunks), 2)
            self.assertTrue(all(isinstance(c, ChunkRecordDTO) for c in chunks))
            # Fenced code block must remain intact (opener + closer in same chunk)
            code_chunks = [c for c in chunks if "def verify_login_token" in c.text]
            self.assertEqual(len(code_chunks), 1)
            self.assertIn("```python", code_chunks[0].text)
            self.assertIn("```", code_chunks[0].text.splitlines()[-1])
            self.assertIn("Login Flow", code_chunks[0].heading_path)

            receipt = store.index_text(
                session_id="sess-1",
                worktree=tmpdir,
                label="docs/auth_guide.md",
                content=md_doc,
                kind="path",
                content_type="md",
                index_units=True,
            )
            self.assertIsInstance(receipt, ContentStoreIndexReceiptDTO)
            self.assertGreater(receipt.source_id, 0)
            self.assertTrue(receipt.source_handle.startswith("s"))
            self.assertGreater(receipt.chunk_count, 0)
            self.assertGreater(receipt.unit_count, 0)

            # Porter stemming + memory hit
            prose_hits = store.search(
                ["authenticating refresh"],
                scope="worktree",
                session_id="sess-1",
                worktree=tmpdir,
                include_memory=True,
            )
            self.assertGreaterEqual(len(prose_hits), 1)
            self.assertTrue(all(isinstance(h, ContentSearchHitDTO) for h in prose_hits))
            self.assertTrue(any("authentication" in h.snippet.lower() for h in prose_hits))

            # Trigram exact identifier match + unified memory hit from AGENTS.md
            id_hits = store.search(
                ["getByTestId"],
                scope="worktree",
                session_id="sess-1",
                worktree=tmpdir,
                include_memory=True,
            )
            self.assertTrue(any(h.origin == "content" and "getByTestId" in h.snippet for h in id_hits))
            self.assertTrue(any(h.origin == "memory" and "AGENTS.md" in h.source_label for h in id_hits))

            # Typo correction via fts5vocab ("authentcation" -> "authentication")
            typo_hits = store.search(
                ["authentcation"],
                scope="session",
                session_id="sess-1",
                worktree=tmpdir,
                include_memory=False,
            )
            self.assertGreaterEqual(len(typo_hits), 1)

            # List & Source Meta & Purge
            listed = store.list_source_chunks(receipt.source_handle)
            self.assertEqual(len(listed), receipt.chunk_count)
            meta = store.get_source_meta(receipt.source_handle)
            self.assertIsNotNone(meta)
            assert meta is not None
            self.assertEqual(meta.source_id, receipt.source_id)
            self.assertEqual(meta.chunk_count, receipt.chunk_count)
            with self.assertRaises(FrozenInstanceError):
                receipt.chunk_count = 999  # type: ignore[misc]
            with self.assertRaises(FrozenInstanceError):
                chunks[0].ord_index = 99  # type: ignore[misc]
            with self.assertRaises(FrozenInstanceError):
                prose_hits[0].score = 0.0  # type: ignore[misc]
            deleted = store.purge("source", receipt.source_handle)
            self.assertGreater(deleted, 0)
            self.assertIsNone(store.get_source_meta(receipt.source_handle))

            # 2. ShapeDigestEngine: JSON skewed outlier
            engine = ShapeDigestEngine()
            records = [
                {"id": i, "service": "checkout", "status": "ok", "latency_ms": 12 + i}
                for i in range(25)
            ]
            records[17]["status"] = "failed"
            records[17]["error"] = "timeout_gateway"
            json_payload = json.dumps(records)

            skewed = engine.compute_digest(json_payload, query="failed status timeout", budget_bytes=400)
            self.assertIsInstance(skewed, ShapeDigestResultDTO)
            assert skewed is not None
            self.assertEqual(skewed.strategy, "json_skewed")
            self.assertEqual(skewed.rare_units_count, 1)
            self.assertIn("failed", skewed.digest_text)
            self.assertLessEqual(skewed.bytes_used, 400)
            with self.assertRaises(FrozenInstanceError):
                skewed.bytes_used = 0  # type: ignore[misc]

            # Multi-categorical skewed (2 common values >= 3 rows each + 1 rare value <= 2 rows)
            multi_cat = [
                {"id": i, "env": ("prod" if i < 10 else "staging" if i < 20 else "canary" if i < 23 else "sandbox")}
                for i in range(24)
            ]
            multi_digest = engine.compute_digest(json.dumps(multi_cat), query="sandbox env", budget_bytes=400)
            assert multi_digest is not None
            self.assertEqual(multi_digest.strategy, "json_skewed")
            self.assertIn("sandbox", multi_digest.digest_text)

            # Single common + many rare (distinct=4, common < 2) must NOT trigger json_skewed
            non_skewed_cat = (
                [{"id": i, "env": "prod"} for i in range(18)]
                + [{"id": 18, "env": "a"}, {"id": 19, "env": "b"}, {"id": 20, "env": "c"}]
            )
            self.assertIsNone(engine.compute_digest(json.dumps(non_skewed_cat), query="env", budget_bytes=400))

            # ShapeDigestEngine: JSON numeric extremes
            uniform_records = [
                {"id": i, "latency_ms": 10 + i * 5, "region": "us-east"}
                for i in range(22)
            ]
            extremes = engine.compute_digest(
                json.dumps(uniform_records),
                query="highest latency_ms",
                budget_bytes=400,
            )
            assert extremes is not None
            self.assertEqual(extremes.strategy, "json_extremes")
            self.assertIn("115", extremes.digest_text)

            # ShapeDigestEngine: JSON row BM25 query
            row_hits = engine.query_json_rows(json_payload, query="timeout_gateway", max_rows=3, row_budget_bytes=300)
            assert row_hits is not None
            self.assertIn("timeout_gateway", row_hits.digest_text)

            # ShapeDigestEngine: Drain-style log miner
            log_lines = [f"2026-12-02 INFO worker={i % 3} handled request_id={1000 + i} status=200" for i in range(24)]
            log_lines.insert(14, "2026-12-02 FATAL kernel out_of_memory killed process pid=9912")
            drain = engine.compute_digest("\n".join(log_lines), query="fatal memory killed", budget_bytes=400)
            assert drain is not None
            self.assertEqual(drain.strategy, "drain_lines")
            self.assertIn("out_of_memory", drain.digest_text)

    def test_negative_malformed_inputs_and_fts_injection(self) -> None:
        """Negative: malformed JSON, broken FTS5 syntax, and invalid purge scope never crash unpredictably."""
        with tempfile.TemporaryDirectory() as tmpdir:
            store = ContentStore(db_path=os.path.join(tmpdir, "neg.db"))
            store.index_text("s1", tmpdir, "notes.txt", "safe sample line\nanother line", kind="content")

            # Hostile/unterminated FTS5 operators must be sanitized and never raise OperationalError
            hits = store.search(['"unterminated OR AND NOT * () : ^'], scope="session", session_id="s1", worktree=tmpdir)
            self.assertIsInstance(hits, list)

            with self.assertRaises(ValueError):
                store.purge("invalid_scope", "x")  # type: ignore[arg-type]

            engine = ShapeDigestEngine()
            self.assertIsNone(engine.compute_digest('{"not": "an array"}', query="not", budget_bytes=256))
            self.assertIsNone(engine.compute_digest("[{malformed json", query="error", budget_bytes=256))
            self.assertIsNone(engine.query_json_rows('{"not": "an array"}', query="not"))
            # Constant key (distinct=1) & high-cardinality key (distinct > 8) & 80% non-dominant (not >= 90%) -> None
            const_rows = [{"id": i, "tag": "same"} for i in range(22)]
            self.assertIsNone(engine.compute_digest(json.dumps(const_rows), query="tag", budget_bytes=300))
            hi_card = [{"id": i, "bucket": f"b{i % 10}"} for i in range(25)]
            self.assertIsNone(engine.compute_digest(json.dumps(hi_card), query="bucket", budget_bytes=300))
            not_dom = [{"id": i, "state": ("ok" if i < 20 else "err")} for i in range(24)]  # 20/24 = 83% < 90%
            self.assertIsNone(engine.compute_digest(json.dumps(not_dom), query="state", budget_bytes=300))
            too_many_rare = [{"id": i, "state": ("ok" if i < 36 else "err")} for i in range(40)]  # 4 rare > SHAPE_RARE_MAX(2)
            self.assertIsNone(engine.compute_digest(json.dumps(too_many_rare), query="state", budget_bytes=300))

            # Direct helper boundary checks (_trim_utf8, _levenshtein, _rank_strings)
            self.assertEqual(_trim_utf8("", 10), "")
            self.assertEqual(_trim_utf8("hello", 0), "")
            self.assertEqual(_trim_utf8("hello", 10), "hello")
            self.assertEqual(_trim_utf8("hello world", 5), "hello")
            self.assertEqual(_levenshtein("alpha", "alpha", 2), 0)
            self.assertEqual(_levenshtein("alpha", "alpba", 2), 1)
            self.assertEqual(_levenshtein("alpha", "alpxy", 2), 2)
            self.assertGreater(_levenshtein("alpha", "axxxx", 2), 2)
            self.assertGreater(_levenshtein("alpha", "a", 2), 2)
            self.assertEqual(_rank_strings(["auth_token_err", "ok"], "token")[0] > 0.0, True)

    def test_boundary_empty_small_and_tight_budget(self) -> None:
        """Boundary: empty strings, < 20 JSON rows, tight byte caps, and DB isolation."""
        with tempfile.TemporaryDirectory() as tmpdir:
            store_a = ContentStore(db_path=os.path.join(tmpdir, "a.db"))
            store_b = ContentStore(db_path=os.path.join(tmpdir, "b.db"))

            self.assertEqual(store_a.chunk_content("", kind="md"), [])
            self.assertEqual(store_a.search(["", "   "], scope="session", session_id="s1", worktree=tmpdir), [])

            store_a.index_text("s1", tmpdir, "only_a.txt", "unique_alpha_marker", kind="content")
            self.assertEqual(
                store_b.search(["unique_alpha_marker"], scope="project", session_id="s1", worktree=tmpdir, include_memory=False),
                [],
            )

            engine = ShapeDigestEngine()
            self.assertIsNone(engine.compute_digest("", query="x", budget_bytes=256))
            small_json = json.dumps([{"id": i, "status": "ok"} for i in range(19)])
            self.assertIsNone(engine.compute_digest(small_json, query="status", budget_bytes=256))

            # Tight byte budget must strictly hold
            records = [{"id": i, "status": "ok", "msg": "x" * 20} for i in range(25)]
            records[5]["status"] = "err"
            tight = engine.compute_digest(json.dumps(records), query="err status", budget_bytes=95)
            if tight is not None:
                self.assertLessEqual(len(tight.digest_text.encode("utf-8")), 95)

    def test_resilience_and_cli_contracts_plus_no_trigram_fallback(self) -> None:
        """Resilience & CLI: CLI JSON contracts for content_store & shape_digest + fallback without trigram."""
        with tempfile.TemporaryDirectory() as tmpdir:
            store = ContentStore(db_path=os.path.join(tmpdir, "fallback.db"))
            # Force fallback path simulating older SQLite without trigram
            store.has_trigram = False
            store.index_text("s1", tmpdir, "page.ts", "await this.getByTestId('pay_now_btn').click()", kind="path")
            fb_hits = store.search(["pay_now_btn"], scope="session", session_id="s1", worktree=tmpdir, include_memory=False)
            self.assertGreaterEqual(len(fb_hits), 1)
            self.assertIn("pay_now_btn", fb_hits[0].snippet)

            # CLI verification for content_store.py and shape_digest.py
            sample_file = os.path.join(tmpdir, "sample.log")
            with open(sample_file, "w", encoding="utf-8") as fh:
                fh.write("\n".join([f"INFO tick={i}" for i in range(22)] + ["ERROR critical_timeout_token"]))

            db_cli = os.path.join(tmpdir, "cli.db")
            idx_proc = run_cli_inprocess(
                [
                    sys.executable,
                    "tools/context/content_store.py",
                    "--db-path",
                    db_cli,
                    "index",
                    "--file",
                    sample_file,
                    "--session-id",
                    "cli-s1",
                    "--worktree",
                    tmpdir,
                    "--json",
                ],
                cwd=WORKTREE_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=10,
            )
            self.assertEqual(idx_proc.returncode, 0, idx_proc.stderr)
            idx_data = json.loads(idx_proc.stdout)
            self.assertGreater(idx_data["source_id"], 0)

            srch_proc = run_cli_inprocess(
                [
                    sys.executable,
                    "tools/context/content_store.py",
                    "--db-path",
                    db_cli,
                    "search",
                    "critical_timeout_token",
                    "--session-id",
                    "cli-s1",
                    "--worktree",
                    tmpdir,
                    "--json",
                ],
                cwd=WORKTREE_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=10,
            )
            self.assertEqual(srch_proc.returncode, 0, srch_proc.stderr)
            srch_data = json.loads(srch_proc.stdout)
            self.assertGreaterEqual(len(srch_data["hits"]), 1)

            dig_proc = run_cli_inprocess(
                [
                    sys.executable,
                    "tools/context/shape_digest.py",
                    "--file",
                    sample_file,
                    "--query",
                    "critical_timeout_token",
                    "--budget",
                    "300",
                    "--json",
                ],
                cwd=WORKTREE_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=10,
            )
            self.assertEqual(dig_proc.returncode, 0, dig_proc.stderr)
            dig_data = json.loads(dig_proc.stdout)
            self.assertEqual(dig_data["strategy"], "drain_lines")


if __name__ == "__main__":
    unittest.main()
