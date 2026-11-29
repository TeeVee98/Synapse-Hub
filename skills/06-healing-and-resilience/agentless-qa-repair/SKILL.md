---
name: agentless-qa-repair
description: "Repair broken test scripts and Page Classes using an Agentless 3-phase flow: localization, candidate synthesis, and minimal diff validation. Use when repairing test failures without multi-agent chat bloat."
category: verification_and_resilience
version: "1.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# Agentless QA Repair Skill — Ultra-Low-Token 3-Phase Failure Healing

> 💡 **Canonical Delegation Notice:** This skill is canonicalized under `failure-autopsy-and-healing` (`skills/06-healing-and-resilience/failure-autopsy-and-healing/SKILL.md`). For unified root cause failure analysis and self-healing, prefer delegating directly to `failure-autopsy-and-healing`.
>
> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Repair broken test scripts and Page Classes using an Agentless 3-phase flow: localization, candidate synthesis, and minimal diff validation. Use when repairing test failures without multi-agent chat bloat.
- **Activation Scope:** Domain workflows for `06-healing-and-resilience` involving `agentless-qa-repair`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT initiate costly multi-turn agent chat loops for straightforward syntax or locator failures.
- Do NOT accept patch candidates that violate Clean POM or introduce speculative refactoring.
- Do NOT apply patches without verifying test execution passes with exit code 0.
- **Sibling Skill Boundaries:**
  - [failure-autopsy-and-healing](../failure-autopsy-and-healing/SKILL.md) owns diagnosis and decides whether repair is appropriate. Use this recipe to rank patch candidates once the autopsy identifies test drift.

---

## 3. Ordered Execution Workflow

> **Paradigm Attribution:** Inspired by **UIUC OpenAutoCoder Agentless**.  
> **Core Principle:** Verify the original target and behavior first, then minimize the patch among candidates that preserve the contract.

---

### The 3-Phase Deterministic Pipeline

Use the [worked repair flow](examples/three_phase_repair_workflow.md) to carry the autopsy's evidence through candidate generation and validation.

```mermaid
flowchart LR
    Fail["Test Failure (Stacktrace)"] --> P1["Phase 1: Localization<br/>Pinpoint file & line span"]
    P1 --> P2["Phase 2: Candidate Gen<br/>Synthesize 3 minimal patches"]
    P2 --> P3["Phase 3: Validation & Gate<br/>Syntax + Clean POM + Diff"]
    P3 --> Winner["Apply verified candidate with smallest diff"]
```

1. **Phase 1 (Localization):**
   - Parses the stacktrace (Playwright, Jest, JUnit XML, or Python Traceback).
   - Cross-references the generated repository map (`python tools/core/repo_map.py`) or repository structure.
   - Restricts focus strictly to the enclosing method and 5–10 line span.

2. **Phase 2 (Candidate Synthesis):**
   - Candidate 1: Semantic ARIA role locator (`getByRole('button', { name: '...' })`).
   - Candidate 2: Resilient test identifier (`getByTestId('...')`).
   - Candidate 3: Smart wait / DOM-ready synchronization wrapper (`waitForLoadState('domcontentloaded')` + targeted visibility assertion).

3. **Phase 3 (Validation & Selection):**
   - Use the language parser or compiler for syntax checks and enforce Clean POM.
   - Record each candidate's target identity, original assertion result, negative regression result, and changed lines. Reject target or assertion drift before ranking.

   | Candidate | Target identity | Original assertion | Negative regression | Diff and disposition |
   |---|---|---|---|---|
   | Global Save button | Matches a different form | Could pass for the wrong form | Fails the two-form fixture | 1 line, rejected |
   | Save button inside checkout dialog | Matches the original action | Passes after the save | Correctly rejects an invalid order | 2 lines, eligible |

   - Use changed-line count to break ties between equally verified candidates. Escalate when evidence cannot confirm the original behavior.

---

### CLI Tool Usage

Autonomous trigger via `tools/heal/agentless_patcher.py`:

<!-- classification: illustrative -->
```bash
# End-to-end 3-stage healing
python tools/heal/agentless_patcher.py heal-failure \
  --error-log reports/failed_run.log \
  --repo-map <repo_map.txt> \
  --max-candidates 3

# Localize failing line only
python tools/heal/agentless_patcher.py localize-error \
  --error-log reports/failed_run.log

# Generate patch candidates for a specific line
python tools/heal/agentless_patcher.py generate-candidates \
  --file src/pages/CustomerDirectoryPage.ts \
  --line 48
```

---

### Strict Operating Invariants

- **Token Budget Ceiling:** Must stay under **2,500 tokens** per repair cycle.
- **Zero Raw Selectors in Test Scripts:** If the failing file is located in `tests/`, `Scripts/`, or matches `*.spec.ts`, the fix must redirect selector adjustments into the corresponding Page Class extending `BasePage`.
- **Verified patch:** Keep the autopsy's target, assertions, and negative result in the handoff. Record an unresolved repair when no candidate satisfies them.

---

Use this three-phase patch mode after [failure autopsy](../failure-autopsy-and-healing/SKILL.md) has isolated test drift. Pass the failing trace into localization, rank the candidate patches, and return the smallest validated change plus its rerun evidence to the autopsy owner.

## 4. Verification Points & DoD

1. Failing code localized to enclosing method and tight line span.
2. Synthesized patch candidate adheres to Clean POM (zero raw locators in scripts).
3. Repaired test executes cleanly with verified pass.

---

## 5. Handoff Protocol

- **Deliverables:** Minimal unified diff patch, failure localization report, and test execution verification log.
- **Next Subagent:** failure-analyst / quality-gatekeeper
- **Output Format:** Localized fault coordinates, ranked candidate Page Class diffs, and green verification receipts.
