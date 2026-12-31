# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Compress agent observations and rank previously scored repair attempts."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import math
import re
import sys
from typing import AbstractSet, Literal, Sequence, TypedDict


class _RequiredHistoryFields(TypedDict):
    role: str
    content: str


class HistoryTurn(_RequiredHistoryFields, total=False):
    message_type: str
    kind: str
    file: str
    is_demo: bool
    cache_control: dict[str, Literal["ephemeral"]]


@dataclass(frozen=True)
class HistoryCompressionReceiptDTO:
    original_turns: int
    processed_turns: int
    elided_observations: int
    closed_windows_elided: int
    cache_breakpoints_placed: int
    estimated_tokens_before: int
    estimated_tokens_after: int


@dataclass(frozen=True)
class TrajectoryChoiceDTO:
    chosen_index: int
    preselected_indices: tuple[int, ...]
    scores: tuple[float, ...]
    rationale: str


@dataclass(frozen=True)
class SubmitReviewReceiptDTO:
    approved: bool
    files_changed: tuple[str, ...]
    syntax_valid: bool
    clean_pom_valid: bool
    blocking_reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class UsageAnchoredEstimateDTO:
    total_tokens: int
    anchor_index: int | None
    anchor_tokens: int
    trailing_tokens: int
    cut_index: int


def _context_start(messages: Sequence[dict[str, object]]) -> int:
    for index in reversed(range(len(messages))):
        turn = messages[index]
        if "compaction" in (turn.get("role"), turn.get("type"), turn.get("kind")):
            return index
    return 0


def _usage_tokens(turn: dict[str, object]) -> int:
    if turn.get("role") != "assistant":
        return 0
    if turn.get("stop_reason", turn.get("stopReason")) in ("error", "aborted"):
        return 0
    usage = turn.get("usage")
    if not isinstance(usage, dict):
        return 0
    total = usage.get("total_tokens", usage.get("totalTokens"))
    if total is None:
        counts = (usage.get("input_tokens", usage.get("prompt_tokens", 0)),
                  usage.get("output_tokens", usage.get("completion_tokens", 0)))
        if all(type(count) is int and count >= 0 for count in counts):
            total = sum(c for c in counts if isinstance(c, int))
    return total if type(total) is int and total > 0 else 0


def last_assistant_usage_index(messages: Sequence[dict[str, object]]) -> int | None:
    for index in reversed(range(_context_start(messages), len(messages))):
        if _usage_tokens(messages[index]):
            return index
    return None


def _turn_tokens(turn: dict[str, object], include_reasoning: bool) -> int:
    content = turn.get("content", "")
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    reasoning = turn.get("reasoning")
    length = len(text)
    if include_reasoning and isinstance(reasoning, str):
        length += len(reasoning)
    return (length + 3) // 4


def select_compaction_cut_index(
    messages: Sequence[dict[str, object]], keep_recent_tokens: int = 20000,
) -> int:
    """Retain complete user turns, including tool responses to assistant calls."""
    start = _context_start(messages)
    budget = max(1, keep_recent_tokens)
    for index in reversed(range(start, len(messages))):
        budget -= _turn_tokens(messages[index], False)
        if budget <= 0 and messages[index].get("role") == "user":
            return index
    return start


def estimate_usage_anchored_tokens(
    messages: Sequence[dict[str, object]], keep_recent_tokens: int = 20000,
    include_reasoning_floor: bool = False,
) -> UsageAnchoredEstimateDTO:
    anchor = last_assistant_usage_index(messages)
    start = _context_start(messages) if anchor is None else anchor + 1
    reported = 0 if anchor is None else _usage_tokens(messages[anchor])
    trailing = sum(_turn_tokens(turn, include_reasoning_floor) for turn in messages[start:])
    return UsageAnchoredEstimateDTO(
        reported + trailing, anchor, reported, trailing,
        select_compaction_cut_index(messages, keep_recent_tokens),
    )


def _is_observation(turn: HistoryTurn) -> bool:
    return turn["role"] == "tool" or turn.get("message_type") == "observation"


def _replace_content(turn: HistoryTurn, description: str) -> HistoryTurn:
    count = len(turn["content"].splitlines())
    updated = turn.copy()
    updated["content"] = f"{description}: ({count} lines omitted)"
    return updated


class LastNObservationsProcessor:
    """Omit older environment output outside the protected observations."""

    def __init__(self, keep_last: int = 3):
        self.keep_last = max(1, keep_last)

    def protected_indices(self, history: Sequence[HistoryTurn]) -> set[int]:
        observations = [index for index, turn in enumerate(history) if _is_observation(turn)]
        return {0, *observations[-self.keep_last:]} | {
            index for index, turn in enumerate(history) if turn["role"] == "system" or turn.get("is_demo", False)
        }

    def process(
        self, history: Sequence[HistoryTurn], protected: AbstractSet[int]
    ) -> tuple[list[HistoryTurn], int]:
        result = list(history)
        count = 0
        for index, turn in enumerate(history):
            if index not in protected and _is_observation(turn):
                result[index] = _replace_content(turn, "Old environment output")
                count += 1
        return result, count


class ClosedWindowElisionProcessor:
    """Omit superseded windows for a file reopened or edited later."""

    def process(
        self, history: Sequence[HistoryTurn], protected: AbstractSet[int]
    ) -> tuple[list[HistoryTurn], set[int]]:
        result = list(history)
        seen: set[str] = set()
        elided: set[int] = set()
        for index in reversed(range(len(history))):
            turn = history[index]
            path = turn.get("file")
            kind = turn.get("kind")
            if not path or not _is_observation(turn) or kind not in ("window", "edit"):
                continue
            if kind == "window" and path in seen and index not in protected:
                result[index] = _replace_content(turn, "Outdated file window")
                elided.add(index)
            seen.add(path)
        return result, elided


class CacheControlBreakpointProcessor:
    """Refresh ephemeral checkpoints on the most recent user and tool turns."""

    def __init__(self, count: int = 2):
        self.count = max(0, count)

    def process(self, history: Sequence[HistoryTurn]) -> tuple[list[HistoryTurn], int]:
        eligible = [index for index, turn in enumerate(history) if turn["role"] in ("user", "tool")]
        placed = set(eligible[-self.count:]) if self.count else set()
        result = []
        for index, turn in enumerate(history):
            updated = turn.copy()
            updated.pop("cache_control", None)
            if index in placed:
                updated["cache_control"] = {"type": "ephemeral"}
            result.append(updated)
        return result, len(placed)


_ANSI_SEQUENCE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_SAFE_NOISE_PATTERN = re.compile(r"\^[A-Za-z0-9 _:;,!/=-]+(?:\.\*)?\$?")


class RegexNoiseFilterProcessor:
    """Strip ANSI codes and filter log lines using bounded, anchored patterns."""

    def __init__(self, patterns: Sequence[str] = (r"^DEBUG: .*$",)):
        compiled = []
        for pattern in patterns:
            try:
                regex = re.compile(pattern)
            except re.error as error:
                raise ValueError(f"Invalid noise pattern: {error}") from error
            if _SAFE_NOISE_PATTERN.fullmatch(pattern) is None:
                raise ValueError("A noise pattern must start with an anchored literal prefix")
            compiled.append(regex)
        self.patterns = tuple(compiled)

    def process(self, history: Sequence[HistoryTurn], protected: AbstractSet[int]) -> list[HistoryTurn]:
        result = list(history)
        for index, turn in enumerate(history):
            if index in protected or not _is_observation(turn):
                continue
            lines = []
            for raw_line in turn["content"].splitlines(keepends=True):
                if len(raw_line) > 4096:
                    lines.append(raw_line)
                    continue
                line = _ANSI_SEQUENCE.sub("", raw_line)
                if not any(pattern.search(line) for pattern in self.patterns):
                    lines.append(line)
            updated = turn.copy()
            updated["content"] = "".join(lines)
            result[index] = updated
        return result


def _validate_history(history: object) -> None:
    if not isinstance(history, Sequence):
        raise ValueError("History must be a sequence of turns")
    for turn in history:
        if not isinstance(turn, dict) or not all(isinstance(turn.get(key), str) for key in ("role", "content")):
            raise ValueError("Each turn requires string role and content fields")
        for key in ("message_type", "kind", "file"):
            if key in turn and not isinstance(turn[key], str):
                raise ValueError(f"History field {key} must be a string")


def _estimated_tokens(history: Sequence[HistoryTurn]) -> int:
    return sum(math.ceil(len(turn["content"]) / 4) for turn in history)


class HistoryProcessorPipeline:
    """Compose noise filtering, window elision, observation retention, and checkpoints."""

    def __init__(
        self,
        keep_last: int = 3,
        cache_breakpoints: int = 2,
        noise_patterns: Sequence[str] = (r"^DEBUG: .*$",),
    ):
        self.observations = LastNObservationsProcessor(keep_last)
        self.windows = ClosedWindowElisionProcessor()
        self.breakpoints = CacheControlBreakpointProcessor(cache_breakpoints)
        self.noise = RegexNoiseFilterProcessor(noise_patterns)

    def process(self, history: Sequence[HistoryTurn]) -> tuple[list[HistoryTurn], HistoryCompressionReceiptDTO]:
        _validate_history(history)
        protected = self.observations.protected_indices(history)
        filtered = self.noise.process(history, protected)
        windows, closed = self.windows.process(filtered, protected)
        elided, observations = self.observations.process(windows, protected | closed)
        processed, checkpoints = self.breakpoints.process(elided)
        return processed, HistoryCompressionReceiptDTO(
            len(history), len(processed), observations, len(closed), checkpoints,
            _estimated_tokens(history), _estimated_tokens(processed),
        )


class TrajectoryChooser:
    """Screen attempts by preliminary score, then select by final verification score."""

    def choose(
        self, screening_scores: Sequence[float], scores: Sequence[float], *, top_k: int = 3
    ) -> TrajectoryChoiceDTO:
        if not scores or len(screening_scores) != len(scores) or top_k < 1:
            raise ValueError("Provide equally sized non-empty score lists and a positive top_k")
        if not all(math.isfinite(score) for score in (*screening_scores, *scores)):
            raise ValueError("Trajectory scores must be finite")

        ranked = sorted(range(len(scores)), key=lambda index: (-screening_scores[index], index))
        preselected = tuple(ranked[:top_k])
        chosen = min(preselected, key=lambda index: (-scores[index], index))
        return TrajectoryChoiceDTO(
            chosen, preselected, tuple(scores),
            "Highest final verification score in the preselection, with input order breaking ties.",
        )


@dataclass(frozen=True)
class CompactionRecallResultDTO:
    """Immutable receipt for integer-scored compaction and MMR turn-boundary recall."""

    score_table: tuple[tuple[str, int], ...]
    selected_unit_keys: tuple[str, ...]
    bytes_used: int
    diff_hunks_summary: str = ""


_COMPACTION_WEIGHTS: dict[str, int] = {
    "toolerr": 500,
    "decision": 400,
    "prompt": 300,
    "edit": 220,
    "index": 140,
}


def score_compaction_candidate(
    section: Literal["toolerr", "decision", "prompt", "edit", "index"],
    current_turn: int,
    item_turn: int,
    repeat_count: int,
) -> int:
    """Pure-integer weighted decay score: round(weight * decay_x1000 * (1 + floor(log2(repeat))) / 1000)."""
    if section not in _COMPACTION_WEIGHTS:
        raise ValueError(f"Unsupported compaction section: {section!r}")
    age = min(max(0, current_turn - item_turn), 127)
    decay_x1000 = max(100, 1000 - age * 7)
    bonus = max(1, repeat_count).bit_length()
    return round((_COMPACTION_WEIGHTS[section] * decay_x1000 * bonus) / 1000)


def _jaccard_overlap(a: set[str], b: set[str]) -> float:
    union = len(a | b)
    return (len(a & b) / union) if union else 0.0


def pick_mmr_recall_units(
    query: str,
    units: Sequence[tuple[str, str, float]],
    budget_bytes: int,
    lam: float = 0.7,
    min_score: float = 0.1,
) -> tuple[str, ...]:
    """Selects whole recall units via greedy MMR within a strict UTF-8 byte budget."""
    if budget_bytes <= 0 or not units:
        return ()
    pool = [u for u in units if u[2] >= min_score]
    if not pool:
        return ()
    query_words = set(re.findall(r"[a-z0-9_]+", (query or "").lower()))
    top_score = max(u[2] for u in pool)
    word_sets = [set(re.findall(r"[a-z0-9_]+", u[1].lower())) for u in pool]
    remaining = list(range(len(pool)))
    chosen: list[int] = []
    used = 0
    while remaining:
        best_idx = max(
            remaining,
            key=lambda i: lam * (pool[i][2] / top_score)
            + (0.01 * _jaccard_overlap(query_words, word_sets[i]) if query_words else 0.0)
            - (1.0 - lam) * max((_jaccard_overlap(word_sets[i], word_sets[j]) for j in chosen), default=0.0),
        )
        remaining.remove(best_idx)
        cost = len(pool[best_idx][1].encode("utf-8"))
        if used + cost > budget_bytes:
            continue
        used += cost
        chosen.append(best_idx)
    return tuple(pool[i][0] for i in chosen)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep-last", type=int, default=3)
    parser.add_argument("--cache-breakpoints", type=int, default=2)
    parser.add_argument("--json", action="store_true", help="Print compressed history and the receipt as JSON")
    args = parser.parse_args(argv)

    try:
        history = json.load(sys.stdin)
        processed, receipt = HistoryProcessorPipeline(args.keep_last, args.cache_breakpoints).process(history)
    except ValueError as error:
        print(json.dumps({"error": str(error)}) if args.json else str(error))
        return 2
    if args.json:
        print(json.dumps({"history": processed, "receipt": asdict(receipt)}))
    else:
        print(f"Processed {receipt.processed_turns} turns and elided {receipt.elided_observations} observations.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
