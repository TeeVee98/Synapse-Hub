#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Gate 5: Cleanup Blacklist Sentinel.
Scans for prohibited temporary files, heap dumps, and local cache artifacts.
"""

import fnmatch
import glob
import os
import subprocess
import sys
from typing import Any, List

_GATES_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_GATES_DIR, "..", "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.core.gates.base import BaseGate, GateFindingDTO, record_gate_finding

_BLACKLIST_FILENAME_PATTERNS = (
    "*_debug.txt",
    "debug_output.txt",
    "*.tmp",
    "*.bak",
    "*.orig",
    "*.dump",
    ".temp-*",
    "*_tmp.db",
    "temp_*.db",
    "nonexistent_*.db",
    "*.heapsnapshot",
    "*.hprof",
)

_PRUNED_DIRS = {
    ".git", ".gradle", "node_modules", "__pycache__", ".pytest_cache",
    ".ruff_cache", ".mypy_cache", ".venv", "venv", "build", "dist",
    "claude-ecosystem-repos", "external_repos", "reference_repos", "teamwork",
    ".sandbox_snapshots", ".synapse", "reports", "Reports",
    "agent_qa.egg-info", "synapse_hub.egg-info",
}


def _find_blacklisted_files(repo_root: str) -> List[str]:
    """Recursively locates prohibited temporary files and heap dumps while pruning vendor/cache dirs."""
    exempt_prefixes = (
        os.path.normpath(os.path.join(repo_root, "Reports", "perf")),
        os.path.normpath(os.path.join(repo_root, "reports", "perf")),
        os.path.normpath(os.path.join(repo_root, ".synapse", "heapsnapshots")),
    )
    found: set[str] = set()

    # 1. Explicit Reports/batch*.properties and top-level Reports heap dumps (outside perf/)
    for pat in (
        os.path.join(repo_root, "Reports", "batch*.properties"),
        os.path.join(repo_root, "reports", "batch*.properties"),
        os.path.join(repo_root, "Reports", "*.heapsnapshot"),
        os.path.join(repo_root, "Reports", "*.hprof"),
    ):
        for f in glob.glob(pat):
            norm_f = os.path.normpath(f)
            if any(norm_f.startswith(prefix) for prefix in exempt_prefixes):
                continue
            if os.path.isfile(f):
                found.add(os.path.relpath(f, repo_root).replace("\\", "/"))

    # 2. Pruned recursive walk across repository sources
    for walk_root, dirs, files in os.walk(repo_root):
        dirs[:] = [
            d for d in dirs
            if d not in _PRUNED_DIRS
            and not d.endswith(".egg-info")
            and not d.startswith(("synapse_hub-", "synapse-hub-"))
        ]
        for fname in files:
            if not any(fnmatch.fnmatch(fname, pat) for pat in _BLACKLIST_FILENAME_PATTERNS):
                continue
            full_path = os.path.join(walk_root, fname)
            norm_f = os.path.normpath(full_path)
            if any(norm_f.startswith(prefix) for prefix in exempt_prefixes):
                continue
            if os.path.isfile(full_path):
                found.add(os.path.relpath(full_path, repo_root).replace("\\", "/"))

    return sorted(found)


def gate_5_cleanup_blacklist(repo_root: str, mode: str = "AUTO") -> bool:
    """Gate 5: Scans recursively for prohibited temporary files, heap dumps, and ephemeral debug crumbs."""
    print("\n[GATE 5] Checking Temporary File Blacklist...")
    found = _find_blacklisted_files(repo_root)

    if found:
        print(f"[FAIL] {len(found)} blacklisted temporary files found on disk:")
        for f in found:
            print(f"   - {f}")
            record_gate_finding(
                GateFindingDTO(
                    gate_key="gate_5_cleanup_blacklist",
                    rule_id="SYNAPSE010",
                    message=f"Prohibited temporary or dump file detected on disk: {f}",
                    file_path=f,
                    line=1,
                    level="error",
                    remediation="Remove temporary/debug/dump artifact or run gate_05_blacklist.py --clean.",
                )
            )
        return False

    # Check for ephemeral debug breadcrumbs (@crumbs) in source files (fail-closed)
    debug_crumbs_script = os.path.join(repo_root, "tools", "core", "debug_crumbs.py")
    if os.path.isfile(debug_crumbs_script):
        try:
            hub_crumbs_path = os.path.join(_REPO_ROOT, "tools", "core", "debug_crumbs.py")
            if os.path.abspath(debug_crumbs_script) == os.path.abspath(hub_crumbs_path):
                from tools.core.debug_crumbs import process_crumbs

                _, crumbs_rc = process_crumbs(target_path=repo_root, check=True)
            else:
                res_crumbs = subprocess.run(
                    [sys.executable, debug_crumbs_script, "--check", "--json"],
                    cwd=repo_root,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=60.0,
                )
                crumbs_rc = res_crumbs.returncode
            if crumbs_rc != 0:
                print("[FAIL] Ephemeral debug breadcrumbs (@crumbs) detected in source code!")
                print("   Run 'python3 tools/core/debug_crumbs.py --strip' to clean them before committing.")
                record_gate_finding(
                    GateFindingDTO(
                        gate_key="gate_5_cleanup_blacklist",
                        rule_id="SYNAPSE010",
                        message="Ephemeral debug breadcrumbs (@crumbs) detected in source code.",
                        file_path="tools/core/debug_crumbs.py",
                        line=1,
                        level="error",
                        remediation="Run 'python3 tools/core/debug_crumbs.py --strip' before committing.",
                    )
                )
                return False
        except Exception as crumbs_err:
            print(f"[FAIL] Debug crumbs verification failed (fail-closed): {crumbs_err}")
            record_gate_finding(
                GateFindingDTO(
                    gate_key="gate_5_cleanup_blacklist",
                    rule_id="SYNAPSE010",
                    message=f"Debug crumbs check failed to execute: {crumbs_err}",
                    file_path="tools/core/debug_crumbs.py",
                    line=1,
                    level="error",
                    remediation="Ensure tools/core/debug_crumbs.py executes cleanly within timeout.",
                )
            )
            return False

    print("[PASS] Temporary file blacklist is clean.")
    return True


def clean_blacklisted_files(repo_root: str) -> int:
    """Purges all blacklisted temporary files on disk (OpenAI Codex Entropy Sweeper)."""
    removed_count = 0
    for rel_path in _find_blacklisted_files(repo_root):
        full_path = os.path.join(repo_root, rel_path.replace("/", os.sep))
        if os.path.isfile(full_path):
            try:
                os.remove(full_path)
                removed_count += 1
                print(f"   [PURGED] {rel_path}")
            except OSError:  # synapse-ignore: SWALLOWED_EXCEPTION
                pass
    return removed_count


class Gate05Blacklist(BaseGate):
    """Gate 5: Temporary Files Blacklist Sentinel."""

    gate_id = 5
    name = "Gate 5: Temporary Files Blacklist"
    key = "gate_5_cleanup_blacklist"

    def run(self, repo_root: str, mode: str = "AUTO", **kwargs: Any) -> bool:
        return gate_5_cleanup_blacklist(repo_root, mode=mode)


if __name__ == "__main__":
    import sys
    _root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    if "--clean" in sys.argv:
        count = clean_blacklisted_files(_root)
        print(f"🧹 Purged {count} temporary entropy file(s).")
        sys.exit(0)
    success = gate_5_cleanup_blacklist(_root)
    sys.exit(0 if success else 1)
