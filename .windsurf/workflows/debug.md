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
1. **Pinpoint & Cache Lookup:** Run `agent-qa debug --error "<trace>" --json` (orchestrating `tools/report/pinpoint_failure.py`, `tools/core/cache_resolver.py`, `tools/lint/flaky_detector.py`, and `tools/heal/auto_heal.py`).
2. **Guided Diagnosis:** Review extracted `error_fingerprint`, known failed fixes, and flaky classification before editing source files.
3. **Red Reproduction & Minimal Fix:** Reproduce with a failing test (`agent-qa solo --red`), apply minimal fix (`swe_qa_aci.py surgical-edit`), certify Green + Purple, and finish via `/review`.
