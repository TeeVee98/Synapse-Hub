<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0054: Zero-Cycle Architecture, Global Strict Mypy, Hermetic Supply Chain & Modular Native Linter

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-12
- **Author:** Thế Vị (@TeeVee98)
- **Extends:** [ADR-0053](./ADR-0053-hub-maintainability-hardening.md)

## 1. Context

Following ADR-0053 (maintainability `6.1 -> 9.2/10`, `0 failed` across 4,251 tests), four long-term architectural and infrastructure gaps remained between a hardened baseline and a near-ceiling (`9.7-9.8/10`) enterprise standard:

1. **Circular Import Cycles:** Tarjan SCC analysis over all Python modules in `tools/` identified two pre-existing import cycles (`SCC 1`: 6-node cycle `verify_all -> gates -> gate_11 -> synapse_meta_mcp -> mcp_server -> a2a_qa_server -> verify_all`; `SCC 2`: 2-node cycle `sync_skills_manifest <-> validate_skills_schema`), which triggered `Must fix (Topology cycle=True)` warnings during adversarial `--purple` audits.
2. **Supply-Chain Reproducibility:** `requirements.lock` pinned exact `==` versions without cross-platform `--hash=sha256:` digests for `pip install --require-hashes`, and `Dockerfile` `apt-get install` commands lacked explicit `pkg=version` pins.
3. **Partial Static Typing:** Strict mypy covered only 20 hand-picked modules while `[tool.mypy]` defaulted to `disallow_untyped_defs = false` with 12 globally disabled error codes across 356 files (`1,853` strict errors).
4. **Native Node Linter Monolith & Auxiliary Security Coverage:** `bin/native-linter.js` (`2,021` LOC) combined 7 responsibilities without dedicated `node --test` unit tests, and `tools/security/` sat at `67.18%` coverage (`asvs_auditor`, `cvss_calculator`, `regulatory_compliance`, `safety_firewall`, `security_scanner` at `55-58%`).

## 2. Decisions

### 2.1 Zero-Cycle Leaf Dependency Inversion & Tarjan SCC Ratchet
- Extracted zero-dependency leaf `tools/mcp/mcp_schema_utils.py` (`enforce_mcp_inline_cap`, `sanitize_schema_to_minimal_subset`) shared by `tools/mcp/synapse_meta_mcp.py` and re-exported by `tools/mcp/mcp_server.py`, severing `SCC 1`.
- Extracted zero-dependency leaf `tools/core/frontmatter_parser.py` (`parse_yaml_frontmatter`) shared by `tools/hub/sync_skills_manifest.py` and re-exported by `tools/lint/validate_skills_schema.py`, severing `SCC 2`.
- Embedded `audit_import_cycles()` (Tarjan SCC) into `tools/lint/arch_boundary_guard.py` and locked `cycles_count == 0` permanently in `tests/lint/test_arch_boundaries.py` and `tests/lint/test_maintainability_governance.py`.

### 2.2 Cross-Platform `--hash=sha256` Lockfile & Multi-Arch Bookworm Apt Pins
- Built pure-stdlib `tools/lint/lockfile_hash_auditor.py` (`--check --dockerfile Dockerfile --json` offline verifier + `--generate` PyPI JSON API cross-platform wheel/sdist SHA-256 resolver) registered in `tools/tools_schema.json`.
- Completed full cross-platform transitive closure (Linux/macOS/Windows, Python `3.10-3.15`) in `requirements.lock` (`85/85` packages with `1,807` lines of `--hash=sha256:` digests), verified live via `pip install --dry-run --require-hashes --ignore-installed -r requirements.lock`.
- Pinned all `24/24` Debian Bookworm & NodeSource 20.x `apt-get` packages to exact multi-arch (`amd64`/`arm64`) versions in `Dockerfile`, and enabled `pip install --require-hashes -r requirements.lock` + `lockfile_hash_auditor.py --check` across GitHub Actions (`validate_skills.yml`, `docker.yml`, `publish_pypi.yml`, `publish_npm.yml`) and `.gitlab-ci.yml`.

### 2.3 Global `[tool.mypy] strict = true` Inverted Ratchet
- Eliminated all `1,853` strict-mode errors (`no-untyped-def`, `no-untyped-call`, `no-any-return`, `type-arg`, `unused-ignore`, `untyped-decorator`, `override`, `func-returns-value`) across all `359/359` modules in `tools/`, plus narrowed `206` files' `sys.*.reconfigure(...)` `union-attr` sites with `isinstance(..., io.TextIOWrapper)` type guards (preserving both `mypy --strict` narrowing and `infer_linter.py` benign-reconfigure matching).
- Flipped `[tool.mypy]` to global `strict = true` with zero global `disable_error_code`, making all `203/359` clean modules AND every future file added to `tools/` 100% zero-suppression `strict = true` by default, while confining legacy waivers (`<= 156` modules) to an explicit, monotonically ratcheted allowlist.

### 2.4 Modular `bin/native-linter.js` & Coverage Floor Ratchet (`70% -> 75%`)
- Decomposed `bin/native-linter.js` (`2,021 -> 340` LOC) into 4 pure Node stdlib modules under `bin/lib/` (`lexer-and-roles.js`, `pom-indexer.js`, `rule-scanner-fixer.js`, `update-manager.js`) with 100% `module.exports` parity, explicit `!/bin/lib/` `.gitignore` unignore, `npm pack` verification, and `tests/test_native_linter_units.mjs` (`node --test`) wired into `publish_npm.yml`.
- Lifted `tools/security/` coverage (`67.18% -> ~85%`, with `asvs_auditor` `95.07%`, `cvss_calculator` `94.42%`, `regulatory_compliance` `94.67%`, `security_scanner` `87.50%`, `safety_firewall` `85.11%`) and `tools/hub/fact_forcing_gate.py` (`38.42% -> 87.01%`), ratcheting `[tool.coverage.report] fail_under` from `70` to `75` (verified at `75.60%` across `4,154` main + `108` `aut_api` + `4` Node tests, `0` failed).

## 3. Consequences & Tradeoffs

- **Positive:** `0` Python import cycles (`CERTIFIED_PURPLE` with `0` `Must fix`), cryptographic `--require-hashes` supply-chain integrity across all CI platforms, global `strict = true` typing default, modular zero-dep Node linter with fast native tests, and higher empirical coverage floor (`75%`).
- **Maintenance Note:** When Debian Bookworm security updates supersede a pinned `.deb` version in `Dockerfile`, update the exact pin using `deb.debian.org` / `bookworm-security` indexes and verify via `lockfile_hash_auditor.py --check --dockerfile Dockerfile --json`. Similarly, updating any package in `requirements.lock` must be followed by `python3 tools/lint/lockfile_hash_auditor.py --generate --write`.
