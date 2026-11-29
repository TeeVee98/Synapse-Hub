# Worked Case: Idempotency Contention & ISO 8583 Interop Verification

> **Scenario:** Preventing double-charge during a 504 gateway retry storm while verifying ISO 8583 authorization -> timeout -> auto-reversal invariants.

---

## 1. Concurrent Idempotency & Payload-Mismatch Test Matrix

| Case ID | Request Input | Expected Status | Post-Condition Invariant |
|---|---|---|---|
| `CONC-01` | 2 concurrent `POST /payments` with identical `Idempotency-Key: k-100`, `amount: 500000` | `200` (or `201` + `200` cached replay) | Exact 1 debit of `500000` in ledger (`count(tx) == 1`) |
| `CONC-02` | Reuse `Idempotency-Key: k-100` with altered `amount: 900000` | `409` or `422` (`IDEMPOTENCY_CONFLICT`) | Ledger untouched (`debit == 500000`) |
| `CONC-03` | 5 parallel withdrawals of `100` from balance `100` without lock reuse | `1x 200`, `4x 409` | Final balance `== 0` (never `< 0`) |
| `CONC-04` | Expired webhook `X-Signature-Timestamp` (> 300s) | `401` (`REPLAY_REJECTED`) | Order state unchanged |

---

## 2. Deterministic Payment Gateway Simulator Execution

<!-- classification: illustrative -->
```bash
python3 tools/contrib/payment_interop_simulator.py --sample
```

Verify output confirms authorization (`0100`/`0110`), reversal on timeout (`0400`/`0410`), and reconciliation parity before promoting payment changes.
