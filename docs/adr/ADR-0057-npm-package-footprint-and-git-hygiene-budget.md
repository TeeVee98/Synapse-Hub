<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0057: NPM Package Footprint Optimization, PEP 562 Lazy Core Boundary, Git Hygiene, and CI Latency Budget

- **Status:** Accepted
- **Date:** 2026-12-13
- **Author:** Thế Vị (@TeeVee98)
- **Deciders:** Synapse-Hub Core Architecture
- **Related Plan:** `.synapse/plans/optimize-npm-package-footprint-untrack-vendored.md`

---

## Current npm package limits (2026-12-28)

The package at `b532f500` used all 800 file slots and had only 637 bytes left under the unpacked limit. The following limits supersede the historical ceilings below. They apply to all three Synapse Hub profiles (P0, P1 and P2).

| Metric | Inclusive limit |
|---|---:|
| Compressed tarball | 5 MB (5,000,000 bytes) |
| Unpacked contents | 20 MB (20,000,000 bytes) |
| Files | 1,200 |

CI and release checks run `python3 tools/lint/npm_package_budget_sentinel.py --check --profile p2 --json`. Exceeding any limit fails the check. Each profile retains its required paths and exclusions. P2 still excludes Hub-only tools, catalogs and generated artifacts. Install and CLI latency targets are unchanged.

## 1. Context & Empirical Progression (Baseline -> P0+P1 -> P2+P3 10/10)

An empirical package engineering audit of `@teevee98/synapse-hub@5.5.1` (`HEAD` `187cc6a`) scored `5.5/10` due to 77 tracked vendored Playwright artifacts, wholesale inclusion of `examples/` and `docs/`, eager imports across all 13 `tools/*` subpackages, and no CI byte/latency budget.

| Metric | Baseline (`5.5.1`) | After P0 + P1 | Final (`P0 + P1 + P2 + P3`) | 10/10 Ceiling | Total Delta |
|---|---:|---:|---:|---:|---:|
| **NPM Tarball Size** | 4,451,641 B (4.452 MB) | 2,577,826 B (2.578 MB) | **1,587,899 B (1.588 MB)** | `<= 2.000 MB` | **-64.3%** |
| **NPM Unpacked Size** | 16,127,924 B (16.128 MB) | 10,188,477 B (10.188 MB) | **6,091,098 B (6.091 MB)** | `<= 8.000 MB` | **-62.2%** |
| **Packed File Count** | 987 files | 742 files | **500 files** | `<= 500 files` | **-49.3%** |
| **Tracked Vendored/Report Files in Git** | 77 files (3.24 MB) | 0 files | **0 files (0 B)** | `0` | **-100.0%** |
| **NPM Dependencies / Install Hooks** | 0 / 0 | 0 / 0 | **0 / 0** | `0 / 0` | Preserved |
| **Cold Tarball Install p50 (10 runs)** | unmeasured | unmeasured | **0.510 s** (`p90: 0.542 s`) | `<= 3.0 s` | SLO Verified |
| **Warm Tarball Install p50 (10 runs)** | unmeasured | unmeasured | **0.465 s** (`p90: 0.549 s`) | `<= 1.5 s` | SLO Verified |
| **CLI Startup p50 (Native JS / Python)** | unmeasured | unmeasured | **0.035 s / 0.096 s** | fast boot | PEP 562 Lazy |

---

## 2. Architectural Decisions

1. **P0 — Git & Archive Artifact Hygiene:**
   - Untracked all 77 vendored `examples/playwright-crm-suite/node_modules/` (`2.59 MB`) and `playwright-report/` (`645 KB`) files from Git index.
   - Locked exclusions across `.gitignore`, `.npmignore`, `MANIFEST.in`, `tools/hub/package_release.py::EXCLUDE_DIRS`, `tools/hub/package_release.py::verify_archive_integrity`, and `tools/lint/git_pre_commit_guard.py::find_hub_polluting_files` (blocking `node_modules/`, `playwright-report/`, `test-results/`, `allure-results/`, `allure-report/` even under `examples/`).
   - Deferred destructive Git history rewriting (`git filter-repo` + force-push): `npx` downloads npm tarballs rather than `.git`, the largest historical blob is `1.10 MiB`, and full `.git` pack is `13.77 MiB`.

2. **P1 — Lean Runtime Assets & Resilient Scaffold Resolver:**
   - Excluded non-runtime `docs/`, `scripts/`, `examples/practices/`, container/CI root files, `tools/TOOLS_RUNBOOK.md`, and generated `repo_map.*` from `package.json::files`, while keeping clean `examples/` and `docs/` in Git so Hub-mode Quality Gates (`gate_03_clean_pom.py`, `gate_07_infer_linter.py`, `check_version_sync.py`) stay intact.
   - Kept all 6 clean `TEMPLATE_MAP` starter stacks (`170 KB` / `59` files) in `package.json::files` and introduced `tools/core/scaffold.py::resolve_template_source()` preferring `templates/scaffolds/<dir>` with `examples/<dir>` fallback.

3. **P2 — PEP 562 Lazy Domain Loading & Core-vs-Extras Boundary:**
   - Removed unconditional eager subpackage imports from `tools/__init__.py` and converted 11 domain `__init__.py` modules (`api`, `context`, `contrib`, `design`, `heal`, `lint`, `mcp`, `orchestration`, `perf`, `report`, `security`) to PEP 562 `__getattr__` lazy loading (matching `tools/core/__init__.py`).
   - Tightened `package.json::files` to the verified runtime core (`1.588 MB` tarball / `6.091 MB` unpacked / `500` files), retaining **100% of all 51 domain skills including all Progressive Disclosure L3 `examples/` and `references/`**, all 7 workflow skills and CLI runners (`super-plan`, `solo`, `review`, `debug`, `manual`, `ship`, `teamwork`), 15 rules, 9 subagents, all 6 clean scaffold stacks, and all core CLI modules while excluding Hub-only release/benchmark/simulation utilities and optional extras domains from the lean npm tarball (all remain intact in Git and PyPI distributions).
   - Hardened `tools/lint/lint_ai_docs.py` in client (`TARGET`) mode to recognize officially registered optional extras tools from bundled `TOOL_CATALOG.json` / `tools_schema.json` / `cli_specs.json` (preserving 100% physical-file strictness in Hub mode), and hardened `tools/core/cli.py::_make_lazy_handler` so invoking an optional extras subcommand prints an actionable `[OPTIONAL EXTRAS]` hint (`pip install synapse-hub`) and exits `2` with zero traceback.

4. **P3 — Permanent CI Budget Gate, Latency Benchmark & Scoped Command Clarity:**
   - Enforced `tools/lint/npm_package_budget_sentinel.py --check --profile p2 --json` (`<= 2,000,000 B` tarball, `<= 8,000,000 B` unpacked, `<= 500` files, zero forbidden artifacts) inside `.github/workflows/publish_npm.yml` alongside offline `agent-qa doctor --engine native-js`, `setup`, and `new SmokeApp --template playwright` smoke tests.
   - Added `scripts/benchmark_npx_latency.py` and `.github/workflows/npm_footprint_benchmark.yml` to enforce the P2 byte budget on PRs and measure 10-iteration cold/warm install and launcher p50/p90 latency against SLOs (`cold p50 <= 3.0s`, `warm p50 <= 1.5s`).
   - Clarified canonical scoped package usage (`npx @teevee98/synapse-hub`, warning against legacy unscoped `synapse-hub@3.0.1`) across `bin/native-linter.js`, `README.md`, and `README.en.md`.

---

## 3. Consequences

- **Positive:** Achieved `-64.3%` tarball reduction (`4.45 MB -> 1.59 MB`), `-62.2%` unpacked reduction (`16.13 MB -> 6.09 MB`), `-49.3%` file-count reduction (`987 -> 500`) with 100% L3 skill integrity and all 7 workflows operational on clean offline npm installs, `96ms` Python CLI startup / `35ms` Native JS startup, `0.51s` cold / `0.47s` warm tarball install p50, and automated CI regression protection.
- **Trade-offs:** Users invoking optional enterprise exporters (`export-postman`, `generate-jmx`, `sync-jira`, etc.) from `npx @teevee98/synapse-hub` receive a clean exit-code-2 prompt directing them to `pip install synapse-hub` or the full repository.

---

## 4. Amendment (2026-12-17): Full-Feature NPM Budget (`<= 800` Files / `<= 3.5 MB` / `<= 12 MB`)

- **Context:** Keeping the npm tarball pinned at `500/500` files required `110` manual negation entries in `package.json`, trimmed 7 skill examples, 15 playbook files, and 3 CI/UI templates, and omitted user-facing runtime tools (`dashboard`, `heal`, `perf`, `security`, `transpiler`, `alm`, `export-postman`).
- **Decision:** Raised the P2 npm budget ceiling in `tools/lint/npm_package_budget_sentinel.py` to `<= 800` files (`<= 3.5 MB` tarball, `<= 12.0 MB` unpacked; P1 aligned at `<= 850` files to preserve monotonic `p0 >= p1 >= p2`), bundled all user-facing non-Hub `tools/*` domains plus complete `skills/`, `playbooks/`, and `templates/` (`693` files / `2.62 MB` tarball / `10.04 MB` unpacked), enforced strict `tools/hub/` + `tools/catalogs/` + vendored-artifact exclusion, and decoupled `scripts/package_dist.py`'s ADR-0070 3-tier zip split from npm's full-feature allowlist so `core.zip` stays under the `70%` line cap (`66.6%`).
