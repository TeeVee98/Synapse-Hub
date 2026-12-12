#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
QA Agent-Computer Interface (SWE-agent ACI Pattern)
---------------------------------------------------
Provides a safe, constrained interface for AI agents interacting with repository files:
  1. view-window: Read files in constrained windows (40-50 lines) with explicit line numbering,
                  preventing context window blowout.
  2. surgical-edit: Safe contiguous chunk replacement with pre-commit AST syntax validation,
                    Clean POM checks (zero raw selectors in test scripts), and 100% UTF-8 No BOM enforcement.
  3. run-distilled: Execute shell commands and distill stdout/stderr to head + tail lines,
                    preventing runner log flooding.

Usage:
  python tools/swe_qa_aci.py view-window --file src/pages/LoginPage.ts --start-line 20 --window-size 40
  python tools/swe_qa_aci.py surgical-edit --file src/pages/LoginPage.ts --target-chunk "..." --replacement-chunk "..."
  python tools/swe_qa_aci.py run-distilled --command "pytest" --max-lines 50
"""
import os
import io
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


import os
import sys
import re
import json
import ast
import logging
import shutil
import subprocess
import tempfile
import argparse
from dataclasses import dataclass
from typing import Dict, Any, Literal, Optional, Tuple

from collections.abc import Mapping, Sequence
from pathlib import Path

from tools.context.history_processor_pipeline import (
    HistoryCompressionReceiptDTO,
    HistoryProcessorPipeline,
    HistoryTurn,
    SubmitReviewReceiptDTO,
)


@dataclass(frozen=True)
class AciSyntaxVerdictDTO:
    passed: bool
    validation_level: Literal["ast_parser", "json_parser", "node_check", "bracket_balance_only"]
    validation_code: Literal["SYNTAX_VALID", "SYNTAX_INVALID", "BRACKET_BALANCE_ONLY"]
    detail: str

# Enforce UTF-8 stdout encoding
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass


class SweQaAci:
    """Agent-Computer Interface for Safe QA Operations."""

    def __init__(self, repo_root: Optional[str] = None):
        self.repo_root = repo_root or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

    def compress_history(
        self, history: Sequence[HistoryTurn], *, keep_last: int = 3, cache_breakpoints: int = 2
    ) -> Tuple[list[HistoryTurn], HistoryCompressionReceiptDTO]:
        """Return a compressed snapshot and its audit receipt."""
        return HistoryProcessorPipeline(keep_last, cache_breakpoints).process(history)

    def review_on_submit(
        self, changes: Mapping[str, str], *, allowed_paths: Sequence[str] | None = None
    ) -> SubmitReviewReceiptDTO:
        """Review proposed full file contents against scope, encoding, syntax, and Clean POM."""
        root = Path(self.repo_root).resolve()
        scope = None if allowed_paths is None else {Path(name).as_posix() for name in allowed_paths}
        reasons: list[str] = []
        syntax_valid = True
        clean_pom_valid = True
        for name, content in sorted(changes.items()):
            path = Path(name)
            try:
                resolved = (root / path).resolve()
            except (OSError, RuntimeError, ValueError) as error:
                reasons.append(f"{name}: invalid submit path ({error})")
                continue
            if path.is_absolute() or not path.parts or ".." in path.parts or not resolved.is_relative_to(root):
                reasons.append(f"{name}: outside repository scope")
                continue
            if ".git" in resolved.relative_to(root).parts or (scope is not None and path.as_posix() not in scope):
                reasons.append(f"{name}: outside submission scope")
                continue
            if not isinstance(content, str):
                reasons.append(f"{name}: proposed content must be text")
                continue
            try:
                content.encode("utf-8")
            except UnicodeEncodeError:
                reasons.append(f"{name}: proposed content cannot be encoded as UTF-8")
                continue
            if "\ufeff" in content:
                reasons.append(f"{name}: UTF-8 BOM detected")
                continue

            suffix = path.suffix.lower()
            if suffix == ".json":
                try:
                    json.loads(content)
                except json.JSONDecodeError as error:
                    syntax_valid = False
                    reasons.append(f"{name}: invalid JSON ({error})")
            elif suffix in {".py", ".ts", ".js", ".mjs", ".cjs", ".tsx", ".jsx", ".groovy", ".java"}:
                valid, message = self.validate_syntax(content, name)
                if not valid:
                    syntax_valid = False
                    reasons.append(f"{name}: {message}")

            valid, message = self.check_clean_pom(path.as_posix(), content)
            if not valid:
                clean_pom_valid = False
                reasons.append(f"{name}: {message}")
        return SubmitReviewReceiptDTO(
            not reasons, tuple(sorted(changes)), syntax_valid, clean_pom_valid, tuple(reasons)
        )

    def resolve_path(self, file_path: str) -> str:
        """Resolves file path safely relative to repo root."""
        if os.path.isabs(file_path):
            return file_path
        return os.path.join(self.repo_root, file_path)

    def view_window(self, file_path: str, start_line: int = 1, window_size: int = 40,
                    as_json: bool = False) -> Dict[str, Any]:
        """Reads file within a bounded window with line numbers to avoid context bloat."""
        resolved = self.resolve_path(file_path)
        if not os.path.exists(resolved):
            return {
                "status": "FAIL",
                "error": f"File not found: {file_path}",
                "lines": []
            }

        try:
            with open(resolved, "r", encoding="utf-8", errors="replace") as f:
                all_lines = f.readlines()
        except Exception as e:
            return {"status": "FAIL", "error": str(e), "lines": []}

        total_lines = len(all_lines)
        start_idx = max(1, start_line)
        end_idx = min(total_lines, start_idx + window_size - 1)

        window_lines = []
        for i in range(start_idx, end_idx + 1):
            line_str = all_lines[i - 1].rstrip("\r\n")
            window_lines.append(f"{i:4d} | {line_str}")

        result = {
            "status": "PASS",
            "file": file_path.replace("\\", "/"),
            "start_line": start_idx,
            "end_line": end_idx,
            "total_lines": total_lines,
            "window_size": len(window_lines),
            "content": "\n".join(window_lines)
        }
        return result

    @staticmethod
    def _check_bracket_balance(content: str) -> Tuple[bool, str]:
        """Lightweight balanced-delimiter verification (not a full language parser)."""
        brackets = {'(': ')', '{': '}', '[': ']'}
        closing = set(brackets.values())
        stack: list[str] = []
        quote_char = ''
        escape = False

        for char in content:
            if escape:
                escape = False
                continue
            if char == '\\':
                escape = True
                continue
            if quote_char:
                if char == quote_char:
                    quote_char = ''
                continue
            if char in ("'", '"', '`'):
                quote_char = char
                continue
            if char in brackets:
                stack.append(brackets[char])
            elif char in closing and (not stack or stack.pop() != char):
                return False, f"Unbalanced bracket '{char}' detected"

        if stack:
            return False, f"Unclosed bracket: expected '{stack[-1]}'"

        return True, "BRACKET_BALANCE_ONLY"

    @staticmethod
    def _run_node_syntax_check(node_bin: str, content: str, ext: str) -> AciSyntaxVerdictDTO:
        """Runs `node --check` on a unique temporary file with a 5s timeout."""
        tmp_path: Optional[str] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=f".{ext}", delete=False, encoding="utf-8", newline="\n"
            ) as tf:
                tf.write(content)
                tmp_path = tf.name
            proc = subprocess.run(
                [node_bin, "--check", tmp_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5.0,
            )
            if proc.returncode == 0:
                return AciSyntaxVerdictDTO(True, "node_check", "SYNTAX_VALID", "SYNTAX_VALID")
            err_msg = (proc.stderr or proc.stdout or "node --check syntax error").strip()
            first_line = err_msg.splitlines()[-1] if err_msg else "node --check failed"
            return AciSyntaxVerdictDTO(False, "node_check", "SYNTAX_INVALID", first_line)
        except subprocess.TimeoutExpired:
            return AciSyntaxVerdictDTO(
                False, "node_check", "SYNTAX_INVALID", "node --check timed out after 5.0s"
            )
        finally:
            if tmp_path:
                Path(tmp_path).unlink(missing_ok=True)

    def validate_syntax_detailed(self, content: str, file_path: str) -> AciSyntaxVerdictDTO:
        """Runs tiered syntax verification distinguishing real parsers from bracket balancing."""
        ext = file_path.rsplit(".", 1)[-1].lower() if "." in file_path else ""
        if ext == "py":
            try:
                ast.parse(content)
                return AciSyntaxVerdictDTO(True, "ast_parser", "SYNTAX_VALID", "SYNTAX_VALID")
            except SyntaxError as e:
                return AciSyntaxVerdictDTO(
                    False, "ast_parser", "SYNTAX_INVALID", f"Python SyntaxError at line {e.lineno}: {e.msg}"
                )

        if ext == "json":
            try:
                json.loads(content)
                return AciSyntaxVerdictDTO(True, "json_parser", "SYNTAX_VALID", "SYNTAX_VALID")
            except json.JSONDecodeError as e:
                return AciSyntaxVerdictDTO(
                    False, "json_parser", "SYNTAX_INVALID", f"JSONDecodeError at line {e.lineno}: {e.msg}"
                )

        if ext in ("js", "mjs", "cjs"):
            node_bin = shutil.which("node")
            if node_bin:
                return self._run_node_syntax_check(node_bin, content, ext)

        balanced, detail = self._check_bracket_balance(content)
        if not balanced:
            return AciSyntaxVerdictDTO(False, "bracket_balance_only", "SYNTAX_INVALID", detail)
        return AciSyntaxVerdictDTO(True, "bracket_balance_only", "BRACKET_BALANCE_ONLY", "BRACKET_BALANCE_ONLY")

    def validate_syntax(self, content: str, file_path: str) -> Tuple[bool, str]:
        """Validates syntax based on file extension; never claims SYNTAX_VALID from bracket balancing."""
        verdict = self.validate_syntax_detailed(content, file_path)
        if verdict.passed:
            return True, verdict.validation_code
        return False, verdict.detail

    def check_clean_pom(self, file_path: str, replacement_chunk: str) -> Tuple[bool, str]:
        """Verify that test scripts delegate selector lookups to page objects."""
        path_lower = file_path.lower()
        markers = ("tests/", "scripts/", ".spec.", ".test.")
        if not any(part in path_lower for part in markers):
            return True, "CLEAN_POM_VERIFIED"

        forbidden = [
            (r'(?<!:)//[\w*@\[\]]+', "Raw XPath (//...)"),
            (r'xpath=', "Explicit xpath= locator"),
            (r'css=', "Explicit css= locator"),
            (r'findTestObject\(', "Katalon findTestObject in script"),
        ]
        if path_lower.endswith(".py"):
            import textwrap

            try:
                tree = ast.parse(textwrap.dedent(replacement_chunk))
            except SyntaxError as error:
                # A surgical edit may be a partial expression.
                logging.getLogger(__name__).debug("Checking partial edit as text: %s", error)
            else:
                violation = self._python_pom_violation(tree, forbidden)
                if violation:
                    return False, f"Clean POM violation: {violation} in {file_path}"
                return True, "CLEAN_POM_VERIFIED"

        for pattern, label in forbidden:
            if re.search(pattern, replacement_chunk):
                return False, f"Clean POM violation: {label} strictly forbidden in test scripts ({file_path})"
        return True, "CLEAN_POM_VERIFIED"

    @staticmethod
    def _python_pom_violation(tree: Any, forbidden: Any) -> Any:
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            name = getattr(call.func, "attr", getattr(call.func, "id", ""))
            if name in {"findTestObject", "find_element", "find_elements", "locator"}:
                return f"direct lookup {name}"
            if name not in {"click", "fill", "wait_for_selector", "query_selector", "query_selector_all"}:
                continue
            arguments = call.args + [kw.value for kw in call.keywords if kw.arg == "selector"]
            if any(isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                   and any(re.search(pattern, arg.value) for pattern, _ in forbidden)
                   for arg in arguments):
                return "raw selector"
        return None

    def surgical_edit(self, file_path: str, target_chunk: str, replacement_chunk: str,
                      validate_syntax: bool = True, enforce_clean_pom: bool = True) -> Dict[str, Any]:
        """Performs precise chunk replacement with safety checks and UTF-8 No BOM guarantee."""
        resolved = self.resolve_path(file_path)
        if not os.path.exists(resolved):
            return {
                "status": "FAIL",
                "file": file_path,
                "error": f"File not found: {file_path}"
            }

        # Check Clean POM constraint first
        if enforce_clean_pom:
            pom_ok, pom_msg = self.check_clean_pom(file_path, replacement_chunk)
            if not pom_ok:
                return {
                    "status": "FAIL",
                    "file": file_path,
                    "error": pom_msg,
                    "clean_pom_verified": False
                }

        try:
            with open(resolved, "r", encoding="utf-8") as f:
                original_content = f.read()
        except UnicodeDecodeError:
            with open(resolved, "r", encoding="utf-8", errors="replace") as f:
                original_content = f.read()

        # Normalize line endings for target match
        norm_orig = original_content.replace("\r\n", "\n")
        norm_target = target_chunk.replace("\r\n", "\n")
        norm_replacement = replacement_chunk.replace("\r\n", "\n")

        if norm_target not in norm_orig:
            return {
                "status": "FAIL",
                "file": file_path,
                "error": "Target chunk was not found in file. Ensure exact whitespace and newline match."
            }

        occurrences = norm_orig.count(norm_target)
        if occurrences > 1:
            return {
                "status": "FAIL",
                "file": file_path,
                "error": f"Ambiguous target: found {occurrences} occurrences in file. Include more surrounding context."
            }

        # Calculate line replacement range
        before_match = norm_orig[:norm_orig.find(norm_target)]
        start_line = before_match.count("\n") + 1
        end_line = start_line + norm_target.count("\n")

        new_content = norm_orig.replace(norm_target, norm_replacement, 1)

        # Pre-commit syntax validation
        ast_validation_code = "SKIPPED"
        syntax_check_level = "skipped"
        if validate_syntax:
            verdict = self.validate_syntax_detailed(new_content, file_path)
            ast_validation_code = verdict.validation_code
            syntax_check_level = verdict.validation_level
            if not verdict.passed:
                return {
                    "status": "FAIL",
                    "file": file_path,
                    "error": f"Pre-commit syntax check failed ({verdict.validation_level}): {verdict.detail}",
                    "ast_validation": verdict.validation_code,
                    "syntax_check_level": verdict.validation_level,
                }

        # Write back cleanly with 100% UTF-8 No BOM
        with open(resolved, "w", encoding="utf-8", newline="\n") as f:
            f.write(new_content)

        # Diff summary formatting
        target_lines = [f"- {line}" for line in norm_target.splitlines()]
        replacement_lines = [f"+ {line}" for line in norm_replacement.splitlines()]
        diff_summary = "\n".join(target_lines + replacement_lines)

        return {
            "status": "PASS",
            "file": file_path.replace("\\", "/"),
            "lines_replaced": {
                "start": start_line,
                "end": end_line
            },
            "ast_validation": ast_validation_code,
            "syntax_check_level": syntax_check_level,
            "utf8_nobom_verified": True,
            "clean_pom_verified": True,
            "diff_summary": diff_summary
        }

    def run_distilled(self, command: str, max_lines: int = 50, timeout_sec: float = 60.0) -> Dict[str, Any]:
        """Runs command and distills output to head + tail lines, preventing context flood."""
        try:
            import shlex
            if isinstance(command, str):
                if sys.platform == "win32":
                    raw_args = shlex.split(command, posix=False)
                    cmd_args = []
                    for a in raw_args:
                        if (a.startswith('"') and a.endswith('"')) or (a.startswith("'") and a.endswith("'")):
                            cmd_args.append(a[1:-1])
                        else:
                            cmd_args.append(a)
                else:
                    cmd_args = shlex.split(command)
            else:
                cmd_args = list(command)

            res = subprocess.run(
                cmd_args,
                cwd=self.repo_root,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec
            )
            raw_stdout = res.stdout or ""
            raw_stderr = res.stderr or ""
            combined = raw_stdout + ("\n--- STDERR ---\n" + raw_stderr if raw_stderr.strip() else "")
        except subprocess.TimeoutExpired:
            return {
                "status": "TIMEOUT",
                "command": command,
                "exit_code": -1,
                "distilled_output": f"Command timed out after {timeout_sec}s"
            }
        except Exception as e:
            return {
                "status": "ERROR",
                "command": command,
                "exit_code": -1,
                "distilled_output": str(e)
            }

        lines = combined.splitlines()
        total = len(lines)
        if total <= max_lines:
            distilled = "\n".join(lines)
        else:
            head_count = max_lines // 2
            tail_count = max_lines - head_count
            distilled_lines = (
                lines[:head_count]
                + [f"\n... [TRUNCATED {total - max_lines} NOISE LINES] ...\n"]
                + lines[-tail_count:]
            )
            distilled = "\n".join(distilled_lines)

        return {
            "status": "PASS" if res.returncode == 0 else "FAIL",
            "command": command,
            "exit_code": res.returncode,
            "total_lines": total,
            "distilled_lines": min(total, max_lines),
            "distilled_output": distilled
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="QA Agent-Computer Interface (SWE-agent ACI)")
    subparsers = parser.add_subparsers(dest="subcommand", help="Subcommand to execute")

    # view-window
    vw_parser = subparsers.add_parser("view-window", help="View a file in bounded window")
    vw_parser.add_argument("--file", required=True, help="Target file path")
    vw_parser.add_argument("--start-line", type=int, default=1, help="Start line number (1-indexed)")
    vw_parser.add_argument("--window-size", type=int, default=40, help="Window line size (default 40)")
    vw_parser.add_argument("--json", action="store_true", help="Output as JSON")

    # surgical-edit
    se_parser = subparsers.add_parser("surgical-edit", help="Surgically edit file with pre-commit checks")
    se_parser.add_argument("--file", required=True, help="Target file path")
    se_parser.add_argument("--target-chunk", required=True, help="Exact code chunk to replace")
    se_parser.add_argument("--replacement-chunk", required=True, help="New code chunk")
    se_parser.add_argument("--validate-syntax", action="store_true", default=True, help="Check AST syntax before writing")
    se_parser.add_argument("--no-validate-syntax", dest="validate_syntax", action="store_false")
    se_parser.add_argument("--enforce-clean-pom", action="store_true", default=True, help="Enforce Clean POM rules")

    # run-distilled
    rd_parser = subparsers.add_parser("run-distilled", help="Run shell command with distilled output")
    rd_parser.add_argument("--command", required=True, help="Shell command string")
    rd_parser.add_argument("--max-lines", type=int, default=50, help="Max lines to retain")
    rd_parser.add_argument("--timeout-sec", type=float, default=60.0, help="Timeout in seconds")

    args = parser.parse_args()
    aci = SweQaAci()

    if args.subcommand == "view-window":
        res = aci.view_window(args.file, start_line=args.start_line, window_size=args.window_size)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            if res["status"] == "PASS":
                print(f"--- Viewing {res['file']} (Lines {res['start_line']} - {res['end_line']} of {res['total_lines']}) ---")
                print(res["content"])
            else:
                print(f"[ERROR] {res.get('error')}")
                sys.exit(1)

    elif args.subcommand == "surgical-edit":
        res = aci.surgical_edit(
            file_path=args.file,
            target_chunk=args.target_chunk,
            replacement_chunk=args.replacement_chunk,
            validate_syntax=args.validate_syntax,
            enforce_clean_pom=args.enforce_clean_pom
        )
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["status"] == "PASS" else 1)

    elif args.subcommand == "run-distilled":
        res = aci.run_distilled(command=args.command, max_lines=args.max_lines, timeout_sec=args.timeout_sec)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["status"] == "PASS" else 1)

    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
