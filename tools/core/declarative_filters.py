#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/core/declarative_filters.py — Declarative TOML CLI Output Filter Registry.

Clean-room MIT Python 3.10+ stdlib implementation inspired by declarative filter
pipelines:
  - 3-tier precedence: <project>/.synapse/filters.toml -> ~/.config/synapse/filters.toml -> built-ins.
  - 8-stage text pipeline: strip_ansi -> replace -> match_output -> strip_lines_matching ->
    keep_lines_matching -> tail_lines -> max_lines -> on_empty.
  - Never-worse fail-open guarantee: regex errors or expanding outputs return raw text.
  - Inline filter self-test runner verifying every filter contract.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import re
from typing import Dict, List, Optional, Sequence, Tuple

_ANSI_ESCAPE_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\))")


@dataclass(frozen=True)
class DeclarativeFilterSpecDTO:
    """Immutable specification for a single declarative CLI output filter."""

    name: str
    match_command: str
    exclude_command: str = ""
    strip_ansi: bool = True
    strip_lines_matching: Tuple[str, ...] = ()
    keep_lines_matching: Tuple[str, ...] = ()
    max_lines: Optional[int] = None
    tail_lines: Optional[int] = None
    on_empty: str = ""
    replace_rules: Tuple[Tuple[str, str], ...] = ()
    match_output: Tuple[Tuple[str, str], ...] = ()


@dataclass(frozen=True)
class DeclarativeFilterTestDTO:
    """Inline test assertion attached to a declarative filter."""

    filter_name: str
    name: str
    input_text: str
    expected: str


def _split_top_level(text: str, sep: str) -> List[str]:
    """Splits text on sep outside single/double quotes and nested []/{} brackets."""
    parts: List[str] = []
    start = 0
    depth = 0
    quote: Optional[str] = None
    escaped = False
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if quote is not None:
            if ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth = max(0, depth - 1)
        elif ch == sep and depth == 0:
            parts.append(text[start:idx])
            start = idx + 1
    parts.append(text[start:])
    return parts


def _parse_toml_inline_table(raw_table: str) -> Optional[Dict[str, object]]:
    """Parses a TOML inline table `{ k = v, ... }` returning None when malformed."""
    inner = raw_table[1:-1].strip()
    if not inner:
        return {}
    table: Dict[str, object] = {}
    for entry in _split_top_level(inner, ","):
        item = entry.strip()
        if not item:
            continue
        if "=" not in item:
            return None
        key, val_s = item.split("=", 1)
        k_clean = key.strip().strip('"').strip("'")
        if not k_clean:
            return None
        table[k_clean] = _parse_toml_scalar(val_s.strip())
    return table


def _parse_toml_complex(val_s: str) -> object:
    if val_s.startswith("[") and val_s.endswith("]"):
        items: List[object] = []
        for elem in _split_top_level(val_s[1:-1], ","):
            part = elem.strip()
            if not part:
                continue
            parsed = _parse_toml_inline_table(part) if (part.startswith("{") and part.endswith("}")) else None
            items.append(parsed if parsed is not None else _parse_toml_scalar(part))
        return items
    if val_s.startswith("{") and val_s.endswith("}"):
        parsed_tbl = _parse_toml_inline_table(val_s)
        if parsed_tbl is not None:
            return parsed_tbl
    return val_s.strip('"').strip("'")


def _parse_toml_scalar(val_s: str) -> object:
    import ast

    low = val_s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if re.match(r"^-?\d+$", val_s):
        return int(val_s)
    try:
        return ast.literal_eval(val_s)
    except (ValueError, SyntaxError):
        return _parse_toml_complex(val_s)


def _parse_toml_fallback(raw_text: str) -> Dict[str, object]:
    filters_map: Dict[str, Dict[str, object]] = {}
    cur_name: Optional[str] = None
    for line in raw_text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m_hdr = re.match(r"^\[filters\.([A-Za-z0-9_.\-]+)\]$", s)
        if m_hdr:
            cur_name = m_hdr.group(1)
            filters_map[cur_name] = {}
            continue
        if cur_name is None or "=" not in s:
            continue
        key, val_s = s.split("=", 1)
        filters_map[cur_name][key.strip()] = _parse_toml_scalar(val_s.strip())
    return {"filters": filters_map}


def _parse_toml_document(raw_text: str) -> Dict[str, object]:
    """Parses TOML using stdlib tomllib (Python 3.11+) with minimal 3.10 fallback."""
    try:
        import importlib
        tomllib = importlib.import_module("tomllib")
        return dict(tomllib.loads(raw_text))
    except ImportError:
        return _parse_toml_fallback(raw_text)


def _parse_pairs(raw_items: object, first_key: str, second_key: str) -> Tuple[Tuple[str, str], ...]:
    if not isinstance(raw_items, (list, tuple)):
        return ()
    return tuple(
        (str(item[first_key]), str(item[second_key]))
        for item in raw_items
        if isinstance(item, dict) and first_key in item and second_key in item
    )


def _spec_from_mapping(name: str, cfg: Dict[str, object]) -> Optional[DeclarativeFilterSpecDTO]:
    match_cmd = str(cfg.get("match_command") or "").strip()
    if not match_cmd:
        return None
    raw_strip = cfg.get("strip_lines_matching")
    raw_keep = cfg.get("keep_lines_matching")
    strip_list = tuple(str(x) for x in raw_strip) if isinstance(raw_strip, (list, tuple)) else ()
    keep_list = tuple(str(x) for x in raw_keep) if isinstance(raw_keep, (list, tuple)) else ()
    max_lines_raw = cfg.get("max_lines")
    tail_lines_raw = cfg.get("tail_lines")
    return DeclarativeFilterSpecDTO(
        name=name,
        match_command=match_cmd,
        exclude_command=str(cfg.get("exclude_command") or ""),
        strip_ansi=bool(cfg.get("strip_ansi", True)),
        strip_lines_matching=strip_list,
        keep_lines_matching=keep_list,
        max_lines=int(max_lines_raw) if isinstance(max_lines_raw, int) else None,
        tail_lines=int(tail_lines_raw) if isinstance(tail_lines_raw, int) else None,
        on_empty=str(cfg.get("on_empty") or ""),
        replace_rules=_parse_pairs(cfg.get("replace"), "pattern", "replacement"),
        match_output=_parse_pairs(cfg.get("match_output"), "pattern", "message"),
    )


_BUILTIN_FILTER_SPECS: Tuple[DeclarativeFilterSpecDTO, ...] = (
    DeclarativeFilterSpecDTO(
        name="pre-commit",
        match_command=r"^pre-commit\b",
        strip_ansi=True,
        strip_lines_matching=(
            r"^\[INFO\] Installing environment",
            r"^\[INFO\] Once installed this environment will be reused",
            r"^\s*$",
        ),
        max_lines=40,
    ),
    DeclarativeFilterSpecDTO(
        name="pytest-summary",
        match_command=r"^(?:python3?\s+-m\s+)?pytest\b",
        strip_ansi=True,
        strip_lines_matching=(
            r"^platform\s+",
            r"^rootdir:\s+",
            r"^plugins:\s+",
            r"^\s*$",
        ),
        max_lines=80,
    ),
    DeclarativeFilterSpecDTO(
        name="playwright-noise",
        match_command=r"^(?:npx\s+)?playwright\s+test\b",
        strip_ansi=True,
        strip_lines_matching=(
            r"^Running\s+\d+\s+tests?\s+using",
            r"^\s*\[INFO\]",
            r"^\s*$",
        ),
        max_lines=80,
    ),
    DeclarativeFilterSpecDTO(
        name="vitest-noise",
        match_command=r"^(?:npx\s+)?vitest\b",
        strip_ansi=True,
        strip_lines_matching=(
            r"^\s*RUN\s+v\d",
            r"^\s*✓\s+",
            r"^\s*$",
        ),
        max_lines=80,
    ),
    DeclarativeFilterSpecDTO(
        name="git-compact",
        match_command=r"^git\b",
        exclude_command=r"(?:^|\s)--json\b",
        strip_ansi=True,
        strip_lines_matching=(
            r"^On branch\s+",
            r"^Your branch is up to date",
            r"^\s*\(use \"git ",
            r"^\s*$",
        ),
        max_lines=80,
    ),
    DeclarativeFilterSpecDTO(
        name="npm-noise",
        match_command=r"^(?:npm|pnpm|yarn)\b",
        strip_ansi=True,
        strip_lines_matching=(
            r"^npm warn\b",
            r"^npm notice\b",
            r"^>\s+\S+@\S+\s+",
            r"^\s*$",
        ),
        max_lines=80,
    ),
    DeclarativeFilterSpecDTO(
        name="gradle-katalon",
        match_command=r"^(?:\./)?(?:gradlew?|katalonc?)\b",
        strip_ansi=True,
        strip_lines_matching=(
            r"^> Task\s+:.*UP-TO-DATE",
            r"^Downloading\s+https?://",
            r"^\s*$",
        ),
        max_lines=100,
    ),
    DeclarativeFilterSpecDTO(
        name="docker-build",
        match_command=r"^docker\b",
        strip_ansi=True,
        strip_lines_matching=(
            r"^#\d+\s+\[internal\]",
            r"^#\d+\s+DONE\s+",
            r"^\s*$",
        ),
        max_lines=100,
    ),
)

_BUILTIN_FILTER_TESTS: Tuple[DeclarativeFilterTestDTO, ...] = (
    DeclarativeFilterTestDTO(
        filter_name="pre-commit",
        name="strips install noise",
        input_text="[INFO] Installing environment for black\ncheck-yaml...Failed\n",
        expected="check-yaml...Failed",
    ),
    DeclarativeFilterTestDTO(
        filter_name="pytest-summary",
        name="drops pytest header lines",
        input_text="platform darwin -- Python 3.12\nrootdir: /tmp\n1 failed, 2 passed in 0.2s\n",
        expected="1 failed, 2 passed in 0.2s",
    ),
    DeclarativeFilterTestDTO(
        filter_name="playwright-noise",
        name="drops playwright worker banner",
        input_text="Running 10 tests using 4 workers\n1 failed auth.spec.ts\n",
        expected="1 failed auth.spec.ts",
    ),
    DeclarativeFilterTestDTO(
        filter_name="vitest-noise",
        name="drops passing vitest lines",
        input_text=" RUN  v2.0.0\n ✓ math.test.ts\n FAIL auth.test.ts\n",
        expected=" FAIL auth.test.ts",
    ),
    DeclarativeFilterTestDTO(
        filter_name="git-compact",
        name="drops git status hints",
        input_text='On branch main\nYour branch is up to date\n  (use "git add" to update)\nmodified: a.py\n',
        expected="modified: a.py",
    ),
    DeclarativeFilterTestDTO(
        filter_name="npm-noise",
        name="drops npm warn and notice banners",
        input_text="npm warn deprecated old@1.0\nnpm notice New version\n> app@1.0.0 test\nFAIL suite.spec.ts\n",
        expected="FAIL suite.spec.ts",
    ),
    DeclarativeFilterTestDTO(
        filter_name="gradle-katalon",
        name="drops up-to-date gradle tasks",
        input_text="> Task :compileJava UP-TO-DATE\nDownloading https://repo.example/a.jar\nBUILD FAILED\n",
        expected="BUILD FAILED",
    ),
    DeclarativeFilterTestDTO(
        filter_name="docker-build",
        name="drops docker internal step noise",
        input_text="#1 [internal] load build definition\n#2 DONE 0.1s\nERROR: build failed\n",
        expected="ERROR: build failed",
    ),
)


def load_builtin_filters_with_tests() -> Tuple[Tuple[DeclarativeFilterSpecDTO, ...], Tuple[DeclarativeFilterTestDTO, ...]]:
    """Returns built-in QA declarative filters and their inline self-tests."""
    return _BUILTIN_FILTER_SPECS, _BUILTIN_FILTER_TESTS


def _load_filters_from_file(path: str) -> List[DeclarativeFilterSpecDTO]:
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = _parse_toml_document(fh.read())
    except (OSError, ValueError):
        return []
    raw_filters = doc.get("filters")
    if not isinstance(raw_filters, dict):
        return []
    loaded: List[DeclarativeFilterSpecDTO] = []
    for name, cfg in raw_filters.items():
        if isinstance(cfg, dict):
            spec = _spec_from_mapping(str(name), cfg)
            if spec is not None:
                loaded.append(spec)
    return loaded


def _load_dropin_filter_paths(filters_dir: str) -> List[str]:
    if not os.path.isdir(filters_dir):
        return []
    try:
        entries = sorted(os.listdir(filters_dir))
    except OSError:
        return []
    return [os.path.join(filters_dir, name) for name in entries if name.endswith(".toml")]


def load_declarative_filters(project_root: str = "") -> Tuple[DeclarativeFilterSpecDTO, ...]:
    """Loads filters in precedence order: .synapse/filters.toml -> .synapse/filters/*.toml -> user-global -> built-ins."""
    ordered: Dict[str, DeclarativeFilterSpecDTO] = {}
    candidate_paths: List[str] = []
    if project_root:
        candidate_paths.append(os.path.join(project_root, ".synapse", "filters.toml"))
        candidate_paths.extend(_load_dropin_filter_paths(os.path.join(project_root, ".synapse", "filters")))
    candidate_paths.append(os.path.expanduser("~/.config/synapse/filters.toml"))
    for p in candidate_paths:
        for spec in _load_filters_from_file(p):
            ordered.setdefault(spec.name, spec)
    builtin_specs, _ = load_builtin_filters_with_tests()
    for spec in builtin_specs:
        ordered.setdefault(spec.name, spec)
    return tuple(ordered.values())


def _command_matches_spec(command: str, spec: DeclarativeFilterSpecDTO) -> bool:
    if not re.search(spec.match_command, command):
        return False
    if spec.exclude_command and re.search(spec.exclude_command, command):
        return False
    return True


def apply_declarative_filter(command: str, output: str, spec: DeclarativeFilterSpecDTO) -> str:
    """Applies the 8-stage filter pipeline with never-worse fail-open safety."""
    try:
        if not _command_matches_spec(command, spec):
            return output
        text = _ANSI_ESCAPE_RE.sub("", output) if spec.strip_ansi else output
        for pat, repl in spec.replace_rules:
            text = re.sub(pat, repl, text)
        for pat, msg in spec.match_output:
            if re.search(pat, text):
                return msg if len(msg) <= len(output) else output
        lines = text.splitlines()
        if spec.strip_lines_matching:
            strip_compiled = [re.compile(p) for p in spec.strip_lines_matching]
            lines = [ln for ln in lines if not any(rx.search(ln) for rx in strip_compiled)]
        if spec.keep_lines_matching:
            keep_compiled = [re.compile(p) for p in spec.keep_lines_matching]
            lines = [ln for ln in lines if any(rx.search(ln) for rx in keep_compiled)]
        if spec.tail_lines is not None and spec.tail_lines >= 0:
            lines = lines[-spec.tail_lines :] if spec.tail_lines > 0 else []
        if spec.max_lines is not None and spec.max_lines >= 0:
            lines = lines[: spec.max_lines]
        result = "\n".join(lines)
        if not result.strip() and spec.on_empty:
            result = spec.on_empty
        return result if len(result) <= len(output) else output
    except re.error:
        return output


def run_declarative_filter_tests(
    specs: Sequence[DeclarativeFilterSpecDTO],
    tests: Sequence[DeclarativeFilterTestDTO],
) -> Dict[str, object]:
    """Executes inline self-tests against their matching declarative filter specs."""
    by_name = {s.name: s for s in specs}
    failures: List[Dict[str, str]] = []
    passed = 0
    for tc in tests:
        spec = by_name.get(tc.filter_name)
        if spec is None:
            failures.append({"filter": tc.filter_name, "test": tc.name, "error": "missing_filter"})
            continue
        _sample_cmds = {
            "playwright-noise": "playwright test",
            "pytest-summary": "pytest -q",
            "vitest-noise": "vitest run",
            "git-compact": "git status",
            "npm-noise": "npm test",
            "gradle-katalon": "gradle test",
            "docker-build": "docker build .",
        }
        sample_cmd = _sample_cmds.get(tc.filter_name, tc.filter_name)
        got = apply_declarative_filter(sample_cmd, tc.input_text, spec)
        if got == tc.expected:
            passed += 1
        else:
            failures.append({"filter": tc.filter_name, "test": tc.name, "expected": tc.expected, "got": got})
    return {
        "passed": len(failures) == 0,
        "passed_count": passed,
        "failed_count": len(failures),
        "failures": failures,
    }
