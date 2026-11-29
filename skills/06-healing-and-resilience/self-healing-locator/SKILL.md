---
name: self-healing-locator
description: "Heal broken locators using semantic AOM diffing with Role, Label, and TestId hierarchy. Use when locators break and automated healing strategies are needed."
category: verification_and_resilience
version: "2.1.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# Self-Healing Locator Skill — Compact AOM Diffing

> **Canonical Delegation:** Consolidated under [`failure-autopsy-and-healing`](../failure-autopsy-and-healing/SKILL.md). Failure triage and full healing loops live in `failure-autopsy-and-healing`, and the 6-Tier Locator Ranking Hierarchy lives in `skills/01-web-automation/clean-pom-crafter/SKILL.md`; this skill strictly owns **AOM subtree diffing** when selector drift is confirmed.
>
> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Heal broken locators using semantic AOM diffing with Role, Label, and TestId hierarchy. Use when locators break and automated healing strategies are needed.
- **Activation Scope:** Domain workflows for `06-healing-and-resilience` repairing confirmed broken selectors.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT dump raw full-page HTML (>50k tokens) into agent prompts; extract compact AOM subtrees (`<= 500` tokens).
  - Do NOT fall back to brittle positional XPaths or leak repaired selectors directly into test scripts.
  - Do NOT silently patch locators without logging confidence score and drift rationale.
- **Sibling Skill Boundaries:**
  - `failure-autopsy-and-healing`: owns stack-trace RCA before confirming locator drift.
  - `clean-pom-crafter`: owns the canonical 6-Tier Locator Hierarchy (`Role > Label > TestId > Form > Text > Scoped CSS/XPath`).

---

## 3. Ordered Execution Workflow

1. **Extract Compact AOM Subtree (`<= 500` tokens):**
   Run a bounded DOM/AOM probe around the active container (`.p-dialog, .modal-content, form` or `document.body`) returning `{tag, role, name, label, testId}` attributes, or run `tools/heal/heuristic_locator_matcher.py` offline.
2. **Rank & Verify Live Uniqueness:**
   Capture the original role, accessible name, enclosing container, and action postcondition from the failed case and its specification. Apply the locator hierarchy within that container and verify exactly one live match, the intended action, and its original postcondition. For duplicate Save buttons, verify the checkout dialog's button and the resulting checkout state.
   If candidates tie or a decisive signal is missing, escalate with the candidate evidence and the missing signal before changing the locator.
3. **Patch Page Class Only:**
   Update the encapsulated locator inside the target Page Class (`BasePage` subclass) — never in test scripts — and re-verify execution.

---

For a DOM-less control, capture a marked screenshot with `tools/heal/visual_som_helper.py` and verify the target in the active Playwright page with `tools/heal/live_visual_healer.py`. Feed the failing selector, error and observed accessibility snapshot to `tools/heal/auto_heal_reflexion.py` and rerun the original assertion.

<!-- classification: illustrative -->
```bash
# Offline heuristic locator matching & reflexion repair replay
python3 tools/heal/heuristic_locator_matcher.py --help
python3 tools/heal/visual_som_helper.py --help
python3 tools/heal/live_visual_healer.py --help
```

## 4. Verification Points & DoD

1. The verified candidate matches exactly one element in the intended container and preserves its original role, name, and action outcome. Record any supported changes to the accessible name.
2. Locator update strictly preserves Clean POM encapsulation inside Page Classes.
3. Verification run passes cleanly using dynamic smart waits.

---

## 5. Handoff Protocol

- **Deliverables:** Updated Page Class locator definitions, healing confidence telemetry, and passing verification output.
- **Next Subagent:** `failure-analyst` / `pom-crafter`
- **Output Format:** Clean POM diff, structured JSON telemetry, or validated markdown handoff.
