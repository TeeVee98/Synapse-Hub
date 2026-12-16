<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0059: CLI DX Stratification (14 Core + 4 Namespaces), Interactive `init` Stack/CI Wizard & 100% Local Executive ROI Dashboard

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-13
- **Author:** Thế Vị (@TeeVee98)
- **Deciders:** Synapse-Hub Core Architecture (`/solo` Tier-2 Deep Super-Plan Execution)
- **Extends:** `docs/adr/ADR-0023-synapse-hub-v5-polyglot-ast-lsp-overhaul.md`, `docs/adr/ADR-0057-npm-package-footprint-and-git-hygiene-budget.md`, `docs/adr/ADR-0058-cli-cold-start-latency-fast-path-and-lazy-dispatch.md`

---

## 1. Context & Problem Statement

An empirical Developer Experience (DX) audit of Synapse-Hub `v5.5.4` (commit `9f10246504cd`) scored **6.7/10**, identifying five concrete friction points across the CLI surface and onboarding experience:

1. **Flat 245-Name Full Help & Alias Dilution:** `tools/core/cli_specs.json` exposed `168` canonical commands and `77` aliases (`245` accepted names) in one flat argparse positional wall on `--help --all`, obscuring canonical names and confusing daily commands with Hub-internal tooling.
2. **Missing Domain/Namespace Taxonomy & Stale Counts:** `lab --list` listed `153` ungrouped specialist commands, while `tools/core/cli.py::_CLI_FALLBACK_HELP` still advertised hardcoded `"~180"` commands.
3. **Incomplete Manual CLI Documentation:** `docs/CLI_REFERENCE.md` covered only ~52 rows manually instead of 100% of canonical commands.
4. **Minimal `init` Onboarding:** `init` was a passive alias for a 4-question Excel-template JSON prompt without stack auto-detection or ready-to-run CI workflow generation.
5. **Missing Executive ROI Visibility:** Tech Leads and QA Managers lacked a zero-network, 100% local executive report quantifying fake passes blocked, hard sleeps removed, and secret leaks prevented across Git commit history.

At the same time, two strict existing architectural budgets constrained the solution:
- **ADR-0057 NPM Footprint Ceiling:** `@teevee98/synapse-hub` already sat at **`500 / 500` packed files** (where `tools/core/` is packed into npm and `tools/contrib/` is excluded).
- **ADR-0058 CLI Cold-Start Latency SLO:** `node bin/agent-qa.js --help` must remain zero-Python (`p50 <= 100ms`), and `tools/core/cli.py` must preserve PEP 562 lazy dispatch.

---

## 2. Governing Architectural Rulings

- **Ruling 1 — Single-Source Command Metadata & 14 Core CLI + 4 Explicit Namespaces (`tools/core/cli_specs.json`, `tools/core/cli.py`, `tools/core/cli_help_parser.py`, `bin/agent-qa.js`):**
  - Enriched every command in `tools/core/cli_specs.json` with `namespace`, `domain_group`, `tier`, `audience`, `alias_policy`, `summary_en`, `summary_vi`, `examples`, and `engine`, deriving `allowed_subcommands` (`249` accepted names = `172` canonical + `77` aliases) deterministically with zero conflicts.
  - Promoted Core CLI to **14 daily commands** (`lint`, `fix`, `verify`, `mutate`, `distill`, `analyze`, `export-excel`, `scaffold-tc`, `mcp-serve`, `lsp`, `doctor`, `new`, `init`, `roi`) and organized non-core commands into **4 explicit namespaces**: `hub` (`20`), `admin` (`22`), `eval` (`14`), and domain-grouped `lab` (`95` across `qa`, `test`, `api`, `perf`, `security`, `agent`, `report`, `integrations`).
  - Redesigned default `--help` to be concise and task-oriented (14 Core + 4 Namespaces with live metadata counts + `"I want to..."` recipes); converted `--help --all` to canonical namespace-grouped output while isolating the `77` aliases to per-command `"Also accepted:"` and `help --legacy`; added `help --search <term>` and `help --group <group>`; preserved 100% backward-compatible top-level alias execution and Node zero-Python fast-path help.
- **Ruling 2 — Automated Bilingual CLI Reference & Drift Sentinel (`tools/lint/cli_schema_sentinel.py`, `docs/CLI_REFERENCE*.md`):**
  - Added `validate_cli_metadata_and_docs()` and `--sync-cli-docs` / `--check-cli-docs` so both `docs/CLI_REFERENCE.md` (Vietnamese) and `docs/CLI_REFERENCE.en.md` (English) are 100% generated from `cli_specs.json` with complete canonical tables, 4 Cookbook recipes, and a 1:1 Alias Index.
- **Ruling 3 — Zero-Bloat Interactive `synapse-hub init` Stack/CI Wizard (`tools/core/init_config.py`):**
  - Upgraded `init` (keeping `init-config` as an active alias) directly inside existing `tools/core/init_config.py` (`0` additional npm packed files) to auto-detect **Playwright, Pytest, Cypress, and Katalon**, recommend `starter`/`standard`/`enterprise` profiles, generate `.synapse.json`, and emit pinned GitHub Actions (`.github/workflows/synapse-qa-gates.yml`) or GitLab CI (`.gitlab-ci.synapse.yml`) workflows while preserving `--dry-run`, `--non-interactive`, `--json`, and the Hub CWD Confusion Guard.
- **Ruling 4 — 100% Local, Redacted Executive ROI Dashboard (`tools/contrib/roi_history_analyzer.py`, `tools/core/gates/gate_06_credentials.py`, `tools/contrib/dashboard_generator.py`, `tools/contrib/dashboard_html_renderer.py`):**
  - Exported `scan_lines_for_credentials()` from Gate 6 for zero-drift secret-leak detection without echoing raw secret substrings.
  - Built `tools/contrib/roi_history_analyzer.py` (outside npm-packed `tools/core/`, preserving `500/500` npm files) scanning bounded local `git log` commit diffs (`--max-commits`, `--since`, validated `--branch`, `shell=False`) to quantify fake passes blocked, hard sleeps eliminated, secret leaks prevented, top improved files, weekly trend, and estimated QA hours saved.
  - Wired `synapse-hub roi` and `synapse-hub dashboard --mode roi` to a pure HTML5 + CSS3 + inline SVG Executive ROI Dashboard (zero CDN, air-gapped, XSS-escaped, EN/VI toggle).

---

## 3. Empirical Verification & Certification Receipts

| Verification Gate | Target / Command | Measured Empirical Result |
| :--- | :--- | :--- |
| **CLI DX, Parity, i18n, Init & ROI Suites** | `pytest tests/core/test_cli_dx_namespaces.py tests/core/test_cli_contracts.py tests/core/test_cli_smoke.py tests/core/test_cli_catalog_roles.py tests/core/test_cli_startup_latency.py tests/lint/test_native_js_python_parity.py tests/core/test_init_wizard_ci.py tests/contrib/test_roi_dashboard.py tests/core/test_i18n.py` | **PASSED — `110/110` tests passing** |
| **Live Dynamic Mutation Sentinel (M6)** | `solo_runner.py --mutation --target tools/contrib/roi_history_analyzer.py` | **CERTIFIED_MUTATION — `95.0%` kill score (`19/20` killed, threshold `>= 80.0%`)** |
| **CLI Metadata, Schema & Bilingual Docs Drift** | `cli_schema_sentinel.py --check --json` & `--check-cli-docs --json` | **PASSED — `110` tools checked (`0` drift), `172` canonical / `77` aliases (`249` accepted), `docs_in_sync=True`** |
| **ADR-0057 NPM Footprint Budget** | `npm pack --dry-run --json` | **PASSED — `500/500` packed files (`+0` files), `1.617 MB` tarball (`<= 2.0 MB`), `6.26 MB` unpacked (`<= 8.0 MB`)** |
| **Rule 16 Bilingual Discipline & AI Docs Lint** | `invariant_checker.py --rule 16 --json` & `lint_ai_docs.py` | **PASSED — `0` violations across repository** |

---

## 4. Consequences & Rollback Boundaries

- **Positive:** Newcomers land on a clean 14-command Core CLI + 4 explicit namespaces (`hub`, `admin`, `eval`, `lab`) with keyword/domain discovery, 1-command stack-aware `init` CI setup, 100% synced bilingual CLI docs, and a 100% local Executive ROI Dashboard proving tangible defect prevention from git history.
- **Trade-Offs:** All `77` legacy aliases remain supported at top-level until a future announced deprecation cycle; adding new canonical commands requires updating `cli_specs.json` and running `cli_schema_sentinel.py --sync-cli-docs`.
- **Rollback:** Path-scoped rollback via `git checkout -- tools/core/cli_specs.json tools/core/cli.py tools/core/cli_help_parser.py bin/agent-qa.js tools/lint/cli_schema_sentinel.py tools/core/init_config.py tools/core/gates/gate_06_credentials.py tools/contrib/dashboard_generator.py tools/contrib/dashboard_html_renderer.py docs/CLI_REFERENCE.md docs/CLI_REFERENCE.en.md`.
