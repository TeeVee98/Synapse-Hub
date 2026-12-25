# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Private additive SQLite store for desktop-owned manual QA records.

Never reads, migrates, or writes the M23S QA vault (`observations.sqlite3`).
All manual QA records live in a sibling `<vault>-qc` directory with an
independent 32-byte AES-GCM key and single-writer file locking.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import tempfile
from typing import Any, Literal, Sequence

from desktop.storage import decrypt, encrypt, locked, private
from scripts import m23s_offline as off

SCHEMA_VERSION = 1
VALID_STATUSES = ("draft", "approved", "archived")
VALID_PRIORITIES = ("P0", "P1", "P2")
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024

__all__ = [
    "SCHEMA_VERSION",
    "MAX_ATTACHMENT_BYTES",
    "ConflictError",
    "CapacityError",
    "ValidationError",
    "WorkScope",
    "StepDraft",
    "CaseRevision",
    "QCStore",
    "qc_root",
    "approve_case",
    "backup_store",
    "restore_store",
    "decrypt",
    "encrypt",
]


class ConflictError(RuntimeError):
    """Raised on stale row revision or concurrent version mismatch."""


class CapacityError(RuntimeError):
    """Raised when local storage or attachment limits are exceeded."""


class ValidationError(ValueError):
    """Raised when input data, schema version, or backup integrity fails."""


@dataclass(frozen=True)
class WorkScope:
    project_id: str
    build_id: str | None
    environment: str
    revision: int


@dataclass(frozen=True)
class StepDraft:
    ordinal: int
    action: str
    expected: str
    input_ref: str | None = None


@dataclass(frozen=True)
class CaseRevision:
    scope: WorkScope
    case_id: str
    revision: int
    status: Literal["draft", "approved", "archived"]
    steps: tuple[StepDraft, ...]
    requirement_refs: tuple[str, ...] = ()
    module: str = ""
    role: str = ""


def _stable_req_key(project_id: str, external_id: str, module: str = "", role: str = "") -> str:
    """Return a deterministic project-scoped requirement identity key."""
    raw = json.dumps(
        [
            (project_id or "").strip(),
            (external_id or "").strip().upper(),
            (module or "").strip().lower(),
            (role or "").strip().lower(),
        ],
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return "req_" + hashlib.sha256(raw).hexdigest()[:16]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def qc_root(vault_root: Path) -> Path:
    """Return the isolated sibling directory for desktop-owned QA records."""
    resolved = Path(vault_root).resolve()
    return resolved.parent / f"{resolved.name}-qc"


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
    project_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    m23s_scope INTEGER,
    hub_project_id TEXT,
    revision INTEGER NOT NULL DEFAULT 1,
    archived INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS requirement_versions (
    req_uid INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    external_id TEXT NOT NULL,
    doc_id TEXT NOT NULL,
    doc_version TEXT NOT NULL,
    source_anchor TEXT NOT NULL,
    content_digest TEXT NOT NULL,
    body_enc TEXT NOT NULL,
    title TEXT NOT NULL,
    conflict_flag INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(project_id, external_id, doc_version, source_anchor)
);
CREATE TABLE IF NOT EXISTS case_revisions (
    case_uid INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    case_id TEXT NOT NULL,
    external_id TEXT,
    revision INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('draft','approved','archived')),
    title TEXT NOT NULL,
    preconditions_enc TEXT NOT NULL,
    test_data_enc TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'P1',
    author TEXT NOT NULL DEFAULT '',
    source_anchor TEXT NOT NULL DEFAULT '',
    source_digest TEXT NOT NULL DEFAULT '',
    requirement_refs_json TEXT NOT NULL DEFAULT '[]',
    row_version INTEGER NOT NULL DEFAULT 1,
    archived_from TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(project_id, case_id, revision)
);
CREATE TABLE IF NOT EXISTS case_steps (
    case_uid INTEGER NOT NULL REFERENCES case_revisions(case_uid) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL,
    action_enc TEXT NOT NULL,
    expected_enc TEXT NOT NULL,
    input_ref TEXT,
    PRIMARY KEY(case_uid, ordinal)
);
CREATE TABLE IF NOT EXISTS requirement_links (
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    requirement_id TEXT NOT NULL,
    doc_version TEXT NOT NULL,
    source_anchor TEXT NOT NULL,
    req_digest TEXT NOT NULL,
    case_id TEXT NOT NULL,
    case_revision INTEGER NOT NULL,
    build_id TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    PRIMARY KEY(project_id, requirement_id, doc_version, source_anchor, case_id, case_revision)
);
CREATE TABLE IF NOT EXISTS suites (
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    suite_id TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 1,
    archived INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(project_id, suite_id)
);
CREATE TABLE IF NOT EXISTS suite_cases (
    project_id TEXT NOT NULL,
    suite_id TEXT NOT NULL,
    case_id TEXT NOT NULL,
    case_revision INTEGER NOT NULL,
    position INTEGER NOT NULL,
    PRIMARY KEY(project_id, suite_id, case_id),
    FOREIGN KEY(project_id, suite_id) REFERENCES suites(project_id, suite_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    suite_id TEXT,
    build_id TEXT NOT NULL,
    environment TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('active','paused','finished')),
    row_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS run_snapshots (
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    case_id TEXT NOT NULL,
    case_revision INTEGER NOT NULL,
    position INTEGER NOT NULL,
    snapshot_json_enc TEXT NOT NULL,
    PRIMARY KEY(run_id, case_id)
);
CREATE TABLE IF NOT EXISTS attempts (
    attempt_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    case_id TEXT NOT NULL,
    case_revision INTEGER NOT NULL,
    parent_id TEXT,
    result TEXT NOT NULL CHECK(result IN ('pending','running','passed','failed','blocked','skipped')),
    reason TEXT NOT NULL DEFAULT '',
    row_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS step_results (
    attempt_id TEXT NOT NULL REFERENCES attempts(attempt_id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL,
    actual_enc TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK(verdict IN ('pending','passed','failed','blocked','skipped')),
    reason TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY(attempt_id, ordinal)
);
CREATE TABLE IF NOT EXISTS evidence_refs (
    evidence_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    origin TEXT NOT NULL CHECK(origin IN ('manual','vault','browser','hub')),
    producer_id TEXT NOT NULL,
    attempt_id TEXT NOT NULL,
    digest TEXT NOT NULL,
    access_ref TEXT NOT NULL,
    meta_enc TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS defect_drafts (
    draft_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    case_id TEXT NOT NULL,
    case_revision INTEGER NOT NULL,
    attempt_id TEXT NOT NULL,
    origin TEXT NOT NULL,
    title TEXT NOT NULL,
    body_enc TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('draft','retest_pending','resolved')),
    linked_retest_id TEXT,
    row_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    request_id TEXT PRIMARY KEY,
    op TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _ensure_private_dir(path: Path) -> None:
    if path.is_symlink():
        raise ValidationError("Symlink directory is forbidden")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    private(path)


class QCStore:
    """Single-writer transactional handle over `<vault>-qc/qc.sqlite3`."""

    def __init__(self, vault_root: Path):
        self.vault_root = Path(vault_root).resolve()
        self.root = qc_root(self.vault_root)
        self.db_path = self.root / "qc.sqlite3"
        self.key_path = self.root / "qc.key"
        self.attachments_dir = self.root / "attachments"
        self.staging_dir = self.root / "staging"
        self._lock_ctx = None
        self.conn: sqlite3.Connection | None = None
        self._key: bytes = b""

    def __enter__(self) -> "QCStore":
        if self.root.is_symlink():
            raise ValidationError("QC root cannot be a symlink")
        self._lock_ctx = locked(self.root)
        self._lock_ctx.__enter__()
        try:
            _ensure_private_dir(self.attachments_dir)
            _ensure_private_dir(self.staging_dir)
            for path in (self.key_path, self.db_path):
                if path.is_symlink():
                    raise ValidationError(f"Symlink file forbidden: {path.name}")
                private(path)
            if not self.key_path.exists():
                if self.db_path.exists():
                    raise ValidationError("QC key missing for existing database")
                with os.fdopen(os.open(self.key_path, off.key_write_flags(), 0o600), "wb") as stream:
                    stream.write(secrets.token_bytes(32))
            self._key = self.key_path.read_bytes()
            if len(self._key) != 32:
                raise ValidationError("Invalid QC encryption key length")
            existed = self.db_path.exists()
            self.conn = sqlite3.connect(self.db_path, timeout=5.0, isolation_level=None)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys = ON")
            self.conn.execute("PRAGMA journal_mode = WAL")
            if not existed:
                os.chmod(self.db_path, 0o600)
            self._init_or_verify_schema()
            return self
        except Exception:
            if self.conn is not None:
                self.conn.close()
                self.conn = None
            self._lock_ctx.__exit__(None, None, None)
            self._lock_ctx = None
            raise

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if self.conn is not None:
                self.conn.close()
                self.conn = None
        finally:
            if self._lock_ctx is not None:
                self._lock_ctx.__exit__(exc_type, exc, tb)
                self._lock_ctx = None

    def _require_conn(self) -> sqlite3.Connection:
        if self.conn is None:
            raise ValidationError("QCStore is not open")
        return self.conn

    def _init_or_verify_schema(self) -> None:
        conn = self._require_conn()
        has_meta = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'"
        ).fetchone()
        if has_meta:
            row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            if row is None or str(row["value"]) != str(SCHEMA_VERSION):
                found = row["value"] if row is not None else "missing"
                raise ValidationError(f"Unsupported QC schema version: {found}")
        conn.execute("BEGIN IMMEDIATE")
        try:
            for stmt in _SCHEMA_SQL.split(";"):
                if stmt.strip():
                    conn.execute(stmt)
            # Additive upgrade under the store lock. Older writers omit both fields.
            columns = {r["name"] for r in conn.execute("PRAGMA table_info(attempts)")}
            if "build_id" not in columns:
                conn.execute("ALTER TABLE attempts ADD COLUMN build_id TEXT")
            if "build_origin" not in columns:
                conn.execute("ALTER TABLE attempts ADD COLUMN build_origin TEXT NOT NULL DEFAULT 'unresolved'")
            # Free-form notes are never authoritative for legacy retests.
            conn.execute(
                "UPDATE attempts SET build_id=(SELECT build_id FROM runs WHERE runs.run_id=attempts.run_id), "
                "build_origin='run' WHERE parent_id IS NULL AND build_id IS NULL"
            )
            # Additive v9.4.0 M15 metadata columns (keeping SCHEMA_VERSION = 1).
            req_cols = {r["name"] for r in conn.execute("PRAGMA table_info(requirement_versions)")}
            if "module" not in req_cols:
                conn.execute("ALTER TABLE requirement_versions ADD COLUMN module TEXT NOT NULL DEFAULT ''")
            if "role" not in req_cols:
                conn.execute("ALTER TABLE requirement_versions ADD COLUMN role TEXT NOT NULL DEFAULT ''")
            if "req_key" not in req_cols:
                conn.execute("ALTER TABLE requirement_versions ADD COLUMN req_key TEXT NOT NULL DEFAULT ''")
            case_cols = {r["name"] for r in conn.execute("PRAGMA table_info(case_revisions)")}
            if "metadata_json" not in case_cols:
                conn.execute("ALTER TABLE case_revisions ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'")
            conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def seal(self, aad: str, text: str) -> str:
        return encrypt(self._key, {aad: text})[aad]

    def open_secret(self, aad: str, token: str) -> str:
        raw = decrypt(self._key, aad, token)
        if not isinstance(raw, str):
            raise ValidationError("Failed to decrypt record field")
        return raw

    def _seal_json_str(self, aad: str, text: str) -> str:
        return encrypt(self._key, {aad: json.dumps(text)})[aad]

    def _open_json_str(self, aad: str, token: str) -> str:
        raw = decrypt(self._key, aad, token)
        if not isinstance(raw, str):
            raise ValidationError("Failed to decrypt record field")
        return raw

    def check_idempotency(self, request_id: str) -> dict[str, Any] | None:
        if not request_id or not isinstance(request_id, str) or not request_id.strip():
            raise ValidationError("request_id must be a non-empty string")
        row = self._require_conn().execute(
            "SELECT result_json FROM idempotency_keys WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if row is None:
            return None
        return json.loads(row["result_json"])

    def record_idempotency(self, request_id: str, op: str, payload: dict[str, Any]) -> None:
        self._require_conn().execute(
            "INSERT INTO idempotency_keys(request_id, op, result_json, created_at) VALUES (?, ?, ?, ?)",
            (request_id, op, json.dumps(payload), _now_iso()),
        )

    def _require_project(self, project_id: str) -> sqlite3.Row:
        row = self._require_conn().execute(
            "SELECT * FROM projects WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        if row is None:
            raise ValidationError(f"Unknown project_id: {project_id}")
        return row

    def create_project(
        self,
        name: str,
        *,
        m23s_scope: int | None = None,
        hub_project_id: str | None = None,
    ) -> str:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValidationError("Project name is required")
        pid = "prj_" + secrets.token_hex(8)
        conn = self._require_conn()
        conn.execute(
            "INSERT INTO projects(project_id, name, m23s_scope, hub_project_id, revision, archived, created_at) "
            "VALUES (?, ?, ?, ?, 1, 0, ?)",
            (pid, clean_name, m23s_scope, hub_project_id, _now_iso()),
        )
        return pid

    def get_project(self, project_id: str) -> dict[str, Any]:
        return dict(self._require_project(project_id))

    def list_projects(self) -> list[dict[str, Any]]:
        rows = self._require_conn().execute(
            "SELECT project_id, name, m23s_scope, hub_project_id, revision, archived, created_at "
            "FROM projects WHERE archived = 0 ORDER BY created_at ASC, project_id ASC"
        ).fetchall()
        return [dict(r) for r in rows]

    def save_requirement_version(
        self,
        project_id: str,
        external_id: str,
        doc_id: str,
        doc_version: str,
        source_anchor: str,
        title: str,
        body: str,
        *,
        conflict_flag: bool = False,
        module: str = "",
        role: str = "",
    ) -> dict[str, Any]:
        self._require_project(project_id)
        ext = (external_id or "").strip()
        ver = (doc_version or "").strip()
        anchor = (source_anchor or "").strip()
        clean_mod = (module or "").strip()
        clean_role = (role or "").strip()
        if not ext or not ver or not anchor:
            raise ValidationError("Requirement external_id, doc_version, and source_anchor are required")
        digest = _sha256_text(body or "")
        req_key = _stable_req_key(project_id, ext, clean_mod, clean_role)
        conn = self._require_conn()
        existing = conn.execute(
            "SELECT doc_version, source_anchor, content_digest FROM requirement_versions "
            "WHERE project_id = ? AND UPPER(external_id) = UPPER(?)",
            (project_id, ext),
        ).fetchall()
        revision_conflict = any(str(r["content_digest"]) != digest for r in existing)
        eff_conflict = bool(conflict_flag or revision_conflict)
        aad = f"{project_id}:requirement_versions:{ext}:{ver}:{anchor}:body"
        body_enc = self._seal_json_str(aad, body or "")
        now = _now_iso()
        conn.execute(
            "INSERT INTO requirement_versions("
            "project_id, external_id, doc_id, doc_version, source_anchor, content_digest, body_enc, title, conflict_flag, module, role, req_key, created_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(project_id, external_id, doc_version, source_anchor) DO UPDATE SET "
            "content_digest=excluded.content_digest, body_enc=excluded.body_enc, "
            "title=excluded.title, conflict_flag=excluded.conflict_flag, "
            "module=excluded.module, role=excluded.role, req_key=excluded.req_key",
            (
                project_id, ext, doc_id or ext, ver, anchor, digest, body_enc,
                (title or ext).strip(), int(eff_conflict), clean_mod, clean_role, req_key, now,
            ),
        )
        return {
            "project_id": project_id,
            "external_id": ext,
            "doc_id": doc_id or ext,
            "doc_version": ver,
            "source_anchor": anchor,
            "content_digest": digest,
            "title": (title or ext).strip(),
            "conflict_flag": eff_conflict,
            "revision_conflict": revision_conflict,
            "module": clean_mod,
            "role": clean_role,
            "req_key": req_key,
        }

    def list_requirements(self, project_id: str) -> list[dict[str, Any]]:
        rows = self._require_conn().execute(
            "SELECT project_id, external_id, doc_id, doc_version, source_anchor, content_digest, body_enc, title, conflict_flag, module, role, req_key, created_at "
            "FROM requirement_versions WHERE project_id = ? ORDER BY external_id ASC, doc_version DESC, source_anchor ASC",
            (project_id,),
        ).fetchall()
        out = []
        for r in rows:
            aad = f"{project_id}:requirement_versions:{r['external_id']}:{r['doc_version']}:{r['source_anchor']}:body"
            item = dict(r)
            item["body"] = self._open_json_str(aad, item.pop("body_enc"))
            item["conflict_flag"] = bool(item["conflict_flag"])
            if not item.get("req_key"):
                item["req_key"] = _stable_req_key(project_id, item["external_id"], item.get("module", ""), item.get("role", ""))
            out.append(item)
        return out

    def save_case_draft(
        self,
        project_id: str,
        case_id: str | None,
        title: str,
        steps: Sequence[StepDraft],
        *,
        requirement_refs: Sequence[str] = (),
        preconditions: str = "",
        test_data: str = "",
        priority: str = "P1",
        author: str = "",
        source_anchor: str = "",
        source_digest: str = "",
        external_id: str | None = None,
        module: str = "",
        role: str = "",
    ) -> CaseRevision:
        self._require_project(project_id)
        clean_mod = (module or "").strip()
        clean_role = (role or "").strip()
        meta_json = json.dumps({"module": clean_mod, "role": clean_role}, ensure_ascii=True)
        if priority not in VALID_PRIORITIES:
            raise ValidationError(f"Invalid priority: {priority}")
        clean_title = (title or "").strip()
        if not clean_title:
            raise ValidationError("Case title is required")
        cid = (case_id or "").strip() or f"TC-{secrets.token_hex(4).upper()}"
        conn = self._require_conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            latest = conn.execute(
                "SELECT case_uid, revision, status, row_version FROM case_revisions "
                "WHERE project_id = ? AND case_id = ? ORDER BY revision DESC LIMIT 1",
                (project_id, cid),
            ).fetchone()
            if latest is None:
                rev = 1
                case_uid = None
            elif latest["status"] == "draft":
                rev = int(latest["revision"])
                case_uid = int(latest["case_uid"])
            else:
                # Approved or archived revisions are immutable; fork a new draft revision.
                rev = int(latest["revision"]) + 1
                case_uid = None
            pre_aad = f"{project_id}:case_revisions:{cid}:{rev}:preconditions"
            data_aad = f"{project_id}:case_revisions:{cid}:{rev}:test_data"
            pre_enc = self._seal_json_str(pre_aad, preconditions or "")
            data_enc = self._seal_json_str(data_aad, test_data or "")
            refs_tuple = tuple(dict.fromkeys(str(r).strip() for r in requirement_refs if str(r).strip()))
            if case_uid is None:
                cur = conn.execute(
                    "INSERT INTO case_revisions("
                    "project_id, case_id, external_id, revision, status, title, preconditions_enc, test_data_enc, "
                    "priority, author, source_anchor, source_digest, requirement_refs_json, metadata_json, row_version, created_at"
                    ") VALUES (?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
                    (
                        project_id, cid, external_id or cid, rev, clean_title, pre_enc, data_enc,
                        priority, author or "", source_anchor or "", source_digest or "",
                        json.dumps(list(refs_tuple)), meta_json, _now_iso(),
                    ),
                )
                case_uid = int(cur.lastrowid)
                row_version = 1
            else:
                row_version = int(latest["row_version"]) + 1
                conn.execute(
                    "UPDATE case_revisions SET title=?, preconditions_enc=?, test_data_enc=?, "
                    "priority=?, author=?, source_anchor=?, source_digest=?, requirement_refs_json=?, metadata_json=?, row_version=? "
                    "WHERE case_uid = ?",
                    (
                        clean_title, pre_enc, data_enc, priority, author or "",
                        source_anchor or "", source_digest or "", json.dumps(list(refs_tuple)),
                        meta_json, row_version, case_uid,
                    ),
                )
                conn.execute("DELETE FROM case_steps WHERE case_uid = ?", (case_uid,))
            ordered_steps = tuple(
                StepDraft(
                    ordinal=idx + 1,
                    action=s.action,
                    expected=s.expected,
                    input_ref=s.input_ref,
                )
                for idx, s in enumerate(steps)
            )
            for step in ordered_steps:
                act_aad = f"{project_id}:case_steps:{cid}:{rev}:{step.ordinal}:action"
                exp_aad = f"{project_id}:case_steps:{cid}:{rev}:{step.ordinal}:expected"
                conn.execute(
                    "INSERT INTO case_steps(case_uid, ordinal, action_enc, expected_enc, input_ref) VALUES (?, ?, ?, ?, ?)",
                    (
                        case_uid, step.ordinal,
                        self._seal_json_str(act_aad, step.action),
                        self._seal_json_str(exp_aad, step.expected),
                        step.input_ref,
                    ),
                )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        return CaseRevision(
            scope=WorkScope(project_id=project_id, build_id=None, environment="local", revision=row_version),
            case_id=cid,
            revision=rev,
            status="draft",
            steps=ordered_steps,
            requirement_refs=refs_tuple,
            module=clean_mod,
            role=clean_role,
        )

    def _hydrate_case(self, row: sqlite3.Row) -> CaseRevision:
        project_id = row["project_id"]
        cid = row["case_id"]
        rev = int(row["revision"])
        step_rows = self._require_conn().execute(
            "SELECT ordinal, action_enc, expected_enc, input_ref FROM case_steps "
            "WHERE case_uid = ? ORDER BY ordinal ASC",
            (row["case_uid"],),
        ).fetchall()
        steps = tuple(
            StepDraft(
                ordinal=int(sr["ordinal"]),
                action=self._open_json_str(f"{project_id}:case_steps:{cid}:{rev}:{sr['ordinal']}:action", sr["action_enc"]),
                expected=self._open_json_str(f"{project_id}:case_steps:{cid}:{rev}:{sr['ordinal']}:expected", sr["expected_enc"]),
                input_ref=sr["input_ref"],
            )
            for sr in step_rows
        )
        refs = tuple(json.loads(row["requirement_refs_json"] or "[]"))
        meta = json.loads(row["metadata_json"] or "{}") if "metadata_json" in row.keys() else {}
        return CaseRevision(
            scope=WorkScope(project_id=project_id, build_id=None, environment="local", revision=int(row["row_version"])),
            case_id=cid,
            revision=rev,
            status=row["status"],
            steps=steps,
            requirement_refs=refs,
            module=str(meta.get("module") or ""),
            role=str(meta.get("role") or ""),
        )

    def get_case_revision(self, project_id: str, case_id: str, revision: int | None = None) -> CaseRevision:
        conn = self._require_conn()
        if revision is None:
            row = conn.execute(
                "SELECT * FROM case_revisions WHERE project_id = ? AND case_id = ? ORDER BY revision DESC LIMIT 1",
                (project_id, case_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM case_revisions WHERE project_id = ? AND case_id = ? AND revision = ?",
                (project_id, case_id, revision),
            ).fetchone()
        if row is None:
            raise ValidationError(f"Case revision not found: {case_id}@{revision}")
        return self._hydrate_case(row)

    def get_case_metadata(self, project_id: str, case_id: str, revision: int | None = None) -> dict[str, Any]:
        conn = self._require_conn()
        if revision is None:
            row = conn.execute(
                "SELECT * FROM case_revisions WHERE project_id = ? AND case_id = ? ORDER BY revision DESC LIMIT 1",
                (project_id, case_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM case_revisions WHERE project_id = ? AND case_id = ? AND revision = ?",
                (project_id, case_id, revision),
            ).fetchone()
        if row is None:
            raise ValidationError(f"Case not found: {case_id}")
        rev = int(row["revision"])
        pre = self._open_json_str(f"{project_id}:case_revisions:{case_id}:{rev}:preconditions", row["preconditions_enc"])
        tdata = self._open_json_str(f"{project_id}:case_revisions:{case_id}:{rev}:test_data", row["test_data_enc"])
        hydrated = self._hydrate_case(row)
        return {
            "project_id": project_id,
            "case_id": case_id,
            "external_id": row["external_id"],
            "revision": rev,
            "row_version": int(row["row_version"]),
            "status": row["status"],
            "title": row["title"],
            "preconditions": pre,
            "test_data": tdata,
            "priority": row["priority"],
            "author": row["author"],
            "source_anchor": row["source_anchor"],
            "source_digest": row["source_digest"],
            "requirement_refs": list(hydrated.requirement_refs),
            "steps": [
                {"ordinal": s.ordinal, "action": s.action, "expected": s.expected, "input_ref": s.input_ref}
                for s in hydrated.steps
            ],
            "created_at": row["created_at"],
        }

    def list_cases(self, project_id: str, *, include_archived: bool = False) -> list[dict[str, Any]]:
        clause = "" if include_archived else "AND status != 'archived'"
        rows = self._require_conn().execute(
            f"SELECT DISTINCT case_id FROM case_revisions WHERE project_id = ? {clause} ORDER BY case_id ASC",
            (project_id,),
        ).fetchall()
        return [self.get_case_metadata(project_id, r["case_id"]) for r in rows]

    def archive_case(
        self,
        project_id: str,
        case_id: str,
        revision: int,
        expected_row_version: int,
        request_id: str,
    ) -> CaseRevision:
        cached = self.check_idempotency(request_id)
        if cached is not None:
            return self.get_case_revision(cached["project_id"], cached["case_id"], cached["revision"])
        conn = self._require_conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                "SELECT * FROM case_revisions WHERE project_id = ? AND case_id = ? AND revision = ?",
                (project_id, case_id, revision),
            ).fetchone()
            if row is None:
                raise ValidationError(f"Case revision not found: {case_id}@{revision}")
            if int(row["row_version"]) != expected_row_version:
                raise ConflictError("Case revision changed before archive")
            next_version = int(row["row_version"]) + 1
            conn.execute(
                "UPDATE case_revisions SET status='archived', archived_from=?, row_version=? WHERE case_uid=?",
                (row["status"], next_version, row["case_uid"]),
            )
            self.record_idempotency(
                request_id, "archive_case",
                {"project_id": project_id, "case_id": case_id, "revision": revision},
            )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        return self.get_case_revision(project_id, case_id, revision)

    def save_suite(
        self,
        project_id: str,
        suite_id: str,
        name: str,
        cases: Sequence[tuple[str, int]],
        *,
        description: str = "",
    ) -> dict[str, Any]:
        self._require_project(project_id)
        sid = (suite_id or "").strip()
        clean_name = (name or "").strip()
        if not sid or not clean_name:
            raise ValidationError("Suite ID and name are required")
        conn = self._require_conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute(
                "INSERT INTO suites(project_id, suite_id, name, description, revision, archived) "
                "VALUES (?, ?, ?, ?, 1, 0) "
                "ON CONFLICT(project_id, suite_id) DO UPDATE SET "
                "name=excluded.name, description=excluded.description, revision=suites.revision+1",
                (project_id, sid, clean_name, description or ""),
            )
            conn.execute("DELETE FROM suite_cases WHERE project_id = ? AND suite_id = ?", (project_id, sid))
            for pos, (cid, rev) in enumerate(cases):
                self.get_case_revision(project_id, cid, rev)
                conn.execute(
                    "INSERT INTO suite_cases(project_id, suite_id, case_id, case_revision, position) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (project_id, sid, cid, rev, pos),
                )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        return {"project_id": project_id, "suite_id": sid, "name": clean_name, "count": len(cases)}

    def list_suites(self, project_id: str) -> list[dict[str, Any]]:
        conn = self._require_conn()
        suites = conn.execute(
            "SELECT suite_id, name, description, revision, archived FROM suites "
            "WHERE project_id = ? AND archived = 0 ORDER BY suite_id ASC",
            (project_id,),
        ).fetchall()
        out = []
        for s in suites:
            members = conn.execute(
                "SELECT case_id, case_revision, position FROM suite_cases "
                "WHERE project_id = ? AND suite_id = ? ORDER BY position ASC",
                (project_id, s["suite_id"]),
            ).fetchall()
            item = dict(s)
            item["cases"] = [dict(m) for m in members]
            out.append(item)
        return out

    def save_requirement_link(
        self,
        project_id: str,
        requirement_id: str,
        doc_version: str,
        source_anchor: str,
        req_digest: str,
        case_id: str,
        case_revision: int,
        *,
        build_id: str | None = None,
    ) -> dict[str, Any]:
        self._require_project(project_id)
        self.get_case_revision(project_id, case_id, case_revision)
        conn = self._require_conn()
        conn.execute(
            "INSERT OR REPLACE INTO requirement_links("
            "project_id, requirement_id, doc_version, source_anchor, req_digest, case_id, case_revision, build_id, status, created_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
            (project_id, requirement_id, doc_version, source_anchor, req_digest, case_id, case_revision, build_id, _now_iso()),
        )
        return {
            "project_id": project_id,
            "requirement_id": requirement_id,
            "doc_version": doc_version,
            "source_anchor": source_anchor,
            "req_digest": req_digest,
            "case_id": case_id,
            "case_revision": case_revision,
            "build_id": build_id,
        }

    def list_links(self, project_id: str) -> list[dict[str, Any]]:
        rows = self._require_conn().execute(
            "SELECT project_id, requirement_id, doc_version, source_anchor, req_digest, case_id, case_revision, build_id, status, created_at "
            "FROM requirement_links WHERE project_id = ? ORDER BY requirement_id ASC, case_id ASC, case_revision DESC",
            (project_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def read_evidence(self, project_id: str, attempt_id: str, access_ref: str) -> bytes:
        """Verify and decrypt a scoped sealed manual evidence attachment."""
        row = self._require_conn().execute(
            "SELECT evidence_id, digest FROM evidence_refs WHERE project_id=? AND attempt_id=? "
            "AND access_ref=? AND origin='manual'",
            (project_id, attempt_id, access_ref),
        ).fetchone()
        if not row or access_ref != row["evidence_id"] + ".sealed" or Path(access_ref).name != access_ref:
            raise ValidationError("Missing or legacy evidence")
        path = self.attachments_dir / access_ref
        if (
            path.is_symlink()
            or not path.is_file()
            or path.stat().st_nlink != 1
            or path.stat().st_size > MAX_ATTACHMENT_BYTES * 2
        ):
            raise ValidationError("Invalid evidence file")
        aad = f"{project_id}:evidence_refs:{row['evidence_id']}:content:{attempt_id}:{row['digest']}"
        try:
            token = path.read_text(encoding="ascii")
            data = base64.b64decode(self._open_json_str(aad, token), validate=True)
        except (OSError, ValueError) as exc:
            raise ValidationError("Failed to authenticate evidence") from exc
        if hashlib.sha256(data).hexdigest() != row["digest"]:
            raise ValidationError("Evidence digest mismatch")
        return data


def approve_case(
    store: QCStore,
    draft: CaseRevision,
    expected_revision: int,
    request_id: str,
) -> CaseRevision:
    """Approve a draft case revision immutably with idempotency and expected-version checks."""
    cached = store.check_idempotency(request_id)
    if cached is not None:
        return store.get_case_revision(cached["project_id"], cached["case_id"], cached["revision"])
    conn = store._require_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT * FROM case_revisions WHERE project_id = ? AND case_id = ? AND revision = ?",
            (draft.scope.project_id, draft.case_id, draft.revision),
        ).fetchone()
        if row is None:
            raise ValidationError(f"Case revision not found: {draft.case_id}@{draft.revision}")
        if int(row["row_version"]) != expected_revision:
            raise ConflictError("Case revision changed concurrently")
        if row["status"] != "draft":
            raise ConflictError(f"Only draft revisions can be approved (current: {row['status']})")
        hydrated = store._hydrate_case(row)
        if not hydrated.steps:
            raise ValidationError("Case must contain steps before approval")
        for step in hydrated.steps:
            if not (step.action or "").strip():
                raise ValidationError(f"Step {step.ordinal} action cannot be empty")
            if not (step.expected or "").strip():
                raise ValidationError(f"Step {step.ordinal} expected result cannot be empty")
        conn.execute(
            "UPDATE case_revisions SET status='approved', row_version=? WHERE case_uid=?",
            (int(row["row_version"]) + 1, row["case_uid"]),
        )
        store.record_idempotency(
            request_id, "approve_case",
            {"project_id": draft.scope.project_id, "case_id": draft.case_id, "revision": draft.revision},
        )
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return store.get_case_revision(draft.scope.project_id, draft.case_id, draft.revision)


def _validate_rel_path(rel: str) -> Path:
    p = Path(rel)
    if p.is_absolute() or ".." in p.parts or not p.parts:
        raise ValidationError(f"Invalid backup path: {rel}")
    return p


def backup_store(vault_root: Path, dest_dir: Path) -> dict[str, Any]:
    """Create a private SHA-256-manifested backup of `<vault>-qc` excluding staging."""
    src_root = qc_root(vault_root)
    if src_root.is_symlink() or not src_root.is_dir():
        raise ValidationError("QC store does not exist")
    dest = Path(dest_dir).resolve()
    if dest.exists() and any(dest.iterdir()):
        raise ValidationError("Backup destination must be empty")
    _ensure_private_dir(dest)
    files_manifest: dict[str, str] = {}
    with locked(src_root):
        db_src = src_root / "qc.sqlite3"
        key_src = src_root / "qc.key"
        for required in (db_src, key_src):
            private(required)
            if not required.is_file():
                raise ValidationError(f"Missing store file: {required.name}")
        # Use SQLite backup API for a consistent snapshot even with WAL mode.
        tmp_db = dest / "qc.sqlite3"
        src_conn = sqlite3.connect(f"file:{db_src}?mode=ro", uri=True)
        dst_conn = sqlite3.connect(tmp_db)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()
        os.chmod(tmp_db, 0o600)
        files_manifest["qc.sqlite3"] = _sha256_file(tmp_db)
        key_dst = dest / "qc.key"
        shutil.copyfile(key_src, key_dst)
        os.chmod(key_dst, 0o600)
        files_manifest["qc.key"] = _sha256_file(key_dst)
        att_src = src_root / "attachments"
        if att_src.is_dir() and not att_src.is_symlink():
            att_dst = dest / "attachments"
            _ensure_private_dir(att_dst)
            for item in sorted(att_src.rglob("*")):
                if item.is_symlink():
                    raise ValidationError("Symlink inside attachments is forbidden")
                if item.is_file():
                    rel = item.relative_to(src_root).as_posix()
                    target = dest / rel
                    _ensure_private_dir(target.parent)
                    shutil.copyfile(item, target)
                    os.chmod(target, 0o600)
                    files_manifest[rel] = _sha256_file(target)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "created_at": _now_iso(),
        "files": files_manifest,
    }
    manifest_path = dest / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    os.chmod(manifest_path, 0o600)
    return manifest


@contextmanager
def _promotion_lock(target_root: Path):
    """Hold a sibling lock outside target_root so Windows can safely rename target_root."""
    lock_dir = target_root.parent / f".{target_root.name}.restore-lock"
    with locked(lock_dir, wait=True):
        yield


def _preserve_backups(target_root: Path, stage: Path) -> None:
    """Copy existing non-symlink backup snapshots from target_root into staged replacement."""
    existing_backups = target_root / "backups"
    if not existing_backups.is_dir() or existing_backups.is_symlink():
        return
    dst_backups = stage / "backups"
    _ensure_private_dir(dst_backups)
    for item in sorted(existing_backups.rglob("*")):
        if item.is_symlink():
            raise ValidationError("Symlink inside backups is forbidden")
        if item.is_file():
            rel = item.relative_to(existing_backups)
            out = dst_backups / rel
            _ensure_private_dir(out.parent)
            shutil.copyfile(item, out)
            os.chmod(out, 0o600)


def _verify_staged_backup(stage: Path) -> None:
    """Verify SQLite integrity, key readability, encrypted rows, and sealed evidence before promotion."""
    key_path = stage / "qc.key"
    if key_path.is_symlink() or not key_path.is_file():
        raise ValidationError("Backup encryption key missing")
    staged_key = key_path.read_bytes()
    if len(staged_key) != 32:
        raise ValidationError("Invalid QC encryption key length")

    def _open_str(aad: str, token: str) -> str:
        raw = decrypt(staged_key, aad, token)
        if not isinstance(raw, str):
            raise ValidationError("Backup key cannot decrypt stored record")
        return raw

    db_path = stage / "qc.sqlite3"
    check_conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    check_conn.row_factory = sqlite3.Row
    try:
        row = check_conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if row is None or str(row["value"]) != str(SCHEMA_VERSION):
            raise ValidationError("Restored database schema mismatch")
        integrity = check_conn.execute("PRAGMA integrity_check").fetchone()
        if integrity is None or str(integrity[0]).lower() != "ok":
            raise ValidationError("Invalid backup database integrity")
        for req in check_conn.execute(
            "SELECT project_id, external_id, doc_version, source_anchor, body_enc FROM requirement_versions"
        ):
            aad = f"{req['project_id']}:requirement_versions:{req['external_id']}:{req['doc_version']}:{req['source_anchor']}:body"
            _open_str(aad, req["body_enc"])
        for case in check_conn.execute("SELECT case_uid, project_id, case_id, revision FROM case_revisions"):
            for sr in check_conn.execute(
                "SELECT ordinal, action_enc, expected_enc FROM case_steps WHERE case_uid=?",
                (case["case_uid"],),
            ):
                act_aad = f"{case['project_id']}:case_steps:{case['case_id']}:{case['revision']}:{sr['ordinal']}:action"
                exp_aad = f"{case['project_id']}:case_steps:{case['case_id']}:{case['revision']}:{sr['ordinal']}:expected"
                _open_str(act_aad, sr["action_enc"])
                _open_str(exp_aad, sr["expected_enc"])
        for ref in check_conn.execute(
            "SELECT evidence_id, project_id, attempt_id, digest, access_ref FROM evidence_refs WHERE origin='manual'"
        ):
            access_ref = ref["access_ref"]
            if access_ref != ref["evidence_id"] + ".sealed" or Path(access_ref).name != access_ref:
                raise ValidationError("Invalid or legacy evidence reference in backup")
            ev_path = stage / "attachments" / access_ref
            if (
                ev_path.is_symlink()
                or not ev_path.is_file()
                or ev_path.stat().st_nlink != 1
                or ev_path.stat().st_size > MAX_ATTACHMENT_BYTES * 2
            ):
                raise ValidationError("Missing or invalid sealed evidence in backup")
            aad = f"{ref['project_id']}:evidence_refs:{ref['evidence_id']}:content:{ref['attempt_id']}:{ref['digest']}"
            token = ev_path.read_text(encoding="ascii")
            data = base64.b64decode(_open_str(aad, token), validate=True)
            if hashlib.sha256(data).hexdigest() != ref["digest"]:
                raise ValidationError("Backup sealed evidence digest mismatch")
    except (sqlite3.DatabaseError, OSError, ValueError, TypeError) as exc:
        if isinstance(exc, ValidationError):
            raise
        raise ValidationError("Invalid backup database") from exc
    finally:
        check_conn.close()


def restore_store(backup_dir: Path, target_vault_root: Path) -> dict[str, Any]:
    """Validate checksums and atomically restore a backup into `<target_vault>-qc`."""
    src = Path(backup_dir).resolve()
    if src.is_symlink() or not src.is_dir():
        raise ValidationError("Backup directory does not exist")
    manifest_path = src / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValidationError("Backup manifest.json missing")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValidationError("Invalid backup manifest JSON") from exc
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise ValidationError(f"Unsupported backup schema version: {manifest.get('schema_version')}")
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise ValidationError("Backup manifest files must be a mapping")
    for rel in files:
        _validate_rel_path(str(rel))
    if "qc.sqlite3" not in files or "qc.key" not in files:
        raise ValidationError("Backup manifest missing required store files")

    verified: list[tuple[str, Path]] = []
    for rel, expected_sha in files.items():
        rel_path = _validate_rel_path(str(rel))
        src_file = src / rel_path
        if src_file.is_symlink() or not src_file.is_file():
            raise ValidationError(f"Backup file missing or invalid: {rel}")
        actual_sha = _sha256_file(src_file)
        if actual_sha != expected_sha:
            raise ValidationError(f"Backup checksum mismatch for {rel}")
        verified.append((rel_path.as_posix(), src_file))

    target_root = qc_root(target_vault_root)
    if target_root.is_symlink():
        raise ValidationError("Target QC root cannot be a symlink")
    # Stage into a sibling temp directory before promoting so failures leave target untouched.
    target_root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target_root.parent, prefix=".qc-restore-") as tmp:
        stage = Path(tmp) / "store"
        _ensure_private_dir(stage)
        _ensure_private_dir(stage / "attachments")
        _ensure_private_dir(stage / "staging")
        for rel_posix, src_file in verified:
            dst_file = stage / rel_posix
            _ensure_private_dir(dst_file.parent)
            shutil.copyfile(src_file, dst_file)
            os.chmod(dst_file, 0o600)
        _verify_staged_backup(stage)
        with _promotion_lock(target_root):
            backup_old = Path(tmp) / "old"
            if target_root.exists():
                _preserve_backups(target_root, stage)
                target_root.rename(backup_old)
            try:
                stage.rename(target_root)
            except BaseException:
                if backup_old.exists() and not target_root.exists():
                    backup_old.rename(target_root)
                raise
    return manifest
