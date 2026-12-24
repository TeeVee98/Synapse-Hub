# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Two-Tier deterministic-first blind candidate selection keeping base always eligible."""
from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Callable, Sequence, TypeGuard


@dataclass(frozen=True)
class CandidateScore:
    """Deterministic Tier-1 gate signals and optional Tier-2 judge score for one candidate."""

    label: str
    is_base: bool
    verify_ok: bool | None
    pytest_ok: bool | None
    mutation_score: float | None
    judge_score: float | None = None


@dataclass(frozen=True)
class SelectionVerdict:
    """Final verdict from Two-Tier selection with anonymized ID map and unscored count."""

    chosen_label: str
    chosen_is_base: bool
    tier1_passed: bool
    mutation_score: float
    anonymized_map: dict[str, str] | None = None
    rejected: tuple[str, ...] = ()
    unscored_count: int = 0
    keep_base: bool = False


def _anon_token(index: int) -> str:
    chars: list[str] = []
    n = index
    while True:
        n, rem = divmod(n, 26)
        chars.append(chr(ord("A") + rem))
        if n == 0:
            break
        n -= 1
    return "".join(reversed(chars))


def _is_valid_score(value: float | None) -> TypeGuard[int | float]:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(float(value))


def _passes_tier1(cand: CandidateScore, min_mutation: float) -> bool:
    if cand.verify_ok is not True or cand.pytest_ok is not True:
        return False
    if not _is_valid_score(cand.mutation_score):
        return False
    return float(cand.mutation_score) >= min_mutation


def _is_unscored(cand: CandidateScore) -> bool:
    return (
        cand.verify_ok is None
        or cand.pytest_ok is None
        or not _is_valid_score(cand.mutation_score)
    )


def select_best_candidate(
    candidates: Sequence[CandidateScore],
    *,
    seed: int = 42,
    min_mutation: float = 80.0,
    blind_tiebreaker: Callable[[Sequence[tuple[str, CandidateScore]]], str | None] | None = None,
) -> SelectionVerdict:
    """Select the best candidate via Tier-1 hard gates and seeded blind Tier-2 tie-breaking."""
    if not candidates:
        raise ValueError("Candidate pool must not be empty")
    if (
        isinstance(min_mutation, bool)
        or not isinstance(min_mutation, (int, float))
        or not math.isfinite(float(min_mutation))
        or float(min_mutation) < 0.0
    ):
        raise ValueError("min_mutation must be a non-negative number")
    bases = [c for c in candidates if c.is_base]
    if not bases:
        raise ValueError("Candidate pool must include at least one base candidate")
    base_cand = sorted(bases, key=lambda c: c.label)[0]

    unscored = sum(1 for c in candidates if _is_unscored(c))
    survivors: list[CandidateScore] = []
    rejected: list[str] = []
    for cand in sorted(candidates, key=lambda c: c.label):
        if _passes_tier1(cand, float(min_mutation)):
            survivors.append(cand)
        else:
            rejected.append(cand.label)

    if not survivors:
        base_mut = float(base_cand.mutation_score) if _is_valid_score(base_cand.mutation_score) else 0.0
        return SelectionVerdict(
            chosen_label=base_cand.label,
            chosen_is_base=True,
            tier1_passed=False,
            mutation_score=base_mut,
            anonymized_map={},
            rejected=tuple(rejected),
            unscored_count=unscored,
            keep_base=True,
        )

    rng = random.Random(seed)
    shuffled = list(survivors)
    rng.shuffle(shuffled)
    anon_map = {_anon_token(i): c.label for i, c in enumerate(shuffled)}
    by_label = {c.label: c for c in survivors}

    chosen: CandidateScore | None = None
    if blind_tiebreaker is not None:
        blind_items = tuple(
            (anon, CandidateScore(anon, False, c.verify_ok, c.pytest_ok, c.mutation_score, c.judge_score))
            for anon, c in zip(anon_map.keys(), shuffled)
        )
        try:
            picked_anon = blind_tiebreaker(blind_items)
        except Exception:
            picked_anon = None
        if isinstance(picked_anon, str) and picked_anon in anon_map:
            chosen = by_label[anon_map[picked_anon]]

    if chosen is None:
        chosen = max(
            survivors,
            key=lambda c: (
                float(c.mutation_score) if _is_valid_score(c.mutation_score) else -1.0,
                float(c.judge_score) if _is_valid_score(c.judge_score) else -1.0,
                1 if c.is_base else 0,
                c.label,
            ),
        )

    return SelectionVerdict(
        chosen_label=chosen.label,
        chosen_is_base=chosen.is_base,
        tier1_passed=True,
        mutation_score=float(chosen.mutation_score) if _is_valid_score(chosen.mutation_score) else 0.0,
        anonymized_map=anon_map,
        rejected=tuple(rejected),
        unscored_count=unscored,
        keep_base=chosen.is_base,
    )
