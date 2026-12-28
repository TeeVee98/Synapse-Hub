<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0091: Compatibility Matrix Engine (PICT-Grade Pairwise Core, Feature/Sprint Workflow & Lightweight Reporting)

- **Status:** Accepted
- **Date:** 2026-12-24
- **Author:** Thế Vị (@TeeVee98)

---

## 1. Context

Synapse Hub previously shipped a minimal 179-line greedy pairwise script (`tools/api/pairwise_generator.py`) that could only enumerate 2-way combinations from raw parameter dicts. It lacked:

1. Declarative constraint solving (e.g., `IF [Browser] = "safari" THEN [OS] IN {"macos", "ios"};`), 3-way conflict detection, `t`-way strength, sub-models, seed rows, weights, and negative-value isolation.
2. Feature-driven multi-platform planning across Web, Mobile App, and Desktop App with mandatory user approval before applying rules.
3. Distinct, justified per-sprint matrix slicing tied to impacted features instead of running an arbitrary static list.
4. Runnable configuration emitters (`playwright.config.ts`, GitHub Actions, GitLab CI, Appium W3C profiles, Desktop runner profiles) and lightweight pass/fail matrix reporting.

Hard Hub packaging constraints also applied:
- Zero external runtime dependencies (`pyproject.toml` `dependencies = []`).
- `tools/TOOL_INDEX.json` budget is `< 12,288` bytes (currently `11,807` bytes — only `481` bytes headroom).
- At the time of this decision, the npm package used 793 of 800 file slots. ADR-0057 now sets the P2 limit at 1,200 files.
- `tests/core/test_cli_dx_namespaces.py` pins legacy CLI alias count at `77`.

---

## 2. Decision

Extend the existing `agent-qa lab pairwise` command (`tools/api/pairwise_generator.py`) with subcommands (`analyze`, `approve`, `sprint`, `emit`, `report`) backed by two zero-dependency private library modules inside `tools/api/`:

1. **`tools/api/_pairwise_core.py` (no `ArgumentParser`):**
   - Safe recursive-descent constraint DSL parser supporting both Microsoft PICT bracketed syntax (`IF [OS] = "iOS" THEN [Browser] = "Safari";`) and unbracketed shorthand (`IF os = "ios" THEN browser = "safari"`), strictly prohibiting `eval`/`exec` and capping nesting depth (`max_depth=32`) and tokens (`256`).
   - Deterministic constraint-aware IPOG solver with bounded CSP backtracking (`node_budget`) to prevent 3-way conflict traps, distinguishing unextendable pairs (`excluded_pairs_count`) from globally unsatisfiable models (`UnsatisfiableConstraintError`).
   - Supports `t`-way strength, sub-models, tie-break weights, Tier-1 seed rows, negative-value isolation (at most 1 negative value per row), deterministic `rng_seed`, and an optional `--backend auto|stdlib|pict` adapter using `shutil.which("pict")`, `tempfile.TemporaryDirectory()`, and `subprocess.run(..., shell=False, timeout=30)`.
   - Four-step gated workflow:
     - `analyze`: detects Web / Mobile / Desktop stack and feature risks, emitting an **unapproved proposal** with per-cell rationale (`why_selected`). Never writes config files.
     - `approve`: computes a canonical SHA-256 fingerprint and locks `.synapse/compat_baseline.json`.
     - `sprint`: slices an approved baseline strictly to features impacted in a sprint (via `--features` and/or `--changed-files`), keeping Tier-1 cells for touched features while deterministically rotating Tier-2/Tier-3 secondary cells by `sha256(sprint_id:cell_id)`.
2. **`tools/api/_compat_io.py` (no `ArgumentParser`):**
   - Fail-closed emitters (`emit_configs`): verifies approval and canonical SHA-256 integrity (`ApprovalRequiredError` -> exit code `2`) before writing confined outputs.
   - Hybrid execution target model: distinguishes fast Linux `playwright:webkit` from real `native:safari` (`macos`/`ios` only), maps mobile cells to `appium:xcuitest` / `appium:uiautomator2`, and maps desktop cells to `desktop:windows` / `desktop:macos` / `desktop:linux` with `arch` and `dpi_scale`.
   - Emits `playwright.config.ts` (sets `project.name = cell.cell_id` plus `metadata.compatCellId` so both JUnit XML and Playwright JSON correlate reliably), SHA-pinned GitHub Actions YAML, image-pinned GitLab CI YAML (explicit runner tags for non-Linux cells), W3C Appium 2.x capabilities (`${ENV_VAR}` placeholders only), `desktop-matrix.json`, and `compat-matrix.md`.
   - Lightweight pass/fail report aggregator (`aggregate_matrix_report`): ingests Playwright JSON (recursive suites), JUnit XML (XXE-safe `tools.core.safe_xml.safe_fromstring` with 8 MB bound), and Appium/generic JSON; applies SHA-256 file deduplication, 3-tier `cell_id` matching, `unmapped_files` reporting, `MISSING` detection for unexecuted planned cells, `--merge sum|latest` (default `sum`), and `top_failures <= 5`. Default output is compact JSON + Markdown; HTML heatmap (`--html`) is opt-in, XSS-escaped, and passes `MechanicalUIGate` (`>= 4.5:1` contrast).
3. **`tools/api/pairwise_generator.py` (hybrid CLI):**
   - Preserves the exact first docstring line (`TOOL_INDEX.json` parity), legacy root flags (`--params`, `--json`), legacy JSON key `"total_2way_pairs"`, and legacy Python functions `generate_all_pairs` / `generate_pairwise` (accepting scalar `str | int | float | bool`).
   - Uses distinct subparser variable names (`p_analyze`, `p_approve`, `p_sprint`, `p_emit`, `p_report`) and `default=argparse.SUPPRESS` on subcommand `--json` flags for clean `cli_schema_sentinel.py` AST extraction.

---

## 3. Consequences

- **Zero index/alias bloat:** `TOOL_INDEX.json` grows by `0` bytes, `cli_specs.json` and `docs/CLI_REFERENCE*.md` require zero edits, and the 77 legacy CLI aliases remain untouched.
- **Minimal package footprint:** Adds only 2 Python files under `tools/api/` (NPM `p2` moves from `793` to `795 / 800`, retaining 5 slots of headroom).
- **Zero runtime dependencies:** Works completely offline on macOS, Linux, and Windows while optionally accelerating via Microsoft `pict` when installed locally.
- **Strict governance:** Unapproved proposals and tampered baselines cannot emit configs; unexecuted Tier-1 cells are surfaced as `MISSING` and fail quality gates.
