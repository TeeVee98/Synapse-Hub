---
name: teamwork
version: 1.0.0
category: context_and_optimization
description: "Opt-in multi-agent parallel execution workflow (/teamwork): dispatch strictly disjoint [PARALLEL_OK] plan milestones across isolated git worktrees using Actor QA message passing and LPT shard balancing, then reconcile via /review."
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---

<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# /teamwork (Opt-In Multi-Agent Parallel Execution & Disjoint Sharding)

> **Core Objective:** Coordinate parallel workers ONLY when explicitly requested by the user for large, strictly disjoint `[PARALLEL_OK]` workloads, enforcing isolated worktrees, non-blocking Actor mailboxes, and zero shared-write-set collisions.
> **Unified CLI:** `agent-qa teamwork` (`python3 tools/orchestration/workflow_cli.py teamwork`)
> **Canonical `.md` Standards Integrated:** `skills/10-agent-orchestration/actor-qa-swarm/SKILL.md` | `skills/10-agent-orchestration/agent-orchestration-multi-agent-optimize/SKILL.md` | `standards/qa-process/plan-protocol.md`

---

## 1. Trigger & Activation

- **Trigger Clause:** Use ONLY when the user explicitly invokes `/teamwork` or asks to parallelize independent modules/test suites across multiple workers.
- **Activation Scope:** Top-level `/teamwork` multi-worker orchestration workflow for `context_and_optimization`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT activate `/teamwork` or spawn parallel workers by default during `/solo` or `/super-plan` unless explicitly requested.
  - Do NOT allow two workers to share overlapping `Write Set` file paths or mutate global state without disjoint isolation.
  - Do NOT merge worker branches without running `tools/orchestration/senior_code_review.py` reconciliation across the combined diff.
- **Sibling Skill Boundaries:**
  - `/solo` executes milestones sequentially in a single session (`Red -> Blue -> Purple`); `/teamwork` shards strictly disjoint `[PARALLEL_OK]` milestones across isolated worker environments.

---

## 3. Ordered Execution Workflow

1. **Step 1 — Verify Disjoint DAG Partitioning (`[PARALLEL_OK]`):**
   - Generate or validate the plan with `--execution-mode teamwork` (`tools/design/super_plan_engine.py`) and confirm via `tools/design/dag_self_healer.py` and `tools/lint/plan_schema_sentinel.py` that parallel nodes have zero write-set overlap.
   - Before creating a worktree, confirm at least one eligible `[PARALLEL_OK]` node. If the count is zero, execute the plan sequentially via `/solo`.
2. **Step 2 — Provision Isolated Worktrees & Shard Matrix:**
   - Provision one isolated git worktree per worker via `tools/orchestration/worktree_manager.py`.
   - Partition large test suites with LPT bin-packing (`tools/orchestration/matrix_sharder.py`, `tools/orchestration/synapse_grid.py`) and coordinate worker events via `tools/orchestration/autogen_qa_broker.py`.
   <!-- classification: illustrative -->
   ```bash
   python3 tools/design/super_plan_engine.py scaffold --execution-mode teamwork --task "<parallel_task>" --files <files...> --output auto --json
   python3 tools/orchestration/autogen_qa_broker.py check-health
   ```
3. **Step 3 — Merge & Closed-Loop `/review` + `/ship`:**
   - Collect worker outputs, verify Red/Green/Mutation receipts per milestone, merge into the coordinating branch, run `tools/orchestration/senior_code_review.py --plan <plan_path> --strict-solo --json`, and close via `/ship`.

---

## 4. Verification Points & DoD

| Gate | Required evidence |
|---|---|
| Worktree isolation | Every worker stayed within its disjoint write set and the integration had zero write-set collisions. |
| Broker health | `autogen_qa_broker.py check-health` reports zero deadlocks. |
| Per-milestone receipts | Each milestone has valid signed Red, Green, and Mutation receipts for its scope. A missing Mutation receipt leaves that milestone pending even when the broker is healthy. |
| Integration review | The combined diff receives `APPROVED` from `senior_code_review.py --strict-solo` before cleanup. |

---

## 5. Handoff Protocol

- After combined `/review` returns `APPROVED`, hand off to `/ship` to harvest ADR decisions, clean up temporary worktrees, and purge finished plan drafts.
