# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-39 part 2 contract tests for R=4k, P=3k BudgetLedger and cost caps (M62)."""
from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from tools.harness.budget_ledger import (
    BudgetExceededError,
    BudgetLedger,
    BudgetTracker,
    DuplicateLabelError,
)


@pytest.mark.parametrize("mode,k", [("agg", 1), ("seq", 1), ("agg", 2), ("seq", 2)])
def test_positive_exact_budget_identity_and_order_independence(mode: str, k: int) -> None:
    fwd = BudgetTracker(mode, k=k)
    rev = BudgetTracker(mode, k=k)

    r_labels = [f"r-{i}" for i in range(4 * k)]
    s_labels = [f"s-{i}" for i in range(3 * k)]
    for lbl in r_labels:
        fwd.record_rollout(lbl, prompt_tokens=100, completion_tokens=50, cached_tokens=80, cost_usd=0.01)
    for lbl in s_labels:
        fwd.record_session(lbl, prompt_tokens=200, completion_tokens=100, cached_tokens=160, cost_usd=0.02, retry_attempt=1)

    for lbl in reversed(s_labels):
        rev.record_session(lbl, prompt_tokens=200, completion_tokens=100, cached_tokens=160, cost_usd=0.02, retry_attempt=1)
    for lbl in reversed(r_labels):
        rev.record_rollout(lbl, prompt_tokens=100, completion_tokens=50, cached_tokens=80, cost_usd=0.01)

    lf = fwd.finalize()
    lr = rev.finalize()
    assert isinstance(lf, BudgetLedger)
    assert lf == lr
    assert lf.rollouts == 4 * k and lf.sessions == 3 * k
    assert lf.kv_cache_hit_pct == 80.0
    assert lf.retries == 3 * k
    assert lf.stopped_early is False
    assert lf.cost_usd == pytest.approx((4 * 0.01 + 3 * 0.02) * k)
    with pytest.raises(FrozenInstanceError):
        lf.rollouts = 0  # type: ignore[misc]


def test_negative_duplicates_mismatch_and_hard_caps() -> None:
    tracker = BudgetTracker("agg", k=1, max_cost_usd=0.05, max_total_tokens=500)
    tracker.record_rollout("base-1", prompt_tokens=100, completion_tokens=50, cost_usd=0.02)
    with pytest.raises(DuplicateLabelError, match="base-1"):
        tracker.record_rollout("base-1", prompt_tokens=10, cost_usd=0.01)
    with pytest.raises(DuplicateLabelError, match="empty"):
        tracker.record_session("   ")

    # USD cap blocks before admitting overflowing entry
    with pytest.raises(BudgetExceededError, match="cost"):
        tracker.record_session("inv-1", prompt_tokens=50, cost_usd=0.04)

    # Token cap blocks before admitting overflowing entry
    with pytest.raises(BudgetExceededError, match="tokens"):
        tracker.record_session("dom-1", prompt_tokens=300, completion_tokens=100, cost_usd=0.01)

    # Incomplete budget fails enforce_identity=True
    with pytest.raises(ValueError, match="R=4k"):
        tracker.finalize(enforce_identity=True)

    # Invalid constructor / negative / bool args rejected
    with pytest.raises(ValueError, match="mode"):
        BudgetTracker("bad", k=1)
    for bad_k in (0, -1, True):
        with pytest.raises(ValueError, match="k"):
            BudgetTracker("agg", k=bad_k)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        tracker.record_rollout("x", prompt_tokens=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        tracker.record_rollout("x", cost_usd=-0.1)


def test_boundary_early_stop_keep_base_and_zero_prompt_tokens() -> None:
    t = BudgetTracker("seq", k=1, max_keep_base_streak=2)
    t.record_rollout("base-1")
    assert t.record_outcome("KEEP_BASE") is False
    assert t.record_outcome("PROMOTE") is False
    assert t.record_outcome("KEEP_BASE") is False
    assert t.record_outcome("KEEP_BASE") is True
    ledger = t.finalize(enforce_identity=True)
    assert ledger.stopped_early is True
    assert ledger.stop_reason == "repeated_keep_base"
    assert ledger.kv_cache_hit_pct == 0.0
    bare = BudgetLedger(mode="agg", k=1, rollouts=4, sessions=3, cost_usd=0.0, kv_cache_hit_pct=0.0)
    assert bare.stopped_early is False

    # Exact float cap boundary and bool/zero validation guards
    exact = BudgetTracker("agg", k=1, max_cost_usd=0.05)
    exact.record_rollout("b1", cost_usd=0.02)
    exact.record_rollout("b2", cost_usd=0.03)
    with pytest.raises(ValueError):
        exact.record_rollout("b3", cost_usd=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="max_keep_base_streak"):
        BudgetTracker("agg", k=1, max_keep_base_streak=0)
    with pytest.raises(ValueError, match="max_keep_base_streak"):
        BudgetTracker("agg", k=1, max_keep_base_streak=True)  # type: ignore[arg-type]
