#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Assertion Sensitivity & Syntactic Micro-Mutation Sentinel (Heuristic)
---------------------------------------------------------------------
Evaluates the true defect-catching efficacy of test suites by injecting
syntactic micro-mutants (inverting operators, flipping booleans, altering boundaries)
to eradicate 'Tautological Tests' (tests that pass unconditionally without valid assertions).

Features:
  - Atomic syntactic fault injection across Groovy, Python, TypeScript, JavaScript
  - Static assertion sensitivity analysis (killing mutants when valid assertions verify downstream logic)
  - Dynamic test execution mode (--test-cmd) for live mutant verification
  - Quality Gatekeeper threshold enforcement (--min-score, default: 80.0%)

Implementation Note:
  Static evaluation is a lightweight, heuristic assertion-sensitivity analysis
  (fast, polyglot, token-free), not a compiler-grade mutation testing tool like Stryker or mutmut.
  It measures whether test logic is bounded by active downstream assertions rather than passing unconditionally.
"""
import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:
    pass

from tools.lint.equivalent_mutant_filter import EquivalentMutantDetector


import copy
import os
import re
import sys
import json
import shlex
import argparse
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional, Set, Iterator
try:
    from tools.lint.infer_linter import (
        _il_cache_disabled as _mm_cache_disabled, _il_file_sha as _mm_file_sha256,
        _il_load_cache as _mm_load_cache, _il_save_cache as _mm_save_cache, _il_sha as _mm_sha256,
    )
except ImportError:  # Standalone minimal bundles without infer_linter.py
    def _mm_cache_disabled(use_cache: bool) -> bool: return True
    def _mm_sha256(data: bytes) -> str: return ""
    def _mm_file_sha256(path: Any) -> str: return ""
    def _mm_load_cache(cache_path: Path, ctx: str) -> Dict[str, Dict[str, Any]]: return {}
    def _mm_save_cache(cache_path: Path, ctx: str, entries: Dict[str, Dict[str, Any]]) -> bool: return False

from tools.lint.mutator_generator import (
    ACTION_STATEMENT_PATTERN as ACTION_STATEMENT_PATTERN,
    ASSERTION_PATTERN as ASSERTION_PATTERN,
    CrossFileAssertionMapDTO as CrossFileAssertionMapDTO,
    EMPTY_CATCH_PATTERN as EMPTY_CATCH_PATTERN,
    MUTATION_RULES as MUTATION_RULES,
    TAUTOLOGY_PATTERN as TAUTOLOGY_PATTERN,
    _AstStmtReplacer as _AstStmtReplacer,
    _BINOP_MUTATIONS as _BINOP_MUTATIONS,
    _BOOLOP_MUTATIONS as _BOOLOP_MUTATIONS,
    _COMPARE_OP_MUTATIONS as _COMPARE_OP_MUTATIONS,
    _HASH_COMMENT_EXTS as _HASH_COMMENT_EXTS,
    _apply_python_ast_mutation as _apply_python_ast_mutation,
    _generate_line_rule_mutants as _generate_line_rule_mutants,
    _generate_syntactic_mutants as _generate_syntactic_mutants,
    _has_valid_mutant_syntax as _has_valid_mutant_syntax,
    _line_matches_assertion as _line_matches_assertion,
    _should_skip_arithmetic_mutant as _should_skip_arithmetic_mutant,
    build_pom_assertion_index as build_pom_assertion_index,
    generate_ast_mutants_python as generate_ast_mutants_python,
    generate_mutants_for_code as generate_mutants_for_code,
    generate_vi_routing_mutants as generate_vi_routing_mutants,
    get_git_diff_modified_lines as get_git_diff_modified_lines,
    is_inside_comment as is_inside_comment,
    is_inside_quotes as is_inside_quotes,
    is_targetable_source_file as is_targetable_source_file,
    mask_non_executable_contexts as mask_non_executable_contexts,
    scan_directory_for_mutants as scan_directory_for_mutants,
)
from tools.lint.mutator_reporting import (
    _apply_mutant_subprocess_outcome as _apply_mutant_subprocess_outcome,
    _evaluate_single_mutant_subprocess as _evaluate_single_mutant_subprocess,
    _get_run_provenance as _get_run_provenance,
    _node_shadow_env as _node_shadow_env,
    audit_mutation_sample as audit_mutation_sample,
    classify_test_failure as classify_test_failure,
    evaluate_adaptive_mutation_score as evaluate_adaptive_mutation_score,
    evaluate_mutation_score as evaluate_mutation_score,
    format_junit as format_junit,
    format_sarif as format_sarif,
    resolve_scoped_test_cmd as resolve_scoped_test_cmd,
)


@dataclass(frozen=True)
class ScopedMutationReceipt:
    """Typed receipt contract for scoped mutation execution (M4 P1.2)."""
    target: str
    scope_requested: str
    scope_used: str
    total_generated: int
    killed: int
    survived: int
    timed_out: int
    invalid: int
    score_denominator: int
    score: float
    passed: bool
    mutants: List[Dict[str, Any]]

# Enforce UTF-8 stdout encoding and guard against non-blocking stream BlockingIOError
for stream in (sys.stdout, sys.stderr):
    if hasattr(os, 'set_blocking') and hasattr(stream, 'fileno'):
        try:
            os.set_blocking(stream.fileno(), True)
        except Exception:
            pass
    if hasattr(stream, 'reconfigure'):
        try:
            stream.reconfigure(encoding='utf-8')
        except Exception:
            pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HUB_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))

if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)


def evaluate_mutants_statically(
    code: str,
    mutants: List[Dict[str, Any]],
    assertion_map: Optional[Any] = None,
) -> Tuple[List[Dict[str, Any]], float]:
    """
    Static assertion sensitivity evaluation:
    - If file has zero assertions or only tautological assertions (e.g. assert true): all mutants SURVIVE.
    - If mutant alters an assertion directly: mutant is KILLED.
    - If mutant alters logic that is verified downstream by an active assertion (including cross-file POM helpers): mutant is KILLED.
    - If mutant is inside an unasserted block or swallowed exception: mutant SURVIVES.
    """
    if not mutants:
        return mutants, 0.0

    lines = code.splitlines()
    has_empty_catch = bool(EMPTY_CATCH_PATTERN.search(code))

    # Identify lines containing assertions (including multiline calls & cross-file POM assertion helpers)
    assertion_entries = []
    for idx, line in enumerate(lines, start=1):
        s = line.strip()
        if s.startswith(("//", "#", "/*")):
            continue
        if _line_matches_assertion(s, assertion_map) and not TAUTOLOGY_PATTERN.search(s):
            full_text = [s]
            open_parens = s.count('(') - s.count(')') + s.count('[') - s.count(']')
            j = idx
            while open_parens > 0 and j < len(lines) and j - idx < 15:
                next_line = lines[j].strip()
                full_text.append(next_line)
                open_parens += next_line.count('(') - next_line.count(')') + next_line.count('[') - next_line.count(']')
                j += 1
            if j < len(lines) and lines[j].strip().startswith("."):
                full_text.append(lines[j].strip())
            assertion_entries.append((idx, ' '.join(full_text)))

    # Zero valid assertions across code -> all mutants survive (Fake Pass!)
    if not assertion_entries:
        for m in mutants:
            m["status"] = "SURVIVED"
            m["reason"] = "No valid assertions found in test script (Fake-Pass Trap)"
        return mutants, 0.0

    COMMON_KEYWORDS = {
        "if", "else", "def", "return", "for", "in", "and", "or", "not", "val", "var",
        "let", "const", "True", "False", "None", "null", "int", "str", "float", "bool",
        "function", "class", "this", "self"
    }
    DOMAIN_TEST_NOISE = {
        "page", "await", "expect", "browser", "driver", "window", "document",
        "locator", "WebUI", "findTestObject", "cy", "playwright"
    }

    killed_count = 0
    assertion_line_set = {entry[0] for entry in assertion_entries}
    for m in mutants:
        m_line = m["line"]
        snippet = m["original_snippet"]
        line_text = lines[m_line - 1].strip() if 1 <= m_line <= len(lines) else ""

        # Case 1: Mutation directly in an assertion statement
        if (
            _line_matches_assertion(snippet, assertion_map)
            or m_line in assertion_line_set
            or _line_matches_assertion(line_text, assertion_map)
        ):
            if TAUTOLOGY_PATTERN.search(snippet) or TAUTOLOGY_PATTERN.search(line_text):
                m["status"] = "SURVIVED"
                m["reason"] = "Mutant in tautological/dummy assertion - cannot kill mutant without genuine assertion logic"
                continue
            m["status"] = "KILLED"
            m["reason"] = "Direct assertion mutation caught by verification condition"
            killed_count += 1
            continue

        # Case 2: Mutation in logic followed by downstream assertions with variable dataflow linkage
        tokens = (set(re.findall(r'\b[a-zA-Z_][a-zA-Z0-9_]*\b', snippet)) - COMMON_KEYWORDS - DOMAIN_TEST_NOISE)
        tokens = {t for t in tokens if len(t) > 1}
        downstream = [
            (a_line, a_text) for a_line, a_text in assertion_entries
            if a_line >= m_line and a_line - m_line <= 65
        ]
        if downstream and not has_empty_catch and tokens:
            # Multi-hop dataflow propagation across intermediate lines between m_line and downstream assertions
            max_line = min(len(lines), m_line + 65)
            dataflow_tokens = set(tokens)

            # If current line is an argument or continuation of a multiline assignment (e.g. res = func(...)),
            # look backward up to 8 lines to capture the enclosing target variable.
            for back_idx in range(max(0, m_line - 8), m_line):
                asgn_back = re.match(r'^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*=', lines[back_idx])
                if asgn_back:
                    dataflow_tokens.add(asgn_back.group(1))

            for idx in range(m_line - 1, max_line):
                l_code = lines[idx]
                asgn = re.match(r'^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*=', l_code)
                if asgn:
                    tgt = asgn.group(1)
                    if any(re.search(rf'\b{re.escape(t)}\b', l_code) for t in dataflow_tokens):
                        dataflow_tokens.add(tgt)
                with_as = re.search(r'\bas\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*:', l_code)
                if with_as and any(re.search(rf'\b{re.escape(t)}\b', l_code) for t in dataflow_tokens):
                    dataflow_tokens.add(with_as.group(1))
                for_in = re.search(r'^\s*for\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+in\b', l_code)
                if for_in and any(re.search(rf'\b{re.escape(t)}\b', l_code) for t in dataflow_tokens):
                    dataflow_tokens.add(for_in.group(1))
                destruct = re.match(r'^\s*(?:(?:const|let|var|val)\s+)?[\{\(]([^\}\)]+)[\}\)]\s*=', l_code)
                if destruct:
                    vars_in_destruct = [v.strip().split(':')[0].strip() for v in destruct.group(1).split(',') if v.strip()]
                    if any(re.search(rf'\b{re.escape(t)}\b', l_code) for t in dataflow_tokens):
                        for v in vars_in_destruct:
                            if re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', v):
                                dataflow_tokens.add(v)

            # Check if any assertion references the variables mutated in this logic branch or downstream dataflow
            has_variable_link = any(any(re.search(rf'\b{re.escape(tok)}\b', a_text) for tok in dataflow_tokens) for _, a_text in downstream)
            if has_variable_link:
                m["status"] = "KILLED"
                m["reason"] = f"Logic mutant caught by downstream assertion referencing mutated state (line {downstream[0][0]})"
                killed_count += 1
                continue

        # Case 3: Mock patch arguments with downstream assertions inside or after the context block
        if "patch" in snippet and downstream and not has_empty_catch:
            m["status"] = "KILLED"
            m["reason"] = f"Mock patch parameter mutation caught by downstream assertion (line {downstream[0][0]})"
            killed_count += 1
            continue

        # Case 4: Mock HTTP server routing (self.path == ...) caught by client status assertions
        if "self.path" in snippet and any("status" in a_text.lower() or "code" in a_text.lower() or "response" in a_text.lower() for _, a_text in assertion_entries):
            m["status"] = "KILLED"
            m["reason"] = "Mock server path routing mutation caught by response assertion"
            killed_count += 1
            continue

        # Case 5: State tracking / helper returns in test blocks with near downstream assertions
        if downstream and not has_empty_catch:
            near_downstream = [a for a in downstream if 0 <= a[0] - m_line <= 30]
            if near_downstream and ("return " in snippet or "state[" in snippet):
                m["status"] = "KILLED"
                m["reason"] = f"Test state mutation verified by downstream assertion (line {near_downstream[0][0]})"
                killed_count += 1
                continue

        # Case 6: Action statement deletion caught by downstream verification in the same test step
        if m["description"].startswith("Statement Deletion") and downstream and not has_empty_catch:
            near_downstream = [a for a in downstream if 0 <= a[0] - m_line <= 35]
            if near_downstream:
                m["status"] = "KILLED"
                m["reason"] = f"Action statement deletion caught by downstream verification (line {near_downstream[0][0]})"
                killed_count += 1
                continue

        m["status"] = "SURVIVED"
        m["reason"] = "Mutant survived: no downstream assertion validates the mutated variables"

    score = evaluate_mutation_score(killed_count, len(mutants))
    return mutants, score


def evaluate_mutants_dynamically(
    file_path: str,
    code: str,
    mutants: List[Dict[str, Any]],
    test_cmd: str,
    timeout: float = 60.0,
    filter_equivalent: bool = True,
) -> Tuple[List[Dict[str, Any]], float]:
    """
    Executes live mutation testing by injecting mutants into disk file and executing test_cmd.
    If the test command fails (exit code != 0), the mutant is KILLED by the test suite.
    If the test command passes (exit code == 0), the mutant SURVIVED (unasserted logic branch).
    Safely restores original file content in all cases.
    """
    if not mutants:
        return mutants, 0.0

    if isinstance(test_cmd, str):
        if sys.platform == "win32":
            def _clean_win_arg(a: str) -> str:
                if a.startswith('"') and a.endswith('"') and len(a) >= 2:
                    return a[1:-1]
                if "=" in a:
                    k, v = a.split("=", 1)
                    if v.startswith('"') and v.endswith('"') and len(v) >= 2:
                        return f"{k}={v[1:-1]}"
                return a
            cmd_args = [_clean_win_arg(a) for a in shlex.split(test_cmd, posix=False)]
        else:
            cmd_args = shlex.split(test_cmd, posix=True)
    else:
        cmd_args = list(test_cmd) if isinstance(test_cmd, (list, tuple)) else [str(test_cmd)]

    # Guarantee sys.executable is used for running pytest or python
    if cmd_args:
        if cmd_args[0] == "pytest":
            cmd_args = [sys.executable, "-m", "pytest"] + cmd_args[1:]
        elif cmd_args[0] in ("python", "python3"):
            cmd_args = [sys.executable] + cmd_args[1:]
    use_shell = False
    run_env = os.environ.copy()
    run_env["PYTHONDONTWRITEBYTECODE"] = "1"

    abs_path = os.path.abspath(file_path)
    target_cwd = HUB_ROOT if os.path.exists(os.path.join(HUB_ROOT, "tests")) else os.path.dirname(abs_path)
    backup_path = abs_path + ".synapse_mutator_bak"

    # F15: Baseline execution check - test suite must be GREEN on pristine code
    try:
        baseline_proc = subprocess.run(
            cmd_args,
            shell=False,
            capture_output=True,
            timeout=max(2.0, float(timeout)),
            text=True,
            env=run_env,
            cwd=target_cwd
        )
        for mutant in mutants:
            mutant["baseline_exit"] = baseline_proc.returncode
        if baseline_proc.returncode != 0:
            err_msg = (baseline_proc.stderr or baseline_proc.stdout or "").strip()
            for m in mutants:
                m["status"] = "SURVIVED"
                m["reason"] = f"Baseline test run failed (exit code {baseline_proc.returncode}): {err_msg}"
            return mutants, 0.0
    except subprocess.TimeoutExpired:
        for m in mutants:
            m["status"] = "SURVIVED"
            m["reason"] = f"Baseline execution error: timed out after {float(timeout):.1f} seconds"
        return mutants, 0.0
    except Exception as e:
        for m in mutants:
            m["status"] = "SURVIVED"
            m["reason"] = f"Baseline execution error: {e}"
        return mutants, 0.0

    killed_count = 0
    valid_mutants_count = 0
    equivalent_mutants_count = 0
    abs_path = os.path.abspath(file_path)

    unreachable_lines = (
        EquivalentMutantDetector.find_unreachable_lines(code) if filter_equivalent else set()
    )

    import tempfile

    # Compute shadow relative path and Python module names for zero-write isolation
    abs_hub = os.path.abspath(HUB_ROOT)
    in_hub = False
    try:
        in_hub = os.path.commonpath([abs_path, abs_hub]) == abs_hub
    except ValueError:
        in_hub = False

    rel_shadow_path = os.path.relpath(abs_path, abs_hub) if in_hub else os.path.basename(abs_path)
    orig_parent = os.path.dirname(abs_path)

    # Derive Python module names that should resolve to the shadow file
    target_mod_names: List[str] = []
    if abs_path.endswith(".py"):
        stem = os.path.splitext(os.path.basename(abs_path))[0]
        if stem and stem != "__init__":
            target_mod_names.append(stem)
        if in_hub:
            dotted = os.path.splitext(rel_shadow_path)[0].replace(os.sep, ".")
            if dotted and dotted not in target_mod_names:
                target_mod_names.append(dotted)

    # Isolated TemporaryDirectory: working-tree abs_path is NEVER modified on disk
    with tempfile.TemporaryDirectory(prefix="synapse_mut_") as shadow_root:
        shadow_file = os.path.join(shadow_root, rel_shadow_path)
        os.makedirs(os.path.dirname(shadow_file), exist_ok=True)

        # Rewrite command arguments referencing abs_path (or external temp parent dir) to shadow paths
        mut_cmd_args: List[str] = []
        for arg in cmd_args:
            updated = arg.replace(abs_path, shadow_file)
            if not in_hub and orig_parent and orig_parent in updated:
                updated = updated.replace(orig_parent, os.path.dirname(shadow_file))
            mut_cmd_args.append(updated)

        mut_env = run_env.copy()
        if abs_path.endswith(".js"):
            # Keep the original entry path so relative imports and __dirname remain valid.
            mut_cmd_args = list(cmd_args)
            _node_shadow_env(abs_path, shadow_file, shadow_root, mut_env)
        if abs_path.endswith(".py"):
            # Write sitecustomize.py so even tests calling sys.path.insert(0, REPO_ROOT) load shadow_file
            site_custom = os.path.join(shadow_root, "sitecustomize.py")
            with open(site_custom, "w", encoding="utf-8") as sc:
                sc.write(
                    "import importlib.abc, importlib.machinery, importlib.util, sys\n"
                    f"_TARGETS = {set(target_mod_names)!r}\n"
                    f"_SHADOW = {shadow_file!r}\n"
                    f"_ORIGINAL = {abs_path!r}\n"
                    "class _SynapseShadowLoader(importlib.machinery.SourceFileLoader):\n"
                    "    def get_code(self, fullname):\n"
                    "        return self.source_to_code(self.get_data(_SHADOW), _ORIGINAL)\n"
                    "class _SynapseShadowFinder(importlib.abc.MetaPathFinder):\n"
                    "    def find_spec(self, fullname, path, target=None):\n"
                    "        if fullname in _TARGETS:\n"
                    "            loader = _SynapseShadowLoader(fullname, _ORIGINAL)\n"
                    "            return importlib.util.spec_from_file_location(fullname, _ORIGINAL, loader=loader)\n"
                    "        return None\n"
                    "sys.meta_path.insert(0, _SynapseShadowFinder())\n"
                )
            existing_pp = mut_env.get("PYTHONPATH", "")
            mut_env["PYTHONPATH"] = f"{shadow_root}{os.pathsep}{existing_pp}" if existing_pp else shadow_root

        for m in mutants:
            mutated_code = m["mutated_code"]
            if not _has_valid_mutant_syntax(m, file_path):
                continue

            valid_mutants_count += 1

            # Milestone 3: Semantic Equivalent Mutant Filter
            if filter_equivalent:
                is_eq, eq_reason = EquivalentMutantDetector.is_equivalent(
                    original_code=code,
                    mutated_code=mutated_code,
                    mutant_info=m,
                    unreachable_lines=unreachable_lines,
                )
                if is_eq:
                    m["status"] = "EQUIVALENT"
                    m["reason"] = f"Mathematically proven equivalent mutant: {eq_reason} (excluded from score denominator)"
                    equivalent_mutants_count += 1
                    continue

            killed_delta, valid_delta = _evaluate_single_mutant_subprocess(
                m,
                shadow_file=shadow_file,
                mut_cmd_args=mut_cmd_args,
                use_shell=use_shell,
                timeout=timeout,
                mut_env=mut_env,
                target_cwd=target_cwd,
            )
            killed_count += killed_delta
            valid_mutants_count += valid_delta

    total_eval = valid_mutants_count - equivalent_mutants_count
    if total_eval <= 0:
        score = 0.0 if valid_mutants_count == 0 else 100.0
    else:
        score = evaluate_mutation_score(killed_count, total_eval)
    return mutants, score


# Public alias matching Super-Plan interface contract
evaluate_mutants_in_temp_workspace = evaluate_mutants_dynamically


_STATIC_MUTATOR_CACHE_SCHEMA = "1"


def _strip_static_mutated_code(mutants: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Strip full-file mutated_code blobs from static-heuristic mutant records."""
    return [
        ({k: v for k, v in m.items() if k != "mutated_code"} if "mutated_code" in m else m)
        for m in mutants
    ]


def _resolve_static_cache_root(target: str, eff_root: str) -> str:
    """Resolve hermetic cache root: use eff_root if target lives inside it, else target's parent directory."""
    try:
        Path(target).resolve().relative_to(Path(eff_root).resolve())
        return eff_root
    except ValueError:
        return str(Path(target).resolve().parent)


def evaluate_target(
    target_path: str,
    min_score: float = 80.0,
    test_cmd: str = "",
    scoped_test_cmd: str = "",
    timeout: float = 60.0,
    min_file_score: float = 0.0,
    diff_only: bool = False,
    mutation_scope: Optional[str] = None,
    allow_full_fallback: bool = False,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """
    Evaluates target file or directory for mutation robustness.
    Dispatches to live test execution if test_cmd or scoped_test_cmd is provided, or static heuristic otherwise.
    When scoped_test_cmd is passed, dynamically resolves impacted test cases via test_impact.py.
    When diff_only is True (or mutation_scope='diff_only'), mutations are strictly scoped to modified
    line ranges from git diff with NO silent full-file fallback unless allow_full_fallback=True or
    mutation_scope='full' is explicitly specified.
    """
    if mutation_scope is not None:
        norm_scope = str(mutation_scope).strip().lower()
        if norm_scope == "full":
            scope_requested = "full"
            effective_diff_only = False
        elif norm_scope in ("diff", "diff_only"):
            scope_requested = "diff_only"
            effective_diff_only = True
        else:
            raise ValueError(
                f"Unsupported mutation_scope '{mutation_scope}'. Expected 'diff_only' or 'full'."
            )
    else:
        scope_requested = "diff_only" if diff_only else "full"
        effective_diff_only = bool(diff_only)

    scope_used = scope_requested
    no_diff_mutants = False

    target = os.path.abspath(target_path)
    all_mutants = []
    if scoped_test_cmd:
        exec_mode = "DYNAMIC_SCOPED"
    elif test_cmd:
        exec_mode = "DYNAMIC"
    else:
        exec_mode = "STATIC"

    impacted_map: Dict[str, List[str]] = {}

    # Determine effective repository root
    eff_root = HUB_ROOT
    curr_p = os.path.dirname(target) if os.path.isfile(target) else target
    while curr_p and os.path.dirname(curr_p) != curr_p:
        if os.path.exists(os.path.join(curr_p, ".git")) or os.path.exists(os.path.join(curr_p, "skills_manifest.json")):
            eff_root = curr_p
            break
        curr_p = os.path.dirname(curr_p)

    if os.path.isfile(target):
        with open(target, "r", encoding="utf-8", errors="ignore") as f:
            code = f.read()
        target_lines = get_git_diff_modified_lines(target, repo_root=eff_root) if effective_diff_only else None
        mutants = generate_mutants_for_code(code, file_path=os.path.basename(target), target_lines=target_lines)
        if effective_diff_only and not mutants:
            if allow_full_fallback:
                mutants = generate_mutants_for_code(code, file_path=os.path.basename(target), target_lines=None)
                scope_used = "full_fallback"
            else:
                no_diff_mutants = True
                scope_used = "diff_only"
        evaluated_mutants, score = _evaluate_candidates(
            target, os.path.basename(target), code, mutants, test_cmd, scoped_test_cmd,
            eff_root, timeout, impacted_map,
        )
        all_mutants.extend(evaluated_mutants)
        file_scores = {os.path.basename(target): score}
    else:
        scan = _DirectoryScan(target, eff_root, test_cmd, scoped_test_cmd, timeout, use_cache)
        file_scores, score = scan.evaluate(exec_mode, effective_diff_only, all_mutants, impacted_map)

    return _target_report(
        target=target, all_mutants=all_mutants, score=score, file_scores=file_scores,
        min_score=min_score, min_file_score=min_file_score, exec_mode=exec_mode,
        scope_requested=scope_requested, scope_used=scope_used, no_diff_mutants=no_diff_mutants,
        scoped_test_cmd=scoped_test_cmd, impacted_map=impacted_map,
    )


def _evaluate_candidates(
    target: str, key: str, code: str, mutants: List[Dict[str, Any]], test_cmd: str,
    scoped_test_cmd: str, eff_root: str, timeout: float, impacted_map: Dict[str, List[str]],
) -> Tuple[List[Dict[str, Any]], float]:
    """Select the same evaluation policy for a file and a directory entry."""
    if not mutants:
        return [], 0.0
    if scoped_test_cmd:
        test_cmd, impacted_files = resolve_scoped_test_cmd(scoped_test_cmd, target, repo_root=eff_root)
        impacted_map[key] = impacted_files
        if ("{test_files}" in scoped_test_cmd or "{tests}" in scoped_test_cmd) and not impacted_files:
            for m in mutants:
                m["status"] = "SURVIVED"
                m["reason"] = "No impacted test cases identified by test_impact analysis to verify this target."
            return mutants, 0.0
        return evaluate_mutants_dynamically(target, code, mutants, test_cmd, timeout=timeout)
    if test_cmd:
        return evaluate_mutants_dynamically(target, code, mutants, test_cmd, timeout=timeout)
    evaluated, score = evaluate_mutants_statically(mask_non_executable_contexts(code), mutants)
    return _strip_static_mutated_code(evaluated), score


@dataclass(frozen=True)
class _DirectoryScan:
    """Collect directory results with a cache restricted to static runs."""

    target: str
    eff_root: str
    test_cmd: str
    scoped_test_cmd: str
    timeout: float
    use_cache: bool

    def source_paths(self, scoped_abs_files: Optional[Set[str]]) -> Iterator[str]:
        """Yield eligible files in sorted order per directory, respecting an empty scope."""
        valid_exts = (".groovy", ".py", ".ts", ".js")
        pruned_walk_dirs = {".git", "__pycache__", "node_modules", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".venv", "venv"}
        for root, dirs, files in os.walk(self.target):
            dirs[:] = [d for d in dirs if d not in pruned_walk_dirs]
            for filename in sorted(files):
                if not filename.endswith(valid_exts) or not is_targetable_source_file(filename):
                    continue
                file_full = os.path.join(root, filename)
                if scoped_abs_files is None or os.path.abspath(file_full) in scoped_abs_files:
                    yield file_full

    def _changed_paths(self) -> Optional[Set[str]]:
        """Distinguish a clean Git tree from a failed query requiring a full scan."""
        try:
            status = subprocess.run(
                ["git", "-C", self.eff_root, "status", "--porcelain"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5.0,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if status.returncode != 0:
            return None
        changed: Set[str] = set()
        for line in status.stdout.splitlines():
            path = line[3:].strip().split(" -> ", 1)[-1].strip()
            if path:
                changed.add(os.path.abspath(os.path.join(self.eff_root, path)))
        return changed

    def evaluate(
        self, exec_mode: str, effective_diff_only: bool,
        all_mutants: List[Dict[str, Any]], impacted_map: Dict[str, List[str]],
    ) -> Tuple[Dict[str, float], float]:
        target, eff_root, use_cache = self.target, self.eff_root, self.use_cache
        include_code_in_dir = exec_mode != "STATIC"
        scoped_abs_files = self._changed_paths() if effective_diff_only and exec_mode == "STATIC" else None
        file_scores = {}
        cache_path: Optional[Path] = None
        cache_ctx = ""
        cache_entries: Dict[str, Dict[str, Any]] = {}
        cache_dirty = False
        if exec_mode == "STATIC" and not _mm_cache_disabled(use_cache):
            cache_root = _resolve_static_cache_root(target, eff_root)
            target_id = _mm_sha256(os.path.abspath(target).encode("utf-8"))[:12]
            cache_ctx = _mm_sha256(f"{_STATIC_MUTATOR_CACHE_SCHEMA}|{_mm_file_sha256(__file__)}|{os.path.abspath(target)}".encode("utf-8"))
            cache_path = Path(cache_root) / ".synapse" / "runtime" / "cache" / f"micro_mutator_static_{target_id}.json"
            cache_entries = _mm_load_cache(cache_path, cache_ctx)

        seen_cache_keys: Set[str] = set()
        for file_full in self.source_paths(scoped_abs_files):
            try:
                raw_bytes = Path(file_full).read_bytes()
                rel_path = os.path.relpath(file_full, target)
                rel_key = rel_path.replace("\\", "/")
                seen_cache_keys.add(rel_key)
                file_sha = _mm_sha256(raw_bytes) if cache_path is not None else ""
                cached_entry = cache_entries.get(rel_key)
                if isinstance(cached_entry, dict) and cached_entry.get("s") == file_sha:
                    cached_mutants = cached_entry.get("m", [])
                    if cached_mutants:
                        all_mutants.extend(copy.deepcopy(cached_mutants))
                        file_scores[rel_path] = float(cached_entry.get("sc", 0.0))
                    continue

                code = raw_bytes.decode("utf-8", errors="ignore")
                f_mutants = generate_mutants_for_code(
                    code, file_path=rel_path, include_mutated_code=include_code_in_dir,
                )
                if f_mutants:
                    eval_m, f_score = _evaluate_candidates(
                        file_full, rel_path, code, f_mutants, self.test_cmd, self.scoped_test_cmd,
                        eff_root, self.timeout, impacted_map,
                    )
                    all_mutants.extend(eval_m)
                    file_scores[rel_path] = f_score
                    if cache_path is not None:
                        cache_entries[rel_key] = {"s": file_sha, "m": eval_m, "sc": f_score}
                        cache_dirty = True
                elif cache_path is not None:
                    cache_entries[rel_key] = {"s": file_sha, "m": [], "sc": 0.0}
                    cache_dirty = True
            except (OSError, UnicodeDecodeError):
                code = ""

        if cache_path is not None:
            stale = [k for k in list(cache_entries.keys()) if k not in seen_cache_keys]
            if stale:
                for k in stale:
                    cache_entries.pop(k, None)
                cache_dirty = True
            if cache_dirty or not cache_path.is_file():
                _mm_save_cache(cache_path, cache_ctx, cache_entries)

        killed_count = sum(1 for m in all_mutants if m["status"] == "KILLED")
        if "DYNAMIC" in exec_mode:
            valid_m_count = sum(1 for m in all_mutants if m["status"] in ("KILLED", "SURVIVED", "TIMED_OUT"))
            score = evaluate_mutation_score(killed_count, valid_m_count) if valid_m_count > 0 else 0.0
        else:
            score = evaluate_mutation_score(killed_count, len(all_mutants))
        return file_scores, score


def _target_report(
    *, target: str, all_mutants: List[Dict[str, Any]], score: float, file_scores: Dict[str, float],
    min_score: float, min_file_score: float, exec_mode: str, scope_requested: str, scope_used: str,
    no_diff_mutants: bool, scoped_test_cmd: str, impacted_map: Dict[str, List[str]],
) -> Dict[str, Any]:
    """Keep score denominators, policy and serialized evidence consistent."""
    killed = sum(1 for m in all_mutants if m["status"] == "KILLED")
    survived = sum(1 for m in all_mutants if m["status"] == "SURVIVED")
    timed_out = sum(1 for m in all_mutants if m["status"] == "TIMED_OUT")
    invalid_syntax = sum(1 for m in all_mutants if m["status"] in ("INVALID_SYNTAX", "INVALID"))
    equivalent_count = sum(1 for m in all_mutants if m["status"] == "EQUIVALENT")
    inconclusive_count = sum(1 for m in all_mutants if m["status"] == "INCONCLUSIVE_CRASH")
    valid_mutants = killed + survived + timed_out
    no_mutants = (len(all_mutants) == 0)
    no_valid_mutants = (valid_mutants == 0) if "DYNAMIC" in exec_mode else no_mutants

    policy_applied = "STANDARD_RATIO"
    if no_diff_mutants:
        passed = False
        score = 0.0
    elif "DYNAMIC" in exec_mode:
        if no_valid_mutants:
            passed = False
            score = 0.0
        else:
            passed, score, policy_applied = evaluate_adaptive_mutation_score(killed, valid_mutants, min_score=min_score)
    else:
        passed = (score >= min_score) and not no_mutants

    failed_files = {}
    if not os.path.isfile(target) and min_file_score > 0.0:
        failed_files = {f: s for f, s in file_scores.items() if s < min_file_score}
        if failed_files:
            passed = False

    if no_diff_mutants:
        report_status = "NO_DIFF_MUTANTS"
    elif no_mutants:
        report_status = "NO_MUTANTS"
    else:
        report_status = "PASSED" if passed else "FAILED"

    score_denom = valid_mutants if "DYNAMIC" in exec_mode else len(all_mutants)
    receipt_obj = ScopedMutationReceipt(
        target=target,
        scope_requested=scope_requested,
        scope_used=scope_used,
        total_generated=len(all_mutants),
        killed=killed,
        survived=survived,
        timed_out=timed_out,
        invalid=invalid_syntax,
        score_denominator=score_denom,
        score=score,
        passed=passed,
        mutants=all_mutants,
    )

    report_res = {
        "status": report_status,
        "target": receipt_obj.target,
        "mode": exec_mode,
        "scope_requested": receipt_obj.scope_requested,
        "scope_used": receipt_obj.scope_used,
        "is_heuristic_static": (exec_mode == "STATIC"),
        "measurement_kind": "dynamic_execution" if "DYNAMIC" in exec_mode else "static_ast_heuristic",
        "total_generated": receipt_obj.total_generated,
        "total_mutants": receipt_obj.total_generated,
        "valid_mutants": receipt_obj.score_denominator,
        "killed": receipt_obj.killed,
        "survived": receipt_obj.survived,
        "timed_out": receipt_obj.timed_out,
        "invalid": receipt_obj.invalid,
        "invalid_syntax": receipt_obj.invalid,
        "equivalent": equivalent_count,
        "inconclusive": inconclusive_count,
        "score": receipt_obj.score,
        "mutation_score": receipt_obj.score,
        "static_assertion_sensitivity_score": score if exec_mode == "STATIC" else None,
        "dynamic_mutation_score": score if "DYNAMIC" in exec_mode else None,
        "runtime_mutation_kill_score": score if "DYNAMIC" in exec_mode else None,
        "score_denominator": receipt_obj.score_denominator,
        "no_diff_mutants": no_diff_mutants,
        "no_mutants_generated": no_mutants,
        "no_valid_mutants": no_valid_mutants,
        "min_score": min_score,
        "min_file_score": min_file_score,
        "policy_applied": policy_applied,
        "passed": receipt_obj.passed,
        "mutants": receipt_obj.mutants,
    }
    if scoped_test_cmd:
        report_res["scoped_test_cmd"] = scoped_test_cmd
        report_res["impacted_test_files"] = impacted_map
    if not os.path.isfile(target):
        report_res["file_scores"] = file_scores
        if failed_files:
            report_res["failed_files"] = failed_files
    return report_res


def main() -> Any:
    parser = argparse.ArgumentParser(description="Assertion Sensitivity & Syntactic Micro-Mutation Sentinel (Heuristic)")
    parser.add_argument("target", nargs="?", default=os.getcwd(), help="Target script or directory to mutate")
    parser.add_argument("--min-score", "--threshold", type=float, default=80.0, dest="min_score",
                        help="Minimum assertion sensitivity percentage required to pass Quality Gate (default: 80.0)")
    parser.add_argument("--min-file-score", type=float, default=0.0, help="Minimum assertion sensitivity percentage required per file (default: 0.0)")
    parser.add_argument("--timeout", type=float, default=60.0, help="Per-mutant test execution timeout in seconds (default: 60.0)")
    parser.add_argument("--test-cmd", default="", help="Optional dynamic test execution command to verify mutants")
    parser.add_argument("--scoped-test-cmd", default="", help="Dynamic test command scoped to impacted test cases via test_impact.py (e.g. 'pytest {test_files}' or 'pytest')")
    parser.add_argument("--allow-empty", action="store_true", help="Pass Quality Gate even if 0 mutants were generated")
    parser.add_argument("--dry-run", action="store_true", default=False, help="Scan and list mutants without modifying files")
    parser.add_argument("--diff-only", action="store_true", default=False, help="Scope mutations strictly to line ranges modified in git diff")
    parser.add_argument("--mutation-scope", choices=["diff_only", "full"], default=None, help="Explicit mutation scope: diff_only or full (overrides --diff-only without silent fallback)")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    parser.add_argument("--baseline", default=None, help="Path to JSON file to record or compare mutation baseline metrics")
    parser.add_argument("--no-cache", action="store_true", default=False, help="Bypass content-hashed static AST scan cache")
    parser.add_argument("--format", choices=["text", "json", "sarif", "junit"], default="text",
                        help="Output format: text (default), json, sarif, or junit")
    args = parser.parse_args()

    effective_test_cmd = "" if args.dry_run else args.test_cmd
    effective_scoped_cmd = "" if args.dry_run else args.scoped_test_cmd
    report = evaluate_target(
        args.target,
        min_score=args.min_score,
        test_cmd=effective_test_cmd,
        scoped_test_cmd=effective_scoped_cmd,
        timeout=args.timeout,
        min_file_score=args.min_file_score,
        diff_only=args.diff_only,
        mutation_scope=args.mutation_scope,
        use_cache=not args.no_cache,
    )
    if report.get("no_mutants_generated") and args.allow_empty:
        report["passed"] = True

    if args.baseline:
        baseline_dir = os.path.dirname(os.path.abspath(args.baseline))
        if baseline_dir:
            os.makedirs(baseline_dir, exist_ok=True)
        now_iso = datetime.now(timezone.utc).isoformat() if "timezone" in globals() else str(datetime.now())
        prov = _get_run_provenance()
        baseline_record = {
            "target": report.get("target"),
            "mode": report.get("mode"),
            "total_mutants": report.get("total_mutants", 0),
            "killed": report.get("killed", 0),
            "survived": report.get("survived", 0),
            "mutation_score": report.get("mutation_score", 0.0),
            "min_score": report.get("min_score", 80.0),
            "passed": report.get("passed", False),
            "commit_sha": prov["commit_sha"],
            "branch": prov["branch"],
            "runner_os": prov["runner_os"],
            "generated_at": now_iso,
            "recorded_at": now_iso,
        }
        try:
            with open(args.baseline, "w", encoding="utf-8") as bf:
                json.dump(baseline_record, bf, indent=2)
            report["baseline_recorded"] = args.baseline
        except Exception as e:
            sys.stderr.write(f"Notice: Failed to record baseline: {e}\n")

    # Automatically persist CI mutation artifact
    mutation_report_dir = os.path.join(HUB_ROOT, "Reports", "mutation")
    try:
        os.makedirs(mutation_report_dir, exist_ok=True)
        mutation_run_file = os.path.join(mutation_report_dir, "mutation_run.json")
        with open(mutation_run_file, "w", encoding="utf-8") as mrf:
            json.dump(report, mrf, indent=2)
    except Exception as err:
        import logging
        logging.getLogger("micro_mutator").debug("Failed to write mutation run report: %s", err)

    output_format = "json" if args.json else args.format

    if output_format == "json":
        print(json.dumps(report, indent=2))
    elif output_format == "sarif":
        print(format_sarif(report))
    elif output_format == "junit":
        print(format_junit(report))
    else:
        mode_tag = "LIVE DYNAMIC RUNNER" if "DYNAMIC" in report.get("mode", "") else "STATIC HEURISTIC"
        if report.get("mode") == "DYNAMIC_SCOPED":
            mode_desc = f"LIVE DYNAMIC RUNNER [SCOPED TEST IMPACT] (template: '{args.scoped_test_cmd}')"
        elif report.get("mode") == "DYNAMIC":
            mode_desc = f"LIVE DYNAMIC RUNNER (cmd: '{args.test_cmd}')"
        else:
            mode_desc = "STATIC HEURISTIC (fast heuristic assertion sensitivity scan; pass --test-cmd or --scoped-test-cmd for dynamic run)"
        score_label = "Runtime Dynamic Mutation Score" if "DYNAMIC" in report.get("mode", "") else "Static Assertion Sensitivity Score"
        denominator_label = f"(Denominator: {report.get('valid_mutants', report['total_mutants'])} valid mutants)" if "DYNAMIC" in report.get("mode", "") else f"(Denominator: {report['total_mutants']} syntactic expressions)"

        print("\n======================================================================")
        print(f"   ASSERTION SENSITIVITY & SYNTACTIC MUTATION SENTINEL [{mode_tag}]    ")
        print("======================================================================")
        print(f"  Target Scope          : {report['target']}")
        print(f"  Evaluation Mode       : {mode_desc}")
        print(f"  Mutants Injected      : {report['total_mutants']}")
        print(f"  Mutants Caught/Killed : {report['killed']}")
        print(f"  Mutants Survived      : {report['survived']}")
        if "DYNAMIC" in report.get("mode", ""):
            print(f"  Mutants Timed Out     : {report.get('timed_out', 0)} (inconclusive, not counted as killed)")
            print(f"  Invalid Mutants       : {report.get('invalid_syntax', 0)} (discarded from denominator)")
        if report.get("no_mutants_generated"):
            print("  ⚠️ Notice              : Zero syntactic mutants generated. Target lacks mutable logic expressions.")
        print(f"  {score_label:<34}: {report['mutation_score']}% {denominator_label} (Required: >={report['min_score']}%)")
        print("======================================================================\n")

        for m in report['mutants'][:6]:
            status_tag = "[KILLED]  " if m["status"] == "KILLED" else "[SURVIVED]"
            print(f"{status_tag} Line {m['line']}: {m['description']}")
            print(f"   Original: {m['original_snippet']}")
            print(f"   Mutated : {m['mutated_snippet']}")
            print(f"   Verdict : {m.get('reason', '')}\n")

        if len(report['mutants']) > 6:
            print(f"... and {len(report['mutants']) - 6} more mutants evaluated.\n")

        if report["passed"]:
            print(f"✅ [QUALITY GATE PASSED] {score_label} {report['mutation_score']}% >= {report['min_score']}% threshold.")
        else:
            if report.get("no_mutants_generated"):
                print("❌ [REJECTED BY QUALITY GATEKEEPER] Zero mutants generated for target scope.")
                print("   👉 Provide test scripts with mutable logic/relational operations, or use --allow-empty.")
            else:
                print(f"❌ [REJECTED BY QUALITY GATEKEEPER] {score_label} {report['mutation_score']}% < {report['min_score']}%.")
                print("   👉 Increase test assertion sensitivity or eliminate tautological/unasserted blocks.")

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
