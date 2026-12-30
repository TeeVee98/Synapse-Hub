#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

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
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from tools.lint.humanize_lexicon import (
    BOLD_BULLET_RUN_LIMIT,
    BOLD_LEAD_BULLET_RE,
    BUZZWORD_SWAPS,
    CLICHE_PHRASES,
    EM_DASH_DOC_WARN_LIMIT,
    EM_DASH_LINE_WARN_LIMIT,
    HEDGING_CLUSTER_LIMIT,
    INFO_BUZZWORDS,
    PILEUP_LIMIT,
    PILEUP_WORDS,
    PUNCTUATION_MARKS,
    QA_SLOP_PATTERNS,
    READER_DOCS_EN_HYPE,
    REPETITIVE_OPENER_RUN_LIMIT,
    RULE_OF_THREE_EN_RE,
    RULE_OF_THREE_LIMIT,
    RULE_OF_THREE_VI_RE,
    SAFE_EN_SWAPS,
    SEVERITY_ORDER,
    STRUCTURAL_PATTERNS,
    AntiSlopLexiconEntryDTO,
    ReaderAuditOptionsDTO,
    ReaderSurfaceReportDTO,
    _DEFAULT_SKIP_DIRS,
    _HEADING_EMOJI_RE,
    _PROFILE_ENTERPRISE_FLAG_RE,
    _VI_DIACRITIC_RE,
    _VI_HEDGING_RE,
    _VI_UNACCENTED_HINT_RE,
    _find_exact_backtick_close,
    _load_locale_bundle,
    _load_locale_patterns,
    _load_reader_docs_vi_patterns,
    _normalize_scan_chars,
    _strip_inline_emphasis_for_scan,
    canonicalize_tone_placement,
    md_text,
)
from tools.lint.humanize_extractors import (
    DirectoryLintReportDTO,
    HumanizeConfigDTO,
    LintIssue,
    _CODE_EXTENSIONS,
    _DELIVERABLE_EXTENSIONS,
    _OFFICE_EXTENSIONS,
    _dedupe_span_issues,
    _is_markdown_table_row,
    _suppressed_line_numbers,
    apply_safe_fixes,
    build_inflection_pattern,
    compute_humanize_score,
    extract_code_prose,
    extract_office_prose,
    load_humanize_config,
)

# Re-export symbols for facade compatibility with callers/tests.
__all__ = [
    "AntiSlopLexiconEntryDTO", "BUZZWORD_SWAPS", "CLICHE_PHRASES", "DirectoryLintReportDTO",
    "HumanizeConfigDTO", "HumanizeLinter", "INFO_BUZZWORDS", "LintIssue", "PILEUP_LIMIT",
    "PILEUP_WORDS", "PUNCTUATION_MARKS", "QA_SLOP_PATTERNS", "READER_DOCS_EN_HYPE",
    "RULE_OF_THREE_EN_RE", "RULE_OF_THREE_LIMIT", "RULE_OF_THREE_VI_RE",
    "ReaderAuditOptionsDTO", "ReaderSurfaceReportDTO", "SAFE_EN_SWAPS", "SEVERITY_ORDER",
    "STRUCTURAL_PATTERNS", "_find_exact_backtick_close", "_load_locale_bundle", "_load_locale_patterns",
    "apply_safe_fixes", "auto_audit_deliverable", "build_inflection_pattern",
    "canonicalize_tone_placement", "compute_humanize_score", "extract_code_prose",
    "extract_office_prose", "format_cli_report", "lint_reader_surface",
    "load_humanize_config", "main", "md_text",
]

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


_CONCRETE_METRIC_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:%|ms|s|gb|mb|kb|req/s|gi\u00e2y|ph\u00fat|gi\u1edd|l\u1ea7n|d\u00f2ng)\b",
    re.IGNORECASE,
)
_CONCRETE_CONFIG_RE = re.compile(
    r"(?:bi\u1ebfn m\u00f4i tr\u01b0\u1eddng|[A-Z][A-Z0-9_]{2,}|`[^`]+`)",
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def _should_skip_vi_precision_match(rule_id: str, line_orig: str, abs_end: int) -> bool:
    """Suppress high-precision technical exceptions for specific Vietnamese rules."""
    if rule_id == "vi.structural.khong_chi_ma_con" and _CONCRETE_METRIC_RE.search(line_orig):
        return True
    if rule_id == "vi.qa.tuy_backend" and _CONCRETE_CONFIG_RE.search(line_orig[abs_end : abs_end + 60]):
        return True
    return False


def _detect_repetitive_openers(
    unsuppressed_masked: str, use_vi_msg: bool, vi_messages: Dict[str, str], mapped_line_fn: Callable[[int], int],
) -> List[LintIssue]:
    """Flag 4+ consecutive text sentences repeating the same 1-2 word opener."""
    prev_key, run_len, run_start_idx = "", 0, 1
    found: List[LintIssue] = []
    for raw_ln, raw_line in enumerate(unsuppressed_masked.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith(("#", "-", "*", "|", ">")) or re.match(r"^\d+[.)]\s", stripped):
            prev_key, run_len = "", 0
            continue
        for sent in _SENTENCE_SPLIT_RE.split(stripped):
            s_clean = sent.strip()
            words = re.findall(r"[^\W\d_]+", s_clean.lower(), re.UNICODE)
            if len(words) < 3:
                prev_key, run_len = "", 0
                continue
            key = " ".join(words[:2]) if len(words[0]) <= 3 and len(words) >= 4 else words[0]
            if key == prev_key:
                run_len += 1
                if run_len == REPETITIVE_OPENER_RUN_LIMIT:
                    match_txt = (
                        vi_messages.get("repetitive_opener_match", "{count}+ consecutive sentences starting with '{opener}'").format(count=run_len, opener=key)
                        if use_vi_msg else f"{run_len}+ consecutive sentences starting with '{key}'"
                    )
                    sugg_txt = (
                        vi_messages.get("repetitive_opener_suggestion", "vary sentence openers instead of repeating the same lead phrase")
                        if use_vi_msg else "vary sentence openers instead of repeating the same lead phrase"
                    )
                    found.append(LintIssue(
                        mapped_line_fn(run_start_idx), match_txt, "structural", sugg_txt, s_clean[:80], "warning",
                        "vi.structural.repetitive_openers" if use_vi_msg else "structural.repetitive_openers",
                    ))
            else:
                prev_key, run_len, run_start_idx = key, 1, raw_ln
    return found


def _detect_vi_hedging_clusters(
    unsuppressed_masked: str, vi_messages: Dict[str, str], mapped_line_fn: Callable[[int], int],
) -> List[LintIssue]:
    """Flag single Vietnamese sentences stacking 3+ hedging qualifiers."""
    found: List[LintIssue] = []
    for raw_ln, raw_line in enumerate(unsuppressed_masked.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or _is_markdown_table_row(raw_line):
            continue
        for sent in _SENTENCE_SPLIT_RE.split(stripped):
            canon = canonicalize_tone_placement(sent.strip())
            hits = _VI_HEDGING_RE.findall(canon)
            if len(hits) >= HEDGING_CLUSTER_LIMIT:
                match_txt = vi_messages.get(
                    "hedging_cluster_match", "{count} hedging qualifiers in one sentence"
                ).format(count=len(hits))
                sugg_txt = vi_messages.get(
                    "hedging_cluster_suggestion",
                    "replace stacked hedging qualifiers with verifiable facts or concrete conditions",
                )
                found.append(LintIssue(
                    mapped_line_fn(raw_ln), match_txt, "structural", sugg_txt,
                    sent.strip()[:80], "warning", "vi.structural.hedging_cluster",
                ))
    return found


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
            word: (build_inflection_pattern(word), swap, "info" if word in INFO_BUZZWORDS else "warning")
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
            (re.compile(rf"(?<![a-zA-Z0-9_]){re.escape(entry.term)}(?![a-zA-Z0-9_])", re.IGNORECASE), entry)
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
        flag_spans = [(m.start(), m.end()) for m in _PROFILE_ENTERPRISE_FLAG_RE.finditer(scan_masked)]

        if is_heading and self._flag_heading_emojis:
            for match in _HEADING_EMOJI_RE.finditer(line_orig):
                candidates.append((
                    match.start(), match.end(),
                    LintIssue(line_no, match.group(0), "punctuation", "remove emoji prefix from heading", context, "warning", "reader.heading_emoji"),
                ))
        if "en" in active_langs:
            for pattern, entry in self.reader_docs_en_patterns:
                for match in pattern.finditer(scan_masked):
                    if entry.term == "enterprise" and any(fs <= match.start() and match.end() <= fe for fs, fe in flag_spans):
                        continue
                    abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                    candidates.append((
                        abs_start, abs_end,
                        LintIssue(
                            line_no, line_orig[abs_start:abs_end].strip(), entry.category,
                            f"replace with '{entry.replacement}'", context, "warning",
                            f"reader.hype.{entry.term.replace(' ', '_').replace('-', '_')}",
                        ),
                    ))
        if "vi" in active_langs:
            vi_scan_masked = canonicalize_tone_placement(scan_masked)
            for pattern, issue_type, suggestion, severity, rule_id in self.reader_docs_vi_patterns:
                for match in pattern.finditer(vi_scan_masked):
                    abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                    candidates.append((
                        abs_start, abs_end,
                        LintIssue(line_no, line_orig[abs_start:abs_end].strip(), issue_type, suggestion, context, severity, rule_id),
                    ))
        return candidates

    def _effective_min_severity(self, min_severity: str | None) -> str | None:
        if min_severity is not None:
            return min_severity
        return "error" if self.profile == "high_confidence" else None

    def _filter_by_severity(self, issues: List[LintIssue], min_severity: str | None) -> List[LintIssue]:
        threshold = self._effective_min_severity(min_severity)
        if threshold is None:
            return issues
        min_rank = SEVERITY_ORDER.get(threshold, 1)
        return [i for i in issues if SEVERITY_ORDER.get(i.severity, 1) >= min_rank]

    def _map_scan_span(self, offset: int, pos_map: List[int], m_start: int, m_end: int) -> Tuple[int, int]:
        if not pos_map or m_start >= len(pos_map) or m_end <= m_start:
            return offset + m_start, offset + m_end
        return offset + pos_map[m_start], offset + pos_map[min(m_end - 1, len(pos_map) - 1)] + 1

    def _collect_line_phrase_candidates(
        self, line_masked: str, line_orig: str, offset: int, line_no: int,
    ) -> List[Tuple[int, int, LintIssue]]:
        candidates: List[Tuple[int, int, LintIssue]] = []
        context = line_orig.strip()[:80]
        scan_masked, pos_map = _strip_inline_emphasis_for_scan(line_masked[offset:])
        for word, (pattern, swap, severity) in self.buzzword_patterns.items():
            for match in pattern.finditer(scan_masked):
                abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                candidates.append((
                    abs_start, abs_end,
                    LintIssue(line_no, line_orig[abs_start:abs_end], "buzzword", f"replace with '{swap}'", context, severity, f"buzzword.{word.replace(' ', '_')}"),
                ))
        for idx, (pattern, suggestion, severity) in enumerate(self.cliche_patterns, start=1):
            for match in pattern.finditer(scan_masked):
                abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                candidates.append((
                    abs_start, abs_end,
                    LintIssue(line_no, line_orig[abs_start:abs_end], "cliche", suggestion, context, severity, f"cliche.{idx:02d}"),
                ))
        return candidates

    def _collect_line_pattern_candidates(
        self, line_masked: str, line_orig: str, offset: int, line_no: int, active_langs: Tuple[str, ...],
    ) -> List[Tuple[int, int, LintIssue]]:
        candidates: List[Tuple[int, int, LintIssue]] = []
        context = line_orig.strip()[:80]
        scan_masked, pos_map = _strip_inline_emphasis_for_scan(line_masked[offset:])
        if "en" in active_langs:
            for issue_type, patterns in (("structural", self.structural_patterns), ("qa_slop", self.qa_slop_patterns)):
                for pattern, suggestion, severity, rule_id in patterns:
                    for match in pattern.finditer(scan_masked):
                        abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                        candidates.append((
                            abs_start, abs_end,
                            LintIssue(line_no, line_orig[abs_start:abs_end].strip(), issue_type, suggestion, context, severity, rule_id),
                        ))
        if "vi" in active_langs:
            vi_scan_masked = canonicalize_tone_placement(scan_masked)
            for pattern, issue_type, suggestion, severity, rule_id in self.vi_patterns:
                for match in pattern.finditer(vi_scan_masked):
                    abs_start, abs_end = self._map_scan_span(offset, pos_map, match.start(), match.end())
                    if _should_skip_vi_precision_match(rule_id, line_orig, abs_end):
                        continue
                    candidates.append((
                        abs_start, abs_end,
                        LintIssue(line_no, line_orig[abs_start:abs_end].strip(), issue_type, suggestion, context, severity, rule_id),
                    ))
        return candidates

    def _resolve_active_langs(self, masked_content: str) -> Tuple[str, ...]:
        if self.lang == "en":
            return ("en",)
        if self.lang == "vi":
            return ("vi",)
        if _VI_DIACRITIC_RE.search(masked_content) or _VI_UNACCENTED_HINT_RE.search(masked_content):
            return ("en", "vi")
        return ("en",)

    def _is_vi_dominant(self, masked_content: str, active_langs: Tuple[str, ...]) -> bool:
        if active_langs == ("vi",):
            return True
        if "vi" not in active_langs:
            return False
        vi_chars = len(_VI_DIACRITIC_RE.findall(masked_content))
        alpha_chars = sum(1 for ch in masked_content if ch.isalpha())
        return alpha_chars > 0 and (vi_chars >= 3 and (vi_chars / alpha_chars) >= 0.06)

    def _collect_doc_wide_issues(
        self, unsuppressed_masked: str, active_langs: Tuple[str, ...], line_no_map: Optional[List[int]] = None,
    ) -> List[LintIssue]:
        found: List[LintIssue] = []

        def _mapped_line(raw_line_no: int) -> int:
            return line_no_map[raw_line_no - 1] if line_no_map and 1 <= raw_line_no <= len(line_no_map) else raw_line_no

        if self.check_pileup and "en" in active_langs:
            for word, pattern in self.pileup_patterns.items():
                matches = list(pattern.finditer(unsuppressed_masked))
                if len(matches) >= PILEUP_LIMIT:
                    raw_ln = unsuppressed_masked[: matches[0].start()].count("\n") + 1
                    found.append(LintIssue(
                        _mapped_line(raw_ln), word, "pileup",
                        f"word '{word}' repeated {len(matches)} times (>= {PILEUP_LIMIT}). Vary vocabulary or simplify sentence structure.",
                        f"Repeated {len(matches)} times across document", "warning", f"pileup.{word}",
                    ))
        if self.check_pileup and "vi" in active_langs:
            vi_doc_masked = canonicalize_tone_placement(unsuppressed_masked)
            for phrase, pattern in self.vi_pileup_patterns.items():
                matches = list(pattern.finditer(vi_doc_masked))
                if len(matches) >= PILEUP_LIMIT:
                    raw_ln = vi_doc_masked[: matches[0].start()].count("\n") + 1
                    sugg_tpl = self.vi_messages.get("pileup_suggestion", "phrase '{word}' repeated {count} times (>= {limit}). Vary phrasing.")
                    ctx_tpl = self.vi_messages.get("pileup_context", "Repeated {count} times across document")
                    found.append(LintIssue(
                        _mapped_line(raw_ln), phrase, "pileup",
                        sugg_tpl.format(word=phrase, count=len(matches), limit=PILEUP_LIMIT),
                        ctx_tpl.format(count=len(matches)), "warning", f"vi.pileup.{phrase.replace(' ', '_')}",
                    ))
        non_table_masked = "\n".join("" if _is_markdown_table_row(line) else line for line in unsuppressed_masked.splitlines())
        triad_matches: List[re.Match[str]] = []
        if "en" in active_langs:
            triad_matches.extend(RULE_OF_THREE_EN_RE.finditer(non_table_masked))
        if "vi" in active_langs:
            triad_matches.extend(RULE_OF_THREE_VI_RE.finditer(non_table_masked))
        if len(triad_matches) >= RULE_OF_THREE_LIMIT:
            triad_matches.sort(key=lambda m: m.start())
            raw_ln = non_table_masked[: triad_matches[0].start()].count("\n") + 1
            use_vi_msg = self._is_vi_dominant(unsuppressed_masked, active_langs) and bool(self.vi_messages)
            t_match = (
                self.vi_messages.get("rule_of_three_match", "{count} rule-of-three triads").format(count=len(triad_matches))
                if use_vi_msg else f"{len(triad_matches)} rule-of-three triads"
            )
            t_sugg = (
                self.vi_messages.get("rule_of_three_suggestion", "vary sentence cadence instead of repeating A, B, and C triads")
                if use_vi_msg else "vary sentence cadence instead of repeating A, B, and C triads"
            )
            found.append(LintIssue(
                _mapped_line(raw_ln), t_match, "structural", t_sugg,
                f"Detected {len(triad_matches)} triad lists (>= {RULE_OF_THREE_LIMIT})", "warning",
                "vi.structural.rule_of_three" if use_vi_msg else "structural.rule_of_three",
            ))
        use_vi_openers = self._is_vi_dominant(unsuppressed_masked, active_langs) and bool(self.vi_messages)
        found.extend(_detect_repetitive_openers(unsuppressed_masked, use_vi_openers, self.vi_messages, _mapped_line))
        if "vi" in active_langs:
            found.extend(_detect_vi_hedging_clusters(unsuppressed_masked, self.vi_messages, _mapped_line))
        return found

    def _collect_wrapped_paragraph_issues(
        self, lines_masked: List[str], lines_orig: List[str], suppressed: set[int], active_langs: Tuple[str, ...],
    ) -> List[LintIssue]:
        """Detect phrases split across hard line wraps inside the same paragraph without duplicating line hits."""
        found: List[LintIssue] = []
        para: List[Tuple[int, str, str]] = []

        def _flush(block: List[Tuple[int, str, str]]) -> None:
            if len(block) < 2:
                return
            joined_masked, joined_orig = [], []
            breaks: List[int] = []
            line_bounds: List[Tuple[int, int, int]] = []
            cursor = 0
            for ln, lm, lo in block:
                seg_m, seg_o = lm.strip(), lo.strip()
                if cursor > 0:
                    breaks.append(cursor)
                    cursor += 1
                start_c = cursor
                joined_masked.append(seg_m)
                joined_orig.append(seg_o)
                cursor += len(seg_m)
                line_bounds.append((start_c, cursor, ln))
            full_m, full_o = " ".join(joined_masked), " ".join(joined_orig)
            cands: List[Tuple[int, int, LintIssue]] = []
            if "en" in active_langs:
                cands.extend(self._collect_line_phrase_candidates(full_m, full_o, 0, block[0][0]))
            cands.extend(self._collect_line_pattern_candidates(full_m, full_o, 0, block[0][0], active_langs))
            if self.profile == "reader-docs":
                cands.extend(self._collect_reader_docs_candidates(full_m, full_o, 0, block[0][0], active_langs, False))
            crossing: List[Tuple[int, int, LintIssue]] = []
            for start_i, end_i, iss in cands:
                if not any(start_i < b < end_i for b in breaks):
                    continue
                for lb_s, lb_e, ln in line_bounds:
                    if lb_s <= start_i <= lb_e:
                        iss.line_number = ln
                        break
                crossing.append((start_i, end_i, iss))
            found.extend(_dedupe_span_issues(crossing))

        for idx, lm in enumerate(lines_masked, start=1):
            lo = lines_orig[idx - 1] if idx - 1 < len(lines_orig) else ""
            st = lm.strip()
            if idx in suppressed or not st or st.startswith(("#", "-", "*", "|", ">")) or re.match(r"^\d+[.)]\s", st):
                _flush(para)
                para = []
            else:
                para.append((idx, lm, lo))
        _flush(para)
        return found

    def _emit_bold_bullet_issue(self, line_orig: str, start_line: int, run_len: int, use_vi_msg: bool) -> LintIssue:
        b_match = (
            self.vi_messages.get("bullet_match", "{count}+ bold-lead bullets").format(count=run_len)
            if use_vi_msg else f"{run_len}+ bold-lead bullets"
        )
        b_sugg = (
            self.vi_messages.get("bullet_suggestion", "vary list formatting or merge repetitive bullets into prose or a table")
            if use_vi_msg else "vary list formatting or merge repetitive bullets into prose or a table"
        )
        return LintIssue(
            start_line, b_match, "structural", b_sugg, line_orig.strip()[:80], "warning",
            "vi.structural.bold_bullet_run" if use_vi_msg else "structural.bold_bullet_run",
        )

    def _collect_line_punctuation_issues(
        self, line_masked: str, line_orig: str, offset: int, line_no: int, is_heading: bool,
    ) -> Tuple[List[LintIssue], int]:
        punct_scan = re.sub(r"&[a-zA-Z0-9#]+;", lambda m: " " * len(m.group(0)), line_masked[offset:])
        is_table = (not is_heading) and _is_markdown_table_row(line_orig)
        line_issues: List[LintIssue] = []
        em_dashes = 0
        for mark, (name, suggestion) in PUNCTUATION_MARKS.items():
            if mark not in punct_scan or (is_table and mark in (";", "—")):
                continue
            if mark == "—":
                line_count = punct_scan.count("—")
                em_dashes += line_count
                severity = "warning" if line_count >= EM_DASH_LINE_WARN_LIMIT else "info"
                rule_id = "punctuation.em_dash"
            elif mark == ";":
                severity, rule_id = "info", "punctuation.semicolon"
            else:
                severity, rule_id = "info", "punctuation.section_sign"
            line_issues.append(LintIssue(line_no, mark, "punctuation", f"{name} detected: {suggestion}", line_orig.strip()[:80], severity, rule_id))
        return line_issues, em_dashes

    def _apply_allowlist(self, issues: List[LintIssue]) -> List[LintIssue]:
        if not self.allowlist_words:
            return issues
        return [
            i for i in issues
            if i.matched_text.lower() not in self.allowlist_words
            and i.rule_id.split(".")[-1].lower() not in self.allowlist_words
        ]

    def lint_text(self, text: str, source_label: str = "<input>", min_severity: Optional[str] = None) -> List[LintIssue]:
        """Lint text line-by-line with NFC/quote/NBSP normalization and Markdown masking."""
        text = _normalize_scan_chars(text)
        suppressed = _suppressed_line_numbers(text)
        masked_content = md_text(text)
        active_langs = self._resolve_active_langs(masked_content)
        issues: List[LintIssue] = []
        lines_orig = text.splitlines()
        lines_masked = masked_content.splitlines()
        unsuppressed_masked = "\n".join("" if idx in suppressed else lm for idx, lm in enumerate(lines_masked, start=1))
        em_dash_total, first_em_dash_line = 0, 0
        bold_run, bold_start, bold_start_line, bold_reported = 0, 0, "", False
        use_vi_bullet_msg = self._is_vi_dominant(masked_content, active_langs) and bool(self.vi_messages)

        for idx, line_masked in enumerate(lines_masked, start=1):
            line_orig = lines_orig[idx - 1] if idx - 1 < len(lines_orig) else ""
            stripped = line_masked.strip()
            if idx in suppressed or not stripped:
                bold_run, bold_reported = 0, False
                continue
            if BOLD_LEAD_BULLET_RE.match(line_orig):
                if bold_run == 0:
                    bold_start, bold_start_line = idx, line_orig
                bold_run += 1
                if bold_run >= BOLD_BULLET_RUN_LIMIT and not bold_reported:
                    bold_reported = True
                    issues.append(self._emit_bold_bullet_issue(bold_start_line, bold_start, bold_run, use_vi_bullet_msg))
            else:
                bold_run, bold_reported = 0, False

            is_heading = stripped.startswith("#")
            offset = len(line_orig) - len(line_orig.lstrip("# \t")) if is_heading else 0
            line_candidates: List[Tuple[int, int, LintIssue]] = []
            if "en" in active_langs:
                line_candidates.extend(self._collect_line_phrase_candidates(line_masked, line_orig, offset, idx))
            line_candidates.extend(self._collect_line_pattern_candidates(line_masked, line_orig, offset, idx, active_langs))
            if self.profile == "reader-docs":
                line_candidates.extend(self._collect_reader_docs_candidates(line_masked, line_orig, offset, idx, active_langs, is_heading))
            issues.extend(_dedupe_span_issues(line_candidates))
            punct_issues, line_em = self._collect_line_punctuation_issues(line_masked, line_orig, offset, idx, is_heading)
            issues.extend(punct_issues)
            if line_em:
                em_dash_total += line_em
                first_em_dash_line = first_em_dash_line or idx

        if em_dash_total >= self.max_em_dashes_per_doc:
            issues.append(LintIssue(
                first_em_dash_line or 1, f"{em_dash_total} em-dashes", "punctuation",
                f"em-dash used {em_dash_total} times (>= {self.max_em_dashes_per_doc}). Replace most with commas, colons, or separate sentences.",
                f"Repeated {em_dash_total} times across non-table text", "warning", "punctuation.em_dash_overuse",
            ))
        issues.extend(self._collect_wrapped_paragraph_issues(lines_masked, lines_orig, suppressed, active_langs))
        issues.extend(self._collect_doc_wide_issues(unsuppressed_masked, active_langs))
        return self._filter_by_severity(self._apply_allowlist(issues), min_severity)

    def lint_file(self, file_path: Path | str, min_severity: Optional[str] = None) -> List[LintIssue]:
        """Lint a single file (Markdown, .feature, .docx/.xlsx/.csv deliverables, or code docstrings/JSDoc)."""
        path = Path(file_path)
        if not path.is_file():
            return []
        suffix = path.suffix.lower()
        if suffix in _OFFICE_EXTENSIONS:
            return self._lint_office_file(path, min_severity)
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return []
        if suffix in _CODE_EXTENSIONS:
            issues: List[LintIssue] = []
            for base_line, prose_block in extract_code_prose(path, content):
                for issue in self.lint_text(prose_block, source_label=str(path), min_severity=min_severity):
                    issue.line_number = base_line + issue.line_number - 1
                    issues.append(issue)
            return issues
        return self.lint_text(content, source_label=str(path), min_severity=min_severity)

    def _lint_office_file(self, path: Path, min_severity: Optional[str]) -> List[LintIssue]:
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
            for sub_line in _normalize_scan_chars(block_text).splitlines() or [""]:
                joined_lines.append(sub_line)
                line_no_map.append(base_line)
        combined = "\n".join(joined_lines)
        issues.extend(self._collect_doc_wide_issues(combined, self._resolve_active_langs(combined), line_no_map=line_no_map))
        return self._filter_by_severity(self._apply_allowlist(issues), min_severity)

    def lint_directory(self, root_dir: Path | str, min_severity: Optional[str] = None) -> DirectoryLintReportDTO:
        """Recursively lint Markdown, .docx, and .xlsx files under root_dir."""
        root = Path(root_dir)
        issues_by_file: Dict[str, List[LintIssue]] = {}
        scanned, total_issues = 0, 0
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
        return DirectoryLintReportDTO(scanned, len(issues_by_file), total_issues, total_issues == 0, issues_by_file)


def lint_reader_surface(file_path: str, options: ReaderAuditOptionsDTO) -> ReaderSurfaceReportDTO:
    """Lint a single reader-facing Markdown or text file under the selected profile."""
    path = Path(file_path)
    if not path.exists() or path.is_dir():
        raise FileNotFoundError(f"Reader surface file not found or is a directory: {file_path}")
    effective_profile = "reader-docs" if options.profile == "reader-docs" else "balanced"
    linter = HumanizeLinter(profile=effective_profile, lang="auto" if options.include_vi_calques else "en")
    linter._flag_heading_emojis = options.flag_heading_emojis
    raw_issues = linter.lint_file(path, min_severity="warning")
    semicolon_count = sum(1 for i in raw_issues if i.rule_id == "punctuation.semicolon")
    issues = (
        [i for i in raw_issues if i.rule_id != "punctuation.semicolon"]
        if options.max_semicolons_per_doc >= 0 and semicolon_count <= options.max_semicolons_per_doc
        else raw_issues
    )
    counts: Dict[str, int] = {}
    for issue in issues:
        counts[issue.issue_type] = counts.get(issue.issue_type, 0) + 1
    return ReaderSurfaceReportDTO(str(file_path), len(issues), counts, len(issues) == 0)


def format_cli_report(issues: List[LintIssue], source_name: str, lang: str = "auto") -> str:
    """Format lint issues into human-friendly CLI string (supports localized Vietnamese output)."""
    _, _, vi_msgs, _ = _load_locale_bundle("vi")
    vi_count = sum(1 for i in issues if i.rule_id.startswith("vi."))
    use_vi = bool(vi_msgs) and (lang == "vi" or (lang == "auto" and issues and vi_count * 2 >= len(issues)))
    score, grade = compute_humanize_score(issues)
    if not issues:
        return vi_msgs["clean"].format(source=source_name) if use_vi else f"✨ {source_name}: Clean! No AI buzzwords or cliches detected."
    if use_vi:
        score_txt = vi_msgs.get("score_label", "Score: {score}/100 ({grade})").format(score=score, grade=grade)
        out = [f"{vi_msgs['header'].format(source=source_name, count=len(issues))} [{score_txt}]"]
        excerpt_tpl = vi_msgs.get("excerpt", '    Excerpt: "{context}"')
    else:
        out = [f"⚠️  {source_name}: Found {len(issues)} writing/tone issue(s) [Score: {score}/100 ({grade})]:"]
        excerpt_tpl = '    Excerpt: "{context}"'
    for issue in issues:
        out.append(f"  - L{issue.line_number} [{issue.severity.upper()}/{issue.issue_type.upper()}]: '{issue.matched_text}' -> {issue.suggestion}")
        if issue.context:
            out.append(excerpt_tpl.format(context=issue.context))
    return "\n".join(out)


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Humanize & Anti-AI Slop Linter for Enterprise QA")
    parser.add_argument("--text", "-t", type=str, help="Text string to lint")
    parser.add_argument("--file", "-f", type=str, help="File path to lint")
    parser.add_argument("--dir", "-d", type=str, help="Directory to scan recursively for Markdown files")
    parser.add_argument("--min-severity", choices=("error", "warning", "info"), default=None, help="Minimum severity level to report")
    parser.add_argument("--lang", choices=("auto", "en", "vi"), default="auto", help="Language ruleset (default: auto)")
    parser.add_argument("--profile", choices=("balanced", "strict", "high_confidence", "reader-docs"), default="balanced", help="Detection profile (default: balanced)")
    parser.add_argument("--json", action="store_true", help="Output results as JSON")
    parser.add_argument("--strict", action="store_true", help="Exit code 1 if issues found (default min severity: warning)")
    parser.add_argument("--fix", action="store_true", help="Apply safe plain-word replacements outside code/links/ignored lines")
    parser.add_argument("--dry-run", action="store_true", help="Preview --fix replacement count without writing changes to disk")
    return parser


def _run_directory_cli(args: argparse.Namespace, linter: HumanizeLinter, effective_min: Optional[str]) -> None:
    target_dir = Path(args.dir)
    if not target_dir.is_dir():
        err_msg = f"Directory not found or not a directory: {args.dir}"
        if args.json:
            print(json.dumps({"source": args.dir, "scanned_files": 0, "files_with_issues": 0, "total_issues": 0, "clean": False, "error": err_msg, "issues_by_file": {}}, indent=2, ensure_ascii=False))
        sys.stderr.write(f"Error: {err_msg}\n")
        sys.exit(2)
    report = linter.lint_directory(target_dir, min_severity=effective_min)
    if args.json:
        print(json.dumps({
            "source": args.dir, "scanned_files": report.scanned_files, "files_with_issues": report.files_with_issues,
            "total_issues": report.total_issues, "clean": report.clean,
            "issues_by_file": {rel: [asdict(i) for i in file_issues] for rel, file_issues in report.issues_by_file.items()},
        }, indent=2, ensure_ascii=False))
    elif report.clean:
        print(linter.vi_messages["clean_dir"].format(source=args.dir, count=report.scanned_files) if args.lang == "vi" and linter.vi_messages.get("clean_dir") else f"✨ {args.dir}: Clean! Scanned {report.scanned_files} file(s).")
    else:
        for rel, file_issues in report.issues_by_file.items():
            print(format_cli_report(file_issues, rel, lang=args.lang))
    sys.exit(1 if args.strict and not report.clean else 0)


def _run_fix_cli(args: argparse.Namespace, linter: HumanizeLinter) -> None:
    if args.text is not None:
        fixed_text, count = apply_safe_fixes(args.text, lang=args.lang)
        print(json.dumps({"source": "string_input", "replacements": count, "dry_run": args.dry_run, "text": fixed_text}, indent=2, ensure_ascii=False) if args.json else fixed_text)
        sys.exit(0)
    if not args.file:
        return
    target = Path(args.file)
    if not target.is_file() or target.suffix.lower() in _OFFICE_EXTENSIONS:
        err_msg = (
            f"File not found or not a regular file: {args.file}"
            if not target.is_file() else f"Safe --fix supports text/Markdown files only: {args.file}"
        )
        if args.json:
            print(json.dumps({"source": args.file, "error": err_msg, "replacements": 0}, indent=2, ensure_ascii=False))
        sys.stderr.write(f"Error: {err_msg}\n")
        sys.exit(2)
    fixed_text, count = apply_safe_fixes(target.read_text(encoding="utf-8", errors="ignore"), lang=args.lang)
    if count > 0 and not args.dry_run:
        target.write_text(fixed_text, encoding="utf-8")
    if args.json:
        print(json.dumps({"source": args.file, "replacements": count, "dry_run": args.dry_run}, indent=2, ensure_ascii=False))
    elif args.lang == "vi" and linter.vi_messages:
        print(linter.vi_messages["dry_run_summary" if args.dry_run else "fixed_summary"].format(source=args.file, count=count))
    else:
        print(f"✨ {args.file}: {'[DRY-RUN] Would replace' if args.dry_run else 'Replaced'} {count} stock phrase(s).")
    sys.exit(0)


def _run_single_target_cli(args: argparse.Namespace, parser: argparse.ArgumentParser, linter: HumanizeLinter, effective_min: Optional[str]) -> None:
    if args.text is not None:
        source, issues = "string_input", linter.lint_text(args.text, source_label="string_input", min_severity=effective_min)
    elif args.file:
        target = Path(args.file)
        if not target.is_file():
            err_msg = f"File not found or not a regular file: {args.file}"
            if args.json:
                print(json.dumps({"source": args.file, "issue_count": 0, "clean": False, "score": 0.0, "grade": "F", "error": err_msg, "issues": []}, indent=2, ensure_ascii=False))
            sys.stderr.write(f"Error: {err_msg}\n")
            sys.exit(2)
        source, issues = args.file, linter.lint_file(target, min_severity=effective_min)
    elif not sys.stdin.isatty():
        source, issues = "stdin", linter.lint_text(sys.stdin.read(), source_label="stdin", min_severity=effective_min)
    else:
        parser.print_help()
        sys.exit(0)

    score, grade = compute_humanize_score(issues)
    if args.json:
        print(json.dumps({"source": source, "issue_count": len(issues), "clean": len(issues) == 0, "score": score, "grade": grade, "issues": [asdict(i) for i in issues]}, indent=2, ensure_ascii=False))
    else:
        print(format_cli_report(issues, source, lang=args.lang))
    sys.exit(1 if args.strict and issues else 0)


def main() -> None:
    parser = _build_arg_parser()
    args = parser.parse_args()
    linter = HumanizeLinter(profile=args.profile, lang=args.lang, config=load_humanize_config())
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
        _run_directory_cli(args, linter, effective_min)
    if args.fix or args.dry_run:
        _run_fix_cli(args, linter)
    _run_single_target_cli(args, parser, linter, effective_min)


if __name__ == "__main__":
    main()
