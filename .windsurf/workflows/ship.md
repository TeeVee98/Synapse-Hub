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
1. **Verify Approval & DoD Gates:** Run `agent-qa ship --plan <plan_path> --json` — fails closed unless `reports/code_review_receipt.json` is `APPROVED` (`passed=true`, `must_fix_count=0`), then runs `verify_all.py --mode hub --tier impact` and `debt_harvester.py`.
2. **Harvest ADR & Memory:** Runs `plan_harvester.py` against `<plan_path>` to record High-Impact ADRs under `docs/adr/` and archive the `.synapse/task_graph.db` snapshot.
3. **Workspace Cleanup:** Safely removes finished `.synapse/plans/<slug>.md` draft and cleans up specified secondary git worktrees via `tools/orchestration/worktree_manager.py`.
