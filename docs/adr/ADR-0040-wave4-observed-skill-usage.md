<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0040: Observed Skill Usage by Release Window

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-11-29
- **Source Plan:** `skill-audit-wave4-usage-telemetry.md`
- **Related decision:** [ADR-0036](./ADR-0036-skill-truthfulness-and-usage-telemetry.md)

## Context

A router recommendation establishes which skill was applicable. Whether an agent read that skill and whether its output passed a check require separate observations. Existing session records describe token usage and repair time and can lack all three observations.

## Decision

Append optional skill fields to the existing ledger record, preserving its 18 positional parameters. Represent recommendation, read and check completion with `observed_true`, `observed_false` and `unobserved`. Store the output result as `PASS`, `FAIL` or `unobserved`. The router records a recommendation and the skill version only when telemetry is explicitly enabled.

| Metric | Numerator | Denominator |
|---|---|---|
| Usage rate | Recommended tasks with an observed read | Recommended tasks with an explicitly observed read or non-read |
| Output pass rate | Completed checks with an explicit pass | All explicitly completed checks |
| Observation coverage | Records identifying a skill with at least one observed step | All records in the selected window |

Report the counts alongside the rates, both overall and by skill ID and version. A zero denominator yields `null` for either rate. An empty window has zero observation coverage. A legacy record without a release label contributes to the all-window coverage denominator. Each ledger row represents one recorded task or run.

## Consequences

An unobserved read leaves the usage denominator unchanged. A completed check with an unknown result contributes only to the checked count. Skill-only records leave token and repair-time statistics intact. Writers hold the ledger lock across the read, append and atomic replacement, using a unique temporary filename for each write.

## Verification

Strict plan review approved all six implementation files and verified the four milestone Red receipts. The telemetry, token estimator and router regression suites passed 88 tests, including the held-out Vietnamese router suite. Eight concurrent writers preserved all 24 records. Live mutation killed 18 of 20 telemetry mutants, and the metric tests caught four additional changes to the rate and coverage formulas. The Purple audit passed.

The worktree passed the Hub impact gate with nine direct passes, one static heuristic and one skipped performance gate because the checkout had no HTTP load-test artifact.
