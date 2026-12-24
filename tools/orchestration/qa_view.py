# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Read-only quality projections, team queries, and redacted drill-down views."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import threading
import time
from typing import Any, Mapping

from tools.orchestration.qa_service import (
    FORBIDDEN_PAYLOAD_KEYS,
    SharedEvidenceService,
    sign_request,
)
from tools.orchestration.qa_shards import label

SUPPORTED_QUERY_VERSIONS = frozenset({"v1"})
VALID_STATUS_FILTERS = frozenset({"passed", "failed", "skipped", "blocked"})
MAX_PAGE_SIZE = 500
_LOCAL_QA_REL = ".synapse/runtime/qa"
_SYNC_STATE_REL = ".synapse/runtime/qa/sync/state.json"
_SYNC_REPLICA_REL = ".synapse/runtime/qa/sync/replica.jsonl"
_RUN_FILE_RE = re.compile(r"^[0-9]{19}-[a-f0-9]{20}\.json$")
_DEFAULT_STATUS_COUNTS = {"passed": 0, "failed": 0, "skipped": 0, "blocked": 0}


@dataclass(frozen=True)
class QualityQuery:
    """Versioned read-only filter and pagination parameters for team queries."""

    project: str
    build: str | None = None
    branch: str | None = None
    engine: str | None = None
    since_utc: str | None = None
    until_utc: str | None = None
    status: str | None = None
    case_id: str | None = None
    page: int = 1
    page_size: int = 50
    query_version: str = "v1"


@dataclass(frozen=True)
class QualityView:
    """Immutable reconciled quality projection for one authorized project scope."""

    project: str
    watermark: str
    incomplete: int
    stale: bool
    query_version: str = "v1"
    total_runs: int = 0
    total_cases: int = 0
    status_counts: dict[str, int] = field(default_factory=lambda: dict(_DEFAULT_STATUS_COUNTS))
    total_duration_ms: int = 0
    missing_timing_samples: int = 0
    unknown_counts: dict[str, int] = field(default_factory=dict)
    last_sync_utc: str | None = None
    last_sync_age_ms: int | None = None
    runs: tuple[dict[str, Any], ...] = ()
    case_timelines: tuple[dict[str, Any], ...] = ()
    failure_clusters: tuple[dict[str, Any], ...] = ()
    duration_trends: tuple[dict[str, Any], ...] = ()
    risk_calibration: dict[str, Any] = field(default_factory=dict)
    flaky_denominators: dict[str, Any] = field(default_factory=dict)
    repair_outcomes: dict[str, Any] = field(default_factory=dict)
    release_readiness: dict[str, Any] = field(default_factory=dict)
    issue_references: tuple[dict[str, Any], ...] = ()
    pagination: dict[str, int] = field(default_factory=dict)
    incident_coverage: dict[str, Any] = field(default_factory=dict)


def _parse_utc(value: str | None) -> float | None:
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _validate_query(query: QualityQuery) -> None:
    if query.query_version not in SUPPORTED_QUERY_VERSIONS:
        raise ValueError(f"Unsupported query_version: {query.query_version}")
    if type(query.page) is not int or query.page < 1:
        raise ValueError("page must be an integer >= 1")
    if type(query.page_size) is not int or not 1 <= query.page_size <= MAX_PAGE_SIZE:
        raise ValueError(f"page_size must be between 1 and {MAX_PAGE_SIZE}")
    if query.status is not None and query.status not in VALID_STATUS_FILTERS:
        raise ValueError(f"Unsupported status filter: {query.status}")
    if query.since_utc is not None and _parse_utc(query.since_utc) is None:
        raise ValueError("Invalid since_utc timestamp")
    if query.until_utc is not None and _parse_utc(query.until_utc) is None:
        raise ValueError("Invalid until_utc timestamp")


def _redact(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return {
            str(k): _redact(v)
            for k, v in obj.items()
            if str(k).lower() not in FORBIDDEN_PAYLOAD_KEYS
        }
    if isinstance(obj, list):
        return [_redact(item) for item in obj]
    return obj


def _normalize_status(value: Any) -> str:
    text = str(value or "blocked").strip().lower()
    return text if text in VALID_STATUS_FILTERS else "blocked"


def _clean_duration(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)) and value >= 0 and value == value and value != float("inf"):
        return int(value)
    return None


def _is_unfiltered(query: QualityQuery) -> bool:
    return (
        query.build is None
        and query.branch is None
        and query.engine is None
        and query.since_utc is None
        and query.until_utc is None
        and query.status is None
        and query.case_id is None
    )


def _resolve_triage(
    triage_events: list[dict[str, Any]],
    tomb_set: set[str],
) -> tuple[dict[str, dict[str, Any]], int]:
    active = [ev["payload"] for ev in triage_events if str(ev["event_id"]) not in tomb_set]
    superseded = {str(p["supersedes"]) for p in active if p.get("supersedes")}
    by_target: dict[str, list[dict[str, Any]]] = {}
    for payload in active:
        target_key = f"{payload.get('run_id', '')}:{payload.get('target_type', '')}:{payload.get('target_id', '')}"
        by_target.setdefault(target_key, []).append(payload)
    resolved: dict[str, dict[str, Any]] = {}
    conflicts = 0
    for target_key in sorted(by_target):
        heads = [p for p in by_target[target_key] if str(p.get("triage_id", "")) not in superseded]
        if not heads:
            continue
        labels = sorted({str(p.get("label", "unknown")) for p in heads})
        issues = sorted({str(p["issue_key"]) for p in heads if p.get("issue_key")})
        has_conflict = len(labels) > 1
        conflicts += int(has_conflict)
        resolved[target_key] = {
            "effective_label": "unknown" if has_conflict else labels[0],
            "conflict": has_conflict,
            "heads": sorted(str(p.get("triage_id", "")) for p in heads),
            "labels": labels,
            "issue_keys": issues,
        }
    return resolved, conflicts


def _extract_event_buckets(
    events: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]], set[str], str | None]:
    unique: dict[str, dict[str, Any]] = {}
    for ev in events:
        eid = str(ev["event_id"])
        if eid not in unique:
            unique[eid] = ev
        elif unique[eid]["payload_digest"] != ev["payload_digest"]:
            raise ValueError(f"Digest conflict for event '{eid}'")
    ordered = sorted(unique.values(), key=lambda e: (str(e["event_id"]), str(e["payload_digest"])))
    tomb_set = {
        str(e["payload"]["target_event_id"])
        for e in ordered
        if e.get("kind") == "tombstone" and e.get("payload", {}).get("target_event_id")
    }
    runs: dict[str, dict[str, Any]] = {}
    triage_events: list[dict[str, Any]] = []
    repairs: dict[str, dict[str, Any]] = {}
    last_utc: str | None = None
    last_ts = -1.0
    for ev in ordered:
        eid = str(ev["event_id"])
        rec_utc = ev.get("recorded_utc")
        rec_ts = _parse_utc(rec_utc)
        if rec_ts is not None and rec_ts > last_ts:
            last_ts = rec_ts
            last_utc = str(rec_utc)
        if eid in tomb_set:
            continue
        kind = ev.get("kind")
        payload = ev.get("payload") or {}
        if kind == "run_summary":
            rid = str(payload.get("run_id", eid))
            runs[rid] = _redact(payload)
            continue
        if kind == "triage_feedback":
            triage_events.append(ev)
            continue
        if kind == "repair_outcome":
            repairs[eid] = _redact(payload)
    return runs, triage_events, repairs, tomb_set, last_utc


def _build_run_record(run_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    raw_cases = payload.get("cases")
    cases: list[Any] = raw_cases if isinstance(raw_cases, list) else []
    normalized_cases: list[dict[str, Any]] = []
    for raw in cases:
        if not isinstance(raw, Mapping):
            continue
        dur = _clean_duration(raw.get("duration_ms"))
        normalized_cases.append(
            {
                "case_id": str(raw.get("case_id", "")),
                "name": str(raw.get("name", "")),
                "status": _normalize_status(raw.get("status")),
                "duration_ms": dur,
                "category": raw.get("category"),
                "cluster_id": raw.get("cluster_id"),
                "flakiness_state": raw.get("flakiness_state"),
                "risk_score": raw.get("risk_score"),
                "issue_key": raw.get("issue_key"),
                "decision": raw.get("decision"),
                "evidence": _redact(raw.get("evidence")) if raw.get("evidence") is not None else None,
            }
        )
    return {
        "run_id": run_id,
        "build": str(payload.get("build", "")),
        "branch": str(payload.get("branch", "")),
        "engine": str(payload.get("engine", "")),
        "env": str(payload.get("env", "")),
        "revision": str(payload.get("revision", "")),
        "recorded_utc": str(payload.get("recorded_utc", "")),
        "cases": normalized_cases,
    }


def _compute_repair_outcomes(repairs: Mapping[str, dict[str, Any]]) -> dict[str, int]:
    verified = 0
    rejected = 0
    pending = 0
    for payload in repairs.values():
        status = str(payload.get("status", "")).lower()
        if status == "verified" or payload.get("verified") is True:
            verified += 1
        elif status == "rejected" or payload.get("verified") is False:
            rejected += 1
        else:
            pending += 1
    return {
        "verified": verified,
        "rejected": rejected,
        "pending": pending,
        "total": verified + rejected + pending,
    }


def _compute_staleness(last_sync_utc: str | None, max_staleness_s: int, now: float | None) -> tuple[bool, int | None]:
    last_ts = _parse_utc(last_sync_utc)
    if last_ts is None:
        return True, None
    current = time.time() if now is None else now
    age_ms = max(0, int((current - last_ts) * 1000))
    return age_ms > max_staleness_s * 1000, age_ms


def _case_matches(case: dict[str, Any], run: dict[str, Any], query: QualityQuery, since_ts: float | None, until_ts: float | None) -> bool:
    if query.build is not None and run["build"] != query.build:
        return False
    if query.branch is not None and run["branch"] != query.branch:
        return False
    if query.engine is not None and run["engine"] != query.engine:
        return False
    if query.status is not None and case["status"] != query.status:
        return False
    if query.case_id is not None and case["case_id"] != query.case_id:
        return False
    if since_ts is not None or until_ts is not None:
        rec_ts = _parse_utc(run["recorded_utc"])
        if rec_ts is None:
            return False
        if since_ts is not None and rec_ts < since_ts:
            return False
        if until_ts is not None and rec_ts > until_ts:
            return False
    return True


def _update_case_aggregates(
    case: dict[str, Any],
    run: dict[str, Any],
    status_counts: dict[str, int],
    clusters: dict[str, dict[str, Any]],
    timelines: dict[str, list[dict[str, Any]]],
    flaky_stats: dict[str, int],
    risk_stats: dict[str, int],
    issue_refs: dict[str, dict[str, Any]],
    unknown_counts: dict[str, int],
) -> tuple[int, int]:
    status = case["status"]
    status_counts[status] += 1
    dur = case["duration_ms"]
    dur_add = dur if dur is not None else 0
    missing_add = 1 if dur is None else 0
    if case["category"] == "unknown":
        unknown_counts["category_unknown"] += 1
    if case["cluster_id"]:
        cid = str(case["cluster_id"])
        entry = clusters.setdefault(cid, {"cluster_id": cid, "count": 0, "category": case["category"] or "unknown", "run_ids": set()})
        entry["count"] += 1
        entry["run_ids"].add(run["run_id"])
    fstate = case["flakiness_state"]
    if fstate == "insufficient":
        flaky_stats["insufficient_cases"] += 1
    elif fstate is not None:
        flaky_stats["eligible_cases"] += 1
        if fstate == "suspected_flaky":
            flaky_stats["flaky_count"] += 1
    rscore = case["risk_score"]
    if isinstance(rscore, (int, float)) and not isinstance(rscore, bool):
        risk_stats["denominator"] += 1
        if status == "failed" and rscore >= 0.5:
            risk_stats["numerator"] += 1
    if case["issue_key"]:
        ik = str(case["issue_key"])
        issue_refs.setdefault(ik, {"issue_key": ik, "run_id": run["run_id"], "case_id": case["case_id"], "decision": case["decision"]})
    timelines.setdefault(case["case_id"], []).append(
        {
            "run_id": run["run_id"],
            "build": run["build"],
            "status": status,
            "duration_ms": dur,
            "recorded_utc": run["recorded_utc"],
        }
    )
    return dur_add, missing_add


def _finalize_readiness(
    triage: dict[str, dict[str, Any]],
    status_counts: dict[str, int],
    unknown_counts: dict[str, int],
    incomplete: int,
    stale: bool,
) -> dict[str, Any]:
    has_product_failure = any(
        entry["effective_label"] == "product" for entry in triage.values()
    ) and status_counts["failed"] > 0
    if has_product_failure:
        state = "DENY"
    elif (
        status_counts["failed"] > 0
        or status_counts["blocked"] > 0
        or incomplete > 0
        or stale
        or unknown_counts["category_unknown"] > 0
    ):
        state = "HOLD"
    else:
        state = "READY"
    return {"state": state, "failed": status_counts["failed"], "blocked": status_counts["blocked"]}


def _summarize_matched_runs(
    runs: dict[str, dict[str, Any]],
    query: QualityQuery,
    since_ts: float | None,
    until_ts: float | None,
) -> dict[str, Any]:
    status_counts = dict(_DEFAULT_STATUS_COUNTS)
    unknown_counts = {"category_unknown": 0, "timing_missing": 0}
    flaky_stats = {"flaky_count": 0, "eligible_cases": 0, "insufficient_cases": 0}
    risk_stats = {"numerator": 0, "denominator": 0}
    clusters: dict[str, dict[str, Any]] = {}
    timelines: dict[str, list[dict[str, Any]]] = {}
    issue_refs: dict[str, dict[str, Any]] = {}
    duration_trends: list[dict[str, Any]] = []
    matched_runs: list[dict[str, Any]] = []
    matched_run_ids: set[str] = set()
    matched_builds: set[str] = set()
    matched_case_ids: set[str] = set()
    matched_failed_case_ids: set[str] = set()
    total_duration_ms = 0
    missing_timing = 0
    total_cases = 0
    for rid in sorted(runs):
        run = runs[rid]
        matched_cases = [c for c in run["cases"] if _case_matches(c, run, query, since_ts, until_ts)]
        if not matched_cases:
            continue
        matched_run_ids.add(rid)
        if run["build"]:
            matched_builds.add(run["build"])
        run_dur = 0
        run_missing = 0
        run_failed = 0
        for case in matched_cases:
            matched_case_ids.add(case["case_id"])
            if case["status"] == "failed":
                matched_failed_case_ids.add(case["case_id"])
            d_add, m_add = _update_case_aggregates(
                case, run, status_counts, clusters, timelines, flaky_stats, risk_stats, issue_refs, unknown_counts,
            )
            run_dur += d_add
            run_missing += m_add
            run_failed += int(case["status"] == "failed")
        total_duration_ms += run_dur
        missing_timing += run_missing
        total_cases += len(matched_cases)
        duration_trends.append({
            "run_id": rid, "build": run["build"], "recorded_utc": run["recorded_utc"],
            "duration_ms": run_dur, "missing_samples": run_missing, "case_count": len(matched_cases),
        })
        matched_runs.append({
            "run_id": rid, "build": run["build"], "branch": run["branch"], "engine": run["engine"],
            "env": run["env"], "revision": run["revision"], "recorded_utc": run["recorded_utc"],
            "case_count": len(matched_cases), "failed_count": run_failed, "duration_ms": run_dur,
        })
    unknown_counts["timing_missing"] = missing_timing
    return {
        "status_counts": status_counts, "unknown_counts": unknown_counts, "flaky_stats": flaky_stats,
        "risk_stats": risk_stats, "clusters": clusters, "timelines": timelines, "issue_refs": issue_refs,
        "duration_trends": duration_trends, "matched_runs": matched_runs,
        "matched_run_ids": matched_run_ids, "matched_builds": matched_builds,
        "matched_case_ids": matched_case_ids, "matched_failed_case_ids": matched_failed_case_ids,
        "total_duration_ms": total_duration_ms, "missing_timing": missing_timing, "total_cases": total_cases,
    }


def _filter_triage(
    triage: dict[str, dict[str, Any]],
    query: QualityQuery,
    matched_run_ids: set[str],
    matched_case_ids: set[str],
) -> dict[str, dict[str, Any]]:
    if _is_unfiltered(query):
        return triage
    scoped: dict[str, dict[str, Any]] = {}
    check_case = query.case_id is not None or query.status is not None
    for tkey, entry in triage.items():
        parts = tkey.split(":", 2)
        run_id = parts[0] if parts else ""
        if run_id not in matched_run_ids:
            continue
        if check_case and len(parts) == 3 and parts[1] == "case" and parts[2] not in matched_case_ids:
            continue
        scoped[tkey] = entry
    return scoped


def _filter_repairs(
    repairs: dict[str, dict[str, Any]],
    query: QualityQuery,
    matched_run_ids: set[str],
    matched_builds: set[str],
    matched_case_ids: set[str],
    matched_failed_case_ids: set[str],
) -> dict[str, dict[str, Any]]:
    if _is_unfiltered(query):
        return repairs
    if not matched_run_ids:
        return {}
    run_scoped = any(
        val is not None
        for val in (query.build, query.branch, query.engine, query.since_utc, query.until_utc)
    )
    scoped: dict[str, dict[str, Any]] = {}
    for eid, payload in repairs.items():
        r_build = str(payload.get("build") or "").strip()
        r_run = str(payload.get("run_id") or "").strip()
        r_case = str(payload.get("case_id") or "").strip()
        if r_build:
            expected = query.build if query.build is not None else None
            if (expected is not None and r_build != expected) or (expected is None and r_build not in matched_builds):
                continue
        if r_run and r_run not in matched_run_ids:
            continue
        check_case = (not (r_build or r_run)) or query.case_id is not None or query.status is not None
        if r_case and check_case and r_case not in matched_case_ids:
            continue
        if run_scoped and not r_build and not r_run and r_case not in matched_failed_case_ids:
            continue
        scoped[eid] = payload
    return scoped


def _project_runs(
    project: str,
    watermark: str,
    runs: dict[str, dict[str, Any]],
    triage: dict[str, dict[str, Any]],
    repairs: dict[str, dict[str, Any]],
    incomplete: int,
    last_sync_utc: str | None,
    query: QualityQuery,
    *,
    max_staleness_s: int = 300,
    now: float | None = None,
    incident_coverage: dict[str, Any] | None = None,
) -> QualityView:
    agg = _summarize_matched_runs(runs, query, _parse_utc(query.since_utc), _parse_utc(query.until_utc))
    scoped_triage = _filter_triage(triage, query, agg["matched_run_ids"], agg["matched_case_ids"])
    scoped_repairs = _filter_repairs(
        repairs, query, agg["matched_run_ids"], agg["matched_builds"],
        agg["matched_case_ids"], agg["matched_failed_case_ids"],
    )
    issue_refs = agg["issue_refs"]
    for entry in scoped_triage.values():
        for ik in entry.get("issue_keys", ()):
            issue_refs.setdefault(ik, {"issue_key": ik, "run_id": "", "case_id": "", "decision": entry["effective_label"]})
    repair_outcomes = _compute_repair_outcomes(scoped_repairs)
    stale, age_ms = _compute_staleness(last_sync_utc, max_staleness_s, now)
    readiness = _finalize_readiness(scoped_triage, agg["status_counts"], agg["unknown_counts"], incomplete, stale)
    matched_runs = agg["matched_runs"]
    total_runs = len(matched_runs)
    start = (query.page - 1) * query.page_size
    end = start + query.page_size
    cluster_rows = tuple(
        {"cluster_id": cid, "count": info["count"], "category": info["category"], "run_ids": sorted(info["run_ids"])}
        for cid, info in sorted(agg["clusters"].items())
    )
    sorted_timelines = sorted(agg["timelines"].items())
    timeline_rows = tuple({"case_id": cid, "history": rows} for cid, rows in sorted_timelines[start:end])
    return QualityView(
        project=project, watermark=watermark, incomplete=incomplete, stale=stale, query_version=query.query_version,
        total_runs=total_runs, total_cases=agg["total_cases"], status_counts=agg["status_counts"],
        total_duration_ms=agg["total_duration_ms"], missing_timing_samples=agg["missing_timing"],
        unknown_counts=agg["unknown_counts"], last_sync_utc=last_sync_utc, last_sync_age_ms=age_ms,
        runs=tuple(matched_runs[start:end]), case_timelines=timeline_rows, failure_clusters=cluster_rows,
        duration_trends=tuple(agg["duration_trends"]), risk_calibration=agg["risk_stats"],
        flaky_denominators=agg["flaky_stats"], repair_outcomes=repair_outcomes, release_readiness=readiness,
        issue_references=tuple(issue_refs[k] for k in sorted(issue_refs)),
        pagination={
            "page": query.page, "page_size": query.page_size,
            "total_runs": total_runs, "total_timelines": len(sorted_timelines),
        },
        incident_coverage=dict(incident_coverage or {}),
    )


class _ProjectSnapshot:
    __slots__ = ("watermark", "events", "runs", "triage", "repairs", "last_sync_utc", "overview")

    def __init__(self, watermark: int, events: list[dict[str, Any]], runs: dict[str, dict[str, Any]],
                 triage: dict[str, dict[str, Any]], repairs: dict[str, dict[str, Any]],
                 last_sync_utc: str | None, overview: QualityView) -> None:
        self.watermark = watermark
        self.events = events
        self.runs = runs
        self.triage = triage
        self.repairs = repairs
        self.last_sync_utc = last_sync_utc
        self.overview = overview


class QualityIndex:
    """Thread-safe incremental read-only cache indexed per project."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._projects: dict[str, _ProjectSnapshot] = {}

    def sync_project(
        self,
        service: SharedEvidenceService,
        *,
        project: str,
        principal: str,
        key_id: str,
        key: bytes,
    ) -> _ProjectSnapshot:
        wm_sig = sign_request(key, "GET", f"/v1/projects/{project}/watermark", b"")
        wm = service.watermark(project, principal=principal, key_id=key_id, signature=wm_sig)
        with self._lock:
            snap = self._projects.get(project)
            if snap is not None and snap.watermark == wm:
                return snap
            cursor = snap.watermark if snap is not None and wm > snap.watermark else 0
            events = list(snap.events) if cursor > 0 and snap is not None else []
            while cursor < wm:
                req_path = f"/v1/projects/{project}/events?cursor={cursor}&limit=5000"
                pull_sig = sign_request(key, "GET", req_path, b"")
                batch = service.pull(
                    project, principal=principal, key_id=key_id, signature=pull_sig, cursor=cursor, limit=5000,
                )
                fetched = batch.get("events") or []
                if not fetched:
                    break
                events.extend(fetched)
                next_cursor = int(batch.get("next_cursor", cursor))
                if next_cursor <= cursor:
                    break
                cursor = next_cursor
            raw_runs, triage_events, repairs, tomb_set, last_utc = _extract_event_buckets(events)
            runs = {rid: _build_run_record(rid, payload) for rid, payload in raw_runs.items()}
            triage, _ = _resolve_triage(triage_events, tomb_set)
            overview = _project_runs(
                project, str(wm), runs, triage, repairs, 0, last_utc, QualityQuery(project=project),
            )
            new_snap = _ProjectSnapshot(wm, events, runs, triage, repairs, last_utc, overview)
            self._projects[project] = new_snap
            return new_snap


def _with_freshness(view: QualityView, max_staleness_s: int, now: float | None) -> QualityView:
    stale, age_ms = _compute_staleness(view.last_sync_utc, max_staleness_s, now)
    state = view.release_readiness.get("state", "HOLD")
    if state == "READY" and stale:
        readiness = {**view.release_readiness, "state": "HOLD"}
    else:
        readiness = dict(view.release_readiness)
    return QualityView(
        project=view.project,
        watermark=view.watermark,
        incomplete=view.incomplete,
        stale=stale,
        query_version=view.query_version,
        total_runs=view.total_runs,
        total_cases=view.total_cases,
        status_counts=dict(view.status_counts),
        total_duration_ms=view.total_duration_ms,
        missing_timing_samples=view.missing_timing_samples,
        unknown_counts=dict(view.unknown_counts),
        last_sync_utc=view.last_sync_utc,
        last_sync_age_ms=age_ms,
        runs=view.runs,
        case_timelines=view.case_timelines,
        failure_clusters=view.failure_clusters,
        duration_trends=view.duration_trends,
        risk_calibration=dict(view.risk_calibration),
        flaky_denominators=dict(view.flaky_denominators),
        repair_outcomes=dict(view.repair_outcomes),
        release_readiness=readiness,
        issue_references=view.issue_references,
        pagination=dict(view.pagination),
        incident_coverage=dict(view.incident_coverage),
    )


def build_service_quality_view(
    service: SharedEvidenceService,
    *,
    project: str,
    principal: str,
    key_id: str,
    key: bytes,
    query: QualityQuery | None = None,
    max_staleness_s: int = 300,
    now: float | None = None,
    index: QualityIndex | None = None,
) -> QualityView:
    """Build an authorized read-only QualityView backed by SharedEvidenceService."""
    label(project)
    eff_query = query or QualityQuery(project=project)
    _validate_query(eff_query)
    if eff_query.project != project:
        raise ValueError("Query project must match requested project scope")
    active_index = index if index is not None else QualityIndex()
    snap = active_index.sync_project(service, project=project, principal=principal, key_id=key_id, key=key)
    if _is_unfiltered(eff_query) and eff_query.page == 1 and eff_query.page_size == 50:
        return _with_freshness(snap.overview, max_staleness_s, now)
    return _project_runs(
        project, str(snap.watermark), snap.runs, snap.triage, snap.repairs, 0, snap.last_sync_utc,
        eff_query, max_staleness_s=max_staleness_s, now=now,
    )


def _load_local_reports(qa_dir: Path) -> tuple[dict[str, dict[str, Any]], int, str, str | None]:
    runs: dict[str, dict[str, Any]] = {}
    incomplete = 0
    project_name = "local"
    latest_ts = -1.0
    latest_utc: str | None = None
    if not qa_dir.is_dir():
        return runs, incomplete, project_name, latest_utc
    for path in sorted(qa_dir.iterdir()):
        if not path.is_file() or not _RUN_FILE_RE.fullmatch(path.name):
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("results"), list):
                incomplete += 1
                continue
        except (OSError, ValueError, TypeError):
            incomplete += 1
            continue
        if data.get("project"):
            project_name = str(data["project"])
        mtime = path.stat().st_mtime
        rec_utc = datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if mtime > latest_ts:
            latest_ts = mtime
            latest_utc = rec_utc
        cases: list[dict[str, Any]] = []
        for row in data["results"]:
            if not isinstance(row, Mapping):
                incomplete += 1
                continue
            eng = str(row.get("engine") or data.get("engine") or "pytest")
            for case in row.get("cases") or []:
                if isinstance(case, Mapping):
                    cases.append({**case, "engine": eng})
        run_id = path.stem
        runs[run_id] = _build_run_record(
            run_id,
            {
                "build": data.get("revision", ""),
                "branch": data.get("branch", ""),
                "engine": data.get("engine", "pytest"),
                "env": data.get("env", ""),
                "revision": data.get("revision", ""),
                "recorded_utc": rec_utc,
                "cases": cases,
            },
        )
    return runs, incomplete, project_name, latest_utc


def _load_local_state(
    root: Path,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]], int, str, str, str | None]:
    resolved = Path(root).resolve()
    runs, incomplete, detected_project, last_utc = _load_local_reports(resolved / _LOCAL_QA_REL)
    replica_path = resolved / _SYNC_REPLICA_REL
    state_path = resolved / _SYNC_STATE_REL
    triage: dict[str, dict[str, Any]] = {}
    repairs: dict[str, dict[str, Any]] = {}
    watermark = str(len(runs))
    if replica_path.is_file():
        try:
            events = [json.loads(line) for line in replica_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            raw_runs, triage_events, repairs, tomb_set, rep_utc = _extract_event_buckets(events)
            for rid, payload in raw_runs.items():
                runs[rid] = _build_run_record(rid, payload)
            triage, _ = _resolve_triage(triage_events, tomb_set)
            if rep_utc is not None:
                last_utc = rep_utc
        except (OSError, ValueError, TypeError, KeyError):
            incomplete += 1
    if state_path.is_file():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            if "cursor" in state:
                watermark = str(state["cursor"])
        except (OSError, ValueError, TypeError):
            incomplete += 1
    return runs, triage, repairs, incomplete, detected_project, watermark, last_utc


def _run_detail_from_maps(
    project: str, watermark: str, run_id: str,
    runs: dict[str, dict[str, Any]], triage: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    run = runs.get(run_id)
    if run is None:
        raise KeyError(f"Unknown run '{run_id}' in project '{project}'")
    cases_out = [{**case, "triage": triage.get(f"{run_id}:case:{case['case_id']}")} for case in run["cases"]]
    return {
        "project": project, "watermark": watermark, "run_id": run_id,
        "build": run["build"], "branch": run["branch"], "engine": run["engine"],
        "env": run["env"], "revision": run["revision"], "recorded_utc": run["recorded_utc"],
        "cases": cases_out,
    }


def _case_detail_from_maps(
    project: str, watermark: str, case_id: str,
    runs: dict[str, dict[str, Any]], triage: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    timeline: list[dict[str, Any]] = []
    issue_keys: set[str] = set()
    decisions: list[str] = []
    effective_triage: dict[str, Any] | None = None
    for rid in sorted(runs):
        run = runs[rid]
        for case in run["cases"]:
            if case["case_id"] != case_id:
                continue
            tr = triage.get(f"{rid}:case:{case_id}")
            if tr is not None:
                effective_triage = tr
                issue_keys.update(tr.get("issue_keys", ()))
            if case["issue_key"]:
                issue_keys.add(str(case["issue_key"]))
            if case["decision"]:
                decisions.append(str(case["decision"]))
            timeline.append({
                "run_id": rid, "build": run["build"], "branch": run["branch"],
                "engine": run["engine"], "status": case["status"], "duration_ms": case["duration_ms"],
                "recorded_utc": run["recorded_utc"], "evidence": case["evidence"], "triage": tr,
            })
    if not timeline:
        raise KeyError(f"Unknown case '{case_id}' in project '{project}'")
    return {
        "project": project, "watermark": watermark, "case_id": case_id,
        "timeline": timeline, "triage": effective_triage,
        "issue_keys": sorted(issue_keys), "decisions": decisions,
    }


def build_local_quality_view(
    root: Path,
    *,
    project: str | None = None,
    query: QualityQuery | None = None,
    max_staleness_s: int = 300,
    now: float | None = None,
) -> QualityView:
    """Read local QA evidence offline without creating any files under .synapse/."""
    resolved = Path(root).resolve()
    runs, triage, repairs, incomplete, detected_project, watermark, last_utc = _load_local_state(resolved)
    eff_project = project or detected_project
    eff_query = query or QualityQuery(project=eff_project)
    _validate_query(eff_query)
    import importlib

    try:
        prop_mod = importlib.import_module(".".join(("tools", "orchestration", "qa_proposal")))
        inc_cov = prop_mod.incident_coverage_status(resolved, project=eff_project)
    except ModuleNotFoundError:
        inc_cov = None
    return _project_runs(
        eff_project, watermark, runs, triage, repairs, incomplete, last_utc,
        eff_query, max_staleness_s=max_staleness_s, now=now, incident_coverage=inc_cov,
    )


def drilldown_local_run(root: Path, *, project: str, run_id: str) -> dict[str, Any]:
    """Return redacted local run detail or raise KeyError when absent."""
    runs, triage, _repairs, _incomplete, _detected, watermark, _last_utc = _load_local_state(root)
    return _run_detail_from_maps(project, watermark, run_id, runs, triage)


def drilldown_local_case(root: Path, *, project: str, case_id: str) -> dict[str, Any]:
    """Return redacted local case timeline or raise KeyError when absent."""
    runs, triage, _repairs, _incomplete, _detected, watermark, _last_utc = _load_local_state(root)
    return _case_detail_from_maps(project, watermark, case_id, runs, triage)


def drilldown_run(
    service: SharedEvidenceService,
    *,
    project: str,
    run_id: str,
    principal: str,
    key_id: str,
    key: bytes,
    index: QualityIndex | None = None,
) -> dict[str, Any]:
    """Return authorized redacted run detail linked to cases and triage."""
    label(project)
    active_index = index if index is not None else QualityIndex()
    snap = active_index.sync_project(service, project=project, principal=principal, key_id=key_id, key=key)
    return _run_detail_from_maps(project, str(snap.watermark), run_id, snap.runs, snap.triage)


def drilldown_case(
    service: SharedEvidenceService,
    *,
    project: str,
    case_id: str,
    principal: str,
    key_id: str,
    key: bytes,
    index: QualityIndex | None = None,
) -> dict[str, Any]:
    """Return authorized redacted case timeline, triage, issue keys and decisions."""
    label(project)
    active_index = index if index is not None else QualityIndex()
    snap = active_index.sync_project(service, project=project, principal=principal, key_id=key_id, key=key)
    return _case_detail_from_maps(project, str(snap.watermark), case_id, snap.runs, snap.triage)
