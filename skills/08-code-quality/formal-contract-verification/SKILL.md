---
name: formal-contract-verification
description: "Apply contract-first verification (@requires/@ensures preconditions, postconditions, seeded stateful invariants, and differential parity) and audit Rattle/AnTT formal-verification specifications while respecting cross-platform boundaries. Use when designing runtime contracts, stateful property tests, or reviewing formally verified systems specs."
category: architecture_and_analysis
version: "1.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: read-only
baseline_version: "Python Stdlib Contracts / Hypothesis / Rattle Research Preview (2026)"
last_verified: "2026-12-21"
freshness_ttl_days: 120
upstream_refs:
  - "https://github.com/anthropics/rattle"
  - "https://hypothesis.readthedocs.io/"
---
# Formal Contract Verification — Contract-First QA & Rattle Spec Review Standard

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Apply contract-first verification (`@requires`/`@ensures` preconditions, postconditions, seeded stateful invariants, and differential parity) and audit Rattle/AnTT formal-verification specifications while respecting cross-platform boundaries. Use when designing runtime contracts, stateful property tests, or reviewing formally verified systems specs.
- **Activation Scope:** Domain workflows for `08-code-quality` involving `formal-contract-verification`, runtime state machines, lexical/parser fallback seams, and mathematical specification audits.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT recommend migrating multi-platform Python/Node.js production repositories to **Rattle**. Rattle (`anthropics/rattle`) is an unmaintained, unaudited research preview targeting **x86-64 Linux (AVX2) only** (no native macOS, Apple Silicon, Windows, or ARM64 support, no package registry, and restricted FFI).
  - Do NOT introduce mandatory heavy solver or native dependencies (`z3-solver`, `hypothesis`, `cargo`/`rustc`) when zero-dependency stdlib contracts and deterministic seeded property runners satisfy the requirement.
  - Do NOT relax assertions, swallow contract exceptions (`pass`, `_ = err`), or use unverified escape hatches such as `--unproved` as proof of correctness.
- **Sibling Skill Boundaries:**
  - `lean-code-ladder` owns the 7-rung reuse-first ladder and minimal-diff surgical rules.
  - `senior-code-review` owns general pull-request diff inspection (logic, security, concurrency).
  - `repo-quality-audit` owns whole-repository technical debt and health scoring.
  - `consumer-driven-contract-testing` owns HTTP/OpenAPI/Pact service-to-service API contracts; this skill owns **function-level, state-machine, and formal mathematical contracts**.

---

## 3. Ordered Execution Workflow

Contract-first verification shifts defect detection from reactive example-based testing to explicit invariants that hold across whole input classes and transition histories.

### Stage 1: Specify Preconditions, Postconditions, and Invariants

Before implementing or reviewing a stateful or high-blast-radius function, write three explicit clauses:

| Clause | Question Answered | Runtime Failure Mode | Example |
| :--- | :--- | :--- | :--- |
| **`requires` (Precondition)** | What must callers guarantee before invocation? | Reject immediately before mutating state (`ContractViolationError`, `kind="requires"`) | `amount > 0` and `source_state` is declared |
| **`ensures` (Postcondition)** | What must hold when execution returns normally? | Reject before returning corrupted output (`kind="ensures"`) | `result >= input` and `proof_token` is non-empty |
| **`invariant` (State Preservation)** | What must remain true across every transition and reset? | Atomically roll back `_state`/`_version` before raising (`kind="invariant"`) | `state_version` increases strictly by `1` on valid transitions |

#### Concrete Comparison: Python Runtime Contract vs. Illustrative Rattle Spec

<!-- classification: illustrative -->
```python
# Portable cross-platform Python (macOS / Linux / Windows, zero external deps)
@requires(lambda index, size: 0 <= index < size, "index out of bounds")
@ensures(lambda result: result is not None, "lookup must return an element")
def safe_at(items: list[str], index: int, size: int) -> str:
    return items[index]
```

<!-- classification: illustrative -->
```text
// Illustrative Rattle-style contract specification (research preview, x86-64 Linux only)
// fn at<T>(vec: &Vec<T>, idx: usize) -> &T
//   requires idx < vec.len()
//   ensures  return == vec.data[idx]
// Compiler + AnTT proof assistant discharge bounds safety before emitting x86-64 bytes.
```

### Stage 2: Build a Seeded Stateful Property Battery

Example tests check a handful of hand-picked paths; stateful property runners explore legal transition sequences deterministically.

1. **Deterministic Seed:** Pin an explicit RNG seed (`seed=42`) so any failure reproduces identically across CI runs and local machines.
2. **Bounded Step Budget:** Cap both `iterations` and `max_steps_per_iteration` to prevent runaway CPU usage on cyclic state machines.
3. **Counterexample Capture:** Record the exact transition sequence (`first_counterexample`) leading to the first invariant violation.
4. **Atomic Rollback Check:** Assert that a blocked transition or failed postcondition leaves both `current_state` and `version` unchanged.
5. **Optional Hypothesis Escalation:** When `hypothesis` is installed as an optional extra, escalate shrinking and complex strategy generation without changing the default stdlib test path.

| Property Check | Positive Expectation | Negative Expectation | Boundary Case |
| :--- | :--- | :--- | :--- |
| Monotonic version counter | `version == prev_version + 1` per transition | Stuck or decremented version recorded as violation | `iterations=0` returns `passed=0, failed=0` |
| Terminal-state closure | `allowed_next() == ()` when `terminal=True` | Outgoing edge from terminal state flagged | Non-callable factory raises `TypeError` |
| Custom domain invariant | Holds at initial state and every step | First failing state captured in `first_counterexample` | Negative `iterations` raises `ValueError` |

### Stage 3: Verify Differential Oracle Equivalence (Native vs. Fallback)

Whenever adding an accelerated implementation (such as a Rust/PyO3 extension alongside a pure-Python fallback), enforce a differential oracle:

1. **Force-Fallback Toggle:** Expose an explicit `force_python=True` switch so tests can always execute the reference stdlib path even on hosts with a native binary.
2. **Byte-for-Byte Parity Matrix:** Run the same corpus through both paths covering empty inputs, Unicode/UTF-8 text, escaped delimiters, unclosed comments/blocks, and unknown language tags.
3. **Error-Semantics Parity:** Verify both implementations raise identical exception classes (`FileNotFoundError`, `TypeError`, `ValueError`) on invalid inputs.
4. **Mock Dispatch Verification:** Inject a stub native module in unit tests to verify the dispatch seam forwards arguments when available and falls back cleanly on `ImportError`.

### Stage 4: Audit Formal-Verification Specs (Rattle / AnTT Review Checklist)

When reviewing an external Rattle/AnTT specification or any proof-carrying systems design, audit these six vectors before trusting a green build:

- [ ] **Trusted Computing Base (TCB):** Distinguish what the proof assistant actually verifies from unverified boundaries (parser, kernel, hardware model, foreign calls, runtime loader).
- [ ] **No Silent Escape Hatches:** Confirm `--unproved`, `unsafe`, `axiom`, `admit`, or `sorry` markers are absent from production-critical paths.
- [ ] **Specification Completeness:** Verify `requires`/`ensures` capture business intent—not tautologies (`ensures true`) that prove nothing.
- [ ] **Precondition Discharge:** Check that callers satisfy every `requires` clause without offloading risk onto runtime panics.
- [ ] **Platform Honesty:** Document exact target architecture constraints (for Rattle: x86-64 Linux with AVX2 only) and reject claims of portable deployment.
- [ ] **Reproducibility:** Record exact compiler/toolchain version, seed, and verification command output as fresh empirical evidence.

### Worked Example: Reviewing a Weak vs. Strong Postcondition

| Quality | Specification | Audit Verdict |
| :--- | :--- | :--- |
| Weak (tautological) | `@ensures(lambda r: r == r, "valid")` | **REJECT** — always true; fails mutation testing immediately |
| Partial | `@ensures(lambda r: r is not None, "non-null")` | **NOTE** — prevents `None` crash but misses ordering/bounds invariants |
| Strong (relational) | `@ensures(lambda r, prev: r.version == prev + 1, "monotonic")` | **APPROVE** — catches stalled, skipped, and regressed version updates |

### Client-Mode Execution Parity (`formal-contract-verification`)

- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target repositories do not bundle internal Hub CLI scripts; run native project test runners (`pytest`, `npm test`, `cargo test`) or `npx @teevee98/synapse-hub` / `agent-qa verify` to validate contract suites, property batteries, and differential parity checks.

---

## 4. Verification Points & DoD

1. Every high-risk state transition or parser boundary declares explicit precondition, postcondition, and invariant clauses.
2. Seeded stateful property tests pass with `failed_cases == 0` and deterministic replay across identical seeds.
3. Optional accelerated paths prove byte-for-byte differential parity against a pure-stdlib fallback with a verified `force_python=True` toggle.
4. Formal-verification audits explicitly document TCB boundaries, reject escape hatches (`--unproved`, tautological `ensures`), and state platform limits honestly.

---

## 5. Handoff Protocol

- **Deliverables:** Explicit contract matrix (`requires`/`ensures`/`invariant`), reproducible seeded property report (`PropertyFuzzReportDTO` or equivalent), differential parity test suite, and TCB/escape-hatch audit checklist.
- **Next Subagent:** orchestrator
- **Output Format:** Concise contract review verdict (`APPROVE` / `REJECT` with exact counterexample trace and TCB assumptions).
