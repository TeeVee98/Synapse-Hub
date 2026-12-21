---
name: mipro-prompt-compiler
description: "MIPROv2 Bayesian teleprompter optimizer and few-shot compiler tuning prompt instructions against AST mutation kill scores. Use when optimizing QA prompts or compiling few-shot assertion generators."
category: architecture_and_analysis
version: "1.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "ISTQB CT-GenAI / OWASP LLM Top 10:2025 / DSPy MIPROv2"
last_verified: "2026-12-21"
freshness_ttl_days: 60
upstream_refs:
  - "https://dspy.ai/"
---
# MIPROv2 Prompt Compiler Skill — Bayesian Few-Shot & Assertion Optimization

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** MIPROv2 Bayesian teleprompter optimizer and few-shot compiler tuning prompt instructions against AST mutation kill scores. Use when optimizing QA prompts or compiling few-shot assertion generators.
- **Activation Scope:** Domain workflows for `11-ai-and-prompting` involving `mipro-prompt-compiler`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT optimize prompts without an objective, measurable evaluation metric.
- Do NOT overfit prompt candidates to small or biased training datasets.
- Do NOT deploy compiled prompts without evaluating regression performance.
- **Sibling Skill Boundaries:**
  - meta-prompt-crafter crafts initial prompt architectures; mipro-prompt-compiler applies Bayesian optimization to tune prompt instructions and demonstrations.

---

## 3. Ordered Execution Workflow

> **Paradigm Attribution:** Inspired by **Stanford NLP DSPy v2 (MIPROv2 Teleprompter) & Optuna TPE**.  
> **Core Principle:** Transition from subjective handcrafted prompting to algorithmic Bayesian compilation. Tune instruction phrasing and select the highest-leverage few-shot demonstrations to maximize AST mutant detection ($\ge 85\%$) while keeping token footprint under 800 tokens.

---

### The MIPROv2 Compilation Pipeline

```mermaid
flowchart LR
    Sig["QA Signature<br/>tools/orchestration/typed_prompt_signatures.py"] --> Tuner["MIPROv2 Prompt Tuner<br/>tools/lint/mipro_assertion_tuner.py"]
    Vault["Few-Shot Demonstrations<br/>tools/hub/skill_vault.py"] --> Tuner
    Tuner --> Trials["20 Iterative Trials<br/>Offline Heuristic Screening"]
    Trials --> Export["Screened Prompt Module<br/>SCREENED_ONLY / mutation_status=UNMEASURED"]
    Export --> Eval["Live AST Mutation Gate<br/>micro_mutator.py (applicable_mutants > 0, Kill Rate >= 85%)"]
```

1. **Stage 1 — Offline Heuristic Screening (`compile-module`):**
   - Explores candidate instruction phrasings and few-shot demonstrations offline without LLM API calls.
   - Emits `measurement_kind: "heuristic_screening"`, `heuristic_screening_score`, `applicable_mutants: 0`, `killed_mutants: 0`, `mutation_score: null`, `mutation_status: "UNMEASURED"`, and `certification: "SCREENED_ONLY"`.
   - Never presents a heuristic screening score as a real mutation kill score.

2. **Stage 2 — Live AST Mutation Verification (`evaluate_with_mutator` / `evaluate`):**
   - Connects to `tools/lint/micro_mutator.py` to execute real syntactic AST mutants.
   - Fails closed (`mutation_status: "UNMEASURED"`, `certification: "REJECTED"`) whenever `applicable_mutants == 0` (zero hardcoded score fallback).
   - `evaluate` refuses `APPROVED` on `SCREENED_ONLY` artifacts and grants `APPROVED` strictly when `mutation_status == "MEASURED"`, `applicable_mutants > 0`, and `mutation_score >= 0.85`.

3. **Compiled Module Artifact & Walkthrough:**
   - Produces a frozen, deterministic JSON specification ready for live mutation certification before deployment.
   - See [`examples/dspy_assertion_optimizer_case.md`](examples/dspy_assertion_optimizer_case.md) for an end-to-end walkthrough distinguishing illustrative screening logs from observed mutation receipts.

---

### CLI Tool Usage

Autonomous commands via `tools/lint/mipro_assertion_tuner.py`:

<!-- classification: illustrative -->
```bash
# 1. Screen and compile assertion generation prompt (emits SCREENED_ONLY / UNMEASURED)
python3 tools/lint/mipro_assertion_tuner.py compile-module \
  --signature "AssertionGenerator" \
  --trials 20 \
  --out-module compiled/optimized_assertion_gen.json

# 2. Evaluate compiled prompt module (fails closed unless live mutation_status=MEASURED & applicable_mutants > 0)
python3 tools/lint/mipro_assertion_tuner.py evaluate \
  --module compiled/optimized_assertion_gen.json

# 3. Evaluate RAG & LLM Faithfulness & Hallucination via NIST AI RMF
agent-qa ai-eval --query "..." --context "..." --answer "..." --gate-faithfulness 0.8
```

---

### NIST AI RMF & ISO 42001 Evaluation Sentinel
- Evaluate RAG triplets (Query-Context-Answer) and LLM outputs for groundedness (anti-hallucination), relevance, and prompt injection safety via `tools/lint/ai_eval_sentinel.py` (`agent-qa ai-eval`).

---

### Strict Operating Invariants

- **Screening vs Mutation Separation:** Offline `compile-module` emits `heuristic_screening_score` and `mutation_status: "UNMEASURED"` (`SCREENED_ONLY`); never substitute it for live mutation results.
- **Mutation Score Hard Floor:** Live mutation certification requires `applicable_mutants > 0` and a measured mutant kill rate of **>= 85%** (`evaluate`) / **>= 80%** (`evaluate_with_mutator`).
- **Token Ceiling:** Compiled prompts must not exceed **800 tokens**.
- **No Handcrafted Drift:** Do not manually edit compiled JSON modules; re-run `compile-module` when requirements evolve.

---

Apply the [RAG evaluation workflow](../ai-rag-and-llm-eval/SKILL.md) to held-out cases before promoting a tuned prompt.

### 2026 Compiler Baseline (DSPy 3.5.0)
- Leverage **DSPy 3.5.0** lighter LM adapters, graduated core modules (`dspy.RLM`, `dspy.Flex`, `dspy.GEPA`, `dspy.ReAct`), and native `History` + multimodal image support. Upgrade guide: [dspy_3_5_upgrade_guide.md](references/dspy_3_5_upgrade_guide.md) | example: [dspy_35_multimodal_history_eval.py](examples/dspy_35_multimodal_history_eval.py).

## 4. Verification Points & DoD

1. Offline `compile-module` emits `heuristic_screening_score` with `mutation_status: "UNMEASURED"` and `certification: "SCREENED_ONLY"`.
2. `evaluate` and `evaluate_with_mutator` fail closed when `applicable_mutants == 0` or live mutation is unmeasured.
3. Evaluation results record explicit `measurement_kind`, `applicable_mutants`, `killed_mutants`, and `mutation_status`.

---

## 5. Handoff Protocol

- **Deliverables:** Compiled prompt candidate, optimization trajectory log, and evaluation scorecard.
- **Next Subagent:** orchestrator
- **Output Format:** Compiled few-shot prompt artifacts, Bayesian trial scorecards, and evaluation metric deltas.

### Upstream Knowledge Upgrade (dspy-mipro-releases @ 3.5.1)
- **Verified Date:** `2026-12-21`
- **Source Citation:** [dspy-mipro-releases 3.5.1](https://github.com/stanfordnlp/dspy/releases/tag/3.5.1)
- **Editorial Rationale:** Concise additive QA guidance aligned with existing skill scope and progressive disclosure ceiling.
- **Guidance:** # DSPy 3.5.1 DSPy 3.5.1 removes `orjson` as a direct dependency and raises the managed Deno runtime minimum to 2.9.9 for an upstream V8 security fix. It also repairs an upgrade-time disk-cache miss introduced by the JSON switch and includes interpreter, adapter, and optimizer fixes. ```bash pip install --upgrade "dspy==3.5.1" ``` ## Highlights ### Fewer required dependencies, compatible cache keys — @isaacbmiller DSPy now uses Python's standard-library JSON rather than requiring `orjson` ([#1...
