#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario Verification Battery for M1: Unified Typed StateMachine Kernel."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import threading
import pytest


def test_state_machine_positive() -> None:
    """Positive: Valid transitions update state, version, history, and self-describing envelope."""
    from tools.core.state_machine import (
        FsmSessionStatus,
        JobStatus,
        McpStartupState,
        StateEnvelopeDTO,
        StateMachine,
    )

    assert FsmSessionStatus.INITIALIZED == "INITIALIZED"
    assert FsmSessionStatus.IN_PROGRESS == "IN_PROGRESS"
    assert FsmSessionStatus.COMPLETED == "COMPLETED"
    assert JobStatus.RUNNING == "RUNNING"
    assert JobStatus.CANCELLED == "CANCELLED"
    assert McpStartupState.RECONCILING == "RECONCILING"
    assert McpStartupState.DEGRADED == "DEGRADED"

    transitions = {
        JobStatus.IDLE: (JobStatus.RUNNING,),
        JobStatus.RUNNING: (JobStatus.CANCELLING, JobStatus.PASSED, JobStatus.FAILED),
        JobStatus.CANCELLING: (JobStatus.CANCELLED, JobStatus.FAILED),
        JobStatus.PASSED: (),
        JobStatus.FAILED: (),
        JobStatus.CANCELLED: (),
    }
    recommended = {
        JobStatus.IDLE: "Start a job via POST /api/run/<cmd>",
        JobStatus.RUNNING: "Stream logs or cancel via POST /api/jobs/<id>/cancel",
    }
    sm = StateMachine(
        machine="portal_job",
        initial_state=JobStatus.IDLE,
        transitions=transitions,
        terminal_states=(JobStatus.PASSED, JobStatus.FAILED, JobStatus.CANCELLED),
        recommended_actions=recommended,
    )

    assert sm.current_state == JobStatus.IDLE
    assert sm.version == 1
    assert sm.allowed_next() == (JobStatus.RUNNING,)
    assert sm.can_transition(JobStatus.RUNNING) is True
    assert sm.can_transition(JobStatus.PASSED) is False

    init_env = sm.envelope()
    assert isinstance(init_env, StateEnvelopeDTO)
    assert init_env.machine == "portal_job"
    assert init_env.current_state == "IDLE"
    assert init_env.allowed_next == ("RUNNING",)
    assert init_env.terminal is False
    assert init_env.blocked_reason is None
    assert init_env.recommended_action == "Start a job via POST /api/run/<cmd>"
    assert init_env.state_version == 1

    with pytest.raises(FrozenInstanceError):
        init_env.current_state = "RUNNING"  # type: ignore[misc]

    env_run = sm.transition(JobStatus.RUNNING)
    assert sm.current_state == JobStatus.RUNNING
    assert sm.version == 2
    assert env_run.current_state == "RUNNING"
    assert env_run.allowed_next == ("CANCELLING", "PASSED", "FAILED")
    assert env_run.terminal is False
    assert env_run.recommended_action == "Stream logs or cancel via POST /api/jobs/<id>/cancel"
    assert env_run.state_version == 2

    env_done = sm.transition(JobStatus.PASSED, guard=lambda: (True, None))
    assert sm.current_state == JobStatus.PASSED
    assert sm.version == 3
    assert env_done.terminal is True
    assert env_done.allowed_next == ()
    assert env_done.to_dict() == {
        "machine": "portal_job",
        "current_state": "PASSED",
        "allowed_next": [],
        "terminal": True,
        "blocked_reason": None,
        "recommended_action": None,
        "state_version": 3,
    }

    reset_env = sm.reset()
    assert sm.current_state == JobStatus.IDLE
    assert sm.version == 4
    assert reset_env.current_state == "IDLE"
    assert reset_env.terminal is False


def test_state_machine_negative() -> None:
    """Negative: Disallowed transitions and failing guards raise TransitionGuardError without mutating state."""
    from tools.core.state_machine import (
        JobStatus,
        StateMachine,
        TransitionGuardError,
    )

    sm = StateMachine(
        machine="job_neg",
        initial_state=JobStatus.IDLE,
        transitions={
            JobStatus.IDLE: (JobStatus.RUNNING,),
            JobStatus.RUNNING: (JobStatus.PASSED,),
            JobStatus.PASSED: (),
        },
        terminal_states=(JobStatus.PASSED,),
    )

    with pytest.raises(TransitionGuardError) as exc_info:
        sm.transition(JobStatus.PASSED)
    err = exc_info.value
    assert isinstance(err, ValueError)
    assert err.machine == "job_neg"
    assert err.from_state == "IDLE"
    assert err.to_state == "PASSED"
    assert err.allowed_next == ("RUNNING",)
    assert "IDLE" in str(err) and "PASSED" in str(err)
    assert sm.current_state == JobStatus.IDLE
    assert sm.version == 1

    with pytest.raises(TransitionGuardError) as guard_exc:
        sm.transition(JobStatus.RUNNING, guard=lambda: (False, "worker busy"))
    assert "worker busy" in str(guard_exc.value)
    assert guard_exc.value.from_state == "IDLE"
    assert guard_exc.value.to_state == "RUNNING"
    assert sm.current_state == JobStatus.IDLE
    assert sm.version == 1

    sm.transition(JobStatus.RUNNING)
    sm.transition(JobStatus.PASSED)
    with pytest.raises(TransitionGuardError) as term_exc:
        sm.transition(JobStatus.RUNNING)
    assert term_exc.value.allowed_next == ()
    assert sm.current_state == JobStatus.PASSED
    assert sm.version == 3


def test_state_machine_boundary() -> None:
    """Boundary: Empty machine names, undeclared states, and concurrent transitions are safely handled."""
    from tools.core.state_machine import StateMachine, TransitionGuardError

    with pytest.raises(ValueError, match="machine"):
        StateMachine("", "A", {"A": ()})

    with pytest.raises(ValueError, match="machine"):
        StateMachine("   ", "A", {"A": ()})

    with pytest.raises(ValueError, match="transitions"):
        StateMachine("empty_map", "A", {})

    with pytest.raises(ValueError, match="initial_state"):
        StateMachine("bad_init", "UNKNOWN", {"A": ("B",), "B": ()})

    with pytest.raises(ValueError, match="target"):
        StateMachine("bad_target", "A", {"A": ("GHOST",)})

    sm = StateMachine(
        machine="ping_pong",
        initial_state="A",
        transitions={"A": ("B",), "B": ("A",)},
    )
    with pytest.raises(TransitionGuardError):
        sm.reset("NOT_A_STATE")

    errors: list[Exception] = []
    completed_versions: list[int] = []
    rejected_messages: list[str] = []
    lock = threading.Lock()

    def _worker() -> None:
        for _ in range(25):
            target = "B" if sm.current_state == "A" else "A"
            try:
                env = sm.transition(target)
                with lock:
                    completed_versions.append(env.state_version)
            except TransitionGuardError as guard_err:
                with lock:
                    rejected_messages.append(str(guard_err))
            except Exception as exc:  # pragma: no cover
                with lock:
                    errors.append(exc)

    threads = [threading.Thread(target=_worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)

    assert errors == []
    assert len(completed_versions) >= 1
    assert sm.version == 1 + len(completed_versions)
    assert isinstance(rejected_messages, list)
    assert sm.current_state in ("A", "B")


def test_state_machine_resilience() -> None:
    """Resilience & CLI Contract: Stateless projection and CLI --json return deterministic contracts."""
    from tools.core.state_machine import build_state_envelope

    env = build_state_envelope(
        machine="task_graph",
        current_state="open",
        transitions={"open": ("in_progress", "done"), "in_progress": ("done",), "done": ()},
        terminal_states=("done",),
        blocked_reason="Waiting on T-1",
        recommended_action="Complete blocker T-1",
        state_version=4,
    )
    assert env.machine == "task_graph"
    assert env.current_state == "open"
    assert env.allowed_next == ("in_progress", "done")
    assert env.terminal is False
    assert env.blocked_reason == "Waiting on T-1"
    assert env.recommended_action == "Complete blocker T-1"
    assert env.state_version == 4

    unknown_env = build_state_envelope(
        machine="task_graph",
        current_state="LEGACY_UNKNOWN",
        transitions={"open": ("done",), "done": ()},
        terminal_states=("done",),
    )
    assert unknown_env.allowed_next == ()
    assert unknown_env.terminal is False

    script = Path(__file__).resolve().parents[2] / "tools" / "core" / "state_machine.py"
    proc = run_cli_inprocess(
        [sys.executable, str(script), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["status"] == "READY"
    assert "FsmSessionStatus" in payload["enums"]
    assert "JobStatus" in payload["enums"]
    assert "McpStartupState" in payload["enums"]


def test_state_machine_contract_invariants_and_rollback() -> None:
    """Contract-First: invariants roll back state atomically on violation and pass seeded fuzzing."""
    from tools.core.contract_verifier import ContractViolationError, verify_state_machine_invariants
    from tools.core.state_machine import JOB_STATUS_TRANSITIONS, JOB_TERMINAL_STATES, JobStatus, StateMachine

    sm = StateMachine(
        machine="guarded_job",
        initial_state=JobStatus.IDLE,
        transitions=JOB_STATUS_TRANSITIONS,
        terminal_states=JOB_TERMINAL_STATES,
        invariants=(lambda env: env.current_state != "FAILED",),
    )

    env_run = sm.transition(JobStatus.RUNNING)
    assert env_run.current_state == "RUNNING"
    assert sm.version == 2

    with pytest.raises(ContractViolationError) as exc_info:
        sm.transition(JobStatus.FAILED)
    assert exc_info.value.kind == "invariant"
    # Atomic rollback: neither _state nor _version mutated after postcondition failure
    assert sm.current_state == JobStatus.RUNNING
    assert sm.version == 2

    with pytest.raises(ContractViolationError):
        sm.reset(JobStatus.FAILED)
    assert sm.current_state == JobStatus.RUNNING
    assert sm.version == 2

    def _factory() -> StateMachine[JobStatus]:
        return StateMachine(
            machine="qa_job",
            initial_state=JobStatus.IDLE,
            transitions=JOB_STATUS_TRANSITIONS,
            terminal_states=JOB_TERMINAL_STATES,
            invariants=(lambda env: env.state_version >= 1,),
        )

    fuzz_report = verify_state_machine_invariants(_factory, seed=42, iterations=100)
    assert fuzz_report.passed_cases == 100
    assert fuzz_report.failed_cases == 0
    assert fuzz_report.first_counterexample == ()
