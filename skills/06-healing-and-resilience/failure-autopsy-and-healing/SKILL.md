---
name: failure-autopsy-and-healing
description: "Triage test failures from JUnit XML/screenshots and heal broken Page Class locators. Use when diagnosing failed test runs and producing closed-loop healing plans."
category: verification_and_resilience
version: "2.0.0"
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
# Failure Autopsy & Auto-Healing (Diagnostic & Self-Healing Engine)

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Triage test failures from JUnit XML/screenshots and heal broken Page Class locators. Use when diagnosing failed test runs and producing closed-loop healing plans.
- **Activation Scope:** Domain workflows for `06-healing-and-resilience` involving `failure-autopsy-and-healing`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT attempt locator healing without inspecting live DOM or accessibility tree states.
- Do NOT inject brittle positional XPaths as healed locators.
- Do NOT mask underlying application bugs as locator failures.
- **Sibling Skill Boundaries:**
  - `failure-autopsy-and-healing` is the single canonical owner of full failure diagnosis, triage, the Agentless 3-phase patch workflow (`localization -> candidate synthesis -> minimal diff validation`), AND compact semantic AOM subtree diffing (`<= 500` tokens) when repairing changed UI selectors.
  - `clean-pom-crafter`: owns the canonical 6-Tier Locator Hierarchy (`Role > Label > TestId > Form > Text > Scoped CSS/XPath`).

---

## 3. Ordered Execution Workflow

Specialized skill for diagnosing batch test execution failures across automated test cases, performing visual autopsies via `Screenshots/FAILED_*.png`, parsing `JUnit_Report.xml`, and healing Page Classes (`Keywords/<namespace>/pages/*.groovy` or `pages/*.ts`) in place.

---

### Five-Step Enterprise Autopsy Protocol

```mermaid
flowchart LR
    A["1. Identify failed run, test and attempt"] --> B["2. Match screenshot, XML and trace"]
    B --> C["3. Classify the cause"]
    C --> D["Repair verified test drift and rerun"]
    C --> E["Report product defect and preserve failing test"]
    C --> F["Record environmental blocker"]
```

1. **Zero-Token Triage:** Pinpoint failed line and cause instantly (<50 tokens):
<!-- classification: illustrative -->
```bash
   python3 tools/report/pinpoint_failure.py reports/junit.xml
```
2. **Correlate artifacts:** Join XML, screenshots, and traces using `run_id`, `test_id`, and `attempt_id` from the reporter or CI artifact index. Record missing artifacts and investigate within the matching attempt. Follow the [investigation protocol](references/qa_investigation_protocol.md) when assembling the evidence.
3. **Classify:** For example, two checkout attempts show a timeout. TC-041 has a renamed button and an intact business outcome in its trace. TC-042 shows the button accepted and the order missing. Route TC-041 to [repair and re-verification](examples/closed_loop_healing_walkthrough.md). Keep TC-042 red and file a product defect with its run, attempt, assertion, and observed state.
4. **Repair verified test drift:** Apply the smallest semantics-preserving Page Class change, keep the original assertion, and rerun the targeted case. Record a failed or inconclusive rerun as such.

---

### Multi-Stack Architecture & Diagnostic Artifact Mapping

| Stack / Profile | Target Page / Screen Classes | Test Scripts Location | Primary Error Logs & Artifacts |
| :--- | :--- | :--- | :--- |
| **Katalon (`katalon`)** | `Keywords/<namespace>/pages/*.groovy` | `Scripts/**` | `Reports/**/JUnit_Report.xml`, `Screenshots/FAILED_*.png` |
| **Playwright TS (`playwright`)** | `src/pages/*.page.ts` or `pages/*.ts` | `tests/**/*.spec.ts` | `playwright-report/`, `test-results/**/trace.zip`, `.png` |
| **Cypress (`cypress`)** | `cypress/pages/*.page.ts` | `cypress/e2e/**/*.cy.(ts \| js)` | `cypress/screenshots/**`, `cypress/videos/**` |
| **Pytest (`pytest`)** | `pages/*_page.py` | `tests/**/test_*.py` | `reports/junit.xml`, `screenshots/**` |
| **Appium Mobile (`mobile-appium`)** | `screens/*_screen.(ts \| py)` | `tests/**` | Appium server log, device logcat, failure screenshot |

---

### Dynamic Module & Page Class Mapping Architecture

| Functional Module Category | Target Page Class to Heal | Common Failure Vector | Recommended Auto-Heal Strategy |
| :--- | :--- | :--- | :--- |
| **Authentication & Session** | `LoginPage` | Stale session, cookie expiration | Switch to zero-second storage state / token injection |
| **System Admin & RBAC** | `UserAdminPage` | Role permission dialog overlay | Smart wait for dialog animation + backdrop dismissal |
| **Master Data & Catalogs** | `CategoryPage` | Table virtualization lazy-load | Scroll into view + waitForLoadState('domcontentloaded') + targeted row locator visibility |
| **Workflows & Approvals** | `PlanningPage` | Button disabled state / slow API | Await formControl valid state before trigger click |
| **Data Tables & Search** | `DataManagementPage`| Dynamic table pagination index | Target semantic cell content or unique row testid |
| **Reporting & Exports** | `ReportPage` | Background worker generation lag | Poll download trigger with timeout rather than static wait |
| **API & Integrations** | `ApiTokenPage` | Bearer token header mismatch | Validate token generation response payload schema |

---

### Reference Documentation

- [**Diagnostic & Healing Matrix (`healing_matrix.md`)**](references/healing_matrix.md): Concrete code prescriptions for disabled buttons, boundary overlaps, `ElementClickInterceptedException`, `StaleElementReferenceException`, and 4 flaky test root causes.
- **Fast-Fix Triad & Runtime Helper (`tools/browser_helpers.js`):** In-browser diagnosis engine via `window.__qa` (`audit`, `heal`, `clickSafe`, `hud`).
- Use `tools/heal/auto_heal_reflexion.py` with the failure signature, selector and AOM snapshot to evaluate a repair. Pass a verified old/new locator pair to `tools/heal/ci_healing_hook.py` for a CI patch and rerun the failing case.

---

### Merged Agentless 3-Phase Patching & AOM Healing

- **Unified Healing Pipeline:** This skill is the canonical entry point for all failure diagnosis, 3-phase agentless patching, and self-healing operations (see [worked 3-phase repair workflow](examples/three_phase_repair_workflow.md)).
- **3-Phase Agentless Mode (`tools/heal/agentless_patcher.py` & `tools/core/repo_map.py`):** Cross-reference the generated repository map (`python3 tools/core/repo_map.py`), restrict edits to the failing 5–10 line span within a `< 2,500` token budget, verify each patch candidate preserves target identity and negative assertions, and enforce Clean POM (redirecting selector fixes to Page Classes):
  <!-- classification: illustrative -->
  ```bash
  python3 tools/heal/agentless_patcher.py heal-failure --error-log reports/failed_run.log --repo-map reports/repo_map.txt --max-candidates 3
  ```
- **Semantic AOM Diffing & Visual Healing (`<= 500` tokens):** When failure is attributed to locator drift, extract a bounded AOM subtree around the active container (`.p-dialog, .modal-content, form` or `document.body`) returning `{tag, role, name, label, testId}` attributes — never dump raw full-page HTML (`>50k` tokens). Rank candidates using the 6-tier hierarchy (`Role > Label > TestId > Form > Text > Scoped CSS/XPath`) inside `tools/heal/heuristic_locator_matcher.py` and verify `count() === 1` + original action postcondition (see [AOM diff sample](examples/aom_diff_sample.json)). For DOM-less controls, capture marked screenshots via `tools/heal/visual_som_helper.py` and verify in-page with `LiveVisualHealer` from `tools.heal.heuristic_locator_matcher`. The former `live_visual_healer.py` module remains available as an import alias.
  <!-- classification: illustrative -->
  ```bash
  # Offline heuristic locator matching & visual SoM verification
  python3 tools/heal/heuristic_locator_matcher.py --help
  python3 tools/heal/visual_som_helper.py --help
  python3 -c "from tools.heal.heuristic_locator_matcher import LiveVisualHealer; help(LiveVisualHealer)"
  ```

---


### Client-Mode Execution Parity (`failure-autopsy-and-healing`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `06-healing-and-resilience` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/core/repo_map.py`.

## 4. Verification Points & DoD

1. Failure autopsy categorizes failure root cause (AUT defect vs Locator drift vs Environment).
2. Healed locators conform to 6-tier locator hierarchy and Clean POM standards.
3. Healed tests pass dynamic verification runs.

---

## 5. Handoff Protocol

- **Deliverables:** Failure autopsy report, healed Page Class selectors, and verification run logs.
- **Next Subagent:** failure-analyst
- **Output Format:** JUnit XML stacktrace autopsies, RCA classification JSON, and healed locator diffs.
