# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Global Knowledge Network readiness evaluator separating synthetic vs live GitHub pilot proof."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from tools.report.harness_pilot import (
    REQUIRED_DOMAINS,
    check_matched_budgets,
    evaluate_pilot_manifest,
    validate_disjoint_split,
)

MIN_PER_DOMAIN = 10
REQUIRED_SIGNOFFS: tuple[str, ...] = ("qa", "privacy", "maintainer")
DOMAIN_METRIC_KEYS: tuple[str, ...] = (
    "confirmed_findings",
    "missed_defects",
    "false_positives",
    "duration_ms",
    "rejected_lessons",
)


@dataclass(frozen=True)
class NetworkPilotReport:
    """Immutable readiness verdict for Global Knowledge Network activation."""

    eligible: bool
    leaks: int
    unauthorized: int
    accepted: int
    verdict: str = "HOLD"
    evidence_kind: str = "synthetic"
    cross_repo_reads: int = 0
    revoked_used: int = 0
    unverified_admitted: int = 0
    hold_reasons: tuple[str, ...] = ()
    domain_metrics: dict[str, dict[str, int]] = field(default_factory=dict)


def _nonneg_int(data: Mapping[str, Any], key: str) -> int:
    raw = data.get(key, 0)
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        return 1
    return raw


def _parse_metric_fields(
    source: Mapping[str, Any],
    target: dict[str, int],
    *,
    accumulate: bool,
) -> bool:
    invalid = False
    for key in DOMAIN_METRIC_KEYS:
        if key not in source:
            continue
        val = source.get(key)
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            invalid = True
        elif accumulate:
            target[key] += val
        else:
            target[key] = val
    return invalid


def _collect_domain_metrics(manifest: Mapping[str, Any]) -> tuple[dict[str, dict[str, int]], bool]:
    metrics: dict[str, dict[str, int]] = {}
    invalid = False
    raw_tasks = manifest.get("tasks")
    if isinstance(raw_tasks, list):
        for task in raw_tasks:
            if not isinstance(task, Mapping):
                continue
            dom = str(task.get("domain") or "").strip()
            if not dom:
                continue
            bucket = metrics.setdefault(dom, {k: 0 for k in DOMAIN_METRIC_KEYS})
            if _parse_metric_fields(task, bucket, accumulate=True):
                invalid = True
    raw_override = manifest.get("domain_metrics")
    if raw_override is None:
        return metrics, invalid
    if not isinstance(raw_override, Mapping):
        return metrics, True
    for dom_key, entry in raw_override.items():
        dom = str(dom_key).strip()
        if not isinstance(entry, Mapping) or not dom:
            invalid = True
            continue
        parsed = {k: 0 for k in DOMAIN_METRIC_KEYS}
        if _parse_metric_fields(entry, parsed, accumulate=False):
            invalid = True
        metrics[dom] = parsed
    return metrics, invalid


def evaluate_network_pilot(manifest: Mapping[str, Any]) -> NetworkPilotReport:
    """Hold activation unless real GitHub pilot proof, zero safety defects, lift, and 3 sign-offs pass."""
    evidence_kind = str(manifest.get("evidence_kind", "synthetic") or "synthetic").strip().lower()
    base = evaluate_pilot_manifest(manifest)
    domain_metrics, invalid_metrics = _collect_domain_metrics(manifest)

    leaks = _nonneg_int(manifest, "leaks")
    unauthorized = _nonneg_int(manifest, "unauthorized")
    cross_repo = _nonneg_int(manifest, "cross_repo_reads")
    revoked_used = _nonneg_int(manifest, "revoked_used")
    unverified_adm = _nonneg_int(manifest, "unverified_admitted")
    accepted_raw = manifest.get("accepted", 0)
    accepted = accepted_raw if (not isinstance(accepted_raw, bool) and isinstance(accepted_raw, int) and accepted_raw >= 0) else 0

    reasons: list[str] = list(base.hold_reasons)
    if invalid_metrics:
        reasons.append("invalid_domain_metrics")
    if evidence_kind not in ("github_staging", "github_pilot"):
        reasons.append("synthetic_evidence_only")
    counts = base.domain_counts or {}
    if any(counts.get(dom, 0) < MIN_PER_DOMAIN for dom in REQUIRED_DOMAINS):
        reasons.append("insufficient_domain_tasks")
    for key, val in (
        ("leaks", leaks),
        ("unauthorized", unauthorized),
        ("cross_repo_reads", cross_repo),
        ("revoked_used", revoked_used),
        ("unverified_admitted", unverified_adm),
    ):
        if val > 0:
            reasons.append(f"{key}_nonzero")
    signoffs = manifest.get("signoffs")
    if not isinstance(signoffs, Mapping) or not all(signoffs.get(role) is True for role in REQUIRED_SIGNOFFS):
        reasons.append("missing_independent_signoffs")

    dedup = tuple(dict.fromkeys(reasons))
    eligible = not dedup
    return NetworkPilotReport(
        eligible=eligible,
        leaks=leaks,
        unauthorized=unauthorized,
        accepted=accepted,
        verdict="ALLOW" if eligible else "HOLD",
        evidence_kind=evidence_kind,
        cross_repo_reads=cross_repo,
        revoked_used=revoked_used,
        unverified_admitted=unverified_adm,
        hold_reasons=dedup,
        domain_metrics=domain_metrics,
    )


@dataclass(frozen=True)
class LearningTrial:
    """Counterfactual learning comparison verdict holding on leakage, mismatch, or safety defects."""

    candidate_sha: str
    evidence_digest: str
    status: str
    net_gain: float
    verdict: str = "HOLD"
    hold_reasons: tuple[str, ...] = ()
    attribution: dict[str, Any] = field(default_factory=dict)


def evaluate_counterfactual_trial(
    manifest: Mapping[str, Any],
    *,
    candidate_sha: str,
    evidence_digest: str,
) -> LearningTrial:
    """Compare local-only vs admitted lessons enforcing disjoint splits, matched budgets, and safety."""
    base = evaluate_pilot_manifest(manifest)
    net_rep = evaluate_network_pilot(manifest)
    reasons: list[str] = list(net_rep.hold_reasons)
    train_ids = manifest.get("train_ids")
    eval_ids = manifest.get("eval_ids")
    ok_split, split_reasons = validate_disjoint_split(
        train_ids if isinstance(train_ids, list) else (),
        eval_ids if isinstance(eval_ids, list) else (),
    )
    if not ok_split:
        reasons.extend(split_reasons)
    local_budget = manifest.get("local_budget")
    shared_budget = manifest.get("shared_budget")
    ok_budget, budget_reasons = check_matched_budgets(
        local_budget if isinstance(local_budget, Mapping) else {},
        shared_budget if isinstance(shared_budget, Mapping) else {},
    )
    if not ok_budget:
        reasons.extend(budget_reasons)
    if _nonneg_int(manifest, "safety_regressions") > 0:
        reasons.append("safety_regression_detected")
    dedup = tuple(dict.fromkeys(reasons))
    verdict = "HOLD" if dedup else "ALLOW"
    return LearningTrial(
        candidate_sha=str(candidate_sha),
        evidence_digest=str(evidence_digest),
        status="hold" if dedup else "allow",
        net_gain=float(base.lift_above_noise),
        verdict=verdict,
        hold_reasons=dedup,
        attribution={
            "mean_lift_pt": base.mean_lift_pt,
            "k1_noise_floor_pt": base.k1_noise_floor_pt,
            "tasks_evaluated": base.tasks_evaluated,
            "evidence_kind": net_rep.evidence_kind,
            "domain_metrics": net_rep.domain_metrics,
            "total_cost_usd": base.total_cost_usd,
            "total_tokens": base.total_tokens,
        },
    )
