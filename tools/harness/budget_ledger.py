# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Deterministic R=4k, P=3k budget ledger with duplicate-label and cost-cap guards."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

_VALID_MODES: frozenset[str] = frozenset({"agg", "seq"})


class DuplicateLabelError(ValueError):
    """Raised when a rollout or session label is empty or recorded more than once."""


class BudgetExceededError(ValueError):
    """Raised before admitting an entry that would exceed USD or token ceilings."""


@dataclass(frozen=True)
class BudgetLedger:
    """Order-independent audit summary enforcing R=4k rollouts and P=3k sessions."""

    mode: str
    k: int
    rollouts: int
    sessions: int
    cost_usd: float
    kv_cache_hit_pct: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    retries: int = 0
    stopped_early: bool = False
    stop_reason: str = ""
    records: tuple[dict[str, Any], ...] = ()


def _check_non_neg_int(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer")
    return value


def _check_non_neg_float(value: float, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or float(value) < 0.0:
        raise ValueError(f"{field_name} must be a non-negative number")
    return float(value)


class BudgetTracker:
    """Mutable accumulator enforcing uniqueness, cost ceilings, and early-stop rules."""

    def __init__(
        self,
        mode: str,
        k: int = 1,
        *,
        max_cost_usd: float = 10.0,
        max_total_tokens: int = 500_000,
        max_keep_base_streak: int = 3,
    ) -> None:
        if mode not in _VALID_MODES:
            raise ValueError(f"Unsupported evolution mode: {mode}")
        if isinstance(k, bool) or not isinstance(k, int) or k < 1:
            raise ValueError("k must be a positive integer")
        if isinstance(max_keep_base_streak, bool) or not isinstance(max_keep_base_streak, int) or max_keep_base_streak < 1:
            raise ValueError("max_keep_base_streak must be a positive integer")
        self.mode = mode
        self.k = k
        self.max_cost_usd = _check_non_neg_float(max_cost_usd, "max_cost_usd")
        self.max_total_tokens = _check_non_neg_int(max_total_tokens, "max_total_tokens")
        self.max_keep_base_streak = max_keep_base_streak
        self._seen: set[tuple[str, str]] = set()
        self._records: list[dict[str, Any]] = []
        self._prompt_tokens = 0
        self._completion_tokens = 0
        self._cached_tokens = 0
        self._cost_usd = 0.0
        self._retries = 0
        self._keep_base_streak = 0
        self.stopped_early = False
        self.stop_reason = ""

    def _record(
        self,
        kind: str,
        label: str,
        *,
        prompt_tokens: int,
        completion_tokens: int,
        cached_tokens: int,
        cost_usd: float,
        retry_attempt: int,
    ) -> None:
        clean_label = label.strip() if isinstance(label, str) else ""
        if not clean_label:
            raise DuplicateLabelError(f"Budget {kind} label must not be empty")
        key = (kind, clean_label)
        if key in self._seen:
            raise DuplicateLabelError(f"Duplicate {kind} label: {clean_label}")
        pt = _check_non_neg_int(prompt_tokens, "prompt_tokens")
        ct = _check_non_neg_int(completion_tokens, "completion_tokens")
        cch = _check_non_neg_int(cached_tokens, "cached_tokens")
        cost = _check_non_neg_float(cost_usd, "cost_usd")
        ret = _check_non_neg_int(retry_attempt, "retry_attempt")
        if self._cost_usd + cost > self.max_cost_usd + 1e-12:
            raise BudgetExceededError(f"Projected cost exceeds max_cost_usd ({self.max_cost_usd})")
        next_tokens = self._prompt_tokens + self._completion_tokens + pt + ct
        if next_tokens > self.max_total_tokens:
            raise BudgetExceededError(f"Projected tokens ({next_tokens}) exceed max_total_tokens ({self.max_total_tokens})")
        self._seen.add(key)
        self._prompt_tokens += pt
        self._completion_tokens += ct
        self._cached_tokens += cch
        self._cost_usd += cost
        self._retries += ret
        self._records.append({
            "kind": kind,
            "label": clean_label,
            "prompt_tokens": pt,
            "completion_tokens": ct,
            "cached_tokens": cch,
            "cost_usd": round(cost, 6),
            "retry_attempt": ret,
        })

    def record_rollout(
        self,
        label: str,
        *,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        cached_tokens: int = 0,
        cost_usd: float = 0.0,
        retry_attempt: int = 0,
    ) -> None:
        self._record(
            "rollout",
            label,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_tokens=cached_tokens,
            cost_usd=cost_usd,
            retry_attempt=retry_attempt,
        )

    def record_session(
        self,
        label: str,
        *,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        cached_tokens: int = 0,
        cost_usd: float = 0.0,
        retry_attempt: int = 0,
    ) -> None:
        self._record(
            "session",
            label,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_tokens=cached_tokens,
            cost_usd=cost_usd,
            retry_attempt=retry_attempt,
        )

    def record_outcome(self, outcome: str) -> bool:
        if outcome == "KEEP_BASE":
            self._keep_base_streak += 1
        else:
            self._keep_base_streak = 0
        if self._keep_base_streak >= self.max_keep_base_streak:
            self.stopped_early = True
            self.stop_reason = "repeated_keep_base"
        return self.stopped_early

    def finalize(self, *, enforce_identity: bool = True) -> BudgetLedger:
        ordered = tuple(sorted(self._records, key=lambda r: (str(r["kind"]), str(r["label"]))))
        rollouts = sum(1 for r in ordered if r["kind"] == "rollout")
        sessions = sum(1 for r in ordered if r["kind"] == "session")
        if enforce_identity and not self.stopped_early:
            if rollouts != 4 * self.k or sessions != 3 * self.k:
                raise ValueError(
                    f"Budget identity violated: expected R=4k ({4 * self.k}) and P=3k ({3 * self.k}), got R={rollouts}, P={sessions}"
                )
        hit_pct = round(100.0 * self._cached_tokens / self._prompt_tokens, 2) if self._prompt_tokens > 0 else 0.0
        return BudgetLedger(
            mode=self.mode,
            k=self.k,
            rollouts=rollouts,
            sessions=sessions,
            cost_usd=round(self._cost_usd, 6),
            kv_cache_hit_pct=hit_pct,
            prompt_tokens=self._prompt_tokens,
            completion_tokens=self._completion_tokens,
            retries=self._retries,
            stopped_early=self.stopped_early,
            stop_reason=self.stop_reason,
            records=ordered,
        )
