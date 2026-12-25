# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
"""Change-impact inventory, regression floor planning, and scope explanation helpers."""

from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from typing import Any

from tools.orchestration import qa_history, qa_rank
from tools.orchestration.qa_case import canonical_project_id

Record = dict[str, Any]


def _latest_feature_map(root: Path, *, env: str | None) -> dict[str, dict[str, float]]:
    import time
    from tools.orchestration import qa_dataset

    snap = qa_dataset.build_chronological_dataset(root, env=env)
    all_samples = list(snap.labeled) + list(snap.unlabeled)
    all_samples.sort(key=lambda s: (s.started_ns, s.run_id, s.case_id))
    by_case: dict[str, dict[str, float]] = {}
    for sample in all_samples:
        by_case[sample.case_id] = dict(sample.features)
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


def _validate_changed_inputs(root: Path, changed: list[str]) -> tuple[set[str], list[str]]:
    from tools.core.test_impact import normalize_change_inventory, validate_relative_change_path
    from tools.orchestration.qa_execution import confined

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


def _validate_env(env: str | None) -> str | None:
    if env is None:
        return None
    import re
    clean = str(env).strip()
    if not clean or not re.match(r"^[A-Za-z0-9_.:/-]{1,128}$", clean):
        raise ValueError("Invalid environment label")
    return clean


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
    files_fn: Any = None,
    resolve_revision_fn: Any = None,
    validate_env_fn: Any = None,
) -> Record:
    """Build a project-scoped ImpactSet unioning graph matches and reviewed business trace edges."""
    from tools.core.test_impact import build_impact_inventory

    eff_env = (validate_env_fn or _validate_env)(env)
    resolved_root = Path(root).resolve()
    candidates = files_fn(resolved_root, paths) if files_fn is not None else []
    eff_sha = candidate_sha or (resolve_revision_fn(resolved_root) if resolve_revision_fn is not None else "unknown")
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
        candidate_sha=eff_sha,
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
    files_fn: Any = None,
    resolve_revision_fn: Any = None,
    validate_env_fn: Any = None,
    plan_fn: Any = None,
) -> Record:
    """Compose M21 ImpactSet, M22 RegressionFloor, and ranking order (full suite default)."""
    from tools.orchestration import qa_policy

    resolved_root = Path(root).resolve()
    eff_sha = candidate_sha or (resolve_revision_fn(resolved_root) if resolve_revision_fn is not None else "unknown")
    impact = build_change_impact_set(
        resolved_root,
        paths,
        changed,
        candidate_sha=eff_sha,
        env=env,
        files_fn=files_fn,
        resolve_revision_fn=resolve_revision_fn,
        validate_env_fn=validate_env_fn,
    )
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
    ordered_full = plan_fn(resolved_root, paths, changed, env=env) if plan_fn is not None else []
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


def _build_scope_file_reasons(
    candidate_inventory: list[str],
    pinned_reasons: dict[str, list[str]],
    impacted_set: set[str],
    excluded_inventory: list[str],
    full_suite_enforced: bool,
) -> dict[str, list[str]]:
    file_reasons: dict[str, list[str]] = {}
    for fp in candidate_inventory:
        reasons = list(pinned_reasons.get(fp, ()))
        if fp in impacted_set and "impacted" not in reasons:
            reasons.append("impacted")
        if fp in excluded_inventory:
            reasons.append("excluded_untouched")
        elif not reasons:
            reasons.append("full_suite_default" if full_suite_enforced else "selected")
        file_reasons[fp] = reasons
    return file_reasons


def _evaluate_shadow_ranking_safe(
    resolved_root: Path,
    eff_sha: str,
    env: str,
    budget_ms: int | None,
) -> Record:
    try:
        shadow_cmp = qa_rank.evaluate_shadow_ranking(
            resolved_root,
            eval_samples=(),
            candidate_sha=eff_sha,
            env=env,
            budget_ms=budget_ms,
        )
        return {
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
        return {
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
    valid_selection_modes: tuple[str, ...] = ("full", "mandatory", "shadow"),
    files_fn: Any = None,
    resolve_revision_fn: Any = None,
    validate_env_fn: Any = None,
    plan_fn: Any = None,
) -> Record:
    """Explain per-file reasons, excluded inventory, runtime estimate, risk floor, and separate shadow rank."""
    if selection_mode not in valid_selection_modes:
        raise ValueError(f"Unsupported selection_mode: {selection_mode}")
    resolved_root = Path(root).resolve()
    eff_sha = candidate_sha or (resolve_revision_fn(resolved_root) if resolve_revision_fn is not None else "unknown")
    scoped = plan_regression_scope(
        resolved_root,
        paths,
        changed,
        env=env,
        role=role,
        candidate_sha=eff_sha,
        budget_ms=budget_ms,
        allow_reduction=(selection_mode == "mandatory"),
        floor_inputs=floor_inputs,
        durations_ms=durations_ms,
        files_fn=files_fn,
        resolve_revision_fn=resolve_revision_fn,
        validate_env_fn=validate_env_fn,
        plan_fn=plan_fn,
    )
    floor = scoped["floor"]
    impact = scoped["impact"]
    approved_scope = sorted(scoped["selected_files"])
    excluded_inventory = sorted(floor["excluded_files"])
    file_reasons = _build_scope_file_reasons(
        impact["candidate_inventory"],
        floor["pinned_reasons"],
        set(impact["selected_tests"]),
        excluded_inventory,
        bool(floor["full_suite_enforced"]),
    )
    dur_map = durations_ms or {}
    runtime_estimate_ms = sum(max(0, int(dur_map.get(fp, 0))) for fp in approved_scope)
    source_revisions = {"base_rev": str(base_rev or ""), "candidate_sha": eff_sha}
    shadow_result = _evaluate_shadow_ranking_safe(resolved_root, eff_sha, env, budget_ms)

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
