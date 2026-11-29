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

1. Specify locale, time zone, currency and the canonical input separately. Choose an ambiguous date and a value with a fractional component.
2. Use `tools/contrib/cldr_l10n_verifier.py` with an explicit locale to check dates and currency. Use its pseudo-localization output to exercise longer labels.
3. Compare the rendered value and the stored value after editing. Inspect directionality, clipped labels and the fallback for a missing translation.

See the [worked case](examples/worked_case.md).

## 4. Verification Points & DoD

Keep the locale, canonical value, expected display and observed display with each failure. Confirm a locale switch preserves the underlying amount or instant.

## 5. Handoff Protocol

Provide the formatter evidence and affected translation keys to the test designer.
