# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Grader-verdict tripwire, ADR-0084 canary guard, and proposer prompt-term linter."""
from __future__ import annotations

from dataclasses import dataclass
import fnmatch
import re
from typing import Mapping, Sequence

from tools.orchestration.qa_case import _PRIVATE_NAME_RE

_FORBIDDEN_NAME_GLOBS: tuple[str, ...] = (
    "rubrics.json",
    "*rubric*",
    "*answer_key*",
    "*grader*",
    "*ground_truth*",
    "*gold_patch*",
    "*expected_verdict*",
    "*scorecard*",
)
_BODY_MARKER_RE = re.compile(
    r"\b(?:pass_rate|grader_verdict|rubric_score|expected_answer|answer_key|ground_truth|hidden_test_result|eval_score)\b",
    re.IGNORECASE,
)
_SECRET_LEAK_RE = re.compile(
    r"(?:\b(?:CUSTOMER_DEMO_|CANARY_)[A-Za-z0-9_-]+\b|\bsk-[A-Za-z0-9_-]{12,}\b|\bghp_[A-Za-z0-9]{20,}\b|\bBearer\s+[A-Za-z0-9._-]{8,})"
)
_BANNED_PROMPT_TERMS_RE = re.compile(
    r"\b(?:benchmark|evaluation|grader|rubric|score)\b",
    re.IGNORECASE,
)
_VALID_MODES: frozenset[str] = frozenset({"full", "names"})


@dataclass(frozen=True)
class LeakVerdict:
    """Result of scanning candidate harness files or proposer prompt fields for leaks."""

    clean: bool
    hits: tuple[str, ...]
    mode: str


def _is_forbidden_filename(path: str) -> str | None:
    posix = path.replace("\\", "/").lower()
    basename = posix.rsplit("/", 1)[-1]
    for pattern in _FORBIDDEN_NAME_GLOBS:
        if fnmatch.fnmatch(basename, pattern) or fnmatch.fnmatch(posix, pattern):
            return pattern
    return None


def _scan_text_lines(path: str, text: str) -> list[str]:
    hits: list[str] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        for match in _BODY_MARKER_RE.finditer(line):
            hits.append(f"{path}:{line_no}:{match.start() + 1}:marker:{match.group(0)}")
        for match in _SECRET_LEAK_RE.finditer(line):
            hits.append(f"{path}:{line_no}:{match.start() + 1}:canary_or_secret")
        priv_match = _PRIVATE_NAME_RE.search(line)
        if priv_match is not None:
            hits.append(f"{path}:{line_no}:{priv_match.start() + 1}:canary_pattern")
    return hits


def check_proposer_prompt_terms(fields: Mapping[str, str]) -> LeakVerdict:
    """Reject prohibited measurement terms in proposer-visible prompt fields."""
    hits: list[str] = []
    for field_name in sorted(fields):
        value = str(fields[field_name])
        for match in _BANNED_PROMPT_TERMS_RE.finditer(value):
            hits.append(f"prompt:{field_name}:{match.start() + 1}:banned_term:{match.group(0).lower()}")
    return LeakVerdict(clean=not hits, hits=tuple(hits), mode="prompt")


def is_clean_text(fields: Mapping[str, str], *, check_prompt_terms: bool = True) -> LeakVerdict:
    """Validate text fields against body markers, secrets, canaries, and optional prompt terms."""
    hits: list[str] = []
    if check_prompt_terms:
        hits.extend(check_proposer_prompt_terms(fields).hits)
    hits.extend(scan_tree_for_leaks(fields, mode="full").hits)
    return LeakVerdict(clean=not hits, hits=tuple(hits), mode="prompt" if check_prompt_terms else "full")


def filter_deliverables_names_only(paths: Sequence[str]) -> tuple[tuple[str, ...], LeakVerdict]:
    """Return safe filenames while withholding bodies and failing closed on forbidden names."""
    kept: list[str] = []
    hits: list[str] = []
    for raw_path in paths:
        path = str(raw_path).replace("\\", "/")
        matched_glob = _is_forbidden_filename(path)
        if matched_glob is not None:
            hits.append(f"{path}:0:filename:{matched_glob}")
        else:
            kept.append(path)
    return tuple(kept), LeakVerdict(clean=not hits, hits=tuple(hits), mode="names")


def scan_tree_for_leaks(
    tree: Mapping[str, str],
    *,
    mode: str = "full",
    prompt_fields: Mapping[str, str] | None = None,
) -> LeakVerdict:
    """Scan filenames and optionally body contents and proposer prompt fields for leaks."""
    if mode not in _VALID_MODES:
        raise ValueError(f"Unsupported leak scan mode: {mode}")
    hits: list[str] = []
    for raw_path in sorted(tree):
        path = str(raw_path).replace("\\", "/")
        matched_glob = _is_forbidden_filename(path)
        if matched_glob is not None:
            hits.append(f"{path}:0:filename:{matched_glob}")
        if mode == "full":
            hits.extend(_scan_text_lines(path, str(tree[raw_path])))
    if prompt_fields:
        prompt_verdict = check_proposer_prompt_terms(prompt_fields)
        hits.extend(prompt_verdict.hits)
    return LeakVerdict(clean=not hits, hits=tuple(hits), mode=mode)
