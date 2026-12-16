<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0037: Wave 3A Skill Cluster Consolidation, Alias Retention, and Contract Integrity

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-11-29
- **Source Plan:** `.synapse/plans/skill-audit-wave3a-consolidation-and-fixes.md`
- **Deciders:** Synapse Hub Autonomous Agent Core & Engineering Team

---

## Context

Following Wave 1 (`ADR-0036`), the repository skill audit (`docs/reports/skill-audit-2026-11-29.vi.md`) identified two systemic maintenance risks across Synapse Hub's 57 domain skills and 7 workflow skills:

1. **Rule Drift Across Overlapping Skill Clusters:** Three skill clusters duplicated normative rules across multiple files (`surgical-coding-principles` vs. `lean-code-ladder` with a broken canonical path on line 13; `antigravity-test-sentinel` vs. `verification-before-completion` with hardcoded `10/10` gate quotes; and `lean-impact-scoreboard` vs. `commands/synapse-gain.toml` with duplicated tables and synthetic per-repo figures). Deleting legacy IDs immediately would break `skills_index.json`, `skills_manifest.json`, `skills-lock.json`, and downstream tests.
2. **Concrete Verification & Contract Defects Across 13 Skills and Workflows:**
   - Weak acceptance checks (`count() > 0` in `playwright-live-interaction`, unexempted `< 24px` target-size failures and incomplete focus-trap wrap checks in `wcag-audit-patterns`, header-only CSV false passes in `file-and-report-validator`).
   - Incomplete classification and conflicting policy thresholds (6/32 unclassified `N=5` sequences in `flaky-test-sentinel-and-quarantine`, 3-attempt vs. Hub 2-attempt circuit breaker conflict in `systematic-debugging` and `persistent-planning-files`, `0.02` vs. `0.1%` visual ratio conflict in `visual-regression-sentinel`).
   - Broken runnable examples (unclosed DB connections on failed assertions in `db-state-verifier-and-seeder`, non-JSON `"A".repeat(255)` inside a `json` fence in `synthetic-test-data-generator`, unpinned `:latest` Katalon image and missing per-shard JUnit assertions across GitLab/Jenkins/GitHub Actions templates, and misplaced `init --db-path` CLI syntax in `qa-memory-os` and `tools/hub/test_memory_os.py`).
   - Producer-consumer receipt mismatch across `/ship`, `/review`, and `/solo` where `0 Must fix` could bypass a `--strict` `CHANGES_REQUESTED` verdict or reuse a stale-commit receipt.

---

## Decision

We adopt **Canonical Ownership with Backward-Compatible Alias Retention** (Branch B) and mechanical integrity regression guards:

1. **Preserve All 57 Skill IDs & Full Attribution:** Consolidate normative rules into single canonical owners (`lean-code-ladder`, `verification-before-completion`, and `commands/synapse-gain.toml` + `sample_scoreboard.md`) while keeping legacy IDs (`surgical-coding-principles`, `antigravity-test-sentinel`, `lean-impact-scoreboard`) as concise redirect/adapter docs preserving Thế Vị (`@TeeVee98`) and upstream MIT notices (`andrej-karpathy-skills`, `ponytail`, `superpowers`, `@poteto`).
2. **Enforce Machine-Verifiable Skill Contracts (`tests/core/test_wave3_skill_integrity.py`):** Lock in automated checks for all 32 `N=5` flaky sequences + `N<5` `INSUFFICIENT_DATA`, strict RFC-8259 JSON parseability (`0, 1, 255, 1024` boundary lengths), `--db-path <tmp> init` CLI parity and cross-DB isolation, header-only CSV `expected_count` validation, canonical link resolution with 0 SkillSpector findings, and producer-consumer receipt alignment across `/ship`, `/review`, and `/solo`.
3. **Synchronize Canonical Lockfile Digests:** Recalculate all 57/57 SHA-256 skill folder hashes in `skills-lock.json` via `tools/hub/check_version_sync.py --update-hashes`.

---

## Consequences

- **Positive:** Eliminates multi-file rule drift while keeping 100% backward compatibility across `skills_index.json`, `skills_manifest.json`, `skills-lock.json`, and existing callers; replaces prose-only review guarantees with deterministic regression tests (`40 passed` across Wave 3A + schema + SkillSpector + Memory OS suites) and strict `/review` (`APPROVED`, `0` findings).
- **Trade-offs:** Legacy alias skill directories remain in the catalog for at least one release cycle before any future ID deprecation evaluation; contributors updating consolidated rules must edit the canonical owner rather than the alias stub.
