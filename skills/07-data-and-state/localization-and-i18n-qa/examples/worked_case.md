# Worked Case: CLDR Locale Formatting & +35% Pseudo-Localization Expansion

> **Tool:** [`tools/contrib/cldr_l10n_verifier.py`](../../../../tools/contrib/cldr_l10n_verifier.py) (`agent-qa cldr`)

---

## 1. Date & Currency Ambiguity Check (`en-US` vs `vi-VN`)

| Canonical Value | Locale | Expected Formatted Output | Failure Guard |
|---|---|---|---|
| `2026-04-03` | `en-US` | `04/03/2026` | Swapping day/month to March 4 fails validation |
| `2026-04-03` | `vi-VN` | `03/04/2026` | Underlying stored ISO value must stay `2026-04-03` |
| `1500000` (VND) | `vi-VN` | `1.500.000 ₫` | Truncated zero or `$` symbol triggers mismatch |

<!-- classification: illustrative -->
```bash
python3 tools/contrib/cldr_l10n_verifier.py \
  --locale vi-VN \
  --verify-date "03/04/2026" \
  --verify-currency "1.500.000 ₫" \
  --json
```

---

## 2. Pseudo-Localization Overflow & Hardcoded UI String Audit

<!-- classification: illustrative -->
```bash
# Verify +35% German/Vietnamese string expansion without truncation or ellipsis clipping
python3 tools/contrib/cldr_l10n_verifier.py --pseudo "Save Checkout" --expand 35 --json

# Detect unextracted hardcoded English literals in templates
python3 tools/contrib/cldr_l10n_verifier.py --scan-html templates/welcome.html.tmpl --json
```

- **RTL (`ar-SA`) & IME Boundary Check:** When switching locale to `ar-SA`, verify `dir="rtl"` container mirror logic AND ensure Vietnamese Telex / Japanese IME composition commits full diacritic words cleanly inside controlled React/Angular inputs.
