<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# CLDR, Multi-Currency, RTL & IME Golden Test Matrix

On-demand reference for [localization-and-i18n-qa](../SKILL.md).

---

## 1. Eight-Locale Golden Formatting Vectors

Canonical inputs: Date `2026-04-03`, Decimal `1234567.89`, Currency minor units per ISO-4217.

| Locale | Direction | Short Date (`2026-04-03`) | Number (`1234567.89`) | Currency Example | Decimal Places |
|---|---|---|---|---|---:|
| `en-US` | `ltr` | `4/3/2026` | `1,234,567.89` | `$1,234.56` (USD) | 2 |
| `en-GB` | `ltr` | `03/04/2026` | `1,234,567.89` | `£1,234.56` (GBP) | 2 |
| `vi-VN` | `ltr` | `03/04/2026` | `1.234.567,89` | `1.500.000 ₫` (VND) | 0 |
| `de-DE` | `ltr` | `03.04.2026` | `1.234.567,89` | `1.234,56 €` (EUR) | 2 |
| `fr-FR` | `ltr` | `03/04/2026` | `1 234 567,89` (NNBSP) | `1 234,56 €` (EUR) | 2 |
| `ja-JP` | `ltr` | `2026/04/03` | `1,234,567.89` | `¥12,500` (JPY) | 0 |
| `ar-SA` | `rtl` | `03/04/2026` (Gregorian) | `1,234,567.89` | `1,234.56 ر.س.` (SAR) | 2 |
| `ar-KW` | `rtl` | `03/04/2026` | `1,234,567.890` | `12.500 د.ك.` (KWD) | 3 |

> **Critical Note (`fr-FR`):** Modern CLDR uses Narrow No-Break Space (`U+202F`) as the French grouping separator, NOT ASCII space (`U+0020`). Normalize whitespace explicitly or compare against `Intl.NumberFormat` rather than literal ASCII spaces.

---

## 2. DST & Timezone Boundary Vectors

1. **Spring-Forward Gap (`America/New_York`, `2026-03-08 02:30`):** Does not exist locally; date/time pickers must reject or advance cleanly to `03:30 EDT` without throwing `RangeError` or shifting the calendar day.
2. **Fall-Back Ambiguity (`Europe/Berlin`, `2026-10-25 02:30`):** Occurs twice (CEST `+02:00` and CET `+01:00`); persisted payload must carry explicit UTC offset or `Z` suffix.
3. **Half-Hour & 45-Minute Offsets:** Test `Asia/Kolkata` (`+05:30`) and `Asia/Kathmandu` (`+05:45`) to catch integer-hour timezone truncation bugs.
4. **Midnight Date Rollover:** `2026-04-03T23:30:00Z` renders as `2026-04-04` in `Asia/Ho_Chi_Minh` (`+07:00`) and `2026-04-03` in `America/Los_Angeles` (`-07:00`). Pure birthdates/invoice dates must be stored as calendar `YYYY-MM-DD` (no timezone shift).

---

## 3. RTL & BiDi Layout Inspection Checklist

- [ ] `<html lang="ar" dir="rtl">` dynamically applied on locale switch without full reload corruption.
- [ ] CSS uses logical properties (`margin-inline-start`, `padding-inline-end`, `inset-inline-start`, `text-align: start`) instead of physical `left`/`right`.
- [ ] Directional icons (back arrows, chevrons, stepper progress) mirror cleanly; non-directional icons (checkmarks, media play, clocks) remain unmirrored.
- [ ] Embedded LTR tokens (emails, SKUs, phone numbers, URLs, order IDs) wrapped in `<bdi>` or `dir="ltr"` to prevent reversed punctuation.
- [ ] Keyboard `ArrowRight` / `ArrowLeft` behavior matches visual direction in carousels, tabs, and sliders.

---

## 4. IME Composition & Unicode Normalization Cases

1. **Vietnamese Telex / VNI Composition:** Typing multi-key diacritics inside controlled search inputs must not trigger premature debounced API calls or clear partial characters before `compositionend`.
2. **NFC vs NFD Equivalence:** Searching for a customer stored in NFC using an NFD-encoded query string must return the identical record (normalize inputs to `NFC` at API boundary).
3. **Zero-Width & Surrogate Pair Boundaries:** Max-length character counters must count Unicode grapheme clusters (or document UTF-16 code units vs UTF-8 bytes explicitly) so emoji and accented characters do not cause DB `VARCHAR` truncation errors (`SQLSTATE 22001`).

---

## 5. Locale Fallback Chain Test Cases

| Requested `Accept-Language` | Expected Resolved Locale | Must NOT Happen |
|---|---|---|
| `fr-CA,fr;q=0.9,en;q=0.8` | `fr` (if `fr-CA` absent) | Dropping straight to `en` when base `fr` exists |
| `zh-Hant-TW` | `zh-TW` or `zh-Hant` | Falling back to Simplified `zh-CN` silently if Traditional exists |
| `xx-YY` (unsupported) | Default locale (`en-US`) | HTTP `500`, blank labels, or raw key `checkout.submit_btn` |
| Empty header `""` | Default locale (`en-US`) | Unhandled `NullPointerException` / `TypeError` |
