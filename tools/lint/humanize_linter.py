#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Humanize & Anti-AI Slop Linter (Enterprise QA Hub)
-------------------------------------------------
Scans documentation, test docstrings, commit messages, and PR descriptions
to detect and eliminate robotic AI buzzwords, cliches, and formatting quirks.
Provides clear, natural, human-grade plain text replacements.

Inspired by fcakyon/claude-codex-settings and Wikipedia's Signs of AI Writing.
"""
from __future__ import annotations

import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:
    pass


import argparse
import ast
import csv
import importlib
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Literal, Optional, Tuple

try:
    from tools.core.vietnamese_nlp_utils import canonicalize_tone_placement
except ImportError:
    def canonicalize_tone_placement(text: str) -> str:
        """Fallback NFC normalization when vietnamese_nlp_utils is unavailable."""
        return unicodedata.normalize("NFC", text)

# Enforce UTF-8 output encoding
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


def masked(text: str, keep: List[bool]) -> str:
    """Mask excluded characters with spaces while preserving newlines."""
    return "".join(char if char in "\r\n" or keep[i] else " " for i, char in enumerate(text))


_NON_PROSE_SPAN_PATTERNS = (
    re.compile(r"(?<=\]\()[^)\r\n]+(?=\))"),
    re.compile(r"https?://[^\s)\]]+"),
    re.compile(
        r"(?<![a-zA-Z0-9_])[\w./\-]+\.(?:md|py|ts|tsx|js|jsx|json|ya?ml|groovy|toml|sh|csv|xlsx)(?![a-zA-Z0-9_])",
        re.IGNORECASE,
    ),
    # Mask 4+ segment kebab-case identifiers or 3-segment slugs containing digits
    # without masking alphabetic 3-segment slop like 'ever-evolving-landscape'.
    re.compile(
        r"(?<![a-zA-Z0-9\-])(?:[a-z0-9]+(?:-[a-z0-9]+){3,}|(?=[a-z0-9\-]*\d)[a-z0-9]+(?:-[a-z0-9]+){2})(?![a-zA-Z0-9\-])",
        re.IGNORECASE,
    ),
)

_BLANK_LINE_RE = re.compile(r"\r?\n[ \t]*\r?\n")
_HTML_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")
_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n[\s\S]*?\r?\n---[ \t]*(?:\r?\n|\Z)")


def _mask_span(keep: List[bool], start: int, end: int) -> None:
    for idx in range(start, min(end, len(keep))):
        keep[idx] = False


def _mask_non_prose_tokens(text: str, keep: List[bool]) -> None:
    """Mask link targets, file paths, URLs, HTML comments, and technical slugs without altering offsets."""
    for match in _HTML_COMMENT_RE.finditer(text):
        _mask_span(keep, match.start(), match.end())
    for pattern in _NON_PROSE_SPAN_PATTERNS:
        for match in pattern.finditer(text):
            _mask_span(keep, match.start(), match.end())


_BACKTICK_RUN_RE = re.compile(r"`+")
_TRANSLATE_SCAN_TABLE = str.maketrans({
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u00a0": " ",
    "\u202f": " ",
    "\u2007": " ",
    "\u200b": " ",
    "\ufeff": " ",
})
_EMPH_DOUBLE_RE = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_EMPH_STAR_RE = re.compile(r"(?<!\*)\*(?![\s*])([^*\n]+?)(?<![\s*])\*(?!\*)")
_EMPH_UNDER_RE = re.compile(r"(?<![a-zA-Z0-9_])_(?![\s_])([^_\n]+?)(?<![\s_])_(?![a-zA-Z0-9_])")


def _normalize_scan_chars(text: str) -> str:
    """Apply Unicode NFC normalization and offset-preserving quote/space normalization."""
    return unicodedata.normalize("NFC", text).translate(_TRANSLATE_SCAN_TABLE)


def _strip_inline_emphasis_for_scan(segment: str) -> Tuple[str, List[int]]:
    """Strip inline Markdown emphasis delimiters while tracking original character indices."""
    drop: set[int] = set()
    for match in _EMPH_DOUBLE_RE.finditer(segment):
        drop.add(match.start())
        drop.add(match.start() + 1)
        drop.add(match.end() - 2)
        drop.add(match.end() - 1)
    for match in _EMPH_STAR_RE.finditer(segment):
        if match.start() not in drop and (match.end() - 1) not in drop:
            drop.add(match.start())
            drop.add(match.end() - 1)
    for match in _EMPH_UNDER_RE.finditer(segment):
        if match.start() not in drop and (match.end() - 1) not in drop:
            drop.add(match.start())
            drop.add(match.end() - 1)
    chars: List[str] = []
    pos_map: List[int] = []
    for idx, ch in enumerate(segment):
        if idx in drop:
            continue
        chars.append(ch)
        pos_map.append(idx)
    return "".join(chars), pos_map


def _find_exact_backtick_close(text: str, start: int, tick_count: int, limit: int) -> int:
    """Find a closing run of exactly tick_count backticks before limit (CommonMark rule)."""
    for match in _BACKTICK_RUN_RE.finditer(text, start, limit):
        if match.end() - match.start() == tick_count:
            return match.start()
    return -1


def md_text(text: str) -> str:
    """Mask YAML frontmatter, code fences, inline backticks, HTML comments, and non-text spans."""
    keep = [True] * len(text)

    fm_match = _FRONTMATTER_RE.match(text)
    if fm_match:
        _mask_span(keep, fm_match.start(), fm_match.end())

    offset = 0
    fence = None
    for line in text.splitlines(keepends=True):
        if keep[offset]:
            match = re.match(r" {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\r\n"))
            if fence:
                _mask_span(keep, offset, offset + len(line))
                if (
                    match
                    and match.group(1)[0] == fence[0]
                    and len(match.group(1)) >= len(fence)
                    and not match.group(2).strip()
                ):
                    fence = None
            elif match:
                fence = match.group(1)
                _mask_span(keep, offset, offset + len(line))
        offset += len(line)

    i = 0
    length = len(text)
    while i < length:
        if text[i] != "`" or not keep[i]:
            i += 1
            continue
        end = i
        while end < length and text[end] == "`":
            end += 1
        tick_count = end - i
        para_match = _BLANK_LINE_RE.search(text, end)
        para_limit = para_match.start() if para_match else length
        close = _find_exact_backtick_close(text, end, tick_count, para_limit)
        if close < 0:
            i = end
            continue
        _mask_span(keep, i, close + tick_count)
        i = close + tick_count

    _mask_non_prose_tokens(text, keep)
    return masked(text, keep)


# Severity ordering for filtering and deduplication priority
SEVERITY_ORDER: Dict[str, int] = {"info": 0, "warning": 1, "error": 2}

# Stock AI buzzwords with direct plain-word swaps (base forms only; no duplicate inflected keys)
BUZZWORD_SWAPS: Dict[str, str] = {
    "leverage": "use",
    "utilize": "use",
    "plethora": "many",
    "myriad": "many",
    "delve": "look at",
    "paradigm": "model",
    "tapestry": "mix",
    "showcase": "show",
    "prose": "text",
    "realm": "area",
    "landscape": "field",
    "innovative": "new",
    "transformative": "major",
    "unprecedented": "new",
    "consolidate": "merge",
    "modernize": "update",
    "streamline": "simplify",
    "flexible": "adjustable",
    "establish": "set up",
    "enhance": "improve",
    "comprehensive": "full",
    "optimize": "improve",
    "unequivocally": "clearly",
    "symphony": "mix",
    "delicate": "fragile",
    "begrudgingly": "reluctantly",
    "merit": "worth",
    "albeit": "though",
    "reverent": "respectful",
    "revolutionize": "change",
    "crucially": "drop it",
    "remarkably": "drop it",
    "seamlessly": "drop it",
    "manifestation": "sign",
    "testament": "sign",
    "prominent": "clear",
    "underscoring": "showing",
    "symbolizing": "showing",
    "cultivate": "build",
    "foster": "build",
    "encompass": "cover",
    "facilitate": "help",
    "emphasize": "show",
    "embody": "show",
    "underlie": "drive",
    "evoke": "stir",
    "enduring": "lasting",
    "nestled": "in",
    "fascinating": "notable",
    "vibrant": "lively",
    "game-changing": "big",
    "cutting-edge": "latest",
    "robust": "strong",
    "pivotal": "key",
    "deep dive": "detailed review",
    "garner": "collect",
    "intricate": "complex",
    "meticulous": "careful",
    "interplay": "interaction",
    "bolster": "strengthen",
    "boast": "have",
    "valuable": "useful",
    "seamless": "smooth",
    "unparalleled": "strong",
    "groundbreaking": "new",
    "holistic": "complete",
    "synergy": "coordination",
    "empower": "enable",
    "elevate": "raise",
    "navigate": "handle",
    "unlock": "enable",
    "harness": "use",
    "tailored": "custom",
    "bespoke": "custom",
    "nuanced": "detailed",
    "multifaceted": "complex",
    "resonate": "connect",
    "actionable": "practical",
    "paramount": "top",
    "indispensable": "needed",
    "cornerstone": "base",
    "spearhead": "lead",
    "catalyst": "trigger",
    "endeavor": "effort",
}

# Legitimate technical terms downgraded to 'info' to avoid false-positive fatigue
INFO_BUZZWORDS = frozenset({
    "optimize",
    "robust",
    "comprehensive",
    "flexible",
    "establish",
    "consolidate",
    "prose",
    "paradigm",
    "showcase",
    "landscape",
    "innovative",
    "modernize",
    "streamline",
    "enhance",
    "delicate",
    "merit",
    "albeit",
    "prominent",
    "underlie",
    "enduring",
    "valuable",
    "harness",
    "actionable",
})

# Explicit verb sets for POS-aware inflection matching (adjectives/nouns stay exact)
_E_VERBS = frozenset({
    "leverage",
    "utilize",
    "delve",
    "showcase",
    "consolidate",
    "modernize",
    "streamline",
    "enhance",
    "optimize",
    "revolutionize",
    "cultivate",
    "facilitate",
    "emphasize",
    "evoke",
    "elevate",
    "navigate",
    "resonate",
})
_Y_VERBS = frozenset({"embody"})
_CONSONANT_VERBS = frozenset({
    "bolster",
    "boast",
    "foster",
    "garner",
    "empower",
    "unlock",
    "spearhead",
    "endeavor",
})
_ES_VERBS = frozenset({"encompass", "harness", "establish"})
_IRREGULAR_VERBS: Dict[str, str] = {
    "underlie": r"(?:underlie[sd]?|underlying)",
}

# Filler cliches and robotic openers: (pattern, suggestion, severity)
CLICHE_PHRASES: List[Tuple[str, str, str]] = [
    (r"\bever[- ]evolving\b", "drop 'ever-evolving'", "warning"),
    (r"\bfast[- ]paced world\b", "drop 'fast-paced world'", "error"),
    (r"\ba testament to\b", "say what it shows", "warning"),
    (r"\bvibrant tapestry\b", "drop the cliche", "error"),
    (r"\baims to explore\b", "say 'covers'", "warning"),
    (r"\baims to bridge\b", "say what it connects", "warning"),
    (r"\bfoster innovation\b", "say what gets built", "warning"),
    (r"\bmeasured steps\b", "drop the cliche", "warning"),
    (r"\bpracticed efficiency\b", "drop the cliche", "warning"),
    (r"\bstark reminder\b", "drop the cliche", "warning"),
    (r"\bit is important to note\b", "state the point directly", "warning"),
    (r"\bas an ai language model\b", "drop it completely", "error"),
    (r"\bin conclusion\b", "drop it", "warning"),
    (r"\bin summary\b", "drop it", "warning"),
    (r"\bto sum up\b", "drop it", "warning"),
    (r"\bplays? a \w+ role in shaping\b", "say what it does directly", "warning"),
    (r"\bstands as\b", "replace with 'is'", "warning"),
    (r"\bserves as\b", "replace with 'is'", "warning"),
    (r"\bplays a pivotal role\b", "replace with 'is key'", "warning"),
    (r"\breflects a broader trend\b", "say 'shows a trend'", "warning"),
    (r"\bmarks a significant shift\b", "say 'marks a shift'", "warning"),
    (r"\bin today's ever-evolving landscape\b", "say 'today'", "error"),
    (r"\brest assured\b", "state verifiable evidence instead", "error"),
    (r"\bwithout further ado\b", "dive directly into technical content", "error"),
    (r"\bi hope this helps\b", "omit conversational fluff", "error"),
    (r"\bhere is the updated code\b", "deliver code directly", "error"),
    (r"\byou(?:'re| are) absolutely right\b", "omit sycophantic praise (Coder rule)", "error"),
    (r"\bi apologize for the confusion\b", "omit conversational apology; state factual fix (Ruff rule)", "error"),
    (r"\bgreat question\b", "omit sycophantic opener; answer directly", "error"),
    (r"\bwhether you(?:'re| are) a [^,.\n]{1,40} or an?\b", "state the target audience directly", "warning"),
    (r"\bit goes without saying\b", "omit filler and state the point", "warning"),
    (r"\bgame changer\b", "describe the measurable impact", "warning"),
    (r"\bat the end of the day\b", "omit filler phrase", "warning"),
    (r"\bkeep in mind that\b", "state the constraint directly", "warning"),
    (r"\bpeace of mind\b", "state the verified guarantee", "warning"),
    (r"\bneedless to say\b", "omit filler phrase", "warning"),
    (r"\bi(?:'d| would) be happy to help\b", "omit chatbot pleasantry and act directly", "error"),
    (r"\bhappy to help!", "omit chatbot closer", "error"),
    (r"(?:^|[.!?]\s+)great point!", "omit sycophantic opener; address the point directly", "error"),
    (r"(?:^|[.!?]\s+)good catch!", "omit sycophantic opener; state the factual fix", "error"),
    (r"\bthanks for clarifying\b", "omit conversational filler; apply the clarification", "error"),
    (r"\bhope this clarifies\b", "omit chatbot closer", "error"),
    (r"\bplease let me know if\b", "omit chatbot closer", "error"),
    (r"\bthat makes total sense\b", "omit sycophantic validation", "error"),
]

# Structural AI writing tells: (pattern, suggestion, severity, rule_id)
STRUCTURAL_PATTERNS: List[Tuple[str, str, str, str]] = [
    (
        r"\bnot (?:just|only|merely)\b[^.!?\n]{1,60}(?:,\s*|\s+)(?:but|it(?:'s| is))\b",
        "rewrite as a direct factual statement instead of negative parallelism",
        "warning",
        "structural.negative_parallelism",
    ),
    (
        r"\brather than\b[^.!?\n]{1,60},\s*it\s+",
        "state what it does directly",
        "warning",
        "structural.contrast_framing",
    ),
    (
        r"\blet(?:'s| us) break this down\b",
        "drop chatbot framing and present facts directly",
        "error",
        "structural.chatbot_framing",
    ),
    (
        r"\bhere(?:'s| is) why this matters\b",
        "drop throat-clearing framing and state the impact",
        "error",
        "structural.chatbot_framing",
    ),
    (
        r"\bat its core,\s*",
        "remove filler opener and start with the subject",
        "warning",
        "structural.filler_opener",
    ),
    (
        r"\blet(?:'s| us) dive in\b",
        "drop chatbot transition",
        "error",
        "structural.chatbot_transition",
    ),
    (
        r"(?:^|[.!?]\s+)(?:certainly|absolutely)!",
        "omit chatbot affirmation",
        "error",
        "structural.chatbot_affirmation",
    ),
    (
        r"\bfeel free to reach out\b",
        "omit conversational closer",
        "error",
        "structural.chatbot_closer",
    ),
    (
        r"\blet me know if you(?:'d| would) like\b",
        "omit conversational closer",
        "error",
        "structural.chatbot_closer",
    ),
]

# Vague, non-verifiable Enterprise QA test descriptions: (pattern, suggestion, severity, rule_id)
QA_SLOP_PATTERNS: List[Tuple[str, str, str, str]] = [
    (
        r"\bworks? properly\b",
        "replace with an observable assertion (status code, DOM text, or DB state)",
        "warning",
        "qa_slop.works_properly",
    ),
    (
        r"\bhandles? all edge cases\b",
        "enumerate specific boundary inputs (empty, null, min, max, overflow)",
        "warning",
        "qa_slop.all_edge_cases",
    ),
    (
        r"\bappropriate error handling\b",
        "specify exact error status, message, and recovery state",
        "warning",
        "qa_slop.appropriate_error_handling",
    ),
    (
        r"\bseamless user experience\b",
        "specify measurable UX criteria (latency budget, redirect, focus, state)",
        "warning",
        "qa_slop.seamless_ux",
    ),
    (
        r"\bfunctions? as expected\b",
        "replace with concrete expected output or post-condition",
        "warning",
        "qa_slop.functions_as_expected",
    ),
    (
        r"\bacross various scenarios\b",
        "list the exact scenarios covered by the test matrix",
        "warning",
        "qa_slop.various_scenarios",
    ),
    (
        r"\beverything is correct\b",
        "replace with specific field, DOM, status, or DB assertions",
        "warning",
        "qa_slop.everything_correct",
    ),
    (
        r"\bno errors? occur\b",
        "assert concrete success criteria (HTTP 200, zero console errors, saved row)",
        "warning",
        "qa_slop.no_errors_occur",
    ),
    (
        r"\b(?:ui )?looks good\b",
        "specify measurable visual checks (no overflow at 375px, contrast, labels)",
        "warning",
        "qa_slop.looks_good",
    ),
    (
        r"\bproper validation\b",
        "list exact validation rules (empty, format, min/max, duplicate)",
        "warning",
        "qa_slop.proper_validation",
    ),
    (
        r"\bshould be fast\b",
        "replace with a numeric SLA threshold (for example, P95 <= 500ms)",
        "warning",
        "qa_slop.should_be_fast",
    ),
    (
        r"\buser[- ]friendly\b",
        "replace with observable usability or WCAG 2.2 AA criteria",
        "warning",
        "qa_slop.user_friendly",
    ),
    (
        r"\bworks? as intended\b",
        "replace with concrete expected output or post-condition",
        "warning",
        "qa_slop.works_as_intended",
    ),
    (
        r"\bfunctions? correctly\b",
        "replace with concrete expected output or post-condition",
        "warning",
        "qa_slop.functions_correctly",
    ),
    (
        r"\bhandles? errors? gracefully\b",
        "specify exact error status, message, and UI recovery state",
        "warning",
        "qa_slop.handles_errors_gracefully",
    ),
    (
        r"\bwithout any issues\b",
        "replace with observable success criteria",
        "warning",
        "qa_slop.without_issues",
    ),
]

RULE_OF_THREE_EN_RE = re.compile(
    r"\b[A-Za-z][A-Za-z\-]{2,}(?:\s+[A-Za-z][A-Za-z\-]{2,}){0,2},\s+"
    r"[A-Za-z][A-Za-z\-]{2,}(?:\s+[A-Za-z][A-Za-z\-]{2,}){0,2},?\s+and\s+"
    r"[A-Za-z][A-Za-z\-]{2,}(?:\s+[A-Za-z][A-Za-z\-]{2,}){0,2}\b",
    re.IGNORECASE,
)
RULE_OF_THREE_VI_RE = re.compile(
    r"\b[^\s,.;:!?]{2,}(?:\s+[^\s,.;:!?]{2,}){0,2},\s+"
    r"[^\s,.;:!?]{2,}(?:\s+[^\s,.;:!?]{2,}){0,2}\s+v\u00e0\s+"
    r"[^\s,.;:!?]{2,}(?:\s+[^\s,.;:!?]{2,}){0,2}\b",
    re.IGNORECASE,
)
RULE_OF_THREE_LIMIT = 3

# Unambiguous single-word swaps allowed during safe --fix mode (structural/QA slop stay manual)
SAFE_EN_SWAPS: Dict[str, str] = {
    "leverage": "use",
    "utilize": "use",
    "plethora": "many",
    "myriad": "many",
    "delve": "review",
    "unequivocally": "clearly",
    "begrudgingly": "reluctantly",
    "reverent": "respectful",
    "seamlessly": "smoothly",
    "crucially": "importantly",
    "remarkably": "notably",
}

BOLD_LEAD_BULLET_RE = re.compile(r"^\s*[-*]\s+\*\*[^*\n]{1,60}:\*\*")
BOLD_BULLET_RUN_LIMIT = 5

_CODE_EXTENSIONS = frozenset({".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".groovy", ".java"})
_OFFICE_EXTENSIONS = frozenset({".docx", ".xlsx", ".csv"})
_DELIVERABLE_EXTENSIONS = (".md", ".docx", ".xlsx", ".csv", ".feature")
_JSDOC_COMMENT_RE = re.compile(r"/\*\*([\s\S]*?)\*/")
_VI_DIACRITIC_RE = re.compile(r"[\u00c0-\u00ff\u0102\u0103\u0110\u0111\u0128\u0129\u0168\u0169\u01a0\u01a1\u01af\u01b0\u1ea0-\u1ef9]")
_VI_LOCALE_PATH = Path(__file__).resolve().parent / "humanize_locale_vi.json"


def _load_locale_bundle(
    lang_code: str,
) -> Tuple[List[Tuple[re.Pattern[str], str, str, str, str]], Dict[str, re.Pattern[str]], Dict[str, str], Dict[str, str]]:
    """Load external JSON locale patterns, pileup words, UI messages, and safe swaps."""
    if lang_code != "vi" or not _VI_LOCALE_PATH.is_file():
        return [], {}, {}, {}
    try:
        data = json.loads(_VI_LOCALE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [], {}, {}, {}
    compiled: List[Tuple[re.Pattern[str], str, str, str, str]] = []
    for entry in data.get("patterns", []):
        if not isinstance(entry, dict):
            continue
        pat = entry.get("pattern")
        if not isinstance(pat, str) or not pat:
            continue
        compiled.append(
            (
                re.compile(canonicalize_tone_placement(pat), re.IGNORECASE),
                str(entry.get("issue_type", "cliche")),
                str(entry.get("suggestion", "simplify phrasing")),
                str(entry.get("severity", "warning")),
                str(entry.get("id", f"{lang_code}.rule")),
            )
        )
    pileup: Dict[str, re.Pattern[str]] = {}
    for phrase in data.get("pileup_words", []):
        if isinstance(phrase, str) and phrase.strip():
            clean_phrase = canonicalize_tone_placement(phrase.strip())
            pileup[clean_phrase] = re.compile(
                rf"(?<!\w){re.escape(clean_phrase)}(?!\w)",
                re.IGNORECASE,
            )
    raw_msgs = data.get("messages", {})
    messages = {str(k): str(v) for k, v in raw_msgs.items()} if isinstance(raw_msgs, dict) else {}
    raw_swaps = data.get("safe_swaps", {})
    safe_swaps = (
        {canonicalize_tone_placement(str(k)): str(v) for k, v in raw_swaps.items()}
        if isinstance(raw_swaps, dict)
        else {}
    )
    return compiled, pileup, messages, safe_swaps


def _load_locale_patterns(lang_code: str) -> List[Tuple[re.Pattern[str], str, str, str, str]]:
    """Backward-compatible helper returning compiled locale patterns."""
    patterns, _, _, _ = _load_locale_bundle(lang_code)
    return patterns


def _load_reader_docs_vi_patterns() -> List[Tuple[re.Pattern[str], str, str, str, str]]:
    """Load VI AI-calque patterns enabled exclusively under --profile reader-docs."""
    if not _VI_LOCALE_PATH.is_file():
        return []
    try:
        data = json.loads(_VI_LOCALE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    compiled: List[Tuple[re.Pattern[str], str, str, str, str]] = []
    for entry in data.get("reader_docs_patterns", []):
        if not isinstance(entry, dict):
            continue
        pat = entry.get("pattern")
        if not isinstance(pat, str) or not pat:
            continue
        compiled.append(
            (
                re.compile(canonicalize_tone_placement(pat), re.IGNORECASE),
                str(entry.get("issue_type", "calque")),
                str(entry.get("suggestion", "use plain Vietnamese phrasing")),
                str(entry.get("severity", "warning")),
                str(entry.get("id", "vi.calque.rule")),
            )
        )
    return compiled


def _extract_python_docstrings(content: str) -> List[Tuple[int, str]]:
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return []
    blocks: List[Tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.body:
            continue
        first = node.body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            blocks.append((first.lineno, first.value.value))
    blocks.sort(key=lambda item: item[0])
    return blocks


def _extract_jsdoc_comments(content: str) -> List[Tuple[int, str]]:
    blocks: List[Tuple[int, str]] = []
    for match in _JSDOC_COMMENT_RE.finditer(content):
        start_line = content[: match.start()].count("\n") + 1
        cleaned_lines: List[str] = []
        for raw_line in match.group(1).splitlines():
            cleaned_lines.append(re.sub(r"^\s*\*\s?", "", raw_line))
        blocks.append((start_line, "\n".join(cleaned_lines)))
    return blocks


def extract_code_prose(file_path: Path, content: str) -> List[Tuple[int, str]]:
    """Extract (1-indexed line number, comment text) from Python docstrings or JSDoc/Javadoc blocks."""
    suffix = file_path.suffix.lower()
    if suffix == ".py":
        return _extract_python_docstrings(content)
    if suffix in _CODE_EXTENSIONS:
        return _extract_jsdoc_comments(content)
    return [(1, content)]


def _extract_docx_paragraphs(file_path: Path) -> List[Tuple[int, str]]:
    blocks: List[Tuple[int, str]] = []
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            xml_names = ["word/document.xml"] + sorted(
                n
                for n in zf.namelist()
                if (n.startswith("word/header") or n.startswith("word/footer")) and n.endswith(".xml")
            )
            para_idx = 0
            for xml_name in xml_names:
                if xml_name not in zf.namelist():
                    continue
                root = ET.fromstring(zf.read(xml_name))  # nosec B314 - stdlib XML parser on local OOXML zip
                for elem in root.iter():
                    if elem.tag != "p" and not elem.tag.endswith("}p"):
                        continue
                    para_idx += 1
                    texts = [
                        node.text
                        for node in elem.iter()
                        if (node.tag == "t" or node.tag.endswith("}t")) and node.text
                    ]
                    joined = "".join(texts).strip()
                    if joined:
                        blocks.append((para_idx, joined))
    except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError):
        return []
    return blocks


def _extract_csv_rows(file_path: Path) -> List[Tuple[int, str]]:
    blocks: List[Tuple[int, str]] = []
    try:
        with file_path.open("r", encoding="utf-8-sig", errors="ignore", newline="") as fp:
            reader = csv.reader(fp)
            for row_idx, row in enumerate(reader, start=1):
                cells = [cell.strip() for cell in row if cell.strip()]
                if cells:
                    blocks.append((row_idx, " | ".join(cells)))
    except OSError:
        return []
    return blocks


def _extract_xlsx_rows_stdlib(file_path: Path) -> List[Tuple[int, str]]:
    blocks: List[Tuple[int, str]] = []
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            shared: List[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))  # nosec B314
                for si in ss_root.iter():
                    if si.tag == "si" or si.tag.endswith("}si"):
                        parts = [n.text for n in si.iter() if (n.tag == "t" or n.tag.endswith("}t")) and n.text]
                        shared.append("".join(parts))
            sheet_names = sorted(
                n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
            )
            for s_name in sheet_names:
                s_root = ET.fromstring(zf.read(s_name))  # nosec B314
                row_num = 0
                for row in s_root.iter():
                    if row.tag != "row" and not row.tag.endswith("}row"):
                        continue
                    row_num += 1
                    cell_texts: List[str] = []
                    for cell in row:
                        if cell.tag != "c" and not cell.tag.endswith("}c"):
                            continue
                        cell_type = cell.attrib.get("t", "")
                        if cell_type == "s":
                            for child in cell:
                                if (child.tag == "v" or child.tag.endswith("}v")) and child.text and child.text.isdigit():
                                    s_idx = int(child.text)
                                    if 0 <= s_idx < len(shared) and shared[s_idx].strip():
                                        cell_texts.append(shared[s_idx].strip())
                        else:
                            parts = [n.text for n in cell.iter() if (n.tag == "t" or n.tag.endswith("}t")) and n.text]
                            joined_cell = "".join(parts).strip()
                            if joined_cell:
                                cell_texts.append(joined_cell)
                    if cell_texts:
                        blocks.append((row_num, " | ".join(cell_texts)))
    except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError):
        return []
    return blocks


def _extract_xlsx_rows(file_path: Path) -> List[Tuple[int, str]]:
    try:
        openpyxl = importlib.import_module("openpyxl")
    except ImportError:
        return _extract_xlsx_rows_stdlib(file_path)

    blocks: List[Tuple[int, str]] = []
    wb = None
    try:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            for row_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                cells = [str(val).strip() for val in row if isinstance(val, str) and val.strip()]
                if cells:
                    blocks.append((row_idx, f"[{sheet_name}] " + " | ".join(cells)))
    except Exception:
        return _extract_xlsx_rows_stdlib(file_path)
    finally:
        if wb is not None:
            wb.close()
    return blocks


def extract_office_prose(file_path: Path) -> List[Tuple[int, str]]:
    """Extract (1-indexed paragraph/row index, text) from .docx, .xlsx, and .csv deliverables."""
    suffix = file_path.suffix.lower()
    if suffix == ".docx":
        return _extract_docx_paragraphs(file_path)
    if suffix == ".xlsx":
        return _extract_xlsx_rows(file_path)
    if suffix == ".csv":
        return _extract_csv_rows(file_path)
    return []


def compute_humanize_score(issues: List[LintIssue]) -> Tuple[float, str]:
    """Compute a deterministic 0-100 humanize quality score and letter grade."""
    weights = {"error": 15.0, "warning": 5.0, "info": 1.0}
    penalty = sum(weights.get(issue.severity, 5.0) for issue in issues)
    score = max(0.0, round(100.0 - penalty, 1))
    if score >= 90.0:
        grade = "A"
    elif score >= 80.0:
        grade = "B"
    elif score >= 70.0:
        grade = "C"
    elif score >= 60.0:
        grade = "D"
    else:
        grade = "F"
    return score, grade


def _preserve_case(original: str, replacement: str) -> str:
    if not replacement:
        return ""
    if original.isupper():
        return replacement.upper()
    if original[:1].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


def _is_unmasked_span(orig: str, masked_str: str, start: int, end: int) -> bool:
    for idx in range(start, min(end, len(orig))):
        if not orig[idx].isspace() and masked_str[idx] == " ":
            return False
    return True


def apply_safe_fixes(text: str, lang: str = "auto") -> Tuple[str, int]:
    """Safely rewrite unambiguous plain-word swaps outside code fences, backticks, links, and ignored lines."""
    normalized = _normalize_scan_chars(text)
    masked_str = md_text(normalized)
    suppressed = _suppressed_line_numbers(normalized)
    line_starts: List[int] = []
    pos = 0
    for line in normalized.splitlines(keepends=True):
        line_starts.append(pos)
        pos += len(line)

    def _line_no_at(char_idx: int) -> int:
        lo, hi = 0, len(line_starts) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            if line_starts[mid] <= char_idx:
                lo = mid + 1
            else:
                hi = mid - 1
        return hi + 1

    _, _, _, vi_safe_swaps = _load_locale_bundle("vi")
    vi_normalized = canonicalize_tone_placement(normalized)
    active_swaps: List[Tuple[re.Pattern[str], str, str]] = []
    if lang in ("auto", "en"):
        for word, repl in SAFE_EN_SWAPS.items():
            active_swaps.append((build_inflection_pattern(word), repl, normalized))
    if lang in ("auto", "vi"):
        for phrase, repl in sorted(vi_safe_swaps.items(), key=lambda item: len(item[0]), reverse=True):
            active_swaps.append((re.compile(rf"(?<!\w){re.escape(phrase)}(?!\w)", re.IGNORECASE), repl, vi_normalized))

    replacements: List[Tuple[int, int, str]] = []
    for pattern, repl, haystack in active_swaps:
        for match in pattern.finditer(haystack):
            start, end = match.start(), match.end()
            if _line_no_at(start) in suppressed:
                continue
            if not _is_unmasked_span(normalized, masked_str, start, end):
                continue
            if any(start < prev_end and end > prev_start for prev_start, prev_end, _ in replacements):
                continue
            replacements.append((start, end, _preserve_case(match.group(0), repl)))

    if not replacements:
        return text, 0

    out = normalized
    for start, end, new_val in sorted(replacements, key=lambda item: item[0], reverse=True):
        out = out[:start] + new_val + out[end:]
    return out, len(replacements)


def auto_audit_deliverable(
    file_path: Path | str,
    min_severity: str = "warning",
    lang: str = "auto",
) -> Dict[str, object]:
    """Run standardized Pass-1/Pass-2 anti-AI slop audit on an authored or exported deliverable."""
    linter = HumanizeLinter(check_pileup=False, profile="balanced", lang=lang)
    issues = linter.lint_file(file_path, min_severity=min_severity)
    score, grade = compute_humanize_score(issues)
    return {
        "file": str(file_path),
        "clean": len(issues) == 0,
        "issue_count": len(issues),
        "score": score,
        "grade": grade,
        "issues": [asdict(i) for i in issues],
    }


# Words that are fine in isolation, but suspicious when piled up (>= 3 times)
PILEUP_LIMIT = 3
PILEUP_WORDS = [
    "crucial",
    "essential",
    "vital",
    "significant",
    "moreover",
    "furthermore",
    "additionally",
    "aligns",
    "explore",
    "prompted",
]

# AI punctuation quirks
PUNCTUATION_MARKS: Dict[str, Tuple[str, str]] = {
    "—": ("em-dash", "use commas, hyphens, or periods"),
    "§": ("section sign", "use word 'Section' or remove"),
    ";": ("semicolon in prose", "use comma, period, or separate sentence"),
}

EM_DASH_LINE_WARN_LIMIT = 2
EM_DASH_DOC_WARN_LIMIT = 8


def _is_markdown_table_row(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2


def build_inflection_pattern(word: str) -> re.Pattern[str]:
    """Build POS-aware regex matching base word and valid verb inflections only."""
    w = word.lower()
    prefix = r"(?<![a-zA-Z0-9])"
    suffix = r"(?![a-zA-Z0-9])"

    if " " in w or "-" in w:
        return re.compile(rf"{prefix}{re.escape(w)}{suffix}", re.IGNORECASE)
    if w in _IRREGULAR_VERBS:
        return re.compile(rf"{prefix}{_IRREGULAR_VERBS[w]}{suffix}", re.IGNORECASE)
    if w in _E_VERBS:
        stem = w[:-1]
        return re.compile(rf"{prefix}{re.escape(stem)}(?:e|es|ed|ing){suffix}", re.IGNORECASE)
    if w in _Y_VERBS:
        stem = w[:-1]
        return re.compile(
            rf"{prefix}(?:{re.escape(w)}|{re.escape(stem)}ies|{re.escape(stem)}ied|{re.escape(w)}ing){suffix}",
            re.IGNORECASE,
        )
    if w in _ES_VERBS:
        return re.compile(rf"{prefix}{re.escape(w)}(?:es|ed|ing)?{suffix}", re.IGNORECASE)
    if w in _CONSONANT_VERBS:
        return re.compile(rf"{prefix}{re.escape(w)}(?:s|ed|ing)?{suffix}", re.IGNORECASE)

    return re.compile(rf"{prefix}{re.escape(w)}{suffix}", re.IGNORECASE)


def _dedupe_span_issues(candidates: List[Tuple[int, int, LintIssue]]) -> List[LintIssue]:
    """Keep the longest/most specific non-overlapping span issues ordered left-to-right."""
    ordered = sorted(
        candidates,
        key=lambda item: (
            1 if item[2].issue_type in ("qa_slop", "cliche", "structural") else 0,
            item[1] - item[0],
            SEVERITY_ORDER.get(item[2].severity, 1),
            -item[0],
        ),
        reverse=True,
    )
    accepted: List[Tuple[int, int, LintIssue]] = []
    for start, end, issue in ordered:
        if any(start < kept_end and end > kept_start for kept_start, kept_end, _ in accepted):
            continue
        accepted.append((start, end, issue))
    accepted.sort(key=lambda item: item[0])
    return [item[2] for item in accepted]


@dataclass(frozen=True)
class AntiSlopLexiconEntryDTO:
    term: str
    replacement: str
    lang: Literal["en", "vi"]
    category: Literal["hype", "calque", "cliche", "punctuation"]


@dataclass(frozen=True)
class ReaderAuditOptionsDTO:
    profile: Literal["default", "reader-docs"]
    include_vi_calques: bool
    flag_heading_emojis: bool
    max_semicolons_per_doc: int


@dataclass(frozen=True)
class ReaderSurfaceReportDTO:
    file_path: str
    issue_count: int
    issues_by_category: Dict[str, int]
    passed: bool


READER_DOCS_EN_HYPE: Tuple[AntiSlopLexiconEntryDTO, ...] = (
    AntiSlopLexiconEntryDTO("intelligence hub", "QA tooling hub", "en", "hype"),
    AntiSlopLexiconEntryDTO("mission control", "dashboard", "en", "hype"),
    AntiSlopLexiconEntryDTO("production-grade", "tested", "en", "hype"),
    AntiSlopLexiconEntryDTO("meta infer", "static AST", "en", "hype"),
    AntiSlopLexiconEntryDTO("enterprise", "team or drop qualifier", "en", "hype"),
    AntiSlopLexiconEntryDTO("sentinel", "check or guard", "en", "hype"),
    AntiSlopLexiconEntryDTO("autonomous", "automated", "en", "hype"),
    AntiSlopLexiconEntryDTO("agentic", "agent-based", "en", "hype"),
    AntiSlopLexiconEntryDTO("1-click", "single-command", "en", "hype"),
    AntiSlopLexiconEntryDTO("tier-s", "recommended", "en", "hype"),
)
_HEADING_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_PROFILE_ENTERPRISE_FLAG_RE = re.compile(r"--profile\s+enterprise\b", re.IGNORECASE)


@dataclass
class LintIssue:
    line_number: int
    matched_text: str
    issue_type: str  # 'buzzword' | 'cliche' | 'pileup' | 'punctuation' | 'structural' | 'qa_slop' | 'hype' | 'calque'
    suggestion: str
    context: str
    severity: str = "warning"  # 'error' | 'warning' | 'info'
    rule_id: str = ""


@dataclass(frozen=True)
class HumanizeConfigDTO:
    profile: str = "balanced"  # 'balanced' | 'strict' | 'high_confidence'
    min_severity: str = "warning"  # 'error' | 'warning' | 'info'
    lang: str = "auto"  # 'auto' | 'en' | 'vi'
    allowlist_words: Tuple[str, ...] = ()
    exclude_paths: Tuple[str, ...] = ()
    max_em_dashes_per_doc: int = EM_DASH_DOC_WARN_LIMIT
    check_pileup: bool = True


@dataclass(frozen=True)
class DirectoryLintReportDTO:
    scanned_files: int
    files_with_issues: int
    total_issues: int
    clean: bool
    issues_by_file: Dict[str, List[LintIssue]]


_DEFAULT_SKIP_DIRS = frozenset({".git", "node_modules", ".venv", "__pycache__", ".synapse", ".pytest_cache"})
_IGNORE_LINE_RE = re.compile(r"<!--\s*humanize-ignore\s*-->", re.IGNORECASE)
_IGNORE_STANDALONE_RE = re.compile(r"^\s*<!--\s*humanize-ignore\s*-->\s*$", re.IGNORECASE)
_IGNORE_NEXT_LINE_RE = re.compile(r"<!--\s*humanize-ignore-next-line\s*-->", re.IGNORECASE)
_DISABLE_BLOCK_RE = re.compile(r"<!--\s*humanize-disable\s*-->", re.IGNORECASE)
_ENABLE_BLOCK_RE = re.compile(r"<!--\s*humanize-enable\s*-->", re.IGNORECASE)


def _suppressed_line_numbers(text: str) -> set[int]:
    """Return 1-indexed line numbers suppressed via inline, next-line, or block directives."""
    suppressed: set[int] = set()
    disabled = False
    for idx, line in enumerate(text.splitlines(), start=1):
        if _DISABLE_BLOCK_RE.search(line):
            disabled = True
            suppressed.add(idx)
            continue
        if _ENABLE_BLOCK_RE.search(line):
            disabled = False
            suppressed.add(idx)
            continue
        if _IGNORE_NEXT_LINE_RE.search(line) or _IGNORE_STANDALONE_RE.match(line):
            suppressed.add(idx)
            suppressed.add(idx + 1)
            continue
        if disabled or _IGNORE_LINE_RE.search(line):
            suppressed.add(idx)
    return suppressed


def load_humanize_config(repo_root: Optional[Path] = None) -> HumanizeConfigDTO:
    """Read optional synapse.config.json::humanize settings with safe fallback defaults."""
    base = Path(repo_root) if repo_root is not None else Path.cwd()
    cfg_path = base / "synapse.config.json"
    if not cfg_path.is_file():
        return HumanizeConfigDTO()
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return HumanizeConfigDTO()
    section = raw.get("humanize") if isinstance(raw, dict) else None
    if not isinstance(section, dict):
        return HumanizeConfigDTO()

    profile = str(section.get("profile", "balanced"))
    if profile not in ("balanced", "strict", "high_confidence"):
        profile = "balanced"
    min_severity = str(section.get("min_severity", "warning"))
    if min_severity not in SEVERITY_ORDER:
        min_severity = "warning"
    lang = str(section.get("lang", "auto"))
    if lang not in ("auto", "en", "vi"):
        lang = "auto"

    raw_allow = section.get("allowlist_words", [])
    allowlist_words = tuple(str(w).strip().lower() for w in raw_allow if str(w).strip()) if isinstance(raw_allow, list) else ()
    raw_exclude = section.get("exclude_paths", [])
    exclude_paths = tuple(str(p).strip() for p in raw_exclude if str(p).strip()) if isinstance(raw_exclude, list) else ()

    raw_em = section.get("max_em_dashes_per_doc", EM_DASH_DOC_WARN_LIMIT)
    max_em = raw_em if isinstance(raw_em, int) and raw_em >= 1 else EM_DASH_DOC_WARN_LIMIT
    check_pileup = bool(section.get("check_pileup", True))

    return HumanizeConfigDTO(
        profile=profile,
        min_severity=min_severity,
        lang=lang,
        allowlist_words=allowlist_words,
        exclude_paths=exclude_paths,
        max_em_dashes_per_doc=max_em,
        check_pileup=check_pileup,
    )


class HumanizeLinter:
    """Lints text for AI writing artifacts and robotic buzzwords."""

    def __init__(
        self,
        check_pileup: bool = True,
        profile: str = "balanced",
        lang: str = "auto",
        config: Optional[HumanizeConfigDTO] = None,
    ) -> None:
        self.config = config
        self.check_pileup = check_pileup if config is None else (check_pileup and config.check_pileup)
        self.profile = profile if config is None or profile != "balanced" else config.profile
        self.lang = lang if config is None or lang != "auto" else config.lang
        self.allowlist_words = frozenset(w.lower() for w in (config.allowlist_words if config else ()))
        self.exclude_paths = config.exclude_paths if config else ()
        self.max_em_dashes_per_doc = config.max_em_dashes_per_doc if config else EM_DASH_DOC_WARN_LIMIT
        self.buzzword_patterns = {
            word: (
                build_inflection_pattern(word),
                swap,
                "info" if word in INFO_BUZZWORDS else "warning",
            )
            for word, swap in BUZZWORD_SWAPS.items()
        }
        self.cliche_patterns = [
            (re.compile(pattern, re.IGNORECASE), suggestion, severity)
            for pattern, suggestion, severity in CLICHE_PHRASES
        ]
        self.structural_patterns = [
            (re.compile(pattern, re.IGNORECASE), suggestion, severity, rule_id)
            for pattern, suggestion, severity, rule_id in STRUCTURAL_PATTERNS
        ]
        self.qa_slop_patterns = [
            (re.compile(pattern, re.IGNORECASE), suggestion, severity, rule_id)
            for pattern, suggestion, severity, rule_id in QA_SLOP_PATTERNS
        ]
        self.pileup_patterns = {
            word: re.compile(rf"(?<![a-zA-Z0-9]){re.escape(word)}(?![a-zA-Z0-9])", re.IGNORECASE)
            for word in PILEUP_WORDS
        }
        self.vi_patterns, self.vi_pileup_patterns, self.vi_messages, self.vi_safe_swaps = _load_locale_bundle("vi")
        self.reader_docs_vi_patterns = _load_reader_docs_vi_patterns()
        self.reader_docs_en_patterns = [
            (
                re.compile(rf"(?<![a-zA-Z0-9_]){re.escape(entry.term)}(?![a-zA-Z0-9_])", re.IGNORECASE),
                entry,
            )
            for entry in READER_DOCS_EN_HYPE
        ]
        self._flag_heading_emojis = True

    def _collect_reader_docs_candidates(
        self,
        line_masked: str,
        line_orig: str,
        offset: int,
        line_no: int,
        active_langs: Tuple[str, ...],
        is_heading: bool,
    ) -> List[Tuple[int, int, LintIssue]]:
        candidates: List[Tuple[int, int, LintIssue]] = []
        context = line_orig.strip()[:80]
        scan_masked, pos_map = _strip_inline_emphasis_for_scan(line_masked[offset:])
        flag_spans = [
            (m.start(), m.end()) for m in _PROFILE_ENTERPRISE_FLAG_RE.finditer(scan_masked)
        ]

        if is_heading and self._flag_heading_emojis:
            for match in _HEADING_EMOJI_RE.finditer(line_orig):
                candidates.append(
                    (
                        match.start(),
                        match.end(),
                        LintIssue(
                            line_number=line_no,
                            matched_text=match.group(0),
                            issue_type="punctuation",
                            suggestion="remove emoji prefix from heading",
                            context=context,
                            severity="warning",
                            rule_id="reader.heading_emoji",
                        ),
                    )
                )

        if "en" in active_langs:
            for pattern, entry in self.reader_docs_en_patterns:
                for match in pattern.finditer(scan_masked):
                    if entry.term == "enterprise" and any(
                        fs <= match.start() and match.end() <= fe for fs, fe in flag_spans
                    ):
                        continue
                    abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                    candidates.append(
                        (
                            abs_start,
                            abs_end,
                            LintIssue(
                                line_number=line_no,
                                matched_text=line_orig[abs_start:abs_end].strip(),
                                issue_type=entry.category,
                                suggestion=f"replace with '{entry.replacement}'",
                                context=context,
                                severity="warning",
                                rule_id=f"reader.hype.{entry.term.replace(' ', '_').replace('-', '_')}",
                            ),
                        )
                    )

        if "vi" in active_langs:
            vi_scan_masked = canonicalize_tone_placement(scan_masked)
            for pattern, issue_type, suggestion, severity, rule_id in self.reader_docs_vi_patterns:
                for match in pattern.finditer(vi_scan_masked):
                    abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                    candidates.append(
                        (
                            abs_start,
                            abs_end,
                            LintIssue(
                                line_number=line_no,
                                matched_text=line_orig[abs_start:abs_end].strip(),
                                issue_type=issue_type,
                                suggestion=suggestion,
                                context=context,
                                severity=severity,
                                rule_id=rule_id,
                            ),
                        )
                    )

        return candidates

    def _effective_min_severity(self, min_severity: str | None) -> str | None:
        if min_severity is not None:
            return min_severity
        if self.profile == "high_confidence":
            return "error"
        return None

    def _filter_by_severity(self, issues: List[LintIssue], min_severity: str | None) -> List[LintIssue]:
        threshold = self._effective_min_severity(min_severity)
        if threshold is None:
            return issues
        min_rank = SEVERITY_ORDER.get(threshold, 1)
        return [i for i in issues if SEVERITY_ORDER.get(i.severity, 1) >= min_rank]

    def _map_scan_span(
        self,
        offset: int,
        pos_map: List[int],
        m_start: int,
        m_end: int,
    ) -> Tuple[int, int]:
        if not pos_map or m_start >= len(pos_map) or m_end <= m_start:
            return offset + m_start, offset + m_end
        return offset + pos_map[m_start], offset + pos_map[min(m_end - 1, len(pos_map) - 1)] + 1

    def _collect_line_phrase_candidates(
        self,
        line_masked: str,
        line_orig: str,
        offset: int,
        line_no: int,
    ) -> List[Tuple[int, int, LintIssue]]:
        candidates: List[Tuple[int, int, LintIssue]] = []
        context = line_orig.strip()[:80]
        scan_masked, pos_map = _strip_inline_emphasis_for_scan(line_masked[offset:])

        for word, (pattern, swap, severity) in self.buzzword_patterns.items():
            for match in pattern.finditer(scan_masked):
                abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                matched_text = line_orig[abs_start:abs_end]
                candidates.append(
                    (
                        abs_start,
                        abs_end,
                        LintIssue(
                            line_number=line_no,
                            matched_text=matched_text,
                            issue_type="buzzword",
                            suggestion=f"replace with '{swap}'",
                            context=context,
                            severity=severity,
                            rule_id=f"buzzword.{word.replace(' ', '_')}",
                        ),
                    )
                )

        for idx, (pattern, suggestion, severity) in enumerate(self.cliche_patterns, start=1):
            for match in pattern.finditer(scan_masked):
                abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                matched_text = line_orig[abs_start:abs_end]
                candidates.append(
                    (
                        abs_start,
                        abs_end,
                        LintIssue(
                            line_number=line_no,
                            matched_text=matched_text,
                            issue_type="cliche",
                            suggestion=suggestion,
                            context=context,
                            severity=severity,
                            rule_id=f"cliche.{idx:02d}",
                        ),
                    )
                )

        return candidates

    def _collect_line_pattern_candidates(
        self,
        line_masked: str,
        line_orig: str,
        offset: int,
        line_no: int,
        active_langs: Tuple[str, ...],
    ) -> List[Tuple[int, int, LintIssue]]:
        candidates: List[Tuple[int, int, LintIssue]] = []
        context = line_orig.strip()[:80]
        scan_masked, pos_map = _strip_inline_emphasis_for_scan(line_masked[offset:])

        if "en" in active_langs:
            for pattern, suggestion, severity, rule_id in self.structural_patterns:
                for match in pattern.finditer(scan_masked):
                    abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                    candidates.append(
                        (
                            abs_start,
                            abs_end,
                            LintIssue(
                                line_number=line_no,
                                matched_text=line_orig[abs_start:abs_end].strip(),
                                issue_type="structural",
                                suggestion=suggestion,
                                context=context,
                                severity=severity,
                                rule_id=rule_id,
                            ),
                        )
                    )
            for pattern, suggestion, severity, rule_id in self.qa_slop_patterns:
                for match in pattern.finditer(scan_masked):
                    abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                    candidates.append(
                        (
                            abs_start,
                            abs_end,
                            LintIssue(
                                line_number=line_no,
                                matched_text=line_orig[abs_start:abs_end].strip(),
                                issue_type="qa_slop",
                                suggestion=suggestion,
                                context=context,
                                severity=severity,
                                rule_id=rule_id,
                            ),
                        )
                    )

        if "vi" in active_langs:
            vi_scan_masked = canonicalize_tone_placement(scan_masked)
            for pattern, issue_type, suggestion, severity, rule_id in self.vi_patterns:
                for match in pattern.finditer(vi_scan_masked):
                    abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                    candidates.append(
                        (
                            abs_start,
                            abs_end,
                            LintIssue(
                                line_number=line_no,
                                matched_text=line_orig[abs_start:abs_end].strip(),
                                issue_type=issue_type,
                                suggestion=suggestion,
                                context=context,
                                severity=severity,
                                rule_id=rule_id,
                            ),
                        )
                    )

        return candidates

    def _resolve_active_langs(self, masked_content: str) -> Tuple[str, ...]:
        if self.lang == "en":
            return ("en",)
        if self.lang == "vi":
            return ("vi",)
        if _VI_DIACRITIC_RE.search(masked_content):
            return ("en", "vi")
        return ("en",)

    def _collect_doc_wide_issues(
        self,
        unsuppressed_masked: str,
        active_langs: Tuple[str, ...],
        line_no_map: Optional[List[int]] = None,
    ) -> List[LintIssue]:
        found: List[LintIssue] = []

        def _mapped_line(raw_line_no: int) -> int:
            if line_no_map and 1 <= raw_line_no <= len(line_no_map):
                return line_no_map[raw_line_no - 1]
            return raw_line_no

        if self.check_pileup and "en" in active_langs:
            for word, pattern in self.pileup_patterns.items():
                matches = list(pattern.finditer(unsuppressed_masked))
                if len(matches) >= PILEUP_LIMIT:
                    raw_ln = unsuppressed_masked[: matches[0].start()].count("\n") + 1
                    found.append(
                        LintIssue(
                            line_number=_mapped_line(raw_ln),
                            matched_text=word,
                            issue_type="pileup",
                            suggestion=(
                                f"word '{word}' repeated {len(matches)} times (>= {PILEUP_LIMIT}). "
                                "Vary vocabulary or simplify sentence structure."
                            ),
                            context=f"Repeated {len(matches)} times across document",
                            severity="warning",
                            rule_id=f"pileup.{word}",
                        )
                    )

        if self.check_pileup and "vi" in active_langs:
            vi_doc_masked = canonicalize_tone_placement(unsuppressed_masked)
            for phrase, pattern in self.vi_pileup_patterns.items():
                matches = list(pattern.finditer(vi_doc_masked))
                if len(matches) >= PILEUP_LIMIT:
                    raw_ln = vi_doc_masked[: matches[0].start()].count("\n") + 1
                    sugg_tpl = self.vi_messages.get(
                        "pileup_suggestion",
                        "phrase '{word}' repeated {count} times (>= {limit}). Vary phrasing.",
                    )
                    ctx_tpl = self.vi_messages.get(
                        "pileup_context",
                        "Repeated {count} times across document",
                    )
                    found.append(
                        LintIssue(
                            line_number=_mapped_line(raw_ln),
                            matched_text=phrase,
                            issue_type="pileup",
                            suggestion=sugg_tpl.format(word=phrase, count=len(matches), limit=PILEUP_LIMIT),
                            context=ctx_tpl.format(count=len(matches)),
                            severity="warning",
                            rule_id=f"vi.pileup.{phrase.replace(' ', '_')}",
                        )
                    )

        non_table_masked = "\n".join(
            "" if _is_markdown_table_row(line) else line
            for line in unsuppressed_masked.splitlines()
        )
        triad_matches: List[re.Match[str]] = []
        if "en" in active_langs:
            triad_matches.extend(RULE_OF_THREE_EN_RE.finditer(non_table_masked))
        if "vi" in active_langs:
            triad_matches.extend(RULE_OF_THREE_VI_RE.finditer(non_table_masked))
        if len(triad_matches) >= RULE_OF_THREE_LIMIT:
            triad_matches.sort(key=lambda m: m.start())
            raw_ln = non_table_masked[: triad_matches[0].start()].count("\n") + 1
            is_vi_only = active_langs == ("vi",)
            found.append(
                LintIssue(
                    line_number=_mapped_line(raw_ln),
                    matched_text=f"{len(triad_matches)} rule-of-three triads",
                    issue_type="structural",
                    suggestion=(
                        "vary sentence cadence instead of repeating A, B, and C triads"
                        if not is_vi_only
                        else "thay doi cau truc cau thay vi lap lai mau liet ke 3 y lien tiep"
                    ),
                    context=f"Detected {len(triad_matches)} triad lists (>= {RULE_OF_THREE_LIMIT})",
                    severity="warning",
                    rule_id="vi.structural.rule_of_three" if is_vi_only else "structural.rule_of_three",
                )
            )

        return found

    def lint_text(
        self,
        text: str,
        source_label: str = "<input>",
        min_severity: Optional[str] = None,
    ) -> List[LintIssue]:
        """Lint text line-by-line with NFC/quote/NBSP normalization and Markdown masking."""
        text = _normalize_scan_chars(text)
        suppressed = _suppressed_line_numbers(text)
        masked_content = md_text(text)
        active_langs = self._resolve_active_langs(masked_content)
        issues: List[LintIssue] = []
        lines_orig = text.splitlines()
        lines_masked = masked_content.splitlines()
        unsuppressed_lines_masked = [
            "" if idx in suppressed else lm for idx, lm in enumerate(lines_masked, start=1)
        ]
        unsuppressed_masked_content = "\n".join(unsuppressed_lines_masked)
        non_table_em_dash_total = 0
        first_em_dash_line = 0
        bold_bullet_run = 0
        bold_bullet_start = 0
        bold_bullet_reported = False
        use_vi_bullet_msg = active_langs == ("vi",) and bool(self.vi_messages)

        for idx, line_masked in enumerate(lines_masked, start=1):
            if idx in suppressed:
                bold_bullet_run = 0
                bold_bullet_reported = False
                continue
            line_orig = lines_orig[idx - 1] if idx - 1 < len(lines_orig) else ""
            stripped = line_masked.strip()
            if not stripped:
                bold_bullet_run = 0
                bold_bullet_reported = False
                continue

            if BOLD_LEAD_BULLET_RE.match(line_orig):
                if bold_bullet_run == 0:
                    bold_bullet_start = idx
                bold_bullet_run += 1
                if bold_bullet_run >= BOLD_BULLET_RUN_LIMIT and not bold_bullet_reported:
                    bold_bullet_reported = True
                    b_match = (
                        self.vi_messages.get("bullet_match", "{count}+ bold-lead bullets").format(count=bold_bullet_run)
                        if use_vi_bullet_msg
                        else f"{bold_bullet_run}+ bold-lead bullets"
                    )
                    b_sugg = (
                        self.vi_messages.get(
                            "bullet_suggestion",
                            "vary list formatting or merge repetitive bullets into prose or a table",
                        )
                        if use_vi_bullet_msg
                        else "vary list formatting or merge repetitive bullets into prose or a table"
                    )
                    issues.append(
                        LintIssue(
                            line_number=bold_bullet_start,
                            matched_text=b_match,
                            issue_type="structural",
                            suggestion=b_sugg,
                            context=line_orig.strip()[:80],
                            severity="warning",
                            rule_id="vi.structural.bold_bullet_run" if use_vi_bullet_msg else "structural.bold_bullet_run",
                        )
                    )
            else:
                bold_bullet_run = 0
                bold_bullet_reported = False

            is_heading = stripped.startswith("#")
            if is_heading:
                heading_orig = line_orig.lstrip("# \t")
                offset = len(line_orig) - len(heading_orig)
            else:
                offset = 0

            line_candidates: List[Tuple[int, int, LintIssue]] = []
            if "en" in active_langs:
                line_candidates.extend(self._collect_line_phrase_candidates(line_masked, line_orig, offset, idx))
            line_candidates.extend(
                self._collect_line_pattern_candidates(line_masked, line_orig, offset, idx, active_langs)
            )
            if self.profile == "reader-docs":
                line_candidates.extend(
                    self._collect_reader_docs_candidates(line_masked, line_orig, offset, idx, active_langs, is_heading)
                )
            issues.extend(_dedupe_span_issues(line_candidates))

            punct_scan = re.sub(r"&[a-zA-Z0-9#]+;", lambda m: " " * len(m.group(0)), line_masked[offset:])
            is_table = (not is_heading) and _is_markdown_table_row(line_orig)
            for mark, (name, suggestion) in PUNCTUATION_MARKS.items():
                if mark not in punct_scan:
                    continue
                if is_table and mark in (";", "—"):
                    continue
                if mark == "—":
                    line_count = punct_scan.count("—")
                    non_table_em_dash_total += line_count
                    if first_em_dash_line == 0:
                        first_em_dash_line = idx
                    severity = "warning" if line_count >= EM_DASH_LINE_WARN_LIMIT else "info"
                    rule_id = "punctuation.em_dash"
                elif mark == ";":
                    severity = "info"
                    rule_id = "punctuation.semicolon"
                else:
                    severity = "info"
                    rule_id = "punctuation.section_sign"
                issues.append(
                    LintIssue(
                        line_number=idx,
                        matched_text=mark,
                        issue_type="punctuation",
                        suggestion=f"{name} detected: {suggestion}",
                        context=line_orig.strip()[:80],
                        severity=severity,
                        rule_id=rule_id,
                    )
                )

        if non_table_em_dash_total >= self.max_em_dashes_per_doc:
            issues.append(
                LintIssue(
                    line_number=first_em_dash_line or 1,
                    matched_text=f"{non_table_em_dash_total} em-dashes",
                    issue_type="punctuation",
                    suggestion=(
                        f"em-dash used {non_table_em_dash_total} times (>= {self.max_em_dashes_per_doc}). "
                        "Replace most with commas, colons, or separate sentences."
                    ),
                    context=f"Repeated {non_table_em_dash_total} times across non-table text",
                    severity="warning",
                    rule_id="punctuation.em_dash_overuse",
                )
            )

        issues.extend(self._collect_doc_wide_issues(unsuppressed_masked_content, active_langs))

        if self.allowlist_words:
            issues = [
                i for i in issues
                if i.matched_text.lower() not in self.allowlist_words
                and i.rule_id.split(".")[-1].lower() not in self.allowlist_words
            ]

        return self._filter_by_severity(issues, min_severity)

    def lint_file(self, file_path: Path | str, min_severity: Optional[str] = None) -> List[LintIssue]:
        """Lint a single file (Markdown, .feature, .docx/.xlsx/.csv deliverables, or code docstrings/JSDoc)."""
        path = Path(file_path)
        if not path.is_file():
            return []
        suffix = path.suffix.lower()
        if suffix in _OFFICE_EXTENSIONS:
            blocks = extract_office_prose(path)
            if not blocks:
                return []
            issues: List[LintIssue] = []
            saved_pileup = self.check_pileup
            self.check_pileup = False
            try:
                for base_line, block_text in blocks:
                    for issue in self.lint_text(block_text, source_label=str(path), min_severity=None):
                        if issue.rule_id.endswith("rule_of_three"):
                            continue
                        issue.line_number = base_line
                        issues.append(issue)
            finally:
                self.check_pileup = saved_pileup

            joined_lines: List[str] = []
            line_no_map: List[int] = []
            for base_line, block_text in blocks:
                norm_block = _normalize_scan_chars(block_text)
                for sub_line in norm_block.splitlines() or [""]:
                    joined_lines.append(sub_line)
                    line_no_map.append(base_line)
            combined = "\n".join(joined_lines)
            active_langs = self._resolve_active_langs(combined)
            issues.extend(self._collect_doc_wide_issues(combined, active_langs, line_no_map=line_no_map))
            if self.allowlist_words:
                issues = [
                    i for i in issues
                    if i.matched_text.lower() not in self.allowlist_words
                    and i.rule_id.split(".")[-1].lower() not in self.allowlist_words
                ]
            return self._filter_by_severity(issues, min_severity)
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return []
        if suffix in _CODE_EXTENSIONS:
            issues = []
            for base_line, prose_block in extract_code_prose(path, content):
                for issue in self.lint_text(prose_block, source_label=str(path), min_severity=min_severity):
                    issue.line_number = base_line + issue.line_number - 1
                    issues.append(issue)
            return issues
        return self.lint_text(content, source_label=str(path), min_severity=min_severity)

    def lint_directory(
        self,
        root_dir: Path | str,
        min_severity: Optional[str] = None,
    ) -> DirectoryLintReportDTO:
        """Recursively lint Markdown, .docx, and .xlsx files under root_dir."""
        root = Path(root_dir)
        issues_by_file: Dict[str, List[LintIssue]] = {}
        scanned = 0
        total_issues = 0
        exclude_norm = tuple(p.replace("\\", "/").strip("/") for p in self.exclude_paths if p.strip())

        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in _DEFAULT_SKIP_DIRS)
            for fname in sorted(filenames):
                if not fname.lower().endswith(_DELIVERABLE_EXTENSIONS):
                    continue
                full_path = Path(dirpath) / fname
                rel = full_path.relative_to(root).as_posix()
                if any(rel == ex or rel.startswith(f"{ex}/") for ex in exclude_norm):
                    continue
                scanned += 1
                file_issues = self.lint_file(full_path, min_severity=min_severity)
                if file_issues:
                    issues_by_file[rel] = file_issues
                    total_issues += len(file_issues)

        return DirectoryLintReportDTO(
            scanned_files=scanned,
            files_with_issues=len(issues_by_file),
            total_issues=total_issues,
            clean=total_issues == 0,
            issues_by_file=issues_by_file,
        )


def lint_reader_surface(
    file_path: str,
    options: ReaderAuditOptionsDTO,
) -> ReaderSurfaceReportDTO:
    """Lint a single reader-facing Markdown or text file under the selected profile.

    Raises FileNotFoundError when file_path does not exist or is a directory.
    """
    path = Path(file_path)
    if not path.exists() or path.is_dir():
        raise FileNotFoundError(f"Reader surface file not found or is a directory: {file_path}")

    effective_profile = "reader-docs" if options.profile == "reader-docs" else "balanced"
    effective_lang = "auto" if options.include_vi_calques else "en"
    linter = HumanizeLinter(profile=effective_profile, lang=effective_lang)
    linter._flag_heading_emojis = options.flag_heading_emojis
    min_sev = "warning" if effective_profile == "reader-docs" else "warning"
    raw_issues = linter.lint_file(path, min_severity=min_sev)

    semicolon_count = sum(1 for i in raw_issues if i.rule_id == "punctuation.semicolon")
    if options.max_semicolons_per_doc >= 0 and semicolon_count <= options.max_semicolons_per_doc:
        issues = [i for i in raw_issues if i.rule_id != "punctuation.semicolon"]
    else:
        issues = raw_issues

    counts: Dict[str, int] = {}
    for issue in issues:
        counts[issue.issue_type] = counts.get(issue.issue_type, 0) + 1

    return ReaderSurfaceReportDTO(
        file_path=str(file_path),
        issue_count=len(issues),
        issues_by_category=counts,
        passed=len(issues) == 0,
    )


def format_cli_report(issues: List[LintIssue], source_name: str, lang: str = "auto") -> str:
    """Format lint issues into human-friendly CLI string (supports localized Vietnamese output)."""
    _, _, vi_msgs, _ = _load_locale_bundle("vi")
    vi_count = sum(1 for i in issues if i.rule_id.startswith("vi."))
    use_vi = bool(vi_msgs) and (lang == "vi" or (lang == "auto" and issues and vi_count * 2 >= len(issues)))
    score, grade = compute_humanize_score(issues)

    if not issues:
        if use_vi:
            return vi_msgs["clean"].format(source=source_name)
        return f"✨ {source_name}: Clean! No AI buzzwords or cliches detected."

    if use_vi:
        score_txt = vi_msgs.get("score_label", "Score: {score}/100 ({grade})").format(score=score, grade=grade)
        out = [f"{vi_msgs['header'].format(source=source_name, count=len(issues))} [{score_txt}]"]
        excerpt_tpl = vi_msgs.get("excerpt", '    Excerpt: "{context}"')
    else:
        out = [f"⚠️  {source_name}: Found {len(issues)} writing/tone issue(s) [Score: {score}/100 ({grade})]:"]
        excerpt_tpl = '    Excerpt: "{context}"'

    for issue in issues:
        out.append(
            f"  - L{issue.line_number} [{issue.severity.upper()}/{issue.issue_type.upper()}]: "
            f"'{issue.matched_text}' -> {issue.suggestion}"
        )
        if issue.context:
            out.append(excerpt_tpl.format(context=issue.context))
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Humanize & Anti-AI Slop Linter for Enterprise QA"
    )
    parser.add_argument("--text", "-t", type=str, help="Text string to lint")
    parser.add_argument("--file", "-f", type=str, help="File path to lint")
    parser.add_argument("--dir", "-d", type=str, help="Directory to scan recursively for Markdown files")
    parser.add_argument(
        "--min-severity",
        choices=("error", "warning", "info"),
        default=None,
        help="Minimum severity level to report",
    )
    parser.add_argument(
        "--lang",
        choices=("auto", "en", "vi"),
        default="auto",
        help="Language ruleset (default: auto)",
    )
    parser.add_argument(
        "--profile",
        choices=("balanced", "strict", "high_confidence", "reader-docs"),
        default="balanced",
        help="Detection profile (default: balanced)",
    )
    parser.add_argument(
        "--json", action="store_true", help="Output results as JSON"
    )
    parser.add_argument(
        "--strict", action="store_true", help="Exit code 1 if issues found (default min severity: warning)"
    )
    parser.add_argument(
        "--fix", action="store_true", help="Apply safe plain-word replacements outside code/links/ignored lines"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Preview --fix replacement count without writing changes to disk"
    )
    args = parser.parse_args()

    cfg = load_humanize_config()
    linter = HumanizeLinter(profile=args.profile, lang=args.lang, config=cfg)
    issues: List[LintIssue] = []
    source = "<input>"

    if args.min_severity is not None:
        effective_min: Optional[str] = args.min_severity
    elif args.profile == "high_confidence":
        effective_min = "error"
    elif args.profile == "strict":
        effective_min = "info"
    elif args.strict:
        effective_min = "warning"
    else:
        effective_min = None

    if args.dir is not None:
        target_dir = Path(args.dir)
        if not target_dir.is_dir():
            err_msg = f"Directory not found or not a directory: {args.dir}"
            if args.json:
                print(
                    json.dumps(
                        {
                            "source": args.dir,
                            "scanned_files": 0,
                            "files_with_issues": 0,
                            "total_issues": 0,
                            "clean": False,
                            "error": err_msg,
                            "issues_by_file": {},
                        },
                        indent=2,
                        ensure_ascii=False,
                    )
                )
            sys.stderr.write(f"Error: {err_msg}\n")
            sys.exit(2)
        report = linter.lint_directory(target_dir, min_severity=effective_min)
        if args.json:
            print(
                json.dumps(
                    {
                        "source": args.dir,
                        "scanned_files": report.scanned_files,
                        "files_with_issues": report.files_with_issues,
                        "total_issues": report.total_issues,
                        "clean": report.clean,
                        "issues_by_file": {
                            rel: [asdict(i) for i in file_issues]
                            for rel, file_issues in report.issues_by_file.items()
                        },
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
        else:
            if report.clean:
                if args.lang == "vi" and linter.vi_messages.get("clean_dir"):
                    print(linter.vi_messages["clean_dir"].format(source=args.dir, count=report.scanned_files))
                else:
                    print(f"✨ {args.dir}: Clean! Scanned {report.scanned_files} file(s).")
            else:
                for rel, file_issues in report.issues_by_file.items():
                    print(format_cli_report(file_issues, rel, lang=args.lang))
        if args.strict and not report.clean:
            sys.exit(1)
        sys.exit(0)

    if args.fix or args.dry_run:
        if args.text is not None:
            fixed_text, count = apply_safe_fixes(args.text, lang=args.lang)
            if args.json:
                print(
                    json.dumps(
                        {"source": "string_input", "replacements": count, "dry_run": args.dry_run, "text": fixed_text},
                        indent=2,
                        ensure_ascii=False,
                    )
                )
            else:
                print(fixed_text)
            sys.exit(0)
        if args.file:
            target = Path(args.file)
            if not target.is_file():
                err_msg = f"File not found or not a regular file: {args.file}"
                if args.json:
                    print(json.dumps({"source": args.file, "error": err_msg, "replacements": 0}, indent=2, ensure_ascii=False))
                sys.stderr.write(f"Error: {err_msg}\n")
                sys.exit(2)
            if target.suffix.lower() in _OFFICE_EXTENSIONS:
                err_msg = f"Safe --fix supports text/Markdown files only: {args.file}"
                if args.json:
                    print(json.dumps({"source": args.file, "error": err_msg, "replacements": 0}, indent=2, ensure_ascii=False))
                sys.stderr.write(f"Error: {err_msg}\n")
                sys.exit(2)
            original = target.read_text(encoding="utf-8", errors="ignore")
            fixed_text, count = apply_safe_fixes(original, lang=args.lang)
            if count > 0 and not args.dry_run:
                target.write_text(fixed_text, encoding="utf-8")
            if args.json:
                print(
                    json.dumps(
                        {"source": args.file, "replacements": count, "dry_run": args.dry_run},
                        indent=2,
                        ensure_ascii=False,
                    )
                )
            elif args.lang == "vi" and linter.vi_messages:
                tpl = linter.vi_messages["dry_run_summary" if args.dry_run else "fixed_summary"]
                print(tpl.format(source=args.file, count=count))
            else:
                mode_tag = "[DRY-RUN] Would replace" if args.dry_run else "Replaced"
                print(f"✨ {args.file}: {mode_tag} {count} stock phrase(s).")
            sys.exit(0)

    if args.text is not None:
        source = "string_input"
        issues = linter.lint_text(args.text, source_label=source, min_severity=effective_min)
    elif args.file:
        target = Path(args.file)
        if not target.is_file():
            err_msg = f"File not found or not a regular file: {args.file}"
            if args.json:
                print(
                    json.dumps(
                        {
                            "source": args.file,
                            "issue_count": 0,
                            "clean": False,
                            "score": 0.0,
                            "grade": "F",
                            "error": err_msg,
                            "issues": [],
                        },
                        indent=2,
                        ensure_ascii=False,
                    )
                )
            sys.stderr.write(f"Error: {err_msg}\n")
            sys.exit(2)
        source = args.file
        issues = linter.lint_file(target, min_severity=effective_min)
    else:
        if not sys.stdin.isatty():
            content = sys.stdin.read()
            source = "stdin"
            issues = linter.lint_text(content, source_label=source, min_severity=effective_min)
        else:
            parser.print_help()
            sys.exit(0)

    score, grade = compute_humanize_score(issues)
    if args.json:
        result = {
            "source": source,
            "issue_count": len(issues),
            "clean": len(issues) == 0,
            "score": score,
            "grade": grade,
            "issues": [asdict(i) for i in issues],
        }
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(format_cli_report(issues, source, lang=args.lang))

    if args.strict and issues:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
