---
name: rbt-manual-testing
description: "Comprehensive Risk-Based Testing (AI-RBT) 6-stage manual test case generation, Ambiguity Q&A analysis, Traceability Matrix, Field-Level Validation Checklist (25 input field types), Non-Functional scenarios (Double-Submit, Race Conditions), and Excel export formatting. Use when generating risk-based manual test cases and exploratory charters."
profiles: [enterprise-rbt, manual-qa]
category: test_automation_and_execution
version: "2.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "ISO/IEC/IEEE 29119-11 & ISTQB CT-GenAI / CTAL-TAE v2.0"
last_verified: "2026-12-16"
freshness_ttl_days: 120
upstream_refs:
  - "https://testing.googleblog.com/"
  - "https://softwaretestingstandard.org/"
---
# RBT Manual Testing (AI-Driven Risk-Based Testing Engine)

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Comprehensive Risk-Based Testing (AI-RBT) 6-stage manual test case generation, Ambiguity Q&A analysis, Traceability Matrix, Field-Level Validation Checklist (25 input field types), Non-Functional scenarios (Double-Submit, Race Conditions), and Excel export formatting. Use when generating risk-based manual test cases and exploratory charters.
- **Activation Scope:** Domain workflows for `02-test-design` involving `rbt-manual-testing`.

---

## 2. Non-Goals & Boundary Constraints

- Do NOT assign high risk scores uniformly across all features; differentiate by business impact and likelihood.
- Do NOT generate manual test suites without explicit step-by-step instructions, concrete test data, and verifiable expected results.
- Do NOT omit prerequisite setup/teardown or the mandatory `## Ambiguity & Assumptions Log`.
- **Sibling Skill Boundaries:** `gherkin-to-suite` compiles automated BDD suites; `rbt-manual-testing` designs risk-weighted manual test suites and Excel matrix exports.

---

## 3. Ordered Execution Workflow

### Modes & Routing (ISO/IEC/IEEE 29119-2 & 29119-3 Aligned)

| Mode | When to Use | Characteristics |
| :--- | :--- | :--- |
| **QUICK Mode** | Single screen, standalone form, rapid prototyping | 5-step pipeline with mandatory Ambiguity Checkpoint, EP/BVA, and quick exit criteria |
| **FULL RBT Mode** | Enterprise workflows, multi-screen BRDs, audit scope | 6-stage sequential pipeline with Ambiguity Q&A, RTM, RPN scoring, and conditional gates |

- **QUICK triggers:** `"quick test cases"`, `"generate test cases for registration form"`, small isolated scopes.
- **FULL RBT triggers:** `"/generate_manual_testcases_rbt"`, `"6-step RBT process"`, `"risk-based test plan"`, complex multi-module flows.

---

### Mode 1: QUICK Mode (5-Step Pipeline)

1. **Requirement Analysis & Boundary Mapping:** Decompose functional flows into Happy Paths, Negative Paths, Boundary Conditions, and Edge Cases.
2. **Mandatory Ambiguity Checkpoint & Assumptions Log:** Flag ambiguities, missing limits, undefined error messages, and implicit rules in a `## Ambiguity & Assumptions Log` table (`ID | Requirement Reference | Ambiguity / Gap | Working Assumption | Impact / Risk`). Halt on critical contradictions; log working assumptions for non-blocking gaps.
3. **Test Design Techniques:** Apply Equivalence Partitioning (EP), 2-value/3-value BVA (`Min-1`, `Min`, `Min+1`, `Max-1`, `Max`, `Max+1`), Decision Tables, and State Transitions.
4. **Token-Efficient 25-Field Validation:** For <= 8 field types, query only needed rules via `agent-qa checklist --fields <f1,f2> --invariants <invs>` (append `--invariants payment-ui-latency` for checkout/payment). Load [references/field_validation_checklist.md](references/field_validation_checklist.md) only when > 8 field types or full audit is requested. Keep each field's validation in an isolated TC.
5. **ISO 29119-3 Table & Exit Criteria:** Follow [manual_testing_rules.md](../../../playbooks/testing/manual/manual_testing_rules.md), [checkout walkthrough](examples/checkout_rbt_manual_suite.md) (13-column explicit `REQ ID`), and [regression fixture](examples/checkout_rbt_manual_testcases.md) (legacy 12-column). Require >= 1 Happy, >= 1 Negative, and >= 1 Boundary/Whitespace TC plus automation metadata (`Automatable`, `Auto Type`, `@Tags`).

---

### Mode 2: FULL RBT (6-Stage Sequential Pipeline)

1. **Stage 1 — Context & Framing:** Align system goals, user personas, standards, and MVP vs Full release scope.
2. **Stage 2 — Analysis & Ambiguity Q&A:** Map Happy/Alternate/Exception paths. When an OpenAPI spec is present, cross-check constraints (`minLength`, `maxLength`, `pattern`, `enum`, `required`) via `agent-qa review-spec` or Hub `spec_reconciler.py`. Emit numbered `Q1..Qn` table and pause at Checkpoint if blocking gaps exist.
3. **Stage 3 — System Decomposition:** Break down Modules -> Sub-modules -> Components and shared state boundaries.
4. **Stage 4 — RTM & Gap Analysis:** Link every `REQ-xxx`/`AC-xxx` to scenarios and eliminate orphan or uncovered requirements.
5. **Stage 5 — Risk-Weighted Authoring & Conditional Gates:**
   - Assign qualitative `Risk Level` (`High`: revenue/payment/auth/data loss; `Medium`: CRUD/search/filter; `Low`: cosmetic/tooltips) and numeric `RPN = Probability x Impact` in the risk matrix.
   - Activate conditional **Concurrency/Race Matrix**, **ISTQB Decision/State/Pairwise Tables**, and **Data Integrity Checklist** from [references/field-validation-25.md](references/field-validation-25.md) when transactional, multi-condition, or stateful logic applies.
6. **Stage 6 — Template Mapping, Excel Export & Zero-Review Trust:**
   - Apply the 12/13-column ISO 29119-3 table specification, styled `.xlsx` export (`agent-qa export-excel`), Triple-Filter Linter Gate, Auto-Sanity check, and TMMi Level 3+ gate (`agent-qa tmmi --gate-level 3`) documented in [references/field-validation-25.md](references/field-validation-25.md).
   - **Mandatory 2-Pass Humanize Deliverable Gate:** On every authored or exported `.md`, `.docx`, or `.xlsx` TC deliverable, auto-run `python3 tools/lint/humanize_linter.py --file <deliverable> --min-severity warning --lang auto` (Pass 1), rewrite any flagged AI slop or vague QA text, then re-run and self-check (Pass 2) before delivery.

---

### Mode Differentiation (Client-Project vs Hub-Internal)

- **Client-Project Mode (`SYNAPSE_MODE=client`, default):** Use `agent-qa checklist`, `agent-qa export-excel`, `agent-qa tmmi`, or `npx @teevee98/synapse-hub ...` (never invoke `./tools/` directly).
- **Hub-Internal Mode (`SYNAPSE_MODE=hub`):** Run canonical subpackage scripts (`python3 tools/manual/checklist_query.py`, `python3 tools/lint/manual_tc_linter.py`, `python3 tools/api/spec_reconciler.py`).

---

### 2026 Standards Alignment (ISTQB CT-GenAI & ISO/IEC 29119-11)
- When assessing risk on AI-assisted or generative features, extend RBT risk dimensions per **ISTQB CT-GenAI** and **ISO/IEC 29119-11** to cover hallucination/abstention, prompt injection, data privacy leakage, and non-deterministic output variance.

## 4. Verification Points & DoD

1. Every test case maps to a requirement ID (`REQ-xxx`/`AC-xxx`) in the 12/13-column contract and a numeric `RPN` in the risk matrix.
2. Steps include concrete preconditions, test data, and deterministic expected outcomes (zero vague oracles).
3. Deliverable includes the mandatory `## Ambiguity & Assumptions Log` table across both QUICK and FULL modes.
4. Conforms to ISO/IEC/IEEE 29119-2/3, Golden Ratio (40% Happy / 40% Negative / 20% Security & Resilience), and TMMi Level 3+ (`agent-qa tmmi --gate-level 3`).
5. Exports cleanly to styled Excel (`.xlsx`), CSV, or Markdown.
6. Every `.md`, `.docx`, and `.xlsx` deliverable completes the 2-Pass `humanize_linter.py --file <deliverable> --min-severity warning --lang auto` gate (Pass 1 -> Fix -> Pass 2 re-check).

---

## 5. Handoff Protocol

- **Deliverables:** Risk-based manual test suite (12/13-column ISO 29119-3 layout + `## Ambiguity & Assumptions Log`) and styled `.xlsx` workbook.
- **Next Subagent:** `test-designer`
- **Output Format:** 12/13-column ISO 29119-3 Markdown test matrices, `.xlsx` TestRail/Xray exports, and RPN risk-traceability logs.
