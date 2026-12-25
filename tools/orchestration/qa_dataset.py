# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Chronological, build-grouped, leakage-free training dataset builder for QA ranking."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from typing import Any

from tools.orchestration import qa_diagnosis, qa_history
from tools.orchestration.qa_case import canonical_project_id

FEATURE_SCHEMA_VERSION = "v1"
FEATURE_NAMES: tuple[str, ...] = (
    "impacted",
    "prior_fail_rate",
    "prior_flake_rate",
    "recency_decay",
    "prior_duration_log",
    "prior_defect_rate",
    "prior_support_log",
)
TRUSTED_SOURCES: frozenset[str] = frozenset({"local", "trusted_ci"})
_RECENCY_HALF_LIFE_DAYS = 14.0
_DAY_NS = 86400 * 1_000_000_000
_VALID_LABELS = frozenset({"defect", "flaky", "environment", "product", "automation", "data", "unknown"})
_DEFECT_LABELS = frozenset({"defect", "product"})
_NON_DEFECT_LABELS = frozenset({"flaky", "environment", "automation", "data"})
_UNBOUND_REVISIONS = frozenset({"", "unknown", "unbound", "untracked"})
_LABEL_WEIGHT = {"defect": 100.0, "product": 100.0, "flaky": 20.0, "environment": 10.0}
_STATE_WEIGHT = {"failed": 40.0, "blocked": 15.0}


@dataclass(frozen=True)
class TrainingWindow:
    """Immutable metadata and canonical digest for a chronological training snapshot."""

    cutoff: str
    samples: int
    positives: int
    digest: str


@dataclass(frozen=True)
class DatasetSample:
    """Single comparable first-attempt row with causal pre-execution features."""

    project: str
    run_id: str
    revision: str
    env: str
    case_id: str
    file_path: str
    started_ns: int
    started_utc: str
    trust: str
    features: dict[str, float]
    label: int | None
    label_source: str
    adjudicated_at_ns: int | None
    duration_ms: int | None
    rules_score: float
    label_history: tuple[tuple[int, int, str], ...] = ()


@dataclass(frozen=True)
class DatasetSnapshot:
    """Leakage-free labeled and unlabeled sample partitions bounded by cutoff."""

    window: TrainingWindow
    project: str
    feature_schema: str
    labeled: tuple[DatasetSample, ...]
    unlabeled: tuple[DatasetSample, ...]
    rejected_untrusted: int
    excluded_future_labels: int
    builds: tuple[str, ...]


@dataclass(frozen=True)
class ReconciledLabels:
    """Effective reconciled feedback snapshot overriding stale sidecars with ledger decisions."""

    revision: str
    snapshot_id: str
    accepted: bool
    case_labels: dict[tuple[str, str], tuple[str, int]]
    file_labels: dict[tuple[str, str], tuple[str, int]]
    suppressed_cases: frozenset[tuple[str, str]]
    suppressed_files: frozenset[tuple[str, str]]
    source_digest: str


@dataclass(frozen=True)
class ForwardWindows:
    """Typed wrapper certifying revision-disjoint, provenance-verified forward splits."""

    revision: str
    split_digest: str
    accepted: bool
    splits: tuple["ForwardWindowSplit", ...]
    reason: str = ""


@dataclass(frozen=True)
class ForwardWindowSplit:
    """Build-grouped forward-only train/validation split."""

    window_index: int
    train: tuple[DatasetSample, ...]
    val: tuple[DatasetSample, ...]
    train_builds: tuple[str, ...]
    val_builds: tuple[str, ...]
    val_positives: int
    train_end_ns: int = 0
    verifiable: bool = True


def parse_utc_ns(ts: str) -> int:
    """Parse an ISO-8601 UTC timestamp string into nanoseconds since epoch."""
    if not isinstance(ts, str) or not ts.strip():
        raise ValueError("Timestamp must be a non-empty ISO-8601 string")
    raw = ts.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid ISO-8601 UTC timestamp: {ts!r}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(round(dt.timestamp() * 1_000_000_000))


def _ns_to_utc(ns: int) -> str:
    return datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _scan_label_files_readonly(resolved: Path) -> list[dict[str, Any]]:
    store = resolved / ".synapse/runtime/qa"
    if not store.is_dir():
        return []
    records: list[dict[str, Any]] = []
    runs, attempts = qa_history._scan_reports_readonly(resolved, include_excluded=True)
    run_ts = {r["run_id"]: str(r["started_utc"]) for r in runs}
    seen: set[tuple[str, str, str]] = set()
    for att in attempts:
        run_id = str(att["run_id"])
        recorded_at = run_ts.get(run_id, _ns_to_utc(int(att["started_ns"])))
        cid = str(att["case_id"])
        case_hash = hashlib.sha256(cid.encode("utf-8")).hexdigest()[:20]
        cfile = store / f"{run_id}-case-{case_hash}.label"
        if cfile.is_file() and cfile.stat().st_size <= 32:
            val = cfile.read_text(encoding="utf-8").strip()
            key = (run_id, "case", cid)
            if val in _VALID_LABELS and key not in seen:
                seen.add(key)
                records.append({"run_id": run_id, "target_type": "case", "target_id": cid, "label": val, "recorded_at": recorded_at})
        fpath = str(att["file_path"])
        file_hash = hashlib.sha256(fpath.encode("utf-8")).hexdigest()[:20]
        ffile = store / f"{run_id}-{file_hash}.label"
        if ffile.is_file() and ffile.stat().st_size <= 32:
            val = ffile.read_text(encoding="utf-8").strip()
            key = (run_id, "file", fpath)
            if val in _VALID_LABELS and key not in seen:
                seen.add(key)
                records.append({"run_id": run_id, "target_type": "file", "target_id": fpath, "label": val, "recorded_at": recorded_at})
    return records


def load_feedback_records(root: Path) -> list[dict[str, Any]]:
    """Read feedback records from SQLite or sidecar .label files without writing."""
    resolved = Path(root).resolve()
    db_path = qa_history.index_path(resolved)
    if not db_path.is_file():
        return _scan_label_files_readonly(resolved)
    try:
        with closing(sqlite3.connect(str(db_path), timeout=5.0)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT run_id, target_type, target_id, label, recorded_at FROM feedback"
            ).fetchall()
            return [dict(row) for row in rows]
    except sqlite3.Error:
        return _scan_label_files_readonly(resolved)


def _load_cluster_cases_for_runs(resolved: Path) -> dict[tuple[str, str], list[str]]:
    store = resolved / ".synapse/runtime/qa"
    mapping: dict[tuple[str, str], list[str]] = {}
    if not store.is_dir():
        return mapping
    for path in sorted(store.glob("*.json")):
        run_id = path.stem
        if not qa_history._RUN_RE.fullmatch(run_id):
            continue
        try:
            data, _ = qa_history._verify_report_file(path, run_id)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if data.get("schema") != 2:
            continue
        for clu in qa_diagnosis._build_diagnoses_for_report(data):
            cid_list = [str(c) for c in (clu.get("case_ids") or ()) if c]
            mapping[(run_id, str(clu.get("cluster_id") or ""))] = cid_list
    return mapping


def _apply_ledger_decision(
    eff: qa_diagnosis.EffectiveTriage,
    cluster_cases: dict[tuple[str, str], list[str]],
    case_labels: dict[tuple[str, str], tuple[str, int]],
    file_labels: dict[tuple[str, str], tuple[str, int]],
    suppressed_cases: set[tuple[str, str]],
    suppressed_files: set[tuple[str, str]],
    *,
    cutoff_ns: int | None,
) -> None:
    if not eff.target_id or not eff.run_id:
        return
    rec_ns = parse_utc_ns(str(eff.entry.get("recorded_at") or "")) if (eff.entry and eff.entry.get("recorded_at")) else (cutoff_ns or 0)
    if eff.accepted and eff.label in _VALID_LABELS and eff.label != "unknown":
        if eff.target_type == "cluster":
            for cid in cluster_cases.get((eff.run_id, eff.target_id), ()):
                case_labels[(eff.run_id, cid)] = (eff.label, rec_ns)
                suppressed_cases.discard((eff.run_id, cid))
        elif eff.target_type == "case":
            case_labels[(eff.run_id, eff.target_id)] = (eff.label, rec_ns)
            suppressed_cases.discard((eff.run_id, eff.target_id))
        elif eff.target_type == "file":
            file_labels[(eff.run_id, eff.target_id)] = (eff.label, rec_ns)
            suppressed_files.discard((eff.run_id, eff.target_id))
        return
    # Unknown or conflicted decision suppresses stale sidecars for that target
    if eff.target_type == "cluster":
        for cid in cluster_cases.get((eff.run_id, eff.target_id), ()):
            case_labels.pop((eff.run_id, cid), None)
            suppressed_cases.add((eff.run_id, cid))
    elif eff.target_type == "case":
        case_labels.pop((eff.run_id, eff.target_id), None)
        suppressed_cases.add((eff.run_id, eff.target_id))
    elif eff.target_type == "file":
        file_labels.pop((eff.run_id, eff.target_id), None)
        suppressed_files.add((eff.run_id, eff.target_id))


def _reconcile_from_loaded(
    base_records: list[dict[str, Any]],
    ledger: list[dict[str, Any]],
    cluster_cases: dict[tuple[str, str], list[str]],
    *,
    project: str,
    cutoff_ns: int | None = None,
    revision: str = "",
) -> ReconciledLabels:
    case_labels, file_labels = _index_feedback(base_records)
    suppressed_cases: set[tuple[str, str]] = set()
    suppressed_files: set[tuple[str, str]] = set()
    if ledger:
        heads = qa_diagnosis.resolve_effective_ledger_heads(
            ledger,
            project=project,
            as_of_ns=cutoff_ns,
            revision=revision,
        )
        for eff in heads:
            _apply_ledger_decision(
                eff, cluster_cases, case_labels, file_labels, suppressed_cases, suppressed_files, cutoff_ns=cutoff_ns
            )
    digest_payload = {
        "project": project,
        "cases": sorted([r, c, lbl, ns] for (r, c), (lbl, ns) in case_labels.items()),
        "files": sorted([r, f, lbl, ns] for (r, f), (lbl, ns) in file_labels.items()),
        "sup_cases": sorted(suppressed_cases),
        "sup_files": sorted(suppressed_files),
        "ledger_len": len(ledger),
    }
    source_digest = hashlib.sha256(
        json.dumps(digest_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    return ReconciledLabels(
        revision=revision,
        snapshot_id=f"lbl-{source_digest[:16]}",
        accepted=True,
        case_labels=case_labels,
        file_labels=file_labels,
        suppressed_cases=frozenset(suppressed_cases),
        suppressed_files=frozenset(suppressed_files),
        source_digest=source_digest,
    )


def reconcile_effective_labels(
    root: Path,
    *,
    cutoff_ns: int | None = None,
    revision: str = "",
) -> ReconciledLabels:
    """Reconcile SQLite/sidecar labels with effective triage ledger decisions."""
    resolved = Path(root).resolve()
    project = canonical_project_id(resolved)
    base_records = load_feedback_records(resolved)
    ledger = qa_diagnosis.load_triage_ledger(resolved)
    cluster_cases = _load_cluster_cases_for_runs(resolved) if ledger else {}
    return _reconcile_from_loaded(
        base_records, ledger, cluster_cases, project=project, cutoff_ns=cutoff_ns, revision=revision
    )


def _is_human_reviewed(rec: dict[str, Any]) -> bool:
    return str(rec.get("source_kind") or "") == "human_reviewed" or bool(str(rec.get("reviewer") or "").strip())


def _is_expired_record(rec: dict[str, Any], now_ns: int | None) -> bool:
    if now_ns is None:
        return False
    exp = str(rec.get("valid_until_utc") or rec.get("expires_utc") or "").strip()
    return bool(exp and parse_utc_ns(exp) <= now_ns)


def _resolve_feedback_group(key: tuple[str, str, str], items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    human = [r for r in items if _is_human_reviewed(r)]
    top = human if human else items
    labels = {str(r.get("label") or r.get("rule") or "") for r in top}
    if len(labels) > 1:
        conflict = {
            "project": key[0],
            "subject_key": key[1],
            "role": key[2],
            "event_ids": sorted(str(r.get("event_id") or "") for r in top),
            "labels": sorted(labels),
        }
        return [], conflict
    winner = max(top, key=lambda r: str(r.get("recorded_utc") or ""))
    return [winner], None


def prioritize_reviewed_feedback(
    records: list[dict[str, Any]],
    *,
    project: str | None = None,
    now_ns: int | None = None,
) -> dict[str, Any]:
    """Prefer human-reviewed feedback over generated hints, excluding withdrawn/expired items."""
    scoped = [r for r in records if project is None or str(r.get("project") or "") == project]
    withdrawn_ids = {
        str(r.get("target_event_id") or "")
        for r in scoped
        if str(r.get("kind") or "") in ("tombstone", "feedback_withdrawn") and r.get("target_event_id")
    }
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    excluded_count = 0
    for rec in scoped:
        if str(rec.get("kind") or "") in ("tombstone", "feedback_withdrawn"):
            continue
        eid = str(rec.get("event_id") or "")
        if eid in withdrawn_ids or rec.get("withdrawn") is True or rec.get("revoked") is True:
            excluded_count += 1
            continue
        if _is_expired_record(rec, now_ns):
            excluded_count += 1
            continue
        key = (str(rec.get("project") or ""), str(rec.get("subject_key") or ""), str(rec.get("role") or ""))
        groups.setdefault(key, []).append(rec)
    effective: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    for key in sorted(groups):
        winners, conflict = _resolve_feedback_group(key, groups[key])
        effective.extend(winners)
        if conflict is not None:
            conflicts.append(conflict)
    return {"effective": effective, "conflicts": conflicts, "excluded_count": excluded_count}


def _build_ledger_checkpoints(
    base_records: list[dict[str, Any]],
    ledger: list[dict[str, Any]],
    cluster_cases: dict[tuple[str, str], list[str]],
    *,
    project: str,
    eff_cutoff_ns: int,
) -> tuple[list[int], dict[int, ReconciledLabels]]:
    if not ledger:
        return [], {}
    ts_set: set[int] = set()
    for item in ledger:
        parsed = qa_diagnosis._parse_iso_ns(item.get("recorded_at"))
        if parsed is not None and parsed <= eff_cutoff_ns:
            ts_set.add(parsed)
    ts_list = sorted(ts_set)
    by_ts = {
        ts: _reconcile_from_loaded(base_records, ledger, cluster_cases, project=project, cutoff_ns=ts)
        for ts in ts_list
    }
    return ts_list, by_ts


def _sample_label_history(
    outcome: str,
    run_id: str,
    case_id: str,
    file_path: str,
    ts_list: list[int],
    by_ts: dict[int, ReconciledLabels],
) -> tuple[tuple[int, int, str], ...]:
    if outcome == "passed" or not ts_list:
        return ()
    checkpoints: list[tuple[int, int, str]] = []
    for ts in ts_list:
        rec = by_ts[ts]
        lbl, src, adj_ns, _ = _resolve_attempt_label(
            outcome, run_id, case_id, file_path,
            rec.case_labels, rec.file_labels, ts,
            suppressed_cases=rec.suppressed_cases,
            suppressed_files=rec.suppressed_files,
        )
        if lbl is not None and adj_ns is not None:
            item = (adj_ns, lbl, src)
            if not checkpoints or checkpoints[-1] != item:
                checkpoints.append(item)
    return tuple(checkpoints)


def _project_history_as_of(
    entries: list[dict[str, Any]],
    as_of_rec: ReconciledLabels | None,
    as_of_ns: int,
) -> list[dict[str, Any]]:
    if as_of_rec is None:
        return entries
    projected: list[dict[str, Any]] = []
    for item in entries:
        rid = str(item.get("run_id") or "")
        cid = str(item.get("case_id") or "")
        fp = str(item.get("file_path") or "")
        sup_case = (rid, cid) in as_of_rec.suppressed_cases
        fb_pair = None if sup_case else (
            as_of_rec.case_labels.get((rid, cid))
            or (None if (rid, fp) in as_of_rec.suppressed_files else as_of_rec.file_labels.get((rid, fp)))
        )
        fb_valid = fb_pair is not None and fb_pair[1] <= as_of_ns
        projected.append({
            **item,
            "label": fb_pair[0] if (fb_valid and fb_pair is not None) else "",
            "adj_ns": fb_pair[1] if (fb_valid and fb_pair is not None) else None,
        })
    return projected


def _index_feedback(
    records: list[dict[str, Any]],
) -> tuple[dict[tuple[str, str], tuple[str, int]], dict[tuple[str, str], tuple[str, int]]]:
    case_fb: dict[tuple[str, str], tuple[str, int]] = {}
    file_fb: dict[tuple[str, str], tuple[str, int]] = {}
    for rec in records:
        label = str(rec.get("label") or "")
        if label not in _VALID_LABELS:
            continue
        try:
            rec_ns = parse_utc_ns(str(rec.get("recorded_at") or ""))
        except ValueError:
            continue
        key = (str(rec.get("run_id") or ""), str(rec.get("target_id") or ""))
        if rec.get("target_type") == "case":
            case_fb[key] = (label, rec_ns)
        elif rec.get("target_type") == "file":
            file_fb[key] = (label, rec_ns)
    return case_fb, file_fb


def _compute_causal_features(
    history: list[dict[str, Any]],
    *,
    cur_ns: int,
    impacted: float = 0.0,
) -> tuple[dict[str, float], float]:
    n = len(history)
    if n == 0:
        features = {name: 0.0 for name in FEATURE_NAMES}
        features["impacted"] = impacted
        return features, 50.0 * impacted
    fails = sum(1 for h in history if h["outcome"] == "failed")
    prior_flips = 0
    for idx in range(1, n):
        if history[idx]["outcome"] != history[idx - 1]["outcome"]:
            prior_flips += 1
    defects = sum(
        1 for h in history
        if h["label"] in _DEFECT_LABELS and h["adj_ns"] is not None and h["adj_ns"] < cur_ns
    )
    durs = [int(h["duration_ms"]) for h in history if isinstance(h["duration_ms"], (int, float)) and not isinstance(h["duration_ms"], bool) and h["duration_ms"] >= 0]
    mean_dur = (sum(durs) / len(durs)) if durs else 0.0
    last = history[-1]
    age_days = max(0.0, (cur_ns - int(last["started_ns"])) / _DAY_NS)
    recency = math.exp(-math.log(2.0) * age_days / _RECENCY_HALF_LIFE_DAYS)
    features = {
        "impacted": impacted,
        "prior_fail_rate": round(fails / n, 6),
        "prior_flake_rate": round(prior_flips / max(1, n - 1), 6) if n > 1 else 0.0,
        "recency_decay": round(recency, 6),
        "prior_duration_log": round(math.log1p(mean_dur), 6) if durs else 0.0,
        "prior_defect_rate": round(defects / n, 6),
        "prior_support_log": round(math.log1p(n), 6),
    }
    last_label = last["label"] if (last["adj_ns"] is not None and last["adj_ns"] < cur_ns) else ""
    rules_score = (
        _LABEL_WEIGHT.get(str(last_label), 0.0)
        + _STATE_WEIGHT.get(str(last["outcome"]), 0.0)
        + (50.0 * impacted)
    )
    return features, rules_score


def _resolve_attempt_label(
    outcome: str,
    run_id: str,
    case_id: str,
    file_path: str,
    case_fb: dict[tuple[str, str], tuple[str, int]],
    file_fb: dict[tuple[str, str], tuple[str, int]],
    cutoff_ns: int,
    *,
    suppressed_cases: frozenset[tuple[str, str]] = frozenset(),
    suppressed_files: frozenset[tuple[str, str]] = frozenset(),
) -> tuple[int | None, str, int | None, int]:
    """Return (label, label_source, adjudicated_at_ns, excluded_future_count)."""
    if outcome == "passed":
        return 0, "verified_pass", None, 0
    if (run_id, case_id) in suppressed_cases:
        return None, "unlabeled", None, 0
    fb = case_fb.get((run_id, case_id))
    if fb is None and (run_id, file_path) not in suppressed_files:
        fb = file_fb.get((run_id, file_path))
    if fb is None:
        return None, "unlabeled", None, 0
    fb_label, fb_ns = fb
    if fb_ns > cutoff_ns:
        return None, "unlabeled", None, 1
    if fb_label in _DEFECT_LABELS:
        return 1, "confirmed_defect", fb_ns, 0
    if fb_label in _NON_DEFECT_LABELS:
        return 0, "adjudicated_non_defect", fb_ns, 0
    return None, "unlabeled", None, 0


def _digest_samples(samples: list[DatasetSample], cutoff_utc: str, project: str, source_digest: str = "") -> str:
    payload = [
        {
            "run_id": s.run_id,
            "revision": s.revision,
            "env": s.env,
            "case_id": s.case_id,
            "started_ns": s.started_ns,
            "features": s.features,
            "label": s.label,
            "label_source": s.label_source,
        }
        for s in samples
    ]
    raw = json.dumps(
        {
            "project": project,
            "schema": FEATURE_SCHEMA_VERSION,
            "cutoff": cutoff_utc,
            "source_digest": source_digest,
            "rows": payload,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _resolve_cutoff(cutoff_utc: str | None, cutoff_ns: int | None) -> tuple[int, str]:
    if cutoff_utc is not None:
        eff_ns = parse_utc_ns(cutoff_utc)
        return eff_ns, _ns_to_utc(eff_ns)
    if cutoff_ns is not None:
        eff_ns = int(cutoff_ns)
        return eff_ns, _ns_to_utc(eff_ns)
    eff_ns = int(datetime.now(timezone.utc).timestamp() * 1_000_000_000)
    return eff_ns, _ns_to_utc(eff_ns)


def _filter_eligible_rows(
    rows: list[dict[str, Any]],
    *,
    project: str,
    eff_cutoff_ns: int,
    allowed_trusts: frozenset[str],
) -> tuple[list[dict[str, Any]], int]:
    eligible: list[dict[str, Any]] = []
    rejected_untrusted = 0
    untrusted_runs: set[str] = set()
    for row in rows:
        if row.get("project") != project or int(row.get("attempt", 0)) != 1:
            continue
        if row.get("outcome") not in ("passed", "failed") or int(row.get("started_ns", 0)) > eff_cutoff_ns:
            continue
        if str(row.get("trust") or "") not in allowed_trusts:
            run_id = str(row.get("run_id") or "")
            if run_id not in untrusted_runs:
                untrusted_runs.add(run_id)
                rejected_untrusted += 1
            continue
        eligible.append(row)
    eligible.sort(key=lambda r: (int(r["started_ns"]), str(r["run_id"]), str(r["case_id"])))
    return eligible, rejected_untrusted


def _build_batch_samples(
    batch: list[dict[str, Any]],
    *,
    project: str,
    case_hist: dict[tuple[str, str], list[dict[str, Any]]],
    reconciled: ReconciledLabels,
    eff_cutoff_ns: int,
    checkpoints: tuple[list[int], dict[int, ReconciledLabels]] = ([], {}),
    base_only_rec: ReconciledLabels | None = None,
) -> tuple[list[DatasetSample], list[DatasetSample], int]:
    labeled_out: list[DatasetSample] = []
    unlabeled_out: list[DatasetSample] = []
    fut_excl_total = 0
    pending: list[tuple[tuple[str, str], dict[str, Any]]] = []
    ts_list, by_ts = checkpoints
    batch_ns = min(int(r["started_ns"]) for r in batch) if batch else eff_cutoff_ns
    prior_rec: ReconciledLabels | None = None
    if ts_list:
        eligible_ts = [ts for ts in ts_list if ts < batch_ns]
        prior_rec = by_ts[eligible_ts[-1]] if eligible_ts else base_only_rec
    for row in batch:
        run_id = str(row["run_id"])
        case_id = str(row["case_id"])
        file_path = str(row["file_path"])
        row_env = str(row["env"])
        started_ns = int(row["started_ns"])
        outcome = str(row["outcome"])
        dur_raw = row.get("duration_ms")
        duration_ms = int(dur_raw) if isinstance(dur_raw, (int, float)) and not isinstance(dur_raw, bool) and dur_raw >= 0 else None
        hkey = (case_id, row_env)
        hist_view = _project_history_as_of(case_hist.get(hkey, []), prior_rec, started_ns - 1)
        features, rules_score = _compute_causal_features(hist_view, cur_ns=started_ns)
        label, label_source, adj_ns, fut_excl = _resolve_attempt_label(
            outcome, run_id, case_id, file_path,
            reconciled.case_labels, reconciled.file_labels, eff_cutoff_ns,
            suppressed_cases=reconciled.suppressed_cases,
            suppressed_files=reconciled.suppressed_files,
        )
        l_hist = _sample_label_history(outcome, run_id, case_id, file_path, ts_list, by_ts)
        fut_excl_total += fut_excl
        sample = DatasetSample(
            project=project, run_id=run_id, revision=str(row["revision"]), env=row_env,
            case_id=case_id, file_path=file_path, started_ns=started_ns,
            started_utc=str(row.get("started_utc") or _ns_to_utc(started_ns)),
            trust=str(row.get("trust") or "local"), features=features,
            label=label, label_source=label_source, adjudicated_at_ns=adj_ns,
            duration_ms=duration_ms, rules_score=rules_score, label_history=l_hist,
        )
        (unlabeled_out if label is None else labeled_out).append(sample)
        sup_case = (run_id, case_id) in reconciled.suppressed_cases
        fb_pair = None if sup_case else (
            reconciled.case_labels.get((run_id, case_id))
            or (None if (run_id, file_path) in reconciled.suppressed_files else reconciled.file_labels.get((run_id, file_path)))
        )
        fb_valid = fb_pair is not None and fb_pair[1] <= eff_cutoff_ns
        pending.append((hkey, {
            "run_id": run_id, "case_id": case_id, "file_path": file_path,
            "started_ns": started_ns, "outcome": outcome, "duration_ms": duration_ms,
            "label": fb_pair[0] if (fb_valid and fb_pair is not None) else "",
            "adj_ns": fb_pair[1] if (fb_valid and fb_pair is not None) else None,
        }))
    for hkey, entry in pending:
        case_hist.setdefault(hkey, []).append(entry)
    return labeled_out, unlabeled_out, fut_excl_total


def build_chronological_dataset(
    root: Path,
    *,
    cutoff_utc: str | None = None,
    cutoff_ns: int | None = None,
    env: str | None = None,
    allowed_trusts: frozenset[str] = TRUSTED_SOURCES,
) -> DatasetSnapshot:
    """Build a strictly read-only, chronological, project-scoped dataset snapshot."""
    resolved = Path(root).resolve()
    project = canonical_project_id(resolved)
    eff_cutoff_ns, eff_cutoff_utc = _resolve_cutoff(cutoff_utc, cutoff_ns)
    rows = qa_history.load_attempts(resolved, env=env, include_excluded=False)
    base_records = load_feedback_records(resolved)
    ledger = qa_diagnosis.load_triage_ledger(resolved)
    cluster_cases = _load_cluster_cases_for_runs(resolved) if ledger else {}
    reconciled = _reconcile_from_loaded(base_records, ledger, cluster_cases, project=project, cutoff_ns=eff_cutoff_ns)
    checkpoints = _build_ledger_checkpoints(base_records, ledger, cluster_cases, project=project, eff_cutoff_ns=eff_cutoff_ns)
    base_only_rec = _reconcile_from_loaded(base_records, [], {}, project=project, cutoff_ns=eff_cutoff_ns) if ledger else None
    eligible_rows, rejected_untrusted = _filter_eligible_rows(
        rows, project=project, eff_cutoff_ns=eff_cutoff_ns, allowed_trusts=allowed_trusts
    )

    labeled: list[DatasetSample] = []
    unlabeled: list[DatasetSample] = []
    excluded_future_labels = 0
    builds_seen: list[str] = []
    builds_set: set[str] = set()
    case_hist: dict[tuple[str, str], list[dict[str, Any]]] = {}

    idx = 0
    total = len(eligible_rows)
    while idx < total:
        cur_run_id = str(eligible_rows[idx]["run_id"])
        batch: list[dict[str, Any]] = []
        while idx < total and str(eligible_rows[idx]["run_id"]) == cur_run_id:
            batch.append(eligible_rows[idx])
            idx += 1
        b_lab, b_unlab, fut_excl = _build_batch_samples(
            batch, project=project, case_hist=case_hist, reconciled=reconciled,
            eff_cutoff_ns=eff_cutoff_ns, checkpoints=checkpoints, base_only_rec=base_only_rec,
        )
        excluded_future_labels += fut_excl
        unlabeled.extend(b_unlab)
        for sample in b_lab:
            labeled.append(sample)
            bkey = f"{sample.run_id}:{sample.revision}"
            if bkey not in builds_set:
                builds_set.add(bkey)
                builds_seen.append(bkey)

    positives = sum(1 for s in labeled if s.label == 1)
    digest = _digest_samples(labeled, eff_cutoff_utc, project, source_digest=reconciled.source_digest)
    window = TrainingWindow(cutoff=eff_cutoff_utc, samples=len(labeled), positives=positives, digest=digest)
    return DatasetSnapshot(
        window=window, project=project, feature_schema=FEATURE_SCHEMA_VERSION,
        labeled=tuple(labeled), unlabeled=tuple(unlabeled),
        rejected_untrusted=rejected_untrusted, excluded_future_labels=excluded_future_labels,
        builds=tuple(builds_seen),
    )


def build_forward_windows(snapshot: DatasetSnapshot, *, num_windows: int = 3) -> ForwardWindows:
    """Group reruns by immutable revision before splitting into forward-only windows."""
    splits = split_forward_windows(snapshot, num_windows=num_windows)
    all_verifiable = bool(splits) and all(sp.verifiable for sp in splits)
    digest_payload = [
        {"idx": sp.window_index, "train": sp.train_builds, "val": sp.val_builds, "verifiable": sp.verifiable}
        for sp in splits
    ]
    split_digest = hashlib.sha256(
        json.dumps(digest_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:24]
    reason = "verified_revision_disjoint" if all_verifiable else ("insufficient_revisions" if not splits else "missing_revision_provenance")
    return ForwardWindows(
        revision=snapshot.builds[-1].split(":")[-1] if snapshot.builds else "",
        split_digest=split_digest,
        accepted=all_verifiable,
        splits=tuple(splits),
        reason=reason,
    )


def split_forward_windows(snapshot: DatasetSnapshot, *, num_windows: int = 3) -> list[ForwardWindowSplit]:
    """Partition labeled samples into revision-grouped forward-only train/val windows."""
    if type(num_windows) is not int or num_windows <= 0:
        raise ValueError("num_windows must be a positive integer")
    if not snapshot.labeled:
        return []
    # Group all runs/reruns sharing the same immutable revision BEFORE sorting
    by_rev: dict[str, list[DatasetSample]] = {}
    for sample in snapshot.labeled:
        by_rev.setdefault(str(sample.revision), []).append(sample)
    ordered_revs = sorted(
        by_rev.keys(),
        key=lambda rev: (min(s.started_ns for s in by_rev[rev]), rev),
    )
    total_revs = len(ordered_revs)
    if total_revs < 2 or total_revs < num_windows + 1:
        return []

    splits: list[ForwardWindowSplit] = []
    val_total = total_revs - max(1, total_revs // (num_windows + 1))
    val_size = max(1, val_total // num_windows)
    first_val_start = total_revs - (val_size * num_windows)
    for w_idx in range(num_windows):
        val_start = first_val_start + w_idx * val_size
        val_end = total_revs if w_idx == num_windows - 1 else val_start + val_size
        train_revs = ordered_revs[:val_start]
        val_revs = ordered_revs[val_start:val_end]
        raw_train = [s for r in train_revs for s in by_rev[r]]
        val_samples = tuple(sorted((s for r in val_revs for s in by_rev[r]), key=lambda s: (s.started_ns, s.run_id, s.case_id)))
        train_end_ns = min(s.started_ns for s in val_samples) - 1
        # Enforce both temporal sample start and causal label state at train_end_ns
        causal_items: list[DatasetSample] = []
        for s in sorted(raw_train, key=lambda s: (s.started_ns, s.run_id, s.case_id)):
            if s.started_ns > train_end_ns:
                continue
            if s.adjudicated_at_ns is None or s.adjudicated_at_ns <= train_end_ns:
                causal_items.append(s)
                continue
            prior_cps = [cp for cp in s.label_history if cp[0] <= train_end_ns]
            if prior_cps:
                cp_ns, cp_lbl, cp_src = prior_cps[-1]
                causal_items.append(DatasetSample(**{
                    **s.__dict__,
                    "label": cp_lbl,
                    "label_source": cp_src,
                    "adjudicated_at_ns": cp_ns,
                }))
        causal_train = tuple(causal_items)
        train_builds = tuple(sorted({f"{s.run_id}:{s.revision}" for s in causal_train}))
        val_builds = tuple(sorted({f"{s.run_id}:{s.revision}" for s in val_samples}))
        verifiable = all(str(r).strip().lower() not in _UNBOUND_REVISIONS for r in (*train_revs, *val_revs))
        splits.append(
            ForwardWindowSplit(
                window_index=w_idx,
                train=causal_train,
                val=val_samples,
                train_builds=train_builds,
                val_builds=val_builds,
                val_positives=sum(1 for s in val_samples if s.label == 1),
                train_end_ns=train_end_ns,
                verifiable=verifiable,
            )
        )
    return splits


def filter_leakage_free_training(
    samples: tuple[DatasetSample, ...] | list[DatasetSample],
    *,
    cutoff_ns: int,
    env: str | None = None,
    excluded_failure_keys: set[tuple[str, str]] | frozenset[tuple[str, str]] | None = None,
) -> tuple[tuple[DatasetSample, ...], dict[str, int]]:
    """Exclude future samples/labels, env mismatches, and reruns of the same (revision, case_id)."""
    excl = {"future_sample": 0, "future_label": 0, "duplicate_failure_rerun": 0, "env_mismatch": 0}
    seen: set[tuple[str, str]] = set(excluded_failure_keys or ())
    kept: list[DatasetSample] = []
    ordered = sorted(samples, key=lambda s: (s.started_ns, s.run_id, s.case_id))
    for s in ordered:
        if s.started_ns > cutoff_ns:
            excl["future_sample"] += 1
            continue
        if s.adjudicated_at_ns is not None and s.adjudicated_at_ns > cutoff_ns:
            excl["future_label"] += 1
            continue
        if env and s.env != env:
            excl["env_mismatch"] += 1
            continue
        fkey = (str(s.revision), str(s.case_id))
        if fkey in seen:
            excl["duplicate_failure_rerun"] += 1
            continue
        seen.add(fkey)
        kept.append(s)
    return tuple(kept), excl
