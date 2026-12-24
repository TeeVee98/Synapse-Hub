# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Deterministic failure clustering, cause attribution and diagnosis quality metrics."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

from tools.orchestration.qa_evidence import FailureSignal, extract_failure_signal
from tools.orchestration.qa_execution import confined
from tools.orchestration.qa_stability import Stability

DIAGNOSIS_CATEGORIES: tuple[str, ...] = ("product", "automation", "environment", "data", "unknown")
CONFIDENCE_THRESHOLD = 0.65
MARGIN_THRESHOLD = 0.20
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

_PRODUCT_FAMILIES = frozenset({
    "AssertionError",
    "ZeroDivisionError",
    "TypeError",
    "AttributeError",
    "HttpServerError",
    "ValueError",
    "KeyError",
})
_AUTOMATION_FAMILIES = frozenset({
    "LocatorError",
    "ClickInterceptedError",
    "SyntaxOrImportError",
    "FixtureError",
})
_ENV_FAMILIES = frozenset({
    "NetworkError",
    "DatabaseError",
    "TimeoutError",
    "ResourceError",
    "PermissionError",
    "RunnerError",
})
_INFRA_ENV_HEALTH = frozenset({
    "network_error",
    "db_unavailable",
    "timeout",
    "resource_exhausted",
    "permission_denied",
    "runner_error",
})


@dataclass(frozen=True)
class Diagnosis:
    """Immutable non-blaming cause attribution for a signal or failure cluster."""

    cluster_id: str
    category: str
    confidence: float
    reason: str
    evidence: tuple[str, ...] = ()
    alternates: tuple[tuple[str, float], ...] = ()
    flakiness_state: str = "insufficient"


@dataclass(frozen=True)
class FailureCluster:
    """Grouped failure incident bound to one build and environment."""

    cluster_id: str
    build: str
    env: str
    component: str
    frame_hash: str
    step_token: str
    case_ids: tuple[str, ...]
    signals: tuple[FailureSignal, ...]
    diagnosis: Diagnosis
    merged_from: tuple[str, ...] = ()


def _wilson_95(successes: int, total: int) -> tuple[float, float]:
    if total <= 0:
        return 0.0, 0.0
    z = 1.959963984540054
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def _signal_cluster_seed(signal: FailureSignal, build: str = "unknown") -> str:
    return f"{build}|{signal.env}|{signal.component}|{signal.frame_hash}|{signal.step_token}"


def _make_cluster_id(seed: str) -> str:
    return "clu-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def _score_env_health(signal: FailureSignal, scores: dict[str, float], evidence: list[str]) -> None:
    if signal.env_health in _INFRA_ENV_HEALTH:
        scores["environment"] += 0.70 if signal.family not in _ENV_FAMILIES else 0.16
        evidence.append(f"env_health={signal.env_health}")
        return
    if signal.env_health == "http_5xx":
        target = "environment" if signal.family in _AUTOMATION_FAMILIES else "product"
        bonus = 0.70 if target == "environment" else 0.14
        scores[target] += bonus
        evidence.append("env_health=http_5xx")
        return
    if signal.env_health != "ok":
        return
    if signal.family in _PRODUCT_FAMILIES:
        scores["product"] += 0.08
    elif signal.family in _AUTOMATION_FAMILIES:
        scores["automation"] += 0.08
    evidence.append("env_health=ok")


def _score_signal_categories(signal: FailureSignal) -> tuple[dict[str, float], list[str]]:
    scores = {"product": 0.0, "automation": 0.0, "environment": 0.0, "data": 0.0}
    evidence: list[str] = []

    if signal.family in _PRODUCT_FAMILIES:
        scores["product"] += 0.72
        evidence.append(f"family={signal.family}")
    elif signal.family in _AUTOMATION_FAMILIES:
        scores["automation"] += 0.74
        evidence.append(f"family={signal.family}")
    elif signal.family in _ENV_FAMILIES:
        scores["environment"] += 0.78
        evidence.append(f"family={signal.family}")
    elif signal.family == "DataError":
        scores["data"] += 0.80
        evidence.append("family=DataError")

    if signal.locator_fingerprint != "unknown":
        scores["automation"] += 0.16
        evidence.append("locator_fingerprint_present")

    if signal.assertion_signature in ("equality_mismatch", "status_mismatch", "text_mismatch", "missing_key"):
        scores["product"] += 0.14
        evidence.append(f"assertion={signal.assertion_signature}")
    elif signal.assertion_signature == "visibility_mismatch" and signal.family in ("LocatorError", "TimeoutError"):
        scores["automation"] += 0.12
        evidence.append("assertion=visibility_mismatch")

    _score_env_health(signal, scores, evidence)
    return scores, evidence


def diagnose(signal: FailureSignal, prior: Stability | None = None, *, build: str = "unknown") -> Diagnosis:
    """Classify one allowlisted FailureSignal while keeping flakiness strictly orthogonal."""
    cluster_id = _make_cluster_id(_signal_cluster_seed(signal, build=build))
    flakiness_state = prior.state if isinstance(prior, Stability) else "insufficient"
    scores, evidence = _score_signal_categories(signal)
    total = sum(scores.values())
    if total <= 0.0:
        return Diagnosis(
            cluster_id=cluster_id,
            category="unknown",
            confidence=0.0,
            reason="insufficient_diagnostic_signal",
            evidence=("signal=empty_or_unknown",),
            alternates=(),
            flakiness_state=flakiness_state,
        )

    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    top_cat, top_raw = ranked[0]
    second_cat, second_raw = ranked[1]
    top_conf = round(min(0.99, top_raw / max(1.0, total)), 4)
    raw_margin = top_raw - second_raw

    # Normalize alternates for reporting without inflating certainty
    alternates = tuple(
        (cat, round(val / total, 4))
        for cat, val in ranked
        if val > 0.0
    )
    if second_raw > 0.0 and raw_margin < MARGIN_THRESHOLD:
        return Diagnosis(
            cluster_id=cluster_id,
            category="unknown",
            confidence=top_conf,
            reason=f"contradictory_evidence:{top_cat}_vs_{second_cat}",
            evidence=tuple(evidence),
            alternates=alternates,
            flakiness_state=flakiness_state,
        )

    if top_conf < CONFIDENCE_THRESHOLD:
        return Diagnosis(
            cluster_id=cluster_id,
            category="unknown",
            confidence=top_conf,
            reason="below_confidence_threshold",
            evidence=tuple(evidence),
            alternates=alternates,
            flakiness_state=flakiness_state,
        )

    return Diagnosis(
        cluster_id=cluster_id,
        category=top_cat,
        confidence=top_conf,
        reason=f"matched_{top_cat}_signal:{signal.family}",
        evidence=tuple(evidence),
        alternates=alternates[1:],
        flakiness_state=flakiness_state,
    )


def _worst_flakiness(priors: Sequence[Stability | None]) -> str:
    rank = {"suspected_flaky": 3, "persistent_failure": 2, "deterministic_regression": 1, "insufficient": 0}
    best = "insufficient"
    best_score = 0
    for item in priors:
        st = item.state if isinstance(item, Stability) else "insufficient"
        sc = rank.get(st, 0)
        if sc > best_score:
            best_score = sc
            best = st
    return best


def _build_cluster_from_items(items: Sequence[tuple[FailureSignal, str, Stability | None]], *, merged_from: tuple[str, ...] = ()) -> FailureCluster:
    first_sig, build, _ = items[0]
    signals = tuple(sig for sig, _, _ in items)
    case_ids = tuple(dict.fromkeys(sig.case_id for sig in signals))
    priors = [p for _, _, p in items]
    worst_state = _worst_flakiness(priors)
    proxy_prior = Stability(case_id=first_sig.case_id, support=0, flips=0, state=worst_state)
    dx = diagnose(first_sig, proxy_prior, build=build)
    if merged_from:
        cid = _make_cluster_id(f"merged|{build}|{first_sig.env}|{'|'.join(sorted(merged_from))}")
        dx = Diagnosis(
            cluster_id=cid,
            category=dx.category,
            confidence=dx.confidence,
            reason=f"correlated_outage:{first_sig.env_health}",
            evidence=dx.evidence + (f"merged_components={len({s.component for s in signals})}",),
            alternates=dx.alternates,
            flakiness_state=dx.flakiness_state,
        )
        comp = "multi" if len({s.component for s in signals}) > 1 else first_sig.component
        fhash = dx.cluster_id[4:]
        step_label = "correlated_outage"
    else:
        cid = dx.cluster_id
        comp = first_sig.component
        fhash = first_sig.frame_hash
        step_label = first_sig.step_token
    return FailureCluster(
        cluster_id=cid,
        build=build,
        env=first_sig.env,
        component=comp,
        frame_hash=fhash,
        step_token=step_label,
        case_ids=case_ids,
        signals=signals,
        diagnosis=dx,
        merged_from=merged_from,
    )


def cluster_failures(entries: Sequence[Mapping[str, Any]]) -> list[FailureCluster]:
    """Group related signals by normalized frame, step, component, env and build."""
    if not entries:
        return []
    buckets: dict[tuple[str, str, str, str, str], list[tuple[FailureSignal, str, Stability | None]]] = {}
    for entry in entries:
        raw_sig = entry["signal"]
        sig = raw_sig if isinstance(raw_sig, FailureSignal) else FailureSignal(**raw_sig)
        build = str(entry.get("build") or "unknown")
        prior = entry.get("prior")
        key = (build, sig.env, sig.component, sig.frame_hash, sig.step_token)
        buckets.setdefault(key, []).append((sig, build, prior if isinstance(prior, Stability) else None))

    base_clusters = [_build_cluster_from_items(items) for _, items in sorted(buckets.items())]

    # Merge correlated infra outages sharing (build, env, env_health) across >= 2 distinct components
    outage_groups: dict[tuple[str, str, str], list[FailureCluster]] = {}
    standalone: list[FailureCluster] = []
    for clu in base_clusters:
        first_health = clu.signals[0].env_health
        if clu.diagnosis.category == "environment" and first_health in _INFRA_ENV_HEALTH:
            outage_groups.setdefault((clu.build, clu.env, first_health), []).append(clu)
        else:
            standalone.append(clu)

    result = list(standalone)
    for _, group in sorted(outage_groups.items()):
        distinct_comps = {c.component for c in group}
        if len(group) >= 2 and len(distinct_comps) >= 2:
            combined_items: list[tuple[FailureSignal, str, Stability | None]] = [
                (sig, clu.build, Stability(sig.case_id, 0, 0, clu.diagnosis.flakiness_state))
                for clu in group
                for sig in clu.signals
            ]
            merged_ids = tuple(c.cluster_id for c in group)
            result.append(_build_cluster_from_items(combined_items, merged_from=merged_ids))
        else:
            result.extend(group)
    result.sort(key=lambda c: (c.build, c.env, c.cluster_id))
    return result


def split_cluster(cluster: FailureCluster, case_ids_left: set[str] | frozenset[str]) -> tuple[FailureCluster, FailureCluster]:
    """Deterministically split a cluster into two non-empty sub-clusters without losing cases."""
    wanted = set(case_ids_left)
    existing = set(cluster.case_ids)
    if not wanted or not wanted.issubset(existing) or wanted == existing:
        raise ValueError("split_cluster requires a strict non-empty subset of cluster case_ids")
    left_sigs = tuple(s for s in cluster.signals if s.case_id in wanted)
    right_sigs = tuple(s for s in cluster.signals if s.case_id not in wanted)
    left_cases = tuple(c for c in cluster.case_ids if c in wanted)
    right_cases = tuple(c for c in cluster.case_ids if c not in wanted)
    left_id = _make_cluster_id(f"split|{cluster.cluster_id}|L|{','.join(sorted(left_cases))}")
    right_id = _make_cluster_id(f"split|{cluster.cluster_id}|R|{','.join(sorted(right_cases))}")
    left_dx = Diagnosis(**{**asdict(cluster.diagnosis), "cluster_id": left_id})
    right_dx = Diagnosis(**{**asdict(cluster.diagnosis), "cluster_id": right_id})
    return (
        FailureCluster(left_id, cluster.build, cluster.env, cluster.component, cluster.frame_hash, cluster.step_token, left_cases, left_sigs, left_dx, (cluster.cluster_id,)),
        FailureCluster(right_id, cluster.build, cluster.env, cluster.component, cluster.frame_hash, cluster.step_token, right_cases, right_sigs, right_dx, (cluster.cluster_id,)),
    )


def merge_clusters(left: FailureCluster, right: FailureCluster) -> FailureCluster:
    """Merge two clusters belonging to the same build and environment."""
    if left.build != right.build or left.env != right.env:
        raise ValueError("Cannot merge clusters from different build or environment scopes")
    combined_cases = tuple(dict.fromkeys((*left.case_ids, *right.case_ids)))
    combined_sigs = left.signals + right.signals
    merged_from = (left.cluster_id, right.cluster_id)
    merged_id = _make_cluster_id(f"manual_merge|{left.build}|{left.env}|{'|'.join(sorted(merged_from))}")
    comp = left.component if left.component == right.component else "multi"
    dx = diagnose(
        combined_sigs[0],
        Stability(combined_sigs[0].case_id, 0, 0, _worst_flakiness((
            Stability(left.cluster_id, 0, 0, left.diagnosis.flakiness_state),
            Stability(right.cluster_id, 0, 0, right.diagnosis.flakiness_state),
        ))),
        build=left.build,
    )
    merged_dx = Diagnosis(**{**asdict(dx), "cluster_id": merged_id})
    return FailureCluster(merged_id, left.build, left.env, comp, merged_id[4:], left.step_token, combined_cases, combined_sigs, merged_dx, merged_from)


def _count_pair_confusion(
    ti: str,
    pi: str,
    true_tail: Sequence[str],
    pred_tail: Sequence[str],
) -> tuple[int, int, int]:
    tp = fp = fn = 0
    for tj, pj in zip(true_tail, pred_tail):
        same_true = ti == tj
        same_pred = pi == pj
        tp += int(same_true and same_pred)
        fp += int(not same_true and same_pred)
        fn += int(same_true and not same_pred)
    return tp, fp, fn


def _pairwise_cluster_f1(true_clusters: Sequence[str], pred_clusters: Sequence[str]) -> float:
    n = len(true_clusters)
    if n < 2:
        return 1.0 if n == 1 else 0.0
    tp = fp = fn = 0
    for i in range(n - 1):
        d_tp, d_fp, d_fn = _count_pair_confusion(
            true_clusters[i],
            pred_clusters[i],
            true_clusters[i + 1:],
            pred_clusters[i + 1:],
        )
        tp += d_tp
        fp += d_fp
        fn += d_fn
    denom = 2 * tp + fp + fn
    return round((2 * tp) / denom, 4) if denom > 0 else 1.0


def evaluate_diagnosis_quality(
    true_labels: Sequence[str],
    pred_labels: Sequence[str],
    *,
    true_clusters: Sequence[str] | None = None,
    pred_clusters: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Measure per-class precision/recall with Wilson 95% CIs, abstention, overturn and cluster F1."""
    if len(true_labels) != len(pred_labels):
        raise ValueError("true_labels and pred_labels must have equal length")
    total = len(true_labels)
    per_class: dict[str, dict[str, Any]] = {}
    for cat in DIAGNOSIS_CATEGORIES:
        tp = sum(1 for t, p in zip(true_labels, pred_labels) if t == cat and p == cat)
        pred_pos = sum(1 for p in pred_labels if p == cat)
        true_pos = sum(1 for t in true_labels if t == cat)
        prec = round(tp / pred_pos, 4) if pred_pos else 0.0
        rec = round(tp / true_pos, 4) if true_pos else 0.0
        w_low, w_high = _wilson_95(tp, pred_pos)
        per_class[cat] = {
            "tp": tp,
            "pred_count": pred_pos,
            "true_count": true_pos,
            "precision": prec,
            "recall": rec,
            "wilson_low": w_low,
            "wilson_high": w_high,
        }

    abstained = sum(1 for p in pred_labels if p == "unknown")
    overturns = sum(1 for t, p in zip(true_labels, pred_labels) if p != "unknown" and t != p)
    pa_true = sum(1 for t in true_labels if t in ("product", "automation"))
    pa_cov = sum(1 for t, p in zip(true_labels, pred_labels) if t in ("product", "automation") and p in ("product", "automation"))
    out: dict[str, Any] = {
        "total": total,
        "per_class": per_class,
        "abstention_rate": round(abstained / total, 4) if total else 0.0,
        "overturn_rate": round(overturns / total, 4) if total else 0.0,
        "combined_prod_auto_coverage": round(pa_cov / pa_true, 4) if pa_true else 0.0,
    }
    if true_clusters is not None and pred_clusters is not None:
        if len(true_clusters) != total or len(pred_clusters) != total:
            raise ValueError("Cluster arrays must match label length")
        out["pairwise_cluster_f1"] = _pairwise_cluster_f1(true_clusters, pred_clusters)
    return out


@dataclass(frozen=True)
class Triage:
    """Immutable append-only reviewer classification with optional correction lineage."""

    cluster_id: str
    label: str
    reviewer: str
    supersedes: str | None = None


@dataclass(frozen=True)
class EffectiveTriage:
    """Resolved effective human decision for one scoped target as of an optional cutoff."""

    revision: str
    decision_id: str
    accepted: bool
    label: str = "unknown"
    target_type: str = ""
    target_id: str = ""
    run_id: str = ""
    project: str = ""
    reason: str = ""
    entry: dict[str, Any] | None = None


def _parse_iso_ns(raw: Any) -> int | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(round(dt.timestamp() * 1_000_000_000))


def _has_supersession_cycle(by_id: dict[str, dict[str, Any]]) -> bool:
    for start_id in by_id:
        seen: set[str] = set()
        cur = start_id
        while cur in by_id:
            if cur in seen:
                return True
            seen.add(cur)
            nxt = str(by_id[cur].get("supersedes") or "")
            if not nxt:
                break
            cur = nxt
    return False


def resolve_effective_triage(
    entries: Sequence[dict[str, Any]],
    *,
    project: str | None = None,
    run_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    as_of_ns: int | None = None,
    revision: str = "",
) -> EffectiveTriage:
    """Resolve one effective trusted decision, abstaining on cycles or competing heads."""
    scoped: list[dict[str, Any]] = []
    for item in entries:
        if not bool(item.get("trusted", False)):
            continue
        item_proj = str(item.get("project") or "")
        if project is not None and item_proj and item_proj != project:
            continue
        if run_id is not None and str(item.get("run_id") or "") != run_id:
            continue
        if target_type is not None and str(item.get("target_type") or "") != target_type:
            continue
        if target_id is not None and str(item.get("target_id") or "") != target_id:
            continue
        if as_of_ns is not None:
            rec_ns = _parse_iso_ns(item.get("recorded_at"))
            if rec_ns is None or rec_ns > as_of_ns:
                continue
        scoped.append(item)

    if not scoped:
        return EffectiveTriage(revision=revision, decision_id="", accepted=False, reason="no_trusted_decision")

    by_id: dict[str, dict[str, Any]] = {}
    for idx, item in enumerate(scoped):
        tid = str(item.get("triage_id") or f"anon-{idx}")
        by_id.setdefault(tid, item)
    if _has_supersession_cycle(by_id):
        return EffectiveTriage(revision=revision, decision_id="", accepted=False, label="unknown", reason="supersession_cycle")

    superseded = {
        str(item["supersedes"])
        for item in by_id.values()
        if item.get("supersedes") and str(item["supersedes"]) in by_id
    }
    heads = [(tid, item) for tid, item in by_id.items() if tid not in superseded]
    if not heads:
        return EffectiveTriage(revision=revision, decision_id="", accepted=False, label="unknown", reason="no_active_head")

    unique_labels = {str(item.get("label") or "") for _, item in heads}
    if len(unique_labels) > 1:
        return EffectiveTriage(
            revision=revision,
            decision_id="",
            accepted=False,
            label="unknown",
            target_type=target_type or "",
            target_id=target_id or "",
            run_id=run_id or "",
            project=project or "",
            reason="competing_heads",
        )
    heads.sort(key=lambda pair: (str(pair[1].get("recorded_at") or ""), pair[0]))
    win_id, winner = heads[-1]
    return EffectiveTriage(
        revision=revision,
        decision_id=win_id,
        accepted=True,
        label=str(winner.get("label") or "unknown"),
        target_type=str(winner.get("target_type") or ""),
        target_id=str(winner.get("target_id") or ""),
        run_id=str(winner.get("run_id") or ""),
        project=str(winner.get("project") or ""),
        reason="resolved_effective_decision",
        entry=winner,
    )


_TARGET_SPECIFICITY: dict[str, int] = {"cluster": 0, "file": 1, "case": 2}


def resolve_effective_ledger_heads(
    entries: Sequence[dict[str, Any]],
    *,
    project: str | None = None,
    as_of_ns: int | None = None,
    revision: str = "",
) -> list[EffectiveTriage]:
    """Group ledger entries by target and return effective heads in chronological override order."""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for item in entries:
        key = (
            str(item.get("run_id") or ""),
            str(item.get("target_type") or ""),
            str(item.get("target_id") or ""),
        )
        groups.setdefault(key, []).append(item)
    resolved: list[tuple[tuple[int, int, str, str, str], EffectiveTriage]] = []
    for key, rows in groups.items():
        eff = resolve_effective_triage(
            rows,
            project=project,
            run_id=key[0] or None,
            target_type=key[1] or None,
            target_id=key[2] or None,
            as_of_ns=as_of_ns,
            revision=revision,
        )
        eff_ts = _parse_iso_ns(eff.entry.get("recorded_at")) if eff.entry is not None else None
        if eff_ts is None:
            valid_ts = [
                ts for row in rows
                if bool(row.get("trusted", False))
                and (ts := _parse_iso_ns(row.get("recorded_at"))) is not None
                and (as_of_ns is None or ts <= as_of_ns)
            ]
            eff_ts = max(valid_ts) if valid_ts else 0
        sort_key = (eff_ts, _TARGET_SPECIFICITY.get(key[1], 0), key[0], key[1], key[2])
        resolved.append((sort_key, eff))
    resolved.sort(key=lambda pair: pair[0])
    return [eff for _, eff in resolved]


def _triage_ledger_path(root: Path) -> Path:
    return confined(root, _TRIAGE_LEDGER_REL)


def load_triage_ledger(root: Path, run_id: str | None = None) -> list[dict[str, Any]]:
    """Read append-only triage ledger records without creating files."""
    path = _triage_ledger_path(Path(root).resolve())
    if not path.is_file() or path.is_symlink():
        return []
    entries: list[dict[str, Any]] = []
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


def _build_diagnoses_for_report(data: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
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
            sig_obj = extract_failure_signal(
                case_id=str(att.get("case_id") or ""),
                file_path=str(row.get("path") or ""),
                env=env,
                error_type=str(att.get("error_kind") or ""),
            )
            entries.append({"signal": sig_obj, "build": build, "prior": None})
    clusters = cluster_failures(entries)
    return [asdict(clu) for clu in clusters]


def _active_triage_heads(entries: list[dict[str, Any]], *, trusted_only: bool = True) -> list[dict[str, Any]]:
    filtered = [e for e in entries if (not trusted_only or bool(e.get("trusted", False)))]
    superseded_ids = {str(e["supersedes"]) for e in filtered if e.get("supersedes")}
    return [e for e in filtered if str(e.get("triage_id") or "") not in superseded_ids]


def _evaluate_triage_quality(diagnoses: list[dict[str, Any]], ledger: list[dict[str, Any]]) -> dict[str, Any]:
    resolved = resolve_effective_ledger_heads(ledger)
    truth: list[str] = []
    pred: list[str] = []
    for eff in resolved:
        if not eff.accepted or eff.entry is None:
            continue
        raw_label = eff.label
        if raw_label not in _TO_QUALITY_CAT:
            continue
        pred_cat = str(eff.entry.get("predicted_category") or "unknown")
        if pred_cat not in DIAGNOSIS_CATEGORIES:
            pred_cat = "unknown"
        truth.append(_TO_QUALITY_CAT[raw_label])
        pred.append(pred_cat)
    return evaluate_diagnosis_quality(truth, pred)


def _apply_one_triage_override(
    entry: dict[str, Any],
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
    data: dict[str, Any],
    ledger: list[dict[str, Any]],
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
    project = str(data.get("project") or "") or None
    for eff in resolve_effective_ledger_heads(ledger, project=project, revision=str(data.get("revision") or "")):
        if eff.accepted and eff.entry is not None:
            _apply_one_triage_override(eff.entry, cluster_cases, case_to_path, feedback_map, case_feedback_map)
        elif eff.reason in ("competing_heads", "supersession_cycle") and eff.target_type and eff.target_id:
            clear_entry = {"target_type": eff.target_type, "target_id": eff.target_id, "label": "unknown"}
            _apply_one_triage_override(clear_entry, cluster_cases, case_to_path, feedback_map, case_feedback_map)


def _resolve_triage_target(
    data: dict[str, Any],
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


def _append_triage_entry(root: Path, entry: dict[str, Any]) -> None:
    ledger_path = _triage_ledger_path(root)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(entry, sort_keys=True, ensure_ascii=True) + "\n")
