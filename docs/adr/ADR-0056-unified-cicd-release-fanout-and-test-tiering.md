<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0056: Unified CI/CD Release Fan-Out, Fast/Slow Test Tiering & E2E Sharding

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-13
- **Author:** Thế Vị (@TeeVee98)
- **Supersedes / Extends:** Release workflows (`publish_npm.yml`, `publish_pypi.yml`, `docker.yml`, `build_binaries.yml`, `publish_vscode.yml`), `validate_skills.yml`, `ci_quality_gates.yml`

---

## 1. Context & Measured Bottlenecks (v5.5.1 / HEAD `187cc6a`)

Empirical inspection of GitHub Actions runs on `v5.5.1` (`accb3a0`) and `main` (`187cc6a`) revealed five structural bottlenecks driving release wall-clock times to **17m 42s** (triggering `hub_publisher.py`'s 720s / 12m timeout) and main CI runs to **20m 32s**:

1. **4x-5x Redundant Execution of 4,254 Tests per Tag Push:**
   - `publish_npm.yml` ran `verify_all.py --mode hub --parallel` (Gate 7 = full 4,254 tests) AND immediately executed `pytest tests --ignore=tests/aut_api ... --cov=tools` sequentially in the same job (2 full runs inside one workflow -> 17m 42s).
   - `publish_pypi.yml` (11m 27s) and `docker.yml` (12m 09s) triggered independently on `tags: ['v*']` and re-ran the full 4,254-test suite in parallel.
   - `publish_pypi.yml` lacked an explicit `pytest -n auto --dist loadfile` invocation (`uses_xdist=False`).
   - `build_binaries.yml` and `publish_vscode.yml` ran directly on `tags: ['v*']` without waiting for verification gates.
2. **Unused `slow` Pytest Marker (`0/389` files):**
   - `pyproject.toml` declared `slow: Slow subprocess/packaging/integration test marker`, yet 0 of 389 test modules carried it while 69 modules spawned heavy subprocess/packaging/wheel/venv workloads.
   - `validate_skills.yml` executed all 4,254 tests unsharded on `windows-latest`.
3. **Playwright E2E Concurrency & Uncached Browser Downloads:**
   - `ci_quality_gates.yml` capped `e2e-crm-suite` at `max-parallel: 2` across 4 shards (2 sequential waves; Shard 4/4 took 10m 00s) and re-downloaded Chromium, Firefox, and WebKit on every shard.
4. **OIDC Trusted Publishing Platform Constraint:**
   - **PyPI Trusted Publishing (PEP 740 OIDC)** does not permit `pypa/gh-action-pypi-publish` inside a `workflow_call` reusable workflow; the publish job must live directly in the top-level workflow file.
   - **NPM Trusted Publishing (OIDC)** validates the filename of the top-level calling workflow (`release.yml`), not the reusable workflow.

---

## 2. Architectural Decision

1. **Single Tag-Triggered Release Orchestrator (`release.yml`) + Reusable Verification (`_reusable_verify_suite.yml`):**
   - `.github/workflows/release.yml` is the **sole** workflow triggered by `push: tags: ['v*']`.
   - It invokes `.github/workflows/_reusable_verify_suite.yml` **once** per tag:
     - `static-and-fast-unit`: 11 Quality Gates (`--fast`), author/version/lockfile guards, Node native unit tests, and Fast Unit pytest (`-m "not slow"` with `-n auto --dist loadfile --cov=tools`).
     - `slow-packaging-suite` (parallel 2-way shard): Slow Packaging/Subprocess pytest (`-m "slow" --shard-index 1|2 --shard-total 2 -n auto --dist loadfile --cov=tools`).
     - `coverage-and-receipt`: combines all 3 coverage shards (`coverage combine && coverage report --fail-under=80`) and emits a commit-bound `reports/dod_verification_receipt.json` artifact (`if-no-files-found: error`, `retention-days: 7`).
   - Once `verify-release` succeeds, `release.yml` fans out in parallel to:
     - **Inlined top-level OIDC publish jobs:** `publish-npm`, `publish-pypi` (PEP 740), `publish-vscode`, plus `publish-github-packages` and `create-release` (attaching SBOM, archives, checksums, and cross-platform binaries).
     - **Reusable downstream workflows:** `docker.yml` (`verified_by_release: true`, skipping redundant 4,254-test re-run while preserving `verify`/`build-and-push` and PR/dispatch fail-closed gates) and `build_binaries.yml`.
   - Existing `publish_npm.yml`, `publish_pypi.yml`, and `publish_vscode.yml` are retained as `workflow_dispatch`-only manual recovery workflows with single-pass verification and explicit `pytest -n auto --dist loadfile` (`uses_xdist=True`).

2. **Deterministic AST Fast/Slow Test Tiering & Zero-Dependency Sharding:**
   - Added `tools/core/pytest_tier_classifier.py` (read-only AST classifier + LPT file-grouped sharder) and hooked `tests/conftest.py` (`tryfirst=True` auto-marking + `trylast=True` post-filter `--shard-index`/`--shard-total` plugin).
   - Verified 100% disjoint partition across the Hub suite (`191` fast files / `1,797` pure unit tests executing in `16.68s` + `197` slow files / `2,468` subprocess/packaging/E2E tests sharded evenly `1,234 / 1,234` = `4,265/4,265`).
   - Extended `tools/core/gates/gate_07_infer_linter.py` with allowlisted `SYNAPSE_GATE7_MARKER` and `SYNAPSE_GATE7_SHARD` env vars (defaulting fail-closed to 100% full suite when unset).
   - Sharded `windows-latest` across 2 parallel legs in `validate_skills.yml` and ordered Fast Unit before Slow on the primary runner.

3. **Playwright E2E Speedup & Release/CI Observability:**
   - Raised `ci_quality_gates.yml` `e2e-crm-suite` `max-parallel` from `2` to `4`, added SHA-pinned `actions/cache` for `~/.cache/ms-playwright`, and added a PR-only `docs_only` fast-path (while keeping 100% full execution on `main`, `workflow_dispatch`, and the RC lane).
   - Updated `tools/core/hub_publisher.py` to monitor `release.yml` with automatic fallback to `publish_npm.yml`.
   - Added `classify_workflow_run_outcomes` and `render_release_slo_markdown` in `tools/report/ci_summary_generator.py` to separate `cancelled_by_superseding_commit` from real failures.

---

## 3. One-Time Pre-Release OIDC Onboarding Checklist (Zero-Downtime)

Before pushing the next `v*` tag, add `release.yml` as an additional Trusted Publisher (both PyPI and NPM allow multiple concurrent Trusted Publishers so existing `workflow_dispatch` entries remain active):

1. **PyPI (`pypi.org/manage/project/synapse-hub/settings/publishing/`):** Add GitHub Publisher `TeeVee98/Synapse-Hub`, workflow `release.yml`, environment `pypi`.
2. **NPM (`npmjs.com/package/@teevee98/synapse-hub/access`):** Add Trusted Publisher `TeeVee98/Synapse-Hub`, authorize direct OIDC publishing for `release.yml` and the manual recovery workflow `publish_npm.yml`.
3. **VS Code Marketplace:** Authorize `release.yml` for OIDC publishing.

---

## 4. Target Release & CI SLOs

| Metric | Baseline (v5.5.1) | Target (Post-ADR-0056) | Enforcement |
| :--- | :---: | :---: | :--- |
| Tag -> First Published Channel | ~11m 27s | `<= 4.0m` | `release.yml` single verify + fan-out |
| Tag -> All Channels Published | ~17m 42s | `<= 5.5m` | Parallel NPM, PyPI, Docker, Binaries, VS Code |
| Fast Unit Feedback (`-m "not slow"`) | N/A (monolithic) | `< 30s` | `pytest_tier_classifier.py` + `conftest.py` |
| Main CI Wall-Clock (`ci_quality_gates.yml`) | 20m 32s | `<= 10.0m` | `max-parallel: 4` + Playwright browser cache |
| Statement Coverage Floor | `>= 80.0%` | `>= 80.0%` (Unchanged) | `coverage combine && coverage report --fail-under=80` |
