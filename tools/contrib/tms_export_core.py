#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Shared Markdown Test Case Parser & Normalizer for TMS Exporters (TestRail / Xray).

Provides the standardized ISO/IEC/IEEE 29119-3 12-column Markdown parser,
priority normalizer, tag parser, and multi-step alignment helpers.
100% Python Standard Library. Zero external dependencies.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple


class TestCase:
    """Represents a standardized test case parsed from Markdown tables."""

    def __init__(
        self,
        case_id: str = "",
        req_id: str = "",
        module: str = "",
        title: str = "",
        precondition: str = "",
        steps: str = "",
        test_data: str = "",
        expected_result: str = "",
        priority: str = "Medium",
        rpn: str = "",
        automatable: str = "",
        tags: str = "",
    ) -> None:
        self.case_id = case_id.strip()
        self.req_id = req_id.strip()
        self.module = module.strip()
        self.title = title.strip()
        self.precondition = precondition.strip()
        self.steps = steps.strip()
        self.test_data = test_data.strip()
        self.expected_result = expected_result.strip()
        self.priority = normalize_priority(priority)
        self.rpn = rpn.strip()
        self.automatable = automatable.strip()
        self.tags = tags.strip()


def normalize_priority(raw_priority: str) -> str:
    """Normalizes priority strings into standard TMS values: Critical, High, Medium, Low."""
    if not raw_priority:
        return "Medium"
    val = raw_priority.strip().upper()
    if "P0" in val or "CRITICAL" in val or "BLOCKER" in val or "URGENT" in val:
        return "Critical"
    if "P1" in val or "HIGH" in val:
        return "High"
    if "P2" in val or "MEDIUM" in val or "NORMAL" in val:
        return "Medium"
    if "P3" in val or "P4" in val or "LOW" in val or "MINOR" in val or "TRIVIAL" in val:
        return "Low"
    return "Medium"


def parse_tags(raw_tags: str) -> List[str]:
    """Parses automation tags string into clean label strings stripped of '@' prefix."""
    if not raw_tags:
        return []
    items = [t.strip() for t in raw_tags.split(",") if t.strip()]
    labels: List[str] = []
    for item in items:
        clean = re.sub(r"^@+", "", item).strip()
        if clean:
            labels.append(clean)
    return labels


def is_automated_type(val: str) -> bool:
    """Detects whether Automatable / Type specifies automation."""
    if not val:
        return False
    return bool(re.search(r"\b(?:yes|auto|automated|api|ui|e2e)\b", val, re.IGNORECASE))


def split_steps_text(text: str) -> List[str]:
    """Splits step action or result strings on <br> tags or newlines, stripping leading bullets."""
    if not text:
        return []
    parts = re.split(r"<br\s*/?>|\r?\n", text, flags=re.IGNORECASE)
    cleaned: List[str] = []
    for part in parts:
        part_str = part.strip()
        if not part_str:
            continue
        cleaned_part = re.sub(r"^\s*(?:\d+[\.\)]|[-*•])\s*", "", part_str).strip()
        cleaned.append(cleaned_part if cleaned_part else part_str)
    return cleaned


def _align_column(items: List[str], n: int, pad_with_last: bool) -> List[str]:
    """Aligns step metadata rows (data or expected results) to match n action rows."""
    if not items:
        return [""] * n
    if len(items) == 1:
        return [items[0]] * n
    if len(items) == n:
        return items
    if len(items) < n:
        fill = items[-1] if pad_with_last else ""
        return items + [fill] * (n - len(items))
    return items[: n - 1] + ["<br>".join(items[n - 1 :])]


def align_steps(
    steps_text: str, data_text: str, results_text: str
) -> Tuple[List[str], List[str], List[str]]:
    """Aligns multi-step actions with their corresponding data and expected results."""
    actions = split_steps_text(steps_text) or [""]
    n = len(actions)
    results = _align_column(split_steps_text(results_text), n, pad_with_last=True)
    data_items = _align_column(split_steps_text(data_text), n, pad_with_last=False)
    return actions, data_items, results


_EXACT_HEADER_MAP: Dict[str, str] = {
    "caseid": "case_id", "tcid": "case_id", "testid": "case_id", "id": "case_id",
    "reqid": "req_id", "requirementid": "req_id", "references": "req_id",
    "reference": "req_id", "req": "req_id", "ref": "req_id",
    "modulescreen": "module", "module": "module", "screen": "module",
    "section": "module", "component": "module", "mod": "module",
    "testtitleobjective": "title", "testtitle": "title", "title": "title",
    "summary": "title", "testname": "title", "objective": "title",
    "precondition": "precondition", "preconditions": "precondition",
    "precond": "precondition", "preconds": "precondition",
    "teststeps11": "steps", "teststeps": "steps", "steps": "steps",
    "step": "steps", "action": "steps",
    "testdata": "test_data", "data": "test_data",
    "expectedresult": "expected_result", "expectedresults": "expected_result",
    "expected": "expected_result", "result": "expected_result",
    "priorityseverity": "priority", "priority": "priority",
    "severity": "priority", "prio": "priority",
    "riskscorerpn": "rpn", "riskscore": "rpn", "rpn": "rpn",
    "automatabletype": "automatable", "automatable": "automatable",
    "type": "automatable", "autotype": "automatable", "automationtype": "automatable",
    "automationtags": "tags", "tags": "tags", "labels": "tags",
    "tag": "tags", "label": "tags",
}

_SUBSTRING_HEADER_RULES: Tuple[Tuple[str, str], ...] = (
    ("caseid", "case_id"),
    ("reqid", "req_id"),
    ("title", "title"),
    ("precond", "precondition"),
    ("steps", "steps"),
    ("expected", "expected_result"),
    ("result", "expected_result"),
    ("rpn", "rpn"),
    ("automatable", "automatable"),
    ("tag", "tags"),
    ("label", "tags"),
)


def _match_header_field(header: str) -> Optional[str]:
    """Maps a single Markdown column header string to its canonical TestCase attribute."""
    norm = re.sub(r"[\s_\-/()]+", "", header.lower())
    if norm in _EXACT_HEADER_MAP:
        return _EXACT_HEADER_MAP[norm]
    for needle, field in _SUBSTRING_HEADER_RULES:
        if needle in norm:
            return field
    return None


def map_table_headers(headers: List[str]) -> Dict[int, str]:
    """Maps table column indices to standardized 12-column canonical field names."""
    mapping: Dict[int, str] = {}
    for idx, h in enumerate(headers):
        matched = _match_header_field(h)
        if matched is not None:
            mapping[idx] = matched

    if len(headers) == 12 and len(mapping) < 8:
        std_keys = [
            "case_id", "req_id", "module", "title", "precondition", "steps",
            "test_data", "expected_result", "priority", "rpn", "automatable", "tags",
        ]
        return dict(enumerate(std_keys))

    return mapping


def _build_test_case_from_row(row_line: str, raw_headers: List[str], col_map: Dict[int, str]) -> Optional[TestCase]:
    """Parses one Markdown pipe table row into a TestCase or returns None when blank."""
    cells = [c.strip().replace(r"\|", "|") for c in re.split(r"(?<!\\)\|", row_line[1:-1])]
    if len(cells) < len(raw_headers):
        cells.extend([""] * (len(raw_headers) - len(cells)))
    row_data: Dict[str, str] = {
        col_name: (cells[col_idx] if col_idx < len(cells) else "")
        for col_idx, col_name in col_map.items()
    }
    if not any(row_data.values()):
        return None
    tc = TestCase(
        case_id=row_data.get("case_id", ""),
        req_id=row_data.get("req_id", ""),
        module=row_data.get("module", ""),
        title=row_data.get("title", ""),
        precondition=row_data.get("precondition", ""),
        steps=row_data.get("steps", ""),
        test_data=row_data.get("test_data", ""),
        expected_result=row_data.get("expected_result", ""),
        priority=row_data.get("priority", "Medium"),
        rpn=row_data.get("rpn", ""),
        automatable=row_data.get("automatable", ""),
        tags=row_data.get("tags", ""),
    )
    return tc if (tc.case_id or tc.title or tc.steps) else None


def _is_valid_table_header(lines: List[str], idx: int) -> Optional[Tuple[List[str], Dict[int, str]]]:
    """Checks whether lines[idx] + lines[idx+1] start a 12-column QA Markdown table."""
    line = lines[idx].strip()
    if not (line.startswith("|") and line.endswith("|")) or idx + 1 >= len(lines):
        return None
    sep_line = lines[idx + 1].strip()
    if not (sep_line.startswith("|") and "---" in sep_line):
        return None
    raw_headers = [c.strip() for c in line[1:-1].split("|")]
    col_map = map_table_headers(raw_headers)
    has_required = "case_id" in col_map.values() and (
        "title" in col_map.values() or "steps" in col_map.values() or len(raw_headers) >= 10
    )
    return (raw_headers, col_map) if has_required else None


def parse_markdown_test_cases(content: str) -> List[TestCase]:
    """Parses all 12-column test case tables found within markdown content."""
    if not content or not content.strip():
        return []

    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    test_cases: List[TestCase] = []
    i = 0
    while i < len(lines):
        header_info = _is_valid_table_header(lines, i)
        if not header_info:
            i += 1
            continue
        raw_headers, col_map = header_info
        j = i + 2
        while j < len(lines):
            row_line = lines[j].strip()
            if not (row_line.startswith("|") and row_line.endswith("|")):
                break
            if "---" in row_line and set(row_line.replace("|", "").strip()).issubset({"-", ":", " "}):
                break
            tc = _build_test_case_from_row(row_line, raw_headers, col_map)
            if tc is not None:
                test_cases.append(tc)
            j += 1
        i = j

    return test_cases
