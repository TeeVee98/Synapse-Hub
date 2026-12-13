<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Payment Concurrency, Webhook Replay & ISO 8583 Test Playbook

On-demand reference for [concurrency-and-payment-interop-qa](../SKILL.md).

---

## 1. Idempotency State Machine Test Matrix

| Case | Key State | Payload Hash | Expected HTTP | Ledger Side Effect |
|---|---|---|---|---|
| `IDEM-01` | New key | Fresh | `201 Created` | Exactly 1 debit committed |
| `IDEM-02` | Completed key | Identical | `200 OK` (cached response + `Idempotency-Replayed: true`) | `0` new debits |
| `IDEM-03` | In-flight concurrent key | Identical | `409 Conflict` + `Retry-After` (or wait & return cached `200`) | `0` duplicate debits |
| `IDEM-04` | Completed key | Modified `amount` | `422 Unprocessable Entity` (`IDEMPOTENCY_PAYLOAD_MISMATCH`) | `0` debits |
| `IDEM-05` | Missing key on mutating payment route | Valid | `400 Bad Request` (`IDEMPOTENCY_KEY_REQUIRED`) | `0` debits |

---

## 2. Webhook Security & Ordering Test Cases

1. **Valid Signed Delivery:** Header `X-Signature: t=<unix>,v1=<hmac_sha256>` within `±300s` -> `200 OK`, event recorded in `processed_webhook_events(event_id UNIQUE)`.
2. **Timestamp Skew Replay (`t = now - 600s`):** Even with valid HMAC -> `401 Unauthorized` (`WEBHOOK_TIMESTAMP_EXPIRED`).
3. **Tampered Body / Signature:** Single byte changed in JSON amount -> `401 Unauthorized` (verified via `hmac.compare_digest`).
4. **Duplicate Delivery (`event_id` already processed):** Returns `200 OK` idempotently without re-crediting balance or re-sending receipt emails.
5. **Out-of-Order Events (`payment.settled` arrives before `payment.authorized`):** State machine refuses backward downgrade when `payment.authorized` arrives late.

---

## 3. ISO 8583 MTI & Response Code Reference Matrix

| MTI | Meaning | Critical QA Scenario |
|---|---|---|
| `0100` / `0110` | Authorization Request / Response | Verify hold amount matches minor units, expiry window, and approval code |
| `0200` / `0210` | Financial Transaction Request / Response | Verify immediate settlement debit & STAN (`DE11`) uniqueness |
| `0400` / `0410` | Reversal Request / Response | Triggered automatically on acquirer timeout; must release hold without orphan debit |
| `0420` / `0430` | Reversal Advice (Store-and-Forward) | Verify repeated advice delivery is strictly idempotent |

### Common ISO 8583 Field 39 (`DE39`) Response Codes to Cover
- `00`: Approved / completed successfully
- `05`: Do not honor (generic issuer decline — do not auto-retry blindly)
- `51`: Insufficient funds (hard decline — verify zero balance change)
- `54`: Expired card (hard decline)
- `91`: Issuer or switch inoperative (transient — test timeout + `0400` auto-reversal)
- `96`: System malfunction (transient — verify clean error mapping & zero secret leak)

---

## 4. Double-Entry Ledger Reconciliation Invariant

After every test suite run, verify:
```sql
SELECT currency, SUM(debit_minor) - SUM(credit_minor) AS net_drift
FROM ledger_entries
WHERE batch_id = :test_batch_id
GROUP BY currency;
-- Expected: net_drift == 0 for every currency
```
