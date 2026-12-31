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
from dataclasses import asdict, dataclass, field
import json
import logging
import os
import shutil
import sqlite3
import io
import sys
import time
from typing import Any, Callable, Dict, List, Literal, Optional, Tuple
import uuid

_logger = logging.getLogger(__name__)
_POST_REPLACE_THRESHOLD_BYTES = 4096
_PRE_READ_THRESHOLD_BYTES = 16384

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

_UTF8_BOM = b"\xef\xbb\xbf"
_LINTABLE_EXTS = frozenset({".py", ".ts", ".tsx", ".js", ".jsx", ".groovy", ".java", ".cs"})
IDE_ADAPTER_TABLE: Dict[str, Dict[str, Any]] = {
    "claude": {"manifest": ".claude/settings.json", "events": ("PreToolUse", "PostToolUse", "SessionStart", "UserPromptSubmit")},
    "codex": {"manifest": ".codex/hooks.json", "events": ("PreToolUse", "PostToolUse", "SessionStart", "UserPromptSubmit")},
    "gemini": {"manifest": ".gemini/settings.json", "events": ("BeforeTool", "AfterTool", "SessionStart", "BeforeAgent")},
    "qwen": {"manifest": ".qwen/settings.json", "events": ("PreToolUse", "PostToolUse", "SessionStart")},
    "copilot-cli": {"manifest": ".github/hooks/hooks.json", "events": ("preToolUse", "postToolUse", "sessionStart")},
    "vscode": {"manifest": ".vscode/hooks.json", "events": ("PreToolUse", "PostToolUse", "SessionStart")},
    "kiro": {"manifest": ".kiro/hooks/synapse.json", "events": ("PreToolUse", "PostToolUse", "SessionStart")},
    "zcode": {"manifest": ".zcode/hooks.json", "events": ("PreToolUse", "PostToolUse")},
    "antigravity": {"manifest": "ai-agents/hooks/hooks.json", "events": ("PreToolUse", "PostToolUse", "SessionStart", "UserPromptSubmit")},
    "cursor": {"manifest": ".cursor/hooks.json", "events": ("beforeShellExecution", "afterFileEdit", "sessionStart")},
}

_HOST_MANIFEST_MAP: Dict[str, str] = {
    host: str(meta["manifest"]) for host, meta in IDE_ADAPTER_TABLE.items()
}


@dataclass(frozen=True)
class HookGuardDecisionDTO:
    """Pure decision record for adaptive read gating, summary tier, and subagent budget advisory."""

    base_threshold: int
    effective_threshold: int
    effective_read_span: int
    summary_tier: Literal["ast", "regex", "head_tail", "pass_through"]
    over_budget_warning: Optional[str] = None


def compute_effective_read_span(
    total_lines: int,
    offset: Optional[int],
    limit: Optional[int],
    default_page: int = 2000,
) -> int:
    """Computes effective lines pulled by a Read call, closing the default-page bypass leak."""
    start_opt = offset if (offset is not None and offset > 0) else None
    lim = limit if (limit is not None and limit > 0) else None
    if start_opt is None and lim is None:
        return max(0, total_lines)
    start = start_opt if start_opt is not None else 0
    page = lim if lim is not None else default_page
    return max(0, min(page, total_lines - start))


_DEFAULT_CONTEXT_RUNTIME: Dict[str, Any] = {
    "read_only_mcp_default": False,
    "adaptive_hook_threshold": True,
    "strict_pre_edit": False,
    "discover_threshold_bytes": 4096,
    "retrieval_min_ndcg": 0.95,
}


def load_context_runtime_config(repo_root: str = "") -> Dict[str, Any]:
    """Reads synapse.config.json::context_runtime with safe defaults on missing or corrupt config."""
    cfg = dict(_DEFAULT_CONTEXT_RUNTIME)
    if not repo_root:
        return cfg
    cfg_path = os.path.join(repo_root, "synapse.config.json")
    if not os.path.isfile(cfg_path):
        return cfg
    try:
        with open(cfg_path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return cfg
    section = raw.get("context_runtime") if isinstance(raw, dict) else None
    if not isinstance(section, dict):
        return cfg
    for key in ("read_only_mcp_default", "adaptive_hook_threshold", "strict_pre_edit"):
        if isinstance(section.get(key), bool):
            cfg[key] = section[key]
    thresh = section.get("discover_threshold_bytes")
    if isinstance(thresh, int) and not isinstance(thresh, bool) and thresh >= 256:
        cfg["discover_threshold_bytes"] = thresh
    min_ndcg = section.get("retrieval_min_ndcg")
    if isinstance(min_ndcg, (int, float)) and not isinstance(min_ndcg, bool) and 0.5 <= float(min_ndcg) <= 1.0:
        cfg["retrieval_min_ndcg"] = float(min_ndcg)
    return cfg


def compute_adaptive_threshold(
    base_threshold: int,
    saved_tokens: int,
    budget_tokens: int,
    enabled: bool,
    min_floor: int = 50,
) -> int:
    """Scales Read deny threshold down piecewise as session burn pressure rises (opt-in)."""
    if not enabled or budget_tokens <= 0 or saved_tokens <= 0:
        return base_threshold
    burn = saved_tokens / budget_tokens
    if burn < 0.3:
        return base_threshold
    if burn < 0.6:
        factor = 0.75
    elif burn < 0.8:
        factor = 0.5
    else:
        factor = 0.3
    return max(min_floor, round(base_threshold * factor))


def decide_pre_edit(
    tool_name: str,
    file_path: str,
    *,
    mode: Literal["advisory", "deny", "strict"],
    is_code_file: bool,
    file_exists: bool,
    is_prepared: bool,
    bypassed: bool = False,
    outside_project: bool = False,
) -> Tuple[Literal["allow", "deny"], str]:
    """Pure decision gate blocking unprepared partial edits on existing in-project code in strict mode."""
    if tool_name not in ("Edit", "MultiEdit") or not file_path:
        return "allow", ""
    if mode != "strict" or not is_code_file or not file_exists:
        return "allow", ""
    if is_prepared or bypassed or outside_project:
        return "allow", ""
    return "deny", f"Prepare '{file_path}' with read_for_edit before partial {tool_name} in strict mode."


def _try_summary_tier(
    fn: Optional[Callable[[str, str], str]],
    content: str,
    file_path: str,
) -> str:
    if fn is None:
        return ""
    try:
        out = fn(content, file_path)
        return out if isinstance(out, str) and out.strip() else ""
    except Exception as exc:
        _logger.debug("Summary tier failed for %s: %s", file_path, exc)
        return ""


def run_three_tier_summary(
    content: str,
    file_path: str,
    *,
    ast_fn: Optional[Callable[[str, str], str]] = None,
    regex_fn: Optional[Callable[[str, str], str]] = None,
    head_tail_fn: Optional[Callable[[str, str], str]] = None,
) -> Tuple[Literal["ast", "regex", "head_tail", "pass_through"], str]:
    """Executes AST -> regex -> head/tail summary tiers, failing open to pass_through."""
    tiers: Tuple[Tuple[Literal["ast", "regex", "head_tail"], Optional[Callable[[str, str], str]]], ...] = (
        ("ast", ast_fn),
        ("regex", regex_fn),
        ("head_tail", head_tail_fn),
    )
    for tier_name, fn in tiers:
        result = _try_summary_tier(fn, content, file_path)
        if result:
            return tier_name, result
    return "pass_through", ""


@dataclass(frozen=True)
class ContextGuardVerdictDTO:
    """Context-mode guard verdict for PreToolUse / PostToolUse / UserPromptSubmit / SessionStart."""

    hook_event: Literal["PreToolUse", "PostToolUse", "UserPromptSubmit", "SessionStart"]
    decision: Literal["allow", "deny", "replace", "hint"]
    output_text: str
    source_handle: Optional[str] = None
    spooled: bool = False
    lost_bet_bypass: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AgentHookVerdictDTO:
    """Structured lifecycle hook evaluation result."""

    hook_event: Literal["PreToolUse", "PostToolUse"]
    file_path: str
    passed: bool
    violations_count: int
    remediation_hints: List[str]
    warnings_count: int = 0
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class MultiIdeHookBundleDTO:
    """Generated lifecycle hook manifests keyed by relative config path."""

    python_executable: str
    manifests: Dict[str, Dict[str, Any]]
    supported_hosts: List[str] = field(default_factory=lambda: ["claude", "cursor", "antigravity"])

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def resolve_python_command(python_cmd: Optional[str] = None) -> str:
    """Resolves a portable Python interpreter command for hook configurations."""
    if isinstance(python_cmd, str) and python_cmd.strip():
        return python_cmd.strip()
    if shutil.which("python"):
        return "python"
    if shutil.which("python3"):
        return "python3"
    return os.path.basename(sys.executable) or "python"


def build_claude_hooks_settings(python_cmd: str = "python3") -> Dict[str, Any]:
    """Builds the canonical .claude/settings.json hook wiring payload."""
    cmd = resolve_python_command(python_cmd)
    guard_prefix = f"{cmd} tools/core/agent_hooks.py --context-guard-stdin --hook-event"
    return {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f"{cmd} tools/core/agent_hooks.py --pre-bash-stdin --json",
                        }
                    ],
                },
                {
                    "matcher": "Read|WebFetch",
                    "hooks": [{"type": "command", "command": f"{guard_prefix} PreToolUse --json"}],
                },
            ],
            "PostToolUse": [
                {
                    "matcher": "Edit|Write|MultiEdit",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f"{cmd} tools/core/agent_hooks.py --post-edit-stdin --json",
                        }
                    ],
                },
                {
                    "matcher": "Bash|Read|WebFetch|execute_tool",
                    "hooks": [{"type": "command", "command": f"{guard_prefix} PostToolUse --json"}],
                },
            ],
            "SessionStart": [
                {
                    "matcher": "compact",
                    "hooks": [{"type": "command", "command": f"{guard_prefix} SessionStart --json"}],
                }
            ],
            "UserPromptSubmit": [
                {
                    "hooks": [{"type": "command", "command": f"{guard_prefix} UserPromptSubmit --json"}],
                }
            ],
        }
    }


def _build_ide_event_entry(ev: str, pre_cmd: str, post_cmd: str, guard_prefix: str) -> List[Dict[str, Any]]:
    low = ev.lower()
    if low in ("pretooluse", "beforetool", "beforeshellexecution"):
        return [
            {"matcher": "Bash", "type": "command", "command": pre_cmd, "timeout": 10},
            {"matcher": "Read|WebFetch", "type": "command", "command": f"{guard_prefix} PreToolUse --json", "timeout": 10},
        ]
    if low in ("posttooluse", "aftertool", "afterfileedit"):
        return [
            {"matcher": "Edit|Write|MultiEdit", "type": "command", "command": post_cmd, "timeout": 10},
            {"matcher": "Bash|Read|WebFetch|execute_tool", "type": "command", "command": f"{guard_prefix} PostToolUse --json", "timeout": 10},
        ]
    if low == "sessionstart":
        return [{"matcher": "compact", "type": "command", "command": f"{guard_prefix} SessionStart --json", "timeout": 10}]
    return [{"type": "command", "command": f"{guard_prefix} UserPromptSubmit --json", "timeout": 10}]


def build_multi_ide_hooks(python_cmd: Optional[str] = None) -> MultiIdeHookBundleDTO:
    """Builds PreToolUse/PostToolUse/ContextGuard hook definitions for supported IDE hosts."""
    cmd = resolve_python_command(python_cmd)
    pre_cmd = f"{cmd} tools/core/agent_hooks.py --pre-bash-stdin --json"
    post_cmd = f"{cmd} tools/core/agent_hooks.py --post-edit-stdin --json"
    guard_prefix = f"{cmd} tools/core/agent_hooks.py --context-guard-stdin --hook-event"
    manifests: Dict[str, Dict[str, Any]] = {
        ".claude/settings.json": build_claude_hooks_settings(python_cmd=cmd),
        ".cursor/hooks.json": {
            "version": 1,
            "hooks": {
                "beforeShellExecution": [{"command": pre_cmd}, {"command": f"{guard_prefix} PreToolUse --json"}],
                "afterFileEdit": [{"command": post_cmd}, {"command": f"{guard_prefix} PostToolUse --json"}],
                "sessionStart": [{"command": f"{guard_prefix} SessionStart --json"}],
            },
        },
        "ai-agents/hooks/hooks.json": {
            "synapse-lifecycle-guard": {
                "enabled": True,
                "PreToolUse": [
                    {"matcher": "Bash", "type": "command", "command": pre_cmd, "timeout": 10},
                    {"matcher": "Read|WebFetch", "type": "command", "command": f"{guard_prefix} PreToolUse --json", "timeout": 10},
                ],
                "PostToolUse": [
                    {"matcher": "Edit|Write|MultiEdit", "type": "command", "command": post_cmd, "timeout": 10},
                    {"matcher": "Bash|Read|WebFetch|execute_tool", "type": "command", "command": f"{guard_prefix} PostToolUse --json", "timeout": 10},
                ],
                "SessionStart": [
                    {"matcher": "compact", "type": "command", "command": f"{guard_prefix} SessionStart --json", "timeout": 10}
                ],
                "UserPromptSubmit": [
                    {"type": "command", "command": f"{guard_prefix} UserPromptSubmit --json", "timeout": 10}
                ],
            }
        },
    }
    for host, meta in IDE_ADAPTER_TABLE.items():
        manifest_path = str(meta["manifest"])
        if manifest_path in manifests:
            continue
        manifests[manifest_path] = {
            "hooks": {
                ev: _build_ide_event_entry(ev, pre_cmd, post_cmd, guard_prefix)
                for ev in meta.get("events", ())
            }
        }
    return MultiIdeHookBundleDTO(
        python_executable=cmd,
        manifests=manifests,
        supported_hosts=list(IDE_ADAPTER_TABLE.keys()),
    )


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
    warnings: List[str] = []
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
        from pathlib import Path
        from tools.lint.infer_linter import _scan_project_root, analyze_script
        from tools.lint.lint_policy import compile_policy, read_config

        root = Path(_scan_project_root(resolved, repo_root)).resolve()
        try:
            policy = compile_policy(root, read_config(root).get("infer_linter", {}))
            report = analyze_script(resolved, source_content=text, repo_root=str(root),
                                    policy=policy.for_file(Path(resolved)))
        except ValueError as exc:
            report = {"defects": [{"type": "INVALID_LINT_CONFIG", "severity": "CRITICAL",
                                    "line": 1, "message": str(exc)}]}
        for defect in report.get("defects", []):
            severity = str(defect.get("severity", "WARNING")).upper()
            line_no = defect.get("line", "?")
            d_type = defect.get("type", "DEFECT")
            msg = defect.get("message", "Static defect detected")
            formatted = f"[{d_type} L{line_no}] {msg}"
            if severity == "CRITICAL":
                hints.append(formatted)
            else:
                warnings.append(formatted)

    return AgentHookVerdictDTO(
        hook_event="PostToolUse",
        file_path=file_path,
        passed=(len(hints) == 0),
        violations_count=len(hints),
        remediation_hints=hints,
        warnings_count=len(warnings),
        warnings=warnings,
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


def _merge_manifest_payload(rel_path: str, incoming: Dict[str, Any], existing_text: Optional[str]) -> str:
    if rel_path == "ai-agents/hooks/hooks.json" and existing_text:
        try:
            existing_obj = json.loads(existing_text)
            if isinstance(existing_obj, dict):
                merged = dict(existing_obj)
                merged.update(incoming)
                return json.dumps(merged, indent=2, ensure_ascii=False) + "\n"
        except json.JSONDecodeError as exc:
            _logger.debug("Replacing invalid JSON in %s: %s", rel_path, exc)
    return json.dumps(incoming, indent=2, ensure_ascii=False) + "\n"


def sync_multi_ide_hooks(
    repo_root: str = _REPO_ROOT,
    hosts: Optional[List[str]] = None,
    python_cmd: Optional[str] = None,
    check_only: bool = False,
) -> bool:
    """Synchronizes or checks hook configurations across selected IDE hosts."""
    selected = hosts if hosts is not None else ["claude"]
    if not selected:
        raise ValueError("hosts must contain at least one IDE target.")
    if selected == ["all"] or "all" in selected:
        selected = list(IDE_ADAPTER_TABLE.keys())
    unknown = [h for h in selected if h not in _HOST_MANIFEST_MAP]
    if unknown:
        raise ValueError(f"Unsupported IDE hook host(s): {', '.join(unknown)}")

    effective_cmd = python_cmd if python_cmd is not None else ("python3" if selected == ["claude"] else None)
    bundle = build_multi_ide_hooks(python_cmd=effective_cmd)
    drift_detected = False
    for host in selected:
        rel_path = _HOST_MANIFEST_MAP[host]
        settings_path = os.path.join(repo_root, rel_path)
        existing_text: Optional[str] = None
        if os.path.isfile(settings_path):
            with open(settings_path, "r", encoding="utf-8") as fh:
                existing_text = fh.read()
        expected_text = _merge_manifest_payload(rel_path, bundle.manifests[rel_path], existing_text)
        if existing_text == expected_text:
            continue
        if check_only:
            drift_detected = True
            continue
        os.makedirs(os.path.dirname(settings_path), exist_ok=True)
        with open(settings_path, "w", encoding="utf-8") as fh:
            fh.write(expected_text)
    return drift_detected


def sync_claude_hooks(repo_root: str = _REPO_ROOT, check_only: bool = False) -> bool:
    """Synchronizes or checks .claude/settings.json hooks. Returns True iff drift detected."""
    return sync_multi_ide_hooks(repo_root=repo_root, hosts=["claude"], python_cmd="python3", check_only=check_only)


def _spool_dir(repo_root: str) -> str:
    return os.path.join(repo_root or _REPO_ROOT, ".synapse", "pending")


def _context_db_for_root(repo_root: str) -> str:
    return os.path.join(repo_root or _REPO_ROOT, ".synapse", "context_store.db")


def _lost_bet_path(repo_root: str) -> str:
    return os.path.join(repo_root or _REPO_ROOT, ".synapse", "lost_bet_state.json")


def _load_lost_bet_state(repo_root: str) -> Dict[str, Dict[str, bool]]:
    path = _lost_bet_path(repo_root)
    if not os.path.isfile(path):
        return {"replaced": {}, "ranged": {}}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return {
                "replaced": dict(data.get("replaced") or {}),
                "ranged": dict(data.get("ranged") or {}),
            }
    except Exception as exc:
        _logger.debug("Failed reading LostBet state: %s", exc)
    return {"replaced": {}, "ranged": {}}


def _save_lost_bet_state(repo_root: str, state: Dict[str, Dict[str, bool]]) -> None:
    path = _lost_bet_path(repo_root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{uuid.uuid4().hex[:8]}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(tmp, path)


def _write_spool_op(repo_root: str, record: Dict[str, Any]) -> str:
    pdir = _spool_dir(repo_root)
    os.makedirs(pdir, exist_ok=True)
    fname = f"{time.time_ns()}_{uuid.uuid4().hex[:8]}.json"
    final_path = os.path.join(pdir, fname)
    tmp_path = f"{final_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(record, fh)
    os.replace(tmp_path, final_path)
    return final_path


def _is_exempt_read_path(file_path: str) -> bool:
    norm = file_path.replace("\\", "/").lower()
    base = os.path.basename(norm)
    if base in ("skill.md", "agents.md"):
        return True
    return "/standards/" in norm or "/playbooks/" in norm or "/.agent/" in norm


def drain_spool(repo_root: str = "", db_path: Optional[str] = None) -> int:
    """Drains pending spooled hook indexing operations FIFO into ContentStore."""
    pdir = _spool_dir(repo_root)
    if not os.path.isdir(pdir):
        return 0
    files = sorted(f for f in os.listdir(pdir) if f.endswith(".json"))
    if not files:
        return 0

    from tools.context.content_store import ContentStore

    target_db = db_path or _context_db_for_root(repo_root)
    store = ContentStore(db_path=target_db, busy_timeout_ms=250)
    drained = 0
    for fname in files:
        fpath = os.path.join(pdir, fname)
        try:
            with open(fpath, "r", encoding="utf-8") as fh:
                rec = json.load(fh)
            raw_kind = str(rec.get("kind") or "content")
            store.index_text(
                session_id=str(rec.get("session_id") or "default"),
                worktree=str(rec.get("worktree") or (repo_root or _REPO_ROOT)),
                label=str(rec.get("label") or "spooled_output"),
                content=str(rec.get("content") or ""),
                kind="path" if raw_kind == "path" else ("url" if raw_kind == "url" else "content"),
            )
            os.remove(fpath)
            drained += 1
        except sqlite3.OperationalError as exc:
            _logger.debug("Spool drain paused on SQLite busy/lock: %s", exc)
            break
        except Exception as exc:
            _logger.debug("Removing corrupt spool entry %s: %s", fname, exc)
            try:
                os.remove(fpath)
            except OSError as rm_exc:
                _logger.debug("Could not remove corrupt spool file: %s", rm_exc)
    return drained


def _guard_pre_read(payload: Dict[str, Any], tool_input: Dict[str, Any], root: str) -> ContextGuardVerdictDTO:
    file_path = str(tool_input.get("file_path") or payload.get("file_path") or "")
    if not file_path:
        return ContextGuardVerdictDTO("PreToolUse", "allow", "")
    resolved = os.path.abspath(_resolve_target_path(file_path, root))
    session_id = str(payload.get("session_id") or "default")
    key = f"{session_id}:{resolved}"
    has_range = any(tool_input.get(k) is not None for k in ("offset", "limit", "view_range", "start_line", "end_line"))
    lb = _load_lost_bet_state(root)

    if has_range:
        if lb["replaced"].get(key):
            lb["ranged"][key] = True
            _save_lost_bet_state(root, lb)
        return ContextGuardVerdictDTO("PreToolUse", "allow", "")
    if _is_exempt_read_path(resolved) or not os.path.isfile(resolved):
        return ContextGuardVerdictDTO("PreToolUse", "allow", "")
    size_bytes = os.path.getsize(resolved)
    if size_bytes <= _PRE_READ_THRESHOLD_BYTES:
        return ContextGuardVerdictDTO("PreToolUse", "allow", "")
    if lb["ranged"].get(key):
        return ContextGuardVerdictDTO(
            "PreToolUse",
            "allow",
            "LostBet bypass enabled after prior ranged Read.",
            lost_bet_bypass=True,
        )

    lb["replaced"][key] = True
    _save_lost_bet_state(root, lb)
    msg = (
        f"Blocked unbounded Read on {os.path.basename(resolved)} ({size_bytes} B > {_PRE_READ_THRESHOLD_BYTES} B). "
        "Use context_index/context_search or pass explicit offset/limit."
    )
    return ContextGuardVerdictDTO("PreToolUse", "replace", msg)


def _guard_pre_tool_use(payload: Dict[str, Any], root: str) -> ContextGuardVerdictDTO:
    tool_name = str(payload.get("tool_name") or "")
    raw_ti = payload.get("tool_input")
    tool_input: Dict[str, Any] = raw_ti if isinstance(raw_ti, dict) else {}
    if tool_name == "Bash" or "command" in tool_input:
        res = run_pre_bash_from_payload(payload, cwd=root)
        if res["permissionDecision"] != "allow":
            return ContextGuardVerdictDTO("PreToolUse", "deny", str(res.get("permissionDecisionReason") or ""))
        return ContextGuardVerdictDTO("PreToolUse", "allow", "")
    if tool_name == "WebFetch":
        url = str(tool_input.get("url") or "")
        return ContextGuardVerdictDTO(
            "PreToolUse",
            "replace",
            f"Use context_index / context_search instead of raw WebFetch ({url}).",
        )
    if tool_name == "Read":
        return _guard_pre_read(payload, tool_input, root)
    return ContextGuardVerdictDTO("PreToolUse", "allow", "")


def _guard_post_tool_use(payload: Dict[str, Any], root: str, busy_ms: int) -> ContextGuardVerdictDTO:
    raw_out = str(payload.get("output") or payload.get("tool_output") or payload.get("stdout") or "")
    raw_bytes = len(raw_out.encode("utf-8", errors="replace"))
    if raw_bytes <= _POST_REPLACE_THRESHOLD_BYTES:
        return ContextGuardVerdictDTO("PostToolUse", "allow", raw_out)

    session_id = str(payload.get("session_id") or "default")
    label = str(payload.get("label") or payload.get("tool_name") or "tool_output")
    try:
        from tools.context.content_store import ContentStore
        from tools.context.shape_digest import ShapeDigestEngine

        store = ContentStore(db_path=_context_db_for_root(root), busy_timeout_ms=max(50, int(busy_ms)))
        receipt = store.index_text(session_id=session_id, worktree=root, label=label, content=raw_out, kind="content")
        digest = ShapeDigestEngine().compute_digest(raw_out, query=label, budget_bytes=256)
        preview = digest.digest_text[:480] if digest is not None else raw_out[:320]
        compact = (
            f"[context_guard: indexed {raw_bytes} B as {receipt.source_handle}; call context_search(source='{receipt.source_handle}')]\n"
            f"{preview}"
        )
        return ContextGuardVerdictDTO("PostToolUse", "replace", compact, source_handle=receipt.source_handle)
    except sqlite3.OperationalError as exc:
        _logger.debug("SQLite busy in PostToolUse, spooling payload: %s", exc)
        _write_spool_op(root, {"session_id": session_id, "worktree": root, "label": label, "content": raw_out, "kind": "content"})
        return ContextGuardVerdictDTO("PostToolUse", "allow", raw_out, spooled=True)


def evaluate_context_guard_hook(
    hook_event: Literal["PreToolUse", "PostToolUse", "UserPromptSubmit", "SessionStart"],
    payload: Dict[str, Any],
    repo_root: str = "",
    db_busy_timeout_ms: int = 250,
) -> ContextGuardVerdictDTO:
    """Evaluates fail-open context guard lifecycle hooks with spooling and LostBet tracking."""
    root = repo_root or _REPO_ROOT
    data = payload if isinstance(payload, dict) else {}
    try:
        if hook_event == "PreToolUse":
            return _guard_pre_tool_use(data, root)
        if hook_event == "PostToolUse":
            return _guard_post_tool_use(data, root, db_busy_timeout_ms)
        if hook_event == "SessionStart":
            if str(data.get("source") or "") != "compact":
                if os.environ.get("SYNAPSE_SESSION_SNAPSHOT", "1").strip().lower() in ("0", "off", "false"):
                    return ContextGuardVerdictDTO("SessionStart", "allow", "")
                from tools.core.session_snapshot import MAX_SNAPSHOT_BYTES, build_workspace_snapshot

                snap_root = str(data.get("cwd") or root)
                snap = build_workspace_snapshot(snap_root, max_bytes=MAX_SNAPSHOT_BYTES)
                if snap is not None and snap.snapshot_text:
                    return ContextGuardVerdictDTO("SessionStart", "hint", snap.snapshot_text)
                return ContextGuardVerdictDTO("SessionStart", "allow", "")
            from tools.core.qa_memory_os import QAMemoryOS, render_submodular_compaction_state

            mem_db = str(data.get("mem_db_path") or os.path.join(root, ".agent_memory", "qa_memory.db"))
            with QAMemoryOS(mem_db) as mem:
                dto = render_submodular_compaction_state(
                    mem,
                    session_id=str(data.get("session_id") or "default"),
                    current_turn=int(data.get("turn") or 1),
                    budget_bytes=int(data.get("budget_bytes") or 2048),
                )
            return ContextGuardVerdictDTO("SessionStart", "hint", dto.state_xml)
        if hook_event == "UserPromptSubmit":
            from tools.core.qa_memory_os import QAMemoryOS

            mem_db = str(data.get("mem_db_path") or os.path.join(root, ".agent_memory", "qa_memory.db"))
            session_id = str(data.get("session_id") or "default")
            prompt = str(data.get("prompt") or "")
            with QAMemoryOS(mem_db) as mem:
                pushed = mem.push_turn_recall(session_id, prompt) if mem.get_core(f"compacted:{session_id}") else {"items": []}
            items = pushed.get("items") or []
            if items:
                text = "\n".join(str(item.get("text") or "") for item in items)
                return ContextGuardVerdictDTO("UserPromptSubmit", "hint", text)
            return ContextGuardVerdictDTO("UserPromptSubmit", "allow", "")
        return ContextGuardVerdictDTO(hook_event, "allow", "")
    except Exception as exc:
        _logger.debug("Context guard failing open for %s: %s", hook_event, exc)
        return ContextGuardVerdictDTO(hook_event, "allow", "")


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
    parser.add_argument("--context-guard-stdin", action="store_true", help="Evaluate ContextGuard hook JSON from stdin")
    parser.add_argument("--hook-event", default="PostToolUse", help="Lifecycle hook event for --context-guard-stdin")
    parser.add_argument("--sync", action="store_true", help="Write IDE lifecycle hook configuration")
    parser.add_argument("--check", action="store_true", help="Check IDE lifecycle hook drift without writing")
    parser.add_argument(
        "--hosts",
        default="claude",
        help="Comma-separated IDE hosts for --sync/--check (claude,cursor,antigravity)",
    )
    parser.add_argument("--python-cmd", default=None, help="Explicit Python interpreter command in hook manifests")
    parser.add_argument("--repo-root", default=_REPO_ROOT, help="Repository root directory")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    if args.pre_bash_stdin:
        payload = _read_stdin_json()
        res = run_pre_bash_from_payload(payload, cwd=args.repo_root)
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res["permissionDecision"] == "allow" else 2

    if args.context_guard_stdin:
        payload = _read_stdin_json()
        verdict = evaluate_context_guard_hook(args.hook_event, payload, repo_root=args.repo_root)
        print(json.dumps(verdict.to_dict(), indent=2, ensure_ascii=False))
        return 2 if verdict.decision == "deny" else 0

    if args.post_edit_stdin:
        payload = _read_stdin_json()
        raw_ti = payload.get("tool_input")
        tool_input: Dict[str, Any] = raw_ti if isinstance(raw_ti, dict) else {}
        target = str(tool_input.get("file_path") or payload.get("file_path") or "")
        if not target:
            out = AgentHookVerdictDTO("PostToolUse", "", True, 0, []).to_dict()
            print(json.dumps(out, indent=2, ensure_ascii=False))
            return 0
        edit_verdict = run_post_edit_hook(target, repo_root=args.repo_root)
        print(json.dumps(edit_verdict.to_dict(), indent=2, ensure_ascii=False))
        return 0 if edit_verdict.passed else 1

    if args.post_edit is not None:
        try:
            edit_verdict = run_post_edit_hook(args.post_edit, repo_root=args.repo_root)
        except ValueError as exc:
            if args.json:
                print(json.dumps({"hook_event": "PostToolUse", "passed": False, "error": str(exc)}))
            else:
                print(f"[ERROR] {exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(edit_verdict.to_dict(), indent=2, ensure_ascii=False))
        else:
            status = "PASS" if edit_verdict.passed else "FAIL"
            print(f"[{status}] PostToolUse {edit_verdict.file_path} ({edit_verdict.violations_count} violation(s))")
        return 0 if edit_verdict.passed else 1

    if args.sync or args.check:
        hosts = [h.strip() for h in str(args.hosts).split(",") if h.strip()]
        drift = sync_multi_ide_hooks(
            repo_root=args.repo_root,
            hosts=hosts,
            python_cmd=args.python_cmd,
            check_only=args.check,
        )
        if args.json:
            print(json.dumps({"drift_detected": drift, "check_only": args.check, "hosts": hosts}))
        return 1 if (args.check and drift) else 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
