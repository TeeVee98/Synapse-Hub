# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""Managed language test and assertion adapters."""

import re

from tools.lint.assertion_evidence import balanced_end, TAUTOLOGY_PATTERN, TestSpan

_JAVA = re.compile(r"@(?:[\w.]+\.)?(?:Test|ParameterizedTest|RepeatedTest)\b")
_CSHARP = re.compile(r"\[\s*(?:[\w.]+\.)?(?:Test|TestCase|TestCaseSource)(?:Attribute)?\b")
_METHOD = re.compile(r"\b(?:void|Task|ValueTask|[\w.]+Task<[^>]+>)\s+\w+\s*\([^;{}]*\)\s*(?:throws\s+[\w., ]+)?\s*\{")
_ASYNC = re.compile(r"\bExpect\s*\([^;{}]*?\)\s*\.(?:Not\.)?To\w+Async\s*\(")
_JUNIT = re.compile(r"(?<![\w.])(?:(?:Assertions|Assert)\.)?assert(?:ArrayEquals|Equals|False|True|Null|NotNull|NotEquals|Same|NotSame|That|Throws|DoesNotThrow|IterableEquals|InstanceOf|Timeout|LinesMatch)\s*\(")
_NUNIT = re.compile(r"\bAssert\.(?:That|ThatAsync|AreEqual|AreNotEqual|IsTrue|IsFalse|IsNotNull|IsNull|Throws|ThrowsAsync|DoesNotThrow|Fail|Pass)(?:<[^;{}>]+>)?\s*\(")
_TAUTO = re.compile(r"\bAssert\.(?:AreEqual\s*\(\s*(\w+)\s*,\s*\1\s*\)|(?:IsTrue|That)\s*\(\s*true\s*\))")


def spans(code: str, ext: str) -> list[tuple[int, str]]:
    return [(span.start_line, span.body) for span in managed_spans(code, ext)]


def managed_spans(source: str, extension: str) -> tuple[TestSpan, ...]:
    """Parse annotated methods from masked source, allowing stacked attributes."""
    code, ext = source, extension
    pattern = _JAVA if ext == ".java" else _CSHARP
    result = []
    consumed = 0
    for marker in pattern.finditer(code):
        if marker.start() < consumed:
            continue
        method = _METHOD.search(code, marker.end(), marker.end() + 2048)
        if not method:
            continue
        header = code[marker.start():method.start()]
        if ";" in header or re.search(r"\bclass\s+", header):
            continue
        end = balanced_end(code, method.end()-1)
        if end < 0:
            continue
        body = code[method.end():end-1]
        if ext == ".java" and re.search(r"\bexpectedExceptions\s*=", header):
            body = header + body
        name = method[0].partition("(")[0].split()[-1]
        result.append(TestSpan(name, code.count("\n", 0, marker.start())+1,
                               code.count("\n", 0, end)+1, body))
        consumed = end
    return tuple(result)


def unawaited(code: str) -> list[int]:
    return [m.start() for m in _ASYNC.finditer(code)
            if not re.search(r"\b(?:await|return)\s+$", code[max(0, m.start()-50):m.start()])]


def verified(body: str, ext: str) -> bool:
    clean = _TAUTO.sub(" ", TAUTOLOGY_PATTERN.sub(" ", body))
    if ext == ".cs":
        return bool(_NUNIT.search(clean) or re.search(r"\b(?:await|return)\s+" + _ASYNC.pattern, clean))
    if _JUNIT.search(clean) or re.search(r"\bexpectedExceptions\s*=\s*[\w.]+", clean):
        return True
    for match in re.finditer(r"\b(\w+)\.assert(?:Equals|True|False|NotNull)\s*\(", clean):
        if re.search(r"\b" + re.escape(match[1]) + r"\.assertAll\s*\(", clean[match.end():]):
            return True
    return False



def custom_call(block: str, patterns: tuple[str, ...]) -> bool:
    for match in re.finditer(r"(?<![\w.])([A-Za-z_]\w*(?:\.\w+)*)\s*\(", block):
        if any(match[1].startswith(p[:-1]) if p.endswith("*") else match[1] == p for p in patterns):
            return True
    return False
