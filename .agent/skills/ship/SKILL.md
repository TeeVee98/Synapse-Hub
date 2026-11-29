---
name: ship
version: 1.0.0
category: architecture_and_analysis
description: "Post-review closure and workspace cleanup workflow (/ship): run final Hub/project DoD verification, harvest technical debt, archive ADR and memory snapshot, remove ephemeral plan drafts, and clean up temporary git worktrees."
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

# /ship (Post-Review Closure, ADR Harvesting & Workspace Cleanup)

> **Core Objective:** Close the engineering lifecycle cleanly after `/review` returns `APPROVED`: verify final DoD gates, harvest technical debt and ADRs, archive plan memory, and remove ephemeral plan drafts and worktrees.
> **Unified CLI:** `agent-qa ship` (`python3 tools/orchestration/workflow_cli.py ship`)
> **Canonical `.md` Standards Integrated:** `standards/qa-process/plan-protocol.md` | `standards/qa-process/solo-protocol.md` | `AGENTS.md`

---

## 1. Trigger & Activation

- **Trigger Clause:** Use after `/solo` and `/review` have certified a change (`APPROVED`) to run final DoD verification, harvest ADRs/debt, and clean up temporary plans or worktrees before committing or merging.
- **Activation Scope:** Top-level `/ship` closure workflow for `architecture_and_analysis`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT run `/ship` if `/review` returned `CHANGES_REQUESTED`, if any `Must fix` blocker remains unresolved, or if `--strict` mode rejected the run due to `Should fix` findings (having `0 Must fix` NEVER bypasses a `--strict` `CHANGES_REQUESTED` verdict).
  - Do NOT accept a stale `reports/code_review_receipt.json` whose repository identity or snapshot digest differs from the live repository and review scope.
  - Do NOT execute `git push --force`, `git reset --hard`, or `git clean -f`; use path-scoped cleanup only.
  - Do NOT strip author attribution or overwrite unrelated dirty files outside task scope.
- **Sibling Skill Boundaries:**
  - `/review` audits diffs read-only; `/ship` executes post-approval verification, ADR/memory harvesting, and ephemeral draft/worktree cleanup.

---

## 3. Ordered Execution Workflow

1. **Step 1 — Verify Diff-Matched Review Receipt, Mode Policy & Final DoD Gates:**
   - Before harvesting or deleting any draft/worktree, inspect `reports/code_review_receipt.json` and enforce BOTH checks:
     1. **Snapshot and HMAC:** Check the signature, repository identity and live snapshot digest for the receipt's review scope.
     2. **Verdict:** Require `APPROVED` with `passed=true` and zero `Must fix` findings.

| Mode | Finding profile | Verdict | Review exit | Ship eligible? |
|---|---|---|---:|---|
| Normal or strict | No findings | `APPROVED` | `0` | Yes, with a current signed receipt |
| Normal | `Should fix`, zero `Must fix` | `APPROVED_WITH_NOTES` | `0` | No |
| Strict | `Should fix`, zero `Must fix` | `CHANGES_REQUESTED` | `1` | No |
| Normal or strict | Only `Nice to have` | `APPROVED_WITH_NOTES` | `0` | No |
| Normal or strict | At least one `Must fix` | `CHANGES_REQUESTED` | `1` | No |

   - Run impact/full DoD verification (`tools/core/verify_all.py`) and debt scan (`tools/core/debt_harvester.py`).
   <!-- classification: illustrative -->
   ```bash
   python3 tools/core/verify_all.py --mode hub --tier impact
   python3 tools/core/debt_harvester.py . --json
   ```
2. **Step 2 — Harvest ADR & Archive Completed Plan Memory:**
   - Run `tools/design/plan_harvester.py` against the executed plan to emit an ADR under `docs/adr/` (when high-impact), update `coupling_memory` decay, and record the completion snapshot in `.synapse/task_graph.db`.
   <!-- classification: illustrative -->
   ```bash
   python3 tools/design/plan_harvester.py --file <plan_path> --output-dir docs/adr
   ```
3. **Step 3 — Clean Up Ephemeral Drafts & Ephemeral Worktree:**
   - Remove the finished ephemeral `.synapse/plans/<slug>.md` draft once harvested.
   - If the task executed inside an isolated worktree (`tools/orchestration/worktree_manager.py`), clean up the ephemeral worktree after changes are landed, and confirm clean `git status`.

---

## 4. Verification Points & DoD

1. `verify_all.py` passes all applicable gates with zero untracked temporary debris.
2. High-impact architectural decisions are harvested into `docs/adr/` and `debt_harvester.py` reports zero untracked blocking shortcuts.
3. Ephemeral `.synapse/plans/<slug>.md` draft and temporary worktrees are cleaned up safely.

---

## 5. Handoff Protocol

- Present final delivery summary with exact verified file links, test counts, mutation receipts, and `git status` confirmation ready for user commit/merge.
