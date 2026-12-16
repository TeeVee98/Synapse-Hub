---
name: systematic-debugging
description: "Investigate root cause through four disciplined phases before proposing any fix for a test failure, bug, or unexpected behavior. Use when a test fails, a defect appears, or a fix attempt has already failed and guessing is tempting."
category: verification_and_resilience
version: "1.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "Pytest 9.x / Playwright 1.6x Deferred Retry & Clock API (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 90
upstream_refs:
  - "https://docs.pytest.org/en/stable/"
---
# Systematic Debugging — Enterprise Root-Cause Standard

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Investigate root cause through four disciplined phases before proposing any fix for a test failure, bug, or unexpected behavior. Use when a test fails, a defect appears, or a fix attempt has already failed and guessing is tempting.
- **Activation Scope:** Domain workflows for `06-healing-and-resilience` involving `systematic-debugging`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT propose fixes before completing root-cause investigation (The Iron Law).
- Do NOT make multiple speculative changes simultaneously; test one hypothesis at a time.
- Do NOT modify out-of-scope files or write dummy bypasses to force test passes.
- **Sibling Skill Boundaries:**
  - | Choose Skill | Primary Trigger | Core Output |
    |---|---|---|
    | `systematic-debugging` *(this skill)* | Unknown bug, unexpected crash, or failed patch attempt requiring 4-phase hypothesis RCA before editing | Root-cause proof + minimal reproducing test |
    | `failure-autopsy-and-healing` | Failed CI JUnit XML / screenshots / broken Page Class locators requiring automated triage & selector repair | Healed locator patch + JUnit autopsy report |
    | `flaky-test-sentinel-and-quarantine` | Intermittent pass/fail test instability across repeated CI runs | Flakiness score + quarantine policy |

---

## 3. Ordered Execution Workflow

Specialized skill for failure investigation in test automation: always find root cause before attempting fixes. Symptom fixes are failure.

---

### The Iron Law

<!-- classification: illustrative -->
```text
NO FIXES WITHOUT ROOT CAUSE INVESTIGATION FIRST
```

If Phase 1 is not complete, proposing fixes is prohibited. This applies ESPECIALLY when: under time pressure (emergencies make guessing tempting), a "quick fix" seems obvious, or previous fixes did not work.

### The Four Phases

```mermaid
flowchart TD
    P1["<b>Phase 1: Root Cause Investigation</b><br/>Read errors, reproduce, check changes, gather evidence"] --> P2["<b>Phase 2: Pattern Analysis</b><br/>Compare against working examples"]
    P2 --> P3["<b>Phase 3: Hypothesis & Testing</b><br/>One hypothesis, minimal change"]
    P3 --> P4["<b>Phase 4: Implementation</b><br/>Failing test first, single fix, verify"]
```

### Phase 1: Root Cause Investigation (before ANY fix)

1. **Read error messages completely** — stack traces, line numbers, error codes often contain the exact cause.
2. **Reproduce consistently** — exact steps, every time. Not reproducible means gather more data (flaky scoring via `tools/lint/flaky_detector.py`), do not guess.
3. **Check recent changes** — git diff, recent commits, new dependencies, config drift.
4. **Gather evidence at component boundaries** — for multi-layer systems (CI → build → run; API → service → DB), log what enters and exits each boundary once, to see WHICH layer breaks, then investigate that layer.
5. **Trace data flow backward** — where does the bad value originate? Fix at source, never at symptom.

### Phase 2: Pattern Analysis

- Find working examples of similar behavior in the same codebase; list every difference from the broken path, however small.
- Read reference implementations completely before applying a pattern — partial understanding guarantees bugs.

### Phase 3: Hypothesis and Testing

- State one specific hypothesis: "X is the root cause because Y."
- Test it with the SMALLEST possible change, one variable at a time. Do not stack fixes.
- Confirmed → Phase 4. Rejected → form a NEW hypothesis; do not pile fix onto fix.

### Phase 4: Implementation

1. **Create the failing test case first** — the reproduction is the RED test (see `test-driven-development`).
2. **Implement a single fix** at the identified root cause. No "while I'm here" improvements, no bundled refactoring.
3. **Verify the fix** — test passes, full suite still green, claim backed by output per `verification-before-completion`.
4. **Same-Target Circuit Breaker (`synapse.config.json::circuit_breaker.max_fix_attempts`, default `2`):** If the fix does not work on the **same target** (same locator, symbol, or failing step), STOP and check the attempt count. After `1` failed attempt (`< max_fix_attempts`), return to Phase 1 with the new evidence for at most one refined attempt. After **`2` consecutive failed attempts on the same target**, trip the Hub Circuit Breaker (`AGENTS.md` Invariant 13 / `/debug`): execute path-scoped rollback, archive diagnostic evidence, and STOP editing — escalate to the user instead of attempting a 3rd blind patch.
5. **Cross-Component Architectural Escalation:** Testing a *new* hypothesis at a *different* component boundary is distinct from retrying the same target. If 3+ distinct cross-component hypotheses fail — or each fix reveals a new failure in a different layer — stop patching and question the underlying architecture with the user before making further changes.

### Repeat-Mistake Structural Elimination Ladder

When the same mistake class occurs 2+ times, eliminate the class at the highest effective level rather than adding more prose warnings:
1. **Architecture:** Give state one owner and each task one supported path; delete legacy patterns agents might copy.
2. **Types & Schemas:** Make invalid states unrepresentable at compile or schema-validation time.
3. **Actionable Lint / Gate:** Add a deterministic check whose error message names the exact replacement file, type, or helper.
4. **Behavior Test:** Assert observable behavior (fails when behavior breaks, passes when internals refactor).
5. **Docs / Rules Last:** Reserve prose rules for judgment calls only, paired in a `Rule <-> Enforcer` table.

### Hub Tooling Chain

| Step | Tool | Role in investigation |
|---|---|---|
| Isolate | `python3 tools/report/pinpoint_failure.py` | Extract exact failing line, exception, stack trace from JUnit XML in ~0.1s |
| Diagnose | `python3 tools/heal/auto_heal.py` | Closed-loop triage and healing plan; reflexion lessons after each successful heal |
| Reuse | `python3 tools/core/cache_resolver.py query "<error>"` | 0-token lookup of previously solved, similar defects before re-investigating |
| Classify | `python3 tools/lint/flaky_detector.py` | Separate non-deterministic flakiness from genuine defects |
| Ticket | `python3 tools/report/bug_reporter.py` | Auto-generate the bug ticket with RCA once root cause is proven |

Escalation order: `failure-analyst` performs the autopsy; `quality-gatekeeper` re-verifies after the fix lands.

### Red Flags — STOP and Return to Phase 1

- "Quick fix for now, investigate later"
- "Just try changing X and see if it works"
- Adding multiple changes and running tests together
- "Skip the test, I'll manually verify"
- Proposing solutions before tracing the data flow
- "One more fix attempt" on the same target after hitting `circuit_breaker.max_fix_attempts` (default `2`)
- Each fix revealing a new problem in a different place (architecture question)

### When Investigation Finds No Root Cause

If disciplined investigation proves the issue is genuinely environmental or timing-dependent: document what was investigated, implement appropriate handling (retry, timeout, error message), add monitoring for future investigation — and remember: most "no root cause" conclusions are incomplete investigation. Hand residual non-determinism to `flaky-test-sentinel-and-quarantine` for scoring and quarantine instead of declaring it unsolvable.

### Boundary vs Sibling Skills (Do Not Confuse)

| Sibling | Owns | Hand-off |
|---|---|---|
| `failure-autopsy-and-healing` | Mechanical triage/healing from JUnit XML, screenshots, semantic AOM locator diffing, and PR automation | This skill is the investigation DISCIPLINE; autopsy and locator-healing tooling executes Phase 1/4 |
| `test-driven-development` | The RED-GREEN-REFACTOR cycle | Phase 4 hands the reproduced bug over as the failing test |
| `flaky-test-sentinel-and-quarantine` | Flakiness scoring and quarantine lifecycle | Receives non-reproducible findings after Phase 1 |

### Reference Documentation

- `python3 tools/report/pinpoint_failure.py <report>` — first command on any failed run.
- `python3 tools/heal/auto_heal.py` — closed-loop triage after isolation.
- `python3 tools/core/cache_resolver.py query "<error message>"` — 0-token known-defect lookup.
- [Four-phase worked case (`four_phase_case.md`)](examples/four_phase_case.md): a timeout failure traced to root cause.

### Attribution

Adapted from **superpowers** skill `systematic-debugging` (https://github.com/obra/superpowers) — MIT License, Copyright (c) 2025 Jesse Vincent. The Iron Law, four-phase process, 3-fix architecture rule, and rationalization guardrails are re-scoped for enterprise QA automation in Synapse Hub; wording, structure, and tooling chain modified. Repeat-Mistake Structural Elimination Ladder adapted from Lauren Tan (`@poteto`) (`pstack/correct`, MIT License).

---


### Client-Mode Execution Parity (`systematic-debugging`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `06-healing-and-resilience` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/core/cache_resolver.py`.

## 4. Verification Points & DoD

1. Phase 1 root-cause investigation identifies exact failure trigger and line span.
2. Single minimal hypothesis tested with isolated modification.
3. Reproduction test confirms defect is resolved without regression.

---

## 5. Handoff Protocol

- **Deliverables:** Root-cause investigation log, hypothesis testing records, and minimal verified patch.
- **Next Subagent:** failure-analyst / pom-crafter
- **Output Format:** 4-phase root-cause investigation logs, minimal reproduction cases, and regression fix diffs.
