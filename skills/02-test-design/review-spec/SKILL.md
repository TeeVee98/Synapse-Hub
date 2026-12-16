---
name: review-spec
description: "Stress-test specifications, user stories, and BDD feature files with zero-context rigor. Use when reviewing requirements, user stories, or acceptance criteria before code generation."
profiles: [enterprise-rbt, manual-qa]
category: architecture_and_analysis
version: "1.0.0"
policies:
  network: none
  shell: read-only
  filesystem: read-only
baseline_version: "ISO/IEC/IEEE 29119-11 & ISTQB CT-GenAI / CTAL-TAE v2.0"
last_verified: "2026-12-16"
freshness_ttl_days: 120
upstream_refs:
  - "https://cucumber.io/docs/gherkin/"
  - "https://softwaretestingstandard.org/"
---
# Review Spec — Zero-Context Specification Stress-Tester

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Stress-test specifications, user stories, and BDD feature files with zero-context rigor. Use when reviewing requirements, user stories, or acceptance criteria before code generation.
- **Activation Scope:** Domain workflows for `02-test-design` involving `review-spec`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT accept vague, contradictory, or untestable acceptance criteria without flagging defects.
- Do NOT invent speculative business logic outside stated requirements.
- Do NOT skip boundary condition and error flow analysis.
- **Sibling Skill Boundaries:**
  - | Choose Skill | Primary Trigger | Core Output |
    |---|---|---|
    | `review-spec` *(this skill)* | Pre-design audit of BRD, User Stories, or `.feature` specs for ambiguities and contradictions | Goldfish defect findings + Dev/BA Q&A blockers |
    | `rbt-manual-testing` | Designing risk-weighted ISO 29119-3 manual test suites with 25-field checks and Excel export | 12/13-column RBT matrix + `.xlsx` workbook |
    | `manual-qa-and-rtm-bridge` | Manual execution reporting, ISO bug filing, RTM traceability, automation candidate scoring, and release go/no-go | RTM bridge + Exit Report + automation tags |

---

## 3. Ordered Execution Workflow

Review test specifications, User Stories, and BDD `.feature` files with stateless, zero-context rigor (Elephant-Goldfish Model) before generating code.

Order of evaluation: **System Boundaries -> Dynamic Data & Teardown -> Assertion Rigor -> Boundary & Negative Cases -> Concrete Implementation Targets**.

---

### When to Use

- Triggered automatically before `pom-crafter` synthesizes Page Classes or test scripts from natural-language specs.
- Triggered when the user asks to review, audit, or refine requirements, user stories, or acceptance criteria.
- Integrated CLI invocation:
<!-- classification: illustrative -->
```bash
  python tools/orchestration/goldfish_review.py path/to/spec.md
  python tools/orchestration/goldfish_review.py path/to/feature.feature --json
  # or in BRD mode for pure business requirement documents (exempts teardown & DOM selectors):
  python tools/orchestration/goldfish_review.py path/to/brd.md --mode brd
  # or via CLI shim:
  agent-qa review-spec path/to/spec.md
  agent-qa review-spec path/to/brd.md --mode brd
```

---

### Verification Modes & Vector Re-weighting

| Mode | Target Document Scope | Vector Re-weighting & Behavior |
| :--- | :--- | :--- |
| **`automation-ready`** (Default) | Test specs intended for `pom-crafter` code synthesis | Enforces all 5 vectors: Comprehension (20%), Dynamic Data & Idempotent Teardown (20%), Assertion Rigor (25%), Boundary & Negative Scenarios (20%), and Concrete Implementation Targets (15%). |
| **`brd`** | Business Requirements (BRD / PRD / User Story) | Re-weights vectors to: Comprehension & Actor Matrix (25%), Business Rules & Logic (25%), Assertion Rigor & Testability (25%), Boundary & Exception Flows (25%). **Completely exempts database teardown hooks and DOM PageClass/selector requirements**. |

---

### Pre-Check: BRD/PRD Business & NFR Gate (ISO/IEC/IEEE 29148 & ISO/IEC 25010)
Before scoring the 5 Elephant-Goldfish vectors, perform a rapid intake gate on the source requirement document:
- **Unambiguous & Measurable:** Flag all subjective qualifiers ("fast", "smooth", "reasonable") and require conversion into measurable thresholds.
- **3-Flow AC Completeness:** Each `REQ_ID` must define Happy Path, Validation/Negative, and Error Recovery (timeouts, network drops, mid-flow cancellations).
- **NFR Attached:** For Auth, Financial, or High-Load workflows, require: (1) Security Baseline (RBAC, IDOR prevention, PII masking, rate-limiting), (2) Performance SLA/SLO (Read vs Write P95, target CCU/RPS), and (3) Platform/Offline matrix (minimum OS/Browser targets).

---

### Five Verification Vectors (Goldfish Protocol)

Use the rubric below to read the CLI's `vector_scores`. Automation-ready mode uses five axes. BRD mode substitutes Business Rules for Data Independence and leaves Implementation Target out. Apply the [decision rubric](examples/pocock_grilling_decision_rubric.md) when classifying a semantic blocker.

| Verification axis | `vector_scores` key | Automation-ready max | BRD max | Evidence |
|---|---|---:|---:|---|
| Comprehension and system boundaries | `Comprehension` | 20 | 25 | Title, actor or role, preconditions, target scope |
| Dynamic data and idempotent teardown | `Data Independence` | 20 | Omitted | Unique test data and cleanup |
| Business rules | `Business Rules` | Omitted | 25 | Concrete requirements and decision rules |
| Assertion rigor | `Assertion Rigor` | 25 | 25 | Observable, deterministic outcomes |
| Boundary and negative scenarios | `Boundary Coverage` | 20 | 25 | Boundary values, invalid input, explicit error outcomes |
| Implementation targets | `Implementation Target` | 15 | Omitted | Named Page Class methods, API endpoints, or UI targets |

#### Conditional Gate — Vector 6: Concurrency & Race Condition Readiness (Auto-Triggered Only)
- **Trigger:** Activate ONLY when the spec involves financial/balance changes, limited stock/slots/vouchers, shared multi-user mutations, state-machine transitions, or retryable APIs. Skip automatically for read-only or simple single-user CRUD specs.
- **Checks when active:**
  - Does the spec define expected behavior on **double-submit** or duplicate requests (UI debounce + backend idempotency)?
  - Does the spec specify conflict resolution when **2+ actors mutate the same resource** (e.g., `409 Conflict`, optimistic locking, or atomic decrement)?
  - If missing in a high-risk transactional spec, flag as `[CONCURRENCY GAP]` before approving the spec for test script generation.

---

### Autonomous Execution Workflow

1. Ingest specification file (`.md`, `.feature`, or story text).
2. Run `python tools/orchestration/goldfish_review.py <spec_file> --json`. Select `--mode brd` for a business requirements document.
3. Record score, mode, and tool findings. Check open business blockers independently and record the final readiness verdict. For example, Goldfish scores checkout 89/100, but the spec fails to define what happens after a payment commits and the response times out. Record the readiness verdict as `BLOCKED` and ask the requirement owner for the retry rule.
4. Proceed to codification when the configured threshold is met and all blockers are resolved. Use the [sample spec review](examples/sample_spec_review.md) to write the handoff.

---

## 4. Verification Points & DoD

1. Requirements are audited against the scored vectors and weights for the selected mode. The readiness verdict includes open semantic blockers.
2. Ambiguities documented with specific clarifying questions and risk ratings.
3. Specification readiness verdict issued (APPROVED, BLOCKED, or REVISE).

---

## 5. Handoff Protocol

- **Deliverables:** Requirement review audit report and ambiguity remediation ledger.
- **Next Subagent:** test-designer / orchestrator
- **Output Format:** Structured Zero-Context Spec Audit reports, ambiguity registers, and Gherkin risk findings.
