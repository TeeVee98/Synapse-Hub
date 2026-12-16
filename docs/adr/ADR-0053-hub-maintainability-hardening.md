<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0053: Hub Maintainability Hardening, Single-Source Governance & Facade-Preserving Monolith Decomposition

- **Status:** Accepted
- **Date:** 2026-12-12
- **Author:** Thế Vị (@TeeVee98)
- **Baseline Commit:** `ed658b26`

## 1. Context

A comprehensive static and runtime maintainability audit of Synapse-Hub (`6.1/10` baseline at `ed658b26`) identified four structural bottlenecks slowing safe changes:

1. **CI & Dependency Lock Drift:** `requirements.lock` pinned `PyYAML==6.0.3`, `ruff==0.17.3`, `build==1.2.2.post1`, and `wheel==0.45.1` below `requirements-dev.txt` floors, while `requirements-dev.txt` pulled optional heavy ML packages (`dspy-ai`, `textgrad`) via `requirements-extras.txt`. Release and Docker workflows (`publish_npm.yml`, `publish_pypi.yml`, `docker.yml`) installed `requirements-dev.txt` instead of `requirements.lock`, `.gitlab-ci.yml` installed unpinned packages, and `validate_skills.yml` ran `pip-audit` against `requirements-dev.txt` with 6 transitive CVE ignores.
2. **Quality-Gate & Metadata Drift:** `tools/core/verify_all.py` enforces 11 DoD Quality Gates, yet `action.yml`, `docs/guides/MCP_SETUP.md`, `docs/guides/MCP_SETUP.en.md`, `validate_skills.yml`, `docker.yml`, `docker-compose.yml`, and `docs/reports/PROJECT_HEALTH_REPORT.md` still contained stale `10 Quality Gates` labels; `pyproject.toml` carried a `60.00%` comment conflicting with `fail_under = 70`; and `models_manifest.json` remained at `5.0.0` vs Hub `5.4.2`.
3. **High Change Cost in >3,000 LOC Monoliths & Eager Facade:** Three core orchestration/planning modules exceeded 3,000 LOC (`super_plan_engine.py`: 3,425; `solo_runner.py`: 3,155; `plan_review_auditor.py`: 3,107, with no dedicated unit test file), and `synapse/__init__.py` eagerly imported all 13 `tools.*` subpackages at module import time.
4. **Security & Container Hygiene Gaps:** `validate_skills.yml` globally skipped Bandit `B307,B102` beyond `pyproject.toml`, `Dockerfile` set `chmod 777 /workspace`, `docker-compose.yml` pinned `:latest` across all 5 services, and `SECURITY.md` documented only 1 outbound module while 23 modules in `tools/` import network clients.

## 2. Decision

1. **Canonical CI & Hermetic Dependency Policy:**
   - Designate **GitHub Actions** (`.github/workflows/validate_skills.yml`, `publish_npm.yml`, `publish_pypi.yml`, `docker.yml`) as the canonical merge and release pipeline; `.gitlab-ci.yml` serves as a synchronized mirror blueprint.
   - Standardize all CI, Docker, and release verification jobs onto `requirements.lock` and isolate optional ML dependencies in `requirements-extras.txt`.
   - Enforce a **Root NPM Zero-Dependency Policy**: root `package.json` uses Node.js stdlib exclusively (zero `dependencies`/`devDependencies`); introducing any root npm dependency requires a committed `package-lock.json` and is mechanically gated in `lint_ai_docs.py` and `publish_npm.yml`.
2. **Single Source of Truth Anti-Drift Sensor (`tools/lint/lint_ai_docs.py`):**
   - Introduce `GovernanceDriftFindingDTO`, `MaintainabilityDriftReportDTO`, and `audit_quality_gate_and_manifest_drift()` hooked into Gate 4 (`lint_ai_docs.py`) to fail closed on: (a) obsolete `9`/`10` gate labels across entry docs, `action.yml`, and workflows, (b) `requirements-dev.txt` vs `requirements.lock` missing or inverted pins, (c) unlocked root npm dependencies, and (d) `models_manifest.json::hub_version` drift against `package.json::version`.
   - Label historical health reports (`docs/reports/PROJECT_HEALTH_REPORT.md`) explicitly as non-live snapshots.
3. **PEP 562 Lazy SDK Facade & Facade-Preserving Monolith Decomposition:**
   - Convert `synapse/__init__.py` to PEP 562 `__getattr__` + `__dir__` (`resolve_lazy_synapse_attribute`), deferring all 13 subpackage imports until first access while preserving 100% of `__all__` and aliases.
   - Extract cohesive, acyclic domain slices behind 100% backward-compatible facades (verified via `verify_facade_export_parity()` and `arch_boundary_guard.py`) and enroll extracted modules into strict `[[tool.mypy.overrides]]`:
     - `tools/design/super_plan_engine.py` (3,425 -> 2,122 LOC) -> `tools/design/super_plan_routing.py`
     - `tools/orchestration/solo_runner.py` (3,155 -> 2,158 LOC) -> `tools/orchestration/solo_phase_certifier.py`
     - `tools/orchestration/plan_review_auditor.py` (3,107 -> 2,099 LOC) -> `tools/orchestration/plan_reconciliation_core.py` + dedicated `tests/orchestration/test_plan_review_reconciliation.py`
4. **Security Transparency & Container Hardening:**
   - Align Bandit CLI skips in `validate_skills.yml` 1:1 with `pyproject.toml` (removing obsolete `B307,B102`) and audit `requirements.lock` directly with `pip-audit`.
   - Replace `chmod 777 /workspace` with `chmod 755 /workspace` in `Dockerfile`, pin `docker-compose.yml` to `${SYNAPSE_IMAGE_TAG:-5.4.2}`, and inventory all 23 outbound-capable modules by category (opt-out periodic vs explicit opt-in vs localhost stdio) in `SECURITY.md`.

## 3. Phase-2 Hardening Outcomes (Executed 2026-12-12)

1. **Second-Slice Monolith Decomposition (Zero Circular Imports, 100% Facade Parity):**
   - `tools/design/super_plan_engine.py`: `3,425 -> 1,209` LOC (`-65%`), extracting `super_plan_routing.py` (`1,466`) and `super_plan_scaffold.py` (`1,004`).
   - `tools/orchestration/solo_runner.py`: `3,155 -> 679` LOC (`-78%`), extracting `solo_phase_certifier.py` (`1,147`), `solo_debate_oracle.py` (`553`), and `solo_purple_engine.py` (`1,121`).
   - `tools/orchestration/plan_review_auditor.py`: `3,107 -> 1,049` LOC (`-66%`), extracting `plan_reconciliation_core.py` (`1,066`) and `plan_review_provenance.py` (`1,131`).
   - `tools/contrib/dashboard_generator.py`: `2,431 -> 746` LOC (`-69%`), extracting `dashboard_html_renderer.py` (`1,751`).
   - `tools/core/cli.py`: `1,171 -> 914` LOC (`-22%`), extracting `cli_help_parser.py` (`371`).
2. **Unified Single-Source Manifest & Catalog Drift Guard:**
   - Extended `tools/lint/lint_ai_docs.py::audit_quality_gate_and_manifest_drift()` to validate all 10 versioned manifests (`skills_manifest.json`, `agents_manifest.json`, `models_manifest.json`, `agentskills.json`, `plugin.json`, `.claude-plugin`, `.cursor-plugin`, `.codex-plugin`, `.release-please-manifest.json`, `synapse.config.json`) plus `skills_index.json` count parity.
   - Synchronized `tools/tools_schema.json` exclusions for ADR-0052 benchmark scripts (`distill_corpus_benchmark.py`, `paired_provider_benchmark.py`), restoring `cli_schema_sentinel.py --check --fail-unregistered` to `0` drift.
   - Locked `twine==7.0.0` in `requirements.lock` and removed unpinned `pip install twine` from `publish_pypi.yml`.
3. **Zero Global Bandit Skips & Expanded Strict Mypy Cohort:**
   - Replaced `shell=use_shell` with literal `shell=False` in `tools/lint/micro_mutator.py`, eliminating all High-severity Bandit `B602` findings without suppression.
   - Annotated all 61 audited Medium findings across 29 files with scoped per-line `# <rationale> (owner:@TeeVee98 review:2027-06-30)  # nosec Bxxx` comments, clearing `pyproject.toml::tool.bandit.skips = []` and removing `-s` from `.github/workflows/validate_skills.yml`.
   - Expanded strict mypy (`disable_error_code = []`) from 12 to 18 modules (+50%).

## 4. Phase-3 Hardening Outcomes (Executed 2026-12-12)

1. **Centralized XXE-Safe XML Parser (`tools/core/safe_xml.py`):**
   - Replaced 16 scattered raw `xml.etree.ElementTree.parse` / `fromstring` `# nosec B314` call sites across `tools/` with centralized `safe_parse()` / `safe_fromstring()` using `defusedxml` when available plus fail-closed `<!DOCTYPE` / `<!ENTITY` rejection in zero-dependency air-gapped fallback mode.
   - Dedicated 4-scenario test coverage in `tests/core/test_safe_xml.py`; enrolled `tools.core.safe_xml` into strict mypy.
2. **Decomposed `tools/orchestration/solo_contracts.py` (`2,223 -> 1,356` LOC):**
   - Extracted `tools/orchestration/solo_tautology_and_context.py` (`922` LOC) behind a 100% backward-compatible facade; expanded strict mypy cohort to **20 modules** (`+67%` vs baseline `12`).
3. **Full-Suite Zero-Failure Convergence:**
   - Updated `tests/orchestration/test_stream_admission_pool.py` to unpack the ADR-0052 9-tuple returned by `multi_model_gateway._invoke_single_candidate`.
   - Verified `tiktoken` + `defusedxml` + `twine` parity between `requirements-dev.txt` and `requirements.lock` and aligned `[build-system]` lower bound to `setuptools>=75.8.0`.

## 5. Consequences & Remaining Long-Term Backlog

- **Positive:** Eliminates silent CI/lockfile divergence, shrinks all six major monoliths (`super_plan_engine`, `solo_runner`, `plan_review_auditor`, `dashboard_generator`, `solo_contracts`, `tools/core/cli`), achieves 0 errors across live `ruff`, `mypy` (356 files), `bandit -ll` (0 global skips), and `cli_schema_sentinel --fail-unregistered`, and proves empirical full-suite line coverage (`74.91% >= 70.00%`).
- **Remaining Long-Term Backlog (Deferred):**
  1. Generate cross-platform cryptographic `--hash=sha256:...` entries in `requirements.lock` across Linux/macOS/Windows wheels (via `uv pip compile --universal --generate-hashes`) and pin Debian `apt-get` versions in `Dockerfile` during container release rebuilds.
  2. Incrementally migrate remaining modules from `[tool.mypy]` global suppressions into the strict `disable_error_code = []` cohort, and decompose `bin/native-linter.js` (`2,021` LOC) on its next feature touch.
