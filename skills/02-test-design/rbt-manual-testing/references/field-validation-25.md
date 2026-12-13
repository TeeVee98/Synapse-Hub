<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# RBT Manual Testing — Progressive-Disclosure Reference (25-Field, Concurrency, Table & Zero-Review Engine)

This reference holds detailed matrices extracted from [SKILL.md](../SKILL.md) to keep the core skill under the 3,200-token context budget.

---

## 1. Conditional Concurrency & Race Condition Matrix

> **Activation Rule:** AUTO-ENABLE only for financial transactions/balances, limited inventory/bookings/vouchers, multi-step state approvals, shared multi-user edits, or async webhooks/retries. AUTO-SKIP for read-only views or single-user non-transactional forms.

1. **Double-Submit / Rapid Click:** Trigger submit/pay/create twice within <300ms -> verify only 1 record/charge is created and button disables or backend rejects duplicate.
2. **Resource Contention (Last-Item / Overselling):** Two concurrent sessions claim the last available stock/slot/voucher simultaneously -> verify 1 succeeds and 1 receives `409 Conflict` with zero negative balance/stock.
3. **Stale State / Optimistic Locking:** User A saves before User B saves stale data -> verify version/ETag check blocks silent overwrite.
4. **Retry & Idempotency:** Retry after post-commit timeout with identical `Idempotency-Key` -> verify original result returned without duplicate records.

---

## 2. Conditional ISTQB & ISO/IEC/IEEE 29119 Advanced Techniques

| Technique | Auto-Activation Rule | Mandatory Generation Rule |
| :--- | :--- | :--- |
| **Decision Table** | Business logic has >= 2 combined conditions governing outputs (pricing, discounts, RBAC). | Enumerate condition state matrix covering valid combinations, conflicts, and precedence. |
| **State Transition** | Entities with explicit finite lifecycle (`Draft -> Pending -> Approved -> Cancelled`). | Cover valid sequential transitions and blocked illegal leapfrog/backward transitions. |
| **Pairwise / All-Pairs** | Screens/APIs with >= 3 independent combinatorial fields (OS x Browser x Payment x Currency). | Apply orthogonal pairwise reduction covering 100% of two-way interactions. |

---

## 3. Conditional Data Integrity Checklist

1. **Atomicity & Rollback:** Mid-transaction failure rolls back completely with zero orphaned rows or balance drift.
2. **3-Tier Consistency (UI <-> API <-> DB):** Reload UI, query GET API, and verify DB across UTF-8 diacritics, currency rounding, and timezone formatting.
3. **Referential Integrity / Soft Delete:** Deleting/archiving parent records preserves historical child records cleanly.
4. **Partial Update Safety & Audit Trail:** Single-field `PATCH` leaves unrelated fields intact, preserves `created_at`, and updates `updated_at`.

---

## 4. Field-Level Validation Summary (25 Enterprise Field Types)

1. Text (Name, Title) • 2. Email • 3. Phone • 4. Password • 5. Number • 6. Date • 7. Date Range • 8. Dropdown • 9. Multi-Select • 10. Checkbox/Radio • 11. Textarea • 12. File Upload • 13. OTP/MFA • 14. Range Slider • 15. Rich Text Editor • 16. Geo Location & Address Autocomplete • 17. Digital Signature Pad • 18. Biometric / WebAuthn • 19. Camera / Barcode / QR Scanner • 20. Currency & FX • 21. Credit Card / IBAN / Masked Input • 22. Async Autocomplete • 23. Cron Expression & Recurring Schedule • 24. JSON / Code / Formula Editor • 25. Inline Editable Data Grid.

- On-demand micro-slice (<= 8 fields): `agent-qa checklist --fields <field1,field2,...> --invariants <inv1,inv2,...>` (append `--invariants payment-ui-latency` for checkout/payment flows).
- Full 25-field equivalence partitions & security attack strings: [field_validation_checklist.md](field_validation_checklist.md).

---

## 5. Standard Table Output Specification (12/13-Column ISO 29119-3)

Legacy 12-column intake places `@REQ-<id>` in `Tags`; explicit 13-column layout inserts `REQ ID` after `TC ID`.

<!-- classification: illustrative -->
```markdown
| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| CRM_CUST_TC_001 | REQ-101 | Customer | High | Verify create customer with valid data | 1. Admin logged in<br>2. On Customer page | 1. Click "New Customer"<br>2. Fill mandatory fields<br>3. Click "Save" | 1. Success alert shown<br>2. Record visible in table | High | Company="AutoCorp", Phone="+123456789" | Yes | UI | @Smoke |
```

- Multi-line steps/expected results use `<br>` inside table cells.
- `Risk Level`: `High`, `Medium`, `Low`. `Priority`: `Critical` (`P0`), `High` (`P1`), `Medium` (`P2`), `Low` (`P3`).

---

## 6. Styled Excel Export & Zero-Review Trust Engine CLI

<!-- classification: illustrative -->
```bash
# Client-Project Mode (default) / Global CLI:
agent-qa export-excel path/to/test_cases.md -o output.xlsx --sheet-name "Regression Suite"
agent-qa tmmi --gate-level 3

# Hub-Internal Mode (Synapse-Hub source repo only):
python3 tools/api/spec_reconciler.py path/to/story.md path/to/swagger.json -o test_cases.md
python3 tools/lint/manual_tc_linter.py path/to/test_cases.md
```

To generate a Playwright sanity spec from local HTML, use the Auto-Sanity engine in a full Synapse Hub source checkout. The npm distribution excludes this optional generator, even when all skills are installed.

- **Triple-Filter Linter Gate:** Completeness Guard (no speculative oracles), Semantic Deduplication (> 85% similarity), and Golden Ratio (40% Happy / 40% Negative / 20% Security & Resilience).
- **Styled Excel Output:** Navy Blue header (`#1F4E78`), frozen header pane (`A2`), enabled `AutoFilter`, color-coded Risk/Priority badges, and wrapped columns.
