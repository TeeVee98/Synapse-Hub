#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Export Markdown test cases to TestRail CSV/XML and Jira Xray CSV/JSON.

Provides the standardized ISO/IEC/IEEE 29119-3 12-column Markdown parser,
priority normalizer, tag parser, and multi-step alignment helpers.
100% Python Standard Library. Zero external dependencies.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
from importlib.machinery import SourceFileLoader
from types import ModuleType
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, TypeVar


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
    tc = TestCase(**row_data)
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


def _steps(tc: TestCase) -> zip[tuple[str, str, str]]:
    return zip(*align_steps(tc.steps, tc.test_data, tc.expected_result))


def render_csv(
    markdown: str, headers: list[str],
    row: Callable[[TestCase, str, str, str], list[str]],
) -> str:
    """Write one provider-specific row for each aligned step."""
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(headers)
    for tc in parse_markdown_test_cases(markdown):
        for action, data, result in _steps(tc):
            writer.writerow(row(tc, action, data, result))
    return output.getvalue()


_Result = TypeVar("_Result", str, list[dict[str, Any]])


def _serialize(result: str | list[dict[str, Any]]) -> str:
    return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2)


def _save(output: str, text: str) -> None:
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def export_file(source: str, output: str | None, render: Callable[[str], _Result]) -> _Result:
    """Preserve each Python API's return type even when writing an output file."""
    result = render(Path(source).read_text(encoding="utf-8"))
    if output:
        _save(output, _serialize(result))
    return result


def run_export_cli(
    argv: list[str] | None, provider: str, fmt: str, option: str, default: str,
    csv_export: Callable[[str], str],
    structured_export: Callable[[str, str], str | list[dict[str, Any]]],
) -> int:
    """Share input, output and error handling across the two standalone exporters."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description=f"Synapse-Hub {provider} Test Case Exporter (CSV & {fmt.upper()})",
        prog=f"python -m tools.contrib.tms_export_core {provider.lower()}",
    )
    parser.add_argument("source", nargs="?", help="Path to input Markdown file")
    parser.add_argument("-i", "--input", help="Path to input Markdown file")
    parser.add_argument("-o", "--output", help="Path to output file")
    parser.add_argument("-f", "--format", choices=["csv", fmt], default="csv")
    parser.add_argument(option, dest="setting", default=default, metavar=option[2:].upper().replace("-", "_"),
                        help=f"{option[2:].replace('-', ' ')} for {fmt.upper()} export (default: %(default)s)")
    args = parser.parse_args(argv)
    source = args.input or args.source
    if not source and sys.stdin.isatty():
        parser.print_help()
        return 1
    try:
        content = Path(source).read_text(encoding="utf-8") if source else sys.stdin.read()
        result = csv_export(content) if args.format == "csv" else structured_export(content, args.setting)
        text = _serialize(result)
        if args.output:
            _save(args.output, text)
            print(f"Exported {provider} {args.format.upper()} to: {args.output}")
        else:
            sys.stdout.write(text)
    except (OSError, UnicodeError) as exc:
        print(f"{provider} export failed: {exc}", file=sys.stderr)
        return 1
    return 0


TESTRAIL_CSV_HEADERS = [
    "ID", "Title", "Section", "Template", "Type", "Priority", "Estimate", "References",
    "Preconditions", "Steps (Step)", "Steps (Data)", "Steps (Expected Result)", "Custom (RPN)", "Custom (Tags)",
]
XRAY_CSV_HEADERS = [
    "Test ID", "Summary", "Description", "Test Type", "Action", "Data", "Result",
    "Preconditions", "Priority", "Component", "Labels", "Link",
]


def _testrail_row(tc: TestCase, action: str, data: str, result: str) -> list[str]:
    return [
        tc.case_id, tc.title, tc.module, "Test Case (Steps)",
        "Automated" if is_automated_type(tc.automatable) else "Functional",
        tc.priority, "180", tc.req_id, tc.precondition, action, data, result,
        tc.rpn, ", ".join(parse_tags(tc.tags)),
    ]


def export_to_testrail_csv(markdown_text: str) -> str:
    """Export aligned TestRail steps, or only the header if no cases were found."""
    return render_csv(markdown_text, TESTRAIL_CSV_HEADERS, _testrail_row)


def export_to_testrail_xml(markdown_text: str, suite_name: str = "Test Suite") -> str:
    """Exports 12-column ISO 29119-3 Markdown test cases to TestRail Test Suite XML schema.

    Generates valid XML with UTF-8 declaration, grouping test cases into sections
    by Module / Screen.
    """
    test_cases = parse_markdown_test_cases(markdown_text)

    root = ET.Element("suite")
    ET.SubElement(root, "id").text = "S1"
    ET.SubElement(root, "name").text = suite_name
    ET.SubElement(root, "description").text = "Exported from Synapse-Hub ISO 29119-3 Markdown Specification"
    sections_elem = ET.SubElement(root, "sections")

    sections_map: dict[str, list[TestCase]] = {}
    for tc in test_cases:
        sec_name = tc.module if tc.module else "General"
        sections_map.setdefault(sec_name, []).append(tc)

    for sec_name, cases in sections_map.items():
        sec_elem = ET.SubElement(sections_elem, "section")
        ET.SubElement(sec_elem, "name").text = sec_name
        ET.SubElement(sec_elem, "description").text = f"Test cases for {sec_name}"
        cases_elem = ET.SubElement(sec_elem, "cases")

        for tc in cases:
            case_elem = ET.SubElement(cases_elem, "case")

            ET.SubElement(case_elem, "id").text = tc.case_id
            ET.SubElement(case_elem, "title").text = tc.title
            ET.SubElement(case_elem, "template").text = "Test Case (Steps)"
            ET.SubElement(case_elem, "type").text = "Automated" if is_automated_type(tc.automatable) else "Functional"
            ET.SubElement(case_elem, "priority").text = tc.priority
            ET.SubElement(case_elem, "estimate").text = "180"
            ET.SubElement(case_elem, "references").text = tc.req_id

            custom_elem = ET.SubElement(case_elem, "custom")

            ET.SubElement(custom_elem, "preconds").text = tc.precondition

            steps_sep = ET.SubElement(custom_elem, "steps_separated")
            for idx, (act, dt, res) in enumerate(_steps(tc), start=1):
                step_elem = ET.SubElement(steps_sep, "step")
                ET.SubElement(step_elem, "index").text = str(idx)
                ET.SubElement(step_elem, "content").text = act
                ET.SubElement(step_elem, "additional_info").text = dt
                ET.SubElement(step_elem, "expected").text = res
            ET.SubElement(custom_elem, "rpn").text = tc.rpn
            ET.SubElement(custom_elem, "automation_type").text = tc.automatable
            ET.SubElement(custom_elem, "tags").text = ", ".join(parse_tags(tc.tags))

    ET.indent(root, space="  ")
    xml_body = ET.tostring(root, encoding="unicode")
    return f'<?xml version="1.0" encoding="UTF-8"?>\n{xml_body}\n'


def export_testrail_csv_file(input_file: str, output_file: str | None = None) -> str:
    return export_file(input_file, output_file, export_to_testrail_csv)


def export_testrail_xml_file(
    input_file: str, output_file: str | None = None, suite_name: str = "Test Suite"
) -> str:
    return export_file(input_file, output_file, lambda text: export_to_testrail_xml(text, suite_name))


def testrail_main(argv: list[str] | None = None) -> int:
    return run_export_cli(
        argv, "TestRail", "xml", "--suite-name", "Test Suite",
        export_to_testrail_csv, export_to_testrail_xml,
    )


def _xray_row(tc: TestCase, action: str, data: str, result: str) -> list[str]:
    return [
        tc.case_id, tc.title, tc.title,
        "Automated" if is_automated_type(tc.automatable) else "Manual",
        action, data, result, tc.precondition, tc.priority, tc.module,
        ", ".join(parse_tags(tc.tags)), tc.req_id,
    ]


def export_to_xray_csv(markdown_text: str) -> str:
    """Export aligned Xray steps, or only the header if no cases were found."""
    return render_csv(markdown_text, XRAY_CSV_HEADERS, _xray_row)


def export_to_xray_json(markdown_text: str, project_key: str = "SYN") -> list[dict[str, Any]]:
    """Exports 12-column ISO 29119-3 Markdown test cases to Jira Xray REST API JSON schema.

    Returns a list of dictionaries ready for Xray bulk import endpoint.
    If input has no test cases, returns [].
    """
    cases = []
    for tc in parse_markdown_test_cases(markdown_text):
        cases.append({
            "testtype": "Automated" if is_automated_type(tc.automatable) else "Manual",
            "fields": {
                "summary": tc.title, "description": tc.title,
                "project": {"key": project_key}, "priority": {"name": tc.priority},
                "labels": parse_tags(tc.tags), "components": [{"name": tc.module}] if tc.module else [],
            },
            "steps": [{"action": a, "data": d, "result": r} for a, d, r in _steps(tc)],
            "xrayFields": {
                "preconditions": [{"definition": tc.precondition}] if tc.precondition else [],
                "requirements": [{"key": tc.req_id}] if tc.req_id else [],
            },
        })
    return cases


def export_xray_csv_file(input_file: str, output_file: str | None = None) -> str:
    return export_file(input_file, output_file, export_to_xray_csv)


def export_xray_json_file(
    input_file: str, output_file: str | None = None, project_key: str = "SYN"
) -> list[dict[str, Any]]:
    return export_file(input_file, output_file, lambda text: export_to_xray_json(text, project_key))


def xray_main(argv: list[str] | None = None) -> int:
    return run_export_cli(
        argv, "Xray", "json", "--project-key", "SYN",
        export_to_xray_csv, export_to_xray_json,
    )


_PROVIDERS = {"testrail": testrail_main, "xray": xray_main}


def main(argv: list[str] | None = None) -> int:
    """Select a provider before passing its flags through to the original CLI."""
    parser = argparse.ArgumentParser(description="Export Markdown test cases to TestRail or Jira Xray.")
    parser.add_argument("provider", choices=_PROVIDERS)
    args = sys.argv[1:] if argv is None else argv
    provider = parser.parse_args(args[:1]).provider
    return _PROVIDERS[provider](args[1:])


class _LegacyCliLoader(SourceFileLoader):
    """Expose the original provider modules without reloading their shared parser."""

    def __init__(self, name: str, core: ModuleType):
        super().__init__(name, __file__)
        self.core = core

    def exec_module(self, module: ModuleType) -> None:
        provider = module.__name__.split(".")[-1].removesuffix("_exporter")
        namespace = vars(module)
        namespace["main"] = _PROVIDERS[provider]
        namespace["__getattr__"] = lambda name: getattr(self.core, name)
        namespace["__all__"] = [
            "TestCase", "align_steps", "is_automated_type", "main", "map_table_headers",
            "normalize_priority", "parse_markdown_test_cases", "parse_tags", "split_steps_text",
            f"{provider.upper()}_CSV_HEADERS",
            *(name for name in vars(self.core) if name.startswith("export_") and provider in name),
        ]


if __name__ == "__main__":
    entry = __spec__.name.split(".")[-1] if __spec__ else ""
    run = _PROVIDERS.get(entry.removesuffix("_exporter"), main)
    sys.exit(run())
