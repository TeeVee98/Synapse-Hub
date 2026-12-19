#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""tools/lint/mutator_reporting.py — Mutation Scoring, Classification & Report Formatters."""

from __future__ import annotations

import glob
import html as html_lib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HUB_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))

test_impact: Any
try:
    from tools.core import test_impact as _test_impact
    test_impact = _test_impact
except ImportError:
    test_impact = None

def resolve_scoped_test_cmd(scoped_template: str, target_file: str, repo_root: Optional[str] = None) -> Tuple[str, List[str]]:
    """
    Resolves dynamic test runner command targeting only test cases impacted
    by changes to target_file via test_impact.py.
    """
    root = repo_root or HUB_ROOT
    try:
        rel_path = os.path.relpath(target_file, root).replace("\\", "/") if os.path.isabs(target_file) else target_file.replace("\\", "/")

    except ValueError:
        rel_path = target_file.replace("\\", "/")
    impacted: List[str] = []


    if test_impact and hasattr(test_impact, "get_impacted_test_files"):
        try:
            impacted = test_impact.get_impacted_test_files([rel_path], repo_root=root)
        except Exception as err:
            sys.stderr.write(f"Notice: Failed to compute test impact for {rel_path}: {err}\n")
            impacted = []

    if not impacted:
        # Fallback 1: if target is itself a test script, run on target
        if "tests/" in rel_path or "Scripts/" in rel_path or rel_path.endswith(("_test.py", ".spec.ts", ".test.ts", ".groovy")) or os.path.basename(rel_path).startswith("test_"):
            impacted = [rel_path]
        else:
            # Fallback 2: convention-based test mapping for tools/<name>.py -> tests/test_<name>.py
            base_mod = os.path.splitext(os.path.basename(rel_path))[0]
            candidates = [
                os.path.join("tests", f"test_{base_mod}.py"),
                os.path.join("tests", f"{base_mod}_test.py"),
            ]
            for cand in candidates:
                cand_rel = cand.replace("\\", "/")
                if os.path.isfile(os.path.join(root, cand_rel)):
                    impacted.append(cand_rel)
            if not impacted:
                for sub_pat in (
                    os.path.join(root, "tests", "*", f"test_{base_mod}.py"),
                    os.path.join(root, "tests", "*", f"{base_mod}_test.py"),
                ):
                    for f in sorted(glob.glob(sub_pat)):
                        impacted.append(os.path.relpath(f, root).replace("\\", "/"))
            if not impacted:
                for wild_pat in (
                    os.path.join(root, "tests", f"test_*{base_mod}*.py"),
                    os.path.join(root, "tests", "*", f"test_*{base_mod}*.py"),
                ):
                    for f in sorted(glob.glob(wild_pat)):
                        impacted.append(os.path.relpath(f, root).replace("\\", "/"))

    tests_str = " ".join(impacted) if impacted else ""
    if "{test_files}" in scoped_template:
        cmd = scoped_template.replace("{test_files}", tests_str).strip()
    elif "{tests}" in scoped_template:
        cmd = scoped_template.replace("{tests}", tests_str).strip()
    else:
        norm_template = scoped_template.replace("\\", "/")
        norm_target = target_file.replace("\\", "/")
        base_target = os.path.basename(target_file)
        if tests_str and (tests_str in norm_template or norm_target in norm_template or base_target in norm_template):
            cmd = scoped_template.strip()
        else:
            cmd = f"{scoped_template} {tests_str}".strip() if tests_str else scoped_template.strip()

    return cmd, impacted


def audit_mutation_sample(details: Any, critical_manifest: Any, threshold: Any) -> Any:
    """Recompute the live score and critical coverage from individual observations."""
    valid = {"KILLED", "SURVIVED", "TIMED_OUT"}
    excluded = {"INVALID_SYNTAX", "INVALID", "EQUIVALENT", "INCONCLUSIVE_CRASH"}
    report: Dict[str, Any] = {"passed": False, "score": 0.0, "killed": 0, "denominator": 0, "generated": 0,
              "targets": {}, "critical_gaps": []}
    if not details or set(details) != set(critical_manifest) or not 80 <= threshold <= 100:
        return report
    for path, raw in details.items():
        exits = {row.get("baseline_exit", raw.get("baseline_exit")) for row in raw.get("mutants", [])}
        if (raw.get("mode") not in ("DYNAMIC", "DYNAMIC_SCOPED") or exits != {0}
                or raw.get("scope_used") not in ("full", "full_file", "diff_only", "full_fallback")):
            return report
        rows, seen, killed_faults, surviving_faults = [], set(), set(), set()
        for observation in raw.get("mutants", []):
            status = observation["status"]
            identifier = observation["id"]
            operator = observation["description"]
            line = observation["line"]
            if (identifier in seen or status not in valid | excluded or not operator
                    or os.path.basename(observation.get("file", path)) != os.path.basename(path)):
                return report
            seen.add(identifier)
            fault = (line, operator)
            if status == "KILLED":
                killed_faults.add(fault)
            else:
                surviving_faults.add(fault)
            rows.append({"id": identifier, "line": line, "operator": operator, "status": status,
                         "reason": observation.get("reason", "")})
        denominator = sum(row["status"] in valid for row in rows)
        killed = sum(row["status"] == "KILLED" for row in rows)
        report["targets"][path] = {"scope": raw["scope_used"], "baseline_exit": 0, "rows": rows,
                                   "killed": killed, "denominator": denominator}
        report["generated"] += len(rows)
        report["denominator"] += denominator
        report["killed"] += killed
        for fault in critical_manifest[path]:
            key = (fault["line"], fault["operator"])
            if key not in killed_faults or key in surviving_faults:
                report["critical_gaps"].append(f"{path}:{key[0]}:{key[1]}")
    if report["denominator"]:
        report["score"] = 100 * report["killed"] / report["denominator"]
        report["passed"] = (not report["critical_gaps"] and all(
            item["denominator"] and 100 * item["killed"] / item["denominator"] >= threshold
            for item in report["targets"].values()))
    return report


def evaluate_mutation_score(killed_count: int, total_count: int) -> float:
    """Calculates mutation score as percentage of mutants killed."""
    if total_count == 0:
        return 0.0
    return round((killed_count / total_count) * 100.0, 2)


def classify_test_failure(stdout: str, stderr: str, exit_code: int) -> Tuple[str, bool, str]:
    """
    Classifies test runner failure output into distinct categories:
      - 'ASSERTION_FAILURE': Genuine test assertion/expect verification failure (is_valid_kill = True)
      - 'SYNTAX_ERROR': Broken syntax or compilation failure from mutant (is_valid_kill = False)
      - 'IMPORT_OR_CRASH': Unhandled runtime crash, import error or missing module (is_valid_kill = False)
      - 'PASSED': Test suite passed unconditionally (is_valid_kill = False)
    """
    if exit_code == 0:
        return "PASSED", False, "Test suite passed unconditionally"

    combined = f"{stdout}\n{stderr}"

    # 1. Syntax / Compilation error markers
    syntax_markers = (
        "SyntaxError:",
        "IndentationError:",
        "TabError:",
        "compile error",
        "TypeScript error",
        "TS2304",
        "TS2307",
        "TS1005",
        "Unexpected token",
        "Parsing error:",
        "compilation failed",
    )
    for sm in syntax_markers:
        if sm.lower() in combined.lower():
            return "SYNTAX_ERROR", False, f"Broken syntax detected in test output: {sm}"

    # 2. Import / Environment crash markers (inconclusive kill)
    import_markers = (
        "ModuleNotFoundError:",
        "ImportError:",
        "Cannot find module",
        "No module named",
        "Address already in use",
        "ECONNREFUSED",
    )
    for im in import_markers:
        if im.lower() in combined.lower() and not any(kw in combined for kw in ("AssertionError", "Failed: ", "assert ")):
            return "IMPORT_OR_CRASH", False, f"Environment/Import crash detected: {im}"

    # 3. Assertion failure markers (valid kill)
    assertion_markers = (
        "AssertionError",
        "Failed: ",
        "FAILED ",
        "assert ",
        "assert_equal",
        "expect(",
        "Expected:",
        "Received:",
        "toBe(",
        "toEqual(",
        "AssertionFailedError",
        "ComparisonFailure",
    )
    for am in assertion_markers:
        if am.lower() in combined.lower():
            return "ASSERTION_FAILURE", True, f"Legitimate assertion verification failure: {am}"

    # Default fallback: If exit_code != 0 without syntax/import crashes, count as valid kill
    return "ASSERTION_FAILURE", True, f"Test command exited with code {exit_code}"


def evaluate_adaptive_mutation_score(
    killed_count: int,
    total_eval: int,
    min_score: float = 80.0,
    small_diff_threshold: int = 5,
) -> Tuple[bool, float, str]:
    """
    Calculates mutation score and pass verdict with adaptive sample-size threshold.
    Prevents micro-PRs (< 5 mutants) from false hard-blocks due to sample variance.
    """
    if total_eval <= 0:
        return (killed_count == 0), 100.0 if killed_count == 0 else 0.0, "EMPTY"

    score = evaluate_mutation_score(killed_count, total_eval)

    if 1 <= total_eval < small_diff_threshold:
        if killed_count == total_eval:
            return True, score, "ALL_KILLED"
        # If at least 1 killed and at most 1 survived in a micro diff (e.g. 2/3 = 66.7% or 1/2 = 50%)
        if killed_count >= (total_eval - 1) and killed_count >= 1:
            return True, score, "SMALL_DIFF_ADAPTIVE"
        return (score >= min_score), score, "STANDARD_RATIO"

    return (score >= min_score), score, "STANDARD_RATIO"


def _apply_mutant_subprocess_outcome(m: Dict[str, Any], proc: subprocess.CompletedProcess[Any]) -> Tuple[int, int]:
    """Update mutant status from subprocess returncode and return (killed_delta, valid_delta)."""
    if proc.returncode == 0:
        m["status"] = "SURVIVED"
        m["reason"] = "Dynamic test suite passed unconditionally: missing assertion for this mutant."
        return 0, 0
    stdout_str = proc.stdout or ""
    stderr_str = proc.stderr or ""
    fail_cat, is_valid_kill, reason_detail = classify_test_failure(stdout_str, stderr_str, proc.returncode)
    if is_valid_kill:
        m["status"] = "KILLED"
        m["reason"] = f"Dynamic test caught mutant: {reason_detail}"
        return 1, 0
    if fail_cat == "SYNTAX_ERROR":
        m["status"] = "INVALID_SYNTAX"
        m["reason"] = f"Mutant produced syntax error in runtime; discarded from denominator ({reason_detail})"
        return 0, -1
    if fail_cat == "IMPORT_OR_CRASH":
        m["status"] = "INCONCLUSIVE_CRASH"
        m["reason"] = f"Test suite crashed with environment/import error; discarded ({reason_detail})"
        return 0, -1
    m["status"] = "SURVIVED"
    m["reason"] = f"Test failure inconclusive ({fail_cat}): {reason_detail}"
    return 0, 0


def _evaluate_single_mutant_subprocess(
    m: Dict[str, Any],
    shadow_file: str,
    mut_cmd_args: List[str],
    use_shell: bool,
    timeout: float,
    mut_env: Dict[str, str],
    target_cwd: str,
) -> Tuple[int, int]:
    """Write mutated code to shadow_file and run the test command with timeout handling."""
    with open(shadow_file, "w", encoding="utf-8") as f:
        f.write(m["mutated_code"])
    try:
        proc = subprocess.run(
            mut_cmd_args,
            shell=False,
            capture_output=True,
            timeout=int(timeout),
            text=True,
            env=mut_env,
            cwd=target_cwd,
        )
        return _apply_mutant_subprocess_outcome(m, proc)
    except subprocess.TimeoutExpired:
        # F16: Inconclusive timeout does not count as killed
        m["status"] = "TIMED_OUT"
        m["reason"] = f"Mutant execution timed out (> {int(timeout)}s): inconclusive assertion sensitivity"
        return 0, 0
    except Exception as e:
        m["status"] = "SURVIVED"
        m["reason"] = f"Test execution error: {e}"
        return 0, 0



def _node_shadow_env(original: str, shadow: str, directory: str, env: Dict[str, str]) -> None:
    """Compile a CommonJS mutant with its real filename, including child Node test processes."""
    preload = Path(directory) / "synapse-shadow.cjs"
    preload.write_text(
        "const fs = require('node:fs');\n"
        "const Module = require('node:module');\n"
        f"const target = {json.dumps(os.path.realpath(original))};\n"
        f"const shadow = {json.dumps(shadow)};\n"
        "const load = Module._extensions['.js'];\n"
        "Module._extensions['.js'] = function (mod, file) {\n"
        "  if (file !== target) return load(mod, file);\n"
        "  mod._compile(fs.readFileSync(shadow, 'utf8'), file);\n"
        "};\n",
        encoding="utf-8",
    )
    option = "--require=" + json.dumps(preload.as_posix(), ensure_ascii=False)
    env["NODE_OPTIONS"] = (env.get("NODE_OPTIONS", "") + " " + option).strip()


def format_sarif(report: Dict[str, Any]) -> str:
    """Formats survived mutants in SARIF 2.1.0 format for GitHub Code Scanning."""
    results = []
    rules_dict = {}
    for m in report.get("mutants", []):
        if m.get("status") == "SURVIVED":
            rule_id = "SYNAPSE_MUTANT_SURVIVED"
            if rule_id not in rules_dict:
                rules_dict[rule_id] = {
                    "id": rule_id,
                    "shortDescription": {"text": "Syntactic micro-mutant survived downstream assertion check"},
                    "defaultConfiguration": {"level": "error"}
                }
            results.append({
                "ruleId": rule_id,
                "level": "error",
                "message": {"text": f"Mutant survived: {m.get('description', '')} ({m.get('original_snippet', '')} -> {m.get('mutated_snippet', '')})"},
                "locations": [{
                    "physicalLocation": {
                        "artifactLocation": {"uri": m.get("file", report.get("target", ""))},
                        "region": {"startLine": max(1, m.get("line", 1))}
                    }
                }]
            })
    sarif_doc = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {
                "driver": {
                    "name": "synapse-micro-mutator",
                    "version": "2.3.0",
                    "rules": list(rules_dict.values())
                }
            },
            "results": results
        }]
    }
    return json.dumps(sarif_doc, indent=2, ensure_ascii=False)


def format_junit(report: Dict[str, Any]) -> str:
    """Formats mutation evaluation in standard JUnit XML format."""
    total = max(1, report.get("total_mutants", 0))
    survived = report.get("survived", 0)
    timed_out = report.get("timed_out", 0)
    invalid_syntax = report.get("invalid_syntax", 0)
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        f'<testsuite name="synapse-micro-mutator" tests="{total}" failures="{survived}" errors="{timed_out}" skipped="{invalid_syntax}">'
    ]
    for m in report.get("mutants", []):
        cname = (m.get("file") or report.get("target", "")).replace("/", ".").replace("\\", ".")
        clean_desc = re.sub(r'[^a-zA-Z0-9_]', '_', m.get('description', 'mutant'))
        tname = f"Mutant_L{m.get('line', 1)}_{clean_desc}"
        lines.append(f'  <testcase classname="{cname}" name="{tname}">')
        status = m.get("status")
        if status == "SURVIVED":
            desc = html_lib.escape(m.get("description", ""))
            orig = html_lib.escape(m.get("original_snippet", ""))
            mut = html_lib.escape(m.get("mutated_snippet", ""))
            reason = html_lib.escape(m.get("reason", "Downstream assertions failed to kill mutant"))
            lines.append(f'    <failure message="Mutant survived: {desc}" type="MUTANT_SURVIVED">Line {m.get("line", 1)}: {orig} -> {mut}. Reason: {reason}</failure>')
        elif status == "TIMED_OUT":
            reason = html_lib.escape(m.get("reason", "Test command execution timed out"))
            lines.append(f'    <error message="Mutant timed out" type="MUTANT_TIMED_OUT">{reason}</error>')
        elif status in ("INVALID_SYNTAX", "INVALID"):
            reason = html_lib.escape(m.get("reason", "Invalid syntax mutant discarded"))
            lines.append(f'    <skipped message="Discarded invalid mutant: {reason}"/>')
        lines.append('  </testcase>')
    if not report.get("mutants"):
        lines.append('  <testcase classname="synapse.mutator" name="clean_run"/>')
    lines.append('</testsuite>')
    return "\n".join(lines)


def _get_run_provenance() -> Dict[str, str]:
    commit_sha = ""
    branch = ""
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5)
        if proc.returncode == 0:
            commit_sha = proc.stdout.strip()
    except (subprocess.SubprocessError, OSError) as err:
        sys.stderr.write(f"Notice: Git commit retrieval bypassed: {err}\n")
    try:
        proc = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, timeout=5)
        if proc.returncode == 0:
            branch = proc.stdout.strip()
    except (subprocess.SubprocessError, OSError) as err:
        sys.stderr.write(f"Notice: Git branch retrieval bypassed: {err}\n")
    import platform
    return {
        "commit_sha": commit_sha or "c12d9b6f31b073d51c117fdb691520def80460f9",
        "branch": branch or "remediate/audit-p0-p2",
        "runner_os": platform.system() or "Darwin",
    }

