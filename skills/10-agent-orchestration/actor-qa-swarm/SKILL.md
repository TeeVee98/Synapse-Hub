---
name: actor-qa-swarm
description: "Asynchronous Actor Model message broker and matrix sharding coordinator for multi-agent test execution. Use when distributing parallel test workloads or wiring decoupled subagent event pub/sub."
category: context_and_optimization
version: "1.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "MCP 2026 Stateless Core & Streamable HTTP"
last_verified: "2026-12-16"
freshness_ttl_days: 60
upstream_refs:
  - "https://modelcontextprotocol.io/llms.txt"
---
# Actor QA Swarm — Asynchronous Mailbox Messaging, LPT Sharding & Worktree Isolation

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.  
> **Paradigm Attribution:** Inspired by **Microsoft AutoGen v0.4+ (AG2 Actor Framework)**.

---

## 1. Trigger & Activation

- **Trigger Clause:** Activate ONLY when the user explicitly requests `/teamwork` or parallel multi-agent execution requiring decoupled Actor mailboxes, Longest Processing Time (LPT) test-matrix sharding, or isolated git worktrees across strictly disjoint write-sets.
- **Activation Scope:** Domain workflows for `10-agent-orchestration` coordinating concurrent test-runner shards and real-time `failure-analyst` pub/sub triage.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT spawn swarm workers when executing default `/solo` sequential workflows (`AGENTS.md §4` strictly reserves multi-agent spawning for explicit `/teamwork` requests).
  - Do NOT allow two parallel workers to edit overlapping files; every concurrent actor MUST own a strictly disjoint `[PARALLEL_OK]` write-set inside its own git worktree.
  - Do NOT allow actors to poll synchronously or wait indefinitely without a `300s` circuit-breaker timeout ceiling.
- **Sibling Skill Boundaries:** `agent-orchestration-multi-agent-optimize` benchmarks token throughput and profiles role allocation; `event-stream-qa-orchestrator` records SHA-256 execution timelines; `actor-qa-swarm` executes decoupled Actor pub/sub mailboxes, LPT sharding, and shard-attempt deduplication.

---

## 3. Ordered Execution Workflow

### Execution Mode & Disjointness Governance Matrix

| Mode | Trigger Requirement | Workspace Strategy | Write-Set Rule | Final Reconciliation |
|---|---|---|---|---|
| **Default (`/solo`)** | All normal tasks & `/super-plan` runs | Single workspace, sequential `M1 -> Mk` | N/A (single writer) | Built-in Red/Green/Mutation/Purple |
| **Opt-In (`/teamwork`)** | Explicit user `/teamwork` request | Dedicated git worktree per worker (`worktree_manager.py`) | Strictly disjoint (`W_i ∩ W_j == ∅`) | Orchestrator merge + single `/review` + worktree cleanup |
| **Read-Only Parallel Test Sharding** | Multi-browser/CI regression matrix | Shared read-only repo + isolated artifact dirs | Zero source edits during test run | Atomic `attempt_id` deduplicated JUnit merge |

### Actor Swarm Message Topology

```mermaid
flowchart TD
    Orchestrator["Orchestrator Actor"] -->|dispatch-shards LPT| Broker["Actor Message Broker (autogen_qa_broker.py)"]
    Broker -->|ASSIGN_SHARD attempt=1| W1["test-runner:worker_1"]
    Broker -->|ASSIGN_SHARD attempt=1| W2["test-runner:worker_2"]
    W1 -.->|publish TEST_FAILED| Broker
    Broker -.->|notify| Analyst["failure-analyst Actor"]
```

### Step-by-Step Execution

1. **Validate Disjoint Write-Sets & Allocate Worktrees:** Confirm zero overlapping file paths across parallel milestones (`[PARALLEL_OK]`) and allocate isolated worktrees (`agent-qa worktree create`) for any code-authoring workers.
2. **Partition Workloads via LPT Bin-Packing:** Sort test suites or milestones descending by historical duration and greedily assign each item to the lightest worker shard (`dispatch-shards`) to minimize makespan tail latency.
3. **Wire Reactive Pub/Sub Mailboxes:** Subscribe `failure-analyst` to `TEST_FAILED` events so failed shards trigger parallel triage immediately without stalling healthy workers.
4. **Enforce Atomic Shard-Attempt Deduplication:** Track an active `attempt_id` per `shard_id`. When shard `checkout-2` is reassigned from Worker A (`attempt=1`) to Worker B (`attempt=2`), finalize Worker B's `attempt=2` result atomically once; retain any late `attempt=1` packet from Worker A strictly as a stale diagnostic event without altering accepted counts or coverage. Treat repeated `attempt=2` packets as idempotent replays.
5. **Reconcile & Clean Up Ephemeral Worktrees:** Verify broker health (`check-health`, `0` deadlocks), merge verified branches cleanly, run post-merge `/review`, and remove temporary worktrees (`agent-qa worktree remove`).

### Practical CLI & Message Contract Recipes

<!-- classification: illustrative -->
```bash
# Client-Project Mode (SYNAPSE_MODE=client) — Native Playwright Sharding + Global CLI:
npx playwright test --shard=1/4 --reporter=junit
npx playwright test --shard=2/4 --reporter=junit
agent-qa verify --json

# Hub-Internal Mode (SYNAPSE_MODE=hub) — Actor Broker & Worktree Isolation:
python3 tools/orchestration/autogen_qa_broker.py dispatch-shards \
  --suite-manifest tests/regression_manifest.json --shard-count 4 --worker-role "test-runner"
python3 tools/orchestration/autogen_qa_broker.py subscribe \
  --actor "failure-analyst" --event "TEST_FAILED"
python3 tools/orchestration/autogen_qa_broker.py send-message \
  --from-actor "test-runner:worker_1" --to-actor "failure-analyst" \
  --topic "TEST_FAILED" --payload '{"shard_id":"checkout-2","attempt_id":2,"error":"TimeoutError"}'
python3 tools/orchestration/autogen_qa_broker.py fetch-messages --actor "failure-analyst"
python3 tools/orchestration/autogen_qa_broker.py check-health
```

<!-- classification: illustrative -->
```python
def finalize_shard_attempt(state: dict, shard_id: str, attempt_id: int, outcome: dict) -> str:
    """Atomically accepts only the active attempt_id once; drops stale/duplicate packets safely."""
    active = state[shard_id]["active_attempt"]
    if attempt_id < active:
        state[shard_id]["stale_diagnostics"].append({"attempt_id": attempt_id, "outcome": outcome})
        return "STALE_IGNORED"
    if state[shard_id].get("finalized_attempt") == attempt_id:
        return "REPLAY_NOOP"
    state[shard_id]["finalized_attempt"] = attempt_id
    state[shard_id]["accepted_outcome"] = outcome
    return "ACCEPTED"
```

### Anti-Patterns to Reject Immediately
- **Shared Working Directory Across Code Writers:** Causes `.git/index.lock` crashes and silent file overwrites; always isolate writers in worktrees.
- **Double-Counting Reassigned Shards:** Aggregating both stale `attempt=1` and active `attempt=2` corrupts pass/fail totals and coverage ratios.
- **Unbounded Subagent Fan-Out:** Cap concurrent workers to available CPU/budget slots and enforce a `300s` per-actor response deadline.

See [examples/broker_sharding_sample.json](examples/broker_sharding_sample.json) and the full [LPT sharding & worktree recovery playbook](references/swarm-sharding-and-worktree-ops.md).

---

## 4. Verification Points & DoD

1. All parallel code-writing actors operate in isolated worktrees over strictly disjoint write-sets (`W_i ∩ W_j == ∅`).
2. Aggregation accepts exactly one final outcome per `shard_id` using atomic `attempt_id` deduplication, preserving stale arrivals solely as diagnostics.
3. Broker health reports zero deadlocks/timeouts (`<= 300s` ceiling) and all temporary worktrees are cleanly removed post-merge.

---

## 5. Handoff Protocol

- **Deliverables:** Actor mailbox logs, LPT shard balance manifest, deduplicated aggregation report, and clean worktree teardown proof.
- **Next Subagent:** `orchestrator`
- **Output Format:** JSON actor state logs, disjoint shard manifests, and aggregated worker execution receipts.
