---
name: concurrency-and-payment-interop-qa
description: "Verify idempotency keys, webhook replay defense, double-submit race conditions, and payment ISO 8583 gateway interoperability. Use when testing financial concurrency or payment retries."
category: verification_and_resilience
version: "2.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# Concurrency, Idempotency & Payment Interop QA

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Verify idempotency-key enforcement, parallel double-submit mutex guarantees, webhook replay/out-of-order defense, and ISO 8583 / financial payment gateway state transitions.
- **Activation Scope:** Domain workflows for `03-api-and-contracts` covering high-integrity transactional concurrency and payment settlement interoperability.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT fire high-volume load tests at production or third-party payment processors; run against local/staging sandboxes or deterministic simulators (`tools/contrib/payment_interop_simulator.py`).
  - Do NOT treat sequential single-threaded API calls as concurrency verification; concurrent race tests MUST dispatch parallel asynchronous workers (`asyncio.gather`, `ThreadPoolExecutor`, or `Promise.all`).
  - Do NOT log unmasked PANs, CVVs, or live secret keys in test artifacts (`AGENTS.md` Invariant 5).
- **Sibling Skill Boundaries:**
  - `api-spec-to-e2e-matrix` generates OpenAPI endpoint positive/negative/boundary test matrices.
  - `backend-load-and-stress-patterns` measures sustained RPS and p95 latency SLAs under k6/JMeter.
  - `concurrency-and-payment-interop-qa` verifies atomic correctness under race contention, idempotent retries, HMAC webhook signatures, and ISO 8583 financial state machines.

---

## 3. Ordered Execution Workflow

1. **Idempotency-Key & Replay Contract Verification:**
   - Submit identical payment/mutation payloads twice concurrently with the same `Idempotency-Key` (`Promise.all` / `ThreadPoolExecutor`); assert at most ONE ledger debit occurs and both callers receive a consistent outcome (`200` cached replay or deterministic `409` conflict without duplicate charge).
   - Replay with the **same key + mutated amount**; assert strict rejection (`422` / `409`) preventing idempotency key hijacking.
2. **Double-Submit Race & Stock/Balance Contention:**
   - Race `N` simultaneous requests targeting a single remaining inventory unit or wallet balance; verify **exactly 1 succeeds (`200`/`201`)** and **`N-1` fail closed (`409 Conflict` / insufficient funds)** while post-condition balance equals exact expected remainder (`>= 0`).
3. **Webhook Signature, Replay Window & Out-of-Order Events:**
   - Reject expired timestamps, invalid HMAC signatures, and duplicate `event_id` deliveries; verify out-of-order `settled` before `authorized` transitions preserve monotonic payment state.
4. **Payment Interoperability Simulator Check (`tools/contrib/payment_interop_simulator.py`):**
   - Execute ISO 8583 message encoding/reversal/timeout settlement checks deterministically via `--sample`.

<!-- classification: illustrative -->
```bash
# Run self-verifying ISO 8583 & financial gateway interoperability matrix
python3 tools/contrib/payment_interop_simulator.py --sample
```

<!-- classification: illustrative -->
```python
# Parallel double-submit race assertion (illustrative)
from concurrent.futures import ThreadPoolExecutor

with ThreadPoolExecutor(max_workers=2) as pool:
    statuses = list(pool.map(lambda _: submit_order(sku="SKU-1", idempotency_key="unique-1"), range(2)))
assert statuses.count(200) == 1 or len(set(statuses)) == 1
assert post_debit_balance("ACC-1") >= 0
```

See the [worked case](examples/worked_case.md) for a complete ISO 8583 reversal and idempotency contention matrix.

---


### Client-Mode Execution Parity (`concurrency-and-payment-interop-qa`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `03-api-and-contracts` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/contrib/payment_interop_simulator.py`.

## 4. Verification Points & DoD

1. Concurrent double-submit tests never produce negative balances or duplicate ledger rows.
2. Reused idempotency keys with mismatched payload fields are rejected deterministically.
3. `payment_interop_simulator.py --sample` exits `0` with verified ISO 8583 & settlement assertions and zero leaked credentials.

---

## 5. Handoff Protocol

- **Deliverables:** Concurrency race test matrix, idempotency & webhook replay assertions, and ISO 8583 simulator output.
- **Next Subagent:** api-engineer
- **Output Format:** Structured concurrency verdict JSON, ledger balance invariant proof, and simulator run log.
