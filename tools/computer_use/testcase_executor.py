# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Test case loader (.md / .xlsx) and confirmation-gated bug comment preview builder."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
import re
from typing import List, Tuple
from xml.etree.ElementTree import Element

from tools.computer_use.contracts import TestCaseStepDTO
from tools.computer_use.policy_guard import redact_sensitive_summary


def _parse_md_table(text: str) -> Tuple[TestCaseStepDTO, ...]:
    """Parse Markdown pipe-table rows into TestCaseStepDTO tuples."""
    steps: List[TestCaseStepDTO] = []
    header_seen = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line.startswith("|") or not line.endswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) < 5:
            continue
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        if not header_seen and cells[0].lower() in ("tc id", "tc_id", "id", "test case"):
            header_seen = True
            continue
        header_seen = True
        tc_id = cells[0] or "TC-00"
        raw_step = cells[1]
        step_no = int(raw_step) if raw_step.isdigit() else len(steps) + 1
        steps.append(
            TestCaseStepDTO(
                tc_id=tc_id,
                step_no=step_no,
                action=cells[2],
                test_data=cells[3],
                expected_result=cells[4],
            )
        )
    return tuple(steps)


def _parse_xlsx_workbook(path: Path) -> Tuple[TestCaseStepDTO, ...]:
    """Parse Excel workbook rows via optional openpyxl dependency."""
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.active
        if ws is None:
            return ()
        steps: List[TestCaseStepDTO] = []
        header_seen = False
        for row in ws.iter_rows(values_only=True):
            vals = ["" if v is None else str(v).strip() for v in row]
            if len(vals) < 5 or not any(vals):
                continue
            if not header_seen and vals[0].lower() in ("tc id", "tc_id", "id", "test case"):
                header_seen = True
                continue
            header_seen = True
            tc_id = vals[0] or "TC-00"
            raw_step = vals[1]
            step_no = int(raw_step) if raw_step.isdigit() else len(steps) + 1
            steps.append(
                TestCaseStepDTO(
                    tc_id=tc_id,
                    step_no=step_no,
                    action=vals[2],
                    test_data=vals[3],
                    expected_result=vals[4],
                )
            )
        return tuple(steps)
    finally:
        wb.close()


def load_testcase_steps(source_path: str) -> Tuple[TestCaseStepDTO, ...]:
    """Load structured test-case steps from a Markdown (.md) or Excel (.xlsx) file."""
    path = Path(source_path)
    if not path.is_file():
        raise FileNotFoundError(f"Test case file not found: {source_path}")
    suffix = path.suffix.lower()
    if suffix == ".md":
        return _parse_md_table(path.read_text(encoding="utf-8"))
    if suffix == ".xlsx":
        return _parse_xlsx_workbook(path)
    raise ValueError(f"Unsupported test case extension '{suffix}' (expected .md or .xlsx)")


def _text_parts(element: Element) -> str:
    return "".join(part.text or "" for part in element.iterfind(".//{*}t"))


def _chat_cells(row: Element, shared: List[str]) -> List[str]:
    cells = [""] * 5
    for cell in row.iterfind("{*}c"):
        ref = re.fullmatch(r"([A-E])[0-9]+", cell.get("r", ""))
        if not ref:
            continue
        value = cell.findtext("{*}v", "")
        if cell.get("t") == "inlineStr":
            value = _text_parts(cell)
        elif cell.get("t") == "s":
            if not value.isdigit() or int(value) >= len(shared):
                raise ValueError("Invalid shared string reference")
            value = shared[int(value)]
        cells[ord(ref[1]) - ord("A")] = value.strip()
    return cells


def load_chat_steps(source_path: str) -> Tuple[TestCaseStepDTO, ...]:
    """Read the five test case columns from an uploaded active sheet without plugins."""
    if Path(source_path).suffix.lower() != ".xlsx":
        return load_testcase_steps(source_path)
    from tools.contrib.openxml_guard import safe_open_zip, safe_read_xml_from_zip

    with safe_open_zip(source_path, max_uncompressed_size=32 * 1024 * 1024) as book:
        workbook = safe_read_xml_from_zip(book, "xl/workbook.xml")
        relations = safe_read_xml_from_zip(book, "xl/_rels/workbook.xml.rels")
        if workbook is None or relations is None:
            raise ValueError("Missing workbook metadata")
        view = workbook.find(".//{*}workbookView")
        index = int(view.get("activeTab", "0")) if view is not None else 0
        sheets = workbook.findall(".//{*}sheet")
        if not 0 <= index < len(sheets):
            raise ValueError("Missing active worksheet")
        key = next((v for k, v in sheets[index].attrib.items() if k.endswith("}id")), "")
        target = next((r.get("Target", "") for r in relations if key and r.get("Id") == key
                       and r.get("TargetMode", "Internal") == "Internal"), "")
        entry = PurePosixPath("xl", target) if not target.startswith("/") else PurePosixPath(target[1:])
        if entry.parent != PurePosixPath("xl/worksheets") or entry.suffix != ".xml":
            raise ValueError("Invalid active worksheet")
        sheet = safe_read_xml_from_zip(book, str(entry))
        if sheet is None:
            raise ValueError("Missing worksheet data")
        strings = safe_read_xml_from_zip(book, "xl/sharedStrings.xml")
        shared = [_text_parts(item) for item in strings.findall("{*}si")] if strings is not None else []
        steps: List[TestCaseStepDTO] = []
        for row in sheet.iterfind(".//{*}sheetData/{*}row"):
            cells = _chat_cells(row, shared)
            if not any(cells) or (not steps and cells[0].lower() in ("tc id", "tc_id", "id", "test case")):
                continue
            number = int(cells[1]) if cells[1].isdigit() else len(steps) + 1
            steps.append(TestCaseStepDTO(cells[0] or "TC-00", number, cells[2], cells[3], cells[4]))
            if len(steps) > 100:
                raise ValueError("Too many test steps")
        return tuple(steps)


def build_bug_comment_preview(
    *,
    issue_ref: str,
    target_url: str,
    failed_steps: Tuple[str, ...],
    console_errors: Tuple[str, ...] = (),
    evidence_dir: str = "",
) -> str:
    """Build a redacted Markdown bug comment preview requiring human confirmation before submit."""
    lines: List[str] = [
        f"## [PREVIEW - AWAITING CONFIRMATION] QA Defect Report: {issue_ref}",
        "",
        f"- **URL:** {target_url or '<unknown>'}",
        f"- **Evidence Dir:** `{evidence_dir or '<none>'}`",
        "",
        "### Failed Steps",
    ]
    if failed_steps:
        for step in failed_steps:
            lines.append(f"- {redact_sensitive_summary('observe', step, 'bug_step')}")
    else:
        lines.append("- (none recorded)")
    if console_errors:
        lines.append("")
        lines.append("### Console / Network Errors")
        for err in console_errors[:10]:
            lines.append(f"- `{err[:200]}`")
    lines.append("")
    lines.append("> Confirm before submitting this comment to an external tracker.")
    return "\n".join(lines)
