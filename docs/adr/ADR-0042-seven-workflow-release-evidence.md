<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0042: Release evidence for the seven workflows

- **Status:** Accepted
- **Date:** 2026-11-29
- **Related decision:** [ADR-0041](./ADR-0041-seven-workflow-handoffs.md)

## Decision

- Exercise the seven public commands both from the checkout and from an installed CLI. The configured acceptance matrix covers Linux, macOS and Windows. A scorecard may cite only lanes with artifacts at the candidate commit.
- /solo checks prerequisite verification for a filtered strict run. /review records scope dispositions and blocks a moving snapshot. /ship binds reused DoD evidence to the repository, review snapshot, mode and tier.
- A DoD result labeled SKIPPED does not provide DoD evidence. A synthetic CPU benchmark stays separate from real HTTP load evidence. HTTP loopback measures a named local fixture and supports claims about that workload.
- Preserve drafts after a refused cleanup. Repeating harvest for the same plan content reuses archived calibration and the architectural decision record.

## Local evidence

The macOS checkout exercised real local pytest worker processes and the HTTP loopback fixture. The CI configuration defines Linux and Windows jobs that will produce separate evidence when the candidate runs remotely.
