---
name: auth-session-and-cookie-manager
description: "Manage browser authentication sessions, storageState, JWT tokens, and multi-role state. Use when managing login sessions, storage state, or cookie reuse across tests."
category: test_automation_and_execution
version: "2.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "Playwright 1.6x / W3C WebDriver BiDi (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 90
upstream_refs:
  - "https://playwright.dev/docs/intro"
---
# Auth Session & Cookie Manager Skill

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Manage browser authentication sessions, storageState, JWT tokens, and multi-role state. Use when managing login sessions, storage state, or cookie reuse across tests.
- **Activation Scope:** Domain workflows for `01-web-automation` involving `auth-session-and-cookie-manager`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT store raw plaintext credentials or sensitive auth tokens in version-controlled files.
- Do NOT execute full UI login journeys repeatedly in every test; use cached session state (`session.json`).
- Do NOT bypass token expiry checks; validate session freshness before dispatching suites.
- **Sibling Skill Boundaries:**
  - clean-pom-crafter provides Page Classes; this skill manages session storage, auth cookies, and state caching.

---

## 3. Ordered Execution Workflow

> **Target:** Eliminate repetitive, slow UI login forms by saving, refreshing, and injecting browser storage states, cookies, and JWT bearer tokens directly into execution contexts.

---

### Core Principles

1. **Zero-Second Auth Protocol:**
   - Execute UI authentication once to produce a verified `session.json` / `storageState.json`.
   - All subsequent test cases inject this saved state directly at context initialization.
2. **Multi-Role Context Isolation:**
   - Maintain distinct session fixtures for different privilege tiers (e.g. `admin_state.json`, `reviewer_state.json`, `viewer_state.json`).
3. **Session Freshness & Auto-Refresh:**
   - Inspect token expiry timestamp (`exp` in JWT payload); auto-refresh via API endpoint if token lifetime has elapsed.
4. **Security & Credential Hygiene:**
   - **No Plaintext Tokens in Logs:** Avoid logging or storing raw plaintext JWT tokens, session cookies, or credentials in test logs, execution traces, or memory stores. Persist only non-sensitive metadata: SHA-256 hash reference, expiry epoch, and role.
   - **Session Lifecycle & Mandatory Cleanup:**
     1. *Provisioning:* Authenticate once per role in setup fixtures; save ephemeral session files to `.auth/<runId>/<role>.json`. Allocate a fresh UUID in the launcher and share it with setup, fixtures, and teardown. Use the [multi-role matrix](examples/multi_role_auth_matrix.md) to select roles and permissions. Substitute the run-scoped paths for the example paths.
     2. *In-Flight Validation:* Validate session freshness before execution; trigger token auto-refresh when near expiry.
     3. *Teardown & Purge:* Revoke this run’s sessions through the provider when supported and record the server response or the unavailable revocation capability. Always remove this run’s directory in teardown, including after setup or test failure. Local deletion leaves server sessions subject to the provider’s expiry policy.
   - **Gitignore Protection:** Always add `.auth/` and `*storageState*.json` to `.gitignore` to prevent committing live credentials to version control.

---

### Standard Playwright Implementation Patterns

### Pattern A: Generating and Reusing Storage State
<!-- classification: illustrative -->
```typescript
// auth-path.ts (shared by setup, tests, and teardown)
import path from 'node:path';

export function authRunDirectory() {
  const runId = process.env.AUTH_RUN_ID;
  if (!runId || !/^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(runId)) {
    throw new Error('AUTH_RUN_ID must be the UUID allocated by the launcher');
  }
  return path.resolve('.auth', runId);
}

export function authStatePath(role: 'admin' | 'staff' | 'manager') {
  return path.join(authRunDirectory(), role + '.json');
}

// auth.setup.ts
import { test as setup } from '@playwright/test';
import { authStatePath } from './auth-path';

const adminFile = authStatePath('admin');

setup('authenticate as admin', async ({ page }) => {
  await page.goto('/login');
  await page.fill('#username', process.env.ADMIN_USER!);
  await page.fill('#password', process.env.ADMIN_PASS!);
  await page.click('button[type="submit"]');
  await page.waitForURL('**/dashboard');
  
  await page.context().storageState({ path: adminFile });
});
```

### Pattern B: Injecting Session Directly (Zero-Second Login)
<!-- classification: illustrative -->
```typescript
// Reusing authenticated session without loading login form
import { test } from '@playwright/test';
import { authStatePath } from './auth-path';

test.use({ storageState: authStatePath('admin') });

test('access protected admin table directly', async ({ page }) => {
  await page.goto('/admin/users'); // Opens already logged in
  // Continue immediately with business actions
});
```

### Pattern C: Multi-Context Dual Role Testing (Maker vs Checker)
<!-- classification: illustrative -->
```typescript
import { authStatePath } from './auth-path';

test('dual-role transaction approval', async ({ browser }) => {
  // Context 1: Staff creates proposal
  const staffContext = await browser.newContext({ storageState: authStatePath('staff') });
  const staffPage = await staffContext.newPage();
  await staffPage.goto('/proposals/new');
  // ... submit proposal ...

  // Context 2: Manager reviews and approves
  const managerContext = await browser.newContext({ storageState: authStatePath('manager') });
  const managerPage = await managerContext.newPage();
  await managerPage.goto('/proposals/pending');
  // ... approve proposal ...
});
```

### Pattern D: Automated Session Teardown & Invalidation
<!-- classification: illustrative -->
```typescript
// auth.teardown.ts / setup project's teardown project
import { test as teardown } from '@playwright/test';
import { rm } from 'node:fs/promises';
import { authRunDirectory } from './auth-path';
import { revokeRunSessions } from './provider-fixture';

teardown('revoke and purge this run’s sessions', async () => {
  const directory = authRunDirectory();
  try {
    await revokeRunSessions(directory); // Provider adapter records the outcome.
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});
```

---

Start runs A and B in the same checkout with separate launcher IDs and provider sessions. Fail A after login, verify its state files are removed, and make an authenticated request with B's saved state to confirm B is still usable.

Save a role-specific Playwright storage state with `python -m tools.core.session_vault save --role qa --file state.json`. Before reuse, run `python -m tools.core.session_vault check --role qa`; obtain a fresh login when the cached role has expired.

## 4. Verification Points & DoD

1. Session storage state (`session.json`) is captured and validated with valid expiry.
2. Auth cookie headers adhere to security standards (HttpOnly, SameSite).
3. Zero plaintext credentials committed in test scripts.

---

## 5. Handoff Protocol

- **Deliverables:** Saved session state files (`session.json`), reusable auth fixtures, and cookie validation helpers.
- **Next Subagent:** pom-crafter / test-runner
- **Output Format:** Playwright `storageState` JSON fixtures, session bootstrap helpers, and multi-role auth config.
