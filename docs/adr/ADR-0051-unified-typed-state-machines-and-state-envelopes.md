<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0051: Unified Typed StateMachine Kernel, Self-Describing State Envelopes & 3-Wave Implicit FSM Convergence

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-11
- **Author:** Thế Vị (@TeeVee98)
- **Drivers:** Full audit of 356 source files identifying 14 implicit state machines across 5 layers (Workflow/Delivery, Persistence/Recovery, Execution Engines, UI/IDE/MCP Surfaces, and Quality/Security Knowledge) causing UX desyncs, DX silent state corruption, and AX next-action ambiguity.

## Context

Prior to this change, finite-state lifecycles across Synapse Hub were encoded implicitly via ad-hoc string comparisons, disconnected global flags, and duplicated logic across Python and JavaScript:
1. **Workflow & Delivery Fragmentation:** `FsmEnforcer` / `FsmMiddleware` had `"ACTIVE"` status drift and `signed_at` vs `timestamp` key mismatch, while `solo_runner` and `workflow_cli` lacked a unified read-only delivery state projection across `Plan -> Red -> Green -> Mutation -> Purple -> Review -> Ship`.
2. **Persistence, Recovery & Resilience Gaps:** `TaskGraphMemory` allowed unguarded terminal transitions; `LocatorRetryCircuitBreaker` locked targets permanently with no cooldown recovery (`HALF_OPEN`); `project_state.py` treated Markdown as source of truth and silently swallowed JSON sync errors; `ExecutionSandbox` overwrote WAL lines on rollback; `UnifiedMemoryBus` lacked two-phase mailbox acknowledgement (`IN_FLIGHT` / `DEAD_LETTER`) and tracked `_savepoint_depth` as a dead variable.
3. **UX, MCP & IDE Desyncs:** `ui_server.py` duplicated `JobManager` and `DashboardJobManager`, while `serve_dashboard.py` dropped active job state on transient network errors or F5 refresh; `mcp_server.py` relied on uncoordinated startup globals without a readiness state machine; `update_sentinel.py` and `editors/vscode/src/extension.js` duplicated semver/git update-state inference.
4. **Quality & Security Lifecycles:** `flaky_detector.py` had one-way quarantine isolation with no `PROBATION -> RECOVERED` exit path; `security_coverage_ledger.py` mutated unit statuses without pre-save transition guards or `prior_status`/`attempts` tracking; `synapse_grid.py`, `autogen_qa_broker.py`, and `qa_task_scheduler.py` used divergent job status vocabularies.

## Decision

Adopt a 3-wave, stdlib-only, zero-breaking-change strangler migration anchored on a shared typed `StateMachine` kernel and additive-only `StateEnvelopeDTO` contracts:

### Wave 1 — StateMachine Kernel & Critical UX/AX/DX Hotspots
1. **Unified Typed Kernel (`tools/core/state_machine.py`):** Introduced thread-safe `StateMachine[S]`, fail-closed `TransitionGuardError`, `StateEnvelopeDTO` (`machine`, `current_state`, `allowed_next`, `terminal`, `blocked_reason`, `recommended_action`, `state_version`), `build_state_envelope()`, and shared `(str, Enum)` vocabularies (`FsmSessionStatus`, `JobStatus`, `McpStartupState`).
2. **FSM Enforcer & Middleware (`tools/core/fsm_enforcer.py`, `python -m tools.core.fsm_middleware`):** Eliminated `"ACTIVE"` phantom status, normalized `signed_at`/`timestamp`, and attached additive `state_envelope`.
3. **Task Graph Transitions (`tools/core/task_graph_memory.py`):** Enforced explicit transition table, blocked `claim_task()` on terminal/blocked tasks, and required explicit `reopen=True` to reopen terminal tasks.
4. **Portal Job Unification & Frontend Rehydration (`tools/contrib/ui_server.py`, `tools/dashboard/serve_dashboard.py`):** Merged `JobManager`/`DashboardJobManager` into `PortalJobStateMachine` with `/api/jobs/{id}/cancel`, F5 auto-rehydration via `/api/jobs/latest`, transient network backoff (`reconnecting`), and periodic heartbeat checks.
5. **MCP Startup Readiness (`tools/mcp/mcp_server.py`):** Replaced global startup booleans with `McpLifecycleStateMachine` (`UNINITIALIZED -> INITIALIZED -> RECONCILING -> READY | DEGRADED`) and bounded `threading.Event` readiness waits.

### Wave 2 — Delivery Projection, Cooldown Recovery, JSON SOT & Append-Only WAL
6. **Circuit Breaker Unification (`tools/core/circuit_breaker.py`, `tools/core/fsm_enforcer.py`):** Unified `LocatorRetryCircuitBreaker` and emergency middleware breaker onto `CircuitBreakerState` (`CLOSED -> OPEN -> HALF_OPEN`) with UTC cooldown TTL auto-recovery and backward-compatible state file hydration.
7. **`project_state.json` Single Source of Truth (`tools/core/project_state.py`):** Inverted `project_state.json` to canonical SOT preserving external keys (`coupling_memory`), deterministically rendering `PROJECT_STATE.md` (`< 50` lines), surfacing write errors visibly, and adding `verify_state_consistency()`.
8. **Append-Only WAL Transitions (`tools/heal/reversible_sandbox.py`):** Added `WalEntryState` (`PREPARED -> COMMITTED -> ROLLING_BACK -> ROLLED_BACK | ROLLBACK_FAILED | ABORTED`), `action_id` crash folding in `recover_from_wal()`, optional `compact_on_complete=True` default, and `get_wal_state_summary()`.
9. **Read-Only Delivery State Projection (`tools/orchestration/delivery_state.py`, `tools/orchestration/solo_runner.py`, `tools/orchestration/workflow_cli.py`):** Added 8-phase `DeliveryPhase` projection (`resolve_delivery_state`), additive `delivery_state` on `solo_runner.get_status()`, `ShipDodStatus` envelope on `run_ship_workflow()`, and read-only `workflow_cli.py delivery-status --json`.

### Wave 3 — Ecosystem, Two-Phase Ack, Quarantine Recovery, Ledger Guard & IDE Convergence
10. **Shared `JobStatus` Across Orchestrators (`tools/core/state_machine.py`, `tools/orchestration/synapse_grid.py`, `tools/orchestration/autogen_qa_broker.py`, `tools/orchestration/qa_task_scheduler.py`):** Extended `JobStatus` with `PENDING`/`COMPLETED` and `build_job_envelope()`, emitting additive `state_envelope` across Grid, Broker, and Scheduler while preserving 100% legacy string equality.
11. **Two-Phase Mailbox Ack & Savepoint Depth (`tools/core/memory_bus.py`):** Added `MailboxMessageStatus`, opt-in `ack_mode="two_phase"` with atomic `IN_FLIGHT` leases, `ack_message()`, `nack_message()`, `reclaim_expired_leases()`, `get_mailbox_state_envelope()`, accurate `savepoint_depth` tracking, and fixed legacy DB `ALTER TABLE` ordering before `CREATE INDEX`.
12. **Bidirectional Flaky Quarantine (`tools/lint/flaky_detector.py`):** Added `QuarantineLifecycleState` (`QUARANTINED -> PROBATION -> RECOVERED -> STABLE`), `evaluate_quarantine_transition()`, safe `remove_quarantine_tag()`, and additive `state_envelope` on `calculate_flakiness()`.
13. **Security Coverage Ledger Guard (`tools/security/security_coverage_ledger.py`):** Added `CoverageUnitStatus`, `COVERAGE_UNIT_TRANSITIONS`, `prior_status`/`attempts` tracking, opt-in `strict=True` pre-save guard with in-memory rollback on violation, `get_unit_state_envelope()`, and metrics `state_envelope`.
14. **Canonical Update State Python -> VSCode (`tools/lint/update_sentinel.py`, `editors/vscode/src/extension.js`):** Emitted canonical `computed_state`, `computed_for_local_version`, and `state_envelope` in update cache JSON; updated VSCode extension to consume `cache.computed_state` directly with version-mismatch and legacy fallback.

## Consequences

- **Positive (UX + DX + AX Synergy):**
  - **UX:** Portal survives page refreshes and transient network glitches, supports job cancellation, and CLI/VSCode share one canonical update state.
  - **DX:** Illegal state transitions fail closed with explicit `TransitionGuardError` diagnostics; zero external dependencies added; 100% backward compatibility verified across 370 impact-scoped tests and 11/11 DoD Quality Gates.
  - **AX:** Every state-bearing payload now exposes a uniform additive `state_envelope` (`current_state`, `allowed_next`, `terminal`, `blocked_reason`, `recommended_action`), enabling deterministic recovery after context compaction without scanning multiple files.
- **Trade-offs:**
  - Opt-in guards (`ack_mode="two_phase"`, `strict=True`) default to legacy modes (`"auto"`, `False`) so existing callers and test fixtures require zero breaking migrations; stricter defaults can be promoted in a future major version.
  - Ephemeral `.synapse/plans/wave{1,2,3}-unified-state-machines.md` drafts are retired upon `/ship` closure, with architectural decisions permanently preserved in this ADR.
