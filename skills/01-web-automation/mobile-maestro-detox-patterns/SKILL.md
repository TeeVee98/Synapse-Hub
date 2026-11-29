---
name: mobile-maestro-detox-patterns
description: "Declarative mobile UI test patterns for Maestro flows and Detox gray-box automation on React Native and native mobile apps. Use when authoring declarative mobile flows or fast gray-box mobile tests."
category: test_automation_and_execution
version: "1.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# Mobile Maestro & Detox Testing Patterns

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Use when authoring or executing declarative mobile UI test flows with Maestro (`.yaml`), configuring Detox gray-box automation for React Native applications (`.detoxrc.js`), establishing mobile test synchronization without flakiness, or running fast simulator/emulator smoke tests.
- **Activation Scope:**
  - Native iOS & Android mobile apps.
  - React Native and Flutter mobile applications.
  - Declarative Maestro automation flows (`.maestro/*.yaml`).
  - Detox gray-box E2E suites (`e2e/*.test.ts`).

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT use hardcoded coordinate taps (`tap: { x: 100, y: 200 }`); always target semantic labels, testIDs, or accessibility identifiers.
  - Do NOT use static sleeps in Maestro flows; rely on Maestro automatic element waiting and `extendedWaitUntil`.
  - Do NOT commit mobile app binaries (`.ipa`, `.apk`) to the git repository.
- **Sibling Skill Boundaries:**
  - `mobile-appium-som`: Handles enterprise Appium Screen Object Model (SOM) for iOS/Android.
  - `mobile-maestro-detox-patterns` (this skill): Handles declarative Maestro YAML flows and Detox gray-box testing.

---

## 3. Ordered Execution Workflow

### Shared login scenario

Run both fixtures after a prior authenticated session. Reset app state, verify the login screen before supplying the injected test account, submit, and assert that Product Catalog opens. Choose a separate warm-start scenario when persistence is the behavior under test.

### Phase 1: Maestro Declarative Flow Pattern

Maestro executes declarative YAML test flows with built-in tolerance for animations and network delays. Use clearState for an isolated login fixture.

<!-- classification: illustrative -->
```yaml
# .maestro/login_flow.yaml
appId: com.example.app
---
- launchApp:
    clearState: true

# Assert initial screen state
- assertVisible: "Welcome Back"

# Input credentials using accessible labels or testIDs
- tapOn: "Email Address"
- inputText: "${TEST_EMAIL}"

- tapOn: "Password"
- inputText: "${TEST_PASSWORD}"

- hideKeyboard

- tapOn:
    id: "btn_submit"

# Dynamic smart synchronization
- extendedWaitUntil:
    visible: "Product Catalog"
    timeout: 10000

```

### Phase 2: Detox Gray-Box Automation Pattern

Detox synchronizes with the React Native bridge. Launching a new instance restarts the process while retaining persisted state. Use delete: true to reinstall for the clean login fixture. If the app persists credentials in a platform store that survives reinstall, clear those credentials with a test fixture before checking the login screen.

<!-- classification: illustrative -->
```typescript
// e2e/auth_flow.e2e.ts
import { by, device, element, expect } from 'detox';

describe('Authentication Journey', () => {
  beforeEach(async () => {
    await device.launchApp({ newInstance: true, delete: true });
  });

  it('opens Product Catalog after login', async () => {
    await expect(element(by.id('login_screen'))).toBeVisible();

    await element(by.id('input_email')).typeText(process.env.TEST_EMAIL!);
    await element(by.id('input_password')).typeText(process.env.TEST_PASSWORD! + '\n');

    await element(by.id('btn_submit')).tap();

    await expect(element(by.text('Product Catalog'))).toBeVisible();
  });
});
```

### Phase 3: Mobile Selector Hierarchy

1. **Test ID / Accessibility ID:** `id: "btn_submit"` (React Native `testID`, Android `content-desc`, iOS `accessibilityIdentifier`).
2. **Visible Text / Label:** `tapOn: "Complete Purchase"`.
3. **Regex Pattern:** `tapOn: { text: "Order #\\d+" }`.

---

Use `tools/perf/mobile_resilience_sentinel.py` to review the Android manifest or iOS plist for the tested build. Add a device interruption to the Maestro or Detox flow, resume it, and assert the saved state before continuing.

## 4. Verification Points & DoD

1. **Declarative Syntax:** Maestro YAML flows and Detox specs pass syntax and linter checks.
2. **Accessibility-First:** 100% of selectors target testIDs, accessibility labels, or semantic text.
3. **Zero Static Sleeps:** Flow execution relies entirely on native gray-box synchronization or `extendedWaitUntil`.
4. **Idempotency:** Cold login scenarios reset persisted app state and verify the login screen before entering credentials. A process restart alone exercises warm app state.

---

## 5. Handoff Protocol

- **Deliverables:** Declarative `.maestro/*.yaml` flows, Detox E2E specs, and configuration blueprints.
- **Next Subagent:** Pass to `test-runner` for simulator/emulator execution or `quality-gatekeeper` for acceptance.
- **Output Format:** Clean YAML/TypeScript adhering to mobile automation standards.
