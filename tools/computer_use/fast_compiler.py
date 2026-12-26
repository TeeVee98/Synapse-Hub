# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Zero-LLM deterministic fast compiler for direct EN/VI Computer Use commands."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, List, Optional, Tuple

from tools.computer_use.contracts import LiveActionStepDTO, LiveTurnPlanDTO
from tools.computer_use.grounding.ax_matcher import (
    fold_diacritics,
    match_ax_unicode,
    match_ax_unicode_candidates,
)

MIN_REF_MATCH_SCORE: float = 0.90
_INJECTION_RE = re.compile(r"ignore\s+previous\s+instructions|system\s+prompt|override\s+policy", re.IGNORECASE)


@dataclass(frozen=True)
class RouteTrace:
    """Immutable routing telemetry proving whether a deterministic route bypassed AI providers."""

    surface: str
    reason: str
    provider_calls: int
    verified: bool

_COMPLEX_GOAL_MARKERS: Tuple[str, ...] = (
    " and ",
    " then ",
    ",",
    ";",
    " va ",
    " roi ",
    "sau do",
    "explore",
    "find bug",
    "comment",
    "report",
    "login flow",
)

_URL_RE = re.compile(r"^(?:open|go to|navigate to|mo)\s+(https?://\S+)\s*$", re.IGNORECASE)
_ASSERT_TEXT_RE = re.compile(
    r"^(?:assert\s+text|verify\s+text|check\s+text|kiem\s+tra\s+chu)\s+['\"]([^'\"]+)['\"]\s*$",
    re.IGNORECASE,
)
_ASSERT_URL_RE = re.compile(
    r"^(?:assert\s+url|verify\s+url|kiem\s+tra\s+url)\s+['\"]([^'\"]+)['\"]\s*$",
    re.IGNORECASE,
)
_FILL_RE = re.compile(
    r"^(?:fill|type|enter|dien|nhap)\s+(.+?)\s+(?:with|voi)\s+['\"]?(.+?)['\"]?\s*$",
    re.IGNORECASE,
)
_CLICK_RE = re.compile(
    r"^(?:click|press|tap|bam|nhan)\s+['\"]?(.+?)['\"]?\s*$",
    re.IGNORECASE,
)
_CHECK_RE = re.compile(
    r"^(?:check|tick|chon)\s+['\"]?(.+?)['\"]?\s*$",
    re.IGNORECASE,
)


def _elements_to_nodes(observation: Dict[str, object]) -> List[Dict[str, object]]:
    raw = observation.get("elements")
    if not isinstance(raw, list):
        return []
    nodes: List[Dict[str, object]] = []
    for item in raw:
        if isinstance(item, dict) and item.get("ref") and item.get("label"):
            nodes.append(
                {
                    "role": str(item.get("role", "")),
                    "label": str(item.get("label", "")),
                    "locator": str(item.get("ref", "")),
                }
            )
    return nodes


def _resolve_unique_ref(label: str, observation: Dict[str, object]) -> Optional[str]:
    nodes = _elements_to_nodes(observation)
    if not nodes:
        return None
    matched = match_ax_unicode(label, nodes, min_score=MIN_REF_MATCH_SCORE)
    if matched is None:
        return None
    locator = str(matched.get("locator", "")).strip()
    if not locator:
        return None
    return locator


def can_fast_compile_browser_goal(goal: str) -> bool:
    """Return True iff goal matches an unambiguous deterministic browser command pattern."""
    cleaned = (goal or "").strip()
    if not cleaned:
        return False
    folded = fold_diacritics(cleaned)
    if any(marker in f" {folded} " for marker in _COMPLEX_GOAL_MARKERS):
        return False
    if _URL_RE.match(cleaned) or _ASSERT_TEXT_RE.match(folded) or _ASSERT_URL_RE.match(folded):
        return True
    return bool(_FILL_RE.match(cleaned) or _CHECK_RE.match(cleaned) or _CLICK_RE.match(cleaned))


def try_compile_deterministic_turn(
    goal: str,
    observation: Dict[str, object],
) -> Optional[LiveTurnPlanDTO]:
    """Compile a simple, unambiguous EN/VI command directly to @eN steps in <2ms (0 LLM tokens)."""
    cleaned = (goal or "").strip()
    if not cleaned:
        return None

    folded = fold_diacritics(cleaned)
    if any(marker in f" {folded} " for marker in _COMPLEX_GOAL_MARKERS):
        return None

    m_url = _URL_RE.match(cleaned)
    if m_url is not None:
        url = m_url.group(1)
        return LiveTurnPlanDTO(
            steps=(
                LiveActionStepDTO(surface="playwright", action="goto", target=url),
                LiveActionStepDTO(surface="playwright", action="assert_url", target="page", value=url),
            ),
            done=True,
            summary=f"fast_compile: goto {url}",
        )

    m_text = _ASSERT_TEXT_RE.match(folded)
    if m_text is not None:
        raw_match = _ASSERT_TEXT_RE.match(cleaned)
        needle = raw_match.group(1) if raw_match is not None else m_text.group(1)
        return LiveTurnPlanDTO(
            steps=(
                LiveActionStepDTO(surface="playwright", action="assert_text", target="body", value=needle),
            ),
            done=True,
            summary=f"fast_compile: assert_text '{needle}'",
        )

    m_aurl = _ASSERT_URL_RE.match(folded)
    if m_aurl is not None:
        raw_match = _ASSERT_URL_RE.match(cleaned)
        needle = raw_match.group(1) if raw_match is not None else m_aurl.group(1)
        return LiveTurnPlanDTO(
            steps=(
                LiveActionStepDTO(surface="playwright", action="assert_url", target="page", value=needle),
            ),
            done=True,
            summary=f"fast_compile: assert_url '{needle}'",
        )

    m_fill = _FILL_RE.match(cleaned)
    if m_fill is not None:
        ref = _resolve_unique_ref(m_fill.group(1), observation)
        if ref is None:
            return None
        value = m_fill.group(2)
        return LiveTurnPlanDTO(
            steps=(
                LiveActionStepDTO(surface="playwright", action="fill", target=ref, value=value),
            ),
            done=True,
            summary=f"fast_compile: fill {ref}",
        )

    m_check = _CHECK_RE.match(cleaned)
    if m_check is not None:
        ref = _resolve_unique_ref(m_check.group(1), observation)
        if ref is None:
            return None
        return LiveTurnPlanDTO(
            steps=(
                LiveActionStepDTO(surface="playwright", action="check", target=ref),
            ),
            done=True,
            summary=f"fast_compile: check {ref}",
        )

    m_click = _CLICK_RE.match(cleaned)
    if m_click is not None:
        ref = _resolve_unique_ref(m_click.group(1), observation)
        if ref is None:
            return None
        return LiveTurnPlanDTO(
            steps=(
                LiveActionStepDTO(surface="playwright", action="click", target=ref),
            ),
            done=True,
            summary=f"fast_compile: click {ref}",
        )

    return None


def compile_with_route_trace(
    goal: str,
    observation: Dict[str, object],
    *,
    provider_selected: bool = False,
    has_guides: bool = False,
    has_testcase: bool = False,
    policy_blocked: bool = False,
) -> Tuple[Optional[LiveTurnPlanDTO], RouteTrace]:
    """Compile exact EN/VI commands deterministically with explicit RouteTrace (0 provider calls)."""
    del provider_selected
    if has_guides:
        return None, RouteTrace("playwright", "guides_present", 0, False)
    if has_testcase:
        return None, RouteTrace("playwright", "testcase_present", 0, False)
    if policy_blocked:
        return None, RouteTrace("playwright", "policy_blocked", 0, False)
    if _INJECTION_RE.search(goal or ""):
        return None, RouteTrace("playwright", "deceptive_text_blocked", 0, False)
    plan = try_compile_deterministic_turn(goal, observation)
    if plan is None:
        return None, RouteTrace("playwright", "no_deterministic_match", 0, False)
    nodes = _elements_to_nodes(observation)
    m_click = _CLICK_RE.match((goal or "").strip())
    if m_click is not None and nodes:
        cands = match_ax_unicode_candidates(m_click.group(1), nodes, min_score=MIN_REF_MATCH_SCORE)
        if len(cands) > 1:
            return None, RouteTrace("playwright", "ambiguous_target", 0, False)
    return plan, RouteTrace("playwright", "deterministic_match", 0, True)
