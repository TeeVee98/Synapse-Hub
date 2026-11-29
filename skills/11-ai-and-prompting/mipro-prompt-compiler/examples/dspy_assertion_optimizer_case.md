<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# MIPROv2 Prompt Screening & Mutation Certification Walkthrough

> **Objective:** Screen candidate assertion instructions offline under `800` tokens (`SCREENED_ONLY`, `mutation_status: "UNMEASURED"`), then verify real AST mutant kill rates via `micro_mutator.py` (`>= 85%` measured with `applicable_mutants > 0`) before issuing `APPROVED`.

---

## 1. Input DSPy Signature Specification

<!-- classification: illustrative -->
```python
from tools.orchestration.dspy_qa_signatures import AssertionGeneratorSignature

# Illustrative signature specification
signature = AssertionGeneratorSignature(
    input_fields=["page_class_context", "user_action", "expected_state"],
    output_fields=["defensive_assertions", "state_verification_code"]
)
```

---

## 2. Offline Heuristic Screening (`tools/lint/mipro_assertion_tuner.py`)

Run the default 20-trial offline screening pass:

<!-- classification: illustrative -->
```bash
python3 tools/lint/mipro_assertion_tuner.py compile-module \
  --signature "AssertionGenerator" \
  --trials 20 \
  --out-module compiled/optimized_assertion_gen.json
```

The generated JSON artifact records `measurement_kind: "heuristic_screening"`, `heuristic_screening_score`, `applicable_mutants: 0`, `mutation_score: null`, `mutation_status: "UNMEASURED"`, and `certification: "SCREENED_ONLY"`.

---

## 3. Illustrative Screening Log (Within `--trials 20`)

> **Note:** The values below are **illustrative** screening candidates within a 20-trial offline pass, not live mutation execution receipts.

| Trial | Candidate Instruction Phrasing | Demo Count | Heuristic Screening Score (Illustrative) | Token Estimate | Screening Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Trial 1** | *"Generate defensive assertions validating element visibility and business state."* | 2 demos | 0.86 | 240 tokens | `SCREENED_ONLY` |
| **Trial 8** | *"Synthesize Clean POM defensive assertions verifying non-empty data grids and exact error toasts."* | 3 demos | 0.81 | 285 tokens | `SCREENED_ONLY` |
| **Trial 18** | *"Formulate multi-tier boundary assertions avoiding tautologies, verifying UI modal state, status badges, and database records."* | 3 demos | **0.96** | 285 tokens | `SCREENED_ONLY` (Selected Candidate) |

---

## 4. Live Mutation Verification Gate (Observed Metrics Required for `APPROVED`)

Running `evaluate` on a `SCREENED_ONLY` artifact fails closed (`status: "FAIL"`, `mutation_status: "UNMEASURED"`). Only after running live AST mutation verification (`evaluate_with_mutator` / `tools/lint/micro_mutator.py`) with `applicable_mutants > 0` and recording observed `killed_mutants` / `mutation_score >= 0.85` (`mutation_status: "MEASURED"`) will `evaluate` issue `certification: "APPROVED"`.
