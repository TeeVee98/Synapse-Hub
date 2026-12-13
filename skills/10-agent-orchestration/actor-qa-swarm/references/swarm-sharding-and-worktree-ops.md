<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# LPT Shard Balancing, Actor Message Envelope & Worktree Recovery Playbook

On-demand reference for [actor-qa-swarm](../SKILL.md).

---

## 1. LPT (Longest Processing Time) Shard Balancing Example

Given 6 test suites with durations `[45s, 32s, 28s, 20s, 14s, 11s]` across `3` workers:
1. Sort descending: `[45, 32, 28, 20, 14, 11]`.
2. Greedily assign each next suite to the worker with the lowest cumulative load:
   - `worker_1`: `45s + 11s = 56s`
   - `worker_2`: `32s + 20s = 52s`
   - `worker_3`: `28s + 14s = 42s`
3. Total makespan drops from `150s` (serial) to `56s` (`2.68x` speedup) without straggler skew.

---

## 2. Canonical Actor Mailbox Envelope Schema

<!-- classification: illustrative -->
```json
{
  "message_id": "msg-20260403-0042",
  "from_actor": "test-runner:worker_2",
  "to_actor": "failure-analyst",
  "topic": "TEST_FAILED",
  "shard_id": "checkout-2",
  "attempt_id": 2,
  "deadline_sec": 300,
  "payload": {
    "test_case": "TC-CHECKOUT-04",
    "error_class": "LocatorTimeoutError",
    "junit_path": "reports/shard2/junit.xml"
  }
}
```

---

## 3. Worktree Isolation & Post-Merge Cleanup Lifecycle

| Step | Command / Action | Safety Invariant |
|---|---|---|
| **1. Create** | `agent-qa worktree create --agent-id <worker-slug>` | Dedicated branch & directory; zero lock contention on main tree |
| **2. Guard** | Verify `git diff --name-only` stays strictly within assigned write-set | Halt immediately on out-of-scope file mutation |
| **3. Integrate** | Merge verified branch into coordinator copy + run unified `/review` | Never discard unmerged work before teardown |
| **4. Clean Up** | `agent-qa worktree remove --path <worktree_path>` | Leave zero stale worktrees or orphan branches after DoD pass |
