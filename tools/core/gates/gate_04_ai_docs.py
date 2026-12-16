#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Gate 4: AI Documentation & Artifact Linter.
Reconciles PROJECT_AI_GUIDE.md against physical AST to prevent hallucinated classes.
"""

from concurrent.futures import ThreadPoolExecutor
from typing import Any, List, Tuple
import os
import subprocess
import sys

from tools.core.gates.base import (
    BaseGate,
    GateFindingDTO,
    detect_repo_mode,
    record_gate_finding,
    resolve_tool_path,
    safe_print,
    set_gate_metric,
)


def _record_gate4_finding(message: str, file_path: str = "docs/reference/QUALITY_GATES.en.md", rule_id: str = "SYNAPSE012") -> None:
    """Records a normalized SARIF finding for Gate 4 documentation or schema drift."""
    record_gate_finding(
        GateFindingDTO(
            gate_key="gate_4_ai_docs_lint",
            rule_id=rule_id,
            message=message,
            file_path=file_path,
            line=1,
            level="error",
            remediation="Run lint_ai_docs.py, sync_schemas.py, and cli_schema_sentinel.py to resolve drift.",
        )
    )


def gate_4_ai_docs_lint(repo_root: str, mode: str = "AUTO") -> bool:
    """Gate 4: Reconciles PROJECT_AI_GUIDE.md against physical AST to prevent hallucinated classes."""
    print("\n[GATE 4] Running AI Documentation & Artifact Linter...")
    linter_script = resolve_tool_path(repo_root, "lint_ai_docs.py", "lint")
    if not os.path.exists(linter_script):
        print("[FAIL] lint_ai_docs.py not found in tools/!")
        _record_gate4_finding("lint_ai_docs.py not found in tools/.", "tools/lint/lint_ai_docs.py")
        set_gate_metric("gate_4", {"status": "FAIL", "reason": "missing_lint_ai_docs"})
        return False

    effective_mode = detect_repo_mode(repo_root) if mode == "AUTO" else mode
    checks: List[Tuple[str, List[str], str, str, str]] = [(
        "doc_drift",
        [sys.executable, linter_script, repo_root],
        "",
        "docs/reference/QUALITY_GATES.en.md",
        "AI documentation lint failed",
    )]
    if effective_mode == "HUB":
        schema_syncer = resolve_tool_path(repo_root, "sync_schemas.py", "hub")
        if os.path.exists(schema_syncer):
            checks.append((
                "schema_drift",
                [sys.executable, schema_syncer, "--check"],
                "[FAIL] Schema drift detected across JSON Schema, Python models, or TypeScript definitions!",
                "docs/schemas/synapse.config.schema.json",
                "Schema drift detected",
            ))
        cli_schema_sentinel = resolve_tool_path(repo_root, "cli_schema_sentinel.py", "lint")
        if os.path.exists(cli_schema_sentinel):
            checks.append((
                "cli_schema_drift",
                [sys.executable, cli_schema_sentinel, "--check"],
                "[FAIL] CLI tool argument drift detected against tools_schema.json!",
                "tools/tools_schema.json",
                "CLI schema drift detected",
            ))

    def _run_check(spec: Tuple[str, List[str], str, str, str]) -> Tuple[str, int, str, str, str, str, str]:
        reason_key, cmd_args, fail_banner, sarif_file, default_msg = spec
        try:
            proc = subprocess.run(
                cmd_args,
                cwd=repo_root,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60.0,
            )
            return reason_key, proc.returncode, proc.stdout or "", proc.stderr or "", fail_banner, sarif_file, default_msg
        except subprocess.TimeoutExpired:
            return reason_key, -1, "", f"{reason_key} timed out after 60s", fail_banner, sarif_file, f"{reason_key} timed out"

    if len(checks) == 1:
        outcomes = [_run_check(checks[0])]
    else:
        with ThreadPoolExecutor(max_workers=len(checks)) as pool:
            outcomes = list(pool.map(_run_check, checks))

    for reason_key, rc, out_s, err_s, fail_banner, sarif_file, default_msg in outcomes:
        if rc != 0:
            if fail_banner:
                print(fail_banner)
            if out_s:
                safe_print(out_s)
            if err_s:
                safe_print(err_s)
            snippet = ((out_s or err_s or default_msg).strip().splitlines() or [default_msg])[0][:240]
            _record_gate4_finding(f"{default_msg}: {snippet}", sarif_file)
            set_gate_metric("gate_4", {"status": "FAIL", "reason": reason_key})
            return False

    set_gate_metric("gate_4", {"status": "PASS"})
    print("[PASS] Zero documentation drift & Zero schema drift verified.")
    return True


class Gate04AIDocs(BaseGate):
    """Gate 4: AI Documentation & Artifact Linter."""

    gate_id = 4
    name = "Gate 4: AI Documentation Linter"
    key = "gate_4_ai_docs_lint"

    def run(self, repo_root: str, mode: str = "AUTO", **kwargs: Any) -> bool:
        return gate_4_ai_docs_lint(repo_root, mode=mode)
