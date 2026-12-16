<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0055: Zero-Waiver Strict Mypy, 80% Global Coverage Ratchet & True Control-Flow Nesting Ceiling

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-12
- **Supersedes / Builds On:** ADR-0053 (Hub Maintainability Hardening), ADR-0054 (Zero-Cycle Architecture, Global Strict Mypy & Hermetic Supply Chain)
- **Author:** Thế Vị (@TeeVee98)

---

## Context

After ADR-0054 achieved a 0-cycle dependency DAG (`359/359` modules), 100% hashed cross-platform `requirements.lock` + pinned `Dockerfile`, modular `bin/native-linter.js` (`340` LOC + 4 `bin/lib/*.js`), and global `[tool.mypy] strict = true`, three residual maintainability gaps prevented a genuine **10.0 / 10** score:

1. **Legacy Mypy Waiver Tail (`156` modules):** `pyproject.toml` still carried a `[[tool.mypy.overrides]]` block suppressing strict error codes across 156 legacy `tools.*` modules (`660` hidden strict errors).
2. **Deep Control-Flow Nesting Governance:** Key security and invariant scanners (`tools/lint/invariant_checker.py::check_rule_3_dynamic_waits` and `tools/core/gates/gate_06_credentials.py::gate_6_credential_security`) carried redundant deep nested scanning loops, and no automated AST ceiling existed in tests to prevent future functions from regressing to extreme nesting depths (`>= 10`).
3. **Global Statement Coverage Floor (`75.60%` vs `80%`):** Several CLI orchestrators, auxiliary contrib/perf/api/runtime tools, and MCP servers remained in the `0%–65%` coverage band, keeping global `tools/` statement coverage below the `80%` enterprise threshold.

## Decision

We execute a monotonic, zero-compromise closure of all three gaps and lock each invariant permanently into `tests/lint/test_maintainability_governance.py`:

1. **Zero-Waiver Global Strict Mypy (`359/359` modules = 100.0%):**
   - Eliminated all `660` strict mypy errors across all 156 legacy waiver modules (explicit PEP-484 `as X` re-exports in facade modules, typed container annotations, type narrowing, removal of dual-import `no-redef` conflicts while preserving `_REPO_ROOT` `sys.path` bootstrap for standalone CLI scripts).
   - Fixed a real latent production bug surfaced by strict mypy in `tools/heal/auto_heal_reflexion.py` (`cache_resolver.record_failed_fix` kwargs `patch=`/`reason=` corrected to `attempted_patch=`/`failure_reason=`).
   - Deleted the entire `tools.*` `[[tool.mypy.overrides]]` waiver block from `pyproject.toml` and added a governance test asserting zero `tools.*` mypy waivers and zero `disable_error_code` entries.
2. **Global Compound Control-Flow Nesting Ceiling (`<= 9` across every function & method in all 359 modules):**
   - Extracted `_scan_file_for_static_sleeps(...)` in `tools/lint/invariant_checker.py` and `_scan_file_for_credentials(...)` in `tools/core/gates/gate_06_credentials.py` (deduplicating fast/full scan loops).
   - Locked a full-AST compound nesting ratchet (`If`, `For`, `AsyncFor`, `While`, `With`, `AsyncWith`, `Try`, `Match`, excluding flat `elif` chains) in `tests/lint/test_maintainability_governance.py` enforcing `0` functions/methods with depth `>= 10` across all `tools/**/*.py`.
3. **80% Global Coverage Ratchet (`75.60% -> >= 80.2%`, `fail_under = 80`):**
   - Added 9 focused, fast, deterministic unit & CLI test suites (`tests/contrib/test_wave1_coverage_uplift.py` through `tests/core/test_wave9_final_80pct_uplift.py`) covering core CLIs, MCP servers, security ledgers, transpilers, performance analyzers, and 0%–65% utility modules with zero fake passes, zero static sleeps, and zero network dependencies.
   - Ratcheted `[tool.coverage.report] fail_under` in `pyproject.toml` from `75` to `80` (`65 -> 70 -> 75 -> 80`) and enforced `fail_under >= 80` in `tests/lint/test_maintainability_governance.py`.

## Consequences

- **Positive:**
  - `mypy tools` verifies **100% (`359/359`)** of production Python modules under pure `strict = true` with **0 waivers** and **0 errors**.
  - Global full-AST compound control-flow nesting depth is mechanically bounded at `<= 9` (`0` functions/methods `>= 10`) across every file in `tools/`.
  - Global `tools/` statement coverage exceeds `80.00%` and is permanently ratcheted at `fail_under = 80`.
  - Every maintainability pillar (architecture DAG, typing, coverage, complexity, supply-chain security, lint, docs parity, and adversarial audit) is now mechanically enforced in CI with zero waivers.
- **Trade-offs:**
  - New `tools/**/*.py` modules must pass strict mypy, keep compound control-flow nesting `<= 9`, preserve `0` circular imports, and maintain global coverage `>= 80.00%` from day one.
