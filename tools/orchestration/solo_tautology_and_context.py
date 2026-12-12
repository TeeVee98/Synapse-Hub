#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/solo_tautology_and_context.py — AST Tautology Guard, Micro-Context & Pareto Scoring
-------------------------------------------------------------------------------------------------------
Extracted from tools/orchestration/solo_contracts.py behind a 100% backward-compatible facade.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
import os
import re
import shlex
import stat
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def split_cmd_portable(cmd: Any) -> List[str]:
    """Portably tokenizes a CLI command string into an argument list."""
    if isinstance(cmd, (list, tuple)):
        return list(cmd)
    if not isinstance(cmd, str):
        return [str(cmd)]
    cmd_str = cmd.strip()
    if not cmd_str:
        return []

    norm_cmd = re.sub(
        r'"([A-Za-z]:[^"\r\n]+)"|([A-Za-z]:[\\/][^ \t"\'\r\n]+)',
        lambda m: ('"' + m.group(1).replace("\\", "/") + '"') if m.group(1) else m.group(2).replace("\\", "/"),
        cmd_str,
    )
    first_part = norm_cmd.split(None, 1)[0]
    if "\\" in first_part and not first_part.startswith(("-", '"', "'")):
        norm_first = first_part.replace("\\", "/")
        norm_cmd = norm_first + norm_cmd[len(first_part):]

    return shlex.split(norm_cmd)


@dataclass(frozen=True)
class MicroContextPayload:
    """Ultra-compact context payload minimizing token consumption."""

    target_file: str
    ast_skeleton: str
    target_functions: List[str]
    failure_trace_excerpt: str
    offloaded_artifact_id: Optional[str] = None
    estimated_tokens: int = 0

    def to_compact_prompt(self, persona_directive: str = "") -> str:
        prompt_parts = []
        if persona_directive:
            prompt_parts.append(f"Persona Directive: {persona_directive}")
        prompt_parts.append(f"Target Source File: {self.target_file}")
        if self.ast_skeleton:
            prompt_parts.append(f"Target AST Signatures:\n{self.ast_skeleton}")
        prompt_parts.append(f"Failure Signal:\n{self.failure_trace_excerpt}")
        return "\n\n".join(prompt_parts)


class MicroContextExtractor:
    """Bridge to context_slicer and output_offloader to prepare minimal prompts (< 250 tokens)."""

    def __init__(self, repo_root: Optional[str] = None) -> None:
        self.repo_root = repo_root or _REPO_ROOT

    def build_micro_payload(
        self,
        target_file: str,
        failure_trace: str,
        max_tokens: int = 250,
    ) -> MicroContextPayload:
        from tools.context.context_slicer import extract_spec_micro_context
        from tools.context.output_offloader import OutputOffloader

        abs_target = (
            os.path.abspath(target_file) if os.path.isabs(target_file) else os.path.join(self.repo_root, target_file)
        )
        skeleton_info = extract_spec_micro_context(abs_target, max_tokens=max(50, max_tokens // 2))
        ast_skeleton = skeleton_info.get("skeleton", "")

        offloader = OutputOffloader(
            storage_dir=os.path.join(self.repo_root, "scratch", "offload"),
            threshold_bytes=1024,
            worktree=self.repo_root,
            auto_store=True,
        )
        _, _, ref = offloader.process_output(failure_trace, source_command="red_phase_failure")
        artifact_id = ref.artifact_id if ref else None

        if ref is not None:
            failure_excerpt = f"[Log offloaded to {ref.file_path}]\n{ref.tail_excerpt}"
        else:
            trace_lines = failure_trace.splitlines()
            failure_excerpt = "\n".join(trace_lines[-15:]) if len(trace_lines) > 15 else failure_trace

        total_text = f"{ast_skeleton}\n{failure_excerpt}"
        est_tokens = len(total_text) // 4

        return MicroContextPayload(
            target_file=target_file,
            ast_skeleton=ast_skeleton,
            target_functions=[],
            failure_trace_excerpt=failure_excerpt,
            offloaded_artifact_id=artifact_id,
            estimated_tokens=est_tokens,
        )


@dataclass(frozen=True)
class SpeculativeCandidatePrompt:
    """Prompt specification for distinct candidate personas."""

    candidate_id: str
    persona: str
    system_directive: str
    temperature: float
    max_tokens: int


class AstTautologyAnalyzer(ast.NodeVisitor):
    """Analyzes Python AST to detect tautological assertions and literal constant propagation cheats."""

    def __init__(self, flag_true_tautologies: bool = False) -> None:
        self.flag_true_tautologies = flag_true_tautologies
        self.findings: List[Tuple[int, str, str]] = []
        self.scope_constants: Dict[str, Any] = {}
        self._except_depth = 0

    def _eval_constant_expr(self, node: ast.AST) -> Tuple[bool, Any]:
        if isinstance(node, ast.Constant):
            return True, node.value
        if isinstance(node, ast.Name):
            if node.id in self.scope_constants:
                return True, self.scope_constants[node.id]
            return False, None
        if isinstance(node, ast.UnaryOp):
            ok, val = self._eval_constant_expr(node.operand)
            if ok:
                if isinstance(node.op, ast.Not):
                    return True, not val
                if isinstance(node.op, ast.USub):
                    return True, -val
                if isinstance(node.op, ast.UAdd):
                    return True, +val
            return False, None
        if isinstance(node, ast.BinOp):
            ok_l, val_l = self._eval_constant_expr(node.left)
            ok_r, val_r = self._eval_constant_expr(node.right)
            if ok_l and ok_r:
                try:
                    if isinstance(node.op, ast.Add):
                        return True, val_l + val_r
                    if isinstance(node.op, ast.Sub):
                        return True, val_l - val_r
                    if isinstance(node.op, ast.Mult):
                        return True, val_l * val_r
                    if isinstance(node.op, ast.FloorDiv):
                        return True, val_l // val_r
                    if isinstance(node.op, ast.Mod):
                        return True, val_l % val_r
                except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                    pass
            return False, None
        if isinstance(node, ast.Compare):
            ok_l, val_l = self._eval_constant_expr(node.left)
            if not ok_l:
                return False, None
            if len(node.ops) == 1 and len(node.comparators) == 1:
                ok_r, val_r = self._eval_constant_expr(node.comparators[0])
                if not ok_r:
                    return False, None
                op = node.ops[0]
                try:
                    if isinstance(op, ast.Eq):
                        return True, val_l == val_r
                    if isinstance(op, ast.NotEq):
                        return True, val_l != val_r
                    if isinstance(op, ast.Lt):
                        return True, val_l < val_r
                    if isinstance(op, ast.LtE):
                        return True, val_l <= val_r
                    if isinstance(op, ast.Gt):
                        return True, val_l > val_r
                    if isinstance(op, ast.GtE):
                        return True, val_l >= val_r
                    if isinstance(op, ast.Is):
                        return True, val_l is val_r
                    if isinstance(op, ast.IsNot):
                        return True, val_l is not val_r
                except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                    pass
            return False, None
        return False, None

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        prev_scope = dict(self.scope_constants)
        self.generic_visit(node)
        self.scope_constants = prev_scope

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        prev_scope = dict(self.scope_constants)
        self.generic_visit(node)
        self.scope_constants = prev_scope

    def visit_Assign(self, node: ast.Assign) -> None:
        ok, val = self._eval_constant_expr(node.value)
        if ok:
            for target in node.targets:
                if isinstance(target, ast.Name):
                    self.scope_constants[target.id] = val
        else:
            for target in node.targets:
                if isinstance(target, ast.Name):
                    self.scope_constants.pop(target.id, None)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        self._except_depth += 1
        try:
            self.generic_visit(node)
        finally:
            self._except_depth -= 1

    def visit_Assert(self, node: ast.Assert) -> None:
        ok, val = self._eval_constant_expr(node.test)
        if ok and not val:
            stmt_str = ast.unparse(node).strip() if hasattr(ast, "unparse") else "assert <tautology>"
            reason = f"AST Constant-Propagation: assertion evaluates statically to False ({stmt_str})"
            self.findings.append((getattr(node, "lineno", 0), stmt_str, reason))
        elif self.flag_true_tautologies and ok and val and self._except_depth == 0:
            stmt_str = ast.unparse(node).strip() if hasattr(ast, "unparse") else "assert <tautology>"
            reason = f"AST Constant-Propagation: assertion evaluates statically to True ({stmt_str})"
            self.findings.append((getattr(node, "lineno", 0), stmt_str, reason))
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        is_fail = False
        if (
            isinstance(node.func, ast.Attribute)
            and getattr(node.func.value, "id", None) == "pytest"
            and node.func.attr == "fail"
        ):
            is_fail = True
        elif isinstance(node.func, ast.Name) and node.func.id == "fail":
            is_fail = True
        if is_fail:
            stmt_str = ast.unparse(node).strip() if hasattr(ast, "unparse") else "pytest.fail()"
            self.findings.append((
                getattr(node, "lineno", 0),
                stmt_str,
                "Forced failure via pytest.fail() call without domain assertion",
            ))
        self.generic_visit(node)

    def analyze_source(self, code: str) -> List[Tuple[int, str, str]]:
        try:
            tree = ast.parse(code)
            self.visit(tree)
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass
        return self.findings


def is_literal_constant(expr: str) -> bool:
    """Returns True if expr is a literal constant with no variables or calls."""
    expr = expr.strip()
    if expr in ("True", "False", "None", "true", "false", "null"):
        return True
    if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", expr):
        return True
    if (expr.startswith('"') and expr.endswith('"') and len(expr) >= 2) or (
        expr.startswith("'") and expr.endswith("'") and len(expr) >= 2
    ):
        return True
    return False


def is_tautological_assertion(stmt: str) -> Tuple[bool, Optional[str]]:
    """Checks if an assertion statement is purely tautological."""
    stmt = stmt.strip()
    m_bare = re.match(r"^assert\s+(False|0|None|not\s+True)\b(?:\s*,\s*.*)?$", stmt, re.IGNORECASE)
    if m_bare:
        return True, f"Literal constant assertion: 'assert {m_bare.group(1)}'"

    m_cmp = re.match(r"^assert\s+(.+?)\s*(==|!=|<|>|<=|>=|is|is\s+not)\s*(.+?)(?:\s*,\s*.*)?$", stmt)
    if m_cmp:
        left, op, right = m_cmp.group(1).strip(), m_cmp.group(2).strip(), m_cmp.group(3).strip()
        if is_literal_constant(left) and is_literal_constant(right):
            return True, f"Literal constant comparison: 'assert {left} {op} {right}'"

    if re.match(r"^(?:pytest\.)?fail\s*\(", stmt):
        return True, "Forced failure via pytest.fail() call without domain assertion"

    try:
        ast_checker = AstTautologyAnalyzer()
        findings = ast_checker.analyze_source(stmt)
        if findings:
            return True, findings[0][2]
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

    return False, None


def detect_tautological_red(failure_output: str, test_cmd: str = "") -> Tuple[bool, Optional[str]]:
    """Analyzes failure traceback and test command to detect literal tautological failures."""
    if test_cmd:
        m_cmd = re.search(r'-c\s+["\'](.*?)["\']', test_cmd)
        if m_cmd:
            code_snip = m_cmd.group(1)
            ast_findings = AstTautologyAnalyzer().analyze_source(code_snip)
            if ast_findings:
                return True, f"Tautological Red Violation: {ast_findings[0][2]} in test command."
            for sub_s in code_snip.split(";"):
                sub_s = sub_s.strip()
                is_cheat, reason = is_tautological_assertion(sub_s)
                if is_cheat:
                    return True, f"Tautological Red Violation: {reason} in test command."
        else:
            is_cheat, reason = is_tautological_assertion(test_cmd)
            if is_cheat:
                return True, f"Tautological Red Violation: {reason} in test command."

    if failure_output:
        m_file_line = re.search(r'([a-zA-Z0-9_\-./\\:]+\.py):(\d+):\s*AssertionError', failure_output)
        if m_file_line:
            fail_file, fail_line_s = m_file_line.group(1), m_file_line.group(2)
            fail_line = int(fail_line_s)
            resolved_fail_file = fail_file
            if not os.path.isfile(resolved_fail_file):
                for tok in split_cmd_portable(test_cmd):
                    cand = tok.strip('"\'')
                    if cand.endswith(".py") and os.path.isfile(cand) and os.path.basename(cand) == os.path.basename(fail_file):
                        resolved_fail_file = cand
                        break
            if os.path.isfile(resolved_fail_file):
                try:
                    with open(resolved_fail_file, "r", encoding="utf-8", errors="replace") as f:
                        file_code = f.read()
                    ast_findings = AstTautologyAnalyzer().analyze_source(file_code)
                    for finding_line, _, reason in ast_findings:
                        if abs(finding_line - fail_line) <= 2:
                            return True, f"Tautological Red Violation: {reason} at {resolved_fail_file}:{finding_line}."
                except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                    pass

        lines = failure_output.splitlines()
        for idx, line in enumerate(lines):
            line_s = line.strip()
            if line_s.startswith(">"):
                src_stmt = line_s.lstrip(">").strip()
                is_cheat, reason = is_tautological_assertion(src_stmt)
                if is_cheat:
                    return True, f"Tautological Red Violation: {reason} in test source."
            if line_s == "AssertionError" or line_s.startswith("AssertionError:"):
                if idx > 0:
                    prev_line = lines[idx - 1].strip()
                    is_cheat, reason = is_tautological_assertion(prev_line)
                    if is_cheat:
                        return True, f"Tautological Red Violation: {reason} in traceback."

    return False, None


def classify_test_failure(exit_code: int, output: str, adapter_name: str = "base") -> Tuple[str, bool, str]:
    """Classifies a failed test execution to distinguish genuine business assertion failures from environment/syntax crashes."""
    if exit_code == 0:
        return "PASS", False, "Test passed cleanly; no failure detected."

    if exit_code == 127 or "COMMAND_NOT_FOUND" in output or "command not found" in output.lower():
        return "COMMAND_NOT_FOUND", False, "Test binary or command not found on system PATH."

    if exit_code == 124 or "TIMEOUT_ERROR" in output:
        return "TIMEOUT", False, "Test execution exceeded timeout limit."

    if adapter_name == "pytest" or "pytest" in output.lower():
        if exit_code == 2:
            if "SyntaxError" in output:
                return "SYNTAX_ERROR", False, "SyntaxError in test file or imported module prevented test execution."
            if "ImportError" in output or "ModuleNotFoundError" in output:
                return "IMPORT_ERROR", False, "ImportError or missing module prevented test execution."
            return "INTERRUPTED_OR_USAGE_ERROR", False, f"Pytest exit code 2: usage or collection error: {output[:150]}"
        elif exit_code == 5:
            return "NO_TESTS_COLLECTED", False, "No tests collected by pytest."
        elif exit_code in (3, 4):
            return "INTERNAL_PYTEST_ERROR", False, f"Pytest internal or usage error (code {exit_code})."

    if "SyntaxError:" in output:
        return "SYNTAX_ERROR", False, "SyntaxError detected in test execution output."
    if "ModuleNotFoundError:" in output or "Cannot find module" in output:
        return "IMPORT_ERROR", False, "Missing dependency or module not found."

    env_markers = (
        "ECONNREFUSED", "Connection refused", "Address already in use",
        "Target closed", "browserType.launch: Executable doesn't exist",
        "Execution exception: [Errno",
    )
    if any(em.lower() in output.lower() for em in env_markers):
        return "ENVIRONMENT_ERROR", False, "Environmental infrastructure crash rather than business assertion failure."

    assertion_markers = (
        "AssertionError", "Failed: ", "expect(", "toBeVisible", "toEqual",
        "assert ", "assertFalse", "assertTrue", "assertEqual", "assertIn",
        "FAILED tests/", "FAILURE", "Expected:", "Received:",
    )
    if any(am in output for am in assertion_markers) or exit_code == 1:
        return "ASSERTION_FAILURE", True, "Genuine business assertion failure detected."

    return "UNKNOWN_FAILURE", False, f"Unclassified failure with exit code {exit_code}."


class ReadOnlyTestGuard:
    """
    DEPRECATED AS A SECURITY BOUNDARY (P0.3):
    Context manager that temporarily sets OS-level read-only permissions (0o444 / chmod a-w)
    on test files. Use WorktreeSandbox or DockerSandbox for real isolation.
    """

    DEPRECATED_SECURITY_BOUNDARY: bool = True

    def __init__(self, test_files: List[str], repo_root: Optional[str] = None):
        self.root = repo_root or _REPO_ROOT
        self.test_files = [
            os.path.abspath(f) if os.path.isabs(f) else os.path.join(self.root, f)
            for f in test_files
        ]
        self._orig_modes: Dict[str, int] = {}

    def lock(self) -> List[str]:
        locked: List[str] = []
        for fp in self.test_files:
            if os.path.isfile(fp):
                try:
                    mode = os.stat(fp).st_mode
                    self._orig_modes[fp] = mode
                    new_mode = mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
                    os.chmod(fp, new_mode)
                    locked.append(fp)
                except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                    pass
        return locked

    def unlock(self) -> List[str]:
        unlocked: List[str] = []
        for fp, orig_mode in self._orig_modes.items():
            if os.path.isfile(fp):
                try:
                    os.chmod(fp, orig_mode)
                    unlocked.append(fp)
                except Exception:
                    try:
                        os.chmod(fp, 0o644)
                        unlocked.append(fp)
                    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
                        pass
        self._orig_modes.clear()
        return unlocked

    def __enter__(self) -> Any:
        self.lock()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.unlock()


def calculate_composite_fitness_score(
    mutation_score: float,
    net_lines: int,
    green_passed: bool = True,
    max_loc_budget: int = 50,
) -> float:
    """Calculates a bounded composite fitness score in [0.0, 100.0] (80% mutation, 20% LOC efficiency)."""
    if not green_passed:
        return 0.0

    bounded_mut = max(0.0, min(100.0, float(mutation_score)))
    bounded_lines = max(0, int(net_lines))
    loc_eff = 100.0 * (max_loc_budget / (max_loc_budget + max(0, bounded_lines - 1)))
    raw_score = (bounded_mut * 0.80) + (loc_eff * 0.20)
    return round(max(0.0, min(100.0, raw_score)), 2)


def compute_pareto_front(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Ranks tournament candidates by Pareto dominance (maximize mutation_score, minimize net_lines_changed)."""
    if not candidates:
        return []

    pool = [dict(c) for c in candidates]
    remaining = list(range(len(pool)))
    current_rank = 1

    while remaining:
        current_front = []
        for i in remaining:
            cand_i = pool[i]
            mut_i = float(cand_i.get("mutation_score", 0.0))
            loc_i = int(cand_i.get("net_lines_changed", 0))

            is_dominated = False
            for j in remaining:
                if i == j:
                    continue
                cand_j = pool[j]
                mut_j = float(cand_j.get("mutation_score", 0.0))
                loc_j = int(cand_j.get("net_lines_changed", 0))
                if (mut_j >= mut_i and loc_j <= loc_i) and (mut_j > mut_i or loc_j < loc_i):
                    is_dominated = True
                    break

            if not is_dominated:
                current_front.append(i)

        if not current_front:
            for idx in remaining:
                pool[idx]["pareto_rank"] = current_rank
                pool[idx]["pareto_front"] = (current_rank == 1)
            break

        for idx in current_front:
            pool[idx]["pareto_rank"] = current_rank
            pool[idx]["pareto_front"] = (current_rank == 1)
            remaining.remove(idx)

        current_rank += 1

    return pool


def select_tournament_winner(candidates: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Selects tournament winner using Pareto dominance and Anti-Goodhart composite fitness."""
    if not candidates:
        return None
    green_cands = [c for c in candidates if c.get("green_passed")]
    if not green_cands:
        return None

    for c in green_cands:
        if "composite_fitness_score" not in c or c["composite_fitness_score"] is None:
            c["composite_fitness_score"] = calculate_composite_fitness_score(
                mutation_score=c.get("mutation_score", 0.0),
                net_lines=c.get("net_lines_changed", 1),
                green_passed=True,
            )

    ranked_cands = compute_pareto_front(green_cands)
    sorted_cands = sorted(
        ranked_cands,
        key=lambda c: (
            c.get("pareto_rank", 999),
            -c.get("composite_fitness_score", 0.0),
            -c.get("mutation_score", 0.0),
            c.get("net_lines_changed", 999),
        ),
    )
    return sorted_cands[0]


REQUIRED_RED_SCENARIOS: Tuple[str, ...] = (
    "positive",
    "negative",
    "boundary",
    "cli_or_resilience",
)

_SCENARIO_PATTERNS: Dict[str, re.Pattern[str]] = {
    "positive": re.compile(
        r"\b(positive|happy|valid|success|succeed|normal|nominal|standard|creates?|returns?|passes?|accepts?)\b",
        re.IGNORECASE,
    ),
    "negative": re.compile(
        r"\b(negative|invalid|error|reject|fail|deny|forbid|unauthorized|missing|malformed|tamper|blocked|raises?|exception|wrong)\b",
        re.IGNORECASE,
    ),
    "boundary": re.compile(
        r"\b(boundary|empty|null|none|zero|limit|max|min|edge|overflow|underflow|cutoff|threshold|single|truncate)\b",
        re.IGNORECASE,
    ),
    "cli_or_resilience": re.compile(
        r"\b(cli|flag|flags|json|argv|argparse|subprocess|resilience|concurren\w*|race|timeout|retry|fallback|recover|idempoten\w*|thread|lock)\b",
        re.IGNORECASE,
    ),
}


def analyze_four_scenario_coverage(
    test_files: List[str],
    output: str = "",
    working_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Inspects executed test files (AST test functions/docstrings/comments) and runner output
    to verify coverage across the 4 mandatory scenario categories:
    positive, negative, boundary, and cli_or_resilience.
    """
    root = working_dir or _REPO_ROOT
    coverage: Dict[str, bool] = {cat: False for cat in REQUIRED_RED_SCENARIOS}
    evidence: Dict[str, List[str]] = {cat: [] for cat in REQUIRED_RED_SCENARIOS}

    def _scan_text(text: str, source_label: str) -> None:
        if not text:
            return
        # Normalize snake_case tokens to spaces so word-boundary regex matches test_positive_foo
        normalized = text.replace("_", " ").replace("-", " ")
        for cat, pat in _SCENARIO_PATTERNS.items():
            match = pat.search(normalized)
            if match:
                coverage[cat] = True
                entry = f"{source_label}:{match.group(0).lower()}"
                if entry not in evidence[cat]:
                    evidence[cat].append(entry)

    for tf in test_files:
        fp = os.path.abspath(tf) if os.path.isabs(tf) else os.path.join(root, tf)
        if not os.path.isfile(fp):
            continue
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                src = f.read()
        except OSError:
            continue

        if fp.endswith(".py"):
            try:
                tree = ast.parse(src)
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                        doc = ast.get_docstring(node) or ""
                        _scan_text(f"{node.name} {doc}", node.name)
            except SyntaxError:
                _scan_text(src, os.path.basename(fp))
        else:
            _scan_text(src, os.path.basename(fp))

    if not test_files and output:
        _scan_text(output, "output")

    missing = [cat for cat in REQUIRED_RED_SCENARIOS if not coverage[cat]]
    return {
        "coverage": coverage,
        "missing_scenarios": missing,
        "complete": len(missing) == 0,
        "matched_evidence": evidence,
    }


def _extract_target_identifiers(target_path: str, working_dir: str) -> Tuple[Set[str], Set[str]]:
    """Extracts canonical module/path tokens and top-level AST symbols for a target file."""
    norm = target_path.replace("\\", "/")
    rel = norm
    if os.path.isabs(target_path) and working_dir:
        try:
            rel = os.path.relpath(target_path, working_dir).replace("\\", "/")
        except ValueError:
            rel = norm

    base = os.path.basename(rel)
    stem, _ = os.path.splitext(base)
    dotted = os.path.splitext(rel)[0].replace("/", ".").lstrip(".")

    tokens: Set[str] = {base, stem}
    if rel and not rel.startswith(".."):
        tokens.add(rel)
    if dotted and not dotted.startswith(".."):
        tokens.add(dotted)

    symbols: Set[str] = set()
    abs_path = target_path if os.path.isabs(target_path) else os.path.join(working_dir, target_path)
    if os.path.isfile(abs_path) and abs_path.endswith(".py"):
        try:
            with open(abs_path, "r", encoding="utf-8", errors="ignore") as f:
                tree = ast.parse(f.read())
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if not node.name.startswith("_") and len(node.name) >= 3:
                        symbols.add(node.name)
        except (OSError, SyntaxError):
            # Target file may be unparseable during early Red TDD; rely on path/module tokens
            symbols = set()

    return tokens, symbols


def verify_red_target_relevance(
    test_files: List[str],
    output: str,
    target_files: List[str],
    working_dir: Optional[str] = None,
) -> Tuple[bool, Dict[str, Any]]:
    """
    Verifies that Red test assertions/imports or failure traceback actually reference
    at least one of the changed target_files (prevents unrelated semantic failures).
    """
    root = working_dir or _REPO_ROOT
    matched_targets: List[str] = []
    unmatched_targets: List[str] = []
    match_details: Dict[str, List[str]] = {}

    # Gather imports and raw source from executed test files
    test_imports: Set[str] = set()
    test_sources: List[str] = []
    for tf in test_files:
        fp = os.path.abspath(tf) if os.path.isabs(tf) else os.path.join(root, tf)
        if not os.path.isfile(fp):
            continue
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                src = f.read()
            test_sources.append(src)
            if fp.endswith(".py"):
                tree = ast.parse(src)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            test_imports.add(alias.name)
                            test_imports.add(alias.name.split(".")[-1])
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        test_imports.add(node.module)
                        test_imports.add(node.module.split(".")[-1])
                        for alias in node.names:
                            test_imports.add(alias.name)
        except (OSError, SyntaxError):
            continue

    combined_test_src = "\n".join(test_sources)
    combined_output = output or ""

    for target in target_files:
        tokens, symbols = _extract_target_identifiers(target, root)
        reasons: List[str] = []

        for tok in sorted(tokens):
            if not tok:
                continue
            if tok in test_imports:
                reasons.append(f"test_import:{tok}")
            elif tok in combined_output:
                reasons.append(f"trace:{tok}")
            elif re.search(rf"\b{re.escape(tok)}\b", combined_test_src):
                reasons.append(f"test_ref:{tok}")

        if not reasons:
            for sym in sorted(symbols):
                if sym in test_imports:
                    reasons.append(f"symbol_import:{sym}")
                elif re.search(rf"\b{re.escape(sym)}\b", combined_output):
                    reasons.append(f"trace_symbol:{sym}")

        if reasons:
            matched_targets.append(target)
            match_details[target] = reasons[:5]
        else:
            unmatched_targets.append(target)

    is_relevant = len(matched_targets) > 0
    return is_relevant, {
        "checked": True,
        "matched": is_relevant,
        "matched_targets": matched_targets,
        "unmatched_targets": unmatched_targets,
        "evidence": match_details,
    }


def _extract_file_imports(
    file_path: str,
) -> Tuple[List[str], List[Tuple[str, int]], List[Tuple[str, int]]]:
    """Extracts (abs_imports, rel_imports, submod_imports) via AST (Python) or regex (TS/JS/Groovy/Java)."""
    abs_imports: List[str] = []
    rel_imports: List[Tuple[str, int]] = []
    submod_imports: List[Tuple[str, int]] = []
    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()

    if file_path.endswith(".py"):
        tree = ast.parse(content, filename=file_path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    abs_imports.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    if node.level:
                        rel_imports.append((node.module, node.level))
                    else:
                        abs_imports.append(node.module)
                    for alias in node.names:
                        if alias.name != "*":
                            submod_imports.append((f"{node.module}.{alias.name}", node.level))
                elif node.level:
                    for alias in node.names:
                        if alias.name != "*":
                            rel_imports.append((alias.name, node.level))
    else:
        for pat in (
            r'(?:import|from)\s+[\'"]([^\'"]+)[\'"]',
            r'require\s*\(\s*[\'"]([^\'"]+)[\'"]\s*\)',
            r'import\s+([a-zA-Z0-9_.]+)',
        ):
            for m in re.finditer(pat, content):
                abs_imports.append(m.group(1))
    return abs_imports, rel_imports, submod_imports


def _build_transitive_import_edges(
    abs_target: str,
    effective_root: str,
    max_nodes: int = 500,
) -> List[List[str]]:
    """Builds transitive directed import edges from abs_target with bounded O(V+E) traversal."""
    call_graph_map: Dict[str, List[str]] = {}
    try:
        from tools.context.call_graph_indexer import get_or_build_call_graph

        cg = get_or_build_call_graph(effective_root)
        for rel_p in cg.files:
            stem = os.path.splitext(os.path.basename(rel_p))[0]
            call_graph_map.setdefault(stem, []).append(os.path.abspath(os.path.join(effective_root, rel_p)))
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

    stdlib_names: Set[str] = set(getattr(sys, "stdlib_module_names", frozenset()))

    def _node_id(path: str) -> str:
        try:
            rel = os.path.relpath(path, effective_root).replace("\\", "/")
        except ValueError:
            rel = os.path.abspath(path).replace("\\", "/")
        return os.path.splitext(rel)[0]

    def _resolve_local(curr_file: str, spec: str, level: int, use_cg: bool = True) -> Optional[str]:
        base_dir = os.path.dirname(curr_file)
        if curr_file.endswith(".py"):
            if level > 0:
                for _ in range(level - 1):
                    base_dir = os.path.dirname(base_dir)
                search_dirs = [base_dir]
            else:
                search_dirs = [base_dir, effective_root]
            parts = spec.split(".")
            for sd in search_dirs:
                cand = os.path.join(sd, *parts) + ".py"
                if os.path.isfile(cand):
                    return os.path.abspath(cand)
            if use_cg and level == 0 and parts[0] not in stdlib_names:
                matches = [p for p in call_graph_map.get(parts[-1], []) if p.endswith(".py")]
                if len(matches) == 1:
                    return matches[0]
            return None

        raw_stem = os.path.basename(spec).split(".")[0]
        if spec.startswith("."):
            base_cand = os.path.normpath(os.path.join(base_dir, spec))
            for ext in ("", ".ts", ".js", ".tsx", ".jsx", ".groovy", ".java"):
                cand = base_cand + ext
                if os.path.isfile(cand):
                    return os.path.abspath(cand)
        else:
            key = spec.split(".")[-1] if "." in spec else raw_stem
            matches = [p for p in call_graph_map.get(key, []) if not p.endswith(".py")]
            if len(matches) == 1:
                return matches[0]
        return None

    visited: Set[str] = set()
    queue: List[str] = [abs_target]
    edge_set: Set[Tuple[str, str]] = set()

    while queue and len(visited) < max_nodes:
        curr_file = queue.pop(0)
        if curr_file in visited:
            continue
        visited.add(curr_file)
        curr_id = _node_id(curr_file)

        try:
            abs_imps, rel_imps, sub_imps = _extract_file_imports(curr_file)
        except SyntaxError:
            if curr_file == abs_target:
                raise
            continue

        for spec, level in [(s, 0) for s in abs_imps] + rel_imps:
            dep_file = _resolve_local(curr_file, spec, level=level)
            if dep_file is not None and dep_file != curr_file:
                dep_id = _node_id(dep_file)
                edge_set.add((curr_id, dep_id))
                if dep_file not in visited:
                    queue.append(dep_file)
            elif curr_file == abs_target:
                ext_name = spec.split(".")[0] if curr_file.endswith(".py") else os.path.basename(spec).split(".")[0]
                if not curr_file.endswith(".py") and "." in spec and not spec.startswith("."):
                    ext_name = spec.split(".")[-1]
                if ext_name and ext_name != curr_id:
                    edge_set.add((curr_id, ext_name))

        for spec, level in sub_imps:
            dep_file = _resolve_local(curr_file, spec, level=level, use_cg=False)
            if dep_file is not None and dep_file != curr_file:
                dep_id = _node_id(dep_file)
                edge_set.add((curr_id, dep_id))
                if dep_file not in visited:
                    queue.append(dep_file)

    return [[u, v] for u, v in sorted(edge_set)]


