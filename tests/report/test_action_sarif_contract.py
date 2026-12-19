#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/report/test_action_sarif_contract.py — 4-Scenario YAML Security & SARIF Contract Suite
for action.yml and .github/workflows/security_audit.yml (pure stdlib, zero PyYAML dependency).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ACTION_YML = REPO_ROOT / "action.yml"
SECURITY_AUDIT_YML = REPO_ROOT / ".github" / "workflows" / "security_audit.yml"

PINNED_SHA_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
USES_LINE_RE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)")
UNTRUSTED_SHELL_EXPR_RE = re.compile(
    r"\$\{\{\s*(?:github\.event\.|inputs\.|steps\.[^.]+\.outputs\.)"
)


def _read_indented_block(lines: List[str], start_idx: int, base_indent: int) -> Tuple[int, str]:
    buf: List[str] = []
    i = start_idx
    while i < len(lines):
        ln = lines[i]
        if ln.strip() == "":
            buf.append("")
            i += 1
            continue
        if len(ln) - len(ln.lstrip(" ")) <= base_indent:
            break
        buf.append(ln)
        i += 1
    return i, "\n".join(buf)


def _extract_run_blocks(text: str) -> List[Tuple[int, str]]:
    """Extracts multiline and inline `run:` blocks from a GitHub Actions YAML file."""
    lines = text.splitlines()
    blocks: List[Tuple[int, str]] = []
    i = 0
    while i < len(lines):
        m = re.match(r"^(\s*)(?:-\s+)?run:\s*(.*)$", lines[i])
        if not m:
            i += 1
            continue
        rest = m.group(2).strip()
        if rest in ("|", "|-", ">", ">-"):
            next_i, content = _read_indented_block(lines, i + 1, len(m.group(1)))
            blocks.append((i + 1, content))
            i = next_i
            continue
        blocks.append((i + 1, rest))
        i += 1
    return blocks


# ---------------------------------------------------------------------------
# 1. POSITIVE: SHA-Pinned SARIF Upload (if: always()) + PR Annotations + Outputs
# ---------------------------------------------------------------------------


def test_positive_action_yml_has_sarif_pr_annotations_and_outputs() -> None:
    text = ACTION_YML.read_text(encoding="utf-8")
    assert "11 DoD Quality Gates" in text

    for required_input in ("sarif-file:", "upload-sarif:", "sarif-category:", "pr-annotations:", "pr-comment:", "fail-on-error:", "github-token:"):
        assert required_input in text, f"Missing action.yml input: {required_input}"

    for required_output in ("sarif-file:", "report-file:", "all-passed:", "findings-count:"):
        assert required_output in text, f"Missing action.yml output: {required_output}"

    assert "github/codeql-action/upload-sarif@" in text
    assert "if: always() && inputs.upload-sarif == 'true'" in text
    assert "github_pr_annotator.py" in text
    assert "if: always() && inputs.pr-annotations != 'off'" in text

    sec_text = SECURITY_AUDIT_YML.read_text(encoding="utf-8")
    assert "--sarif-out reports/synapse_hub_security.sarif" in sec_text
    assert "github/codeql-action/upload-sarif@" in sec_text
    assert "if: always() && hashFiles('reports/synapse_hub_security.sarif') != ''" in sec_text


# ---------------------------------------------------------------------------
# 2. NEGATIVE: 40-Hex SHA Action Pinning & Zero Raw Untrusted Shell Interpolation
# ---------------------------------------------------------------------------


def test_negative_zero_unpinned_actions_and_zero_raw_shell_interpolation() -> None:
    unpinned: List[str] = []
    interpolated: List[str] = []

    for wf_path in (ACTION_YML, SECURITY_AUDIT_YML):
        text = wf_path.read_text(encoding="utf-8")
        for line_no, line in enumerate(text.splitlines(), 1):
            m = USES_LINE_RE.match(line)
            if m:
                ref = m.group(1).strip().strip("\"'")
                if not ref.startswith("./") and not PINNED_SHA_RE.fullmatch(ref):
                    unpinned.append(f"{wf_path.name}:{line_no}::{ref}")

        for start_line, run_body in _extract_run_blocks(text):
            if UNTRUSTED_SHELL_EXPR_RE.search(run_body):
                interpolated.append(f"{wf_path.name}:{start_line}")

    assert unpinned == [], f"Unpinned actions found: {unpinned}"
    assert interpolated == [], f"Raw untrusted GitHub expression in run: block: {interpolated}"


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Default Inputs Remain Backward-Compatible & Opt-Out Works
# ---------------------------------------------------------------------------


def test_boundary_action_defaults_preserve_backward_compatibility() -> None:
    text = ACTION_YML.read_text(encoding="utf-8")
    assert 'default: "target"' in text
    assert 'default: "text"' in text
    assert 'default: "workflow-commands"' in text
    assert 'default: "true"' in text
    assert 'default: "reports/synapse_quality.sarif"' in text


# ---------------------------------------------------------------------------
# 4. RESILIENCE: Gate Failure Still Uploads SARIF Before Enforcing Non-Zero Exit
# ---------------------------------------------------------------------------


def test_resilience_step_ordering_runs_annotate_and_sarif_before_final_fail() -> None:
    text = ACTION_YML.read_text(encoding="utf-8")
    idx_verify = text.index("Run Synapse Hub 11 Quality Gates & Export SARIF")
    idx_annotate = text.index("Publish PR Inline Annotations & Step Summary")
    idx_sarif = text.index("Upload SARIF to GitHub Code Scanning")
    idx_enforce = text.index("Enforce Quality Gate Verdict")
    assert idx_verify < idx_annotate < idx_sarif < idx_enforce


def test_action_yml_supports_native_js_fast_path_and_fails_closed_on_invalid_engine() -> None:
    """M3: action.yml supports engine='native-js' zero-Python SARIF fast-path while defaulting to 'python'."""
    text = ACTION_YML.read_text(encoding="utf-8")
    assert "engine:" in text
    assert "target:" in text
    assert 'default: "python"' in text
    assert 'default: "."' in text
    assert "if: inputs.engine != 'native-js'" in text
    assert 'INPUT_ENGINE: ${{ inputs.engine }}' in text
    assert 'INPUT_TARGET: ${{ inputs.target }}' in text
    assert "--engine native-js --format sarif --out" in text
    assert 'exit 2' in text
    assert "Unsupported engine" in text
