<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0093: Unified Web Portal Consolidation & Legacy Template Retirement

- **Status:** Accepted
- **Date:** 2026-12-26
- **Deciders:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Related:** [ADR-0059](ADR-0059-cli-dx-stratification-init-wizard-and-roi-dashboard.md), [ADR-0068](ADR-0068-pr-annotations-sarif-docs-site-and-homebrew-tap.md), [ADR-0071](ADR-0071-three-phase-workspace-and-layout-consolidation.md)

## Context

Synapse Hub accumulated multiple overlapping web surfaces over prior releases:
- Unified Observability Portal (`tools/dashboard/serve_dashboard.py`),
- Classic Interactive QA Mission Control (`tools/contrib/ui_server.py` + `templates/ui/index.html`),
- Standalone HTML Welcome page (`tools/contrib/welcome_page.py` + `templates/welcome.html.tmpl`),
- Pre-rendered static HTML files in `reports/` (`WELCOME.html`, `PROJECT_DASHBOARD.html`, `EXECUTIVE_ROI_DASHBOARD.html`) carrying outdated "10 Quality Gates" copy alongside the dynamic 11-gate portal.

Maintaining separate HTML/CSS/icon templates caused gate-count drift, design-sync overhead, and pushed the npm package P2 budget over limit (`802/800` files after `9b3820eb`).

## Decision

Adopt **Branch B: Three Non-Overlapping UI Surfaces + Thin Compatibility Adapters**:

1. **Public Documentation:** VitePress docs site (`website/`).
2. **Primary Interactive App:** Synapse Studio desktop app (`desktop/`).
3. **CLI Web Portal & Offline Export:** Single Unified Observability Portal (`tools/dashboard/serve_dashboard.py`) with an integrated Executive ROI tab (`tab-roi`, helpers hosted in `tools/contrib/roi_history_analyzer.py` and re-exported via `tools/dashboard/__init__.py`) and single-file offline export (`--export <path> --mode hub|target|roi --lang vi|en`).
4. **Strict Acyclic Imports:** Keep dependency direction strictly `dashboard_generator -> serve_dashboard -> tools.dashboard -> roi_history_analyzer`.
5. **1-Cycle Backward-Compatible Adapters:**
   - `tools/contrib/ui_server.py` serves the Unified Portal HTML by default on `/` and `/index.html`, delegates portal interactive routes cleanly to `DashboardHTTPHandler`, keeps legacy `/api/status`, `/api/trends`, `/api/run`, `/reports/*` (loopback-bound with path-traversal and CORS guards), and treats `--portal` as a deprecated no-op alias warning on `stderr`.
   - `tools/contrib/dashboard_generator.py` Hub mode delegates to `export_unified_portal_html` (Target mode untouched) and emits a deprecation notice on `stderr`; ROI mode emits a deprecation notice while preserving existing ROI HTML generation.
   - `tools/contrib/welcome_page.py` delegates `generate_welcome_html` to the Unified Portal overview HTML while preserving `is_first_run`, `mark_first_run_completed`, `write_welcome_page`, and `--wizard`.
6. **Retire Duplicate Templates & Stale Reports:** Remove `templates/ui/index.html`, `templates/welcome.html.tmpl` (plus their entries in `scripts/sync_design.py` and `scripts/sync_icons.py`), and stale `reports/{WELCOME,PROJECT_DASHBOARD,EXECUTIVE_ROI_DASHBOARD}.html`, restoring the npm P2 package budget to `800/800` files without modifying `package.json`.

## Consequences

- **Positive:** Single source of truth for dynamic 11-gate telemetry and honest provenance (`LIVE_ARTIFACT` / `UNVERIFIED`); integrated Executive ROI tab; exact `800/800` npm file budget; zero architectural import cycles; zero regressions for legacy CLI/Python callers during the deprecation cycle.
- **Negative / Trade-offs:** Legacy adapters remain for one major release cycle emitting `stderr` deprecation notices before eventual removal.
- **Verification Gates:** `arch_boundary_guard.py` (`0` cycles), `npm_package_budget_sentinel.py` (P2 limits in ADR-0057, up to 1,200 files), `cli_schema_sentinel.py` (`0` drifts), `check_version_sync.py` (`31/31` match), `sync_design.py --check`, `sync_icons.py --check`, and live dynamic mutation testing (`>= 80%`) on `tools/contrib/roi_history_analyzer.py`.
