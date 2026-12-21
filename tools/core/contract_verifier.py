#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/core/contract_verifier.py — Zero-Dependency Contract-First Verification Kernel
------------------------------------------------------------------------------------
Stdlib-first runtime contract decorators (@requires / @ensures) and deterministic
seeded stateful property runner inspired by Rattle's compile-time contract model.

Provides:
  - ContractViolationError (subclass of ValueError) with structured metadata
  - ContractCheckResultDTO and PropertyFuzzReportDTO frozen data contracts
  - @requires and @ensures decorators that fail closed before/after execution
  - verify_state_machine_invariants() with deterministic stdlib RNG replay
    and optional opt-in hypothesis detection
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from enum import Enum
import functools
import hashlib
import importlib.util
import inspect
import json
import random
import sys
from typing import Any, Callable, Dict, List, Literal, Optional, Sequence, Tuple, TypeVar

F = TypeVar("F", bound=Callable[..., object])


def _state_label(value: object) -> str:
    return str(value.value) if isinstance(value, Enum) else str(value)


def _hash_inputs(*args: object, **kwargs: object) -> str:
    parts = [repr(arg) for arg in args]
    parts.extend(f"{k}={kwargs[k]!r}" for k in sorted(kwargs.keys()))
    payload = "|".join(parts).encode("utf-8", errors="replace")
    return hashlib.sha256(payload).hexdigest()[:16]


def _has_hypothesis() -> bool:
    return importlib.util.find_spec("hypothesis") is not None


class ContractViolationError(ValueError):
    """Raised when a runtime @requires, @ensures, or invariant contract fails."""

    contract_name: str
    kind: Literal["requires", "ensures", "invariant"]
    reason: str
    inputs_hash: str

    def __init__(
        self,
        contract_name: str,
        kind: Literal["requires", "ensures", "invariant"],
        reason: str,
        *,
        inputs_hash: str = "",
    ) -> None:
        self.contract_name = contract_name
        self.kind = kind
        self.reason = reason
        self.inputs_hash = inputs_hash
        super().__init__(f"[{kind}] Contract '{contract_name}' violated: {reason}")


@dataclass(frozen=True)
class ContractCheckResultDTO:
    """Immutable result record for a single contract evaluation."""

    contract_name: str
    passed: bool
    kind: Literal["requires", "ensures", "invariant"]
    violation_reason: str
    checked_inputs_hash: str

    def to_dict(self) -> Dict[str, object]:
        return {
            "contract_name": self.contract_name,
            "passed": self.passed,
            "kind": self.kind,
            "violation_reason": self.violation_reason,
            "checked_inputs_hash": self.checked_inputs_hash,
        }


@dataclass(frozen=True)
class PropertyFuzzReportDTO:
    """Immutable summary of a seeded stateful property verification run."""

    target_name: str
    seed: int
    iterations: int
    passed_cases: int
    failed_cases: int
    first_counterexample: Tuple[str, ...]
    backend: Literal["stdlib", "hypothesis"]

    def to_dict(self) -> Dict[str, object]:
        return {
            "target_name": self.target_name,
            "seed": self.seed,
            "iterations": self.iterations,
            "passed_cases": self.passed_cases,
            "failed_cases": self.failed_cases,
            "first_counterexample": list(self.first_counterexample),
            "backend": self.backend,
        }


def _evaluate_predicate(
    predicate: Callable[..., bool],
    args: Tuple[object, ...],
    kwargs: Dict[str, object],
    *,
    contract_name: str,
    kind: Literal["requires", "ensures", "invariant"],
    message: str,
    inputs_hash: str,
) -> None:
    try:
        satisfied = bool(predicate(*args, **kwargs))
    except ContractViolationError:
        raise
    except Exception as exc:
        raise ContractViolationError(
            contract_name,
            kind,
            f"{message} (predicate raised {type(exc).__name__}: {exc})",
            inputs_hash=inputs_hash,
        ) from exc
    if not satisfied:
        raise ContractViolationError(
            contract_name,
            kind,
            message,
            inputs_hash=inputs_hash,
        )


def _predicate_wants_call_args(predicate: Callable[..., bool]) -> bool:
    try:
        sig = inspect.signature(predicate)
    except (TypeError, ValueError):
        return False
    positional = [
        p
        for p in sig.parameters.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
    return has_varargs or len(positional) > 1


def _contract_label(fn: F, contract_name: Optional[str]) -> str:
    return str(contract_name or getattr(fn, "__qualname__", None) or getattr(fn, "__name__", None) or "anonymous")


def _wrapper_attributes(fn: F) -> Tuple[str, ...]:
    # Callable objects can expose null names that a function cannot inherit.
    return tuple(
        attr for attr in functools.WRAPPER_ASSIGNMENTS
        if attr not in ("__name__", "__qualname__") or isinstance(getattr(fn, attr, None), str)
    )


def requires(
    predicate: Callable[..., bool],
    message: str,
    *,
    contract_name: Optional[str] = None,
) -> Callable[[F], F]:
    """Enforce a precondition predicate before invoking the decorated function."""

    def _decorator(fn: F) -> F:
        label = _contract_label(fn, contract_name)

        @functools.wraps(fn, assigned=_wrapper_attributes(fn))
        def _wrapped(*args: object, **kwargs: object) -> object:
            _evaluate_predicate(
                predicate,
                args,
                kwargs,
                contract_name=label,
                kind="requires",
                message=message,
                inputs_hash=_hash_inputs(*args, **kwargs),
            )
            return fn(*args, **kwargs)

        return _wrapped  # type: ignore[return-value]

    return _decorator


def ensures(
    predicate: Callable[..., bool],
    message: str,
    *,
    contract_name: Optional[str] = None,
) -> Callable[[F], F]:
    """Enforce a postcondition predicate after invoking the decorated function."""

    def _decorator(fn: F) -> F:
        label = _contract_label(fn, contract_name)
        pass_call_args = _predicate_wants_call_args(predicate)

        @functools.wraps(fn, assigned=_wrapper_attributes(fn))
        def _wrapped(*args: object, **kwargs: object) -> object:
            result = fn(*args, **kwargs)
            pred_args = (result, *args) if pass_call_args else (result,)
            pred_kwargs = kwargs if pass_call_args else {}
            _evaluate_predicate(
                predicate,
                pred_args,
                pred_kwargs,
                contract_name=label,
                kind="ensures",
                message=message,
                inputs_hash=_hash_inputs(result, *args, **kwargs),
            )
            return result

        return _wrapped  # type: ignore[return-value]

    return _decorator


def _check_machine_step(
    machine: Any,
    prev_version: int,
    invariant: Optional[Callable[[object], bool]],
) -> Optional[str]:
    env = machine.envelope()
    curr_label = _state_label(machine.current_state)
    if str(getattr(env, "current_state", "")) != curr_label:
        return f"envelope state '{getattr(env, 'current_state', '')}' != current_state '{curr_label}'"
    if int(getattr(machine, "version", -1)) != prev_version + 1:
        return f"version did not advance monotonically ({prev_version} -> {getattr(machine, 'version', -1)})"
    allowed = tuple(machine.allowed_next())
    if len(allowed) == 0 and not bool(getattr(env, "terminal", False)):
        return f"state '{curr_label}' has no outgoing transitions but envelope.terminal is False"
    if invariant is not None and not bool(invariant(machine)):
        return f"custom invariant returned False at state '{curr_label}'"
    return None


def _run_single_trace(
    machine_factory: Callable[[], object],
    rng: random.Random,
    max_steps: int,
    invariant: Optional[Callable[[object], bool]],
) -> Tuple[bool, Tuple[str, ...]]:
    machine: Any = machine_factory()
    trace: List[str] = [_state_label(machine.current_state)]

    if invariant is not None and not bool(invariant(machine)):
        trace.append("VIOLATION:initial_invariant_false")
        return False, tuple(trace)

    for _ in range(max_steps):
        allowed = tuple(machine.allowed_next())
        if not allowed:
            break
        target = rng.choice(allowed)
        prev_version = int(machine.version)
        try:
            machine.transition(target)
        except Exception as exc:
            trace.append(f"VIOLATION:transition_error:{type(exc).__name__}:{exc}")
            return False, tuple(trace)
        trace.append(_state_label(machine.current_state))
        issue = _check_machine_step(machine, prev_version, invariant)
        if issue is not None:
            trace.append(f"VIOLATION:{issue}")
            return False, tuple(trace)

    return True, tuple(trace)


def verify_state_machine_invariants(
    machine_factory: Callable[[], object],
    *,
    seed: int = 42,
    iterations: int = 100,
    invariant: Optional[Callable[[object], bool]] = None,
    max_steps_per_iteration: int = 12,
    use_hypothesis: bool = False,
) -> PropertyFuzzReportDTO:
    """Runs deterministic seeded transition sequences verifying state-machine invariants."""
    if not callable(machine_factory):
        raise TypeError("machine_factory must be callable.")
    if iterations < 0:
        raise ValueError("iterations must be >= 0.")
    if max_steps_per_iteration < 1:
        raise ValueError("max_steps_per_iteration must be >= 1.")

    target_name = getattr(machine_factory, "__qualname__", getattr(machine_factory, "__name__", "state_machine"))
    backend: Literal["stdlib", "hypothesis"] = "hypothesis" if (use_hypothesis and _has_hypothesis()) else "stdlib"
    rng = random.Random(seed)  # nosec B311

    passed_cases = 0
    failed_cases = 0
    first_counterexample: Tuple[str, ...] = ()

    for _ in range(iterations):
        ok, trace = _run_single_trace(machine_factory, rng, max_steps_per_iteration, invariant)
        if ok:
            passed_cases += 1
        else:
            failed_cases += 1
            if not first_counterexample:
                first_counterexample = trace

    return PropertyFuzzReportDTO(
        target_name=target_name,
        seed=seed,
        iterations=iterations,
        passed_cases=passed_cases,
        failed_cases=failed_cases,
        first_counterexample=first_counterexample,
        backend=backend,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Synapse Hub Stdlib Contract Verification Kernel")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON status")
    args = parser.parse_args(argv)
    payload = {
        "status": "READY",
        "kernel": "tools/core/contract_verifier.py",
        "hypothesis_available": _has_hypothesis(),
        "default_backend": "stdlib",
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"ContractVerifier Kernel READY (backend=stdlib, hypothesis_available={payload['hypothesis_available']})"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
