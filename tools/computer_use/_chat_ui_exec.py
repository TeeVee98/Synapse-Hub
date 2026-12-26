# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Internal execution helpers for the local Computer Use chat UI."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import re
import secrets
import sys
from typing import Any, Callable, Optional

from tools.computer_use.contracts import ExecutionSurface, HubTurnBinding
from tools.computer_use.drivers import native_desktop_driver, paint_plan
from tools.computer_use.evidence_collector import EvidenceVerdict, evaluate_evidence_verdict
from tools.computer_use.fast_compiler import RouteTrace, can_fast_compile_browser_goal
from tools.computer_use.grounding.ax_matcher import fold_diacritics
import tools.computer_use.instant_launcher as instant_launcher
from tools.computer_use.live_operator import run_autonomous_qa_session
from tools.orchestration.qa_event_stream import QaEventStream

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class StudioRun:
    """Immutable run receipt emitted by the Studio adapter over the shared runtime."""

    run_id: str
    events: int
    status: str = "done"


def build_studio_run_binding(
    *,
    run_id: str,
    owner_id: str,
    project_id: str,
    surface: ExecutionSurface,
    epoch: int,
    observation_id: str,
    grant_id: str,
) -> HubTurnBinding:
    """Build a validated shared HubTurnBinding tagged for the Studio adapter."""
    if not run_id.strip() or not owner_id.strip():
        raise ValueError("Studio run_id and owner_id are required")
    return HubTurnBinding(
        run_id=run_id.strip(),
        entry="studio",
        owner_id=owner_id.strip(),
        project_id=project_id.strip(),
        surface=surface,
        epoch=int(epoch),
        observation_id=observation_id.strip(),
        grant_id=grant_id.strip(),
    )


def build_instant_route_trace(action_kind: str, *, ok: bool) -> RouteTrace:
    """Emit zero-provider RouteTrace for an instant local command."""
    reason = f"instant:{action_kind}" if ok else f"instant_failed:{action_kind}"
    return RouteTrace(surface="instant", reason=reason, provider_calls=0, verified=bool(ok))


def verify_front_window_binding(expected: native_desktop_driver.WindowBinding, observed: dict[str, object]) -> bool:
    """Shared front-window identity verification used across instant launch and multi-step execution."""
    probe = native_desktop_driver.NativeDesktopDriver(platform="darwin", runner=lambda _argv: (0, "{}", ""))
    return probe.bind_front_window(expected, observed=observed)


def evaluate_run_evidence_verdict(
    *,
    run_id: str,
    evidence_dir: Path | str,
    effect_verified: bool,
    grant_valid: bool,
    screenshot_digest_ok: bool,
    assertion_passed: bool,
    exported_locators: tuple[str, ...] = (),
) -> EvidenceVerdict:
    """Delegate chain check to verify_desktop_evidence_dir and emit a fail-closed EvidenceVerdict."""
    chain_ok = verify_desktop_evidence_dir(evidence_dir)
    return evaluate_evidence_verdict(
        run_id=run_id,
        chain_valid=chain_ok,
        effect_verified=effect_verified,
        grant_valid=grant_valid,
        screenshot_digest_ok=screenshot_digest_ok,
        assertion_passed=assertion_passed,
        exported_locators=exported_locators,
    )


def verify_desktop_evidence_dir(ev_dir: Path | str) -> bool:
    """Verify the real SHA-256 hash chain in a desktop run evidence directory (fail closed)."""
    root = Path(ev_dir)
    if not root.is_dir():
        return False
    stream_file = root / "events.jsonl"
    if not stream_file.is_file():
        return False
    try:
        res = QaEventStream(repo_root=str(root.resolve())).verify_stream(str(stream_file.resolve()))
        return bool(res.get("verified"))
    except (AttributeError, TypeError, OSError, ValueError) as exc:
        _LOGGER.debug("Desktop evidence verification failed for %s: %s", root, exc)
        return False

Payload = dict[str, object]
_WIN_NATIVE_APPS = frozenset({
    "notepad.exe", "wordpad.exe", "explorer.exe", "calc.exe",
    "scalc.exe", "soffice.exe", "swriter.exe", "simpress.exe", "mspaint.exe",
})


def execute_instant_turn(state: Any, run: Any, instant: Any) -> Payload:
    """Execute a zero-token instant command without launching Playwright."""
    if not state.switch.check_state():
        state.publish(
            "session_start",
            surface="instant",
            backend=run.source,
            resolved="deterministic_only",
            mode=run.mode,
        )
    if (
        sys.platform == "win32"
        and run.mode == "drive"
        and instant.kind == "open_app"
        and instant.target in _WIN_NATIVE_APPS
    ):
        native = native_desktop_driver.NativeDesktopDriver()
        with state.condition:
            state.desktop_driver = native
        if state.switch.check_state():
            return {"event": "stopped", "reason": "Canceled"}
        native.channel = state._windows_channel
        receipt = asyncio.run(native.dispatch("open_app", instant.target))
        state._windows_channel = native.channel
        res: Payload = {"ok": receipt.ok, "latency_ms": receipt.latency_ms, "error": native.last_detail}
    else:
        res = instant_launcher.execute_instant_command(instant, mode=run.mode)
    ok = bool(res.get("ok"))
    if not state.switch.check_state():
        state.publish(
            "step_done",
            turn=1,
            step=1,
            action=instant.kind,
            target=instant.target,
            ok=ok,
            latency_ms=res.get("latency_ms", 0.0),
            compiler="instant_0tok",
        )
    if ok:
        return {
            "event": "done",
            "turns": 1,
            "passed_steps": 1,
            "failed_steps": 0,
            "exportable": False,
            "evidence_chain_valid": True,
        }
    return {"event": "error", "reason": str(res.get("error") or "Failed to launch target.")}


def _configure_desktop_driver(
    state: Any,
    run: Any,
    desktop_intent: tuple[str, str],
    desk_plan: Any,
    ev_dir: Any,
) -> native_desktop_driver.NativeDesktopDriver:
    desktop_drv = native_desktop_driver.NativeDesktopDriver(
        screenshot_dir=ev_dir / "shots",
        active_app=desktop_intent[0] if desktop_intent[0] != "Desktop" else "",
    )
    with state.condition:
        desktop_drv.channel = state._windows_channel
        matched_apps = {
            spec.display_name
            for alias, spec in instant_launcher.APP_ALIASES.items()
            if len(alias) >= 3 and re.search(rf"\b{re.escape(alias)}\b", fold_diacritics(run.goal))
        }
        if desk_plan is None and len(matched_apps) >= 2:
            desktop_drv.allow_multi_app = True
            desktop_drv.requested_target = None
        elif desk_plan is None and desktop_intent[1]:
            desktop_drv.requested_target = desktop_intent[1]
            desktop_drv.allow_drawing = bool(
                sys.platform == "win32"
                and desktop_intent[1] == "mspaint.exe"
                and paint_plan.subject(run.goal)
            )
        desktop_drv.approve_control = lambda label: state._pause(label)
        state.desktop_driver = desktop_drv
        state.desktop_evidence_dir = ev_dir
    return desktop_drv


def execute_desktop_turn(
    state: Any,
    run: Any,
    turn: Any,
    desktop_intent: tuple[str, str],
    deterministic: bool,
    backend: Any,
    stream: Callable[[Payload], None],
    final_ref: list[Payload],
) -> Payload:
    """Execute a multi-step native desktop turn without launching Chrome."""
    ev_dir = state.root / ("desktop-" + secrets.token_hex(8))
    ev_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    desk_plan = native_desktop_driver.try_compile_desktop_command(run.goal)
    if not deterministic:
        macro = desk_plan and len(desk_plan.steps) == 1 and desk_plan.steps[0].value.startswith(
            ("sample:", "sample-file:", "calculate:", "draw:")
        )
        if not macro or turn.options.guides:
            desk_plan = None
    if deterministic and desk_plan is None:
        return {
            "event": "error",
            "reason": "Connect an AI provider for multi-step desktop actions, or use a simple open/type/shortcut command.",
        }
    desk_host: Optional[Payload] = (
        {
            "steps": [
                {"surface": s.surface, "action": s.action, "target": s.target, "value": s.value}
                for s in desk_plan.steps
            ],
            "done": True,
            "summary": desk_plan.summary,
        }
        if desk_plan is not None
        else None
    )
    desktop_drv = _configure_desktop_driver(state, run, desktop_intent, desk_plan, ev_dir)
    result = run_autonomous_qa_session(
        run.goal,
        mode=run.mode,
        backend="host_mcp" if desk_plan else backend,
        max_turns=1 if desk_plan else run.turns,
        prefer_planner=desk_plan is None,
        host_response=desk_host,
        browser_driver=None,
        desktop_driver=desktop_drv,
        evidence_dir=ev_dir,
        killswitch=state.switch,
        on_event=stream,
        screenshot_every_step=False,
        planner_runner=turn.planner,
        resume_fn=state._pause,
        confirm_comment_fn=lambda draft: state._pause("comment_confirmation_required", draft),
        pause_event=state.pause_event,
        redirect_goal_fn=lambda: state._redirect_queue.popleft() if state._redirect_queue else None,
    )
    if result.status == "done" and result.passed_steps > 0 and not result.failed_steps:
        chain_valid = verify_desktop_evidence_dir(ev_dir)
        if not chain_valid:
            return {
                "event": "error",
                "reason": "Desktop evidence chain verification failed.",
                "evidence_chain_valid": False,
                "failed_steps": result.failed_steps,
            }
        return {
            "event": "done",
            "turns": result.turns,
            "passed_steps": result.passed_steps,
            "failed_steps": 0,
            "exportable": False,
            "evidence_chain_valid": chain_valid,
            "reason": desktop_drv.last_detail,
        }
    if result.status == "stopped" or state.switch.check_state():
        return {"event": "stopped", "reason": final_ref[0].get("reason", "Canceled")}
    if result.status == "needs_human":
        return {
            "event": "needs_human",
            "reason": str(final_ref[0].get("reason") or "accessibility_permission_required"),
        }
    return {
        "event": "error",
        "reason": desktop_drv.last_detail
        or "Desktop action did not complete. Check Accessibility permission and app state.",
        "failed_steps": result.failed_steps,
    }


def execute_browser_turn(
    state: Any,
    run: Any,
    turn: Any,
    run_cls: Any,
    rejected_cls: type[Exception],
    deterministic: bool,
    backend: Any,
    batch: Optional[Payload],
    stream: Callable[[Payload], None],
    final_ref: list[Payload],
) -> Payload:
    """Execute a warm browser automation turn with evidence-chain validation."""
    if deterministic and batch is None and not run.testcase and not can_fast_compile_browser_goal(run.goal):
        return {
            "event": "error",
            "reason": "Use a direct instruction or a JSON array of browser steps, or connect an AI provider.",
        }
    if not run.url:
        inferred_url = instant_launcher.extract_implied_url(run.goal)
        if inferred_url:
            run = run_cls(run.goal, inferred_url, run.source, run.mode, run.turns, run.testcase)
    browser = state._session(run)
    if state.switch.check_state():
        raise InterruptedError
    result = run_autonomous_qa_session(
        run.goal,
        mode=run.mode,
        backend=backend,
        max_turns=1 if deterministic else run.turns,
        prefer_planner=bool(turn.options.guides),
        testcase_path=None if deterministic else run.testcase,
        host_response=batch,
        browser_driver=browser.driver,
        warm_session=browser,
        evidence_dir=browser.evidence_dir,
        killswitch=state.switch,
        on_event=stream,
        screenshot_every_step=False,
        planner_runner=turn.planner,
        resume_fn=state._pause,
        confirm_comment_fn=lambda draft: state._pause("comment_confirmation_required", draft),
    )
    if result.status == "done" and result.passed_steps > 0 and not result.failed_steps:
        collector = browser.collector
        if not collector or not collector.verify_chain():
            raise rejected_cls(400, "Evidence chain verification failed")
        exportable = run.mode == "drive" and any(
            json.loads(line)["payload"].get("action") in ("assert_text", "assert_url", "assert_network")
            for line in collector.dump_jsonl().splitlines()
        )
        return {
            "event": "done",
            "turns": result.turns,
            "passed_steps": result.passed_steps,
            "failed_steps": 0,
            "exportable": exportable,
            "evidence_chain_valid": True,
        }
    if result.status == "stopped" or state.switch.check_state():
        return {"event": "stopped", "reason": final_ref[0].get("reason", "Canceled")}
    if result.status == "needs_human" and deterministic:
        return {"event": "error", "reason": "Use a direct instruction or a JSON array of browser steps."}
    return {
        "event": "error",
        "reason": "No verified completion. Check the steps or turn limit.",
        "failed_steps": result.failed_steps,
    }
