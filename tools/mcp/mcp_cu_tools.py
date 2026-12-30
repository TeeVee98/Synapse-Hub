# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Opt-in MCP tool definitions and dispatcher for Synapse Computer Use Engine."""

from __future__ import annotations

import asyncio
import atexit
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from tools.computer_use.contracts import CuMode, PlannerBackend

# Warm persistent browser session state for zero-subprocess Host-Agent (Antigravity) MCP control
_WARM_BROWSER: Dict[str, object] = {
    "driver": None,
    "collector": None,
    "evidence_dir": None,
    "step_seq": 0,
}


def _cleanup_warm_browser() -> Dict[str, object]:
    result: Dict[str, object] = {"ok": True, "closed": True}
    session = _WARM_BROWSER.pop("session", None)
    if session is not None and hasattr(session, "close_browser"):
        result = session.close_browser()
    _WARM_BROWSER.update(driver=None, collector=None, evidence_dir=None, step_seq=0)
    return result


atexit.register(_cleanup_warm_browser)


@dataclass(frozen=True)
class McpRun:
    """Immutable receipt describing one opt-in MCP CU tool invocation."""

    run_id: str
    tool: str
    terminal: bool

CU_MCP_TOOLS: List[Dict[str, object]] = [
    {
        "name": "synapse_cu_doctor",
        "description": "Inspect optional Computer Use runtime readiness (Pillow, openpyxl, CLIs, loopback WS).",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_route_intent",
        "description": "Classify a VI/EN QA command locally in <50ms with zero LLM tokens.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "locale": {"type": "string", "default": "vi"},
                "is_browser": {"type": "boolean", "default": False},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_select_surface",
        "description": "Select the highest-fidelity execution surface (instant -> cli_api -> playwright -> appium -> desktop_ax -> visual_som -> coordinate).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_summary": {"type": "string"},
                "has_api": {"type": "boolean", "default": False},
                "has_dom": {"type": "boolean", "default": False},
                "has_mobile_session": {"type": "boolean", "default": False},
                "has_desktop_ax": {"type": "boolean", "default": False},
                "sidecar_available": {"type": "boolean", "default": False},
            },
            "required": ["task_summary"],
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_policy_check",
        "description": "Evaluate an intended Computer Use action against fail-closed policy guardrails.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string"},
                "target_text": {"type": "string", "default": ""},
                "selector": {"type": "string", "default": ""},
                "mode": {
                    "type": "string",
                    "enum": ["read-only", "dry-run", "background", "drive"],
                    "default": "dry-run",
                },
                "app_name": {"type": "string", "default": "Google Chrome"},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_observe",
        "description": "Observe privacy-masked desktop AX nodes from local loopback Freefall sidecar.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "app_name": {"type": "string"},
                "surface": {"type": "string", "enum": ["native", "freefall"], "default": "native"},
                "ws_url": {"type": "string", "default": "ws://127.0.0.1:8765/v1/session"},
                "max_nodes": {"type": "integer", "default": 500},
            },
            "required": ["app_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_propose_heal",
        "description": "Propose locator-only repair via DOM AOM / desktop AX / dHash while forbidding assertion mutations.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "broken_locator": {"type": "string"},
                "target_label": {"type": "string"},
                "diff_touches_assertion": {"type": "boolean", "default": False},
            },
            "required": ["broken_locator", "target_label"],
            "additionalProperties": False,
        },
    },
]

CU_MCP_LIVE_TOOLS: List[Dict[str, object]] = [
    {
        "name": "synapse_cu_live_run",
        "description": "Start a bounded Skydive-style live QA session using Host MCP or locked-down CLI quota.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal": {"type": "string"},
                "backend": {
                    "type": "string",
                    "enum": ["host_mcp", "agy_cli", "codex_cli", "claude_cli", "ollama_local"],
                    "default": "host_mcp",
                },
                "mode": {
                    "type": "string",
                    "enum": ["read-only", "dry-run", "background", "drive"],
                    "default": "dry-run",
                },
                "max_turns": {"type": "integer", "default": 12},
                "evidence_dir": {"type": "string", "default": ".synapse/runtime/computer_use/live"},
                "url": {"type": "string"},
                "headless": {"type": "boolean", "default": False},
                "storage_state": {"type": "string"},
            },
            "required": ["goal"],
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_run_testcases",
        "description": "Load .md or .xlsx test cases and run a bounded autonomous QA session with evidence.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "testcase_path": {"type": "string"},
                "goal": {"type": "string", "default": "Execute supplied test cases"},
                "backend": {
                    "type": "string",
                    "enum": ["host_mcp", "agy_cli", "codex_cli", "claude_cli", "ollama_local"],
                    "default": "host_mcp",
                },
                "mode": {
                    "type": "string",
                    "enum": ["read-only", "dry-run", "background", "drive"],
                    "default": "dry-run",
                },
                "evidence_dir": {"type": "string", "default": ".synapse/runtime/computer_use/tc"},
            },
            "required": ["testcase_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_comment_bug_draft",
        "description": "Build a redacted bug comment preview requiring explicit user confirmation before external submit.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "issue_ref": {"type": "string"},
                "target_url": {"type": "string"},
                "failed_steps": {"type": "array", "items": {"type": "string"}},
                "console_errors": {"type": "array", "items": {"type": "string"}},
                "evidence_dir": {"type": "string", "default": ""},
            },
            "required": ["issue_ref", "target_url"],
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_browser_open",
        "description": "Open or reuse a warm visible Playwright Chrome window for instant zero-subprocess Host-Agent control.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "headless": {"type": "boolean", "default": False},
                "profile_dir": {"type": "string"},
                "storage_state": {"type": "string"},
                "record_trace": {"type": "boolean", "default": False},
                "evidence_dir": {"type": "string", "default": ".synapse/runtime/computer_use/warm"},
            },
            "required": ["url"],
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_browser_observe",
        "description": "Inspect @eN and @fK:eN refs, ARIA, HTTP history, downloads, dialogs, tabs and challenges.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "max_nodes": {"type": "integer", "default": 120},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_browser_act",
        "description": "Execute a policy-guarded batch of up to 8 browser actions/assertions with SHA-256 evidence. Use upload_file (value relative to uploads/), drag_drop, scroll, dialog (arm accept/dismiss before trigger), tab_list/new/switch/close (zero-based), viewport, emulate_media, mock_route (JSON status/body) or assert_network (METHOD URL substring, status).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "steps": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string"},
                            "target": {"type": "string"},
                            "value": {"type": "string", "default": ""},
                            "requires_confirmation": {"type": "boolean", "default": False},
                        },
                        "required": ["action", "target"],
                        "additionalProperties": False,
                    },
                },
                "mode": {
                    "type": "string",
                    "enum": ["read-only", "dry-run", "background", "drive"],
                    "default": "drive",
                },
                "confirm_external": {"type": "boolean", "default": False},
                "screenshot_every_step": {"type": "boolean", "default": False},
            },
            "required": ["steps"],
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_browser_export_playwright",
        "description": "Finalize optional recording and export a verified session to a new workspace directory.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "out": {"type": "string"},
                "target": {"type": "string", "enum": ["playwright-ts", "playwright-python"]},
            },
            "required": ["out"],
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_browser_close",
        "description": "Close the warm persistent Playwright Chrome window cleanly.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
]

CU_MCP_TOOLS.extend(CU_MCP_LIVE_TOOLS)
CU_MCP_TOOL_NAMES: Tuple[str, ...] = tuple(str(t["name"]) for t in CU_MCP_TOOLS)


def _as_backend(raw: object) -> PlannerBackend:
    if raw == "agy_cli":
        return "agy_cli"
    if raw == "codex_cli":
        return "codex_cli"
    if raw == "claude_cli":
        return "claude_cli"
    if raw == "ollama_local":
        return "ollama_local"
    return "host_mcp"


def _as_mode(raw: object) -> CuMode:
    if raw == "read-only":
        return "read-only"
    if raw == "background":
        return "background"
    if raw == "drive":
        return "drive"
    return "dry-run"


def _handle_cu_route_intent(arguments: Dict[str, object]) -> str:
    from tools.computer_use.intent_router import route_bilingual_cu_intent

    dto = route_bilingual_cu_intent(
        str(arguments.get("text", "")),
        locale=str(arguments.get("locale", "vi")),
        is_browser=bool(arguments.get("is_browser", False)),
    )
    return json.dumps(
        {
            "matched_instant": dto.matched_instant,
            "canonical_action": dto.canonical_action,
            "target_surface": dto.target_surface,
            "latency_ms": round(dto.latency_ms, 3),
            "confidence": dto.confidence,
        },
        indent=2,
    )


def _handle_cu_select_surface(arguments: Dict[str, object]) -> str:
    from tools.computer_use.surface_router import select_execution_surface

    sel = select_execution_surface(
        str(arguments.get("task_summary", "")),
        has_api=bool(arguments.get("has_api", False)),
        has_dom=bool(arguments.get("has_dom", False)),
        has_mobile_session=bool(arguments.get("has_mobile_session", False)),
        has_desktop_ax=bool(arguments.get("has_desktop_ax", False)),
        sidecar_available=bool(arguments.get("sidecar_available", False)),
    )
    return json.dumps(
        {
            "surface": sel.surface,
            "escalation_path": list(sel.escalation_path),
            "requires_sidecar": sel.requires_sidecar,
            "rationale": sel.rationale,
        },
        indent=2,
    )


def _handle_cu_policy_check(arguments: Dict[str, object]) -> str:
    from tools.computer_use.policy_guard import evaluate_cu_policy

    dec = evaluate_cu_policy(
        str(arguments.get("action", "")),
        str(arguments.get("target_text", "")),
        str(arguments.get("selector", "")),
        mode=_as_mode(arguments.get("mode", "dry-run")),
        app_name=str(arguments.get("app_name", "Google Chrome")),
        allowed_apps=(),
        deny_apps=("1Password", "Keychain Access", "Terminal"),
    )
    return json.dumps(
        {
            "allowed": dec.allowed,
            "requires_confirmation": dec.requires_confirmation,
            "effective_mode": dec.effective_mode,
            "reason": dec.reason,
            "error_code": dec.error_code,
        },
        indent=2,
    )


def _handle_cu_observe(arguments: Dict[str, object]) -> str:
    from tools.computer_use.runtime import resolve_desktop_driver_for_cli

    app_name = str(arguments.get("app_name", ""))
    surface = str(arguments.get("surface", "native"))
    driver, transport = resolve_desktop_driver_for_cli(
        app_name=app_name,
        ws_url=str(arguments.get("ws_url", "ws://127.0.0.1:8765/v1/session")),
        surface=surface,
        timeout_s=1.0,
    )
    obs_fn = getattr(driver, "observe_masked", None)
    if callable(obs_fn):
        raw_max = arguments.get("max_nodes", 500)
        max_nodes = int(raw_max) if isinstance(raw_max, (int, float)) else 500
        obs = asyncio.run(obs_fn(app_name, max_nodes=max_nodes))
        if isinstance(obs, dict):
            obs = {**obs, "transport": transport}
    else:
        obs = {"ok": False, "transport": transport, "error": "native_observation_requires_helper_grant"}
    return json.dumps(obs, indent=2)


def _handle_cu_propose_heal(arguments: Dict[str, object]) -> str:
    from tools.computer_use.grounding.visual_healer_bridge import propose_visual_ax_heal

    prop = propose_visual_ax_heal(
        str(arguments.get("broken_locator", "")),
        str(arguments.get("target_label", "")),
        diff_touches_assertion=bool(arguments.get("diff_touches_assertion", False)),
    )
    return json.dumps(
        {
            "original_locator": prop.original_locator,
            "proposed_locator": prop.proposed_locator,
            "tier_used": prop.tier_used,
            "confidence": prop.confidence,
            "cache_hit": prop.cache_hit,
            "requires_human_review": prop.requires_human_review,
            "error_code": prop.error_code,
        },
        indent=2,
    )


def _handle_cu_live_run(arguments: Dict[str, object]) -> str:
    from tools.computer_use.live_operator import run_autonomous_qa_session

    raw_max_turns = arguments.get("max_turns", 12)
    max_turns = int(raw_max_turns) if isinstance(raw_max_turns, (int, float)) else 12
    ev_dir = Path(str(arguments.get("evidence_dir", ".synapse/runtime/computer_use/live"))).resolve()
    raw_url = arguments.get("url")
    target_url = str(raw_url).strip() if isinstance(raw_url, str) and raw_url.strip() else None
    headless = bool(arguments.get("headless", False))
    browser_driver = None
    try:
        if target_url:
            from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver

            raw_state = arguments.get("storage_state")
            storage_state = Path(raw_state) if isinstance(raw_state, str) and raw_state.strip() else None
            browser_driver = VisiblePlaywrightDriver(
                storage_state=storage_state,
                headless=headless,
                screenshot_dir=ev_dir / "shots",
            )
            asyncio.run(browser_driver.launch(start_url=target_url))
        res = run_autonomous_qa_session(
            str(arguments.get("goal", "")),
            mode=_as_mode(arguments.get("mode", "dry-run")),
            backend=_as_backend(arguments.get("backend", "host_mcp")),
            max_turns=max_turns,
            browser_driver=browser_driver,
            evidence_dir=ev_dir,
        )
    finally:
        if browser_driver is not None:
            asyncio.run(browser_driver.close())
    return json.dumps(
        {
            "status": res.status,
            "turns": res.turns,
            "passed_steps": res.passed_steps,
            "failed_steps": res.failed_steps,
            "evidence_dir": res.evidence_dir,
            "bug_draft": res.bug_draft,
            "error_code": res.error_code,
            "mcp_run": {
                "run_id": ev_dir.name,
                "tool": "synapse_cu_live_run",
                "terminal": res.status in ("done", "needs_human", "stopped", "max_turns", "error"),
            },
        },
        indent=2,
    )


def _handle_cu_run_testcases(arguments: Dict[str, object]) -> str:
    from tools.computer_use.live_operator import run_autonomous_qa_session
    from tools.computer_use.testcase_executor import load_testcase_steps

    tc_path = str(arguments.get("testcase_path", ""))
    loaded = load_testcase_steps(tc_path)
    tc_ev_dir: Optional[Path] = Path(str(arguments.get("evidence_dir", ".synapse/runtime/computer_use/tc"))).resolve()
    res = run_autonomous_qa_session(
        str(arguments.get("goal", "Execute supplied test cases")),
        mode=_as_mode(arguments.get("mode", "dry-run")),
        backend=_as_backend(arguments.get("backend", "host_mcp")),
        testcase_path=tc_path,
        evidence_dir=tc_ev_dir,
    )
    return json.dumps(
        {
            "loaded_steps": len(loaded),
            "status": res.status,
            "turns": res.turns,
            "passed_steps": res.passed_steps,
            "failed_steps": res.failed_steps,
            "evidence_dir": res.evidence_dir,
            "error_code": res.error_code,
            "mcp_run": {
                "run_id": tc_ev_dir.name if tc_ev_dir is not None else "tc",
                "tool": "synapse_cu_run_testcases",
                "terminal": res.status in ("done", "needs_human", "stopped", "max_turns", "error"),
            },
        },
        indent=2,
    )


def _handle_cu_comment_bug_draft(arguments: Dict[str, object]) -> str:
    from tools.computer_use.testcase_executor import build_bug_comment_preview

    raw_failed = arguments.get("failed_steps", [])
    raw_console = arguments.get("console_errors", [])
    failed_tuple = tuple(str(x) for x in raw_failed) if isinstance(raw_failed, list) else ()
    console_tuple = tuple(str(x) for x in raw_console) if isinstance(raw_console, list) else ()
    draft = build_bug_comment_preview(
        issue_ref=str(arguments.get("issue_ref", "")),
        target_url=str(arguments.get("target_url", "")),
        failed_steps=failed_tuple,
        console_errors=console_tuple,
        evidence_dir=str(arguments.get("evidence_dir", "")),
    )
    return json.dumps({"bug_draft": draft, "requires_confirmation": True}, indent=2)


def _handle_cu_browser_tool(tool_name: str, arguments: Dict[str, object]) -> str:
    from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver
    from tools.computer_use.evidence_collector import CuEvidenceCollector
    from tools.computer_use.session_daemon import WarmBrowserSessionState

    if tool_name == "synapse_cu_browser_close":
        return json.dumps(_cleanup_warm_browser())
    session = _WARM_BROWSER.get("session")
    if not isinstance(session, WarmBrowserSessionState):
        session = WarmBrowserSessionState(state_file=None, token="")
        warm_driver, collector = _WARM_BROWSER.get("driver"), _WARM_BROWSER.get("collector")
        if isinstance(warm_driver, VisiblePlaywrightDriver) and isinstance(collector, CuEvidenceCollector):
            session.driver = warm_driver
            session.collector = collector
            session.evidence_dir = collector.output_dir
        _WARM_BROWSER["session"] = session
    operations = {
        "open": session.open_browser,
        "observe": session.observe,
        "act": session.act,
        "export_playwright": session.export_playwright,
    }
    operation = tool_name.removeprefix("synapse_cu_browser_")
    if operation == "open":
        arguments = {"evidence_dir": ".synapse/runtime/computer_use/warm", **arguments}
    return json.dumps(operations[operation](arguments), indent=2)


def _handle_cu_doctor(_arguments: Dict[str, object]) -> str:
    from tools.computer_use import run_cu_doctor

    return json.dumps(run_cu_doctor(), indent=2)


_CU_MCP_DISPATCH = {
    "synapse_cu_doctor": _handle_cu_doctor,
    "synapse_cu_route_intent": _handle_cu_route_intent,
    "synapse_cu_select_surface": _handle_cu_select_surface,
    "synapse_cu_policy_check": _handle_cu_policy_check,
    "synapse_cu_observe": _handle_cu_observe,
    "synapse_cu_propose_heal": _handle_cu_propose_heal,
    "synapse_cu_live_run": _handle_cu_live_run,
    "synapse_cu_run_testcases": _handle_cu_run_testcases,
    "synapse_cu_comment_bug_draft": _handle_cu_comment_bug_draft,
}


def dispatch_cu_mcp_tool(tool_name: str, arguments: Dict[str, object]) -> str:
    """Dispatch an opt-in Computer Use MCP tool call and return JSON text."""
    handler = _CU_MCP_DISPATCH.get(tool_name)
    if handler is not None:
        return handler(arguments)
    if tool_name.startswith("synapse_cu_browser_") and tool_name in CU_MCP_TOOL_NAMES:
        return _handle_cu_browser_tool(tool_name, arguments)
    raise ValueError(f"Unknown Computer Use MCP tool: '{tool_name}'")
