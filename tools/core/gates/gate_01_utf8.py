#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Gate 1: UTF-8 No BOM & Clean Encoding Integrity Sentinel.
Verifies 100% UTF-8 encoding with zero Byte Order Mark (BOM) bytes and zero corrupted control characters.
"""

import os
from typing import Any, List

from tools.core.gates.base import (
    BaseGate,
    BOM_EXTENSIONS,
    GateFindingDTO,
    MOJIBAKE_INDICATORS,
    get_scoped_git_files,
    record_gate_finding,
)


_EXTRA_BOM_EXTENSIONS = (".js", ".jsx", ".tsx", ".sh", ".toml")
_IGNORED_REL_PATHS = {
    "tools/verify_all.py",
    "tools/core/verify_all.py",
    "tools/core/gates/base.py",
    "tests/contrib/test_tools.py",
}


def _inspect_utf8_file(
    full_path: str,
    rel_path: str,
    bom_violations: List[str],
    mojibake_violations: List[str],
) -> None:
    """Checks a single text file for UTF-8 BOM, invalid UTF-8, mojibake, and corrupted control chars."""
    try:
        with open(full_path, "rb") as fp:
            raw = fp.read()
        if raw[:3] == b"\xef\xbb\xbf":
            bom_violations.append(rel_path)
        try:
            text = raw.decode("utf-8")
            if any(ind in text for ind in MOJIBAKE_INDICATORS):
                mojibake_violations.append(rel_path)
            bad_ctrl = [c for c in text if ord(c) < 32 and c not in ("\n", "\r", "\t")]
            if bad_ctrl:
                mojibake_violations.append(
                    f"{rel_path} (Contains {len(bad_ctrl)} corrupted control char(s) e.g. {repr(bad_ctrl[0])})"
                )
        except UnicodeDecodeError:
            mojibake_violations.append(f"{rel_path} (Invalid UTF-8 decode)")
    except (OSError, PermissionError):
        return


def gate_1_bom_check(repo_root: str, mode: str = "AUTO", fast: bool = False) -> bool:
    """Gate 1: Verifies 100% UTF-8 encoding with zero Byte Order Mark (BOM) bytes and zero corrupted control characters."""
    print("\n[GATE 1] Scanning UTF-8 No BOM and Encoding Integrity across repository...")
    ignored_dirs = {
        ".git", ".gradle", "node_modules", ".venv", "venv", "allure-results", "graphify-out",
        "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache",
        "build", "dist", "claude-ecosystem-repos", "external_repos", "reference_repos",
        "teamwork", ".synapse", ".sandbox_snapshots", "agent_qa.egg-info", "synapse_hub.egg-info"
    }
    scanned_exts = BOM_EXTENSIONS + _EXTRA_BOM_EXTENSIONS
    bom_violations: List[str] = []
    mojibake_violations: List[str] = []

    files_to_check = None
    if fast:
        scoped = get_scoped_git_files(repo_root, staged_only=True)
        if scoped is not None:
            files_to_check = scoped
            if not files_to_check:
                print("[PASS] [FAST MODE] Zero staged/changed files detected. Gate 1 instant pass.")
                return True

    if files_to_check is not None:
        for rel_path in files_to_check:
            norm_rel = rel_path.replace("\\", "/")
            parts = norm_rel.split("/")
            if any(p in ignored_dirs or p.endswith(".egg-info") or p.startswith(("synapse_hub-", "synapse-hub-", ".temp-")) for p in parts[:-1]):
                continue
            filename = parts[-1]
            if norm_rel in _IGNORED_REL_PATHS or not filename.endswith(scanned_exts):
                continue
            full_path = os.path.join(repo_root, *parts)
            if os.path.isfile(full_path):
                _inspect_utf8_file(full_path, norm_rel, bom_violations, mojibake_violations)
    else:
        for root, dirs, files in os.walk(repo_root):
            dirs[:] = [d for d in dirs if d not in ignored_dirs and not d.endswith(".egg-info") and not d.startswith(("synapse_hub-", "synapse-hub-", ".temp-"))]
            for f in files:
                if not f.endswith(scanned_exts):
                    continue
                full_path = os.path.join(root, f)
                rel_path = os.path.relpath(full_path, repo_root).replace("\\", "/")
                if rel_path in _IGNORED_REL_PATHS:
                    continue
                _inspect_utf8_file(full_path, rel_path, bom_violations, mojibake_violations)

    failed = False
    if bom_violations:
        print(f"[FAIL] {len(bom_violations)} files contain UTF-8 BOM bytes:")
        for v in bom_violations:
            print(f"   - {v}")
            record_gate_finding(
                GateFindingDTO(
                    gate_key="gate_1_bom_check",
                    rule_id="SYNAPSE006",
                    message="File contains prohibited UTF-8 BOM bytes (0xEF 0xBB 0xBF).",
                    file_path=v.replace("\\", "/"),
                    line=1,
                    level="error",
                    remediation="Re-save the file as UTF-8 without BOM.",
                )
            )
        failed = True
    if mojibake_violations:
        print(f"[FAIL] {len(mojibake_violations)} files contain Mojibake / Corrupted Encoding:")
        for v in mojibake_violations:
            print(f"   - {v}")
            file_part = v.split(" (", 1)[0].replace("\\", "/")
            record_gate_finding(
                GateFindingDTO(
                    gate_key="gate_1_bom_check",
                    rule_id="SYNAPSE006",
                    message=f"Corrupted UTF-8 or mojibake encoding detected: {v}",
                    file_path=file_part,
                    line=1,
                    level="error",
                    remediation="Fix corrupted characters and enforce clean UTF-8 No BOM encoding.",
                )
            )
        failed = True

    if failed:
        return False

    if fast and files_to_check is not None:
        print(f"[PASS] [FAST MODE] 100% UTF-8 No BOM & Clean Encoding verified across {len(files_to_check)} scoped file(s).")
    else:
        print("[PASS] 100% UTF-8 No BOM & Clean Encoding verified across all source files.")
    return True


class Gate01UTF8(BaseGate):
    """Gate 1: UTF-8 No BOM & Clean Encoding Sentinel."""

    gate_id = 1
    name = "Gate 1: UTF-8 No BOM"
    key = "gate_1_bom_check"

    def run(self, repo_root: str, mode: str = "AUTO", **kwargs: Any) -> bool:
        fast = kwargs.get("fast", False)
        return gate_1_bom_check(repo_root, mode=mode, fast=fast)
