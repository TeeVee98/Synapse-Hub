# Empirical Context & Token Reduction Benchmark (Dual-Track)

> **Scientific Disclosure:** This benchmark distinguishes between:
> 1. **Track 1 (Synthetic Micro-Workloads):** Deterministic micro-workloads evaluating isolated context patterns (`provider_observed=false`).
> 2. **Track 2 (Empirical Reference Suites):** Live static file inspections on real example workspaces within the repository (`provider_observed=false`).
> - **Tokenizer Engine:** `cl100k_base` (Exact: `True`) — Mode: `exact_bpe`, Error Bound: `+/-0.0%`
> - **Active Encoding / Reference Scope:** `cl100k_base` (Reference: `cl100k_base` — Standard OpenAI BPE encoding for LLMs).
> - **Billing Notice:** Offline estimates do not represent live LLM provider billing usage. Live provider ROI is only verified via paired provider runs (`tools/context/paired_provider_benchmark.py --live` / `--replay-receipts`).

## 5-Bucket Savings Taxonomy Summary (Non-Summable)

| Bucket | Value | Provenance |
|---|---:|---|
| 1. Input Tokens Avoided (Live Provider) | `0` | `provider_observed=False` (not measured here) |
| 2. Provider Cache Economics | `Unobserved` | Measured only via live/replayed provider receipts |
| 3. Output / Thinking Tokens Avoided | `0` | `provider_observed=False` (not measured here) |
| 4. Avoided Disk Read (I/O Bytes) | `1,760,339` bytes | Track 2 static workspace filesystem delta |
| 5. Offline Estimated Tokens Saved | `1,973` | Track 1 synthetic micro-workloads (`exact_bpe`) |

## Track 1: Deterministic Micro-Workload Benchmark (Synthetic)

| Metric | Naive LLM Baseline | Synapse Hub Swarm | Empirical Impact |
|---|:---:|:---:|:---:|
| **Total Tokens Consumed** | `2,396` tokens | `423` tokens | **-1,973 tokens** |
| **Context Efficiency Gain** | Baseline (100%) | Optimized (17.7%) | **+82.35% reduction** |
| **Enterprise Threshold (>= 40%)** | — | — | **✅ PASS (Exceeded)** |

### Scenario Breakdown

| ID | Scenario | Baseline Tokens | Synapse Tokens | Tokens Saved | Reduction (%) | Status |
|---|---|:---:|:---:|:---:|:---:|:---:|
| `SCN-01-AUTH` | **Authentication & Session Initialization** | 734 | 147 | -587 | **79.97%** | ✅ PASS |
| `SCN-02-GRID` | **Data Table Grid & Entity Mutation** | 799 | 56 | -743 | **92.99%** | ✅ PASS |
| `SCN-03-MONOLITH` | **Page Class Inspection & Refactoring** | 372 | 111 | -261 | **70.16%** | ✅ PASS |
| `SCN-04-TRIAGE` | **Failure Autopsy & Triage Diagnostics** | 491 | 109 | -382 | **77.8%** | ✅ PASS |

## Track 2: Empirical Reference Suites Benchmark (Static Workspace Inspection)

> *Methodology: Dynamically enumerates all 15 rules and 57 skills in repository without static per-skill multiplier assumptions.*
> *Disclosure: 'Avoided Disk Read (I/O)' measures filesystem file size bytes not read from storage; it is strictly distinguished from context tokens and is not billed token savings.*

| Reference Project | Detected Stack | Confidence | Catalog Summary Saved | Full Hydration Saved | Avoided Disk Read (I/O) |
|---|---|:---:|:---:|:---:|:---:|
| **Playwright CRM Suite** | `playwright` | 1.0 | **12,488** (78.9%) | **102,602** (84.0%) | ~412 KB |
| **Pytest API Suite** | `api` | 0.8 | **11,755** (74.3%) | **104,599** (85.6%) | ~421 KB |
| **Katalon Suite** | `katalon` | 1.0 | **13,237** (83.6%) | **109,740** (89.8%) | ~442 KB |
| **Selenium Suite** | `selenium` | 0.9 | **13,237** (83.6%) | **109,740** (89.8%) | ~442 KB |

## Key Optimization Drivers

1. **Zero-Second Auth (`storageState.json`):** Bypasses repetitive login forms and CSRF redirect loops.
2. **Accessibility Object Model (AOM):** Extracts compact semantic trees (< 500 tokens) instead of bloated 2,000+ line raw HTML.
3. **Flat Clean POM Separation:** Scopes business methods without cluttering scripts with raw selectors.
4. **Pinpoint Log Distillation:** Replaces hundreds of lines of noise with focused, evidence-preserving triage blocks.

*Report generated: `2026-12-17T01:15:39.210538+00:00` by `tools/benchmark_swarm_context.py`*