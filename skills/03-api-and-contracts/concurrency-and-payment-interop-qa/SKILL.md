---
name: concurrency-and-payment-interop-qa
description: "Verify idempotency keys, webhook replay defense, double-submit race conditions, and payment ISO 8583 gateway interoperability. Use when testing financial concurrency or payment retries."
category: verification_and_resilience
version: "2.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "OpenAPI 3.2 / Pact v4 / GraphQL Spec (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 120
upstream_refs:
  - "https://spec.openapis.org/oas/latest.html"
---
# Concurrency, Idempotency & Payment Gateway Interoperability QA

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Activate whenever testing financial transactions, wallet debits, inventory contention, idempotency-key enforcement, parallel double-submit races, webhook HMAC/replay defense, or ISO 8583 payment gateway state machines.
- **Activation Scope:** Domain workflows for `03-api-and-contracts` covering atomic transactional correctness under concurrency and multi-party payment settlement interoperability.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT fire concurrency/race suites against live production payment processors; execute exclusively against local/staging sandboxes or `tools/contrib/payment_interop_simulator.py`.
  - Do NOT treat sequential loops as concurrency tests; race tests MUST dispatch simultaneous workers via `asyncio.gather`, `ThreadPoolExecutor`, or `Promise.all` synchronized at a barrier.
  - Do NOT store or log raw PANs, CVVs, or live gateway HMAC secrets in test fixtures (`AGENTS.md` Invariant 5).
- **Sibling Skill Boundaries:** `api-spec-to-e2e-matrix` covers OpenAPI schema matrices; `backend-load-and-stress-patterns` measures sustained throughput/p95 SLAs; `concurrency-and-payment-interop-qa` verifies atomic ledger invariants under race conditions and payment protocol settlement.

---

## 3. Ordered Execution Workflow

### 5 Financial Concurrency & Payment Interop Vectors

| Vector | Concurrent Attack / Fault Pattern | Mandatory Pass Invariant | Failure Signature Caught |
|---|---|---|---|
| **1. Double-Submit Race (`<300ms`)** | Fire `N=5` simultaneous `POST /payments` with identical `Idempotency-Key` | At most **1** ledger debit; all callers receive identical cached `200`/`201` or clean `409`; zero duplicate rows | Double charge / orphaned capture |
| **2. Idempotency Key Hijack** | Replay identical `Idempotency-Key` with altered `amount` or `currency` | Deterministic rejection (`422 Unprocessable Entity` or `409 Conflict`) comparing payload SHA-256 hash | Silent charge tampering under reused key |
| **3. Last-Unit / Balance Contention** | Race `N=10` distinct users against `stock=1` or wallet balance `$100` (`$80` debit each) | Exactly **1** succeeds (`200`), **N-1** fail closed (`409`); post-condition `stock >= 0` and `balance >= 0` | Overselling / negative wallet balance |
| **4. Webhook Replay & Out-of-Order** | Replay signed webhook after `>300s` skew, invalid HMAC, duplicate `event_id`, or `settled` before `authorized` | Expired/tampered signatures rejected (`401`/`403`) via constant-time compare; duplicate `event_id` is no-op (`200`); state machine stays monotonic | Replay double-credit / state regression |
| **5. ISO 8583 & Partial Refund Ledger** | Encode/decode MTI `0100`/`0200`/`0400` reversal, timeout auto-reversal, partial capture + refund | Double-entry invariant `SUM(debits) == SUM(credits)` holds; refunded total never exceeds captured minor units | Unbalanced ledger / ghost settlement |

### Step-by-Step Execution

1. **Seed Isolated Financial State:** Create unique account/SKU fixtures with deterministic minor-unit integer balances (`10000` cents) and teardown cleanup.
2. **Execute Barrier-Synchronized Race Tests:** Use a thread/async barrier so all `N` workers release simultaneously on the exact same millisecond, testing double-submit, payload-mutation replay, and last-item contention. See [references/payment-concurrency-playbook.md](references/payment-concurrency-playbook.md).
3. **Audit Webhook Security & State Monotonicity:** Verify HMAC-SHA256 constant-time signature validation (`hmac.compare_digest`), timestamp tolerance window (`±300s`), duplicate `event_id` deduplication, and out-of-order state transitions.
4. **Verify ISO 8583 Interop & Double-Entry Ledger:** Run `payment_interop_simulator.py --sample` (Hub mode) or sandbox gateway test suite (Client mode), asserting zero balance drift across authorization, capture, reversal, and refund legs.

### Practical CLI & Concurrent Race Verification Recipes

<!-- classification: illustrative -->
```bash
# Client-Project Mode (SYNAPSE_MODE=client) — Native Pytest / Playwright + Global CLI:
pytest tests/ -k "idempotency or webhook or concurrency" -q
agent-qa verify --json

# Hub-Internal Mode (SYNAPSE_MODE=hub) — ISO 8583 & Gateway Simulator:
python3 tools/contrib/payment_interop_simulator.py --sample
```

<!-- classification: illustrative -->
```python
from concurrent.futures import ThreadPoolExecutor
import threading

def assert_no_oversell_under_barrier(checkout_fn, workers: int = 8) -> None:
    """Releases N concurrent workers simultaneously to verify atomic stock/balance locks."""
    barrier = threading.Barrier(workers)

    def _attempt(idx: int) -> int:
        barrier.wait(timeout=5.0)
        return checkout_fn(user_id=f"U-{idx}", sku="LAST-ITEM-1", idempotency_key=f"KEY-{idx}")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        statuses = list(pool.map(_attempt, range(workers)))

    assert statuses.count(200) == 1, f"Expected exactly 1 winner, got statuses={statuses}"
    assert statuses.count(409) == workers - 1, f"Expected clean 409 conflicts, got statuses={statuses}"
```

### Anti-Patterns to Reject Immediately
- **Non-Atomic Check-Then-Act (`SELECT balance; UPDATE balance` without `FOR UPDATE` or optimistic version):** Passes single-threaded tests and silently creates negative balances in production.
- **String Equality (`==`) for Webhook HMAC Verification:** Leaks timing side-channels; enforce `hmac.compare_digest` / `crypto.timingSafeEqual`.
- **Floating-Point Money Math:** Always assert integer minor units (`cents`, `VND`, `satoshis`).

See the [worked case](examples/worked_case.md) and the full [payment concurrency & ISO 8583 playbook](references/payment-concurrency-playbook.md).

---

## 4. Verification Points & DoD

1. Barrier-synchronized double-submit and last-unit contention tests produce zero duplicate charges and zero negative balances/stock.
2. Reused `Idempotency-Key` with altered payload is deterministically rejected (`422`/`409`) without mutating ledger state.
3. Webhook replay, invalid HMAC, and out-of-order events preserve monotonic payment state and double-entry ledger balance (`SUM(debits) == SUM(credits)`).
4. `payment_interop_simulator.py --sample` (or client sandbox suite) passes with exit code `0` and zero leaked credentials.

---

## 5. Handoff Protocol

- **Deliverables:** Concurrency race test matrix, idempotency/webhook replay assertions, ledger reconciliation proof, and ISO 8583 simulator output.
- **Next Subagent:** `api-engineer`
- **Output Format:** Structured concurrency verdict JSON, ledger balance invariant proof, and simulator run log.
