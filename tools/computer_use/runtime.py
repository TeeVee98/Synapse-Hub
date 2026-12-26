# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Shared thin composition runtime for Studio, CLI, MCP, and opted-in /solo CU turns."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import threading
import time
from typing import TYPE_CHECKING, Callable, Dict, Optional, Tuple, Union

if TYPE_CHECKING:
    from tools.computer_use.drivers.freefall_ws_driver import FreefallWsSidecarDriver
    from tools.computer_use.drivers.native_desktop_driver import NativeDesktopDriver

from tools.computer_use.contracts import (
    CuMode,
    HubEffectProof,
    HubTurnBinding,
    RuntimeBinding,
)
from tools.computer_use.evidence_collector import CuEvidenceCollector
from tools.computer_use.killswitch import CuKillSwitch
from tools.computer_use.policy_guard import evaluate_cu_policy
from tools.computer_use.surface_router import ESCALATION_LADDER, select_execution_surface

ALLOWED_RUNTIME_ENTRIES = frozenset({"studio", "cli", "mcp", "solo"})
ALLOWED_RUNTIME_SURFACES = frozenset(ESCALATION_LADDER)
_READ_ONLY_ACTIONS = frozenset({"observe", "status", "doctor", "list_apps", "screenshot"})

DriverFn = Callable[[HubTurnBinding, str], Dict[str, object]]
VerifyFn = Callable[[Dict[str, object]], Tuple[bool, Optional[float], Optional[float]]]


def _validate_non_empty(value: object, field: str) -> str:
    text = str(value).strip() if isinstance(value, str) else ""
    if not text:
        raise ValueError(f"Missing required runtime field: {field}")
    return text


def bind_runtime_request(
    binding: HubTurnBinding,
    *,
    enabled: bool = False,
    mode: CuMode = "read-only",
    grant_owner: str = "",
    grant_project: str = "",
    candidate_count: int = 1,
) -> RuntimeBinding:
    """Validate owner, scope, surface, and grant boundaries before launching any driver."""
    run_id = _validate_non_empty(binding.run_id, "run_id")
    owner_id = _validate_non_empty(binding.owner_id, "owner_id")
    project_id = _validate_non_empty(binding.project_id, "project_id")
    entry = _validate_non_empty(binding.entry, "entry")
    if entry not in ALLOWED_RUNTIME_ENTRIES:
        raise ValueError(f"Unsupported runtime entry: {entry}")
    surface = _validate_non_empty(binding.surface, "surface")
    if surface not in ALLOWED_RUNTIME_SURFACES:
        raise ValueError(f"Unsupported execution surface: {surface}")
    if isinstance(binding.epoch, bool) or not isinstance(binding.epoch, int) or binding.epoch < 0:
        raise ValueError("epoch must be a non-negative integer")

    effective_enabled = bool(enabled)
    effective_mode: CuMode = mode if effective_enabled else "read-only"
    if effective_enabled:
        _validate_non_empty(binding.grant_id, "grant_id")
        if grant_owner != owner_id or grant_project != project_id:
            raise ValueError("Grant scope mismatch: copied or cross-owner grant rejected")
        if isinstance(candidate_count, bool) or not isinstance(candidate_count, int) or candidate_count != 1:
            raise ValueError(f"Ambiguous or missing target candidate_count={candidate_count}")

    return RuntimeBinding(
        run_id=run_id,
        epoch=binding.epoch,
        surface=binding.surface,
        entry=entry,
        owner_id=owner_id,
        project_id=project_id,
        enabled=effective_enabled,
        mode=effective_mode,
    )


def _record_proof(
    collector: Optional[CuEvidenceCollector],
    binding: HubTurnBinding,
    *,
    action: str,
    target_text: str,
    mode: CuMode,
    ok: bool,
    latency_ms: float,
) -> None:
    if collector is None:
        return
    collector.record_action(
        action_id=f"{binding.run_id}:{binding.epoch}:{action}",
        action=action,
        selector=target_text,
        value="",
        mode=mode,
        surface=binding.surface,
        ok=ok,
        latency_ms=latency_ms,
    )


def execute_bound_turn(
    binding: HubTurnBinding,
    goal: str,
    *,
    enabled: bool = False,
    mode: CuMode = "read-only",
    action: str = "observe",
    target_text: str = "",
    candidate_count: int = 1,
    grant_owner: str = "",
    grant_project: str = "",
    killswitch: Optional[CuKillSwitch] = None,
    collector: Optional[CuEvidenceCollector] = None,
    driver_fn: Optional[DriverFn] = None,
    verify_fn: Optional[VerifyFn] = None,
    evidence_dir: Optional[Path] = None,
    app_name: Optional[str] = None,
    allowed_apps: Tuple[str, ...] = (),
    deny_apps: Tuple[str, ...] = (),
) -> HubEffectProof:
    """Validate scope, enforce policy and kill-switch, run one driver, and verify effect independently."""
    started = time.monotonic()
    bound = bind_runtime_request(
        binding,
        enabled=enabled,
        mode=mode,
        grant_owner=grant_owner,
        grant_project=grant_project,
        candidate_count=candidate_count,
    )
    active_collector = collector
    if active_collector is None and evidence_dir is not None:
        active_collector = CuEvidenceCollector(output_dir=evidence_dir, session_id=bound.run_id)

    clean_action = (action or "observe").strip().lower()
    if not bound.enabled:
        _record_proof(active_collector, binding, action=clean_action, target_text=target_text, mode=bound.mode, ok=False, latency_ms=0.0)
        return HubEffectProof(run_id=bound.run_id, target_id="", status="disabled", verified=False)

    if killswitch is not None and killswitch.check_state() is not None:
        _record_proof(active_collector, binding, action=clean_action, target_text=target_text, mode=bound.mode, ok=False, latency_ms=0.0)
        return HubEffectProof(run_id=bound.run_id, target_id="", status="stopped", verified=False)

    effective_app = binding.project_id if app_name is None else app_name
    decision = evaluate_cu_policy(
        clean_action,
        target_text,
        target_text,
        mode=bound.mode,
        app_name=effective_app,
        allowed_apps=allowed_apps,
        deny_apps=deny_apps,
    )
    if not decision.allowed:
        _record_proof(active_collector, binding, action=clean_action, target_text=target_text, mode=bound.mode, ok=False, latency_ms=0.0)
        return HubEffectProof(run_id=bound.run_id, target_id="", status="policy_blocked", verified=False)

    mutating = clean_action not in _READ_ONLY_ACTIONS
    if mutating and not binding.observation_id.strip():
        _record_proof(active_collector, binding, action=clean_action, target_text=target_text, mode=bound.mode, ok=False, latency_ms=0.0)
        return HubEffectProof(run_id=bound.run_id, target_id="", status="missing_observation", verified=False)

    _ = select_execution_surface(
        goal,
        has_dom=(bound.surface == "playwright"),
        has_desktop_ax=(bound.surface == "desktop_ax"),
        sidecar_available=(bound.surface == "visual_som"),
    )
    if driver_fn is None:
        return HubEffectProof(run_id=bound.run_id, target_id="", status="no_driver", verified=False)

    result = driver_fn(binding, goal)
    elapsed_ms = round((time.monotonic() - started) * 1000.0, 3)
    target_id = str(result.get("target_id") or "")
    if verify_fn is None:
        _record_proof(active_collector, binding, action=clean_action, target_text=target_text, mode=bound.mode, ok=False, latency_ms=elapsed_ms)
        return HubEffectProof(run_id=bound.run_id, target_id=target_id, status="unverified_effect", verified=False)

    verified, first_effect_ms, completion_ms = verify_fn(result)
    status = "verified" if verified else "effect_failed"
    _record_proof(active_collector, binding, action=clean_action, target_text=target_text, mode=bound.mode, ok=bool(verified), latency_ms=elapsed_ms)
    return HubEffectProof(
        run_id=bound.run_id,
        target_id=target_id,
        status=status,
        verified=bool(verified),
        first_effect_ms=first_effect_ms,
        completion_ms=completion_ms,
    )


@dataclass(frozen=True)
class ScopedLease:
    """Immutable session lease bound to owner, workspace, host, window, grant, and epoch."""

    owner: str
    workspace: str
    host: str
    window_id: str
    grant_digest: str
    epoch: int
    expires_at: float
    healthy: bool = True
    uncertain_write: bool = False


class ScopedLeaseRegistry:
    """Thread-safe lease registry preventing cross-owner reuse and uncertain write retries."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._leases: Dict[str, ScopedLease] = {}

    def acquire(self, key: str, lease: ScopedLease, *, now: Optional[float] = None) -> bool:
        ts = time.monotonic() if now is None else float(now)
        if not key or not lease.owner or not lease.workspace or not lease.grant_digest or lease.expires_at <= ts:
            return False
        with self._lock:
            existing = self._leases.get(key)
            if existing is not None and existing.expires_at > ts:
                if existing.uncertain_write or existing.owner != lease.owner:
                    return False
            self._leases[key] = lease
            return True

    def validate_reuse(
        self,
        key: str,
        *,
        owner: str,
        workspace: str,
        host: str,
        window_id: str,
        grant_digest: str,
        min_epoch: int,
        now: Optional[float] = None,
    ) -> bool:
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            lease = self._leases.get(key)
            if lease is None or not lease.healthy or lease.uncertain_write:
                return False
            if lease.expires_at <= ts:
                return False
            return (
                lease.owner == owner
                and lease.workspace == workspace
                and lease.host == host
                and lease.window_id == window_id
                and lease.grant_digest == grant_digest
                and lease.epoch >= int(min_epoch)
            )

    def mark_uncertain_write(self, key: str) -> None:
        with self._lock:
            lease = self._leases.get(key)
            if lease is not None:
                self._leases[key] = replace(lease, uncertain_write=True, healthy=False)

    def revoke(self, key: str, *, owner: str) -> bool:
        with self._lock:
            lease = self._leases.get(key)
            if lease is None or lease.owner != owner:
                return False
            del self._leases[key]
            return True


@dataclass(frozen=True)
class VerifiedRun:
    """Immutable summary of a bounded operator run routed through the shared runtime."""

    run_id: str
    status: str
    effects: int
    verified: bool = False


def run_operator_via_runtime(
    binding: HubTurnBinding,
    *,
    goal: str,
    enabled: bool = False,
    mode: CuMode = "read-only",
    grant_owner: str = "",
    grant_project: str = "",
    operator_fn: Optional[Callable[[], object]] = None,
    postcondition_verified: bool = False,
) -> VerifiedRun:
    """Gate operator execution on shared binding checks and require independent postconditions."""
    _ = goal
    bound = bind_runtime_request(
        binding,
        enabled=enabled,
        mode=mode,
        grant_owner=grant_owner,
        grant_project=grant_project,
    )
    if not bound.enabled:
        return VerifiedRun(run_id=bound.run_id, status="disabled", effects=0, verified=False)
    if operator_fn is None:
        return VerifiedRun(run_id=bound.run_id, status="no_operator", effects=0, verified=False)
    outcome = operator_fn()
    raw_status = str(getattr(outcome, "status", "error") or "error")
    passed = int(getattr(outcome, "passed_steps", 0) or 0)
    if raw_status == "stopped":
        return VerifiedRun(run_id=bound.run_id, status="stopped", effects=passed, verified=False)
    if not postcondition_verified:
        return VerifiedRun(run_id=bound.run_id, status="needs_observation", effects=passed, verified=False)
    return VerifiedRun(run_id=bound.run_id, status="verified", effects=passed, verified=True)


@dataclass(frozen=True)
class CliRun:
    """Immutable CLI invocation summary referencing the shared runtime surface."""

    run_id: str
    exit_code: int
    surface: str = ""


def resolve_desktop_driver_for_cli(
    *,
    app_name: str,
    ws_url: str = "ws://127.0.0.1:8765/v1/session",
    surface: str = "native",
    timeout_s: float = 2.0,
) -> Tuple[Optional[Union[FreefallWsSidecarDriver, NativeDesktopDriver]], str]:
    """Select NativeDesktopDriver by default; choose Freefall sidecar only on explicit opt-in."""
    clean_surface = (surface or "native").strip().lower()
    if clean_surface not in ("native", "freefall"):
        raise ValueError(f"Unsupported desktop CLI surface: {surface!r}")
    if clean_surface == "freefall":
        from tools.computer_use.drivers.freefall_ws_driver import FreefallWsSidecarDriver
        return FreefallWsSidecarDriver(ws_url=ws_url, timeout_s=timeout_s), "freefall_sidecar"
    from tools.computer_use.drivers.native_desktop_driver import NativeDesktopDriver
    drv = NativeDesktopDriver(active_app=app_name or "")
    label = drv.select_transport_label(has_native_helper=False, use_freefall_sidecar=False)
    return drv, label


@dataclass(frozen=True)
class CostTrace:
    """Immutable latency and provider-call trace emitted by the shared runtime."""

    entry: str
    provider_calls: int
    elapsed_ms: float
    cache_hit: bool = False


def memoize_scoped_context(
    cache: Dict[str, Tuple[str, Dict[str, object]]],
    *,
    scope_hash: str,
    obs_digest: str,
    build_fn: Callable[[], Dict[str, object]],
    max_entries: int = 32,
) -> Tuple[Dict[str, object], bool]:
    """Reuse serialized observation context strictly inside matching scope_hash and obs_digest."""
    clean_scope = (scope_hash or "").strip()
    clean_digest = (obs_digest or "").strip()
    if not clean_scope or not clean_digest:
        return build_fn(), False
    cached = cache.get(clean_scope)
    if cached is not None and cached[0] == clean_digest:
        return cached[1], True
    built = build_fn()
    if len(cache) >= max(1, int(max_entries)) and clean_scope not in cache:
        first_key = next(iter(cache))
        del cache[first_key]
    cache[clean_scope] = (clean_digest, built)
    return built, False
