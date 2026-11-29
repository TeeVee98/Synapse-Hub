<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0042: Release evidence for the seven workflows

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-11-29
- **Related decision:** [ADR-0041](./ADR-0041-seven-workflow-handoffs.md)

## Decision

- Exercise the seven public commands both from the checkout and from an installed CLI. The configured acceptance matrix covers Linux, macOS and Windows. A scorecard may cite only lanes with artifacts at the candidate commit.
- /solo checks prerequisite verification for a filtered strict run. /review records scope dispositions and blocks a moving snapshot. /ship binds reused DoD evidence to the repository, review snapshot, mode and tier.
- A DoD result labeled SKIPPED does not provide DoD evidence. A synthetic CPU benchmark stays separate from real HTTP load evidence. HTTP loopback measures a named local fixture and supports claims about that workload.
- Preserve drafts after a refused cleanup. Repeating harvest for the same plan content reuses archived calibration and the architectural decision record.

## Local evidence

The macOS checkout exercised real local pytest worker processes and the HTTP loopback fixture. The CI configuration defines Linux and Windows jobs that will produce separate evidence when the candidate runs remotely.

<!-- closure-id: c14b74ffe3d27ac3fa596164d091f6c6fd887b6ac4da72e6a5e8f8bb8dea151f -->

## Closure evidence

- Strict review approved the complete 31-file candidate `3517c28` with no findings and verified /solo provenance for M1–M16.
- Hub Impact DoD passed on the candidate with 10 direct passes, 1 heuristic pass, 0 skipped gates, and 255 tests. The milestone receipts record live mutation separately.
- Gate 10 measured 60 loopback HTTP requests at concurrency 4. P95 was 15 ms and the error rate was 0%. This evidence covers the local fixture.
- The installed CLI acceptance suite passed on macOS. Linux and Windows remain configured CI lanes awaiting execution evidence.
- Plan calibration records the reviewed commit range and archives one memory snapshot under this decision's closure ID.

## Windows command portability follow-up

- Generated Windows Python gates use the quoted interpreter that created the plan. This selects the active virtual environment for compilation, pytest, and skill validation. Regenerate the gate after moving the plan to a machine with a different interpreter path.
- Debug uses the same Windows argument parsing for execution and pytest exit-code classification. It removes surrounding executable quotes, preserves literal backslashes, and selects bare executable names from PATH before starting the child process.
- Candidate `e9a8b3a` passed the local Ubuntu 24.04 and Windows 11 acceptance runs with 58 source tests, 23 installed-client tests, and 36 supplemental tests on each VM. The three previously failing Windows cases passed. GitHub-hosted lanes were outside this run.
- Fresh strict review found zero issues and verified the signed solo evidence. The final Hub Impact check on the reviewed candidate passed 11 gates with no skips, including one heuristic gate.
