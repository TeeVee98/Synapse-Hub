# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Held-out QA harness lift pilot evaluator gated against the k=1 noise floor."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence, TypeGuard

REQUIRED_DOMAINS: tuple[str, ...] = ("web_pom", "api_contract", "flaky_triage")
MIN_TASKS = 30
_SIMULATED_MODES: frozenset[str] = frozenset({"simulated", "demo", "synthetic", "mock", "dry_run", "dry-run"})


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
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _is_non_finite_num(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and not math.isfinite(value)


def _is_simulated_mapping(item: Mapping[str, Any]) -> bool:
    if any(item.get(flag) is True for flag in ("simulated", "demo", "synthetic", "probe_mode")):
        return True
    return any(str(item.get(key) or "").strip().lower() in _SIMULATED_MODES for key in ("probe_mode", "mode", "source"))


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
    seen_task_ids: set[str] = set()
    duplicate_task_ids = 0
    non_finite_found = False
    simulated_found = _is_simulated_mapping(manifest)

    for item in raw_tasks:
        if not isinstance(item, Mapping):
            continue
        if _is_simulated_mapping(item):
            simulated_found = True
            continue
        task_id = item.get("task_id")
        if isinstance(task_id, str) and task_id.strip():
            norm_id = task_id.strip()
            if norm_id in seen_task_ids:
                duplicate_task_ids += 1
                continue
            seen_task_ids.add(norm_id)
        cost = item.get("cost_usd", 0.0)
        if _is_non_finite_num(cost):
            non_finite_found = True
        elif _is_num(cost):
            total_cost += float(cost)
        toks = item.get("tokens", 0)
        if not isinstance(toks, bool) and isinstance(toks, int):
            total_tokens += toks
        if item.get("fake_pass_regression") is True:
            fake_pass_count += 1
        lift = item.get("lift_pt")
        if _is_non_finite_num(lift):
            non_finite_found = True
            unscored_count += 1
            continue
        if not _is_num(lift):
            unscored_count += 1
            continue
        scored_lifts.append(float(lift))
        dom = str(item.get("domain", "") or "")
        domain_counts[dom] = domain_counts.get(dom, 0) + 1

    k1_vals: list[float] = []
    for v in raw_k1:
        if _is_non_finite_num(v):
            non_finite_found = True
        elif _is_num(v):
            k1_vals.append(float(v))
    noise_floor = round(max(k1_vals) - min(k1_vals), 4) if len(k1_vals) >= 2 else None
    tasks_evaluated = len(scored_lifts)
    mean_lift = round(sum(scored_lifts) / tasks_evaluated, 4) if tasks_evaluated else 0.0
    lift_above_noise = round(mean_lift - noise_floor, 4) if noise_floor is not None else 0.0

    reasons: list[str] = []
    if non_finite_found:
        reasons.append("non_finite_metric")
    if duplicate_task_ids > 0:
        reasons.append("duplicate_task_id")
    if simulated_found:
        reasons.append("simulated_tasks_excluded")
    if tasks_evaluated < MIN_TASKS:
        reasons.append("insufficient_sample_size")
    if any(domain_counts.get(dom, 0) < 1 for dom in REQUIRED_DOMAINS):
        reasons.append("missing_required_domain")
    if noise_floor is None:
        reasons.append("missing_k1_noise_floor")
    elif not math.isfinite(lift_above_noise) or lift_above_noise <= 0.0:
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


def validate_disjoint_split(
    train_ids: Sequence[str],
    eval_ids: Sequence[str],
) -> tuple[bool, tuple[str, ...]]:
    """Reject empty, duplicated, or overlapping train/eval task identifier sets."""
    train_clean = [str(x).strip() for x in train_ids if str(x).strip()]
    eval_clean = [str(x).strip() for x in eval_ids if str(x).strip()]
    reasons: list[str] = []
    if not train_clean or not eval_clean:
        reasons.append("empty_split")
    train_set = set(train_clean)
    eval_set = set(eval_clean)
    if len(train_set) != len(train_clean) or len(eval_set) != len(eval_clean):
        reasons.append("duplicate_split_id")
    if train_set & eval_set:
        reasons.append("train_eval_leakage")
    return not reasons, tuple(reasons)


def check_matched_budgets(
    local_cfg: Mapping[str, Any],
    shared_cfg: Mapping[str, Any],
) -> tuple[bool, tuple[str, ...]]:
    """Require matched model, runner, positive cost cap, and positive time limit."""
    reasons: list[str] = []
    l_model = str(local_cfg.get("model") or "").strip()
    s_model = str(shared_cfg.get("model") or "").strip()
    if not l_model or l_model != s_model:
        reasons.append("model_mismatch")
    l_runner = str(local_cfg.get("runner") or "").strip()
    s_runner = str(shared_cfg.get("runner") or "").strip()
    if not l_runner or l_runner != s_runner:
        reasons.append("runner_mismatch")
    l_cost = local_cfg.get("max_cost_usd")
    s_cost = shared_cfg.get("max_cost_usd")
    l_time = local_cfg.get("max_time_sec")
    s_time = shared_cfg.get("max_time_sec")
    if (
        not _is_num(l_cost)
        or not _is_num(s_cost)
        or not _is_num(l_time)
        or not _is_num(s_time)
        or float(l_cost) <= 0.0
        or float(s_cost) <= 0.0
        or float(l_time) <= 0.0
        or float(s_time) <= 0.0
    ):
        reasons.append("invalid_budget")
    else:
        if float(l_cost) != float(s_cost):
            reasons.append("cost_budget_mismatch")
        if float(l_time) != float(s_time):
            reasons.append("time_budget_mismatch")
    return not reasons, tuple(reasons)
