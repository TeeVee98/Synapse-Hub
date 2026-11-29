---
name: antigravity-test-sentinel
description: "Enforce verification-first discipline: blocks task completion until tests and quality gates pass. Use when enforcing Definition-of-Done quality gates before completing a code or test task."
category: verification_and_resilience
version: "2.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# Antigravity Test Sentinel — Host Status Adapter & Gatekeeper

> **Canonical Delegation Notice:** All normative Claim -> Evidence verdict rules (freshness, non-zero test collection, and tier-aware gate acceptance) live canonically in [`verification-before-completion`](../verification-before-completion/SKILL.md). This skill ID (`antigravity-test-sentinel`) is preserved as the Antigravity host gate-lock and receipt-driven status-header adapter.
>
> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Enforce verification-first discipline: blocks task completion until tests and quality gates pass. Use when enforcing Definition-of-Done quality gates before completing a code or test task.
- **Activation Scope:** Domain workflows for `06-healing-and-resilience` rendering the Antigravity Sentinel status header and enforcing completion locks from live verification receipts.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT declare tasks or tests complete without fresh, verifiable command execution output as defined in [`verification-before-completion`](../verification-before-completion/SKILL.md).
  - Do NOT hardcode or fabricate a static gate fraction (such as `10/10` or `11/11`) when the runner executed a specific tier or skipped non-applicable gates.
  - Do NOT accept `0 tests collected` with exit code `0` as a passing test verdict.
- **Sibling Skill Boundaries:**
  - [`verification-before-completion`](../verification-before-completion/SKILL.md) owns the canonical Claim -> Evidence verdict matrix and zero-test-collection rules.
  - `antigravity-test-sentinel` renders the host status header strictly from the live runner receipt (`tier`, `selected_gates`, `executed_gates`, `passed_gates`, `failed_gates`, `skipped_gates`) and locks handoff on non-zero failure counts.

---

## 3. Ordered Execution Workflow

1. **Follow Canonical Verdict Rules:** Apply the 5-step Gate Function and Claim -> Evidence Matrix in [`verification-before-completion`](../verification-before-completion/SKILL.md).
2. **Execute Tier-Appropriate Verification Runner:**
   <!-- classification: illustrative -->
   ```bash
   python3 tools/core/verify_all.py --mode hub --tier impact
   ```
3. **Read Live Receipt Counts (No Static Numerators/Denominators):**
   Extract the exact fields observed in the runner output:
   - `tier`: e.g. `fast`, `impact`, or `full`
   - `selected_gates`: total gates selected by the tier
   - `executed_gates`: gates actually executed in this run
   - `passed_gates`: gates that exited `0`
   - `failed_gates`: gates that failed (any value `> 0` keeps the task **LOCKED**)
   - `skipped_gates`: gates explicitly skipped / not applicable (must be reported visibly, never counted as passed)
4. **Emit Receipt-Driven Sentinel Status Header:**
   Populate the host header exclusively from the observed receipt fields:

   <!-- classification: illustrative -->
   ```text
   > SENTINEL STATUS: VERIFIED (Exit Code: 0 | Tier: impact | Executed: 8/8 selected | Passed: 7 | Failed: 0 | Skipped/N-A: 1 [katalon-not-applicable])
   ```

   If `failed_gates > 0`, `executed_gates == 0`, or the test suite collected `0` tests, emit a **LOCKED** header instead and route to `systematic-debugging` / `failure-autopsy-and-healing`:

   <!-- classification: illustrative -->
   ```text
   > SENTINEL STATUS: LOCKED (Exit Code: 1 | Tier: impact | Executed: 8/8 selected | Passed: 6 | Failed: 1 | Skipped/N-A: 1)
   ```

### Worked Example

- See [`examples/sprint_dod_enforcement.md`](examples/sprint_dod_enforcement.md) for a receipt-driven Sprint DoD enforcement walkthrough, failure escalation table, and pre-push hook integration.

---

## 4. Verification Points & DoD

1. Every completion verdict follows [`verification-before-completion`](../verification-before-completion/SKILL.md) with fresh terminal output from the current session.
2. Sentinel status header reports live `{tier, selected_gates, executed_gates, passed_gates, failed_gates, skipped_gates}` values from the runner receipt with zero hardcoded gate fractions.
3. `failed_gates == 0`, `executed_gates > 0`, and test runs report `collected > 0` before unlocking handoff.

---

## 5. Handoff Protocol

- **Deliverables:** Receipt-driven Sentinel status header, live gate execution summary, and final acceptance verdict.
- **Next Subagent:** quality-gatekeeper
- **Output Format:** Dynamic Sentinel header backed by raw terminal verification output and explicit skipped/failed gate citations.
