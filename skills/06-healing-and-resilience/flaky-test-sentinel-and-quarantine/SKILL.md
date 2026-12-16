---
name: flaky-test-sentinel-and-quarantine
description: "Detect non-deterministic flaky tests, calculate flakiness scores, and manage quarantine. Use when detecting flaky tests and managing quarantine lifecycles."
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
# Flaky Test Sentinel & Quarantine Protocol

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Use when detecting intermittent or non-deterministic test failures, calculating flakiness scores across repeated test executions ($N \ge 5$), managing test quarantine isolation, or tracking test graduation.
- **Activation Scope:**
  - Test suites exhibiting non-deterministic pass/fail outcomes without code modifications.
  - CI/CD pipeline stabilization via quarantine tagging (`@quarantine`).
  - Quarantine lab execution and root-cause analysis.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT permanently silence or ignore flaky tests; quarantined tests must be monitored and scheduled for graduation.
  - Do NOT use static delays (`Thread.sleep`, `time.sleep`) as a quick fix for flakiness.
  - Do NOT make absolute stability guarantees; use empirical flakiness scoring and pass rate heuristics.
- **Sibling Skill Boundaries:**
  - `failure-autopsy-and-healing`: Focuses on deep autopsy of deterministic single-run failures and locator self-healing.
  - `systematic-debugging`: Governs root-cause investigation across general code and test defects.
  - `flaky-test-sentinel-and-quarantine` (this skill): Manages multi-run detection, flakiness classification, quarantine isolation, and the graduation gate.

---

## 3. Ordered Execution Workflow

### Phase 1: Detection Engine & Quarantine Lifecycle

In large enterprise test suites, non-deterministic tests erode trust in CI/CD and slow down deployments. The 5-stage quarantine lifecycle isolates unstable tests while preserving delivery velocity:

```mermaid
flowchart TD
    A["<b>1. Detection Engine</b><br/>Run test N=5 iterations<br/>Identify Pass/Fail flips"] --> B["<b>2. Automated Quarantine</b><br/>Tag test with @quarantine<br/>Isolate from main suite"]
    B --> C["<b>3. Unblocked PR Pipeline</b><br/>PR merge runs stable tests only<br/>CI/CD remains green"]
    B --> D["<b>4. Quarantine Lab</b><br/>Runs in parallel/nightly<br/>Logs failure autopsy"]
    D --> E["<b>5. Graduation DoD Gate</b><br/>Must achieve 10/10 consecutive passes<br/>Graduates back to main"]
```

### Phase 2: Flakiness Scoring Formula & Exhaustive Classification

$$P = \frac{\text{Passed Executions}}{N} \times 100\% \quad \text{where } N \ge 5$$

$$\text{Flip Rate} = \frac{\text{Status Transitions } T \text{ (Pass} \leftrightarrow \text{Fail)}}{N - 1} \times 100\%$$

The decision table below is **mutually exclusive and collectively exhaustive** for every $N < 5$ run and all $2^5 = 32$ binary `P`/`F` outcome sequences at $N = 5$:

| Health Tier | Sample Size ($N$) | Pass Rate ($P$) | Transitions ($T$) | $N=5$ Coverage | Action Required | Pipeline Impact |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`INSUFFICIENT_DATA`** | $N < 5$ | Any | Any | All $N \in \{0..4\}$ (e.g., `P`, `F`) | Collect at least 5 runs before issuing a health/flake verdict | Neutral; no quarantine or stability claim |
| **`HEALTHY` (`STABLE`)** | $N \ge 5$ | $P = 100\%$ | $T = 0$ | 1 / 32 (`PPPPP`) | Keep in standard regression suite | Blocks PR on real bug |
| **`MILD_FLAKE`** | $N \ge 5$ | $80\% \le P < 100\%$ | $T \ge 1$ | 5 / 32 (`FPPPP`, `PFPPP`, `PPFPP`, `PPPFP`, `PPPPF`) | Log warning; monitor over 24 hours | Kept in suite with watchpoint |
| **`REGRESSION_OR_FLAKY_INVESTIGATE`** | $N \ge 5$ | $0\% < P < 80\%$ | $T = 1$ | 6 / 32 (`PPPFF`, `PPFFF`, `PFFFF`, `FFPPP`, `FFFPP`, `FFFFP`) | Single-transition regime shift (regression onset or environment recovery); investigate root cause via `systematic-debugging` before quarantining | Hold verdict until root cause is separated from oscillation |
| **`SEVERE_FLAKE`** | $N \ge 5$ | $0\% < P < 80\%$ | $T \ge 2$ | 19 / 32 (all oscillating $P \in \{20\%,40\%,60\%\}$ runs) | **Immediate Quarantine Tagging (`@quarantine`)** | Excluded from PR merge blocker |
| **`DEAD`** | $N \ge 5$ | $P = 0\%$ | $T = 0$ | 1 / 32 (`FFFFF`) | File critical AUT/Test bug defect | Regular deterministic failure |

#### Exhaustive 32-Sequence Partition Reference ($N = 5$)

- **`HEALTHY` (1):** `PPPPP`
- **`MILD_FLAKE` (5):** `FPPPP`, `PFPPP`, `PPFPP`, `PPPFP`, `PPPPF`
- **`REGRESSION_OR_FLAKY_INVESTIGATE` (6):** `PPPFF`, `PPFFF`, `PFFFF`, `FFPPP`, `FFFPP`, `FFFFP`
- **`SEVERE_FLAKE` (19):** `PPFPF`, `PPFFP`, `PFPPF`, `PFPFP`, `PFFPP`, `FPPPF`, `FPPFP`, `FPFPP`, `PFPFF`, `PFFPF`, `PFFFP`, `FPPFF`, `FPFPF`, `FPFFP`, `FFPPF`, `FFPFP`, `FPFFF`, `FFPFF`, `FFFPF`
- **`DEAD` (1):** `FFFFF`
- **Total:** $1 + 5 + 6 + 19 + 1 = 32$ (zero unclassified sequences; every sequence maps to exactly one tier).

### Phase 3: Quarantine Tagging & Execution Strategies

#### Playwright / TypeScript Quarantine Tagging

<!-- classification: illustrative -->
```typescript
import { test, expect } from '@playwright/test';

// Before Quarantine: Unstable test intermittently blocking main PRs
// test('TC-104: Submit monthly reconciliation report', async ({ page }) => { ... });

// After Quarantine: Tagged with @quarantine metadata using Clean POM encapsulation
test('TC-104: Submit monthly reconciliation report @quarantine', async ({ reconciliationPage }) => {
  // Test code remains intact for debugging via Page Class workflow
  await reconciliationPage.openAndVerifyReconciliationPanel();
});
```

#### CI/CD Filter Configuration

<!-- classification: illustrative -->
```bash
# 1. Main PR Blocker Suite: Runs stable tests to minimize flaky disruptions
npx playwright test --grep-invert "@quarantine"

# 2. Nightly Quarantine Lab: Runs quarantined tests to collect diagnostics & heal
npx playwright test --grep "@quarantine" --reporter=json
```

### Phase 4: Automated Multi-Run Flakiness Detector Tool

This repository provides an automated flakiness analyzer in `tools/lint/flaky_detector.py`.

<!-- classification: illustrative -->
```bash
# Run a specific test script 5 consecutive times to benchmark stability
synapse flaky --repeat 5 --cmd "npm test -- tests/e2e/TC-104.spec.ts"

# Or parse existing test execution history
synapse flaky --reports "reports/**/junit*.xml"
```

Reference quarantine registry schema (see `examples/quarantine_registry.json` and generated `reports/quarantine_board.json`):

<!-- classification: illustrative -->
```json
{
  "test_id": "TC-104",
  "iterations": 5,
  "passes": 3,
  "failures": 2,
  "pass_rate": 60.0,
  "flakiness_status": "SEVERE_FLAKE",
  "quarantine_recommended": true,
  "probable_cause": "Angular PrimeNG animation fade-out / missing smart wait"
}
```

### Phase 5: Root-Cause Remediation (Heal & Graduate)

| Flakiness Root Cause | Anti-Pattern | Mandatory Remediation |
| :--- | :--- | :--- |
| **Race Condition** | Static `Thread.sleep(3000)` or blind delays | Replace with Smart Wait: `waitForLoadState('domcontentloaded')` + `expect(locator).toBeVisible()` or Angular `zone.isStable()`. |
| **Database Collision** | Reusing static IDs (`"ORDER_001"`) | Use dynamic identifiers: `BasePage.uniqueCode("AUTO_")` paired with Idempotent Teardown. |
| **Animation Interference**| Clicking during backdrop fade | Use `BasePage.clickJS()` or await overlay invisibility (`.p-component-overlay`). |
| **DOM Re-render Drift** | Direct click after async API fetch | Encapsulate 3-attempt retry loop with AOM Role fallback in Page Class. |

---

Use `tools/report/trend_analytics.py` to record a quality snapshot after each run. Compare its summary across runs before changing a quarantine decision; retain the failing attempts as evidence.

### 2026 Flake-Detection & Isolation Baseline
- **State-Leak Discovery (`--shuffle`):** Execute quarantine candidates under randomized order (`--shuffle`) to isolate order-dependent test pollution from timing races.
- **Deferred & Granular Retry Strategy (Playwright v1.66.0):** Prefer deferred retries (`retryStrategy: 'deferred'`) with granular `testConfig.retries` / `testProject.retries` controls and error-pattern filters so transient infrastructure blips are separated cleanly from deterministic assertion failures.
- **Clock Determinism:** Replace real-time countdown/expiry waits with `page.clock` virtual time (`install`/`fastForward`) to eliminate clock-skew flakes.

## 4. Verification Points & DoD

Before removing the `@quarantine` tag and restoring a test to the main PR suite:
1. **Verification Run:** The healed test must execute **10 consecutive iterations** in headless mode with **100% Pass Rate** (`10/10 PASS`).
2. **Code Standards:** 100% UTF-8 No BOM, Clean POM flat architecture, zero hardcoded XPaths, dynamic smart waits.
3. **Artifact Update:** Update `reports/quarantine_board.json` (or `examples/quarantine_registry.json`) to mark status as `GRADUATED`.

---

## 5. Handoff Protocol

- **Deliverables:** Updated test file with `@quarantine` tag added or removed, flakiness detection log, and `reports/quarantine_board.json`.
- **Next Subagent:** failure-analyst / quality-gatekeeper
- **Output Format:** JSON flakiness report with pass rate and flip count metrics.
