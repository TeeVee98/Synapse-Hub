---
description: Synapse-Hub /teamwork workflow (Single-Agent Spec-Driven Control Plane)
---

<!-- ============================================================================== -->
<!-- AUTO-GENERATED FROM AGENTS.md — DO NOT EDIT DIRECTLY.                          -->
<!-- Run: python3 tools/core/sync_agent_rules.py                                     -->
<!-- [CACHE-ANCHOR: ROOT-PREFIX-v4.8]                                               -->
<!-- ============================================================================== -->

# /teamwork — Opt-In Multi-Agent Parallel Execution

> **Attribution:** Synapse Hub by Thế Vị (@TeeVee98) | MIT License
> **Canonical Skill:** `.agent/skills/teamwork/SKILL.md`
> **Unified CLI:** `agent-qa teamwork` (or `python3 tools/orchestration/workflow_cli.py teamwork`)
> **Integrated Guides:** `skills/10-agent-orchestration/actor-qa-swarm/SKILL.md`, `standards/qa-process/plan-protocol.md`

## Workflow Steps

Use only for an explicitly requested parallel plan. Confirm [PARALLEL_OK] nodes have disjoint write sets. Otherwise run the plan sequentially through solo. Check eligibility and broker health before assigning work:
```sh
agent-qa teamwork --plan plan.md --check-health --json
```
Health alone reports NOT_DISPATCHED. Provide shards.json with a nonempty list of test paths, and specify the branch when a secondary worktree is needed:
```sh
agent-qa teamwork --plan plan.md --manifest shards.json --shard-count 2 --worktree-branch qa-shards --json
agent-qa teamwork --run-status RUN_ID --json
```
Replace RUN_ID with the actual dispatch identifier. Preserve plan, manifest and run ID on a stall. Reinspect assignments before retrying with the same identity. Verify each signed worker result, diff and write set. Require worker_completion_verified and a current approved integration review before declaring integration_ready. After integrating the verified result, review the final snapshot and run ship separately.
