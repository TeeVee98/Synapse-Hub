#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/core/state_machine.py — Unified Typed StateMachine Kernel
---------------------------------------------------------------
Stdlib-only, thread-safe typed finite state machine kernel providing:
  - Explicit transition tables with fail-closed TransitionGuardError
  - Self-describing StateEnvelopeDTO for simultaneous UX, DX, and AX clarity
  - Shared (str, Enum) vocabularies preserving 100% backward string equality
  - Stateless projection helper build_state_envelope() for persisted states
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from enum import Enum
import json
import sys
import threading
from typing import Any, Callable, Dict, Generic, Mapping, Optional, Sequence, Tuple, TypeVar

from tools.core.contract_verifier import ContractViolationError

S = TypeVar("S", bound=str)


def _state_str(value: object) -> str:
    return value.value if isinstance(value, Enum) else str(value)


class TransitionGuardError(ValueError):
    """Raised when an invalid or guard-blocked state transition is attempted."""

    machine: str
    from_state: str
    to_state: str
    allowed_next: Tuple[str, ...]

    def __init__(
        self,
        machine: str,
        from_state: str,
        to_state: str,
        allowed_next: Sequence[str] = (),
        reason: Optional[str] = None,
    ) -> None:
        self.machine = machine
        self.from_state = _state_str(from_state)
        self.to_state = _state_str(to_state)
        self.allowed_next = tuple(_state_str(item) for item in allowed_next)
        detail = reason or (
            f"StateMachine '{self.machine}' rejected transition "
            f"'{self.from_state}' -> '{self.to_state}'. "
            f"Allowed next states: {list(self.allowed_next)}."
        )
        super().__init__(detail)


class FsmSessionStatus(str, Enum):
    """Canonical lifecycle statuses for 5-Stage / SOP FSM sessions."""

    INITIALIZED = "INITIALIZED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"


class JobStatus(str, Enum):
    """Canonical lifecycle statuses for portal, grid, broker, and background QA jobs."""

    IDLE = "IDLE"
    PENDING = "PENDING"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    CANCELLING = "CANCELLING"
    PASSED = "PASSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"


JOB_STATUS_TRANSITIONS: Dict[JobStatus, Tuple[JobStatus, ...]] = {
    JobStatus.IDLE: (JobStatus.PENDING, JobStatus.QUEUED, JobStatus.RUNNING),
    JobStatus.PENDING: (JobStatus.RUNNING, JobStatus.CANCELLED, JobStatus.TIMED_OUT),
    JobStatus.QUEUED: (JobStatus.RUNNING, JobStatus.CANCELLED, JobStatus.TIMED_OUT),
    JobStatus.RUNNING: (
        JobStatus.CANCELLING,
        JobStatus.PASSED,
        JobStatus.COMPLETED,
        JobStatus.FAILED,
        JobStatus.TIMED_OUT,
        JobStatus.PENDING,
    ),
    JobStatus.CANCELLING: (JobStatus.CANCELLED, JobStatus.FAILED),
    JobStatus.PASSED: (),
    JobStatus.COMPLETED: (),
    JobStatus.FAILED: (),
    JobStatus.CANCELLED: (),
    JobStatus.TIMED_OUT: (),
}

JOB_TERMINAL_STATES: Tuple[JobStatus, ...] = (
    JobStatus.PASSED,
    JobStatus.COMPLETED,
    JobStatus.FAILED,
    JobStatus.CANCELLED,
    JobStatus.TIMED_OUT,
)


def build_job_envelope(
    current_state: str,
    machine: str = "qa_job",
    blocked_reason: Optional[str] = None,
    recommended_action: Optional[str] = None,
) -> Dict[str, object]:
    """Project a JobStatus value into a standardized StateEnvelopeDTO dictionary."""
    return build_state_envelope(
        machine=machine,
        current_state=current_state,
        transitions=JOB_STATUS_TRANSITIONS,
        terminal_states=JOB_TERMINAL_STATES,
        blocked_reason=blocked_reason,
        recommended_action=recommended_action,
    ).to_dict()


class McpStartupState(str, Enum):
    """Canonical deferred startup states for the MCP stdio server."""

    UNINITIALIZED = "UNINITIALIZED"
    INITIALIZED = "INITIALIZED"
    RECONCILING = "RECONCILING"
    READY = "READY"
    DEGRADED = "DEGRADED"


@dataclass(frozen=True)
class StateEnvelopeDTO:
    """Self-describing additive state contract shared across UX, DX, and AX."""

    machine: str
    current_state: str
    allowed_next: Tuple[str, ...]
    terminal: bool
    blocked_reason: Optional[str] = None
    recommended_action: Optional[str] = None
    state_version: int = 1

    def to_dict(self) -> Dict[str, object]:
        return {
            "machine": self.machine,
            "current_state": self.current_state,
            "allowed_next": list(self.allowed_next),
            "terminal": self.terminal,
            "blocked_reason": self.blocked_reason,
            "recommended_action": self.recommended_action,
            "state_version": self.state_version,
        }


def build_state_envelope(
    machine: str,
    current_state: Any,
    transitions: Mapping[Any, Sequence[Any]],
    terminal_states: Sequence[Any] = (),
    blocked_reason: Optional[str] = None,
    recommended_action: Optional[str] = None,
    state_version: int = 1,
) -> StateEnvelopeDTO:
    """Projects a persisted or computed state string into a validated StateEnvelopeDTO."""
    curr = _state_str(current_state)
    normalized_map: Dict[str, Tuple[str, ...]] = {
        _state_str(src): tuple(_state_str(dst) for dst in dsts)
        for src, dsts in transitions.items()
    }
    term_set = {_state_str(item) for item in terminal_states}
    allowed = normalized_map.get(curr, ())
    return StateEnvelopeDTO(
        machine=machine,
        current_state=curr,
        allowed_next=allowed,
        terminal=curr in term_set,
        blocked_reason=blocked_reason,
        recommended_action=recommended_action,
        state_version=state_version,
    )


class StateMachine(Generic[S]):
    """Stdlib-only thread-safe typed transition table and envelope projector."""

    def __init__(
        self,
        machine: str,
        initial_state: S,
        transitions: Mapping[S, Sequence[S]],
        terminal_states: Sequence[S] = (),
        recommended_actions: Optional[Mapping[S, str]] = None,
        invariants: Sequence[Callable[[StateEnvelopeDTO], bool]] = (),
    ) -> None:
        clean_machine = machine.strip() if isinstance(machine, str) else ""
        if not clean_machine:
            raise ValueError("machine must be a non-empty string.")
        if not transitions:
            raise ValueError("transitions mapping must be non-empty.")

        declared_states = set(transitions.keys())
        if initial_state not in declared_states:
            raise ValueError(
                f"initial_state '{_state_str(initial_state)}' is not declared in transitions."
            )

        normalized_transitions: Dict[S, Tuple[S, ...]] = {}
        for src, targets in transitions.items():
            target_tuple = tuple(targets)
            for dst in target_tuple:
                if dst not in declared_states:
                    raise ValueError(
                        f"Transition target '{_state_str(dst)}' from '{_state_str(src)}' "
                        "is not declared in transitions."
                    )
            normalized_transitions[src] = target_tuple

        self._machine = clean_machine
        self._initial_state: S = initial_state
        self._state: S = initial_state
        self._transitions = normalized_transitions
        self._terminal_states = frozenset(terminal_states)
        self._recommended_actions: Dict[S, str] = dict(recommended_actions or {})
        self._invariants: Tuple[Callable[[StateEnvelopeDTO], bool], ...] = tuple(invariants)
        self._version = 1
        self._lock = threading.RLock()

    @property
    def current_state(self) -> S:
        with self._lock:
            return self._state

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    def allowed_next(self) -> Tuple[S, ...]:
        with self._lock:
            return self._transitions[self._state]

    def can_transition(self, target_state: S) -> bool:
        with self._lock:
            return target_state in self._transitions[self._state]

    def transition(
        self,
        target_state: S,
        guard: Optional[Callable[[], Tuple[bool, Optional[str]]]] = None,
    ) -> StateEnvelopeDTO:
        with self._lock:
            allowed = self._transitions[self._state]
            if target_state not in allowed:
                raise TransitionGuardError(
                    machine=self._machine,
                    from_state=_state_str(self._state),
                    to_state=_state_str(target_state),
                    allowed_next=[_state_str(s) for s in allowed],
                )
            if guard is not None:
                ok, reason = guard()
                if not ok:
                    raise TransitionGuardError(
                        machine=self._machine,
                        from_state=_state_str(self._state),
                        to_state=_state_str(target_state),
                        allowed_next=[_state_str(s) for s in allowed],
                        reason=(
                            f"StateMachine '{self._machine}' guard blocked "
                            f"'{_state_str(self._state)}' -> '{_state_str(target_state)}': "
                            f"{reason or 'guard returned False'}"
                        ),
                    )
            prev_state = self._state
            prev_version = self._version
            self._state = target_state
            self._version += 1
            env = self._envelope_unlocked()
            self._verify_post_invariants_unlocked(prev_state, prev_version, env)
            return env

    def reset(self, state: Optional[S] = None) -> StateEnvelopeDTO:
        with self._lock:
            target = self._initial_state if state is None else state
            if target not in self._transitions:
                raise TransitionGuardError(
                    machine=self._machine,
                    from_state=_state_str(self._state),
                    to_state=_state_str(target),
                    allowed_next=[_state_str(s) for s in self._transitions.keys()],
                    reason=f"StateMachine '{self._machine}' cannot reset to undeclared state '{_state_str(target)}'.",
                )
            prev_state = self._state
            prev_version = self._version
            self._state = target
            self._version += 1
            env = self._envelope_unlocked()
            self._verify_post_invariants_unlocked(prev_state, prev_version, env)
            return env

    def _verify_post_invariants_unlocked(
        self,
        prev_state: S,
        prev_version: int,
        env: StateEnvelopeDTO,
    ) -> None:
        if env.state_version != prev_version + 1:
            self._state = prev_state
            self._version = prev_version
            raise ContractViolationError(
                self._machine,
                "invariant",
                f"state_version did not advance monotonically ({prev_version} -> {env.state_version})",
            )
        for idx, invariant in enumerate(self._invariants):
            try:
                ok = bool(invariant(env))
            except Exception as exc:
                self._state = prev_state
                self._version = prev_version
                raise ContractViolationError(
                    f"{self._machine}.invariant[{idx}]",
                    "invariant",
                    f"invariant predicate raised {type(exc).__name__}: {exc}",
                ) from exc
            if not ok:
                self._state = prev_state
                self._version = prev_version
                raise ContractViolationError(
                    f"{self._machine}.invariant[{idx}]",
                    "invariant",
                    f"postcondition invariant failed at state '{env.current_state}'",
                )

    def _envelope_unlocked(
        self,
        blocked_reason: Optional[str] = None,
        recommended_action: Optional[str] = None,
    ) -> StateEnvelopeDTO:
        rec = recommended_action if recommended_action is not None else self._recommended_actions.get(self._state)
        return StateEnvelopeDTO(
            machine=self._machine,
            current_state=_state_str(self._state),
            allowed_next=tuple(_state_str(s) for s in self._transitions[self._state]),
            terminal=self._state in self._terminal_states,
            blocked_reason=blocked_reason,
            recommended_action=rec,
            state_version=self._version,
        )

    def envelope(
        self,
        blocked_reason: Optional[str] = None,
        recommended_action: Optional[str] = None,
    ) -> StateEnvelopeDTO:
        with self._lock:
            return self._envelope_unlocked(
                blocked_reason=blocked_reason,
                recommended_action=recommended_action,
            )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Synapse Hub Unified Typed StateMachine Kernel")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON catalog")
    args = parser.parse_args(argv)
    payload = {
        "status": "READY",
        "kernel": "tools/core/state_machine.py",
        "enums": {
            "FsmSessionStatus": [e.value for e in FsmSessionStatus],
            "JobStatus": [e.value for e in JobStatus],
            "McpStartupState": [e.value for e in McpStartupState],
        },
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"StateMachine Kernel READY ({len(payload['enums'])} shared enums)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
