<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0094: Clean-Room Context Compression, Shell Lexer, TOML Filters & Retrieval Replay Gates

- **Status:** Accepted
- **Date:** 2026-12-31
- **Deciders:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Related:** [ADR-0071](ADR-0071-three-phase-workspace-and-layout-consolidation.md), [ADR-0081](ADR-0081-rattle-inspired-contracts-native-accel-and-formal-skill.md), [ADR-0086](ADR-0086-harness-governance-and-federation.md), [ADR-0093](ADR-0093-unified-web-portal-consolidation.md)

## Context

An architectural audit compared Synapse Hub against five external context-reduction and code-indexing repositories:
- `rtk-ai/rtk` (`33b7d8b`, Apache-2.0 for `src/`/`hooks/`/`filters/`, BUSL-1.1 for `engine/`/`proxy/`),
- `mksglu/context-mode` (`44ac988`, Elastic License 2.0),
- `jgravelle/jcodemunch-mcp` (`5a73daa`, Dual-Use Non-Commercial v1.3),
- `Digital-Threads/token-pilot` (`29ad6ed`, MIT declared in `package.json`/README, missing root `LICENSE`),
- `jgravelle/jdocmunch-mcp` (`144a4ba`, Dual-Use Non-Commercial).

The audit identified concrete capability gaps in Synapse Hub across compact serialization, declarative command filtering, shell permission lexing, read-span hook enforcement, SQLite recovery, integer compaction scoring, epistemic call-graph delete checks, CLI correction mining, task-aware context assembly, OpenAPI/MDX rendering, read-only Meta-MCP guards, and deterministic retrieval regression gates. Any addition had to keep Synapse Hub strictly MIT-licensed and offline-safe without third-party runtime dependencies on Python 3.10+.

## Considered Options

1. **Direct vendoring or upstream dependency adoption (Rejected):** BUSL-1.1 and ELv2 terms (alongside Dual-Use licenses) conflict with MIT distribution. External dependencies also add install weight and trigger network downloads.
2. **Separate sidecar or MCP server per capability (Rejected):** Adds schemas above the 450-token budget while fragmenting KV-cache prefixes and duplicating existing SQLite or AST code.
3. **Clean-room MIT Python 3.10+ stdlib consolidation across existing Hub modules (Selected):** Implements each validated concept from scratch inside existing modules across ten sequential milestones (`M1` through `M10`), keeping legacy defaults intact and preserving the 273-token Meta-Tool MCP surface.

## Decision

Implement the upgrade in four waves inside existing modules with zero copied upstream code or filter schemas:

1. **Wave 1 (`M1`–`M3`): Encoding, Filtering & Shell Guardrails**
   - `tools/context/high_density_encoder.py` & `tools/context/token_telemetry.py`: Add `@N=prefix/` path interning with reversible decoding and a `>= 15%` byte-saving JSON fallback. Also add offline `BYTES_PER_TOKEN_BY_LANGUAGE` ratios and `HonestSavingsReceiptDTO` with explicit `savings_basis` (`observed_bpe`, `modeled_baseline`, `mixed`, `heuristic_bytes_per_4`).
   - `tools/core/declarative_filters.py` & `tools/core/distill_log.py`: Add an offline 8-stage TOML declarative filter engine (`tomllib` with Python 3.10 fallback and never-worse raw passthrough) plus lossy UTF-8 stream line decoding. Also add JSON-first Playwright/Vitest failure extraction alongside recall-hash footer pointers.
   - `tools/lint/pre_bash_guard.py`: Add a conservative multi-dialect shell permission lexer with 5-state precedence (`deny > defer > ask > allow > default`), quote-preserving `env`/wrapper peeling, recursion depth cap `1` for quoted shell scripts, and unattestable construct checks (heredocs, ANSI-C quotes, command/process substitutions, fish `(cmd)`).

2. **Wave 2 (`M4`–`M6`): Hooks, SQLite Integrity & Compaction**
   - `tools/core/agent_hooks.py` & `tools/core/circuit_breaker.py`: Add opt-in adaptive thresholds plus `compute_effective_read_span` closing the default `limit=2000` read bypass. Pair them with strict partial pre-edit checks, a 3-tier fail-open summary pipeline, and subagent budget advisories with grace handling.
   - `tools/context/content_store.py`: Add sole-owner in-place `REINDEX` + `VACUUM` + `integrity_check` recovery with verbatim `orphan-<UTC>/` WAL archival. Also add compact row projection (`compact`, `snippet_bytes`) plus YAML frontmatter `sources:` SHA-256 staleness detection.
   - `tools/context/history_processor_pipeline.py` & `tools/context/symbol_code_editor.py`: Add pure-integer weighted decay scoring using `max(1, repeat_count).bit_length()` plus greedy whole-unit MMR recall (`lambda=0.7`). Pair those with SHA-256 baseline `read_diff` and `prepare_for_edit` tracking.

3. **Wave 3 (`M7`–`M9`): Call-Graph Safety, Learning & Context Capsules**
   - `tools/context/call_graph_indexer.py`: Add asymmetric `EpistemicSafetyVerdictDTO` delete-safety checks where positive caller and entry-point blockers outrank `corpus_stale` and `dynamic_import_boundary` caveats. Add a `tokenize`-based `extract_python_code_identifiers` / `find_untested_symbols` scanner (statement-start aware; skips comments, docstrings, plain strings, and imports) while keeping `get_fan_in` unchanged.
   - `tools/context/transcript_benchmark.py` & `tools/core/cache_resolver.py`: Add offline size-bucket `discover_missed_compressions` reporting alongside `mine_cli_correction_pairs` returning typed `DiscoveryLearningDTO` with user-rejection filtering.
   - `tools/context/context_slicer.py` & `tools/api/_openapi_parser.py`: Add 6-intent task classification and budget-capped `ContextCapsuleDTO` assembly. Add tag-grouped OpenAPI Markdown rendering with short `$ref` / `array[T]` types plus fence-safe MDX stripping.

4. **Wave 4 (`M10`): Safe Meta-MCP Guard & Replay Verification**
   - `tools/mcp/synapse_meta_mcp.py`: Add opt-in `read_only_default=False` gating mutating `execute_tool` and batch `actions` calls unless `allow_state_change=True` (leaving `search_tools` and pure in-memory `filter_expr` open). Also add `build_corrected_call_hint` plus `RetrievalReplayReceiptDTO`. Add `verify_release_sha256sums` (`os.lstat` regular-file bijection rejecting symlinks, FIFOs, duplicates, or traversal) and `run_ndcg_replay_gate` enforcing `nDCG@5 >= 0.95` with `MRR@5 >= 0.95` and `Recall@5 >= 0.90` on a frozen Markdown/ADR/OpenAPI corpus.

## Consequences

- **Positive:** Zero new runtime dependencies; backward-compatible opt-in defaults across existing Hub callers; Meta-Tool MCP schema footprint remains `273` tokens (`77.4%` disk compression); clean-room provenance recorded in `NOTICE` entries 75–79; live mutation scores reach `80.0%–100.0%` across all ten milestones with zero caller breakage or import cycles.
- **Negative / Trade-offs:** Pure-Python stdlib parsers trade native Rust speed for zero-build portability. Opt-in strict modes (`read_only_default`, adaptive thresholds, strict pre-edit) remain inactive until callers enable them.
- **Revisit Trigger:** Revisit this design if single-file AST or log distillation latency exceeds `200ms` p95 on transcripts larger than `50 MB`, or if non-Python tree-sitter precision becomes mandatory for delete-safety checks.

## Verification Evidence

- **Closed-loop `/solo` DAG & `/review --strict-solo`:** `python3 tools/orchestration/solo_runner.py --from-plan .synapse/plans/consolidate-clean-room-context-shell-lexer-toml.md --strict-red --json` passed `10 / 10` milestones and wrote `reports/code_review_receipt.json` with `verdict: APPROVED`, `must_fix: 0`, `should_fix: 0`, `nice_to_have: 0`, `provenance_score_pct: 100.0`, `drifted_contracts: 0`, and `caller_compatibility.passed: true`.
- **Live Mutation Scores:** `M1: 83.3%`, `M2: 87.5%`, `M3: 100.0%`, `M4: 88.9%`, `M5: 80.0%`, `M6: 91.7%`, `M7: 85.0%`, `M8: 86.1%`, `M9: 91.2%` (global refresh on `tools/api/_openapi_parser.py`: `95.0%`), `M10: 90.0%`.
- **Regression & Quality Gates:** 14 pytest suites (`149 passed, 15 subtests passed in 1.35s`); `python3 tools/lint/infer_linter.py` (`49/49`, `0` critical defects, `0` warnings); `python3 tools/lint/invariant_checker.py --rule 16` (`PASS`); `python3 tools/core/decision_log.py --log decisions.tsv --audit --strict --json` (`valid: true`, `44` rows); `python3 tools/core/debt_harvester.py . --json` (`CLEAN`, `total: 0`).
- **Hub DoD (`verify_all.py --mode hub --tier impact`):** Gates 1–7 plus Gates 9 and 11 passed (Ruff clean; `138 passed in 1.67s`; `52/52` skills valid; Tier 1–15 `production_active=13/13`). Gate 8 static heuristic passed at `92.22%` (`9711/10530`). Gate 10 reported pre-existing stale HTTP loopback load evidence outside task scope, left untouched per Invariant 6.
