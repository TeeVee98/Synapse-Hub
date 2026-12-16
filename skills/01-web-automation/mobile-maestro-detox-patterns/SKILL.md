---
name: mobile-maestro-detox-patterns
description: "Declarative mobile UI test patterns for Maestro flows and Detox gray-box automation on React Native and native mobile apps. Use when authoring declarative mobile flows or fast gray-box mobile tests."
category: test_automation_and_execution
version: "1.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "Maestro / Detox Mobile E2E (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 90
upstream_refs:
  - "https://maestro.mobile.dev/"
  - "https://mas.owasp.org/MASTG/"
---
# Mobile Maestro & Detox Testing Patterns (Declarative YAML & React Native Gray-Box E2E)

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Activate when authoring or refactoring declarative mobile UI flows in Maestro (`.maestro/*.yaml`), building React Native gray-box suites in Detox (`e2e/*.e2e.ts`), eliminating mobile synchronization flakiness, or testing deep links, OS permissions, and app lifecycle interruptions on iOS Simulators and Android Emulators.
- **Activation Scope:** Domain workflows for `01-web-automation` covering native iOS/Android, React Native, and Flutter mobile E2E testing.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT use raw screen coordinate taps (`point: "50%,80%"` or `{ x: 100, y: 200 }`) when semantic `testID` or accessibility labels exist.
  - Do NOT insert static sleeps; rely on Maestro's built-in hierarchy polling (`extendedWaitUntil`) or Detox's native gray-box idle synchronization.
  - Do NOT commit compiled mobile binaries (`.apk`, `.aab`, `.ipa`) or plaintext test account credentials to git (`AGENTS.md` Invariant 5).
- **Sibling Skill Boundaries:** `mobile-appium-som` owns cross-platform enterprise Appium Screen Object Model (UIAutomator2/XCUITest) suites; `mobile-maestro-detox-patterns` owns lightweight declarative Maestro YAML flows and fast Detox gray-box suites.

---

## 3. Ordered Execution Workflow

### Framework Selection Matrix (Maestro vs Detox vs Appium SOM)

| Criteria | Maestro (Declarative YAML) | Detox (Gray-Box Jest/TS) | Appium SOM (WebDriver) |
|---|---|---|---|
| **Best Fit** | Rapid cross-platform smoke & user journeys (iOS/Android/Flutter/RN) | High-speed React Native E2E with deep native idle synchronization | Enterprise multi-app/hybrid suites with complex device farm matrices |
| **Flake Resistance** | High (automatic view hierarchy settle + `extendedWaitUntil`) | Very High (hooks JS bridge, network, timers, animations) | Moderate (depends on explicit Appium waits) |
| **State Reset (`Cold` vs `Warm`)** | `launchApp: { clearState: true }` (cold) vs `clearState: false` (warm) | `device.launchApp({ newInstance: true, delete: true })` (cold) | `noReset: false` capability |
| **Deep Links & Permissions** | `openLink` + `permissions: { all: allow }` | `device.launchApp({ url, permissions: { notifications: 'YES' } })` | Driver-specific `mobile:` commands |

### Selector Stability Ladder (Strict Priority)
1. **Tier 1 (`testID` / Accessibility ID):** `id: "btn_submit"` (React Native `testID`, Android `content-desc`, iOS `accessibilityIdentifier`).
2. **Tier 2 (Semantic Label / Visible Text):** `tapOn: "Complete Purchase"` (avoid fragile dynamic strings with prices/dates).
3. **Tier 3 (Anchored Regex / Relative):** `tapOn: { text: "Order #\\d+" }` scoped to a parent container only when Tier 1–2 are unavailable.

### Step-by-Step Execution

1. **Enforce Cold-Start vs Warm-Start Isolation:** Cold login tests MUST clear persisted state (`clearState: true` in Maestro / `delete: true` in Detox) and assert the login screen is visible before injecting `${TEST_EMAIL}` / `${TEST_PASSWORD}`. Separate warm-start persistence tests explicitly.
2. **Compose Reusable Subflows / Screen Objects:** Keep login, onboarding, and checkout modular (`.maestro/subflows/login.yaml` via `runFlow` or Detox Screen Object classes) — zero copy-pasted login steps across specs.
3. **Handle Sync Edge Cases & Device Interruptions:** For Detox infinite animations or persistent WebSockets, bound `device.disableSynchronization()` tightly around the specific action and re-enable immediately in `finally`. Exercise at least one background/foreground resume or network toggle interruption asserting saved form state survives.
4. **Audit Manifest / Plist Resilience & Run Headless CI:** Check Android manifest / iOS plist permissions and backup flags via `tools/perf/mobile_resilience_sentinel.py` (Hub mode) or native Gradle/Xcode/Maestro CI commands (Client mode).

### Practical Maestro YAML & Detox TypeScript Recipes

<!-- classification: illustrative -->
```yaml
# .maestro/checkout_e2e.yaml — Cold start + reusable subflow + deep link + smart wait
appId: com.example.shop
---
- launchApp:
    clearState: true
    permissions:
      notifications: allow
- runFlow: subflows/login_user.yaml
- openLink: "shopapp://cart/checkout?promo=WELCOME"
- extendedWaitUntil:
    visible:
      id: "checkout_summary_card"
    timeout: 10000
- tapOn:
    id: "btn_confirm_order"
- assertVisible:
    id: "order_confirmation_badge"
```

<!-- classification: illustrative -->
```typescript
// e2e/auth_and_resume.e2e.ts — Detox gray-box isolation + background resume resilience
import { by, device, element, expect } from 'detox';

describe('Mobile Authentication & Lifecycle Resume', () => {
  beforeEach(async () => {
    await device.launchApp({ newInstance: true, delete: true, permissions: { notifications: 'YES' } });
  });

  it('logs in cleanly and preserves catalog state across app backgrounding', async () => {
    await expect(element(by.id('login_screen'))).toBeVisible();
    await element(by.id('input_email')).typeText(process.env.TEST_EMAIL!);
    await element(by.id('input_password')).typeText(process.env.TEST_PASSWORD! + '\n');
    await element(by.id('btn_submit')).tap();

    await expect(element(by.id('product_catalog_list'))).toBeVisible();
    await device.sendToHome();
    await device.launchApp({ newInstance: false });
    await expect(element(by.id('product_catalog_list'))).toBeVisible();
  });
});
```

<!-- classification: illustrative -->
```bash
# Client-Project Mode (SYNAPSE_MODE=client) — Native Mobile Runners + Global CLI:
maestro test .maestro/checkout_e2e.yaml --format junit --output reports/maestro-junit.xml
npx detox test --configuration ios.sim.release --artifacts-location reports/detox
agent-qa verify --json

# Hub-Internal Mode (SYNAPSE_MODE=hub) — OWASP MASVS v2.1 & Mobile Performance SLA Gate:
python3 tools/perf/mobile_resilience_sentinel.py --audit-manifest AndroidManifest.xml \
  --audit-network-config network_security_config.xml --audit-plist Info.plist \
  --audit-perf-report gfxinfo.txt --gate --json
```

### Anti-Patterns to Reject Immediately
- **Leaving Detox Synchronization Disabled Globally:** Masks genuine async race conditions and reintroduces flake.
- **Assuming `newInstance: true` Clears Keychain/SharedPreferences:** Always pass `delete: true` (or clear keychain via test hook) for cold-start login tests.
- **Unbounded Scroll Loops:** Always bound `scrollUntilVisible` with `maxAttempts` / `timeout`.

See [examples/sample_flow.yaml](examples/sample_flow.yaml) and the full [Maestro subflow & Detox Screen Object recipes](references/maestro-detox-recipes.md).

---

### 2026 Mobile Security Alignment (OWASP MASTG v2.0.0)
- Cross-check Maestro and Detox authentication/deep-link flows against the refactored **OWASP MASTG v2.0.0** mobile test cases to catch insecure token persistence and deep-link spoofing early.

## 4. Verification Points & DoD

1. Maestro `.yaml` flows and Detox `.e2e.ts` specs pass syntax, linter, and headless simulator/emulator execution with JUnit artifacts.
2. 100% of locators use Tier 1–2 accessibility/testID selectors with zero hardcoded coordinates or static sleeps.
3. Cold-start login flows clear persisted state and verify the login screen before entering credentials; lifecycle resume tests preserve active state.

---

## 5. Handoff Protocol

- **Deliverables:** Declarative `.maestro/*.yaml` flows, Detox E2E specs, JUnit XML run logs, and manifest/plist resilience findings.
- **Next Subagent:** `test-runner` / `quality-gatekeeper`
- **Output Format:** Clean YAML/TypeScript suites with CI execution commands and failure screenshots/recordings.
