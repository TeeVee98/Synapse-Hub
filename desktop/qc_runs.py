# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Durable manual test execution journal, retest lineage, and summaries.

Snapshots approved case revisions when a run starts, encrypts actual step
results and attachment metadata with record-bound AES-GCM AAD, and enforces
idempotency keys and strict verdict dominance (`failed > blocked > passed`).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import base64
from typing import Any, Literal, Sequence

from desktop.qc_store import (
    ConflictError,
    MAX_ATTACHMENT_BYTES,
    QCStore,
    ValidationError,
    WorkScope,
)

__all__ = [
    "EvidenceRef",
    "ManualAttempt",
    "start_manual",
    "append_step",
    "finish_attempt",
    "pause_run",
    "resume_run",
    "list_runs",
    "get_run",
    "retest_attempt",
    "validate_retest_lineage",
    "attach_evidence",
    "manual_progress_summary",
    "render_manual_markdown",
]

VALID_STEP_VERDICTS = ("passed", "failed", "blocked", "skipped")


@dataclass(frozen=True)
class EvidenceRef:
    scope: WorkScope
    origin: Literal["manual", "vault", "browser", "hub"]
    producer_id: str
    attempt_id: str
    digest: str
    access_ref: str


@dataclass(frozen=True)
class ManualAttempt:
    run_id: str
    case_revision: int
    case_id: str
    attempt_id: str
    parent_id: str | None
    result: Literal["pending", "running", "passed", "failed", "blocked", "skipped"]
    evidence: tuple[EvidenceRef, ...]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _attempt_evidence(store: QCStore, project_id: str, attempt_id: str) -> tuple[EvidenceRef, ...]:
    rows = store._require_conn().execute(
        "SELECT origin, producer_id, attempt_id, digest, access_ref FROM evidence_refs "
        "WHERE project_id = ? AND attempt_id = ? ORDER BY created_at ASC, evidence_id ASC",
        (project_id, attempt_id),
    ).fetchall()
    scope = WorkScope(project_id=project_id, build_id=None, environment="local", revision=1)
    return tuple(
        EvidenceRef(
            scope=scope,
            origin=r["origin"],
            producer_id=r["producer_id"],
            attempt_id=r["attempt_id"],
            digest=r["digest"],
            access_ref=r["access_ref"],
        )
        for r in rows
    )


def _hydrate_attempt(store: QCStore, row) -> ManualAttempt:
    return ManualAttempt(
        run_id=row["run_id"],
        case_revision=int(row["case_revision"]),
        case_id=row["case_id"],
        attempt_id=row["attempt_id"],
        parent_id=row["parent_id"],
        result=row["result"],
        evidence=_attempt_evidence(store, row["project_id"], row["attempt_id"]),
    )


def start_manual(
    store: QCStore,
    project_id: str,
    suite_or_cases: str | Sequence[tuple[str, int]],
    build_id: str,
    environment: str,
    *,
    request_id: str,
) -> dict[str, Any]:
    """Snapshot approved case revisions into a new resumable manual run."""
    store._require_project(project_id)
    identity = json.dumps(["start_manual", project_id, suite_or_cases, build_id, environment]).encode()
    fingerprint = hashlib.sha256(identity).hexdigest()
    cached = store.check_idempotency(request_id)
    if cached is not None:
        if cached.get("fingerprint") != fingerprint:
            raise ConflictError("Request ID already used with different data")
        return get_run(store, cached["run_id"])
    clean_build = (build_id or "").strip()
    clean_env = (environment or "").strip()
    if not clean_build or not clean_env:
        raise ValidationError("build_id and environment are required")

    suite_id: str | None = None
    if isinstance(suite_or_cases, str):
        suite_id = suite_or_cases.strip()
        suites = {s["suite_id"]: s for s in store.list_suites(project_id)}
        if suite_id not in suites:
            raise ValidationError(f"Unknown suite_id: {suite_id}")
        pairs = [(m["case_id"], int(m["case_revision"])) for m in suites[suite_id]["cases"]]
    else:
        pairs = [(str(cid), int(rev)) for cid, rev in suite_or_cases]

    if not pairs:
        raise ValidationError("Run must include at least one approved case")

    if len({cid for cid, _ in pairs}) != len(pairs):
        raise ValidationError("Duplicate case in selection")
    snapshots = []
    for pos, (cid, rev) in enumerate(pairs):
        meta = store.get_case_metadata(project_id, cid, rev)
        if meta["status"] != "approved":
            raise ValidationError(f"Case {cid}@{rev} must be approved before execution")
        if not meta["steps"]:
            raise ValidationError(f"Case {cid}@{rev} has no steps")
        snapshots.append((pos, meta))

    run_id = "run_" + secrets.token_hex(6)
    now = _now_iso()
    conn = store._require_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "INSERT INTO runs(run_id, project_id, suite_id, build_id, environment, status, row_version, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'active', 1, ?, ?)",
            (run_id, project_id, suite_id, clean_build, clean_env, now, now),
        )
        for pos, meta in snapshots:
            cid = meta["case_id"]
            rev = int(meta["revision"])
            snap_aad = f"{project_id}:run_snapshots:{run_id}:{cid}:{rev}"
            conn.execute(
                "INSERT INTO run_snapshots(run_id, case_id, case_revision, position, snapshot_json_enc) "
                "VALUES (?, ?, ?, ?, ?)",
                (run_id, cid, rev, pos, store._seal_json_str(snap_aad, json.dumps(meta))),
            )
            att_id = "att_" + secrets.token_hex(6)
            conn.execute(
                "INSERT INTO attempts(attempt_id, run_id, project_id, case_id, case_revision, parent_id, result, reason, row_version, created_at, updated_at, build_id, build_origin) "
                "VALUES (?, ?, ?, ?, ?, NULL, 'pending', '', 1, ?, ?, ?, 'run')",
                (att_id, run_id, project_id, cid, rev, now, now, clean_build),
            )
            for step in meta["steps"]:
                act_aad = f"{project_id}:step_results:{att_id}:{step['ordinal']}:actual"
                conn.execute(
                    "INSERT INTO step_results(attempt_id, ordinal, actual_enc, verdict, reason, updated_at) "
                    "VALUES (?, ?, ?, 'pending', '', ?)",
                    (att_id, int(step["ordinal"]), store._seal_json_str(act_aad, ""), now),
                )
        store.record_idempotency(request_id, "start_manual", {"run_id": run_id, "fingerprint": fingerprint})
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return get_run(store, run_id)


def _replay_attempt(store: QCStore, run_id: str, request_id: str, fingerprint: str) -> ManualAttempt | None:
    cached = store.check_idempotency(request_id)
    if cached is None:
        return None
    if cached.get("fingerprint") != fingerprint:
        raise ConflictError("Request ID already used with different data")
    row = store._require_conn().execute(
        "SELECT * FROM attempts WHERE run_id=? AND attempt_id=?", (run_id, cached["attempt_id"])
    ).fetchone()
    if row is None:
        raise ConflictError("Attempt no longer available")
    return _hydrate_attempt(store, row)


def _guard_transition(conn, run_id: str, *, retest: bool = False) -> None:
    run = conn.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if run is None:
        raise ValidationError("Run not found")
    if run["status"] != "active" and not (retest and run["status"] == "finished"):
        raise ConflictError("Run must be active")


@dataclass(frozen=True)
class StepDecision:
    attempt_id: str
    ordinal: int
    verdict: str
    actual: str
    reason: str
    expected_revision: int
    request_id: str


def validate_step(decision: StepDecision) -> None:
    """Validate raw input before any lossy conversion or journal write."""
    for field in ("attempt_id", "request_id"):
        value = getattr(decision, field)
        if not isinstance(value, str) or not value.strip():
            raise ValidationError(f"Invalid {field}")
    for field in ("ordinal", "expected_revision"):
        value = getattr(decision, field)
        if type(value) is not int or not 1 <= value <= 2**63 - 1:
            raise ValidationError(f"Invalid {field}")
    if decision.verdict not in VALID_STEP_VERDICTS:
        raise ValidationError(f"Invalid step verdict: {decision.verdict}")
    if not isinstance(decision.actual, str) or not isinstance(decision.reason, str):
        raise ValidationError("Step observation and reason must be text")
    if not decision.actual.strip() and (decision.verdict == "passed" or not decision.reason.strip()):
        raise ValidationError("Enter an observation for a pass or explain the non-pass outcome")


def append_step(
    store: QCStore,
    run_id: str,
    attempt_id: str,
    ordinal: int,
    actual: str,
    verdict: str,
    expected_revision: int,
    request_id: str,
    *,
    reason: str = "",
) -> ManualAttempt:
    """Persist one step outcome atomically with optimistic concurrency control."""
    validate_step(StepDecision(attempt_id, ordinal, verdict, actual, reason, expected_revision, request_id))
    identity = json.dumps(["append_step", run_id, attempt_id, ordinal, actual, verdict, reason, expected_revision]).encode()
    fingerprint = hashlib.sha256(identity).hexdigest()
    conn = store._require_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
        replay = _replay_attempt(store, run_id, request_id, fingerprint)
        if replay is not None:
            conn.execute("COMMIT")
            return replay
        _guard_transition(conn, run_id)
        att = conn.execute(
            "SELECT * FROM attempts WHERE run_id = ? AND attempt_id = ?",
            (run_id, attempt_id),
        ).fetchone()
        if att is None:
            raise ValidationError(f"Attempt not found: {attempt_id}")
        if int(att["row_version"]) != expected_revision:
            raise ConflictError("Attempt changed concurrently")
        if att["result"] in ("passed", "failed", "blocked", "skipped"):
            raise ConflictError("Finalized attempt is immutable; create a retest instead")
        step_row = conn.execute(
            "SELECT 1 FROM step_results WHERE attempt_id = ? AND ordinal = ?",
            (attempt_id, int(ordinal)),
        ).fetchone()
        if step_row is None:
            raise ValidationError(f"Step ordinal {ordinal} not found for attempt {attempt_id}")
        now = _now_iso()
        act_aad = f"{att['project_id']}:step_results:{attempt_id}:{int(ordinal)}:actual"
        conn.execute(
            "UPDATE step_results SET actual_enc=?, verdict=?, reason=?, updated_at=? "
            "WHERE attempt_id=? AND ordinal=?",
            (store._seal_json_str(act_aad, actual or ""), verdict, reason or "", now, attempt_id, int(ordinal)),
        )
        conn.execute(
            "UPDATE attempts SET result='running', row_version=?, updated_at=? WHERE attempt_id=?",
            (int(att["row_version"]) + 1, now, attempt_id),
        )
        conn.execute("UPDATE runs SET updated_at=? WHERE run_id=?", (now, run_id))
        store.record_idempotency(request_id, "append_step", {"fingerprint": fingerprint, "attempt_id": attempt_id})
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    updated = conn.execute("SELECT * FROM attempts WHERE attempt_id = ?", (attempt_id,)).fetchone()
    return _hydrate_attempt(store, updated)


def finish_attempt(
    store: QCStore,
    run_id: str,
    attempt_id: str,
    expected_revision: int,
    request_id: str,
    *,
    reason: str = "",
) -> ManualAttempt:
    """Finalize an attempt enforcing `failed > blocked > skipped > passed`."""
    identity = json.dumps(["finish_attempt", run_id, attempt_id, reason, expected_revision]).encode()
    fingerprint = hashlib.sha256(identity).hexdigest()
    conn = store._require_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
        replay = _replay_attempt(store, run_id, request_id, fingerprint)
        if replay is not None:
            conn.execute("COMMIT")
            return replay
        _guard_transition(conn, run_id)
        att = conn.execute(
            "SELECT * FROM attempts WHERE run_id = ? AND attempt_id = ?",
            (run_id, attempt_id),
        ).fetchone()
        if att is None:
            raise ValidationError(f"Attempt not found: {attempt_id}")
        if int(att["row_version"]) != expected_revision:
            raise ConflictError("Attempt changed concurrently")
        if att["result"] not in ("pending", "running"):
            raise ConflictError("Finalized attempt is immutable")
        step_rows = conn.execute(
            "SELECT verdict FROM step_results WHERE attempt_id = ?", (attempt_id,)
        ).fetchall()
        verdicts = [r["verdict"] for r in step_rows]
        if any(v == "pending" for v in verdicts):
            raise ValidationError("Cannot finish attempt with unresolved pending steps")
        if any(v == "failed" for v in verdicts):
            final = "failed"
        elif any(v == "blocked" for v in verdicts):
            final = "blocked"
        elif verdicts and all(v == "passed" for v in verdicts):
            final = "passed"
        else:
            # Any skipped required step prevents a passed verdict.
            final = "skipped"
        now = _now_iso()
        conn.execute(
            "UPDATE attempts SET result=?, reason=?, row_version=?, updated_at=? WHERE attempt_id=?",
            (final, reason or att["reason"], int(att["row_version"]) + 1, now, attempt_id),
        )
        # Mark run finished once all attempts have terminal verdicts.
        open_count = conn.execute(
            "SELECT COUNT(*) FROM attempts WHERE run_id = ? AND result IN ('pending','running')",
            (run_id,),
        ).fetchone()[0]
        if open_count == 0:
            conn.execute("UPDATE runs SET status='finished', updated_at=? WHERE run_id=?", (now, run_id))
        else:
            conn.execute("UPDATE runs SET updated_at=? WHERE run_id=?", (now, run_id))
        store.record_idempotency(request_id, "finish_attempt", {"fingerprint": fingerprint, "attempt_id": attempt_id})
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    updated = conn.execute("SELECT * FROM attempts WHERE attempt_id = ?", (attempt_id,)).fetchone()
    return _hydrate_attempt(store, updated)


def pause_run(store: QCStore, run_id: str) -> dict[str, Any]:
    now = _now_iso()
    cur = store._require_conn().execute(
        "UPDATE runs SET status='paused', updated_at=? WHERE run_id=? AND status='active'",
        (now, run_id),
    )
    if cur.rowcount == 0:
        raise ValidationError(f"Run cannot be paused: {run_id}")
    return get_run(store, run_id)


def resume_run(store: QCStore, run_id: str) -> dict[str, Any]:
    now = _now_iso()
    cur = store._require_conn().execute(
        "UPDATE runs SET status='active', updated_at=? WHERE run_id=? AND status='paused'",
        (now, run_id),
    )
    if cur.rowcount == 0:
        raise ValidationError(f"Run cannot be resumed: {run_id}")
    return get_run(store, run_id)


def retest_attempt(
    store: QCStore,
    run_id: str,
    failed_attempt_id: str,
    build_id: str,
    *,
    request_id: str,
) -> ManualAttempt:
    """Create a NEW linked retest attempt while preserving the prior verdict immutably."""
    build_id = (build_id or "").strip()
    if not build_id:
        raise ValidationError("Retest build_id is required")
    identity = json.dumps(["retest_attempt", run_id, failed_attempt_id, build_id]).encode()
    fingerprint = hashlib.sha256(identity).hexdigest()
    conn = store._require_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
        replay = _replay_attempt(store, run_id, request_id, fingerprint)
        if replay is not None:
            conn.execute("COMMIT")
            return replay
        _guard_transition(conn, run_id, retest=True)
        prev = conn.execute(
            "SELECT * FROM attempts WHERE run_id = ? AND attempt_id = ?",
            (run_id, failed_attempt_id),
        ).fetchone()
        if prev is None:
            raise ValidationError(f"Original attempt not found: {failed_attempt_id}")
        if prev["result"] not in ("failed", "blocked"):
            raise ValidationError("Only failed or blocked attempts can be retested")
        step_ordinals = [
            int(r["ordinal"])
            for r in conn.execute(
                "SELECT ordinal FROM step_results WHERE attempt_id = ? ORDER BY ordinal ASC",
                (failed_attempt_id,),
            ).fetchall()
        ]
        att_id = "att_" + secrets.token_hex(6)
        now = _now_iso()
        conn.execute(
            "INSERT INTO attempts(attempt_id, run_id, project_id, case_id, case_revision, parent_id, result, reason, row_version, created_at, updated_at, build_id, build_origin) "
            "VALUES (?, ?, ?, ?, ?, ?, 'pending', '', 1, ?, ?, ?, 'retest')",
            (att_id, run_id, prev["project_id"], prev["case_id"], int(prev["case_revision"]),
             failed_attempt_id, now, now, build_id),
        )
        for ordinal in step_ordinals:
            act_aad = f"{prev['project_id']}:step_results:{att_id}:{ordinal}:actual"
            conn.execute(
                "INSERT INTO step_results(attempt_id, ordinal, actual_enc, verdict, reason, updated_at) "
                "VALUES (?, ?, ?, 'pending', '', ?)",
                (att_id, ordinal, store._seal_json_str(act_aad, ""), now),
            )
        conn.execute("UPDATE runs SET status='active', updated_at=? WHERE run_id=?", (now, run_id))
        store.record_idempotency(request_id, "retest_attempt", {"fingerprint": fingerprint, "attempt_id": att_id})
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    row = conn.execute("SELECT * FROM attempts WHERE attempt_id = ?", (att_id,)).fetchone()
    return _hydrate_attempt(store, row)


def attach_evidence(
    store: QCStore,
    project_id: str,
    attempt_id: str,
    source_handle: str,
    expected_digest: str,
    *,
    producer_id: str = "manual-tester",
) -> EvidenceRef:
    """Seal a privately staged attachment into `<vault>-qc/attachments/` scoped to project."""
    if not source_handle or Path(source_handle).name != source_handle or ".." in source_handle:
        raise ValidationError("Invalid attachment handle")
    att = store._require_conn().execute(
        "SELECT project_id, run_id FROM attempts WHERE attempt_id = ?", (attempt_id,)
    ).fetchone()
    if att is None or att["project_id"] != project_id:
        raise ValidationError("Attempt does not belong to project")
    src = store.staging_dir / source_handle
    if src.is_symlink() or not src.is_file() or src.stat().st_nlink != 1:
        raise ValidationError("Attachment source missing, symlink or shared link")
    if src.stat().st_size > MAX_ATTACHMENT_BYTES:
        raise ValidationError("Attachment exceeds 5 MiB limit")
    with src.open("rb") as fp:
        data = fp.read(MAX_ATTACHMENT_BYTES + 1)
    if not data or len(data) > MAX_ATTACHMENT_BYTES:
        raise ValidationError("Invalid evidence size")
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected_digest:
        raise ValidationError("Attachment digest mismatch")
    ev_id = "ev_" + secrets.token_hex(6)
    stored_name = ev_id + ".sealed"
    dst = store.attachments_dir / stored_name
    aad = f"{project_id}:evidence_refs:{ev_id}:content:{attempt_id}:{digest}"
    sealed = store._seal_json_str(aad, base64.b64encode(data).decode("ascii"))
    meta_aad = f"{project_id}:evidence_refs:{ev_id}:meta"
    meta_enc = store._seal_json_str(meta_aad, json.dumps({"original_name": source_handle, "size": len(data)}))
    fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as fp:
            fp.write(sealed.encode("ascii"))
            fp.flush()
            os.fsync(fp.fileno())
        store._require_conn().execute(
            "INSERT INTO evidence_refs(evidence_id, project_id, origin, producer_id, attempt_id, digest, access_ref, meta_enc, created_at) "
            "VALUES (?, ?, 'manual', ?, ?, ?, ?, ?, ?)",
            (ev_id, project_id, producer_id, attempt_id, digest, stored_name, meta_enc, _now_iso()),
        )
    except Exception:
        dst.unlink(missing_ok=True)
        raise
    return EvidenceRef(
        scope=WorkScope(project_id=project_id, build_id=None, environment="local", revision=1),
        origin="manual",
        producer_id=producer_id,
        attempt_id=attempt_id,
        digest=digest,
        access_ref=stored_name,
    )


def read_evidence(store: QCStore, project_id: str, attempt_id: str, access_ref: str) -> bytes:
    """Verify a scoped, sealed manual attachment. Legacy files require explicit recovery."""
    row = store._require_conn().execute(
        "SELECT evidence_id, digest FROM evidence_refs WHERE project_id=? AND attempt_id=? "
        "AND access_ref=? AND origin='manual'", (project_id, attempt_id, access_ref)
    ).fetchone()
    if not row or access_ref != row["evidence_id"] + ".sealed" or Path(access_ref).name != access_ref:
        raise ValidationError("Missing or legacy evidence")
    path = store.attachments_dir / access_ref
    if (path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1
            or path.stat().st_size > MAX_ATTACHMENT_BYTES * 2):
        raise ValidationError("Invalid evidence file")
    aad = f"{project_id}:evidence_refs:{row['evidence_id']}:content:{attempt_id}:{row['digest']}"
    try:
        token = path.read_text(encoding="ascii")
        data = base64.b64decode(store._open_json_str(aad, token), validate=True)
    except (OSError, ValueError) as exc:
        raise ValidationError("Failed to authenticate evidence") from exc
    if hashlib.sha256(data).hexdigest() != row["digest"]:
        raise ValidationError("Evidence digest mismatch")
    return data


def get_run(store: QCStore, run_id: str) -> dict[str, Any]:
    conn = store._require_conn()
    run = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if run is None:
        raise ValidationError(f"Run not found: {run_id}")
    pid = run["project_id"]
    snap_rows = conn.execute(
        "SELECT case_id, case_revision, snapshot_json_enc FROM run_snapshots WHERE run_id = ? ORDER BY position ASC",
        (run_id,),
    ).fetchall()
    snapshots: dict[str, dict[str, Any]] = {}
    for sr in snap_rows:
        aad = f"{pid}:run_snapshots:{run_id}:{sr['case_id']}:{sr['case_revision']}"
        snapshots[sr["case_id"]] = json.loads(store._open_json_str(aad, sr["snapshot_json_enc"]))
    att_rows = conn.execute(
        "SELECT * FROM attempts WHERE run_id = ? ORDER BY created_at ASC, rowid ASC",
        (run_id,),
    ).fetchall()
    attempts = []
    for ar in att_rows:
        aid = ar["attempt_id"]
        step_rows = conn.execute(
            "SELECT ordinal, actual_enc, verdict, reason, updated_at FROM step_results "
            "WHERE attempt_id = ? ORDER BY ordinal ASC",
            (aid,),
        ).fetchall()
        snap_steps = {int(s["ordinal"]): s for s in snapshots.get(ar["case_id"], {}).get("steps", [])}
        steps = []
        for sr in step_rows:
            act_aad = f"{pid}:step_results:{aid}:{sr['ordinal']}:actual"
            spec = snap_steps.get(int(sr["ordinal"]), {})
            steps.append({
                "ordinal": int(sr["ordinal"]),
                "action": spec.get("action", ""),
                "expected": spec.get("expected", ""),
                "actual": store._open_json_str(act_aad, sr["actual_enc"]),
                "verdict": sr["verdict"],
                "reason": sr["reason"],
                "updated_at": sr["updated_at"],
            })
        evs = _attempt_evidence(store, pid, aid)
        attempts.append({
            "attempt_id": aid,
            "case_id": ar["case_id"],
            "case_revision": int(ar["case_revision"]),
            "title": snapshots.get(ar["case_id"], {}).get("title", ar["case_id"]),
            "parent_id": ar["parent_id"],
            "build_id": ar["build_id"],
            "build_origin": ar["build_origin"],
            "result": ar["result"],
            "reason": ar["reason"],
            "row_version": int(ar["row_version"]),
            "steps": steps,
            "evidence": [
                {"origin": e.origin, "digest": e.digest, "access_ref": e.access_ref}
                for e in evs
            ],
        })
    return {
        "run_id": run["run_id"],
        "project_id": pid,
        "suite_id": run["suite_id"],
        "build_id": run["build_id"],
        "environment": run["environment"],
        "status": run["status"],
        "created_at": run["created_at"],
        "updated_at": run["updated_at"],
        "attempts": attempts,
    }


def list_runs(store: QCStore, project_id: str) -> list[dict[str, Any]]:
    rows = store._require_conn().execute(
        "SELECT run_id FROM runs WHERE project_id = ? ORDER BY updated_at DESC, run_id DESC",
        (project_id,),
    ).fetchall()
    return [get_run(store, r["run_id"]) for r in rows]


def manual_progress_summary(
    store: QCStore,
    project_id: str,
    *,
    build_id: str | None = None,
) -> dict[str, Any]:
    """Compute manual execution summary with explicit numerator/denominator."""
    store._require_project(project_id)
    if build_id is not None and (not isinstance(build_id, str) or not build_id.strip()):
        raise ValidationError("Invalid build_id")
    counts = dict.fromkeys(("passed", "failed", "blocked", "skipped", "pending", "running"), 0)
    unresolved = 0
    rows = store._require_conn().execute(
        "SELECT build_id, result, COUNT(*) AS total FROM attempts WHERE project_id=? GROUP BY build_id, result",
        (project_id,),
    )
    for row in rows:
        if row["build_id"] is None:
            unresolved += row["total"]
        if build_id is None or row["build_id"] == build_id:
            counts[row["result"]] += row["total"]
    denom = counts["passed"] + counts["failed"]
    pass_ratio = f"{counts['passed']}/{denom}" if denom > 0 else "unknown"
    return {
        "project_id": project_id,
        "build_id": build_id,
        **counts,
        "unresolved": unresolved,
        "denominator": denom,
        "pass_ratio": pass_ratio,
        "source": "manual",
    }


def render_manual_markdown(store: QCStore, run_id: str) -> str:
    """Render a copyable sanitized local Markdown summary for a manual run."""
    run = get_run(store, run_id)
    lines = [
        f"# Manual Run {run['run_id']} ({run['build_id']} / {run['environment']})",
        f"- Status: {run['status']}",
        "",
        "| Case | Rev | Build | Result | Retest Of | Reason |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for att in run["attempts"]:
        lines.append(
            f"| {att['case_id']} | v{att['case_revision']} | {att['build_id'] or 'unknown'} | {att['result']} | "
            f"{att['parent_id'] or '-'} | {att['reason'] or '-'} |"
        )
    return "\n".join(lines) + "\n"


def validate_retest_lineage(
    store: QCStore,
    project_id: str,
    failing_attempt_id: str,
    retest_attempt_id: str,
    *,
    diagnostic_rerun: bool = False,
) -> dict[str, Any]:
    """Validate retest lineage, chronology, and build progression without mutating attempts."""
    conn = store._require_conn()
    orig = conn.execute(
        "SELECT rowid AS _rid, * FROM attempts WHERE attempt_id = ?",
        (failing_attempt_id,),
    ).fetchone()
    rt = conn.execute(
        "SELECT rowid AS _rid, * FROM attempts WHERE attempt_id = ?",
        (retest_attempt_id,),
    ).fetchone()

    def _pack(
        valid: bool,
        can_resolve: bool,
        mode: str,
        reason: str,
        ev_digests: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        orig_ok = orig is not None and orig["project_id"] == project_id
        rt_ok = rt is not None and rt["project_id"] == project_id
        return {
            "valid": valid,
            "can_resolve": can_resolve,
            "mode": mode,
            "reason": reason,
            "original_result": orig["result"] if orig_ok else "",
            "original_build_id": (orig["build_id"] or "") if orig_ok else "",
            "retest_result": rt["result"] if rt_ok else "",
            "retest_build_id": (rt["build_id"] or "") if rt_ok else "",
            "evidence_digests": ev_digests,
        }

    if orig is None or orig["project_id"] != project_id:
        return _pack(False, False, "none", "original_attempt_missing")
    if rt is None or rt["project_id"] != project_id:
        return _pack(False, False, "none", "retest_attempt_missing")
    if orig["attempt_id"] == rt["attempt_id"]:
        return _pack(False, False, "none", "same_attempt")
    if orig["result"] not in ("failed", "blocked"):
        return _pack(False, False, "none", "original_not_failing")
    if rt["parent_id"] is not None and rt["parent_id"] != failing_attempt_id:
        return _pack(False, False, "none", "lineage_mismatch")
    if rt["case_id"] != orig["case_id"]:
        return _pack(False, False, "none", "case_mismatch")
    if int(rt["case_revision"]) != int(orig["case_revision"]):
        return _pack(False, False, "none", "stale_revision")
    ev_digests = tuple(
        sorted(
            e.digest
            for e in (
                *_attempt_evidence(store, project_id, failing_attempt_id),
                *_attempt_evidence(store, project_id, retest_attempt_id),
            )
        )
    )
    if diagnostic_rerun:
        return _pack(True, False, "diagnostic_rerun", "diagnostic_rerun_cannot_resolve", ev_digests)
    if int(rt["_rid"]) < int(orig["_rid"]):
        return _pack(False, False, "none", "stale_rerun", ev_digests)
    if rt["result"] != "passed":
        return _pack(False, False, "none", f"retest_{rt['result']}", ev_digests)
    orig_build = (orig["build_id"] or "").strip()
    rt_build = (rt["build_id"] or "").strip()
    if not orig_build or not rt_build or rt_build == orig_build:
        return _pack(False, False, "none", "requires_newer_build", ev_digests)
    return _pack(True, True, "verified_retest", "eligible", ev_digests)
