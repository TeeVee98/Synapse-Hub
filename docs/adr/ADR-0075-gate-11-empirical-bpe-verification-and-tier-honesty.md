<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0075: Gate 11 Empirical BPE Verification, Tier 9 Promotion, and Net-Token Honesty

- **Status:** Accepted
- **Date:** 2026-12-20
- **Author:** Thế Vị (@TeeVee98)
- **Extends:** [ADR-0052](ADR-0052-token-efficiency-provenance-paired-benchmark-and-gateway-wiring.md)

## 1. Context

An empirical `cl100k_base` BPE audit of Synapse Hub's 15-tier Gate 11 Token Reduction Architecture Sentinel (`tools/core/gates/gate_11_token_reduction.py`) identified five honesty and accuracy gaps:
1. **Misclassified Production Tier (Tier 9):** `DynamicBudgetEngine` (`tools/reasoning/dynamic_budget_engine.py`) is auto-enabled in `tools/orchestration/multi_model_gateway.py` (`enable_dynamic_budget=True`) and invoked in `tools/design/super_plan_routing.py`, yet Gate 11 listed it under `RESEARCH_SIMULATION_TIERS`.
2. **Vacuous Gate 11 Probes (Tiers 3, 5, 6, 7):** Tier 3 checked raw character length instead of BPE tokens; Tier 5 accepted `saved_t5 == 0`; Tier 6 executed an empty batch (`execute_batch([])`); Tier 7 evaluated `calculate_token_savings()` on a trivial stub without executing `filter_in_memory()` or checking the security firewall.
3. **BPE Token Inflation (Tiers 8 & 12):**
   - `ASTSymbolMinifier` converted 4 spaces to tabs (`+70` to `+113` BPE tokens in `cl100k_base`) and excluded `alias_map` token cost, causing real files to inflate by `+4.78%` (`gate_11_token_reduction.py`: `-291` net tokens) and `+10.83%` (`super_plan_engine.py`: `-1,296` net tokens).
   - `MicroDSLCompiler` used `ceil(len / 4)` and unconditionally appended `BUDGET[max=1024,think=0]`, inflating a 34-token intent to 50 BPE tokens (`-47.06%`) and a 5-token short intent (`"Lint tools/core/cli.py"`) to 32 BPE tokens (`-540%`).
4. **Heuristic Accounting & Undisclosed Baselines (Tiers 5 & 14):** `TelegraphicEnforcer` estimated savings via `chars / 3.8` with narrow filler coverage; `CounterfactualDistiller` used `ceil(len / 4)` against a hardcoded `12 * 150 = 1,800` baseline without disclosing `baseline_kind`.
5. **Latency-Only Mislabeling (Tier 11):** `RepoSpeculativeEngine` reduces decoding forward-pass latency rather than billable token count and must be tagged separately from token-saving buckets.

## 2. Decisions

1. **Tier 5 (`tools/reasoning/telegraphic_enforcer.py`):** Route token accounting through `tools.core.token_estimator.count_tokens`, expand anchored EN/VI filler lead-in patterns while masking triple-backtick fenced code blocks verbatim, and add `purify_conversation_history()` to strip filler from older assistant turns without altering system, user, or recent turns.
2. **Tier 8 (`tools/context/ast_symbol_minifier.py`):** Default `compress_indentation=False`, filter aliases by occurrence frequency (`min_occurrences=3`) and positive estimated net-BPE gain, include `alias_map_tokens` in `total_payload_tokens` and `net_saved_tokens` (`include_map_cost=True`), and fall back to comment-stripping or unmodified no-op (`activated=False`, `saved_tokens=0`) whenever non-forced `net_saved_tokens <= 0`.
3. **Tier 12 (`tools/context/symbolic_micro_dsl.py`):** Route `calculate_compression()` through `tools.core.token_estimator` with provenance fields (`estimator_engine`, `is_exact`, `measurement_kind="offline_estimate"`), emit `BUDGET[...]` only when non-default or `include_budget=True`, and add `should_compress_to_dsl()` as a strict BPE break-even guard.
4. **Tier 14 (`tools/context/counterfactual_distiller.py`):** Route `calculate_token_savings()` through `tools.core.token_estimator`, accept optional `baseline_prompt` for measured comparisons (`baseline_kind="measured_prompt"`), and disclose the default synthetic fallback (`baseline_kind="synthetic_150tok_per_example"`, `measurement_kind="offline_estimate"`).
5. **Gate 11 (`tools/core/gates/gate_11_token_reduction.py`):**
   - Promote Tier 9 to `PRODUCTION_ACTIVE_TIERS` (`10` Production-Active: `[1, 2, 3, 4, 5, 6, 7, 9, 10, 15]`; `5` Research-Simulation: `[8, 11, 12, 13, 14]`; `Core-6` unchanged: `[1, 2, 3, 4, 10, 15]`).
   - Replace vacuous probes on Tiers 3, 5, 6, 7, and 9 with real behavioral and BPE assertions while keeping Tier 6 strictly isolated from Tier 3 imports (two `read_slice` operations).
   - Export additive `tier_telemetry` (`TierTelemetryDTO`) for all 15 tiers, explicitly tagging Tier 11 as `savings_bucket="latency_only_zero_token_savings"`.
   - Maintain Gate 11 execution latency well under the `1.0s` POSIX budget (`~0.09s`) and preserve honest missing-tier headline reporting.

## 3. Empirical Results (Before vs After)

| Tier / Subsystem | Before | After |
|---|---|---|
| Tier 8 `ASTSymbolMinifier` (`gate_11_token_reduction.py`) | `-291` net BPE tok (`-4.78%`, 78 aliases) | **`+377` net BPE tok** (`+6.19%`, 2 profitable aliases) |
| Tier 8 `ASTSymbolMinifier` (`super_plan_engine.py`) | `-1,296` net BPE tok (`-10.83%`, 216 aliases) | **`+267` net BPE tok** (`+2.23%`, 12 profitable aliases) |
| Tier 12 `MicroDSLCompiler` benchmark (66 BPE tok input) | `43` BPE tok (`34.8%`, heuristic misreported higher) | **`31` BPE tok (`53.0%` exact BPE)**; short prompts blocked by break-even guard |
| Gate 11 Classification | `9` Production-Active / `6` Simulation | **`10` Production-Active / `5` Simulation** (Tier 9 promoted; Tier 11 latency-only) |
| Gate 11 Probes (Tiers 3, 5, 6, 7, 9) | Char len / `saved=0` / empty batch / stub | Real BPE, >70% rewrite rejection, 2-op batch, sandbox filter + firewall, fence-safe stop guard |

## 4. Consequences

- **Positive:** Gate 11 now mechanically rejects regressed/vacuous Tier 3, 5, 6, 7, and 9 behaviors, prevents BPE inflation in Tiers 8 and 12, and transparently reports ADR-0052 savings buckets across all 15 tiers with zero runtime overhead regression.
- **Trade-off:** Downstream test assertions expecting the legacy `9/6` split must reflect `10/5`; all new DTO/dict keys remain strictly additive for backward compatibility.
