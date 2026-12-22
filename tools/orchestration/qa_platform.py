# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Plan, execute and review project QA workflows."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.orchestration.qa_case import canonical_project_id, project_secret
from tools.orchestration.qa_execution import confined, digest, engine, run_file
from tools.orchestration import qa_dataset, qa_diagnosis, qa_evidence, qa_history, qa_rank, qa_routes, qa_stability

Record = dict[str, Any]
_RUN = re.compile(r"[0-9]{19}-[a-f0-9]{20}")
_ENV_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")
_LABELS = ("defect", "flaky", "environment")
_TRIAGE_LABELS = ("defect", "flaky", "environment", "product", "automation", "data", "unknown")
_TRIAGE_LEDGER_REL = ".synapse/runtime/qa/triage_ledger.jsonl"
_TO_QUALITY_CAT = {
    "defect": "product",
    "product": "product",
    "automation": "automation",
    "environment": "environment",
    "data": "data",
    "unknown": "unknown",
}
_TO_LEGACY_LABEL = {"defect": "defect", "product": "defect", "flaky": "flaky", "environment": "environment"}
_LABEL_WEIGHT = {"defect": 100, "flaky": 20, "environment": 10}
_STATE_WEIGHT = {"failed": 40, "blocked": 15}
_IGNORE = {".git", ".synapse", ".venv", "node_modules", "__pycache__", "venv"}
_MAX_REPORT = 8 * 1024 * 1024


@dataclass(frozen=True)
class BaselineRisk:
    """Rules-based per-case priority projection rolled up to file order."""

    case_id: str
    priority: float
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class RiskOrder:
    """Advisory model-backed risk ordering attached alongside baseline rules."""

    case_id: str
    probability: float | None
    model_id: str
    reason: str


@dataclass(frozen=True)
class Triage:
    """Immutable append-only reviewer classification with optional correction lineage."""

    cluster_id: str
    label: str
    reviewer: str
    supersedes: str | None = None


def _validate_env(env: str | None) -> str | None:
    if env is None:
        return None
    if not isinstance(env, str) or not _ENV_RE.fullmatch(env):
        raise ValueError("Invalid environment identifier")
    return env


def _store(root: Path) -> Path:
    return confined(root, ".synapse/runtime/qa")


def _history(root: Path) -> list[str]:
    return sorted((p.stem for p in _store(root).glob("*.json") if _RUN.fullmatch(p.stem)), reverse=True)


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()[:20]


def _label_file(root: Path, key: str, name: str) -> Path:
    return confined(root, f".synapse/runtime/qa/{key}-{_hash(name.encode())}.label")


def _case_label_file(root: Path, key: str, case_id: str) -> Path:
    return confined(root, f".synapse/runtime/qa/{key}-case-{_hash(case_id.encode())}.label")


def _resolve_revision(root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "untracked"
    rev = proc.stdout.strip()
    return rev if proc.returncode == 0 and rev else "untracked"


def _read_case_feedback_map(root: Path, key: str, row: Record) -> dict[str, str]:
    found: dict[str, str] = {}
    for att in row.get("attempts") or []:
        cid = att.get("case_id")
        if not isinstance(cid, str):
            continue
        clabel = _case_label_file(root, key, cid)
        if not clabel.is_file():
            continue
        if clabel.stat().st_size > 32:
            raise ValueError("Invalid feedback")
        cvalue = clabel.read_text(encoding="utf-8")
        if cvalue not in _LABELS:
            raise ValueError("Invalid feedback")
        found[cid] = cvalue
    return found


def _payload_digest(body: Record) -> str:
    clean = {k: v for k, v in body.items() if k != "payload_digest"}
    raw = json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _next_action(row: Record, label: str) -> str:
    if label:
        return {"defect": "fix_and_retest", "flaky": "isolate_and_repeat",
                "environment": "restore_environment"}[label]
    if row["status"] == "blocked":
        return "inspect_runner"
    if row["status"] == "failed":
        return "compare_last_pass" if row.get("trend") == "regression" else "classify_failure"
    return "none"


def _summary(results: list[Record]) -> tuple[str, dict[str, int]]:
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    states = set()
    for row in results:
        cases = row.get("cases")
        if not isinstance(cases, list):
            raise ValueError("Invalid QA cases")
        for case in cases:
            if not isinstance(case, dict) or case.get("status") not in tuple(counts) or not isinstance(case.get("name"), str):
                raise ValueError("Invalid QA case")
            counts[case["status"]] += 1
        outcomes = {case["status"] for case in cases}
        state = row.get("status")
        if (state not in ("passed", "failed", "blocked") or ("failed" in outcomes) != (state == "failed")
                or (state == "passed" and (outcomes != {"passed"} or row.get("exit_code") != 0))):
            raise ValueError("Inconsistent file verdict")
        states.add(state)
    status = "failed" if "failed" in states else "blocked" if "blocked" in states else "passed"
    return status, counts


def _triage_ledger_path(root: Path) -> Path:
    return confined(root, _TRIAGE_LEDGER_REL)


def load_triage_ledger(root: Path, run_id: str | None = None) -> list[Record]:
    """Read append-only triage ledger records without creating files."""
    path = _triage_ledger_path(Path(root).resolve())
    if not path.is_file() or path.is_symlink():
        return []
    entries: list[Record] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            continue
        if run_id is not None and item.get("run_id") != run_id:
            continue
        entries.append(item)
    return entries


def _build_diagnoses_for_report(data: Record) -> list[Record]:
    entries: list[Record] = []
    build = str(data.get("revision") or "unknown")
    env = str(data.get("env") or "unknown")
    for row in data.get("results") or []:
        row_signals = row.get("signals")
        if isinstance(row_signals, list) and row_signals:
            for sig in row_signals:
                entries.append({"signal": sig, "build": build, "prior": None})
            continue
        for att in row.get("attempts") or []:
            if att.get("outcome") != "failed":
                continue
            sig_obj = qa_evidence.extract_failure_signal(
                case_id=str(att.get("case_id") or ""),
                file_path=str(row.get("path") or ""),
                env=env,
                error_type=str(att.get("error_kind") or ""),
            )
            entries.append({"signal": sig_obj, "build": build, "prior": None})
    clusters = qa_diagnosis.cluster_failures(entries)
    return [asdict(clu) for clu in clusters]


def _active_triage_heads(entries: list[Record], *, trusted_only: bool = True) -> list[Record]:
    filtered = [e for e in entries if (not trusted_only or bool(e.get("trusted", False)))]
    superseded_ids = {str(e["supersedes"]) for e in filtered if e.get("supersedes")}
    return [e for e in filtered if str(e.get("triage_id") or "") not in superseded_ids]


def _evaluate_triage_quality(diagnoses: list[Record], ledger: list[Record]) -> Record:
    heads = _active_triage_heads(ledger, trusted_only=True)
    truth: list[str] = []
    pred: list[str] = []
    for entry in heads:
        raw_label = str(entry.get("label") or "")
        if raw_label not in _TO_QUALITY_CAT:
            continue
        pred_cat = str(entry.get("predicted_category") or "unknown")
        if pred_cat not in qa_diagnosis.DIAGNOSIS_CATEGORIES:
            pred_cat = "unknown"
        truth.append(_TO_QUALITY_CAT[raw_label])
        pred.append(pred_cat)
    return qa_diagnosis.evaluate_diagnosis_quality(truth, pred)


def _apply_one_triage_override(
    entry: Record,
    cluster_cases: dict[str, list[str]],
    case_to_path: dict[str, str],
    feedback_map: dict[str, str],
    case_feedback_map: dict[str, str],
) -> None:
    mapped = _TO_LEGACY_LABEL.get(str(entry.get("label") or ""))
    t_kind = str(entry.get("target_type") or "")
    t_id = str(entry.get("target_id") or "")
    if t_kind == "cluster":
        for cid in cluster_cases.get(t_id, ()):
            if mapped:
                case_feedback_map[cid] = mapped
            else:
                case_feedback_map.pop(cid, None)
                fp = case_to_path.get(cid)
                if fp:
                    feedback_map.pop(fp, None)
        return
    target_map = case_feedback_map if t_kind == "case" else (feedback_map if t_kind == "file" else None)
    if target_map is None:
        return
    if mapped:
        target_map[t_id] = mapped
    else:
        target_map.pop(t_id, None)


def _apply_triage_overrides_to_maps(
    data: Record,
    ledger: list[Record],
    feedback_map: dict[str, str],
    case_feedback_map: dict[str, str],
) -> None:
    if not ledger:
        return
    case_to_path: dict[str, str] = {}
    for row in data.get("results") or []:
        fpath = str(row.get("path") or "")
        for att in row.get("attempts") or []:
            cid = str(att.get("case_id") or "")
            if cid:
                case_to_path[cid] = fpath
    cluster_cases = {
        str(c.get("cluster_id") or ""): list(c.get("case_ids") or ())
        for c in (data.get("diagnoses") or [])
    }
    for entry in _active_triage_heads(ledger, trusted_only=True):
        _apply_one_triage_override(entry, cluster_cases, case_to_path, feedback_map, case_feedback_map)


def review(root: Path, run_id: str | None = None) -> Record:
    """Read a run without executing its contents or creating project files."""
    key = next(iter(_history(root)), "") if run_id is None else run_id
    if not isinstance(key, str) or not _RUN.fullmatch(key):
        raise ValueError("No matching QA run. Use qa run first.")
    path = confined(root, f".synapse/runtime/qa/{key}.json")
    if not path.is_file() or path.stat().st_size > _MAX_REPORT:
        raise ValueError("Missing or oversized QA report")
    raw = path.read_bytes()
    if key.split("-")[1] != _hash(raw):
        raise ValueError("QA report integrity check failed")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("schema") not in (1, 2) or str(data.get("started_ns")) != key.split("-")[0]:
        raise ValueError("Invalid QA report")
    results = data.get("results")
    if not isinstance(results, list) or not results or not all(isinstance(x, dict) and isinstance(x.get("path"), str)
                                                               for x in results):
        raise ValueError("Invalid QA results")
    if _summary(results) != (data.get("status"), data.get("counts")):
        raise ValueError("Inconsistent QA report")
    feedback_map = {}
    case_feedback_map = {}
    for row in results:
        label = _label_file(root, key, row["path"])
        if label.is_file():
            if label.stat().st_size > 32:
                raise ValueError("Invalid feedback")
            value = label.read_text(encoding="utf-8")
            if value not in _LABELS or row["status"] == "passed":
                raise ValueError("Invalid feedback")
            feedback_map[row["path"]] = value
        case_feedback_map.update(_read_case_feedback_map(root, key, row))
        row["next_action"] = _next_action(row, feedback_map.get(row["path"], ""))
    out = {**data, "feedback": feedback_map, "run_id": key}
    if data.get("schema") == 2 or case_feedback_map:
        out["case_feedback"] = case_feedback_map
    if data.get("schema") == 2:
        diagnoses = _build_diagnoses_for_report(out)
        triage_rows = load_triage_ledger(root, key)
        out["diagnoses"] = diagnoses
        out["triage"] = triage_rows
        out["diagnosis_quality"] = _evaluate_triage_quality(diagnoses, triage_rows)
        _apply_triage_overrides_to_maps(out, triage_rows, feedback_map, case_feedback_map)
        for row in out["results"]:
            row["next_action"] = _next_action(row, feedback_map.get(row["path"], ""))
    return out


def _write_label_once(target: Path, label: str) -> None:
    try:
        with target.open("x", encoding="utf-8") as stream:
            stream.write(label)
    except FileExistsError as exc:
        if target.read_text(encoding="utf-8") != label:
            raise ValueError("This result was already classified") from exc


def _resolve_triage_target(
    data: Record,
    *,
    test: str | None,
    case_id: str | None,
    cluster_id: str | None,
) -> tuple[str, str, str, str, float]:
    """Return (target_type, target_id, resolved_cluster_id, predicted_category, predicted_confidence)."""
    diagnoses = data.get("diagnoses") or []
    by_cluster = {str(d["cluster_id"]): d for d in diagnoses}
    if cluster_id is not None:
        if cluster_id not in by_cluster:
            raise ValueError(f"Unknown failure cluster ID: {cluster_id}")
        clu = by_cluster[cluster_id]
        dx = clu.get("diagnosis") or {}
        return "cluster", cluster_id, cluster_id, str(dx.get("category") or "unknown"), float(dx.get("confidence") or 0.0)
    if test is None:
        raise ValueError("Choose a failed or blocked --test file or a valid --cluster ID")
    row = next((r for r in data["results"] if r["path"] == test), None)
    if row is None or row["status"] == "passed":
        raise ValueError("Choose a failed or blocked test file and a valid label")
    if case_id is not None:
        matching = [a for a in (row.get("attempts") or []) if a.get("case_id") == case_id]
        if not matching or all(a.get("outcome") == "passed" for a in matching):
            raise ValueError("Choose a recorded failed or skipped case ID from the report")
        clu = next((d for d in diagnoses if case_id in (d.get("case_ids") or ())), None)
        dx = (clu or {}).get("diagnosis") or {}
        return "case", case_id, str((clu or {}).get("cluster_id") or ""), str(dx.get("category") or "unknown"), float(dx.get("confidence") or 0.0)
    row_cases = {str(a.get("case_id") or "") for a in (row.get("attempts") or [])}
    clu = next((d for d in diagnoses if row_cases.intersection(d.get("case_ids") or ())), None)
    dx = (clu or {}).get("diagnosis") or {}
    return "file", test, str((clu or {}).get("cluster_id") or ""), str(dx.get("category") or "unknown"), float(dx.get("confidence") or 0.0)


def _append_triage_entry(root: Path, entry: Record) -> None:
    ledger_path = _triage_ledger_path(root)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(entry, sort_keys=True, ensure_ascii=True) + "\n")


def record_triage(
    root: Path,
    run_id: str,
    *,
    test: str | None = None,
    case_id: str | None = None,
    cluster_id: str | None = None,
    label: str,
    reviewer: str = "local",
    supersedes: str | None = None,
    trusted: bool = True,
    source: str = "qa_feedback",
    evidence_digest: str = "",
) -> tuple[Triage, Record]:
    """Append a provenanced, idempotent triage classification without mutating run verdicts."""
    resolved = Path(root).resolve()
    data = review(resolved, run_id)
    if label not in _TRIAGE_LABELS:
        raise ValueError(f"Unsupported triage label: {label}")
    clean_reviewer = reviewer.strip() if isinstance(reviewer, str) else ""
    if not clean_reviewer or not clean_reviewer.isprintable() or len(clean_reviewer) > 128:
        raise ValueError("Reviewer identifier must be a non-empty printable string")
    t_type, t_id, eff_cluster, pred_cat, pred_conf = _resolve_triage_target(
        data, test=test, case_id=case_id, cluster_id=cluster_id,
    )
    existing = [
        e for e in load_triage_ledger(resolved, run_id)
        if e.get("target_type") == t_type and e.get("target_id") == t_id
    ]
    for prev in existing:
        same_tuple = (
            prev.get("label") == label
            and prev.get("reviewer") == clean_reviewer
            and prev.get("supersedes") == supersedes
            and bool(prev.get("trusted")) == bool(trusted)
            and prev.get("source") == source
        )
        if same_tuple:
            tr = Triage(eff_cluster, label, clean_reviewer, supersedes)
            return tr, {**prev, "duplicate": True}

    active = _active_triage_heads(existing, trusted_only=False)
    if supersedes is not None:
        if not any(str(e.get("triage_id") or "") == supersedes for e in existing):
            raise ValueError(f"Invalid supersedes triage ID: {supersedes}")
    elif active and bool(trusted):
        latest_trusted = _active_triage_heads(existing, trusted_only=True)
        if latest_trusted and latest_trusted[-1].get("label") != label:
            raise ValueError("This result was already classified; pass --supersedes to correct it")
        if latest_trusted and latest_trusted[-1].get("label") == label:
            prev = latest_trusted[-1]
            tr = Triage(eff_cluster, label, clean_reviewer, prev.get("supersedes"))
            return tr, {**prev, "duplicate": True}

    seed = f"{run_id}|{t_type}|{t_id}|{label}|{clean_reviewer}|{supersedes or ''}|{bool(trusted)}|{source}"
    triage_id = "tr-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
    entry: Record = {
        "triage_id": triage_id,
        "run_id": run_id,
        "target_type": t_type,
        "target_id": t_id,
        "cluster_id": eff_cluster,
        "label": label,
        "reviewer": clean_reviewer,
        "supersedes": supersedes,
        "trusted": bool(trusted),
        "source": source,
        "evidence_digest": evidence_digest or str(data.get("payload_digest") or ""),
        "predicted_category": pred_cat,
        "predicted_confidence": pred_conf,
        "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    _append_triage_entry(resolved, entry)
    legacy_label = _TO_LEGACY_LABEL.get(label)
    if trusted and supersedes is None and legacy_label is not None and t_type in ("file", "case"):
        target_file = _case_label_file(resolved, run_id, t_id) if t_type == "case" else _label_file(resolved, run_id, t_id)
        _write_label_once(target_file, legacy_label)
        qa_history.record_feedback(resolved, run_id, t_type, t_id, legacy_label)
    return Triage(eff_cluster, label, clean_reviewer, supersedes), {**entry, "duplicate": False}


def feedback(
    root: Path,
    key: str,
    test: str | None = None,
    label: str = "",
    *,
    case_id: str | None = None,
    cluster_id: str | None = None,
    reviewer: str = "local",
    supersedes: str | None = None,
) -> Record:
    """An explicit classification never replaces the original test verdict."""
    record_triage(
        root,
        key,
        test=test,
        case_id=case_id,
        cluster_id=cluster_id,
        label=label,
        reviewer=reviewer,
        supersedes=supersedes,
        trusted=True,
        source="qa_feedback",
    )
    return review(root, key)


def _scan(root: Path, directory: Path) -> set[str]:
    def unreadable(exc: OSError) -> None:
        raise exc

    found = set()
    for base, dirs, files in os.walk(directory, onerror=unreadable):
        dirs[:] = [d for d in dirs if d not in _IGNORE and not d.startswith(".")]
        for filename in files:
            target = Path(base) / filename
            if engine(target):
                found.add(target.relative_to(root).as_posix())
    return found


def _files(root: Path, paths: list[str]) -> list[str]:
    selected: set[str] = set()
    for raw in paths:
        path = confined(root, raw)
        if path.is_file() and engine(path):
            selected.add(path.relative_to(root).as_posix())
        elif path.is_dir():
            found = _scan(root, path)
            if not found:
                raise ValueError(f"No supported test files in {raw}")
            selected.update(found)
        else:
            raise ValueError(f"Missing or unsupported test target: {raw}")
    if not selected:
        raise ValueError("No supported test files")
    return sorted(selected)


def _merge_row_attempts(
    bucket: dict[str, dict[str, Any]],
    attempts: list[dict[str, Any]],
    case_fb: dict[str, str],
    run_key: str,
) -> None:
    for att in attempts:
        cid = str(att.get("case_id") or "")
        if not cid:
            continue
        existing = bucket.get(cid)
        if existing is None:
            bucket[cid] = {
                "case_id": cid,
                "name": str(att.get("name") or ""),
                "outcome": str(att.get("outcome") or ""),
                "label": str(case_fb.get(cid) or ""),
                "run_id": run_key,
            }
        elif existing["run_id"] == run_key and att.get("outcome") == "failed":
            existing["outcome"] = "failed"


def _collect_case_prior_and_stability(
    root: Path,
    selected: set[str],
    *,
    env: str | None,
) -> tuple[dict[str, dict[str, dict[str, Any]]], dict[str, Any]]:
    prior_cases: dict[str, dict[str, dict[str, Any]]] = {}
    for key in _history(root)[:30]:
        previous = review(root, key)
        if env is not None and previous.get("env") != env:
            continue
        case_fb = previous.get("case_feedback") or {}
        for row in previous["results"]:
            fpath = row["path"]
            if fpath not in selected:
                continue
            bucket = prior_cases.setdefault(fpath, {})
            _merge_row_attempts(bucket, row.get("attempts") or [], case_fb, key)
    obs = qa_history.query_stability_observations(root, env=env)
    by_case: dict[str, list[dict[str, Any]]] = {}
    for item in obs:
        if item.get("file_path") in selected:
            by_case.setdefault(str(item["case_id"]), []).append(item)
    stab_map = {
        cid: qa_stability.evaluate_case_stability(cid, rows, env=env or "")
        for cid, rows in by_case.items()
    }
    return prior_cases, stab_map


def _build_case_risk_entries(
    file_path: str,
    file_impacted: bool,
    prior_bucket: dict[str, dict[str, Any]],
    stab_map: dict[str, Any],
) -> list[Record]:
    entries: list[Record] = []
    for cid, meta in prior_bucket.items():
        outcome = meta["outcome"]
        label = meta["label"]
        metrics = stab_map.get(cid)
        reasons = tuple(
            r for r in (
                label,
                outcome if outcome in ("failed", "blocked") else "",
                "changed" if file_impacted else "",
            ) if r
        )
        score = float(_LABEL_WEIGHT.get(label, 0) + _STATE_WEIGHT.get(outcome, 0) + (50 if file_impacted else 0))
        risk = BaselineRisk(case_id=cid, priority=score, reasons=reasons)
        entries.append({
            "case_id": risk.case_id,
            "name": meta["name"],
            "priority": risk.priority,
            "reasons": list(risk.reasons),
            "stability": metrics.state if metrics else "insufficient",
            "p50_ms": metrics.p50_ms if metrics else None,
            "p95_ms": metrics.p95_ms if metrics else None,
            "impact_source": "file_baseline",
        })
    entries.sort(key=lambda c: (-c["priority"], c["case_id"]))
    return entries


def _load_active_or_shadow_model(root: Path) -> tuple[str, qa_rank.ModelArtifact | None]:
    reg = qa_rank.load_model_registry(root)
    mode = str(reg.get("mode") or "disabled")
    if mode not in ("shadow", "active"):
        return "rules", None
    artifact = qa_rank.load_model_artifact(root)
    if artifact is None:
        return "rules", None
    if mode == "active" and not bool(artifact.metrics.get("eligible")):
        return "shadow", artifact
    return mode, artifact


def _latest_feature_map(root: Path, *, env: str | None) -> dict[str, dict[str, float]]:
    snap = qa_dataset.build_chronological_dataset(root, env=env)
    all_samples = list(snap.labeled) + list(snap.unlabeled)
    all_samples.sort(key=lambda s: (s.started_ns, s.run_id, s.case_id))
    by_case: dict[str, dict[str, float]] = {}
    for sample in all_samples:
        by_case[sample.case_id] = dict(sample.features)
    # Include the most recent observation itself as causal prior for the NEXT execution
    obs = qa_history.query_stability_observations(root, env=env, include_excluded=False)
    case_hist: dict[str, list[dict[str, Any]]] = {}
    fb_case, fb_file = qa_dataset._index_feedback(qa_dataset.load_feedback_records(root))
    now_ns = int(time.time_ns())
    for row in obs:
        if int(row.get("attempt", 0)) != 1 or row.get("outcome") not in ("passed", "failed"):
            continue
        cid = str(row["case_id"])
        fb_pair = fb_case.get((str(row["run_id"]), cid)) or fb_file.get((str(row["run_id"]), str(row["file_path"])))
        case_hist.setdefault(cid, []).append({
            "started_ns": int(row["started_ns"]),
            "outcome": str(row["outcome"]),
            "duration_ms": row.get("duration_ms"),
            "label": fb_pair[0] if fb_pair is not None else "",
            "adj_ns": fb_pair[1] if fb_pair is not None else None,
        })
    for cid, hist in case_hist.items():
        feats, _ = qa_dataset._compute_causal_features(hist, cur_ns=now_ns)
        by_case[cid] = feats
    return by_case


def _score_plan_with_model(
    items: list[Record],
    root: Path,
    *,
    env: str | None,
) -> list[Record]:
    ranking_mode, artifact = _load_active_or_shadow_model(root)
    feat_map = _latest_feature_map(root, env=env) if artifact is not None else {}
    for rules_rank, item in enumerate(items, start=1):
        item["rules_priority"] = item["priority"]
        item["prior_rules_rank"] = rules_rank
        item["ranking_mode"] = ranking_mode
        max_prob: float | None = None
        top_contrib: dict[str, float] = {}
        for case_entry in item["cases"]:
            cid = str(case_entry["case_id"])
            if artifact is not None:
                feats = dict(feat_map.get(cid) or {k: 0.0 for k in qa_dataset.FEATURE_NAMES})
                if "changed" in case_entry["reasons"]:
                    feats["impacted"] = 1.0
                prob, contribs = qa_rank.predict_probability(artifact, feats)
                ro = RiskOrder(case_id=cid, probability=prob, model_id=artifact.model_id, reason=f"{ranking_mode}_model")
                case_entry["contributions"] = contribs
                case_entry["risk_order"] = asdict(ro)
                if max_prob is None or prob > max_prob:
                    max_prob = prob
                    top_contrib = contribs
            else:
                ro = RiskOrder(case_id=cid, probability=None, model_id="rules_baseline", reason="rules_baseline")
                case_entry["contributions"] = {}
                case_entry["risk_order"] = asdict(ro)
        if ranking_mode == "active" and artifact is not None:
            item["cases"].sort(key=lambda c: (-(c["risk_order"]["probability"] or 0.0), -c["priority"], c["case_id"]))
        file_ro = RiskOrder(
            case_id=item["cases"][0]["case_id"] if item["cases"] else "",
            probability=max_prob,
            model_id=artifact.model_id if artifact is not None else "rules_baseline",
            reason=f"{ranking_mode}_model" if artifact is not None else "rules_baseline",
        )
        item["risk_order"] = asdict(file_ro)
        item["contributions"] = top_contrib

    if artifact is not None:
        shadow_order = sorted(
            items,
            key=lambda x: (-(x["risk_order"]["probability"] if x["risk_order"]["probability"] is not None else -1.0), -x["rules_priority"], x["path"]),
        )
        shadow_rank_map = {x["path"]: idx for idx, x in enumerate(shadow_order, start=1)}
        for item in items:
            item["shadow_rank"] = shadow_rank_map[item["path"]]
        if ranking_mode == "active":
            return shadow_order
    return items


def plan(root: Path, paths: list[str], changed: list[str], *, env: str | None = None) -> list[Record]:
    """Order the full selection using project impact and the latest result per file and case."""
    eff_env = _validate_env(env)
    selected = _files(root, paths)
    impacted = {confined(root, name).relative_to(root).as_posix() for name in changed}
    if impacted:
        from tools.core.test_impact import get_impacted_test_files
        try:
            impacted.update(get_impacted_test_files(sorted(impacted), str(root)))
        except (AttributeError, TypeError, ValueError, KeyError) as exc:
            raise ValueError("Invalid impact graph. Check graphify-out/graph.json.") from exc
    prior: dict[str, tuple[str, str, str]] = {}
    for key in _history(root)[:30]:
        previous = review(root, key)
        if eff_env is not None and previous.get("env") != eff_env:
            continue
        for row in previous["results"]:
            name = row["path"]
            prior.setdefault(name, (row["status"], previous["feedback"].get(name, ""), key))
    prior_cases, stab_map = _collect_case_prior_and_stability(root, set(selected), env=eff_env)
    items = []
    for name in selected:
        path = confined(root, name)
        state, label, previous_key = prior.get(name, ("", "", ""))
        is_impacted = name in impacted
        reasons = [reason for reason in (label, state if state in ("failed", "blocked") else "",
                                         "changed" if is_impacted else "") if reason]
        file_score = _LABEL_WEIGHT.get(label, 0) + _STATE_WEIGHT.get(state, 0) + (50 if is_impacted else 0)
        case_entries = _build_case_risk_entries(name, is_impacted, prior_cases.get(name, {}), stab_map)
        case_max = max((entry["priority"] for entry in case_entries), default=0.0)
        for entry in case_entries:
            for c_reason in entry["reasons"]:
                if c_reason not in reasons:
                    reasons.append(c_reason)
        score = max(file_score, int(case_max))
        items.append({"path": name, "engine": engine(path), "sha256": digest(path),
                      "previous_status": state, "previous_run": previous_key,
                      "priority": score, "reasons": reasons, "cases": case_entries})
    baseline_items = sorted(items, key=lambda item: (-item["priority"], item["path"]))
    return _score_plan_with_model(baseline_items, root, env=eff_env)


def learn(
    root: Path,
    *,
    env: str | None = None,
    mode: str = "shadow",
    min_samples: int = qa_rank.MIN_LABELED_SAMPLES,
    min_positives: int = qa_rank.MIN_POSITIVES,
    promote: bool = False,
    rollback: bool = False,
) -> Record:
    """Fit and evaluate a versioned ranking model from confirmed prior outcomes."""
    eff_env = _validate_env(env)
    if mode not in qa_rank.VALID_MODES:
        raise ValueError(f"Unsupported mode: {mode!r}")
    if type(min_samples) is not int or min_samples <= 0:
        raise ValueError("min_samples must be a positive integer")
    if type(min_positives) is not int or min_positives <= 0:
        raise ValueError("min_positives must be a positive integer")
    if rollback:
        return qa_rank.rollback_model(root)
    snapshot = qa_dataset.build_chronological_dataset(root, env=eff_env)
    requested_mode = "active" if promote else mode
    prev_reg = qa_rank.load_model_registry(root)
    artifact, card = qa_rank.train_and_evaluate(
        root,
        snapshot,
        mode=requested_mode,
        min_samples=min_samples,
        min_positives=min_positives,
        rollback_model_id=prev_reg.get("active_model_id"),
    )
    promoted = bool(promote and card.eligible and artifact.mode == "active")
    qa_rank.save_model_artifact(root, artifact)
    return {
        "model_card": asdict(card),
        "training_window": asdict(snapshot.window),
        "mode": artifact.mode,
        "promoted": promoted,
        "rollback_model_id": artifact.rollback_model_id,
        "metrics": artifact.metrics,
    }


def history(
    root: Path,
    paths: list[str] | None = None,
    *,
    case_id: str | None = None,
    env: str | None = None,
    limit: int = 30,
    rebuild: bool = False,
) -> Record:
    """Inspect project runs and per-case stability metrics (read-only unless rebuild=True)."""
    eff_env = _validate_env(env)
    if type(limit) is not int or limit <= 0:
        raise ValueError("limit must be a positive integer")
    rebuilt_info: Record | None = None
    if rebuild:
        rebuilt_info = qa_history.rebuild_index(root)
    allowed_paths = set(_files(root, paths)) if paths else None
    runs = qa_history.list_runs(root, limit=limit, env=eff_env)
    obs = qa_history.query_stability_observations(root, case_id=case_id, env=eff_env)
    if allowed_paths is not None:
        obs = [row for row in obs if row.get("file_path") in allowed_paths]
    metrics = qa_stability.summarize_stability(obs)
    cases = [
        {**m.to_dict(), "trust": key[3]}
        for key, m in metrics.items()
    ]
    out: Record = {"runs": runs, "cases": cases}
    if rebuilt_info is not None:
        out["rebuilt"] = rebuilt_info
    return out


def _trend(previous: str, current: str) -> str:
    if not previous:
        return "first_run"
    if previous == current:
        return "unchanged"
    if current == "blocked" or previous == "blocked":
        return "inconclusive"
    return "regression" if current == "failed" else "recovered"


def execute(
    root: Path,
    items: list[Record],
    timeout: int,
    *,
    env: str | None = None,
    revision: str | None = None,
    producer: str = "local",
    trust: str = "local",
) -> Record:
    if not 1 <= timeout <= 3600:
        raise ValueError("Timeout must be between 1 and 3600 seconds per file")
    if not items:
        raise ValueError("Empty QA plan")
    project_id = canonical_project_id(root)
    secret = project_secret(root, create=True)
    eff_env = _validate_env(env) or "local"
    eff_rev = revision or _resolve_revision(root)
    started = time.time_ns()
    started_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    results = []
    for item in items:
        begin = time.monotonic()
        outcome = run_file(root, item, timeout, project_id=project_id, secret=secret, env=eff_env)
        outcome["trend"] = _trend(item["previous_status"], outcome["status"])
        results.append({**item, **outcome, "duration_ms": round((time.monotonic() - begin) * 1000)})
    status, counts = _summary(results)
    binding = hashlib.sha256(
        json.dumps(
            [project_id, eff_env, eff_rev, sorted((r["path"], r.get("sha256", "")) for r in results)],
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()[:24]
    report: Record = {
        "schema": 2,
        "project": project_id,
        "started_ns": started,
        "started_utc": started_utc,
        "env": eff_env,
        "revision": eff_rev,
        "producer": producer,
        "trust": trust,
        "phase": "run",
        "purpose": "verification",
        "receipt_ref": "",
        "binding_digest": binding,
        "exclude_from_product_stats": False,
        "status": status,
        "counts": counts,
        "results": results,
    }
    report["payload_digest"] = _payload_digest(report)
    raw = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    if len(raw) > _MAX_REPORT:
        raise ValueError("QA report exceeds 8 MiB. Select a smaller suite.")
    key = f"{started}-{_hash(raw)}"
    folder = _store(root)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        pending = Path(staging) / "report"
        pending.write_bytes(raw)
        os.replace(pending, folder / (key + ".json"))
    qa_history.record_run(root, report, key, hashlib.sha256(raw).hexdigest())
    return review(root, key)


def _render(data: Record) -> str:
    if "plan" in data:
        return "\n".join(f"{row['priority']:>3}  {row['path']}  ({', '.join(row['reasons']) or 'baseline'})"
                         for row in data["plan"])
    if "runs" in data and "cases" in data:
        lines = [f"QA history  runs={len(data['runs'])}  cases={len(data['cases'])}"]
        for c in data["cases"]:
            lines.append(
                f"  {c['case_id']}  {c['state']}  n={c['support']}  fail={c['failures']}  "
                f"flips={c['flips']}  ci=[{c['wilson_low']},{c['wilson_high']}]"
            )
        return "\n".join(lines)
    if "model_card" in data:
        card = data["model_card"]
        return (
            f"QA learn  model={card['model_id']}  mode={data['mode']}  "
            f"eligible={card['eligible']}  lift={card['lift']}  brier={card['brier']}"
        )
    if "rolled_back" in data:
        return f"QA learn rollback  mode={data['mode']}  active={data.get('active_model_id')}"
    lines = [f"QA {data['status']}  {data['run_id']}", "  ".join(f"{k}={v}" for k, v in data["counts"].items())]
    for row in data["results"]:
        detail = data["feedback"].get(row["path"], row.get("reason", ""))
        lines.append(f"{row['status']:>7}  {row['path']}  {row['trend']}  {detail}".rstrip())
        if row["next_action"] != "none":
            lines.append(f"         Next: {row['next_action'].replace('_', ' ')}")
        lines.extend(f"         {case['status']}  {case['name']}" for case in row["cases"] if case["status"] != "passed")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="synapse-hub qa", description="Plan, run and review trusted local test suites.")
    commands = parser.add_subparsers(dest="action", required=True)
    preview = commands.add_parser("plan", help="Preview every file in priority order")
    preview.add_argument("paths", nargs="*", default=["tests"], help="Project-relative test targets")
    preview.add_argument("--changed", action="append", default=[], help="Prioritize impacted tests (repeatable)")
    preview.add_argument("--env", default=None, help="Filter history by execution environment")
    preview.add_argument("--json", action="store_true", help="Print JSON")

    run = commands.add_parser("run", help="Run trusted project tests and save the evidence")
    run.add_argument("paths", nargs="*", default=["tests"], help="Project-relative test targets")
    run.add_argument("--changed", action="append", default=[], help="Prioritize impacted tests (repeatable)")
    run.add_argument("--env", default=None, help="Execution environment label")
    run.add_argument("--timeout", type=int, default=120, help="Seconds per test file")
    run.add_argument("--json", action="store_true", help="Print JSON")

    inspect = commands.add_parser("review", help="Read a saved report")
    inspect.add_argument("run_id", nargs="?", help="Defaults to the latest local run")
    inspect.add_argument("--json", action="store_true", help="Print JSON")

    classify = commands.add_parser("feedback", help="Classify one failed or blocked file, case or cluster")
    classify.add_argument("run_id", help="Run identifier")
    classify.add_argument("--test", default=None, help="Relative test file recorded in the report")
    classify.add_argument("--case", default=None, help="Optional native case_id recorded in the report")
    classify.add_argument("--cluster", default=None, help="Optional failure cluster_id reported by qa review")
    classify.add_argument("--label", required=True, choices=_TRIAGE_LABELS, help="Failure classification")
    classify.add_argument("--reviewer", default="local", help="Reviewer identity for triage provenance")
    classify.add_argument("--supersedes", default=None, help="Prior triage_id being explicitly corrected")
    classify.add_argument("--json", action="store_true", help="Print JSON")

    hist = commands.add_parser("history", help="Inspect case stability and run history")
    hist.add_argument("paths", nargs="*", default=[], help="Optional project-relative test targets")
    hist.add_argument("--case", default=None, help="Filter by logical case_id")
    hist.add_argument("--env", default=None, help="Filter by execution environment")
    hist.add_argument("--limit", type=int, default=30, help="Maximum number of runs to return")
    hist.add_argument("--rebuild", action="store_true", help="Rebuild disposable SQLite index from verified reports")
    hist.add_argument("--json", action="store_true", help="Print JSON")

    learner = commands.add_parser("learn", help="Train, evaluate, promote or roll back ranking weights")
    learner.add_argument("--env", default=None, help="Filter training history by execution environment")
    learner.add_argument("--mode", choices=("shadow", "active", "disabled"), default="shadow", help="Target ranking mode")
    learner.add_argument("--min-samples", type=int, default=qa_rank.MIN_LABELED_SAMPLES, help="Minimum labeled attempts")
    learner.add_argument("--min-positives", type=int, default=qa_rank.MIN_POSITIVES, help="Minimum confirmed defect positives")
    learner.add_argument("--promote", action="store_true", help="Promote to active mode if all forward gates pass")
    learner.add_argument("--rollback", action="store_true", help="Roll back to previous valid model or rules baseline")
    learner.add_argument("--json", action="store_true", help="Print JSON")
    args = parser.parse_args(argv)
    root = Path.cwd().resolve()
    try:
        data, exit_code = qa_routes.dispatch(args.action, args, root)
        print(json.dumps(data, ensure_ascii=False) if args.json else _render(data))
        return exit_code
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}) if args.json else f"QA error: {exc}")
        return 2


def _register_default_routes() -> None:
    def _route_plan(args: Any, root: Path) -> tuple[Record, int]:
        return {"plan": plan(root, args.paths, args.changed, env=getattr(args, "env", None))}, 0

    def _route_run(args: Any, root: Path) -> tuple[Record, int]:
        env = getattr(args, "env", None)
        data = execute(root, plan(root, args.paths, args.changed, env=env), args.timeout, env=env)
        return data, qa_routes.exit_for_status(data)

    def _route_review(args: Any, root: Path) -> tuple[Record, int]:
        data = review(root, args.run_id)
        return data, qa_routes.exit_for_status(data)

    def _route_feedback(args: Any, root: Path) -> tuple[Record, int]:
        return feedback(
            root,
            args.run_id,
            getattr(args, "test", None),
            args.label,
            case_id=getattr(args, "case", None),
            cluster_id=getattr(args, "cluster", None),
            reviewer=getattr(args, "reviewer", "local"),
            supersedes=getattr(args, "supersedes", None),
        ), 0

    def _route_history(args: Any, root: Path) -> tuple[Record, int]:
        return history(
            root,
            getattr(args, "paths", None),
            case_id=getattr(args, "case", None),
            env=getattr(args, "env", None),
            limit=getattr(args, "limit", 30),
            rebuild=bool(getattr(args, "rebuild", False)),
        ), 0

    def _route_learn(args: Any, root: Path) -> tuple[Record, int]:
        return learn(
            root,
            env=getattr(args, "env", None),
            mode=getattr(args, "mode", "shadow"),
            min_samples=getattr(args, "min_samples", qa_rank.MIN_LABELED_SAMPLES),
            min_positives=getattr(args, "min_positives", qa_rank.MIN_POSITIVES),
            promote=bool(getattr(args, "promote", False)),
            rollback=bool(getattr(args, "rollback", False)),
        ), 0

    for name, fn in (
        ("plan", _route_plan),
        ("run", _route_run),
        ("review", _route_review),
        ("feedback", _route_feedback),
        ("history", _route_history),
        ("learn", _route_learn),
    ):
        qa_routes.register_route(name, fn)


_register_default_routes()


if __name__ == "__main__":
    raise SystemExit(main())
