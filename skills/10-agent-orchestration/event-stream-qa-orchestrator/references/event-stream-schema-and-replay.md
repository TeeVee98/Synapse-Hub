<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# EventStream JSONL Schema, Hash-Chain Audit & Rollback Replay Guide

On-demand reference for [event-stream-qa-orchestrator](../SKILL.md).

---

## 1. Canonical JSONL Event Envelope

Each line in `.agent_memory/timeline.jsonl` is a self-contained UTF-8 JSON object:

<!-- classification: illustrative -->
```json
{
  "index": 1,
  "session_id": "CHECKOUT_E2E_001",
  "event_type": "ACTION_CLICK",
  "actor": "live-explorer",
  "payload": {"page": "CartPage", "element": "checkout_button"},
  "timestamp": "2026-04-03T10:15:22.140Z",
  "prev_hash": "0000000000000000000000000000000000000000000000000000000000000000",
  "event_hash": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
}
```

---

## 2. Deterministic Tamper-Verification Algorithm

1. Initialize `expected_prev = "0" * 64` and `expected_index = 0`.
2. For each JSONL line:
   - Assert `record["index"] == expected_index` (catches deleted/reordered lines).
   - Assert `record["prev_hash"] == expected_prev` (catches broken chain links).
   - Recompute canonical `SHA-256` digest over `(prev_hash, session_id, event_type, actor, canonical_json(payload), timestamp)` and assert exact equality with `record["event_hash"]`.
   - Advance `expected_prev = record["event_hash"]` and `expected_index += 1`.
3. Any mismatch fails closed with the exact corrupted `index` and `session_id`.

---

## 3. Incident Replay & Compensating Undo Checklist

| Failure Scenario | Stream Recovery Action | External Verification Required |
|---|---|---|
| Test inserted order row then crashed on payment step | `rollback --to-checkpoint PRE_ORDER` (`checkpoint_logged: true`) | Run teardown API/SQL delete + confirm `SELECT COUNT(*) == 0` (`external_state_verified: true`) |
| Mid-run file corruption or manual edit | `verify-stream` flags exact tampered `index` | Invalidate run receipt; re-run clean from last verified checkpoint |
| Long session (`> 500` events) approaching context budget | Compact observation payloads older than last 20 events into summary pointer while preserving hash chain on disk | Keep raw `.jsonl` untouched on disk; load summary window only |
