---
name: event-stream-qa-orchestrator
description: "Immutable EventStream orchestrator recording deterministic action/observation timelines with SHA-256 hash chains and reversible checkpoint rollbacks. Use when tracing test executions and managing replayable state."
category: context_and_optimization
version: "1.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "MCP 2026 Stateless Core & Streamable HTTP"
last_verified: "2026-12-16"
freshness_ttl_days: 60
upstream_refs:
  - "https://modelcontextprotocol.io/llms.txt"
---
# QA Event Stream Orchestrator — Immutable Audit Timeline & Checkpoint Replay

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.  
> **Paradigm Attribution:** Inspired by **All-Hands-AI OpenHands (EventStream & CodeAct Runtime)**.

---

## 1. Trigger & Activation

- **Trigger Clause:** Activate whenever tracing multi-step autonomous test sessions, recording tamper-evident action/observation timelines with SHA-256 hash chaining, creating reversible state checkpoints, or auditing deterministic replay integrity.
- **Activation Scope:** Domain workflows for `10-agent-orchestration` involving append-only `.jsonl` execution logs, checkpoint rollbacks, and reactive event verification.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT edit `timeline.jsonl` manually or truncate historical records; append compensating `ROLLBACK_EXECUTED` events strictly via CLI/API.
  - Do NOT set `external_state_verified: true` after logging a checkpoint rewind until a scoped undo adapter executes AND an independent read confirms external DB/filesystem state matches the checkpoint.
  - Do NOT poll background events in tight synchronous busy-wait loops; use reactive event delivery with bounded timeouts.
- **Sibling Skill Boundaries:** `actor-qa-swarm` coordinates parallel subagent mailboxes and sharding; `qa-memory-os` manages long-term Core/Recall/Archival memory blocks; `event-stream-qa-orchestrator` owns immutable SHA-256 execution timelines and checkpoint replay.

---

## 3. Ordered Execution Workflow

### EventStream Integrity & Rollback Contract Matrix

| Event Phase | Event Type | Hash-Chain & State Invariant | Required Verification Evidence |
|---|---|---|---|
| **1. Genesis Init** | `STREAM_INIT` | `index == 0`, `prev_hash == "0" * 64`, UTF-8 No BOM | Valid genesis hash anchored in `.jsonl` header line |
| **2. Action / Observation** | `ACTION_*` / `OBSERVATION_*` | `event_hash = SHA-256(prev_hash \| session_id \| event_type \| actor \| payload \| timestamp)` | Monotonic `index`, zero dropped events, secret-redacted payloads |
| **3. Checkpoint Anchor** | `CHECKPOINT` | Captures deterministic pre-mutation snapshot ID (`checkpoint_id`) | Verifiable state digest before high-risk step (checkout/DB write) |
| **4. Tamper Audit** | `verify-stream` | Recomputes every link from genesis (`index 0`) to tip | Exit `0` (`valid=true`); any edited byte fails closed with exact corrupted `index` |
| **5. Reversible Rollback** | `ROLLBACK_EXECUTED` | Logs `checkpoint_logged: true`; keeps `external_state_verified: false` until undo adapter confirms | Independent post-undo read proving external DB/file state reverted cleanly |

### EventStream Flow

```mermaid
flowchart LR
    Init["init-stream<br/>Genesis Hash"] --> Act["record-event<br/>ACTION_CLICK"]
    Act --> Obs["record-event<br/>OBSERVATION_ASSERT"]
    Obs --> Check["CHECKPOINT<br/>PRE_SUBMIT"]
    Check --> Verify["verify-stream<br/>SHA-256 Audit"]
    Verify --> Rollback["rollback<br/>Log Rewind + Undo Adapter"]
```

### Step-by-Step Execution

1. **Initialize Tamper-Evident Stream:** Create a fresh session stream (`init-stream`) with a unique `session_id` and genesis hash (`64` zeros).
2. **Record Actions, Observations & Checkpoints:** Emit structured JSON payloads for every test action and assertion, placing a `CHECKPOINT` event immediately before state-mutating operations (DB inserts, form submissions, fixture swaps).
3. **Separate Logical Rewind from External Undo:** Calling `rollback` appends `ROLLBACK_EXECUTED` (`checkpoint_logged: true`). Set `external_state_verified: true` ONLY after the scoped cleanup adapter removes side effects (e.g., deleting an inserted DB row) and an independent query confirms absence.
4. **Certify Chain Integrity Before Reporting:** Run `verify-stream` from genesis to tip before exporting test results; any broken link immediately invalidates the run receipt.

### Practical CLI & Verification Recipes

<!-- classification: illustrative -->
```bash
# Client-Project Mode (SYNAPSE_MODE=client) — Native Test Runner + Global CLI:
pytest tests/ -k "event_stream or replay" -q
agent-qa verify --json

# Hub-Internal Mode (SYNAPSE_MODE=hub) — Immutable EventStream CLI:
python3 tools/orchestration/qa_event_stream.py init-stream \
  --session-id "CHECKOUT_E2E_001" --out-file .agent_memory/timeline.jsonl
python3 tools/orchestration/qa_event_stream.py record-event \
  --stream .agent_memory/timeline.jsonl --event-type ACTION_CLICK \
  --actor live-explorer --payload '{"page":"CartPage","element":"checkout_button"}'
python3 tools/orchestration/qa_event_stream.py record-event \
  --stream .agent_memory/timeline.jsonl --event-type CHECKPOINT \
  --actor test-runner --payload '{"cart_total": 99.99}' --checkpoint-id "PRE_CHECKOUT_FORM"
python3 tools/orchestration/qa_event_stream.py verify-stream --stream .agent_memory/timeline.jsonl
python3 tools/orchestration/qa_event_stream.py rollback \
  --stream .agent_memory/timeline.jsonl --to-checkpoint "PRE_CHECKOUT_FORM"
```

<!-- classification: illustrative -->
```json
{
  "rollback_handoff_receipt": {
    "session_id": "CHECKOUT_E2E_001",
    "target_checkpoint": "PRE_CHECKOUT_FORM",
    "checkpoint_logged": true,
    "external_state_verified": true,
    "undo_probe": "SELECT COUNT(*) FROM orders WHERE code='AUTO_20260403' -> 0",
    "chain_verified": true
  }
}
```

### Anti-Patterns to Reject Immediately
- **Treating `checkpoint_logged: true` as External DB Rollback:** Logging a rewind does not undo external DB/API mutations without an explicit undo adapter + readback check.
- **Unmasked Payloads in `.jsonl`:** Never record raw auth cookies, JWTs, or passwords into timeline events.
- **Skipping Genesis-to-Tip Verification:** Checking only the last event misses mid-stream tampering.

See [examples/timeline_sample.jsonl](examples/timeline_sample.jsonl) and the full [event envelope schema & tamper-audit walkthrough](references/event-stream-schema-and-replay.md).

---

## 4. Verification Points & DoD

1. Every event carries valid `index`, `prev_hash`, and `event_hash` verified cleanly from genesis to tip (`verify-stream` exit `0`).
2. Rollback receipts explicitly report both `checkpoint_logged` and independently verified `external_state_verified` status.
3. Stream files remain 100% UTF-8 No BOM with zero secret leakage and zero hanging background subscribers.

---

## 5. Handoff Protocol

- **Deliverables:** SHA-256 hash-chained `.jsonl` event stream, tamper-verification receipt, and checkpoint rollback confirmation.
- **Next Subagent:** `orchestrator`
- **Output Format:** Immutable `.jsonl` event timeline and deterministic replay audit JSON.
