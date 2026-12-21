---
name: token-and-context-optimizer
description: "Optimize prompt context, distill verbose logs, and prevent context rot in Antigravity. Use when optimizing prompts or reducing token and context overhead."
category: context_and_optimization
version: "2.0.0"
policies:
  network: none
  shell: read-only
  filesystem: read-only
baseline_version: "ISTQB CT-GenAI / OWASP LLM Top 10:2025 / DSPy MIPROv2"
last_verified: "2026-12-21"
freshness_ttl_days: 60
upstream_refs:
  - "https://dspy.ai/"
---
# Token & Context Optimizer — Antigravity Engineering Standard

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Optimize prompt context, distill verbose logs, and prevent context rot in Antigravity. Use when optimizing prompts or reducing token and context overhead.
- **Activation Scope:** Domain workflows for `11-ai-and-prompting` involving `token-and-context-optimizer`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT read entire monolithic source files into LLM context window when line-range reads suffice.
- Do NOT dump raw terminal build/test logs without applying log distillation filters.
- Do NOT exceed managed router token caps in minimal or standard operating modes.
- **Sibling Skill Boundaries:**
  - lean-code-ladder minimizes generated code; token-and-context-optimizer optimizes consumed input context via sparse retrieval and log distillation.

---

## 3. Ordered Execution Workflow

> **Purpose:** Master context engineering and token efficiency. Directs AI Agents to prevent context rot, mitigate Lost-in-the-Middle attention drops, offload large state to filesystem scratchpads, and maintain clean KV-cache alignment across long test automation sessions.

---

### The Core Context Architecture

```mermaid
flowchart TD
    P1["<b>1. Sparse Context Retrieval</b><br/>• Forbid cat on large files<br/>• Grep / Line-range only"] --> P2["<b>2. Terminal Log Distillation</b><br/>• Strip PASSED steps via tools/core/distill_log.py<br/>• Forward only FAILED stack trace"]
    P2 --> P3["<b>3. File-Backed Memory Layer</b><br/>• Persist state to PROJECT_STATE.md<br/>• Zero conversational bloat"]
    P3 --> P4["<b>4. Context Degradation Prevention</b><br/>• Attention U-Curve placement<br/>• Circuit break on hallucination poisoning"]
```

---

### Protocol 1: Sparse Context Retrieval

- **Rule:** Never read entire source files exceeding 150 lines into active context.
- **Enforcement:**
  - Prohibit commands like `cat`, `type`, or unbounded `read_file` on large Page Classes (e.g. `DataMiningPage.groovy`).
  - Use regex search (`grep -n`, `ripgrep`) or compressed maps (`tools/repo_map.txt`, generated via `python tools/core/repo_map.py` if not already present) to pinpoint signatures.
  - Read strictly the targeted 20–50 lines using `StartLine` and `EndLine` parameters.

---

### Protocol 2: Terminal Log Distiller (`tools/core/distill_log.py`)

- **Rule:** Never dump unparsed execution logs (KRE CLI, Playwright stdout, Gradle) into the active conversation.
- **Enforcement:**
  - Automatically filter out passing step messages, INFO logs, and JVM loading notices.
  - Forward strictly the distilled failure block:
<!-- classification: illustrative -->
```text
    [FAILED] TC-xxx at Line <LineNumber>
    Exception: <ExceptionName> (<Message>)
    [Full raw log saved to file://<path>; verbose lines omitted]
```

---

### Protocol 3: Task Scratchpad & File-Backed Context

- **Rule:** Do not accumulate large session state, test case inventories, or defect logs inside conversational prompt turns.
- **Enforcement:**
  - Use the filesystem as the primary overflow memory layer.
  - Persist ephemeral task tracking and defect registers to disk in structured markdown files (e.g. `PROJECT_STATE.md`, `KNOWN_ISSUES.md`, or `<appDataDir>/brain/<id>/scratch/`).
  - Prefer dynamic context discovery (pulling context on demand via search tools) over static bulk inclusion.

---

### Protocol 4: Mitigating Context Degradation & Lost-in-the-Middle

- **Attention U-Curve Principle:** Models recall information at the beginning (BOS / System Prompt) and end (latest turn) far better than information buried in the middle of long sessions (> 4,000 tokens).
- **Enforcement:**
  - Place critical instructions and current objective anchors at the beginning and end of prompts.
  - Segment multi-module tasks into discrete sub-agent scopes to prevent cross-task confusion.
  - **Context Poisoning Circuit Breaker:** If a tool output or test run produces an invalid assumption or hallucination, truncate reasoning immediately and re-anchor against verified disk state rather than compounding false premises.

---

### Protocol 5: KV-Cache Friendly Ordering
- Maintain immutable static instruction prefixes at the top.
- Append new dynamic observations strictly at the bottom.
- Use uniform pre-flight header formats to maximize inference KV-cache prefix hits across supported model providers.

---

### Protocol 6: Level 4 AST-Aware Micro-Context Slicing (`tools/context/context_slicer.py`)
- **Rule:** Start with the target symbol or failing span. Expand to the smallest additional range when a definition, caller contract, or exception header is missing. Follow the [context engineering guide](references/context_engineering_guide.md) when setting the budget for retrieval and evidence.
- **Check:** For a failure buried in a long log, keep the exception header, failing file and line, and artifact path. Compare retained bytes and confirm a reviewer can recover the original location.
- **Enforcement:**
  - Invoke `python tools/context/context_slicer.py <file>` or `python tools/context/context_slicer.py --diff` (or `agent-qa slice`).
  - Audit cross-platform token usage & savings with `tools/hub/count_tokens.py --current --json`, `tools/context/token_telemetry.py --report --json`, and `tools/context/benchmark_swarm_context.py --json`.
  - Start with the rules applicable to the AST node. Add the caller or exception span only when it changes how the finding is interpreted.
  - Keeps subagent turns ultra-lean, eliminating context rot and preserving LLM attention U-curve fidelity.

---

## 4. Verification Points & DoD

1. Log distillation filters out redundant dependency noise and progress bars.
2. Targeted line-range reads replace monolithic file ingestion.
3. Total session context stays strictly within allocated token ceilings.

---

## 5. Handoff Protocol

- **Deliverables:** Distilled log outputs, sparse context retrieval queries, and token utilization telemetry.
- **Next Subagent:** orchestrator
- **Output Format:** Distilled log summaries, token-budget telemetry JSON, and KV-cache prefix compliance reports.

### Upstream Knowledge Upgrade (dspy-mipro-releases @ 3.5.1)
- **Verified Date:** `2026-12-21`
- **Source Citation:** [dspy-mipro-releases 3.5.1](https://github.com/stanfordnlp/dspy/releases/tag/3.5.1)
- **Editorial Rationale:** Concise additive QA guidance aligned with existing skill scope and progressive disclosure ceiling.
- **Guidance:** # DSPy 3.5.1 DSPy 3.5.1 removes `orjson` as a direct dependency and raises the managed Deno runtime minimum to 2.9.9 for an upstream V8 security fix. It also repairs an upgrade-time disk-cache miss introduced by the JSON switch and includes interpreter, adapter, and optimizer fixes. ```bash pip install --upgrade "dspy==3.5.1" ``` ## Highlights ### Fewer required dependencies, compatible cache keys — @isaacbmiller DSPy now uses Python's standard-library JSON rather than requiring `orjson` ([#1...
