<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0041: Evidence at the seven workflow handoffs

- **Status:** Accepted
- **Date:** 2026-11-29
- **Related decision:** [ADR-0035](./ADR-0035-workflow-evidence-and-workspace-ownership.md)

## Context

The workflow CLI exposed a few outcomes that overstated available evidence. A plan with zero parallel nodes could pass the teamwork partition check. An undefined prerequisite could pass solo compilation. Review could truncate the input for a new file without reporting the incomplete scope. The canonical review and ship instructions also disagreed with the deployed closure gate.

## Decision

- Plan-backed teamwork checks for explicitly parallel nodes and valid write sets. Manifest existence is checked before worktree creation or broker initialization.
- Solo checks prerequisite IDs against the compiled DAG. Unknown IDs fail before milestone execution.
- Review reports how many bytes it read from each untracked text file. Truncation blocks approval. Ship keeps requiring a signed, current `APPROVED` receipt. Review may return exit zero with `APPROVED_WITH_NOTES`.
- Debug executes repeated commands in the requested project and identifies insufficient observations and runner failures. The manual workflow reports unknown checklist fields.
- The scaffold selects Python and skill validation gates and marks artifacts that need an explicit verification command.

## Verification

The public CLI fixture runs in a disposable Git repository. It checks review-to-ship receipt freshness, plan compilation, structured results from the workflow branches, and preservation of the signed receipt and draft after a blocked ship dry-run. Worker completion and the checkout-wide quality gates have separate evidence.
