# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Held-out QA harness lift pilot evaluator gated against the k=1 noise floor."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, TypeGuard

REQUIRED_DOMAINS: tuple[str, ...] = ("web_pom", "api_contract", "flaky_triage")
MIN_TASKS = 30


@dataclass(frozen=True)
class HarnessPilotReport:
    """Immutable verdict for a held-out QA harness lift pilot evaluation."""

    tasks_evaluated: int
    lift_above_noise: float
    fake_pass_regressions: int
    verdict: str
    k1_noise_floor_pt: float | None = None
    mean_lift_pt: float = 0.0
    unscored_none_count: int = 0
    total_cost_usd: float = 0.0
    total_tokens: int = 0
    domain_counts: dict[str, int] | None = None
    hold_reasons: tuple[str, ...] = ()


def _is_num(value: Any) -> TypeGuard[int | float]:
    return not isinstance(value, bool) and isinstance(value, (int, float))


def evaluate_pilot_manifest(manifest: Mapping[str, Any]) -> HarnessPilotReport:
    """Evaluate held-out tasks against MIN_TASKS, domain coverage, fake passes, and k=1 noise floor."""
    raw_tasks = manifest.get("tasks")
    if not isinstance(raw_tasks, list):
        raise ValueError("Pilot manifest 'tasks' must be a list")
    raw_k1 = manifest.get("k1_baseline_deltas", [])
    if not isinstance(raw_k1, list):
        raise ValueError("Pilot manifest 'k1_baseline_deltas' must be a list")

    scored_lifts: list[float] = []
    unscored_count = 0
    fake_pass_count = 0
    total_cost = 0.0
    total_tokens = 0
    domain_counts: dict[str, int] = {dom: 0 for dom in REQUIRED_DOMAINS}

    for item in raw_tasks:
        if not isinstance(item, Mapping):
            continue
        cost = item.get("cost_usd", 0.0)
        if _is_num(cost):
            total_cost += float(cost)
        toks = item.get("tokens", 0)
        if not isinstance(toks, bool) and isinstance(toks, int):
            total_tokens += toks
        if item.get("fake_pass_regression") is True:
            fake_pass_count += 1
        lift = item.get("lift_pt")
        if not _is_num(lift):
            unscored_count += 1
            continue
        scored_lifts.append(float(lift))
        dom = str(item.get("domain", "") or "")
        domain_counts[dom] = domain_counts.get(dom, 0) + 1

    k1_vals = [float(v) for v in raw_k1 if _is_num(v)]
    noise_floor = round(max(k1_vals) - min(k1_vals), 4) if len(k1_vals) >= 2 else None
    tasks_evaluated = len(scored_lifts)
    mean_lift = round(sum(scored_lifts) / tasks_evaluated, 4) if tasks_evaluated else 0.0
    lift_above_noise = round(mean_lift - noise_floor, 4) if noise_floor is not None else 0.0

    reasons: list[str] = []
    if tasks_evaluated < MIN_TASKS:
        reasons.append("insufficient_sample_size")
    if any(domain_counts.get(dom, 0) < 1 for dom in REQUIRED_DOMAINS):
        reasons.append("missing_required_domain")
    if noise_floor is None:
        reasons.append("missing_k1_noise_floor")
    elif lift_above_noise <= 0.0:
        reasons.append("lift_within_k1_noise_floor")
    if fake_pass_count > 0:
        reasons.append("fake_pass_regression_detected")

    verdict = "HOLD" if reasons else "ALLOW"
    return HarnessPilotReport(
        tasks_evaluated=tasks_evaluated,
        lift_above_noise=lift_above_noise,
        fake_pass_regressions=fake_pass_count,
        verdict=verdict,
        k1_noise_floor_pt=noise_floor,
        mean_lift_pt=mean_lift,
        unscored_none_count=unscored_count,
        total_cost_usd=round(total_cost, 6),
        total_tokens=total_tokens,
        domain_counts=domain_counts,
        hold_reasons=tuple(reasons),
    )
