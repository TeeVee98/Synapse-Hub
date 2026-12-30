#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Lexicon constants, masking helpers, and locale loaders for humanize_linter."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Literal, Tuple

try:
    from tools.core.vietnamese_nlp_utils import canonicalize_tone_placement as canonicalize_tone_placement
except ImportError:
    def canonicalize_tone_placement(text: str) -> str:
        """Fallback NFC normalization when vietnamese_nlp_utils is unavailable."""
        return unicodedata.normalize("NFC", text)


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
        drop.update((match.start(), match.start() + 1, match.end() - 2, match.end() - 1))
    for regex in (_EMPH_STAR_RE, _EMPH_UNDER_RE):
        for match in regex.finditer(segment):
            if match.start() not in drop and (match.end() - 1) not in drop:
                drop.update((match.start(), match.end() - 1))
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


SEVERITY_ORDER: Dict[str, int] = {"info": 0, "warning": 1, "error": 2}

BUZZWORD_SWAPS: Dict[str, str] = {
    "leverage": "use", "utilize": "use", "plethora": "many", "myriad": "many",
    "delve": "look at", "paradigm": "model", "tapestry": "mix", "showcase": "show",
    "prose": "text", "realm": "area", "landscape": "field", "innovative": "new",
    "transformative": "major", "unprecedented": "new", "consolidate": "merge",
    "modernize": "update", "streamline": "simplify", "flexible": "adjustable",
    "establish": "set up", "enhance": "improve", "comprehensive": "full",
    "optimize": "improve", "unequivocally": "clearly", "symphony": "mix",
    "delicate": "fragile", "begrudgingly": "reluctantly", "merit": "worth",
    "albeit": "though", "reverent": "respectful", "revolutionize": "change",
    "crucially": "drop it", "remarkably": "drop it", "seamlessly": "drop it",
    "manifestation": "sign", "testament": "sign", "prominent": "clear",
    "underscoring": "showing", "symbolizing": "showing", "cultivate": "build",
    "foster": "build", "encompass": "cover", "facilitate": "help",
    "emphasize": "show", "embody": "show", "underlie": "drive", "evoke": "stir",
    "enduring": "lasting", "nestled": "in", "fascinating": "notable",
    "vibrant": "lively", "game-changing": "big", "cutting-edge": "latest",
    "robust": "strong", "pivotal": "key", "deep dive": "detailed review",
    "garner": "collect", "intricate": "complex", "meticulous": "careful",
    "interplay": "interaction", "bolster": "strengthen", "boast": "have",
    "valuable": "useful", "seamless": "smooth", "unparalleled": "strong",
    "groundbreaking": "new", "holistic": "complete", "synergy": "coordination",
    "empower": "enable", "elevate": "raise", "navigate": "handle",
    "unlock": "enable", "harness": "use", "tailored": "custom",
    "bespoke": "custom", "nuanced": "detailed", "multifaceted": "complex",
    "resonate": "connect", "actionable": "practical", "paramount": "top",
    "indispensable": "needed", "cornerstone": "base", "spearhead": "lead",
    "catalyst": "trigger", "endeavor": "effort",
}

INFO_BUZZWORDS = frozenset({
    "optimize", "robust", "comprehensive", "flexible", "establish", "consolidate",
    "prose", "paradigm", "showcase", "landscape", "innovative", "modernize",
    "streamline", "enhance", "delicate", "merit", "albeit", "prominent",
    "underlie", "enduring", "valuable", "harness", "actionable",
})

_E_VERBS = frozenset({
    "leverage", "utilize", "delve", "showcase", "consolidate", "modernize",
    "streamline", "enhance", "optimize", "revolutionize", "cultivate",
    "facilitate", "emphasize", "evoke", "elevate", "navigate", "resonate",
})
_Y_VERBS = frozenset({"embody"})
_CONSONANT_VERBS = frozenset({
    "bolster", "boast", "foster", "garner", "empower", "unlock", "spearhead", "endeavor",
})
_ES_VERBS = frozenset({"encompass", "harness", "establish"})
_IRREGULAR_VERBS: Dict[str, str] = {"underlie": r"(?:underlie[sd]?|underlying)"}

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
    (r"\blet(?:'s| us) break this down\b", "drop chatbot framing and present facts directly", "error", "structural.chatbot_framing"),
    (r"\bhere(?:'s| is) why this matters\b", "drop throat-clearing framing and state the impact", "error", "structural.chatbot_framing"),
    (r"\bat its core,\s*", "remove filler opener and start with the subject", "warning", "structural.filler_opener"),
    (r"\blet(?:'s| us) dive in\b", "drop chatbot transition", "error", "structural.chatbot_transition"),
    (r"(?:^|[.!?]\s+)(?:certainly|absolutely)!", "omit chatbot affirmation", "error", "structural.chatbot_affirmation"),
    (r"\bfeel free to reach out\b", "omit conversational closer", "error", "structural.chatbot_closer"),
    (r"\blet me know if you(?:'d| would) like\b", "omit conversational closer", "error", "structural.chatbot_closer"),
]

QA_SLOP_PATTERNS: List[Tuple[str, str, str, str]] = [
    (r"\bworks? properly\b", "replace with an observable assertion (status code, DOM text, or DB state)", "warning", "qa_slop.works_properly"),
    (r"\bhandles? all edge cases\b", "enumerate specific boundary inputs (empty, null, min, max, overflow)", "warning", "qa_slop.all_edge_cases"),
    (r"\bappropriate error handling\b", "specify exact error status, message, and recovery state", "warning", "qa_slop.appropriate_error_handling"),
    (r"\bseamless user experience\b", "specify measurable UX criteria (latency budget, redirect, focus, state)", "warning", "qa_slop.seamless_ux"),
    (r"\bfunctions? as expected\b", "replace with concrete expected output or post-condition", "warning", "qa_slop.functions_as_expected"),
    (r"\bacross various scenarios\b", "list the exact scenarios covered by the test matrix", "warning", "qa_slop.various_scenarios"),
    (r"\beverything is correct\b", "replace with specific field, DOM, status, or DB assertions", "warning", "qa_slop.everything_correct"),
    (r"\bno errors? occur\b", "assert concrete success criteria (HTTP 200, zero console errors, saved row)", "warning", "qa_slop.no_errors_occur"),
    (r"\b(?:ui )?looks good\b", "specify measurable visual checks (no overflow at 375px, contrast, labels)", "warning", "qa_slop.looks_good"),
    (r"\bproper validation\b", "list exact validation rules (empty, format, min/max, duplicate)", "warning", "qa_slop.proper_validation"),
    (r"\bshould be fast\b", "replace with a numeric SLA threshold (for example, P95 <= 500ms)", "warning", "qa_slop.should_be_fast"),
    (r"\buser[- ]friendly\b", "replace with observable usability or WCAG 2.2 AA criteria", "warning", "qa_slop.user_friendly"),
    (r"\bworks? as intended\b", "replace with concrete expected output or post-condition", "warning", "qa_slop.works_as_intended"),
    (r"\bfunctions? correctly\b", "replace with concrete expected output or post-condition", "warning", "qa_slop.functions_correctly"),
    (r"\bhandles? errors? gracefully\b", "specify exact error status, message, and UI recovery state", "warning", "qa_slop.handles_errors_gracefully"),
    (r"\bwithout any issues\b", "replace with observable success criteria", "warning", "qa_slop.without_issues"),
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

SAFE_EN_SWAPS: Dict[str, str] = {
    "leverage": "use", "utilize": "use", "plethora": "many", "myriad": "many",
    "delve": "review", "unequivocally": "clearly", "begrudgingly": "reluctantly",
    "reverent": "respectful", "seamlessly": "smoothly", "crucially": "importantly",
    "remarkably": "notably",
}

BOLD_LEAD_BULLET_RE = re.compile(r"^\s*[-*]\s+\*\*[^*\n]{1,60}(?::\*\*|\*\*\s*(?::|\u2014|-))")
BOLD_BULLET_RUN_LIMIT = 5
REPETITIVE_OPENER_RUN_LIMIT = 4
HEDGING_CLUSTER_LIMIT = 3
_VI_HEDGING_RE = re.compile(
    r"(?<!\w)(?:c\u00f3 v\u1ebb nh\u01b0|c\u00f3 th\u1ec3|c\u00f3 kh\u1ea3 n\u0103ng|"
    r"d\u01b0\u1eddng nh\u01b0|g\u1ea7n nh\u01b0|t\u01b0\u01a1ng \u0111\u1ed1i|ph\u1ea7n n\u00e0o)(?!\w)",
    re.IGNORECASE,
)

PILEUP_LIMIT = 3
PILEUP_WORDS = [
    "crucial", "essential", "vital", "significant", "moreover",
    "furthermore", "additionally", "aligns", "explore", "prompted",
]

PUNCTUATION_MARKS: Dict[str, Tuple[str, str]] = {
    "—": ("em-dash", "use commas, hyphens, or periods"),
    "§": ("section sign", "use word 'Section' or remove"),
    ";": ("semicolon in prose", "use comma, period, or separate sentence"),
}

EM_DASH_LINE_WARN_LIMIT = 2
EM_DASH_DOC_WARN_LIMIT = 8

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

_VI_DIACRITIC_RE = re.compile(r"[\u00c0-\u00ff\u0102\u0103\u0110\u0111\u0128\u0129\u0168\u0169\u01a0\u01a1\u01af\u01b0\u1ea0-\u1ef9]")
_VI_UNACCENTED_HINT_RE = re.compile(
    r"(?<!\w)(?:chac chan roi|ban hoan toan dung|he thong hoat dong binh thuong|"
    r"khong xay ra loi|cam on ban da chia se|chuc ban thanh cong)(?!\w)",
    re.IGNORECASE,
)
_VI_LOCALE_PATH = Path(__file__).resolve().parent / "humanize_locale_vi.json"


def _wrap_vi_word_boundaries(pattern: str) -> str:
    """Enforce word boundaries on locale regexes whose edges are plain word characters."""
    out = pattern
    if out and out[0].isalnum():
        out = rf"(?<!\w){out}"
    if out and out[-1].isalnum():
        out = rf"{out}(?!\w)"
    return out

_DEFAULT_SKIP_DIRS = frozenset({".git", "node_modules", ".venv", "__pycache__", ".synapse", ".pytest_cache"})
_IGNORE_LINE_RE = re.compile(r"<!--\s*humanize-ignore\s*-->", re.IGNORECASE)
_IGNORE_STANDALONE_RE = re.compile(r"^\s*<!--\s*humanize-ignore\s*-->\s*$", re.IGNORECASE)
_IGNORE_NEXT_LINE_RE = re.compile(r"<!--\s*humanize-ignore-next-line\s*-->", re.IGNORECASE)
_DISABLE_BLOCK_RE = re.compile(r"<!--\s*humanize-disable\s*-->", re.IGNORECASE)
_ENABLE_BLOCK_RE = re.compile(r"<!--\s*humanize-enable\s*-->", re.IGNORECASE)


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
        if not isinstance(entry, dict) or not isinstance(entry.get("pattern"), str) or not entry.get("pattern"):
            continue
        compiled.append((
            re.compile(_wrap_vi_word_boundaries(canonicalize_tone_placement(entry["pattern"])), re.IGNORECASE),
            str(entry.get("issue_type", "cliche")),
            str(entry.get("suggestion", "simplify phrasing")),
            str(entry.get("severity", "warning")),
            str(entry.get("id", f"{lang_code}.rule")),
        ))
    pileup: Dict[str, re.Pattern[str]] = {}
    for phrase in data.get("pileup_words", []):
        if isinstance(phrase, str) and phrase.strip():
            clean_phrase = canonicalize_tone_placement(phrase.strip())
            pileup[clean_phrase] = re.compile(rf"(?<!\w){re.escape(clean_phrase)}(?!\w)", re.IGNORECASE)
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
        if not isinstance(entry, dict) or not isinstance(entry.get("pattern"), str) or not entry.get("pattern"):
            continue
        compiled.append((
            re.compile(_wrap_vi_word_boundaries(canonicalize_tone_placement(entry["pattern"])), re.IGNORECASE),
            str(entry.get("issue_type", "calque")),
            str(entry.get("suggestion", "use plain Vietnamese phrasing")),
            str(entry.get("severity", "warning")),
            str(entry.get("id", "vi.calque.rule")),
        ))
    return compiled
