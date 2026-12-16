<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Playwright v1.66 & W3C WebDriver BiDi 2026 Reference Guide

> **Sources:** [Playwright v1.66.0 Release](https://github.com/microsoft/playwright/releases/tag/v1.66.0) | [W3C WebDriver BiDi Draft](https://w3c.github.io/webdriver-bidi/)

## 1. Conditional & Deferred Retry Governance (`playwright.config.ts`)

Playwright v1.66 introduces two mechanisms to eliminate worker stalls and avoid masking deterministic regressions:
1. **`retryStrategy: 'deferred'`**: Pushes failing retries to the back of the queue so healthy tests complete first and retries run in parallel across available workers.
2. **Error-Matched Conditional Retries**: `testConfig.retries`, `testProject.retries`, and `test.describe.configure({ retries })` accept rule arrays matching error messages. **Rule semantics:** the largest matching `count` applies, evaluated against the latest failed attempt.

```typescript
import { defineConfig } from '@playwright/test';

export default defineConfig({
  workers: 4,
  retryStrategy: 'deferred',
  retries: [
    { count: 0 }, // Do not retry deterministic assertion failures by default
    { count: 2, condition: /Target crashed|worker process exited unexpectedly|ECONNRESET/ },
  ],
});
```

### Anti-Patterns to Reject
- Setting blind `retries: 3` globally without `retryStrategy: 'deferred'` or error filters (hides real regressions and wastes CI minutes).
- Skipping periodic `--shuffle` runs (hides shared-database or cookie leakage between tests).

## 2. Semantic ARIA Snapshots (`toMatchAriaSnapshot`)

Replace brittle DOM/CSS structural snapshots with YAML accessibility tree assertions that verify semantic roles, accessible names, and hierarchy simultaneously:

```typescript
import { test, expect } from '@playwright/test';

test('assert checkout navigation accessibility tree', async ({ page }) => {
  await page.goto('/checkout');
  await expect(page.getByRole('navigation')).toMatchAriaSnapshot(`
    - navigation:
      - list:
        - listitem:
          - link "Cart"
        - listitem:
          - link "Payment"
  `);
});
```

## 3. Deterministic Virtual Time (`page.clock`)

Always call `page.clock.install()` **before** `page.goto()` or any timer-creating action so browser timer bindings are intercepted cleanly:

```typescript
import { test, expect } from '@playwright/test';

test('session inactivity warning appears after 30 minutes', async ({ page }) => {
  await page.clock.install({ time: new Date('2026-12-16T08:00:00Z') });
  await page.goto('/dashboard');
  await page.clock.fastForward('30:00');
  await expect(page.getByRole('dialog', { name: /session expired/i })).toBeVisible();
});
```

## 4. Order-Independence & WebDriver BiDi File Dialogs
- **State-Leak Audit:** Run `npx playwright test --shuffle` in nightly CI to expose order-dependent fixtures.
- **Native File Dialogs:** Use Playwright's `page.waitForEvent('filechooser')` or W3C WebDriver BiDi's standardized `browser.setFileDialogBehavior` (#1193) instead of fragile OS-level dialog automation.
