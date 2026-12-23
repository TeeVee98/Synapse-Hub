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
import shutil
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


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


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
    cached = store.check_idempotency(request_id)
    if cached is not None:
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
                "INSERT INTO attempts(attempt_id, run_id, project_id, case_id, case_revision, parent_id, result, reason, row_version, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, NULL, 'pending', '', 1, ?, ?)",
                (att_id, run_id, project_id, cid, rev, now, now),
            )
            for step in meta["steps"]:
                act_aad = f"{project_id}:step_results:{att_id}:{step['ordinal']}:actual"
                conn.execute(
                    "INSERT INTO step_results(attempt_id, ordinal, actual_enc, verdict, reason, updated_at) "
                    "VALUES (?, ?, ?, 'pending', '', ?)",
                    (att_id, int(step["ordinal"]), store._seal_json_str(act_aad, ""), now),
                )
        store.record_idempotency(request_id, "start_manual", {"run_id": run_id})
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return get_run(store, run_id)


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
    if verdict not in VALID_STEP_VERDICTS:
        raise ValidationError(f"Invalid step verdict: {verdict}")
    cached = store.check_idempotency(request_id)
    if cached is not None:
        row = store._require_conn().execute(
            "SELECT * FROM attempts WHERE attempt_id = ?", (cached["attempt_id"],)
        ).fetchone()
        return _hydrate_attempt(store, row)

    conn = store._require_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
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
        store.record_idempotency(request_id, "append_step", {"attempt_id": attempt_id})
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
    cached = store.check_idempotency(request_id)
    if cached is not None:
        row = store._require_conn().execute(
            "SELECT * FROM attempts WHERE attempt_id = ?", (cached["attempt_id"],)
        ).fetchone()
        return _hydrate_attempt(store, row)

    conn = store._require_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
        att = conn.execute(
            "SELECT * FROM attempts WHERE run_id = ? AND attempt_id = ?",
            (run_id, attempt_id),
        ).fetchone()
        if att is None:
            raise ValidationError(f"Attempt not found: {attempt_id}")
        if int(att["row_version"]) != expected_revision:
            raise ConflictError("Attempt changed concurrently")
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
        store.record_idempotency(request_id, "finish_attempt", {"attempt_id": attempt_id})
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
    cached = store.check_idempotency(request_id)
    if cached is not None:
        row = store._require_conn().execute(
            "SELECT * FROM attempts WHERE attempt_id = ?", (cached["attempt_id"],)
        ).fetchone()
        return _hydrate_attempt(store, row)

    conn = store._require_conn()
    conn.execute("BEGIN IMMEDIATE")
    try:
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
            "INSERT INTO attempts(attempt_id, run_id, project_id, case_id, case_revision, parent_id, result, reason, row_version, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, 1, ?, ?)",
            (att_id, run_id, prev["project_id"], prev["case_id"], int(prev["case_revision"]),
             failed_attempt_id, f"retest:{build_id}", now, now),
        )
        for ordinal in step_ordinals:
            act_aad = f"{prev['project_id']}:step_results:{att_id}:{ordinal}:actual"
            conn.execute(
                "INSERT INTO step_results(attempt_id, ordinal, actual_enc, verdict, reason, updated_at) "
                "VALUES (?, ?, ?, 'pending', '', ?)",
                (att_id, ordinal, store._seal_json_str(act_aad, ""), now),
            )
        conn.execute("UPDATE runs SET status='active', updated_at=? WHERE run_id=?", (now, run_id))
        store.record_idempotency(request_id, "retest_attempt", {"attempt_id": att_id})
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
    """Copy a privately staged attachment into `<vault>-qc/attachments/` scoped to project."""
    if not source_handle or Path(source_handle).name != source_handle or ".." in source_handle:
        raise ValidationError("Invalid attachment handle")
    att = store._require_conn().execute(
        "SELECT project_id, run_id FROM attempts WHERE attempt_id = ?", (attempt_id,)
    ).fetchone()
    if att is None or att["project_id"] != project_id:
        raise ValidationError("Attempt does not belong to project")
    src = store.staging_dir / source_handle
    if src.is_symlink() or not src.is_file():
        raise ValidationError("Attachment source missing or symlink")
    if src.stat().st_size > MAX_ATTACHMENT_BYTES:
        raise ValidationError("Attachment exceeds 5 MiB limit")
    digest = _sha256_file(src)
    if digest != expected_digest:
        raise ValidationError("Attachment digest mismatch")
    ev_id = "ev_" + secrets.token_hex(6)
    ext = src.suffix.lower() or ".bin"
    stored_name = f"{ev_id}{ext}"
    dst = store.attachments_dir / stored_name
    shutil.copyfile(src, dst)
    os.chmod(dst, 0o600)
    meta_aad = f"{project_id}:evidence_refs:{ev_id}:meta"
    meta_enc = store._seal_json_str(meta_aad, json.dumps({"original_name": source_handle, "size": dst.stat().st_size}))
    store._require_conn().execute(
        "INSERT INTO evidence_refs(evidence_id, project_id, origin, producer_id, attempt_id, digest, access_ref, meta_enc, created_at) "
        "VALUES (?, ?, 'manual', ?, ?, ?, ?, ?, ?)",
        (ev_id, project_id, producer_id, attempt_id, digest, stored_name, meta_enc, _now_iso()),
    )
    return EvidenceRef(
        scope=WorkScope(project_id=project_id, build_id=None, environment="local", revision=1),
        origin="manual",
        producer_id=producer_id,
        attempt_id=attempt_id,
        digest=digest,
        access_ref=stored_name,
    )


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
    runs = list_runs(store, project_id)
    counts = {"passed": 0, "failed": 0, "blocked": 0, "skipped": 0, "pending": 0, "running": 0}
    for run in runs:
        if build_id is not None and run["build_id"] != build_id:
            # Include retest attempts explicitly tagged for this build_id
            for att in run["attempts"]:
                if att["reason"] == f"retest:{build_id}":
                    counts[att["result"]] = counts.get(att["result"], 0) + 1
            continue
        for att in run["attempts"]:
            # Exclude retests targeting a different build
            if build_id is not None and att["reason"].startswith("retest:") and att["reason"] != f"retest:{build_id}":
                continue
            counts[att["result"]] = counts.get(att["result"], 0) + 1
    denom = counts["passed"] + counts["failed"]
    pass_ratio = f"{counts['passed']}/{denom}" if denom > 0 else "unknown"
    return {
        "project_id": project_id,
        "build_id": build_id,
        **counts,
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
        "| Case | Rev | Result | Retest Of | Reason |",
        "| --- | --- | --- | --- | --- |",
    ]
    for att in run["attempts"]:
        lines.append(
            f"| {att['case_id']} | v{att['case_revision']} | {att['result']} | "
            f"{att['parent_id'] or '-'} | {att['reason'] or '-'} |"
        )
    return "\n".join(lines) + "\n"
