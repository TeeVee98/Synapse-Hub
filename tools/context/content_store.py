#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/context/content_store.py — Dual-Index SQLite FTS5 Content Store.

Clean-room MIT implementation providing:
  - Markdown heading-path & fenced-code-block-aware chunking
  - Dual SQLite FTS5 indexing (Porter+Unicode61 + Trigram, with char n-gram fallback)
  - fts5vocab edit-distance typo correction on zero-hit queries
  - Indent-ancestor line_units indexing for compaction recall
  - Reciprocal Rank Fusion (RRF_K = 60) + unified worktree auto-memory search
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import io
import sys
import time
from datetime import datetime, timezone
from typing import Dict, Iterator, List, Literal, Optional, Sequence, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.bm25_retriever import BM25Index, char_ngrams

_logger = logging.getLogger(__name__)

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError) as exc:
        _logger.debug("stdio utf-8 reconfigure skipped: %s", exc)
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, OSError) as exc:
        _logger.debug("stdio utf-8 reconfigure skipped: %s", exc)

SCHEMA_VERSION = 1
MAX_CHUNK_BYTES = 4096
SNIPPET_MAX_BYTES = 800
RRF_K = 60
UNITS_BUDGET_BYTES = 2048
UNITS_ANCESTOR_FACTOR = 2

_STOPWORDS: frozenset[str] = frozenset({
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "at", "by", "is",
    "be", "it", "as", "do", "i", "for", "are", "but", "not", "you", "all",
    "can", "had", "was", "one", "our", "out", "has", "how", "its", "may",
    "who", "did", "get", "got", "let", "too", "will", "with", "this", "that",
    "from", "they", "been", "have", "some", "them", "than", "each", "into",
    "your", "could", "would", "about", "which", "their", "there", "should",
    "also", "very", "when", "what", "then", "these", "those", "being", "does",
    "both", "while", "where", "here", "were", "much", "any", "my", "me", "we",
})

_MEMORY_FILES: Tuple[Tuple[str, ...], ...] = (
    ("AGENTS.md",),
    ("CLAUDE.md",),
    ("CLAUDE.local.md",),
    (".claude", "CLAUDE.md"),
    ("GEMINI.md",),
    ("QWEN.md",),
    (".github", "copilot-instructions.md"),
)

_ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_OPEN_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")
_HANDLE_RE = re.compile(r"^s(\d+)$")
_WORD_RE = re.compile(r"[A-Za-z0-9_.-]+")


@dataclass(frozen=True)
class ChunkRecordDTO:
    ord_index: int
    text: str
    byte_count: int
    heading_path: str = ""


@dataclass(frozen=True)
class ContentSearchHitDTO:
    source_id: int
    source_label: str
    ord_index: int
    snippet: str
    score: float
    matched_all_terms: bool
    origin: Literal["content", "memory", "decision"]


@dataclass(frozen=True)
class ContentStoreIndexReceiptDTO:
    source_id: int
    source_handle: str
    label: str
    chunk_count: int
    unit_count: int
    bytes_total: int
    has_trigram: bool


def _utf8_bytes(text: str) -> int:
    return len(text.encode("utf-8"))


def _trim_utf8(text: str, max_bytes: int) -> str:
    if max_bytes <= 0 or not text:
        return ""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    return encoded[:max_bytes].decode("utf-8", errors="ignore")


def _extract_query_terms(query: str) -> List[str]:
    if not query:
        return []
    raw_tokens = [tok.strip(".:^()[]{}\"'`*") for tok in _WORD_RE.findall(query)]
    cleaned = [tok for tok in raw_tokens if tok]
    if not cleaned:
        return []
    seen: Set[str] = set()
    unique: List[str] = []
    for tok in cleaned:
        low = tok.lower()
        if low not in seen:
            seen.add(low)
            unique.append(tok)
    non_stop = [tok for tok in unique if tok.lower() not in _STOPWORDS]
    return non_stop if non_stop else unique


def _to_fts_match(terms: Sequence[str], joiner: str = " ") -> str:
    if not terms:
        return ""
    escaped = ['"' + t.replace('"', '""') + '"*' for t in terms]
    return joiner.join(escaped)


def _levenshtein(a: str, b: str, max_dist: int = 2) -> int:
    if abs(len(a) - len(b)) > max_dist:
        return max_dist + 1
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        row_min = i
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            val = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
            curr.append(val)
            if val < row_min:
                row_min = val
        if row_min > max_dist:
            return max_dist + 1
        prev = curr
    return prev[-1]


def _build_line_units(text: str) -> List[Tuple[int, str]]:
    """Builds indent-ancestor units in one stack pass for compact recall."""
    if not text:
        return []
    lines = text.replace("\r\n", "\n").splitlines()
    stack: List[Tuple[int, str, int]] = []
    units: List[Tuple[int, str]] = []
    ancestor_budget = UNITS_ANCESTOR_FACTOR * _utf8_bytes(text)

    for idx, line in enumerate(lines):
        stripped = line.lstrip(" \t")
        if not stripped:
            continue
        indent = len(line) - len(stripped)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        line_bytes = _utf8_bytes(line)
        size = line_bytes
        take_from = len(stack)
        while take_from > 0:
            add_bytes = stack[take_from - 1][2] + 1
            if size + add_bytes > UNITS_BUDGET_BYTES or (size - line_bytes + add_bytes) > ancestor_budget:
                break
            size += add_bytes
            take_from -= 1
        ancestor_budget -= size - line_bytes
        body_lines = [item[1] for item in stack[take_from:]] + [line]
        units.append((idx, "\n".join(body_lines)))
        stack.append((indent, line, line_bytes))
    return units


def _is_inside_worktree(worktree: str, candidate: str) -> bool:
    try:
        real_root = os.path.realpath(worktree)
        real_cand = os.path.realpath(candidate)
        return os.path.commonpath([real_root, real_cand]) == real_root
    except (OSError, ValueError):
        return False


def _read_worktree_memory_files(worktree: str) -> List[Tuple[str, str]]:
    if not worktree or not os.path.isdir(worktree):
        return []
    rel_paths: List[Tuple[str, ...]] = list(_MEMORY_FILES)
    steering_dir = os.path.join(worktree, ".kiro", "steering")
    if os.path.isdir(steering_dir):
        try:
            for name in sorted(os.listdir(steering_dir)):
                if name.endswith(".md"):
                    rel_paths.append((".kiro", "steering", name))
        except OSError as exc:
            _logger.debug("steering dir unreadable %s: %s", steering_dir, exc)

    loaded: List[Tuple[str, str]] = []
    for segs in rel_paths:
        full_path = os.path.join(worktree, *segs)
        if not os.path.isfile(full_path) or not _is_inside_worktree(worktree, full_path):
            continue
        try:
            with open(full_path, "r", encoding="utf-8", errors="replace") as fh:
                loaded.append(("/".join(segs), fh.read()))
        except OSError:
            continue
    return loaded


def _build_snippet(body: str, terms: Sequence[str], max_bytes: int = SNIPPET_MAX_BYTES) -> str:
    if _utf8_bytes(body) <= max_bytes:
        return body
    lines = body.splitlines()
    lower_terms = [t.lower() for t in terms if t]
    best_idx = 0
    best_hits = -1
    for i, ln in enumerate(lines):
        low = ln.lower()
        hits = sum(1 for t in lower_terms if t in low)
        if hits > best_hits:
            best_hits = hits
            best_idx = i
    start = max(0, best_idx - 2)
    chosen: List[str] = []
    used = 0
    for ln in lines[start:]:
        cost = _utf8_bytes(ln) + (1 if chosen else 0)
        if used + cost > max_bytes:
            break
        chosen.append(ln)
        used += cost
    if chosen:
        return "\n".join(chosen)
    return _trim_utf8(body, max_bytes)


class ContentStore:
    """Dual-index SQLite FTS5 content store (Porter + Trigram + LineUnits)."""

    def __init__(self, db_path: Optional[str] = None, busy_timeout_ms: int = 5000) -> None:
        if db_path:
            self.db_path = db_path
        else:
            self.db_path = os.path.join(_REPO_ROOT, ".synapse", "context_store.db")
        self.busy_timeout_ms = max(50, int(busy_timeout_ms))
        self._is_memory = self.db_path == ":memory:"
        if not self._is_memory:
            os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        self.has_trigram = False
        self.has_vocab = False
        self._mem_conn: Optional[sqlite3.Connection] = (
            sqlite3.connect(":memory:", check_same_thread=False) if self._is_memory else None
        )
        if self._mem_conn is not None:
            self._mem_conn.row_factory = sqlite3.Row
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if self._mem_conn is not None:
            yield self._mem_conn
            return
        conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=self.busy_timeout_ms / 1000.0)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout = {self.busy_timeout_ms}")
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            if not self._is_memory:
                conn.execute("PRAGMA journal_mode = WAL")
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS sources (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id TEXT NOT NULL,
                        worktree TEXT NOT NULL,
                        kind TEXT NOT NULL CHECK (kind IN ('path', 'content', 'url')),
                        label TEXT NOT NULL,
                        bytes_total INTEGER NOT NULL,
                        chunk_count INTEGER NOT NULL,
                        unit_count INTEGER NOT NULL DEFAULT 0,
                        created_ts INTEGER NOT NULL,
                        accessed_ts INTEGER NOT NULL
                    )
                    """
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_sources_session ON sources(session_id, id)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_sources_worktree ON sources(worktree, id)")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS surface_vocab (
                        term TEXT PRIMARY KEY
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
                        source_id UNINDEXED,
                        session_id UNINDEXED,
                        worktree UNINDEXED,
                        ord_index UNINDEXED,
                        body,
                        heading_path,
                        tokenize = 'porter unicode61 remove_diacritics 2'
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS line_units USING fts5(
                        body,
                        source_id UNINDEXED,
                        session_id UNINDEXED,
                        ord_index UNINDEXED,
                        tokenize = 'porter unicode61 remove_diacritics 2'
                    )
                    """
                )
                try:
                    conn.execute(
                        """
                        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_tri USING fts5(
                            body,
                            heading_path,
                            tokenize = 'trigram',
                            content = ''
                        )
                        """
                    )
                    self.has_trigram = True
                except sqlite3.OperationalError:
                    self.has_trigram = False

                try:
                    conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunks_vocab USING fts5vocab(chunks, 'row')")
                    self.has_vocab = True
                except sqlite3.OperationalError:
                    self.has_vocab = False

                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        if self._mem_conn is not None:
            try:
                self._mem_conn.close()
            except sqlite3.Error as exc:
                _logger.debug("in-memory sqlite close ignored: %s", exc)
            self._mem_conn = None

    def __del__(self) -> None:
        self.close()

    def __enter__(self) -> "ContentStore":
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.close()

    def chunk_content(
        self,
        text: str,
        kind: Literal["md", "text"] = "text",
        max_bytes: int = MAX_CHUNK_BYTES,
    ) -> List[ChunkRecordDTO]:
        """Splits text into bounded chunks preserving Markdown headings and code fences."""
        if not text:
            return []
        normalized = text.replace("\r\n", "\n")
        if normalized.startswith("\ufeff"):
            normalized = normalized[1:]
        if not normalized.strip():
            return []

        cap = max(32, min(MAX_CHUNK_BYTES, int(max_bytes)))
        if kind == "md":
            return self._chunk_markdown(normalized, cap)
        return self._chunk_plain(normalized, cap)

    def _chunk_plain(self, text: str, cap: int, heading_path: str = "") -> List[ChunkRecordDTO]:
        chunks: List[ChunkRecordDTO] = []
        buf: List[str] = []
        used = 0
        for line in text.split("\n"):
            line_bytes = _utf8_bytes(line)
            if line_bytes > cap:
                if buf:
                    joined = "\n".join(buf)
                    chunks.append(ChunkRecordDTO(len(chunks), joined, _utf8_bytes(joined), heading_path))
                    buf = []
                    used = 0
                piece = _trim_utf8(line, cap)
                chunks.append(ChunkRecordDTO(len(chunks), piece, _utf8_bytes(piece), heading_path))
                continue
            cost = line_bytes + (1 if buf else 0)
            if buf and used + cost > cap:
                joined = "\n".join(buf)
                chunks.append(ChunkRecordDTO(len(chunks), joined, _utf8_bytes(joined), heading_path))
                buf = [line]
                used = line_bytes
            else:
                buf.append(line)
                used += cost
        if buf:
            joined = "\n".join(buf)
            chunks.append(ChunkRecordDTO(len(chunks), joined, _utf8_bytes(joined), heading_path))
        return chunks

    def _chunk_markdown(self, text: str, cap: int) -> List[ChunkRecordDTO]:
        lines = text.split("\n")
        blocks: List[Tuple[str, str, bool]] = []  # (heading_path, block_text, is_fence)
        heading_stack: List[Tuple[int, str]] = []
        current_heading = ""
        para_buf: List[str] = []
        fence_buf: List[str] = []
        fence_marker = ""

        def flush_para() -> None:
            if para_buf:
                blocks.append((current_heading, "\n".join(para_buf), False))
                para_buf.clear()

        for line in lines:
            if fence_marker:
                fence_buf.append(line)
                stripped = line.strip()
                if stripped.startswith(fence_marker[0] * len(fence_marker)) and stripped.strip(fence_marker[0]) == "":
                    blocks.append((current_heading, "\n".join(fence_buf), True))
                    fence_buf.clear()
                    fence_marker = ""
                continue

            f_match = _FENCE_OPEN_RE.match(line.strip())
            if f_match:
                flush_para()
                fence_marker = f_match.group(1)
                fence_buf = [line]
                continue

            h_match = _ATX_HEADING_RE.match(line)
            if h_match:
                flush_para()
                level = len(h_match.group(1))
                title = h_match.group(2).strip()
                while heading_stack and heading_stack[-1][0] >= level:
                    heading_stack.pop()
                heading_stack.append((level, title))
                current_heading = " > ".join(item[1] for item in heading_stack)
                para_buf.append(line)
                continue

            if line == "":
                flush_para()
            else:
                para_buf.append(line)

        flush_para()
        if fence_buf:
            blocks.append((current_heading, "\n".join(fence_buf), True))

        out: List[ChunkRecordDTO] = []
        cur_heading = ""
        cur_parts: List[str] = []
        cur_bytes = 0

        def emit_cur() -> None:
            nonlocal cur_bytes
            if cur_parts:
                body = "\n\n".join(cur_parts)
                out.append(ChunkRecordDTO(len(out), body, _utf8_bytes(body), cur_heading))
                cur_parts.clear()
                cur_bytes = 0

        for hpath, btext, is_fence in blocks:
            b_bytes = _utf8_bytes(btext)
            if hpath != cur_heading:
                emit_cur()
                cur_heading = hpath
            if b_bytes > cap:
                emit_cur()
                if is_fence:
                    fence_lines = btext.split("\n")
                    opener = fence_lines[0]
                    closer = fence_lines[-1] if len(fence_lines) > 1 else "```"
                    inner = "\n".join(fence_lines[1:-1]) if len(fence_lines) > 2 else ""
                    room = max(32, cap - _utf8_bytes(opener) - _utf8_bytes(closer) - 2)
                    for sub in self._chunk_plain(inner, room, hpath):
                        wrapped = f"{opener}\n{sub.text}\n{closer}"
                        out.append(ChunkRecordDTO(len(out), wrapped, _utf8_bytes(wrapped), hpath))
                else:
                    for sub in self._chunk_plain(btext, cap, hpath):
                        out.append(ChunkRecordDTO(len(out), sub.text, sub.byte_count, hpath))
                continue

            sep_cost = 2 if cur_parts else 0
            if cur_parts and cur_bytes + sep_cost + b_bytes > cap:
                emit_cur()
            cur_parts.append(btext)
            cur_bytes += (2 if len(cur_parts) > 1 else 0) + b_bytes

        emit_cur()
        return out

    def index_text(
        self,
        session_id: str,
        worktree: str,
        label: str,
        content: str,
        kind: Literal["path", "content", "url"] = "content",
        content_type: Literal["md", "text"] = "text",
        index_units: bool = True,
    ) -> ContentStoreIndexReceiptDTO:
        """Chunks and indexes text into dual FTS5 tables and line_units."""
        chunks = self.chunk_content(content, kind=content_type)
        units = _build_line_units(content) if index_units else []
        bytes_total = _utf8_bytes(content)
        now_ms = int(time.time() * 1000)
        surface_words = {
            w.lower()
            for w in _WORD_RE.findall(content)
            if len(w) >= 4 and w.lower() not in _STOPWORDS
        }

        with self._connect() as conn:
            with conn:
                cur = conn.execute(
                    """
                    INSERT INTO sources(session_id, worktree, kind, label, bytes_total, chunk_count, unit_count, created_ts, accessed_ts)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (session_id, worktree, kind, label, bytes_total, len(chunks), len(units), now_ms, now_ms),
                )
                source_id = int(cur.lastrowid or 0)
                for chunk in chunks:
                    c_cur = conn.execute(
                        """
                        INSERT INTO chunks(source_id, session_id, worktree, ord_index, body, heading_path)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (source_id, session_id, worktree, chunk.ord_index, chunk.text, chunk.heading_path),
                    )
                    if self.has_trigram:
                        conn.execute(
                            "INSERT INTO chunks_tri(rowid, body, heading_path) VALUES (?, ?, ?)",
                            (c_cur.lastrowid, chunk.text, chunk.heading_path),
                        )
                if units:
                    conn.executemany(
                        "INSERT INTO line_units(body, source_id, session_id, ord_index) VALUES (?, ?, ?, ?)",
                        [(u_body, source_id, session_id, u_ord) for u_ord, u_body in units],
                    )
                if surface_words:
                    conn.executemany(
                        "INSERT OR IGNORE INTO surface_vocab(term) VALUES (?)",
                        [(w,) for w in surface_words],
                    )

        return ContentStoreIndexReceiptDTO(
            source_id=source_id,
            source_handle=f"s{source_id}",
            label=label,
            chunk_count=len(chunks),
            unit_count=len(units),
            bytes_total=bytes_total,
            has_trigram=self.has_trigram,
        )

    def _resolve_source_filter(self, source_filter: Optional[str]) -> Tuple[Optional[int], Optional[str]]:
        if not source_filter:
            return None, None
        m = _HANDLE_RE.match(source_filter.strip())
        if m:
            return int(m.group(1)), None
        return None, source_filter

    def _typo_expand_terms(self, conn: sqlite3.Connection, terms: Sequence[str]) -> List[str]:
        if not terms:
            return []
        vocab_set: Set[str] = set()
        if self.has_vocab:
            try:
                vocab_rows = conn.execute("SELECT term FROM chunks_vocab WHERE length(term) >= 3 LIMIT 4000").fetchall()
                vocab_set.update(str(r["term"]) for r in vocab_rows)
            except sqlite3.OperationalError as exc:
                _logger.debug("chunks_vocab lookup skipped: %s", exc)
        try:
            surf_rows = conn.execute("SELECT term FROM surface_vocab LIMIT 6000").fetchall()
            vocab_set.update(str(r["term"]) for r in surf_rows)
        except sqlite3.OperationalError as exc:
            _logger.debug("surface_vocab lookup skipped: %s", exc)
        if not vocab_set:
            return []
        vocab = sorted(vocab_set)
        fixed: List[str] = []
        changed = False
        for t in terms:
            tl = t.lower()
            if tl in vocab_set or len(tl) < 4:
                fixed.append(t)
                continue
            best_term = t
            best_dist = 3
            for candidate in vocab:
                if abs(len(candidate) - len(tl)) > 2:
                    continue
                d = _levenshtein(tl, candidate, max_dist=2)
                if d < best_dist:
                    best_dist = d
                    best_term = candidate
                    if d == 1:
                        break
            if best_term != t:
                changed = True
            fixed.append(best_term)
        return fixed if changed else []

    def _query_porter_and_trigram(
        self,
        conn: sqlite3.Connection,
        terms: Sequence[str],
        scope: Literal["session", "worktree", "project"],
        session_id: str,
        worktree: str,
        source_id_filter: Optional[int],
        label_filter: Optional[str],
    ) -> List[Tuple[int, float, bool]]:
        all_match = _to_fts_match(terms, " ")
        any_match = _to_fts_match(terms, " OR ")
        if not any_match:
            return []

        scope_sql = ""
        params_common: List[object] = []
        if scope == "session":
            scope_sql += " AND c.session_id = ?"
            params_common.append(session_id)
        elif scope == "worktree":
            scope_sql += " AND c.worktree = ?"
            params_common.append(worktree)
        if source_id_filter is not None:
            scope_sql += " AND c.source_id = ?"
            params_common.append(source_id_filter)
        elif label_filter is not None:
            scope_sql += " AND s.label = ?"
            params_common.append(label_filter)

        porter_rows: List[Tuple[int, float, bool]] = []
        try:
            sql_porter = f"""
                SELECT c.rowid AS rid, bm25(chunks, 0, 0, 0, 0, 1.0, 1.0) AS bm
                FROM chunks c
                JOIN sources s ON s.id = c.source_id
                WHERE chunks MATCH ? {scope_sql}
                ORDER BY bm ASC, c.source_id DESC, c.ord_index ASC
                LIMIT 100
            """  # local SQLite parameterized query (owner:@TeeVee98 review:2027-06-30)  # nosec B608
            rows = conn.execute(sql_porter, [any_match, *params_common]).fetchall()
            full_rids: Set[int] = set()
            if len(terms) > 1 and all_match:
                sql_full = f"""
                    SELECT c.rowid AS rid
                    FROM chunks c
                    JOIN sources s ON s.id = c.source_id
                    WHERE chunks MATCH ? {scope_sql}
                """  # local SQLite parameterized query (owner:@TeeVee98 review:2027-06-30)  # nosec B608
                full_rids = {int(r["rid"]) for r in conn.execute(sql_full, [all_match, *params_common]).fetchall()}
            else:
                full_rids = {int(r["rid"]) for r in rows}
            for r in rows:
                rid = int(r["rid"])
                porter_rows.append((rid, -float(r["bm"]), rid in full_rids))
        except sqlite3.OperationalError:
            porter_rows = []

        tri_rids: List[int] = []
        tri_terms = [t for t in terms if len(t) >= 3]
        if self.has_trigram and tri_terms:
            tri_rids = self._query_trigram_fts(conn, tri_terms, scope_sql, params_common)
        elif not self.has_trigram and tri_terms:
            tri_rids = self._query_trigram_fallback(conn, tri_terms, scope_sql, params_common)

        rrf_scores: Dict[int, float] = {}
        full_map: Dict[int, bool] = {}
        for rank, (rid, _, is_full) in enumerate(porter_rows, start=1):
            rrf_scores[rid] = rrf_scores.get(rid, 0.0) + 1.0 / (RRF_K + rank)
            full_map[rid] = is_full
        for rank, rid in enumerate(tri_rids, start=1):
            rrf_scores[rid] = rrf_scores.get(rid, 0.0) + 1.0 / (RRF_K + rank)
            if rid not in full_map:
                full_map[rid] = False

        return sorted(
            [(rid, score, full_map.get(rid, False)) for rid, score in rrf_scores.items()],
            key=lambda item: (item[2], item[1]),
            reverse=True,
        )

    def _query_trigram_fts(
        self,
        conn: sqlite3.Connection,
        tri_terms: Sequence[str],
        scope_sql: str,
        params_common: Sequence[object],
    ) -> List[int]:
        tri_expr = " ".join('"' + t.replace('"', '""') + '"' for t in tri_terms)
        try:
            sql_tri = f"""
                SELECT t.rowid AS rid
                FROM chunks_tri t
                JOIN chunks c ON c.rowid = t.rowid
                JOIN sources s ON s.id = c.source_id
                WHERE chunks_tri MATCH ? {scope_sql}
                ORDER BY bm25(chunks_tri, 1.0, 1.0) ASC, c.source_id DESC, c.ord_index ASC
                LIMIT 100
            """  # local SQLite parameterized query (owner:@TeeVee98 review:2027-06-30)  # nosec B608
            return [int(r["rid"]) for r in conn.execute(sql_tri, [tri_expr, *params_common]).fetchall()]
        except sqlite3.OperationalError:
            return []

    def _query_trigram_fallback(
        self,
        conn: sqlite3.Connection,
        tri_terms: Sequence[str],
        scope_sql: str,
        params_common: Sequence[object],
    ) -> List[int]:
        sql_scan = f"""
            SELECT c.rowid AS rid, c.body AS body, c.heading_path AS heading_path
            FROM chunks c
            JOIN sources s ON s.id = c.source_id
            WHERE 1=1 {scope_sql}
            ORDER BY c.source_id DESC, c.ord_index ASC
            LIMIT 500
        """  # local SQLite parameterized query (owner:@TeeVee98 review:2027-06-30)  # nosec B608
        q_grams = char_ngrams(" ".join(tri_terms))
        scored_fb: List[Tuple[int, float]] = []
        for r in conn.execute(sql_scan, params_common).fetchall():
            text_val = f"{r['heading_path']} {r['body']}"
            low_text = text_val.lower()
            exact_hits = sum(1 for t in tri_terms if t.lower() in low_text)
            if exact_hits > 0:
                scored_fb.append((int(r["rid"]), float(exact_hits) + 1.0))
                continue
            if not q_grams:
                continue
            overlap = len(q_grams & char_ngrams(text_val)) / max(1, len(q_grams))
            if overlap >= 0.35:
                scored_fb.append((int(r["rid"]), overlap))
        scored_fb.sort(key=lambda item: item[1], reverse=True)
        return [rid for rid, _ in scored_fb[:100]]

    def _search_memory_files(self, worktree: str, query: str, limit: int) -> List[ContentSearchHitDTO]:
        mem_files = _read_worktree_memory_files(worktree)
        if not mem_files:
            return []
        idx = BM25Index()
        chunks_by_id: Dict[str, Tuple[str, int, str]] = {}
        for file_no, (rel_label, text) in enumerate(mem_files, start=1):
            for ch in self.chunk_content(text, kind="md"):
                doc_id = f"{file_no}:{ch.ord_index}"
                chunks_by_id[doc_id] = (rel_label, ch.ord_index, ch.text)
                idx.add_document(doc_id, f"{rel_label} {ch.heading_path}", ch.text, source=rel_label)
        if idx.doc_count == 0:
            return []
        idx.build()
        terms = _extract_query_terms(query)
        hits = idx.search(" ".join(terms) if terms else query, top_k=limit)
        out: List[ContentSearchHitDTO] = []
        for rank_idx, item in enumerate(hits):
            doc_id = str(item["doc_id"])
            rel_label, ord_idx, body = chunks_by_id[doc_id]
            low = body.lower()
            matched_all = bool(terms) and all(t.lower() in low for t in terms)
            out.append(
                ContentSearchHitDTO(
                    source_id=-(rank_idx + 1),
                    source_label=f"memory {rel_label}",
                    ord_index=ord_idx,
                    snippet=_build_snippet(body, terms),
                    score=float(item["score"]),
                    matched_all_terms=matched_all,
                    origin="memory",
                )
            )
        return out

    def _fetch_page_hits(
        self,
        conn: sqlite3.Connection,
        page_rows: Sequence[Tuple[int, float, bool]],
        terms: Sequence[str],
        seen_keys: Set[Tuple[int, int]],
    ) -> List[ContentSearchHitDTO]:
        if not page_rows:
            return []
        rid_list = [r[0] for r in page_rows]
        placeholders = ",".join("?" for _ in rid_list)
        rows_by_rid = {
            int(row["rid"]): row
            for row in conn.execute(
                f"""
                SELECT c.rowid AS rid, c.source_id AS source_id, c.ord_index AS ord_index,
                       c.body AS body, s.label AS label
                FROM chunks c
                JOIN sources s ON s.id = c.source_id
                WHERE c.rowid IN ({placeholders})
                """,  # local SQLite parameterized query (owner:@TeeVee98 review:2027-06-30)  # nosec B608
                rid_list,
            ).fetchall()
        }
        hits: List[ContentSearchHitDTO] = []
        for rid, score, is_full in page_rows:
            row = rows_by_rid.get(rid)
            if row is None:
                continue
            key = (int(row["source_id"]), int(row["ord_index"]))
            if key in seen_keys:
                continue
            seen_keys.add(key)
            hits.append(
                ContentSearchHitDTO(
                    source_id=int(row["source_id"]),
                    source_label=str(row["label"]),
                    ord_index=int(row["ord_index"]),
                    snippet=_build_snippet(str(row["body"]), terms),
                    score=round(score, 6),
                    matched_all_terms=is_full,
                    origin="content",
                )
            )
        return hits

    def search(
        self,
        queries: Sequence[str],
        scope: Literal["session", "worktree", "project"] = "worktree",
        session_id: str = "",
        worktree: str = "",
        source_filter: Optional[str] = None,
        limit: int = 5,
        offset: int = 0,
        include_memory: bool = True,
    ) -> List[ContentSearchHitDTO]:
        """Searches dual FTS5 content index (and optionally worktree memory files) using RRF."""
        if not queries:
            return []
        sid_filter, label_filter = self._resolve_source_filter(source_filter)
        results: List[ContentSearchHitDTO] = []
        seen_keys: Set[Tuple[int, int]] = set()
        per_query_limit = max(1, int(limit))
        off = max(0, int(offset))

        with self._connect() as conn:
            for q in queries:
                terms = _extract_query_terms(q)
                if not terms:
                    continue
                ranked = self._query_porter_and_trigram(conn, terms, scope, session_id, worktree, sid_filter, label_filter)
                if not ranked:
                    expanded = self._typo_expand_terms(conn, terms)
                    if expanded:
                        terms = expanded
                        ranked = self._query_porter_and_trigram(conn, terms, scope, session_id, worktree, sid_filter, label_filter)

                page_rows = ranked[off : off + per_query_limit]
                results.extend(self._fetch_page_hits(conn, page_rows, terms, seen_keys))

                if include_memory and sid_filter is None and worktree:
                    results.extend(self._search_memory_files(worktree, q, limit=2))

        max_out = max(per_query_limit, len(results)) if len(queries) > 1 else per_query_limit + (2 if include_memory else 0)
        return results[:max_out]

    def list_source_chunks(
        self,
        source_handle_or_label: str,
        limit: int = 20,
        offset: int = 0,
    ) -> List[ContentSearchHitDTO]:
        """Lists chunks of a stored source in sequential chunk order."""
        sid_filter, label_filter = self._resolve_source_filter(source_handle_or_label)
        with self._connect() as conn:
            if sid_filter is not None:
                rows = conn.execute(
                    """
                    SELECT c.source_id, s.label, c.ord_index, c.body
                    FROM chunks c JOIN sources s ON s.id = c.source_id
                    WHERE c.source_id = ?
                    ORDER BY c.ord_index ASC
                    LIMIT ? OFFSET ?
                    """,
                    (sid_filter, max(1, limit), max(0, offset)),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT c.source_id, s.label, c.ord_index, c.body
                    FROM chunks c JOIN sources s ON s.id = c.source_id
                    WHERE s.label = ?
                    ORDER BY c.source_id DESC, c.ord_index ASC
                    LIMIT ? OFFSET ?
                    """,
                    (label_filter or "", max(1, limit), max(0, offset)),
                ).fetchall()

        return [
            ContentSearchHitDTO(
                source_id=int(r["source_id"]),
                source_label=str(r["label"]),
                ord_index=int(r["ord_index"]),
                snippet=str(r["body"]),
                score=1.0,
                matched_all_terms=True,
                origin="content",
            )
            for r in rows
        ]

    def get_source_meta(self, source_handle_or_label: str) -> Optional[ContentStoreIndexReceiptDTO]:
        """Returns stored source metadata by short handle (e.g. 's1') or label."""
        sid_filter, label_filter = self._resolve_source_filter(source_handle_or_label)
        with self._connect() as conn:
            if sid_filter is not None:
                row = conn.execute("SELECT * FROM sources WHERE id = ?", (sid_filter,)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM sources WHERE label = ? ORDER BY id DESC LIMIT 1",
                    (label_filter or "",),
                ).fetchone()
        if row is None:
            return None
        sid = int(row["id"])
        return ContentStoreIndexReceiptDTO(
            source_id=sid,
            source_handle=f"s{sid}",
            label=str(row["label"]),
            chunk_count=int(row["chunk_count"]),
            unit_count=int(row["unit_count"]),
            bytes_total=int(row["bytes_total"]),
            has_trigram=self.has_trigram,
        )

    def purge(
        self,
        scope: Literal["session", "source", "project"],
        target: str,
    ) -> int:
        """Deletes indexed sources, chunks, trigram entries, and line units by scope."""
        if scope not in ("session", "source", "project"):
            raise ValueError(f"Invalid purge scope: {scope!r}")

        with self._connect() as conn:
            with conn:
                if scope == "project":
                    if self.has_trigram:
                        conn.execute("INSERT INTO chunks_tri(chunks_tri) VALUES ('delete-all')")
                    conn.execute("DELETE FROM line_units")
                    conn.execute("DELETE FROM chunks")
                    conn.execute("DELETE FROM surface_vocab")
                    deleted = int(conn.execute("DELETE FROM sources").rowcount)
                    return deleted

                if scope == "session":
                    src_ids = [
                        int(r["id"])
                        for r in conn.execute("SELECT id FROM sources WHERE session_id = ?", (target,)).fetchall()
                    ]
                else:
                    sid_filter, label_filter = self._resolve_source_filter(target)
                    if sid_filter is not None:
                        src_ids = [
                            int(r["id"])
                            for r in conn.execute("SELECT id FROM sources WHERE id = ?", (sid_filter,)).fetchall()
                        ]
                    else:
                        src_ids = [
                            int(r["id"])
                            for r in conn.execute("SELECT id FROM sources WHERE label = ?", (label_filter or "",)).fetchall()
                        ]

                if not src_ids:
                    return 0
                placeholders = ",".join("?" for _ in src_ids)
                if self.has_trigram:
                    conn.execute(
                        f"""
                        INSERT INTO chunks_tri(chunks_tri, rowid, body, heading_path)
                        SELECT 'delete', rowid, body, heading_path FROM chunks WHERE source_id IN ({placeholders})
                        """,  # local SQLite parameterized query (owner:@TeeVee98 review:2027-06-30)  # nosec B608
                        src_ids,
                    )
                conn.execute(f"DELETE FROM line_units WHERE source_id IN ({placeholders})", src_ids)  # local SQLite parameterized query (owner:@TeeVee98 review:2027-06-30)  # nosec B608
                conn.execute(f"DELETE FROM chunks WHERE source_id IN ({placeholders})", src_ids)  # local SQLite parameterized query (owner:@TeeVee98 review:2027-06-30)  # nosec B608
                deleted = int(conn.execute(f"DELETE FROM sources WHERE id IN ({placeholders})", src_ids).rowcount)  # local SQLite parameterized query (owner:@TeeVee98 review:2027-06-30)  # nosec B608
                return deleted


@dataclass(frozen=True)
class DbHealReceiptDTO:
    """Immutable audit receipt for non-destructive SQLite healing and orphan WAL archival."""

    db_path: str
    healed: bool
    mode: Literal["none", "in_place_reindex_vacuum", "quarantined_recreated"]
    orphan_dir: Optional[str] = None
    integrity_ok: bool = True


_DB_SIBLINGS: Tuple[str, ...] = ("", "-wal", "-shm")


def _archive_orphan_wal_files(db_path: str) -> Optional[str]:
    parent = os.path.dirname(os.path.abspath(db_path))
    found = [db_path + suf for suf in ("-wal", "-shm") if os.path.isfile(db_path + suf)]
    if not found:
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    orphan_dir = os.path.join(parent, f"orphan-{stamp}")
    os.makedirs(orphan_dir, exist_ok=True)
    for src in found:
        shutil.move(src, os.path.join(orphan_dir, os.path.basename(src)))
    return orphan_dir


def _check_sqlite_integrity(db_path: str) -> bool:
    conn: Optional[sqlite3.Connection] = None
    try:
        conn = sqlite3.connect(db_path)
        with conn:
            rows = conn.execute("PRAGMA integrity_check").fetchall()
        return len(rows) == 1 and str(rows[0][0]).lower() == "ok"
    except sqlite3.DatabaseError as exc:
        _logger.debug("SQLite integrity check failed for %s: %s", db_path, exc)
        return False
    finally:
        if conn is not None:
            conn.close()


def _try_in_place_heal(db_path: str) -> bool:
    conn: Optional[sqlite3.Connection] = None
    try:
        conn = sqlite3.connect(db_path)
        with conn:
            conn.execute("REINDEX")
            conn.execute("VACUUM")
            rows = conn.execute("PRAGMA integrity_check").fetchall()
        return len(rows) == 1 and str(rows[0][0]).lower() == "ok"
    except sqlite3.DatabaseError as exc:
        _logger.debug("In-place SQLite heal failed for %s: %s", db_path, exc)
        return False
    finally:
        if conn is not None:
            conn.close()


def heal_content_store_db(db_path: str, sole_owner: bool = True) -> DbHealReceiptDTO:
    """Heals corrupt SQLite stores non-destructively or archives orphan WAL/SHM siblings."""
    if not os.path.isfile(db_path):
        orphan_dir = _archive_orphan_wal_files(db_path)
        if orphan_dir is not None:
            return DbHealReceiptDTO(db_path, True, "quarantined_recreated", orphan_dir=orphan_dir)
        return DbHealReceiptDTO(db_path, False, "none")

    if _check_sqlite_integrity(db_path):
        return DbHealReceiptDTO(db_path, False, "none")

    if sole_owner and _try_in_place_heal(db_path):
        return DbHealReceiptDTO(db_path, True, "in_place_reindex_vacuum")

    ts = str(int(time.time() * 1000))
    for suf in _DB_SIBLINGS:
        src = db_path + suf
        if os.path.isfile(src):
            os.replace(src, f"{src}.{ts}.bak")
    return DbHealReceiptDTO(db_path, True, "quarantined_recreated")


def project_search_hits(
    hits: Sequence[ContentSearchHitDTO],
    *,
    compact: bool = False,
    snippet_bytes: Optional[int] = None,
) -> List[Dict[str, object]]:
    """Projects search hits into full or compact token-saving dicts."""
    out: List[Dict[str, object]] = []
    for h in hits:
        snip = _trim_utf8(h.snippet, snippet_bytes) if snippet_bytes is not None else h.snippet
        if compact:
            out.append({"id": f"s{h.source_id}#{h.ord_index}", "source": h.source_label, "snippet": snip})
        else:
            out.append({
                "source_id": h.source_id,
                "source_label": h.source_label,
                "ord_index": h.ord_index,
                "snippet": snip,
                "score": h.score,
                "matched_all_terms": h.matched_all_terms,
                "origin": h.origin,
            })
    return out


def _parse_frontmatter_sources(text: str) -> List[str]:
    if not text.startswith("---\n"):
        return []
    end = text.find("\n---", 4)
    if end < 0:
        return []
    sources: List[str] = []
    in_sources = False
    for line in text[4:end].splitlines():
        stripped = line.strip()
        if stripped == "sources:":
            in_sources = True
            continue
        if in_sources and stripped.startswith("- "):
            sources.append(stripped[2:].strip().strip('"').strip("'"))
        elif in_sources and stripped and not line.startswith((" ", "\t")):
            in_sources = False
    return sources


def detect_stale_frontmatter_sources(
    doc_path: str,
    recorded_hashes: Dict[str, str],
    base_dir: Optional[str] = None,
) -> Dict[str, object]:
    """Detects modified or missing YAML frontmatter `sources:` entries via SHA-256."""
    if not os.path.isfile(doc_path):
        return {"stale": False, "modified": [], "missing": [], "checked_count": 0}
    with open(doc_path, "r", encoding="utf-8", errors="replace") as fh:
        content = fh.read()
    sources = _parse_frontmatter_sources(content)
    root = base_dir or os.path.dirname(os.path.abspath(doc_path))
    modified: List[str] = []
    missing: List[str] = []
    for rel in sources:
        src_path = os.path.join(root, rel)
        if not os.path.isfile(src_path):
            missing.append(rel)
            continue
        with open(src_path, "rb") as sf:
            cur_hash = hashlib.sha256(sf.read()).hexdigest()
        if recorded_hashes.get(rel) != cur_hash:
            modified.append(rel)
    return {
        "stale": bool(modified or missing),
        "modified": modified,
        "missing": missing,
        "checked_count": len(sources),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Synapse Dual-Index SQLite FTS5 Content Store")
    parser.add_argument("--db-path", default=None, help="Path to SQLite content store database")
    sub = parser.add_subparsers(dest="command")

    p_idx = sub.add_parser("index", help="Index a file into ContentStore")
    p_idx.add_argument("--file", required=True)
    p_idx.add_argument("--session-id", default="cli")
    p_idx.add_argument("--worktree", default=os.getcwd())
    p_idx.add_argument("--label", default=None)
    p_idx.add_argument("--json", action="store_true")

    p_srch = sub.add_parser("search", help="Search ContentStore")
    p_srch.add_argument("query")
    p_srch.add_argument("--scope", choices=["session", "worktree", "project"], default="worktree")
    p_srch.add_argument("--session-id", default="cli")
    p_srch.add_argument("--worktree", default=os.getcwd())
    p_srch.add_argument("--source", default=None)
    p_srch.add_argument("--limit", type=int, default=5)
    p_srch.add_argument("--json", action="store_true")

    p_purge = sub.add_parser("purge", help="Purge indexed sources")
    p_purge.add_argument("--scope", choices=["session", "source", "project"], required=True)
    p_purge.add_argument("--target", default="")
    p_purge.add_argument("--json", action="store_true")

    args = parser.parse_args(list(argv) if argv is not None else None)
    if not args.command:
        parser.print_help()
        return 0

    with ContentStore(db_path=args.db_path) as store:
        if args.command == "index":
            if not os.path.isfile(args.file):
                sys.stderr.write(f"File not found: {args.file}\n")
                return 1
            with open(args.file, "r", encoding="utf-8", errors="replace") as fh:
                content = fh.read()
            ctype: Literal["md", "text"] = "md" if args.file.lower().endswith(".md") else "text"
            receipt = store.index_text(
                session_id=args.session_id,
                worktree=args.worktree,
                label=args.label or os.path.basename(args.file),
                content=content,
                kind="path",
                content_type=ctype,
            )
            payload = {
                "source_id": receipt.source_id,
                "source_handle": receipt.source_handle,
                "label": receipt.label,
                "chunk_count": receipt.chunk_count,
                "unit_count": receipt.unit_count,
                "bytes_total": receipt.bytes_total,
                "has_trigram": receipt.has_trigram,
            }
            print(json.dumps(payload, indent=2, ensure_ascii=False))
            return 0

        if args.command == "search":
            hits = store.search(
                [args.query],
                scope=args.scope,
                session_id=args.session_id,
                worktree=args.worktree,
                source_filter=args.source,
                limit=args.limit,
            )
            payload = {
                "hits": [
                    {
                        "source_id": h.source_id,
                        "source_label": h.source_label,
                        "ord_index": h.ord_index,
                        "snippet": h.snippet,
                        "score": h.score,
                        "matched_all_terms": h.matched_all_terms,
                        "origin": h.origin,
                    }
                    for h in hits
                ]
            }
            print(json.dumps(payload, indent=2, ensure_ascii=False))
            return 0

        if args.command == "purge":
            deleted = store.purge(args.scope, args.target)
            print(json.dumps({"deleted": deleted, "scope": args.scope}))
            return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
