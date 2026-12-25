#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Gate 2: Path Portability Sentinel.
Scans for and rejects machine-specific absolute filepaths in code.
"""

import os
import re
import subprocess
from typing import Any, Iterable, List, Tuple

from tools.core.gates.base import (
    BaseGate,
    FORBIDDEN_PATH_PATTERNS,
    GateFindingDTO,
    get_scoped_git_files,
    record_gate_finding,
)

_DEFAULT_FORBIDDEN_PATH_PATTERNS = FORBIDDEN_PATH_PATTERNS
_HTTP_URL_RE = re.compile(r"https?://[^\s\"'`\)\]\}>]+", re.IGNORECASE)
_POSIX_HOME_CASE_SENSITIVE_RE = re.compile(r"(?:^|[\s\"'`\(\[\{</])/(?:Users|home)/[a-zA-Z0-9_.\-]+/")


def _is_binary_file(full_path: str) -> bool:
    """Fast 4KB NUL-byte sniff to avoid scanning binary artifacts as source code."""
    try:
        with open(full_path, "rb") as probe:
            return b"\x00" in probe.read(4096)
    except OSError:
        return True


def _path_violations(rel_path: str, lines: Iterable[str]) -> List[Tuple[str, int, str]]:
    found: List[Tuple[str, int, str]] = []
    use_slash_prefilter = FORBIDDEN_PATH_PATTERNS is _DEFAULT_FORBIDDEN_PATH_PATTERNS
    for number, line in enumerate(lines, 1):
        if use_slash_prefilter and "/" not in line and "\\" not in line:
            continue
        sanitized = _HTTP_URL_RE.sub("", line) if "://" in line else line
        if use_slash_prefilter and "/" not in sanitized and "\\" not in sanitized:
            continue
        for pattern, description in FORBIDDEN_PATH_PATTERNS:
            if description == "User home directory path":
                if _POSIX_HOME_CASE_SENSITIVE_RE.search(sanitized):
                    found.append((rel_path, number, description))
            elif pattern.search(sanitized):
                found.append((rel_path, number, description))
    return found


_IGNORED_DIRS = {
    ".git", ".gradle", "node_modules", ".venv", "venv", "allure-results", "Screenshots",
    "Reports", "reports", "TestReports", "testreports", "Libs", ".settings", "graphify-out",
    "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".cache", "agent_qa.egg-info", "synapse_hub.egg-info",
    "dist", "build", "claude-ecosystem-repos", "external_repos", "reference_repos", "teamwork", ".synapse", ".sandbox_snapshots"
}
_IGNORED_FILES = {
    ".project", ".classpath", ".DS_Store", "memory_cache.db",
    "verify_all.py", "git_pre_commit_guard.py", "agent_canary.py", "repo_map.txt", "repo_map.json",
    "PROJECT_HEALTH_REPORT.md", "PROJECT_STATE.md", "AUDIT_REPORT.md"
}


_IGNORED_SUFFIXES = (
    ".pyc", ".db", ".png", ".jpg", ".zip", ".tar", ".gz", ".xlsx", ".class",
    ".prefs", ".synapse_mutator_bak", ".bak",
)


def _skip_directory(name: str) -> bool:
    return name in _IGNORED_DIRS or name.endswith(".egg-info") or name.startswith(
        ("synapse_hub-", "synapse-hub-", ".temp-"),
    )


def _walk_source_paths(repo_root: str) -> Iterable[str]:
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = [directory for directory in dirs if not _skip_directory(directory)]
        for filename in files:
            yield os.path.relpath(os.path.join(root, filename), repo_root)


def _scan_portability_path(repo_root: str, rel_path: str) -> List[Tuple[str, int, str]]:
    norm_rel = rel_path.replace(os.sep, "/")
    if norm_rel == ".claude/settings.local.json":
        return []
    parts = norm_rel.split("/")
    if any(_skip_directory(part) for part in parts[:-1]):
        return []
    name = parts[-1]
    if name in _IGNORED_FILES or name.startswith(".temp-") or name.endswith(_IGNORED_SUFFIXES):
        return []
    if any(token in rel_path for token in ("FINAL_REPORT.md", ".gitignore", ".coverage")):
        return []
    full_path = os.path.join(repo_root, *parts)
    if _is_binary_file(full_path):
        return []
    try:
        with open(full_path, "r", encoding="utf-8", errors="ignore") as file:
            return _path_violations(rel_path, file)
    except OSError:
        return []


def gate_2_path_portability(repo_root: str, mode: str = "AUTO", fast: bool = False) -> bool:
    """Gate 2: Scans for and rejects machine-specific absolute filepaths in code."""
    print("\n[GATE 2] Checking Path Portability (Zero absolute machine paths in repo sources)...")
    violations: List[Tuple[str, int, str]] = []

    git_pointer = False
    if os.path.isfile(os.path.join(repo_root, ".git")):
        try:
            repository = subprocess.run(
                ["git", "rev-parse", "--is-inside-work-tree"], cwd=repo_root,
                capture_output=True, text=True, check=False, timeout=5,
            )
            git_pointer = repository.returncode == 0 and repository.stdout.strip() == "true"
        except (OSError, subprocess.SubprocessError):
            git_pointer = False

    files_to_check = get_scoped_git_files(repo_root, staged_only=True) if fast else None
    if files_to_check is not None and not files_to_check:
        print("[PASS] [FAST MODE] Zero staged/changed files detected. Gate 2 instant pass.")
        return True

    candidates = files_to_check if files_to_check is not None else _walk_source_paths(repo_root)
    for rel_path in candidates:
        if git_pointer and rel_path == ".git":
            continue
        violations.extend(_scan_portability_path(repo_root, rel_path))

    if violations:
        if any(path == "decisions.tsv" for path, _, _ in violations):
            receipt_lines = _local_review_evidence_lines(repo_root)
            violations = [v for v in violations if v[0] != "decisions.tsv" or v[1] not in receipt_lines]
            if not violations:
                print("[PASS] All machine paths belong to generated review receipts.")
                return True
        print(f"[FAIL] {len(violations)} forbidden machine paths found:")
        for rel_path, line_no, term in violations:
            print(f"   - {rel_path}:{line_no} contains '{term}'")
            record_gate_finding(
                GateFindingDTO(
                    gate_key="gate_2_path_portability",
                    rule_id="SYNAPSE007",
                    message=f"Machine-specific absolute path detected: {term}",
                    file_path=rel_path.replace("\\", "/"),
                    line=max(1, line_no),
                    level="error",
                    remediation="Replace hardcoded machine paths with repo-relative paths or environment variables.",
                )
            )
        return False
    if fast and files_to_check is not None:
        print(f"[PASS] [FAST MODE] Zero machine-specific absolute paths detected across {len(files_to_check)} scoped file(s).")
    else:
        print("[PASS] Zero machine-specific absolute paths detected in source files.")
    return True


class Gate02Portability(BaseGate):
    """Gate 2: Path Portability Sentinel."""

    gate_id = 2
    name = "Gate 2: Path Portability"
    key = "gate_2_path_portability"

    def run(self, repo_root: str, mode: str = "AUTO", **kwargs: Any) -> bool:
        fast = kwargs.get("fast", False)
        return gate_2_path_portability(repo_root, mode=mode, fast=fast)

def _local_review_evidence_lines(repo_root: str) -> set[int]:
    """Identify generated review rows whose only local path is the review receipt."""
    try:
        with open(os.path.join(repo_root, "decisions.tsv"), encoding="utf-8") as log:
            if log.readline().rstrip("\r\n") != "ts\tphase\tdecision\twhy\tevidence\tresult":
                return set()
            allowed = set()
            for number, line in enumerate(log, 2):
                fields = line.rstrip("\r\n").split("\t")
                if len(fields) != 6 or fields[1] != "REVIEW":
                    continue
                evidence = fields.pop(4).replace("\\", "/")
                if evidence.endswith("/reports/code_review_receipt.json") and not _path_violations("decisions.tsv", fields):
                    allowed.add(number)
            return allowed
    except (OSError, UnicodeError):
        return set()
