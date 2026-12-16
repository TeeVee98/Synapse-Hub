---
name: api-network-mocking-interception
description: "Intercept HTTP/GraphQL traffic, stub routes, and simulate chaos network failures. Use when stubbing, mocking, or intercepting network calls during UI or API tests."
category: verification_and_resilience
version: "2.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "OpenAPI 3.2 / Pact v4 / GraphQL Spec (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 120
upstream_refs:
  - "https://spec.openapis.org/oas/latest.html"
---
# API Network Mocking, Interception & Resilience Skill

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Intercept HTTP/GraphQL traffic, stub routes, and simulate chaos network failures. Use when stubbing, mocking, or intercepting network calls during UI or API tests.
- **Activation Scope:** Domain workflows for `03-api-and-contracts` involving `api-network-mocking-interception`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT mock endpoints that are the primary subject under test (do not mock what you are verifying).
- Do NOT leave unhandled route wildcards that silently swallow unrelated network traffic.
- Do NOT use outdated static JSON payloads when live schemas have evolved.
- **Sibling Skill Boundaries:**
  - consumer-driven-contract-testing validates microservice contracts; api-network-mocking-interception stubs routes and injects chaos faults in browser harnesses.

---

## 3. Ordered Execution Workflow

> **Target:** Eliminate flaky tests caused by backend dependencies, slow microservices, or inconsistent staging data by intercepting browser-level network requests, and verify frontend resilience against network faults and degradations.

---

### Core Principles

1. **Deterministic State over Staging Data:**
   - UI tests should verify front-end state rendering and user interactions, not whether the backend DB is seeded.
   - Use route interception (`page.route()`) to return predictable JSON contracts (success, 400 Bad Request, 500 Server Error).

2. **Zero Network Latency:**
   - Mock external telemetry, 3rd party analytics, fonts, and heavy media assets to speed up execution by 3x-5x.

3. **Fault Injection & Chaos Verification:**
   - Test UI resiliency against network timeouts, dropped connections, upstream gateway outages (502/503/504), and malformed schemas without altering real server code.
   - Guard against White Screen of Death (WSOD) when sudden network loss or circuit-breaking events occur.

---

### Playwright Route Interception Standard Patterns

### Pattern A: Static JSON Response Stubbing
<!-- classification: illustrative -->
```typescript
// Stub user profile API
await page.route('**/api/v1/user/profile', async (route) => {
  await route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      id: 'USR_AUTO_99',
      username: 'qa_sentinel',
      roles: ['ADMIN_OPERATOR'],
      permissions: ['READ', 'WRITE', 'EXECUTE']
    })
  });
});
```

### Pattern B: Modifying Live Responses (HAR / Passthrough Mutation)
<!-- classification: illustrative -->
```typescript
// Intercept real response and inject edge-case field
await page.route('**/api/v1/reports', async (route) => {
  const response = await route.fetch();
  const json = await response.json();
  json.totalItems = 999999; // Test UI overflow / pagination edge case
  await route.fulfill({ response, json });
});
```

### Pattern C: Simulating Network Failures & Delays
<!-- classification: illustrative -->
```typescript
// Simulate 500 Internal Server Error
await page.route('**/api/v1/checkout', async (route) => {
  await route.fulfill({
    status: 500,
    contentType: 'application/json',
    body: JSON.stringify({ errorCode: 'ERR_PAYMENT_DOWN', message: 'Gateway unreachable' })
  });
});

// Simulate High Latency (Slow 3G)
await page.route('**/api/v1/heavy-list', async (route) => {
  await new Promise(res => setTimeout(res, 3000));
  await route.continue();
});
```

---

### Chaos & Network Degradation Patterns

### Pattern D: Emulating Extreme Latency & Jitter via CDP
<!-- classification: illustrative -->
```typescript
const client = await page.context().newCDPSession(page);
await client.send('Network.emulateNetworkConditions', {
  offline: false,
  latency: 3500, // 3.5s roundtrip latency
  downloadThroughput: ((500 * 1024) / 8), // 500 kbps
  uploadThroughput: ((500 * 1024) / 8),
  connectionType: 'cellular3g',
});

await page.goto('/orders');
// Verify UI displays loading skeleton/spinner and submit button is disabled in-flight
const submitBtn = page.locator('button[type="submit"]');
if (await submitBtn.isVisible()) {
  await expect(submitBtn).toBeDisabled();
}
```

### Pattern E: Simulating Gateway Drops (502/503/504) & Circuit Breaker Recovery
<!-- classification: illustrative -->
```typescript
let attemptCount = 0;
await page.route('**/api/v1/orders/submit', async (route) => {
  attemptCount++;
  if (attemptCount <= 2) {
    await route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ message: 'Upstream gateway overloaded' }),
    });
  } else {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ success: true, orderId: 'ORD_HEALED_99' }),
    });
  }
});
```

### Pattern F: Sudden Offline Disconnection & Reconnection

This illustrative scenario uses a Drafts Page Class and a fixture client with independent connectivity. The server retains the client-generated identifier so retries can be checked against persisted records.

<!-- classification: illustrative -->
```typescript
const draftId = crypto.randomUUID();
const title = 'Offline draft ' + draftId;
await draftPage.open();

try {
  await context.setOffline(true);
  await draftPage.saveLocalDraft({ draftId, title });
  const row = draftPage.rowFor(draftId);
  await expect(row).toHaveCount(1);
  await expect(row).toContainText(title);
  await expect(row).toContainText('Pending sync');
  expect(await draftStore.findByClientId(draftId)).toEqual([]);

  await context.setOffline(false);
  await expect(row).toContainText('Synced');
  await draftPage.reload();
  await expect(draftPage.rowFor(draftId)).toHaveCount(1);
  await expect(draftPage.rowFor(draftId)).toContainText(title);
  await expect.poll(async () => {
    const documents = await draftStore.findByClientId(draftId);
    return documents.map(({ clientDraftId, title }) => ({ clientDraftId, title }));
  }).toEqual([{ clientDraftId: draftId, title }]);
} finally {
  try {
    await context.setOffline(false);
  } finally {
    await draftStore.removeIfPresent(draftId);
  }
}
```

The visible pending row also establishes that the page remained usable offline. For a retry scenario, have the fixture drop the first sync acknowledgment and record the repeated request with the same draft ID before asserting the single persisted record.

---

### Best Practices Checklist
- [ ] Always declare routes **before** calling `page.goto()`.
- [ ] Use regex or glob patterns with caution; avoid intercepting Vite/Webpack bundling scripts.
- [ ] Critical forms must disable submit buttons during in-flight network transit to prevent duplicate requests.
- [ ] HTTP 502/503/504 errors must trigger user-friendly notifications, never raw JSON dumps or blank screens.
- [ ] For teardown, unroute specific patterns or reset context per test.

---

Generate a framework-specific route fixture with `tools/api/network_mock_shield.py` and assert the UI outcome for the chosen response. Before checking in a recorded HAR, sanitize it and run the orphan check with `tools/api/vcr_cassette_guard.py`.

## 4. Verification Points & DoD

1. Mock routes match exact URL patterns, HTTP methods, and status codes.
2. Chaos fault injection (latencies, 500 errors, rate limits) verifies UI graceful degradation.
3. Network route handlers clean up upon test fixture teardown.

---

## 5. Handoff Protocol

- **Deliverables:** Route interception handlers, mock fixture payloads, and network chaos test cases.
- **Next Subagent:** api-engineer / test-runner
- **Output Format:** Playwright `page.route` / HAR mock handlers and deterministic chaos fault-injection stubs.
