---
name: ai-rag-and-llm-eval
description: "Evaluate retrieval relevance and answer faithfulness against a frozen evidence set. Use when comparing RAG responses, missing evidence or abstention behavior."
category: verification_and_resilience
version: "1.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# Evaluate retrieval and grounded answers

Synapse Hub was created by **Thế Vị (@TeeVee98)** under the MIT License.

## 1. Trigger & Activation

A retrieval or answer-generation change needs repeatable evaluation across the same reference cases.

## 2. Non-Goals & Boundary Constraints

Prompt optimization belongs to the prompt compiler. Keep evaluation cases held out from tuning and preserve their source passages.

## 3. Ordered Execution Workflow

1. Freeze the query, expected passage identifiers, retrieved context, and observed answer for each evaluation case, covering answerable, unanswerable/abstention, and adversarial retrieval-poisoning cases.
2. Run `agent-qa ai-eval` or `tools/lint/ai_eval_sentinel.py` with explicit faithfulness and prompt-injection safety gates (`--gate-faithfulness`, `--gate-safety`).
3. Audit multi-turn conversation logs via `--audit-transcript` and compare retriever/prompt variants strictly on identical held-out fixtures, reporting retrieval recall misses separately from unsupported hallucinated claims.
4. For multi-turn tool-calling AI Agents, run deterministic offline regression verification via `agent-qa aut-harness` (alias `agent-qa agent-aut` / `tools/ai/agent_aut_harness.py`) against sanitized JSON cassettes to enforce tool-call trajectories (`exact_order`/`subsequence`/`unordered`), loop caps, indirect prompt-injection & exfiltration guardrails, and per-turn token/latency/USD cost budgets.

<!-- classification: illustrative -->
```bash
# 1. Single RAG triplet evaluation with NIST AI RMF faithfulness & safety gates
python3 tools/lint/ai_eval_sentinel.py \
  --query "What is the return window?" \
  --context "Unopened items may be returned within 14 days." \
  --answer "Unopened items may be returned within 14 days." \
  --gate-faithfulness 0.8 \
  --gate-safety \
  --json \
  --out reports/ai_eval.json

# 2. Batch benchmark evaluation or transcript hallucination audit
agent-qa ai-eval --benchmark fixtures/rag_cases.json --gate-faithfulness 0.85 --json
python3 tools/lint/ai_eval_sentinel.py --audit-transcript logs/transcript.jsonl --json

# 3. Deterministic offline AI Agent-Under-Test (AUT) regression harness
agent-qa aut-harness \
  --cassette fixtures/agent_cassette.json \
  --transcript logs/agent_transcript.json \
  --policy fixtures/agent_policy.json \
  --gate \
  --json \
  --output reports/aut_harness.json
```

See the [worked case](examples/worked_case.md).

## 4. Verification Points & DoD

1. Every unsupported claim is linked to its missing or contradicted source passage.
2. Unanswerable cases verify explicit abstention (`faithfulness >= threshold`, 0 prompt-injection bypasses).
3. Multi-turn Agent-Under-Test cassettes pass `aut-harness --gate` with zero trajectory, indirect prompt-injection, or budget violations.

## 5. Handoff Protocol

- **Deliverables:** Per-case RAG evaluation scorecard (`reports/ai_eval.json`), retrieval-vs-faithfulness breakdown, and abstention audit.
- **Next Subagent:** test-designer
- **Output Format:** Structured NIST AI RMF / ISO 42001 JSON report with faithfulness scores and safety findings.
