#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Enterprise QA: Fast Test Case Metadata Lookup (lookup_tc.py)
-------------------------------------------------------------
Fast lookup tool for Test Cases from project JSON testcase specifications.
Enables AI Agents to load a single targeted test case (<100 tokens)
instead of reading entire massive test suites (~45,000 tokens).

Multi-tier Resolution:
  1. CLI Flag: python tools/lookup_tc.py <query> --file <path_to_json> (-f)
  2. Environment variable: TC_DATA_FILE or TESTCASES_JSON
  3. Automatic discovery: testcases.json, tc_index.json, test_cases.json...
  4. Internal Hub archive fallback: archive/legacy_references/Enterprise_testcases.json
"""
import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools

import json
import argparse
from typing import Any, Dict, List, Optional

tools._configure_utf8()


def _resolve_lookup_path(
    cli_file: Optional[str], env_file: Optional[str], script_file: str,
    candidates: tuple[str, ...], legacy: tuple[str, ...],
) -> Optional[str]:
    """Search explicit input, environment, project, script directory and archive in order."""
    if cli_file:
        if os.path.exists(cli_file):
            return os.path.abspath(cli_file)
        print(f"⚠️  Warning: File specified via --file '{cli_file}' does not exist.")
    if env_file and os.path.exists(env_file):
        return os.path.abspath(env_file)

    script_dir = os.path.dirname(os.path.abspath(script_file))
    cwd = os.getcwd()
    locations = [cwd, *(os.path.join(cwd, name) for name in ("references", "data", "tools", "docs")), script_dir]
    archive = os.path.join(os.path.dirname(script_dir), "archive", "legacy_references")
    for folder in locations:
        for name in candidates:
            candidate = os.path.join(folder, name)
            if os.path.isfile(candidate):
                return candidate
    for name in legacy:
        candidate = os.path.join(archive, name)
        if os.path.isfile(candidate):
            return candidate
    return None


def resolve_json_path(cli_file: Optional[str] = None) -> Optional[str]:
    """Resolve the test case JSON location."""
    return _resolve_lookup_path(
        cli_file, os.environ.get("TC_DATA_FILE") or os.environ.get("TESTCASES_JSON"), __file__,
        ("testcases.json", "tc_index.json", "Enterprise_testcases.json", "test_cases.json", "tc_matrix.json"),
        ("Enterprise_testcases.json", "dmit_testcases.json", "odp_testcases.json"),
    )


def normalize_testcase_data(raw_data: Any) -> List[Dict[str, Any]]:
    """Normalizes Test Case data across diverse JSON structures (list, dict, dict of dicts)."""
    if isinstance(raw_data, list):
        return raw_data
    elif isinstance(raw_data, dict):
        if "testcases" in raw_data and isinstance(raw_data["testcases"], list):
            return raw_data["testcases"]
        if "items" in raw_data and isinstance(raw_data["items"], list):
            return raw_data["items"]

        flat = []
        for k, v in raw_data.items():
            if isinstance(v, dict):
                item = dict(v)
                if "ID" not in item:
                    item["ID"] = k
                flat.append(item)
            else:
                flat.append({"ID": k, "Name": str(v)})
        return flat
    return []


def main() -> None:
    parser = argparse.ArgumentParser(description="Fast Test Case lookup from project JSON specifications")
    parser.add_argument("query", help="Test Case ID (e.g., TC-132, 132) or search keyword")
    parser.add_argument("-f", "--file", dest="file", help="Path to JSON file containing test cases")
    args = parser.parse_args()

    json_path = resolve_json_path(args.file)

    if not json_path:
        print("❌ Error: Test Case JSON data file not found.")
        print("\n👉 Guidance to configure test case data for target project:")
        print("  1. Use CLI flag: python tools/lookup_tc.py <query> --file <path_to_testcases.json>")
        print("  2. Set environment variable: export TC_DATA_FILE='path/to/testcases.json' (or set TC_DATA_FILE=...)")
        print("  3. Place 'testcases.json' in project root or declare path in PROJECT_AI_GUIDE.md")
        sys.exit(1)

    try:
        with open(json_path, "r", encoding="utf-8") as f:
            raw_data = json.load(f)
    except Exception as e:
        print(f"❌ Error reading file '{json_path}': {e}")
        sys.exit(1)

    data = normalize_testcase_data(raw_data)
    query = args.query.strip().lower()

    exact_matches = []
    fuzzy_matches = []

    for tc in data:
        tc_id = str(tc.get("ID") or tc.get("id") or tc.get("tc_id") or "").strip().lower()
        tc_name = str(tc.get("Name") or tc.get("name") or tc.get("title") or "").strip().lower()

        if query == tc_id or f"tc-{query}" == tc_id or f"tc_{query}" == tc_id:
            exact_matches.append(tc)
        elif query in tc_id or query in tc_name:
            fuzzy_matches.append(tc)

    matches = exact_matches if exact_matches else fuzzy_matches

    if not matches:
        print(f"No Test Cases found matching: '{args.query}' in file '{os.path.basename(json_path)}'")
        sys.exit(0)

    try:
        rel_source = os.path.relpath(json_path, os.getcwd()) if os.path.exists(json_path) else json_path
    except ValueError:
        rel_source = json_path
    print(f"=== Found {len(matches)} Test Case(s) (Source: {rel_source}) ===")
    for tc in matches[:5]:
        tc_id = tc.get("ID") or tc.get("id") or "N/A"
        tc_mod = tc.get("Module") or tc.get("module") or "GLOBAL"
        tc_name = tc.get("Name") or tc.get("name") or tc.get("title") or "N/A"
        tc_expected = tc.get("Expected") or tc.get("expected") or tc.get("expected_result") or "N/A"
        tc_steps = tc.get("Steps") or tc.get("steps") or tc.get("description") or "N/A"

        print(f"ID: {tc_id} | Module: {tc_mod}")
        print(f"Name: {tc_name}")
        print(f"Expected: {tc_expected}")
        print(f"Steps:\n{tc_steps}")
        print("-" * 50)


if __name__ == "__main__":
    main()
