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

from tools.orchestration import qa_history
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
_VALID_LABELS = frozenset({"defect", "flaky", "environment"})
_LABEL_WEIGHT = {"defect": 100.0, "flaky": 20.0, "environment": 10.0}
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
class ForwardWindowSplit:
    """Build-grouped forward-only train/validation split."""

    window_index: int
    train: tuple[DatasetSample, ...]
    val: tuple[DatasetSample, ...]
    train_builds: tuple[str, ...]
    val_builds: tuple[str, ...]
    val_positives: int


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
        if h["label"] == "defect" and h["adj_ns"] is not None and h["adj_ns"] < cur_ns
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
) -> tuple[int | None, str, int | None, int]:
    """Return (label, label_source, adjudicated_at_ns, excluded_future_count)."""
    if outcome == "passed":
        return 0, "verified_pass", None, 0
    fb = case_fb.get((run_id, case_id)) or file_fb.get((run_id, file_path))
    if fb is None:
        return None, "unlabeled", None, 0
    fb_label, fb_ns = fb
    if fb_ns > cutoff_ns:
        return None, "unlabeled", None, 1
    if fb_label == "defect":
        return 1, "confirmed_defect", fb_ns, 0
    return 0, "adjudicated_non_defect", fb_ns, 0


def _digest_samples(samples: list[DatasetSample], cutoff_utc: str, project: str) -> str:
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
        {"project": project, "schema": FEATURE_SCHEMA_VERSION, "cutoff": cutoff_utc, "rows": payload},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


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
    if cutoff_utc is not None:
        eff_cutoff_ns = parse_utc_ns(cutoff_utc)
        eff_cutoff_utc = _ns_to_utc(eff_cutoff_ns)
    elif cutoff_ns is not None:
        eff_cutoff_ns = int(cutoff_ns)
        eff_cutoff_utc = _ns_to_utc(eff_cutoff_ns)
    else:
        eff_cutoff_ns = int(datetime.now(timezone.utc).timestamp() * 1_000_000_000)
        eff_cutoff_utc = _ns_to_utc(eff_cutoff_ns)

    rows = qa_history.load_attempts(resolved, env=env, include_excluded=False)
    case_fb, file_fb = _index_feedback(load_feedback_records(resolved))

    # Filter to project, first attempts, comparable outcomes, and cutoff timestamp
    eligible_rows: list[dict[str, Any]] = []
    rejected_untrusted = 0
    untrusted_runs: set[str] = set()
    for row in rows:
        if row.get("project") != project:
            continue
        if int(row.get("attempt", 0)) != 1:
            continue
        if row.get("outcome") not in ("passed", "failed"):
            continue
        if int(row.get("started_ns", 0)) > eff_cutoff_ns:
            continue
        trust = str(row.get("trust") or "")
        if trust not in allowed_trusts:
            run_id = str(row.get("run_id") or "")
            if run_id not in untrusted_runs:
                untrusted_runs.add(run_id)
                rejected_untrusted += 1
            continue
        eligible_rows.append(row)

    eligible_rows.sort(key=lambda r: (int(r["started_ns"]), str(r["run_id"]), str(r["case_id"])))

    labeled: list[DatasetSample] = []
    unlabeled: list[DatasetSample] = []
    excluded_future_labels = 0
    builds_seen: list[str] = []
    builds_set: set[str] = set()
    case_hist: dict[tuple[str, str], list[dict[str, Any]]] = {}

    # Process run-by-run so same-run attempts never leak into each other
    idx = 0
    total = len(eligible_rows)
    while idx < total:
        cur_run_id = str(eligible_rows[idx]["run_id"])
        batch: list[dict[str, Any]] = []
        while idx < total and str(eligible_rows[idx]["run_id"]) == cur_run_id:
            batch.append(eligible_rows[idx])
            idx += 1

        pending_updates: list[tuple[tuple[str, str], dict[str, Any]]] = []
        for row in batch:
            run_id = str(row["run_id"])
            revision = str(row["revision"])
            row_env = str(row["env"])
            case_id = str(row["case_id"])
            file_path = str(row["file_path"])
            started_ns = int(row["started_ns"])
            started_utc = str(row.get("started_utc") or _ns_to_utc(started_ns))
            outcome = str(row["outcome"])
            dur_raw = row.get("duration_ms")
            duration_ms = int(dur_raw) if isinstance(dur_raw, (int, float)) and not isinstance(dur_raw, bool) and dur_raw >= 0 else None

            hkey = (case_id, row_env)
            features, rules_score = _compute_causal_features(case_hist.get(hkey, []), cur_ns=started_ns)
            label, label_source, adj_ns, fut_excl = _resolve_attempt_label(
                outcome, run_id, case_id, file_path, case_fb, file_fb, eff_cutoff_ns
            )
            excluded_future_labels += fut_excl

            sample = DatasetSample(
                project=project,
                run_id=run_id,
                revision=revision,
                env=row_env,
                case_id=case_id,
                file_path=file_path,
                started_ns=started_ns,
                started_utc=started_utc,
                trust=str(row.get("trust") or "local"),
                features=features,
                label=label,
                label_source=label_source,
                adjudicated_at_ns=adj_ns,
                duration_ms=duration_ms,
                rules_score=rules_score,
            )
            if label is None:
                unlabeled.append(sample)
            else:
                labeled.append(sample)
                bkey = f"{run_id}:{revision}"
                if bkey not in builds_set:
                    builds_set.add(bkey)
                    builds_seen.append(bkey)

            fb_pair = case_fb.get((run_id, case_id)) or file_fb.get((run_id, file_path))
            fb_label_val = fb_pair[0] if (fb_pair is not None and fb_pair[1] <= eff_cutoff_ns) else ""
            fb_adj_val = fb_pair[1] if (fb_pair is not None and fb_pair[1] <= eff_cutoff_ns) else None
            pending_updates.append((
                hkey,
                {
                    "started_ns": started_ns,
                    "outcome": outcome,
                    "duration_ms": duration_ms,
                    "label": fb_label_val,
                    "adj_ns": fb_adj_val,
                },
            ))

        for hkey, entry in pending_updates:
            case_hist.setdefault(hkey, []).append(entry)

    positives = sum(1 for s in labeled if s.label == 1)
    digest = _digest_samples(labeled, eff_cutoff_utc, project)
    window = TrainingWindow(cutoff=eff_cutoff_utc, samples=len(labeled), positives=positives, digest=digest)
    return DatasetSnapshot(
        window=window,
        project=project,
        feature_schema=FEATURE_SCHEMA_VERSION,
        labeled=tuple(labeled),
        unlabeled=tuple(unlabeled),
        rejected_untrusted=rejected_untrusted,
        excluded_future_labels=excluded_future_labels,
        builds=tuple(builds_seen),
    )


def split_forward_windows(snapshot: DatasetSnapshot, *, num_windows: int = 3) -> list[ForwardWindowSplit]:
    """Partition labeled samples into build-grouped forward-only train/val windows."""
    if type(num_windows) is not int or num_windows <= 0:
        raise ValueError("num_windows must be a positive integer")
    if not snapshot.labeled:
        return []
    build_order: list[str] = []
    by_build: dict[str, list[DatasetSample]] = {}
    for sample in sorted(snapshot.labeled, key=lambda s: (s.started_ns, s.run_id, s.case_id)):
        bkey = f"{sample.run_id}:{sample.revision}"
        if bkey not in by_build:
            build_order.append(bkey)
            by_build[bkey] = []
        by_build[bkey].append(sample)
    total_builds = len(build_order)
    if total_builds < 2 or total_builds < num_windows + 1:
        return []

    # Expanding-window forward-only splits: reserve at least 1 build for initial training
    splits: list[ForwardWindowSplit] = []
    val_total = total_builds - max(1, total_builds // (num_windows + 1))
    val_size = max(1, val_total // num_windows)
    first_val_start = total_builds - (val_size * num_windows)
    for w_idx in range(num_windows):
        val_start = first_val_start + w_idx * val_size
        val_end = total_builds if w_idx == num_windows - 1 else val_start + val_size
        train_builds = tuple(build_order[:val_start])
        val_builds = tuple(build_order[val_start:val_end])
        train_samples = tuple(s for b in train_builds for s in by_build[b])
        val_samples = tuple(s for b in val_builds for s in by_build[b])
        val_pos = sum(1 for s in val_samples if s.label == 1)
        splits.append(
            ForwardWindowSplit(
                window_index=w_idx,
                train=train_samples,
                val=val_samples,
                train_builds=train_builds,
                val_builds=val_builds,
                val_positives=val_pos,
            )
        )
    return splits
