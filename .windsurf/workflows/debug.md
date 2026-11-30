---
description: Synapse-Hub /debug workflow (Single-Agent Spec-Driven Control Plane)
---

<!-- ============================================================================== -->
<!-- AUTO-GENERATED FROM AGENTS.md — DO NOT EDIT DIRECTLY.                          -->
<!-- Run: python3 tools/core/sync_agent_rules.py                                     -->
<!-- [CACHE-ANCHOR: ROOT-PREFIX-v4.8]                                               -->
<!-- ============================================================================== -->

# /debug — Systematic Root-Cause Triage & Surgical Repair

> **Attribution:** Synapse Hub by Thế Vị (@TeeVee98) | MIT License
> **Canonical Skill:** `.agent/skills/debug/SKILL.md`
> **Unified CLI:** `agent-qa debug` (or `python3 tools/orchestration/workflow_cli.py debug`)
> **Integrated Guides:** `skills/06-healing-and-resilience/systematic-debugging/SKILL.md`, `skills/06-healing-and-resilience/failure-autopsy-and-healing/SKILL.md`

## Workflow Steps

Run from the target repository. Record git status before diagnosis: triage can write a HEALING_IN_PROGRESS watchpoint to project state.
```sh
agent-qa debug --error "AssertionError: expected 7" --no-cache --json
agent-qa debug --junit reports/failure.xml --test-cmd "python -m pytest tests/test_example.py" --flaky-runs 3 --json
```
Compare the raw failure signature with auto_heal_diagnosis.error_signature and retain the fingerprint. NO_DATA means no classification evidence. Repeats are bounded to five. If XML is malformed, correct the input; for CLEAN_NO_FAILURES inspect the report selection. For REPEAT_RUN_ERROR inspect timeout, runner path and test collection before retry. Compare the before/after state. With a reproducible failure, write the Red test and run the scoped solo Green, mutation, Purple and review stages. Stop and preserve the trace if the fix exceeds scope or two attempts fail.
