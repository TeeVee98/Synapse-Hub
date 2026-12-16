---
name: qa-memory-os
description: "Hierarchical 3-tier memory operating system for test automation: Core Memory blocks, Recall step logs, and Archival semantic store with AUT version scoping. Use when managing long-term test session state, auth tokens, and preventing context rot."
category: context_and_optimization
version: "1.0.0"
policies:
  network: none
  shell: read-only
  filesystem: workspace-sandbox
baseline_version: "MCP 2026 Stateless Core & Streamable HTTP"
last_verified: "2026-12-16"
freshness_ttl_days: 60
upstream_refs:
  - "https://modelcontextprotocol.io/llms.txt"
---
# QA Test Memory OS Skill — Hierarchical Persistent Memory

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Hierarchical 3-tier memory operating system for test automation: Core Memory blocks, Recall step logs, and Archival semantic store with AUT version scoping. Use when managing long-term test session state, auth tokens, and preventing context rot.
- **Activation Scope:** Domain workflows for `10-agent-orchestration` involving `qa-memory-os`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT store large binary artifacts or full repository files in memory databases.
- Do NOT persist sensitive authentication tokens or plaintext passwords in memory caches.
- Do NOT allow episodic memory caches to grow unbounded without retention limits.
- **Sibling Skill Boundaries:**
  - persistent-planning-files stores human-readable markdown state; qa-memory-os manages 3-tier episodic and semantic SQLite memory.

---

## 3. Ordered Execution Workflow

> **Paradigm Attribution:** Inspired by **Letta AI / UC Berkeley SkyLab (MemGPT & MemFS)**.  
> **Core Principle:** Replace flat SQLite caches with a disciplined 3-tier memory operating system. Eliminate memory rot across application versions by tagging locator mutations and flaky histories with explicit AUT release versions.

---

### The 3-Tier Architecture

```mermaid
flowchart TD
    subgraph MemoryOS["Hierarchical QA Test Memory OS (.agent_memory/qa_memory.db)"]
        Core["Tier 1: Core Memory Block<br/>Fast Key-Value JSON: AUT URL, Token Expiry, Feature Flags"]
        Recall["Tier 2: Recall Memory Log<br/>Sequential chronological timeline of execution steps"]
        Archival["Tier 3: Archival Semantic Store<br/>Cross-sprint locator mutations scoped by AUT version (v2.1 vs v2.2)"]
    end
    
    Clean["Hygiene & GC Daemon<br/>Secret scrubbing (zero passwords/tokens) & DB size < 50MB"]
    Core --> Clean
    Recall --> Clean
    Archival --> Clean
```

1. **Tier 1 — Core Memory (`core_memory`):**
   - Immediate in-context state: non-sensitive session metadata (token hash reference, expiration timestamp, user role, storage state path, AUT base URL).
   - Enables **Zero-Second Auth**: reuse active authenticated contexts without repeating UI login forms.
   - **Credential Hygiene Invariant:** Never store raw plaintext JWTs, passwords, or session cookies directly in memory logs or DB tables; store strictly non-sensitive metadata (e.g. SHA-256 fingerprint reference, expiry, role).

2. **Tier 2 — Recall Memory (`recall_memory`):**
   - Sequential audit log of subagent actions, navigation events, and errors.
   - Rotates or prunes records older than 30 days to save disk space.

3. **Tier 3 — Archival Memory (`archival_memory`):**
   - Permanent knowledge base of healed locators and historical flaky failure patterns.
   - **AUT Version Scoping (`aut_version`):** Queries can filter by release (e.g. `aut_version="v2.1"`). When the web app upgrades to `v2.2`, obsolete `v2.1` mutations are ignored, completely eliminating false cache hits (Memory Rot).

---

### CLI Tool Usage

Autonomous commands via `tools/hub/test_memory_os.py` (**`--db-path <db>` is a top-level option and MUST precede the subcommand**):

<!-- classification: illustrative -->
```bash
# 1. Initialize an isolated memory OS database
python3 tools/hub/test_memory_os.py --db-path .agent_memory/qa_memory.db init

# 2. Update active session metadata in Core Memory (scrubbed references only)
python3 tools/hub/test_memory_os.py --db-path .agent_memory/qa_memory.db update-core \
  --block auth_state \
  --data '{"token_expiry": "2026-11-05T00:00:00Z", "storage_state": "storage_state.json"}'

# 3. Read back Core Memory block from the same DB
python3 tools/hub/test_memory_os.py --db-path .agent_memory/qa_memory.db get-core \
  --block auth_state

# 4. Store locator mutation in Archival Memory scoped by AUT version
python3 tools/hub/test_memory_os.py --db-path .agent_memory/qa_memory.db archival-insert \
  --key LOCATOR_MUTATION \
  --payload '{"page": "CheckoutPage", "old": "#submit-btn", "new": "button[data-testid=submit]"}' \
  --aut-version "v2.1" \
  --tags "checkout,submit,button"

# 5. Search archival memory with semantic token matching (isolated to the specified DB)
python3 tools/hub/test_memory_os.py --db-path .agent_memory/qa_memory.db archival-search \
  --query "Checkout submit button locator history" \
  --aut-version "v2.1" \
  --top-k 3 \
  --json

# 6. Run garbage collection and secret scrubbing on the target DB
python3 tools/hub/test_memory_os.py --db-path .agent_memory/qa_memory.db gc \
  --scrub-secrets --max-age-days 30
```

> **Database Isolation Check:** Writing records to `--db-path /tmp/db_a.sqlite` must never leak into queries executed with `--db-path /tmp/db_b.sqlite`. Auth login and server-side token revocation belong to `auth-session-and-cookie-manager`; `qa-memory-os` only stores scrubbed session metadata and prunes local DB rows.

---

### Session Lifecycle & Teardown Protocol

```mermaid
flowchart LR
    A["Provision<br/>(One-time login)"] --> B["Validate<br/>(Check expiry & role)"]
    B --> C["Execute Tests<br/>(Inject non-sensitive state)"]
    C --> D["Teardown & Cleanup<br/>(Scrub tokens & delete state)"]
```

1. **Provisioning:** Generate authenticated session via setup fixture; record only non-sensitive metadata (`token_hash_ref`, `token_expiry`, `role`, `storage_state`) in Core Memory.
2. **In-Flight Validation:** Inspect token expiry epoch before test runs; trigger token refresh if expired.
3. **Automated Teardown & Invalidation:** On test completion or run failure, run GC cleanup to scrub session artifacts, delete ephemeral storage files, and invalidate cached tokens.

---

### Strict Operating Invariants

- **Zero Plaintext Secrets:** Automatic regex masking for passwords, bearer tokens, and private keys (`[MASKED_SECRET]`). Only non-sensitive metadata (hash reference, expiry timestamp, role) may be persisted.
- **Session Cleanup Protocol:** Expired memory blocks and local session metadata must be purged during teardown via GC daemon (`python3 tools/hub/test_memory_os.py --db-path .agent_memory/qa_memory.db gc --scrub-secrets`). Server-side token revocation is handled by `auth-session-and-cookie-manager`.
- **Memory File Ceiling:** DB size strictly maintained under **50MB**.
- **Version Isolation:** Never apply archival locator patches across different incompatible AUT major versions.

### Markdown Brain Vault & Reflect/Meditate Loop

Alongside SQLite episodic memory, teams can maintain a human-browsable Markdown knowledge vault (`brain/`) indexed by `tools/hub/brain_indexer.py` (`agent-qa brain-index`):
- **Reflect (Session Capture -> Structural Enforcement First):** Before writing a prose note to `brain/`, check whether the lesson can be encoded as a lint rule, script, or metadata check. Only non-mechanizable codebase gotchas, principles, and design rationales go into `brain/` (`[[wikilinks]]`, one topic per file).
- **Index & Validate:** Run `python3 tools/hub/brain_indexer.py --dir brain --strict --json` (or `agent-qa brain-index --dir brain --strict --json`) to rebuild `brain/index.md` and fail on broken or ambiguous `[[wikilinks]]` (fenced code blocks are ignored).
- **Meditate (Periodic Pruning):** Periodically audit `brain/` to delete stale notes, merge duplicates, and distill recurring patterns (2+ independent evidences) into principles.

### Attribution

Markdown Brain Vault & Reflect/Meditate workflow adapted from Lauren Tan (`@poteto`) (`brainmaxxing`, MIT License), paired with Synapse Hub's SQLite episodic memory engine.

---

## 4. Verification Points & DoD

1. Memory records indexed with task type, error signature, and resolution patch.
2. Lookups retrieve relevant historical patterns in sub-second query latency.
3. Sensitive data filtered before caching.

---

## 5. Handoff Protocol

- **Deliverables:** Episodic memory database (`~/.agent_memory/global_cache.db`), memory query logs, and pattern index.
- **Next Subagent:** orchestrator
- **Output Format:** Tiered Core/Recall/Archival SQLite memory snapshots and cross-session retrieval summaries.
