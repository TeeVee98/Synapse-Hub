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


def test_m5_positive_db_heal_compact_projection_and_staleness(tmp_path):
    """Positive: healthy check, compact hit projection, and frontmatter SHA-256 staleness detection."""
    import hashlib
    import pytest
    import tools.context.content_store as cs

    for sym in ("DbHealReceiptDTO", "heal_content_store_db", "project_search_hits", "detect_stale_frontmatter_sources"):
        assert hasattr(cs, sym), f"{sym} missing"

    db_path = str(tmp_path / "healthy.db")
    with cs.ContentStore(db_path=db_path) as store:
        store.index_text(session_id="s1", worktree=str(tmp_path), label="a.md", content="hello world", kind="path")
    rcpt = cs.heal_content_store_db(db_path)
    assert isinstance(rcpt, cs.DbHealReceiptDTO)
    assert rcpt.healed is False
    assert rcpt.mode == "none"
    assert rcpt.orphan_dir is None
    assert rcpt.integrity_ok is True
    with pytest.raises(FrozenInstanceError):
        rcpt.healed = True  # type: ignore[misc]

    hits = [
        cs.ContentSearchHitDTO(
            source_id=7,
            source_label="docs/auth.md",
            ord_index=2,
            snippet="A" * 120,
            score=0.9,
            matched_all_terms=True,
            origin="content",
        )
    ]
    full_rows = cs.project_search_hits(hits)
    assert full_rows[0]["source_id"] == 7
    assert full_rows[0]["matched_all_terms"] is True
    assert len(str(full_rows[0]["snippet"])) == 120
    compact_rows = cs.project_search_hits(hits, compact=True, snippet_bytes=20)
    assert set(compact_rows[0].keys()) == {"id", "source", "snippet"}
    assert compact_rows[0]["id"] == "s7#2"
    assert compact_rows[0]["source"] == "docs/auth.md"
    assert len(str(compact_rows[0]["snippet"]).encode("utf-8")) <= 20

    # Frontmatter SHA-256 staleness detection (fresh, modified, missing)
    src_fresh = tmp_path / "fresh.md"
    src_fresh.write_text("unchanged", encoding="utf-8")
    src_mod = tmp_path / "mod.md"
    src_mod.write_text("changed now", encoding="utf-8")
    doc = tmp_path / "page.md"
    doc.write_text(
        "---\ntitle: Wiki\nsources:\n  - fresh.md\n  - mod.md\n  - gone.md\n---\nBody\n",
        encoding="utf-8",
    )
    recorded = {
        "fresh.md": hashlib.sha256(b"unchanged").hexdigest(),
        "mod.md": hashlib.sha256(b"old version").hexdigest(),
        "gone.md": hashlib.sha256(b"deleted").hexdigest(),
    }
    stale = cs.detect_stale_frontmatter_sources(str(doc), recorded)
    assert stale["stale"] is True
    assert stale["modified"] == ["mod.md"]
    assert stale["missing"] == ["gone.md"]
    assert stale["checked_count"] == 3


def test_m5_negative_orphan_wal_and_corrupt_db_non_destructive_heal(tmp_path):
    """Negative: orphan WAL moved verbatim to orphan-<UTC>/ and corrupt multi-owner DB backed up to .bak."""
    import sqlite3
    import tools.context.content_store as cs

    assert hasattr(cs, "heal_content_store_db")
    # Case 1: missing DB with orphan -wal/-shm
    orphan_db = tmp_path / "missing.db"
    wal = tmp_path / "missing.db-wal"
    shm = tmp_path / "missing.db-shm"
    wal.write_bytes(b"WAL_BYTES_INTACT")
    shm.write_bytes(b"SHM_BYTES_INTACT")
    o_rcpt = cs.heal_content_store_db(str(orphan_db))
    assert o_rcpt.healed is True
    assert o_rcpt.mode == "quarantined_recreated"
    assert o_rcpt.orphan_dir is not None and os.path.isdir(o_rcpt.orphan_dir)
    assert "orphan-" in os.path.basename(o_rcpt.orphan_dir)
    assert not wal.exists() and not shm.exists()
    assert (os.path.join(o_rcpt.orphan_dir, "missing.db-wal"))
    assert open(os.path.join(o_rcpt.orphan_dir, "missing.db-wal"), "rb").read() == b"WAL_BYTES_INTACT"

    # Case 2: corrupt DB with sole_owner=False renames aside to .bak
    bad_db = tmp_path / "corrupt.db"
    bad_db.write_bytes(b"NOT_A_VALID_SQLITE_FILE_HEADER_12345")
    b_rcpt = cs.heal_content_store_db(str(bad_db), sole_owner=False)
    assert b_rcpt.healed is True
    assert b_rcpt.mode == "quarantined_recreated"
    baks = [f for f in os.listdir(tmp_path) if f.startswith("corrupt.db.") and f.endswith(".bak")]
    assert len(baks) == 1
    assert (tmp_path / baks[0]).read_bytes() == b"NOT_A_VALID_SQLITE_FILE_HEADER_12345"

    # Case 3: sole_owner=True attempts in-place REINDEX+VACUUM on valid-but-tested DB
    idx_db = str(tmp_path / "reindex.db")
    conn = sqlite3.connect(idx_db)
    conn.execute("CREATE TABLE t(x TEXT)")
    conn.execute("CREATE INDEX idx_t ON t(x)")
    conn.execute("INSERT INTO t VALUES ('ok')")
    conn.commit()
    conn.close()
    r_ok = cs.heal_content_store_db(idx_db, sole_owner=True)
    assert r_ok.integrity_ok is True
    assert r_ok.mode == "none"
    # Simulate corrupt integrity check on otherwise readable DB -> sole_owner triggers in-place REINDEX+VACUUM
    from unittest.mock import patch, MagicMock
    with patch.object(cs, "_check_sqlite_integrity", return_value=False):
        healed = cs.heal_content_store_db(idx_db, sole_owner=True)
    assert healed.healed is True
    assert healed.mode == "in_place_reindex_vacuum"
    assert healed.integrity_ok is True
    # Single-row non-'ok' integrity output returns False (must NOT pass len(rows)==1 alone)
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    fake_conn.execute.return_value.fetchall.return_value = [("corrupt btree",)]
    with patch.object(cs.sqlite3, "connect", return_value=fake_conn):
        assert cs._check_sqlite_integrity(idx_db) is False
        assert cs._try_in_place_heal(idx_db) is False
        executed = [c.args[0] for c in fake_conn.execute.call_args_list]
        assert "REINDEX" in executed and "VACUUM" in executed


def test_m5_boundary_empty_inputs_and_no_frontmatter(tmp_path):
    """Boundary: empty hits list, missing DB with no WAL, and doc without frontmatter."""
    import tools.context.content_store as cs

    assert cs.project_search_hits([]) == []
    missing_clean = cs.heal_content_store_db(str(tmp_path / "absent.db"))
    assert missing_clean.healed is False
    assert missing_clean.mode == "none"
    assert missing_clean.integrity_ok is True

    plain = tmp_path / "plain.md"
    plain.write_text("# No Frontmatter\nJust text\n", encoding="utf-8")
    res = cs.detect_stale_frontmatter_sources(str(plain), {})
    assert res["stale"] is False
    assert res["modified"] == []
    assert res["missing"] == []
    assert res["checked_count"] == 0


def test_m5_resilience_missing_doc_and_corrupt_sole_owner_fallback(tmp_path):
    """CLI/Resilience: corrupt DB with sole_owner=True falls back to backup when REINDEX fails."""
    import tools.context.content_store as cs

    unreadable_db = tmp_path / "unrecoverable.db"
    unreadable_db.write_bytes(b"GARBAGE_BYTES")
    rcpt = cs.heal_content_store_db(str(unreadable_db), sole_owner=True)
    assert rcpt.healed is True
    assert rcpt.mode == "quarantined_recreated"
    assert rcpt.integrity_ok is True

    missing_doc = cs.detect_stale_frontmatter_sources(str(tmp_path / "nope.md"), {})
    assert missing_doc["stale"] is False
    assert missing_doc["checked_count"] == 0


def _wal_lock_holder(db_path: str, ready_q: object, release_ev: object) -> None:
    """Child process holding BEGIN IMMEDIATE on a SQLite WAL database until signaled."""
    import sqlite3

    conn = sqlite3.connect(db_path, timeout=5.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("BEGIN IMMEDIATE")
        ready_q.put("LOCKED")  # type: ignore[attr-defined]
        release_ev.wait(timeout=10.0)  # type: ignore[attr-defined]
        conn.rollback()
    finally:
        conn.close()


def test_p2w2_multiprocess_wal_contention_preserves_rows(tmp_path):
    """Real 2-process WAL contention: child holds BEGIN IMMEDIATE while sole_owner=False keeps all rows intact."""
    import multiprocessing
    import sqlite3
    import tools.context.content_store as cs

    db_path = str(tmp_path / "wal_race.db")
    store = cs.ContentStore(db_path=db_path)
    store.index_text("s1", str(tmp_path), "doc.md", "alpha beta gamma unique_wal_row", content_type="md")

    ctx = multiprocessing.get_context("spawn")
    ready_q = ctx.Queue()
    release_ev = ctx.Event()
    proc = ctx.Process(target=_wal_lock_holder, args=(db_path, ready_q, release_ev))
    proc.start()
    try:
        ready = ready_q.get(timeout=10.0)
        assert ready == "LOCKED"
        # While child holds write lock, non-owner heal must never destroy rows or raise
        rcpt_busy = cs.heal_content_store_db(db_path, sole_owner=False)
        assert rcpt_busy.healed is False
        assert rcpt_busy.mode == "none"
    finally:
        release_ev.set()
        proc.join(timeout=10.0)
    assert proc.exitcode == 0

    # After child releases lock, sole-owner heal succeeds cleanly with all rows preserved
    rcpt_ok = cs.heal_content_store_db(db_path, sole_owner=True)
    assert rcpt_ok.integrity_ok is True
    conn = sqlite3.connect(db_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
    finally:
        conn.close()
    assert count == 1


def test_ci_fix_sqlite_helpers_always_close_connection_on_error(tmp_path) -> None:
    """Regression: _check_sqlite_integrity and _try_in_place_heal close SQLite handles even on DatabaseError (WinError 32)."""
    import sqlite3
    from unittest.mock import MagicMock, patch
    import tools.context.content_store as cs

    db_path = str(tmp_path / "broken.db")
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    fake_conn.execute.side_effect = sqlite3.DatabaseError("file is not a database")
    with patch.object(cs.sqlite3, "connect", return_value=fake_conn):
        assert cs._check_sqlite_integrity(db_path) is False
    assert fake_conn.close.call_count == 1

    fake_conn_heal = MagicMock()
    fake_conn_heal.__enter__.return_value = fake_conn_heal
    fake_conn_heal.execute.side_effect = sqlite3.DatabaseError("file is not a database")
    with patch.object(cs.sqlite3, "connect", return_value=fake_conn_heal):
        assert cs._try_in_place_heal(db_path) is False
    assert fake_conn_heal.close.call_count == 1

