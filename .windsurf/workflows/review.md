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

## Strict Read-Only Diagnostic Boundary
- Operate strictly in read-only DIAGNOSTIC mode. Never auto-edit user source code or tests during `/review`.
- Re-verify HMAC signatures, post-Red `test_tree_hash`, AST contracts, and downstream callers directly from disk truth.

## Workflow Steps
1. **Plan-vs-Solo Closed-Loop Audit:** Reconcile diffs and `/solo` forensic receipts against the approved Super-Plan (`.synapse/plans/<slug>.md` or `implementation_plan.md`):
   `agent-qa review --plan <plan_path> --strict-solo --json`
2. **Milestone-Scoped Audit:** Scope reconciliation to a single milestone write set and receipt:
   `agent-qa review --plan <plan_path> --milestone M1 --strict --json`
3. **Ad-Hoc Diff / PR Review & Context Routing:** Run `agent-qa review --staged` (or `agent-qa review --branch main --output-md reports/code_review.md --verify-cove`); automatically emits `context_routing` domain suggestions from diff/paths and applies `synapse.config.json::workflow_automation.auto_cross_llm_on_critical_path` (offline-safe fallback).
4. **Calibrated Rubric, Dissent & Signed Receipt:** Score active lenses on the unified 10-dimension rubric, pinpoint reviewer dissent, inspect `reports/code_review_receipt.json`, and hand `CHANGES_REQUESTED` blockers back to `/solo` (or close via `agent-qa ship` on `APPROVED`).
