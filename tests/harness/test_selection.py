# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-39 part 4 contract tests for Two-Tier deterministic-first blind selection (M64)."""
from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from tools.harness.selection import CandidateScore, SelectionVerdict, select_best_candidate
from tools.orchestration.self_improve_harness import (
    CriticRubricEvaluator,
    EvalCaseDTO,
    EvalRegressionSuite,
    SelfImproveHarness,
)


def test_positive_mutation_veto_keeps_base_and_anonymized_blind_tiebreak() -> None:
    # Weak candidate drops mutation below 80% -> vetoed by Tier 1, base wins!
    pool = [
        CandidateScore("base-1", is_base=True, verify_ok=True, pytest_ok=True, mutation_score=86.0, judge_score=0.7),
        CandidateScore("weak-mut", is_base=False, verify_ok=True, pytest_ok=True, mutation_score=79.9, judge_score=0.99),
        CandidateScore("fail-pytest", is_base=False, verify_ok=True, pytest_ok=False, mutation_score=95.0, judge_score=0.99),
        CandidateScore("fail-verify", is_base=False, verify_ok=False, pytest_ok=True, mutation_score=95.0, judge_score=0.99),
        CandidateScore("none-mut", is_base=False, verify_ok=True, pytest_ok=True, mutation_score=None, judge_score=None),
    ]
    verdict = select_best_candidate(pool, seed=42, min_mutation=80.0)
    assert isinstance(verdict, SelectionVerdict)
    assert verdict.chosen_label == "base-1"
    assert verdict.chosen_is_base is True
    assert verdict.tier1_passed is True
    assert verdict.keep_base is True
    assert verdict.mutation_score == 86.0
    assert verdict.unscored_count == 1
    assert set(verdict.rejected) == {"weak-mut", "fail-pytest", "fail-verify", "none-mut"}
    with pytest.raises(FrozenInstanceError):
        verdict.chosen_label = "x"  # type: ignore[misc]

    # Seeded blind anonymized shuffling is deterministic and seed-sensitive
    winners = [
        CandidateScore("base-1", is_base=True, verify_ok=True, pytest_ok=True, mutation_score=90.0, judge_score=0.8),
        CandidateScore("inv-1", is_base=False, verify_ok=True, pytest_ok=True, mutation_score=90.0, judge_score=0.8),
        CandidateScore("dom-1", is_base=False, verify_ok=True, pytest_ok=True, mutation_score=90.0, judge_score=0.8),
    ]
    seen_ids: list[str] = []

    def _tie(items):
        seen_ids.extend(anon for anon, _c in items)
        assert set(anon for anon, _c in items) == {"A", "B", "C"}
        # Pick whichever got anonymized ID "B"
        return "B"

    v1 = select_best_candidate(winners, seed=7, blind_tiebreaker=_tie)
    v2 = select_best_candidate(winners, seed=7)
    assert v1.anonymized_map == v2.anonymized_map
    assert v1.chosen_label == v1.anonymized_map["B"]

    v_other = select_best_candidate(winners, seed=99)
    assert v_other.anonymized_map is not None
    # On tie with no tiebreaker, base wins conservatively
    assert v_other.chosen_label == "base-1" and v_other.chosen_is_base is True


def test_negative_all_fail_none_judge_and_self_improve_harness_bridge() -> None:
    all_bad = [
        CandidateScore("base-1", is_base=True, verify_ok=False, pytest_ok=True, mutation_score=None),
        CandidateScore("cand-1", is_base=False, verify_ok=None, pytest_ok=None, mutation_score=None),
    ]
    fb = select_best_candidate(all_bad)
    assert fb.chosen_label == "base-1" and fb.chosen_is_base is True
    assert fb.tier1_passed is False and fb.keep_base is True and fb.unscored_count == 2
    assert fb.mutation_score == 0.0

    # Raising/unknown blind tiebreaker degrades cleanly to deterministic fallback (never crash)
    survivors = [
        CandidateScore("base-1", is_base=True, verify_ok=True, pytest_ok=True, mutation_score=85.0, judge_score=0.5),
        CandidateScore("cand-2", is_base=False, verify_ok=True, pytest_ok=True, mutation_score=92.0, judge_score=0.9),
    ]
    err_v = select_best_candidate(survivors, blind_tiebreaker=lambda _items: (_ for _ in ()).throw(RuntimeError("judge down")))
    assert err_v.chosen_label == "cand-2" and err_v.chosen_is_base is False
    unk_v = select_best_candidate(survivors, blind_tiebreaker=lambda _items: "ZZZ")
    assert unk_v.chosen_label == "cand-2"

    # SelfImproveHarness bridge preserves existing API
    harness = SelfImproveHarness(
        EvalRegressionSuite("s", [EvalCaseDTO("1", "x", "x")]),
        CriticRubricEvaluator({"c": 1.0}),
    )
    hv = harness.evaluate_two_tier(survivors, seed=11, min_mutation=80.0)
    assert hv.chosen_label == "cand-2" and hv.tier1_passed is True

    # Invalid pool inputs rejected
    with pytest.raises(ValueError, match="empty"):
        select_best_candidate([])
    with pytest.raises(ValueError, match="base"):
        select_best_candidate([CandidateScore("only", is_base=False, verify_ok=True, pytest_ok=True, mutation_score=90.0)])
    with pytest.raises(ValueError, match="min_mutation"):
        select_best_candidate(survivors, min_mutation=-1.0)
    with pytest.raises(ValueError, match="min_mutation"):
        select_best_candidate(survivors, min_mutation=True)  # type: ignore[arg-type]
    assert select_best_candidate([CandidateScore("base-1", True, True, True, 0.0)], min_mutation=0.0).tier1_passed is True
