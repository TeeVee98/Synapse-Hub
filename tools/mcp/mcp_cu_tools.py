# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Opt-in MCP tool definitions and dispatcher for Synapse Computer Use Engine."""

from __future__ import annotations

import asyncio
import atexit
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


def _cleanup_warm_browser() -> None:
    drv = _WARM_BROWSER.get("driver")
    if drv is not None and hasattr(drv, "close"):
        try:
            asyncio.run(drv.close())
        except Exception:
            pass
    _WARM_BROWSER["driver"] = None
    _WARM_BROWSER["collector"] = None
    _WARM_BROWSER["evidence_dir"] = None


atexit.register(_cleanup_warm_browser)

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
                "evidence_dir": {"type": "string", "default": ".synapse/runtime/computer_use/warm"},
            },
            "required": ["url"],
            "additionalProperties": False,
        },
    },
    {
        "name": "synapse_cu_browser_observe",
        "description": "Inspect live @e1..@eN refs, ARIA snapshot, console/network errors, and login/2FA/CAPTCHA status in ~30ms.",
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
        "description": "Execute a policy-guarded batch of up to 8 browser actions/assertions on the warm Chrome window with SHA-256 evidence.",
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


def dispatch_cu_mcp_tool(tool_name: str, arguments: Dict[str, object]) -> str:
    """Dispatch an opt-in Computer Use MCP tool call and return JSON text."""
    if tool_name == "synapse_cu_doctor":
        from tools.computer_use import run_cu_doctor

        return json.dumps(run_cu_doctor(), indent=2)

    if tool_name == "synapse_cu_route_intent":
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

    if tool_name == "synapse_cu_select_surface":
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

    if tool_name == "synapse_cu_policy_check":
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

    if tool_name == "synapse_cu_observe":
        from tools.computer_use.drivers.freefall_ws_driver import FreefallWsSidecarDriver

        driver = FreefallWsSidecarDriver(
            ws_url=str(arguments.get("ws_url", "ws://127.0.0.1:8765/v1/session")),
            timeout_s=1.0,
        )
        raw_max = arguments.get("max_nodes", 500)
        max_nodes = int(raw_max) if isinstance(raw_max, (int, float)) else 500
        obs = asyncio.run(driver.observe_masked(str(arguments.get("app_name", "")), max_nodes=max_nodes))
        return json.dumps(obs, indent=2)

    if tool_name == "synapse_cu_propose_heal":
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

    if tool_name == "synapse_cu_live_run":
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

                browser_driver = VisiblePlaywrightDriver(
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
            },
            indent=2,
        )

    if tool_name == "synapse_cu_run_testcases":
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
            },
            indent=2,
        )

    if tool_name == "synapse_cu_comment_bug_draft":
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
        return json.dumps(
            {
                "bug_draft": draft,
                "requires_confirmation": True,
            },
            indent=2,
        )

    if tool_name == "synapse_cu_browser_open":
        from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver
        from tools.computer_use.evidence_collector import CuEvidenceCollector

        ev_dir = Path(str(arguments.get("evidence_dir", ".synapse/runtime/computer_use/warm"))).resolve()
        shots_dir = ev_dir / "shots"
        raw_profile = arguments.get("profile_dir")
        profile_path = Path(str(raw_profile)).resolve() if isinstance(raw_profile, str) and raw_profile.strip() else None
        existing = _WARM_BROWSER.get("driver")
        if existing is None or not isinstance(existing, VisiblePlaywrightDriver):
            warm_browser_driver = VisiblePlaywrightDriver(
                profile_dir=profile_path,
                headless=bool(arguments.get("headless", False)),
                screenshot_dir=shots_dir,
            )
            launch_res = asyncio.run(warm_browser_driver.launch(start_url=str(arguments.get("url", ""))))
            if not launch_res.get("ok"):
                return json.dumps({"ok": False, "error": launch_res}, indent=2)
            _WARM_BROWSER["driver"] = warm_browser_driver
            _WARM_BROWSER["collector"] = CuEvidenceCollector(output_dir=ev_dir, session_id="cu-warm")
            _WARM_BROWSER["evidence_dir"] = ev_dir
            _WARM_BROWSER["step_seq"] = 0
            return json.dumps(
                {
                    "ok": True,
                    "reused": False,
                    "launch": launch_res,
                    "evidence_dir": str(ev_dir),
                },
                indent=2,
            )
        goto_res = asyncio.run(existing.dispatch("goto", str(arguments.get("url", "")), mode="drive", capture_screenshot=False))
        return json.dumps(
            {
                "ok": goto_res.ok,
                "reused": True,
                "evidence_dir": str(_WARM_BROWSER.get("evidence_dir") or ev_dir),
            },
            indent=2,
        )

    if tool_name == "synapse_cu_browser_observe":
        from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver

        warm_drv = _WARM_BROWSER.get("driver")
        if not isinstance(warm_drv, VisiblePlaywrightDriver):
            return json.dumps({"ok": False, "error": "No warm browser open. Call synapse_cu_browser_open first."}, indent=2)
        raw_max_nodes = arguments.get("max_nodes", 120)
        max_nodes = int(raw_max_nodes) if isinstance(raw_max_nodes, (int, float)) else 120
        obs = asyncio.run(warm_drv.observe_masked("Google Chrome", max_nodes=max_nodes))
        return json.dumps(obs, indent=2, ensure_ascii=False)

    if tool_name == "synapse_cu_browser_act":
        from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver
        from tools.computer_use.evidence_collector import CuEvidenceCollector
        from tools.computer_use.policy_guard import evaluate_cu_policy
        from tools.computer_use.testcase_executor import build_bug_comment_preview

        warm_drv = _WARM_BROWSER.get("driver")
        collector = _WARM_BROWSER.get("collector")
        if not isinstance(warm_drv, VisiblePlaywrightDriver) or not isinstance(collector, CuEvidenceCollector):
            return json.dumps({"ok": False, "error": "No warm browser open. Call synapse_cu_browser_open first."}, indent=2)
        raw_steps = arguments.get("steps", [])
        if not isinstance(raw_steps, list) or len(raw_steps) > 8:
            return json.dumps({"ok": False, "error": "steps must be a list of at most 8 items"}, indent=2)

        mode = _as_mode(arguments.get("mode", "drive"))
        confirm_ext = bool(arguments.get("confirm_external", False))
        shot_every = bool(arguments.get("screenshot_every_step", False))
        results: List[Dict[str, object]] = []
        passed = 0
        failed = 0
        seq_obj = _WARM_BROWSER.get("step_seq", 0)
        seq = int(seq_obj) if isinstance(seq_obj, int) else 0
        batch_len = len(raw_steps)

        for idx, raw_step in enumerate(raw_steps):
            if not isinstance(raw_step, dict):
                return json.dumps({"ok": False, "error": "Each step must be an object"}, indent=2)
            action = str(raw_step.get("action", "")).strip()
            target = str(raw_step.get("target", "")).strip()
            value = str(raw_step.get("value", ""))
            req_confirm = bool(raw_step.get("requires_confirmation", False))
            policy = evaluate_cu_policy(
                action,
                value or target,
                target,
                mode=mode,
                app_name="Google Chrome",
                allowed_apps=(),
                deny_apps=("1Password", "Keychain Access", "Terminal"),
                capabilities=warm_drv.capabilities(),
            )
            if not policy.allowed:
                failed += 1
                results.append({"action": action, "target": target, "ok": False, "error_code": policy.error_code, "reason": policy.reason})
                return json.dumps(
                    {
                        "ok": False,
                        "status": "stopped",
                        "passed_steps": passed,
                        "failed_steps": failed,
                        "steps": results,
                        "evidence_chain_valid": collector.verify_chain(),
                    },
                    indent=2,
                )
            if (policy.requires_confirmation or req_confirm) and not confirm_ext:
                draft = build_bug_comment_preview(
                    issue_ref=target,
                    target_url="",
                    failed_steps=(value or f"{action} on {target}",),
                    evidence_dir=str(collector.output_dir),
                )
                return json.dumps(
                    {
                        "ok": False,
                        "status": "needs_human",
                        "bug_draft": draft,
                        "passed_steps": passed,
                        "failed_steps": failed,
                        "steps": results,
                        "evidence_chain_valid": collector.verify_chain(),
                    },
                    indent=2,
                )
            want_shot = shot_every or idx == batch_len - 1 or action.lower().startswith("assert_")
            receipt = asyncio.run(
                warm_drv.dispatch(action, target, mode=policy.effective_mode, value=value, capture_screenshot=want_shot)
            )
            seq += 1
            collector.record_action(
                action_id=f"warm-{seq}",
                action=action,
                selector=target,
                value=value,
                mode=policy.effective_mode,
                surface="playwright",
                ok=receipt.ok,
                latency_ms=receipt.latency_ms,
                error_code=receipt.error_code,
            )
            if receipt.ok:
                passed += 1
            else:
                failed += 1
            results.append({"action": action, "target": target, "ok": receipt.ok, "latency_ms": round(receipt.latency_ms, 2), "error_code": receipt.error_code})

        _WARM_BROWSER["step_seq"] = seq
        shots_dir = collector.output_dir / "shots"
        shots = sorted(str(p) for p in shots_dir.glob("*.png")) if shots_dir.is_dir() else []
        return json.dumps(
            {
                "ok": failed == 0,
                "status": "done" if failed == 0 else "step_failed",
                "passed_steps": passed,
                "failed_steps": failed,
                "steps": results,
                "evidence_chain_valid": collector.verify_chain(),
                "screenshots": shots,
            },
            indent=2,
        )

    if tool_name == "synapse_cu_browser_close":
        _cleanup_warm_browser()
        return json.dumps({"ok": True, "closed": True}, indent=2)

    raise ValueError(f"Unknown Computer Use MCP tool: '{tool_name}'")
