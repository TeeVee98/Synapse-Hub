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

1. Freeze the query, expected passage identifiers, retrieved context and observed answer for each case. Include an unanswerable question.
2. Use `agent-qa ai-eval` or `tools/lint/ai_eval_sentinel.py` to evaluate a query, context and answer. Inspect the reported unsupported claims against the passage text.
3. Compare variants on identical cases. Report retrieval misses separately from unsupported answers when the correct passage was present.

See the [worked case](examples/worked_case.md).

## 4. Verification Points & DoD

Keep each unsupported claim linked to its evidence. Report whether the model abstained on the unanswerable case.

## 5. Handoff Protocol

Send the per-case results, model identifiers, thresholds and unresolved judgments to the test designer.
