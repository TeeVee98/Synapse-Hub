# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""Decision records, timing clocks, effect checks, and observation deltas for live_operator."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Dict, Mapping, Optional, Tuple

from tools.computer_use.grounding.visual_healer_bridge import SafeCrop, is_safe_crop_valid
from tools.computer_use.policy_guard import resolve_negotiated_actions

_SUPPORTED_DESKTOP_ACTIONS = frozenset({
    "open_app", "focus_app", "observe", "list_apps", "type", "fill",
    "press", "shortcut", "scroll", "click", "double_click", "right_click",
    "mouse_click", "mouse_drag", "draw_strokes", "draw", "wait", "screenshot",
    "open_url", "clear_overlay",
})
_SENSITIVE_OBS_KEYS = frozenset({"password", "passwd", "secret", "token", "api_key", "otp", "cvv", "pin"})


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
