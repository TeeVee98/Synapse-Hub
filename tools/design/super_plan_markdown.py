#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Markdown sections for full implementation plans."""

from dataclasses import dataclass
from typing import List


@dataclass(frozen=True)
class _PlanView:
    """Rendering inputs shared between short and full plans."""

    task: str
    target_files: List[str]
    effective_root: str
    task_snake: str
    entry_fn: str
    input_dto: str
    result_dto: str
    integration_dto: str
    handoff_target: str
    handoff_cmd: str
    mode_banner: str
    parallel_tag: str
    rec_model: str
    rec_rationale: str
    primary_test_target: str
    files_table: str
    cognitive_block: str
    context_routing_block: str
    research_block: str
    callers_summary: str


def _render_plan_overview(
    view: _PlanView, ambiguity_status: str, decisions_block: str, tournament_block: str, regression_risk_label: str,
) -> str:
    return f"""<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Spec-Driven Implementation Plan: {view.task}

> **Reference Protocol:** [AGENTS.md §5](AGENTS.md), [standards/qa-process/plan-protocol.md](standards/qa-process/plan-protocol.md)
> **Pre-Plan Model Fit Gate:** Recommended `{view.rec_model}` — {view.rec_rationale}
> **Execution Mode:** {view.mode_banner}
> **Ambiguity Gate Status:** {ambiguity_status}{decisions_block}
> 📝 **Plan Changelog (v1.0):**
> - Initial super-plan drafted with verified AST grounding, real call-graph risk telemetry, and TDD DAG constraints.
{tournament_block}
---

{view.cognitive_block}

---

{view.research_block}

---

## 1. Affected Files & Blast Radius

### Target Files & Structural Anchors
| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
{view.files_table}
{view.context_routing_block}
### Blast Radius & Downstream Dependencies
- **Direct Callers:** {view.callers_summary}
- **Downstream Tests:** `{view.primary_test_target}` (targeted 4-scenario regression suite).
- **Regression Risk:** {regression_risk_label}

---
"""


def _render_plan_contract(view: _PlanView, milestones_block: str) -> str:
    return f"""
## 2. Data Flow & Interface Signatures

> **Anti-Full-Code Invariant:** Define ONLY DTOs, schemas, and function signatures with type contracts. Full implementation body is strictly deferred to the execution phase.

```python
from dataclasses import dataclass
from typing import Dict, Optional

@dataclass(frozen=True)
class {view.input_dto}:
    task_id: str
    payload: Dict[str, str]
    dry_run: bool = False

@dataclass(frozen=True)
class {view.result_dto}:
    success: bool
    message: str
    error_code: Optional[str] = None

def {view.entry_fn}(input_data: {view.input_dto}) -> {view.result_dto}:
    \"\"\"Executes {view.task} idempotently.
    Guarantees:
      - Validates schema before mutation.
      - Zero unhandled exceptions.
    Raises:
      - ValueError: on malformed task_id.
    \"\"\"
    ...
```

---

## 3. Atomic Milestones (Execution DAG)

{milestones_block}

---

## 4. Verification Matrix ("Define the Exam in the Plan")

| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
|---|---|---|---|---|
| **TC-01** | Positive (Happy Path) | `{view.input_dto}(task_id="T1", payload={{"valid": "true"}})` | `{view.result_dto}.success == True` | `python3 -m pytest {view.primary_test_target} -k "test_{view.task_snake}_positive"` |
| **TC-02** | Negative (Error Handling) | Malformed payload or downstream failure | Controlled error code returned, zero unhandled crash | `python3 -m pytest {view.primary_test_target} -k "test_{view.task_snake}_negative"` |
| **TC-03** | Boundary (Empty Input) | `{view.input_dto}(task_id="", payload={{}})` | Raises `ValueError` handled gracefully | `python3 -m pytest {view.primary_test_target} -k "test_{view.task_snake}_boundary"` |
| **TC-04** | Resilience / CLI Contract | Repeated idempotent invocation & `--json` output | Stable deterministic output, exit code 0 | `python3 -m pytest {view.primary_test_target} -k "test_{view.task_snake}_resilience"` |

---

## 5. Tri-Vulnerability Self-Critique & Mitigations

1. **Vulnerability 1 (Concurrency / Race Condition):**
   - *Risk:* Concurrent duplicate requests causing state drift.
   - *Mitigation:* Enforce check-and-set idempotency token validation.
2. **Vulnerability 2 (Resource Extremes / Timeout):**
   - *Risk:* Unbounded execution or network stall.
   - *Mitigation:* Apply strict 5s timeout guard with graceful fallback.
3. **Vulnerability 3 (Blast Radius / Backward Compatibility):**
   - *Risk:* Breaking changes affecting legacy callers ({view.callers_summary}).
   - *Mitigation:* Maintain parameter defaults and adapter wrapper.

---

## 6. Rollback & State-Migration Matrix (Zero-Downtime Guard)

| Phase | Trigger Scenario | Mitigation / Dual-mode | Rollback Command |
|---|---|---|---|
| State Migration | Schema/state corruption | Atomic transaction with checkpoint | `git checkout -- {' '.join(view.target_files[:3])}` |
| Service Cutover | High error rate (> 1%) | Instant flag toggle fallback | Revert commit or toggle feature flag |

---

## 7. Execution Transition & Plan Harvesting
- **Execution Mode:** {view.mode_banner}
- **Recommended Execution Model & Thinking Level:** `{view.rec_model}` — {view.rec_rationale}
- **Clean Context Handoff:** {view.handoff_cmd} (pass only this plan + AST slices).
- **Closed-Loop CLI Handoff:** `agent-qa solo --from-plan {view.handoff_target} --json`
- **Surgical Patch Protocol:** Edit only targeted blocks upon feedback with Changelog update; forbid whole-file regenerations.
- **Plan Harvesting Hook:** Upon passing all 11 DoD Quality Gates, harvest decisions into `docs/adr/` and clean up ephemeral `.synapse/plans/` drafts.
"""
