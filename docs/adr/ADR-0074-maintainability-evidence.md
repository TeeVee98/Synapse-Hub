<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0074 — Reproducible maintainability evidence

Proposed for the maintainability branch. Extends ADR-0053.

## Decision

Measure the checked-out tracked Python paths under tools against an immutable commit.
Resolve the revision once, enumerate its tree and request raw Git blobs in a batch.
This preserves deleted files in historical totals and avoids hundreds of Windows
process launches. Include new files in the index before comparing a local candidate.
Run the same Python minor version on both trees.

At 836150d4 the reference inventory is 385 files, 198830 physical lines, 5110
functions, 48 files above 1000 lines and 220 functions above 100 lines.
The 30428 decision nodes include if statements, branching expressions, loops,
match cases, exception handlers and boolean operations. Each function owns its
decisions outside nested scopes. Physical spans include nested declarations.
The markup estimate counts lines of string constants containing both angle
brackets. It can include comparisons and misses some interpolated literals.
Never subtract this estimate from physical totals.

## Consequences

Fingerprint functions spanning at least 15 lines after normalizing the declaration
name. Review grouped matches for generator ownership, signatures and standalone
packaging before considering extraction. Counts alone cannot prove readability
or compatibility. Retain the existing CLI and MCP contracts and exercise them on
each platform. Keep human onboarding evidence distinct from automated checks.

Run `python tools/lint/maintainability_metrics.py --root . --baseline-ref 836150d4 --json`
from the checkout. An absent ref or unreadable source is an error. Archive the
JSON separately from the working tree and record the revision with the report.
