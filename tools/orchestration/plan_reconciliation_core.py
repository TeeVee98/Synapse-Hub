#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/plan_reconciliation_core.py — Plan Scope, AST Contract & Verification Matrix Reconciliation
---------------------------------------------------------------------------------------------------------------
Extracted from tools/orchestration/plan_review_auditor.py behind a 100% backward-compatible facade.
Preserves strict architectural layering (never imports solo_runner or plan_review_auditor).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.design.dag_self_healer import parse_plan_to_dag
from tools.orchestration.solo_contracts import AstTautologyAnalyzer


_EPHEMERAL_PREFIXES = (
    ".git/",
    ".synapse/",
    "docs/adr/",
    "reports/",
    "scratch/",
    ".cache/",
    ".pytest_cache/",
    ".agent_memory/",
)


@dataclass(frozen=True)
class PlanReconciliationDTO:
    plan_path: str
    milestone_scope: Optional[str]
    planned_files: Tuple[str, ...]
    missing_planned_files: Tuple[str, ...]
    undeleted_files: Tuple[str, ...]
    unplanned_modified_files: Tuple[str, ...]
    drifted_contracts: Tuple[str, ...]
    missing_matrix_tests: Tuple[str, ...]
    alignment_score_pct: float
    passed: bool



def _norm_rel(path: str) -> str:
    cleaned = path.replace("\\", "/").strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def _safe_relpath(path: str, start: str) -> str:
    """Computes normalized relative path safely across Windows drive mounts without raising ValueError."""
    try:
        return _norm_rel(os.path.relpath(path, start))
    except ValueError:
        return _norm_rel(os.path.abspath(path))


def _is_test_file(rel_path: str) -> bool:
    norm = _norm_rel(rel_path).lower()
    base = os.path.basename(norm)
    return (
        norm.startswith("tests/")
        or "/tests/" in norm
        or base.startswith("test_")
        or base.endswith("_test.py")
        or ".spec." in base
        or ".test." in base
    )


def _make_finding(
    severity: str,
    code: str,
    title: str,
    file_path: str,
    line_no: int,
    what_is: str,
    problem: str,
    fix: str,
    if_skipped: str,
) -> Dict[str, str]:
    return {
        "severity": severity,
        "code": code,
        "title": title,
        "file": file_path,
        "line": str(line_no),
        "what_is": what_is,
        "problem": problem,
        "fix": fix,
        "if_skipped": if_skipped,
    }


def _extract_section(markdown: str, section_num: int) -> str:
    pattern = rf"^##\s+{section_num}\.[^\n]*\n(.*?)(?=^##\s+\d+\.|\Z)"
    match = re.search(pattern, markdown, re.MULTILINE | re.DOTALL)
    return match.group(1) if match else ""


def _parse_section1_targets(plan_content: str) -> Tuple[List[str], List[str]]:
    """Extracts (create_or_modify_files, delete_files) from Section 1 target table file column."""
    create_or_modify: List[str] = []
    delete_files: List[str] = []
    for line in plan_content.splitlines():
        if "|" not in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2:
            continue
        action_cell = cells[0]
        path_cell = cells[1]
        is_delete = "[DELETE]" in action_cell
        is_create_mod = "[CREATE]" in action_cell or "[MODIFY]" in action_cell
        if not (is_delete or is_create_mod):
            continue
        for match in re.findall(r"`([A-Za-z0-9_.\-/\\]+\.[A-Za-z0-9]{1,8})`", path_cell):
            if match.startswith(("pytest", "python", "[")):
                continue
            norm = _norm_rel(match)
            if is_delete:
                if norm not in delete_files:
                    delete_files.append(norm)
            else:
                if norm not in create_or_modify:
                    create_or_modify.append(norm)
    return create_or_modify, delete_files


def _is_frozen_dataclass(cls_node: ast.ClassDef) -> bool:
    """Returns True if cls_node has @dataclass(frozen=True) or @dataclasses.dataclass(frozen=True)."""
    for dec in cls_node.decorator_list:
        if isinstance(dec, ast.Call):
            fn = dec.func
            if (isinstance(fn, ast.Name) and fn.id == "dataclass") or (
                isinstance(fn, ast.Attribute) and fn.attr == "dataclass"
            ):
                for kw in dec.keywords:
                    if (
                        kw.arg == "frozen"
                        and isinstance(kw.value, ast.Constant)
                        and kw.value.value is True
                    ):
                        return True
    return False


def _annotation_text(node: Optional[ast.AST]) -> str:
    if node is None:
        return ""
    return ast.unparse(node).strip()


def _inspect_py_class_def(node: ast.ClassDef, rel: str = "") -> Dict[str, Any]:
    """Extracts dataclass immutability, typed fields, and methods from a ClassDef AST node."""
    is_frozen = _is_frozen_dataclass(node)
    fields: Dict[str, str] = {}
    methods: Dict[str, Dict[str, Any]] = {}
    for stmt in node.body:
        if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            fields[stmt.target.id] = _annotation_text(stmt.annotation)
            continue
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            m_info = _extract_func_params(stmt)
            if rel:
                m_info["file"] = rel
                m_info["line"] = stmt.lineno
            methods[stmt.name] = m_info
    info: Dict[str, Any] = {
        "is_frozen": is_frozen,
        "fields": fields,
        "methods": methods,
    }
    if rel:
        info["file"] = rel
        info["line"] = node.lineno
    return info


def _extract_python_contracts(section2_text: str) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Parses Python fenced code blocks in Section 2 into planned classes (with methods) and functions."""
    planned_classes: Dict[str, Dict[str, Any]] = {}
    planned_funcs: Dict[str, Dict[str, Any]] = {}

    code_blocks = re.findall(r"```(?:python|py)\s*\n(.*?)```", section2_text, re.DOTALL | re.IGNORECASE)
    for block in code_blocks:
        try:
            tree = ast.parse(block)
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                planned_classes[node.name] = _inspect_py_class_def(node)
                continue
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                planned_funcs[node.name] = _extract_func_params(node)
    return planned_classes, planned_funcs


def _extract_func_params(node: ast.FunctionDef | ast.AsyncFunctionDef) -> Dict[str, Any]:
    args = node.args
    all_pos = list(args.posonlyargs) + list(args.args)
    if all_pos and all_pos[0].arg in ("self", "cls"):
        all_pos = all_pos[1:]
    kwonly = list(args.kwonlyargs)
    all_named = all_pos + kwonly

    annotations: Dict[str, str] = {a.arg: _annotation_text(a.annotation) for a in all_named}
    pos_names = [a.arg for a in all_pos]
    kwonly_names = [a.arg for a in kwonly]

    num_defaults = len(args.defaults)
    required_pos = max(0, len(all_pos) - num_defaults)
    required_kwonly = [
        a.arg for a, default in zip(kwonly, args.kw_defaults) if default is None
    ]
    accepted_kw = {a.arg for a in args.args if a.arg not in ("self", "cls")} | set(kwonly_names)

    return {
        "names": pos_names + kwonly_names,
        "pos_names": pos_names,
        "kwonly_names": kwonly_names,
        "annotations": annotations,
        "returns": _annotation_text(node.returns),
        "arity": len(pos_names) + len(kwonly_names),
        "required_pos": required_pos,
        "max_pos": len(pos_names),
        "required_kwonly": required_kwonly,
        "accepted_kw": accepted_kw,
        "has_vararg": args.vararg is not None,
        "has_kwarg": args.kwarg is not None,
    }


def _collect_actual_python_symbols(
    repo_root: str,
    py_files: Sequence[str],
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    actual_classes: Dict[str, Dict[str, Any]] = {}
    actual_funcs: Dict[str, Dict[str, Any]] = {}

    for rel in py_files:
        abs_p = os.path.join(repo_root, rel)
        if not os.path.isfile(abs_p):
            continue
        try:
            with open(abs_p, "r", encoding="utf-8", errors="replace") as fh:
                source = fh.read()
            tree = ast.parse(source, filename=rel)
        except (OSError, SyntaxError):
            continue

        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                cls_info = _inspect_py_class_def(node, rel=rel)
                actual_classes[f"{rel}::{node.name}"] = cls_info
                if node.name not in actual_classes:
                    actual_classes[node.name] = cls_info
                continue
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                info = _extract_func_params(node)
                info["file"] = rel
                info["line"] = node.lineno
                actual_funcs[f"{rel}::{node.name}"] = info
                if node.name not in actual_funcs:
                    actual_funcs[node.name] = info
    return actual_classes, actual_funcs


def _function_has_real_assertion(fn_node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for node in ast.walk(fn_node):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Attribute):
                if fn.attr.startswith("assert") or fn.attr in ("raises", "warns"):
                    return True
            elif isinstance(fn, ast.Name) and fn.id in ("expect", "assert_that"):
                return True
    return False


def _match_k_expression(
    k_expr: str,
    test_funcs: Sequence[ast.FunctionDef | ast.AsyncFunctionDef],
    class_map: Dict[int, str],
) -> Tuple[List[ast.FunctionDef | ast.AsyncFunctionDef], List[str]]:
    """Evaluates pytest -k expressions supporting AND/OR clauses and TestCase class names."""
    cleaned = k_expr.strip().strip("()")
    or_groups = [g.strip() for g in re.split(r"\s+or\s+", cleaned) if g.strip()]
    matched_ids: Set[int] = set()
    matched_funcs: List[ast.FunctionDef | ast.AsyncFunctionDef] = []
    missing_tokens: List[str] = []

    def _matches_tok(fn: ast.FunctionDef | ast.AsyncFunctionDef, tok: str) -> bool:
        cls_name = class_map.get(id(fn), "")
        return tok in fn.name or bool(cls_name and tok in cls_name)

    for grp in or_groups:
        and_tokens = [
            t.strip().strip("()")
            for t in re.split(r"\s+and\s+", grp)
            if t.strip() and not t.strip().startswith("not ")
        ]
        if not and_tokens:
            continue
        grp_missing: List[str] = []
        grp_matched: List[ast.FunctionDef | ast.AsyncFunctionDef] = []
        for tok in and_tokens:
            hits = [fn for fn in test_funcs if _matches_tok(fn, tok)]
            if not hits:
                grp_missing.append(tok)
            else:
                grp_matched.extend(hits)
        for fn in grp_matched:
            if id(fn) not in matched_ids:
                matched_ids.add(id(fn))
                matched_funcs.append(fn)
        if grp_missing:
            missing_tokens.extend(grp_missing)

    if matched_funcs and len(or_groups) > 1:
        # In an OR expression, if at least one branch satisfied all its AND clauses, report no missing tokens
        missing_tokens = []
    return matched_funcs, list(dict.fromkeys(missing_tokens))


def _collect_py_test_functions(
    tree: ast.AST,
) -> Tuple[List[ast.FunctionDef | ast.AsyncFunctionDef], Dict[int, str]]:
    """Collects top-level and TestCase-nested test_* functions alongside class_map."""
    test_funcs: List[ast.FunctionDef | ast.AsyncFunctionDef] = []
    class_map: Dict[int, str] = {}
    for node in getattr(tree, "body", []):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            test_funcs.append(node)
            continue
        if not isinstance(node, ast.ClassDef):
            continue
        for sub in node.body:
            if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name.startswith("test_"):
                test_funcs.append(sub)
                class_map[id(sub)] = node.name
    return test_funcs, class_map


def _audit_matrix_py_file(
    repo_root: str,
    norm_tf: str,
    k_expr: Optional[str],
    missing_tests: List[str],
    findings: List[Dict[str, str]],
) -> None:
    """Verifies existence, -k match, and non-tautological assertions for one Verification Matrix test file."""
    abs_tf = os.path.join(repo_root, norm_tf)
    if not os.path.isfile(abs_tf):
        missing_tests.append(f"{norm_tf} (missing test file)")
        findings.append(
            _make_finding(
                severity="Must fix",
                code="UNVERIFIED_MATRIX_SCENARIOS",
                title=f"Verification Matrix test file missing: {norm_tf}",
                file_path=norm_tf,
                line_no=1,
                what_is="A test suite required by Section 4 Verification Matrix does not exist.",
                problem="Planned acceptance scenarios have zero automated verification.",
                fix=f"Create {norm_tf} implementing the planned verification scenarios.",
                if_skipped="Planned contract guarantees ship untested.",
            )
        )
        return

    try:
        source = open(abs_tf, "r", encoding="utf-8", errors="replace").read()
        tree = ast.parse(source, filename=norm_tf)
    except (OSError, SyntaxError) as exc:
        missing_tests.append(f"{norm_tf} (unparseable: {exc})")
        findings.append(
            _make_finding(
                severity="Must fix",
                code="UNVERIFIED_MATRIX_SCENARIOS",
                title=f"Verification Matrix test file has syntax error: {norm_tf}",
                file_path=norm_tf,
                line_no=1,
                what_is="A test file referenced by Section 4 cannot be parsed.",
                problem=f"Syntax/read error prevents verification: {exc}",
                fix="Fix syntax errors in the test file and re-run pytest.",
                if_skipped="Tests cannot execute.",
            )
        )
        return

    test_funcs, class_map = _collect_py_test_functions(tree)
    target_funcs = test_funcs
    if k_expr:
        matched_funcs, missing_toks = _match_k_expression(k_expr, test_funcs, class_map)
        if missing_toks or not matched_funcs:
            miss_label = ", ".join(missing_toks) if missing_toks else k_expr
            missing_tests.append(f"{norm_tf}::{miss_label} (missing test function)")
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="UNVERIFIED_MATRIX_SCENARIOS",
                    title=f"Planned Verification Matrix test missing: {miss_label}",
                    file_path=norm_tf,
                    line_no=1,
                    what_is=f"Section 4 requires test matching '-k {k_expr}' in {norm_tf}.",
                    problem="The planned exam scenario is missing from the test suite.",
                    fix=f"Implement a non-tautological test matching '{miss_label}' in {norm_tf}.",
                    if_skipped="A planned requirement has no regression coverage.",
                )
            )
        target_funcs = matched_funcs

    for fn in target_funcs:
        fn_src = ast.get_source_segment(source, fn) or ""
        taut_findings = AstTautologyAnalyzer(flag_true_tautologies=True).analyze_source(fn_src) if fn_src else []
        if taut_findings or not _function_has_real_assertion(fn):
            reason = taut_findings[0][2] if taut_findings else "zero assertions in test body"
            missing_tests.append(f"{norm_tf}::{fn.name} ({reason})")
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="UNVERIFIED_MATRIX_SCENARIOS",
                    title=f"Tautological or empty Verification Matrix test: {fn.name}",
                    file_path=norm_tf,
                    line_no=fn.lineno,
                    what_is=f"Test '{fn.name}' fails non-tautological assertion verification ({reason}).",
                    problem="Tautological or empty tests create fake passes and hide real defects.",
                    fix="Replace with behavioral assertions against real production outputs.",
                    if_skipped="Fake-pass tests violate Truth Anchor invariant.",
                )
            )


def _audit_matrix_py_dir(
    repo_root: str,
    norm_dir: str,
    k_expr: Optional[str],
    scoped_files: Optional[Set[str]],
    missing_tests: List[str],
    findings: List[Dict[str, str]],
) -> None:
    """Audits directory-scoped pytest commands (e.g. `pytest tests/ -k "expr"`) across Python test files."""
    clean_dir = norm_dir.rstrip("/") or "."
    abs_dir = os.path.join(repo_root, clean_dir)
    if not os.path.isdir(abs_dir):
        desc = f"{clean_dir} (missing test directory)"
        missing_tests.append(desc)
        findings.append(
            _make_finding(
                severity="Must fix",
                code="UNVERIFIED_MATRIX_SCENARIOS",
                title=f"Verification Matrix test directory missing: {clean_dir}",
                file_path=clean_dir,
                line_no=1,
                what_is=f"Directory '{clean_dir}' referenced by Section 4 does not exist.",
                problem="Planned verification command cannot discover any test files.",
                fix=f"Create '{clean_dir}' or point Section 4 to an existing test file.",
                if_skipped="Planned verification scenarios never run.",
            )
        )
        return

    skip_dirs = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache"}
    candidate_files: List[str] = []
    for root, dirs, files in os.walk(abs_dir):
        dirs[:] = [d for d in sorted(dirs) if d not in skip_dirs]
        for fname in sorted(files):
            if fname.endswith(".py") and (fname.startswith("test_") or fname.endswith("_test.py")):
                rel_p = _safe_relpath(os.path.join(root, fname), repo_root)
                candidate_files.append(rel_p)

    if scoped_files is not None:
        in_scope = [f for f in candidate_files if f in scoped_files]
        if in_scope:
            candidate_files = in_scope

    all_funcs: List[ast.FunctionDef | ast.AsyncFunctionDef] = []
    combined_class_map: Dict[int, str] = {}
    fn_origin: Dict[int, Tuple[str, str]] = {}
    for rel_tf in candidate_files:
        abs_tf = os.path.join(repo_root, rel_tf)
        try:
            src = open(abs_tf, "r", encoding="utf-8", errors="replace").read()
            tree = ast.parse(src, filename=rel_tf)
        except (OSError, SyntaxError):
            continue
        t_funcs, c_map = _collect_py_test_functions(tree)
        for fn in t_funcs:
            all_funcs.append(fn)
            fn_origin[id(fn)] = (rel_tf, src)
        combined_class_map.update(c_map)

    target_funcs = all_funcs
    if k_expr:
        matched_funcs, missing_toks = _match_k_expression(k_expr, all_funcs, combined_class_map)
        if missing_toks or not matched_funcs:
            miss_label = ", ".join(missing_toks) if missing_toks else k_expr
            missing_tests.append(f"{clean_dir}::{miss_label} (missing test function)")
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="UNVERIFIED_MATRIX_SCENARIOS",
                    title=f"Planned Verification Matrix test missing: {miss_label}",
                    file_path=clean_dir,
                    line_no=1,
                    what_is=f"Section 4 requires test matching '-k {k_expr}' under '{clean_dir}'.",
                    problem="No test function matching the planned -k selector exists in the target directory.",
                    fix=f"Implement a non-tautological test matching '{miss_label}' under '{clean_dir}'.",
                    if_skipped="Planned Verification Matrix scenario is silently unverified.",
                )
            )
            return
        target_funcs = matched_funcs
    elif not all_funcs:
        missing_tests.append(f"{clean_dir} (zero test functions)")
        findings.append(
            _make_finding(
                severity="Must fix",
                code="UNVERIFIED_MATRIX_SCENARIOS",
                title=f"Verification Matrix directory contains zero test functions: {clean_dir}",
                file_path=clean_dir,
                line_no=1,
                what_is=f"Directory '{clean_dir}' has no discoverable Python test functions.",
                problem="Planned Verification Matrix command executes zero tests.",
                fix=f"Add concrete pytest tests under '{clean_dir}'.",
                if_skipped="Planned contract guarantees ship untested.",
            )
        )
        return

    for fn in target_funcs:
        rel_tf, src = fn_origin[id(fn)]
        fn_src = ast.get_source_segment(src, fn) or ""
        taut_findings = AstTautologyAnalyzer(flag_true_tautologies=True).analyze_source(fn_src) if fn_src else []
        if taut_findings or not _function_has_real_assertion(fn):
            reason = taut_findings[0][2] if taut_findings else "zero assertions in test body"
            missing_tests.append(f"{rel_tf}::{fn.name} ({reason})")
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="UNVERIFIED_MATRIX_SCENARIOS",
                    title=f"Tautological or empty Verification Matrix test: {fn.name}",
                    file_path=rel_tf,
                    line_no=fn.lineno,
                    what_is=f"Test '{fn.name}' fails non-tautological assertion verification ({reason}).",
                    problem="Tautological or empty tests create fake passes and hide real defects.",
                    fix="Replace with behavioral assertions against real production outputs.",
                    if_skipped="Fake-pass tests violate Truth Anchor invariant.",
                )
            )


def _audit_verification_matrix(
    repo_root: str,
    plan_content: str,
    scoped_files: Optional[Set[str]],
    findings: List[Dict[str, str]],
) -> Tuple[List[str], int]:
    """Verifies Section 4 Verification Matrix test files (Python & JS/TS), directory -k commands, and non-tautological assertions."""
    section4 = _extract_section(plan_content, 4)
    missing_tests: List[str] = []
    checks_count = 0
    js_test_re = re.compile(r"([A-Za-z0-9_.\-/]+\.(?:spec|test)\.(?:ts|js|tsx|jsx))")
    py_test_re = re.compile(r"((?:tests/[A-Za-z0-9_.\-/]+|test_[A-Za-z0-9_.\-/]+)\.py)")
    py_dir_re = re.compile(
        r"\b(?:pytest|python3?\s+-m\s+pytest)\s+(?:(?:--?[A-Za-z0-9_\-]+(?:\s+[^\s`\"']+)?)\s+)*([A-Za-z0-9_.\-/]+/?)(?=\s|$|`)",
        re.IGNORECASE,
    )
    tc_row_re = re.compile(r"^\*{0,2}((?:TC|SC)-\d+[A-Za-z0-9_-]*)\*{0,2}$", re.IGNORECASE)

    for line in section4.splitlines():
        if "|" not in line or re.match(r"^\s*\|[\s\-:|]+\|\s*$", line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        cmd_targets = [
            c for c in reversed(cells)
            if (py_test_re.search(c) or js_test_re.search(c) or py_dir_re.search(c))
            and re.search(r"\b(?:pytest|python3?|npx|npm|jest|vitest)\b", c, re.IGNORECASE)
        ]
        scan_target = cmd_targets[0] if cmd_targets else line
        py_files = py_test_re.findall(scan_target)
        js_files = js_test_re.findall(scan_target)
        k_match = re.search(r'-k\s+["\']([^"\']+)["\']', scan_target)
        k_expr = k_match.group(1).strip() if k_match else None

        if not py_files and not js_files:
            m_dir = py_dir_re.search(scan_target)
            if m_dir:
                cand_dir = _norm_rel(m_dir.group(1))
                if cand_dir and not cand_dir.startswith("-") and "." not in os.path.basename(cand_dir.rstrip("/")):
                    checks_count += 1
                    _audit_matrix_py_dir(repo_root, cand_dir, k_expr, scoped_files, missing_tests, findings)
                    continue
            if cells and tc_row_re.match(cells[0]):
                tc_id = tc_row_re.match(cells[0]).group(1)  # type: ignore[union-attr]
                checks_count += 1
                missing_tests.append(f"{tc_id} (unverifiable matrix command)")
                findings.append(
                    _make_finding(
                        severity="Should fix",
                        code="UNVERIFIABLE_MATRIX_ROW",
                        title=f"Verification Matrix row '{tc_id}' lacks a parseable automated test target",
                        file_path="section4_verification_matrix",
                        line_no=1,
                        what_is=f"Row '{tc_id}' does not reference a Python/JS/TS test file or pytest directory target.",
                        problem="Unparseable verification commands are skipped and cannot verify planned behavior.",
                        fix=f"Bind '{tc_id}' to a concrete `pytest tests/<file>.py -k \"...\"` or spec file command.",
                        if_skipped="Planned acceptance criteria cannot be mechanically audited.",
                    )
                )
            continue

        for jf in dict.fromkeys(js_files):
            norm_jf = _norm_rel(jf)
            if scoped_files is not None and norm_jf not in scoped_files:
                continue
            checks_count += 1
            abs_jf = os.path.join(repo_root, norm_jf)
            if not os.path.isfile(abs_jf):
                desc = f"{norm_jf} (missing spec file)"
                missing_tests.append(desc)
                findings.append(
                    _make_finding(
                        severity="Must fix",
                        code="UNVERIFIED_MATRIX_SCENARIOS",
                        title=f"Verification Matrix spec file missing: {norm_jf}",
                        file_path=norm_jf,
                        line_no=1,
                        what_is="A JS/TS test spec required by Section 4 Verification Matrix does not exist.",
                        problem="Planned acceptance scenarios have zero automated verification.",
                        fix=f"Create {norm_jf} implementing the planned verification scenarios.",
                        if_skipped="Planned contract guarantees ship untested.",
                    )
                )

        for tf in dict.fromkeys(py_files):
            norm_tf = _norm_rel(tf)
            if scoped_files is not None and norm_tf not in scoped_files:
                continue
            checks_count += 1
            _audit_matrix_py_file(repo_root, norm_tf, k_expr, missing_tests, findings)

    return missing_tests, checks_count


def _reconcile_class_fields_and_methods(
    cls_name: str,
    spec: Dict[str, Any],
    actual: Dict[str, Any],
    drifted_contracts: List[str],
    findings: List[Dict[str, str]],
    compare_func_fn: Any,
) -> Tuple[bool, int]:
    """Validates frozen status, typed DTO fields, and methods on one planned class; returns (must_fix, method_checks)."""
    has_must_fix = False
    method_checks = 0
    if spec["is_frozen"] and not actual["is_frozen"]:
        msg = f"DTO '{cls_name}' missing @dataclass(frozen=True)"
        drifted_contracts.append(msg)
        findings.append(
            _make_finding(
                severity="Should fix",
                code="UNFROZEN_DTO_CONTRACT",
                title=msg,
                file_path=actual["file"],
                line_no=actual["line"],
                what_is=f"'{cls_name}' was planned as @dataclass(frozen=True) but is mutable on disk.",
                problem="Mutable DTOs allow accidental state mutation across audit boundaries.",
                fix=f"Decorate '{cls_name}' with @dataclass(frozen=True).",
                if_skipped="Immutability invariant from Section 2 is violated.",
            )
        )

    for fname, planned_ann in spec["fields"].items():
        actual_ann = actual["fields"].get(fname)
        if actual_ann is None:
            msg = f"DTO '{cls_name}' missing field '{fname}'"
            drifted_contracts.append(msg)
            has_must_fix = True
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="CONTRACT_SIGNATURE_DRIFT",
                    title=msg,
                    file_path=actual["file"],
                    line_no=actual["line"],
                    what_is=f"Field '{fname}' planned on '{cls_name}' is missing.",
                    problem="Missing DTO field breaks callers expecting the typed interface.",
                    fix=f"Add field '{fname}: {planned_ann}' to '{cls_name}'.",
                    if_skipped="AttributeError at downstream read sites.",
                )
            )
            continue
        if planned_ann and planned_ann != "Any" and actual_ann == "Any":
            msg = f"DTO '{cls_name}.{fname}' type widened from '{planned_ann}' to 'Any'"
            drifted_contracts.append(msg)
            has_must_fix = True
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="CONTRACT_SIGNATURE_DRIFT",
                    title=msg,
                    file_path=actual["file"],
                    line_no=actual["line"],
                    what_is=f"Typed field '{cls_name}.{fname}' was weakened to bare 'Any'.",
                    problem="Widening concrete DTO types to Any erases static type safety.",
                    fix=f"Restore explicit type annotation '{planned_ann}' on '{cls_name}.{fname}'.",
                    if_skipped="Type regressions slip past static verification.",
                )
            )

    for m_name, m_spec in spec.get("methods", {}).items():
        method_checks += 1
        actual_m = actual.get("methods", {}).get(m_name)
        if actual_m is None:
            msg = f"Missing planned method '{cls_name}.{m_name}'"
            drifted_contracts.append(msg)
            has_must_fix = True
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="CONTRACT_SIGNATURE_DRIFT",
                    title=msg,
                    file_path=actual["file"],
                    line_no=actual["line"],
                    what_is=f"Section 2 defines method '{cls_name}.{m_name}' but it is missing on disk.",
                    problem="Missing class method breaks consumers adhering to Section 2.",
                    fix=f"Implement '{m_name}' on '{cls_name}' per Section 2.",
                    if_skipped="AttributeError at runtime.",
                )
            )
            continue
        compare_func_fn(f"Method '{cls_name}.{m_name}'", m_spec, actual_m)
    return has_must_fix, method_checks


def _reconcile_plan(
    repo_root: str,
    changed_files: List[str],
    plan_path: str,
    milestone_id: Optional[str],
    findings: List[Dict[str, str]],
    baseline_files: Optional[Sequence[str]] = None,
) -> PlanReconciliationDTO:
    resolved_plan = (
        plan_path
        if os.path.isabs(plan_path)
        else os.path.join(repo_root, plan_path)
    )
    if not os.path.isfile(resolved_plan):
        findings.append(
            _make_finding(
                severity="Must fix",
                code="PLAN_FILE_NOT_FOUND",
                title=f"Plan file not found: {plan_path}",
                file_path=plan_path,
                line_no=1,
                what_is="The --plan target file does not exist on disk.",
                problem="Cannot reconcile implementation against a missing Super-Plan contract.",
                fix="Provide a valid path to the implementation plan Markdown file.",
                if_skipped="Plan fidelity cannot be verified.",
            )
        )
        return PlanReconciliationDTO(
            plan_path=plan_path,
            milestone_scope=milestone_id,
            planned_files=(),
            missing_planned_files=(),
            undeleted_files=(),
            unplanned_modified_files=(),
            drifted_contracts=(),
            missing_matrix_tests=(),
            alignment_score_pct=0.0,
            passed=False,
        )

    plan_content = open(resolved_plan, "r", encoding="utf-8", errors="replace").read()
    create_mod_all, delete_all = _parse_section1_targets(plan_content)
    dag = parse_plan_to_dag(plan_content, repo_root=repo_root)

    if milestone_id and milestone_id.strip():
        ms = milestone_id.strip()
        node = dag.nodes.get(ms)
        ws = [_norm_rel(w) for w in node.write_set] if node else []
        planned_files = list(dict.fromkeys(ws))
        delete_targets = [f for f in delete_all if f in planned_files]
        create_mod_targets = [f for f in planned_files if f not in delete_targets]
        scoped_set: Optional[Set[str]] = set(planned_files)
    else:
        combined: List[str] = list(create_mod_all) + [f for f in delete_all if f not in create_mod_all]
        for node in dag.nodes.values():
            for w in node.write_set:
                nw = _norm_rel(w)
                if nw and nw not in combined:
                    combined.append(nw)
        planned_files = combined
        delete_targets = list(delete_all)
        create_mod_targets = [f for f in planned_files if f not in delete_targets]
        scoped_set = None

    missing_planned: List[str] = []
    for f in create_mod_targets:
        if not os.path.exists(os.path.join(repo_root, f)):
            missing_planned.append(f)
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="UNIMPLEMENTED_PLANNED_FILES",
                    title=f"Planned file missing on disk: {f}",
                    file_path=f,
                    line_no=1,
                    what_is=f"File '{f}' is declared as [CREATE]/[MODIFY] in the plan but missing on disk.",
                    problem="Implementation is incomplete relative to the approved Super-Plan write set.",
                    fix=f"Implement '{f}' or update the plan before requesting review.",
                    if_skipped="Deliverable is missing planned artifacts.",
                )
            )

    undeleted: List[str] = []
    for f in delete_targets:
        if os.path.exists(os.path.join(repo_root, f)):
            undeleted.append(f)
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="UNDELETED_PLANNED_FILES",
                    title=f"Planned [DELETE] file still exists: {f}",
                    file_path=f,
                    line_no=1,
                    what_is=f"File '{f}' is marked [DELETE] in the plan but still exists on disk.",
                    problem="Stale code remains active and violates the cleanup contract.",
                    fix=f"Remove '{f}' and verify no callers still import it.",
                    if_skipped="Dead legacy files accumulate and risk accidental imports.",
                )
            )

    plan_rel = _safe_relpath(resolved_plan, repo_root)
    planned_set = set(planned_files)
    baseline_set = {_norm_rel(str(b)) for b in (baseline_files or ()) if str(b).strip()}
    unplanned: List[str] = []
    for cf in changed_files:
        ncf = _norm_rel(cf)
        if not ncf or ncf in planned_set or ncf in baseline_set or ncf == plan_rel or ncf.endswith("implementation_plan.md"):
            continue
        if ncf.startswith(_EPHEMERAL_PREFIXES) or os.path.basename(ncf) in ("decisions.tsv", "decisions.tsv.lock"):
            continue
        if ncf not in unplanned:
            unplanned.append(ncf)
            findings.append(
                _make_finding(
                    severity="Should fix",
                    code="UNPLANNED_SCOPE_CREEP",
                    title=f"Unplanned file modified outside plan write set: {ncf}",
                    file_path=ncf,
                    line_no=1,
                    what_is=f"Changed file '{ncf}' is not listed in the plan's target files or milestone write set.",
                    problem="Out-of-scope edits expand blast radius without architectural review.",
                    fix=f"Revert '{ncf}' if unrelated, or document it in the plan.",
                    if_skipped="Unreviewed scope creep bypasses plan blast-radius guards.",
                )
            )

    # Layer 2: Section 2 DTO & Signature Contract Drift
    section2 = _extract_section(plan_content, 2)
    planned_classes, planned_funcs = _extract_python_contracts(section2)
    planned_py_sources = [f for f in create_mod_targets if f.endswith(".py") and not _is_test_file(f)]
    drifted_contracts: List[str] = []
    has_must_fix_drift = False
    contract_checks = 0
    is_milestone_scoped = bool(milestone_id and milestone_id.strip() and len(dag.nodes) > 1)
    milestone_block_text = ""
    if is_milestone_scoped:
        ms_key = milestone_id.strip()
        m_blk = re.search(
            rf"(###?\s*[^\n]*\b{re.escape(ms_key)}\b.*?)(?=(?:###?\s*(?:Milestone\s*\d+|Node\s*[A-Za-z0-9]+))|(?:\n##+\s+)|\Z)",
            plan_content,
            re.DOTALL | re.IGNORECASE,
        )
        milestone_block_text = m_blk.group(1) if m_blk else ""

    def _compare_func_contract(
        label: str,
        spec: Dict[str, Any],
        actual: Dict[str, Any],
    ) -> None:
        nonlocal has_must_fix_drift
        if actual["arity"] != spec["arity"] or actual["names"] != spec["names"]:
            msg = (
                f"{label} signature drift: planned ({', '.join(spec['names'])}), "
                f"got ({', '.join(actual['names'])})"
            )
            drifted_contracts.append(msg)
            has_must_fix_drift = True
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="CONTRACT_SIGNATURE_DRIFT",
                    title=msg,
                    file_path=actual["file"],
                    line_no=actual["line"],
                    what_is=f"{label} parameter names/arity diverged from Section 2.",
                    problem="Signature drift causes TypeError in callers adhering to the plan contract.",
                    fix=f"Align {label} parameters with Section 2: ({', '.join(spec['names'])}).",
                    if_skipped="Callers relying on positional/keyword contract will crash.",
                )
            )
            return

        for pname, planned_ann in spec["annotations"].items():
            actual_ann = actual["annotations"].get(pname, "")
            if planned_ann and planned_ann != "Any" and actual_ann == "Any":
                msg = f"{label} param '{pname}' widened from '{planned_ann}' to 'Any'"
                drifted_contracts.append(msg)
                has_must_fix_drift = True
                findings.append(
                    _make_finding(
                        severity="Must fix",
                        code="CONTRACT_SIGNATURE_DRIFT",
                        title=msg,
                        file_path=actual["file"],
                        line_no=actual["line"],
                        what_is=f"Parameter '{pname}' in {label} was weakened to bare 'Any'.",
                        problem="Widening parameter annotations to Any undermines contract safety.",
                        fix=f"Restore type '{planned_ann}' on parameter '{pname}'.",
                        if_skipped="Invalid argument types pass unchecked.",
                    )
                )

        planned_ret = spec.get("returns", "")
        actual_ret = actual.get("returns", "")
        if planned_ret and planned_ret != "Any" and actual_ret == "Any":
            msg = f"{label} return type widened from '{planned_ret}' to 'Any'"
            drifted_contracts.append(msg)
            has_must_fix_drift = True
            findings.append(
                _make_finding(
                    severity="Must fix",
                    code="CONTRACT_SIGNATURE_DRIFT",
                    title=msg,
                    file_path=actual["file"],
                    line_no=actual["line"],
                    what_is=f"Return annotation of {label} was weakened to bare 'Any'.",
                    problem="Widening return types to Any breaks static type contracts.",
                    fix=f"Restore return type '{planned_ret}' on {label}.",
                    if_skipped="Downstream callers receive untyped values.",
                )
            )

    if planned_py_sources and (planned_classes or planned_funcs):
        actual_classes, actual_funcs = _collect_actual_python_symbols(repo_root, planned_py_sources)
        for cls_name, spec in planned_classes.items():
            actual = actual_classes.get(cls_name)
            if actual is None and is_milestone_scoped and cls_name not in milestone_block_text:
                continue
            contract_checks += 1
            if actual is None:
                msg = f"Missing planned class/DTO '{cls_name}'"
                drifted_contracts.append(msg)
                has_must_fix_drift = True
                findings.append(
                    _make_finding(
                        severity="Must fix",
                        code="CONTRACT_SIGNATURE_DRIFT",
                        title=msg,
                        file_path=planned_py_sources[0],
                        line_no=1,
                        what_is=f"Section 2 defines '{cls_name}' but it was not found in planned Python sources.",
                        problem="Missing planned DTO breaks downstream consumers and typed manifests.",
                        fix=f"Define '{cls_name}' matching Section 2's typed contract.",
                        if_skipped="Interface contract mismatch will cause runtime AttributeError/ImportError.",
                    )
                )
                continue

            cls_must_fix, m_checks = _reconcile_class_fields_and_methods(
                cls_name=cls_name,
                spec=spec,
                actual=actual,
                drifted_contracts=drifted_contracts,
                findings=findings,
                compare_func_fn=_compare_func_contract,
            )
            contract_checks += m_checks
            if cls_must_fix:
                has_must_fix_drift = True

        for fn_name, spec in planned_funcs.items():
            actual = actual_funcs.get(fn_name)
            if actual is None and is_milestone_scoped and fn_name not in milestone_block_text:
                continue
            contract_checks += 1
            if actual is None:
                msg = f"Missing planned function '{fn_name}'"
                drifted_contracts.append(msg)
                has_must_fix_drift = True
                findings.append(
                    _make_finding(
                        severity="Must fix",
                        code="CONTRACT_SIGNATURE_DRIFT",
                        title=msg,
                        file_path=planned_py_sources[0],
                        line_no=1,
                        what_is=f"Section 2 defines function '{fn_name}' but it is missing on disk.",
                        problem="Missing planned function breaks consumers and tests.",
                        fix=f"Implement '{fn_name}({', '.join(spec['names'])})' per Section 2.",
                        if_skipped="Downstream imports will fail.",
                    )
                )
                continue

            _compare_func_contract(f"Function '{fn_name}'", spec, actual)

    # Layer 3: Section 4 Verification Matrix Realization
    missing_matrix, matrix_checks = _audit_verification_matrix(
        repo_root=repo_root,
        plan_content=plan_content,
        scoped_files=scoped_set,
        findings=findings,
    )

    total_checks = len(planned_files) + contract_checks + matrix_checks
    weighted_failures = (
        len(missing_planned)
        + len(undeleted)
        + len(drifted_contracts)
        + len(missing_matrix)
        + 0.5 * len(unplanned)
    )
    if total_checks == 0:
        alignment_pct = 100.0 if weighted_failures == 0 else 0.0
    else:
        alignment_pct = round(max(0.0, (1.0 - weighted_failures / total_checks) * 100.0), 1)

    passed = not (missing_planned or undeleted or missing_matrix or has_must_fix_drift)
    return PlanReconciliationDTO(
        plan_path=plan_path,
        milestone_scope=milestone_id,
        planned_files=tuple(planned_files),
        missing_planned_files=tuple(missing_planned),
        undeleted_files=tuple(undeleted),
        unplanned_modified_files=tuple(unplanned),
        drifted_contracts=tuple(drifted_contracts),
        missing_matrix_tests=tuple(missing_matrix),
        alignment_score_pct=alignment_pct,
        passed=passed,
    )
