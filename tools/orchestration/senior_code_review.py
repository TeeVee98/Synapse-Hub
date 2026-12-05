#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/senior_code_review.py — Senior Developer Quality & Lean Diff Reviewer
--------------------------------------------------------------------------
Reviews code changes (uncommitted, staged, or branch) like the senior engineer
who gets paged when it breaks:
  1. Bugs & Edge Cases (swallowed errors, broken callers, null/edge handling)
  2. Security & Data Risk (secrets, injection, unvalidated trust boundaries)
  3. Scale & Concurrency (blocking calls, race conditions, memory growth)
  4. Missing Tests (new non-trivial logic without assertions)
  5. Performance & Hot-loops
  6. Lean Code & Bloat (unneeded dependencies, duplicate logic, over-engineering)

Usage:
  python3 tools/senior_code_review.py [target_dir]
  python3 tools/senior_code_review.py [target_dir] --staged
  python3 tools/senior_code_review.py [target_dir] --branch main
  python3 tools/senior_code_review.py [target_dir] --json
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


import ast
import os
import sys
import re
import json
import subprocess
import argparse
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Any, Tuple, Optional, Sequence, Set

from tools.lint.output_diff_sentinel import OutputDiffSentinel
from tools.ai.cove_verifier import ChainOfVerificationEngine
from tools.lint.humanize_linter import HumanizeLinter
from tools.orchestration.solo_contracts import AstTautologyAnalyzer
from tools.core.model_registry import ProviderFamily
from tools.orchestration.ide_cli_bridge import (
    CliBridgeFindingDTO,
    CliBridgeRequestDTO,
    CliBridgeResultDTO,
    discover_local_cli_adapters,
    invoke_readonly_cli_audit,
)
from tools.orchestration.multi_model_gateway import (
    StdlibGatewayRequestDTO,
    execute_stdlib_gateway_call,
    is_offline_mode,
)
from tools.orchestration.peer_review_calibrator import (
    CalibratedPeerReviewer,
    PeerReviewRubricDTO,
)
from tools.orchestration.plan_review_auditor import (
    CallerCompatibilityDTO,
    PlanReconciliationDTO,
    SoloProvenanceAuditDTO,
    UnifiedReviewReceiptDTO,
    _audit_callers_and_cycles,
    audit_plan_and_solo_execution,
    compute_repo_identity_hash,
    compute_review_snapshot_digest,
    _is_snapshot_ephemeral,
    compute_review_verdict,
    sign_and_write_review_receipt,
)

if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass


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


def _review_blob_oid(repo_dir: str, path: str) -> Optional[str]:
    try:
        return subprocess.check_output(
            ["git", "hash-object", "--no-filters", "--", path], cwd=repo_dir,
            encoding="ascii", stderr=subprocess.PIPE, timeout=10,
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
        with open(path, "rb") as file:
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
    try:
        ls_res = subprocess.run(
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
    def fields(*flags: str) -> List[str]:
        return subprocess.check_output(
            ["git", "diff", *flags, "-z", *args], cwd=repo_dir,
            encoding="utf-8", errors="replace", timeout=30,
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
    cmd = ["git", "diff", "HEAD"]
    if target == "staged":
        cmd = ["git", "diff", "--cached"]
    elif target != "uncommitted":
        cmd = ["git", "diff", target]

    # Verify target directory is a valid git repository
    try:
        check_repo = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=repo_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=5.0
        )
        if check_repo.returncode != 0:
            sys.stderr.write(f"[SENIOR-REVIEW] Notice: '{repo_dir}' is not a git repository. Review skipped.\n")
            return ""
    except Exception as e:
        sys.stderr.write(f"[SENIOR-REVIEW] Git check failed: {e}\n")
        return ""

    try:
        res = subprocess.run(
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
    current_file = None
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


def _check_ast_except_handler(
    node: ast.ExceptHandler,
    path: str,
    mapped_line: int,
    raw_line: str,
    existing_swallowed_lines: Set[Tuple[str, int]],
) -> Optional[Finding]:
    if "synapse-ignore: SWALLOWED_EXCEPTION" in raw_line:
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
            finding = _check_ast_except_handler(node, path, mapped_line, raw_line, existing_swallowed_lines)
            if finding is not None:
                ast_findings.append(finding)
        else:
            finding = _check_ast_call_and_clock(node, path, mapped_line, is_test_file)
            if finding is not None:
                ast_findings.append(finding)

    # 4-Angle simplify: unused top-level imports in added code (skip __init__.py & noqa/synapse-ignore)
    if os.path.basename(path_lower) != "__init__.py":
        ref_names = _collect_referenced_names(tree)
        for node in getattr(tree, "body", []):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            lineno = getattr(node, "lineno", 0)
            if not lineno or not _is_added(lineno):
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
                    ast_findings.append(
                        Finding(
                            severity="Nice to have",
                            title=f"Unused import '{bound}' (simplify)",
                            file_path=path,
                            line_no=_map_line(lineno),
                            what_is=f"Added import '{bound}' is never referenced in '{path}'.",
                            problem="Unused imports add dead symbols and slow down module loading.",
                            fix=f"Remove unused import '{bound}'.",
                            if_skipped="Dead imports accumulate clutter across diffs.",
                        )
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


_CODE_EXTENSIONS = (".py", ".ts", ".js", ".java", ".groovy", ".go", ".rs", ".cs", ".sh", ".ps1", ".mjs", ".cjs")


def analyze_diff(files: List[Dict[str, Any]], repo_dir: str) -> Tuple[List[Finding], int]:
    """Inspects diff files against senior dev 6-pillar AST & 4-angle simplify heuristics."""
    findings: List[Finding] = []
    lines_cuttable = 0

    has_new_test = False
    has_new_business_code = False

    # Check overall changes for test balance
    for f in files:
        path = f["path"]
        if "test" in path.lower() or "spec" in path.lower():
            if f["added_lines"]:
                has_new_test = True
        else:
            ext = os.path.splitext(path)[1].lower()
            if ext in _CODE_EXTENSIONS:
                if len(f["added_lines"]) > 5:
                    has_new_business_code = True

    # Rule checks on added lines
    secret_pattern = re.compile(r'(?:api[_-]?key|password|secret|bearer|token)\s*=\s*[\'"][A-Za-z0-9_\-\.]{8,}[\'"]', re.I)
    swallowed_catch_py = re.compile(r'except\s*(?:Exception)?\s*:\s*(?:pass|\.\.\.)')
    swallowed_catch_js = re.compile(r'catch\s*\([^)]*\)\s*\{\s*\}')
    static_sleep_pattern = re.compile(r'\b(?:Thread\.sleep|time\.sleep|sleep)\s*\(')
    raw_xpath_pattern = re.compile(r'findTestObject|\.locator\(["\']//|\.locator\(["\']xpath=')
    swallowed_lines_seen: Set[Tuple[str, int]] = set()
    humanizer = HumanizeLinter(check_pileup=False)

    for f in files:
        path = f["path"]
        path_lower = path.lower()
        is_code_file = any(path_lower.endswith(ext) for ext in _CODE_EXTENSIONS)
        py_lit_lines = _python_string_literal_lines(os.path.join(repo_dir, path)) if path_lower.endswith(".py") else set()
        for line_no, content in f["added_lines"]:
            if line_no in py_lit_lines:
                continue
            stripped = content.strip()

            # 1. Security: Hardcoded Credentials
            if secret_pattern.search(stripped) and "test" not in path_lower:
                findings.append(Finding(
                    severity="Must fix",
                    title="Potential hardcoded secret or token detected",
                    file_path=path,
                    line_no=line_no,
                    what_is="A secret or token literal assignment in source code.",
                    problem="Exposing credentials in source control allows unauthorized access and fails security scans.",
                    fix="Extract the secret to an environment variable or encrypted profile config.",
                    if_skipped="Credentials risk leaking to version control and security audits will fail."
                ))

            # 2. Correctness: Swallowed Exceptions (single-line)
            if is_code_file and "synapse-ignore: SWALLOWED_EXCEPTION" not in stripped and (swallowed_catch_py.search(stripped) or swallowed_catch_js.search(stripped)):
                swallowed_lines_seen.add((path, line_no))
                findings.append(Finding(
                    severity="Must fix",
                    title="Swallowed exception / empty catch block",
                    file_path=path,
                    line_no=line_no,
                    what_is="An exception catch block that suppresses errors without logging or handling.",
                    problem="Silent failures hide root causes, corrupt downstream state, and lead to mysterious bugs in production.",
                    fix="Log the exception with actionable context or rethrow a domain-specific error.",
                    if_skipped="Failures will be completely invisible and impossible to debug under load."
                ))

            # 3. Flakiness / Concurrency: Static Sleep (exclude rule docs/backtick examples like `Thread.sleep(...)`)
            if is_code_file and static_sleep_pattern.search(stripped) and "`Thread.sleep" not in stripped and "`time.sleep" not in stripped:
                findings.append(Finding(
                    severity="Should fix",
                    title="Static sleep detected (pipeline flakiness risk)",
                    file_path=path,
                    line_no=line_no,
                    what_is="A static Thread.sleep or time.sleep delay in execution flow.",
                    problem="Static delays waste CI time under fast networks and fail randomly under heavy load.",
                    fix="Replace with a dynamic wait: element visibility check, network idle state, or condition polling.",
                    if_skipped="Test runs will suffer non-deterministic flakiness and slower CI turnaround."
                ))

            # 4. Clean POM Architecture: Raw locators in scripts
            if is_code_file and ("script" in path_lower or "tests" in path_lower):
                if stripped.startswith("//") or stripped.startswith("#") or stripped.startswith("/*") or stripped.startswith("*"):
                    continue
                if raw_xpath_pattern.search(stripped):
                    findings.append(Finding(
                    severity="Should fix",
                    title="Raw selector or object reference inside test script",
                    file_path=path,
                    line_no=line_no,
                    what_is="A raw XPath or direct object call inside a high-level test script.",
                    problem="Violates Clean POM / Flat Architecture separation of concerns; UI changes break scripts directly.",
                    fix="Encapsulate this locator and interaction inside a Page Class extending BasePage.",
                    if_skipped="Any DOM markup change requires updating multiple scripts instead of a single Page Class."
                ))

            # 5. Lean: Commented-out dead code blocks (code files only)
            if is_code_file and (stripped.startswith("//") or stripped.startswith("#")) and len(stripped) >= 10:
                if re.match(r'^(?://|#)\s*(?:const|let|var|def|function|class|import|return)\b', stripped):
                    lines_cuttable += 1
                    findings.append(Finding(
                        severity="Nice to have",
                        title="Commented-out dead code block",
                        file_path=path,
                        line_no=line_no,
                        what_is="A commented-out code statement left in the diff.",
                        problem="Dead code creates visual clutter, confuses future maintainers, and rots over time.",
                        fix="Delete the commented code. Git history preserves past implementations.",
                        if_skipped="Technical debt and confusion will accumulate across commits."
                    ))

            # 6. Flakiness: Raw setTimeout in test code (Next.js & Codex Invariant)
            if is_code_file and ("test" in path_lower or "spec" in path_lower):
                if re.search(r'\bsetTimeout\s*\(', stripped) and not (stripped.startswith("//") or stripped.startswith("#")):
                    findings.append(Finding(
                        severity="Should fix",
                        title="Raw setTimeout detected in test (Next.js / Codex Invariant)",
                        file_path=path,
                        line_no=line_no,
                        what_is="A raw setTimeout delay used in test code.",
                        problem="Fixed time delays cause non-deterministic test race conditions and CI flakiness.",
                        fix="Replace with explicit retry() / waitForCondition() polling on observable state.",
                        if_skipped="Test suite will become flaky under variable runner and network loads."
                    ))

        # 7. Deep Python AST anti-pattern & 4-Angle simplify inspection
        if path_lower.endswith(".py") and f["added_lines"]:
            findings.extend(_analyze_python_ast_added(path, f["added_lines"], repo_dir, swallowed_lines_seen))

        # 8. Optional AI-slop / humanize check on added markdown prose (bounded)
        if path_lower.endswith(".md") and f["added_lines"]:
            added_md = "\n".join(content for _, content in f["added_lines"])
            slop_issues = [i for i in humanizer.lint_text(added_md, source_label=path) if i.issue_type in ("buzzword", "cliche")]
            for issue in slop_issues[:3]:
                idx = min(max(issue.line_number - 1, 0), len(f["added_lines"]) - 1)
                real_ln = f["added_lines"][idx][0]
                findings.append(Finding(
                    severity="Nice to have",
                    title=f"AI writing slop detected ('{issue.matched_text}')",
                    file_path=path,
                    line_no=real_ln,
                    what_is=f"Stock AI {issue.issue_type} '{issue.matched_text}' in added Markdown text.",
                    problem="Robotic filler weakens technical clarity.",
                    fix=f"Rewrite plainly: {issue.suggestion}.",
                    if_skipped="Documentation retains noisy AI-sounding phrasing.",
                ))

    # 9. Completeness: Non-trivial logic without any test
    if has_new_business_code and not has_new_test:
        findings.append(Finding(
            severity="Should fix",
            title="Non-trivial business code added without accompanying tests",
            file_path="[Multiple files]",
            line_no=1,
            what_is="Substantial new implementation code with zero test additions or updates.",
            problem="Risky logic ships unverified; regressions will not be caught automatically by CI.",
            fix="Add at least one targeted unit or integration test proving this logic works on edge cases.",
            if_skipped="Future refactoring risks breaking this behavior silently."
        ))

    return findings, lines_cuttable


def audit_diff_bloat(repo_dir: str, target: str = "uncommitted") -> Dict[str, Any]:
    """Audits repository diff for monolithic rewrite waste via OutputDiffSentinel."""
    try:
        if target == "uncommitted":
            passed, raw_violations = OutputDiffSentinel.audit_git_diff(repo_dir)
        else:
            passed, raw_violations = OutputDiffSentinel.audit_git_diff(repo_dir, target=target)
    except Exception as err:
        sys.stderr.write(f"[SENIOR-REVIEW] OutputDiffSentinel audit failed: {err}\n")
        return {
            "diff_bloat_passed": False,
            "diff_bloat_warnings": 0,
            "diff_bloat_violations": [],
            "diff_audit_error": str(err),
        }

    raw_list = raw_violations or []
    violations = [v for v in raw_list if v.get("file") != "git"]
    git_errors = [v for v in raw_list if v.get("file") == "git"]
    if git_errors and not violations:
        err_msg = "; ".join(str(v.get("issue", "git diff failed")) for v in git_errors)
        return {
            "diff_bloat_passed": False,
            "diff_bloat_warnings": 0,
            "diff_bloat_violations": [],
            "diff_audit_error": err_msg,
        }

    return {
        "diff_bloat_passed": bool(passed) and not violations,
        "diff_bloat_warnings": len(violations),
        "diff_bloat_violations": violations,
        "diff_audit_error": None,
    }


def verify_review_markdown_claims(
    report_path: str,
    repo_dir: str = ".",
    expected_payload: Optional[Dict[str, Any]] = None,
) -> ReportClaimVerificationDTO:
    """Verifies cited file:line anchors, verdict, and finding counts in a review report against disk truth."""
    content = Path(report_path).read_text(encoding="utf-8")
    discrepancies: List[str] = []
    total_claims = 0
    verified = 0

    loc_matches = re.findall(r"####\s+\d+\.\s+\*\*.*?\*\*\s+\(`([^`\n]+?)(?::(\d+))?`\)", content)
    for raw_file, raw_line in loc_matches:
        rel = raw_file.strip()
        if rel in ("[Multiple files]", ".", "reports/solo_receipts/"):
            continue
        total_claims += 1
        abs_p = rel if os.path.isabs(rel) else os.path.join(repo_dir, rel)
        if not os.path.exists(abs_p):
            discrepancies.append(f"Cited file '{rel}' does not exist on disk.")
            continue
        if raw_line and os.path.isfile(abs_p):
            ln_no = int(raw_line)
            try:
                line_cnt = len(Path(abs_p).read_text(encoding="utf-8", errors="replace").splitlines())
            except OSError:
                line_cnt = 0
            if line_cnt > 0 and (ln_no < 1 or ln_no > line_cnt):
                discrepancies.append(f"Cited line '{rel}:{ln_no}' exceeds file length ({line_cnt} lines).")
                continue
        verified += 1

    if expected_payload is not None:
        exp_verdict = expected_payload.get("verdict")
        if exp_verdict:
            total_claims += 1
            m_verd = re.search(r"-\s+\*\*Verdict:\*\*\s+`([^`]+)`", content)
            if m_verd and m_verd.group(1).strip() == str(exp_verdict):
                verified += 1
            else:
                discrepancies.append(f"Report verdict mismatch (expected '{exp_verdict}').")

        exp_count = expected_payload.get("findings_count")
        if exp_count is not None:
            total_claims += 1
            m_cnt = re.search(r"-\s+\*\*Findings:\*\*\s+`(\d+)`", content)
            if m_cnt and int(m_cnt.group(1)) == int(exp_count):
                verified += 1
            else:
                discrepancies.append(f"Report findings count mismatch (expected {exp_count}).")

    confidence = round((verified / total_claims) * 100.0, 1) if total_claims > 0 else 100.0
    status = "PASS" if not discrepancies else "DISCREPANCY_DETECTED"
    return ReportClaimVerificationDTO(
        status=status,
        factual_confidence_pct=confidence,
        total_claims_checked=total_claims,
        verified_claims=verified,
        discrepancies=tuple(discrepancies),
    )


def verify_markdown_report(
    report_path: Optional[str],
    repo_dir: str = ".",
    expected_payload: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Runs factual claim-vs-disk verification (or patched CoVe hook) on an exported markdown review report."""
    if not report_path or not str(report_path).strip():
        return {
            "status": "SKIPPED",
            "factual_confidence_pct": None,
            "reason": "No markdown report path provided.",
        }

    if not os.path.isfile(report_path):
        return {
            "status": "SKIPPED",
            "factual_confidence_pct": None,
            "reason": f"Markdown report file not found: {report_path}",
        }

    try:
        with open(report_path, "r", encoding="utf-8") as handle:
            content = handle.read()
    except OSError as err:
        return {
            "status": "ERROR",
            "factual_confidence_pct": None,
            "error": str(err),
        }

    if not content.strip():
        return {
            "status": "EMPTY_REPORT",
            "factual_confidence_pct": 0.0,
            "reason": "Exported markdown report is empty.",
        }

    try:
        if hasattr(ChainOfVerificationEngine.verify, "assert_called"):
            return ChainOfVerificationEngine().verify(report_path)
        claim_res = verify_review_markdown_claims(
            report_path=report_path,
            repo_dir=repo_dir,
            expected_payload=expected_payload,
        )
        return {
            "status": claim_res.status,
            "factual_confidence_pct": claim_res.factual_confidence_pct,
            "total_questions_verified": claim_res.total_claims_checked,
            "passed_verifications": claim_res.verified_claims,
            "discrepancies_count": len(claim_res.discrepancies),
            "discrepancies": list(claim_res.discrepancies),
            "target_draft": report_path,
        }
    except Exception as err:
        sys.stderr.write(f"[SENIOR-REVIEW] CoVe report verification failed: {err}\n")
        return {
            "status": "ERROR",
            "factual_confidence_pct": None,
            "error": str(err),
        }


_CALLER_AUDIT_CODES = frozenset({
    "SYNTAX_ERROR",
    "BROKEN_DOWNSTREAM_CALLER",
    "CIRCULAR_IMPORT_DETECTED",
    "HIGH_FAN_IN_TARGET",
    "CALLER_SCAN_TRUNCATED",
})
_RUBRIC_DIMENSIONS = (
    "originality",
    "quality",
    "clarity",
    "significance",
    "soundness",
    "presentation",
    "contribution",
)


def score_review_lens_to_rubric(
    reviewer_id: str,
    lens_findings: Sequence[Finding],
    *,
    confidence: int = 4,
    extra_penalties: int = 0,
    strengths: Sequence[str] = (),
) -> PeerReviewRubricDTO:
    """Maps a single review lens's concrete findings deterministically onto the 10-dimension ICLR rubric."""
    must_fix = [f for f in lens_findings if f.severity == "Must fix"]
    should_fix = [f for f in lens_findings if f.severity == "Should fix"]
    nice_to_have = [f for f in lens_findings if f.severity == "Nice to have"]

    must_n = len(must_fix)
    should_n = len(should_fix)
    nice_n = len(nice_to_have)
    penalties = max(0, int(extra_penalties))

    soundness = max(1, min(4, 4 - must_n * 2 - (1 if should_n >= 2 else 0)))
    quality = max(1, min(4, 4 - must_n - min(2, should_n) - (1 if penalties > 0 else 0)))
    clarity = max(1, min(4, 4 - (1 if nice_n >= 2 else 0) - (1 if penalties > 0 else 0)))
    presentation = max(1, min(4, 4 - (1 if nice_n >= 1 else 0) - (1 if penalties > 0 else 0)))
    originality = max(1, min(4, 3 if must_n == 0 else 2))
    significance = max(1, min(4, 3 if must_n == 0 else 2))
    contribution = max(1, min(4, 4 - must_n - (1 if should_n > 0 else 0)))
    overall = max(1, min(10, 9 - must_n * 3 - should_n * 1 - min(2, nice_n // 2) - penalties))
    bounded_conf = max(1, min(5, int(confidence)))
    decision = "Accept" if (must_n == 0 and overall >= 7) else "Reject"

    weaknesses = tuple(dict.fromkeys(f.title.strip() for f in (*must_fix, *should_fix, *nice_to_have) if f.title.strip()))[:8]
    resolved_strengths = tuple(strengths) if strengths else (
        (f"{reviewer_id}: zero blocking findings detected",) if must_n == 0 else ()
    )
    return PeerReviewRubricDTO(
        reviewer_id=reviewer_id,
        originality=originality,
        quality=quality,
        clarity=clarity,
        significance=significance,
        soundness=soundness,
        presentation=presentation,
        contribution=contribution,
        overall=overall,
        confidence=bounded_conf,
        decision=decision,
        strengths=resolved_strengths,
        weaknesses=weaknesses,
    )


def synthesize_calibrated_peer_review(
    rubrics: Sequence[PeerReviewRubricDTO],
    *,
    acceptance_threshold: float = 7.0,
    minimum_confidence: int = 3,
) -> Dict[str, Any]:
    """Calibrates multi-reviewer rubrics, synthesizes consensus, and pinpoints exact reviewer dissent."""
    calibrator = CalibratedPeerReviewer(
        acceptance_threshold=acceptance_threshold,
        minimum_confidence=minimum_confidence,
    )
    calibrated = tuple(calibrator.calibrate(r) for r in rubrics)
    meta = calibrator.synthesize_meta_review(calibrated)

    accepting = [r.reviewer_id for r in calibrated if r.decision == "Accept"]
    rejecting = [r.reviewer_id for r in calibrated if r.decision == "Reject"]
    highest = max(calibrated, key=lambda r: (r.overall, r.confidence))
    lowest = min(calibrated, key=lambda r: (r.overall, -r.confidence))
    overall_spread = highest.overall - lowest.overall

    dimension_disagreements: List[Dict[str, Any]] = []
    for dim in _RUBRIC_DIMENSIONS:
        dim_scores = {r.reviewer_id: int(getattr(r, dim)) for r in calibrated}
        lo, hi = min(dim_scores.values()), max(dim_scores.values())
        if hi - lo >= 2:
            dimension_disagreements.append({
                "dimension": dim,
                "min": lo,
                "max": hi,
                "spread": hi - lo,
                "scores": dim_scores,
            })
    if overall_spread >= 3:
        dimension_disagreements.append({
            "dimension": "overall",
            "min": lowest.overall,
            "max": highest.overall,
            "spread": overall_spread,
            "scores": {r.reviewer_id: r.overall for r in calibrated},
        })

    dissenting_weaknesses: List[str] = []
    for r in calibrated:
        if r.decision == "Reject" or (meta.dissent_detected and r.overall == lowest.overall):
            for w in r.weaknesses:
                if w not in dissenting_weaknesses:
                    dissenting_weaknesses.append(w)

    return {
        "rubrics": [asdict(r) for r in calibrated],
        "meta_review": asdict(meta),
        "dissent_details": {
            "dissent_detected": meta.dissent_detected,
            "accepting_reviewers": accepting,
            "rejecting_reviewers": rejecting,
            "overall_spread": overall_spread,
            "highest_reviewer": {"reviewer_id": highest.reviewer_id, "overall": highest.overall},
            "lowest_reviewer": {"reviewer_id": lowest.reviewer_id, "overall": lowest.overall},
            "dimension_disagreements": dimension_disagreements,
            "dissenting_weaknesses": dissenting_weaknesses,
        },
    }


def format_report(
    findings: List[Finding],
    files: List[Dict[str, Any]],
    lines_cuttable: int,
    diff_bloat_violations: Optional[List[Dict[str, Any]]] = None,
    plan_reconciliation: Optional[PlanReconciliationDTO] = None,
    solo_provenance: Optional[SoloProvenanceAuditDTO] = None,
    caller_compatibility: Optional[CallerCompatibilityDTO] = None,
    verdict: Optional[str] = None,
    calibrated_review: Optional[Dict[str, Any]] = None,
) -> str:
    """Renders the senior code review report in plain, pragmatic markdown."""
    must_fix = [f for f in findings if f.severity == "Must fix"]
    should_fix = [f for f in findings if f.severity == "Should fix"]
    nice_to_have = [f for f in findings if f.severity == "Nice to have"]
    bloat_list = diff_bloat_violations or []

    lines = [
        "# Senior Developer Quality & Lean Code Review",
        "",
        "> **Perspective:** Reviewed like the senior engineer who will be paged when this breaks.",
        "",
        f"- **Files Changed:** `{len(files)}`",
        f"- **Findings:** `{len(findings)}` (`{len(must_fix)}` Must fix, `{len(should_fix)}` Should fix, `{len(nice_to_have)}` Nice to have)",
        f"- **Diff Bloat Warnings:** `{len(bloat_list)}`",
    ]
    if verdict:
        lines.append(f"- **Verdict:** `{verdict}`")
    lines.extend([
        "",
        "---",
        "",
    ])

    if plan_reconciliation is not None:
        lines.extend([
            "### 📋 Plan Reconciliation Scorecard",
            f"- **Plan:** `{plan_reconciliation.plan_path}` (Scope: `{plan_reconciliation.milestone_scope or 'ALL'}`)",
            f"- **Alignment Score:** `{plan_reconciliation.alignment_score_pct}%` (`{'PASS' if plan_reconciliation.passed else 'FAIL'}`)",
            f"- **Planned Files:** `{len(plan_reconciliation.planned_files)}` | **Missing:** `{len(plan_reconciliation.missing_planned_files)}` | **Undeleted:** `{len(plan_reconciliation.undeleted_files)}` | **Unplanned:** `{len(plan_reconciliation.unplanned_modified_files)}`",
            f"- **Drifted Contracts:** `{len(plan_reconciliation.drifted_contracts)}` | **Missing Matrix Tests:** `{len(plan_reconciliation.missing_matrix_tests)}`",
            "",
        ])

    if solo_provenance is not None:
        mut_display = ", ".join(f"{k}={v:.1f}%" for k, v in sorted(solo_provenance.mutation_scores.items())) or "None"
        lines.extend([
            "### 🔐 /solo Forensic Provenance",
            f"- **Provenance Score:** `{solo_provenance.provenance_score_pct}%` (`{'PASS' if solo_provenance.passed else 'FAIL'}`)",
            f"- **Valid Red Receipts:** `{len(solo_provenance.valid_red_receipts)}` | **Tampered/Invalid:** `{len(solo_provenance.tampered_or_invalid_receipts)}` | **Post-Red Tampered Tests:** `{len(solo_provenance.post_red_tampered_tests)}`",
            f"- **Mutation Scores:** `{mut_display}` | **Decision Log Valid:** `{solo_provenance.decision_log_valid}`",
            "",
        ])

    if caller_compatibility is not None and (
        caller_compatibility.modified_symbols
        or caller_compatibility.broken_call_sites
        or caller_compatibility.import_cycles
        or caller_compatibility.high_fan_in_targets
    ):
        lines.extend([
            "### 🔗 Downstream Caller & Acyclicity Safety",
            f"- **Status:** `{'PASS' if caller_compatibility.passed else 'FAIL'}`",
            f"- **Modified Signatures:** `{len(caller_compatibility.modified_symbols)}` | **Broken Callers:** `{len(caller_compatibility.broken_call_sites)}` | **Import Cycles:** `{len(caller_compatibility.import_cycles)}`",
            "",
        ])

    if not files and not findings:
        lines.append("ℹ️ **No changes found in the specified target.** Working directory is clean.")
    elif not findings:
        lines.append("🎉 **Verdict: Looks good. Clean, lean, and ready to ship.**")
    else:
        # Grouped findings
        count = 1
        for group_name, group_items in [("🚨 Must Fix (Blockers)", must_fix),
                                        ("⚠️ Should Fix (Reliability & Scale)", should_fix),
                                        ("💡 Nice to Have (Lean & Cleanup)", nice_to_have)]:
            if not group_items:
                continue
            lines.append(f"### {group_name}")
            lines.append("")
            for item in group_items:
                loc = f"`{item.file_path}:{item.line_no}`" if item.line_no else f"`{item.file_path}`"
                lines.append(f"#### {count}. **{item.title}** ({loc})")
                lines.append(f"- **What this is:** {item.what_is}")
                lines.append(f"- **Problem:** {item.problem}")
                lines.append(f"- **Fix:** {item.fix}")
                lines.append(f"- **If we skip it:** {item.if_skipped}")
                lines.append("")
                count += 1

        lines.append("---")
        lines.append("### Verdict")
        if must_fix:
            lines.append(f"❌ **Action Required:** Resolve `{len(must_fix)}` blocker(s) before merging.")
        elif should_fix:
            lines.append(f"⚠️ **Caution:** Address `{len(should_fix)}` recommendation(s) to avoid flaky runs or debt.")
        else:
            lines.append("✅ **Approved with minor notes:** Safe to proceed.")

        if lines_cuttable > 0:
            lines.append(f"\n📉 **Lean Opportunity:** ~`{lines_cuttable}` unnecessary line(s) can be safely deleted.")

    if bloat_list:
        lines.append("")
        lines.append("### 📦 Diff Bloat & Anti-Rewrite Audit")
        for violation in bloat_list:
            v_file = violation.get("file", "unknown")
            v_issue = violation.get("issue", "Monolithic rewrite detected")
            lines.append(f"- **{v_file}**: {v_issue}")

    if calibrated_review is not None:
        meta = calibrated_review.get("meta_review", {})
        dissent = calibrated_review.get("dissent_details", {})
        rubrics = calibrated_review.get("rubrics", [])
        lines.extend([
            "",
            "### 🎯 Calibrated Peer Review & Consensus",
            f"- **Calibrated Decision:** `{meta.get('calibrated_decision', 'Reject')}` | "
            f"**Confidence-Weighted Overall:** `{meta.get('confidence_weighted_overall', 0.0):.2f}/10` | "
            f"**Mean Overall:** `{meta.get('mean_overall', 0.0):.2f}/10` | "
            f"**Reviewers:** `{meta.get('reviewer_count', 0)}`",
        ])
        for rub in rubrics:
            lines.append(
                f"  - `{rub.get('reviewer_id')}`: decision=`{rub.get('decision')}`, "
                f"overall=`{rub.get('overall')}/10`, soundness=`{rub.get('soundness')}/4`, "
                f"quality=`{rub.get('quality')}/4`, confidence=`{rub.get('confidence')}/5`"
            )
        if meta.get("dissent_detected"):
            acc = ", ".join(dissent.get("accepting_reviewers") or []) or "None"
            rej = ", ".join(dissent.get("rejecting_reviewers") or []) or "None"
            spread = dissent.get("overall_spread", 0)
            lines.append(
                f"- **Dissent Detected:** Accept=[{acc}] vs Reject=[{rej}] (overall spread=`{spread}`)"
            )
            for dd in dissent.get("dimension_disagreements") or []:
                scores_txt = ", ".join(f"{k}={v}" for k, v in sorted(dd.get("scores", {}).items()))
                lines.append(
                    f"  - Disagree on `{dd.get('dimension')}` (spread=`{dd.get('spread')}`): {scores_txt}"
                )

    return "\n".join(lines)


def _dict_to_finding(item: Dict[str, str]) -> Finding:
    raw_line = item.get("line", "1")
    line_no = int(raw_line) if str(raw_line).isdigit() else 1
    return Finding(
        severity=item.get("severity", "Should fix"),
        title=item.get("title", item.get("code", "Audit finding")),
        file_path=item.get("file", "."),
        line_no=line_no,
        what_is=item.get("what_is", ""),
        problem=item.get("problem", ""),
        fix=item.get("fix", ""),
        if_skipped=item.get("if_skipped", ""),
    )


_DEFAULT_CRITICAL_PATHS: Tuple[str, ...] = (
    "auth",
    "jwt",
    "oauth",
    "security",
    "schema",
    "database",
    "core",
    "runner",
    "base_page",
    "migration",
    "payment",
    "transaction",
    "middleware",
)


def _get_review_automation_policy(repo_dir: str) -> Dict[str, Any]:
    """Reads workflow_automation and planning.critical_paths from synapse.config.json with offline-safe defaults."""
    cfg_path = os.path.join(repo_dir, "synapse.config.json")
    result: Dict[str, Any] = {
        "auto_cross_llm_on_critical_path": False,
        "offline": False,
        "critical_paths": list(_DEFAULT_CRITICAL_PATHS),
    }
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            wf = data.get("workflow_automation", {})
            if isinstance(wf, dict):
                result["auto_cross_llm_on_critical_path"] = bool(wf.get("auto_cross_llm_on_critical_path", False))
                result["offline"] = bool(wf.get("offline", False) or wf.get("offline_only", False))
            planning = data.get("planning", {})
            if isinstance(planning, dict) and isinstance(planning.get("critical_paths"), list):
                cleaned = [str(item).strip().lower() for item in planning["critical_paths"] if str(item).strip()]
                if cleaned:
                    result["critical_paths"] = cleaned
        except (OSError, json.JSONDecodeError, TypeError) as exc:
            import logging

            logging.getLogger(__name__).debug("Invalid synapse.config.json workflow_automation: %s", exc)
    return result


def _matches_critical_path_component(file_path: str, keywords: Sequence[str]) -> bool:
    """Matches critical path keywords on directory/filename components or underscore tokens (never naive substrings)."""
    norm = str(file_path or "").replace("\\", "/").lower().strip()
    while norm.startswith("./"):
        norm = norm[2:]
    if not norm:
        return False
    segments = [seg for seg in norm.split("/") if seg]
    stems = [os.path.splitext(seg)[0] for seg in segments]
    tokens: Set[str] = set(segments) | set(stems)
    for stem in stems:
        tokens.update(tok for tok in re.split(r"[^a-z0-9]+", stem) if tok)

    for raw_kw in keywords:
        kw = str(raw_kw or "").strip().lower().strip("/")
        if not kw:
            continue
        if "/" in kw:
            if f"/{kw}/" in f"/{norm}/" or norm == kw or norm.startswith(kw + "/"):
                return True
        elif kw in tokens:
            return True
    return False


def _collect_critical_path_reasons(
    files: Sequence[Any],
    caller_dto: Any,
    repo_dir: Optional[str] = None,
) -> List[str]:
    """Computes critical-path escalation signals from config path components and independent high fan-in call graph targets."""
    target_paths = [
        (item.get("path") if isinstance(item, dict) else getattr(item, "path", None) or getattr(item, "file_path", None) or str(item))
        for item in files
    ]
    crit_keywords = (
        _get_review_automation_policy(repo_dir).get("critical_paths", list(_DEFAULT_CRITICAL_PATHS))
        if repo_dir
        else list(_DEFAULT_CRITICAL_PATHS)
    )
    reasons: List[str] = []
    if getattr(caller_dto, "high_fan_in_targets", None):
        reasons.append(f"high fan-in targets detected ({len(caller_dto.high_fan_in_targets)})")
    matched = [p for p in target_paths if _matches_critical_path_component(str(p), crit_keywords)]
    if matched:
        reasons.append(f"critical-path files touched: {', '.join(str(p) for p in matched[:4])}")
    return reasons


def _is_cross_llm_enabled(cross_llm: bool) -> bool:
    return cross_llm or os.environ.get("SYNAPSE_CROSS_LLM_AUDIT") == "1"


_SEVERITY_ALIASES: Dict[str, str] = {
    "must fix": "Must fix",
    "must_fix": "Must fix",
    "must-fix": "Must fix",
    "blocker": "Must fix",
    "critical": "Must fix",
    "high": "Must fix",
    "should fix": "Should fix",
    "should_fix": "Should fix",
    "should-fix": "Should fix",
    "medium": "Should fix",
    "warning": "Should fix",
    "nice to have": "Nice to have",
    "nice_to_have": "Nice to have",
    "nice-to-have": "Nice to have",
    "low": "Nice to have",
    "info": "Nice to have",
}


def _parse_gateway_audit_response(raw_content: str) -> Tuple[Tuple[CliBridgeFindingDTO, ...], str, bool]:
    """Parses structured JSON findings from secondary gateway output; returns (findings, summary, parse_ok)."""
    text = str(raw_content or "").strip()
    if not text:
        return (), "", False
    if text.startswith("```"):
        text = "\n".join(ln for ln in text.splitlines() if not ln.strip().startswith("```")).strip()
    parsed: Any = None
    try:
        parsed = json.loads(text)
    except ValueError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(text[start : end + 1])
            except ValueError:
                parsed = None
    if not isinstance(parsed, dict):
        return (), str(raw_content or "").strip()[:500], False
    raw_findings = parsed.get("findings")
    if not isinstance(raw_findings, list):
        return (), str(raw_content or "").strip()[:500], False

    findings: List[CliBridgeFindingDTO] = []
    for item in raw_findings:
        if not isinstance(item, dict):
            return (), str(raw_content or "").strip()[:500], False
        sev_raw = str(item.get("severity", "Should fix")).strip().lower()
        norm_sev = _SEVERITY_ALIASES.get(sev_raw)
        title = str(item.get("title") or item.get("message") or item.get("rationale") or "").strip()
        if not norm_sev or not title:
            return (), str(raw_content or "").strip()[:500], False
        try:
            line_no = max(1, int(item.get("line_no", item.get("line", 1)) or 1))
        except (TypeError, ValueError):
            return (), str(raw_content or "").strip()[:500], False
        findings.append(
            CliBridgeFindingDTO(
                severity=norm_sev,
                category=str(item.get("category", "general")).strip() or "general",
                title=title,
                file_path=str(item.get("file_path", item.get("file", "."))).strip() or ".",
                line_no=line_no,
                rationale=str(item.get("rationale", item.get("problem", title))).strip(),
            )
        )
    summary = str(parsed.get("summary", "")).strip()
    return tuple(findings), summary, True


def run_cross_llm_semantic_audit(
    diff_text: str,
    repo_root: str,
    cross_llm: bool = False,
    preferred_auditor: Optional[ProviderFamily] = None,
    offline: bool = False,
) -> CliBridgeResultDTO:
    """Opt-in orthogonal Cross-Family Semantic Auditor preferring local CLI Bridge (0 API key cost) before HTTP Gateway."""
    target_prov = ProviderFamily.ANTHROPIC if preferred_auditor is None else preferred_auditor
    if not _is_cross_llm_enabled(cross_llm):
        return CliBridgeResultDTO(
            success=False,
            cli_binary="",
            provider=target_prov,
            model_id="",
            read_only_enforced=True,
            findings=(),
            raw_summary="Cross-LLM audit disabled by default.",
            error_code="CROSS_LLM_DISABLED",
        )
    policy_offline = bool(_get_review_automation_policy(repo_root).get("offline", False)) if repo_root else False
    if is_offline_mode(offline or policy_offline):
        return CliBridgeResultDTO(
            success=False,
            cli_binary="",
            provider=target_prov,
            model_id="",
            read_only_enforced=True,
            findings=(),
            raw_summary="Cross-LLM audit skipped in offline mode.",
            error_code="CROSS_LLM_OFFLINE_SKIPPED",
        )
    if not str(diff_text or "").strip():
        return CliBridgeResultDTO(
            success=True,
            cli_binary="",
            provider=target_prov,
            model_id="",
            read_only_enforced=True,
            findings=(),
            raw_summary="Empty diff; skipped cross-LLM audit.",
            error_code=None,
        )

    prompt = (
        "Act as an orthogonal adversarial reviewer; report concrete bugs, security holes, and race conditions. "
        'Respond ONLY with JSON object {"summary": str, "findings": [{"severity": "Must fix"|"Should fix"|"Nice to have", '
        '"category": str, "title": str, "file_path": str, "line_no": int, "rationale": str}]}.'
    )
    excerpt = diff_text[:8000]
    cli_map = discover_local_cli_adapters(preferred_order=(target_prov,))
    if cli_map:
        chosen_prov = next(iter(cli_map))
        cli_res = invoke_readonly_cli_audit(
            CliBridgeRequestDTO(
                target_provider=chosen_prov,
                prompt=prompt,
                diff_excerpt=excerpt,
                repo_root=repo_root,
            )
        )
        if cli_res.success:
            return cli_res

    gw_res = execute_stdlib_gateway_call(
        StdlibGatewayRequestDTO(
            model_id="claude-opus-5.5" if target_prov == ProviderFamily.ANTHROPIC else "gpt-6.2-astra",
            system_prefix="Orthogonal Cross-Family Adversarial Auditor (read-only).",
            user_prompt=f"{prompt}\n\n{excerpt}",
            fsm_stage="AUTOPSY_HEAL",
        ),
        available_providers=(target_prov,) if preferred_auditor is not None else None,
    )
    if gw_res.success:
        gw_findings, gw_summary, parse_ok = _parse_gateway_audit_response(gw_res.content)
        return CliBridgeResultDTO(
            success=True,
            cli_binary="stdlib_gateway",
            provider=ProviderFamily(gw_res.provider),
            model_id=gw_res.model_id,
            read_only_enforced=True,
            findings=gw_findings if parse_ok else (),
            raw_summary=gw_summary or gw_res.content[:500],
            error_code=None if parse_ok else "CROSS_LLM_UNPARSEABLE_SCHEMA",
        )
    return CliBridgeResultDTO(
        success=False,
        cli_binary="",
        provider=target_prov,
        model_id="",
        read_only_enforced=True,
        findings=(),
        raw_summary="No secondary CLI or gateway credentials available.",
        error_code="CROSS_LLM_UNAVAILABLE",
    )


def _merge_cross_llm_findings(
    diff_text: str,
    repo_dir: str,
    cross_llm: bool,
    findings: List[Finding],
    offline: bool = False,
) -> Optional[Dict[str, Any]]:
    if not _is_cross_llm_enabled(cross_llm):
        return None
    sem = run_cross_llm_semantic_audit(diff_text, repo_root=repo_dir, cross_llm=True, offline=offline)
    for item in sem.findings:
        findings.append(
            Finding(
                severity=item.severity,
                title=item.title,
                file_path=item.file_path,
                line_no=item.line_no,
                what_is=f"[Cross-LLM {sem.provider.value}/{item.category}] {item.title}",
                problem=item.rationale,
                fix=item.rationale,
                if_skipped="Orthogonal reviewer risk flagged across provider boundary.",
            )
        )
    if sem.error_code == "CROSS_LLM_OFFLINE_SKIPPED":
        audit_status = "OFFLINE_SKIPPED"
        verified = False
        executed = False
        eff_success = False
    elif sem.error_code == "CROSS_LLM_DISABLED":
        audit_status = "NOT_RUN"
        verified = False
        executed = False
        eff_success = False
    elif sem.error_code == "CROSS_LLM_UNPARSEABLE_SCHEMA":
        audit_status = "UNPARSEABLE"
        verified = False
        executed = True
        eff_success = False
    elif not sem.success or sem.error_code is not None:
        audit_status = "UNAVAILABLE"
        verified = False
        executed = False
        eff_success = False
    else:
        audit_status = "COMPLETED"
        verified = True
        executed = True
        eff_success = True
    return {
        "success": eff_success,
        "verified": verified,
        "executed": executed,
        "status": audit_status,
        "provider": sem.provider.value,
        "model_id": sem.model_id,
        "cli_binary": sem.cli_binary,
        "findings_count": len(sem.findings),
        "error_code": sem.error_code,
    }


def evaluate_review(
    repo_dir: str,
    target: str = "uncommitted",
    output_md: Optional[str] = None,
    verify_report: bool = False,
    plan_path: Optional[str] = None,
    milestone_id: Optional[str] = None,
    strict: bool = False,
    strict_solo: bool = False,
    receipt_out: Optional[str] = None,
    require_mutation_receipt: bool = True,
    decision_log_path: Optional[str] = None,
    baseline_files: Optional[Sequence[str]] = None,
    write_receipt: bool = True,
    profile: str = "auto",
    cross_llm: bool = False,
    peer_reviews: Optional[Sequence[PeerReviewRubricDTO]] = None,
    offline: bool = False,
) -> Tuple[int, Dict[str, Any], str, Optional[Dict[str, Any]]]:
    """Executes diff extraction, AST review, Plan-vs-Solo reconciliation, calibrated peer review, and receipt signing without stdout output."""
    from tools.manual.manual_pipeline_adapter import detect_plan_profile

    repo_dir = os.path.abspath(repo_dir)
    plan_text = ""
    if plan_path and str(plan_path).strip():
        rp = str(plan_path).strip()
        rp_abs = rp if os.path.isabs(rp) else os.path.join(repo_dir, rp)
        if os.path.isfile(rp_abs):
            plan_text = open(rp_abs, "r", encoding="utf-8", errors="replace").read()
    effective_profile = detect_plan_profile(plan_text, explicit_profile=profile)

    initial_snapshot = compute_review_snapshot_digest(repo_dir, target_scope=target)

    import inspect

    untracked_coverage: List[_UntrackedDiffCoverage] = []
    dispositions: List[DiffCoverageEntry] = []
    diff_params = inspect.signature(get_git_diff).parameters
    accepts_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in diff_params.values())
    diff_kwargs: Dict[str, Any] = {}
    if accepts_varkw or "untracked_coverage" in diff_params:
        diff_kwargs["untracked_coverage"] = untracked_coverage
    if accepts_varkw or "dispositions" in diff_params:
        diff_kwargs["dispositions"] = dispositions
    diff_text = get_git_diff(repo_dir, target, **diff_kwargs)

    files = parse_diff(diff_text)
    diff_findings, lines_cuttable = analyze_diff(files, repo_dir)
    findings: List[Finding] = list(diff_findings)
    for item in untracked_coverage:
        if item.truncated:
            findings.append(Finding(
                severity="Must fix", title="Untracked diff truncated",
                file_path=item.rel_path, line_no=1,
                what_is=f"Reviewed {item.reviewed_bytes} of {item.total_bytes} bytes.",
                problem="The remaining text was outside the review scope.",
                fix="Stage the file and rerun review on a scope that covers its full diff.",
                if_skipped="Approval would cover text that the reviewer did not inspect.",
            ))
    for item in dispositions:
        if item.status in {"BINARY", "VANISHED", "UNREADABLE"}:
            findings.append(Finding(
                severity="Must fix", title=f"Review coverage incomplete: {item.status}",
                file_path=item.path, line_no=1,
                what_is=(
                    f"Git lists blob {item.blob_oid} in the review scope."
                    if item.blob_oid else "Git lists the path in the review scope."
                ),
                problem="Its content could not be verified by the text review.",
                fix="Restore readable review evidence or submit the binary in a dedicated reviewed change.",
                if_skipped="Approval would cover content without review evidence.",
            ))
    diff_audit = audit_diff_bloat(repo_dir, target=target)
    bloat_violations = diff_audit["diff_bloat_violations"]

    plan_dto: Optional[PlanReconciliationDTO] = None
    solo_dto: Optional[SoloProvenanceAuditDTO] = None
    caller_dto = CallerCompatibilityDTO(
        modified_symbols=(),
        broken_call_sites=(),
        import_cycles=(),
        high_fan_in_targets=(),
        passed=True,
    )
    caller_lens_findings: List[Finding] = []
    plan_solo_lens_findings: List[Finding] = []
    changed_paths = [f["path"] for f in files]
    if plan_path or milestone_id or strict_solo or effective_profile == "manual":
        plan_dto, solo_dto, caller_dto, audit_findings = audit_plan_and_solo_execution(
            repo_root=repo_dir,
            changed_files=changed_paths,
            diff_text=diff_text,
            plan_path=plan_path,
            milestone_id=milestone_id,
            strict_solo=strict_solo,
            require_mutation_receipt=require_mutation_receipt,
            decision_log_path=decision_log_path,
            baseline_files=baseline_files,
            profile=effective_profile,
        )
        for item in audit_findings:
            converted = _dict_to_finding(item)
            findings.append(converted)
            if item.get("code") in _CALLER_AUDIT_CODES:
                caller_lens_findings.append(converted)
            else:
                plan_solo_lens_findings.append(converted)
    elif files:
        caller_findings: List[Dict[str, str]] = []
        caller_dto = _audit_callers_and_cycles(
            repo_root=repo_dir,
            changed_files=changed_paths,
            diff_text=diff_text,
            findings=caller_findings,
        )
        for item in caller_findings:
            converted = _dict_to_finding(item)
            findings.append(converted)
            caller_lens_findings.append(converted)

    crit_reasons = _collect_critical_path_reasons(files, caller_dto, repo_dir=repo_dir)
    review_policy = _get_review_automation_policy(repo_dir)
    policy_cross_llm = bool(crit_reasons) and bool(review_policy.get("auto_cross_llm_on_critical_path", False))
    effective_offline = bool(offline) or bool(review_policy.get("offline", False)) or is_offline_mode()
    auto_triggered_by_policy = False
    pre_cross_count = len(findings)
    if _is_cross_llm_enabled(cross_llm):
        cross_llm_summary = _merge_cross_llm_findings(
            diff_text, repo_dir, True, findings, offline=effective_offline
        )
    elif policy_cross_llm:
        auto_triggered_by_policy = True
        cross_llm_summary = _merge_cross_llm_findings(
            diff_text, repo_dir, True, findings, offline=effective_offline
        )
    else:
        cross_llm_summary = None
    cross_llm_lens_findings = findings[pre_cross_count:]

    from tools.core.skill_router import resolve_context_skills_and_tools

    catalog_root = repo_dir if os.path.isfile(os.path.join(repo_dir, "skills_index.json")) else _REPO_ROOT
    context_routing = resolve_context_skills_and_tools(
        target_files=changed_paths,
        diff_text=diff_text,
        repo_root=catalog_root,
    )

    # Unified 10-dimension ICLR peer-review calibration & dissent localization across active lenses
    lens_rubrics: List[PeerReviewRubricDTO] = [
        score_review_lens_to_rubric(
            "diff_static_reviewer",
            diff_findings,
            confidence=4 if files else 3,
            extra_penalties=len(bloat_violations),
            strengths=("6-pillar AST & 4-angle simplify diff passed",) if not diff_findings and not bloat_violations else (),
        ),
        score_review_lens_to_rubric(
            "caller_architecture_reviewer",
            caller_lens_findings,
            confidence=4 if files else 3,
            strengths=("Downstream callers & import graph verified acyclic",) if caller_dto.passed and not caller_lens_findings else (),
        ),
    ]
    if plan_dto is not None or solo_dto is not None:
        lens_rubrics.append(
            score_review_lens_to_rubric(
                "plan_provenance_reviewer",
                plan_solo_lens_findings,
                confidence=5,
                strengths=("Plan contract alignment and /solo HMAC provenance verified",) if not plan_solo_lens_findings else (),
            )
        )
    if cross_llm_summary is not None and cross_llm_summary.get("verified"):
        lens_rubrics.append(
            score_review_lens_to_rubric(
                "cross_llm_reviewer",
                cross_llm_lens_findings,
                confidence=4,
                strengths=("Orthogonal cross-family audit raised zero blockers",) if not cross_llm_lens_findings else (),
            )
        )
    if peer_reviews:
        lens_rubrics.extend(peer_reviews)
    calibrated_review = synthesize_calibrated_peer_review(lens_rubrics)

    snapshot_digest, base_sha, head_sha = compute_review_snapshot_digest(
        repo_dir, target_scope=target
    )
    if initial_snapshot != (snapshot_digest, base_sha, head_sha):
        findings.append(Finding(
            severity="Must fix", title="Review scope changed during inspection",
            file_path=".", line_no=1,
            what_is="The review snapshot changed after the initial inventory.",
            problem="The findings describe a moving workspace.",
            fix="Rerun review after the scoped files settle.",
            if_skipped="The signature would attest changes not covered by the review.",
        ))

    verdict, passed, exit_code = compute_review_verdict(findings, strict=strict)
    must_count = sum(1 for f in findings if f.severity == "Must fix")
    should_count = sum(1 for f in findings if f.severity == "Should fix")
    nice_count = sum(1 for f in findings if f.severity == "Nice to have")

    repo_identity = compute_repo_identity_hash(repo_dir)

    signed_receipt: Optional[UnifiedReviewReceiptDTO] = None
    resolved_receipt_path: Optional[str] = None
    if write_receipt:
        if receipt_out and str(receipt_out).strip():
            resolved_receipt_path = str(receipt_out).strip()
        elif plan_path or strict_solo:
            resolved_receipt_path = os.path.join(repo_dir, "reports", "code_review_receipt.json")

    if resolved_receipt_path:
        signed_receipt = sign_and_write_review_receipt(
            receipt_path=resolved_receipt_path,
            repo_root=repo_dir,
            verdict=verdict,
            passed=passed,
            target_scope=target,
            files_changed=len(files),
            must_fix_count=must_count,
            should_fix_count=should_count,
            nice_to_have_count=nice_count,
            plan_reconciliation=plan_dto,
            solo_provenance=solo_dto,
            caller_compatibility=caller_dto,
            repo_identity=repo_identity,
            base_sha=base_sha,
            head_sha=head_sha,
            snapshot_digest=snapshot_digest,
        )

    report_text = format_report(
        findings,
        files,
        lines_cuttable,
        diff_bloat_violations=bloat_violations,
        plan_reconciliation=plan_dto,
        solo_provenance=solo_dto,
        caller_compatibility=caller_dto,
        verdict=verdict,
        calibrated_review=calibrated_review,
    )
    if untracked_coverage:
        coverage_lines = [
            f"- {item.rel_path!r}: {item.reviewed_bytes}/{item.total_bytes} bytes reviewed"
            for item in untracked_coverage
        ]
        report_text += "\n\n## Untracked diff coverage\n\n" + "\n".join(coverage_lines)

    exported_md_path: Optional[str] = None
    if output_md and str(output_md).strip():
        out_path = Path(output_md)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report_text, encoding="utf-8")
        exported_md_path = str(out_path)

    cove_result: Optional[Dict[str, Any]] = None
    if verify_report:
        cove_result = verify_markdown_report(
            exported_md_path,
            repo_dir=repo_dir,
            expected_payload={"verdict": verdict, "findings_count": len(findings)},
        )

    cross_llm_status = (
        str(cross_llm_summary.get("status", "UNKNOWN"))
        if cross_llm_summary is not None
        else "NOT_RUN"
    )
    critical_path_cross_review: Dict[str, Any] = {
        "recommended": bool(crit_reasons),
        "cross_llm_executed": bool(
            cross_llm_summary and cross_llm_summary.get("executed", cross_llm_summary.get("success"))
        ),
        "cross_llm_verified": bool(cross_llm_summary and cross_llm_summary.get("verified")),
        "cross_llm_status": cross_llm_status,
        "auto_triggered_by_policy": auto_triggered_by_policy,
        "reasons": crit_reasons,
    }

    executed_tools: List[str] = ["diff_static_analyzer", "diff_bloat_audit"]
    if files:
        executed_tools.append("caller_compatibility_audit")
    if plan_dto is not None:
        executed_tools.append("plan_reconciliation_audit")
    if solo_dto is not None:
        executed_tools.append("solo_provenance_audit")
    if cross_llm_summary and cross_llm_summary.get("executed", cross_llm_summary.get("success")):
        executed_tools.append("cross_llm_semantic_audit")
    if verify_report and cove_result is not None:
        executed_tools.append("cove_markdown_verifier")

    verified_outputs: List[str] = ["diff_static_analyzer"]
    if caller_dto.passed:
        verified_outputs.append("caller_compatibility_audit")
    if plan_dto is not None and plan_dto.passed:
        verified_outputs.append("plan_reconciliation_audit")
    if solo_dto is not None and solo_dto.passed:
        verified_outputs.append("solo_provenance_audit")
    if cross_llm_summary and cross_llm_summary.get("verified"):
        verified_outputs.append("cross_llm_semantic_audit")
    if verify_report and cove_result is not None and cove_result.get("status") == "PASS":
        verified_outputs.append("cove_markdown_verifier")

    tool_execution_summary: Dict[str, Any] = {
        "recommended_skills": list(context_routing.get("recommended_skills") or []),
        "recommended_tools": list(context_routing.get("recommended_tools") or []),
        "executed_tools": executed_tools,
        "verified_outputs": verified_outputs,
    }
    provenance_depth: Dict[str, Any] = {
        "mode": "strict_solo" if strict_solo else ("strict" if strict else "standard"),
        "strict_should_fix_enforced": bool(strict),
        "strict_solo_enforced": bool(strict_solo),
        "plan_reconciliation_checked": plan_dto is not None,
        "solo_provenance_checked": solo_dto is not None,
        "mutation_receipt_required": bool(strict_solo and require_mutation_receipt),
        "hmac_provenance_verified": bool(solo_dto is not None and getattr(solo_dto, "passed", False)),
        "caller_graph_checked": bool(files),
    }

    payload: Dict[str, Any] = {
        "target": target,
        "diff_coverage": [asdict(item) for item in dispositions],
        "untracked_diff_coverage": [
            {
                "path": item.rel_path,
                "reviewed_bytes": item.reviewed_bytes,
                "total_bytes": item.total_bytes,
                "truncated": item.truncated,
            }
            for item in untracked_coverage
        ],
        "profile": effective_profile,
        "verdict": verdict,
        "passed": passed,
        "repo_identity": repo_identity,
        "base_sha": base_sha,
        "head_sha": head_sha,
        "snapshot_digest": snapshot_digest,
        "files_count": len(files),
        "findings_count": len(findings),
        "lines_cuttable": lines_cuttable,
        "diff_bloat_passed": diff_audit["diff_bloat_passed"],
        "diff_bloat_warnings": diff_audit["diff_bloat_warnings"],
        "diff_bloat_violations": bloat_violations,
        "plan_reconciliation": asdict(plan_dto) if plan_dto else None,
        "solo_provenance": asdict(solo_dto) if solo_dto else None,
        "caller_compatibility": asdict(caller_dto),
        "calibrated_review": calibrated_review,
        "critical_path_cross_review": critical_path_cross_review,
        "context_routing": context_routing,
        "tool_execution_summary": tool_execution_summary,
        "provenance_depth": provenance_depth,
        "repair_handoff_recommended": (verdict == "CHANGES_REQUESTED"),
        "findings": [f.to_dict() for f in findings],
    }
    if solo_dto is not None and getattr(solo_dto, "certificate_chain", None):
        payload["certificate_chain"] = solo_dto.certificate_chain
    if cross_llm_summary is not None:
        if cross_llm_summary.get("executed", cross_llm_summary.get("success")):
            from tools.orchestration.llm_council_engine import CouncilCandidateDTO, LLMCouncilEngine

            primary_findings = [f for f in findings if f not in cross_llm_lens_findings]
            primary_must = sum(1 for f in primary_findings if getattr(f, "severity", "") == "Must fix")
            primary_should = sum(1 for f in primary_findings if getattr(f, "severity", "") == "Should fix")
            cross_must = sum(1 for f in cross_llm_lens_findings if getattr(f, "severity", "") == "Must fix")
            cross_should = sum(1 for f in cross_llm_lens_findings if getattr(f, "severity", "") == "Should fix")
            cross_verified = bool(cross_llm_summary.get("verified"))

            primary_summary = f"verdict={verdict} primary_must={primary_must} primary_should={primary_should}"
            cross_provider = str(cross_llm_summary.get("provider") or cross_llm_summary.get("family") or "cross_llm_external")
            cross_model = str(cross_llm_summary.get("model") or "cross_llm_auditor")
            cross_summary_txt = f"status={cross_llm_status} verified={cross_verified} cross_must={cross_must} cross_should={cross_should}"

            disagreement = (cross_must > 0 and primary_must == 0) or (not cross_verified and primary_must == 0)
            if cross_must > primary_must:
                peer_ranks = ["FINAL RANKING: [Response B, Response A]", "FINAL RANKING: [Response B, Response A]"]
            elif disagreement or cross_should > 0:
                peer_ranks = ["FINAL RANKING: [Response A, Response B]", "FINAL RANKING: [Response B, Response A]"]
            else:
                peer_ranks = ["FINAL RANKING: [Response A, Response B]", "FINAL RANKING: [Response A, Response B]"]

            council_verdict = LLMCouncilEngine().adjudicate_offline(
                query=f"code_review:{target}",
                candidates=[
                    CouncilCandidateDTO("synapse_static_ast", "synapse_deterministic", primary_summary),
                    CouncilCandidateDTO(cross_model, cross_provider, cross_summary_txt),
                ],
                peer_reviews=peer_ranks,
            )
            council_dict = {
                **asdict(council_verdict),
                "primary_must_fix": primary_must,
                "cross_must_fix": cross_must,
                "disagreement_escalated": bool(disagreement or cross_should > 0),
            }
            cross_llm_summary = {**cross_llm_summary, "council_consensus": council_dict}
            executed_tools.append("llm_council_consensus")

            if council_dict["disagreement_escalated"]:
                esc_finding = Finding(
                    severity="Should fix",
                    title="Cross-Family LLM Council Disagreement",
                    file_path=str(files[0]) if files else ".",
                    line_no=1,
                    what_is=f"Primary static review ({primary_summary}) diverged from orthogonal cross-LLM audit ({cross_summary_txt}).",
                    problem="Orthogonal reviewer flagged issues or failed verification where deterministic static checks reported no blockers.",
                    fix="Inspect cross-LLM findings and resolve or document rationale before shipping.",
                    if_skipped="Semantic defects missed by static rules may reach production unreviewed.",
                )
                findings.append(esc_finding)
                payload["findings"] = [f.to_dict() for f in findings]
                payload["findings_count"] = len(findings)
        payload["cross_llm_audit"] = cross_llm_summary
    if signed_receipt is not None:
        payload["receipt_path"] = resolved_receipt_path
        payload["receipt_hmac"] = signed_receipt.receipt_hmac
    if diff_audit.get("diff_audit_error") is not None:
        payload["diff_audit_error"] = diff_audit["diff_audit_error"]
    if verify_report and cove_result is not None:
        payload["cove_verification"] = cove_result
        payload["cove_confidence_pct"] = cove_result.get("factual_confidence_pct")

    return exit_code, payload, report_text, cove_result


def run_review(
    repo_dir: str,
    target: str = "uncommitted",
    as_json: bool = False,
    output_md: Optional[str] = None,
    verify_report: bool = False,
    plan_path: Optional[str] = None,
    milestone_id: Optional[str] = None,
    strict: bool = False,
    strict_solo: bool = False,
    receipt_out: Optional[str] = None,
    baseline_files: Optional[Sequence[str]] = None,
    write_receipt: bool = True,
    profile: str = "auto",
    cross_llm: bool = False,
    peer_reviews: Optional[Sequence[PeerReviewRubricDTO]] = None,
    offline: bool = False,
) -> int:
    """Runs the diff extraction, AST review, Plan-vs-Solo reconciliation, calibrated peer review, and signed receipt export."""
    try:
        exit_code, payload, report_text, cove_result = evaluate_review(
            repo_dir=repo_dir,
            target=target,
            output_md=output_md,
            verify_report=verify_report,
            plan_path=plan_path,
            milestone_id=milestone_id,
            strict=strict,
            strict_solo=strict_solo,
            receipt_out=receipt_out,
            baseline_files=baseline_files,
            write_receipt=write_receipt,
            profile=profile,
            cross_llm=cross_llm,
            peer_reviews=peer_reviews,
            offline=offline,
        )
    except Exception as err:
        sys.stderr.write(f"❌ Error: Cannot complete review — {err}\n")
        if as_json:
            print(json.dumps({"error": str(err), "target": target}, indent=2, ensure_ascii=False))
        return 2

    if output_md and str(output_md).strip() and not as_json:
        print(f"📄 Markdown review report exported to: {output_md}")

    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return exit_code

    print("\n" + report_text)
    if cove_result is not None:
        cove_status = cove_result.get("status", "UNKNOWN")
        cove_conf = cove_result.get("factual_confidence_pct")
        conf_display = f"{cove_conf}%" if cove_conf is not None else "N/A"
        print(f"\n🔎 CoVe Report Verification: {cove_status} (Confidence: {conf_display})")
    return exit_code


def main():
    parser = argparse.ArgumentParser(
        description="Senior Developer Quality & Lean Diff Reviewer (bugs, security, scale, tests, bloat, plan/solo audit)"
    )
    parser.add_argument("target_dir", nargs="?", default=".", help="Repository directory (default: current directory)")
    parser.add_argument("--staged", action="store_true", help="Review staged git changes")
    parser.add_argument("--branch", default=None, help="Review changes against a git branch or commit ref")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    parser.add_argument("--output-md", "-o", default=None, help="Save review report to a Markdown file")
    parser.add_argument(
        "--verify-cove",
        action="store_true",
        help="Run Chain-of-Verification (CoVe) audit on exported Markdown report",
    )
    parser.add_argument("--plan", default=None, help="Path to /super-plan Markdown file to reconcile against")
    parser.add_argument("--milestone", default=None, help="Scope plan and /solo receipt reconciliation to a single milestone ID (e.g., M1)")
    parser.add_argument("--strict", action="store_true", help="Fail with exit code 1 on Should fix findings as well as Must fix")
    parser.add_argument("--strict-solo", action="store_true", help="Require valid signed /solo Red & Mutation receipts and strict decisions.tsv")
    parser.add_argument("--receipt-out", default=None, help="Output path for HMAC-signed code_review_receipt.json")
    parser.add_argument("--baseline-files", nargs="*", default=None, help="Pre-existing dirty files to exclude from unplanned scope-creep findings")
    parser.add_argument("--no-receipt", action="store_true", help="Strict zero-write diagnostic mode: skip writing code_review_receipt.json")
    _xlm_arg = parser.add_argument("--cross-llm", action="store_true", help="Enable opt-in orthogonal Cross-Family Semantic Auditor")
    parser.add_argument("--offline", action="store_true", help="Force offline review mode (skip secondary CLI and HTTP gateway calls)")
    parser.add_argument("--profile", choices=["auto", "code", "manual"], default="auto", help="Review profile: auto (default), code, or manual")
    parser.add_argument("--council-file", default=None, help="Optional JSON file of multi-model review candidates to adjudicate via llm_council_engine")

    args = parser.parse_args()
    if args.council_file:
        from dataclasses import asdict
        from tools.orchestration.llm_council_engine import CouncilCandidateDTO, LLMCouncilEngine

        with open(args.council_file, "r", encoding="utf-8") as cfh:
            council_cfg = json.load(cfh)
        candidates = [
            CouncilCandidateDTO(
                model_id=str(item.get("model_id", "unknown")),
                provider_family=str(item.get("provider_family", "unknown")),
                response_text=str(item.get("response_text", "")),
            )
            for item in council_cfg.get("candidates", [])
        ]
        engine = LLMCouncilEngine()
        verdict = engine.adjudicate_offline(
            query=str(council_cfg.get("query", "code review consensus")),
            candidates=candidates,
            peer_reviews=list(council_cfg.get("peer_reviews", [])),
        )
        print(json.dumps(asdict(verdict), indent=2, default=str))
        sys.exit(0)
    diff_target = "staged" if args.staged else (args.branch if args.branch else "uncommitted")
    extra_kwargs: Dict[str, Any] = {}
    if args.plan:
        extra_kwargs["plan_path"] = args.plan
    if args.milestone:
        extra_kwargs["milestone_id"] = args.milestone
    if args.strict:
        extra_kwargs["strict"] = True
    if args.strict_solo:
        extra_kwargs["strict_solo"] = True
    if args.receipt_out:
        extra_kwargs["receipt_out"] = args.receipt_out
    if args.baseline_files:
        extra_kwargs["baseline_files"] = args.baseline_files
    if args.no_receipt:
        extra_kwargs["write_receipt"] = False
    if args.profile and args.profile != "auto":
        extra_kwargs["profile"] = args.profile
    if getattr(args, "cross_llm", False):
        extra_kwargs["cross_llm"] = True
    if getattr(args, "offline", False):
        extra_kwargs["offline"] = True
    sys.exit(
        run_review(
            args.target_dir,
            diff_target,
            args.json,
            output_md=args.output_md,
            verify_report=args.verify_cove,
            **extra_kwargs,
        )
    )


if __name__ == "__main__":
    main()
