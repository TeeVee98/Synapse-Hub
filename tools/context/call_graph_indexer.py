#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""
Call Graph & Fan-In Indexer with Incremental Disk Cache
Part of Synapse Hub — Created by Thế Vị (@TeeVee98) under MIT License.

Maintains an indexed graph of file dependencies, symbol callers, and Fan-In scores
across code files (.py, .ts, .js, .java, .groovy).
Caches graph structure to `.cache/call_graph_index.json` with mtime validation
for sub-5ms lookup latency.
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
import io
import json
import keyword
import os
import re
import sys
import time
import tokenize
from typing import Any, Dict, List, Literal, Optional, Set, Tuple


_CODE_EXTS = (".py", ".ts", ".js", ".java", ".groovy")
_IGNORE_DIRS = {
    ".git", ".cache", "node_modules", "__pycache__",
    ".venv", "venv", ".idea", ".vscode", "dist", "build"
}


@dataclass
class CallGraphIndex:
    repo_root: str
    files: Dict[str, Dict[str, Any]]  # rel_path -> {mtime, base, refs}
    fan_in: Dict[str, int]            # rel_path -> count of dependent files
    dependents: Dict[str, List[str]]  # rel_path -> list of files importing/referencing it
    last_updated: float

    def get_fan_in(self, target: str) -> int:
        """Returns Fan-In count for given target file or base name."""
        rel = self._normalize_target(target)
        if rel in self.fan_in:
            return self.fan_in[rel]

        # Fallback by base name
        base = os.path.splitext(os.path.basename(rel))[0]
        for f, count in self.fan_in.items():
            if os.path.splitext(os.path.basename(f))[0] == base:
                return count
        return 0

    def get_dependents(self, target: str) -> List[str]:
        """Returns list of files that reference or import target."""
        rel = self._normalize_target(target)
        if rel in self.dependents:
            return self.dependents[rel]

        base = os.path.splitext(os.path.basename(rel))[0]
        for f, deps in self.dependents.items():
            if os.path.splitext(os.path.basename(f))[0] == base:
                return deps
        return []

    def get_dependencies(self, target: str) -> List[str]:
        """Returns list of files referenced by target."""
        rel = self._normalize_target(target)
        f_info = self.files.get(rel)
        if not f_info:
            base = os.path.splitext(os.path.basename(rel))[0]
            for f, info in self.files.items():
                if os.path.splitext(os.path.basename(f))[0] == base:
                    f_info = info
                    break
        if not f_info:
            return []
        refs: List[str] = f_info.get("refs", [])
        return refs

    def _normalize_target(self, target: str) -> str:
        if os.path.isabs(target):
            try:
                return os.path.relpath(target, self.repo_root)
            except ValueError:
                return target
        return os.path.normpath(target)


def _scan_repo_files(repo_root: str) -> Dict[str, float]:
    """Scans all eligible code files in repo returning {rel_path: mtime}."""
    results: Dict[str, float] = {}
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in _IGNORE_DIRS]
        for f in files:
            if f.endswith(_CODE_EXTS):
                abs_p = os.path.join(root, f)
                rel_p = os.path.relpath(abs_p, repo_root)
                try:
                    results[rel_p] = os.path.getmtime(abs_p)
                except OSError:
                    continue
    return results


def _extract_file_references(abs_path: str, all_bases: Dict[str, str]) -> List[str]:
    """
    Scans a source file for imports or mentions of known module bases.
    all_bases: {base_name: rel_path}
    """
    try:
        with open(abs_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        return []

    refs: Set[str] = set()
    my_rel = os.path.basename(abs_path)

    for base, target_rel in all_bases.items():
        if os.path.basename(target_rel) == my_rel:
            continue
        # Fast substring check before regex
        if base in content:
            # Word boundary check
            if re.search(rf"\b{re.escape(base)}\b", content):
                refs.add(target_rel)

    return sorted(list(refs))


def get_or_build_call_graph(
    repo_root: str,
    cache_dir: Optional[str] = None,
    force_rebuild: bool = False
) -> CallGraphIndex:
    """
    Loads CallGraphIndex from cache if valid; incrementally updates stale entries;
    writes back to cache on modifications.
    """
    if cache_dir is None:
        cache_dir = os.path.join(repo_root, ".cache")
    cache_path = os.path.join(cache_dir, "call_graph_index.json")

    cached_data: Optional[Dict[str, Any]] = None
    if not force_rebuild and os.path.isfile(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                cached_data = json.load(f)
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            cached_data = None

    current_files = _scan_repo_files(repo_root)

    # Map base names to target rel paths
    all_bases: Dict[str, str] = {}
    for rel_p in current_files:
        base = os.path.splitext(os.path.basename(rel_p))[0]
        if len(base) > 2:
            all_bases[base] = rel_p

    files_index: Dict[str, Dict[str, Any]] = {}
    dirty = False

    if cached_data and "files" in cached_data:
        old_files = cached_data.get("files", {})
        # Keep unchanged files
        for rel_p, mtime in current_files.items():
            if rel_p in old_files and abs(old_files[rel_p].get("mtime", 0) - mtime) < 0.001:
                files_index[rel_p] = old_files[rel_p]
            else:
                dirty = True
        if len(files_index) != len(old_files):
            dirty = True
    else:
        dirty = True

    # Re-index files that need update
    if dirty:
        for rel_p, mtime in current_files.items():
            if rel_p not in files_index:
                abs_p = os.path.join(repo_root, rel_p)
                refs = _extract_file_references(abs_p, all_bases)
                base = os.path.splitext(os.path.basename(rel_p))[0]
                files_index[rel_p] = {
                    "mtime": mtime,
                    "base": base,
                    "refs": refs
                }

    # Compute inverted dependents and fan-in
    dependents_map: Dict[str, List[str]] = {f: [] for f in current_files}
    for caller, info in files_index.items():
        for target_rel in info.get("refs", []):
            if target_rel in dependents_map:
                dependents_map[target_rel].append(caller)

    fan_in_map: Dict[str, int] = {
        f: len(callers) for f, callers in dependents_map.items()
    }

    index = CallGraphIndex(
        repo_root=repo_root,
        files=files_index,
        fan_in=fan_in_map,
        dependents=dependents_map,
        last_updated=time.time()
    )

    # Persist cache if dirty
    if dirty:
        try:
            os.makedirs(cache_dir, exist_ok=True)
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump({
                    "version": "1.0",
                    "repo_root": ".",
                    "last_updated": index.last_updated,
                    "files": files_index,
                    "fan_in": fan_in_map,
                    "dependents": dependents_map
                }, f, indent=2)
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass

    return index


SafetyVerdict = Literal[
    "safe_to_delete",
    "blocked_by_callers",
    "dynamic_import_boundary",
    "corpus_inadequate",
    "entry_point",
    "name_not_searchable",
]


@dataclass(frozen=True)
class EpistemicSafetyVerdictDTO:
    """Asymmetric delete-safety verdict distinguishing positive blockers from caveats."""

    symbol: str
    verdict: SafetyVerdict
    blockers: Tuple[str, ...]
    caveats: Tuple[str, ...]
    untested: bool = False


def _advance_token_state(
    tok_type: int,
    tok_str: str,
    in_import: bool,
    at_stmt_start: bool,
    paren_depth: int,
) -> Tuple[bool, bool, int, Optional[str]]:
    """Advances import/statement state for one token and returns an identifier if emit-eligible."""
    if tok_type == tokenize.OP:
        delta = 1 if tok_str == "(" else (-1 if tok_str == ")" else 0)
        new_depth = max(0, paren_depth + delta)
        if tok_str == ";" and new_depth == 0:
            return (False, True, 0, None)
        return (in_import, False, new_depth, None)
    if tok_type in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT) and paren_depth == 0:
        return (False, True, 0, None)
    if tok_type != tokenize.NAME:
        keep_start = at_stmt_start and tok_type in (tokenize.NL, tokenize.COMMENT, tokenize.ENCODING)
        return (in_import, keep_start, paren_depth, None)
    if in_import:
        return (True, False, paren_depth, None)
    if at_stmt_start and tok_str in ("import", "from"):
        return (True, False, paren_depth, None)
    emitted = tok_str if not keyword.iskeyword(tok_str) else None
    return (False, False, paren_depth, emitted)


def _ast_node_identifier(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.arg):
        return node.arg
    if isinstance(node, ast.keyword):
        return node.arg
    return None


def _collect_fstring_identifiers(tree: ast.AST) -> Set[str]:
    """Extracts non-keyword code identifiers inside f-string expressions across Python 3.10+."""
    found: Set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.FormattedValue):
            continue
        for inner in ast.walk(node.value):
            cand = _ast_node_identifier(inner)
            if cand is not None and not keyword.iskeyword(cand):
                found.add(cand)
    return found


def extract_python_code_identifiers(source: str) -> Set[str]:
    """Extracts Python code identifiers via tokenize + AST f-string scan, skipping comments, docstrings, and imports."""
    if not source:
        return set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()

    ids: Set[str] = set()
    in_import = False
    at_stmt_start = True
    paren_depth = 0
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            in_import, at_stmt_start, paren_depth, emitted = _advance_token_state(
                tok.type, tok.string, in_import, at_stmt_start, paren_depth
            )
            if emitted is not None:
                ids.add(emitted)
    except (tokenize.TokenError, IndentationError):
        return set()
    ids.update(_collect_fstring_identifiers(tree))
    return ids


_SAFETY_CODE_EXTS = (".py", ".ts", ".tsx", ".js", ".jsx", ".groovy", ".gvy")
_TS_JS_KEYWORDS: Set[str] = {
    "abstract", "as", "async", "await", "break", "case", "catch", "class", "const",
    "continue", "debugger", "default", "delete", "do", "else", "enum", "export",
    "extends", "false", "finally", "for", "from", "function", "get", "if", "implements",
    "import", "in", "instanceof", "interface", "let", "new", "null", "of", "package",
    "private", "protected", "public", "readonly", "return", "set", "static", "string",
    "number", "boolean", "any", "void", "super", "switch", "this", "throw", "true",
    "try", "type", "typeof", "undefined", "var", "while", "with", "yield",
}
_GROOVY_KEYWORDS: Set[str] = {
    "as", "assert", "boolean", "break", "byte", "case", "catch", "char", "class",
    "const", "continue", "def", "default", "do", "double", "else", "enum", "extends",
    "false", "final", "finally", "float", "for", "goto", "if", "implements", "import",
    "in", "instanceof", "int", "interface", "long", "native", "new", "null", "package",
    "private", "protected", "public", "return", "short", "static", "strictfp", "super",
    "switch", "synchronized", "this", "throw", "throws", "trait", "transient", "true",
    "try", "var", "void", "volatile", "while",
}
_IDENT_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")
_DOLLAR_VAR_RE = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")
_DYNAMIC_TS_IMPORT_RE = re.compile(r"\bimport\s*\(")
_TS_DECL_RE = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:class|function|const)\s+([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE)
_GROOVY_DECL_RE = re.compile(r"^\s*(?:public\s+|private\s+|protected\s+|static\s+|final\s+)*(?:class|def)\s+([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE)


def _scan_balanced_expr(source: str, start_idx: int) -> Tuple[str, int]:
    """Reads text inside ${...} starting immediately after '{', returning (expr, next_index)."""
    depth = 1
    i = start_idx
    n = len(source)
    while i < n and depth > 0:
        ch = source[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        i += 1
    return source[start_idx : max(start_idx, i - 1)], i


def _consume_quoted_literal(source: str, idx: int, quote: str, interpolate: bool) -> Tuple[str, int]:
    """Advances past a quoted literal, returning space-delimited interpolated expressions."""
    n = len(source)
    i = idx + 1
    exprs: List[str] = []
    while i < n:
        ch = source[i]
        if ch == "\\":
            i += 2
            continue
        if interpolate and ch == "$" and i + 1 < n and source[i + 1] == "{":
            expr, i = _scan_balanced_expr(source, i + 2)
            exprs.append(expr)
            continue
        if interpolate and quote == '"' and ch == "$":
            m = _DOLLAR_VAR_RE.match(source, i)
            if m:
                exprs.append(m.group(1))
                i = m.end()
                continue
        if ch == quote:
            return " ".join(exprs), i + 1
        i += 1
    return " ".join(exprs), n


_REGEX_PREV_KEYWORDS: Set[str] = {"return", "throw", "case", "in", "of", "typeof", "void", "delete", "new", "yield", "await"}


def _is_regex_start(out: List[str]) -> bool:
    """Heuristically distinguishes JS/TS regex literal '/' from arithmetic division '/'."""
    joined = "".join(out).rstrip()
    if not joined:
        return True
    last = joined[-1]
    if last in "=(,[{;:!?&|+-*%^~<>":
        return True
    m = re.search(r"([A-Za-z_][A-Za-z0-9_]*)$", joined)
    return bool(m and m.group(1) in _REGEX_PREV_KEYWORDS)


def _skip_regex_flags(source: str, idx: int) -> int:
    n = len(source)
    i = idx
    while i < n and source[i].isalpha():
        i += 1
    return i


def _consume_js_regex_literal(source: str, idx: int) -> int:
    """Advances past a JS/TS /pattern/flags literal, handling escapes and [...] classes."""
    n = len(source)
    i = idx + 1
    in_class = False
    while i < n:
        ch = source[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "\n":
            return idx + 1
        if ch == "[":
            in_class = True
        elif ch == "]":
            in_class = False
        elif ch == "/" and not in_class:
            return _skip_regex_flags(source, i + 1)
        i += 1
    return idx + 1


def _strip_c_style_comments_and_strings(source: str, *, is_groovy: bool) -> str:
    """Strips // and /* */ comments and string/regex literals while preserving interpolated code expressions."""
    out: List[str] = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            nl = source.find("\n", i + 2)
            i = n if nl == -1 else nl
            continue
        if ch == "/" and nxt == "*":
            end = source.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        if not is_groovy and ch == "/" and _is_regex_start(out):
            i = _consume_js_regex_literal(source, i)
            out.append(" ")
            continue
        if ch in ("'", '"', "`"):
            allow_interp = (ch == "`" and not is_groovy) or (ch == '"' and is_groovy)
            expr_text, i = _consume_quoted_literal(source, i, ch, allow_interp)
            out.append(f" {expr_text} " if expr_text else " ")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _strip_import_package_lines(cleaned: str) -> str:
    kept: List[str] = []
    in_static_import = False
    for line in cleaned.splitlines():
        s = line.strip()
        if in_static_import:
            if ";" in s or re.search(r"\bfrom\b", s):
                in_static_import = False
            continue
        if s.startswith("package "):
            continue
        if re.match(r"^import\s+(?!\()", s) or s.startswith("import{") or s.startswith("import*"):
            if "{" in s and "}" not in s:
                in_static_import = True
            continue
        kept.append(line)
    return "\n".join(kept)


def extract_ts_js_code_identifiers(source: str) -> Set[str]:
    """Extracts TS/JS code identifiers (incl. template interpolations), skipping comments, strings, and imports."""
    if not source:
        return set()
    code_only = _strip_import_package_lines(_strip_c_style_comments_and_strings(source, is_groovy=False))
    return {tok for tok in _IDENT_RE.findall(code_only) if tok not in _TS_JS_KEYWORDS}


def extract_groovy_code_identifiers(source: str) -> Set[str]:
    """Extracts Groovy code identifiers (incl. GString interpolations), skipping comments, strings, and imports."""
    if not source:
        return set()
    code_only = _strip_import_package_lines(_strip_c_style_comments_and_strings(source, is_groovy=True))
    return {tok for tok in _IDENT_RE.findall(code_only) if tok not in _GROOVY_KEYWORDS}


def extract_code_identifiers(source: str, file_path: str) -> Set[str]:
    """Dispatches identifier extraction by file extension (.py, .ts/.tsx/.js/.jsx, .groovy/.gvy)."""
    low = file_path.lower()
    if low.endswith(".py"):
        return extract_python_code_identifiers(source)
    if low.endswith((".ts", ".tsx", ".js", ".jsx")):
        return extract_ts_js_code_identifiers(source)
    if low.endswith((".groovy", ".gvy")):
        return extract_groovy_code_identifiers(source)
    return set()


def _iter_code_files(root_dir: str) -> List[Tuple[str, str]]:
    found: List[Tuple[str, str]] = []
    for root, dirs, files in os.walk(root_dir):
        dirs[:] = sorted(d for d in dirs if d not in _IGNORE_DIRS)
        for fname in sorted(files):
            if fname.endswith(_SAFETY_CODE_EXTS):
                abs_p = os.path.join(root, fname)
                rel_p = os.path.relpath(abs_p, root_dir).replace(os.sep, "/")
                found.append((rel_p, abs_p))
    return found


def _read_py_text(abs_path: str) -> str:
    try:
        with open(abs_path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _is_test_code_file(rel_posix: str) -> bool:
    parts = rel_posix.split("/")
    base = parts[-1]
    if base.startswith("test_") or base.endswith(("_test.py", ".spec.ts", ".test.ts", ".spec.js", ".test.js", "Test.groovy")):
        return True
    return ("tests" in parts[:-1]) or ("Scripts" in parts[:-1])


def _extract_defined_public_symbols(source: str, file_path: str) -> List[str]:
    low = file_path.lower()
    if low.endswith(".py"):
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return []
        return sorted(
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and not node.name.startswith("_")
        )
    if low.endswith((".ts", ".tsx", ".js", ".jsx")):
        cleaned = _strip_c_style_comments_and_strings(source, is_groovy=False)
        return sorted({m for m in _TS_DECL_RE.findall(cleaned) if not m.startswith("_")})
    if low.endswith((".groovy", ".gvy")):
        cleaned = _strip_c_style_comments_and_strings(source, is_groovy=True)
        return sorted({m for m in _GROOVY_DECL_RE.findall(cleaned) if not m.startswith("_")})
    return []


def _has_dynamic_import_boundary(source: str, ids: Set[str], file_path: str) -> bool:
    low = file_path.lower()
    if low.endswith(".py"):
        return bool(ids & {"import_module", "__import__"})
    if low.endswith((".ts", ".tsx", ".js", ".jsx")):
        cleaned = _strip_c_style_comments_and_strings(source, is_groovy=False)
        return ("require" in ids) or bool(_DYNAMIC_TS_IMPORT_RE.search(cleaned))
    if low.endswith((".groovy", ".gvy")):
        return bool(ids & {"forName", "Eval"})
    return False


def find_untested_symbols(repo_root: str, target_file: str) -> Tuple[str, ...]:
    """Returns sorted public top-level symbols in target_file not referenced in any test code."""
    target_abs = target_file if os.path.isabs(target_file) else os.path.join(repo_root, target_file)
    if not os.path.isfile(target_abs):
        return ()
    defined = _extract_defined_public_symbols(_read_py_text(target_abs), target_abs)
    if not defined:
        return ()

    target_norm = os.path.normpath(os.path.realpath(target_abs))
    test_ids: Set[str] = set()
    for rel_posix, abs_p in _iter_code_files(repo_root):
        if os.path.normpath(os.path.realpath(abs_p)) == target_norm:
            continue
        if _is_test_code_file(rel_posix):
            test_ids.update(extract_code_identifiers(_read_py_text(abs_p), abs_p))
    return tuple(sym for sym in defined if sym not in test_ids)


def _select_safety_verdict(
    blockers: List[str],
    caveats: List[str],
    not_searchable: bool,
    corpus_stale: bool,
) -> SafetyVerdict:
    if any(b.startswith("caller:") for b in blockers):
        return "blocked_by_callers"
    if any(b.startswith("entry_point:") for b in blockers):
        return "entry_point"
    if not_searchable:
        return "name_not_searchable"
    if corpus_stale:
        return "corpus_inadequate"
    if any(c.startswith("dynamic_import_boundary:") for c in caveats):
        return "dynamic_import_boundary"
    return "safe_to_delete"


def assess_symbol_delete_safety(
    index_root: str,
    symbol: str,
    file_path: str,
    *,
    corpus_stale: bool = False,
) -> EpistemicSafetyVerdictDTO:
    """Computes asymmetric delete safety where positive blockers strictly outrank absence caveats."""
    target_abs = file_path if os.path.isabs(file_path) else os.path.join(index_root, file_path)
    target_norm = os.path.normpath(os.path.realpath(target_abs))
    blockers: List[str] = []
    caveats: List[str] = []

    for rel_posix, abs_p in _iter_code_files(index_root):
        src = _read_py_text(abs_p)
        ids = extract_code_identifiers(src, abs_p)
        if _has_dynamic_import_boundary(src, ids, abs_p):
            caveats.append(f"dynamic_import_boundary:{rel_posix}")
        if os.path.normpath(os.path.realpath(abs_p)) != target_norm and symbol in ids:
            blockers.append(f"caller:{rel_posix}")

    is_entry = symbol == "main" or symbol.startswith("test_") or (symbol.startswith("__") and symbol.endswith("__"))
    if is_entry:
        blockers.append(f"entry_point:{symbol}")
    not_searchable = (not symbol.isidentifier()) or (len(symbol) < 3)
    if not_searchable:
        caveats.append(f"name_not_searchable:{symbol}")
    if corpus_stale:
        caveats.append("corpus_stale")

    blockers.sort()
    caveats.sort()
    verdict = _select_safety_verdict(blockers, caveats, not_searchable, corpus_stale)
    untested = symbol in find_untested_symbols(index_root, file_path) if os.path.isfile(target_abs) else False
    return EpistemicSafetyVerdictDTO(
        symbol=symbol,
        verdict=verdict,
        blockers=tuple(blockers),
        caveats=tuple(caveats),
        untested=untested,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Call Graph & Fan-In Indexer")
    parser.add_argument("--repo-root", default=".", help="Repository root path")
    parser.add_argument("--file", "-f", help="Query target file for fan-in and dependents")
    parser.add_argument("--rebuild", action="store_true", help="Force rebuild cache")
    parser.add_argument("--json", action="store_true", help="Output JSON results")
    args = parser.parse_args()

    repo = os.path.abspath(args.repo_root)
    t0 = time.perf_counter()
    graph = get_or_build_call_graph(repo, force_rebuild=args.rebuild)
    elapsed_ms = (time.perf_counter() - t0) * 1000

    if args.file:
        fan_in = graph.get_fan_in(args.file)
        dependents = graph.get_dependents(args.file)
        if args.json:
            print(json.dumps({
                "target": args.file,
                "fan_in": fan_in,
                "dependents": dependents,
                "lookup_time_ms": elapsed_ms
            }, indent=2))
        else:
            print(f"Target: {args.file}")
            print(f"Fan-In: {fan_in}")
            print(f"Dependents ({len(dependents)}):")
            for d in dependents[:10]:
                print(f"  - {d}")
            if len(dependents) > 10:
                print(f"  ... and {len(dependents) - 10} more")
            print(f"Lookup completed in {elapsed_ms:.2f}ms")
    else:
        top_fan = sorted(graph.fan_in.items(), key=lambda x: x[1], reverse=True)[:10]
        if args.json:
            print(json.dumps({
                "total_files": len(graph.files),
                "top_fan_in": top_fan,
                "lookup_time_ms": elapsed_ms
            }, indent=2))
        else:
            print(f"Indexed {len(graph.files)} files in {elapsed_ms:.2f}ms")
            print("Top 10 Fan-In targets:")
            for f, count in top_fan:
                print(f"  {count:3d}  {f}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
