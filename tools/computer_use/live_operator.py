# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Autonomous Skydive-style Observe -> Think -> Policy/Confirm -> Act -> Verify loop."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Dict, List, Optional, Tuple

from tools.computer_use.contracts import (
    CuMode,
    LiveSessionResultDTO,
    PlannerBackend,
)
from tools.computer_use.drivers.freefall_ws_driver import FreefallWsSidecarDriver
from tools.computer_use.drivers.live_browser_driver import (
    VisiblePlaywrightDriver,
    detect_human_gate,
)
from tools.computer_use.drivers.native_desktop_driver import NativeDesktopDriver
from tools.computer_use.evidence_collector import CuEvidenceCollector
from tools.computer_use.fast_compiler import try_compile_deterministic_turn
from tools.computer_use.grounding.visual_healer_bridge import propose_visual_ax_heal
from tools.computer_use.killswitch import CuKillSwitch
from tools.computer_use.planner_cli import CliRunnerFn, plan_next_live_turn
from tools.computer_use.policy_guard import evaluate_cu_policy
from tools.computer_use.surface_router import select_execution_surface
from tools.computer_use.testcase_executor import (
    build_bug_comment_preview,
    load_chat_steps,
    load_testcase_steps,
)

if TYPE_CHECKING:
    from tools.computer_use.session_daemon import WarmBrowserSessionState

ConfirmCallback = Callable[[str], bool]
EventCallback = Callable[[Dict[str, object]], None]


def _emit(on_event: Optional[EventCallback], event: str, **fields: object) -> None:
    if on_event is None:
        return
    payload: Dict[str, object] = {"event": event}
    payload.update(fields)
    on_event(payload)


def _extract_aom_node_dicts(obs: Dict[str, object]) -> Tuple[Dict[str, object], ...]:
    """Convert observed interactive elements list into dicts usable by propose_visual_ax_heal."""
    raw_els = obs.get("elements")
    if not isinstance(raw_els, list):
        return ()
    out: List[Dict[str, object]] = []
    for item in raw_els:
        if isinstance(item, dict) and item.get("ref") and item.get("label"):
            out.append(
                {
                    "role": str(item.get("role", "")),
                    "label": str(item.get("label", "")),
                    "locator": str(item.get("ref", "")),
                }
            )
    return tuple(out)


def _run_session_sync_step(
    *,
    goal: str,
    mode: CuMode,
    backend: PlannerBackend,
    testcase_path: Optional[str],
    max_turns: int,
    browser_driver: Optional[VisiblePlaywrightDriver],
    desktop_driver: Optional[FreefallWsSidecarDriver | NativeDesktopDriver],
    killswitch: CuKillSwitch,
    evidence_dir: Path,
    allowed_apps: Tuple[str, ...],
    deny_apps: Tuple[str, ...],
    planner_runner: Optional[CliRunnerFn],
    host_response: Optional[Dict[str, object]],
    confirm_comment_fn: Optional[ConfirmCallback],
    on_event: Optional[EventCallback],
    screenshot_every_step: bool,
    warm_session: Optional[WarmBrowserSessionState],
    resume_fn: Optional[ConfirmCallback],
    prefer_planner: bool,
) -> LiveSessionResultDTO:
    if warm_session is not None:
        if warm_session.collector is None or warm_session.driver is not browser_driver:
            raise ValueError("An open matching browser session is required")
        collector = warm_session.collector
    else:
        collector = CuEvidenceCollector(output_dir=evidence_dir, session_id="cu-live")
    effective_goal = goal
    if testcase_path:
        loader = load_chat_steps if warm_session is not None else load_testcase_steps
        tc_steps = loader(testcase_path)
        if not tc_steps or len(tc_steps) > 100:
            raise ValueError("Expected between 1 and 100 test case steps")
        summary = "; ".join(
            f"{s.tc_id}#{s.step_no}: {s.action} | Data: {s.test_data} | Expected: {s.expected_result}"
            for s in tc_steps
        )
        effective_goal = f"{goal} | TestCases: {summary}"
        if warm_session is not None:
            from tools.computer_use.session_daemon import _safe_input
            if not _safe_input(effective_goal):
                raise ValueError("Sensitive test case input blocked")

    surface_sel = select_execution_surface(
        effective_goal,
        has_dom=browser_driver is not None,
        has_desktop_ax=desktop_driver is not None,
        sidecar_available=desktop_driver is not None,
    )
    _emit(on_event, "session_start", surface=surface_sel.surface, backend=backend, mode=mode)

    history: List[str] = [f"surface={surface_sel.surface}"]
    passed_steps = 0
    failed_steps = 0
    turns = 0
    max_t = max(1, max_turns)
    native_desktop: Optional[NativeDesktopDriver] = (
        desktop_driver
        if browser_driver is None and isinstance(desktop_driver, NativeDesktopDriver) and host_response is None
        else None
    )
    previous_action = None

    while turns < max_t:
        ks_err = killswitch.check_state()
        if ks_err is not None:
            _emit(on_event, "stopped", reason=ks_err, turns=turns)
            return LiveSessionResultDTO(
                status="stopped",
                turns=turns,
                passed_steps=passed_steps,
                failed_steps=failed_steps,
                evidence_dir=str(collector.output_dir),
                error_code=ks_err,
            )

        # Observe
        obs: Dict[str, object] = {"url": "", "surface": surface_sel.surface}
        if browser_driver is not None:
            obs = asyncio.run(browser_driver.observe_masked("Google Chrome", max_nodes=500))
        elif desktop_driver is not None:
            obs = asyncio.run(desktop_driver.observe_masked("DesktopApp", max_nodes=500))
        if native_desktop is not None and native_desktop.requested_target:
            obs["installed_apps"] = [native_desktop.requested_target]
            if native_desktop.platform == "win32" and not native_desktop._binding:
                obs["app"] = ""
                obs["window_bound"] = False
            obs["running_apps"] = []
            if native_desktop.allow_drawing:
                obs["can_draw"] = True
        if native_desktop is not None and obs.get("ok") is not True:
            return LiveSessionResultDTO("error", turns, passed_steps, failed_steps + 1, str(collector.output_dir))
        if warm_session is not None and obs.get("ok") is not True:
            raise RuntimeError("Browser observation failed")
        raw_els_obs = obs.get("elements")
        el_count = len(raw_els_obs) if isinstance(raw_els_obs, list) else 0
        _emit(
            on_event,
            "observed",
            turn=turns + 1,
            url=str(obs.get("url", "")),
            elements=el_count,
        )

        gate = detect_human_gate(obs)
        if obs.get("status") == "needs_human" or gate is not None:
            reason = (
                "accessibility_permission_required"
                if obs.get("needs_permission") == "accessibility"
                else (gate or "challenge")
            )
            if resume_fn is not None:
                if resume_fn(reason):
                    continue
                if killswitch.check_state() is None:
                    killswitch.trip("Human takeover canceled")
                continue
            _emit(on_event, "needs_human", reason=reason, turns=turns)
            return LiveSessionResultDTO(
                status="needs_human",
                turns=turns,
                passed_steps=passed_steps,
                failed_steps=failed_steps,
                evidence_dir=str(collector.output_dir),
            )

        turns += 1
        fast_plan = (
            try_compile_deterministic_turn(goal, obs)
            if (host_response is None and turns == 1 and not testcase_path and not prefer_planner)
            else None
        )
        if fast_plan is not None:
            plan = fast_plan
            _emit(
                on_event,
                "planned",
                turn=turns,
                steps=len(plan.steps),
                done=plan.done,
                summary=plan.summary,
                compiler="deterministic_0tok",
            )
        else:
            if native_desktop is not None:
                _emit(on_event, "planned", turn=turns, stage="desktopPlanning")
            plan = plan_next_live_turn(
                effective_goal,
                obs,
                backend=backend,
                history=tuple(history),
                host_response=host_response,
                runner=planner_runner,
                timeout_s=120.0 if native_desktop is not None else 45.0,
            )
            _emit(
                on_event,
                "planned",
                turn=turns,
                steps=len(plan.steps),
                done=plan.done,
                summary=plan.summary,
            )
        if plan.needs_human_reason:
            if resume_fn and plan.needs_human_reason.lower() in ("login", "2fa", "captcha", "challenge"):
                if resume_fn(plan.needs_human_reason.lower()):
                    continue
                return LiveSessionResultDTO("stopped", turns, passed_steps, failed_steps, str(collector.output_dir))
            _emit(on_event, "needs_human", reason=plan.needs_human_reason, turns=turns)
            return LiveSessionResultDTO(
                status="needs_human",
                turns=turns,
                passed_steps=passed_steps,
                failed_steps=failed_steps,
                evidence_dir=str(collector.output_dir),
            )

        # Policy/Confirm -> Act -> Self-Heal -> Record across batched steps
        ran_browser_step = False
        turn_failed = 0
        batch_len = len(plan.steps)
        if native_desktop is not None and plan.steps:
            if len(plan.steps) > 1:
                plan = replace(plan, steps=plan.steps[:1], done=False)
            step = plan.steps[0]
            issue = ""
            if step.action == "draw":
                from tools.computer_use.drivers import paint_plan
                _emit(on_event, "planned", turn=turns, stage="paintChecking")
                if not native_desktop.allow_drawing or step.target != "canvas":
                    issue = "Invalid drawing target"
                else:
                    try:
                        paint_plan.validate(step.value)
                    except ValueError as exc:
                        issue = str(exc)
            elif step.action in ("click", "fill", "type") and step.target.startswith(("@win", "@ax")):
                raw_obs_els = obs.get("elements")
                el_items = raw_obs_els if isinstance(raw_obs_els, list) else []
                seen = [e for e in el_items if isinstance(e, dict) and e.get("ref") == step.target
                        and not e.get("sensitive") and e.get("enabled", True)]
                if len(seen) != 1:
                    issue = "Invalid control reference. Inspect the available controls again."
            elif step.action not in ("open_app", "focus_app", "observe", "list_apps", "type", "fill",
                                     "press", "shortcut", "scroll", "click", "wait", "screenshot"):
                issue = "Invalid action. Use only the supported desktop actions."
            if issue:
                if turns < max_t and not any(issue in previous for previous in history):
                    history.append("Rejected before input. " + issue)
                    _emit(on_event, "planned", turn=turns, stage="desktopRetry")
                    continue
                native_desktop.last_detail = issue
                return LiveSessionResultDTO("error", turns, passed_steps, failed_steps+1, str(collector.output_dir))
            signature = (plan.steps, obs.get("app"), obs.get("elements"))
            if signature == previous_action or any(step.surface != "desktop_ax" for step in plan.steps):
                native_desktop.last_detail = "Repeated action without a UI change or invalid desktop target."
                return LiveSessionResultDTO("error", turns, passed_steps, failed_steps + 1, str(collector.output_dir))
            previous_action = signature
            _emit(on_event, "planned", turn=turns, action=step.action,
                  stage="paintRendering" if step.action == "draw" else "desktopActing")
        for idx, step in enumerate(plan.steps):
            ks_err = killswitch.check_state()
            if ks_err is not None:
                _emit(on_event, "stopped", reason=ks_err, turns=turns)
                return LiveSessionResultDTO(
                    status="stopped",
                    turns=turns,
                    passed_steps=passed_steps,
                    failed_steps=failed_steps,
                    evidence_dir=str(collector.output_dir),
                    error_code=ks_err,
                )

            if warm_session is not None and step.surface != "playwright":
                if not (step.surface == "desktop_ax" and desktop_driver is not None):
                    raise ValueError("The chat window only controls browser actions")
            app_name = "Google Chrome" if step.surface == "playwright" else "DesktopApp"
            caps = (
                browser_driver.capabilities()
                if (step.surface == "playwright" and browser_driver is not None)
                else (desktop_driver.capabilities() if desktop_driver is not None else None)
            )
            policy = evaluate_cu_policy(
                step.action,
                step.value or step.target,
                step.target,
                mode=mode,
                app_name=app_name,
                allowed_apps=allowed_apps,
                deny_apps=deny_apps,
                capabilities=caps,
                target_env=str(obs.get("url", "")),
            )
            if not policy.allowed:
                failed_steps += 1
                _emit(on_event, "stopped", reason=policy.error_code or "CU_E005_POLICY_BLOCKED", turns=turns)
                return LiveSessionResultDTO(
                    status="stopped",
                    turns=turns,
                    passed_steps=passed_steps,
                    failed_steps=failed_steps,
                    evidence_dir=str(collector.output_dir),
                    error_code=policy.error_code or "CU_E005_POLICY_BLOCKED",
                )

            confirm = policy.requires_confirmation or step.requires_confirmation
            if confirm:
                raw_console = obs.get("console_errors", ())
                console_tuple = (
                    tuple(str(x) for x in raw_console)
                    if isinstance(raw_console, (list, tuple))
                    else ()
                )
                draft = build_bug_comment_preview(
                    issue_ref=step.target,
                    target_url=str(obs.get("url", "")),
                    failed_steps=(f"{step.action} on {step.target}" if step.action in ("fill", "type", "dialog")
                                  else step.value or f"{step.action} on {step.target}",),
                    console_errors=console_tuple,
                    evidence_dir=str(collector.output_dir),
                )
                confirmed = confirm_comment_fn(draft) if confirm_comment_fn is not None else False
                if not confirmed:
                    _emit(on_event, "needs_human", reason="comment_confirmation_required", turns=turns)
                    return LiveSessionResultDTO(
                        status="needs_human",
                        turns=turns,
                        passed_steps=passed_steps,
                        failed_steps=failed_steps,
                        evidence_dir=str(collector.output_dir),
                        bug_draft=draft,
                    )

            want_shot = (
                screenshot_every_step
                or idx == batch_len - 1
                or step.action.lower().startswith("assert_")
            )
            target_used = step.target
            if killswitch.check_state() is not None:
                return LiveSessionResultDTO("stopped", turns, passed_steps, failed_steps, str(collector.output_dir))
            if warm_session is not None and browser_driver is not None:
                ran_browser_step = True
                action = "click" if confirm and step.action in ("submit_comment", "post_comment") else step.action
                batch = warm_session.act({
                    "steps": [{"action": action, "target": target_used, "value": step.value if action == step.action else ""}],
                    "mode": policy.effective_mode, "confirm_external": confirm,
                    "screenshot_every_step": want_shot,
                })
                if not batch.get("steps") or not batch.get("evidence_chain_valid") or batch.get("status") == "stopped":
                    raise ValueError("Browser action rejected by the session guard")
                receipt = collector.receipts[-1]
            elif step.surface == "playwright" and browser_driver is not None:
                ran_browser_step = True
                receipt = asyncio.run(
                    browser_driver.dispatch(
                        step.action,
                        target_used,
                        mode=policy.effective_mode,
                        value=step.value,
                        capture_screenshot=want_shot,
                    )
                )
                # Locator-only Truth-Anchor self-healing retry (never for assertions or @e refs)
                if (
                    not receipt.ok
                    and receipt.error_code == "CU_E009_STALE_TARGET"
                    and not step.action.lower().startswith("assert_")
                    and not target_used.startswith("@e")
                ):
                    aom_nodes = _extract_aom_node_dicts(obs)
                    label_hint = step.value or target_used
                    proposal = propose_visual_ax_heal(
                        target_used,
                        label_hint,
                        aom_nodes=aom_nodes,
                        diff_touches_assertion=False,
                    )
                    if (
                        proposal.proposed_locator
                        and not proposal.requires_human_review
                        and proposal.proposed_locator != target_used
                    ):
                        target_used = proposal.proposed_locator
                        receipt = asyncio.run(
                            browser_driver.dispatch(
                                step.action,
                                target_used,
                                mode=policy.effective_mode,
                                value=step.value,
                                capture_screenshot=True,
                            )
                        )
                        history.append(f"healed:{step.target}->{target_used}")
            elif desktop_driver is not None:
                if isinstance(desktop_driver, NativeDesktopDriver):
                    receipt = asyncio.run(
                        desktop_driver.dispatch(
                            step.action,
                            target_used,
                            mode=policy.effective_mode,
                            value=step.value,
                            capture_screenshot=want_shot,
                        )
                    )
                else:
                    receipt = asyncio.run(
                        desktop_driver.dispatch(
                            step.action,
                            target_used,
                            mode=policy.effective_mode,
                        )
                    )
            else:
                receipt = collector.record_action(
                    action_id=f"sim-t{turns}-s{idx}",
                    action=step.action,
                    selector=target_used,
                    value=step.value,
                    mode="dry-run",
                    surface=step.surface,
                    ok=True,
                    latency_ms=0.1,
                )

            if warm_session is None:
                collector.record_action(
                    action_id=f"live-t{turns}-s{idx}",
                    action=step.action,
                    selector=target_used,
                    value=step.value,
                    mode=policy.effective_mode,
                    surface=step.surface,
                    ok=receipt.ok,
                    latency_ms=receipt.latency_ms,
                    error_code=receipt.error_code,
                )
            if receipt.ok:
                passed_steps += 1
            else:
                failed_steps += 1
                turn_failed += 1
            _emit(
                on_event,
                "step_done",
                turn=turns,
                step=idx + 1,
                action=step.action,
                target=target_used,
                latency_ms=round(receipt.latency_ms, 2),
                evidence_chain_valid=collector.verify_chain(),
                screenshot=Path(str(browser_driver.last_result.get("screenshot_path", ""))).name
                if warm_session is not None and browser_driver is not None else "",
                ok=receipt.ok,
            )
            history.append(f"t{turns}.{idx}:{step.surface}:{step.action}:{receipt.ok}")
            if not receipt.ok and (warm_session is not None or isinstance(desktop_driver, NativeDesktopDriver)):
                return LiveSessionResultDTO("error", turns, passed_steps, failed_steps, str(collector.output_dir),
                                            error_code=receipt.error_code)

        # Post-batch verification observe (console/network errors delta)
        if ran_browser_step and browser_driver is not None:
            verify_obs = asyncio.run(browser_driver.observe_masked("Google Chrome", max_nodes=200))
            if warm_session is not None:
                while gate := detect_human_gate(verify_obs):
                    if not resume_fn or not resume_fn(gate):
                        return LiveSessionResultDTO("stopped", turns, passed_steps, failed_steps, str(collector.output_dir))
                    verify_obs = asyncio.run(browser_driver.observe_masked("Google Chrome", max_nodes=200))
                if verify_obs.get("ok") is not True:
                    raise RuntimeError("Browser verification failed")
            console_errs = verify_obs.get("console_errors", [])
            net_errs = verify_obs.get("network_errors", [])
            c_count = len(console_errs) if isinstance(console_errs, list) else 0
            n_count = len(net_errs) if isinstance(net_errs, list) else 0
            _emit(on_event, "verified", turn=turns, console_errors=c_count, network_errors=n_count)
            history.append(f"verify.t{turns}:console={c_count},net={n_count}")

        if native_desktop is not None and plan.done and plan.steps and mode == "drive" and not turn_failed:
            _emit(on_event, "planned", turn=turns, stage="desktopVerifying")
            detail = native_desktop.last_detail
            checked = asyncio.run(native_desktop.observe_masked("DesktopApp", max_nodes=48))
            if checked.get("ok") and detail:
                native_desktop.last_detail = detail
            if checked.get("ok") is not True or checked.get("needs_permission"):
                return LiveSessionResultDTO("error", turns, passed_steps, failed_steps + 1, str(collector.output_dir))
            checked_els = checked.get("elements")
            checked_count = len(checked_els) if isinstance(checked_els, list) else 0
            _emit(on_event, "verified", turn=turns, elements=checked_count)
        if plan.done and turn_failed == 0:
            _emit(on_event, "done", turns=turns, passed_steps=passed_steps, failed_steps=failed_steps)
            return LiveSessionResultDTO(
                status="done",
                turns=turns,
                passed_steps=passed_steps,
                failed_steps=failed_steps,
                evidence_dir=str(collector.output_dir),
            )
        if plan.done and turn_failed > 0:
            history.append(f"override:done->continue(failed={turn_failed})")

    _emit(on_event, "max_turns", turns=turns, passed_steps=passed_steps, failed_steps=failed_steps)
    return LiveSessionResultDTO(
        status="max_turns",
        turns=turns,
        passed_steps=passed_steps,
        failed_steps=failed_steps,
        evidence_dir=str(collector.output_dir),
    )


def run_autonomous_qa_session(
    goal: str,
    *,
    mode: CuMode,
    backend: PlannerBackend,
    testcase_path: Optional[str] = None,
    max_turns: int = 12,
    browser_driver: Optional[VisiblePlaywrightDriver] = None,
    desktop_driver: Optional[FreefallWsSidecarDriver | NativeDesktopDriver] = None,
    killswitch: Optional[CuKillSwitch] = None,
    evidence_dir: Optional[Path] = None,
    allowed_apps: Tuple[str, ...] = (),
    deny_apps: Tuple[str, ...] = ("1Password", "Keychain Access", "Terminal"),
    planner_runner: Optional[CliRunnerFn] = None,
    host_response: Optional[Dict[str, object]] = None,
    confirm_comment_fn: Optional[ConfirmCallback] = None,
    on_event: Optional[EventCallback] = None,
    screenshot_every_step: bool = False,
    warm_session: Optional[WarmBrowserSessionState] = None,
    resume_fn: Optional[ConfirmCallback] = None,
    prefer_planner: bool = False,
) -> LiveSessionResultDTO:
    """Execute a bounded, policy-guarded autonomous QA session across Web and Desktop."""
    ks = killswitch or CuKillSwitch()
    ev_dir = evidence_dir or Path(".synapse/runtime/computer_use/latest")
    return _run_session_sync_step(
        goal=goal,
        mode=mode,
        backend=backend,
        testcase_path=testcase_path,
        max_turns=max_turns,
        browser_driver=browser_driver,
        desktop_driver=desktop_driver,
        killswitch=ks,
        evidence_dir=ev_dir,
        allowed_apps=allowed_apps,
        deny_apps=deny_apps,
        planner_runner=planner_runner,
        host_response=host_response,
        confirm_comment_fn=confirm_comment_fn,
        on_event=on_event,
        screenshot_every_step=screenshot_every_step,
        warm_session=warm_session,
        resume_fn=resume_fn,
        prefer_planner=prefer_planner,
    )
