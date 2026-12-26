# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Autonomous Skydive-style Observe -> Think -> Policy/Confirm -> Act -> Verify loop."""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import logging
from pathlib import Path
import threading
import time
from typing import TYPE_CHECKING, Callable, Dict, List, Literal, Mapping, Optional, Sequence, Tuple
import uuid

from tools.computer_use.contracts import (
    CuErrorCode,
    CuMode,
    LiveSessionResultDTO,
    PlannerBackend,
    SessionCheckpointDTO,
)
from tools.computer_use.drivers.freefall_ws_driver import FreefallWsSidecarDriver
from tools.computer_use.drivers.live_browser_driver import (
    VisiblePlaywrightDriver,
    detect_human_gate,
)
from tools.computer_use.drivers.native_desktop_driver import (
    BoundTarget,
    FreshState as FreshState,
    NativeDesktopDriver,
    await_fresh_state as await_fresh_state,
    revalidate_bound_target,
)
from tools.computer_use.evidence_collector import CuEvidenceCollector
from tools.computer_use.fast_compiler import try_compile_deterministic_turn
from tools.computer_use.grounding.visual_healer_bridge import (
    SafeCrop,
    is_safe_crop_valid,
    propose_visual_ax_heal,
)
from tools.computer_use.killswitch import CuKillSwitch
from tools.computer_use.planner_cli import (
    CliRunnerFn,
    PlannerContext as PlannerContext,
    build_planner_context as build_planner_context,
    plan_next_live_turn,
)
from tools.computer_use.policy_guard import (
    MAX_BOUNDED_SEQUENCE_STEPS,
    evaluate_cu_policy,
    is_low_risk_sequence_step,
    resolve_negotiated_actions,
)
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
RedirectGoalFn = Callable[[], Optional[str]]
_LOGGER = logging.getLogger(__name__)
MAX_DESKTOP_BATCH = MAX_BOUNDED_SEQUENCE_STEPS
_SUPPORTED_DESKTOP_ACTIONS = frozenset({
    "open_app", "focus_app", "observe", "list_apps", "type", "fill",
    "press", "shortcut", "scroll", "click", "double_click", "right_click",
    "mouse_click", "mouse_drag", "draw_strokes", "draw", "wait", "screenshot",
    "open_url", "clear_overlay",
})


@dataclass(frozen=True)
class TuningDecision:
    """Single-change training-seed optimization decision keeping holdout strictly sealed."""

    cohort: str
    cause: str
    improvement_ms: float
    holdout_locked: bool
    accepted: bool = False


def evaluate_tuning_decision(
    *,
    cohort: str,
    seed_split: str,
    baseline_ms: float,
    candidate_ms: float,
    stage_tails: Mapping[str, float],
    safety_checks_intact: bool = True,
) -> TuningDecision:
    """Rank dominant training tail and accept single-change candidate only on positive gain."""
    if str(seed_split or "").strip().lower() != "training":
        raise ValueError("holdout_sealed: tuning must use training seeds only")
    if not safety_checks_intact:
        raise ValueError("safety_checks_relaxed: optimization forbidden")
    dominant = "none"
    if stage_tails:
        ranked = sorted(
            ((str(k), float(v)) for k, v in stage_tails.items() if not isinstance(v, bool) and isinstance(v, (int, float))),
            key=lambda item: (-item[1], item[0]),
        )
        if ranked:
            dominant = ranked[0][0]
    improvement = round(float(baseline_ms) - float(candidate_ms), 3)
    return TuningDecision(
        cohort=str(cohort),
        cause=dominant,
        improvement_ms=improvement,
        holdout_locked=True,
        accepted=improvement > 0.0,
    )


@dataclass(frozen=True)
class VisualDecision:
    """Typed visual fallback decision bound to fresh frame, consent, and independent proof."""

    frame_id: int
    target_hash: str
    route: str
    consented: bool
    effect: str


def filter_supported_actions(capability_mask: Optional[int]) -> frozenset[str]:
    """Bind operator allowlist strictly to end-to-end negotiated driver capabilities."""
    if capability_mask is None:
        return _SUPPORTED_DESKTOP_ACTIONS
    return _SUPPORTED_DESKTOP_ACTIONS & frozenset(resolve_negotiated_actions(capability_mask))


def resolve_visual_decision(
    *,
    semantic_available: bool,
    safe_crop: Optional[SafeCrop],
    fresh_frame_id: int,
    fresh_bounds_hash: str,
    proposed_point: Optional[Tuple[float, float]],
    target_box: Optional[Tuple[float, float, float, float]],
    now_ns: int,
    active_consent_id: str,
    ambiguous: bool = False,
    touches_assertion: bool = False,
    challenge_present: bool = False,
    effect_verified: Optional[VerifiedEffect] = None,
    moving_target_moved: bool = False,
    negotiated_actions: Tuple[str, ...] = (),
) -> VisualDecision:
    """Prefer DOM/AX authority; gate visual fallback on SafeCrop, fresh hit region, and proof."""
    target_sig = f"{fresh_frame_id}|{fresh_bounds_hash}|{proposed_point}|{target_box}"
    target_hash = hashlib.sha256(target_sig.encode("utf-8")).hexdigest()[:16]
    consented = bool(
        safe_crop is not None
        and is_safe_crop_valid(
            safe_crop,
            now_ns=now_ns,
            expected_bounds_hash=fresh_bounds_hash,
            active_consent_id=active_consent_id,
        )
    )
    if touches_assertion:
        return VisualDecision(fresh_frame_id, target_hash, "blocked_assertion", consented, "forbidden_assertion_mutation")
    if challenge_present:
        return VisualDecision(fresh_frame_id, target_hash, "needs_human", consented, "challenge_blocked")
    if semantic_available:
        return VisualDecision(fresh_frame_id, target_hash, "semantic_dom_ax", consented, "semantic_preferred")
    if safe_crop is None or not consented:
        return VisualDecision(fresh_frame_id, target_hash, "needs_human", False, "pixels_unavailable_or_unconsented")
    if ambiguous:
        return VisualDecision(fresh_frame_id, target_hash, "needs_human", consented, "ambiguous_target")
    if safe_crop.frame_id != fresh_frame_id or moving_target_moved:
        return VisualDecision(fresh_frame_id, target_hash, "reobserve", consented, "stale_or_moved_target")
    if negotiated_actions and "mouse_click" not in negotiated_actions and "click" not in negotiated_actions:
        return VisualDecision(fresh_frame_id, target_hash, "blocked_capability", consented, "unsupported_driver_capability")
    if proposed_point is None or target_box is None:
        return VisualDecision(fresh_frame_id, target_hash, "reobserve", consented, "out_of_target_bounds")
    px, py = proposed_point
    bx, by, bw, bh = target_box
    if bw <= 0.0 or bh <= 0.0 or px < bx or px >= bx + bw or py < by or py >= by + bh:
        return VisualDecision(fresh_frame_id, target_hash, "reobserve", consented, "out_of_target_bounds")
    if effect_verified is None:
        return VisualDecision(fresh_frame_id, target_hash, "visual_bound", consented, "pending_verification")
    if effect_verified.verified:
        return VisualDecision(fresh_frame_id, target_hash, "visual_bound", consented, "verified")
    return VisualDecision(fresh_frame_id, target_hash, "visual_bound", consented, "unverified_rejected")


@dataclass(frozen=True)
class TurnClocks:
    """Monotonic nanosecond turn timeline separating start, content delta, plan, action, and verify."""

    run_seq: int
    turn_id: str
    token_ns: Optional[int]
    plan_ns: Optional[int]
    action_ns: Optional[int]
    verify_ns: Optional[int]
    provider_start_ns: Optional[int] = None
    evidence_commit_ns: Optional[int] = None


def build_turn_clocks(
    *,
    run_seq: int,
    turn_id: str,
    provider_start_ns: Optional[int] = None,
    token_ns: Optional[int] = None,
    plan_ns: Optional[int] = None,
    action_ns: Optional[int] = None,
    verify_ns: Optional[int] = None,
    evidence_commit_ns: Optional[int] = None,
) -> TurnClocks:
    """Validate monotonic order across all non-null stage clocks."""
    ordered = [
        ("provider_start_ns", provider_start_ns),
        ("token_ns", token_ns),
        ("plan_ns", plan_ns),
        ("action_ns", action_ns),
        ("verify_ns", verify_ns),
        ("evidence_commit_ns", evidence_commit_ns),
    ]
    prev = -1
    for name, val in ordered:
        if val is None:
            continue
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            raise ValueError(f"Clock '{name}' must be a non-negative integer ns")
        if val < prev:
            raise ValueError(f"Turn clocks must stay in monotonic order: '{name}' regressed")
        prev = val
    return TurnClocks(
        run_seq=int(run_seq),
        turn_id=str(turn_id),
        token_ns=token_ns,
        plan_ns=plan_ns,
        action_ns=action_ns,
        verify_ns=verify_ns,
        provider_start_ns=provider_start_ns,
        evidence_commit_ns=evidence_commit_ns,
    )


@dataclass(frozen=True)
class VerifiedEffect:
    """Independent post-action effect verification outcome distinct from raw acknowledgement."""

    action_id: str
    expected: str
    actual_hash: str
    verified: bool
    status: str


def verify_action_effect(
    *,
    action_id: str,
    expected: str,
    before_obs: Dict[str, object],
    after_obs: Dict[str, object],
    expected_value_digest: str = "",
    chain_valid: bool = True,
    is_write: bool = False,
) -> VerifiedEffect:
    """Require fresh independent after-state and valid evidence chain before certifying completion."""
    actual_hash = str(
        after_obs.get("value_digest")
        or after_obs.get("file_digest")
        or after_obs.get("tree_hash")
        or hashlib.sha256(json.dumps(after_obs, sort_keys=True, default=str).encode("utf-8")).hexdigest()
    )
    if not chain_valid:
        return VerifiedEffect(action_id=action_id, expected=expected, actual_hash=actual_hash, verified=False, status="broken_evidence_chain")
    kind = (expected or "screen_change").strip().lower()
    verified = False
    if kind == "value":
        verified = bool(expected_value_digest) and str(after_obs.get("value_digest") or "") == expected_value_digest
    elif kind == "file":
        verified = bool(expected_value_digest) and str(after_obs.get("file_digest") or "") == expected_value_digest
    elif kind == "scroll":
        verified = after_obs.get("scroll_y") != before_obs.get("scroll_y")
    elif kind == "checked":
        verified = bool(after_obs.get("checked")) and after_obs.get("checked") != before_obs.get("checked")
    elif kind == "modal":
        verified = bool(after_obs.get("modal_open")) and after_obs.get("modal_open") != before_obs.get("modal_open")
    elif kind == "focus":
        verified = bool(after_obs.get("focused")) and after_obs.get("focused") != before_obs.get("focused")
    else:
        b_sig = (before_obs.get("tree_hash"), before_obs.get("title"), before_obs.get("elements"))
        a_sig = (after_obs.get("tree_hash"), after_obs.get("title"), after_obs.get("elements"))
        verified = a_sig != b_sig
    if verified:
        return VerifiedEffect(action_id=action_id, expected=kind, actual_hash=actual_hash, verified=True, status="verified")
    status = "quarantined_needs_review" if is_write else "unverified_no_change"
    return VerifiedEffect(action_id=action_id, expected=kind, actual_hash=actual_hash, verified=False, status=status)


_SENSITIVE_OBS_KEYS = frozenset({"password", "passwd", "secret", "token", "api_key", "otp", "cvv", "pin"})


def prepare_idle_masked_observation(
    observation: Mapping[str, object],
    *,
    max_elements: int = 80,
) -> Dict[str, object]:
    """Prepare a bounded masked observation while idle without permitting speculative input."""
    cleaned: Dict[str, object] = {}
    for key, val in observation.items():
        if str(key).lower() in _SENSITIVE_OBS_KEYS:
            continue
        if key == "elements" and isinstance(val, list):
            cleaned[key] = val[: max(0, int(max_elements))]
        else:
            cleaned[key] = val
    cleaned["speculative_input_allowed"] = False
    return cleaned


def compute_observation_delta(
    prev_obs: Dict[str, object],
    curr_obs: Dict[str, object],
) -> Dict[str, object]:
    """Compute a compact element delta for Turn 2+ on the same bound window."""
    raw_prev = prev_obs.get("elements")
    prev_list = raw_prev if isinstance(raw_prev, list) else []
    raw_curr = curr_obs.get("elements")
    curr_list = raw_curr if isinstance(raw_curr, list) else []
    prev_els = {
        str(e["ref"]): e for e in prev_list
        if isinstance(e, dict) and e.get("ref")
    }
    curr_els = {
        str(e["ref"]): e for e in curr_list
        if isinstance(e, dict) and e.get("ref")
    }
    added = [e for ref, e in curr_els.items() if ref not in prev_els]
    removed = [
        {"ref": ref, "label": str(prev_els[ref].get("label") or "")}
        for ref in prev_els if ref not in curr_els
    ]
    changed = [e for ref, e in curr_els.items() if ref in prev_els and prev_els[ref] != e]
    unchanged_count = len(curr_els) - len(added) - len(changed)
    prev_app = str(prev_obs.get("app") or "")
    curr_app = str(curr_obs.get("app") or "")
    prev_hwnd = prev_obs.get("hwnd")
    curr_hwnd = curr_obs.get("hwnd")
    stale = bool(
        (prev_app and curr_app and prev_app != curr_app)
        or (prev_hwnd and curr_hwnd and prev_hwnd != curr_hwnd)
    )
    return {
        "delta_mode": True,
        "stale": stale,
        "unchanged_count": max(0, unchanged_count),
        "added": added,
        "removed": removed,
        "changed": changed,
    }


def _write_checkpoint(evidence_dir: Path, checkpoint: SessionCheckpointDTO) -> None:
    """Atomically write local checkpoint JSON without risking partial writes."""
    try:
        evidence_dir.mkdir(parents=True, exist_ok=True)
        dest = evidence_dir / "checkpoint.json"
        tmp = evidence_dir / ".checkpoint.tmp"
        tmp.write_text(json.dumps(asdict(checkpoint), indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(dest)
    except OSError as exc:
        _LOGGER.debug("Checkpoint persistence skipped: %s", exc)


def _wait_if_paused(
    pause_event: Optional[threading.Event],
    killswitch: CuKillSwitch,
    desktop_driver: Optional[FreefallWsSidecarDriver | NativeDesktopDriver],
    on_event: Optional[EventCallback],
) -> bool:
    """Block cleanly while paused, hiding overlay; return False if killswitch trips."""
    if pause_event is None or not pause_event.is_set():
        return killswitch.check_state() is None
    if isinstance(desktop_driver, NativeDesktopDriver):
        desktop_driver.clear_overlay()
    _emit(on_event, "paused", reason="user_pause")
    while pause_event.is_set():
        if killswitch.check_state() is not None:
            return False
        pause_event.wait(timeout=0.1)
    _emit(on_event, "resumed")
    return killswitch.check_state() is None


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


class _SessionCtx:
    """Mutable loop state passed across decomposed turn helpers."""

    def __init__(
        self,
        *,
        goal: str,
        effective_goal: str,
        mode: CuMode,
        backend: PlannerBackend,
        testcase_path: Optional[str],
        max_turns: int,
        browser_driver: Optional[VisiblePlaywrightDriver],
        desktop_driver: Optional[FreefallWsSidecarDriver | NativeDesktopDriver],
        native_desktop: Optional[NativeDesktopDriver],
        killswitch: CuKillSwitch,
        collector: CuEvidenceCollector,
        surface: str,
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
        pause_event: Optional[threading.Event],
        redirect_goal_fn: Optional[RedirectGoalFn],
    ) -> None:
        self.goal = goal
        self.effective_goal = effective_goal
        self.mode = mode
        self.backend = backend
        self.testcase_path = testcase_path
        self.max_t = max(1, max_turns)
        self.browser_driver = browser_driver
        self.desktop_driver = desktop_driver
        self.native_desktop = native_desktop
        self.killswitch = killswitch
        self.collector = collector
        self.surface = surface
        self.allowed_apps = allowed_apps
        self.deny_apps = deny_apps
        self.planner_runner = planner_runner
        self.host_response = host_response
        self.confirm_comment_fn = confirm_comment_fn
        self.on_event = on_event
        self.screenshot_every_step = screenshot_every_step
        self.warm_session = warm_session
        self.resume_fn = resume_fn
        self.prefer_planner = prefer_planner
        self.pause_event = pause_event
        self.redirect_goal_fn = redirect_goal_fn
        self.history: List[str] = [f"surface={surface}"]
        self.passed_steps = 0
        self.failed_steps = 0
        self.turns = 0
        self.ai_calls = 0
        self.previous_action: object = None
        self.prev_obs: Optional[Dict[str, object]] = None
        self.completed_step_labels: List[str] = []
        self.run_id = uuid.uuid4().hex[:12]
        self.session_t0 = time.perf_counter()
        self.turn_provider_start_ns: Optional[int] = None
        self.turn_token_ns: Optional[int] = None
        self.turn_plan_ns: Optional[int] = None
        self.turn_action_ns: Optional[int] = None
        self.turn_verify_ns: Optional[int] = None

    def save_cp(self, status: str, obs_dict: Optional[Dict[str, object]] = None) -> None:
        if not isinstance(self.desktop_driver, NativeDesktopDriver):
            return
        binding = getattr(self.desktop_driver, "_binding", {}) or {}
        _write_checkpoint(
            self.collector.output_dir,
            SessionCheckpointDTO(
                run_id=self.run_id,
                goal=self.effective_goal,
                backend=self.backend,
                completed_steps=tuple(self.completed_step_labels[-40:]),
                active_app=str(self.desktop_driver.active_app or ""),
                hwnd=int(binding.get("hwnd") or 0),
                pid=int(binding.get("pid") or 0),
                obs_hash=str((obs_dict or {}).get("tree_hash") or ""),
                status=status,
            ),
        )

    def result(
        self,
        status: Literal["done", "needs_human", "stopped", "max_turns", "error"],
        *,
        error_code: Optional[CuErrorCode] = None,
        bug_draft: Optional[str] = None,
        failed_delta: int = 0,
    ) -> LiveSessionResultDTO:
        return LiveSessionResultDTO(
            status=status,
            turns=self.turns,
            passed_steps=self.passed_steps,
            failed_steps=self.failed_steps + failed_delta,
            evidence_dir=str(self.collector.output_dir),
            error_code=error_code,
            bug_draft=bug_draft,
        )


def _prepare_effective_goal(goal: str, testcase_path: Optional[str], warm_session: Optional[WarmBrowserSessionState]) -> str:
    if not testcase_path:
        return goal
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
    return effective_goal


def _check_turn_guards(ctx: _SessionCtx) -> Optional[LiveSessionResultDTO]:
    if not _wait_if_paused(ctx.pause_event, ctx.killswitch, ctx.desktop_driver, ctx.on_event):
        ks_err = ctx.killswitch.check_state() or "CU_E007_KILLSWITCH_TRIPPED"
        ctx.save_cp("stopped")
        _emit(ctx.on_event, "stopped", reason=ks_err, turns=ctx.turns)
        return ctx.result("stopped", error_code=ks_err)
    if ctx.redirect_goal_fn is not None:
        new_goal = ctx.redirect_goal_fn()
        if isinstance(new_goal, str) and new_goal.strip() and new_goal.strip() != ctx.effective_goal:
            ctx.effective_goal = new_goal.strip()
            ctx.history.append(f"redirected_goal:{ctx.effective_goal[:120]}")
            _emit(ctx.on_event, "redirected", goal=ctx.effective_goal[:200])
    ks_err_opt = ctx.killswitch.check_state()
    if ks_err_opt is not None:
        ctx.save_cp("stopped")
        _emit(ctx.on_event, "stopped", reason=ks_err_opt, turns=ctx.turns)
        return ctx.result("stopped", error_code=ks_err_opt)
    return None


def _observe_turn(ctx: _SessionCtx) -> Tuple[Optional[Dict[str, object]], Optional[Dict[str, object]], Optional[LiveSessionResultDTO]]:
    obs_t0 = time.perf_counter()
    obs: Dict[str, object] = {"url": "", "surface": ctx.surface}
    if ctx.browser_driver is not None:
        obs = asyncio.run(ctx.browser_driver.observe_masked("Google Chrome", max_nodes=500))
    elif ctx.desktop_driver is not None:
        obs = asyncio.run(ctx.desktop_driver.observe_masked("DesktopApp", max_nodes=500))
    obs_ms = round((time.perf_counter() - obs_t0) * 1000.0, 2)
    if ctx.native_desktop is not None and ctx.native_desktop.requested_target:
        obs["installed_apps"] = [ctx.native_desktop.requested_target]
        if ctx.native_desktop.platform == "win32" and not ctx.native_desktop._binding:
            obs["app"] = ""
            obs["window_bound"] = False
        obs["running_apps"] = []
        if ctx.native_desktop.allow_drawing:
            obs["can_draw"] = True
    if ctx.native_desktop is not None and obs.get("ok") is not True:
        ctx.save_cp("error", obs)
        return None, None, ctx.result("error", failed_delta=1)
    if ctx.warm_session is not None and obs.get("ok") is not True:
        raise RuntimeError("Browser observation failed")
    raw_els_obs = obs.get("elements")
    el_count = len(raw_els_obs) if isinstance(raw_els_obs, list) else 0
    _emit(
        ctx.on_event, "observed", turn=ctx.turns + 1, url=str(obs.get("url", "")),
        elements=el_count, observe_ms=obs_ms, tree_hash=str(obs.get("tree_hash", "")),
    )
    planner_obs = obs
    if (
        ctx.native_desktop is not None and ctx.prev_obs is not None
        and ctx.prev_obs.get("app") == obs.get("app") and bool(obs.get("app")) and obs.get("elements")
    ):
        planner_obs = {**{k: v for k, v in obs.items() if k != "elements"}, **compute_observation_delta(ctx.prev_obs, obs)}
    ctx.prev_obs = obs
    return obs, planner_obs, None


def _plan_turn(ctx: _SessionCtx, planner_obs: Dict[str, object]) -> object:
    ctx.turns += 1
    ctx.turn_provider_start_ns = None
    ctx.turn_token_ns = None
    ctx.turn_plan_ns = None
    ctx.turn_action_ns = None
    ctx.turn_verify_ns = None
    fast_plan = (
        try_compile_deterministic_turn(ctx.goal, planner_obs)
        if (ctx.host_response is None and ctx.turns == 1 and not ctx.testcase_path and not ctx.prefer_planner)
        else None
    )
    if fast_plan is not None:
        ctx.turn_provider_start_ns = None
        ctx.turn_token_ns = None
        ctx.turn_plan_ns = time.perf_counter_ns()
        _emit(
            ctx.on_event, "planned", turn=ctx.turns, steps=len(fast_plan.steps),
            done=fast_plan.done, summary=fast_plan.summary, compiler="deterministic_0tok",
        )
        return fast_plan
    if ctx.native_desktop is not None:
        _emit(ctx.on_event, "planned", turn=ctx.turns, stage="desktopPlanning")
    plan_t0 = time.perf_counter()
    ctx.turn_provider_start_ns = time.perf_counter_ns()
    ctx.turn_token_ns = None
    if ctx.backend != "host_mcp" and ctx.host_response is None:
        ctx.ai_calls += 1
    plan = plan_next_live_turn(
        ctx.effective_goal, planner_obs, backend=ctx.backend, history=tuple(ctx.history),
        host_response=ctx.host_response, runner=ctx.planner_runner,
        timeout_s=120.0 if ctx.native_desktop is not None else 45.0,
    )
    ctx.turn_plan_ns = time.perf_counter_ns()
    plan_ms = round((time.perf_counter() - plan_t0) * 1000.0, 2)
    _emit(
        ctx.on_event, "planned", turn=ctx.turns, steps=len(plan.steps),
        done=plan.done, summary=plan.summary, plan_ms=plan_ms, ai_calls=ctx.ai_calls,
    )
    return plan


def _validate_desktop_plan(ctx: _SessionCtx, plan: object, obs: Dict[str, object]) -> Tuple[object, str, Optional[LiveSessionResultDTO]]:
    from typing import Any
    p: Any = plan
    nd = ctx.native_desktop
    if nd is None or not p.steps:
        return p, "", None
    if len(p.steps) > MAX_BOUNDED_SEQUENCE_STEPS:
        p = replace(p, steps=p.steps[:MAX_BOUNDED_SEQUENCE_STEPS], done=False)
    if len(p.steps) > 1 and not is_low_risk_sequence_step(p.steps[0].action, p.steps[0].target, p.steps[0].value):
        p = replace(p, steps=p.steps[:1], done=False)
    else:
        for b_idx, b_step in enumerate(p.steps[1:], start=1):
            if not is_low_risk_sequence_step(b_step.action, b_step.target, b_step.value):
                p = replace(p, steps=p.steps[:b_idx], done=False)
                break
    issue = _check_desktop_steps_issue(nd, p.steps, obs, ctx.turns, ctx.on_event)
    if issue:
        if ctx.turns < ctx.max_t and not any(issue in previous for previous in ctx.history):
            ctx.history.append("Rejected before input. " + issue)
            _emit(ctx.on_event, "planned", turn=ctx.turns, stage="desktopRetry")
            return p, "retry", None
        nd.last_detail = issue
        ctx.save_cp("error", obs)
        return p, "abort", ctx.result("error", failed_delta=1)
    signature = (p.steps, obs.get("app"), obs.get("elements"))
    if signature == ctx.previous_action:
        nd.last_detail = "Repeated action without a UI change."
        ctx.save_cp("error", obs)
        return p, "abort", ctx.result("error", failed_delta=1)
    ctx.previous_action = signature
    first_act = p.steps[0].action
    _emit(ctx.on_event, "planned", turn=ctx.turns, action=first_act, stage="paintRendering" if first_act == "draw" else "desktopActing")
    return p, "", None


def _check_desktop_steps_issue(
    nd: NativeDesktopDriver,
    steps: Sequence[object] | Tuple[object, ...],
    obs: Dict[str, object],
    turns: int,
    on_event: Optional[EventCallback],
) -> str:
    from typing import Any
    raw_obs_els = obs.get("elements")
    el_items = raw_obs_els if isinstance(raw_obs_els, list) else []
    for raw_step in steps:
        step: Any = raw_step
        if step.surface != "desktop_ax":
            return "Invalid desktop target surface."
        if step.action == "draw":
            from tools.computer_use.drivers import paint_plan
            _emit(on_event, "planned", turn=turns, stage="paintChecking")
            if not nd.allow_drawing or step.target != "canvas":
                return "Invalid drawing target"
            try:
                paint_plan.validate(step.value)
            except ValueError as exc:
                return str(exc)
        elif step.action in ("click", "double_click", "right_click", "fill", "type") and step.target.startswith(("@win", "@ax")):
            seen = [e for e in el_items if isinstance(e, dict) and e.get("ref") == step.target and not e.get("sensitive") and e.get("enabled", True)]
            if len(seen) != 1:
                return "Invalid control reference. Inspect the available controls again."
        elif step.action not in _SUPPORTED_DESKTOP_ACTIONS:
            return "Invalid action. Use only the supported desktop actions."
    return ""


def _dispatch_step_driver(
    ctx: _SessionCtx,
    step: object,
    obs: Dict[str, object],
    effective_mode: CuMode,
    confirm: bool,
    want_shot: bool,
    idx: int,
) -> Tuple[object, str, bool]:
    from typing import Any
    s: Any = step
    target_used = str(s.target)
    if ctx.warm_session is not None and ctx.browser_driver is not None:
        action = "click" if confirm and s.action in ("submit_comment", "post_comment") else s.action
        batch = ctx.warm_session.act({
            "steps": [{"action": action, "target": target_used, "value": s.value if action == s.action else ""}],
            "mode": effective_mode, "confirm_external": confirm, "screenshot_every_step": want_shot,
        })
        if not batch.get("steps") or not batch.get("evidence_chain_valid") or batch.get("status") == "stopped":
            raise ValueError("Browser action rejected by the session guard")
        return ctx.collector.receipts[-1], target_used, True
    if s.surface == "playwright" and ctx.browser_driver is not None:
        receipt = asyncio.run(ctx.browser_driver.dispatch(s.action, target_used, mode=effective_mode, value=s.value, capture_screenshot=want_shot))
        if not receipt.ok and receipt.error_code == "CU_E009_STALE_TARGET" and not s.action.lower().startswith("assert_") and not target_used.startswith("@e"):
            proposal = propose_visual_ax_heal(target_used, s.value or target_used, aom_nodes=_extract_aom_node_dicts(obs), diff_touches_assertion=False)
            if proposal.proposed_locator and not proposal.requires_human_review and proposal.proposed_locator != target_used:
                target_used = proposal.proposed_locator
                receipt = asyncio.run(ctx.browser_driver.dispatch(s.action, target_used, mode=effective_mode, value=s.value, capture_screenshot=True))
                ctx.history.append(f"healed:{s.target}->{target_used}")
        return receipt, target_used, True
    if ctx.desktop_driver is not None:
        if isinstance(ctx.desktop_driver, NativeDesktopDriver):
            return asyncio.run(ctx.desktop_driver.dispatch(s.action, target_used, mode=effective_mode, value=s.value, capture_screenshot=want_shot)), target_used, False
        return asyncio.run(ctx.desktop_driver.dispatch(s.action, target_used, mode=effective_mode)), target_used, False
    return ctx.collector.record_action(
        action_id=f"sim-t{ctx.turns}-s{idx}", action=s.action, selector=target_used,
        value=s.value, mode="dry-run", surface=s.surface, ok=True, latency_ms=0.1,
    ), target_used, False


def _check_sequence_postcondition(
    ctx: _SessionCtx,
    obs: Dict[str, object],
    idx: int,
    batch_len: int,
    remaining_steps: Sequence[object] = (),
    planned_targets: Optional[Dict[str, BoundTarget]] = None,
) -> Optional[str]:
    """Re-verify killswitch, focus identity, dialog state, delta freshness, and planned bindings between steps."""
    if ctx.native_desktop is None or idx + 1 >= batch_len:
        return None
    ks_err = ctx.killswitch.check_state()
    if ks_err is not None:
        return f"killswitch:{ks_err}"
    saved_bounds = dict(ctx.native_desktop._bound_targets)
    saved_els = dict(ctx.native_desktop._last_elements)
    fresh = asyncio.run(ctx.native_desktop.observe_masked("DesktopApp", max_nodes=48))
    if fresh.get("ok") is not True:
        return "observe_failed"
    if (
        fresh.get("modal_detected") is True
        or fresh.get("dialog_detected") is True
        or detect_human_gate(fresh) is not None
    ):
        return "modal_or_gate_detected"
    if fresh.get("stale_delta") is True:
        return "stale_delta"
    prev_app = str(obs.get("app") or "")
    fresh_app = str(fresh.get("app") or "")
    if prev_app and fresh_app and fresh_app != prev_app:
        return f"focus_changed:{prev_app}->{fresh_app}"
    bound_hwnd = ctx.native_desktop._binding.get("hwnd")
    fresh_hwnd = fresh.get("hwnd")
    if bound_hwnd and fresh_hwnd and fresh_hwnd != bound_hwnd:
        return f"hwnd_changed:{bound_hwnd}->{fresh_hwnd}"
    for id_key in ("pid", "process_start", "window_id", "generation"):
        if id_key in obs and id_key in fresh and fresh.get(id_key) != obs.get(id_key):
            return f"{id_key}_changed:{obs.get(id_key)}->{fresh.get(id_key)}"
    fresh_bounds = dict(ctx.native_desktop._bound_targets)
    ref_map = planned_targets if planned_targets is not None else saved_bounds
    for rem_step in remaining_steps:
        r_target = str(getattr(rem_step, "target", ""))
        if r_target in ref_map and r_target in fresh_bounds:
            if not revalidate_bound_target(ref_map[r_target], fresh_bounds[r_target]):
                return f"target_identity_changed:{r_target}"
    # Preserve planned control identities from an earlier wider (e.g. 200-node) observation
    for ref_key, b_obj in saved_bounds.items():
        if ref_key not in ctx.native_desktop._bound_targets:
            ctx.native_desktop._bound_targets[ref_key] = b_obj
    for ref_key, e_obj in saved_els.items():
        if ref_key not in ctx.native_desktop._last_elements:
            ctx.native_desktop._last_elements[ref_key] = e_obj
    return None


def _execute_turn_step(
    ctx: _SessionCtx,
    step: object,
    obs: Dict[str, object],
    idx: int,
    batch_len: int,
) -> Tuple[bool, bool, Optional[LiveSessionResultDTO]]:
    from typing import Any
    s: Any = step
    if not _wait_if_paused(ctx.pause_event, ctx.killswitch, ctx.desktop_driver, ctx.on_event):
        ks_err = ctx.killswitch.check_state() or "CU_E007_KILLSWITCH_TRIPPED"
        ctx.save_cp("stopped", obs)
        _emit(ctx.on_event, "stopped", reason=ks_err, turns=ctx.turns)
        return False, False, ctx.result("stopped", error_code=ks_err)
    ks_err_step = ctx.killswitch.check_state()
    if ks_err_step is not None:
        _emit(ctx.on_event, "stopped", reason=ks_err_step, turns=ctx.turns)
        return False, False, ctx.result("stopped", error_code=ks_err_step)
    if ctx.warm_session is not None and s.surface != "playwright" and not (s.surface == "desktop_ax" and ctx.desktop_driver is not None):
        raise ValueError("The chat window only controls browser actions")
    app_name = "Google Chrome" if s.surface == "playwright" else "DesktopApp"
    caps = (
        ctx.browser_driver.capabilities() if (s.surface == "playwright" and ctx.browser_driver is not None)
        else (ctx.desktop_driver.capabilities() if ctx.desktop_driver is not None else None)
    )
    policy = evaluate_cu_policy(
        s.action, s.value or s.target, s.target, mode=ctx.mode, app_name=app_name,
        allowed_apps=ctx.allowed_apps, deny_apps=ctx.deny_apps, capabilities=caps, target_env=str(obs.get("url", "")),
    )
    if not policy.allowed:
        ctx.failed_steps += 1
        _emit(ctx.on_event, "stopped", reason=policy.error_code or "CU_E005_POLICY_BLOCKED", turns=ctx.turns)
        return False, False, ctx.result("stopped", error_code=policy.error_code or "CU_E005_POLICY_BLOCKED")
    confirm = policy.requires_confirmation or s.requires_confirmation
    if confirm:
        raw_console = obs.get("console_errors", ())
        console_tuple = tuple(str(x) for x in raw_console) if isinstance(raw_console, (list, tuple)) else ()
        draft = build_bug_comment_preview(
            issue_ref=s.target, target_url=str(obs.get("url", "")),
            failed_steps=(f"{s.action} on {s.target}" if s.action in ("fill", "type", "dialog") else s.value or f"{s.action} on {s.target}",),
            console_errors=console_tuple, evidence_dir=str(ctx.collector.output_dir),
        )
        if not (ctx.confirm_comment_fn(draft) if ctx.confirm_comment_fn is not None else False):
            _emit(ctx.on_event, "needs_human", reason="comment_confirmation_required", turns=ctx.turns)
            return False, False, ctx.result("needs_human", bug_draft=draft)
    want_shot = ctx.screenshot_every_step or idx == batch_len - 1 or s.action.lower().startswith("assert_")
    if ctx.killswitch.check_state() is not None:
        return False, False, ctx.result("stopped")
    receipt_obj, target_used, ran_browser = _dispatch_step_driver(ctx, s, obs, policy.effective_mode, confirm, want_shot, idx)
    if ctx.turn_action_ns is None:
        ctx.turn_action_ns = time.perf_counter_ns()
    receipt: Any = receipt_obj
    if ctx.warm_session is None:
        ctx.collector.record_action(
            action_id=f"live-t{ctx.turns}-s{idx}", action=s.action, selector=target_used, value=s.value,
            mode=policy.effective_mode, surface=s.surface, ok=receipt.ok,
            latency_ms=receipt.latency_ms, error_code=receipt.error_code,
        )
    if receipt.ok:
        ctx.passed_steps += 1
        ctx.completed_step_labels.append(f"t{ctx.turns}.{idx}:{s.action}:{target_used}")
        ctx.save_cp("running", obs)
    else:
        ctx.failed_steps += 1
    _emit(
        ctx.on_event, "step_done", turn=ctx.turns, step=idx + 1, action=s.action, target=target_used,
        latency_ms=round(receipt.latency_ms, 2), act_ms=round(receipt.latency_ms, 2),
        execution_mode=getattr(ctx.desktop_driver, "last_mode", "") if isinstance(ctx.desktop_driver, NativeDesktopDriver) else "playwright",
        evidence_chain_valid=ctx.collector.verify_chain(),
        screenshot=Path(str(ctx.browser_driver.last_result.get("screenshot_path", ""))).name
        if ctx.warm_session is not None and ctx.browser_driver is not None else "",
        ok=receipt.ok,
    )
    ctx.history.append(f"t{ctx.turns}.{idx}:{s.surface}:{s.action}:{receipt.ok}")
    if not receipt.ok and (ctx.warm_session is not None or isinstance(ctx.desktop_driver, NativeDesktopDriver)):
        ctx.save_cp("error", obs)
        return ran_browser, False, ctx.result("error", error_code=receipt.error_code)
    return ran_browser, bool(receipt.ok), None


def _post_batch_verify(ctx: _SessionCtx, plan: object, obs: Dict[str, object], ran_browser_step: bool, turn_failed: int) -> Optional[LiveSessionResultDTO]:
    from typing import Any
    p: Any = plan
    if ran_browser_step and ctx.browser_driver is not None:
        verify_obs = asyncio.run(ctx.browser_driver.observe_masked("Google Chrome", max_nodes=200))
        if ctx.warm_session is not None:
            while gate := detect_human_gate(verify_obs):
                if not ctx.resume_fn or not ctx.resume_fn(gate):
                    return ctx.result("stopped")
                verify_obs = asyncio.run(ctx.browser_driver.observe_masked("Google Chrome", max_nodes=200))
            if verify_obs.get("ok") is not True:
                raise RuntimeError("Browser verification failed")
        console_errs = verify_obs.get("console_errors", [])
        net_errs = verify_obs.get("network_errors", [])
        c_count = len(console_errs) if isinstance(console_errs, list) else 0
        n_count = len(net_errs) if isinstance(net_errs, list) else 0
        _emit(ctx.on_event, "verified", turn=ctx.turns, console_errors=c_count, network_errors=n_count)
        ctx.history.append(f"verify.t{ctx.turns}:console={c_count},net={n_count}")
    if ctx.native_desktop is not None and p.done and p.steps and ctx.mode == "drive" and not turn_failed:
        _emit(ctx.on_event, "planned", turn=ctx.turns, stage="desktopVerifying")
        detail = ctx.native_desktop.last_detail
        checked = asyncio.run(ctx.native_desktop.observe_masked("DesktopApp", max_nodes=48))
        if checked.get("ok") and detail:
            ctx.native_desktop.last_detail = detail
        if checked.get("ok") is not True or checked.get("needs_permission"):
            return ctx.result("error", failed_delta=1)
        chain_ok = ctx.collector.verify_chain()
        if not chain_ok:
            return ctx.result("error", failed_delta=1)
        checked_els = checked.get("elements")
        _emit(ctx.on_event, "verified", turn=ctx.turns, elements=len(checked_els) if isinstance(checked_els, list) else 0, evidence_chain_valid=chain_ok)
    if p.done and turn_failed == 0:
        ctx.turn_verify_ns = time.perf_counter_ns()
        commit_ns = time.perf_counter_ns()
        clocks = build_turn_clocks(
            run_seq=ctx.turns,
            turn_id=f"{ctx.run_id}-t{ctx.turns}",
            provider_start_ns=ctx.turn_provider_start_ns,
            token_ns=ctx.turn_token_ns,
            plan_ns=ctx.turn_plan_ns,
            action_ns=ctx.turn_action_ns,
            verify_ns=ctx.turn_verify_ns,
            evidence_commit_ns=commit_ns,
        )
        ctx.save_cp("done", obs)
        _emit(
            ctx.on_event, "done", turns=ctx.turns, passed_steps=ctx.passed_steps,
            failed_steps=ctx.failed_steps, ai_calls=ctx.ai_calls,
            total_ms=round((time.perf_counter() - ctx.session_t0) * 1000.0, 2),
            turn_clocks=asdict(clocks),
        )
        return ctx.result("done")
    if p.done and turn_failed > 0:
        ctx.history.append(f"override:done->continue(failed={turn_failed})")
    return None


def _init_session_ctx(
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
    pause_event: Optional[threading.Event],
    redirect_goal_fn: Optional[RedirectGoalFn],
) -> _SessionCtx:
    if warm_session is not None:
        if warm_session.collector is None or warm_session.driver is not browser_driver:
            raise ValueError("An open matching browser session is required")
        collector = warm_session.collector
    else:
        collector = CuEvidenceCollector(output_dir=evidence_dir, session_id="cu-live")
    effective_goal = _prepare_effective_goal(goal, testcase_path, warm_session)
    surface_sel = select_execution_surface(
        effective_goal,
        has_dom=browser_driver is not None,
        has_desktop_ax=desktop_driver is not None,
        sidecar_available=desktop_driver is not None,
    )
    _emit(on_event, "session_start", surface=surface_sel.surface, backend=backend, mode=mode)
    native_desktop: Optional[NativeDesktopDriver] = (
        desktop_driver
        if browser_driver is None and isinstance(desktop_driver, NativeDesktopDriver) and host_response is None
        else None
    )
    return _SessionCtx(
        goal=goal, effective_goal=effective_goal, mode=mode, backend=backend,
        testcase_path=testcase_path, max_turns=max_turns, browser_driver=browser_driver,
        desktop_driver=desktop_driver, native_desktop=native_desktop, killswitch=killswitch,
        collector=collector, surface=surface_sel.surface, allowed_apps=allowed_apps, deny_apps=deny_apps,
        planner_runner=planner_runner, host_response=host_response, confirm_comment_fn=confirm_comment_fn,
        on_event=on_event, screenshot_every_step=screenshot_every_step, warm_session=warm_session,
        resume_fn=resume_fn, prefer_planner=prefer_planner, pause_event=pause_event,
        redirect_goal_fn=redirect_goal_fn,
    )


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
    pause_event: Optional[threading.Event] = None,
    redirect_goal_fn: Optional[RedirectGoalFn] = None,
) -> LiveSessionResultDTO:
    ctx = _init_session_ctx(
        goal=goal, mode=mode, backend=backend, testcase_path=testcase_path, max_turns=max_turns,
        browser_driver=browser_driver, desktop_driver=desktop_driver, killswitch=killswitch,
        evidence_dir=evidence_dir, allowed_apps=allowed_apps, deny_apps=deny_apps,
        planner_runner=planner_runner, host_response=host_response, confirm_comment_fn=confirm_comment_fn,
        on_event=on_event, screenshot_every_step=screenshot_every_step, warm_session=warm_session,
        resume_fn=resume_fn, prefer_planner=prefer_planner, pause_event=pause_event,
        redirect_goal_fn=redirect_goal_fn,
    )
    try:
        while ctx.turns < ctx.max_t:
            guard = _check_turn_guards(ctx)
            if guard is not None:
                return guard
            obs, planner_obs, obs_err = _observe_turn(ctx)
            if obs_err is not None or obs is None or planner_obs is None:
                return obs_err or ctx.result("error", failed_delta=1)
            gate = detect_human_gate(obs)
            if obs.get("status") == "needs_human" or gate is not None:
                reason = "accessibility_permission_required" if obs.get("needs_permission") == "accessibility" else (gate or "challenge")
                if ctx.resume_fn is not None:
                    if not ctx.resume_fn(reason) and ctx.killswitch.check_state() is None:
                        ctx.killswitch.trip("Human takeover canceled")
                    continue
                _emit(ctx.on_event, "needs_human", reason=reason, turns=ctx.turns)
                return ctx.result("needs_human")
            from typing import Any
            p_any: Any = _plan_turn(ctx, planner_obs)
            if p_any.needs_human_reason:
                if ctx.resume_fn and p_any.needs_human_reason.lower() in ("login", "2fa", "captcha", "challenge"):
                    if ctx.resume_fn(p_any.needs_human_reason.lower()):
                        continue
                    return ctx.result("stopped")
                _emit(ctx.on_event, "needs_human", reason=p_any.needs_human_reason, turns=ctx.turns)
                return ctx.result("needs_human")
            p_any, status, desk_err = _validate_desktop_plan(ctx, p_any, obs)
            if status == "retry":
                continue
            if desk_err is not None:
                return desk_err
            ran_browser_step, turn_failed = False, 0
            planned_targets = (
                dict(ctx.native_desktop._bound_targets)
                if ctx.native_desktop is not None
                else None
            )
            for idx, step in enumerate(p_any.steps):
                ran_b, ok, step_ret = _execute_turn_step(ctx, step, obs, idx, len(p_any.steps))
                ran_browser_step = ran_browser_step or ran_b
                turn_failed += int(not ok)
                if step_ret is not None:
                    return step_ret
                invalidation = _check_sequence_postcondition(
                    ctx,
                    obs,
                    idx,
                    len(p_any.steps),
                    remaining_steps=p_any.steps[idx + 1 :],
                    planned_targets=planned_targets,
                )
                if invalidation is not None:
                    if invalidation.startswith("killswitch:"):
                        ks_code = invalidation.split(":", 1)[1] or "CU_E007_KILLSWITCH_TRIPPED"
                        ctx.save_cp("stopped", obs)
                        _emit(ctx.on_event, "stopped", reason=ks_code, turns=ctx.turns)
                        return ctx.result("stopped", error_code=ks_code)  # type: ignore[arg-type]
                    _emit(ctx.on_event, "sequence_invalidated", turn=ctx.turns, after_step=idx + 1, reason=invalidation)
                    ctx.history.append(f"sequence_invalidated:{invalidation}")
                    p_any = replace(p_any, done=False)
                    break
            done_res = _post_batch_verify(ctx, p_any, obs, ran_browser_step, turn_failed)
            if done_res is not None:
                return done_res
        ctx.save_cp("max_turns")
        _emit(ctx.on_event, "max_turns", turns=ctx.turns, passed_steps=ctx.passed_steps, failed_steps=ctx.failed_steps)
        return ctx.result("max_turns")
    finally:
        if isinstance(desktop_driver, NativeDesktopDriver):
            desktop_driver.clear_overlay()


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
    pause_event: Optional[threading.Event] = None,
    redirect_goal_fn: Optional[RedirectGoalFn] = None,
    runtime_binding: Optional[object] = None,
    allow_nested_agent: bool = False,
) -> LiveSessionResultDTO:
    """Execute a bounded, policy-guarded autonomous QA session across Web and Desktop."""
    if allow_nested_agent:
        raise ValueError("nested_agent_invocation_forbidden")
    if runtime_binding is not None:
        from tools.computer_use.contracts import HubTurnBinding
        if not isinstance(runtime_binding, HubTurnBinding) or not runtime_binding.run_id.strip():
            raise ValueError("Invalid HubTurnBinding for run_autonomous_qa_session")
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
        pause_event=pause_event,
        redirect_goal_fn=redirect_goal_fn,
    )
