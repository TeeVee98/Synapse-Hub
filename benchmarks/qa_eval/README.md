# QA Agent Heuristic Regression Benchmark (45 Challenge Vectors)

> **Synthetic Regression Harness for Deterministic Test-Healing Engines & Quality Sentinels**  
> Verifies self-healing locator cascades, API contract drift heuristics, timing barriers, AST mutation sensitivity, and security scopes across 45 curated production failure vectors without calling external cloud LLMs.

---

## 1. Scope & Design Philosophy

When building autonomous testing sentinels, rule patterns and heuristics must be rigorously guarded against regressions. 

This Benchmark Suite serves as a **deterministic, offline regression test harness** that validates:
1. **Heuristic Recovery Rate (%):** Verification that the hub's rule cascades correctly resolve known failure vectors.
2. **Harness Latency (MTTR):** Local rule evaluation latency in seconds (< 0.1s offline).
3. **AST Mutation Sensitivity:** Verification that assertion sensitivity catches injected syntactic mutants ($\ge 80\%$).
4. **Action Safety Firewall:** Assurance that suggested remedies comply with non-destructive action policies (`safety_firewall.py`).
5. **Truth Anchor Negative Controls:** Assurance that genuine AUT application defects are reported honestly without manufacturing fake passes.

> ⚠️ **Important Methodology & Claims Disclaimer:**  
> This harness is an **internal synthetic benchmark**, not an end-to-end evaluation of live multi-turn LLM agents against cloud APIs. Challenges evaluate deterministic rule-based and heuristic matchers (`heuristic_locator_matcher.py`, `micro_mutator.py`, `safety_firewall.py`). Token counts are character-density heuristics and MTTR represents local processor execution time. Live agent benchmarking with multi-turn API telemetry is planned for future releases. We make zero claims of "#1 ranking" or "best in class" without independent third-party double-blind audits.

---

## 2. Failure Domains & Challenge Taxonomy

The benchmark consists of 45 curated challenge vectors across 11 failure domains:

| Domain | Challenges | Scenarios Covered |
| :--- | :---: | :--- |
| **`locator_drift`** | 5 | Dynamic CSS-in-JS hashes, nested Shadow DOM piercing, CTA text changes, `id` removal, `<a>` to `<button>` ARIA transformation. |
| **`api_contract_drift`** | 5 | Integer to String type mutation, response field rename, nested object flattening, status code shifts (200 $\rightarrow$ 201), Bearer auth headers. |
| **`timing_and_race`** | 5 | 3.5s network throttling, PrimeNG modal backdrop fading intercept, debounced search race, async SVG charts, infinite scroll lazy chunking. |
| **`stale_and_mutation`** | 5 | WebSocket live ticker table re-renders, tab switch DOM detachments, table pagination stale indices, modal re-instantiation, i18n locale swaps. |
| **`fake_pass_tautology`** | 5 | Swallowed HTTP 500 in empty catch blocks, zero-assertion smoke tests, tautological `assert true == true`, unawaited async assertions, unbounded relational checks. |
| **`browser`** | 3 | Sticky navigation header overlap, HTML5 canvas high-DPI coordinate layout shift, WebKit dropdown detachment. |
| **`contract`** | 3 | Consumer-Driven Contract (CDC) Pact header drift, OpenAPI 3.1 optional-to-required enum breaking change, GraphQL dropped deprecated query. |
| **`security`** | 4 | Reflected XSS parameter vulnerability, BOLA/IDOR missing authorization guard, plaintext secret token in query param, SSRF metadata callback attempt. |
| **`test_design`** | 3 | Boundary value off-by-one tier threshold, combinatorial pairwise interaction defect (DarkMode + RTL), invalid FSM state transition. |
| **`triage`** | 3 | Shared database unique key collision flakiness, multi-stack trace cascading 503 isolation, unhandled promise rejection crash. |
| **`negative_control`** | 4 | Genuine business logic discount bug, admin endpoint permissive authorization bypass, cascading tenant delete, omitted mandatory order ID. |

---

## 3. Running the Benchmark

### Run Complete Paired Suite (All 45 Challenges):
```bash
python benchmarks/qa_eval/eval_runner.py
```

### Run with Pure JSON Output:
```bash
python benchmarks/qa_eval/eval_runner.py --json
```

### Run by Specific Category:
```bash
# Evaluate only locator drift challenges
python benchmarks/qa_eval/eval_runner.py --category locator_drift

# Evaluate only API contract drift challenges
python benchmarks/qa_eval/eval_runner.py --category api_contract_drift

# Evaluate only security and DAST challenges
python benchmarks/qa_eval/eval_runner.py --category security
```

---

## 4. Adoption Metrics Disambiguation

To maintain rigorous transparency, Synapse Hub defines adoption metrics unambiguously:
- **Registry Downloads / Installs:** Total NPM package downloads or PyPI wheel pulls. Reflects distribution reach, **NOT** active recurring human engagement.
- **Active / Repeat Usage:** Defined strictly as recurring CI/CD executions of `verify_all.py`, daily `infer_linter` scans, or pre-commit hook runs on active repositories.
- **Prohibition:** Repository stars and raw download counts are strictly prohibited from being conflated with or advertised as active users.

### Output Formats:
- **Terminal Summary:** Colorized table with resolution status, latency, and heuristic token footprints.
- **Markdown Report:** Formatted executive report at `benchmarks/qa_eval/reports/BENCHMARK_REPORT.md`.
- **JSON Telemetry:** Machine-readable metrics at `benchmarks/qa_eval/reports/eval_results.json`.

---

## 5. Current Harness Telemetry

| Benchmark Metric | Harness Result | Validation Mechanism |
| :--- | :---: | :--- |
| **Deterministic Rule Resolution** | **100% (45/45)** | Verified via heuristic cascade & dataset expectations |
| **Harness Evaluation MTTR** | **< 0.1s** | Local Python runtime execution |
| **Heuristic Token Footprint** | **~93.8 tokens / vector** | Lexical character-to-token compression ratio |
| **Mutation Score Gate** | **$\ge 80\%$** | Verified via `micro_mutator.py` |
| **Action Safety Clearance** | **100% (Pass)** | Verified via `safety_firewall.py` non-destructive policy |

---

## 6. Held-Out Live Model Evaluation (`live_evaluation.py`)

While the deterministic 45-vector offline benchmark (`eval_runner.py`) remains strictly unchanged for regression baselines, `benchmarks/qa_eval/live_evaluation.py` scores recorded live model executions against a frozen held-out QA dataset using imported provider receipts:

- **Pre-Call Governance:** Requires explicit `budget_approved` and `rubric_approved` sign-off in the dataset manifest before any live ranking is certified.
- **Comparable Multi-Run Metrics:** Scores recorded runs across a frozen held-out task set (pilot baseline: 2 models x 20 tasks x 3 runs) reporting successes with explicit denominator, 95% confidence uncertainty intervals, real `cost_per_success_usd`, `latency_p95_ms`, `fallback_success_rate`, and missing/unreviewed data counts.
- **Strict Non-Comparable Guard:** Missing provider telemetry, mismatched `dataset_digest`, or missing `human_verdict` entries block ranking (`ranking_eligible = false`).

```bash
python3 benchmarks/qa_eval/live_evaluation.py \
  --dataset benchmarks/qa_eval/reports/heldout_manifest.json \
  --records benchmarks/qa_eval/reports/imported_receipts.json \
  --require-comparable --json
```

## 7. Paired Hub Evaluation Protocol

**Evidence status.** Two paired pilots completed 144 slots each on 2026-12-03.
[ADR-0049](../../docs/adr/ADR-0049-qa-reasoning-evidence.md#live-evidence)
records the observed accuracy, uncertainty and limits of each result.
The [ablation replay report](reports/ABLATION_REPORT.md) measures the local
evaluator and labels modeled model budgets as estimates.

### Freeze the experiment

1. Freeze 24 unseen tasks, six per stratum: QA failure triage, boundary and
   requirement reasoning, multi-file contract tracing, and underspecified
   questions. Include contradictory evidence and at least one underdetermined
   case per stratum. Keep the hidden criteria and tests outside the agent workspace.
2. Before execution, record task and fixture digests, the rubric and its digest,
   the provider model revision, prompt and reasoning settings, arm assignment,
   per-run ceilings, budget approval and stopping rule. Agree on a latency p95
   ceiling. Use the same time, token and tool limits in both arms.
3. Assign three fresh runs per task in each arm for 144 attempted slots. Start
   from identical source and inputs. Use separate fresh sessions and caches.
   Counterbalance which arm runs first. The off arm excludes Hub rules, hooks,
   user-level skills and memory. Record the loaded Hub artifacts and actual
   Hub calls in the on arm. Record seed support and keep slots for timeouts,
   missing outputs and over-budget runs.

### Collect and grade evidence

- Collect the provider usage, cost and wall-clock timings per slot along with
  the original output. Use one receipt export per arm with the same genuine
  model ID and frozen dataset digest. Hash and retain both raw exports.
- Apply the hidden rubric independently to each attempted slot. Score diagnosis,
  evidence and the task-specific discriminator. For underdetermined cases,
  require the answer to identify the missing fact. Retain missing or incomplete
  slots in the denominator as non-successes and report their reason.
- Pair matching artifacts by task ID and run index. Use stable IDs such as
  `case-01/run-1` in the blind input. Each case has `id`, `brief`, `on` and
  `off` fields, with an absent artifact represented by `null`. Send one
  counterbalanced packet to each of two independent reviewers. Keep the key,
  original artifacts and other packet with the coordinator. Use preferences as a
  secondary endpoint and retain ties, missing artifacts, incomplete ballots and
  order flips. See [ADR-0046](../../docs/adr/ADR-0046-verification-scope.md).

```bash
python benchmarks/qa_eval/live_evaluation.py --dataset frozen.json --records on-receipts.json --json
python benchmarks/qa_eval/live_evaluation.py --dataset frozen.json --records off-receipts.json --json
python benchmarks/qa_eval/blind_comparison.py prepare pairs.json blind-run --seed 83
python benchmarks/qa_eval/blind_comparison.py score blind-run votes-1.json votes-2.json
```

Keep the per-arm JSON even if the live scorer returns an incomplete verdict.
Join the raw slots by task ID and run index. Report absolute task success by
arm and the paired difference in percentage points. Average the three repeats
within each task and bootstrap the 24 whole task pairs for a 95% interval.
Report the per-stratum outcomes, false-confident answers, correct abstentions,
actual tokens, cost per success and latency p95.

The proposed adoption criterion is at least +5 percentage points, a positive
lower 95% bound, no increase in observed false-confident answers and p95 within
the agreed ceiling. Report an inconclusive interval and freeze a fresh sample
before extending the experiment.
