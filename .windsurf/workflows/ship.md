---
description: Synapse-Hub /ship workflow (Single-Agent Spec-Driven Control Plane)
---

<!-- ============================================================================== -->
<!-- AUTO-GENERATED FROM AGENTS.md — DO NOT EDIT DIRECTLY.                          -->
<!-- Run: python3 tools/core/sync_agent_rules.py                                     -->
<!-- [CACHE-ANCHOR: ROOT-PREFIX-v4.8]                                               -->
<!-- ============================================================================== -->

# /ship — Post-Review Closure, ADR Harvesting & Workspace Cleanup

> **Attribution:** Synapse Hub by Thế Vị (@TeeVee98) | MIT License
> **Canonical Skill:** `.agent/skills/ship/SKILL.md`
> **Unified CLI:** `agent-qa ship` (or `python3 tools/orchestration/workflow_cli.py ship`)
> **Integrated Standards:** `standards/qa-process/plan-protocol.md`, `standards/qa-process/solo-protocol.md`

## Workflow Steps

Start when the signed review verdict is `APPROVED`, passed=true and must_fix_count=0 for this snapshot. Preview the plan harvest and requested cleanup:
```sh
agent-qa ship --plan plan.md --review-receipt reports/code_review_receipt.json --dry-run --skip-verify --json
```
A successful preview with SKIPPED or PARTIAL is still a preview. For closure, run the gates against the approved worktree:
```sh
agent-qa ship --plan plan.md --review-receipt reports/code_review_receipt.json --tier full --json
```
Alternatively supply `--dod-evidence reports/dod.json` created with `--dod-evidence-out` for the identical repo, snapshot, mode and tier. Production requires full DoD with zero skipped gates or valid signed proof. If verification or approval fails, stop before harvest. For work without a plan, omit `--plan` and inspect plan_harvest_applicable. Use `--cleanup-worktree` only for an intended secondary worktree. After a refusal retain the draft, inspect completed harvest and git status, resolve the refusal and retry with the original plan. Check cleanup and git status before reporting closure.
