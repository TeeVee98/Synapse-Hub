---
name: e2e-testing-patterns
description: "Design robust multi-browser E2E test architectures, parallel sharding, and retry governance. Use when designing end-to-end test suites for web applications."
category: test_automation_and_execution
version: "2.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "Playwright 1.6x / W3C WebDriver BiDi (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 90
upstream_refs:
  - "https://playwright.dev/docs/intro"
  - "https://docs.cypress.io/"
---
# E2E Testing Architectural Patterns

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Design robust multi-browser E2E test architectures, parallel sharding, and retry governance. Use when designing end-to-end test suites for web applications.
- **Activation Scope:** Domain workflows for `01-web-automation` involving `e2e-testing-patterns`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT duplicate unit or integration test coverage in end-to-end suites (respect the test pyramid).
- Do NOT write monolithic multi-feature test scripts; keep scenarios focused on single business journeys.
- Do NOT permit arbitrary static delays (`Thread.sleep`, `time.sleep`).
- **Sibling Skill Boundaries:**
  - api-spec-to-e2e-matrix owns API contract matrices; e2e-testing-patterns owns full-stack user journeys across browser harnesses.

---

## 3. Ordered Execution Workflow

Engineering standard for structuring, scaling, and maintaining large-scale End-to-End (E2E) test automation suites across modern web frameworks (React, Angular, Vue, Next.js).

---

### Test Pyramid & E2E Scope Boundary (Mike Cohn Golden Ratio)

```mermaid
flowchart TD
    E2E["<b>E2E Tests (10%)</b><br/>Critical User Journeys, Multi-Page Flows, Payment, SSO"]
    Integ["<b>Integration Tests (30%)</b><br/>Component contracts, API Routes, DB persistence"]
    Unit["<b>Unit Tests (60%)</b><br/>Pure functions, business logic, validation rules"]

    Unit --> Integ --> E2E
```

- **Mike Cohn's Test Pyramid Standard:** 60% Unit Tests — 30% Service/Integration/API Tests — 10% E2E UI Tests.
- **ISTQB CT-TAE Alignment:** Implements TAA (Test Automation Architecture) layered separation: Test Generation (`test-designer`), Test Definition (`pom-crafter`), Test Execution (`test-runner`), and Test Adaptation (Playwright CDP / W3C WebDriver BiDi).
- **What belongs in E2E:** High-risk customer journeys (Sign-up, Onboarding, Checkout, File Export, Role transitions).
- **What to avoid in E2E:** Exhaustive boundary value checks of simple form fields (delegate to Unit/API tests).

---

### Core Operational Patterns

### Pattern A: Clean Page Object Model (POM) with Typed Interfaces
<!-- classification: illustrative -->
```typescript
// pages/base.page.ts
import { Page, Locator, expect } from '@playwright/test';

export abstract class BasePage {
  constructor(protected readonly page: Page) {}

  async waitForReady(): Promise<void> {
    await this.page.waitForLoadState('domcontentloaded');
  }

  async clickSafe(locator: Locator): Promise<void> {
    await locator.waitFor({ state: 'visible' });
    await locator.click();
  }
}
```

<!-- classification: illustrative -->
```typescript
// pages/checkout.page.ts
import { Locator, expect } from '@playwright/test';
import { BasePage } from './base.page';

export class CheckoutPage extends BasePage {
  readonly submitBtn: Locator = this.page.getByRole('button', { name: /Complete Purchase/i });
  readonly confirmationToast: Locator = this.page.getByTestId('checkout-toast');

  async completeOrder(): Promise<void> {
    await this.clickSafe(this.submitBtn);
    await expect(this.confirmationToast).toBeVisible({ timeout: 5000 });
  }
}
```

### Pattern B: Isolated Storage State Fixture (Zero Login Repetition)
<!-- classification: illustrative -->
```typescript
// fixtures/auth.fixture.ts
import { test as base, Page } from '@playwright/test';

export const test = base.extend<{ authedPage: Page }>({
  authedPage: async ({ browser }, use) => {
    const context = await browser.newContext({ storageState: '.auth/user.json' });
    const page = await context.newPage();
    await use(page);
    await context.close();
  },
});
```

### Pattern C: Resilient Synchronization (No Static Delays)
<!-- classification: illustrative -->
```typescript
// ANTI-PATTERN:
// ANTI-PATTERN: fixed delay waitForTimeout(5000); // Flaky and slow!

// CORRECT PATTERN:
// 1. Wait for specific API response
const responsePromise = page.waitForResponse(resp => resp.url().includes('/api/orders') && resp.status() === 201);
await page.getByRole('button', { name: 'Save' }).click();
await responsePromise;

// 2. Assert final visual DOM state
await expect(page.getByText('Order Created')).toBeVisible();
```

### Pattern D: Concurrent Session Testing & Race Condition Automation

Use the [implementation playbook](resources/implementation-playbook.md) to configure test fixtures and capture failure artifacts. This example assumes the test environment exposes an inventory fixture that removes the SKU and its associated orders after the scenario.

<!-- classification: illustrative -->
```typescript
import { randomUUID } from 'node:crypto';
import { test, expect } from '../fixtures/inventory';
import { CheckoutPage } from '../pages/checkout.page';

test('Concurrent checkout on last remaining stock enforces zero overselling', async ({
  browser, baseURL, inventory,
}) => {
  const sku = 'AUTO_' + randomUUID();
  const contexts = [];
  try {
    await inventory.seed({ sku, stock: 1 });
    contexts.push(await browser.newContext({ baseURL }));
    contexts.push(await browser.newContext({ baseURL }));
    const checkouts = await Promise.all(contexts.map(async context => {
      const checkout = new CheckoutPage(await context.newPage());
      await checkout.openForSku(sku);
      return checkout;
    }));
    const outcomes = await Promise.all(checkouts.map(checkout => checkout.completeOrder()));

    expect(outcomes.map(result => result.status).sort()).toEqual([201, 409]);
    expect(await inventory.orderCount(sku)).toBe(1);
  } finally {
    try {
      await Promise.all(contexts.map(context => context.close()));
    } finally {
      await inventory.removeIfPresent(sku);
    }
  }
});
```

---

### Parallel Sharding & CI/CD Governance
<!-- classification: illustrative -->
```bash
# Run test suite sharded across 4 parallel CI workers
npx playwright test --shard=1/4 --reporter=html,junit:results.xml
```
- **Retries:** Maximum 1 retry on CI, 0 retries locally. Never rely on retries to mask structural flakiness.
- **Trace on Failure:** Always configure `trace: 'retain-on-failure'` and `screenshot: 'only-on-failure'`.

---

### Managed Webapp Server Lifecycle (Merged Local Runner)

For local dynamic web applications requiring subprocess startup and health-polling before Playwright execution (see [server_lifecycle_playwright.py](examples/server_lifecycle_playwright.py)):
1. **Spawn & Bind:** Select a loopback port for the run with strict port binding; pass `SYNAPSE_HEALTH_TOKEN` as a fresh per-run challenge so the health endpoint returns HTTP 200 with `{"token":"<run token>"}`.
2. **Doctor Preflight & Readiness Poll:** Abort before browser launch if the child exits, port is busy, or health token mismatches. Wait for `domcontentloaded` and an observable element/URL (never static sleeps or unconditional `networkidle`). Map user-POV journeys with `templates/verification/FEATURE_MAP_TEMPLATE.md`.
3. **Unconditional Cleanup & Smoke Gates:** Terminate owned process groups inside `finally`, distill logs with `tools/core/distill_log.py`, run suites via `tools/core/agent_runner.py`, and verify rendered HTML overflow/contrast with `tools/design/mechanical_ui_gate.py`.

<!-- classification: illustrative -->
```bash
python3 tools/core/agent_runner.py pytest -q tests/e2e/
python3 tools/design/mechanical_ui_gate.py --help
```

> **Upstream Attribution:** Managed webapp server lifecycle adapted from **webapp-testing** in `anthropics/skills` (Apache License 2.0, Copyright 2026 Anthropic, PBC), and doctor preflight / `FEATURE_MAP_TEMPLATE.md` / evidence-preserving cleanup adapted from Lauren Tan (`@poteto`, MIT License).

---

### Polyglot Reference Suites (TypeScript, Python, Cypress)
- **Playwright TypeScript:** `examples/playwright-crm-suite/` (`BasePage.ts`, strict role/testid locators, multi-spec POM).
- **Playwright Python:** `examples/playwright-python-suite/` (`BasePage` with `domcontentloaded` + `expect()` web-first assertions and zero raw selectors in `tests/`).
- **Cypress E2E:** `examples/cypress-ecommerce-suite/` (`cypress/pages/CartPage.js` Clean POM + `cypress/e2e/checkout.cy.js`, paired with `tools/transpiler/omni_transpiler.py --target cypress`).

---

After collecting coverage from the application under test, run `tools/report/coverage_reporter.py` on the JSON or XML report and aggregate summary reports with `tools/report/generate_test_reports.py`. Use the line and branch floors with `--check` and retain the coverage summary with the shard results.


### Client-Mode Execution Parity (`e2e-testing-patterns`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `01-web-automation` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/core/agent_runner.py`.

### 2026 Baseline Additions (Playwright 1.6x & WebDriver BiDi)
- **Order-Independence Testing (`--shuffle`):** Periodically run E2E suites with randomized test order (`--shuffle`) to expose hidden cross-test state coupling.
- **Deferred & Granular Retries (Playwright v1.66.0):** Prefer `retryStrategy: 'deferred'` and granular per-project/per-config retry controls (`testConfig.retries`, `testProject.retries`) over blind immediate retries to avoid masking deterministic regressions.
- **Semantic ARIA & Clock Verification:** Combine `toMatchAriaSnapshot()` for resilient UI structure checks with `page.clock` for deterministic time-dependent journeys alongside W3C WebDriver BiDi cross-browser alignment. See deep guide [playwright_2026_patterns.md](references/playwright_2026_patterns.md) and runnable Clean POM example [playwright_2026_retries_clock_aria.ts](examples/playwright_2026_retries_clock_aria.ts).

### Compatibility Matrix Workflow (Web, Mobile & Desktop — ADR-0091)
Whenever a task asks for multi-browser, multi-device, or multi-platform test coverage (or sprint-scoped compatibility matrices), run the gated 4-step workflow via `agent-qa lab pairwise` (or `npx @teevee98/synapse-hub lab pairwise` in client mode):
1. **Analyze (unapproved proposal only):** Run `agent-qa lab pairwise analyze --project-dir . --features <comma_separated_features> --out .synapse/compat_proposal.json` and present the Markdown rationale table (`why_selected`) to the user. Never emit config files before approval.
2. **Approve & Lock Baseline:** Only after explicit user sign-off, run `agent-qa lab pairwise approve --proposal .synapse/compat_proposal.json --baseline .synapse/compat_baseline.json` (SHA-256 locked).
3. **Slice per Sprint:** For each sprint, derive a feature-scoped, deterministically rotated matrix with `agent-qa lab pairwise sprint --baseline .synapse/compat_baseline.json --sprint <SXX> --features <impacted_features> --out .synapse/compat_<SXX>.json` (or `--changed-files`).
4. **Emit Configs & Lightweight Report:** Emit runnable artifacts via `agent-qa lab pairwise emit --matrix <baseline_or_sprint.json> --baseline .synapse/compat_baseline.json --out-dir <dir> --targets playwright,github,gitlab,appium,desktop,markdown` and aggregate JUnit/Playwright/Appium results via `agent-qa lab pairwise report --matrix <...> --inputs <files> --gate-tier1 100`.

## 4. Verification Points & DoD

1. Test scenarios map to critical business user journeys with explicit assertions.
2. Test data is dynamic, randomized, and paired with automated cleanup.
3. Zero raw XPaths or CSS locators inside test scripts (Clean POM adherence).

---

## 5. Handoff Protocol

- **Deliverables:** End-to-end test specs, test suite configurations, and parallel execution matrix.
- **Next Subagent:** test-runner / quality-gatekeeper
- **Output Format:** Clean POM E2E `.spec.ts` suites, Playwright shard matrix config, and JUnit XML trace reports.
