---
name: localization-and-i18n-qa
description: "Check date, currency, layout expansion and locale fallback. Use when verifying internationalized UI and locale-dependent formatting."
category: verification_and_resilience
version: "1.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# Verify locale-specific presentation

Synapse Hub was created by **Thế Vị (@TeeVee98)** under the MIT License.

## 1. Trigger & Activation

The same stored value must render correctly across supported locales or writing directions.

## 2. Non-Goals & Boundary Constraints

Synthetic data creation owns fixture identities and cleanup. Keep semantic fixture values stable across locales so formatting failures are attributable.

## 3. Ordered Execution Workflow

1. Specify locale, time zone (including DST transitions), currency decimal precision, and canonical stored value separately (`2026-04-03` ISO vs locale display).
2. Run `tools/contrib/cldr_l10n_verifier.py` (`agent-qa cldr`) against target CLDR locales (`en-US`, `vi-VN`, `de-DE`, `fr-FR`, `ja-JP`, `ar-SA`) to validate dates, currency formatting, `+35%` pseudo-localization expansion, and hardcoded UI literals.
3. Verify RTL mirroring (`dir="rtl"` for `ar-SA` / `he-IL`), Vietnamese Telex / CJK IME composition stability in controlled inputs, and preservation of accessible ARIA labels when switching locales.

<!-- classification: illustrative -->
```bash
# 1. Validate CLDR date & currency formatting for vi-VN
python3 tools/contrib/cldr_l10n_verifier.py \
  --locale vi-VN \
  --verify-date "03/04/2026" \
  --verify-currency "1.500.000 ₫" \
  --json

# 2. Generate +35% expanded pseudo-localization string & scan HTML for hardcoded strings
python3 tools/contrib/cldr_l10n_verifier.py --pseudo "Save Checkout" --expand 35 --json
python3 tools/contrib/cldr_l10n_verifier.py --scan-html templates/welcome.html.tmpl --json
```

See the [worked case](examples/worked_case.md).

## 4. Verification Points & DoD

1. Every failure records locale, canonical input, expected display, and observed display.
2. Locale toggles preserve underlying ISO dates and decimal amounts without rounding or string corruption.

## 5. Handoff Protocol

- **Deliverables:** CLDR validation report, pseudo-localization overflow audit, and affected i18n keys.
- **Next Subagent:** test-designer
- **Output Format:** Structured CLDR JSON telemetry and locale-comparison test matrix.
