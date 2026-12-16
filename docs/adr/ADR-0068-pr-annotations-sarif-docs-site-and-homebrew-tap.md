<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0068: GitHub PR Inline Annotations, SARIF Code Scanning, VitePress Interactive Docs Portal, and Multi-Arch Homebrew Tap

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-13
- **Source Plan:** `.synapse/plans/upgrade-distribution-and-developer-reach-to-10-1.md`
- **Extends:** [ADR-0057](./ADR-0057-npm-package-footprint-and-git-hygiene-budget.md), [ADR-0059](./ADR-0059-cli-dx-stratification-init-wizard-and-roi-dashboard.md), [ADR-0064](./ADR-0064-slsa-binary-attestation-and-lockfile-cve-automation.md)

## Context

Synapse Hub previously shipped a minimal 55-line `action.yml`, a 5-rule unwired `tools/report/sarif_exporter.py`, 1.7 MB of Markdown documentation without a searchable portal or interactive playground, and 3 standalone binaries lacking Intel macOS, ARM64 Linux, binary `SHA256SUMS.txt`, and Homebrew Tap distribution.

## Decision

1. **Thread-Safe Gate Findings Bus & Unified OASIS SARIF v2.1.0:**
   - Added `GateFindingDTO`, `LAST_GATE_FINDINGS`, `record_gate_finding`, `clear_gate_findings`, and `get_gate_findings_snapshot` guarded by `_METRICS_LOCK` in `tools/core/gates/base.py`, preserving backward-compatible `bool` gate return contracts.
   - Instrumented Gates 1, 2, 3, 6, and 7 (`infer_linter` JSON bridge) to emit structured file/line findings into `verify_all_report.json["findings"]`, and added `--format sarif` + `--sarif-out <path>` to `tools/core/verify_all.py`.
   - Upgraded `tools/report/sarif_exporter.py` to 12 canonical rules (`SYNAPSE001`–`SYNAPSE012`) with CWE tags, `help.markdown`, deterministic SHA-256 `partialFingerprints`, and `export_verify_report_to_sarif()`.
2. **Pure-Stdlib GitHub PR Inline Annotator & `action.yml` v2:**
   - Created `tools/report/github_pr_annotator.py` supporting escaped GitHub Workflow Commands (`::error file=...`), unified-diff hunk filtering for batched PR review comments (capped at 30), idempotent sticky PR summary upserts (`<!-- synapse-hub-pr-summary -->`), `$GITHUB_STEP_SUMMARY` scorecards, and graceful HTTP 401/403 degradation on fork PRs.
   - Hardened `action.yml` with 40-hex SHA-pinned actions (`setup-python`, `github/codeql-action/upload-sarif` executing with `if: always()`), env-only input binding, structured outputs, and dogfooded SARIF upload in `.github/workflows/security_audit.yml`.
3. **Isolated VitePress Docs Portal & Zero-Backend Interactive Playground:**
   - Created `tools/report/generate_docs_site.py` compiling Single-Source-of-Truth `skills_index.json` (51 skills), `cli_specs.json` + `CORE_CLI_COMMANDS` (14 Core CLI + 4 namespaces), bilingual `docs/`, and ADRs into `website/generated/` with `--check` link validation and Vue-safe Markdown sanitization.
   - Isolated VitePress 1.x inside `website/` (`website/package.json`, `website/package-lock.json`, `website/.vitepress/config.mts`, `InteractivePlayground.vue`) with local MiniSearch, EN/VI locales, 3 client-side Playground tabs (51-Skill Explorer, 14-Core-CLI Builder, Live QA Linter + PR/SARIF preview), zero root npm tarball impact (`npm_package_budget_sentinel` P1 compliant), and privilege-separated GitHub Pages CI/CD (`.github/workflows/deploy_docs.yml`).
4. **Multi-Arch Standalone Binaries & Automated Homebrew Tap:**
   - Expanded `.github/workflows/build_binaries.yml` to 5 targets by adding `synapse-macos-x64` (`macos-15-intel`) and `synapse-linux-arm64` (`ubuntu-24.04-arm`), all SLSA v1 attested.
   - Created fail-closed `tools/hub/generate_homebrew_formula.py` generating `Formula/synapse-hub.rb` with strict 64-hex SHA-256 validation, Ruby syntax verification (`ruby -c`), and `synapse`/`synapse-hub`/`agent-qa` symlinks.
   - Integrated `dist/bin/SHA256SUMS.txt` SLSA attestation and fail-safe `publish-homebrew` tap sync (`TeeVee98/homebrew-tap` gated by `secrets.HOMEBREW_TAP_TOKEN`) into `.github/workflows/release.yml`.

## Consequences

- Downstream repositories adopting `TeeVee98/Synapse-Hub` Action receive PR inline annotations, sticky summaries, and GitHub Security Code Scanning alerts even when Quality Gates fail.
- Documentation, 51 skills, and 14 Core CLI stay single-sourced and drift-free on GitHub Pages without bloating npm or PyPI distributions.
- macOS (Apple Silicon & Intel) and Linux (ARM64 & x64) users can install verified standalone binaries via `brew install teevee98/tap/synapse-hub`.

## Verification

- `python3 -m pytest tests/core/test_sarif_and_pr_annotations.py tests/core/test_github_pr_annotator.py tests/report/test_action_sarif_contract.py tests/report/test_docs_site_generator.py tests/api/test_docs_workflow_contract.py tests/core/test_homebrew_formula.py -q`
- `python3 tools/report/generate_docs_site.py --output website --json && npm --prefix website run docs:build`
- `python3 tools/orchestration/solo_runner.py --mutation --target tools/report/github_pr_annotator.py --test-cmd "python3 -m pytest tests/core/test_github_pr_annotator.py" --threshold 80.0 --json`
- `python3 tools/orchestration/solo_runner.py --mutation --target tools/hub/generate_homebrew_formula.py --test-cmd "python3 -m pytest tests/core/test_homebrew_formula.py" --threshold 80.0 --json`
- `python3 tools/lint/npm_package_budget_sentinel.py --profile p1 --json`
- `python3 tools/core/verify_all.py --mode hub --tier impact`
