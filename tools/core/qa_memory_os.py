#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Unified 3-Tier QA Memory OS (SynapseMemory)
-------------------------------------------
Hierarchical persistent memory engine unifying:
  1. Core Memory: Fast key-value environment and session state.
  2. Recall Memory: Sequential append-only episodic event log of subagent turns.
  3. Archival Memory: Project-scoped semantic knowledge base of locator mutations,
     verified healing patches, negative failed-fix blacklists, and reusable QA instincts.

Additional Features:
  - Automatic secret scrubbing (zero plaintext tokens, passwords, or keys).
  - SQLite WAL mode concurrency with advisory busy timeouts.
  - CI Synchronization Adapters: Export/Import bundles for GitHub Actions & GitLab CI caching.

Usage:
  python tools/core/qa_memory_os.py init --db-path .agent_memory/qa_memory.db
  python tools/core/qa_memory_os.py core-set --block auth --data '{"token_exp": 3600}'
  python tools/core/qa_memory_os.py recall-log --event test_run --details '{"test": "login", "status": "pass"}'
  python tools/core/qa_memory_os.py archival-save --domain locator_heal --trigger "submit btn timeout" --action "use getByRole"
  python tools/core/qa_memory_os.py export-ci --out-archive reports/qa_memory_bundle.tar.gz
"""

import difflib
import html
import logging
import os
import io
import sys
import re
import json
import time
import uuid
import sqlite3
import hashlib
import tarfile
import math
import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, List, Optional, Tuple, Union

_logger = logging.getLogger(__name__)
_COMPACTION_WEIGHTS: Dict[str, int] = {
    "toolerr": 900,
    "decision": 700,
    "prompt": 500,
    "edit": 400,
    "index": 200,
}

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

SECRET_PATTERNS = [
    re.compile(r'["\']?(?:password|passwd|pwd|secret|apiKey|api_key|token|bearer)["\']?\s*[:=]\s*["\']?([^"\'\s,;]{8,})["\']?', re.IGNORECASE),
    re.compile(r'Bearer\s+([a-zA-Z0-9_\-\.]{15,})', re.IGNORECASE),
    re.compile(r'-----BEGIN (?:RSA )?PRIVATE KEY-----[\s\S]*?-----END (?:RSA )?PRIVATE KEY-----'),
]


KEY_SECRET_PATTERN = re.compile(r'^(?:token|password|passwd|pwd|secret|apikey|api_key|bearer|auth)$', re.IGNORECASE)


def scrub_secrets(text: str) -> str:
    """Scrubs sensitive credentials and private keys from strings."""
    if not isinstance(text, str):
        return text
    scrubbed = text
    for pat in SECRET_PATTERNS:
        scrubbed = pat.sub("[REDACTED_SECRET]", scrubbed)
    return scrubbed


def scrub_data_dict(data: Any, key_name: Optional[str] = None) -> Any:
    """Recursively redacts secrets in dicts, lists, or strings based on pattern or key name."""
    if key_name and isinstance(key_name, str) and KEY_SECRET_PATTERN.match(key_name):
        return "[REDACTED_SECRET]"
    if isinstance(data, dict):
        return {k: scrub_data_dict(v, key_name=k) for k, v in data.items()}
    elif isinstance(data, list):
        return [scrub_data_dict(item) for item in data]
    elif isinstance(data, str):
        return scrub_secrets(data)
    return data


@dataclass(frozen=True)
class CoreCompactionReceiptDTO:
    block_name: str
    bytes_before: int
    bytes_after: int
    budget_bytes: int
    archived_entry_id: Optional[str]
    compacted: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CompactionStateBlockDTO:
    session_id: str
    upto_seq: int
    state_xml: str
    bytes_used: int
    included_seqs: Tuple[int, ...] = ()
    more_queries: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class QAMemoryOS:
    """Unified 3-Tier QA Memory OS Engine."""

    def __init__(self, db_path: Optional[str] = None):
        if db_path:
            self.db_path = db_path
        else:
            repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
            self.db_path = os.path.join(repo_root, ".agent_memory", "qa_memory.db")
        self._is_memory = (self.db_path == ":memory:")
        if not self._is_memory:
            os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=10.0)
        self._init_db()

    def _init_db(self) -> None:
        with self._conn:
            if not self._is_memory:
                try:
                    self._conn.execute("PRAGMA journal_mode=WAL;")
                    self._conn.execute("PRAGMA busy_timeout=5000;")
                except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                    pass

            # 1. Tier 1: Core Memory (Working key-value blocks)
            self._conn.execute("""
                CREATE TABLE IF NOT EXISTS core_memory (
                    block_name TEXT PRIMARY KEY,
                    data_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
            """)

            # 2. Tier 2: Recall Memory (Episodic event log)
            self._conn.execute("""
                CREATE TABLE IF NOT EXISTS recall_memory (
                    row_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT UNIQUE NOT NULL,
                    event_type TEXT NOT NULL,
                    session_id TEXT,
                    details_json TEXT NOT NULL,
                    timestamp TEXT NOT NULL
                );
            """)
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_recall_type ON recall_memory (event_type);")

            # 3. Tier 3: Archival Memory (Instincts, healing patches, negative fixes)
            self._conn.execute("""
                CREATE TABLE IF NOT EXISTS archival_memory (
                    id TEXT PRIMARY KEY,
                    project_hash TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    trigger_text TEXT NOT NULL,
                    action_payload TEXT NOT NULL,
                    confidence REAL DEFAULT 0.5,
                    usage_count INTEGER DEFAULT 1,
                    success_count INTEGER DEFAULT 1,
                    is_blacklisted INTEGER DEFAULT 0,
                    aut_version TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
            """)
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_archival_proj ON archival_memory (project_hash, domain);")

            # Archival FTS5 Virtual Table for sub-millisecond full-text indexed BM25 ranking
            self._has_fts5 = False
            try:
                self._conn.execute("""
                    CREATE VIRTUAL TABLE IF NOT EXISTS archival_fts USING fts5(
                        record_id UNINDEXED,
                        trigger_text,
                        tokenize='porter unicode61'
                    );
                """)
                self._has_fts5 = True
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                self._has_fts5 = False

    # =========================================================================
    # Tier 1: Core Memory Methods
    # =========================================================================
    def set_core(self, block_name: str, data: Dict[str, Any]) -> None:
        """Sets or replaces a core working memory block."""
        now = datetime.now(timezone.utc).isoformat()
        clean_data = scrub_data_dict(data)
        data_json = json.dumps(clean_data)
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO core_memory (block_name, data_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(block_name) DO UPDATE SET
                    data_json=excluded.data_json,
                    updated_at=excluded.updated_at
                """,
                (block_name, data_json, now)
            )

    def get_core(self, block_name: str) -> Optional[Dict[str, Any]]:
        """Retrieves a core working memory block."""
        cursor = self._conn.cursor()
        cursor.execute("SELECT data_json FROM core_memory WHERE block_name = ?;", (block_name,))
        row = cursor.fetchone()
        if row:
            return json.loads(row[0])
        return None

    def list_core_blocks(self) -> List[str]:
        """Lists all active core memory block identifiers."""
        cursor = self._conn.cursor()
        cursor.execute("SELECT block_name FROM core_memory ORDER BY block_name ASC;")
        return [r[0] for r in cursor.fetchall()]

    def edit_core_block(
        self,
        block_name: str,
        field: str,
        old_text: str,
        new_text: str,
    ) -> Dict[str, Any]:
        """Letta-inspired self-editing core memory helper replacing a targeted substring in a block field."""
        existing = self.get_core(block_name)
        if existing is None:
            raise KeyError(f"Core memory block '{block_name}' does not exist.")
        if field not in existing:
            raise KeyError(f"Field '{field}' not found in core memory block '{block_name}'.")
        current_val = str(existing[field])
        if old_text not in current_val:
            raise ValueError(f"Substring '{old_text}' not found in core block '{block_name}.{field}'.")
        updated = dict(existing)
        updated[field] = current_val.replace(old_text, new_text, 1)
        self.set_core(block_name, updated)
        return self.get_core(block_name) or updated

    def compact_core_block(
        self,
        block_name: str,
        budget_bytes: int = 2048,
        project_hash: str = "global",
    ) -> "CoreCompactionReceiptDTO":
        """Enforces byte budget on a core memory block with lossless spillover into archival tier."""
        if int(budget_bytes) < 32:
            raise ValueError("budget_bytes must be at least 32 bytes.")
        existing = self.get_core(block_name)
        if existing is None:
            raise KeyError(f"Core memory block '{block_name}' does not exist.")
        raw_bytes = len(json.dumps(existing).encode("utf-8"))
        if raw_bytes <= int(budget_bytes):
            return CoreCompactionReceiptDTO(
                block_name=block_name,
                bytes_before=raw_bytes,
                bytes_after=raw_bytes,
                budget_bytes=int(budget_bytes),
                archived_entry_id=None,
                compacted=False,
            )

        archived_id = self.save_archival(
            domain="core_compaction",
            trigger=f"core_compaction:{block_name}",
            action=existing,
            project_hash=project_hash,
            confidence=1.0,
        )
        # Compact payload deterministically to fit strictly within budget_bytes
        envelope = {"_archived_ref": archived_id, "summary": ""}
        overhead = len(json.dumps(envelope).encode("utf-8"))
        avail = max(0, int(budget_bytes) - overhead)
        flat_summary = "; ".join(f"{k}={str(v)}" for k, v in existing.items())
        compacted_payload = {"_archived_ref": archived_id, "summary": flat_summary[:avail]}
        while len(json.dumps(compacted_payload).encode("utf-8")) > int(budget_bytes) and compacted_payload["summary"]:
            compacted_payload["summary"] = compacted_payload["summary"][:-1]
        self.set_core(block_name, compacted_payload)
        bytes_after = len(json.dumps(self.get_core(block_name) or compacted_payload).encode("utf-8"))
        return CoreCompactionReceiptDTO(
            block_name=block_name,
            bytes_before=raw_bytes,
            bytes_after=bytes_after,
            budget_bytes=int(budget_bytes),
            archived_entry_id=archived_id,
            compacted=True,
        )

    # =========================================================================
    # Tier 2: Recall Memory Methods
    # =========================================================================
    def log_recall(self, event_type: str, details: Dict[str, Any], session_id: Optional[str] = None) -> str:
        """Appends an episodic execution event to recall memory."""
        event_id = f"evt_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc).isoformat()
        clean_details = scrub_data_dict(details)
        details_json = json.dumps(clean_details)
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO recall_memory (event_id, event_type, session_id, details_json, timestamp)
                VALUES (?, ?, ?, ?, ?)
                """,
                (event_id, event_type, session_id, details_json, now)
            )
        return event_id

    def query_recall(self, event_type: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        """Queries episodic events in reverse chronological order."""
        self._conn.row_factory = sqlite3.Row
        cursor = self._conn.cursor()
        if event_type:
            cursor.execute(
                "SELECT * FROM recall_memory WHERE event_type = ? ORDER BY timestamp DESC, row_id DESC LIMIT ?;",
                (event_type, limit)
            )
        else:
            cursor.execute(
                "SELECT * FROM recall_memory ORDER BY timestamp DESC, row_id DESC LIMIT ?;",
                (limit,)
            )
        rows = cursor.fetchall()
        return [
            {
                "event_id": r["event_id"],
                "event_type": r["event_type"],
                "session_id": r["session_id"],
                "details": json.loads(r["details_json"]),
                "timestamp": r["timestamp"]
            }
            for r in rows
        ]

    def resume_recall_event(self, seq: int, max_bytes: int = 2048) -> Optional[Dict[str, Any]]:
        """Retrieves an individual episodic recall event by row_id/seq within max_bytes."""
        cursor = self._conn.cursor()
        cursor.execute(
            "SELECT row_id, event_id, event_type, session_id, details_json, timestamp FROM recall_memory WHERE row_id = ?;",
            (int(seq),),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        details = json.loads(row[4])
        serialized = json.dumps(details)
        cap = max(1, int(max_bytes))
        truncated = len(serialized.encode("utf-8")) > cap
        return {
            "row_id": int(row[0]),
            "seq": int(row[0]),
            "event_id": row[1],
            "event_type": row[2],
            "session_id": row[3],
            "details": details,
            "preview": _trim_utf8_bytes(serialized, cap),
            "truncated": truncated,
            "timestamp": row[5],
        }

    def push_turn_recall(
        self,
        session_id: str,
        prompt: str,
        budget_bytes: int = 2048,
        content_store: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Selects non-redundant relevant recall events & FTS5 line units via MMR (lambda=0.7)."""
        compacted_meta = self.get_core(f"compacted:{session_id}")
        sent_state = self.get_core(f"pushed_recall:{session_id}") or {"seqs": [], "unit_ids": []}
        sent_seqs = set(int(x) for x in sent_state.get("seqs", []))
        sent_units = set(str(x) for x in sent_state.get("unit_ids", []))
        prompt_terms = _tokenize_terms(prompt)
        candidates: List[Dict[str, Any]] = []

        cursor = self._conn.cursor()
        cursor.execute(
            "SELECT row_id, event_type, details_json FROM recall_memory WHERE session_id = ? ORDER BY row_id DESC LIMIT 200;",
            (session_id,),
        )
        for seq, etype, djson in cursor.fetchall():
            if int(seq) in sent_seqs:
                continue
            text = _extract_recall_text(etype, json.loads(djson))
            terms = _tokenize_terms(text)
            rel = _jaccard_tokens(prompt_terms, terms)
            if rel > 0.0:
                candidates.append({"kind": "recall", "key": int(seq), "text": f"#{seq} [{etype}] {text}", "rel": rel + 0.5, "terms": terms})

        if content_store is not None and prompt_terms:
            for hit in content_store.search([prompt], scope="session", session_id=session_id, limit=12, include_memory=False):
                ukey = f"{hit.source_id}:{hit.ord_index}"
                if ukey in sent_units:
                    continue
                terms = _tokenize_terms(hit.snippet)
                candidates.append({"kind": "unit", "key": ukey, "text": hit.snippet, "rel": max(0.2, float(hit.score)), "terms": terms})

        selected: List[Dict[str, Any]] = []
        used_bytes = 0
        cap = max(256, int(budget_bytes))
        pool = list(candidates)
        while pool:
            best_idx = -1
            best_mmr = -1e9
            for idx, cand in enumerate(pool):
                cand_bytes = len(cand["text"].encode("utf-8"))
                if used_bytes + cand_bytes > cap:
                    continue
                max_sim = max((_jaccard_tokens(cand["terms"], s["terms"]) for s in selected), default=0.0)
                mmr = 0.7 * cand["rel"] - 0.3 * max_sim
                if mmr > best_mmr:
                    best_mmr = mmr
                    best_idx = idx
            if best_idx < 0:
                break
            pick = pool.pop(best_idx)
            selected.append(pick)
            used_bytes += len(pick["text"].encode("utf-8"))
            if pick["kind"] == "recall":
                sent_seqs.add(int(pick["key"]))
            else:
                sent_units.add(str(pick["key"]))

        if selected:
            self.set_core(f"pushed_recall:{session_id}", {"seqs": sorted(sent_seqs), "unit_ids": sorted(sent_units)})
        return {
            "session_id": session_id,
            "was_compacted": compacted_meta is not None,
            "items": [{"kind": s["kind"], "key": s["key"], "text": s["text"]} for s in selected],
            "bytes_used": used_bytes,
        }

    # =========================================================================
    # Tier 3: Archival Memory Methods
    # =========================================================================
    def save_archival(
        self,
        domain: str,
        trigger: str,
        action: Union[str, Dict[str, Any]],
        project_hash: str = "global",
        confidence: float = 0.5,
        is_blacklisted: bool = False,
        aut_version: Optional[str] = None
    ) -> str:
        """Saves a semantic instinct or patch into archival memory."""
        clean_action = scrub_data_dict(action)
        action_json = json.dumps(clean_action) if isinstance(clean_action, (dict, list)) else str(clean_action)
        clean_trigger = scrub_secrets(trigger)
        record_id = f"arc_{hashlib.sha256(f'{project_hash}:{domain}:{clean_trigger}:{action_json}:{int(is_blacklisted)}'.encode('utf-8')).hexdigest()[:12]}"
        now = datetime.now(timezone.utc).isoformat()

        with self._conn:
            self._conn.execute(
                """
                INSERT INTO archival_memory (
                    id, project_hash, domain, trigger_text, action_payload,
                    confidence, usage_count, success_count, is_blacklisted, aut_version, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 1, 1, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    action_payload=excluded.action_payload,
                    usage_count=archival_memory.usage_count + 1,
                    success_count=archival_memory.success_count + CASE WHEN excluded.is_blacklisted = 0 THEN 1 ELSE 0 END,
                    confidence=MIN(1.0, archival_memory.confidence + 0.1),
                    is_blacklisted=excluded.is_blacklisted,
                    aut_version=COALESCE(excluded.aut_version, archival_memory.aut_version),
                    updated_at=excluded.updated_at
                """,
                (record_id, project_hash, domain, clean_trigger, action_json, confidence, int(is_blacklisted), aut_version, now, now)
            )
            # Sync to FTS5 virtual table for sub-millisecond full-text indexed retrieval
            if getattr(self, "_has_fts5", False):
                try:
                    self._conn.execute("DELETE FROM archival_fts WHERE record_id = ?;", (record_id,))
                    self._conn.execute(
                        "INSERT INTO archival_fts (record_id, trigger_text) VALUES (?, ?);",
                        (record_id, clean_trigger)
                    )
                except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                    pass
        return record_id

    def query_archival(
        self,
        query: str,
        domain: Optional[str] = None,
        project_hash: Optional[str] = None,
        exclude_blacklisted: bool = True,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """Searches archival instincts matching trigger keyword using SQLite FTS5 index with fallback."""
        self._conn.row_factory = sqlite3.Row
        cursor = self._conn.cursor()

        # Fast-Path: SQLite FTS5 Virtual Table Index
        if getattr(self, "_has_fts5", False) and query.strip():
            tokens = [re.sub(r'[^a-zA-Z0-9_]', '', t) for t in query.split() if len(t) > 2]
            if tokens:
                fts_expr = " OR ".join(f"{t}*" for t in tokens)
                try:
                    fts_sql = f"""
                        SELECT a.* FROM archival_memory a
                        JOIN archival_fts f ON a.id = f.record_id
                        WHERE archival_fts MATCH ?
                        {(" AND a.domain = ?" if domain else "")}
                        {(" AND (a.project_hash = ? OR a.project_hash = 'global')" if project_hash else "")}
                        {(" AND a.is_blacklisted = 0" if exclude_blacklisted else "")}
                        ORDER BY a.confidence DESC, a.usage_count DESC
                        LIMIT ?;
                    """  # local SQLite parameterized query (owner:@TeeVee98 review:2027-06-30)  # nosec B608
                    fts_params: List[Any] = [fts_expr]
                    if domain:
                        fts_params.append(domain)
                    if project_hash:
                        fts_params.append(project_hash)
                    fts_params.append(limit)

                    cursor.execute(fts_sql, fts_params)
                    fts_rows = cursor.fetchall()
                    if fts_rows:
                        results = []
                        for r in fts_rows:
                            payload = r["action_payload"]
                            try:
                                payload = json.loads(payload)
                            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                                pass
                            results.append({
                                "id": r["id"],
                                "project_hash": r["project_hash"],
                                "domain": r["domain"],
                                "trigger": r["trigger_text"],
                                "action": payload,
                                "confidence": r["confidence"],
                                "usage_count": r["usage_count"],
                                "success_count": r["success_count"],
                                "is_blacklisted": bool(r["is_blacklisted"]),
                                "aut_version": r["aut_version"]
                            })
                        return results
                except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                    pass

        # Robust Fallback: Substring scanning
        sql = "SELECT * FROM archival_memory WHERE 1=1"
        params: List[Any] = []

        if domain:
            sql += " AND domain = ?"
            params.append(domain)
        if project_hash:
            sql += " AND (project_hash = ? OR project_hash = 'global')"
            params.append(project_hash)
        if exclude_blacklisted:
            sql += " AND is_blacklisted = 0"

        cursor.execute(sql, params)
        rows = cursor.fetchall()
        q_lower = query.lower()
        results = []
        for r in rows:
            trigger = r["trigger_text"].lower()
            # Substring matching or simple token overlap
            if q_lower in trigger or any(token in trigger for token in q_lower.split() if len(token) > 3):
                payload = r["action_payload"]
                try:
                    payload = json.loads(payload)
                except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                    pass
                results.append({
                    "id": r["id"],
                    "project_hash": r["project_hash"],
                    "domain": r["domain"],
                    "trigger": r["trigger_text"],
                    "action": payload,
                    "confidence": r["confidence"],
                    "usage_count": r["usage_count"],
                    "success_count": r["success_count"],
                    "is_blacklisted": bool(r["is_blacklisted"]),
                    "aut_version": r["aut_version"]
                })
        # Rank by confidence DESC, usage_count DESC for high-value instincts first
        results.sort(key=lambda x: (x["confidence"], x["usage_count"]), reverse=True)
        return results[:limit]

    # =========================================================================
    # CI/CD Sync Adapters (GitHub Actions & GitLab CI)
    # =========================================================================
    def export_ci_bundle(self, out_archive_path: str) -> str:
        """Exports the SQLite memory database into a compressed tar.gz bundle for CI caching."""
        if self._is_memory:
            raise ValueError("Cannot export in-memory database to CI bundle.")
        os.makedirs(os.path.dirname(os.path.abspath(out_archive_path)), exist_ok=True)
        # Checkpoint WAL first to flush changes
        with self._conn:
            try:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass

        with tarfile.open(out_archive_path, "w:gz") as tar:
            tar.add(self.db_path, arcname="qa_memory_sync.db")
        return out_archive_path

    def import_ci_bundle(self, in_archive_path: str) -> None:
        """Extracts and merges a remote CI cache bundle into the local database."""
        if not os.path.exists(in_archive_path):
            raise FileNotFoundError(f"Bundle archive not found: {in_archive_path}")

        temp_dir = os.path.join(os.path.dirname(os.path.abspath(in_archive_path)), "_unpacked_bundle")
        os.makedirs(temp_dir, exist_ok=True)
        try:
            with tarfile.open(in_archive_path, "r:gz") as tar:
                if hasattr(tarfile, 'data_filter'):
                    tar.extractall(path=temp_dir, filter='data')
                else:
                    safe_members = [
                        m for m in tar.getmembers()
                        if os.path.commonpath([os.path.abspath(temp_dir), os.path.abspath(os.path.join(temp_dir, m.name))]) == os.path.abspath(temp_dir)
                    ]
                    tar.extractall(path=temp_dir, members=safe_members)  # nosec B202
            unpacked_db = os.path.join(temp_dir, "qa_memory_sync.db")
            if not os.path.exists(unpacked_db):
                # Fallback: check any .db in temp_dir
                for fname in os.listdir(temp_dir):
                    if fname.endswith(".db"):
                        unpacked_db = os.path.join(temp_dir, fname)
                        break
            if os.path.exists(unpacked_db):
                clean_db_path = os.path.abspath(unpacked_db).replace("\\", "/")
                self._conn.execute(f"ATTACH DATABASE '{clean_db_path}' AS remote_db;")
                try:
                    with self._conn:
                        self._conn.execute("""
                            INSERT OR IGNORE INTO archival_memory
                            SELECT * FROM remote_db.archival_memory;
                        """)
                        self._conn.execute("""
                            INSERT OR IGNORE INTO core_memory
                            SELECT * FROM remote_db.core_memory;
                        """)
                finally:
                    try:
                        self._conn.execute("DETACH DATABASE remote_db;")
                    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                        pass
        finally:
            # Clean temporary unpacked files
            try:
                for f in os.listdir(temp_dir):
                    os.remove(os.path.join(temp_dir, f))
                os.rmdir(temp_dir)
            except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass

    def close(self) -> None:
        """Safely closes connection."""
        try:
            self._conn.close()
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass

    def __enter__(self) -> Any:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()


def _tokenize_terms(text: str) -> List[str]:
    return [t.lower() for t in re.findall(r"[A-Za-z0-9_]{2,}", text or "")]


def _jaccard_tokens(a: List[str], b: List[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / float(len(sa | sb))


def _trim_utf8_bytes(text: str, max_bytes: int) -> str:
    raw = text.encode("utf-8", errors="replace")
    if len(raw) <= max_bytes:
        return text
    return raw[:max_bytes].decode("utf-8", errors="ignore")


def _extract_recall_text(event_type: str, details: Dict[str, Any]) -> str:
    parts: List[str] = []
    for key in ("summary", "label", "note", "error", "file", "query", "action"):
        val = details.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())
    if parts:
        return " — ".join(parts)
    return json.dumps(details, ensure_ascii=False)


def _format_compaction_xml(session_id: str, upto_seq: int, lines: List[str], more_queries: List[str]) -> str:
    body = "\n".join(lines)
    more_block = f"\n<more>{'; '.join(more_queries)}</more>" if more_queries else ""
    safe_sid = html.escape(session_id, quote=True)
    return f'<synapse_state session="{safe_sid}" upto_seq="{upto_seq}">\n{body}{more_block}\n</synapse_state>'


def render_submodular_compaction_state(
    memory_os: "QAMemoryOS",
    session_id: str,
    current_turn: int,
    budget_bytes: int = 2048,
    content_store: Optional[Any] = None,
) -> CompactionStateBlockDTO:
    """Renders bounded XML compaction state via clean-room submodular greedy knapsack."""
    if int(budget_bytes) < 256:
        raise ValueError("budget_bytes must be >= 256")

    cursor = memory_os._conn.cursor()
    if session_id:
        cursor.execute(
            "SELECT row_id, event_type, details_json FROM recall_memory WHERE session_id = ? ORDER BY row_id ASC;",
            (session_id,),
        )
    else:
        cursor.execute("SELECT row_id, event_type, details_json FROM recall_memory ORDER BY row_id ASC;")
    rows = cursor.fetchall()

    candidates: List[Dict[str, Any]] = []
    for idx, (seq, etype, djson) in enumerate(rows):
        details = json.loads(djson)
        raw_text = _extract_recall_text(etype, details)
        turn = int(details["turn"]) if isinstance(details.get("turn"), (int, float)) else idx
        age = max(0, int(current_turn) - turn)
        decay = 0.25 + 0.75 * (2.0 ** (-age / 4.0))
        repeat = max(1, int(details.get("repeat", 1)))
        repeat_bonus = 1 + int(math.log2(repeat))
        base_weight = _COMPACTION_WEIGHTS.get(str(etype).lower(), 200)
        raw_line = f"#{seq} [{etype}] {raw_text}"
        raw_bytes = len(raw_line.encode("utf-8"))
        line = f"#{seq} ({raw_bytes} B) context_resume(seq:{seq})" if raw_bytes > 640 else html.escape(raw_line, quote=False)
        candidates.append(
            {
                "seq": int(seq),
                "etype": str(etype).lower(),
                "line": line,
                "bytes": len(line.encode("utf-8")) + 1,
                "base_score": float(base_weight) * decay * float(repeat_bonus),
                "raw_text": raw_text,
            }
        )

    upto_seq = max((c["seq"] for c in candidates), default=0)
    shell_overhead = len(_format_compaction_xml(session_id, upto_seq, [], []).encode("utf-8")) + 16
    raw_avail = max(0, int(budget_bytes) - shell_overhead)
    total_cand_bytes = sum(c["bytes"] for c in candidates)
    more_reserve = min(160, raw_avail // 4) if total_cand_bytes > raw_avail else 0
    avail_budget = max(0, raw_avail - more_reserve)
    taken_counts: Dict[str, int] = {}
    remaining = list(candidates)
    selected: List[Dict[str, Any]] = []
    used = 0

    while remaining:
        best_idx = -1
        best_ratio = -1.0
        for i, cand in enumerate(remaining):
            if used + cand["bytes"] > avail_budget:
                continue
            dim = 0.7 ** taken_counts.get(cand["etype"], 0)
            ratio = (cand["base_score"] * dim) / float(max(1, cand["bytes"]))
            if ratio > best_ratio:
                best_ratio = ratio
                best_idx = i
        if best_idx < 0:
            break
        pick = remaining.pop(best_idx)
        selected.append(pick)
        used += pick["bytes"]
        taken_counts[pick["etype"]] = taken_counts.get(pick["etype"], 0) + 1

    selected.sort(key=lambda c: c["seq"])
    lines = [c["line"] for c in selected]
    more_list: List[str] = []
    seen_tokens: set[str] = set()
    for skipped in remaining:
        toks = [t for t in _tokenize_terms(skipped["raw_text"]) if len(t) >= 4]
        if not toks or toks[0] in seen_tokens:
            continue
        q_str = f"context_search(queries=['{toks[0]}'])"
        candidate_xml = _format_compaction_xml(session_id, upto_seq, lines, more_list + [q_str])
        if len(candidate_xml.encode("utf-8")) > int(budget_bytes):
            break
        seen_tokens.add(toks[0])
        more_list.append(q_str)

    if content_store is not None and not more_list and remaining:
        _logger.debug("ContentStore available during compaction for session=%s with %d deferred events", session_id, len(remaining))

    final_xml = _format_compaction_xml(session_id, upto_seq, lines, more_list)
    while len(final_xml.encode("utf-8")) > int(budget_bytes) and lines:
        lines.pop()
        final_xml = _format_compaction_xml(session_id, upto_seq, lines, more_list)

    memory_os.set_core(f"compacted:{session_id}", {"upto_seq": upto_seq, "turn": int(current_turn)})
    return CompactionStateBlockDTO(
        session_id=session_id,
        upto_seq=upto_seq,
        state_xml=final_xml,
        bytes_used=len(final_xml.encode("utf-8")),
        included_seqs=tuple(c["seq"] for c in selected[: len(lines)]),
        more_queries=tuple(more_list),
    )


def _run_compact_state_cli(args: argparse.Namespace) -> None:
    mem = QAMemoryOS(args.db_path)
    try:
        dto = render_submodular_compaction_state(mem, args.session, args.turn, budget_bytes=args.budget)
        print(json.dumps(dto.to_dict(), indent=2, ensure_ascii=False) if args.json else dto.state_xml)
    finally:
        mem.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Synapse Hub QA Memory OS CLI")
    subparsers = parser.add_subparsers(dest="command")

    init_p = subparsers.add_parser("init")
    init_p.add_argument("--db-path", default=None)

    core_p = subparsers.add_parser("core-set")
    core_p.add_argument("--block", required=True)
    core_p.add_argument("--data", required=True)
    core_p.add_argument("--db-path", default=None)

    core_get_p = subparsers.add_parser("core-get")
    core_get_p.add_argument("--block", required=True)
    core_get_p.add_argument("--db-path", default=None)

    cmp_p = subparsers.add_parser("compact-state")
    cmp_p.add_argument("--session", required=True)
    cmp_p.add_argument("--turn", type=int, default=1)
    cmp_p.add_argument("--budget", type=int, default=2048)
    cmp_p.add_argument("--db-path", default=None)
    cmp_p.add_argument("--json", action="store_true")

    args = parser.parse_args()
    if args.command == "init":
        mem = QAMemoryOS(args.db_path)
        print(f"[OK] QA Memory OS initialized at: {mem.db_path}")
        mem.close()
    elif args.command == "core-set":
        mem = QAMemoryOS(args.db_path)
        data = json.loads(args.data)
        mem.set_core(args.block, data)
        print(f"[OK] Core memory block '{args.block}' updated.")
        mem.close()
    elif args.command == "core-get":
        mem = QAMemoryOS(args.db_path)
        data = mem.get_core(args.block)
        print(json.dumps(data, indent=2))
        mem.close()
    elif args.command == "compact-state":
        _run_compact_state_cli(args)


class ManagedConnection(sqlite3.Connection):
    """SQLite connection that automatically commits/rollbacks and closes on context exit."""

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> Any:
        try:
            super().__exit__(exc_type, exc_val, exc_tb)
        finally:
            self.close()
        return False


class TestMemoryOS:
    """3-Tier Hierarchical QA Test Memory OS (AUT version-scoped archival parity over QAMemoryOS substrate)."""

    __test__ = False

    def __init__(self, db_path: Optional[str] = None, memory_bus: Optional[Any] = None, use_memory_bus: bool = False):
        self._bus_adapter = None
        if use_memory_bus or memory_bus is not None:
            try:
                from core.adapters import TestMemoryOSAdapter
            except ImportError:
                from tools.core.adapters import TestMemoryOSAdapter
            self._bus_adapter = TestMemoryOSAdapter(bus=memory_bus)

        if db_path:
            self.db_path = db_path
        else:
            repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
            self.db_path = os.path.join(repo_root, ".agent_memory", "qa_memory.db")

        if not self._bus_adapter:
            os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
            self._init_db()

    def _get_connection(self) -> ManagedConnection:
        conn = sqlite3.connect(self.db_path, factory=ManagedConnection)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS core_memory (
                    block_key TEXT PRIMARY KEY,
                    data_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS recall_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    timestamp TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_recall_session ON recall_memory(session_id, timestamp)")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS archival_memory (
                    id TEXT PRIMARY KEY,
                    key TEXT NOT NULL,
                    aut_version TEXT DEFAULT 'latest',
                    payload_json TEXT NOT NULL,
                    tags TEXT DEFAULT '',
                    text_content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_archival_key_ver ON archival_memory(key, aut_version)")

    def update_core(self, block_key: str, data: Any) -> Dict[str, Any]:
        """Updates or inserts a core memory block."""
        if self._bus_adapter:
            return self._bus_adapter.update_core(block_key, data)
        data_str = json.dumps(data) if not isinstance(data, str) else data
        now = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO core_memory (block_key, data_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(block_key) DO UPDATE SET
                    data_json=excluded.data_json,
                    updated_at=excluded.updated_at
                """,
                (block_key, data_str, now),
            )
        return {"status": "PASS", "block_key": block_key, "updated_at": now}

    def get_core(self, block_key: str) -> Optional[Dict[str, Any]]:
        """Retrieves a core memory block."""
        if self._bus_adapter:
            return self._bus_adapter.get_core(block_key)
        with self._get_connection() as conn:
            row = conn.execute("SELECT data_json, updated_at FROM core_memory WHERE block_key = ?", (block_key,)).fetchone()
            if row:
                try:
                    parsed = json.loads(row["data_json"])
                except Exception:
                    parsed = row["data_json"]
                return {"block_key": block_key, "data": parsed, "updated_at": row["updated_at"]}
        return None

    def list_core(self) -> List[Dict[str, Any]]:
        """Lists all core memory blocks."""
        if self._bus_adapter and hasattr(self._bus_adapter, "list_core"):
            return self._bus_adapter.list_core()
        with self._get_connection() as conn:
            rows = conn.execute("SELECT block_key, data_json, updated_at FROM core_memory ORDER BY block_key").fetchall()
            results = []
            for r in rows:
                try:
                    parsed = json.loads(r["data_json"])
                except Exception:
                    parsed = r["data_json"]
                results.append({"block_key": r["block_key"], "data": parsed, "updated_at": r["updated_at"]})
            return results

    def recall_insert(self, session_id: str, event_type: str, actor: str, payload: Any) -> int:
        """Inserts an event into recall memory log."""
        if self._bus_adapter:
            rec = self._bus_adapter.record_recall_step(session_id, event_type, actor, payload)
            return rec.get("sequence", 1)
        payload_str = json.dumps(payload) if not isinstance(payload, str) else payload
        now = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO recall_memory (session_id, event_type, actor, payload_json, timestamp)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, event_type, actor, payload_str, now),
            )
            return cursor.lastrowid or 0

    def recall_log(self, session_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieves recent sequential steps for a session."""
        if self._bus_adapter:
            return self._bus_adapter.get_recall_history(session_id, limit=limit)
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, event_type, actor, payload_json, timestamp
                FROM recall_memory
                WHERE session_id = ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
            events = []
            for r in rows:
                try:
                    payload = json.loads(r["payload_json"])
                except Exception:
                    payload = r["payload_json"]
                events.append(
                    {
                        "id": r["id"],
                        "session_id": r["session_id"],
                        "event_type": r["event_type"],
                        "actor": r["actor"],
                        "payload": payload,
                        "timestamp": r["timestamp"],
                    }
                )
            return events

    def archival_insert(self, key: str, payload: Any, aut_version: str = "latest", tags: str = "") -> str:
        """Inserts long-term searchable knowledge into archival memory."""
        if self._bus_adapter:
            rec = self._bus_adapter.archival_insert(key, payload, aut_version=aut_version)
            return rec.get("label", "")
        payload_str = json.dumps(payload) if not isinstance(payload, str) else payload
        now = datetime.now(timezone.utc).isoformat()
        mem_id = f"mem_arch_{int(time.time() * 1000) % 10000000}_{uuid.uuid4().hex[:6]}"
        text_content = f"{key} {aut_version} {tags} {payload_str}".lower()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO archival_memory (id, key, aut_version, payload_json, tags, text_content, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (mem_id, key, aut_version, payload_str, tags, text_content, now),
            )
        return mem_id

    def archival_search(self, query: str, aut_version: Optional[str] = None, top_k: int = 3) -> Dict[str, Any]:
        """Searches archival memory with semantic token matching and fuzzy ratio."""
        if self._bus_adapter:
            matches = self._bus_adapter.archival_search(query, aut_version=aut_version, limit=top_k)
            return {"query": query, "matches": matches, "total_matches": len(matches)}
        query_lower = query.lower()
        tokens = set(re.findall(r"\b[a-z0-9_]{3,}\b", query_lower))
        with self._get_connection() as conn:
            if aut_version:
                rows = conn.execute(
                    "SELECT id, key, aut_version, payload_json, tags, text_content, created_at FROM archival_memory WHERE aut_version = ?",
                    (aut_version,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, key, aut_version, payload_json, tags, text_content, created_at FROM archival_memory"
                ).fetchall()
        scored = []
        for r in rows:
            text = r["text_content"]
            text_tokens = set(re.findall(r"\b[a-z0-9_]{3,}\b", text))
            token_score = len(tokens.intersection(text_tokens)) / len(tokens) if tokens else 0.0
            fuzzy_ratio = difflib.SequenceMatcher(None, query_lower, text[:200]).ratio()
            score = round((0.6 * token_score) + (0.4 * fuzzy_ratio), 3)
            if score > 0.15 or (tokens and tokens.intersection(text_tokens)):
                try:
                    payload = json.loads(r["payload_json"])
                except Exception:
                    payload = r["payload_json"]
                scored.append(
                    {
                        "id": r["id"],
                        "similarity_score": score,
                        "key": r["key"],
                        "aut_version": r["aut_version"],
                        "timestamp": r["created_at"],
                        "payload": payload,
                    }
                )
        scored.sort(key=lambda x: x["similarity_score"], reverse=True)
        results = scored[:top_k]
        return {
            "status": "PASS",
            "query": query,
            "aut_version": aut_version or "all",
            "matches_found": len(results),
            "results": results,
        }

    def retrieve_session_context(self, query: str, aut_version: Optional[str] = None, top_k: int = 3) -> Dict[str, Any]:
        """Retrieves compact cold-memory historical insights formatted for session hydration."""
        search_res = self.archival_search(query=query, aut_version=aut_version, top_k=top_k)
        matches = search_res.get("results", [])
        if not matches:
            return {
                "status": "EMPTY",
                "count": 0,
                "markdown_block": "> No historical anomalies or failure postmortems recorded for this domain yet.\n",
                "matches": [],
            }
        md_lines = ["> 🧠 **Historical Insights & Anti-Patterns (Cold Memory Retrieval):**\n"]
        for it in matches:
            key = it.get("key", "LESSON")
            payload = it.get("payload", {})
            desc = payload.get("description") or payload.get("reason") or payload.get("patch") or str(payload)
            if len(desc) > 100:
                desc = desc[:97] + "..."
            md_lines.append(f"- **[{key}]** {desc}")
        return {"status": "PASS", "count": len(matches), "markdown_block": "\n".join(md_lines) + "\n", "matches": matches}

    def scrub_string(self, text: str) -> Tuple[str, int]:
        """Masks detected secrets in text using shared SECRET_PATTERNS."""
        scrubbed = text
        count = 0
        for pat in SECRET_PATTERNS:
            matches = list(pat.finditer(scrubbed))
            if matches:
                count += len(matches)
                for m in matches:
                    scrubbed = scrubbed.replace(m.group(0), "[MASKED_SECRET]")
        return scrubbed, count

    def gc(self, scrub_secrets: bool = True, max_age_days: int = 30) -> Dict[str, Any]:
        """Performs garbage collection and secret scrubbing across core/recall/archival tiers."""
        if self._bus_adapter and hasattr(self._bus_adapter, "gc"):
            return self._bus_adapter.gc(scrub_secrets=scrub_secrets, max_age_days=max_age_days)
        scrub_count = 0
        deleted_recall = 0
        with self._get_connection() as conn:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=max_age_days)).isoformat()
            cur = conn.execute("DELETE FROM recall_memory WHERE timestamp < ?", (cutoff,))
            deleted_recall = cur.rowcount
            if scrub_secrets:
                for r in conn.execute("SELECT block_key, data_json FROM core_memory").fetchall():
                    new_val, c = self.scrub_string(r["data_json"])
                    if c > 0:
                        scrub_count += c
                        conn.execute("UPDATE core_memory SET data_json = ? WHERE block_key = ?", (new_val, r["block_key"]))
                for ar in conn.execute("SELECT id, payload_json, text_content FROM archival_memory").fetchall():
                    new_p, cp = self.scrub_string(ar["payload_json"])
                    new_t, ct = self.scrub_string(ar["text_content"])
                    if cp > 0 or ct > 0:
                        scrub_count += cp + ct
                        conn.execute(
                            "UPDATE archival_memory SET payload_json = ?, text_content = ? WHERE id = ?",
                            (new_p, new_t, ar["id"]),
                        )
        db_size_mb = round(os.path.getsize(self.db_path) / (1024 * 1024), 2) if os.path.exists(self.db_path) else 0.0
        return {
            "status": "PASS",
            "db_path": self.db_path,
            "db_size_mb": db_size_mb,
            "max_size_limit_mb": 50.0,
            "size_status": "PASS" if db_size_mb <= 50.0 else "WARNING_OVERSIZED",
            "secrets_scrubbed": scrub_count,
            "expired_recall_records_deleted": deleted_recall,
        }


def _parse_json_or_raw(raw_text: str) -> Any:
    try:
        return json.loads(raw_text)
    except Exception:
        return raw_text


def _dispatch_test_memory_subcommand(mem: Any, args: argparse.Namespace) -> bool:
    if args.subcommand == "init":
        print(json.dumps({"status": "PASS", "db_path": mem.db_path, "initialized": True}, indent=2))
        return True
    if args.subcommand == "update-core":
        print(json.dumps(mem.update_core(args.block, _parse_json_or_raw(args.data)), indent=2))
        return True
    if args.subcommand == "get-core":
        print(json.dumps(mem.get_core(args.block) or {"status": "NOT_FOUND", "block": args.block}, indent=2))
        return True
    if args.subcommand == "archival-insert":
        mid = mem.archival_insert(args.key, _parse_json_or_raw(args.payload), aut_version=args.aut_version, tags=args.tags)
        print(json.dumps({"status": "PASS", "id": mid, "key": args.key, "aut_version": args.aut_version}, indent=2))
        return True
    if args.subcommand == "archival-search":
        print(json.dumps(mem.archival_search(args.query, aut_version=args.aut_version, top_k=args.top_k), indent=2))
        return True
    if args.subcommand == "auto-context":
        res = mem.retrieve_session_context(args.query, aut_version=args.aut_version, top_k=args.top_k)
        print(json.dumps(res, indent=2) if args.json else res["markdown_block"])
        return True
    if args.subcommand == "gc":
        print(json.dumps(mem.gc(scrub_secrets=args.scrub_secrets, max_age_days=args.max_age_days), indent=2))
        return True
    return False


def test_memory_main(mem_cls: Any = TestMemoryOS) -> None:
    """CLI entrypoint for Hierarchical QA Test Memory OS."""
    parser = argparse.ArgumentParser(description="Hierarchical QA Test Memory OS (Letta Pattern)")
    parser.add_argument("--db-path", default=os.path.join(os.getcwd(), ".agent_memory", "qa_memory.db"),
                        help="SQLite database (default: .agent_memory/qa_memory.db in the current project)")
    subparsers = parser.add_subparsers(dest="subcommand", help="Subcommand to execute")
    subparsers.add_parser("init", help="Initialize memory OS database")

    uc_parser = subparsers.add_parser("update-core", help="Update core memory block")
    uc_parser.add_argument("--block", required=True, help="Core memory block key")
    uc_parser.add_argument("--data", required=True, help="JSON or text payload")

    gc_parser = subparsers.add_parser("get-core", help="Retrieve core memory block")
    gc_parser.add_argument("--block", required=True, help="Core memory block key")

    ai_parser = subparsers.add_parser("archival-insert", help="Insert long-term knowledge into Archival Memory")
    ai_parser.add_argument("--key", required=True, help="Knowledge key (e.g. LOCATOR_MUTATION)")
    ai_parser.add_argument("--payload", required=True, help="JSON data payload")
    ai_parser.add_argument("--aut-version", default="latest", help="AUT release version (e.g. v2.1)")
    ai_parser.add_argument("--tags", default="", help="Comma-separated search tags")

    as_parser = subparsers.add_parser("archival-search", help="Search archival memory by query")
    as_parser.add_argument("--query", required=True, help="Search query string")
    as_parser.add_argument("--aut-version", help="Filter by AUT release version")
    as_parser.add_argument("--top-k", type=int, default=3, help="Max results to return")
    as_parser.add_argument("--json", action="store_true", help="Print JSON output")

    ac_parser = subparsers.add_parser("auto-context", help="Retrieve cold-memory historical context formatted for prompt injection")
    ac_parser.add_argument("--query", required=True, help="Task query, title, or domain context")
    ac_parser.add_argument("--aut-version", help="Filter by AUT release version")
    ac_parser.add_argument("--top-k", type=int, default=3, help="Max results to return")
    ac_parser.add_argument("--json", action="store_true", help="Print JSON output")

    clean_parser = subparsers.add_parser("gc", help="Garbage collection and secret scrubbing")
    clean_parser.add_argument("--scrub-secrets", action="store_true", default=True, help="Scrub sensitive credentials")
    clean_parser.add_argument("--max-age-days", type=int, default=30, help="Max age for recall logs")

    args = parser.parse_args()
    mem = mem_cls(db_path=args.db_path)
    if not _dispatch_test_memory_subcommand(mem, args):
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
