#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/orchestration/review_ast_analyzer.py — Git Diff Parser & Python AST Defect Analyzer

Extracted from tools/orchestration/senior_code_review.py (facade-preserving decomposition).
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.orchestration.plan_review_auditor import _is_snapshot_ephemeral
from tools.orchestration.solo_contracts import AstTautologyAnalyzer


class Finding:
    def __init__(self, severity: str, title: str, file_path: str, line_no: int,
                 what_is: str, problem: str, fix: str, if_skipped: str):
        self.severity = severity  # "Must fix", "Should fix", "Nice to have"
        self.title = title
        self.file_path = file_path
        self.line_no = line_no
        self.what_is = what_is
        self.problem = problem
        self.fix = fix
        self.if_skipped = if_skipped

    def to_dict(self) -> Dict[str, Any]:
        return {
            "severity": self.severity,
            "title": self.title,
            "file": self.file_path,
            "line": self.line_no,
            "what_is": self.what_is,
            "problem": self.problem,
            "fix": self.fix,
            "if_skipped": self.if_skipped
        }


_SKIP_UNTRACKED_PREFIXES = (".git/", ".cache/", "node_modules/", "__pycache__/", ".pytest_cache/", ".venv/", "venv/")


@dataclass(frozen=True)
class UntrackedFileDiffDTO:
    """Synthesized unified diff metadata for an untracked workspace file."""

    rel_path: str
    line_count: int
    is_binary: bool
    truncated: bool


@dataclass(frozen=True)
class _UntrackedDiffCoverage:
    rel_path: str
    truncated: bool
    reviewed_bytes: int
    total_bytes: int


@dataclass(frozen=True)
class ReportClaimVerificationDTO:
    """Factual claim-vs-disk verification summary for exported Markdown review reports."""

    status: str
    factual_confidence_pct: float
    total_claims_checked: int
    verified_claims: int
    discrepancies: Tuple[str, ...]


@dataclass(frozen=True)
class DiffCoverageEntry:
    path: str
    status: str
    previous_path: Optional[str] = None
    blob_oid: Optional[str] = None


def _resolve_subprocess() -> Any:
    scr_mod = sys.modules.get("tools.orchestration.senior_code_review") or sys.modules.get("senior_code_review")
    return getattr(scr_mod, "subprocess", subprocess) if scr_mod is not None else subprocess


def _review_blob_oid(repo_dir: str, path: str) -> Optional[str]:
    sp = _resolve_subprocess()
    try:
        return str(
            sp.check_output(
                ["git", "hash-object", "--no-filters", "--", path], cwd=repo_dir,
                encoding="ascii", stderr=subprocess.PIPE, timeout=10,
            )
        ).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        sys.stderr.write(f"[SENIOR-REVIEW] Cannot identify binary blob for {path}: {exc}\n")
        return None


def _read_untracked_review_path(repo_dir: str, rel: str, limit: int) -> Tuple[str, bytes, int]:
    if rel.startswith(_SKIP_UNTRACKED_PREFIXES) or _is_snapshot_ephemeral(rel):
        return "EXCLUDED_BY_SCOPE", b"", 0
    path = os.path.join(repo_dir, rel)
    if os.path.islink(path) or (os.path.exists(path) and not os.path.isfile(path)):
        return "UNREADABLE", b"", 0
    try:
        scr_mod = sys.modules.get("tools.orchestration.senior_code_review") or sys.modules.get("senior_code_review")
        open_fn = getattr(scr_mod, "open", open) if scr_mod is not None else open
        with open_fn(path, "rb") as file:
            size = os.fstat(file.fileno()).st_size
            content = file.read(limit)
    except FileNotFoundError:
        return "VANISHED", b"", 0
    except OSError:
        return "UNREADABLE", b"", 0
    if b"\x00" in content[:8192]:
        return "BINARY", content, size
    return ("PARTIAL" if len(content) < size else "REVIEWED"), content, size


def build_untracked_file_diff(
    repo_dir: str,
    max_bytes: int = 262144,
    coverage: Optional[List[_UntrackedDiffCoverage]] = None,
    dispositions: Optional[List[DiffCoverageEntry]] = None,
) -> str:
    """Synthesizes unified diff chunks for untracked non-ignored files in a git repo."""
    sp = _resolve_subprocess()
    try:
        ls_res = sp.run(
            ["git", "ls-files", "-z", "--others", "--exclude-standard"],
            cwd=repo_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="ignore",
            timeout=10.0,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        if dispositions is not None:
            raise RuntimeError("Cannot enumerate untracked review paths") from exc
        return ""
    if ls_res.returncode != 0:
        if dispositions is not None:
            raise RuntimeError("Cannot enumerate untracked review paths")
        return ""

    chunks: List[str] = []
    for rel in ls_res.stdout.split("\x00"):
        if not rel:
            continue
        status, raw_bytes, total_bytes = _read_untracked_review_path(repo_dir, rel, max_bytes)
        if dispositions is not None:
            blob_oid = _review_blob_oid(repo_dir, rel) if status == "BINARY" else None
            dispositions.append(DiffCoverageEntry(rel, status, blob_oid=blob_oid))
        if status not in ("REVIEWED", "PARTIAL"):
            continue
        text = raw_bytes.decode("utf-8", errors="replace")
        lines = text.splitlines()
        if coverage is not None:
            coverage.append(_UntrackedDiffCoverage(
                rel_path=rel,
                truncated=len(raw_bytes) < total_bytes,
                reviewed_bytes=len(raw_bytes), total_bytes=total_bytes,
            ))
        if not lines:
            continue
        source = f"a/{rel}"
        destination = f"b/{rel}"
        if any(char.isspace() or char in ('"', "\\") for char in rel):
            source = json.dumps(source, ensure_ascii=False)
            destination = json.dumps(destination, ensure_ascii=False)
        header = (
            f"diff --git {source} {destination}\n"
            "new file mode 100644\n"
            "--- /dev/null\n"
            f"+++ {destination}\n"
            f"@@ -0,0 +1,{len(lines)} @@\n"
        )
        body = "\n".join(f"+{ln}" for ln in lines)
        chunks.append(header + body + "\n")
    return "".join(chunks)


def _tracked_diff_coverage(repo_dir: str, args: List[str]) -> List[DiffCoverageEntry]:
    sp = _resolve_subprocess()

    def fields(*flags: str) -> List[str]:
        return str(
            sp.check_output(
                ["git", "diff", *flags, "-z", *args], cwd=repo_dir,
                encoding="utf-8", errors="replace", timeout=30,
            )
        ).split("\x00")

    binary = set()
    stats = iter(fields("--numstat"))
    for item in stats:
        if not item:
            continue
        added, removed, path = item.split("\t", 2)
        if not path:
            next(stats)
            path = next(stats)
        if added == removed == "-":
            binary.add(path)

    coverage = []
    paths = iter(fields("--raw", "--no-abbrev"))
    for record in paths:
        if not record:
            continue
        _, _, old_oid, new_oid, code = record.split()
        path = next(paths)
        previous_path = None
        if code.startswith(("R", "C")):
            previous_path, path = path, next(paths)
        status = "BINARY" if path in binary else {
            "D": "DELETED", "R": "RENAMED", "C": "COPIED",
        }.get(code[0], "REVIEWED")
        blob_oid = None
        if status == "BINARY":
            blob_oid = old_oid if code == "D" else new_oid
            if not blob_oid.strip("0"):
                blob_oid = _review_blob_oid(repo_dir, path)
        coverage.append(DiffCoverageEntry(path, status, previous_path, blob_oid))
    return coverage


def get_git_diff(
    repo_dir: str,
    target: str = "uncommitted",
    *,
    untracked_coverage: Optional[List[_UntrackedDiffCoverage]] = None,
    dispositions: Optional[List[DiffCoverageEntry]] = None,
) -> str:
    """Retrieves git diff based on target: uncommitted (HEAD + untracked), staged, or branch/ref."""
    sp = _resolve_subprocess()
    cmd = ["git", "diff", "HEAD"]
    if target == "staged":
        cmd = ["git", "diff", "--cached"]
    elif target != "uncommitted":
        cmd = ["git", "diff", target]

    # Verify target directory is a valid git repository
    try:
        check_repo = sp.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=repo_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=20.0
        )
        if check_repo.returncode != 0:
            sys.stderr.write(f"[SENIOR-REVIEW] Notice: '{repo_dir}' is not a git repository. Review skipped.\n")
            return ""
    except Exception as e:
        sys.stderr.write(f"[SENIOR-REVIEW] Git check failed: {e}\n")
        return ""

    try:
        res = sp.run(
            cmd,
            cwd=repo_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="ignore",
            check=False,
            timeout=30.0
        )
        if res.returncode != 0:
            err_msg = res.stderr.strip() or f"git diff exited with return code {res.returncode}"
            sys.stderr.write(f"[SENIOR-REVIEW] Error running git diff: {err_msg}\n")
            raise RuntimeError(f"git diff failed: {err_msg}")
        diff_out = res.stdout
        if dispositions is not None:
            dispositions.extend(_tracked_diff_coverage(repo_dir, cmd[2:]))
        if target == "uncommitted":
            untracked_diff = build_untracked_file_diff(repo_dir, coverage=untracked_coverage, dispositions=dispositions)
            if untracked_diff:
                if diff_out and not diff_out.endswith("\n"):
                    diff_out += "\n"
                diff_out += untracked_diff
        return diff_out
    except subprocess.TimeoutExpired as te:
        sys.stderr.write(f"[SENIOR-REVIEW] Git diff timed out after 30s: {te}\n")
        raise RuntimeError(f"git diff timed out: {te}")
    except Exception as e:
        sys.stderr.write(f"[SENIOR-REVIEW] Git diff error: {e}\n")
        raise


def _unquote_git_path(raw: str) -> str:
    text = raw.strip()
    if len(text) >= 2 and text.startswith('"') and text.endswith('"'):
        text = text[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return text[2:] if text.startswith(("a/", "b/")) else text


def parse_diff(diff_text: str) -> List[Dict[str, Any]]:
    """Parses unified diff output into file hunks and added lines."""
    files: List[Dict[str, Any]] = []
    current_file: Optional[Dict[str, Any]] = None
    current_hunk_line = 0
    in_hunk = False

    file_header_re = re.compile(r'^diff --git ("a/.+?"|a/.+?) ("b/.+?"|b/.+)$')
    hunk_header_re = re.compile(r'^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@')

    for line in diff_text.splitlines():
        fm = file_header_re.match(line)
        if fm:
            current_file = {
                "path": _unquote_git_path(fm.group(2)),
                "added_lines": [],  # (line_no, line_content)
                "removed_lines": []
            }
            files.append(current_file)
            in_hunk = False
            continue

        if line.startswith("diff --git "):
            current_file = None
            in_hunk = False
            continue
        if not current_file:
            continue
        if not in_hunk and line.startswith(("+++ b/", '+++ "b/')):
            current_file["path"] = _unquote_git_path(line[4:])

        hm = hunk_header_re.match(line)
        if hm:
            current_hunk_line = int(hm.group(1))
            in_hunk = True
            continue

        if not in_hunk:
            continue
        if line.startswith("\\"):
            continue
        if line.startswith("+") and not line.startswith("+++"):
            current_file["added_lines"].append((current_hunk_line, line[1:]))
            current_hunk_line += 1
        elif line.startswith("-") and not line.startswith("---"):
            current_file["removed_lines"].append(line[1:])
        else:
            current_hunk_line += 1

    return files


_NESTING_NODES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try)


def _is_swallowed_handler_body(body: List[ast.stmt]) -> bool:
    if not body:
        return False
    for stmt in body:
        if isinstance(stmt, ast.Pass):
            continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis:
            continue
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and stmt.targets[0].id == "_"
        ):
            continue
        return False
    return True


def _is_mutable_default(node: Optional[ast.AST]) -> bool:
    if node is None:
        return False
    if isinstance(node, (ast.List, ast.Dict, ast.Set)):
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("list", "dict", "set"):
        return True
    return False


def _is_time_time_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "time"
        and node.func.attr == "time"
        and not node.args
    )


def _max_control_nesting(node: ast.AST, depth: int = 0) -> Tuple[int, int]:
    """Returns (max_depth, deepest_lineno) of control-flow nesting inside node."""
    best_depth = depth
    best_line = getattr(node, "lineno", 1)
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        child_depth = depth + 1 if isinstance(child, _NESTING_NODES) else depth
        sub_depth, sub_line = _max_control_nesting(child, child_depth)
        if sub_depth > best_depth:
            best_depth = sub_depth
            best_line = sub_line
    return best_depth, best_line


def _is_optional_import_handler(try_node: ast.Try, handler: ast.ExceptHandler) -> bool:
    """True when handler catches only ImportError/ModuleNotFoundError for import-only try body."""
    if not try_node.body or not all(isinstance(stmt, (ast.Import, ast.ImportFrom)) for stmt in try_node.body):
        return False
    exc_type = handler.type
    if isinstance(exc_type, ast.Name):
        return exc_type.id in ("ImportError", "ModuleNotFoundError")
    if isinstance(exc_type, ast.Tuple) and exc_type.elts:
        return all(
            isinstance(el, ast.Name) and el.id in ("ImportError", "ModuleNotFoundError")
            for el in exc_type.elts
        )
    return False


def _collect_benign_optional_import_handlers(tree: ast.AST) -> Set[int]:
    """Returns ids of ExceptHandler nodes that are pure optional-import guards."""
    benign: Set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            for handler in node.handlers:
                if _is_optional_import_handler(node, handler):
                    benign.add(id(handler))
    return benign


def _check_ast_except_handler(
    node: ast.ExceptHandler,
    path: str,
    mapped_line: int,
    raw_line: str,
    existing_swallowed_lines: Set[Tuple[str, int]],
    benign_handler_ids: Optional[Set[int]] = None,
) -> Optional[Finding]:
    if "synapse-ignore: SWALLOWED_EXCEPTION" in raw_line:
        return None
    if benign_handler_ids and id(node) in benign_handler_ids:
        return None
    if not _is_swallowed_handler_body(node.body) or (path, mapped_line) in existing_swallowed_lines:
        return None
    existing_swallowed_lines.add((path, mapped_line))
    return Finding(
        severity="Must fix",
        title="Swallowed exception / empty catch block (multi-line AST)",
        file_path=path,
        line_no=mapped_line,
        what_is="A multi-line except handler that silently suppresses exceptions.",
        problem="Silent failures hide root causes and corrupt downstream state.",
        fix="Log the exception with context or re-raise a specific domain error.",
        if_skipped="Failures vanish silently in production and CI.",
    )


def _check_ast_function_def(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    path: str,
    mapped_line: int,
    map_line_fn: Any,
    check_defaults: bool = True,
) -> List[Finding]:
    found: List[Finding] = []
    if check_defaults:
        defaults = list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]
        if any(_is_mutable_default(d) for d in defaults):
            found.append(
                Finding(
                    severity="Must fix",
                    title=f"Mutable default argument in function '{node.name}'",
                    file_path=path,
                    line_no=mapped_line,
                    what_is=f"Function '{node.name}' uses a mutable list/dict/set literal as a default argument.",
                    problem="Mutable defaults are shared across invocations, causing cross-call state corruption.",
                    fix="Default to None and initialize the collection inside the function body.",
                    if_skipped="Intermittent state leakage bugs across calls and test runs.",
                )
            )
    max_depth, deep_line = _max_control_nesting(node)
    if max_depth > 4:
        found.append(
            Finding(
                severity="Should fix",
                title=f"Deep nesting ({max_depth} levels) in '{node.name}' (simplify)",
                file_path=path,
                line_no=map_line_fn(deep_line),
                what_is=f"Function '{node.name}' nests control-flow blocks {max_depth} levels deep (> 4).",
                problem="Deeply nested branches increase cognitive load and hide edge-case bugs.",
                fix="Flatten with early-return guard clauses or extract a focused helper.",
                if_skipped="Maintenance complexity and branch bugs accumulate.",
            )
        )
    return found


def _check_ast_call_and_clock(
    node: ast.AST,
    path: str,
    mapped_line: int,
    is_test_file: bool,
) -> Optional[Finding]:
    if isinstance(node, ast.Call) and not is_test_file:
        is_shell_true = any(
            kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
            for kw in node.keywords
        )
        if is_shell_true:
            return Finding(
                severity="Must fix",
                title="Dangerous subprocess call with shell=True",
                file_path=path,
                line_no=mapped_line,
                what_is="A subprocess invocation with shell=True enabled.",
                problem="Passing untrusted input to a shell enables OS command injection.",
                fix="Pass an explicit argv list with shell=False (default).",
                if_skipped="Command injection vulnerability on untrusted inputs.",
            )
        if isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
            return Finding(
                severity="Must fix",
                title=f"Dynamic code execution via {node.func.id}()",
                file_path=path,
                line_no=mapped_line,
                what_is=f"Call to Python builtin {node.func.id}() in production code.",
                problem="Arbitrary code execution breaks security trust boundaries.",
                fix="Replace with ast.literal_eval(), explicit dispatch maps, or structured parsers.",
                if_skipped="Remote/local code execution exposure.",
            )
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Sub, ast.Add)):
        if _is_time_time_call(node.left) or _is_time_time_call(node.right):
            return Finding(
                severity="Should fix",
                title="Non-monotonic wall-clock time.time() used for duration/timeout",
                file_path=path,
                line_no=mapped_line,
                what_is="Arithmetic on time.time() for elapsed duration or timeout deadline.",
                problem="Wall-clock time can jump backwards on NTP/DST sync, causing timeout bugs.",
                fix="Use time.monotonic() or time.perf_counter() for elapsed durations and deadlines.",
                if_skipped="Timeouts can hang or expire prematurely during clock adjustments.",
            )
    return None


def _python_string_literal_lines(abs_path: str) -> Set[int]:
    """Returns 1-based line numbers inside multi-line Python string literals on disk."""
    if not os.path.isfile(abs_path):
        return set()
    try:
        tree = ast.parse(Path(abs_path).read_text(encoding="utf-8", errors="replace"), filename=abs_path)
    except (OSError, SyntaxError):
        return set()
    lit_lines: Set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            start = getattr(node, "lineno", 0)
            end = getattr(node, "end_lineno", start) or start
            if end > start:
                lit_lines.update(range(start, end + 1))
    return lit_lines


def _collect_referenced_names(tree: ast.AST) -> Set[str]:
    """Collects identifier references across AST names, attributes, and string type annotations."""
    refs: Set[str] = set()
    ident_re = re.compile(r"\b([A-Za-z_]\w*)\b")
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            refs.add(node.id)
            continue
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            refs.add(node.value.id)
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            refs.update(ident_re.findall(node.value))
    return refs


def _check_unused_added_imports(
    tree: ast.AST,
    path: str,
    path_lower: str,
    source_lines: List[str],
    is_added: Callable[[int], bool],
    map_line: Callable[[int], int],
) -> List[Finding]:
    """Reports unused top-level imports introduced in added lines (skips __init__.py and ignore pragmas)."""
    findings: List[Finding] = []
    if os.path.basename(path_lower) == "__init__.py":
        return findings
    ref_names = _collect_referenced_names(tree)
    for node in getattr(tree, "body", []):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        lineno = getattr(node, "lineno", 0)
        if not lineno or not is_added(lineno):
            continue
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            continue
        raw_line = source_lines[lineno - 1] if 1 <= lineno <= len(source_lines) else ""
        if "# noqa" in raw_line or "# synapse-ignore" in raw_line:
            continue
        for alias in node.names:
            if alias.name == "*":
                continue
            bound = alias.asname or alias.name.split(".")[0]
            if bound not in ref_names:
                findings.append(
                    Finding(
                        severity="Nice to have",
                        title=f"Unused import '{bound}' (simplify)",
                        file_path=path,
                        line_no=map_line(lineno),
                        what_is=f"Added import '{bound}' is never referenced in '{path}'.",
                        problem="Unused imports add dead symbols and slow down module loading.",
                        fix=f"Remove unused import '{bound}'.",
                        if_skipped="Dead imports accumulate clutter across diffs.",
                    )
                )
    return findings


def _analyze_python_ast_added(
    path: str,
    added_lines: List[Tuple[int, str]],
    repo_dir: str,
    existing_swallowed_lines: Set[Tuple[str, int]],
) -> List[Finding]:
    """Runs AST-backed multi-line anti-pattern and 4-Angle simplify checks on added Python code."""
    if not added_lines:
        return []

    abs_path = os.path.join(repo_dir, path)
    added_line_nums: Set[int] = {ln for ln, _ in added_lines}
    line_lookup: Optional[List[int]] = None
    source_lines: List[str] = []

    if os.path.isfile(abs_path):
        try:
            source = Path(abs_path).read_text(encoding="utf-8", errors="replace")
            source_lines = source.splitlines()
            tree = ast.parse(source, filename=path)
        except (OSError, SyntaxError):
            return []
    else:
        snippet = "\n".join(txt for _, txt in added_lines)
        source_lines = [txt for _, txt in added_lines]
        line_lookup = [ln for ln, _ in added_lines]
        try:
            tree = ast.parse(snippet, filename=path)
        except SyntaxError:
            return []

    def _map_line(ast_lineno: int) -> int:
        if line_lookup is not None and 1 <= ast_lineno <= len(line_lookup):
            return line_lookup[ast_lineno - 1]
        return ast_lineno

    def _is_added(ast_lineno: int) -> bool:
        return True if line_lookup is not None else ast_lineno in added_line_nums

    def _span_touched(node: ast.AST) -> bool:
        if line_lookup is not None:
            return True
        start = getattr(node, "lineno", 0)
        end = getattr(node, "end_lineno", start) or start
        return any(start <= ln <= end for ln in added_line_nums)

    ast_findings: List[Finding] = []
    path_lower = path.lower()
    is_test_file = (
        "test" in os.path.basename(path_lower)
        or path_lower.startswith("tests/")
        or "/tests/" in path_lower
    )

    benign_import_handlers = _collect_benign_optional_import_handlers(tree)
    for node in ast.walk(tree):
        lineno = getattr(node, "lineno", 0)
        if not lineno:
            continue
        mapped_line = _map_line(lineno)
        raw_line = source_lines[lineno - 1] if 1 <= lineno <= len(source_lines) else ""

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if _span_touched(node):
                ast_findings.extend(
                    _check_ast_function_def(
                        node,
                        path,
                        mapped_line,
                        _map_line,
                        check_defaults=_is_added(lineno),
                    )
                )
            continue

        if not _is_added(lineno):
            continue

        if isinstance(node, ast.ExceptHandler):
            finding = _check_ast_except_handler(
                node,
                path,
                mapped_line,
                raw_line,
                existing_swallowed_lines,
                benign_handler_ids=benign_import_handlers,
            )
            if finding is not None:
                ast_findings.append(finding)
        else:
            finding = _check_ast_call_and_clock(node, path, mapped_line, is_test_file)
            if finding is not None:
                ast_findings.append(finding)

    # 4-Angle simplify: unused top-level imports in added code (skip __init__.py & noqa/synapse-ignore)
    ast_findings.extend(
        _check_unused_added_imports(tree, path, path_lower, source_lines, _is_added, _map_line)
    )

    if is_test_file:
        src_for_taut = "\n".join(source_lines)
        for t_line, stmt_str, reason in AstTautologyAnalyzer(flag_true_tautologies=True).analyze_source(src_for_taut):
            if _is_added(t_line):
                ast_findings.append(
                    Finding(
                        severity="Must fix",
                        title="Tautological test assertion detected (Truth Anchor violation)",
                        file_path=path,
                        line_no=_map_line(t_line),
                        what_is=f"Assertion '{stmt_str}' is statically tautological ({reason}).",
                        problem="Tautological assertions create fake passes or forced failures unrelated to behavior.",
                        fix="Assert real domain outputs produced by the code under test.",
                        if_skipped="Test suite provides false confidence and violates Invariant 2.",
                    )
                )

    return ast_findings

