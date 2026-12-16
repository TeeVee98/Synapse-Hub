<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0052: Token Efficiency Provenance, 5-Bucket Taxonomy, Paired-Provider Benchmarking, and Opt-In Gateway Wiring

- **Status:** Accepted
- **Date:** 2026-12-11
- **Author:** Thế Vị (@TeeVee98)
- **Supersedes / Extends:** Token telemetry & Gate 11 observability baseline

## 1. Context

An independent technical evaluation of Synapse Hub's token-efficiency stack (`58/100` at commit `641b794`) identified six structural credibility and integration gaps:
1. Offline synthetic micro-workloads (`82.62%`) and static workspace estimates (`73-89%`) lacked a paired-provider live/replay benchmark harness across diverse task categories with quality non-regression scoring.
2. Tokenizer fallback mode (`heuristic_polyglot`) still reported `encoding: "cl100k_base"` without an explicit exactness label or error bound, while `trajectory_compressor.py` (`chars / 3.8`) and `context_slicer.py` (`len // 4`) bypassed the unified estimator.
3. Cache-read economics, eliminated input tokens, avoided output/thinking tokens, avoided disk I/O bytes, and offline estimates lacked a formal non-summable taxonomy.
4. `tools/orchestration/multi_model_gateway.py` parsed and discarded `_usage_rec`, and did not expose opt-in wiring for `ContextCachingProxy`, `DynamicBudgetEngine`, or `TrajectoryCompressor`.
5. `tools/core/distill_log.py` silently dropped failure blocks beyond index 5 without disclosing omitted block counts, and lacked a versioned multi-framework recall/precision benchmark corpus to replace unqualified "95% log noise" claims.
6. Rule prompt ceilings drifted between `tools/lint/lint_cache_prefix.py` (`5,000`) and `tests/core/test_codex_reply_style_bridge.py` (`3,350` exact / `3,550` heuristic).

## 2. Decisions

1. **Tokenizer Provenance & Unified Counting (`tools/core/token_estimator.py`, `context_slicer.py`, `trajectory_compressor.py`):**
   - Introduce `TokenEstimateProvenanceDTO` and `estimate_with_provenance()` with explicit `exactness_label` (`exact_bpe` vs `heuristic_fallback`), `active_encoding`, `reference_encoding`, `error_bound_pct` (`0.0` vs `15.0`), and `fallback_reason`, while preserving legacy `get_estimator_info()["encoding"]` compatibility.
   - Route `ASTSkeletonExtractor.extract_spec_micro_context` and `TrajectoryCompressor.mask_tool_observation` through `token_estimator`, protect `system` role messages from default observation masking, and prioritize exception/assertion signals over `"pass"` substrings.
2. **5-Bucket Non-Summable Taxonomy & Strict Paired Parity (`tools/core/provider_usage_adapter.py`):**
   - Introduce `CacheEconomicsDTO` and `TokenSavingsTaxonomyDTO` strictly separating (1) input tokens avoided, (2) provider cache economics, (3) output/thinking tokens avoided, (4) avoided disk I/O bytes, and (5) offline estimates, rejecting `provider_observed=True` on offline measurement kinds.
   - Extend `ProviderUsageRecord` additively with cache-creation tokens, latency, cost, context/workload/decoding/tool-schema hashes, and quality scores; enforce strict parity and `max_quality_drop <= 0.05` inside `compare_paired_provider_runs()`.
3. **Auto-Enabled Gateway Optimization Wiring & Fence-Safe Stop Guard (`multi_model_gateway.py`, `dynamic_budget_engine.py`):**
   - Enable `enable_cache_prefix`, `enable_dynamic_budget`, and `enable_trajectory_masking` by default (`True`, opt-out via `False`) on `StdlibGatewayRequestDTO`, while honoring explicit caller `max_tokens` / `thinking_budget` overrides and only attaching cache-control blocks when prefix token count meets the cache eligibility threshold (`>= 1,024` tokens). Paired A/B baselines explicitly pass `False` to isolate single variables.
   - Preserve parsed `usage_record`, `latency_ms`, estimated `cost_usd`, `cache_prefix_sha256`, and `applied_optimizations` on `StdlibGatewayResponseDTO`.
   - Add `respect_code_fences=True` guard to `DynamicBudgetEngine.truncate_stream()` to prevent premature truncation when stop markers appear inside fenced code blocks.
4. **5-Category Paired Benchmark Harness & Dual Receipt Storage (`paired_provider_benchmark.py`, `token_telemetry.py`, `benchmark_swarm_context.py`):**
   - Implement paired A/B evaluation across `code_navigation`, `ci_log_triage`, `tool_heavy_flow`, `long_conversation`, and `retrieval` with median/p95/min/max statistics, quality scoring, SHA-256 sealed immutable raw JSON receipts (`.synapse/benchmarks/receipts/`), `--live` / `--replay-receipts` / `--dry-run` modes, and additive SQLite `paired_provider_receipts` aggregation.
5. **Versioned Multi-Framework Log Distiller Corpus (`distill_log.py`, `distill_corpus_benchmark.py`):**
   - Disclose `Omitted Failure Blocks` whenever `distill()` truncates >5 blocks while retaining `[RAW LOG ARTIFACT]` recovery pointers.
   - Benchmark across `pytest`, `playwright`, `jest`, `gradle_katalon`, and `generic_runner` (Corpus v1.0.0: `p50=89.03%`, `p95=93.16%` token reduction, `recall=1.0`, `precision=1.0`, `recoverability=1.0`).
6. **Single-Source-of-Truth Rule Prompt Ceilings (`cache_prefix_enforcer.py`, `lint_cache_prefix.py`):**
   - Centralize `MAX_RULE_TOKENS_EXACT = 3350`, `MAX_RULE_TOKENS_HEURISTIC = 3550`, and `MAX_RULE_TOKENS_HARD_IDE = 5000` on `CachePrefixEnforcer` with `get_rule_token_ceiling()`, and expose `--json` estimator-mode provenance on `lint_cache_prefix.py`.

## 3. Consequences

- **Positive:** Every token-efficiency claim now has machine-verifiable provenance, strict separation between billing reduction vs cache hits vs offline estimates, and zero silent regressions across 101 direct callers.
- **Trade-off:** Callers needing raw unoptimized gateway payloads (such as paired A/B baselines) explicitly pass `enable_*=False`, and maintaining dual JSON + SQLite receipt schemas requires schema discipline.
