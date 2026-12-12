#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Jira Xray Test Case Exporter (CSV & JSON).

Converts ISO/IEC/IEEE 29119-3 12-column Markdown test case specifications into
standard Jira Xray CSV (for Test Case Importer) and Xray REST API JSON
(for Test Case & Test Execution bulk imports).

100% Python Standard Library. Zero external dependencies.
"""

import argparse
import csv
import io
import json
import os
import sys
from typing import Any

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

XRAY_CSV_HEADERS: list[str] = [
    "Test ID",
    "Summary",
    "Description",
    "Test Type",
    "Action",
    "Data",
    "Result",
    "Preconditions",
    "Priority",
    "Component",
    "Labels",
    "Link",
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
    "XRAY_CSV_HEADERS",
    "TestCase",
    "align_steps",
    "export_to_xray_csv",
    "export_to_xray_json",
    "export_xray_csv_file",
    "export_xray_json_file",
    "is_automated_type",
    "main",
    "map_table_headers",
    "normalize_priority",
    "parse_markdown_test_cases",
    "parse_tags",
    "split_steps_text",
]


def export_to_xray_csv(markdown_text: str) -> str:
    """Exports 12-column ISO 29119-3 Markdown test cases to standard Jira Xray CSV.

    Produces a multi-row step structure conforming to the official Xray Test Case Importer.
    If input is empty or contains no test case tables, returns the 12 headers.
    """
    test_cases = parse_markdown_test_cases(markdown_text)
    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
    writer.writerow(XRAY_CSV_HEADERS)

    for tc in test_cases:
        actions, data_items, results = align_steps(tc.steps, tc.test_data, tc.expected_result)
        labels_str = ", ".join(parse_tags(tc.tags))
        test_type = "Automated" if is_automated_type(tc.automatable) else "Manual"

        for action, data, result in zip(actions, data_items, results):
            row = [
                tc.case_id,
                tc.title,
                tc.title,
                test_type,
                action,
                data,
                result,
                tc.precondition,
                tc.priority,
                tc.module,
                labels_str,
                tc.req_id,
            ]
            writer.writerow(row)

    return output.getvalue()


def export_to_xray_json(markdown_text: str, project_key: str = "SYN") -> list[dict[str, Any]]:
    """Exports 12-column ISO 29119-3 Markdown test cases to Jira Xray REST API JSON schema.

    Returns a list of dictionaries ready for Xray bulk import endpoint.
    If input has no test cases, returns [].
    """
    test_cases = parse_markdown_test_cases(markdown_text)
    if not test_cases:
        return []

    xray_cases: list[dict[str, Any]] = []
    for tc in test_cases:
        actions, data_items, results = align_steps(tc.steps, tc.test_data, tc.expected_result)
        labels = parse_tags(tc.tags)
        test_type = "Automated" if is_automated_type(tc.automatable) else "Manual"

        steps = [
            {"action": action, "data": data, "result": result}
            for action, data, result in zip(actions, data_items, results)
        ]

        fields: dict[str, Any] = {
            "summary": tc.title,
            "description": tc.title,
            "project": {"key": project_key},
            "priority": {"name": tc.priority},
            "labels": labels,
            "components": [{"name": tc.module}] if tc.module else [],
        }

        xray_fields: dict[str, Any] = {
            "preconditions": [{"definition": tc.precondition}] if tc.precondition else [],
            "requirements": [{"key": tc.req_id}] if tc.req_id else [],
        }

        case_dict: dict[str, Any] = {
            "testtype": test_type,
            "fields": fields,
            "steps": steps,
            "xrayFields": xray_fields,
        }
        xray_cases.append(case_dict)

    return xray_cases


def export_xray_csv_file(input_file: str, output_file: str | None = None) -> str:
    """Reads a markdown file, exports to Jira Xray CSV, and optionally saves to an output file."""
    with open(input_file, encoding="utf-8") as f:
        content = f.read()
    csv_str = export_to_xray_csv(content)
    if output_file:
        os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(csv_str)
    return csv_str


def export_xray_json_file(
    input_file: str, output_file: str | None = None, project_key: str = "SYN"
) -> list[dict[str, Any]]:
    """Reads a markdown file, exports to Jira Xray JSON, and optionally saves to an output file."""
    with open(input_file, encoding="utf-8") as f:
        content = f.read()
    json_data = export_to_xray_json(content, project_key=project_key)
    if output_file:
        os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(json_data, f, ensure_ascii=False, indent=2)
    return json_data


def main(argv: list[str] | None = None) -> int:
    """CLI dispatcher for Jira Xray exporter."""
    parser = argparse.ArgumentParser(
        description="Synapse-Hub Jira Xray Test Case Exporter (CSV & JSON)",
        prog="python -m tools.contrib.xray_exporter",
    )
    parser.add_argument("positional_input", nargs="?", help="Path to input Markdown file")
    parser.add_argument("-i", "--input", dest="input_file", help="Path to input Markdown file")
    parser.add_argument("-o", "--output", dest="output_file", help="Path to output file")
    parser.add_argument(
        "-f",
        "--format",
        dest="format",
        choices=["csv", "json"],
        default="csv",
        help="Export format: csv or json (default: csv)",
    )
    parser.add_argument(
        "--project-key",
        dest="project_key",
        default="SYN",
        help="Jira project key for Xray JSON export (default: SYN)",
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
        result = export_to_xray_csv(content)
        if args.output_file:
            os.makedirs(os.path.dirname(os.path.abspath(args.output_file)), exist_ok=True)
            with open(args.output_file, "w", encoding="utf-8") as f:
                f.write(result)
            print(f"Exported Xray CSV to: {args.output_file}")
        else:
            sys.stdout.write(result)
    else:
        json_res = export_to_xray_json(content, project_key=args.project_key)
        json_str = json.dumps(json_res, ensure_ascii=False, indent=2)
        if args.output_file:
            os.makedirs(os.path.dirname(os.path.abspath(args.output_file)), exist_ok=True)
            with open(args.output_file, "w", encoding="utf-8") as f:
                f.write(json_str)
            print(f"Exported Xray JSON to: {args.output_file}")
        else:
            sys.stdout.write(json_str)

    return 0


if __name__ == "__main__":
    sys.exit(main())
