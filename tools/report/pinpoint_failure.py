#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Fast Zero-Token Failure Pinpointer for Multi-Framework & CI JUnit Reports.
Scans the latest JUnit XML reports (Playwright, Cypress, Pytest, Katalon, Jenkins),
extracts failed Test Cases, exact failing lines, and root-cause exceptions.
Outputs < 100 tokens.

Usage:
    python3 tools/pinpoint_failure.py
    python3 tools/pinpoint_failure.py path/to/JUnit_Report.xml
"""
import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
REPO_ROOT = _REPO_ROOT
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass

import os
import sys
import glob
import xml.etree.ElementTree as ET
import re
from typing import Any, Dict, List, Optional

from tools.core.cache_resolver import compute_error_fingerprint as compute_error_fingerprint

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

def find_latest_report(search_dir: str = ".") -> Optional[str]:
    """Finds the latest JUnit XML report across Reports/, test-results/, and standard report directories."""
    candidate_patterns = [
        os.path.join(search_dir, "Reports", "**", "*.xml"),
        os.path.join(search_dir, "reports", "**", "*.xml"),
        os.path.join(search_dir, "test-results", "**", "*.xml"),
        os.path.join(search_dir, "build", "test-results", "**", "*.xml"),
        os.path.join(search_dir, "**", "*junit*.xml"),
        os.path.join(search_dir, "**", "results.xml"),
    ]
    matched = []
    for pat in candidate_patterns:
        matched.extend(glob.glob(pat, recursive=True))

    if not matched:
        return None

    valid_reports = []
    for r in set(matched):
        if not os.path.isfile(r):
            continue
        # Skip build/lib or temporary packaging directories
        norm_r = r.replace("\\", "/")
        if "/build/lib/" in norm_r or "/node_modules/" in norm_r or "/.venv/" in norm_r:
            continue
        base = os.path.basename(r).lower()
        if base in ("pom.xml", "testng.xml", "web.xml", "manifest.xml"):
            continue
        valid_reports.append(r)

    if not valid_reports:
        return None

    def _safe_mtime(p: str) -> float:
        try:
            return os.path.getmtime(p)
        except OSError:
            return 0

    valid_reports.sort(key=_safe_mtime, reverse=True)
    return valid_reports[0] if valid_reports else None

def extract_failed_locations(text: str) -> List[str]:
    """Extracts failing file locations (file:line) across Groovy, Python, TypeScript, JavaScript, and Java."""
    locations = []
    # 1. Groovy Enterprise & Katalon script format: Enterprise.pages.LoginPage.groovy:48 or Script123.groovy:10 or TC-...:10
    groovy_lines = re.findall(r"(?:Enterprise\.pages\.[\w]+|TC-[\w\s\u00C0-\u1EF9]+|Script\d+)\.groovy:\d+|(?:TC-[\w\s\u00C0-\u1EF9]+:\d+)", text)
    locations.extend(groovy_lines)

    # 2. Playwright / Jest / TS / JS / Java / Groovy stack frames: at [method] (path:line:col) or at path:line:col
    # Supports paths with spaces and Windows drive letters (C:\...)
    for m in re.finditer(r'at (?:[a-zA-Z0-9_$.<>]+\s+\()?([a-zA-Z]:[/\\][^:()\r\n\t]+|[^:()\r\n\t]+?\.(?:ts|tsx|js|jsx|mjs|cjs|py|groovy|java)):(\d+)', text):
        f_p, l_n = m.group(1).strip(), m.group(2)
        locations.append(f"{f_p}:{l_n}")

    # 3. Python traceback format: File "path/to/file.py", line 42
    for m in re.finditer(r'File ["\']([^"\']+\.(?:py|groovy|ts|tsx|js|jsx|mjs|cjs|java))["\'], line (\d+)', text):
        locations.append(f"{m.group(1).strip()}:{m.group(2)}")

    # 4. Generic file:line pattern: path/to/file.(ts|js|py|groovy):line
    for m in re.finditer(r'(?:([a-zA-Z]:[/\\][^:()\r\n\t]+|[^:()\r\n\t\s]+?\.(?:ts|tsx|js|jsx|mjs|cjs|py|groovy|java))):(\d+):?', text):
        loc_str = f"{m.group(1).strip()}:{m.group(2)}"
        if loc_str not in locations:
            locations.append(loc_str)

    seen = set()
    deduped = []
    for loc in locations:
        if loc not in seen:
            seen.add(loc)
            deduped.append(loc)
    return deduped


def _is_framework_frame(path_str: str) -> bool:
    normalized = path_str.replace("\\", "/").lower()
    return any(p in normalized for p in ("node_modules/", "site-packages/", "/_pytest/", "internal/modules/", "virtual_documents/"))


def _failure_location(failed_locs: List[str]) -> tuple[str, str]:
    if not failed_locs:
        return "UnknownFile", "?"
    location = next((loc for loc in failed_locs if not _is_framework_frame(loc)), failed_locs[0])
    path, separator, line = location.rpartition(":")
    return (path, line) if separator else ("UnknownFile", "?")


def _inspect_report(xml_path: str) -> tuple[List[Dict[str, Any]], int]:
    from tools.core.safe_xml import safe_parse

    root = safe_parse(xml_path).getroot()
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError("Expected a JUnit testsuite or testsuites root")
    failures = []
    executed = 0
    for suite in root.iter("testsuite"):
        for tc in suite.findall("testcase"):
            if tc.find("skipped") is not None:
                continue
            executed += 1
            tc_name = tc.get("name", "Unknown")
            tc_time = tc.get("time", "0")
            fail = tc.find("failure")
            err = tc.find("error")
            target = fail if fail is not None else err

            if target is not None:
                msg = target.get("message", "")
                text = target.text or ""
                combined = (msg + "\n" + text).replace("&#xa;", "\n")

                # Extract Root Cause Reason
                reason_match = re.search(r"Reason:\s*(.+?)(?=\n\s*at|\Z)", combined, re.DOTALL)
                if reason_match:
                    reason = reason_match.group(1).strip()
                else:
                    lines = [line.strip() for line in combined.split("\n") if line.strip()]
                    reason = lines[0] if lines else "Unknown Error"

                # Multi-language stack trace extraction (Python, TS/JS, Groovy)
                failed_locs = extract_failed_locations(combined)
                f_file, f_line = _failure_location(failed_locs)

                # Resilient time parsing
                clean_time = re.sub(r"[^\d.]", "", str(tc_time or "0"))
                try:
                    formatted_time = f"{float(clean_time):.1f}s" if clean_time else "0.0s"
                except (ValueError, TypeError):
                    formatted_time = "0.0s"

                tc_short = tc_name.split("/")[-1]
                fp = compute_error_fingerprint(tc_short, reason.split("\n")[0], f"{f_file}:{f_line}")
                failures.append({
                    "tc": tc_short,
                    "time": formatted_time,
                    "reason": reason.split("\n")[0][:180],
                    "failed_at": failed_locs[:2] if failed_locs else ["See JUnit report"],
                    "file": f_file,
                    "line": f_line,
                    "fingerprint": fp,
                })

    return failures, executed


def parse_failures(xml_path: str) -> List[Dict[str, Any]]:
    """Preserve the list interface used by batch failure analysis."""
    try:
        return _inspect_report(xml_path)[0]
    except (ET.ParseError, OSError, ValueError) as exc:
        print(f"Error parsing JUnit XML '{xml_path}': {exc}", file=sys.stderr)
        return []


parse_junit_xml = parse_failures

def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Zero-Token Failure Pinpointer & Interactive Autopsy")
    parser.add_argument("report_file", nargs="?", default=None, help="Path to JUnit XML report")
    parser.add_argument("--html", nargs="?", const=True, default=False, help="Export interactive HTML failure autopsy report")
    args = parser.parse_args()

    if args.report_file and not os.path.exists(args.report_file):
        print(f"Error: Specified report file does not exist: {args.report_file}")
        sys.exit(1)

    xml_path = args.report_file or find_latest_report()
    if not xml_path:
        print("No JUnit XML report found in Reports/, test-results/, or reports/.")
        sys.exit(2)

    print(f"=== Report: {xml_path} ===")
    try:
        failures, executed = _inspect_report(xml_path)
    except (ET.ParseError, OSError, ValueError) as exc:
        parser.error(f"Invalid JUnit report: {exc}")
    if not executed:
        parser.error("No executed test cases in JUnit report")
    if not failures:
        print("✅ 100% PASSED: Zero failures found in report.")
        sys.exit(0)

    print(f"❌ Found {len(failures)} Failed Test Case(s):")
    for i, f in enumerate(failures, 1):
        print(f"[{i}] {f['tc']} ({f['time']})")
        print(f"    Cause: {f['reason']}")
        print(f"    Line:  {', '.join(f['failed_at'])}")

    if args.html:
        from tools.report.failure_autopsy import generate_failure_autopsy_html

        target_html = args.html if isinstance(args.html, str) and args.html not in ("True", "true", "1") else os.path.join(REPO_ROOT, "reports", "failure_autopsy.html")
        generate_failure_autopsy_html(failures, xml_path=xml_path, output_path=target_html)
        print(f"\n✨ Interactive Failure Autopsy saved to: {target_html}")

    sys.exit(1)

if __name__ == "__main__":
    main()
