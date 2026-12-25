# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Single-writer, authenticated append-only shared QA evidence service."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Mapping, Sequence
from urllib.parse import parse_qs, urlparse

from tools.orchestration.qa_shards import label, sign, timestamp

SCHEMA_USER_VERSION = 1
SUPPORTED_EVENT_SCHEMAS = frozenset({1, 2})
ALLOWED_EVENT_KINDS = frozenset({"run_summary", "triage_feedback", "repair_outcome", "model_card", "tombstone"})
ROLES = frozenset({"reader", "writer", "admin"})
FORBIDDEN_PAYLOAD_KEYS = frozenset({
    "raw_log",
    "stdout",
    "stderr",
    "customer_data",
    "password",
    "passwd",
    "token",
    "secret",
    "api_key",
    "authorization",
    "credential",
    "patch_source",
})
MAX_EVENT_BYTES = 262_144
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_SENSITIVE_RE = re.compile(
    r"""(?ix)(?:bearer\s+\S+|-----BEGIN[^-]*PRIVATE\s+KEY|https?://[^/\s]+@"""
    r"""|(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{12,})"""
)
_DB_FILE = "service.sqlite3"
_TAIL_FILE = "events.jsonl"
_REVOCATIONS_FILE = "revocations.json"


@dataclass(frozen=True)
class SyncReceipt:
    """Acknowledgement returned for one append attempt."""

    project: str
    sequence: int
    digest: str
    accepted: bool
    event_id: str = ""
    duplicate: bool = False
    reason: str = ""


@dataclass(frozen=True)
class LogEvent:
    """Immutable append-only project log entry."""

    project: str
    sequence: int
    event_id: str
    kind: str
    schema_ver: int
    producer: str
    key_id: str
    recorded_utc: str
    payload: dict[str, Any]
    payload_digest: str
    signature: str


@dataclass(frozen=True)
class ProjectQuota:
    """Per-project event volume, payload size and retention limits."""

    max_events: int = 100_000
    max_event_bytes: int = MAX_EVENT_BYTES
    retention_days: int = 90


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _require_key(key: bytes) -> bytes:
    if not isinstance(key, bytes) or len(key) < 32:
        raise ValueError("Expected signing key of at least 32 bytes")
    return key


def canonical_digest(payload: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 hex digest of an event payload mapping."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def sign_event(
    key: bytes,
    project: str,
    event_id: str,
    kind: str,
    schema_ver: int,
    producer: str,
    key_id: str,
    payload_digest: str,
) -> str:
    """Produce HMAC-SHA256 signature binding producer identity to payload digest."""
    body = [project, event_id, kind, int(schema_ver), producer, key_id, payload_digest]
    return sign(_require_key(key), "qa-event-v1", body)


def sign_request(key: bytes, method: str, path: str, body_bytes: bytes) -> str:
    """Produce HMAC-SHA256 request authentication signature for cursor reads."""
    body_hash = hashlib.sha256(body_bytes).hexdigest()
    return sign(_require_key(key), "qa-req-v1", [method.upper(), path, body_hash])


def _scan_payload(obj: Any) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str):
                raise ValueError("Event payload keys must be strings")
            if k.lower() in FORBIDDEN_PAYLOAD_KEYS:
                raise ValueError(f"Event payload contains forbidden key: {k}")
            _scan_payload(v)
    elif isinstance(obj, list):
        for item in obj:
            _scan_payload(item)
    elif isinstance(obj, str):
        if _SENSITIVE_RE.search(obj):
            raise ValueError("Event payload contains sensitive credential pattern")


def validate_event_payload(kind: str, payload: Mapping[str, Any], max_bytes: int = MAX_EVENT_BYTES) -> int:
    """Validate event kind, forbidden keys, credential patterns and encoded byte limit."""
    if kind not in ALLOWED_EVENT_KINDS:
        raise ValueError(f"Unsupported event kind: {kind}")
    if not isinstance(payload, dict):
        raise ValueError("Event payload must be a JSON object")
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=True).encode("utf-8")
    if len(encoded) > max_bytes:
        raise ValueError(f"Event payload exceeds max size ({len(encoded)} > {max_bytes})")
    _scan_payload(payload)
    return len(encoded)


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == SCHEMA_USER_VERSION:
        return
    if version != 0:
        raise ValueError(f"Unsupported service schema version: {version}")
    conn.executescript(
        """
        CREATE TABLE principals(
            project TEXT NOT NULL,
            principal TEXT NOT NULL,
            role TEXT NOT NULL,
            revoked INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(project, principal)
        );
        CREATE TABLE principal_keys(
            project TEXT NOT NULL,
            principal TEXT NOT NULL,
            key_id TEXT NOT NULL,
            key_hex TEXT NOT NULL,
            revoked INTEGER NOT NULL DEFAULT 0,
            expires_utc TEXT,
            PRIMARY KEY(project, principal, key_id),
            FOREIGN KEY(project, principal) REFERENCES principals(project, principal)
        );
        CREATE TABLE project_quotas(
            project TEXT PRIMARY KEY,
            max_events INTEGER NOT NULL,
            max_event_bytes INTEGER NOT NULL,
            retention_days INTEGER NOT NULL
        );
        CREATE TABLE events(
            project TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            event_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            schema_ver INTEGER NOT NULL,
            producer TEXT NOT NULL,
            key_id TEXT NOT NULL,
            recorded_utc TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            payload_digest TEXT NOT NULL,
            signature TEXT NOT NULL,
            PRIMARY KEY(project, sequence),
            UNIQUE(project, event_id)
        );
        CREATE INDEX idx_events_recorded ON events(project, recorded_utc);
        CREATE TABLE sequences(
            project TEXT PRIMARY KEY,
            next_seq INTEGER NOT NULL
        );
        """
    )
    conn.execute(f"PRAGMA user_version={SCHEMA_USER_VERSION}")


def _row_to_event(row: sqlite3.Row) -> dict[str, Any]:
    return asdict(
        LogEvent(
            project=str(row["project"]),
            sequence=int(row["sequence"]),
            event_id=str(row["event_id"]),
            kind=str(row["kind"]),
            schema_ver=int(row["schema_ver"]),
            producer=str(row["producer"]),
            key_id=str(row["key_id"]),
            recorded_utc=str(row["recorded_utc"]),
            payload=json.loads(str(row["payload_json"])),
            payload_digest=str(row["payload_digest"]),
            signature=str(row["signature"]),
        )
    )


class SharedEvidenceService:
    """Single-writer project-scoped append-only evidence log with HMAC auth."""

    def __init__(self, storage_dir: Path, *, service_key: bytes) -> None:
        self.service_key = _require_key(service_key)
        self.storage_dir = Path(storage_dir).resolve()
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.storage_dir / _DB_FILE), check_same_thread=False, timeout=10.0)
        self._conn.row_factory = sqlite3.Row
        with self._conn:
            _init_schema(self._conn)

    def __enter__(self) -> SharedEvidenceService:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _tail_path(self, project: str) -> Path:
        folder = self.storage_dir / label(project)
        folder.mkdir(parents=True, exist_ok=True)
        return folder / _TAIL_FILE

    def _append_tail_many(self, project: str, events: Sequence[dict[str, Any]]) -> None:
        if not events:
            return
        lines = "".join(
            json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
            for event in events
        )
        with self._tail_path(project).open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(lines)

    def _append_tail(self, project: str, event: dict[str, Any]) -> None:
        self._append_tail_many(project, (event,))

    def _quota_for(self, project: str) -> ProjectQuota:
        row = self._conn.execute(
            "SELECT max_events, max_event_bytes, retention_days FROM project_quotas WHERE project=?",
            (project,),
        ).fetchone()
        if row is None:
            return ProjectQuota()
        return ProjectQuota(int(row["max_events"]), int(row["max_event_bytes"]), int(row["retention_days"]))

    def _authorize_credentials(
        self,
        project: str,
        principal: str,
        key_id: str,
        allowed_roles: frozenset[str],
    ) -> tuple[bytes, str | None]:
        prow = self._conn.execute(
            "SELECT role, revoked FROM principals WHERE project=? AND principal=?",
            (project, principal),
        ).fetchone()
        if prow is None:
            raise PermissionError(f"Unknown principal '{principal}' for project '{project}'")
        if int(prow["revoked"]):
            raise PermissionError(f"Principal '{principal}' is revoked")
        if str(prow["role"]) not in allowed_roles:
            raise PermissionError(f"Principal role '{prow['role']}' is not permitted")
        krow = self._conn.execute(
            "SELECT key_hex, revoked, expires_utc FROM principal_keys WHERE project=? AND principal=? AND key_id=?",
            (project, principal, key_id),
        ).fetchone()
        if krow is None:
            raise PermissionError(f"Unknown key '{key_id}' for principal '{principal}'")
        if int(krow["revoked"]):
            raise PermissionError(f"Key '{key_id}' is revoked")
        expires = krow["expires_utc"]
        return bytes.fromhex(str(krow["key_hex"])), (str(expires) if expires else None)

    def _authorize(
        self,
        project: str,
        principal: str,
        key_id: str,
        allowed_roles: frozenset[str],
        *,
        now_utc: str | None = None,
    ) -> bytes:
        auth_key, expires_utc = self._authorize_credentials(project, principal, key_id, allowed_roles)
        if expires_utc and timestamp(now_utc or _utc_now()) >= timestamp(expires_utc):
            raise PermissionError(f"Key '{key_id}' is expired")
        return auth_key

    def register_principal(
        self,
        project: str,
        principal: str,
        role: str,
        key_id: str,
        key: bytes,
        *,
        expires_utc: str | None = None,
    ) -> None:
        label(project)
        label(principal)
        label(key_id)
        if role not in ROLES:
            raise ValueError(f"Unsupported role: {role}")
        raw_key = _require_key(key)
        if expires_utc is not None:
            timestamp(expires_utc)
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO principals(project, principal, role, revoked) VALUES(?, ?, ?, 0) "
                "ON CONFLICT(project, principal) DO UPDATE SET role=excluded.role, revoked=0",
                (project, principal, role),
            )
            self._conn.execute(
                "INSERT INTO principal_keys(project, principal, key_id, key_hex, revoked, expires_utc) "
                "VALUES(?, ?, ?, ?, 0, ?) "
                "ON CONFLICT(project, principal, key_id) DO UPDATE SET "
                "key_hex=excluded.key_hex, revoked=0, expires_utc=excluded.expires_utc",
                (project, principal, key_id, raw_key.hex(), expires_utc),
            )

    def rotate_key(
        self,
        project: str,
        principal: str,
        new_key_id: str,
        new_key: bytes,
        *,
        grace_revoke_old: bool = False,
        old_key_id: str | None = None,
        expires_utc: str | None = None,
    ) -> None:
        label(project)
        label(principal)
        label(new_key_id)
        raw_key = _require_key(new_key)
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT role FROM principals WHERE project=? AND principal=? AND revoked=0",
                (project, principal),
            ).fetchone()
            if row is None:
                raise PermissionError(f"Principal '{principal}' is unknown or revoked")
            self._conn.execute(
                "INSERT INTO principal_keys(project, principal, key_id, key_hex, revoked, expires_utc) "
                "VALUES(?, ?, ?, ?, 0, ?)",
                (project, principal, new_key_id, raw_key.hex(), expires_utc),
            )
            if grace_revoke_old and old_key_id:
                self._conn.execute(
                    "UPDATE principal_keys SET revoked=1 WHERE project=? AND principal=? AND key_id=?",
                    (project, principal, label(old_key_id)),
                )

    def _load_revocation_ledger(self) -> dict[str, Any]:
        path = self.storage_dir / _REVOCATIONS_FILE
        if not path.is_file():
            return {"epoch": 0, "projects": {}}
        doc = json.loads(path.read_text(encoding="utf-8"))
        body = doc["body"]
        sig = str(doc["signature"])
        if not hmac.compare_digest(sign(self.service_key, "qa-revocations-v1", body), sig):
            raise ValueError("Invalid revocation ledger signature")
        return dict(body)

    def _save_revocation_ledger(self, body: dict[str, Any]) -> None:
        sig = sign(self.service_key, "qa-revocations-v1", body)
        raw = json.dumps({"body": body, "signature": sig}, sort_keys=True, separators=(",", ":")).encode("utf-8")
        (self.storage_dir / _REVOCATIONS_FILE).write_bytes(raw)

    def _record_revocation(self, project: str, *, principal: str, key_id: str | None = None) -> None:
        ledger = self._load_revocation_ledger()
        ledger["epoch"] = int(ledger.get("epoch", 0)) + 1
        proj = ledger.setdefault("projects", {}).setdefault(project, {"principals": [], "keys": []})
        if key_id is None:
            if principal not in proj["principals"]:
                proj["principals"].append(principal)
                proj["principals"].sort()
        else:
            pair = f"{principal}:{key_id}"
            if pair not in proj["keys"]:
                proj["keys"].append(pair)
                proj["keys"].sort()
        self._save_revocation_ledger(ledger)

    def revoke_principal(self, project: str, principal: str) -> None:
        p_name, u_name = label(project), label(principal)
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE principals SET revoked=1 WHERE project=? AND principal=?",
                (p_name, u_name),
            )
            self._record_revocation(p_name, principal=u_name)

    def revoke_key(self, project: str, principal: str, key_id: str) -> None:
        p_name, u_name, k_name = label(project), label(principal), label(key_id)
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE principal_keys SET revoked=1 WHERE project=? AND principal=? AND key_id=?",
                (p_name, u_name, k_name),
            )
            self._record_revocation(p_name, principal=u_name, key_id=k_name)

    def set_quota(self, project: str, quota: ProjectQuota) -> None:
        if quota.max_events < 0 or quota.max_event_bytes < 1 or quota.retention_days < 1:
            raise ValueError("Invalid project quota")
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO project_quotas(project, max_events, max_event_bytes, retention_days) "
                "VALUES(?, ?, ?, ?) ON CONFLICT(project) DO UPDATE SET "
                "max_events=excluded.max_events, max_event_bytes=excluded.max_event_bytes, "
                "retention_days=excluded.retention_days",
                (label(project), int(quota.max_events), int(quota.max_event_bytes), int(quota.retention_days)),
            )

    def _next_sequence(self, project: str) -> int:
        row = self._conn.execute("SELECT next_seq FROM sequences WHERE project=?", (project,)).fetchone()
        seq = int(row["next_seq"]) if row else 1
        self._conn.execute(
            "INSERT INTO sequences(project, next_seq) VALUES(?, ?) "
            "ON CONFLICT(project) DO UPDATE SET next_seq=excluded.next_seq",
            (project, seq + 1),
        )
        return seq

    def append(
        self,
        project: str,
        event_id: str,
        kind: str,
        schema_ver: int,
        producer: str,
        key_id: str,
        payload: dict[str, Any],
        signature: str,
        *,
        recorded_utc: str | None = None,
    ) -> SyncReceipt:
        label(project)
        label(event_id)
        if schema_ver not in SUPPORTED_EVENT_SCHEMAS:
            raise ValueError(f"Unsupported event schema version: {schema_ver}")
        stamp = recorded_utc or _utc_now()
        timestamp(stamp)
        with self._lock:
            auth_key = self._authorize(project, producer, key_id, frozenset({"writer", "admin"}), now_utc=stamp)
            quota = self._quota_for(project)
            validate_event_payload(kind, payload, max_bytes=quota.max_event_bytes)
            digest = canonical_digest(payload)
            expected_sig = sign_event(auth_key, project, event_id, kind, schema_ver, producer, key_id, digest)
            if not hmac.compare_digest(expected_sig, str(signature)):
                raise PermissionError("Invalid event signature")
            existing = self._conn.execute(
                "SELECT sequence, payload_digest FROM events WHERE project=? AND event_id=?",
                (project, event_id),
            ).fetchone()
            if existing is not None:
                if str(existing["payload_digest"]) != digest:
                    raise ValueError(f"Digest conflict for event '{event_id}'")
                return SyncReceipt(
                    project=project,
                    sequence=int(existing["sequence"]),
                    digest=digest,
                    accepted=True,
                    event_id=event_id,
                    duplicate=True,
                    reason="duplicate",
                )
            if kind != "tombstone":
                count = int(
                    self._conn.execute("SELECT COUNT(*) FROM events WHERE project=?", (project,)).fetchone()[0]
                )
                if count >= quota.max_events:
                    raise ValueError(f"Project '{project}' exceeded event quota ({quota.max_events})")
            payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=True)
            with self._conn:
                seq = self._next_sequence(project)
                self._conn.execute(
                    "INSERT INTO events(project, sequence, event_id, kind, schema_ver, producer, key_id, "
                    "recorded_utc, payload_json, payload_digest, signature) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (project, seq, event_id, kind, int(schema_ver), producer, key_id, stamp, payload_json, digest, signature),
                )
            event_doc = asdict(
                LogEvent(project, seq, event_id, kind, int(schema_ver), producer, key_id, stamp, payload, digest, signature)
            )
            self._append_tail(project, event_doc)
            return SyncReceipt(project=project, sequence=seq, digest=digest, accepted=True, event_id=event_id)

    def _prepare_batch_items(
        self,
        project: str,
        events: Sequence[dict[str, Any]],
        *,
        producer: str,
        key_id: str,
        auth_key: bytes,
        expires_ts: float | None,
        quota: ProjectQuota,
    ) -> list[tuple[str, str, int, str, dict[str, Any], str, str, str]]:
        prepared: list[tuple[str, str, int, str, dict[str, Any], str, str, str]] = []
        for item in events:
            event_id = label(str(item["event_id"]))
            kind = str(item["kind"])
            schema_ver = int(item["schema_ver"])
            if schema_ver not in SUPPORTED_EVENT_SCHEMAS:
                raise ValueError(f"Unsupported event schema version: {schema_ver}")
            stamp = str(item.get("recorded_utc") or _utc_now())
            if expires_ts is not None and timestamp(stamp) >= expires_ts:
                raise PermissionError(f"Key '{key_id}' is expired")
            payload = dict(item["payload"])
            validate_event_payload(kind, payload, max_bytes=quota.max_event_bytes)
            digest = canonical_digest(payload)
            signature = str(item["signature"])
            expected_sig = sign_event(auth_key, project, event_id, kind, schema_ver, producer, key_id, digest)
            if not hmac.compare_digest(expected_sig, signature):
                raise PermissionError("Invalid event signature")
            payload_json = json.dumps(
                payload, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=True
            )
            prepared.append((event_id, kind, schema_ver, stamp, payload, payload_json, digest, signature))
        return prepared

    def _insert_batch_tx(
        self,
        project: str,
        prepared: Sequence[tuple[str, str, int, str, dict[str, Any], str, str, str]],
        *,
        producer: str,
        key_id: str,
        quota: ProjectQuota,
    ) -> tuple[list[SyncReceipt], list[dict[str, Any]]]:
        receipts: list[SyncReceipt] = []
        tail_events: list[dict[str, Any]] = []
        with self._conn:
            count = int(
                self._conn.execute("SELECT COUNT(*) FROM events WHERE project=?", (project,)).fetchone()[0]
            )
            seq_row = self._conn.execute("SELECT next_seq FROM sequences WHERE project=?", (project,)).fetchone()
            next_seq = int(seq_row["next_seq"]) if seq_row else 1
            seq_updated = False
            for event_id, kind, schema_ver, stamp, payload, payload_json, digest, signature in prepared:
                existing = self._conn.execute(
                    "SELECT sequence, payload_digest FROM events WHERE project=? AND event_id=?",
                    (project, event_id),
                ).fetchone()
                if existing is not None:
                    if str(existing["payload_digest"]) != digest:
                        raise ValueError(f"Digest conflict for event '{event_id}'")
                    receipts.append(
                        SyncReceipt(
                            project=project, sequence=int(existing["sequence"]), digest=digest,
                            accepted=True, event_id=event_id, duplicate=True, reason="duplicate",
                        )
                    )
                    continue
                if kind != "tombstone" and count >= quota.max_events:
                    raise ValueError(f"Project '{project}' exceeded event quota ({quota.max_events})")
                seq = next_seq
                next_seq += 1
                seq_updated = True
                self._conn.execute(
                    "INSERT INTO events(project, sequence, event_id, kind, schema_ver, producer, key_id, "
                    "recorded_utc, payload_json, payload_digest, signature) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (project, seq, event_id, kind, schema_ver, producer, key_id, stamp, payload_json, digest, signature),
                )
                count += 1
                tail_events.append(
                    asdict(
                        LogEvent(
                            project, seq, event_id, kind, schema_ver, producer,
                            key_id, stamp, payload, digest, signature,
                        )
                    )
                )
                receipts.append(
                    SyncReceipt(project=project, sequence=seq, digest=digest, accepted=True, event_id=event_id)
                )
            if seq_updated:
                self._conn.execute(
                    "INSERT INTO sequences(project, next_seq) VALUES(?, ?) "
                    "ON CONFLICT(project) DO UPDATE SET next_seq=excluded.next_seq",
                    (project, next_seq),
                )
        return receipts, tail_events

    def append_batch(
        self,
        project: str,
        events: Sequence[dict[str, Any]],
        *,
        producer: str,
        key_id: str,
    ) -> tuple[SyncReceipt, ...]:
        label(project)
        if not events:
            return ()
        with self._lock:
            auth_key, expires_utc = self._authorize_credentials(
                project, producer, key_id, frozenset({"writer", "admin"})
            )
            expires_ts = timestamp(expires_utc) if expires_utc else None
            quota = self._quota_for(project)
            prepared = self._prepare_batch_items(
                project, events, producer=producer, key_id=key_id,
                auth_key=auth_key, expires_ts=expires_ts, quota=quota,
            )
            receipts, tail_events = self._insert_batch_tx(
                project, prepared, producer=producer, key_id=key_id, quota=quota
            )
            self._append_tail_many(project, tail_events)
            return tuple(receipts)

    def _current_watermark(self, project: str) -> int:
        row = self._conn.execute("SELECT next_seq FROM sequences WHERE project=?", (project,)).fetchone()
        return int(row["next_seq"]) - 1 if row else 0

    def watermark(self, project: str, *, principal: str, key_id: str, signature: str) -> int:
        label(project)
        with self._lock:
            auth_key = self._authorize(project, principal, key_id, ROLES)
            expected = sign_request(auth_key, "GET", f"/v1/projects/{project}/watermark", b"")
            if not hmac.compare_digest(expected, str(signature)):
                raise PermissionError("Invalid request signature")
            return self._current_watermark(project)

    def pull(
        self,
        project: str,
        *,
        principal: str,
        key_id: str,
        signature: str,
        cursor: int = 0,
        limit: int = 100,
    ) -> dict[str, Any]:
        label(project)
        if type(cursor) is not int or cursor < 0:
            raise ValueError("Invalid cursor")
        if type(limit) is not int or not 1 <= limit <= 5000:
            raise ValueError("Invalid limit")
        with self._lock:
            auth_key = self._authorize(project, principal, key_id, ROLES)
            req_path = f"/v1/projects/{project}/events?cursor={cursor}&limit={limit}"
            expected = sign_request(auth_key, "GET", req_path, b"")
            if not hmac.compare_digest(expected, str(signature)):
                raise PermissionError("Invalid request signature")
            rows = self._conn.execute(
                "SELECT * FROM events WHERE project=? AND sequence > ? ORDER BY sequence ASC LIMIT ?",
                (project, cursor, limit),
            ).fetchall()
            events = [_row_to_event(row) for row in rows]
            wm = self._current_watermark(project)
            next_cursor = int(rows[-1]["sequence"]) if rows else cursor
            return {"project": project, "events": events, "next_cursor": next_cursor, "watermark": wm}

    def apply_retention(self, project: str, *, now_utc: str | None = None) -> int:
        label(project)
        now_dt = datetime.fromtimestamp(timestamp(now_utc or _utc_now()), tz=timezone.utc)
        with self._lock, self._conn:
            quota = self._quota_for(project)
            cutoff = (now_dt - timedelta(days=quota.retention_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
            cur = self._conn.execute(
                "DELETE FROM events WHERE project=? AND recorded_utc < ? AND kind != 'tombstone'",
                (project, cutoff),
            )
            return int(cur.rowcount)

    def create_snapshot(self, project: str, *, now_utc: str | None = None) -> bytes:
        label(project)
        stamp = now_utc or _utc_now()
        with self._lock:
            events = [
                _row_to_event(row)
                for row in self._conn.execute(
                    "SELECT * FROM events WHERE project=? ORDER BY sequence ASC", (project,)
                ).fetchall()
            ]
            principals = [
                dict(row)
                for row in self._conn.execute(
                    "SELECT project, principal, role, revoked FROM principals WHERE project=? ORDER BY principal",
                    (project,),
                ).fetchall()
            ]
            keys = [
                dict(row)
                for row in self._conn.execute(
                    "SELECT project, principal, key_id, key_hex, revoked, expires_utc FROM principal_keys "
                    "WHERE project=? ORDER BY principal, key_id",
                    (project,),
                ).fetchall()
            ]
            quota = self._conn.execute(
                "SELECT max_events, max_event_bytes, retention_days FROM project_quotas WHERE project=?",
                (project,),
            ).fetchone()
            body = {
                "schema": 1,
                "project": project,
                "created_utc": stamp,
                "watermark": self._current_watermark(project),
                "events": events,
                "principals": principals,
                "keys": keys,
                "quota": dict(quota) if quota else None,
            }
            sig = sign(self.service_key, "qa-snapshot-v1", body)
            return json.dumps({"body": body, "signature": sig}, sort_keys=True, separators=(",", ":")).encode("utf-8")

    def _restore_event(self, project: str, event: dict[str, Any]) -> None:
        seq = int(event["sequence"])
        event_id = str(event["event_id"])
        kind = str(event["kind"])
        schema_ver = int(event["schema_ver"])
        producer = str(event["producer"])
        key_id = str(event["key_id"])
        digest = str(event["payload_digest"])
        if canonical_digest(event["payload"]) != digest:
            raise ValueError(f"Snapshot or tail digest mismatch for event '{event_id}'")
        validate_event_payload(kind, event["payload"])
        krow = self._conn.execute(
            "SELECT key_hex FROM principal_keys WHERE project=? AND principal=? AND key_id=?",
            (project, producer, key_id),
        ).fetchone()
        if krow is None:
            raise PermissionError(f"Unknown signing key '{key_id}' for event '{event_id}'")
        expected_sig = sign_event(
            bytes.fromhex(str(krow["key_hex"])), project, event_id, kind, schema_ver, producer, key_id, digest
        )
        if not hmac.compare_digest(expected_sig, str(event.get("signature") or "")):
            raise PermissionError(f"Invalid event signature during restore for '{event_id}'")
        existing = self._conn.execute(
            "SELECT sequence, payload_digest FROM events WHERE project=? AND event_id=?",
            (project, event_id),
        ).fetchone()
        if existing is not None:
            if str(existing["payload_digest"]) != digest:
                raise ValueError(f"Conflicting tail event '{event_id}'")
            return
        self._conn.execute(
            "INSERT INTO events(project, sequence, event_id, kind, schema_ver, producer, key_id, "
            "recorded_utc, payload_json, payload_digest, signature) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                project, seq, event_id, kind, schema_ver, producer, key_id, str(event["recorded_utc"]),
                json.dumps(event["payload"], sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=True),
                digest, str(event["signature"]),
            ),
        )
        cur_next = self._current_watermark(project) + 1
        if seq + 1 > cur_next:
            self._conn.execute(
                "INSERT INTO sequences(project, next_seq) VALUES(?, ?) "
                "ON CONFLICT(project) DO UPDATE SET next_seq=excluded.next_seq",
                (project, seq + 1),
            )

    @classmethod
    def restore_from_backup(
        cls,
        snapshot_bytes: bytes,
        log_tail_bytes: bytes,
        target_dir: Path,
        *,
        service_key: bytes,
    ) -> SharedEvidenceService:
        key = _require_key(service_key)
        try:
            doc = json.loads(snapshot_bytes.decode("utf-8"))
            body = doc["body"]
            sig = str(doc["signature"])
        except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
            raise ValueError("Invalid snapshot envelope") from exc
        if not hmac.compare_digest(sign(key, "qa-snapshot-v1", body), sig):
            raise ValueError("Invalid snapshot signature")
        tail_events: list[dict[str, Any]] = []
        for line in log_tail_bytes.decode("utf-8").splitlines():
            if not line.strip():
                continue
            try:
                parsed = json.loads(line)
                if not isinstance(parsed, dict):
                    raise ValueError("Tail entry must be an object")
                tail_events.append(parsed)
            except ValueError as exc:
                raise ValueError("Corrupted log tail line") from exc
        project = label(str(body["project"]))
        svc = cls(target_dir, service_key=key)
        with svc._lock, svc._conn:
            ledger = svc._load_revocation_ledger()
            proj_rev = ledger.get("projects", {}).get(project, {})
            revoked_principals = set(proj_rev.get("principals", ()))
            revoked_keys = set(proj_rev.get("keys", ()))
            for r in svc._conn.execute("SELECT principal FROM principals WHERE project=? AND revoked=1", (project,)):
                revoked_principals.add(str(r["principal"]))
            for r in svc._conn.execute("SELECT principal, key_id FROM principal_keys WHERE project=? AND revoked=1", (project,)):
                revoked_keys.add(f"{r['principal']}:{r['key_id']}")
            for p in body["principals"]:
                p_name = str(p["principal"])
                p_rev = 1 if (int(p["revoked"]) or p_name in revoked_principals) else 0
                if p_rev:
                    revoked_principals.add(p_name)
                svc._conn.execute(
                    "INSERT INTO principals(project, principal, role, revoked) VALUES(?, ?, ?, ?) "
                    "ON CONFLICT(project, principal) DO UPDATE SET role=excluded.role, revoked=MAX(principals.revoked, excluded.revoked)",
                    (project, p_name, str(p["role"]), p_rev),
                )
            for k in body["keys"]:
                p_name, k_id = str(k["principal"]), str(k["key_id"])
                k_rev = 1 if (int(k["revoked"]) or f"{p_name}:{k_id}" in revoked_keys) else 0
                if k_rev:
                    revoked_keys.add(f"{p_name}:{k_id}")
                svc._conn.execute(
                    "INSERT INTO principal_keys(project, principal, key_id, key_hex, revoked, expires_utc) "
                    "VALUES(?, ?, ?, ?, ?, ?) ON CONFLICT(project, principal, key_id) DO UPDATE SET "
                    "key_hex=excluded.key_hex, revoked=MAX(principal_keys.revoked, excluded.revoked), expires_utc=excluded.expires_utc",
                    (project, p_name, k_id, str(k["key_hex"]), k_rev, k["expires_utc"]),
                )
            if revoked_principals or revoked_keys:
                ledger.setdefault("projects", {})[project] = {
                    "principals": sorted(revoked_principals),
                    "keys": sorted(revoked_keys),
                }
                svc._save_revocation_ledger(ledger)
            q = body.get("quota")
            if q:
                svc._conn.execute(
                    "INSERT INTO project_quotas(project, max_events, max_event_bytes, retention_days) VALUES(?, ?, ?, ?) "
                    "ON CONFLICT(project) DO UPDATE SET max_events=excluded.max_events, max_event_bytes=excluded.max_event_bytes, retention_days=excluded.retention_days",
                    (project, int(q["max_events"]), int(q["max_event_bytes"]), int(q["retention_days"])),
                )
            svc._conn.execute(
                "INSERT INTO sequences(project, next_seq) VALUES(?, ?) "
                "ON CONFLICT(project) DO UPDATE SET next_seq=MAX(sequences.next_seq, excluded.next_seq)",
                (project, int(body["watermark"]) + 1),
            )
            for event in body["events"]:
                svc._restore_event(project, event)
            for event in tail_events:
                if str(event.get("project")) != project:
                    raise ValueError("Cross-project entry in log tail")
                svc._restore_event(project, event)
        return svc

    def backlog_status(self, project: str) -> dict[str, Any]:
        """Return current persisted event count and quota cap status for one project."""
        proj = label(project)
        with self._lock:
            row_cnt = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM events WHERE project=?", (proj,)
            ).fetchone()
            row_q = self._conn.execute(
                "SELECT max_events FROM project_quotas WHERE project=?", (proj,)
            ).fetchone()
        events = int(row_cnt["cnt"]) if row_cnt is not None else 0
        max_events = int(row_q["max_events"]) if row_q is not None else ProjectQuota().max_events
        return {
            "project": proj,
            "events": events,
            "max_events": max_events,
            "within_cap": enforce_backlog_cap(events, max_backlog=max_events),
        }


def enforce_backlog_cap(pending_count: int, *, max_backlog: int) -> bool:
    """Validate integer bounds and return True when pending_count stays within max_backlog."""
    if isinstance(pending_count, bool) or not isinstance(pending_count, int) or pending_count < 0:
        raise ValueError("pending_count must be a non-negative integer")
    if isinstance(max_backlog, bool) or not isinstance(max_backlog, int) or max_backlog < 1:
        raise ValueError("max_backlog must be a positive integer")
    return pending_count <= max_backlog


def _write_json(handler: BaseHTTPRequestHandler, code: int, payload: dict[str, Any]) -> None:
    raw = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(raw)))
    handler.end_headers()
    handler.wfile.write(raw)


def create_http_server(
    service: SharedEvidenceService,
    host: str = "127.0.0.1",
    port: int = 0,
) -> ThreadingHTTPServer:
    """Create a loopback-only authenticated HTTP wrapper around SharedEvidenceService."""
    if host not in _LOOPBACK_HOSTS:
        raise ValueError(f"Only loopback bind hosts are permitted, got '{host}'")

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_POST(self) -> None:
            parts = urlparse(self.path).path.strip("/").split("/")
            if len(parts) != 4 or parts[:2] != ["v1", "projects"] or parts[3] != "events":
                _write_json(self, 404, {"error": "not_found"})
                return
            project = parts[2]
            principal = self.headers.get("X-Synapse-Principal", "")
            key_id = self.headers.get("X-Synapse-Key-Id", "")
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > MAX_EVENT_BYTES * 2:
                    raise ValueError("Invalid content length")
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                receipt = service.append(
                    project,
                    str(body["event_id"]),
                    str(body["kind"]),
                    int(body["schema_ver"]),
                    principal,
                    key_id,
                    dict(body["payload"]),
                    str(body["signature"]),
                    recorded_utc=body.get("recorded_utc"),
                )
                _write_json(self, 200, asdict(receipt))
            except PermissionError as exc:
                _write_json(self, 403, {"error": str(exc)})
            except (ValueError, KeyError, TypeError) as exc:
                _write_json(self, 400, {"error": str(exc)})

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            parts = parsed.path.strip("/").split("/")
            if len(parts) != 4 or parts[:2] != ["v1", "projects"]:
                _write_json(self, 404, {"error": "not_found"})
                return
            project, resource = parts[2], parts[3]
            principal = self.headers.get("X-Synapse-Principal", "")
            key_id = self.headers.get("X-Synapse-Key-Id", "")
            sig = self.headers.get("X-Synapse-Signature", "")
            try:
                if resource == "watermark":
                    wm = service.watermark(project, principal=principal, key_id=key_id, signature=sig)
                    _write_json(self, 200, {"project": project, "watermark": wm})
                elif resource == "events":
                    qs = parse_qs(parsed.query)
                    cursor = int(qs.get("cursor", ["0"])[0])
                    limit = int(qs.get("limit", ["100"])[0])
                    res = service.pull(project, principal=principal, key_id=key_id, signature=sig, cursor=cursor, limit=limit)
                    _write_json(self, 200, res)
                else:
                    _write_json(self, 404, {"error": "not_found"})
            except PermissionError as exc:
                _write_json(self, 403, {"error": str(exc)})
            except (ValueError, KeyError, TypeError) as exc:
                _write_json(self, 400, {"error": str(exc)})

    return ThreadingHTTPServer((host, port), _Handler)
