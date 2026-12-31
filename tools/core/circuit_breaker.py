#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Synapse Hub — In-Flight Token Circuit Breaker & Model Cascade Engine
-------------------------------------------------------------------
Prevents runaway token spend, recursive agent loops, and cascading HTTP 429
rate limit lockouts across multi-agent executions.

Capabilities:
  1. Streaming Token Budget Sentinel:
     - Enforces hard task-level and session-level token spend boundaries.
  2. Rate Limit & 429 Interceptor:
     - Automatically monitors HTTP 429 quota exhaustion events.
  3. Dynamic Fallback Model Cascade:
     - Cascades seamlessly across model tiers upon quota trip:
       Tier 1 (Claude 3.7 Sonnet / Gemini Pro) -> Tier 2 (Gemini Flash) -> Local SLM.
  4. Automatic Half-Open Recovery:
     - Probes downstream provider readiness after cooldown window.
"""
import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:
    pass


import re
import json
import time
import threading
from datetime import datetime, timezone
from enum import Enum
from typing import List, Dict, Any, Optional, Set, Tuple
from contextlib import contextmanager

from tools.core.model_registry import (
    CapabilityTier,
    ModelRegistry,
    ModelSpecDTO,
    ProviderFamily,
)
from tools.core.state_machine import build_state_envelope


class CircuitBreakerState(str, Enum):
    CLOSED = "CLOSED"         # Normal operation, traffic allowed
    OPEN = "OPEN"             # Tripped, traffic blocked
    HALF_OPEN = "HALF_OPEN"   # Probing recovery after cooldown
    FALLBACK = "FALLBACK"     # Tripped primary, running on secondary fallback model


class CircuitBreakerError(Exception):
    """Base exception for circuit breaker faults."""
    pass


class TokenBudgetExceededError(CircuitBreakerError):
    """Raised when token consumption exceeds maximum allowed budget."""
    pass


class RateLimitExceededError(CircuitBreakerError):
    """Raised when HTTP 429 quota exhaustion locks the circuit breaker."""
    pass


DEFAULT_FALLBACK_MODELS = [
    # --- Tier 1: Workhorses (Daily High-Velocity Code & Optimal Cost) ---
    "gemini-flash",         # Google Gemini 3.8 / 2.5 Flash (default ultra-fast, 1M+ ctx)
    "gemini-4-hydrogen",    # Google Gemini 4 Hydrogen (1M ctx, 4-level reasoning workhorse)
    "gemini-4-neon",        # Google Gemini 4 Neon (1M ctx, mid-tier frontier workhorse)
    "claude-sonnet-5.5",    # Anthropic Claude Sonnet 5.5 (SWE-bench leader workhorse)
    "gpt-6.2-sol",          # OpenAI GPT-6.2 Sol (1.05M ctx code review & terminal workhorse)
    "deepseek-v4.1-flash",  # DeepSeek-V4.1-Flash (1M ctx open-weights frontier workhorse)
    # --- Tier 2: Agentic Flagships (Complex Refactoring & Autonomous Solvers) ---
    "claude-fable-5.2",     # Anthropic Claude Fable 5.2 (Elite frontier agentic flagship)
    "gpt-6.2-astra",        # OpenAI GPT-6.2 Astra (Elite autonomous agentic flagship)
    "gemini-4-carbon",      # Google Gemini 4 Carbon (Agentic flagship)
    "gemini-4-argon",       # Google Gemini 4 Argon (Extreme frontier flagship)
    "claude-opus-5.5",      # Anthropic Claude Opus 5.5 (Agentic architecture flagship)
    "claude-3.7-sonnet",    # Anthropic Claude 3.7 Sonnet (Hybrid reasoning)
    "o3-mini",              # OpenAI o3-mini (High-speed STEM reasoning)
    "o1",                   # OpenAI o1 (Flagship deep reasoning)
    "deepseek-r1",          # DeepSeek R1 (Open reasoning benchmark)
]


class TokenCircuitBreaker:
    """Enterprise in-flight token circuit breaker and automated model cascade controller."""

    def __init__(
        self,
        task_token_budget: int = 200_000,
        session_token_budget: int = 1_000_000,
        rate_limit_threshold: int = 2,
        fallback_models: Optional[List[str]] = None,
        cooldown_seconds: float = 30.0,
    ):
        self.task_token_budget = task_token_budget
        self.session_token_budget = session_token_budget
        self.rate_limit_threshold = rate_limit_threshold
        self.fallback_models = list(fallback_models or DEFAULT_FALLBACK_MODELS)
        self.cooldown_seconds = cooldown_seconds

        self.state = CircuitBreakerState.CLOSED
        self.task_tokens = 0
        self.session_tokens = 0
        self.consecutive_429_count = 0
        self.current_model_idx = 0
        self.tripped_timestamp = 0.0
        self.trip_reason = ""
        self._failover_transitions: Dict[str, ModelSpecDTO] = {}
        self._failed_providers: Set[ProviderFamily] = set()
        self._lock = threading.Lock()

    def get_active_model(self) -> str:
        """Returns the currently active model from the fallback cascade."""
        with self._lock:
            if self.current_model_idx < len(self.fallback_models):
                return self.fallback_models[self.current_model_idx]
            return self.fallback_models[-1]

    def can_execute(self) -> Tuple[bool, str]:
        """
        Evaluates whether an execution attempt is authorized.
        Returns: (is_allowed, active_model_or_rejection_reason)
        """
        with self._lock:
            if self.state == CircuitBreakerState.OPEN:
                # Check if cooldown has elapsed to attempt HALF_OPEN probe
                elapsed = time.time() - self.tripped_timestamp
                if elapsed >= self.cooldown_seconds:
                    self.state = CircuitBreakerState.HALF_OPEN
                    return True, self._current_model_unlocked()
                return False, f"Circuit breaker is OPEN ({self.trip_reason}). Cooldown: {int(self.cooldown_seconds - elapsed)}s remaining."

            return True, self._current_model_unlocked()

    def _current_model_unlocked(self) -> str:
        if self.current_model_idx < len(self.fallback_models):
            return self.fallback_models[self.current_model_idx]
        return self.fallback_models[-1]

    def record_tokens(self, count: int, model: Optional[str] = None) -> int:
        """
        Records consumed tokens and enforces budget limits.
        Triggers model fallback cascade or trips to OPEN if budgets are violated.
        """
        if count <= 0:
            return self.task_tokens

        with self._lock:
            if self.state == CircuitBreakerState.OPEN:
                raise CircuitBreakerError(f"Cannot record tokens: Circuit breaker is OPEN ({self.trip_reason})")

            self.task_tokens += count
            self.session_tokens += count

            # Enforce hard session-level budget
            if self.session_tokens > self.session_token_budget:
                self._trip_unlocked(f"Session token budget exceeded: {self.session_tokens} > {self.session_token_budget}")
                raise TokenBudgetExceededError(self.trip_reason)

            # Enforce task-level budget
            if self.task_tokens > self.task_token_budget:
                # Attempt to cascade to fallback model if available
                if self.current_model_idx < len(self.fallback_models) - 1:
                    prev_model = self.fallback_models[self.current_model_idx]
                    self.current_model_idx += 1
                    new_model = self.fallback_models[self.current_model_idx]
                    self.state = CircuitBreakerState.FALLBACK
                    # Grant additional headroom for fallback model
                    self.task_token_budget += count
                    return self.task_tokens
                else:
                    self._trip_unlocked(f"Task token budget exhausted: {self.task_tokens} > {self.task_token_budget} with no remaining fallback models")
                    raise TokenBudgetExceededError(self.trip_reason)

            if self.state == CircuitBreakerState.HALF_OPEN:
                self.state = CircuitBreakerState.CLOSED

            return self.task_tokens

    def record_http_status(self, status_code: int, error_message: str = "") -> Optional[str]:
        """
        Records HTTP response status code. If HTTP 429 (rate limit) is encountered,
        triggers automated model cascade or trips breaker.
        Returns the active fallback model name if cascade occurred, or None.
        """
        with self._lock:
            if status_code == 429:
                if self.state == CircuitBreakerState.HALF_OPEN:
                    self._trip_unlocked(f"Probe request failed in HALF_OPEN with HTTP 429: {error_message}")
                    raise RateLimitExceededError(self.trip_reason)

                self.consecutive_429_count += 1
                if self.consecutive_429_count >= self.rate_limit_threshold:
                    if self.current_model_idx < len(self.fallback_models) - 1:
                        self.current_model_idx += 1
                        self.consecutive_429_count = 0
                        self.state = CircuitBreakerState.FALLBACK
                        return self._current_model_unlocked()
                    else:
                        self._trip_unlocked(f"Rate limit (HTTP 429) threshold exceeded ({self.consecutive_429_count}): {error_message}")
                        raise RateLimitExceededError(self.trip_reason)
            elif 200 <= status_code < 300:
                self.consecutive_429_count = 0
                if self.state == CircuitBreakerState.HALF_OPEN:
                    self.state = CircuitBreakerState.CLOSED
            elif status_code >= 500 and self.state == CircuitBreakerState.HALF_OPEN:
                self._trip_unlocked(f"Probe request failed in HALF_OPEN with HTTP {status_code}: {error_message}")
                raise RateLimitExceededError(self.trip_reason)

            return None

    def trip(self, reason: str) -> None:
        """Manually forces the circuit breaker into OPEN state."""
        with self._lock:
            self._trip_unlocked(reason)

    def _trip_unlocked(self, reason: str) -> None:
        self.state = CircuitBreakerState.OPEN
        self.tripped_timestamp = time.time()
        self.trip_reason = reason

    def reset(self) -> None:
        """Resets all token counters, error state, and restores CLOSED state."""
        with self._lock:
            self.state = CircuitBreakerState.CLOSED
            self.task_tokens = 0
            self.session_tokens = 0
            self.consecutive_429_count = 0
            self.current_model_idx = 0
            self.tripped_timestamp = 0.0
            self.trip_reason = ""
            self._failover_transitions = {}
            self._failed_providers = set()

    def route_failover_candidate(
        self,
        failed_model_id: str,
        required_tier: CapabilityTier,
        status_code: int = 429,
        excluded_providers: Tuple[ProviderFamily, ...] = (),
    ) -> ModelSpecDTO:
        """Selects a tier-preserving cross-provider fallback idempotently under lock (CAS on failed_model_id)."""
        with self._lock:
            cached = self._failover_transitions.get(failed_model_id)
            if cached is not None:
                return cached
            combined_excluded = tuple(self._failed_providers | set(excluded_providers))
            candidates = resolve_tier_preserving_failover(
                failed_model_id=failed_model_id,
                required_tier=required_tier,
                excluded_providers=combined_excluded,
            )
            if not candidates:
                self._trip_unlocked(
                    f"Cross-provider failover exhausted on HTTP {status_code} for {failed_model_id}"
                )
                raise RateLimitExceededError(self.trip_reason)
            chosen = next(iter(candidates))
            failed_spec = ModelRegistry().get_model(failed_model_id)
            if failed_spec is not None:
                self._failed_providers = self._failed_providers | {failed_spec.provider}
            self._failover_transitions[failed_model_id] = chosen
            self.state = CircuitBreakerState.FALLBACK
            return chosen

    def get_status(self) -> Dict[str, Any]:
        """Returns structured circuit breaker status."""
        with self._lock:
            return {
                "state": self.state.value,
                "active_model": self._current_model_unlocked(),
                "active_model_index": self.current_model_idx,
                "task_tokens": self.task_tokens,
                "task_token_budget": self.task_token_budget,
                "session_tokens": self.session_tokens,
                "session_token_budget": self.session_token_budget,
                "consecutive_429_count": self.consecutive_429_count,
                "trip_reason": self.trip_reason,
                "tripped_timestamp": self.tripped_timestamp,
            }

    @contextmanager
    def protect_execution(self, estimated_tokens: int = 0) -> Any:
        """
        Context manager that gates execution through circuit breaker and records tokens.
        """
        allowed, reason = self.can_execute()
        if not allowed:
            raise CircuitBreakerError(reason)
        failed = False
        try:
            yield self.get_active_model()
        except Exception:
            failed = True
            raise
        finally:
            if not failed and estimated_tokens > 0:
                self.record_tokens(estimated_tokens)


# Global singleton instance for runtime interception
GLOBAL_CIRCUIT_BREAKER = TokenCircuitBreaker()


def record_tokens(count: int, model: Optional[str] = None) -> int:
    return GLOBAL_CIRCUIT_BREAKER.record_tokens(count, model=model)


def record_http_status(status_code: int, error_message: str = "") -> Optional[str]:
    return GLOBAL_CIRCUIT_BREAKER.record_http_status(status_code, error_message=error_message)


def can_execute() -> Tuple[bool, str]:
    return GLOBAL_CIRCUIT_BREAKER.can_execute()


def get_active_model() -> str:
    return GLOBAL_CIRCUIT_BREAKER.get_active_model()


def get_circuit_breaker() -> TokenCircuitBreaker:
    return GLOBAL_CIRCUIT_BREAKER


def resolve_tier_preserving_failover(
    failed_model_id: str,
    required_tier: CapabilityTier,
    excluded_providers: Tuple[ProviderFamily, ...] = (),
) -> List[ModelSpecDTO]:
    """Returns ordered cross-provider fallback candidates preserving >= required_tier before graceful step-down."""
    reg = ModelRegistry()
    failed_spec = reg.get_model(failed_model_id)
    blocked = set(excluded_providers)
    if failed_spec is not None:
        blocked = blocked | {failed_spec.provider}
    eligible = [m for m in reg.specs.values() if m.provider not in blocked]
    return sorted(eligible, key=lambda m: (-m.rank, m.input_per_m))


# ---------------------------------------------------------------------------
# Integrated Runaway & Turn-Loop Sentinel (Absorbed from runaway_stopper.py)
# ---------------------------------------------------------------------------

DEFAULT_THRESHOLDS = {
    "max_turns": 30,
    "warn_turns": 20,
    "max_tokens": 150000,
    "warn_tokens": 100000,
    "max_repeated_calls": 3,
    "empty_turn_threshold": 4,
}


class RunawaySentinel:
    """Evaluates agent transcript turns to detect infinite loops and token blowouts."""

    def __init__(self, thresholds: Optional[Dict[str, int]] = None):
        self.thresholds = dict(DEFAULT_THRESHOLDS)
        if thresholds:
            self.thresholds.update(thresholds)

    def evaluate_transcript(self, turns: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Evaluates a list of turn records for budget and loop patterns."""
        turn_count = len(turns)
        total_tokens = sum(t.get("tokens_est", 0) for t in turns)
        flags = []
        verdict = "OK"

        if turn_count >= self.thresholds["max_turns"]:
            flags.append({
                "severity": "CRITICAL",
                "type": "TURN_LIMIT_EXCEEDED",
                "message": f"Turn count ({turn_count}) exceeded maximum threshold ({self.thresholds['max_turns']}).",
            })
            verdict = "STOP"
        elif turn_count >= self.thresholds["warn_turns"]:
            flags.append({
                "severity": "WARNING",
                "type": "TURN_LIMIT_WARNING",
                "message": f"Turn count ({turn_count}) approached warning threshold ({self.thresholds['warn_turns']}).",
            })
            if verdict == "OK":
                verdict = "WARN"

        if total_tokens >= self.thresholds["max_tokens"]:
            flags.append({
                "severity": "CRITICAL",
                "type": "TOKEN_BUDGET_EXCEEDED",
                "message": f"Estimated token usage ({total_tokens:,}) exceeded budget ({self.thresholds['max_tokens']:,}).",
            })
            verdict = "STOP"
        elif total_tokens >= self.thresholds["warn_tokens"]:
            flags.append({
                "severity": "WARNING",
                "type": "TOKEN_BUDGET_WARNING",
                "message": f"Estimated token usage ({total_tokens:,}) reached warning limit ({self.thresholds['warn_tokens']:,}).",
            })
            if verdict == "OK":
                verdict = "WARN"

        recent_commands = [
            (t.get("command") or t.get("tool_name") or t.get("tool") or t.get("name") or "")
            for t in turns
            if (t.get("command") or t.get("tool_name") or t.get("tool") or t.get("name"))
        ]
        if len(recent_commands) >= self.thresholds["max_repeated_calls"]:
            last_cmd = recent_commands[-1]
            repeat_count = 1
            for cmd in reversed(recent_commands[:-1]):
                if cmd == last_cmd and last_cmd:
                    repeat_count += 1
                else:
                    break
            if repeat_count >= self.thresholds["max_repeated_calls"]:
                flags.append({
                    "severity": "CRITICAL",
                    "type": "TOOL_LOOP_DETECTED",
                    "message": f"Command repeated {repeat_count} consecutive times: '{last_cmd[:60]}...'",
                })
                verdict = "STOP"

        empty_turns = 0
        for t in reversed(turns):
            if t.get("output_length", 1) == 0 and not t.get("tool_name"):
                empty_turns += 1
            else:
                break
        if empty_turns >= self.thresholds["empty_turn_threshold"]:
            flags.append({
                "severity": "CRITICAL",
                "type": "EMPTY_TURNS_LOOP",
                "message": f"Detected {empty_turns} consecutive empty turns without progress.",
            })
            verdict = "STOP"

        return {
            "verdict": verdict,
            "turn_count": turn_count,
            "total_tokens_est": total_tokens,
            "flags": flags,
            "is_runaway": verdict == "STOP",
        }


# ---------------------------------------------------------------------------
# Locator Retry & Action Circuit Breaker (Anti-Blind-Loop Sentinel)
# ---------------------------------------------------------------------------

def _utc_now() -> float:
    """Returns current UTC epoch timestamp for cross-process cooldown TTL tracking."""
    return datetime.now(timezone.utc).timestamp()


LOCATOR_BREAKER_TRANSITIONS: Dict[str, Tuple[str, ...]] = {
    CircuitBreakerState.CLOSED.value: (CircuitBreakerState.OPEN.value,),
    CircuitBreakerState.OPEN.value: (CircuitBreakerState.HALF_OPEN.value, CircuitBreakerState.CLOSED.value),
    CircuitBreakerState.HALF_OPEN.value: (CircuitBreakerState.CLOSED.value, CircuitBreakerState.OPEN.value),
}


class LocatorRetryCircuitBreaker:
    """
    Prevents blind infinite locator healing retry loops.
    Trips after max_failures consecutive failures for the same target selector or step,
    using shared CircuitBreakerState (CLOSED -> OPEN -> HALF_OPEN) with cooldown TTL recovery.
    """

    def __init__(
        self,
        max_failures: int = 3,
        state_file: Optional[str] = None,
        cooldown_seconds: float = 300.0,
    ):
        self.max_failures = max_failures
        self.cooldown_seconds = max(0.0, float(cooldown_seconds))
        self.failure_history: Dict[str, int] = {}
        self.tripped_targets: Dict[str, str] = {}
        self.target_states: Dict[str, str] = {}
        self.tripped_timestamps: Dict[str, float] = {}
        self.state_file = state_file or os.path.join(_REPO_ROOT, "reports", "locator_breaker_state.json")
        self._lock = threading.Lock()
        self._load_state()

    def _load_state(self) -> None:
        if not self.state_file or not os.path.isfile(self.state_file):
            return
        try:
            with open(self.state_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                self.failure_history = data.get("failure_history", {})
                self.tripped_targets = data.get("tripped_targets", {})
                self.target_states = data.get("target_states", {})
                self.tripped_timestamps = {
                    k: float(v) for k, v in data.get("tripped_timestamps", {}).items()
                }
                for target in self.tripped_targets:
                    self.target_states.setdefault(target, CircuitBreakerState.OPEN.value)
        except (OSError, json.JSONDecodeError, ValueError, TypeError) as err:
            sys.stderr.write(f"Notice: Could not load circuit breaker state: {err}\n")

    def _save_state(self) -> None:
        if not self.state_file:
            return
        try:
            os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
            with open(self.state_file, "w", encoding="utf-8") as f:
                json.dump({
                    "max_failures": self.max_failures,
                    "cooldown_seconds": self.cooldown_seconds,
                    "failure_history": self.failure_history,
                    "tripped_targets": self.tripped_targets,
                    "target_states": self.target_states,
                    "tripped_timestamps": self.tripped_timestamps,
                }, f, indent=2)
        except OSError as err:
            sys.stderr.write(f"Notice: Could not save circuit breaker state: {err}\n")

    def _resolve_state_unlocked(self, target_identifier: str) -> CircuitBreakerState:
        raw_state = self.target_states.get(target_identifier)
        if raw_state is None and (
            target_identifier in self.tripped_targets
            or self.failure_history.get(target_identifier, 0) >= self.max_failures
        ):
            raw_state = CircuitBreakerState.OPEN.value
        if raw_state == CircuitBreakerState.OPEN.value:
            tripped_at = self.tripped_timestamps.get(target_identifier)
            if (
                self.cooldown_seconds > 0.0
                and tripped_at is not None
                and (_utc_now() - tripped_at) >= self.cooldown_seconds
            ):
                self.target_states[target_identifier] = CircuitBreakerState.HALF_OPEN.value
                self._save_state()
                return CircuitBreakerState.HALF_OPEN
            return CircuitBreakerState.OPEN
        if raw_state == CircuitBreakerState.HALF_OPEN.value:
            return CircuitBreakerState.HALF_OPEN
        return CircuitBreakerState.CLOSED

    def _build_envelope(
        self,
        state: CircuitBreakerState,
        target_identifier: str,
        reason: Optional[str] = None,
    ) -> Dict[str, object]:
        rec_map = {
            CircuitBreakerState.CLOSED: f"Proceed with target '{target_identifier}'.",
            CircuitBreakerState.OPEN: (
                f"Wait for cooldown ({self.cooldown_seconds}s) or reset breaker for '{target_identifier}'."
            ),
            CircuitBreakerState.HALF_OPEN: (
                f"Execute single recovery probe for '{target_identifier}' and call record_success/record_failure."
            ),
        }
        return build_state_envelope(
            machine="locator_retry_circuit_breaker",
            current_state=state.value,
            transitions=LOCATOR_BREAKER_TRANSITIONS,
            terminal_states=(),
            blocked_reason=reason if state == CircuitBreakerState.OPEN else None,
            recommended_action=rec_map[state],
        ).to_dict()

    def get_target_state(self, target_identifier: str) -> CircuitBreakerState:
        """Returns current CircuitBreakerState for target, advancing OPEN -> HALF_OPEN after cooldown."""
        with self._lock:
            self._load_state()
            return self._resolve_state_unlocked(target_identifier)

    def record_failure(self, target_identifier: str, error_message: str = "") -> Dict[str, Any]:
        """Records a locator or action failure on a target. Returns fallback action if tripped."""
        with self._lock:
            self._load_state()
            prior_state = self._resolve_state_unlocked(target_identifier)
            count = self.failure_history.get(target_identifier, 0) + 1
            self.failure_history[target_identifier] = count

            if prior_state == CircuitBreakerState.HALF_OPEN or count >= self.max_failures:
                reason = f"Locator target '{target_identifier}' failed {count} consecutive times: {error_message}"
                self.tripped_targets[target_identifier] = reason
                self.target_states[target_identifier] = CircuitBreakerState.OPEN.value
                self.tripped_timestamps[target_identifier] = _utc_now()
                clean_id = re.sub(r'[^a-zA-Z0-9_-]', '_', target_identifier).strip('_')[:24]
                self._save_state()
                return {
                    "tripped": True,
                    "state": CircuitBreakerState.OPEN.value,
                    "state_envelope": self._build_envelope(CircuitBreakerState.OPEN, target_identifier, reason),
                    "target": target_identifier,
                    "failure_count": count,
                    "action": "ESCALATE_TO_HUMAN",
                    "reason": reason,
                    "recommendation": (
                        f"Stop retrying locator '{target_identifier}'. Target is unresolvable via standard DOM/AOM. "
                        f"Recommended actions: 1) Request dev to add data-testid='{clean_id or 'qa-target'}', "
                        "or 2) Switch to visual screenshot layout assertion."
                    ),
                }

            self.target_states[target_identifier] = CircuitBreakerState.CLOSED.value
            self._save_state()
            return {
                "tripped": False,
                "state": CircuitBreakerState.CLOSED.value,
                "state_envelope": self._build_envelope(CircuitBreakerState.CLOSED, target_identifier),
                "target": target_identifier,
                "failure_count": count,
                "attempts_remaining": self.max_failures - count,
            }

    def record_success(self, target_identifier: str) -> None:
        """Resets failure count on success and heals target to CLOSED."""
        with self._lock:
            self._load_state()
            self.failure_history.pop(target_identifier, None)
            self.tripped_targets.pop(target_identifier, None)
            self.target_states.pop(target_identifier, None)
            self.tripped_timestamps.pop(target_identifier, None)
            self._save_state()

    def is_tripped(self, target_identifier: str) -> bool:
        with self._lock:
            self._load_state()
            return self._resolve_state_unlocked(target_identifier) == CircuitBreakerState.OPEN

    def evaluate_retry_guard(self, target_identifier: str) -> Dict[str, Any]:
        """Returns deterministic state summary for solo_runner retry guardrails."""
        with self._lock:
            self._load_state()
            count = self.failure_history.get(target_identifier, 0)
            state = self._resolve_state_unlocked(target_identifier)
            tripped = state == CircuitBreakerState.OPEN
            reason = self.tripped_targets.get(target_identifier) if tripped else None
            return {
                "target": target_identifier,
                "state": state.value,
                "state_envelope": self._build_envelope(state, target_identifier, reason),
                "tripped": tripped,
                "failure_count": count,
                "max_failures": self.max_failures,
                "attempts_remaining": max(0, self.max_failures - count),
                "reason": reason,
            }

    def reset(self) -> None:
        with self._lock:
            self.failure_history.clear()
            self.tripped_targets.clear()
            self.target_states.clear()
            self.tripped_timestamps.clear()
            self._save_state()

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            self._load_state()
            resolved_states = {
                target: self._resolve_state_unlocked(target).value
                for target in set(self.failure_history.keys())
                | set(self.tripped_targets.keys())
                | set(self.target_states.keys())
            }
            return {
                "max_failures": self.max_failures,
                "cooldown_seconds": self.cooldown_seconds,
                "active_failures": dict(self.failure_history),
                "tripped_targets": dict(self.tripped_targets),
                "target_states": resolved_states,
            }


GLOBAL_LOCATOR_BREAKER = LocatorRetryCircuitBreaker()


def _build_runaway_turns(transcript: Optional[str], turns: int, tokens: int) -> List[Dict[str, Any]]:
    """Builds a normalized turn list from transcript JSON or direct --turns/--tokens flags."""
    if transcript and os.path.exists(transcript):
        with open(transcript, "r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        return loaded if isinstance(loaded, list) else []
    if turns > 0 or tokens > 0:
        if turns == 0 and tokens > 0:
            return [{"turn_index": 0, "tokens_est": tokens}]
        turn_count = max(1, turns)
        per_turn_tokens = tokens // turn_count
        return [{"turn_index": i, "tokens_est": per_turn_tokens} for i in range(turn_count)]
    return []


def run_runaway_cli(
    transcript: Optional[str] = None,
    turns: int = 0,
    tokens: int = 0,
    json_output: bool = False,
) -> int:
    """Evaluates runaway loops and exits with code 1 when runaway limits trigger."""
    import argparse

    if transcript is None and turns == 0 and tokens == 0 and not json_output:
        parser = argparse.ArgumentParser(description="Evaluate agent sessions for runaway token consumption and loops.")
        parser.add_argument("--transcript", "-t", help="Path to JSON file containing turn list.")
        parser.add_argument("--turns", type=int, default=0, help="Direct turn count to evaluate.")
        parser.add_argument("--tokens", type=int, default=0, help="Direct token estimate to evaluate.")
        parser.add_argument("--json", action="store_true", help="Output results in JSON format.")
        parsed = parser.parse_args()
        transcript = parsed.transcript
        turns = parsed.turns
        tokens = parsed.tokens
        json_output = parsed.json

    sentinel = RunawaySentinel()
    turn_rows = _build_runaway_turns(transcript, turns, tokens)
    result = sentinel.evaluate_transcript(turn_rows)
    if json_output:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"[RUNAWAY SENTINEL] Verdict: {result['verdict']}")
        print(f"  Turns Evaluated: {result['turn_count']}")
        print(f"  Estimated Tokens: {result['total_tokens_est']:,}")
        if result["flags"]:
            print("  Flags Detected:")
            for flag in result["flags"]:
                print(f"    - [{flag['severity']}] {flag['type']}: {flag['message']}")
        else:
            print("  Status: Clean - zero loops or budget overruns detected.")
    if result["is_runaway"]:
        sys.exit(1)
    return 0


def main() -> int:
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Synapse Hub Circuit Breaker & Runaway Sentinel")
    parser.add_argument("--status", action="store_true", help="Print structured circuit breaker status")
    parser.add_argument("--reset", action="store_true", help="Reset all circuit breakers")
    parser.add_argument("--record-failure", dest="failure_target", help="Record failure on a target locator/action")
    parser.add_argument("--transcript", "-t", help="Path to JSON file containing agent turn list")
    parser.add_argument("--turns", type=int, default=0, help="Direct turn count for runaway evaluation")
    parser.add_argument("--tokens", type=int, default=0, help="Direct token estimate for runaway evaluation")
    parser.add_argument("--json", action="store_true", help="Output pure JSON")
    args = parser.parse_args()

    if args.transcript or args.turns > 0 or args.tokens > 0:
        return run_runaway_cli(
            transcript=args.transcript,
            turns=args.turns,
            tokens=args.tokens,
            json_output=args.json,
        )

    if args.reset:
        GLOBAL_CIRCUIT_BREAKER.reset()
        GLOBAL_LOCATOR_BREAKER.reset()
        print("✅ All circuit breakers reset to CLOSED state.")
        return 0

    if args.failure_target:
        res = GLOBAL_LOCATOR_BREAKER.record_failure(args.failure_target, error_message="CLI test trigger")
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            status = "🔴 TRIPPED" if res["tripped"] else "🟡 RECORDED"
            print(f"[{status}] Target '{args.failure_target}': Failures={res['failure_count']}")
            if res.get("recommendation"):
                print(f"👉 {res['recommendation']}")
        return 0

    cb_status = {
        "token_circuit_breaker": GLOBAL_CIRCUIT_BREAKER.get_status(),
        "locator_circuit_breaker": GLOBAL_LOCATOR_BREAKER.get_status(),
    }
    if args.json or not sys.stdout.isatty():
        print(json.dumps(cb_status, indent=2))
    else:
        print("\n=======================================================")
        print("        SYNAPSE HUB — IN-FLIGHT CIRCUIT BREAKER        ")
        print("=======================================================")
        print(f"Token Budget State   : {cb_status['token_circuit_breaker']['state']}")
        print(f"Active Model         : {cb_status['token_circuit_breaker']['active_model']}")
        print(f"Task Tokens Consumed : {cb_status['token_circuit_breaker']['task_tokens']} / {cb_status['token_circuit_breaker']['task_token_budget']}")
        print(f"Locator Breakers     : {len(cb_status['locator_circuit_breaker']['tripped_targets'])} tripped targets")
        print("=======================================================\n")
    return 0


_RESPONSE_BUDGET_RE = re.compile(r"Response budget:\s*~?\s*(\d{2,6})\s*tokens?", re.IGNORECASE)


def parse_agent_response_budget(agent_markdown: str) -> Optional[int]:
    """Extracts declared 'Response budget: ~N tokens' from a subagent definition."""
    match = _RESPONSE_BUDGET_RE.search(agent_markdown or "")
    return int(match.group(1)) if match else None


def evaluate_subagent_budget(
    agent_name: str,
    budget_tokens: Optional[int],
    actual_tokens: int,
    grace_ratio: float = 0.10,
) -> Tuple[bool, Optional[str]]:
    """Emits an advisory wind-down warning when actual tokens exceed budget plus grace margin."""
    if budget_tokens is None or budget_tokens <= 0:
        return False, None
    allowed = budget_tokens * (1.0 + grace_ratio)
    if actual_tokens <= allowed:
        return False, None
    over_pct = round(((actual_tokens / budget_tokens) - 1.0) * 100)
    return True, f"{agent_name} exceeded budget ({actual_tokens} tokens vs budget {budget_tokens}, +{over_pct}%)."


if __name__ == "__main__":
    sys.exit(main())
