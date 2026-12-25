# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Disposable SQLite history index derived from verified immutable QA reports."""
from __future__ import annotations

from contextlib import closing
from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from typing import Any

from tools.orchestration.qa_case import (
    build_business_edge_id,
    canonical_project_id,
    sanitize_display_name,
)

SCHEMA_USER_VERSION = 1
_INDEX_REL = ".synapse/runtime/qa/history.sqlite3"
_STORE_REL = ".synapse/runtime/qa"
_TRACE_FILE_REL = ".synapse/runtime/qa/trace_links.json"
_BUSINESS_TRACE_REL = ".synapse/runtime/qa/business_trace.json"
_RUN_RE = re.compile(r"^[0-9]{19}-[a-f0-9]{20}$")
_MAX_REPORT = 8 * 1024 * 1024
_VALID_OUTCOMES = frozenset({"passed", "failed", "skipped"})
_LABELS = frozenset({"defect", "flaky", "environment"})


@dataclass(frozen=True)
class HistoryBatch:
    """Summary receipt for one indexed QA run report."""

    run_id: str
    schema: int
    digest: str
    complete: bool


def index_path(root: Path) -> Path:
    """Return the single project-local SQLite history index path."""
    return Path(root).resolve() / _INDEX_REL


def _digest_obj(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(db: sqlite3.Connection, project_id: str) -> None:
    """Initialize schema version 1 inside the single project SQLite index."""
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        db.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("INSERT INTO meta VALUES('project_id', ?)", (project_id,))
        db.execute(
            "CREATE TABLE runs("
            "run_id TEXT PRIMARY KEY, project TEXT NOT NULL, schema_ver INTEGER NOT NULL, "
            "started_ns INTEGER NOT NULL, started_utc TEXT NOT NULL, env TEXT NOT NULL, "
            "revision TEXT NOT NULL, producer TEXT NOT NULL, trust TEXT NOT NULL, "
            "phase TEXT NOT NULL, purpose TEXT NOT NULL, receipt_ref TEXT NOT NULL, "
            "binding_digest TEXT NOT NULL, exclude_from_product_stats INTEGER NOT NULL, "
            "status TEXT NOT NULL, payload_digest TEXT NOT NULL, report_sha256 TEXT NOT NULL, "
            "complete INTEGER NOT NULL)"
        )
        db.execute(
            "CREATE TABLE attempts("
            "project TEXT NOT NULL, revision TEXT NOT NULL, "
            "run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE, "
            "case_id TEXT NOT NULL, env TEXT NOT NULL, attempt INTEGER NOT NULL, "
            "file_path TEXT NOT NULL, suite TEXT NOT NULL, name TEXT NOT NULL, "
            "param_token TEXT NOT NULL, outcome TEXT NOT NULL, duration_ms INTEGER, "
            "ordinal INTEGER NOT NULL, error_kind TEXT NOT NULL, payload_digest TEXT NOT NULL, "
            "PRIMARY KEY(project, revision, run_id, case_id, env, attempt))"
        )
        db.execute("CREATE INDEX idx_attempts_case ON attempts(case_id, env, revision)")
        db.execute(
            "CREATE TABLE file_outcomes("
            "run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE, "
            "file_path TEXT NOT NULL, status TEXT NOT NULL, duration_ms INTEGER, "
            "junit_sha256 TEXT NOT NULL, PRIMARY KEY(run_id, file_path))"
        )
        db.execute(
            "CREATE TABLE feedback("
            "run_id TEXT NOT NULL, target_type TEXT NOT NULL, target_id TEXT NOT NULL, "
            "label TEXT NOT NULL, recorded_at TEXT NOT NULL, "
            "PRIMARY KEY(run_id, target_type, target_id))"
        )
        db.execute(
            "CREATE TABLE trace_links("
            "project TEXT NOT NULL, manual_case_id TEXT NOT NULL, case_id TEXT NOT NULL, "
            "requirement_id TEXT NOT NULL, revision TEXT NOT NULL, "
            "PRIMARY KEY(project, manual_case_id, case_id, requirement_id))"
        )
        db.execute(f"PRAGMA user_version={SCHEMA_USER_VERSION}")
    elif version != SCHEMA_USER_VERSION:
        raise ValueError(f"Unsupported QA history schema version: {version}")
    # Additive v9.4.0 M16 table keeping SCHEMA_USER_VERSION = 1.
    db.execute(
        "CREATE TABLE IF NOT EXISTS business_trace_edges("
        "edge_id TEXT PRIMARY KEY, project TEXT NOT NULL, requirement_id TEXT NOT NULL, "
        "role TEXT NOT NULL, case_id TEXT NOT NULL, build_id TEXT NOT NULL, env TEXT NOT NULL, "
        "revision TEXT NOT NULL, edge_kind TEXT NOT NULL, outcome TEXT NOT NULL, "
        "retest_of TEXT NOT NULL DEFAULT '', provenance TEXT NOT NULL, grant_id TEXT NOT NULL DEFAULT '')"
    )


def _extract_run_fields(report: dict[str, Any], run_id: str, report_sha256: str) -> dict[str, Any]:
    schema = report.get("schema")
    if schema not in (1, 2):
        raise ValueError(f"Unsupported report schema: {schema}")
    started_ns = int(report["started_ns"])
    started_utc = str(report.get("started_utc") or datetime.fromtimestamp(started_ns / 1e9, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    status = str(report["status"])
    results = report.get("results") or []
    complete = status in ("passed", "failed") and all(row.get("status") in ("passed", "failed") for row in results)
    payload_digest = str(report.get("payload_digest") or report_sha256)
    return {
        "run_id": run_id,
        "project": str(report.get("project") or ""),
        "schema_ver": int(schema),
        "started_ns": started_ns,
        "started_utc": started_utc,
        "env": str(report.get("env") or "legacy"),
        "revision": str(report.get("revision") or "unknown"),
        "producer": str(report.get("producer") or "local"),
        "trust": str(report.get("trust") or "local"),
        "phase": str(report.get("phase") or "run"),
        "purpose": str(report.get("purpose") or "verification"),
        "receipt_ref": str(report.get("receipt_ref") or ""),
        "binding_digest": str(report.get("binding_digest") or ""),
        "exclude_from_product_stats": 1 if report.get("exclude_from_product_stats") else 0,
        "status": status,
        "payload_digest": payload_digest,
        "report_sha256": report_sha256,
        "complete": 1 if complete else 0,
    }


def _store_feedback_rows(
    db: sqlite3.Connection,
    run_id: str,
    target_type: str,
    mapping: dict[str, str] | None,
) -> None:
    if not mapping:
        return
    now = _utc_now()
    for target_id, label in mapping.items():
        if label not in _LABELS:
            raise ValueError(f"Invalid feedback label: {label}")
        existing = db.execute(
            "SELECT label FROM feedback WHERE run_id=? AND target_type=? AND target_id=?",
            (run_id, target_type, target_id),
        ).fetchone()
        if existing:
            if existing["label"] != label:
                raise ValueError("Conflicting feedback label")
            continue
        db.execute(
            "INSERT INTO feedback(run_id, target_type, target_id, label, recorded_at) VALUES(?,?,?,?,?)",
            (run_id, target_type, target_id, label, now),
        )


def ingest_report(
    db: sqlite3.Connection,
    report: dict[str, Any],
    run_id: str,
    report_sha256: str,
    *,
    feedback_map: dict[str, str] | None = None,
    case_feedback_map: dict[str, str] | None = None,
) -> HistoryBatch:
    """Idempotently ingest one verified schema 1 or schema 2 report into SQLite."""
    meta = _extract_run_fields(report, run_id, report_sha256)
    prior = db.execute("SELECT payload_digest, report_sha256, schema_ver, complete FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if prior is not None:
        if prior["payload_digest"] != meta["payload_digest"] or prior["report_sha256"] != meta["report_sha256"]:
            raise ValueError(f"Conflicting replay payload for run {run_id}")
        _store_feedback_rows(db, run_id, "file", feedback_map)
        _store_feedback_rows(db, run_id, "case", case_feedback_map)
        return HistoryBatch(run_id=run_id, schema=int(prior["schema_ver"]), digest=str(prior["payload_digest"]), complete=bool(prior["complete"]))

    db.execute(
        "INSERT INTO runs VALUES("
        ":run_id,:project,:schema_ver,:started_ns,:started_utc,:env,:revision,"
        ":producer,:trust,:phase,:purpose,:receipt_ref,:binding_digest,"
        ":exclude_from_product_stats,:status,:payload_digest,:report_sha256,:complete)",
        meta,
    )
    for row in report.get("results") or []:
        file_path = str(row["path"])
        db.execute(
            "INSERT INTO file_outcomes(run_id, file_path, status, duration_ms, junit_sha256) VALUES(?,?,?,?,?)",
            (run_id, file_path, str(row["status"]), row.get("duration_ms"), str(row.get("junit_sha256") or "")),
        )
        for att in row.get("attempts") or []:
            att_outcome = str(att["outcome"])
            if att_outcome not in _VALID_OUTCOMES:
                raise ValueError(f"Invalid attempt outcome: {att_outcome}")
            att_digest = _digest_obj(att)
            key = (meta["project"], meta["revision"], run_id, str(att["case_id"]), meta["env"], int(att["attempt"]))
            existing_att = db.execute(
                "SELECT payload_digest FROM attempts "
                "WHERE project=? AND revision=? AND run_id=? AND case_id=? AND env=? AND attempt=?",
                key,
            ).fetchone()
            if existing_att is not None:
                if existing_att["payload_digest"] != att_digest:
                    raise ValueError(f"Conflicting replay attempt for case {att['case_id']}")
                continue
            db.execute(
                "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    meta["project"],
                    meta["revision"],
                    run_id,
                    str(att["case_id"]),
                    meta["env"],
                    int(att["attempt"]),
                    file_path,
                    sanitize_display_name(str(att.get("suite") or ""), kind="suite"),
                    sanitize_display_name(str(att.get("name") or ""), kind="case"),
                    str(att.get("param_token") or ""),
                    att_outcome,
                    att.get("duration_ms"),
                    int(att.get("ordinal") or 0),
                    str(att.get("error_kind") or ""),
                    att_digest,
                ),
            )
    _store_feedback_rows(db, run_id, "file", feedback_map)
    _store_feedback_rows(db, run_id, "case", case_feedback_map)
    return HistoryBatch(run_id=run_id, schema=meta["schema_ver"], digest=meta["payload_digest"], complete=bool(meta["complete"]))


def record_run(root: Path, report: dict[str, Any], run_id: str, report_sha256: str) -> HistoryBatch:
    """Persist one verified report into the project SQLite history index."""
    db_path = index_path(root)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    project_id = str(report.get("project") or canonical_project_id(root))
    with closing(_connect(db_path)) as db, db:
        init_db(db, project_id)
        return ingest_report(db, report, run_id, report_sha256)


def record_feedback(root: Path, run_id: str, target_type: str, target_id: str, label: str) -> None:
    """Project one feedback label into the index if it already exists."""
    db_path = index_path(root)
    if not db_path.is_file():
        return
    with closing(_connect(db_path)) as db, db:
        _store_feedback_rows(db, run_id, target_type, {target_id: label})


def store_trace_links_db(db: sqlite3.Connection, links: list[dict[str, str]]) -> int:
    """Idempotently store reviewed manual-to-automation trace links in the shared DB."""
    inserted = 0
    for link in links:
        key = (link["project"], link["manual_case_id"], link["case_id"], link["requirement_id"])
        existing = db.execute(
            "SELECT revision FROM trace_links WHERE project=? AND manual_case_id=? AND case_id=? AND requirement_id=?",
            key,
        ).fetchone()
        if existing is not None:
            continue
        db.execute("INSERT INTO trace_links VALUES(?,?,?,?,?)", (*key, link["revision"]))
        inserted += 1
    return inserted


def query_trace_links_db(
    db: sqlite3.Connection,
    *,
    project: str | None = None,
    manual_case_id: str | None = None,
    case_id: str | None = None,
    requirement_id: str | None = None,
) -> list[dict[str, str]]:
    """Query trace links bidirectionally from the shared SQLite index using static SQL."""
    rows = db.execute(
        "SELECT project, manual_case_id, case_id, requirement_id, revision "
        "FROM trace_links "
        "WHERE (? IS NULL OR project = ?) "
        "AND (? IS NULL OR manual_case_id = ?) "
        "AND (? IS NULL OR case_id = ?) "
        "AND (? IS NULL OR requirement_id = ?) "
        "ORDER BY project, requirement_id, manual_case_id, case_id",
        (project, project, manual_case_id, manual_case_id, case_id, case_id, requirement_id, requirement_id),
    ).fetchall()
    cols = ("project", "manual_case_id", "case_id", "requirement_id", "revision")
    return [dict(zip(cols, row)) for row in rows]


def _normalize_business_edge(raw: Any) -> dict[str, str]:
    data = asdict(raw) if is_dataclass(raw) and not isinstance(raw, type) else dict(raw)
    project = str(data.get("project") or "").strip()
    provenance = str(data.get("provenance") or "").strip()
    if not project:
        raise ValueError("project is required for business trace edge")
    if not provenance:
        raise ValueError("provenance is required for business trace edge")
    norm = {
        "project": project,
        "requirement_id": str(data.get("requirement_id") or "").strip() or "unknown",
        "role": str(data.get("role") or "").strip() or "unknown",
        "case_id": str(data.get("case_id") or "").strip() or "unknown",
        "build_id": str(data.get("build_id") or "").strip() or "unknown",
        "env": str(data.get("env") or "").strip() or "unknown",
        "revision": str(data.get("revision") or "").strip() or "unknown",
        "edge_kind": str(data.get("edge_kind") or "").strip() or "trace",
        "outcome": str(data.get("outcome") or "").strip() or "unknown",
        "retest_of": str(data.get("retest_of") or "").strip(),
        "provenance": provenance,
        "grant_id": str(data.get("grant_id") or "").strip(),
    }
    norm["edge_id"] = str(data.get("edge_id") or "").strip() or build_business_edge_id(
        project=norm["project"],
        requirement_id=norm["requirement_id"],
        role=norm["role"],
        case_id=norm["case_id"],
        build_id=norm["build_id"],
        env=norm["env"],
        revision=norm["revision"],
        edge_kind=norm["edge_kind"],
        outcome=norm["outcome"],
        retest_of=norm["retest_of"],
    )
    return norm


def store_business_trace_edges_db(db: sqlite3.Connection, edges: list[Any]) -> int:
    """Idempotently store project-scoped business trace edges preserving explicit unknown fields."""
    inserted = 0
    for raw in edges:
        edge = _normalize_business_edge(raw)
        cur = db.execute(
            "INSERT OR IGNORE INTO business_trace_edges("
            "edge_id, project, requirement_id, role, case_id, build_id, env, revision, "
            "edge_kind, outcome, retest_of, provenance, grant_id"
            ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                edge["edge_id"], edge["project"], edge["requirement_id"], edge["role"],
                edge["case_id"], edge["build_id"], edge["env"], edge["revision"],
                edge["edge_kind"], edge["outcome"], edge["retest_of"], edge["provenance"],
                edge["grant_id"],
            ),
        )
        inserted += cur.rowcount
    return inserted


def query_business_trace_edges_db(
    db: sqlite3.Connection,
    *,
    project: str,
    requirement_id: str | None = None,
    role: str | None = None,
    case_id: str | None = None,
    build_id: str | None = None,
    env: str | None = None,
    active_grants: frozenset[str] | None = None,
) -> list[dict[str, str]]:
    """Query business trace edges strictly scoped to one project and active grants."""
    clean_project = str(project or "").strip()
    if not clean_project:
        raise ValueError("project is required to query business trace edges")
    rows = db.execute(
        "SELECT edge_id, project, requirement_id, role, case_id, build_id, env, revision, "
        "edge_kind, outcome, retest_of, provenance, grant_id "
        "FROM business_trace_edges "
        "WHERE project = ? "
        "AND (? IS NULL OR requirement_id = ?) "
        "AND (? IS NULL OR role = ?) "
        "AND (? IS NULL OR case_id = ?) "
        "AND (? IS NULL OR build_id = ?) "
        "AND (? IS NULL OR env = ?) "
        "ORDER BY edge_id ASC",
        (
            clean_project,
            requirement_id, requirement_id,
            role, role,
            case_id, case_id,
            build_id, build_id,
            env, env,
        ),
    ).fetchall()
    cols = (
        "edge_id", "project", "requirement_id", "role", "case_id", "build_id",
        "env", "revision", "edge_kind", "outcome", "retest_of", "provenance", "grant_id",
    )
    out: list[dict[str, str]] = []
    for row in rows:
        item = dict(zip(cols, row))
        if active_grants is not None and item["grant_id"] and item["grant_id"] not in active_grants:
            continue
        out.append(item)
    return out


def rebuild_business_trace_projection(root: Path, approved_edges: list[Any]) -> dict[str, Any]:
    """Persist sorted approved business trace edges and rebuild the disposable SQLite projection."""
    resolved = Path(root).resolve()
    normed = sorted(
        (_normalize_business_edge(e) for e in approved_edges),
        key=lambda item: item["edge_id"],
    )
    dedup: dict[str, dict[str, str]] = {}
    for edge in normed:
        dedup.setdefault(edge["edge_id"], edge)
    ordered = [dedup[k] for k in sorted(dedup)]
    target = resolved / _BUSINESS_TRACE_REL
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        tmp = Path(staging) / "business_trace.json"
        tmp.write_text(json.dumps(ordered, sort_keys=True, ensure_ascii=True, indent=2), encoding="utf-8")
        os.replace(tmp, target)
    rebuild_receipt = rebuild_index(resolved)
    return {"edges": len(ordered), "edge_ids": [e["edge_id"] for e in ordered], "rebuild": rebuild_receipt}


def _verify_report_file(path: Path, run_id: str) -> tuple[dict[str, Any], str]:
    if not path.is_file() or path.is_symlink() or path.stat().st_size > _MAX_REPORT:
        raise ValueError("Missing or oversized QA report")
    raw = path.read_bytes()
    sha256 = hashlib.sha256(raw).hexdigest()
    if run_id.split("-")[1] != sha256[:20]:
        raise ValueError("QA report integrity check failed")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("schema") not in (1, 2):
        raise ValueError("Invalid QA report schema")
    if str(data.get("started_ns")) != run_id.split("-")[0]:
        raise ValueError("Mismatched report timestamp")
    results = data.get("results")
    if not isinstance(results, list) or not results:
        raise ValueError("Invalid QA report results")
    return data, sha256


def _read_label_if_valid(lbl_path: Path) -> str | None:
    if not lbl_path.is_file() or lbl_path.is_symlink() or lbl_path.stat().st_size > 32:
        return None
    val = lbl_path.read_text(encoding="utf-8")
    return val if val in _LABELS else None


def _read_feedback_maps(store_dir: Path, run_id: str, data: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    file_fb: dict[str, str] = {}
    case_fb: dict[str, str] = {}
    for row in data.get("results") or []:
        path_name = row.get("path")
        if isinstance(path_name, str):
            digest = hashlib.sha256(path_name.encode("utf-8")).hexdigest()[:20]
            val = _read_label_if_valid(store_dir / f"{run_id}-{digest}.label")
            if val is not None:
                file_fb[path_name] = val
        for att in row.get("attempts") or []:
            cid = att.get("case_id")
            if not isinstance(cid, str):
                continue
            cdigest = hashlib.sha256(cid.encode("utf-8")).hexdigest()[:20]
            cval = _read_label_if_valid(store_dir / f"{run_id}-case-{cdigest}.label")
            if cval is not None:
                case_fb[cid] = cval
    return file_fb, case_fb


def _apply_ledger_to_feedback_maps(
    root: Path,
    run_id: str,
    data: dict[str, Any],
    file_fb: dict[str, str],
    case_fb: dict[str, str],
) -> None:
    if data.get("schema") != 2:
        return
    from tools.orchestration import qa_diagnosis

    ledger = qa_diagnosis.load_triage_ledger(root, run_id)
    if not ledger:
        return
    cluster_cases = {
        str(c.get("cluster_id") or ""): list(c.get("case_ids") or ())
        for c in qa_diagnosis._build_diagnoses_for_report(data)
    }
    def _assign(target_map: dict[str, str], target_key: str, mapped_val: str | None) -> None:
        if mapped_val:
            target_map[target_key] = mapped_val
        else:
            target_map.pop(target_key, None)

    project = str(data.get("project") or "") or None
    for eff in qa_diagnosis.resolve_effective_ledger_heads(ledger, project=project, revision=str(data.get("revision") or "")):
        mapped = qa_diagnosis._TO_LEGACY_LABEL.get(eff.label) if eff.accepted else None
        if eff.target_type == "cluster":
            for cid in cluster_cases.get(eff.target_id, ()):
                _assign(case_fb, cid, mapped)
        elif eff.target_type == "case":
            _assign(case_fb, eff.target_id, mapped)
        elif eff.target_type == "file":
            _assign(file_fb, eff.target_id, mapped)


def _ingest_report_path(db: sqlite3.Connection, store_dir: Path, path: Path) -> HistoryBatch:
    run_id = path.stem
    data, sha256 = _verify_report_file(path, run_id)
    file_fb, case_fb = _read_feedback_maps(store_dir, run_id, data)
    _apply_ledger_to_feedback_maps(store_dir.parents[2], run_id, data, file_fb, case_fb)
    return ingest_report(db, data, run_id, sha256, feedback_map=file_fb, case_feedback_map=case_fb)


def _restore_trace_file(db: sqlite3.Connection, resolved: Path, rejected: list[str]) -> None:
    trace_file = resolved / _TRACE_FILE_REL
    if trace_file.is_file() and not trace_file.is_symlink():
        try:
            trace_data = json.loads(trace_file.read_text(encoding="utf-8"))
            if isinstance(trace_data, list):
                store_trace_links_db(db, trace_data)
        except (OSError, ValueError, KeyError, TypeError):
            rejected.append("trace_links.json")
    business_file = resolved / _BUSINESS_TRACE_REL
    if business_file.is_file() and not business_file.is_symlink():
        try:
            business_data = json.loads(business_file.read_text(encoding="utf-8"))
            if isinstance(business_data, list):
                store_business_trace_edges_db(db, business_data)
        except (OSError, ValueError, KeyError, TypeError):
            rejected.append("business_trace.json")


def rebuild_index(root: Path) -> dict[str, Any]:
    """Reconstruct history.sqlite3 atomically from verified JSON reports, labels and trace links."""
    resolved = Path(root).resolve()
    store_dir = resolved / _STORE_REL
    project_id = canonical_project_id(resolved)
    rejected: list[str] = []
    runs_indexed = 0
    schema1_runs = 0
    schema2_runs = 0
    store_dir.mkdir(parents=True, exist_ok=True)
    db_path = index_path(resolved)

    with tempfile.TemporaryDirectory(dir=store_dir) as staging:
        tmp_db = Path(staging) / "history.sqlite3"
        with closing(_connect(tmp_db)) as db, db:
            init_db(db, project_id)
            for path in sorted(store_dir.glob("*.json")):
                if not _RUN_RE.fullmatch(path.stem):
                    continue
                try:
                    batch = _ingest_report_path(db, store_dir, path)
                except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
                    rejected.append(path.stem)
                    continue
                runs_indexed += 1
                if batch.schema == 1:
                    schema1_runs += 1
                else:
                    schema2_runs += 1
            _restore_trace_file(db, resolved, rejected)
        os.replace(tmp_db, db_path)
    return {
        "runs_indexed": runs_indexed,
        "schema1_runs": schema1_runs,
        "schema2_runs": schema2_runs,
        "rejected": rejected,
    }


def _scan_reports_readonly(
    resolved: Path,
    *,
    case_id: str | None = None,
    env: str | None = None,
    revision: str | None = None,
    trust: str | None = None,
    include_excluded: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    store_dir = resolved / _STORE_REL
    if not store_dir.is_dir():
        return [], []
    runs: list[dict[str, Any]] = []
    attempts: list[dict[str, Any]] = []
    for path in sorted(store_dir.glob("*.json")):
        run_id = path.stem
        if not _RUN_RE.fullmatch(run_id):
            continue
        try:
            data, sha256 = _verify_report_file(path, run_id)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        meta = _extract_run_fields(data, run_id, sha256)
        if not include_excluded and meta["exclude_from_product_stats"]:
            continue
        if env is not None and meta["env"] != env:
            continue
        if revision is not None and meta["revision"] != revision:
            continue
        if trust is not None and meta["trust"] != trust:
            continue
        runs.append(meta)
        for row in data.get("results") or []:
            for att in row.get("attempts") or []:
                if case_id is not None and att.get("case_id") != case_id:
                    continue
                attempts.append({
                    "project": meta["project"],
                    "revision": meta["revision"],
                    "run_id": run_id,
                    "started_ns": meta["started_ns"],
                    "started_utc": meta["started_utc"],
                    "env": meta["env"],
                    "trust": meta["trust"],
                    "producer": meta["producer"],
                    "phase": meta["phase"],
                    "exclude_from_product_stats": bool(meta["exclude_from_product_stats"]),
                    "file_path": str(row["path"]),
                    "case_id": str(att["case_id"]),
                    "suite": sanitize_display_name(str(att.get("suite") or ""), kind="suite"),
                    "name": sanitize_display_name(str(att.get("name") or ""), kind="case"),
                    "param_token": str(att.get("param_token") or ""),
                    "attempt": int(att["attempt"]),
                    "outcome": str(att["outcome"]),
                    "duration_ms": att.get("duration_ms"),
                    "ordinal": int(att.get("ordinal") or 0),
                    "error_kind": str(att.get("error_kind") or ""),
                })
    runs.sort(key=lambda r: (r["started_ns"], r["run_id"]), reverse=True)
    attempts.sort(key=lambda a: (a["started_ns"], a["run_id"], a["attempt"], a["ordinal"]))
    return runs, attempts


def load_attempts(
    root: Path,
    *,
    case_id: str | None = None,
    env: str | None = None,
    revision: str | None = None,
    trust: str | None = None,
    include_excluded: bool = False,
) -> list[dict[str, Any]]:
    """Read normalized attempt observations without creating any files."""
    resolved = Path(root).resolve()
    db_path = index_path(resolved)
    if not db_path.is_file():
        _, rows = _scan_reports_readonly(
            resolved,
            case_id=case_id,
            env=env,
            revision=revision,
            trust=trust,
            include_excluded=include_excluded,
        )
        return rows
    inc_flag = 1 if include_excluded else 0
    sql = (
        "SELECT a.project, a.revision, a.run_id, r.started_ns, r.started_utc, a.env, r.trust, "
        "r.producer, r.phase, r.exclude_from_product_stats, a.file_path, a.case_id, a.suite, "
        "a.name, a.param_token, a.attempt, a.outcome, a.duration_ms, a.ordinal, a.error_kind "
        "FROM attempts a JOIN runs r ON r.run_id = a.run_id "
        "WHERE (? = 1 OR r.exclude_from_product_stats = 0) "
        "AND (? IS NULL OR a.case_id = ?) "
        "AND (? IS NULL OR a.env = ?) "
        "AND (? IS NULL OR a.revision = ?) "
        "AND (? IS NULL OR r.trust = ?) "
        "ORDER BY r.started_ns, a.run_id, a.attempt, a.ordinal"
    )
    params = (inc_flag, case_id, case_id, env, env, revision, revision, trust, trust)
    try:
        with closing(_connect(db_path)) as db:
            return [
                {
                    **dict(row),
                    "suite": sanitize_display_name(str(row["suite"] or ""), kind="suite"),
                    "name": sanitize_display_name(str(row["name"] or ""), kind="case"),
                    "exclude_from_product_stats": bool(row["exclude_from_product_stats"]),
                }
                for row in db.execute(sql, params).fetchall()
            ]
    except sqlite3.Error:
        _, rows = _scan_reports_readonly(
            resolved,
            case_id=case_id,
            env=env,
            revision=revision,
            trust=trust,
            include_excluded=include_excluded,
        )
        return rows


def list_runs(
    root: Path,
    *,
    limit: int = 50,
    env: str | None = None,
    trust: str | None = None,
    include_excluded: bool = False,
) -> list[dict[str, Any]]:
    """Read indexed or verified report run summaries without creating any files."""
    if limit <= 0:
        raise ValueError("limit must be a positive integer")
    resolved = Path(root).resolve()
    db_path = index_path(resolved)
    if not db_path.is_file():
        runs, _ = _scan_reports_readonly(
            resolved, env=env, trust=trust, include_excluded=include_excluded
        )
        return runs[:limit]
    inc_flag = 1 if include_excluded else 0
    params = (inc_flag, env, env, trust, trust, limit)
    try:
        with closing(_connect(db_path)) as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM runs "
                    "WHERE (? = 1 OR exclude_from_product_stats = 0) "
                    "AND (? IS NULL OR env = ?) "
                    "AND (? IS NULL OR trust = ?) "
                    "ORDER BY started_ns DESC, run_id DESC LIMIT ?",
                    params,
                ).fetchall()
            ]
    except sqlite3.Error:
        runs, _ = _scan_reports_readonly(
            resolved, env=env, trust=trust, include_excluded=include_excluded
        )
        return runs[:limit]


def query_stability_observations(
    root: Path,
    *,
    case_id: str | None = None,
    env: str | None = None,
    revision: str | None = None,
    trust: str | None = None,
    include_excluded: bool = False,
) -> list[dict[str, Any]]:
    """Return read-only ordered attempt observations for stability evaluation."""
    return load_attempts(
        root,
        case_id=case_id,
        env=env,
        revision=revision,
        trust=trust,
        include_excluded=include_excluded,
    )
