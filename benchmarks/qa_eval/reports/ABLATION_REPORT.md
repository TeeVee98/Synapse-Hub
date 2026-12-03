<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98) -->
<!-- SPDX-License-Identifier: MIT -->

# Synapse-Hub Ablation Benchmark & Complexity Tax Report (100 Tasks)

Replay timestamp: 2026-12-03T03:24:43.939241+00:00 · Challenges loaded: 100

Evidence mode: deterministic replay. The locator check uses recorded DOM attributes and
a recorded expected locator. Unsupported and failed cases stay in the denominator.

Estimated latency, tokens and cost describe modeled tier budgets. Replay elapsed
time measures the local evaluator. HIDR counts gate rejections per replayed task.

| Tier | Configuration | Passed / Total | Unsupported | Replay pass rate | Estimated mean latency (s) | Estimated mean tokens | Estimated mean cost (USD) | HIDR | Replay elapsed (s) | Frontier |
|---|---|---|---|---|---|---|---|---|---|---|
| C0 | Pure Zero-Shot (No Harness) | 1 / 100 | 78 | 1.0% | 1.605 | 1940 | 0.000177 | 0.0% | 0.002 | Dominated in replay |
| C1 | Rules-Only (Base Standards) | 14 / 100 | 78 | 14.0% | 1.925 | 2385 | 0.000216 | 0.0% | 0.002 | Dominated in replay |
| C2 | Deterministic Gatekeeper | 14 / 100 | 78 | 14.0% | 2.005 | 2385 | 0.000216 | 0.0% | 0.002 | Dominated in replay |
| C3 | Resilient Context (Slicer + Circuit Breaker) | 14 / 100 | 78 | 14.0% | 0.678 | 242 | 0.000037 | 0.0% | 0.003 | On replay frontier |
| C4 | Dynamic Cognitive (Self-Discover/Step-Back) | 14 / 100 | 78 | 14.0% | 3.828 | 1092 | 0.000152 | 0.0% | 0.003 | Dominated in replay |
| C5 | Full Monolithic Suite (10 Gates + CoVe + Mutator) | 14 / 100 | 78 | 14.0% | 15.278 | 4792 | 0.000632 | 0.0% | 0.004 | Dominated in replay |

## Replay pass rate chart

One bar character represents five percentage points.

```text
C0   1.0%
C1  14.0% ###
C2  14.0% ###
C3  14.0% ###
C4  14.0% ###
C5  14.0% ###
```

See the [benchmark guide](../README.md#7-paired-hub-evaluation-protocol) for live pilot methodology and results.
