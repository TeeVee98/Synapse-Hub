---
name: tot-exploratory-testing
description: "Non-linear Tree/Graph-of-Thoughts exploratory testing engine exploring Happy Path, Boundary/Race, and Negative/Chaos branches with Beam Search risk scoring and multi-hypothesis RCA. Use when decomposing complex user stories into exploratory test trees or triaging complex failures."
profiles: [enterprise-rbt, manual-qa]
category: test_automation_and_execution
version: "1.0.0"
policies:
  network: none
  shell: read-only
  filesystem: read-only
baseline_version: "ISO/IEC/IEEE 29119-11 & ISTQB CT-GenAI / CTAL-TAE v2.0"
last_verified: "2026-12-16"
freshness_ttl_days: 120
upstream_refs:
  - "https://testing.googleblog.com/"
  - "https://www.istqb.org/certifications/"
---
# Tree-of-Thoughts Exploratory Testing Skill — Deliberative QA Reasoning

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Non-linear Tree/Graph-of-Thoughts exploratory testing engine exploring Happy Path, Boundary/Race, and Negative/Chaos branches with Beam Search risk scoring and multi-hypothesis RCA. Use when decomposing complex user stories into exploratory test trees or triaging complex failures.
- **Activation Scope:** Domain workflows for `02-test-design` involving `tot-exploratory-testing`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT perform unstructured ad-hoc clicking without following explicit exploratory charters.
- Do NOT explore without logging decision branches and state transitions.
- Do NOT declare exploration complete without filing defect autopsies for observed failures.
- **Sibling Skill Boundaries:**
  - rbt-manual-testing handles scripted manual test matrices; tot-exploratory-testing handles heuristic 3-branch Tree-of-Thought exploratory probing.

---

## 3. Ordered Execution Workflow

> **Paradigm Attribution:** Inspired by **Princeton NLP Tree-of-Thoughts (ToT) & ETH Zürich Graph-of-Thoughts (GoT)**.  
> **Core Principle:** Overcome linear single-track test generation. Decompose critical enterprise workflows into a 3-branch deliberation tree (Happy Path, Boundary/Race, Chaos/Fault), score intermediate thought nodes with Beam Search, and diagnose root causes via multi-hypothesis evaluation.

---

### The Deliberative 3-Branch Reasoning Tree

```mermaid
flowchart TD
    Story["User Story / Feature Requirement"] --> ToT["Tree-of-Thoughts Deliberation Engine"]
    ToT --> B1["Branch 1: Happy Path<br/>Risk Score: 0.25 (Standard Business CRUD)"]
    ToT --> B2["Branch 2: Boundary, Race & Session<br/>Risk Score: 0.88 (Double-Click, Token Expire)"]
    ToT --> B3["Branch 3: Negative & Chaos Fault<br/>Risk Score: 0.72 (Backend 500, DB Timeout)"]
    
    B2 --> Synthesize["Clean POM Synthesis<br/>Generate High-Risk Boundary Test Scenarios"]
```

1. **Deliberative Branching:**
   - Evaluates non-linear edge cases: mid-transaction network drops, concurrent duplicate clicks, and auth token expiration.
   - Assigns quantitative risk scores (0.0 to 1.0) to prioritize high-risk test scripts over repetitive happy paths.

2. **Multi-Hypothesis RCA:**
   - Evaluates competing defect hypotheses (`DOM_TIMEOUT`, `ASYNC_RACE`, `DB_LOCK`, `BACKEND_500`, `STALE_SELECTOR`).
   - Use confidence to prioritize experiments. Record what would distinguish competing hypotheses before drawing conclusions.

   | Hypothesis | Supporting observation | Refuting observation | Discriminating experiment |
   |---|---|---|---|
   | DOM hydration timeout | The app shell loaded but checkout stayed hidden. | The control was visible before the failed action. | Capture DOM visibility and network response times on the same trace. |
   | Backend stall | Checkout stayed hidden while the order request was pending. | The request completed before the UI stall. | Replay against a local fixture returning the same response immediately and compare when the control appears. |

   - At the end of the timebox, report inconclusive if evidence cannot distinguish the remaining hypotheses. Hand off the observations, the timebox, and the next experiment.

---

### CLI Tool Usage

Autonomous commands via `tools/orchestration/tot_exploratory_tester.py`:

<!-- classification: illustrative -->
```bash
# 1. Expand User Story into Tree of Thoughts
python tools/orchestration/tot_exploratory_tester.py expand-story \
  --story-file docs/stories/US_PAYMENT_GATEWAY.md \
  --max-depth 3 \
  --beam-width 3 \
  --out-graph reports/tot_payment_graph.json

# 2. Perform multi-hypothesis Root Cause Analysis
python tools/orchestration/tot_exploratory_tester.py rca-hypotheses \
  --error-log reports/failed_run.log \
  --hypotheses "DOM_TIMEOUT,ASYNC_RACE,DB_LOCK,BACKEND_500"
```

---

### Strict Operating Invariants

- **Critical Flow Prioritization:** Focus multi-branch deliberation on high-risk domains (Financial Checkout, Authentication, Data Mutation).
- **Clean POM Output:** Test scenarios derived from thought trees must map directly into Page Classes extending `BasePage`.
- **Zero Hallucination:** Hypotheses must be grounded directly in error log evidence and stacktraces.

---

Select an input-boundary category with `tools/design/break_ui_generator.py` and use the resulting examples in one exploratory branch. Record the smallest input that reproduces a visible failure alongside the expected behavior.


### Client-Mode Execution Parity (`tot-exploratory-testing`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `02-test-design` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/orchestration/tot_exploratory_tester.py`.

## 4. Verification Points & DoD

1. Exploration branches follow structured Tree-of-Thought heuristics (Happy Path, Boundary Chaos, Edge Flow).
2. Observed defects logged with reproduction steps, network traces, and screenshots.
3. Exploration summary report details covered user journeys and risk hotspots.

---

## 5. Handoff Protocol

- **Deliverables:** Exploratory testing charters, decision branch logs, and defect autopsy reports.
- **Next Subagent:** test-designer / failure-analyst
- **Output Format:** Tree-of-Thoughts exploratory charters, state-transition graphs, and anomaly findings.
