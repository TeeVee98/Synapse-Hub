#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario verification battery for tools/core/contract_verifier.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, Tuple

import pytest
from tests.helpers.cli_harness import run_cli_inprocess

from tools.core.contract_verifier import (
    ContractCheckResultDTO,
    ContractViolationError,
    PropertyFuzzReportDTO,
    ensures,
    requires,
    verify_state_machine_invariants,
)
from tools.core.state_machine import JOB_STATUS_TRANSITIONS, JOB_TERMINAL_STATES, JobStatus, StateMachine


class _BrokenVersionMachine:
    """Minimal fake machine whose version fails to advance after transition."""

    def __init__(self) -> None:
        self._state = "INIT"
        self._version = 1

    @property
    def current_state(self) -> str:
        return self._state

    @property
    def version(self) -> int:
        return self._version

    def allowed_next(self) -> Tuple[str, ...]:
        return ("NEXT",) if self._state == "INIT" else ()

    def transition(self, target: str) -> object:
        self._state = target
        return self.envelope()

    def envelope(self) -> object:
        class _Env:
            current_state = self._state
            terminal = self._state != "INIT"
            state_version = self._version

        return _Env()


def _make_job_machine() -> StateMachine[JobStatus]:
    return StateMachine(
        machine="qa_job",
        initial_state=JobStatus.IDLE,
        transitions=JOB_STATUS_TRANSITIONS,
        terminal_states=JOB_TERMINAL_STATES,
    )


def test_contract_verifier_positive() -> None:
    """Positive: valid @requires/@ensures pass and seeded fuzzing succeeds."""
    call_log: list[int] = []

    @requires(lambda x: x > 0, "x must be positive", contract_name="pos_x")
    @ensures(lambda res: res > 0, "result must be positive", contract_name="pos_res")
    def double_positive(x: int) -> int:
        call_log.append(x)
        return x * 2

    assert double_positive(5) == 10
    assert call_log == [5]

    dto = ContractCheckResultDTO(
        contract_name="pos_x",
        passed=True,
        kind="requires",
        violation_reason="",
        checked_inputs_hash="abc123",
    )
    assert dto.to_dict()["passed"] is True
    assert dto.to_dict()["kind"] == "requires"
    from dataclasses import FrozenInstanceError
    with pytest.raises(FrozenInstanceError):
        dto.passed = False  # type: ignore[misc]

    report = verify_state_machine_invariants(
        _make_job_machine,
        seed=42,
        iterations=30,
        invariant=lambda m: m.version >= 1,
    )
    assert isinstance(report, PropertyFuzzReportDTO)
    with pytest.raises(FrozenInstanceError):
        report.iterations = 0  # type: ignore[misc]
    assert report.backend == "stdlib"
    assert report.seed == 42
    assert report.iterations == 30
    assert report.passed_cases == 30
    assert report.failed_cases == 0
    assert report.first_counterexample == ()
    assert report.to_dict()["failed_cases"] == 0


def test_contract_verifier_negative() -> None:
    """Negative: violated preconditions skip execution; postconditions & invariants fail."""
    invoked = {"count": 0}

    @requires(lambda x: x >= 0, "x must be non-negative", contract_name="non_neg")
    def guarded_sqrt_int(x: int) -> int:
        invoked["count"] += 1
        return int(x ** 0.5)

    with pytest.raises(ContractViolationError) as exc_info:
        guarded_sqrt_int(-1)
    assert exc_info.value.kind == "requires"
    assert exc_info.value.contract_name == "non_neg"
    assert "non-negative" in exc_info.value.reason
    assert invoked["count"] == 0

    @ensures(lambda res: res >= 10, "result must be >= 10", contract_name="min_ten")
    def too_small(val: int) -> int:
        return val

    with pytest.raises(ContractViolationError) as post_exc:
        too_small(3)
    assert post_exc.value.kind == "ensures"
    assert post_exc.value.contract_name == "min_ten"

    @ensures(lambda res, x: res > x, "output must exceed input")
    def non_increasing(x: int) -> int:
        return x

    with pytest.raises(ContractViolationError) as arity_exc:
        non_increasing(7)
    assert arity_exc.value.kind == "ensures"

    broken_report = verify_state_machine_invariants(_BrokenVersionMachine, seed=7, iterations=5)
    assert broken_report.failed_cases == 5
    assert broken_report.passed_cases == 0
    assert len(broken_report.first_counterexample) > 0

    inv_report = verify_state_machine_invariants(
        _make_job_machine,
        seed=9,
        iterations=5,
        invariant=lambda m: m.current_state != JobStatus.RUNNING,
    )
    assert inv_report.failed_cases > 0
    assert len(inv_report.first_counterexample) > 0


def test_contract_verifier_boundary() -> None:
    """Boundary: zero iterations, invalid parameters, non-callable factory, and deterministic replay."""
    zero_report = verify_state_machine_invariants(_make_job_machine, seed=1, iterations=0)
    assert zero_report.iterations == 0
    assert zero_report.passed_cases == 0
    assert zero_report.failed_cases == 0
    assert zero_report.first_counterexample == ()

    with pytest.raises(ValueError):
        verify_state_machine_invariants(_make_job_machine, iterations=-1)

    with pytest.raises(ValueError):
        verify_state_machine_invariants(_make_job_machine, max_steps_per_iteration=0)

    with pytest.raises(TypeError):
        verify_state_machine_invariants("not_callable")  # type: ignore[arg-type]

    run_a = verify_state_machine_invariants(_make_job_machine, seed=1234, iterations=25)
    run_b = verify_state_machine_invariants(_make_job_machine, seed=1234, iterations=25)
    assert run_a == run_b

    # Non-boolean truthy/falsy check and arity fallback
    @ensures(lambda res, a, b: res == a + b, "sum mismatch")
    def add(a: int, b: int) -> int:
        return a + b

    assert add(2, 3) == 5

    # Default hypothesis fallback when package is absent
    fallback_report = verify_state_machine_invariants(
        _make_job_machine,
        seed=42,
        iterations=5,
        use_hypothesis=True,
    )
    assert fallback_report.failed_cases == 0
    assert fallback_report.backend in ("stdlib", "hypothesis")


def test_contract_verifier_cli_and_resilience() -> None:
    """CLI/Resilience: --json exits 0 with valid schema and handles exception in predicate."""
    repo_root = Path(__file__).resolve().parents[2]
    proc = run_cli_inprocess(
        [sys.executable, "tools/core/contract_verifier.py", "--json"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr: {proc.stderr}"
    payload: Dict[str, object] = json.loads(proc.stdout)
    assert payload["status"] == "READY"
    assert payload["kernel"] == "tools/core/contract_verifier.py"
    import importlib.util
    assert payload["hypothesis_available"] is (importlib.util.find_spec("hypothesis") is not None)

    from tools.core.contract_verifier import _predicate_wants_call_args
    assert _predicate_wants_call_args(object()) is False  # type: ignore[arg-type]

    class _NoTerminalAttrMachine:
        def __init__(self) -> None:
            self._state = "A"
            self._version = 1

        @property
        def current_state(self) -> str:
            return self._state

        @property
        def version(self) -> int:
            return self._version

        def allowed_next(self) -> Tuple[str, ...]:
            return ("B",) if self._state == "A" else ()

        def transition(self, target: str) -> object:
            self._state = target
            self._version += 1
            return self.envelope()

        def envelope(self) -> object:
            class _BareEnv:
                current_state = self._state

            return _BareEnv()

    no_term_report = verify_state_machine_invariants(_NoTerminalAttrMachine, seed=1, iterations=2)
    assert no_term_report.failed_cases == 2
    assert any("terminal is False" in step for step in no_term_report.first_counterexample)

    @requires(lambda payload_map: payload_map["k"] > 0, "k must be > 0")
    def read_k(payload_map: Dict[str, int]) -> int:
        return payload_map["k"]

    with pytest.raises(ContractViolationError) as err:
        read_k({})
    assert err.value.kind == "requires"


@pytest.mark.parametrize("decorator", [requires, ensures])
def test_contract_label_fallbacks(decorator) -> None:
    """Distinguish explicit, qualified, short, and missing callable names."""
    class CallableObject:
        def __call__(self, value: int) -> int:
            return value

    fn = CallableObject()
    for explicit, qualified, short, expected in (
        ("override", "qualified", "short", "override"),
        (None, "qualified", "short", "qualified"),
        (None, None, "short", "short"),
        ("", "", "", "anonymous"),
    ):
        fn.__qualname__ = qualified
        fn.__name__ = short
        wrapped = decorator(lambda value: value > 0, "positive", contract_name=explicit)(fn)
        assert wrapped.__wrapped__ is fn
        assert wrapped.__name__ == short
        if qualified is not None:
            assert wrapped.__qualname__ == qualified
        assert wrapped(1) == 1
        with pytest.raises(ContractViolationError) as exc:
            wrapped(-1)
        assert exc.value.contract_name == expected
