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
1. **Disjoint DAG Check:** Run `agent-qa teamwork --plan <plan_path> --check-health --json` or `agent-qa super-plan scaffold --execution-mode teamwork` to verify zero overlapping `Write Set` paths across `[PARALLEL_OK]` nodes.
2. **Isolated Worktrees & Actor Broker:** Provision separate git worktrees (`worktree_manager.py`), balance shards (`matrix_sharder.py` / `synapse_grid.py`), and dispatch/monitor events via `autogen_qa_broker.py`.
3. **Combined `/review` & `/ship`:** Merge verified worker outputs and run `agent-qa review --plan <plan_path> --strict-solo` before closing via `agent-qa ship`.
