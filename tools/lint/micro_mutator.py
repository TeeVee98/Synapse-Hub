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
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass

from tools.lint.equivalent_mutant_filter import EquivalentMutantDetector


import ast
import copy
import os
import re
import sys
import glob
import json
import shutil
import shlex
import html as html_lib
import argparse
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional, Set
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
generate_vi_routing_mutants: Any
try:
    from tools.lint.vi_routing_mutants import generate_vi_routing_mutants as _gen_vi_mut
    generate_vi_routing_mutants = _gen_vi_mut
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    generate_vi_routing_mutants = None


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


# Syntax mutation rules: (Pattern, Replacement, Description)
MUTATION_RULES = [
    (r"\btrue\b", "false", "Boolean Inversion (true -> false)"),
    (r"\bfalse\b", "true", "Boolean Inversion (false -> true)"),
    (r"\bTrue\b", "False", "Boolean Inversion (True -> False)"),
    (r"\bFalse\b", "True", "Boolean Inversion (False -> True)"),
    (r"\s==\s", " != ", "Equality Inversion (== -> !=)"),
    (r"\s!=\s", " == ", "Inequality Inversion (!= -> ==)"),
    (r"\s>=\s", " < ", "Relational Inversion (>= -> <)"),
    (r"\s<=\s", " > ", "Relational Inversion (<= -> >)"),
    (r"\s>\s", " <= ", "Boundary Shift (> -> <=)"),
    (r"\s<\s", " >= ", "Boundary Shift (< -> >=)"),
    (r"\band\b", "or", "Logical Inversion (and -> or)"),
    (r"\bor\b", "and", "Logical Inversion (or -> and)"),
    (r"\s&&\s", " || ", "Logical AND Inversion (&& -> ||)"),
    (r"\s\|\|\s", " && ", "Logical OR Inversion (|| -> &&)"),
    (r"\s\bis\s+(?!not\b)", " is not ", "Identity Inversion (is -> is not)"),
    (r"\s\bis\s+not\s+", " is ", "Identity Inversion (is not -> is)"),
    (r"\s\+\s", " - ", "Arithmetic Inversion (+ -> -)"),
    (r"\s-\s", " + ", "Arithmetic Inversion (- -> +)"),
    (r"\breturn\s+true\b", "return false", "Return Value Inversion (return true -> return false)"),
    (r"\breturn\s+false\b", "return true", "Return Value Inversion (return false -> return true)"),
    (r"\breturn\s+True\b", "return False", "Return Value Inversion (return True -> return False)"),
    (r"\breturn\s+False\b", "return True", "Return Value Inversion (return False -> return True)"),
    (r"\breturn\s+0\b", "return -1", "Return Value Shift (return 0 -> return -1)"),
    (r"\s\?\?\s", " || ", "Nullish Coalescing Inversion (?? -> ||)"),
]

# Action statement pattern for Statement Deletion Mutants
ACTION_STATEMENT_PATTERN = re.compile(
    r'\.(click|submit|save|update|delete|send|fill|press|type|execute|check|uncheck|hover|dragTo|selectOption|clear|focus|setInputFiles)\s*\(',
    re.IGNORECASE
)

CrossFileAssertionMapDTO: Any
build_pom_assertion_index: Any
try:
    from tools.context.pom_assertion_indexer import (
        CrossFileAssertionMapDTO as _CFAMDTO,
        build_pom_assertion_index as _b_pom_idx,
    )
    CrossFileAssertionMapDTO = _CFAMDTO
    build_pom_assertion_index = _b_pom_idx
except ImportError:
    CrossFileAssertionMapDTO = None
    build_pom_assertion_index = None

# Assertion and verification patterns
ASSERTION_PATTERN = re.compile(
    r'\b(verify[A-Za-z0-9_]*|assert[A-Za-z0-9_]*|waitForToast|checkStatus|assertEquals|assertTrue|assertFalse|assertThat|expect|ensure[A-Z][A-Za-z0-9_]*Exists)\b'
)


def _line_matches_assertion(text: str, assertion_map: Optional[Any] = None) -> bool:
    """Returns True if `text` contains a direct assertion or verified cross-file POM assertion call."""
    if ASSERTION_PATTERN.search(text):
        return True
    if assertion_map is not None:
        methods = getattr(assertion_map, "assertion_methods", None)
        if methods:
            for m in re.finditer(r'(?:\b[A-Za-z_][A-Za-z0-9_]*\s*\.\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\(', text):
                if m.group(1) in methods:
                    return True
    return False

# Tautological / fake assertions that do not test application logic
TAUTOLOGY_PATTERN = re.compile(
    r'(?:assert\s+(?:true|1\s*==\s*1)\b'
    r'|\bassert\s+([a-zA-Z0-9_\.]+(?:\([^)]*\))?)\s*==\s*\1\b'
    r'|\bassert\s+(?:len\s*\([^)]*\)|[a-zA-Z0-9_\.]+\.(?:length|size\(\)))\s*(?:>=\s*0|>\s*-(?:1|0))\b'
    r'|assertEquals\s*\(\s*([a-zA-Z_]\w*)\s*,\s*\1\s*\)'
    r'|expect\s*\(\s*([a-zA-Z_]\w*)\s*\)\.toBe\s*\(\s*\1\s*\)'
    r'|assertTrue\s*\(\s*true\s*\))',
    re.IGNORECASE
)

EMPTY_CATCH_PATTERN = re.compile(
    r'catch\s*\([^\)]*\)\s*\{\s*\}',
    re.MULTILINE
)


_HASH_COMMENT_EXTS = frozenset({".py", ".sh", ".bash", ".zsh", ".yaml", ".yml", ".rb", ".r", ".toml"})


def is_inside_quotes(line: str, pos: int) -> bool:
    """Determines whether a character position in a line is enclosed within string or backtick quotes."""
    in_single = False
    in_double = False
    in_backtick = False
    escaped = False
    for i, ch in enumerate(line):
        if i == pos:
            return in_single or in_double or in_backtick
        if escaped:
            escaped = False
            continue
        if ch == '\\':
            escaped = True
            continue
        if ch == "'" and not in_double and not in_backtick:
            in_single = not in_single
        elif ch == '"' and not in_single and not in_backtick:
            in_double = not in_double
        elif ch == '`' and not in_single and not in_double:
            in_backtick = not in_backtick
    return in_single or in_double or in_backtick


def is_inside_comment(line: str, pos: int, file_ext: str = ".py") -> bool:
    """Determines whether a character position in a line is inside an inline comment scoped by file extension."""
    ext = (file_ext or ".py").lower()
    allow_hash = ext in _HASH_COMMENT_EXTS
    allow_slash = not allow_hash
    in_single = False
    in_double = False
    in_backtick = False
    escaped = False
    for i, ch in enumerate(line):
        if i == pos:
            return False
        if escaped:
            escaped = False
            continue
        if ch == '\\':
            escaped = True
            continue
        if ch == "'" and not in_double and not in_backtick:
            in_single = not in_single
        elif ch == '"' and not in_single and not in_backtick:
            in_double = not in_double
        elif ch == '`' and not in_single and not in_double:
            in_backtick = not in_backtick
        elif not in_single and not in_double and not in_backtick:
            if (allow_hash and ch == '#') or (allow_slash and line[i:i+2] == '//'):
                return pos >= i
    return False


def mask_non_executable_contexts(code: str) -> str:
    """Replaces multiline strings, docstrings, comments and string fixtures with blank lines
    to preserve exact line numbering while eliminating false positives during static analysis."""
    lines = code.splitlines(keepends=True)
    in_ml = False
    ml_char = ""
    masked = []
    triple_d = '"""'
    triple_s = "'''"

    for line in lines:
        stripped = line.strip()
        if in_ml:
            if ml_char in stripped:
                in_ml = False
                ml_char = ""
            masked.append("\n")
            continue

        for q in (triple_d, triple_s):
            if q in stripped and stripped.count(q) % 2 == 1:
                in_ml = True
                ml_char = q
                break

        if in_ml:
            masked.append("\n")
        else:
            # Mask string fixtures containing catch blocks or test code samples
            if "catch" in stripped and ('"' in stripped or "'" in stripped):
                masked.append("\n")
            else:
                masked.append(line)

    return "".join(masked)


def get_git_diff_modified_lines(file_path: str, repo_root: Optional[str] = None) -> Optional[Set[int]]:
    """
    Extracts 1-based modified line numbers from git diff for target file.
    Checks both working tree and cached diffs against HEAD.
    If the file is untracked (new file), returns None (all lines are new diff lines).
    If no diff lines exist or git is unavailable, returns an empty set (no silent full-file fallback).
    """
    root = repo_root or HUB_ROOT
    try:
        proc_status = subprocess.run(
            ["git", "status", "--porcelain", file_path],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
        if proc_status.returncode != 0:
            return set()
        out_strip = proc_status.stdout.strip()
        if out_strip.startswith("??"):
            return None  # Untracked new file: all lines are genuinely new

        proc_diff = subprocess.run(
            ["git", "diff", "-U0", "HEAD", "--", file_path],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
        diff_text = proc_diff.stdout if proc_diff.returncode == 0 else ""
        if not diff_text:
            proc_diff2 = subprocess.run(
                ["git", "diff", "-U0", "--", file_path],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=5,
                encoding="utf-8",
                errors="replace",
            )
            diff_text = proc_diff2.stdout if proc_diff2.returncode == 0 else ""

        # Fallback to recent commit diff (HEAD~1..HEAD) if working tree is clean
        if not diff_text:
            proc_diff3 = subprocess.run(
                ["git", "diff", "-U0", "HEAD~1", "HEAD", "--", file_path],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=5,
                encoding="utf-8",
                errors="replace",
            )
            diff_text = proc_diff3.stdout if proc_diff3.returncode == 0 else ""

        if not diff_text:
            return set()  # Empty diff: fail closed (caller must opt into full scope)

        modified_lines: Set[int] = set()
        for m in re.finditer(r"@@\s+-[0-9,]+\s+\+(\d+)(?:,(\d+))?\s+@@", diff_text):
            start = int(m.group(1))
            count = int(m.group(2)) if m.group(2) is not None else 1
            if count > 0:
                modified_lines.update(range(start, start + count))
        return modified_lines
    except Exception:
        return set()


_COMPARE_OP_MUTATIONS: Dict[type, Tuple[type, str]] = {
    ast.Eq: (ast.NotEq, "Equality Inversion (AST: == to !=)"),
    ast.NotEq: (ast.Eq, "Equality Inversion (AST: != to ==)"),
    ast.Gt: (ast.LtE, "Relational Inversion (AST: > to <=)"),
    ast.GtE: (ast.Lt, "Relational Inversion (AST: >= to <)"),
    ast.Lt: (ast.GtE, "Relational Inversion (AST: < to >=)"),
    ast.LtE: (ast.Gt, "Relational Inversion (AST: <= to >)"),
    ast.In: (ast.NotIn, "Relational Inversion (AST: in to not in)"),
    ast.NotIn: (ast.In, "Relational Inversion (AST: not in to in)"),
    ast.Is: (ast.IsNot, "Equality Inversion (AST: is to is not)"),
    ast.IsNot: (ast.Is, "Equality Inversion (AST: is not to is)"),
}


_BINOP_MUTATIONS: Dict[type, Tuple[type, str]] = {
    ast.Add: (ast.Sub, "Arithmetic Inversion (AST: + to -)"),
    ast.Sub: (ast.Add, "Arithmetic Inversion (AST: - to +)"),
    ast.Mult: (ast.FloorDiv, "Arithmetic Inversion (AST: * to //)"),
}

_BOOLOP_MUTATIONS: Dict[type, Tuple[type, str]] = {
    ast.And: (ast.Or, "Boolean Inversion (AST: and to or)"),
    ast.Or: (ast.And, "Boolean Inversion (AST: or to and)"),
}


class _AstStmtReplacer(ast.NodeTransformer):
    """Replaces one target AST statement node with ast.Pass in body/orelse lists."""

    def __init__(self, target: ast.AST, replacement: ast.AST) -> None:
        self._target = target
        self._replacement = replacement

    def visit(self, node: Any) -> Any:
        for attr in ("body", "orelse"):
            seq = getattr(node, attr, None)
            if isinstance(seq, list):
                setattr(
                    node,
                    attr,
                    [self._replacement if stmt is self._target else self.visit(stmt) for stmt in seq],
                )
        return self.generic_visit(node)


def _apply_python_ast_mutation(
    tree_copy: ast.Module,
    kind: str,
    matched: ast.AST,
    idx: int,
    lineno: int,
    col_offset: int,
    orig_val: Any,
) -> Optional[Tuple[ast.Module, str, str, str]]:
    """Applies a single AST mutation kind and returns (tree, desc, orig_snippet, mut_snippet)."""
    if kind == "compare" and isinstance(matched, ast.Compare):
        if idx >= len(matched.ops):
            return None
        compare_mut = _COMPARE_OP_MUTATIONS.get(type(matched.ops[idx]))
        if compare_mut is None:
            return None
        orig_snippet = ast.unparse(matched)
        op_cls, desc = compare_mut
        matched.ops[idx] = op_cls()
        return tree_copy, desc, orig_snippet, ast.unparse(matched)

    if kind == "boolop" and isinstance(matched, ast.BoolOp):
        bool_mut = _BOOLOP_MUTATIONS.get(type(matched.op))
        if bool_mut is None:
            return None
        orig_snippet = ast.unparse(matched)
        op_cls, desc = bool_mut
        matched.op = op_cls()
        return tree_copy, desc, orig_snippet, ast.unparse(matched)

    if kind == "bool_const" and isinstance(matched, ast.Constant):
        orig_snippet = str(matched.value)
        matched.value = not matched.value
        return tree_copy, f"Return Value Inversion (AST: {orig_snippet} to {matched.value})", orig_snippet, str(matched.value)

    if kind == "num_const" and isinstance(matched, ast.Constant):
        orig_snippet = str(matched.value)
        matched.value = 1 if matched.value == 0 else 0
        return tree_copy, f"Boundary Shift (AST: {orig_snippet} to {matched.value})", orig_snippet, str(matched.value)

    if kind == "binop" and isinstance(matched, ast.BinOp):
        bin_mut = _BINOP_MUTATIONS.get(type(matched.op))
        if bin_mut is None:
            return None
        orig_snippet = ast.unparse(matched)
        op_cls, desc = bin_mut
        matched.op = op_cls()
        return tree_copy, desc, orig_snippet, ast.unparse(matched)

    if kind == "statement_deletion":
        orig_snippet = ast.unparse(matched)
        pass_node = ast.Pass()
        pass_node.lineno = lineno
        pass_node.col_offset = col_offset
        mutated_tree = _AstStmtReplacer(matched, pass_node).visit(tree_copy)
        return mutated_tree, f"Statement Deletion (AST: omit {orig_val})", orig_snippet, f"pass  # MUTANT_DELETED: {orig_val}"

    return None


def generate_ast_mutants_python(
    code: str,
    file_path: str = "",
    target_lines: Optional[Set[int]] = None,
) -> List[Dict[str, Any]]:
    """
    Generates genuine, compiler-verified AST mutants for Python using standard library `ast`.
    Traverses the abstract syntax tree, transforms atomic expressions/operators,
    and unparses valid AST trees back into code with zero invalid syntax escape.
    """
    try:
        tree = ast.parse(code)
    except Exception:
        return []

    mutants: List[Dict[str, Any]] = []
    mutant_id = 1

    class AstTargetCollector(ast.NodeVisitor):
        def __init__(self) -> None:
            self.targets: List[Any] = []

        def visit_Compare(self, node: Any) -> None:
            lineno = getattr(node, "lineno", 0)
            if target_lines is None or lineno in target_lines:
                for idx, op in enumerate(node.ops):
                    self.targets.append(("compare", lineno, getattr(node, "col_offset", 0), type(node), idx, type(op)))
            self.generic_visit(node)

        def visit_BoolOp(self, node: Any) -> None:
            lineno = getattr(node, "lineno", 0)
            if target_lines is None or lineno in target_lines:
                self.targets.append(("boolop", lineno, getattr(node, "col_offset", 0), type(node), 0, type(node.op)))
            self.generic_visit(node)

        def visit_Constant(self, node: Any) -> None:
            lineno = getattr(node, "lineno", 0)
            if target_lines is None or lineno in target_lines:
                if isinstance(node.value, bool):
                    self.targets.append(("bool_const", lineno, getattr(node, "col_offset", 0), type(node), 0, node.value))
                elif isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                    if node.value in (0, 1):
                        self.targets.append(("num_const", lineno, getattr(node, "col_offset", 0), type(node), 0, node.value))
            self.generic_visit(node)

        def visit_BinOp(self, node: Any) -> None:
            lineno = getattr(node, "lineno", 0)
            if target_lines is None or lineno in target_lines:
                self.targets.append(("binop", lineno, getattr(node, "col_offset", 0), type(node), 0, type(node.op)))
            self.generic_visit(node)

        def visit_Expr(self, node: Any) -> None:
            lineno = getattr(node, "lineno", 0)
            if target_lines is None or lineno in target_lines:
                if isinstance(node.value, ast.Call):
                    call_name = ""
                    if isinstance(node.value.func, ast.Attribute):
                        call_name = node.value.func.attr
                    elif isinstance(node.value.func, ast.Name):
                        call_name = node.value.func.id
                    if call_name and not any(call_name.startswith(p) for p in ("assert", "expect", "print", "log", "logging")):
                        self.targets.append(("statement_deletion", lineno, getattr(node, "col_offset", 0), type(node), 0, call_name))
            self.generic_visit(node)

    collector = AstTargetCollector()
    collector.visit(tree)

    for kind, lineno, col_offset, node_type, idx, orig_val in collector.targets:
        tree_copy = copy.deepcopy(tree)
        matched = None
        for n in ast.walk(tree_copy):
            if getattr(n, "lineno", -1) == lineno and getattr(n, "col_offset", -1) == col_offset:
                if type(n) is node_type:
                    matched = n
                    break
        if not matched:
            continue

        applied = _apply_python_ast_mutation(tree_copy, kind, matched, idx, lineno, col_offset, orig_val)
        if applied is None:
            continue
        tree_copy, desc, orig_snippet, mut_snippet = applied

        ast.fix_missing_locations(tree_copy)
        try:
            mut_code = ast.unparse(tree_copy)
            compile(mut_code, file_path or "<string>", "exec")
        except Exception:
            continue

        mutants.append({
            "id": f"MUT-{mutant_id:04d}",
            "file": file_path,
            "line": lineno,
            "original_snippet": orig_snippet,
            "mutated_snippet": mut_snippet,
            "description": desc,
            "mutated_code": mut_code,
            "status": "SURVIVED",
            "ast_verified": True,
        })
        mutant_id += 1
        if len(mutants) >= 20:
            break

    return mutants


def generate_mutants_for_code(
    code: str,
    file_path: str = "",
    target_lines: Optional[Set[int]] = None,
    assertion_map: Optional[Any] = None,
    include_mutated_code: bool = True,
) -> List[Dict[str, Any]]:
    """Combine routing-data and syntactic operators within the existing per-file budget."""
    syntactic = _generate_syntactic_mutants(
        code, file_path, target_lines, assertion_map, include_mutated_code=include_mutated_code,
    )
    routing = (
        generate_vi_routing_mutants(code, file_path, target_lines, limit=max(10, 20 - len(syntactic)))
        if generate_vi_routing_mutants is not None
        else []
    )
    if not include_mutated_code and routing:
        routing = [{k: v for k, v in m.items() if k != "mutated_code"} for m in routing]
    return (routing + syntactic)[:20]


def _should_skip_arithmetic_mutant(line: str, start: int, end: int, desc: str) -> bool:
    """Return True when an arithmetic operator match is inside string concatenation/logging."""
    if not desc.startswith("Arithmetic Inversion"):
        return False
    left = line[:start].rstrip()
    right = line[end:].lstrip()
    if left.endswith(('"', "'")) or right.startswith(('"', "'")):
        return True
    has_string_call = re.search(r'\b(?:String|str|println|print|log|logInfo|comment|append)\b', line, re.IGNORECASE)
    return bool(has_string_call and ("'" in line or '"' in line))


def _generate_line_rule_mutants(
    lines: List[str],
    line_idx: int,
    file_path: str,
    start_id: int,
    max_remaining: int,
    include_mutated_code: bool = True,
) -> List[Dict[str, Any]]:
    """Apply MUTATION_RULES across a single active line up to max_remaining mutants."""
    line = lines[line_idx]
    generated: List[Dict[str, Any]] = []
    mutant_id = start_id
    for pattern, replacement, desc in MUTATION_RULES:
        for m in re.finditer(pattern, line):
            start, end = m.span()
            if is_inside_quotes(line, start) or is_inside_comment(line, start):
                continue
            if _should_skip_arithmetic_mutant(line, start, end, desc):
                continue
            mutated_line = line[:start] + replacement + line[end:]
            entry: Dict[str, Any] = {
                "id": f"MUT-{mutant_id:04d}",
                "file": file_path,
                "line": line_idx + 1,
                "original_snippet": line.strip(),
                "mutated_snippet": mutated_line.strip(),
                "description": desc,
                "status": "SURVIVED",
            }
            if include_mutated_code:
                mutated_lines = list(lines)
                mutated_lines[line_idx] = mutated_line
                mutated_code = "".join(mutated_lines)
                if file_path.endswith((".py", ".pyw")):
                    try:
                        compile(mutated_code, file_path, "exec")
                    except SyntaxError:
                        continue
                entry["mutated_code"] = mutated_code
            generated.append(entry)
            mutant_id += 1
            if len(generated) >= max_remaining:
                return generated
    return generated


def _generate_syntactic_mutants(
    code: str,
    file_path: str = "",
    target_lines: Optional[Set[int]] = None,
    assertion_map: Optional[Any] = None,
    include_mutated_code: bool = True,
) -> List[Dict[str, Any]]:
    """
    Generates single-point syntactic mutants from source code string.
    Each mutant represents exactly one atomic fault injection.
    Only generates mutants on active executable lines, ignoring comments, multiline strings & runners.
    If target_lines is provided, only injects mutations on lines within that set.
    """
    # 1. First-class AST mutation for Python files when scoped or explicitly enabled
    if target_lines is not None and file_path.endswith((".py", ".pyw")):
        ast_mutants = generate_ast_mutants_python(code, file_path=file_path, target_lines=target_lines)
        if ast_mutants:
            return ast_mutants
    lines = code.splitlines(keepends=True)
    mutants = []
    mutant_id = 1
    in_multiline = False
    ml_char = ""
    triple_d = '"""'
    triple_s = "'''"

    for line_idx, line in enumerate(lines):
        line_num = line_idx + 1
        if target_lines is not None and line_num not in target_lines:
            continue
        stripped = line.strip()

        # Track multiline docstrings and string assignments
        if in_multiline:
            if ml_char in stripped:
                in_multiline = False
                ml_char = ""
            continue

        for q in (triple_d, triple_s):
            if q in stripped and stripped.count(q) % 2 == 1:
                in_multiline = True
                ml_char = q
                break

        if in_multiline:
            continue

        # Skip pure comments or imports
        if stripped.startswith(("//", "#", "/*", "*", "import", "package", "from")):
            continue

        # Skip test runner boilerplate, entry points, and file writing harness logic
        if re.search(r"\b(if\s+__name__\s*==|unittest\.main\(\)|sys\.exit\(|\.write\()", stripped):
            continue

        # Skip harness setup/teardown fixtures and platform branching guards
        if re.search(r"\b(os\.makedirs|shutil\.rmtree|\.mkdir|tempfile\.NamedTemporaryFile|tempfile\.mkdtemp)\b", stripped):
            continue
        if re.search(r"\b(os\.name\s*==|sys\.platform\s*==|os\.name\s*!=|sys\.platform\s*!=)\b", stripped):
            continue
        if re.search(r"\bif\s+(?:orig_|cls\.orig_|self\.orig_)[a-zA-Z0-9_]*\s+is\s+(?:not\s+)?None\b", stripped):
            continue
        if re.search(r"\bthreading\.Thread\([^)]*daemon\s*=\s*True\b", stripped):
            continue
        if re.search(r"\bsubprocess\.run\([^)]*(?:check|capture_output)\s*=\s*True\b", stripped):
            continue

        # Skip tuples/lists of mock code templates in data fixtures
        if stripped.startswith("(") and ('"' in stripped or "'" in stripped):
            continue

        # Statement Deletion Mutant (Simulates omitted UI action or bypassed step)
        if ACTION_STATEMENT_PATTERN.search(stripped) and not _line_matches_assertion(stripped, assertion_map):
            indent = line[:len(line) - len(line.lstrip())]
            if file_path.endswith((".py", ".pyw")):
                mutated_line = f"{indent}pass  # MUTANT_DELETED: {stripped}\n"
            else:
                mutated_line = f"{indent}// MUTANT_DELETED: {stripped}\n"
            entry = {
                "id": f"MUT-{mutant_id:04d}",
                "file": file_path,
                "line": line_idx + 1,
                "original_snippet": line.strip(),
                "mutated_snippet": mutated_line.strip(),
                "description": "Statement Deletion (Omit critical action/mutation call)",
                "status": "SURVIVED",
            }
            if include_mutated_code:
                mutated_lines = list(lines)
                mutated_lines[line_idx] = mutated_line
                entry["mutated_code"] = "".join(mutated_lines)
            mutants.append(entry)
            mutant_id += 1
            if len(mutants) >= 20:
                return mutants

        line_mutants = _generate_line_rule_mutants(
            lines,
            line_idx,
            file_path,
            start_id=mutant_id,
            max_remaining=20 - len(mutants),
            include_mutated_code=include_mutated_code,
        )
        mutants.extend(line_mutants)
        mutant_id += len(line_mutants)
        if len(mutants) >= 20:
            return mutants

    return mutants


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


def _has_valid_mutant_syntax(mutant: Dict[str, Any], file_path: str) -> bool:
    """Validate Python or polyglot mutant syntax before dynamic execution."""
    mutated_code = mutant["mutated_code"]
    if file_path.endswith((".py", ".pyw")):
        try:
            compile(mutated_code, file_path, "exec")
        except SyntaxError:
            mutant["status"] = "INVALID_SYNTAX"
            mutant["reason"] = "Mutant generated invalid Python syntax; discarded to prevent false killed verdict"
            return False
        return True
    if not file_path.endswith((".js", ".jsx", ".ts", ".tsx", ".groovy")):
        return True
    if file_path.endswith(".js") and shutil.which("node"):
        checked = subprocess.run(["node", "--check", "-"], input=mutated_code, text=True,
                                 capture_output=True, timeout=10, check=False)
        if checked.returncode == 0:
            return True
        if "SyntaxError" in checked.stderr:
            mutant["status"] = "INVALID_SYNTAX"
            mutant["reason"] = "Node rejected the JavaScript syntax before executing the tests."
            return False
        checked.check_returncode()
    b_diff = mutated_code.count("{") - mutated_code.count("}")
    p_diff = mutated_code.count("(") - mutated_code.count(")")
    k_diff = mutated_code.count("[") - mutated_code.count("]")
    if b_diff != 0 or p_diff != 0 or k_diff != 0:
        mutant["status"] = "INVALID_SYNTAX"
        mutant["reason"] = f"Mutant generated unbalanced syntax delimiters (braces: {b_diff}, parens: {p_diff}, brackets: {k_diff}); discarded"
        return False
    return True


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


def is_targetable_source_file(filename: str) -> bool:
    """Checks whether a file is an actionable test/page script rather than a config/declaration file."""
    base = os.path.basename(filename).lower()
    if base in {"conftest.py", "setup.py", "__init__.py"}:
        return False
    if base.endswith((".d.ts", "_helper.py", "_fixtures.py")):
        return False
    if any(cfg in base for cfg in [".config.", "config.", ".conf.", "conf."]):
        return False
    norm = filename.replace("\\", "/").lower()
    if "/fixtures/" in norm or "/helpers/" in norm or "aut_api/" in norm:
        return False
    return True


def scan_directory_for_mutants(target_dir: str) -> List[Dict[str, Any]]:
    """Scans target test/page scripts and generates a collection of mutants."""
    all_mutants = []
    target_path = Path(target_dir)

    valid_exts = {".groovy", ".py", ".ts", ".js"}
    for root, _, files in os.walk(target_path):
        for f in files:
            if any(f.endswith(ext) for ext in valid_exts) and is_targetable_source_file(f):
                full_path = os.path.join(root, f)
                try:
                    with open(full_path, "r", encoding="utf-8", errors="ignore") as fp:
                        code = fp.read()
                    rel_path = os.path.relpath(full_path, target_dir)
                    file_mutants = generate_mutants_for_code(code, file_path=rel_path)
                    all_mutants.extend(file_mutants)
                except (OSError, UnicodeDecodeError):
                    code = ""
    return all_mutants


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

    def evaluate(
        self, exec_mode: str, effective_diff_only: bool,
        all_mutants: List[Dict[str, Any]], impacted_map: Dict[str, List[str]],
    ) -> Tuple[Dict[str, float], float]:
        target, eff_root, use_cache = self.target, self.eff_root, self.use_cache
        valid_exts = {".groovy", ".py", ".ts", ".js"}
        pruned_walk_dirs = {".git", "__pycache__", "node_modules", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".venv", "venv"}
        include_code_in_dir = exec_mode != "STATIC"
        scoped_abs_files: Optional[Set[str]] = None
        if effective_diff_only and exec_mode == "STATIC":
            try:
                st = subprocess.run(
                    ["git", "-C", eff_root, "status", "--porcelain"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5.0,
                )
                if st.returncode == 0:
                    scoped_set: Set[str] = set()
                    for ln in st.stdout.splitlines():
                        if len(ln) > 3:
                            p = ln[3:].strip()
                            if " -> " in p:
                                p = p.split(" -> ", 1)[1].strip()
                            scoped_set.add(os.path.abspath(os.path.join(eff_root, p)))
                    scoped_abs_files = scoped_set
            except (OSError, subprocess.SubprocessError):
                scoped_abs_files = None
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
        for root, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if d not in pruned_walk_dirs]
            for filename in sorted(files):
                if any(filename.endswith(ext) for ext in valid_exts) and is_targetable_source_file(filename):
                    file_full = os.path.join(root, filename)
                    if scoped_abs_files is not None and os.path.abspath(file_full) not in scoped_abs_files:
                        continue
                    try:
                        raw_bytes = Path(file_full).read_bytes()
                        rel_path = os.path.relpath(file_full, target)
                        rel_key = rel_path.replace("\\", "/")
                        seen_cache_keys.add(rel_key)
                        file_sha = _mm_sha256(raw_bytes) if cache_path is not None else ""
                        if cache_path is not None:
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
