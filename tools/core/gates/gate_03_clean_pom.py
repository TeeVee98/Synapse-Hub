#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Gate 3: Clean POM & Flat Architecture Sentinel.
Enforces Clean Page Object Model by rejecting raw selectors in test scripts.
"""

import glob
import os
import re
import sys
from typing import Any, List, Tuple

_GATES_DIR = os.path.dirname(os.path.abspath(__file__))
_CORE_DIR = os.path.dirname(_GATES_DIR)
_TOOLS_ROOT = os.path.dirname(_CORE_DIR)
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)

for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.gates.base import (
    BaseGate,
    GateFindingDTO,
    detect_repo_mode,
    get_scoped_git_files,
    is_page_class_path,
    record_gate_finding,
)

_CLASS_INHERIT_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:public\s+|abstract\s+)?class\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:extends\s+([A-Za-z_][A-Za-z0-9_]*)|\(\s*([A-Za-z_][A-Za-z0-9_.]*))"
)
_ROOT_PAGE_BASES = {"BasePage", "object", "ABC", "Page", "BaseScreen"}


def _strip_multiline_comments(text: str) -> str:
    """Replaces /* ... */ and triple-quoted comment blocks with newline-preserving blanks."""
    def _preserve_newlines(match: re.Match[str]) -> str:
        return "\n" * match.group(0).count("\n")

    cleaned = re.sub(r"/\*.*?\*/", _preserve_newlines, text, flags=re.DOTALL)
    cleaned = re.sub(r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'', _preserve_newlines, cleaned)
    return cleaned


def _extract_class_parents(file_path: str) -> List[Tuple[str, str, int]]:
    """Extracts (class_name, parent_name, line_no) tuples from a Page Class source file."""
    entries: List[Tuple[str, str, int]] = []
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as fp:
            content = _strip_multiline_comments(fp.read())
    except (OSError, PermissionError):
        return entries
    for line_no, line in enumerate(content.splitlines(), 1):
        m = _CLASS_INHERIT_RE.match(line)
        if not m:
            continue
        cls_name = m.group(1)
        raw_parent = m.group(2) or m.group(3) or ""
        parent = raw_parent.split(".")[-1].strip()
        if parent:
            entries.append((cls_name, parent, line_no))
    return entries


def check_page_class_inheritance_depth(
    file_path: str,
    max_depth: int = 1,
    parent_map: Any = None,
) -> List[Tuple[int, str]]:
    """Verifies Flat Architecture invariant: Page Classes inherit at most `max_depth` level above BasePage."""
    local_entries = _extract_class_parents(file_path)
    merged: dict[str, str] = dict(parent_map) if isinstance(parent_map, dict) else {}
    for cls_name, parent, _ in local_entries:
        merged[cls_name] = parent

    violations: List[Tuple[int, str]] = []
    for cls_name, parent, line_no in local_entries:
        if cls_name in _ROOT_PAGE_BASES:
            continue
        depth = 1
        cur = parent
        seen = {cls_name}
        while cur and cur not in _ROOT_PAGE_BASES and cur in merged and cur not in seen:
            seen.add(cur)
            depth += 1
            cur = merged[cur]
        if depth > max_depth:
            violations.append(
                (line_no, f"Flat Architecture violation: Page Class '{cls_name}' inheritance depth={depth} exceeds <= {max_depth} (parent='{parent}')")
            )
    return violations


_LOCATOR_CALL_PATTERN = re.compile(
    r'(?:\.(?:click|dblclick|fill|type|press|check|locator|waitForSelector|hover|selectOption)|cy\.(?:get|find)|driver\.find[A-Za-z]*|WebUI\.[a-zA-Z]+)\s*\(\s*[\x22\x27`](?P<sel>[^\x22\x27`]+)[\x22\x27`]'
)
_RAW_XPATH_PATTERN = re.compile(r'[\x22\x27`](?:xpath=|\/{2}[a-zA-Z*@\[])[^\x22\x27`]*[\x22\x27`]')
_SEMANTIC_LOCATOR_PATTERN = re.compile(
    r'(?:page|frame)\s*\.\s*(?:getByRole|getByLabel|getByPlaceholder|getByText|getByTestId|getByAltText|getByTitle)\s*\('
)
_NAV_URL_PATTERN = re.compile(r'\.(?:goto|get|open|navigate)\s*\(\s*[\x22\x27]https?:\/\/')
_TAG_SELECTOR_PATTERN = re.compile(
    r'^(?:a|div|span|button|input|li|ul|ol|table|tr|td|th|select|p|h[1-6])[\.#:\[\s,]'
)


def _logical_statements_with_lines(cleaned_text: str) -> List[Tuple[int, str]]:
    """Joins dot-chained continuation lines (e.g. `page\\n  .locator(...)`) while preserving start line numbers."""
    statements: List[Tuple[int, str]] = []
    for line_no, raw in enumerate(cleaned_text.splitlines(), 1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("#"):
            continue
        if stripped.startswith(".") and statements:
            prev_line, prev_text = statements[-1]
            statements[-1] = (prev_line, f"{prev_text}{stripped}")
        else:
            statements.append((line_no, stripped))
    return statements


def _scan_test_script_file(
    full_path: str,
    rel_path: str,
    allow_semantic_locators: bool,
) -> List[Tuple[str, int, str]]:
    """Scans one test script for raw CSS/XPath/semantic locators across single and multiline chains."""
    try:
        with open(full_path, "r", encoding="utf-8", errors="ignore") as fp:
            cleaned_text = _strip_multiline_comments(fp.read())
    except (OSError, PermissionError):
        return []

    found: List[Tuple[str, int, str]] = []
    for line_no, stmt in _logical_statements_with_lines(cleaned_text):
        if "gate3-allow-inline" in stmt or _NAV_URL_PATTERN.search(stmt):
            continue
        if "findTestObject" in stmt:
            found.append((rel_path, line_no, "Raw findTestObject"))
            continue
        if not allow_semantic_locators and _SEMANTIC_LOCATOR_PATTERN.search(stmt):
            found.append((rel_path, line_no, f"Raw Playwright semantic locator in Test Script: '{stmt}'"))
            continue
        m = _LOCATOR_CALL_PATTERN.search(stmt)
        if m:
            sel = m.group("sel").strip()
            matched_call = m.group(0)
            is_explicit = any(k in matched_call for k in (".locator", "cy.get", "cy.find", "driver.find", "waitForSelector"))
            is_selector = (
                any(sel.startswith(p) for p in (".", "#", "//", "xpath=", "["))
                or " > " in sel
                or ", " in sel
                or bool(_TAG_SELECTOR_PATTERN.match(sel))
            )
            if is_explicit or is_selector:
                found.append((rel_path, line_no, f"Raw CSS/XPath Selector in Test Script: '{sel}'"))
                continue
        if _RAW_XPATH_PATTERN.search(stmt):
            found.append((rel_path, line_no, "Raw XPath literal in Test Script"))
    return found


def _collect_candidate_files(repo_root: str, dirs: List[str], only_pages: bool = False) -> List[str]:
    """Collects test or Page Class source paths under candidate directories."""
    collected: List[str] = []
    for td in dirs:
        d = os.path.join(repo_root, td)
        if not os.path.isdir(d):
            continue
        for ext in ("*.groovy", "*.ts", "*.js", "*.py", "*.java"):
            for fp in glob.glob(os.path.join(d, "**", ext), recursive=True):
                if only_pages and not is_page_class_path(os.path.relpath(fp, repo_root).replace("\\", "/")):
                    continue
                collected.append(fp)
    return sorted(set(collected))


def gate_3_clean_pom(repo_root: str, mode: str = "AUTO", fast: bool = False) -> bool:
    """Gate 3: Enforces Clean Page Object Model & Flat Architecture (inheritance depth <= 1)."""
    print("\n[GATE 3] Checking Clean POM & Flat Architecture in Test Scripts...")
    effective_mode = (detect_repo_mode(repo_root) if mode.upper() == "AUTO" else mode).upper()
    if effective_mode == "HUB":
        examples_dir = os.path.join(repo_root, "examples")
        if not os.path.isdir(examples_dir):
            print("[N/A] Hub Mode: Not Applicable (Clean POM rules apply to target test suites in Spokes).")
            return True
        print("[HUB MODE] Verifying Clean POM across reference example suites (examples/)...")
        test_dirs, page_dirs = ["examples"], ["examples"]
    else:
        test_dirs = ["Scripts", "tests", "test", "e2e", "specs", "cypress"]
        page_dirs = ["pages", "page_objects", "Keywords", "src", *test_dirs]

    scanned_exts = (".groovy", ".ts", ".js", ".py", ".java")
    scoped_set = None
    if fast:
        scoped = get_scoped_git_files(repo_root, staged_only=True)
        if scoped is not None:
            scoped_set = {p.replace("\\", "/") for p in scoped if p.endswith(scanned_exts)}
            if not scoped_set:
                print("[PASS] [FAST MODE] Zero staged/changed test or page files detected. Gate 3 instant pass.")
                return True

    test_files = _collect_candidate_files(repo_root, test_dirs, only_pages=False)
    page_files = _collect_candidate_files(repo_root, page_dirs, only_pages=True)
    if not test_files and not page_files:
        print("[N/A] No test scripts present in candidate directories (Scripts/, tests/, e2e/).")
        return True

    allow_semantic_locators = os.environ.get("SYNAPSE_ALLOW_SEMANTIC_LOCATORS", "0").lower() in ("1", "true", "yes")
    ignored_parts = ("node_modules", ".git", "playwright-report", "dist", "build", ".gradle", "test-results", "scratch")
    violations: List[Tuple[str, int, str]] = []

    # 1. Flat Architecture inheritance depth check across Page Classes
    global_parent_map: dict[str, str] = {}
    filtered_page_files: List[Tuple[str, str]] = []
    for full_path in page_files:
        rel_path = os.path.relpath(full_path, repo_root).replace("\\", "/")
        if any(p in ignored_parts for p in rel_path.split("/")):
            continue
        for cls_name, parent, _ in _extract_class_parents(full_path):
            global_parent_map[cls_name] = parent
        if scoped_set is None or rel_path in scoped_set:
            filtered_page_files.append((full_path, rel_path))

    for full_path, rel_path in filtered_page_files:
        for line_no, reason in check_page_class_inheritance_depth(full_path, max_depth=1, parent_map=global_parent_map):
            violations.append((rel_path, line_no, reason))

    # 2. Raw locator / selector scan across Test Scripts (single & multiline chains)
    for full_path in test_files:
        rel_path = os.path.relpath(full_path, repo_root).replace("\\", "/")
        if any(p in ignored_parts for p in rel_path.split("/")) or is_page_class_path(rel_path):
            continue
        if scoped_set is not None and rel_path not in scoped_set:
            continue
        violations.extend(_scan_test_script_file(full_path, rel_path, allow_semantic_locators))

    if violations:
        print(f"[FAIL] {len(violations)} Clean POM violations in test scripts:")
        for rel_path, line_no, reason in violations:
            print(f"   - {rel_path}:{line_no} ({reason})")
            record_gate_finding(
                GateFindingDTO(
                    gate_key="gate_3_clean_pom",
                    rule_id="SYNAPSE004",
                    message=f"Clean POM violation: {reason}",
                    file_path=rel_path.replace("\\", "/"),
                    line=max(1, line_no),
                    level="error",
                    remediation="Move raw CSS/XPath or semantic locators into a Page Class extending BasePage (max inheritance depth <= 1).",
                )
            )
        return False
    print("[PASS] 100% Clean POM compliance & Flat Architecture (all locators encapsulated in Page Classes).")
    return True


class Gate03CleanPOM(BaseGate):
    """Gate 3: Clean POM & Flat Architecture Sentinel."""

    gate_id = 3
    name = "Gate 3: Clean POM & Flat Architecture"
    key = "gate_3_clean_pom"

    def run(self, repo_root: str, mode: str = "AUTO", **kwargs: Any) -> bool:
        fast = bool(kwargs.get("fast", False))
        return gate_3_clean_pom(repo_root, mode=mode, fast=fast)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Gate 3: Clean POM Sentinel")
    parser.add_argument("--mode", default="hub", choices=["hub", "target", "AUTO"])
    parser.add_argument("repo_root", nargs="?", default=_REPO_ROOT)
    args = parser.parse_args()
    ok = gate_3_clean_pom(args.repo_root, mode=args.mode)
    sys.exit(0 if ok else 1)
