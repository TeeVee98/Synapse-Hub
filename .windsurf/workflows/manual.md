---
description: Synapse-Hub /manual workflow (Single-Agent Spec-Driven Control Plane)
---

<!-- ============================================================================== -->
<!-- AUTO-GENERATED FROM AGENTS.md — DO NOT EDIT DIRECTLY.                          -->
<!-- Run: python3 tools/core/sync_agent_rules.py                                     -->
<!-- [CACHE-ANCHOR: ROOT-PREFIX-v4.8]                                               -->
<!-- ============================================================================== -->

# /manual — Dedicated Manual QA, RBT & ISO 29119-3 Workflow

> **Attribution:** Synapse Hub by Thế Vị (@TeeVee98) | MIT License
> **Canonical Skill:** `.agent/skills/manual/SKILL.md`
> **Unified CLI:** `agent-qa manual` (or `python3 tools/orchestration/workflow_cli.py manual`)
> **Integrated Guides:** `skills/02-test-design/rbt-manual-testing/SKILL.md`, `skills/02-test-design/manual-qa-and-rtm-bridge/SKILL.md`, `testing/manual/manual_testing_rules.md`

## Workflow Steps
1. **Spec Audit & 25-Field Surface:** Run `agent-qa manual --spec <brd.md> --fields email,otp --mode audit --json` (invoking `goldfish_review.py --mode brd` and `checklist_query.py`) and scaffold via `agent-qa super-plan scaffold --profile manual`.
2. **Lock Spec & Author Atomic TCs:** Run `agent-qa solo --profile manual --red --spec <brd.md>`, author atomic 13-column ISO 29119-3 TCs (`.md`/`.xlsx`), and verify via `manual_tc_linter.py` + `requirement_trace.py` + `agent-qa solo --profile manual --green`.
3. **Spec-Mutation & Manual Review:** Enforce `>= 80%` bilingual Spec-Mutation (`--profile manual --mutation`) and run `agent-qa review --profile manual --strict-solo`.
