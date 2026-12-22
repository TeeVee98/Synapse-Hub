<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0084 — Case identity, evidence history and release decisions

## Context

ADR-0083 introduced deterministic file-level planning, execution and read-only review for pytest and Playwright suites. When parsing JUnit XML, `qa_evidence._case` stripped bracketed parameter suffixes and `qa_execution._run` discarded raw XML immediately after parsing. Parameterized variants sharing a test name could collapse into one record, retries could overwrite or obscure first-attempt failures, and per-case timing was not retained for stability analysis or risk ranking.

## Decision

1. **Versioned logical case identity (`v1`).** Define each test case by project identifier, engine (`pytest` or `playwright`), canonical project-relative path, suite or class name, full title, parameter token and repeat index. Keep execution environment, source revision and attempt number outside the logical `case_id` so the same test can be tracked across revisions while cohorts stay separated by `env`, `revision` and producer trust inside `CaseKey`.
2. **Pre-truncation parameter privacy.** Derive parameter tokens before truncating display labels. Accept explicit safe public parameter IDs (`id:<safe>`). Otherwise hash raw parameter strings with a project-scoped HMAC-SHA256 secret stored at `.synapse/runtime/qa/.identity.key` (`hmac:<20hex>`), created only during explicit write operations. Never persist raw parameter literals, console logs or failure messages. Read-only operations (`plan`, `review`, `history` without `--rebuild`, and MCP) must never create `.synapse` files.
3. **Strict duplicate handling and reviewed aliases.** Reject indistinguishable duplicate case identities in a suite when no retry marker or distinguishing parameter/suite exists. Support test renames only through explicit reviewed alias mappings instead of heuristic matching across titles or ordinals.
4. **Immutable schema 2 reports and disposable SQLite index.** Continue reading legacy schema 1 reports as file-only evidence without mutating them. Write new runs atomically as immutable schema 2 JSON reports with envelope metadata (`project`, `env`, `revision`, `producer`, `trust`, `started_utc`, `payload_digest`, per-case `attempts` and separate `runner_duration_ms`). Project verified reports into `.synapse/runtime/qa/history.sqlite3` with deduplication key `(project, revision, run_id, case_id, env, attempt)`, rejecting conflicting replays and allowing full reconstruction via `qa history --rebuild`.
5. **Non-binding stability statistics and release separation.** Compute flakiness strictly from comparable first attempts within the same `(case_id, env, revision, trust)` cohort, reporting support, failure count, outcome flips, Wilson 95% confidence interval, per-case duration percentiles (`p50_ms`, `p95_ms`) and explicit retry conflicts. Never auto-quarantine or suppress a test, never let a later green retry erase a failed attempt, and keep future predictive ranking separate from deterministic release eligibility decisions.

## Consequences

Parameterized cases, identical titles across suites and repeated runs are tracked independently without leaking raw test inputs or sensitive failure text. Legacy schema 1 evidence and read-only MCP clients remain compatible. Because SQLite is a disposable derived index, deleting or corrupting it can be recovered by replaying verified JSON reports. Earlier schema 1 reports cannot reconstruct erased parameters and remain scoped at file level.

See [QA workflow](../guides/QA_WORKFLOW.en.md) and [ADR-0083](ADR-0083-project-qa-workflow.md) for CLI usage and baseline execution constraints.
