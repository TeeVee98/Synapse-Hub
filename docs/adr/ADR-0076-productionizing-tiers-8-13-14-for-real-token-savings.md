<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0076: Productionizing Tiers 8, 13, and 14 for Real Token and Cost Savings (Wave 2)

- **Status:** Accepted
- **Date:** 2026-12-20
- **Author:** Thế Vị (@TeeVee98) & Synapse Hub Engineering
- **Supersedes / Builds On:** [ADR-0075](ADR-0075-gate-11-empirical-bpe-verification-and-tier-honesty.md), [ADR-0052](ADR-0052-context-caching-proxy-and-budget-engine.md)

## Context

Following Wave 1 (`ADR-0075`), Gate 11 classified the 15 token-reduction tiers honestly as **10 Production-Active** and **5 Research-Simulation** (`[8, 11, 12, 13, 14]`). While Wave 1 fixed negative-BPE regressions and fake estimates, Tiers 8, 13, and 14 remained unwired from runtime workflows:

- **Tier 8 (`ast_symbol_minifier.py`):** Identifier aliasing required sending an alias map alongside every slice, limiting real-world gains on small slices and risking symbol confusion.
- **Tier 13 (`logprob_branching_engine.py`):** `PrefixBranchingEngine` depended on streaming token-level `logprobs` not exposed consistently across commercial cloud APIs.
- **Tier 14 (`counterfactual_distiller.py`):** `distill()` backfilled unrelated pairs even when no failure boundary matched, risking prompt bloat if wired blindly into healing flows.

Meanwhile, Tiers 11 and 12 remained intentionally outside Wave 2 scope:
- **Tier 11 (`suffix_speculative_decoder.py`):** Latency-only optimization (prompt lookup / speculative decoding) requiring self-hosted serving engines or provider Predicted Outputs; produces zero billable token reduction.
- **Tier 12 (`symbolic_micro_dsl.py`):** Beneficial only in high-repetition multi-agent dispatch loops where the grammar sits once inside a cached prefix.

## Decision

1. **Tier 14 — Relevance-Gated Distillation Wired into `auto_heal.py`:**
   - Added `load_learned_pairs()`, `record_learned_pair()` (atomic temp-file + `os.replace`, deduplicated by `pair_id`, fail-safe `[]` on missing/corrupt JSON), and `distill_for_failure(..., exact_k=2, min_score=2.0)` to `CounterfactualDistiller` in `tools/context/counterfactual_distiller.py`.
   - Zero backfill: unrelated error signatures return `[]` (`0` injected tokens).
   - Wired into `tools/heal/auto_heal.py::diagnose_and_plan_heal` via `_attach_counterfactual_guidance()` strictly when **both** `macro_cache_match` and `cache_solution` miss, using `.synapse/runtime/counterfactual_pairs.json`. Cache and MacroCache hits incur zero injected tokens.

2. **Tier 8 — Identifier-Preserving Comment Compaction Wired into `context_slicer.py`:**
   - Added `ASTSymbolMinifier.compact_comments_only(source_code, threshold=300, force=False)` stripping non-essential comments and collapsing 3+ blank lines (`\n{4,}` -> `\n\n\n`) while preserving 100% of identifiers, SPDX/license headers, shebangs, and linter directives (`# noqa`, `# type: ignore`, `# pragma:`, `# pylint:`, `# synapse-ignore`). Includes AST syntax guard and strict net-BPE no-op fallback (`net_saved_tokens <= 0` returns original source verbatim).
   - Wired lazily into `ContextSlicer.read_compact_slice()` for `.py` files so `ContextSlicer.slice_context()` and Gate 11 Tier 3 remain completely decoupled from Tier 8.

3. **Tier 13 — Cloud-Compatible Test-Driven Model Escalation Wired into `multi_model_gateway.py`:**
   - Added frozen `EscalationTierDTO`, `EscalationDecisionDTO`, and `TestDrivenEscalationPolicy` to `tools/reasoning/logprob_branching_engine.py` (preserving `PrefixBranchingEngine` intact). Invokes the cheapest tier first and escalates at most `max_escalations` times only when a deterministic `verifier(output)` returns `False`, reporting exact cost delta against invoking the flagship tier directly (including honest negative overhead when escalation fires).
   - Added opt-in `execute_escalated_gateway_call()` in `tools/orchestration/multi_model_gateway.py` reusing `execute_stdlib_gateway_call()` untouched. Short-circuits immediately on non-retryable local/guard rejections (`EMPTY_USER_PROMPT`, `OFFLINE_MODE_ACTIVE`, `GATEWAY_OPT_IN_REQUIRED`, `MISSING_PROVIDER_CREDENTIALS`) and appends `"test_driven_escalation"` to `applied_optimizations` on success.

4. **Gate 11 Promotion (`10/5 -> 13/2`):**
   - Promoted Tiers 8, 13, and 14 to `PRODUCTION_ACTIVE_TIERS` (`[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 14, 15]`; `supporting_production=[5, 6, 7, 8, 9, 13, 14]`; `CORE_PRODUCTION_TIERS` unchanged at 6).
   - Kept `RESEARCH_SIMULATION_TIERS = [11, 12]`.
   - Replaced `hasattr` checks on Tiers 8, 13, and 14 with self-contained behavioral probes (zero cross-tier imports) and updated `tier_telemetry` with `wired_in_production=True` while preserving `provider_observed=False` honesty for offline/local measurements.

## Empirical Measurements (`cl100k_base` Exact BPE, Local Verification)

| Tier | Measurement | Result | Notes |
|---|---|---|---|
| **Tier 8** | `compact_comments_only` on `gate_11_token_reduction.py` | `9,592 -> 9,228` tok (**-364 tok, -3.79%**) | 100% identifiers, SPDX, and directives preserved |
| **Tier 8** | `compact_comments_only` on `super_plan_engine.py` | `11,968 -> 11,737` tok (**-231 tok, -1.93%**) | No-op guard prevents inflation on clean/small files |
| **Tier 13** | `gemini-3.8-flash` (`$0.075/$0.30`) -> `gemini-4-neon` (`$3.00/$15.00`), 1,000 in / 400 out | Pass: `$0.000195` vs `$0.009` (**97.83% cost savings**); Escalate: `$0.009195` (**-2.17%**) | Honest double-call overhead reported on escalation |
| **Tier 14** | `"waitForTimeout flaky locator timeout"` vs `"totally unrelated xyzzy qqq error"` | Hit: `['FLAKY_001', 'FLAKY_002']` (`211` tok vs `1,800` disclosed synthetic baseline, **-88.3%**); Miss: `[]` (`0` tok) | Zero wasted tokens on cache/macro hits or unrelated misses |
| **Gate 11** | Full Hub run (`mode="HUB"`) | **PASS (`13/13` active, `2/2` simulation, `0.155s`)** | `estimator=cl100k_base`, `is_exact=True`, `provider_observed=False` |

## Consequences

- **Positive:** 13 of 15 Gate 11 tiers are now genuinely wired into production paths with non-vacuous behavioral probes and zero cross-tier coupling in isolation tests.
- **Honest Limitations:** Tier 14's `88.3%` figure uses the disclosed `synthetic_150tok_per_example` baseline unless callers supply `baseline_prompt`. Tier 13 reports cost savings (`cost_avoided_via_escalation`) rather than billable token count reduction. Live provider billing verification remains opt-in (`provider_observed=False`).
- **Deferred:** Tier 11 stays `latency_only_zero_token_savings` and Tier 12 stays `research_simulation` until dedicated multi-agent prefix-cached DSL dispatch or self-hosted speculative serving is adopted.
