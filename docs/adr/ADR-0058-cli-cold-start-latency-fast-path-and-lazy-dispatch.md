<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0058: CLI Cold-Start Latency Upgrade — Zero-Python Fast-Path, Lazy Python Dispatch & CI Startup SLO Gates

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-13
- **Author:** Thế Vị (@TeeVee98)
- **Deciders:** Synapse-Hub Core Architecture
- **Related Plan:** `.synapse/plans/upgrade-cli-cold-start-latency-from-6-0-10-to-10.md`
- **Extends:** `docs/adr/ADR-0057-npm-package-footprint-and-git-hygiene-budget.md`

---

## 1. Context & Empirical Progression (6.0/10 -> 10.0/10)

An empirical CLI startup benchmark against `@teevee98/synapse-hub@5.5.1` (`HEAD 187cc6a`) scored `6.0/10` because the default Node launcher (`bin/agent-qa.js`) unconditionally probed Python (`execFileSync('python3', ['--version'])`) and spawned `tools/core/cli.py` even for trivial commands (`--version`, `version`, `--help`, pure JS/TS `lint`), while `tools/core/cli.py` eagerly parsed `cli_specs.json`, loaded `argparse`/`difflib`/`shutil`/`dataclasses`/`cli_help_parser`, constructed 130+ subparsers, and `tools/__init__.py` executed 20 `os.listdir()` directory scans on cold import.

| Command / Benchmark Lane | `v5.5.1` Report (p50) | Pre-Upgrade `v5.5.3` (p50) | Post-Upgrade `v5.5.3` (p50 / p90) | 10/10 SLO Target | Speedup vs Pre-Upgrade |
|---|---:|---:|---:|---|---:|
| `node -e ""` (runtime floor) | 27.0 ms | 24.4 ms | **23.3 ms / 24.0 ms** | baseline | — |
| `node bin/agent-qa.js --version` | 1,129 ms | 80.9 ms | **24.7 ms / 25.1 ms** | `p50 <= 100ms, p90 <= 150ms` | **3.3x** (+1.4ms over Node floor) |
| `node bin/agent-qa.js version` | 1,129 ms | 77.1 ms | **25.8 ms / 26.9 ms** | `p50 <= 100ms, p90 <= 150ms` | **3.0x** |
| `node bin/agent-qa.js --help` | — | 86.4 ms | **26.7 ms / 29.7 ms** | `p50 <= 100ms, p90 <= 150ms` | **3.2x** |
| `node bin/agent-qa.js lint examples/playwright-crm-suite` | — | 167.1 ms | **44.3 ms / 45.3 ms** | `p50 <= 100ms, p90 <= 150ms` | **3.8x** (`0ms` Python boot) |
| `python3 tools/core/cli.py --version` | 1,078 ms | 56.3 ms | **28.6 ms / 29.1 ms** | `p50 <= 350ms` | **2.0x** (-92% post-site imports) |
| `python3 tools/core/cli.py version` | 1,078 ms | 50.1 ms | **27.8 ms / 28.6 ms** | `p50 <= 350ms` | **1.8x** |
| Warm `npm exec` native (`agent-qa version`) | 2,150 ms (default) / 520 ms | unmeasured | **158.3 ms / 165.3 ms** | `p50 <= 450ms, p90 <= 600ms` | SLO Verified |
| Cold offline tarball install | 3,826 ms (network cold) | 510 ms | **442.8 ms / 470.6 ms** | `p50 <= 2.5s, p90 <= 3.0s` | SLO Verified |
| NPM Tarball / Packed File Count | 4.452 MB / 987 files | 1.588 MB / 500 files | **1.594 MB / 500 files** | `<= 2.000 MB / <= 500 files` | `0` extra packed files |

---

## 2. Architectural Decisions

1. **P0 — Zero-Python Fast-Path & Lazy Manifest in `bin/agent-qa.js` + Lazy Submodules in `bin/native-linter.js`:**
   - Replaced eager top-level `loadAllowlistSubcommands()` with a memoized `getAllowlistSubcommands()` exposed via an enumerable `Object.defineProperty` getter for `ALLOWLIST_SUBCOMMANDS` (preserving 100% `tests/core/test_cli_contracts.py` parity with `0` `cli_specs.json` reads on fast-path commands).
   - Preserved all security gates (absolute path blocking, unauthorized top-level flag blocking such as `--py`, and `--engine` validation) strictly before fast-path dispatch.
   - Added `classifyNativeFastPath()` and `isPureJsTsLintTarget()` in `bin/agent-qa.js`:
     - `--version`/`-v`/`-V` (1-line parity) and `version` (4-line Skills + Profiles + MIT attribution parity) execute directly in Node using `fs`/`path` with zero Python probes and zero `native-linter.js` requires.
     - Bare `--help`/`-h`/`help` (when `SYNAPSE_LANG != 'vi'` and no Python-only flags such as `--json`/`--md`/`--all`/`--lang`) executes natively in Node.
     - `lint` in default `--engine auto` mode routes directly to `bin/native-linter.js` (`0ms` Python startup) strictly when every flag is in `NATIVE_LINT_SAFE_FLAGS` and every discovered supported file is JS/TS (`.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs`); any `.py`/`.java`/`.groovy`/`.tc` file, unsupported flag (e.g., `--base-dir`), or `--engine python` falls back fail-closed to Python.
   - Converted `bin/native-linter.js` internal requires (`pom-indexer`, `rule-scanner-fixer`, `update-manager`) to lazy getters while keeping all `module.exports` bindings intact.

2. **P1 — Zero-Bloat Fast-Path, Single-Command Direct Dispatch & Deferred Domain Discovery (`tools/core/cli.py`, `tools/__init__.py`):**
   - Added `resolve_python_fast_dispatch()` and `_execute_direct_dispatch_plan()` in `tools/core/cli.py`:
     - `--version`/`-v`/`-V` and `version` execute via stdlib `os`/`sys`/`json` only (eliminating `tools`, `argparse`, `dataclasses`/`ast`, `difflib`, `shutil`/`bz2`/`lzma`/`zstd`, `tools.core.i18n`, `tools.core.cli_help_parser`, and `cli_specs.json` from startup).
     - Registered delegated subcommands (e.g., `lint`, `verify`, `mutate`, `solo`, `super-plan`) resolve only their single target entry from `cli_specs.json` and dispatch directly without constructing 130+ `argparse` subparsers, while preserving `--offline`, `-q/--quiet`, `-l/--lang`, `author_integrity.assert_integrity_or_raise()`, and `update_sentinel`.
     - Exposed legacy module attributes (`SUBCOMMAND_REGISTRY`, `CORE_COMMAND_SPECS`, `ADVANCED_HIGHLIGHT_SPECS`, `_CLI_BUNDLE`, `cmd_*`, `SynapseArgumentParser`, `_render_tiered_cli_help`) via PEP 562 `__getattr__`.
   - Refactored `tools/__init__.py` to perform zero-syscall pure-string `sys.path` registration of `_PREFERRED_DOMAIN_ORDER` at import time and defer `_discover_domains_and_tools()` (20+ `os.listdir()` calls) to lazy `_ensure_discovered()`.

3. **P2 & P3 — Output-Verified CI Startup SLO Gates & 4-Scenario Parity Regression Suite:**
   - Extended `scripts/benchmark_npx_latency.py` with `StartupLatencyBudgets`, `StartupLaneSummary`, `StartupSloEvaluationResult`, and `evaluate_startup_slo()`, measuring output-verified `local_version`, `local_help`, `local_js_lint`, `python_version`, `warm_npx_native`, and `cold_install` lanes with enforceable p50/p90 ceilings and `> 15%` baseline p90 regression detection.
   - Updated `.github/workflows/npm_footprint_benchmark.yml` to run 15 iterations with `--check-slo` alongside the ADR-0057 P2 package footprint gate (`<= 2MB / <= 8MB / <= 500 files`).
   - Added 4-scenario poisoned-Python zero-spawn parity tests in `tests/lint/test_native_js_python_parity.py` and dedicated import-ceiling, deferred-scan, and SLO tests in `tests/core/test_cli_startup_latency.py`.

---

## 3. Consequences

- **Positive:** Achieved `24.7 ms` local `--version` (`3.3x` faster, `+1.4 ms` over empty Node baseline), `44.3 ms` pure JS/TS `lint` (`3.8x` faster, `0 ms` Python startup), `28.6 ms` Python `--version` (`-92%` post-`site` import overhead), `158.3 ms` warm `npm exec` native p50, `0` additional npm packed files (`500/500` preserved), and automated CI p50/p90 regression gating.
- **Trade-offs:** Users requesting localized Vietnamese `--help` (`SYNAPSE_LANG=vi`), `help --json`/`--md`/`--all`, mixed-language `lint` directories, or `--engine python` intentionally take the Python CLI path to guarantee 100% feature parity.
