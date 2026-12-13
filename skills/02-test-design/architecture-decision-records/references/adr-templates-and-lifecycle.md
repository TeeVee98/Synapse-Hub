<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# MADR 3.0 QA Template, Superseding Protocol & Review Rubric

On-demand reference for [architecture-decision-records](../SKILL.md).

---

## 1. Complete MADR 3.0 Enterprise QA Template

<!-- classification: illustrative -->
```markdown
# ADR-00XX: <Short Imperative Decision Title>

- **Status:** Proposed | Accepted (DoD Certified) | Deprecated | Superseded by ADR-00YY
- **Date:** YYYY-MM-DD
- **Decision Makers:** QA Architecture / Engineering Lead
- **Supersedes / Extends:** None | ADR-00ZZ

## Context & Problem Statement
Describe the measurable operational pain, defect pattern, or scale constraint that forced a decision.

## Decision Drivers
- Reliability / determinism target (e.g., 0% flake across 5x repeats)
- Latency / token / CI cost ceiling
- Backward compatibility across existing callers

## Considered Options
| Option | Strengths | Weaknesses / Cost | Verdict |
|---|---|---|---|
| **Option A: Status Quo** | Zero migration effort | Unbounded drift / recurring incidents | Rejected |
| **Option B: Clean Modular Guard** | Deterministic enforcement, low blast radius | Minor upfront test/schema update | **Selected** |
| **Option C: Heavy External Service** | Centralized UI | External infra dependency, network timeout risk | Rejected |

## Decision Outcome
State the exact architectural rule, affected boundaries, and invariants enforced mechanically.

## Consequences
- **Positive:** Measurable quality, speed, or safety gain.
- **Negative / Cost:** Maintenance or workflow overhead accepted consciously.
- **Revisit Trigger:** Quantitative condition under which this decision should be reconsidered.

## Empirical Verification
- Automated gate/test command and observed pass metrics.
```

---

## 2. Superseding Protocol (Immutability Rule)

When replacing `ADR-0012` with `ADR-0045`:
1. In `ADR-0045`, set `- **Supersedes:** [ADR-0012](./ADR-0012-legacy-choice.md)`.
2. In `ADR-0012`, change ONLY the status header to `- **Status:** Superseded by [ADR-0045](./ADR-0045-new-choice.md)` — preserve original Context and Decision intact as historical record.
3. Update both rows in `docs/adr/README.md`.

---

## 3. ADR Quality Review Rubric (Pass >= 5/5)

- [ ] **Problem-First:** Context states concrete evidence/metrics rather than jumping straight to a tool preference.
- [ ] **Real Trade-Offs:** At least 2 alternatives evaluated with non-trivial pros and cons.
- [ ] **Actionable Ruling:** Clearly states what is required and what is prohibited (`Ruling: <decision> — <rationale> — <cost>`).
- [ ] **Revisit Trigger Present:** Defines an objective trigger to reconsider the decision later.
- [ ] **Verifiable Gate:** Links to an executable test, linter, or CI check confirming compliance.
