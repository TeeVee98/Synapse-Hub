---
name: localization-and-i18n-qa
description: "Check date, currency, layout expansion and locale fallback. Use when verifying internationalized UI and locale-dependent formatting."
category: verification_and_resilience
version: "1.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "Unicode CLDR / Deterministic Test Data Hygiene (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 120
upstream_refs:
  - "https://cldr.unicode.org/"
---
# Localization & Internationalization QA (CLDR, RTL, IME & Fallback Verification)

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Activate whenever a stored canonical value (UTC timestamp, minor-unit currency amount, pluralized count, or localized copy key) must render accurately across multiple locales, scripts, calendars, or writing directions (`LTR` and `RTL`).
- **Activation Scope:** Domain workflows for `07-data-and-state` covering CLDR formatting, currency precision, layout expansion, BiDi/RTL mirroring, IME input composition, and locale fallback resilience.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT generate random synthetic entity IDs here (`synthetic-test-data-generator` owns fixture identity and teardown). Keep semantic fixture values deterministic across locales so any rendering diff is unambiguously an i18n defect.
  - Do NOT compare locale-formatted strings against hardcoded `en-US` regexes; always assert against CLDR or `Intl.*` oracle outputs derived from the canonical value.
  - Do NOT allow UI locale toggles to mutate stored ISO-8601 dates, UTC offsets, or minor-unit integer balances.
- **Sibling Skill Boundaries:** `wcag-audit-patterns` owns contrast and screen-reader semantics; `visual-regression-sentinel` owns pixel-diff masking; `localization-and-i18n-qa` owns locale correctness, BiDi layout integrity, and translation fallback contracts.

---

## 3. Ordered Execution Workflow

### 7-Dimension Enterprise i18n/l10n Audit Matrix

| Dimension | Canonical Input Contract | High-Risk Failure Modes | Deterministic Oracle / Check |
|---|---|---|---|
| **1. Dates, Times & DST** | ISO-8601 UTC (`2026-04-03T01:30:00Z`) | Day/month swap (`03/04` vs `04/03`), nonexistent DST spring-forward hour, ambiguous fall-back hour | Compare rendered string against `Intl.DateTimeFormat(locale, opts)` or `cldr_l10n_verifier.py` |
| **2. Multi-Currency & Rounding** | Integer minor units (`1500000` VND, `1999` USD, `1250` KWD) | Wrong decimal places (`0` for `VND`/`JPY`, `2` for `USD`/`EUR`, `3` for `KWD`), decimal vs thousand separator swap (`.` vs `,`), symbol placement | Assert `Intl.NumberFormat(locale, { style: 'currency', currency })` and zero drift on round-trip save |
| **3. ICU Pluralization & Gender** | Integer count (`0`, `1`, `2`, `5`, `21`) | English-only singular/plural assumptions breaking Slavic (`few`/`many`) or Arabic (6 plural forms) | Verify ICU `MessageFormat` categories (`zero`, `one`, `two`, `few`, `many`, `other`) |
| **4. Pseudo-Localization & Expansion** | English source strings expanded `+35%` to `+40%` | Truncated CTA buttons, clipped table headers, overlapping flex items (German/Finnish expansion), untranslated hardcoded literals | Run `--pseudo --expand 35` and assert `scrollWidth <= clientWidth` on interactive containers |
| **5. RTL & BiDi Mirroring** | `dir="rtl"` (`ar-SA`, `he-IL`) + mixed LTR numbers/URLs | Unmirrored directional icons, broken `margin-left` instead of logical `margin-inline-start`, reversed phone numbers/IBANs | Assert `document.documentElement.dir === 'rtl'`, logical spacing, and isolated `<bdi>` tokens |
| **6. IME & Unicode Normalization** | Vietnamese Telex/VNI, Japanese/Chinese IME, NFC vs NFD | Controlled React/Angular inputs dropping characters during `compositionstart..compositionend`, duplicate DB search misses on NFD vs NFC | Dispatch composition events and assert canonical NFC equality in API payload + DB |
| **7. Fallback Chain & Missing Keys** | Regional locale (`fr-CA`, `pt-BR`, `es-MX`) | Raw i18n keys (`checkout.btn.submit`) leaking into UI, blank buttons, crash on unsupported `Accept-Language` | Verify deterministic fallback (`fr-CA -> fr -> en`) with zero raw key prefixes or `undefined` |

### Step-by-Step Execution

1. **Lock Canonical Fixtures:** Separate canonical storage values (`ISO-8601`, integer minor units, BCP-47 locale tags) from display expectations using the 8-locale golden vectors in [references/cldr-i18n-test-matrix.md](references/cldr-i18n-test-matrix.md).
2. **Verify CLDR Formatting & Hardcoded Strings:** Run `agent-qa cldr` (Client-Mode) or `tools/contrib/cldr_l10n_verifier.py` (Hub-Mode) across target locales (`en-US`, `vi-VN`, `de-DE`, `fr-FR`, `ja-JP`, `ar-SA`).
3. **Run Browser Locale, Overflow & RTL Matrix:** Launch parameterized Playwright/Pytest browser contexts (`locale`, `timezoneId`, `extraHTTPHeaders: { 'Accept-Language': ... }`) asserting zero horizontal overflow (`scrollWidth <= clientWidth`), proper `dir="rtl"`, and preserved `aria-label` attributes.
4. **Verify Round-Trip Persistence:** Toggle locale from `en-US` -> `de-DE` -> `vi-VN` -> `ar-SA` on an edit form, submit without editing numeric/date values, and confirm stored API/DB canonical values remain bit-for-bit identical.

### Practical CLI & Playwright Verification Recipes

<!-- classification: illustrative -->
```bash
# Client-Project Mode (SYNAPSE_MODE=client) — Global CLI:
agent-qa cldr --locale vi-VN --verify-date "03/04/2026" --verify-currency "1.500.000 ₫" --json
agent-qa cldr --pseudo "Save Checkout" --expand 35 --json

# Hub-Internal Mode (SYNAPSE_MODE=hub) — Canonical Script:
python3 tools/contrib/cldr_l10n_verifier.py --locale de-DE --verify-date "03.04.2026" --verify-currency "1.234,56 €" --json
python3 tools/contrib/cldr_l10n_verifier.py --scan-html templates/welcome.html.tmpl --json
```

<!-- classification: illustrative -->
```typescript
import { test, expect } from '@playwright/test';

const LOCALES = [
  { locale: 'vi-VN', tz: 'Asia/Ho_Chi_Minh', dir: 'ltr', expectedTotal: '1.500.000' },
  { locale: 'de-DE', tz: 'Europe/Berlin', dir: 'ltr', expectedTotal: '1.500.000' },
  { locale: 'ar-SA', tz: 'Asia/Riyadh', dir: 'rtl', expectedTotal: '1,500,000' },
];

for (const cfg of LOCALES) {
  test.describe(`i18n checkout [${cfg.locale}]`, () => {
    test.use({ locale: cfg.locale, timezoneId: cfg.tz });

    test('renders locale currency, directionality, and zero overflow', async ({ page }) => {
      await page.goto('/checkout?amountMinor=1500000');
      await expect(page.locator('html')).toHaveAttribute('dir', cfg.dir);
      await expect(page.getByTestId('order-total')).toContainText(cfg.expectedTotal);
      const overflowPx = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflowPx).toBeLessThanOrEqual(0);
    });
  });
}
```

### Anti-Patterns to Reject Immediately
- **Hardcoded Date Split (`str.split('/')`):** Fails on `de-DE` (`03.04.2026`) and `ja-JP` (`2026/04/03`).
- **Floating-Point Currency Math (`0.1 + 0.2`):** Causes off-by-one rounding discrepancies across locales; always test integer minor units.
- **Ignoring BiDi Isolation:** Concatenating RTL labels with LTR invoice codes without `<bdi>` scrambles punctuation order.

See the [worked case](examples/worked_case.md) and the full [8-locale CLDR & RTL test matrix](references/cldr-i18n-test-matrix.md).

---

## 4. Verification Points & DoD

1. Every failure logs `(locale, timezone, canonical_input, expected_display, observed_display)` so engineering can reproduce without guessing.
2. Locale toggles preserve canonical ISO-8601 timestamps and minor-unit monetary values across UI -> API -> DB round trips with zero rounding drift.
3. Pseudo-localization (`+35%` expansion) and RTL checks confirm zero clipped interactive labels (`scrollWidth <= clientWidth`) and zero leaked raw translation keys.
4. Both Client-Project Mode (`agent-qa cldr` / Playwright `test.use`) and Hub-Internal Mode (`cldr_l10n_verifier.py`) pass with exit code `0`.

---

## 5. Handoff Protocol

- **Deliverables:** CLDR validation JSON report, pseudo-localization overflow audit, RTL/IME defect ledger, and missing i18n key inventory.
- **Next Subagent:** `test-designer`
- **Output Format:** Structured CLDR JSON telemetry and multi-locale comparison test matrix.
