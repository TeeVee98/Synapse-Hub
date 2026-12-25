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

from tools.orchestration.qa_case import canonical_project_id, project_secret, sanitize_report_projection
from tools.orchestration.qa_execution import confined, digest, engine, run_file
from tools.orchestration import qa_dataset, qa_history, qa_rank, qa_routes, qa_stability
from tools.orchestration.qa_diagnosis import (
    Triage,
    _TO_LEGACY_LABEL,
    _active_triage_heads,
    _append_triage_entry,
    _apply_triage_overrides_to_maps,
    _build_diagnoses_for_report,
    _evaluate_triage_quality,
    _resolve_triage_target,
    load_triage_ledger,
)

Record = dict[str, Any]
_RUN = re.compile(r"[0-9]{19}-[a-f0-9]{20}")
_ENV_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")
_LABELS = ("defect", "flaky", "environment")
_TRIAGE_LABELS = ("defect", "flaky", "environment", "product", "automation", "data", "unknown")
_HEAL_POLICIES = ("off", "local", "draft-pr")
_HEAL_AUTHORITIES = ("none", "local-only", "draft-pr")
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
    out = sanitize_report_projection({**data, "feedback": feedback_map, "run_id": key}, secret=project_secret(root, create=False))
    if data.get("schema") == 2 or case_feedback_map:
        out["case_feedback"] = case_feedback_map
    if data.get("schema") == 2:
        diagnoses = _build_diagnoses_for_report(out)
        triage_rows = load_triage_ledger(root, key)
        out["diagnoses"] = diagnoses
        out["triage"] = triage_rows
        out["diagnosis_quality"] = _evaluate_triage_quality(diagnoses, triage_rows)
        _apply_triage_overrides_to_maps(out, triage_rows, feedback_map, case_feedback_map)
        out_results = out.get("results")
        if isinstance(out_results, list):
            for row in out_results:
                row["next_action"] = _next_action(row, feedback_map.get(row["path"], ""))
    return out


def _write_label_once(target: Path, label: str) -> None:
    try:
        with target.open("x", encoding="utf-8") as stream:
            stream.write(label)
    except FileExistsError as exc:
        if target.read_text(encoding="utf-8") != label:
            raise ValueError("This result was already classified") from exc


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
        target_prev = next((e for e in existing if str(e.get("triage_id") or "") == supersedes), None)
        if target_prev is None:
            raise ValueError(f"Invalid supersedes triage ID: {supersedes}")
        if not trusted and bool(target_prev.get("trusted", False)):
            raise ValueError("Untrusted override cannot supersede a trusted decision")
        already_superseded = {str(e["supersedes"]) for e in existing if e.get("supersedes") and bool(e.get("trusted", False))}
        if trusted and supersedes in already_superseded:
            raise ValueError(f"Cannot supersede an already-superseded decision: {supersedes}")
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
        "project": str(data.get("project") or canonical_project_id(resolved)),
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
    proj_id = canonical_project_id(root)
    by_case: dict[str, list[dict[str, Any]]] = {}
    for item in obs:
        if item.get("file_path") in selected:
            by_case.setdefault(str(item["case_id"]), []).append(item)
    stab_map: dict[str, Any] = {}
    for cid, rows in by_case.items():
        cohort = qa_stability.select_comparable_cohort(rows, case_id=cid, project=proj_id, env=env)
        if cohort.accepted:
            stab_map[cid] = qa_stability.evaluate_case_stability(cid, cohort.observations, env=env or "", revision=cohort.revision)
        else:
            raw_metrics = qa_stability.evaluate_case_stability(cid, rows, env=env or "")
            stab_map[cid] = qa_stability.StabilityMetrics(**{**raw_metrics.to_dict(), "state": "insufficient"})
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


def _load_active_or_shadow_model(root: Path, *, env: str | None = None) -> tuple[str, qa_rank.ModelArtifact | None]:
    reg = qa_rank.load_model_registry(root, env=env)
    mode = str(reg.get("mode") or "disabled")
    if mode not in ("shadow", "active"):
        return "rules", None
    artifact = qa_rank.load_model_artifact(root, model_id=reg.get("active_model_id"), env=env)
    if artifact is None:
        return "rules", None
    if mode == "active" and (not bool(artifact.metrics.get("eligible")) or qa_rank.is_model_stale_for_labels(root, artifact)):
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
    ranking_mode, artifact = _load_active_or_shadow_model(root, env=env)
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


def _validate_changed_inputs(root: Path, changed: list[str]) -> tuple[set[str], list[str]]:
    from tools.core.test_impact import normalize_change_inventory, validate_relative_change_path

    if not changed:
        return set(), []
    entries = normalize_change_inventory(changed)
    raw_paths: list[str] = []
    impacted: set[str] = set()
    for entry in entries:
        clean = validate_relative_change_path(entry.path)
        raw_paths.append(clean)
        resolved = confined(root, clean)
        impacted.add(resolved.relative_to(root).as_posix())
        if entry.old_path:
            raw_paths.append(validate_relative_change_path(entry.old_path))
    return impacted, sorted(set(raw_paths))


def _load_project_trace_links(root: Path, *, env: str | None = None) -> dict[str, list[str]]:
    import sqlite3
    from contextlib import closing

    db_path = qa_history.index_path(root)
    if not db_path.is_file():
        return {}
    proj_id = canonical_project_id(root)
    try:
        with closing(sqlite3.connect(str(db_path), timeout=5.0)) as db:
            rows = qa_history.query_business_trace_edges_db(db, project=proj_id, env=env)
    except (OSError, sqlite3.Error, ValueError):
        return {}
    links: dict[str, list[str]] = {}
    for row in rows:
        prov = str(row.get("provenance") or "").strip().replace("\\", "/")
        cid = str(row.get("case_id") or "").strip().replace("\\", "/")
        if not prov or not cid:
            continue
        links.setdefault(prov, [])
        if cid not in links[prov]:
            links[prov].append(cid)
    return links


def build_change_impact_set(
    root: Path,
    paths: list[str],
    changed: list[Any],
    *,
    base_rev: str = "",
    candidate_sha: str = "",
    env: str | None = None,
    trace_links: dict[str, list[str]] | None = None,
) -> Record:
    """Build a project-scoped ImpactSet unioning graph matches and reviewed business trace edges."""
    from tools.core.test_impact import build_impact_inventory

    eff_env = _validate_env(env)
    resolved_root = Path(root).resolve()
    candidates = _files(resolved_root, paths)
    merged_links: dict[str, list[str]] = _load_project_trace_links(resolved_root, env=eff_env)
    if trace_links:
        for src, targets in trace_links.items():
            key = str(src).strip().replace("\\", "/")
            bucket = merged_links.setdefault(key, [])
            for tgt in targets:
                norm_tgt = str(tgt).strip().replace("\\", "/")
                if norm_tgt and norm_tgt not in bucket:
                    bucket.append(norm_tgt)
    inv = build_impact_inventory(
        str(resolved_root),
        changed,
        base_rev=base_rev,
        candidate_sha=candidate_sha or _resolve_revision(resolved_root),
        trace_links=merged_links,
        all_tests=candidates,
    )
    selected_tests = sorted(set(inv.direct_tests) | set(inv.indirect_tests) | set(inv.trace_tests))
    return {
        "base_rev": inv.base_rev,
        "candidate_sha": inv.candidate_sha,
        "status": inv.status,
        "evidence_digest": inv.evidence_digest,
        "unmatched": len(inv.unmatched_changes),
        "unmatched_changes": list(inv.unmatched_changes),
        "entries": [asdict(e) for e in inv.entries],
        "direct_tests": list(inv.direct_tests),
        "indirect_tests": list(inv.indirect_tests),
        "trace_tests": list(inv.trace_tests),
        "selected_tests": selected_tests,
        "candidate_inventory": candidates,
        "fallback_full_suite": inv.fallback_full_suite,
        "fallback_reason": inv.fallback_reason,
    }


def plan_regression_scope(
    root: Path,
    paths: list[str],
    changed: list[Any],
    *,
    env: str | None = None,
    role: str = "",
    candidate_sha: str = "",
    budget_ms: int | None = None,
    allow_reduction: bool = False,
    floor_inputs: dict[str, Any] | None = None,
    durations_ms: dict[str, int] | None = None,
) -> Record:
    """Compose M21 ImpactSet, M22 RegressionFloor, and ranking order (full suite default)."""
    from tools.orchestration import qa_policy

    resolved_root = Path(root).resolve()
    eff_sha = candidate_sha or _resolve_revision(resolved_root)
    impact = build_change_impact_set(resolved_root, paths, changed, candidate_sha=eff_sha, env=env)
    fi = floor_inputs or {}
    pol = qa_policy.RegressionFloorPolicy(
        project=canonical_project_id(resolved_root),
        env=env or "",
        role=role,
        candidate_sha=eff_sha,
        budget_ms=budget_ms,
        smoke_tests=tuple(str(x) for x in fi.get("smoke_tests", ())),
        recovery_tests=tuple(str(x) for x in fi.get("recovery_tests", ())),
        contract_consumers=tuple(str(x) for x in fi.get("contract_consumers", ())),
        permission_tests=tuple(str(x) for x in fi.get("permission_tests", ())),
        high_severity_failures=tuple(str(x) for x in fi.get("high_severity_failures", ())),
        changed_permissions=bool(fi.get("changed_permissions", False)),
    )
    floor = qa_policy.evaluate_regression_floor(
        pol,
        impact["candidate_inventory"],
        durations_ms=durations_ms,
        impact_set=impact,
        allow_reduction=allow_reduction,
    )
    selected_set = set(floor.mandatory_files) | set(floor.optional_files)
    ordered_full = plan(resolved_root, paths, changed, env=env)
    ordered_selected = [item for item in ordered_full if item["path"] in selected_set]
    return {
        "candidate_sha": eff_sha,
        "evidence_digest": floor.evidence_digest,
        "status": floor.status,
        "impact": impact,
        "floor": {
            **asdict(floor),
            "mandatory_files": list(floor.mandatory_files),
            "optional_files": list(floor.optional_files),
            "excluded_files": list(floor.excluded_files),
            "block_reasons": list(floor.block_reasons),
            "pinned_reasons": {k: list(v) for k, v in floor.pinned_reasons.items()},
        },
        "selected_files": sorted(selected_set),
        "ordered_plan": ordered_selected,
    }


_VALID_SELECTION_MODES = ("full", "mandatory", "shadow")


def explain_regression_scope(
    root: Path,
    paths: list[str],
    changed: list[Any],
    *,
    base_rev: str = "",
    candidate_sha: str = "",
    env: str = "local",
    role: str = "qa",
    budget_ms: int | None = None,
    selection_mode: str = "full",
    floor_inputs: dict[str, Any] | None = None,
    durations_ms: dict[str, int] | None = None,
) -> Record:
    """Explain per-file reasons, excluded inventory, runtime estimate, risk floor, and separate shadow rank."""
    if selection_mode not in _VALID_SELECTION_MODES:
        raise ValueError(f"Unsupported selection_mode: {selection_mode}")
    resolved_root = Path(root).resolve()
    eff_sha = candidate_sha or _resolve_revision(resolved_root)
    allow_red = selection_mode == "mandatory"
    scoped = plan_regression_scope(
        resolved_root,
        paths,
        changed,
        env=env,
        role=role,
        candidate_sha=eff_sha,
        budget_ms=budget_ms,
        allow_reduction=allow_red,
        floor_inputs=floor_inputs,
        durations_ms=durations_ms,
    )
    floor = scoped["floor"]
    impact = scoped["impact"]
    pinned_reasons: dict[str, list[str]] = floor["pinned_reasons"]
    impacted_set = set(impact["selected_tests"])
    approved_scope = sorted(scoped["selected_files"])
    excluded_inventory = sorted(floor["excluded_files"])
    file_reasons: dict[str, list[str]] = {}
    for fp in impact["candidate_inventory"]:
        reasons = list(pinned_reasons.get(fp, ()))
        if fp in impacted_set and "impacted" not in reasons:
            reasons.append("impacted")
        if fp in excluded_inventory:
            reasons.append("excluded_untouched")
        elif not reasons:
            reasons.append("full_suite_default" if floor["full_suite_enforced"] else "selected")
        file_reasons[fp] = reasons

    dur_map = durations_ms or {}
    runtime_estimate_ms = sum(max(0, int(dur_map.get(fp, 0))) for fp in approved_scope)
    source_revisions = {"base_rev": str(base_rev or ""), "candidate_sha": eff_sha}

    try:
        shadow_cmp = qa_rank.evaluate_shadow_ranking(
            resolved_root,
            eval_samples=(),
            candidate_sha=eff_sha,
            env=env,
            budget_ms=budget_ms,
        )
        shadow_result: Record = {
            "mode": shadow_cmp.mode,
            "status": shadow_cmp.status,
            "model_version": shadow_cmp.model_version,
            "training_cutoff": shadow_cmp.training_cutoff,
            "fallback_to_deterministic": shadow_cmp.fallback_to_deterministic,
            "fallback_reason": shadow_cmp.fallback_reason,
            "shadow_order": list(shadow_cmp.shadow_order),
            "baseline_order": list(shadow_cmp.baseline_order),
            "merged_into_approved": False,
        }
    except (OSError, ValueError, KeyError, TypeError):
        shadow_result = {
            "mode": "deterministic_fallback",
            "status": "deterministic_fallback",
            "model_version": "rules_baseline",
            "training_cutoff": "",
            "fallback_to_deterministic": True,
            "fallback_reason": "history_unavailable",
            "shadow_order": [],
            "baseline_order": [],
            "merged_into_approved": False,
        }

    policy_payload = {
        "selection_mode": selection_mode,
        "env": env,
        "role": role,
        "budget_ms": budget_ms,
        "source_revisions": source_revisions,
        "approved_scope": approved_scope,
        "excluded_inventory": excluded_inventory,
        "floor_digest": floor["evidence_digest"],
    }
    policy_digest = hashlib.sha256(
        json.dumps(policy_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    return {
        "selection_mode": selection_mode,
        "approved_scope": approved_scope,
        "excluded_inventory": excluded_inventory,
        "file_reasons": file_reasons,
        "runtime_estimate_ms": runtime_estimate_ms,
        "risk_floor": floor,
        "source_revisions": source_revisions,
        "shadow_result": shadow_result,
        "policy_digest": policy_digest,
        "impact": impact,
    }


def plan(root: Path, paths: list[str], changed: list[str], *, env: str | None = None) -> list[Record]:
    """Order the full selection using project impact and the latest result per file and case."""
    eff_env = _validate_env(env)
    selected = _files(root, paths)
    impacted, lookup_paths = _validate_changed_inputs(root, changed)
    if lookup_paths:
        from tools.core.test_impact import get_impacted_test_files
        try:
            impacted.update(get_impacted_test_files(lookup_paths, str(root)))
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
    items: list[Record] = []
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
        return qa_rank.rollback_model(root, env=eff_env)
    snapshot = qa_dataset.build_chronological_dataset(root, env=eff_env)
    requested_mode = "active" if promote else mode
    prev_reg = qa_rank.load_model_registry(root, env=eff_env)
    artifact, card = qa_rank.train_and_evaluate(
        root,
        snapshot,
        mode=requested_mode,
        min_samples=min_samples,
        min_positives=min_positives,
        rollback_model_id=prev_reg.get("active_model_id"),
        source_digest=qa_dataset.reconcile_effective_labels(root).source_digest,
    )
    promoted = bool(promote and card.eligible and artifact.mode == "active")
    qa_rank.save_model_artifact(root, artifact, env=eff_env)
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
    metrics = qa_stability.summarize_platform_history(obs, project=canonical_project_id(root), env=eff_env)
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
    return qa_routes.render_qa_output(data)


def _add_extended_parsers(commands: Any) -> None:
    sync = commands.add_parser("sync", help="Synchronize offline QA evidence with a shared service")
    sync.add_argument("--action", dest="sync_op", choices=("status", "bind", "push", "pull", "sync", "rebuild", "knowledge"), default="status", help="Synchronization operation")
    sync.add_argument("--project", default=None, help="Project scope identifier (for bind)")
    sync.add_argument("--service-dir", default=None, help="Shared evidence service storage directory (for bind)")
    sync.add_argument("--principal", default=None, help="Authenticated principal identifier (for bind)")
    sync.add_argument("--key-id", default=None, help="Signing key identifier (for bind)")
    sync.add_argument("--max-staleness", type=int, default=300, help="Replica staleness threshold in seconds")
    sync.add_argument("--lake-db", default=None, help="Optional FederatedKnowledgeLake SQLite path")
    sync.add_argument("--json", action="store_true", help="Print JSON")

    dash = commands.add_parser("dashboard", help="Render or inspect a read-only Quality Command Center view")
    dash.add_argument("--project", default=None, help="Project scope identifier")
    dash.add_argument("--build", default=None, help="Filter by build identifier")
    dash.add_argument("--branch", default=None, help="Filter by branch name")
    dash.add_argument("--engine", default=None, help="Filter by test engine")
    dash.add_argument("--status", choices=("passed", "failed", "skipped", "blocked"), default=None, help="Filter by case status")
    dash.add_argument("--page", type=int, default=1, help="One-based page number")
    dash.add_argument("--page-size", type=int, default=50, help="Runs per page (1-500)")
    dash.add_argument("--max-staleness", type=int, default=300, help="Staleness threshold in seconds")
    dash.add_argument("--export", default=None, help="Export standalone read-only HTML file")
    dash.add_argument("--json", action="store_true", help="Print JSON")

    defects = commands.add_parser("defects", help="Manage Jira defect promotion, lifecycle sync and retest receipts")
    defects.add_argument("--action", dest="defects_op", choices=("status", "sync", "hook", "retest", "pause", "resume", "reconcile"), default="status", help="Defect lifecycle operation")
    defects.add_argument("--project", default=None, help="Project scope identifier")
    defects.add_argument("--jira-project", default=None, help="Target Jira project key")
    defects.add_argument("--fingerprint", default=None, help="Occurrence group fingerprint (for reconcile)")
    defects.add_argument("--issue-key", default=None, help="Jira issue key (for reconcile)")
    defects.add_argument("--poll-limit", type=int, default=50, help="Maximum lifecycle events to process per sync")
    defects.add_argument("--json", action="store_true", help="Print JSON")

    incident = commands.add_parser("incident", help="Sanitize incidents, manage regression drafts and kill switches")
    incident.add_argument("--action", dest="incident_op", choices=("status", "ingest", "propose", "merge", "disable", "enable", "quarantine", "revoke"), default="status", help="Production learning operation")
    incident.add_argument("--project", default=None, help="Project scope identifier")
    incident.add_argument("--input", default=None, help="Approved incident export JSON path (for ingest)")
    incident.add_argument("--incident-id", default=None, help="Sanitized incident identifier")
    incident.add_argument("--red-sha", default=None, help="Known-bad snapshot revision SHA")
    incident.add_argument("--green-sha", default=None, help="Fixed snapshot revision SHA")
    incident.add_argument("--oracle", default=None, help="Expected independent oracle contract")
    incident.add_argument("--merged-case", default=None, help="Merged regression case identifier")
    incident.add_argument("--reviewer", default=None, help="Reviewer identity for merge lineage")
    incident.add_argument("--merge-sha", default=None, help="Reviewed merge commit SHA")
    incident.add_argument("--red-dir", default=None, help="Known-bad snapshot directory for propose")
    incident.add_argument("--green-dir", default=None, help="Fixed snapshot directory for propose")
    incident.add_argument("--oracle-catalog", default=None, help="Optional oracle catalog JSON path for ingest")
    incident.add_argument("--json", action="store_true", help="Print JSON")

    cycle = commands.add_parser("cycle", help="Inspect, start or resume closed-loop QA orchestration cycles")
    cycle.add_argument("--action", dest="cycle_op", choices=("status", "start", "resume"), default="status", help="Cycle operation")
    cycle.add_argument("--project", default=None, help="Project scope identifier")
    cycle.add_argument("--cycle-id", default=None, help="Cycle identifier")
    cycle.add_argument("--build-sha", default=None, help="Candidate build SHA")
    cycle.add_argument("--target", default=None, help="Target environment or channel")
    cycle.add_argument("--max-attempts", type=int, default=2, help="Maximum retry attempts")
    cycle.add_argument("--shadow", action="store_true", help="Evaluate gate in shadow mode")
    cycle.add_argument("--json", action="store_true", help="Print JSON")

    gate = commands.add_parser("gate", help="Evaluate and verify deterministic release-policy decisions")
    gate.add_argument("--action", dest="gate_op", choices=("status", "evaluate", "verify-decision"), default="status", help="Gate operation")
    gate.add_argument("--project", default=None, help="Project scope identifier")
    gate.add_argument("--build-sha", default=None, help="Candidate build SHA")
    gate.add_argument("--artifact-digest", default=None, help="Candidate artifact SHA-256 digest")
    gate.add_argument("--source-ref", default=None, help="Source Git ref")
    gate.add_argument("--target", default=None, help="Target release channel or environment")
    gate.add_argument("--attempt", default=None, help="Run attempt identifier")
    gate.add_argument("--evidence", default=None, help="CandidateEvidence JSON path")
    gate.add_argument("--policy", default=None, help="ReleasePolicy JSON path")
    gate.add_argument("--decision-id", default=None, help="Persisted decision identifier")
    gate.add_argument("--destination", default=None, help="Destination publisher identifier")
    gate.add_argument("--shadow", action="store_true", help="Record shadow decision without blocking")
    gate.add_argument("--json", action="store_true", help="Print JSON")

    _add_v81_parsers(commands)


def _add_v81_parsers(commands: Any) -> None:
    harness = commands.add_parser("harness", help="Inspect, validate, evolve, manage library, report, promote, federate, or evaluate pilot")
    harness.add_argument("harness_op", nargs="?", choices=("inspect", "validate", "evolve", "library", "report", "promote", "federate", "pilot"), default="inspect", help="Harness operation")
    harness.add_argument("--surface-root", default=".", help="Project-relative directory to inspect")
    harness.add_argument("--policy-hash", default="v8.1.0-default", help="Active policy hash binding")
    harness.add_argument("--mode", choices=("full", "names"), default="full", help="Leak scan mode")
    harness.add_argument("--k", type=int, default=1, help="Replica count for evolve (R=4k, P=3k)")
    harness.add_argument("--loop-mode", choices=("agg", "seq"), default="agg", help="Evolution topology mode")
    harness.add_argument("--dry-run", action="store_true", help="Run deterministic zero-token dry-run evolution (default)")
    harness.add_argument("--live", action="store_true", help="Opt into live model-backed evolution (requires SYNAPSE_HARNESS_EVOLVE=1)")
    harness.add_argument("--seed", type=int, default=42, help="Seed for blind Tier-2 anonymized shuffling")
    harness.add_argument("--max-cost-usd", type=float, default=1.0, help="Hard USD ceiling for evolution budget ledger")
    harness.add_argument("--library-action", choices=("list", "prune", "replay"), default="list", help="Causal library action")
    harness.add_argument("--domain", default=None, help="Optional QA domain filter for causal library")
    harness.add_argument("--library-root", default=".synapse/runtime/harness_library", help="Project-relative causal library directory")
    harness.add_argument("--prefix-limit", type=int, default=None, help="Optional exclusive task_seq bound for prefix-safe reads")
    harness.add_argument("--runs-file", default=None, help="Optional project-relative JSON list of run summaries for harness report")
    harness.add_argument("--draft-file", default=None, help="Project-relative PromotionDraft JSON for read-only verification")
    harness.add_argument("--bundle-file", default=None, help="Project-relative FederationBundle JSON for opt-in preview")
    harness.add_argument("--manifest-file", default=None, help="Project-relative held-out pilot manifest JSON")
    harness.add_argument("--opt-in", action="store_true", help="Explicit opt-in required for anonymized federation")
    harness.add_argument("--project", default="local", help="Target project scope for opt-in federation import")
    harness.add_argument("--json", action="store_true", help="Print JSON")

    guide = commands.add_parser("guide", help="Advisory bilingual QA intake, workflow preview, 5-line run brief and weekly comparison")
    guide.add_argument("--goal", action="append", default=[], help="Repeatable natural-language QA goal (max 5)")
    guide.add_argument("--role", default=None, help="Optional QA role (manual, starter, sdet, architect)")
    guide.add_argument("--scope", default=None, help="Optional access/tool scope (chat-only, files-only, execution-authorized)")
    guide.add_argument("--desired-result", default=None, help="Optional desired outcome")
    guide.add_argument("--monthly-runs", action="append", type=int, default=[], help="Optional monthly runs per goal in goal order")
    guide.add_argument("--minutes", action="append", type=int, default=[], help="Optional minutes per run in goal order")
    guide.add_argument("--run-id", default=None, help="Explicit saved run ID for 5-line verified brief")
    guide.add_argument("--weekly", action="store_true", help="Compare the last two UTC weeks on demand")
    guide.add_argument("--env", default=None, help="Target environment (required for --weekly)")
    guide.add_argument("--locale", choices=("en", "vi"), default="en", help="Output language")
    guide.add_argument("--json", action="store_true", help="Print JSON")

    _add_v91_parsers(commands)


def _add_v91_parsers(commands: Any) -> None:
    net = commands.add_parser("network", help="Manage Global Knowledge Network policy, preview, quarantine, and opt-in exchange")
    net.add_argument(
        "network_op",
        nargs="?",
        choices=("status", "preview", "subscribe", "submit", "pull", "verify", "withdraw", "disable"),
        default="status",
        help="Network operation",
    )
    net.add_argument("--lesson", default=None, help="Local lesson identifier for preview")
    net.add_argument("--audience", choices=("private", "organization", "community"), default="community", help="Target sharing audience")
    net.add_argument(
        "--domain",
        default="web_pom",
        help="QA domain filter or preview domain (web_pom, api_contract, flaky_triage, manual_rbt, security_dast)",
    )
    net.add_argument("--trigger", default="after_list_refresh", help="Catalog trigger enum for preview")
    net.add_argument("--check", default="repeat_permission_check", help="Catalog check enum for preview")
    net.add_argument("--expected", default="forbidden_action_stays_denied", help="Catalog expected enum for preview")
    net.add_argument("--support-band", choices=("single", "multiple"), default="single", help="Support band for preview")
    net.add_argument("--preview", default=None, help="Preview ID required for submit")
    net.add_argument("--item", default=None, help="Quarantined item digest for local verify")
    net.add_argument("--receipt", default=None, help="Contribution receipt or card digest for withdraw")
    net.add_argument("--policy-file", default=None, help="Optional project-relative trusted sharing policy JSON")
    net.add_argument("--json", action="store_true", help="Print JSON")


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
    run.add_argument("--heal", choices=_HEAL_POLICIES, default="off", help="Opt-in isolated locator healing mode")
    run.add_argument("--heal-authority", choices=_HEAL_AUTHORITIES, default="none", help="Explicit healing proposal authority")
    run.add_argument("--json", action="store_true", help="Print JSON")
    run.add_argument("--distributed", help="Create or merge a named shadow run")
    run.add_argument("--project", help="Allowed project for shadow evidence")
    run.add_argument("--workers", type=int, help="Shadow worker budget (default 2)")
    run.add_argument("--merge", action="store_true", help="Verify delivered shadow evidence")

    worker = commands.add_parser("worker", help="Pull one signed pytest shadow assignment")
    worker.add_argument("--distributed", required=True, help="Shadow run identifier")
    worker.add_argument("--project", required=True, help="Allowed project for shadow evidence")
    worker.add_argument("--slot", type=int, required=True, help="One-based worker slot")
    worker.add_argument("--timeout", type=int, default=120, help="Seconds per test file")
    worker.add_argument("--json", action="store_true", help="Print JSON")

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

    _add_extended_parsers(commands)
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
    qa_routes.register_platform_routes(
        plan_fn=plan,
        execute_fn=execute,
        review_fn=review,
        feedback_fn=feedback,
        history_fn=history,
        learn_fn=learn,
        min_samples=qa_rank.MIN_LABELED_SAMPLES,
        min_positives=qa_rank.MIN_POSITIVES,
    )


_register_default_routes()


if __name__ == "__main__":
    raise SystemExit(main())
