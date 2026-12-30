#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""DTOs, code/office prose extractors, scoring, and safe rewrite helpers for humanize_linter."""
from __future__ import annotations

import ast
import csv
import importlib
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from tools.core.safe_xml import ParseError, safe_fromstring
from tools.lint.humanize_lexicon import (
    EM_DASH_DOC_WARN_LIMIT,
    SAFE_EN_SWAPS,
    SEVERITY_ORDER,
    _CONSONANT_VERBS,
    _DISABLE_BLOCK_RE,
    _ENABLE_BLOCK_RE,
    _ES_VERBS,
    _E_VERBS,
    _IGNORE_LINE_RE,
    _IGNORE_NEXT_LINE_RE,
    _IGNORE_STANDALONE_RE,
    _IRREGULAR_VERBS,
    _Y_VERBS,
    _load_locale_bundle,
    _normalize_scan_chars,
    canonicalize_tone_placement,
    md_text,
)

_CODE_EXTENSIONS = frozenset({".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".groovy", ".java"})
_OFFICE_EXTENSIONS = frozenset({".docx", ".xlsx", ".csv"})
_DELIVERABLE_EXTENSIONS = (".md", ".docx", ".xlsx", ".csv", ".feature")
_JSDOC_COMMENT_RE = re.compile(r"/\*\*([\s\S]*?)\*/")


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
        return re.compile(rf"{prefix}{re.escape(w[:-1])}(?:e|es|ed|ing){suffix}", re.IGNORECASE)
    if w in _Y_VERBS:
        stem = re.escape(w[:-1])
        return re.compile(rf"{prefix}(?:{re.escape(w)}|{stem}ies|{stem}ied|{re.escape(w)}ing){suffix}", re.IGNORECASE)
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
            suppressed.update((idx, idx + 1))
            continue
        if disabled or _IGNORE_LINE_RE.search(line):
            suppressed.add(idx)
    return suppressed


def load_humanize_config(repo_root: Optional[Path] = None) -> HumanizeConfigDTO:
    """Read optional synapse.config.json::humanize settings with safe fallback defaults."""
    cfg_path = (Path(repo_root) if repo_root is not None else Path.cwd()) / "synapse.config.json"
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
    return HumanizeConfigDTO(
        profile=profile,
        min_severity=min_severity,
        lang=lang,
        allowlist_words=allowlist_words,
        exclude_paths=exclude_paths,
        max_em_dashes_per_doc=max_em,
        check_pileup=bool(section.get("check_pileup", True)),
    )


def _extract_python_docstrings(content: str) -> List[Tuple[int, str]]:
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return []
    blocks: List[Tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) or not node.body:
            continue
        first = node.body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            blocks.append((first.lineno, first.value.value))
    blocks.sort(key=lambda item: item[0])
    return blocks


def _extract_jsdoc_comments(content: str) -> List[Tuple[int, str]]:
    blocks: List[Tuple[int, str]] = []
    for match in _JSDOC_COMMENT_RE.finditer(content):
        start_line = content[: match.start()].count("\n") + 1
        cleaned_lines = [re.sub(r"^\s*\*\s?", "", raw_line) for raw_line in match.group(1).splitlines()]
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
                n for n in zf.namelist() if (n.startswith("word/header") or n.startswith("word/footer")) and n.endswith(".xml")
            )
            para_idx = 0
            for xml_name in xml_names:
                if xml_name not in zf.namelist():
                    continue
                root = safe_fromstring(zf.read(xml_name))
                for elem in root.iter():
                    if elem.tag != "p" and not elem.tag.endswith("}p"):
                        continue
                    para_idx += 1
                    texts = [node.text for node in elem.iter() if (node.tag == "t" or node.tag.endswith("}t")) and node.text]
                    joined = "".join(texts).strip()
                    if joined:
                        blocks.append((para_idx, joined))
    except (OSError, zipfile.BadZipFile, KeyError, ParseError, ValueError):
        return []
    return blocks


def _extract_csv_rows(file_path: Path) -> List[Tuple[int, str]]:
    blocks: List[Tuple[int, str]] = []
    try:
        with file_path.open("r", encoding="utf-8-sig", errors="ignore", newline="") as fp:
            for row_idx, row in enumerate(csv.reader(fp), start=1):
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
                ss_root = safe_fromstring(zf.read("xl/sharedStrings.xml"))
                for si in ss_root.iter():
                    if si.tag == "si" or si.tag.endswith("}si"):
                        parts = [n.text for n in si.iter() if (n.tag == "t" or n.tag.endswith("}t")) and n.text]
                        shared.append("".join(parts))
            sheet_names = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            for s_name in sheet_names:
                s_root = safe_fromstring(zf.read(s_name))
                row_num = 0
                for row in s_root.iter():
                    if row.tag != "row" and not row.tag.endswith("}row"):
                        continue
                    row_num += 1
                    cell_texts: List[str] = []
                    for cell in row:
                        if cell.tag != "c" and not cell.tag.endswith("}c"):
                            continue
                        if cell.attrib.get("t", "") == "s":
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
    except (OSError, zipfile.BadZipFile, KeyError, ParseError, ValueError):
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
            if _line_no_at(start) in suppressed or not _is_unmasked_span(normalized, masked_str, start, end):
                continue
            if any(start < prev_end and end > prev_start for prev_start, prev_end, _ in replacements):
                continue
            replacements.append((start, end, _preserve_case(match.group(0), repl)))

    if not replacements:
        return text, 0
    out = normalized
    for start, end, new_val in sorted(replacements, key=lambda item: item[0], reverse=True):
        if new_val == "":
            adj_start, adj_end = start, end
            trailing = out[adj_end:]
            m_trail = re.match(r"[,!?;:]?[ \t]*", trailing)
            if m_trail:
                adj_end += m_trail.end()
            prefix = out[:adj_start]
            at_sentence_start = not prefix.strip() or bool(re.search(r"(?:^|\n|[.!?][ \t]+)$", prefix))
            suffix = out[adj_end:]
            if at_sentence_start and suffix:
                suffix = suffix[0].upper() + suffix[1:]
            elif not suffix:
                prefix = prefix.rstrip(" \t")
            out = prefix + suffix
        else:
            out = out[:start] + new_val + out[end:]
    return out, len(replacements)
