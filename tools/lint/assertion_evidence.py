# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""Verification evidence within a single test body."""

import ast
from functools import lru_cache
import re
import textwrap
from dataclasses import dataclass
from tools.lint.lint_policy import FilePolicy


@dataclass(frozen=True)
class TestSpan:
    name: str
    start_line: int
    end_line: int
    body: str


ASSERTION_PATTERN = re.compile(
    r'\b(verify[A-Za-z0-9_]*|assert[A-Za-z0-9_]*|waitForToast|checkStatus|assertEquals|assertTrue|assertFalse|assertThat|expect|ensure[A-Z][A-Za-z0-9_]*Exists|check)\b'
    r'|\bpytest\.(?:raises|warns|deprecated_call)\s*\('
    r'|\.should\s*\('
    r'|\.and\s*\('
    r'|\.(?:failure|success)\s*\(',
    re.MULTILINE
)

TAUTOLOGY_PATTERN = re.compile(
    r'(?:expect(?:\.soft|\.poll)?\s*\(\s*(?:true|1|null|undefined)\s*\)\s*\.\s*(?:toBe|toEqual|toBeTruthy|toBeNull|toBeUndefined)\s*\(\s*(?:true|1|null|undefined)?\s*\)'
    r'|expect(?:\.soft|\.poll)?\s*\(\s*([a-zA-Z0-9_]+)\s*\)\s*\.\s*(?:toBe|toEqual)\s*\(\s*\1\s*\)'
    r'|\bassert\s+(?:True|true|1\s*==\s*1)\b'
    r'|\bassert\s+([a-zA-Z0-9_\.]+(?:\([^)]*\))?)\s*==\s*\1\b'
    r'|\bassert\s+(?:len\s*\([^)]*\)|[a-zA-Z0-9_\.]+\.(?:length|size\(\)))\s*(?:>=\s*0|>\s*-(?:1|0))\b'
    r'|assertEquals\s*\(\s*(?:true|1|null)\s*,\s*(?:true|1|null)\s*\)'
    r'|assertTrue\s*\(\s*(?:true|1)\s*\))',
    re.IGNORECASE
)



_CALL = re.compile(r"(?<![\w.])([A-Za-z_]\w*(?:\s*\.\s*[A-Za-z_]\w*)*)\s*\(")
_DECL = re.compile(r"\b(?:function|def|void|class|Task|public|private|static|new)\s+$")
_JS_TEST = re.compile(r"(?<![\w.])(?:test|it)(?:\.(?:only|skip|fixme))?\s*\(")
_ASSERT_STMT = re.compile(r"\bassert\b(?!\s*[.=;])\s+\S")
_WS = re.compile(r"\s+")
_CHAIN_ASSERT = re.compile(r"\.(should|and|failure|success)\s*\(")
_JS_LOCAL_FUNC = re.compile(r"\bfunction\s+(\w+)\s*\([^)]*\)\s*\{")
_MOCK_REG = re.compile(r"\b(?:http|rest)\.(?:get|post|put|delete|patch)\s*\(")
_MOCK_DELAY = re.compile(r"\b(?:waitForTimeout|sleep)\s*\(")


def has_assertion(span: TestSpan | str, policy: FilePolicy | tuple[str, ...],
                  proven_calls: frozenset[str] = frozenset()) -> bool:
    code = span.body if isinstance(span, TestSpan) else span
    patterns = policy.patterns if isinstance(policy, FilePolicy) else policy
    clean = TAUTOLOGY_PATTERN.sub(" ", code)
    if _ASSERT_STMT.search(clean):
        return True
    for match in _CALL.finditer(clean):
        if _DECL.search(clean[max(0, match.start()-50):match.start()]):
            continue
        name = _WS.sub("", match[1])
        if name in proven_calls or any(name.startswith(p[:-1]) if p.endswith("*") else name == p for p in patterns):
            return True
        if ASSERTION_PATTERN.search(name + "("):
            return True
    return bool(_CHAIN_ASSERT.search(clean))


def balanced_end(code: str, start: int) -> int:
    opening = code[start]
    closing = {"(": ")", "{": "}"}[opening]
    depth = 0
    for i in range(start, len(code)):
        if code[i] == opening:
            depth += 1
        elif code[i] == closing:
            depth -= 1
            if not depth:
                return i + 1
    return -1


def test_spans(code: str, ext: str, raw: str = "") -> list[tuple[int, str]]:
    """Take only the test body, excluding neighboring helpers and imports."""
    result: list[tuple[int, str]] = []
    if ext == ".py":
        try:
            tree = ast.parse(textwrap.dedent(raw or code))
        except (SyntaxError, ValueError):
            return []
        lines = code.splitlines()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                body = lines[node.body[0].lineno-1:node.end_lineno]
                if body and node.body[0].lineno == node.lineno:
                    body[0] = body[0].partition(":")[2]
                result.append((node.lineno, "\n".join(body)))
    if ext in {".ts", ".tsx", ".js", ".jsx"}:
        for match in _JS_TEST.finditer(code):
            end = balanced_end(code, match.end()-1)
            if end > 0:
                result.append((code.count("\n", 0, match.start()) + 1, code[match.end():end-1]))
    return result


def python_action_names(raw: str) -> set[str]:
    """Only flag visibly action-only Python wrappers, leaving delegated calls intact."""
    try:
        tree = ast.parse(textwrap.dedent(raw))
    except (SyntaxError, ValueError):
        return set()
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("test_"):
            calls = [n.func for n in ast.walk(node) if isinstance(n, ast.Call)]
            if calls and all(isinstance(fn, ast.Attribute) and fn.attr in
                             {"click", "fill", "post", "open", "goto"} for fn in calls):
                if not any(isinstance(n, (ast.Assert, ast.Raise)) for n in ast.walk(node)):
                    names.add(node.name)
    return names


@lru_cache(maxsize=64)
def _local_action_patterns(source: str) -> tuple[re.Pattern[str], ...]:
    if "function" not in source:
        return ()
    patterns: list[re.Pattern[str]] = []
    for match in _JS_LOCAL_FUNC.finditer(source):
        end = balanced_end(source, match.end() - 1)
        if end > 0 and not has_assertion(source[match.end():end - 1], ()):
            patterns.append(re.compile(r"(?<![\w.])" + re.escape(match[1]) + r"(?=\s*\()"))
    return tuple(patterns)


def without_action_calls(code: str, source: str) -> str:
    """Remove evidence from visible local functions whose bodies only perform actions."""
    for pat in _local_action_patterns(source):
        code = pat.sub("action", code)
    return code


def mock_latency_lines(code: str) -> set[int]:
    lines: set[int] = set()
    for match in _MOCK_REG.finditer(code):
        end = balanced_end(code, match.end()-1)
        if end < 0 or "=>" not in code[match.start():end]:
            continue
        for delay in _MOCK_DELAY.finditer(code[match.start():end]):
            lines.add(code.count("\n", 0, match.start()+delay.start())+1)
    return lines
