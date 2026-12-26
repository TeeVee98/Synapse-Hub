# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Typed contracts, DTOs, literals, and Protocols for Synapse Computer Use Engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Literal, Optional, Protocol, Tuple

CuMode = Literal["read-only", "dry-run", "background", "drive"]
PlannerBackend = Literal["host_mcp", "agy_cli", "codex_cli", "claude_cli", "gemini_cli", "ollama_local"]
ProviderAuthState = Literal["signed_in", "login_required", "unknown"]
ProviderQuotaState = Literal["ok", "rate_limited", "quota_exhausted", "unknown"]
ExecutionSurface = Literal[
    "instant",
    "cli_api",
    "playwright",
    "appium",
    "desktop_ax",
    "visual_som",
    "coordinate",
]
CuErrorCode = Literal[
    "CU_E001_SIDECAR_UNAVAILABLE",
    "CU_E002_OWNER_PROOF_FAILED",
    "CU_E003_PERMISSION_DENIED",
    "CU_E004_PASSWORD_MASK_HOLD",
    "CU_E005_POLICY_BLOCKED",
    "CU_E006_PROMPT_INJECTION_DETECTED",
    "CU_E007_KILLSWITCH_TRIPPED",
    "CU_E008_HUMAN_TAKEOVER",
    "CU_E009_STALE_TARGET",
    "CU_E010_ASSERTION_MUTATION_FORBIDDEN",
]
HealTier = Literal["dom_aom", "desktop_ax", "visual_dhash", "vlm_grounder", "none"]
LiveSessionStatus = Literal["done", "needs_human", "stopped", "max_turns", "error"]
SidecarOsName = Literal["macos", "windows", "linux"]
DisplayServer = Literal["quartz", "wgc", "x11", "wayland"]


@dataclass(frozen=True)
class CuSidecarCapabilitiesDTO:
    """Negotiated runtime security and interaction capabilities of a sidecar."""

    os_name: SidecarOsName
    display_server: DisplayServer
    supports_private_app: bool
    supports_background_ax: bool
    supports_password_mask: bool
    supports_killswitch: bool
    supports_draw: bool


@dataclass(frozen=True)
class CuPolicyDecisionDTO:
    """Outcome of evaluating an action against fail-closed Computer Use policy."""

    allowed: bool
    requires_confirmation: bool
    effective_mode: CuMode
    reason: str
    error_code: Optional[CuErrorCode] = None


@dataclass(frozen=True)
class CuRouteDecisionDTO:
    """Result of zero-token bilingual VI/EN instant command classification."""

    matched_instant: bool
    canonical_action: str
    target_surface: ExecutionSurface
    latency_ms: float
    confidence: float
    arguments: Tuple[Tuple[str, str], ...] = ()


@dataclass(frozen=True)
class CuSurfaceSelectionDTO:
    """Selected deterministic-first execution surface and escalation order."""

    surface: ExecutionSurface
    escalation_path: Tuple[ExecutionSurface, ...]
    requires_sidecar: bool
    rationale: str


@dataclass(frozen=True)
class CuTranscriptDTO:
    """Speech-to-text transcription output with tail-latency telemetry."""

    text: str
    language: str
    backend: str
    tail_latency_ms: float
    used_early_transcript: bool


@dataclass(frozen=True)
class CuHealProposalDTO:
    """Locator-only healing proposal locked against assertion mutations."""

    original_locator: str
    proposed_locator: Optional[str]
    tier_used: HealTier
    confidence: float
    cache_hit: bool
    requires_human_review: bool
    error_code: Optional[CuErrorCode] = None


@dataclass(frozen=True)
class CuActionReceiptDTO:
    """Immutable execution receipt bound to hash-chained redacted evidence."""

    action_id: str
    ok: bool
    mode: CuMode
    surface: ExecutionSurface
    latency_ms: float
    evidence_sha256: str
    redacted_summary: str
    error_code: Optional[CuErrorCode] = None


@dataclass(frozen=True)
class LiveActionStepDTO:
    """Single planned action targeting either Web or Desktop surface."""

    surface: ExecutionSurface
    action: str
    target: str
    value: str = ""
    requires_confirmation: bool = False


@dataclass(frozen=True)
class LiveTurnPlanDTO:
    """Bounded batch of actions emitted by a planner turn."""

    steps: Tuple[LiveActionStepDTO, ...]
    done: bool
    summary: str
    needs_human_reason: Optional[str] = None


@dataclass(frozen=True)
class TestCaseStepDTO:
    """Normalized test-case execution step parsed from Markdown or Excel."""

    tc_id: str
    step_no: int
    action: str
    test_data: str
    expected_result: str


@dataclass(frozen=True)
class LiveSessionResultDTO:
    """Summary output of an autonomous live QA operator session."""

    status: LiveSessionStatus
    turns: int
    passed_steps: int
    failed_steps: int
    evidence_dir: str
    bug_draft: Optional[str] = None
    error_code: Optional[CuErrorCode] = None


@dataclass(frozen=True)
class ProviderHealthDTO:
    """Safe, non-secret readiness metadata for a local AI provider CLI."""

    provider_id: str
    installed: bool
    authenticated: ProviderAuthState
    available: bool
    quota_status: ProviderQuotaState
    supports_vision: bool
    supports_streaming: bool
    supports_persistent_session: bool
    cli_path: Optional[str] = None
    detail: str = ""


@dataclass(frozen=True)
class SessionTelemetryDTO:
    """Per-session latency and token telemetry for benchmarks and UI metrics."""

    observe_ms: float
    ttfa_ms: float
    plan_ms: float
    act_ms: float
    verify_ms: float
    total_ms: float
    turns: int
    ai_calls: int
    tokens_in: int
    tokens_out: int
    self_healed_count: int
    execution_mode: str
    provider_invoked: bool = False
    outcome: str = "PASS"
    first_effect_ns: Optional[int] = None
    verified_ns: Optional[int] = None
    stage_timestamps_ns: Tuple[Tuple[str, int], ...] = ()


@dataclass(frozen=True)
class SessionCheckpointDTO:
    """Persisted checkpoint verifying window state before resume."""

    run_id: str
    goal: str
    backend: str
    completed_steps: Tuple[str, ...]
    active_app: str
    hwnd: int
    pid: int
    obs_hash: str
    status: str


@dataclass(frozen=True)
class HubTurnBinding:
    """Immutable owner and scope binding passed through all shared Hub CU entries."""

    run_id: str
    entry: str
    owner_id: str
    project_id: str
    surface: ExecutionSurface
    epoch: int
    observation_id: str
    grant_id: str


@dataclass(frozen=True)
class HubEffectProof:
    """Verified outcome proof emitted by the shared runtime for one bound turn."""

    run_id: str
    target_id: str
    status: str
    verified: bool
    first_effect_ms: Optional[float] = None
    completion_ms: Optional[float] = None


@dataclass(frozen=True)
class RuntimeBinding:
    """Validated runtime authorization envelope defaulting to disabled read-only mode."""

    run_id: str
    epoch: int
    surface: ExecutionSurface
    entry: str
    owner_id: str
    project_id: str
    enabled: bool = False
    mode: CuMode = "read-only"


class ObservationProvider(Protocol):
    """Provides privacy-masked accessibility/DOM observations."""

    async def observe_masked(
        self,
        app_name: str,
        *,
        max_nodes: int = 1500,
    ) -> Dict[str, object]: ...


class ActionDriver(Protocol):
    """Dispatches Computer Use actions under explicit mode and kill-switch bounds."""

    def capabilities(self) -> CuSidecarCapabilitiesDTO: ...

    async def dispatch(
        self,
        action: str,
        target: str,
        *,
        mode: CuMode,
    ) -> CuActionReceiptDTO: ...

    async def emergency_stop(self) -> None: ...


class SpeechToTextProvider(Protocol):
    """Pluggable STT backend honoring explicit Vietnamese language hints."""

    async def transcribe(
        self,
        pcm16: bytes,
        sample_rate: int,
        *,
        language: str = "vi",
        initial_prompt: str = "",
    ) -> CuTranscriptDTO: ...
