<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0036: Skill & Tool Output Truthfulness and Usage Telemetry Contracts

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-11-29
- **Source Plan:** `.synapse/plans/skill-audit-wave1-truthfulness.md`
- **Deciders:** Synapse Hub Autonomous Agent Core & Engineering Team

---

## Context

An empirical audit of Synapse Hub's 57 domain skills, companion runtime tools, and sample custom plugin (`docs/reports/skill-audit-2026-11-29.vi.md`) identified six high-priority truthfulness and execution-safety defects violating Universal Invariant 2 (Truth Anchor — Zero Fake Passes):

1. **Host-Wide Process Termination (`katalon-cli-runner`):** Cleanup snippets used unscoped `pkill -f chromedriver` / `pkill -f katalon` and unfiltered Windows `Get-Process` stops that could kill sibling CI jobs on shared runners, while three bundled reference documents were unlinked.
2. **Simulated False Certification (`browsergym_eval.py` / `web-agent-gym-benchmarking`):** Offline simulated runs emitted `certification: "APPROVED"` and `database_assertion_pass_rate: 1.0` without launching a browser or querying a database.
3. **Heuristic vs. Mutation Conflation (`mipro_assertion_tuner.py` / `mipro-prompt-compiler` / `assertion_optimizer.py`):** Offline heuristic screening emitted `optimized_mutation_score`, `evaluate_with_mutator` defaulted to `0.85` when `total_mutants == 0`, `evaluate` approved screened-only artifacts, and `assertion_optimizer.py::run_tune_cmd` read stale keys (`best_score`, `best_instruction`).
4. **Zero-Default INP False Passes (`web-vitals-and-performance-profiler`):** Pattern B defaulted unmeasured interaction durations to `0` (`|| 0`) before asserting `< 200ms`, allowing 0-sample runs to pass silently.
5. **Zero-Default Missing k6 Percentiles (`k6_analyzer.py` / `backend-load-and-stress-patterns`):** Omitted percentiles (especially `p(99)`, which k6 omits by default) were coerced to `0.0 ms`, silently passing SLA thresholds.
6. **Overstated Syntax Validation & Silent Mock Fallback (`swe_qa_aci.py` / `qa-aci-interface` & `sample-custom-plugin`):** Bracket balancing emitted `"SYNTAX_VALID"` on invalid JavaScript (`const = 1;`) and TypeScript files; the sample custom security-headers plugin pointed to a broken fixture path and silently fell back to compliant mock headers when `--headers` was missing.

---

## Decision

We adopt a **Fail-Closed Truth Anchor** contract across all Hub skills, CLI tools, and regression gates (Waves 1–4):

1. **Run-Scoped Process Isolation (`katalon-cli-runner`):** All process cleanup documentation and harnesses MUST scope termination to the run-owned POSIX process group (`setsid` + `kill -- -$PGID`) or Windows child PID tree (`taskkill /PID ... /T /F`), and link all bundled reference docs.
2. **Explicit Execution Mode & Certification Separation (`BrowserGymVerdictDTO`):** Simulated dry-runs emit `execution_mode="simulated"`, `certification="SIMULATED_ONLY"`, `observed_dom_checks=0`, `observed_db_checks=0`, and `database_assertion_pass_rate=None` — never `APPROVED`. Live certification requires `--live-browser --base-url` (and SQLite `--db-path` verification), failing closed with `unavailable` or `REJECTED` whenever runtime, DOM, or DB checks fail.
3. **Heuristic Screening vs. Measured Mutation Separation (`MiproCompileReceiptDTO`):** Offline `compile_module` emits `measurement_kind="heuristic_screening"`, `heuristic_screening_score`, `mutation_score=None`, `mutation_status="UNMEASURED"`, and `certification="SCREENED_ONLY"`. `evaluate` and `evaluate_with_mutator` fail closed whenever `applicable_mutants == 0` (zero hardcoded score fallback) and grant `APPROVED` strictly on `MEASURED` live mutation runs.
4. **Positive-Sample & Present-Metric Guards (`WebVitals`, `K6LatencyMetricsDTO`):** Lab INP checks initialize `maxDuration` to `null` and fail closed with `UNMEASURED_INP` when `observedCount === 0`. `k6_analyzer.py` preserves `None` for absent percentiles, records `missing_metrics`, renders `N/A (missing)`, and fails SLA evaluation whenever a configured threshold targets an absent metric.
5. **Tiered Syntax Verification (`AciSyntaxVerdictDTO`):** `SweQaAci` distinguishes `ast_parser` (`.py`), `json_parser` (`.json`), `node_check` (`.js`/`.mjs`/`.cjs` via `node --check` on unique temp files with a 5s timeout), and `bracket_balance_only` (`.ts`/`.tsx`/`.groovy`/`.java` or missing Node), never returning `SYNTAX_VALID` from bracket balancing alone.
6. **Fail-Closed Plugin Inputs (`PluginHeaderAuditDTO`) & Usage Telemetry Baseline:** Sample plugins MUST exit non-zero (`2`, `status="INPUT_ERROR"`) on missing/unreadable `--headers` inputs, reject blank header values as `EMPTY_VALUE`, and align skill claims strictly to implemented behavior. Cross-tool truthfulness regression pairs are locked in `tests/design/test_skill_contract_truthfulness.py` and canonical skill digests are synchronized in `skills-lock.json`.

---

## Consequences

- **Positive:** Eliminates silent false-green exits across benchmark, mutation, performance, syntax, and plugin workflows; protects concurrent CI runners from host-wide process kills; establishes deterministic contract regression tests covering simulated vs. live, heuristic vs. measured, and missing vs. valid fixtures.
- **Trade-offs:** Downstream scripts or CI jobs relying on legacy false-green defaults (such as k6 summaries lacking `p(99)`, screened-only MIPRO modules passed to `evaluate`, or missing plugin `--headers` flags) now fail closed and must supply explicit observed inputs (`summaryTrendStats`, live mutation receipts, or valid fixture paths).
