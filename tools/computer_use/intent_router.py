# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Zero-token bilingual VI/EN instant command router (<50ms target)."""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Tuple

from tools.computer_use.contracts import CuRouteDecisionDTO, ExecutionSurface
from tools.core.bilingual_intent_normalizer import normalize_bilingual_text

_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class _InstantRule:
    canonical_action: str
    target_surface: ExecutionSurface
    patterns: Tuple[re.Pattern[str], ...]
    browser_only: bool = False
    confidence: float = 0.92


def _fold_ascii(text: str) -> str:
    """Fold Unicode NFC/NFD Vietnamese text to lowercase ASCII for fast matching."""
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    replaced = stripped.replace("\u0111", "d").replace("\u0110", "D")
    return _WS_RE.sub(" ", replaced.lower()).strip()


_INSTANT_RULES: Tuple[_InstantRule, ...] = (
    _InstantRule(
        canonical_action="rerun_failed_and_export_excel",
        target_surface="cli_api",
        patterns=(
            re.compile(r"\b(?:chay lai|rerun|re-run)\b.*\b(?:loi|failed)\b.*\b(?:excel|xlsx)\b"),
            re.compile(r"\b(?:chay lai|rerun)\b.*\b(?:test|tests)\b.*\b(?:nguyen nhan|root cause|rca)\b"),
        ),
        confidence=0.95,
    ),
    _InstantRule(
        canonical_action="rerun_failed_tests",
        target_surface="cli_api",
        patterns=(
            re.compile(r"\b(?:chay lai|rerun|re-run)\b.*\b(?:test|tests)\b.*\b(?:loi|failed)\b"),
        ),
        confidence=0.93,
    ),
    _InstantRule(
        canonical_action="browser_new_tab",
        target_surface="playwright",
        patterns=(
            re.compile(r"\b(?:open new tab|new tab|mo tab moi)\b"),
        ),
        browser_only=True,
        confidence=0.94,
    ),
    _InstantRule(
        canonical_action="browser_reload_page",
        target_surface="playwright",
        patterns=(
            re.compile(r"\b(?:reload page|refresh page|tai lai trang|f5)\b"),
        ),
        browser_only=True,
        confidence=0.94,
    ),
    _InstantRule(
        canonical_action="browser_close_tab",
        target_surface="playwright",
        patterns=(
            re.compile(r"\b(?:close tab|dong tab)\b"),
        ),
        browser_only=True,
        confidence=0.93,
    ),
    _InstantRule(
        canonical_action="browser_focus_address_bar",
        target_surface="playwright",
        patterns=(
            re.compile(r"\b(?:address bar|url bar|thanh dia chi)\b"),
        ),
        browser_only=True,
        confidence=0.91,
    ),
    _InstantRule(
        canonical_action="capture_screenshot",
        target_surface="desktop_ax",
        patterns=(
            re.compile(r"\b(?:screenshot|chup man hinh|capture screen)\b"),
        ),
        confidence=0.92,
    ),
    _InstantRule(
        canonical_action="export_excel_report",
        target_surface="cli_api",
        patterns=(
            re.compile(r"\b(?:xuat bao cao excel|export excel|export xlsx)\b"),
        ),
        confidence=0.92,
    ),
    _InstantRule(
        canonical_action="open_application",
        target_surface="desktop_ax",
        patterns=(
            re.compile(r"\b(?:open app|launch app|mo ung dung|mo app)\b"),
        ),
        confidence=0.88,
    ),
)


def route_bilingual_cu_intent(
    raw_text: str,
    *,
    locale: str = "vi",
    is_browser: bool = False,
) -> CuRouteDecisionDTO:
    """Classify VI/EN Computer Use intents locally with zero LLM tokens."""
    t0 = time.perf_counter()
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return CuRouteDecisionDTO(
            matched_instant=False,
            canonical_action="",
            target_surface="cli_api",
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            confidence=0.0,
        )

    folded = _fold_ascii(cleaned)
    canonical_en = _fold_ascii(normalize_bilingual_text(cleaned))
    haystack = f"{folded} | {canonical_en}"

    for rule in _INSTANT_RULES:
        if rule.browser_only and not is_browser:
            continue
        if any(pat.search(folded) or pat.search(haystack) for pat in rule.patterns):
            return CuRouteDecisionDTO(
                matched_instant=True,
                canonical_action=rule.canonical_action,
                target_surface=rule.target_surface,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                confidence=rule.confidence,
                arguments=(("locale", locale), ("is_browser", "true" if is_browser else "false")),
            )

    return CuRouteDecisionDTO(
        matched_instant=False,
        canonical_action="",
        target_surface="playwright" if is_browser else "cli_api",
        latency_ms=(time.perf_counter() - t0) * 1000.0,
        confidence=0.0,
        arguments=(("locale", locale),),
    )
