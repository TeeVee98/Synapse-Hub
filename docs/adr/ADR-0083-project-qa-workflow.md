<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0083 — Local test planning and evidence review

## Context

QA engineers can already inspect impact, lint scripts and run quality gates. Comparing a real test failure with a previous outcome still requires joining runner output, changed paths and separate triage notes.

## Decision

Expose a single `qa` command through the existing CLI catalog. Keep planning deterministic. Combine the existing impact graph with the latest observation per file from the last 30 project runs. A weight changes queue order only. Never filter out a failed, blocked or flaky test on that basis.

Use one trusted local runner invocation per file. Compare its source digest with the plan before execution. A clean process and consistent JUnit evidence with all tests passing are both required for a pass. Use the Hub XML reader, cap each input and the combined record at 8 MiB, and discard raw XML and console logs after parsing. Persist a normalized report with the source and XML digests. Store feedback separately and never let it rewrite a verdict.

The MCP tool reads the active workspace only. A caller cannot choose an arbitrary root, launch a test or submit feedback over this tool. Manual classification and execution require explicit CLI actions.

## Consequences

No model key, network service or new package dependency is needed for planning or review. The project supplies its test engines. Per-file execution makes evidence attributable and timeout behavior predictable at the cost of repeated runner startup and per-file fixtures. Review tracks files by path, so renames start a new history. A content digest detects accidental edits and does not authenticate the author. Keep reports in the same trusted workspace as the source.

See [QA workflow](../guides/QA_WORKFLOW.en.md) for usage and failure policy.
