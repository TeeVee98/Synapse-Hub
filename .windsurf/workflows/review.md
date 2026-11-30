---
description: Synapse-Hub /review workflow (Single-Agent Spec-Driven Control Plane)
---

<!-- ============================================================================== -->
<!-- AUTO-GENERATED FROM AGENTS.md — DO NOT EDIT DIRECTLY.                          -->
<!-- Run: python3 tools/core/sync_agent_rules.py                                     -->
<!-- [CACHE-ANCHOR: ROOT-PREFIX-v4.8]                                               -->
<!-- ============================================================================== -->

# /review — Closed-Loop Post-Code Adversarial Reviewer (v2.1)

> **Attribution:** Synapse Hub by Thế Vị (@TeeVee98) | MIT License
> **Canonical Skill:** `.agent/skills/review/SKILL.md`
> **Unified CLI:** `agent-qa review` (or `python3 tools/orchestration/senior_code_review.py`)

## Workflow Steps

Use the current worktree and its approved plan. For a diagnostic run, capture the working tree and reports directory before and after:
```sh
agent-qa review --plan plan.md --strict-solo --no-receipt --json
```
For certification, record a signed receipt for the same snapshot:
```sh
agent-qa review --plan plan.md --strict-solo --receipt-out reports/code_review_receipt.json --json
```
For one milestone add `--milestone M1` and keep `--strict-solo` to audit its signed evidence. Read verdict, passed, finding counts and snapshot identity. Hand off only APPROVED with passed=true and zero Must fix findings. Address APPROVED_WITH_NOTES or CHANGES_REQUESTED in the producing milestone. Discard stale approval after a diff change. Report the actual cross-LLM status; offline or disabled checks may be skipped.
