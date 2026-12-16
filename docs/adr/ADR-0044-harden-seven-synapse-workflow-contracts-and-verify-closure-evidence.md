<!-- closure-id: 5de3f98c1d446e81a2b38be3d598a672fa72d97aa609a9a09f22adc844b370bd -->
<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0044: Harden seven Synapse workflow contracts and verify closure evidence

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-11-30
- **Source Plan:** `seven-workflow-contracts-closure.md`
- **Deciders:** Synapse Hub Autonomous Agent Core & Engineering Team

---

## Context & Problem Statement
| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
| `[MODIFY]` | `tools/orchestration/workflow_cli.py` (AST: run_ship_workflow) | Workflow contract |
| `[MODIFY]` | `tests/orchestration/test_workflow_cli_commands.py` (AST: test_m14_ship_distinguishes_partial_dod_from_signed_proof) | Workflow contract |
| `[MODIFY]` | `tools/heal/auto_heal.py` (AST: diagnose_and_plan_heal) | Workflow contract |
| `[MODIFY]` | `tools/core/sync_agent_rules.py` (AST: generate_slash_workflow_markdown) | Workflow contract |
| `[MODIFY]` | `.windsurf/workflows/review.md` | Generated command or release configuration |
| `[MODIFY]` | `.claude/commands/review.md` | Generated command or release configuration |
| `[MODIFY]` | `.windsurf/workflows/ship.md` | Generated command or release configuration |
| `[MODIFY]` | `.claude/commands/ship.md` | Generated command or release configuration |
| `[MODIFY]` | `.windsurf/workflows/debug.md` | Generated command or release configuration |
| `[MODIFY]` | `.claude/commands/debug.md` | Generated command or release configuration |
| `[MODIFY]` | `.windsurf/workflows/super-plan.md` | Generated command or release configuration |
| `[MODIFY]` | `.claude/commands/super-plan.md` | Generated command or release configuration |
| `[MODIFY]` | `.windsurf/workflows/solo.md` | Generated command or release configuration |
| `[MODIFY]` | `.claude/commands/solo.md` | Generated command or release configuration |
| `[MODIFY]` | `.windsurf/workflows/manual.md` | Generated command or release configuration |
| `[MODIFY]` | `.claude/commands/manual.md` | Generated command or release configuration |
| `[MODIFY]` | `.windsurf/workflows/teamwork.md` | Generated command or release configuration |
| `[MODIFY]` | `.claude/commands/teamwork.md` | Generated command or release configuration |
| `[MODIFY]` | `tests/design/test_workflow_release_acceptance.py` (AST: test_release_positive_public_cli_help) | Workflow contract |
| `[MODIFY]` | `tools/core/cli_specs.json` | Public review CLI flag registration and help |
| `[MODIFY]` | `.github/workflows/ci_quality_gates.yml` | Generated command or release configuration |

| `[MODIFY]` | `tests/heal/test_debug_diagnosis_contract.py` | Isolated diagnosis regression coverage |
| `[MODIFY]` | `tests/core/test_workflow_runbook_contracts.py` | Renderer and published runbook acceptance |

| `[MODIFY]` | `tools/core/gates/gate_07_infer_linter.py` | Isolate Windows regression processes |
| `[MODIFY]` | `tests/conftest.py` | Isolate Windows regression processes |
| `[MODIFY]` | `tests/gates/test_gate_07_infer_linter.py` | Isolate Windows regression processes |
| `[MODIFY]` | `tests/core/test_history_processor_pipeline.py` | Exercise directory and file aliases on Windows |
| `[MODIFY]` | `tests/design/test_super_plan_reasoning_upgrades.py` | Exercise directory and file aliases on Windows |
| `[MODIFY]` | `tests/context/test_symbol_code_editor.py` | Exercise directory and file aliases on Windows |
| `[MODIFY]` | `tools/core/gates/gate_08_mutation.py` | Certify live CVSS mutation |
| `[CREATE]` | `tests/gates/test_gate_08_cvss_sample.py` (Overwrite) | New coverage created during the authorized extension |
| `[MODIFY]` | `tests/security/test_cvss_calculator.py` | Certify live CVSS mutation |

| `[MODIFY]` | `tests/core/test_release_engineering_and_packaging.py` | Coordinate distribution test cleanup with builders |
| `[CREATE]` | `tests/api/test_wheel_cleanup_contract.py` (Overwrite) | Cover concurrent ownership and failed builds |

### Blast Radius & Downstream Dependencies
Public Python and installed CLI clients, both generated IDE surfaces, review receipt consumers and CI fixtures. Maintain CLI flags and document tightened production exit semantics.

---

## Decision Drivers & Invariants
- Grounding Principle: "Read First – Plan Later" (AGENTS.md §5).
- Zero Fake-Passes Invariant & Deterministic Verification Matrix.
- Execution DAG with Milestone Circuit Breakers & Clean Context Handoff.

---

## Considered Options & Architectural Decision
Read the existing JSON objects using the following typed projections. These describe evidence consumed by acceptance tests, not new runtime classes. Preserve compatible outer result keys.

The following fields belong to JSON dictionaries returned by the existing APIs.

| JSON projection | Fields |
|---|---|
| ClosureEvidence | snapshot_digest: str, passed: bool |
| DiagnosisEvidence | error_signature: str |
| VerificationSummary | status: str, passed: bool or null |

The shared renderer retains its public call signature.

```python
def generate_slash_workflow_markdown(workflow: str, ide: str = "claude") -> str: ...
```

---

## Vulnerability Self-Critique & Mitigation Strategies
1. Snapshot changes during verification. Recheck immediately before mutation.
2. Merged generated text can drift. Compare both mirrors to a clean generator render.
3. Retrying a partial harvest can duplicate records. Reuse closure identity and preserve the plan until cleanup succeeds.

## 6. Rollback & State-Migration Matrix
| Phase | Trigger | Action |
|---|---|---|
| Runtime | Contract fails | Preserve fixture evidence and revert only the isolated milestone diff. |
| Runbook | Generator mismatch | Restore the generator branch and both matching mirrors together. |
| CI | Artifact missing | Mark the lane unverified and rerun at the identical candidate SHA. |

## 7. Execution Transition & Plan Harvesting
Recommended Execution Model & Thinking Level: GPT-6.2-Astra, high. Use one sequential /solo session. Review the changed exit contract with downstream maintainers before M1. Record the receipt hash, repo snapshot, selected gates, counts, return code and affected paths. Ship separately after approval and complete DoD.

Closed-loop handoff: `agent-qa solo --from-plan .synapse/plans/publish-seven-runbooks-and-release-evidence.md --json`

---

## Consequences & Guarantees
- **Positive:** Sealed interface contracts, zero-regression blast radius, idempotent execution.
- **Negative / Constraints:** Strict adherence to atomic milestone budget (<= 3 files) and type contracts.
---

## Plan Calibration & Drift Analysis
- **Plan File Accuracy Score:** 0.0%
- **Plan File Drift Ratio:** 1.0
- **Semantic Contract Accuracy Score:** 0.0%
- **Semantic Contract Drift Ratio:** 1.0
- **Composite Plan Accuracy Score:** 0.0%
- **Unplanned Files (1):** `project_state.json`
