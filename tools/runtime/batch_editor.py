#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/runtime/batch_editor.py — Atomic Multi-Hunk Batch Editor & Read-Only Git Guard.

Clean-room Python 3.10+ stdlib implementation inspired by agy-fast:
  - Up to 50 files per call, validated in memory before touching disk (0 files modified on error).
  - best_effort mode commits valid files atomically per file while reporting diagnostics for failed files.
  - Enforces workspace cwd write boundary, symlink escape blocking, and .git metadata guard.
  - Preserves CRLF/LF endings and permissions, recovers unique line drifts <= 50 lines,
    diagnoses tab-vs-space indentation mismatches, and supports compact +-2 diffs & inline verify.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import difflib
import json
import os
import re
import shlex
import stat
import subprocess
import io
import sys
import uuid
from typing import Any, Dict, List, Optional, Sequence, Tuple

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.context.output_budget import DEFAULT_INLINE_MAX_BYTES, fit_sections_to_utf8_budget

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        sys.stderr.write("")
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        sys.stderr.write("")

MAX_BATCH_FILES: int = 50
MAX_DRIFT_RECOVERY_LINES: int = 50

_READONLY_GIT_SUBCOMMANDS = frozenset(
    {
        "status",
        "diff",
        "log",
        "show",
        "branch",
        "rev-parse",
        "ls-files",
        "blame",
        "shortlog",
        "describe",
        "tag",
        "remote",
    }
)
_FORBIDDEN_GIT_FLAGS = frozenset(
    {
        "-c",
        "--config",
        "--config-env",
        "--exec-path",
        "--ext-diff",
        "--textconv",
        "--output",
        "--exec",
        "--upload-pack",
        "--git-dir",
        "--work-tree",
    }
)
_SHELL_OPERATORS = frozenset({"&&", "||", ";", "|", ">", ">>", "<", "$(", "`"})
_ALLOWED_BRANCH_BOOL_FLAGS = frozenset(
    {"--all", "--remotes", "--verbose", "--list", "--show-current", "--no-abbrev", "--no-color", "--ignore-case", "--quiet"}
)
_ALLOWED_BRANCH_SHORT_CHARS = frozenset({"a", "r", "v", "l", "q", "i"})
_ALLOWED_TAG_BOOL_FLAGS = frozenset({"--list", "--no-color", "--ignore-case"})
_ALLOWED_TAG_SHORT_CHARS = frozenset({"l", "i"})
_ALLOWED_REMOTE_SUBCMDS = frozenset({"show", "get-url"})


@dataclass(frozen=True)
class EditHunkDTO:
    target: str
    replacement: str
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    replace_all: bool = False


@dataclass(frozen=True)
class FileEditRequestDTO:
    path: str
    hunks: Tuple[EditHunkDTO, ...] = ()
    create: Optional[str] = None
    overwrite: bool = False


@dataclass(frozen=True)
class BatchEditResultDTO:
    success: bool
    modified_files: Tuple[str, ...]
    failed_files: Tuple[str, ...]
    diagnostics: Tuple[str, ...]
    diff_text: str = ""
    verify_exit_code: Optional[int] = None
    verify_output: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class _PlannedWrite:
    abs_path: str
    rel_path: str
    new_bytes: bytes
    original_mode: Optional[int]
    diff_text: str


def _validate_branch_args(rest: Sequence[str]) -> None:
    has_list = False
    for arg in rest:
        if arg.startswith("--"):
            fname = arg.split("=", 1)[0]
            if fname not in _ALLOWED_BRANCH_BOOL_FLAGS:
                raise ValueError(f"Flag '{arg}' is not allowed in read-only git branch query.")
            has_list = has_list or (fname == "--list")
            continue
        if arg.startswith("-") and len(arg) > 1:
            bad = [ch for ch in arg[1:] if ch not in _ALLOWED_BRANCH_SHORT_CHARS]
            if bad:
                raise ValueError(f"Flag '{arg}' is not allowed in read-only git branch query.")
            has_list = has_list or ("l" in arg[1:])
            continue
        if not has_list:
            raise ValueError(f"Positional branch argument '{arg}' requires --list in read-only mode.")


def _validate_tag_args(rest: Sequence[str]) -> None:
    has_list = False
    for arg in rest:
        if arg.startswith("--"):
            fname = arg.split("=", 1)[0]
            if fname not in _ALLOWED_TAG_BOOL_FLAGS:
                raise ValueError(f"Flag '{arg}' is not allowed in read-only git tag query.")
            has_list = has_list or (fname == "--list")
            continue
        if arg.startswith("-") and len(arg) > 1:
            if re.match(r"^-n\d*$", arg):
                has_list = True
                continue
            bad = [ch for ch in arg[1:] if ch not in _ALLOWED_TAG_SHORT_CHARS]
            if bad:
                raise ValueError(f"Flag '{arg}' is not allowed in read-only git tag query.")
            has_list = has_list or ("l" in arg[1:])
            continue
        if not has_list:
            raise ValueError(f"Positional tag argument '{arg}' requires --list in read-only mode.")


def _validate_remote_args(rest: Sequence[str]) -> None:
    remote_sub: Optional[str] = None
    for arg in rest:
        if remote_sub is None:
            if arg in ("-v", "--verbose"):
                continue
            if arg.startswith("-") or arg not in _ALLOWED_REMOTE_SUBCMDS:
                raise ValueError(f"Mutating or unsupported git remote argument '{arg}' is not allowed.")
            remote_sub = arg
            continue
        if arg.startswith("-"):
            ok_flag = (remote_sub == "show" and arg == "-n") or (
                remote_sub == "get-url" and arg in ("--push", "--all")
            )
            if not ok_flag:
                raise ValueError(f"Flag '{arg}' is not allowed for read-only git remote {remote_sub}.")
            continue
        if any(tok in arg for tok in ("://", ":", "/", "\\")):
            raise ValueError(f"Remote target '{arg}' must be a configured remote name, not a URL/path.")


def validate_readonly_git_args(pattern: str) -> List[str]:
    """Validates a read-only git query against strict subcommand/flag allowlists."""
    if not isinstance(pattern, str) or not pattern.strip():
        raise ValueError("Empty git query. Example: 'status --short' or 'log -n 5 --oneline'.")
    try:
        raw_tokens = shlex.split(pattern.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid quoting in git query: {exc}") from exc
    tokens = raw_tokens[1:] if raw_tokens and raw_tokens[0] == "git" else raw_tokens
    if not tokens:
        raise ValueError("Empty git query after stripping 'git' prefix.")

    subcmd = tokens[0]
    if subcmd.startswith("-") or subcmd not in _READONLY_GIT_SUBCOMMANDS:
        raise ValueError(f"Git subcommand '{subcmd}' is not allowed in read-only mode.")

    rest = tokens[1:]
    for arg in rest:
        if arg in _SHELL_OPERATORS or any(op in arg for op in ("&&", "||", ";", "|")):
            raise ValueError(f"Shell operator '{arg}' is not permitted in read-only git queries.")
        flag_name = arg.split("=", 1)[0]
        if (
            flag_name in _FORBIDDEN_GIT_FLAGS
            or flag_name == "--ext"
            or flag_name.startswith("--ext-")
            or flag_name.startswith("--textc")
            or (arg.startswith("-c") and len(arg) > 2)
        ):
            raise ValueError(f"Flag '{arg}' is not allowed in read-only git queries.")

    if subcmd == "branch":
        _validate_branch_args(rest)
    elif subcmd == "tag":
        _validate_tag_args(rest)
    elif subcmd == "remote":
        _validate_remote_args(rest)

    return ["--no-pager", subcmd, *rest]


def _is_within_root(target_real: str, root_real: str) -> bool:
    t_norm = os.path.normcase(target_real)
    r_norm = os.path.normcase(root_real)
    return t_norm == r_norm or t_norm.startswith(r_norm + os.sep)


def _contains_git_segment(rel_path: str) -> bool:
    parts = [p for p in rel_path.replace("\\", "/").split("/") if p]
    return any(p.lower() == ".git" for p in parts)


def _resolve_safe_write_target(cwd: str, raw_path: str, allow_outside_cwd: bool) -> Tuple[str, str]:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("Edit path must be a non-empty string.")
    cleaned = raw_path.strip()
    root_real = os.path.realpath(cwd)
    candidate = cleaned if os.path.isabs(cleaned) else os.path.join(cwd, cleaned)
    abs_cand = os.path.abspath(candidate)

    # Always block .git internal metadata writes.
    rel_check = os.path.relpath(abs_cand, os.path.abspath(cwd))
    if _contains_git_segment(cleaned) or _contains_git_segment(rel_check):
        raise ValueError(f"Refusing write inside '.git' metadata directory: {cleaned}")

    if not allow_outside_cwd:
        # Check symlink escape on existing path or nearest existing ancestor.
        probe = abs_cand
        while not os.path.lexists(probe):
            parent = os.path.dirname(probe)
            if parent == probe:
                break
            probe = parent
        if os.path.lexists(probe) and os.path.islink(probe):
            link_real = os.path.realpath(probe)
            if not _is_within_root(link_real, root_real):
                raise ValueError(f"Refusing symlink escape outside workspace cwd: {cleaned}")
        resolved_real = os.path.realpath(abs_cand)
        if not _is_within_root(resolved_real, root_real):
            raise ValueError(f"Refusing write outside workspace cwd: {cleaned}")

    rel_display = os.path.relpath(abs_cand, os.path.abspath(cwd)).replace("\\", "/")
    return abs_cand, rel_display


def _compute_line_starts(text: str) -> List[int]:
    starts = [0]
    for idx, ch in enumerate(text):
        if ch == "\n":
            starts.append(idx + 1)
    if text and starts[-1] == len(text):
        starts.pop()
    return starts


def _offset_to_line(line_starts: Sequence[int], offset: int) -> int:
    lo, hi = 0, len(line_starts) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if line_starts[mid] <= offset:
            lo = mid + 1
        else:
            hi = mid - 1
    return max(1, hi + 1)


def _find_all_occurrences(haystack: str, needle: str, start: int, end: int) -> List[int]:
    hits: List[int] = []
    pos = start
    while pos <= end:
        idx = haystack.find(needle, pos, end)
        if idx == -1:
            break
        hits.append(idx)
        pos = idx + max(1, len(needle))
    return hits


def _classify_whitespace_mismatch(
    file_slice: Sequence[str],
    target_lines: Sequence[str],
) -> List[str]:
    reasons: List[str] = []
    for f_line, t_line in zip(file_slice, target_lines):
        f_m = re.match(r"^[\t ]*", f_line)
        t_m = re.match(r"^[\t ]*", t_line)
        f_lead = f_m.group(0) if f_m else ""
        t_lead = t_m.group(0) if t_m else ""
        if f_lead == t_lead:
            continue
        if "\t" in f_lead and "\t" not in t_lead:
            reasons.append("file uses tabs (\\t), target used spaces")
        elif "\t" in t_lead and "\t" not in f_lead:
            reasons.append("file uses spaces, target used tabs (\\t)")
        else:
            reasons.append("indentation width mismatch")
    return list(dict.fromkeys(reasons))


def _detect_whitespace_or_closest_hint(content: str, target: str) -> str:
    file_lines = content.splitlines()
    target_lines = target.splitlines()
    if not file_lines or not target_lines:
        return ""
    trimmed_target = [ln.strip() for ln in target_lines]
    m = len(trimmed_target)

    for i in range(0, max(0, len(file_lines) - m + 1)):
        if not all(file_lines[i + k].strip() == trimmed_target[k] for k in range(m)):
            continue
        reasons = _classify_whitespace_mismatch(file_lines[i : i + m], target_lines)
        if reasons:
            return f" Whitespace mismatch at L{i + 1}: {'; '.join(reasons)}."

    anchor = max((ln for ln in trimmed_target if ln), key=len, default="")
    if not anchor:
        return ""
    best_line = -1
    best_score = 0.0
    anchor_tokens = set(re.findall(r"[A-Za-z0-9_]{3,}", anchor))
    for idx, fline in enumerate(file_lines):
        stripped = fline.strip()
        if not stripped:
            continue
        if stripped == anchor or (len(anchor) >= 6 and (anchor in stripped or stripped in anchor)):
            best_line, best_score = idx + 1, 10.0
            break
        if not anchor_tokens:
            continue
        ftoks = set(re.findall(r"[A-Za-z0-9_]{3,}", stripped))
        overlap = len(anchor_tokens & ftoks) / max(1, len(anchor_tokens))
        if overlap > best_score:
            best_line, best_score = idx + 1, overlap

    if best_line > 0 and best_score >= 0.4:
        lo = max(1, best_line - 2)
        hi = min(len(file_lines), best_line + 2)
        snippet = "\n".join(f"    {ln}: {file_lines[ln - 1][:140]}" for ln in range(lo, hi + 1))
        return f" Closest match near line {best_line} (L{lo}-L{hi}):\n{snippet}"
    return ""


def _plan_single_file(
    cwd: str,
    req: FileEditRequestDTO,
    allow_outside_cwd: bool,
    include_diff: bool,
) -> Tuple[Optional[_PlannedWrite], Optional[str]]:
    try:
        abs_path, rel_path = _resolve_safe_write_target(cwd, req.path, allow_outside_cwd)
    except ValueError as exc:
        return None, str(exc)

    has_create = req.create is not None
    has_hunks = bool(req.hunks)
    if has_create == has_hunks:
        return None, f"{rel_path}: specify either 'create' or non-empty 'hunks' (exclusively)."

    if has_create:
        assert req.create is not None
        if os.path.exists(abs_path) and not req.overwrite:
            return None, f"{rel_path}: file already exists (pass overwrite=True to replace)."
        if "\ufeff" in req.create:
            return None, f"{rel_path}: UTF-8 BOM is prohibited."
        new_bytes = req.create.encode("utf-8")
        diff_text = ""
        if include_diff:
            diff_text = "".join(
                difflib.unified_diff(
                    [],
                    req.create.splitlines(keepends=True),
                    fromfile=f"a/{rel_path}",
                    tofile=f"b/{rel_path}",
                    n=2,
                )
            )
        return _PlannedWrite(abs_path, rel_path, new_bytes, None, diff_text), None

    if not os.path.isfile(abs_path):
        return None, f"{rel_path}: file not found."
    try:
        st = os.stat(abs_path)
        raw_bytes = open(abs_path, "rb").read()
    except OSError as exc:
        return None, f"{rel_path}: cannot read file ({exc})."

    if b"\x00" in raw_bytes[:8192]:
        return None, f"{rel_path}: binary file editing is refused."
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        return None, f"{rel_path}: UTF-8 BOM detected; strip BOM before editing."

    original_text = raw_bytes.decode("utf-8")
    uses_crlf = "\r\n" in original_text
    norm_content = original_text.replace("\r\n", "\n")
    line_starts = _compute_line_starts(norm_content)
    total_lines = len(line_starts)

    spans: List[Tuple[int, int, str]] = []
    for h_idx, hunk in enumerate(req.hunks, start=1):
        if not hunk.target:
            return None, f"{rel_path} hunk #{h_idx}: target must be non-empty."
        norm_target = hunk.target.replace("\r\n", "\n")
        norm_repl = hunk.replacement.replace("\r\n", "\n")

        s_line = 1 if hunk.start_line is None else int(hunk.start_line)
        e_line = total_lines if hunk.end_line is None else int(hunk.end_line)
        if s_line < 1 or e_line < s_line:
            return None, f"{rel_path} hunk #{h_idx}: invalid line range [{s_line}, {e_line}]."

        win_start = line_starts[s_line - 1] if s_line <= total_lines else len(norm_content)
        win_end = line_starts[e_line] if e_line < total_lines else len(norm_content)
        matches = _find_all_occurrences(norm_content, norm_target, win_start, win_end)

        # Unique-block drift recovery <= 50 lines outside explicit line bounds
        if not matches and (hunk.start_line is not None or hunk.end_line is not None):
            global_matches = _find_all_occurrences(norm_content, norm_target, 0, len(norm_content))
            if len(global_matches) == 1:
                found_line = _offset_to_line(line_starts, global_matches[0])
                drift = min(abs(found_line - s_line), abs(found_line - e_line))
                if drift <= MAX_DRIFT_RECOVERY_LINES:
                    matches = global_matches
                else:
                    return (
                        None,
                        f"{rel_path} hunk #{h_idx}: target drifted by {drift} lines (found at line {found_line}, max auto-recovery is {MAX_DRIFT_RECOVERY_LINES}).",
                    )

        if not matches:
            hint = _detect_whitespace_or_closest_hint(norm_content, norm_target)
            return None, f"{rel_path} hunk #{h_idx}: target not found.{hint}"
        if len(matches) > 1 and not hunk.replace_all:
            locs = ", ".join(f"L{_offset_to_line(line_starts, off)}" for off in matches[:5])
            return None, f"{rel_path} hunk #{h_idx}: ambiguous target matched {len(matches)} times ({locs}); pass start_line/end_line or replace_all=True."

        for off in matches:
            spans.append((off, off + len(norm_target), norm_repl))

    # Reject overlapping hunk spans
    spans.sort(key=lambda item: (item[0], item[1]))
    for idx in range(1, len(spans)):
        if spans[idx][0] < spans[idx - 1][1]:
            return None, f"{rel_path}: overlapping edit hunks detected."

    # Apply spans from back to front
    updated = norm_content
    for start, end, repl in reversed(spans):
        updated = updated[:start] + repl + updated[end:]

    final_text = updated.replace("\n", "\r\n") if uses_crlf else updated
    diff_text = ""
    if include_diff:
        diff_text = "".join(
            difflib.unified_diff(
                norm_content.splitlines(keepends=True),
                updated.splitlines(keepends=True),
                fromfile=f"a/{rel_path}",
                tofile=f"b/{rel_path}",
                n=2,
            )
        )
    return (
        _PlannedWrite(abs_path, rel_path, final_text.encode("utf-8"), stat.S_IMODE(st.st_mode), diff_text),
        None,
    )


def _commit_planned_write(plan: _PlannedWrite) -> None:
    parent = os.path.dirname(plan.abs_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{plan.abs_path}.synapse_tmp.{uuid.uuid4().hex[:8]}"
    with open(tmp_path, "wb") as fh:
        fh.write(plan.new_bytes)
    if plan.original_mode is not None and os.name != "nt":
        os.chmod(tmp_path, plan.original_mode)
    os.replace(tmp_path, plan.abs_path)


def apply_batch_edits(
    cwd: str,
    edits: Sequence[FileEditRequestDTO],
    dry_run: bool = False,
    best_effort: bool = False,
    diff: bool = False,
    verify_cmd: Optional[str] = None,
    allow_outside_cwd: bool = False,
) -> BatchEditResultDTO:
    """Applies up to 50 file edits atomically (or per-file atomic in best_effort) with optional inline verify."""
    if not edits:
        return BatchEditResultDTO(False, (), (), ("'edits' must contain at least 1 file edit request.",))
    if len(edits) > MAX_BATCH_FILES:
        return BatchEditResultDTO(
            False,
            (),
            (),
            (f"'edits' supports at most {MAX_BATCH_FILES} files per call (received {len(edits)}).",),
        )
    if not os.path.isdir(cwd):
        return BatchEditResultDTO(False, (), (), (f"Workspace cwd does not exist: {cwd}",))

    planned: List[_PlannedWrite] = []
    failed: List[str] = []
    diagnostics: List[str] = []

    for req in edits:
        plan, err = _plan_single_file(cwd, req, allow_outside_cwd=allow_outside_cwd, include_diff=diff)
        if err is not None:
            failed.append(req.path)
            diagnostics.append(err)
        elif plan is not None:
            planned.append(plan)

    if failed and not best_effort:
        return BatchEditResultDTO(
            success=False,
            modified_files=(),
            failed_files=tuple(failed),
            diagnostics=tuple(diagnostics),
        )

    modified: List[str] = []
    diffs: List[str] = []
    for plan in planned:
        if not dry_run:
            _commit_planned_write(plan)
        modified.append(plan.rel_path)
        if plan.diff_text:
            diffs.append(plan.diff_text)

    verify_exit: Optional[int] = None
    verify_out = ""
    if verify_cmd and not dry_run and not failed:
        cmd_parts = _split_verify_command(verify_cmd)
        proc = subprocess.run(
            cmd_parts,
            cwd=cwd,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        verify_exit = proc.returncode
        combined = "\n".join(part for part in (proc.stdout, proc.stderr) if part)
        verify_out = fit_sections_to_utf8_budget(
            [combined], max_bytes=4_000, truncate_mode="head-tail"
        ).text

    overall_ok = (len(failed) == 0) and (verify_exit in (None, 0))
    diff_summary = fit_sections_to_utf8_budget(diffs, max_bytes=DEFAULT_INLINE_MAX_BYTES, truncate_mode="head").text if diffs else ""
    return BatchEditResultDTO(
        success=overall_ok,
        modified_files=tuple(modified),
        failed_files=tuple(failed),
        diagnostics=tuple(diagnostics),
        diff_text=diff_summary,
        verify_exit_code=verify_exit,
        verify_output=verify_out,
    )


def _split_verify_command(verify_cmd: str, *, posix: Optional[bool] = None) -> List[str]:
    """Splits a verify command string safely across POSIX and Windows paths."""
    use_posix = (os.name != "nt") if posix is None else posix
    raw_parts = shlex.split(verify_cmd, posix=use_posix)
    if use_posix:
        return raw_parts
    return [
        part[1:-1] if len(part) >= 2 and part[0] == part[-1] and part[0] in ("'", '"') else part
        for part in raw_parts
    ]


def parse_edit_requests_from_dicts(raw_edits: Sequence[Dict[str, Any]]) -> List[FileEditRequestDTO]:
    """Converts JSON-like dict payloads into typed FileEditRequestDTO objects."""
    requests: List[FileEditRequestDTO] = []
    for item in raw_edits:
        raw_hunks = item.get("hunks") or []
        hunks = tuple(
            EditHunkDTO(
                target=str(h["target"]),
                replacement=str(h["replacement"]),
                start_line=h.get("start_line") or h.get("startLine"),
                end_line=h.get("end_line") or h.get("endLine"),
                replace_all=bool(h.get("replace_all") or h.get("replaceAll", False)),
            )
            for h in raw_hunks
        )
        requests.append(
            FileEditRequestDTO(
                path=str(item["path"]),
                hunks=hunks,
                create=item.get("create"),
                overwrite=bool(item.get("overwrite", False)),
            )
        )
    return requests


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Atomic Multi-Hunk Batch Editor CLI")
    parser.add_argument("--stdin", action="store_true", help="Read JSON edit payload from stdin")
    parser.add_argument("--file", default=None, help="Path to JSON edit payload file")
    parser.add_argument("--json", action="store_true", help="Emit JSON result")
    args = parser.parse_args(argv)

    if args.file:
        raw_payload = open(args.file, "r", encoding="utf-8").read()
    elif args.stdin:
        raw_payload = sys.stdin.read()
    else:
        parser.print_help()
        return 1

    data = json.loads(raw_payload)
    reqs = parse_edit_requests_from_dicts(data.get("edits") or [])
    result = apply_batch_edits(
        cwd=str(data.get("cwd") or os.getcwd()),
        edits=reqs,
        dry_run=bool(data.get("dry_run") or data.get("dryRun", False)),
        best_effort=bool(data.get("best_effort") or data.get("bestEffort", False)),
        diff=bool(data.get("diff", False)),
        verify_cmd=data.get("verify"),
    )
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False))
    else:
        print(f"success={result.success} modified={len(result.modified_files)} failed={len(result.failed_files)}")
    return 0 if result.success else 1


if __name__ == "__main__":
    sys.exit(main())
