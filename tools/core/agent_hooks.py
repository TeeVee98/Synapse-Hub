#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/core/agent_hooks.py — Native PreToolUse / PostToolUse Lifecycle Hooks.

Provides fast (< 200ms) deterministic lifecycle enforcement for AI coding agents:
  - PreToolUse (Bash): delegates to tools/lint/pre_bash_guard.py via stdin JSON or CLI.
  - PostToolUse (Edit/Write): checks UTF-8 No BOM, Python AST syntax validity, and
    static defects via tools/lint/infer_linter.py::analyze_script.
  - Settings Generator: emits deterministic .claude/settings.json hook definitions.
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import asdict, dataclass
import json
import os
import sys
from typing import Any, Dict, List, Literal, Optional

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

_UTF8_BOM = b"\xef\xbb\xbf"
_LINTABLE_EXTS = frozenset({".py", ".ts", ".tsx", ".js", ".jsx", ".groovy", ".java", ".cs"})


@dataclass(frozen=True)
class AgentHookVerdictDTO:
    """Structured lifecycle hook evaluation result."""

    hook_event: Literal["PreToolUse", "PostToolUse"]
    file_path: str
    passed: bool
    violations_count: int
    remediation_hints: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_claude_hooks_settings() -> Dict[str, Any]:
    """Builds the canonical .claude/settings.json hook wiring payload."""
    return {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "python3 tools/core/agent_hooks.py --pre-bash-stdin --json",
                        }
                    ],
                }
            ],
            "PostToolUse": [
                {
                    "matcher": "Edit|Write|MultiEdit",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "python3 tools/core/agent_hooks.py --post-edit-stdin --json",
                        }
                    ],
                }
            ],
        }
    }


def _resolve_target_path(file_path: str, repo_root: str) -> str:
    if os.path.isabs(file_path):
        return file_path
    base = repo_root or _REPO_ROOT
    return os.path.join(base, file_path)


def run_post_edit_hook(file_path: str, repo_root: str = "") -> AgentHookVerdictDTO:
    """Runs UTF-8 No BOM, syntax, and single-file AST defect checks after a file edit."""
    if not isinstance(file_path, str) or not file_path.strip():
        raise ValueError("file_path must be a non-empty string.")

    resolved = _resolve_target_path(file_path.strip(), repo_root)
    if not os.path.isfile(resolved):
        return AgentHookVerdictDTO(
            hook_event="PostToolUse",
            file_path=file_path,
            passed=False,
            violations_count=1,
            remediation_hints=[f"Target file not found: {resolved}"],
        )

    hints: List[str] = []
    with open(resolved, "rb") as fh:
        raw_bytes = fh.read()

    if raw_bytes.startswith(_UTF8_BOM):
        hints.append(f"Strip forbidden UTF-8 BOM (0xEF,0xBB,0xBF) from {file_path}.")
        raw_bytes = raw_bytes[len(_UTF8_BOM):]

    text = raw_bytes.decode("utf-8", errors="replace")
    ext = os.path.splitext(resolved)[1].lower()

    if ext == ".py":
        try:
            ast.parse(text, filename=resolved)
        except SyntaxError as exc:
            hints.append(f"Fix Python syntax error at line {exc.lineno}: {exc.msg}")

    if ext in _LINTABLE_EXTS:
        from tools.lint.infer_linter import analyze_script

        report = analyze_script(resolved, source_content=text)
        for defect in report.get("defects", []):
            severity = str(defect.get("severity", "WARNING")).upper()
            if severity == "CRITICAL":
                line_no = defect.get("line", "?")
                d_type = defect.get("type", "DEFECT")
                msg = defect.get("message", "Static defect detected")
                hints.append(f"[{d_type} L{line_no}] {msg}")

    return AgentHookVerdictDTO(
        hook_event="PostToolUse",
        file_path=file_path,
        passed=(len(hints) == 0),
        violations_count=len(hints),
        remediation_hints=hints,
    )


def run_pre_bash_from_payload(payload: Dict[str, Any], cwd: Optional[str] = None) -> Dict[str, Any]:
    """Evaluates Claude Code PreToolUse Bash stdin JSON against pre_bash_guard."""
    from tools.lint.pre_bash_guard import normalize_and_inspect_shell

    tool_input = payload.get("tool_input") if isinstance(payload, dict) else {}
    command = ""
    if isinstance(tool_input, dict):
        command = str(tool_input.get("command") or "")
    elif isinstance(payload, dict) and "command" in payload:
        command = str(payload.get("command") or "")

    verdict = normalize_and_inspect_shell(command, cwd=cwd)
    return {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow" if verdict.allowed else "deny",
        "permissionDecisionReason": verdict.reason,
        "violationCode": verdict.violation_code,
    }


def sync_claude_hooks(repo_root: str = _REPO_ROOT, check_only: bool = False) -> bool:
    """Synchronizes or checks .claude/settings.json hooks. Returns True iff drift detected."""
    settings_path = os.path.join(repo_root, ".claude", "settings.json")
    expected_obj = build_claude_hooks_settings()
    expected_text = json.dumps(expected_obj, indent=2, ensure_ascii=False) + "\n"

    existing_text: Optional[str] = None
    if os.path.isfile(settings_path):
        with open(settings_path, "r", encoding="utf-8") as fh:
            existing_text = fh.read()

    if existing_text == expected_text:
        return False

    if check_only:
        return True

    os.makedirs(os.path.dirname(settings_path), exist_ok=True)
    with open(settings_path, "w", encoding="utf-8") as fh:
        fh.write(expected_text)
    return False


def _read_stdin_json() -> Dict[str, Any]:
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Native Agent Lifecycle Hook Runner (PreToolUse / PostToolUse)")
    parser.add_argument("--post-edit", default=None, help="Run PostToolUse checks on a single file path")
    parser.add_argument("--post-edit-stdin", action="store_true", help="Read PostToolUse JSON payload from stdin")
    parser.add_argument("--pre-bash-stdin", action="store_true", help="Read PreToolUse Bash JSON payload from stdin")
    parser.add_argument("--sync", action="store_true", help="Write .claude/settings.json hook configuration")
    parser.add_argument("--check", action="store_true", help="Check .claude/settings.json hook drift without writing")
    parser.add_argument("--repo-root", default=_REPO_ROOT, help="Repository root directory")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    if args.pre_bash_stdin:
        payload = _read_stdin_json()
        res = run_pre_bash_from_payload(payload, cwd=args.repo_root)
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res["permissionDecision"] == "allow" else 2

    if args.post_edit_stdin:
        payload = _read_stdin_json()
        tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
        target = str(tool_input.get("file_path") or payload.get("file_path") or "")
        if not target:
            out = AgentHookVerdictDTO("PostToolUse", "", True, 0, []).to_dict()
            print(json.dumps(out, indent=2, ensure_ascii=False))
            return 0
        verdict = run_post_edit_hook(target, repo_root=args.repo_root)
        print(json.dumps(verdict.to_dict(), indent=2, ensure_ascii=False))
        return 0 if verdict.passed else 1

    if args.post_edit is not None:
        try:
            verdict = run_post_edit_hook(args.post_edit, repo_root=args.repo_root)
        except ValueError as exc:
            if args.json:
                print(json.dumps({"hook_event": "PostToolUse", "passed": False, "error": str(exc)}))
            else:
                print(f"[ERROR] {exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(verdict.to_dict(), indent=2, ensure_ascii=False))
        else:
            status = "PASS" if verdict.passed else "FAIL"
            print(f"[{status}] PostToolUse {verdict.file_path} ({verdict.violations_count} violation(s))")
        return 0 if verdict.passed else 1

    if args.sync or args.check:
        drift = sync_claude_hooks(repo_root=args.repo_root, check_only=args.check)
        if args.json:
            print(json.dumps({"drift_detected": drift, "check_only": args.check}))
        return 1 if (args.check and drift) else 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
