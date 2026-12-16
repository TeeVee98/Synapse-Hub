---
name: architecture-decision-records
description: "Record, structure, and maintain technical Architecture Decision Records (ADRs). Use when documenting significant architecture decisions as ADRs."
category: architecture_and_analysis
version: "2.0.0"
policies:
  network: none
  shell: none
  filesystem: workspace-sandbox
baseline_version: "ISO/IEC/IEEE 29119-11 & ISTQB CT-GenAI / CTAL-TAE v2.0"
last_verified: "2026-12-16"
freshness_ttl_days: 120
upstream_refs:
  - "https://testing.googleblog.com/"
  - "https://iso25000.com/index.php/en/iso-25000-standards/iso-25010"
---
# Architecture Decision Records (ADR Lifecycle, Trade-off Rulings & Governance)

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Record, structure, and maintain technical Architecture Decision Records (ADRs). Use when documenting significant architecture decisions, cross-boundary Tier-2 plans, framework migrations, or irreversible contract rulings as ADRs.
- **Activation Scope:** Domain workflows for `02-test-design` involving durable technical decision records under `docs/adr/`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT create ADRs for routine bug fixes, single-file refactors, formatting tweaks, or variable renames (prevents ADR fatigue).
  - Do NOT edit an `Accepted` ADR's decision body to rewrite history; author a new numbered ADR that marks the prior ADR `Superseded`.
  - Do NOT omit rejected alternatives, negative consequences, revisit triggers, or empirical verification gates.
- **Sibling Skill Boundaries:** `review-spec` audits functional BRD/user-story requirements before coding; `persistent-planning-files` tracks active execution state across sessions; `architecture-decision-records` records permanent architectural rulings and trade-off rationales.

---

## 3. Ordered Execution Workflow

### ADR Qualification & Format Decision Matrix

| Decision Scope | Create ADR? | Recommended Format | Mandatory Sections |
|---|---|---|---|
| **Tier-0 Micro-Fix (`<= 2` files, local refactor)** | **NO** | Commit message / PR note | N/A — avoid ADR fatigue |
| **Tier-1 Standard Feature (3–5 files, reversible)** | **Optional** | Lightweight Nygard ADR | Context, Decision, Consequences, Revisit Trigger |
| **Tier-2 Cross-Boundary / Schema / Security / Harness Change (`>= 6` files)** | **MANDATORY** | MADR 3.0 + Verification Gate | Context, Decision Drivers, Considered Options (Pros/Cons), Decision Ruling, Consequences, Verification Evidence |
| **Superseding / Deprecating Prior Ruling** | **MANDATORY** | MADR 3.0 + Bidirectional Links | New ADR `Supersedes: ADR-XXXX`; old ADR updated to `Status: Superseded by ADR-YYYY` |

### ADR Lifecycle State Machine

```mermaid
stateDiagram-v2
    Proposed --> Accepted: Review & DoD Verification
    Proposed --> Rejected: Trade-off Declined
    Accepted --> Deprecated: End-of-Life / Removed
    Accepted --> Superseded: Replaced by Newer ADR
```

### Step-by-Step Authoring Protocol

1. **Check Novelty & Avoid Duplicate Rulings:** Search `docs/adr/README.md` for overlapping topics before allocating a new four-digit sequence (`ADR-00XX-<slug>.md`). In Hub mode, `tools/design/plan_harvester.py` or `super_plan_engine.py route` checks ADR novelty automatically.
2. **Capture Concrete Decision Drivers & Rejected Options:** Document at least two rejected alternatives with honest trade-offs so future engineers understand *why* simpler or faster options were declined.
3. **Bind Empirical Verification Evidence:** Attach exact commands, test suites, or metrics proving the decision works (zero unverified aspirations).
4. **Record Revisit Trigger & Update Index:** State the exact measurable condition that would justify revisiting the decision (e.g., latency regression, scale threshold, dependency EOL), then index the file in `docs/adr/README.md`.

### Concise ADR Ruling Template & CLI Workflow

<!-- classification: illustrative -->
```markdown
# ADR-0001: Adopt Clean POM Flat Architecture

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-04-03
- **Supersedes / Extends:** None

## Context
E2E suites suffered from locator duplication and flaky runs caused by deep Page Object inheritance and raw selectors inside test files.

## Considered Options
1. **Option A (Inline Selectors):** Fast initially, high maintenance cost on UI refactors.
2. **Option B (2-Tier Clean POM — Selected):** Encapsulates locators in Page Classes (`<= 1` inheritance from `BasePage`) while keeping test scripts declarative.

## Decision
Enforce a flat 2-tier Clean POM contract: test scripts invoke business methods only; Page Classes own all locators and waits.

## Consequences
- **Positive:** Single-point locator healing, clear diff ownership, faster onboarding.
- **Negative:** One-time migration effort for legacy scripts.
- **Revisit Trigger:** Reassess if multi-platform shared components require composition mixins.
- **Verification:** `agent-qa verify --json` (Gate 3 Clean POM compliance = 100%).
```

<!-- classification: illustrative -->
```bash
# Client-Project Mode (SYNAPSE_MODE=client) — Standard Git & Docs Workflow:
ls docs/adr/ | tail -n 5
agent-qa lint-docs

# Hub-Internal Mode (SYNAPSE_MODE=hub) — Automatic Harvesting & Indexing:
python3 tools/design/plan_harvester.py --plan .synapse/plans/<slug>.md --json
python3 tools/lint/lint_ai_docs.py
```

### Anti-Patterns to Reject Immediately
- **Post-Hoc Rubber Stamp:** Writing an ADR listing only the chosen option with zero trade-offs or rejected branches.
- **Orphaned Unindexed ADRs:** Adding `docs/adr/ADR-00XX.md` without adding a row to `docs/adr/README.md`.
- **Silent History Mutation:** Overwriting an accepted ADR's core decision instead of superseding it with a new record.

Start with the [worked ADR example](examples/0001-record-architecture-decisions.md) and consult [references/adr-templates-and-lifecycle.md](references/adr-templates-and-lifecycle.md) for the full MADR 3.0 template and review rubric.

---

## 4. Verification Points & DoD

1. ADR resides in `docs/adr/ADR-00XX-<slug>.md` with explicit `Status`, `Context`, `Considered Options`, `Decision`, `Consequences` (positive, negative, revisit trigger), and `Verification`.
2. Lifecycle transitions strictly obey `Proposed -> Accepted -> Deprecated/Superseded` with bidirectional links when superseding.
3. `docs/adr/README.md` indexes the new ADR and `lint_ai_docs.py` verifies zero broken relative links.

---

## 5. Handoff Protocol

- **Deliverables:** Numbered ADR Markdown file (`docs/adr/ADR-00XX-<slug>.md`) and updated `docs/adr/README.md` index entry.
- **Next Subagent:** `orchestrator`
- **Output Format:** Versioned Markdown ADR with explicit decision drivers, trade-off rulings, revisit triggers, and verification commands.
