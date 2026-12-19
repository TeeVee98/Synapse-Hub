#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""tools/lint/mutator_generator.py — Context Masking & Polyglot Mutant Generation."""

from __future__ import annotations

import ast
import copy
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HUB_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))

generate_vi_routing_mutants: Any
try:
    from tools.lint.vi_routing_mutants import generate_vi_routing_mutants as _gen_vi_mut
    generate_vi_routing_mutants = _gen_vi_mut
except ImportError:
    generate_vi_routing_mutants = None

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


class _AstTargetCollector(ast.NodeVisitor):
    """Collects Python AST expression/statement mutation sites within target_lines."""

    def __init__(self, target_lines: Optional[Set[int]]) -> None:
        self._target_lines = target_lines
        self.targets: List[Any] = []

    def visit_Compare(self, node: Any) -> None:
        lineno = getattr(node, "lineno", 0)
        if self._target_lines is None or lineno in self._target_lines:
            for idx, op in enumerate(node.ops):
                self.targets.append(("compare", lineno, getattr(node, "col_offset", 0), type(node), idx, type(op)))
        self.generic_visit(node)

    def visit_BoolOp(self, node: Any) -> None:
        lineno = getattr(node, "lineno", 0)
        if self._target_lines is None or lineno in self._target_lines:
            self.targets.append(("boolop", lineno, getattr(node, "col_offset", 0), type(node), 0, type(node.op)))
        self.generic_visit(node)

    def visit_Constant(self, node: Any) -> None:
        lineno = getattr(node, "lineno", 0)
        if self._target_lines is None or lineno in self._target_lines:
            if isinstance(node.value, bool):
                self.targets.append(("bool_const", lineno, getattr(node, "col_offset", 0), type(node), 0, node.value))
            elif isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                if node.value in (0, 1):
                    self.targets.append(("num_const", lineno, getattr(node, "col_offset", 0), type(node), 0, node.value))
        self.generic_visit(node)

    def visit_BinOp(self, node: Any) -> None:
        lineno = getattr(node, "lineno", 0)
        if self._target_lines is None or lineno in self._target_lines:
            self.targets.append(("binop", lineno, getattr(node, "col_offset", 0), type(node), 0, type(node.op)))
        self.generic_visit(node)

    def visit_Expr(self, node: Any) -> None:
        lineno = getattr(node, "lineno", 0)
        if self._target_lines is None or lineno in self._target_lines:
            if isinstance(node.value, ast.Call):
                call_name = ""
                if isinstance(node.value.func, ast.Attribute):
                    call_name = node.value.func.attr
                elif isinstance(node.value.func, ast.Name):
                    call_name = node.value.func.id
                if call_name and not any(call_name.startswith(p) for p in ("assert", "expect", "print", "log", "logging")):
                    self.targets.append(("statement_deletion", lineno, getattr(node, "col_offset", 0), type(node), 0, call_name))
        self.generic_visit(node)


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
    collector = _AstTargetCollector(target_lines)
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


def _should_skip_syntactic_line(stripped: str) -> bool:
    """Return True for comments, imports, runner boilerplate, fixtures, and platform guards."""
    if stripped.startswith(("//", "#", "/*", "*", "import", "package", "from")):
        return True
    if re.search(r"\b(if\s+__name__\s*==|unittest\.main\(\)|sys\.exit\(|\.write\()", stripped):
        return True
    if re.search(r"\b(os\.makedirs|shutil\.rmtree|\.mkdir|tempfile\.NamedTemporaryFile|tempfile\.mkdtemp)\b", stripped):
        return True
    if re.search(r"\b(os\.name\s*==|sys\.platform\s*==|os\.name\s*!=|sys\.platform\s*!=)\b", stripped):
        return True
    if re.search(r"\bif\s+(?:orig_|cls\.orig_|self\.orig_)[a-zA-Z0-9_]*\s+is\s+(?:not\s+)?None\b", stripped):
        return True
    if re.search(r"\bthreading\.Thread\([^)]*daemon\s*=\s*True\b", stripped):
        return True
    if re.search(r"\bsubprocess\.run\([^)]*(?:check|capture_output)\s*=\s*True\b", stripped):
        return True
    return stripped.startswith("(") and ('"' in stripped or "'" in stripped)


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

        if _should_skip_syntactic_line(stripped):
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

