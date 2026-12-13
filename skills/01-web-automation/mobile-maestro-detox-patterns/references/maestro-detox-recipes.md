<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Maestro Subflows & Detox Gray-Box Production Recipes

On-demand reference for [mobile-maestro-detox-patterns](../SKILL.md).

---

## 1. Reusable Maestro Login Subflow (`.maestro/subflows/login_user.yaml`)

<!-- classification: illustrative -->
```yaml
appId: com.example.shop
---
- assertVisible:
    id: "login_screen"
- tapOn:
    id: "input_email"
- inputText: "${TEST_EMAIL}"
- tapOn:
    id: "input_password"
- inputText: "${TEST_PASSWORD}"
- hideKeyboard
- tapOn:
    id: "btn_submit"
- extendedWaitUntil:
    visible:
      id: "product_catalog_list"
    timeout: 12000
```

---

## 2. Detox Screen Object & Bounded Sync Guard (TypeScript)

<!-- classification: illustrative -->
```typescript
import { by, device, element, expect, waitFor } from 'detox';

export class CheckoutScreen {
  private readonly promoInput = element(by.id('input_promo_code'));
  private readonly applyBtn = element(by.id('btn_apply_promo'));
  private readonly totalLabel = element(by.id('checkout_total_value'));

  async applyPromoCode(code: string, expectedTotal: string): Promise<void> {
    await this.promoInput.replaceText(code);
    await this.applyBtn.tap();
    await waitFor(this.totalLabel).toHaveText(expectedTotal).withTimeout(8000);
  }

  async waitDuringLottieAnimation(targetId: string): Promise<void> {
    await device.disableSynchronization();
    try {
      await waitFor(element(by.id(targetId))).toBeVisible().withTimeout(10000);
    } finally {
      await device.enableSynchronization();
    }
  }
}
```

---

## 3. Mobile Device Interruption & Edge-Case Checklist

- [ ] **Permissions Dialogs:** Pre-grant or explicitly test deny -> fallback rationale banner -> re-enable flow (Camera, Location, Notifications).
- [ ] **Offline / Airplane Toggle:** Verify offline banner renders cleanly and queued actions do not duplicate on reconnect.
- [ ] **Soft Keyboard & Small Viewports:** Verify primary submit CTA stays reachable (`hideKeyboard` / `scrollUntilVisible`) on compact screens (iPhone SE / 5.5" Android).
- [ ] **Biometrics Mocking:** Use Detox `device.matchFace()` / `device.unmatchFace()` to test both FaceID success and fallback PIN path.
- [ ] **Deep Link Cold vs Warm:** Open `app://order/123` both when app is killed and when app is backgrounded; verify authentication guard redirects cleanly without losing destination route.
