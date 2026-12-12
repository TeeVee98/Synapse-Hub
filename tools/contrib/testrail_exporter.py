#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TestRail Test Case & Test Suite Exporter (CSV & XML).

Converts ISO/IEC/IEEE 29119-3 12-column Markdown test case specifications into
standard TestRail multi-step CSV (for TestRail CSV Import Wizard) and TestRail XML
(for TestRail Suite Import/Export schema).

100% Python Standard Library. Zero external dependencies.
"""

import argparse
import csv
import io
import os
import sys
import xml.etree.ElementTree as ET

# Ensure UTF-8 stdio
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

TESTRAIL_CSV_HEADERS: list[str] = [
    "ID",
    "Title",
    "Section",
    "Template",
    "Type",
    "Priority",
    "Estimate",
    "References",
    "Preconditions",
    "Steps (Step)",
    "Steps (Data)",
    "Steps (Expected Result)",
    "Custom (RPN)",
    "Custom (Tags)",
]


try:
    from tools.contrib.tms_export_core import (
        TestCase,
        align_steps,
        is_automated_type,
        map_table_headers,
        normalize_priority,
        parse_markdown_test_cases,
        parse_tags,
        split_steps_text,
    )
except ImportError:
    from tms_export_core import (
        TestCase,
        align_steps,
        is_automated_type,
        map_table_headers,
        normalize_priority,
        parse_markdown_test_cases,
        parse_tags,
        split_steps_text,
    )

__all__ = [
    "TESTRAIL_CSV_HEADERS",
    "TestCase",
    "align_steps",
    "export_testrail_csv_file",
    "export_testrail_xml_file",
    "export_to_testrail_csv",
    "export_to_testrail_xml",
    "is_automated_type",
    "main",
    "map_table_headers",
    "normalize_priority",
    "parse_markdown_test_cases",
    "parse_tags",
    "split_steps_text",
]


def export_to_testrail_csv(markdown_text: str) -> str:
    """Exports 12-column ISO 29119-3 Markdown test cases to standard TestRail CSV.

    Produces a multi-step CSV conforming to the official TestRail CSV Import Wizard.
    If input is empty or contains no test case tables, returns the 14 headers.
    """
    test_cases = parse_markdown_test_cases(markdown_text)
    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
    writer.writerow(TESTRAIL_CSV_HEADERS)

    for tc in test_cases:
        actions, data_items, results = align_steps(tc.steps, tc.test_data, tc.expected_result)
        tags_str = ", ".join(parse_tags(tc.tags))
        tr_type = "Automated" if is_automated_type(tc.automatable) else "Functional"

        for action, data, result in zip(actions, data_items, results):
            row = [
                tc.case_id,
                tc.title,
                tc.module,
                "Test Case (Steps)",
                tr_type,
                tc.priority,
                "180",
                tc.req_id,
                tc.precondition,
                action,
                data,
                result,
                tc.rpn,
                tags_str,
            ]
            writer.writerow(row)

    return output.getvalue()


def export_to_testrail_xml(markdown_text: str, suite_name: str = "Test Suite") -> str:
    """Exports 12-column ISO 29119-3 Markdown test cases to TestRail Test Suite XML schema.

    Generates valid XML with UTF-8 declaration, grouping test cases into sections
    by Module / Screen.
    """
    test_cases = parse_markdown_test_cases(markdown_text)

    root = ET.Element("suite")
    s_id = ET.SubElement(root, "id")
    s_id.text = "S1"
    s_name = ET.SubElement(root, "name")
    s_name.text = suite_name
    s_desc = ET.SubElement(root, "description")
    s_desc.text = "Exported from Synapse-Hub ISO 29119-3 Markdown Specification"
    sections_elem = ET.SubElement(root, "sections")

    sections_map: dict[str, list[TestCase]] = {}
    for tc in test_cases:
        sec_name = tc.module if tc.module else "General"
        sections_map.setdefault(sec_name, []).append(tc)

    for sec_name, cases in sections_map.items():
        sec_elem = ET.SubElement(sections_elem, "section")
        sec_n = ET.SubElement(sec_elem, "name")
        sec_n.text = sec_name
        sec_d = ET.SubElement(sec_elem, "description")
        sec_d.text = f"Test cases for {sec_name}"
        cases_elem = ET.SubElement(sec_elem, "cases")

        for tc in cases:
            case_elem = ET.SubElement(cases_elem, "case")

            c_id = ET.SubElement(case_elem, "id")
            c_id.text = tc.case_id

            c_title = ET.SubElement(case_elem, "title")
            c_title.text = tc.title

            c_tpl = ET.SubElement(case_elem, "template")
            c_tpl.text = "Test Case (Steps)"

            c_type = ET.SubElement(case_elem, "type")
            c_type.text = "Automated" if is_automated_type(tc.automatable) else "Functional"

            c_prio = ET.SubElement(case_elem, "priority")
            c_prio.text = tc.priority

            c_est = ET.SubElement(case_elem, "estimate")
            c_est.text = "180"

            c_refs = ET.SubElement(case_elem, "references")
            c_refs.text = tc.req_id

            custom_elem = ET.SubElement(case_elem, "custom")

            c_pre = ET.SubElement(custom_elem, "preconds")
            c_pre.text = tc.precondition

            steps_sep = ET.SubElement(custom_elem, "steps_separated")
            actions, data_items, results = align_steps(tc.steps, tc.test_data, tc.expected_result)
            for idx, (act, dt, res) in enumerate(zip(actions, data_items, results), start=1):
                step_elem = ET.SubElement(steps_sep, "step")
                s_idx = ET.SubElement(step_elem, "index")
                s_idx.text = str(idx)
                s_cnt = ET.SubElement(step_elem, "content")
                s_cnt.text = act
                s_info = ET.SubElement(step_elem, "additional_info")
                s_info.text = dt
                s_exp = ET.SubElement(step_elem, "expected")
                s_exp.text = res

            c_rpn = ET.SubElement(custom_elem, "rpn")
            c_rpn.text = tc.rpn

            c_auto = ET.SubElement(custom_elem, "automation_type")
            c_auto.text = tc.automatable

            c_tags = ET.SubElement(custom_elem, "tags")
            c_tags.text = ", ".join(parse_tags(tc.tags))

    ET.indent(root, space="  ")
    xml_body = ET.tostring(root, encoding="utf-8").decode("utf-8")
    xml_str = f'<?xml version="1.0" encoding="UTF-8"?>\n{xml_body}\n'
    return xml_str


def export_testrail_csv_file(input_file: str, output_file: str | None = None) -> str:
    """Reads a markdown file, exports to TestRail CSV, and optionally saves to an output file."""
    with open(input_file, encoding="utf-8") as f:
        content = f.read()
    csv_str = export_to_testrail_csv(content)
    if output_file:
        os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(csv_str)
    return csv_str


def export_testrail_xml_file(
    input_file: str, output_file: str | None = None, suite_name: str = "Test Suite"
) -> str:
    """Reads a markdown file, exports to TestRail XML, and optionally saves to an output file."""
    with open(input_file, encoding="utf-8") as f:
        content = f.read()
    xml_str = export_to_testrail_xml(content, suite_name=suite_name)
    if output_file:
        os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(xml_str)
    return xml_str


def main(argv: list[str] | None = None) -> int:
    """CLI dispatcher for TestRail exporter."""
    parser = argparse.ArgumentParser(
        description="Synapse-Hub TestRail Test Case Exporter (CSV & XML)",
        prog="python -m tools.contrib.testrail_exporter",
    )
    parser.add_argument("positional_input", nargs="?", help="Path to input Markdown file")
    parser.add_argument("-i", "--input", dest="input_file", help="Path to input Markdown file")
    parser.add_argument("-o", "--output", dest="output_file", help="Path to output file")
    parser.add_argument(
        "-f",
        "--format",
        dest="format",
        choices=["csv", "xml"],
        default="csv",
        help="Export format: csv or xml (default: csv)",
    )
    parser.add_argument(
        "--suite-name",
        dest="suite_name",
        default="Test Suite",
        help="TestRail suite name for XML export (default: Test Suite)",
    )

    args = parser.parse_args(argv)

    target_input = args.input_file or args.positional_input
    if target_input:
        with open(target_input, encoding="utf-8") as f:
            content = f.read()
    elif not sys.stdin.isatty():
        content = sys.stdin.read()
    else:
        parser.print_help()
        return 1

    if args.format == "csv":
        result = export_to_testrail_csv(content)
        if args.output_file:
            os.makedirs(os.path.dirname(os.path.abspath(args.output_file)), exist_ok=True)
            with open(args.output_file, "w", encoding="utf-8") as f:
                f.write(result)
            print(f"Exported TestRail CSV to: {args.output_file}")
        else:
            sys.stdout.write(result)
    else:
        xml_res = export_to_testrail_xml(content, suite_name=args.suite_name)
        if args.output_file:
            os.makedirs(os.path.dirname(os.path.abspath(args.output_file)), exist_ok=True)
            with open(args.output_file, "w", encoding="utf-8") as f:
                f.write(xml_res)
            print(f"Exported TestRail XML to: {args.output_file}")
        else:
            sys.stdout.write(xml_res)

    return 0


if __name__ == "__main__":
    sys.exit(main())
