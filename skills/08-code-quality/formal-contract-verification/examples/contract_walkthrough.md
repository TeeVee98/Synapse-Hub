<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Worked Example: Contract-First Verification Walkthrough

This Progressive Disclosure L3 example demonstrates how to replace ad-hoc assertions on a stateful transition with explicit `@requires`, `@ensures`, and atomic invariant rollback.

## 1. Problem

A job runner transitions `IDLE -> RUNNING -> FAILED`. A naive implementation updates `self._state` before validating a business invariant, leaving corrupted state if the invariant fails.

## 2. Solution (Cross-Platform Python Stdlib)

<!-- classification: illustrative -->
```python
from tools.core.contract_verifier import ContractViolationError, verify_state_machine_invariants
from tools.core.state_machine import JOB_STATUS_TRANSITIONS, JOB_TERMINAL_STATES, JobStatus, StateMachine

sm = StateMachine(
    machine="guarded_job",
    initial_state=JobStatus.IDLE,
    transitions=JOB_STATUS_TRANSITIONS,
    terminal_states=JOB_TERMINAL_STATES,
    invariants=(lambda env: env.current_state != "FAILED",),
)

sm.transition(JobStatus.RUNNING)
try:
    sm.transition(JobStatus.FAILED)
except ContractViolationError as exc:
    assert exc.kind == "invariant"
    assert sm.current_state == JobStatus.RUNNING  # Rolled back atomically
    assert sm.version == 2                        # Version untouched
```

## 3. Seeded Property Check

<!-- classification: illustrative -->
```python
report = verify_state_machine_invariants(
    lambda: StateMachine(
        machine="qa_job",
        initial_state=JobStatus.IDLE,
        transitions=JOB_STATUS_TRANSITIONS,
        terminal_states=JOB_TERMINAL_STATES,
    ),
    seed=42,
    iterations=100,
)
assert report.failed_cases == 0
assert report.backend == "stdlib"
```
