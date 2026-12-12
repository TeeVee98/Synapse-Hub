# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT

"""Single-site mutations for Vietnamese routing data that operator inversion cannot reach."""

from typing import Any
import ast
import io
import tokenize
from itertools import accumulate
from pathlib import Path


# Replay the diagnosed confusion first, then omissions. New lexicon rows are eligible too.
_HISTORICAL_PHRASES = ("cay tro nang", "cong kiem dinh", "kham nghiem log", "kiem toan suc khoe")


def _span(first: Any, last: Any) -> Any:
    return first.lineno, first.col_offset, last.end_lineno, last.end_col_offset


def _lexicon_edits(tree: Any) -> Any:
    for stmt in tree.body:
        if not isinstance(stmt, (ast.Assign, ast.AnnAssign)) or not isinstance(stmt.value, ast.Dict):
            continue
        target = stmt.target if isinstance(stmt, ast.AnnAssign) else stmt.targets[0]
        if not isinstance(target, ast.Name) or target.id != "_RAW_PHRASE_LEXICON":
            continue
        entries = [(k.value, k, v) for k, v in zip(stmt.value.keys, stmt.value.values)
                   if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        for phrase, key, value in sorted(entries, key=lambda item: item[0] not in _HISTORICAL_PHRASES):
            if phrase == "cay tro nang":
                previous = ("aom", "locator", "self_healing", "resilience")
                if ast.dump(value) != ast.dump(ast.parse(repr(previous), mode="eval").body):
                    yield phrase, _span(value, value), repr(previous), "Restore healing cues for accessibility-tree inspection"
            else:
                # An empty mapping unpack removes exactly this entry, including in a one-line literal.
                yield phrase, _span(key, value), "**{}", f"Omit phrase {phrase!r}"


def _imperative_edits(pattern: Any, lines: Any) -> Any:
    branch = r"thu\s+(?:thập|thap)|"
    if not isinstance(pattern, ast.Constant) or not isinstance(pattern.value, str) or branch not in pattern.value:
        return
    # The AST joins adjacent regex literals. Tokens locate the one changed alternative.
    text = b"".join(lines).decode("utf-8")
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type != tokenize.STRING or pattern.end_lineno is None or not pattern.lineno <= token.start[0] <= pattern.end_lineno:
            continue
        literal = ast.literal_eval(token.string)
        if isinstance(literal, str) and branch in literal:
            first = token.start[0]
            last = token.end[0]
            start_col = len(lines[first - 1].decode()[:token.start[1]].encode())
            end_col = len(lines[last - 1].decode()[:token.end[1]].encode())
            yield ("collection-imperative", (first, start_col, last, end_col),
                   repr(literal.replace(branch, "", 1)), "Omit the collection imperative")
            return


def _manual_trigger_edits(value: Any) -> Any:
    if not isinstance(value, ast.List):
        return
    strings = [elt for elt in value.elts if isinstance(elt, ast.Constant)]
    if not any(elt.value == "manual-qa" for elt in strings):
        return
    for elt in strings:
        if elt.value == "spec_mutation":
            yield "manual-spec-mutation", _span(elt, elt), "*()", "Omit manual workflow trigger spec_mutation"


def _router_edits(tree: Any, lines: Any) -> Any:
    for stmt in ast.walk(tree):
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
            continue
        name, value = stmt.targets[0].id, stmt.value
        if name == "triggers":
            yield from _manual_trigger_edits(value)
        elif name == "IMPERATIVE_ACTION_LEAD" and isinstance(value, ast.Call) and value.args:
            yield from _imperative_edits(value.args[0], lines)


def generate_vi_routing_mutants(code: Any, file_path: Any, target_lines: Any, limit: Any) -> Any:
    """Emit compile-checked single edits, preserving unrelated source and UTF-8 byte columns."""
    module = Path(file_path).name
    if module not in {"bilingual_intent_normalizer.py", "skill_router.py"} or target_lines == set():
        return []
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return []
    source = code.encode("utf-8")
    lines = source.splitlines(keepends=True)
    offsets = list(accumulate(map(len, lines), initial=0))
    edits = _lexicon_edits(tree) if module == "bilingual_intent_normalizer.py" else _router_edits(tree, lines)
    mutants = []
    for key, (first, start_col, last, end_col), replacement, description in edits:
        if target_lines is not None and target_lines.isdisjoint(range(first, last + 1)):
            continue
        start = offsets[first - 1] + start_col
        end = offsets[last - 1] + end_col
        mutated = (source[:start] + replacement.encode() + source[end:]).decode()
        compile(mutated, file_path, "exec")
        mutants.append({
            "id": f"VI:{key}", "file": file_path, "line": first,
            "original_snippet": source[start:end].decode(), "mutated_snippet": replacement,
            "description": description, "mutated_code": mutated, "ast_verified": True, "status": "SURVIVED",
        })
        if len(mutants) >= limit:
            break
    return mutants
