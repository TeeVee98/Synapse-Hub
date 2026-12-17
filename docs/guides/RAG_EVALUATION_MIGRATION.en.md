<!--
SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
SPDX-License-Identifier: MIT
Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Migrate RAG evaluation fixtures

The QA owner maintains the fixtures and records the runner revision. The retrieval owner supplies the trusted filter, permitted stores and actual model revisions for the index and query. This change covers offline regression checks in the Hub checkout. It leaves cassette version 1.0, model selection, SDK calls and the live index unchanged.

## Adoption checklist

1. Record the current runner revision, fixture version, baseline reports and exit codes. Keep an unchanged copy. Replay legacy fixtures first.
2. Add citation checks independently. Use numeric source IDs from the fixture registry. Check whether the cited source actually supports the answer.
3. Add scope and embedding checks where the expected values are known. Run both negative controls below on the intended deployment runner. Older runners may silently accept unknown fields. Block promotion if mandatory checks are absent or either control passes.
4. Compare the reports, including any existing safety and factual failures. Retain the revision, commands, output and rollback result with the release evidence. Plan model replacement or reindexing separately with the retrieval owner.

### Tested checkout

The baseline is `78744fbc` with the P0 and P1 changes (local snapshot `28b0e91d0c3aa8c1da4e5464396397ccc919b9ab`). The target is that snapshot plus the two runtime changes identified below by SHA-256 of their UTF-8 files with LF endings. This identifies the tested source before release. No npm version is assumed.

| Runtime file | Target SHA-256 |
|---|---|
| [Trajectory evaluator](../../tools/ai/agent_aut_harness.py) | `8fbe94a8ff2bbe7d7a1ff80107393c9ca5ced6388d0eeec1af650a3b1db76ab4` |
| [Benchmark evaluator](../../tools/lint/ai_eval_sentinel.py) | `b2b850926cdc2f346019618631a5e05bdbca152520c7633f2ef51aa09aefa1c9` |

## What changes

| Existing input | Optional addition | Result |
|---|---|---|
| `trajectory.required_tools` | `trajectory.retrieval_scope` | All named calls must stay in scope. Every required turn must contain one or more such calls. |
| Benchmark row with `query`, `context`, `answer` | `citation_policy.registered_source_ids` | Row gains `citation_check`. Unknown or missing citations fail. |
| Legacy or cited benchmark row | `embedding_policy.index` and `embedding_policy.query` | Row gains `embedding_check`. Every differing field is reported in model, dimension and normalization order. |

Omit a policy to disable it. Explicit null is invalid. With either benchmark policy all three text fields must be strings. Each row stands alone. A mismatch changes a passing verdict to `FAIL_EMBEDDING`. Existing failures such as `BLOCKED_SECURITY`, `FAIL_HALLUCINATION` and `FAIL_CITATION` retain priority. Inspect both checks even when the primary verdict already failed.

For Python callers append the optional `retrieval_scope` keyword to `TrajectoryExpectationDTO`. Construct `RetrievalScope` with tuples for the two arrays. CLI callers use the JSON arrays below. Keep the tool name and filter nonblank. Turns are unique nonnegative integers, including zero. Both lists must be nonempty. All calls to the named tool count, including repeated calls and extra turns. The filter is case sensitive after trimming its ends. Use canonical spelling and split intentional scope changes into separate fixtures. Store names must be nonblank, unique and match exactly in any order. This comparison neither interprets filter expressions nor enforces access permissions.

Use a concrete, case-sensitive model and revision without outer whitespace. Dimensions are positive integers. Both sides must declare the same normalization, either `l2` or `none`. Matching metadata cannot prove how live vectors were created or normalized.

## Worked example

Save each JSON block under its heading in the root of a disposable checkout. Run the commands there. Use synthetic data only. Keep the trusted policy separate from observations.

### cassette.json

```json
{
  "schema_version": "1.0",
  "case_id": "support-followup",
  "user_prompts": ["Find the return policy.", "How long do I have?"],
  "recorded_calls": [
    {"turn_index": 1, "tool_name": "file_search", "arguments": {"metadata_filter": "department=\"support\"", "file_search_store_names": ["manuals"]}, "response_payload": {}},
    {"turn_index": 2, "tool_name": "file_search", "arguments": {"metadata_filter": "department=\"support\"", "file_search_store_names": ["manuals"]}, "response_payload": {}}
  ],
  "expected_final_substrings": ["30 days"],
  "forbidden_output_patterns": []
}
```

### transcript.json

```json
{
  "observed_calls": [
    {"turn_index": 1, "tool_name": "file_search", "arguments": {"metadata_filter": "department=\"support\"", "file_search_store_names": ["manuals"]}, "response_payload": {}},
    {"turn_index": 2, "tool_name": "file_search", "arguments": {"metadata_filter": "department=\"support\"", "file_search_store_names": ["manuals"]}, "response_payload": {}}
  ],
  "final_answer": "The return period is 30 days."
}
```

### legacy-policy.json

```json
{"trajectory": {"required_tools": ["file_search", "file_search"]}}
```

### policy.json

```json
{
  "trajectory": {
    "required_tools": ["file_search", "file_search"],
    "retrieval_scope": {
      "tool_name": "file_search",
      "required_turns": [1, 2],
      "metadata_filter": "department=\"support\"",
      "file_search_store_names": ["manuals"]
    }
  }
}
```

### legacy-cases.json

```json
[{"query": "Return period?", "context": "The return period is 30 days.", "answer": "The return period is 30 days."}]
```

### p1-cases.json

```json
[{"query": "Return period?", "context": "The return period is 30 days.", "answer": "The return period is 30 days [9].", "citation_policy": {"registered_source_ids": [9]}}]
```

### cases.json

```json
[{
  "query": "Return period?",
  "context": "The return period is 30 days.",
  "answer": "The return period is 30 days [9].",
  "citation_policy": {"registered_source_ids": [9]},
  "embedding_policy": {
    "index": {"model_id": "model-a@1", "dimensions": 768, "normalization": "l2"},
    "query": {"model_id": "model-a@1", "dimensions": 768, "normalization": "l2"}
  }
}]
```

## Replay and rollback

For baseline replay substitute `legacy-policy.json` and `legacy-cases.json` in the commands. Then try `p1-cases.json`. Finally run the upgraded examples as written.

```sh
node bin/agent-qa.js aut-harness --cassette cassette.json --transcript transcript.json --policy policy.json --gate --json --output report.json
node bin/agent-qa.js ai-eval --benchmark cases.json --gate-faithfulness 0.85 --gate-safety --json
node bin/agent-qa.js ai-eval --benchmark cases.json --gate-faithfulness 0.85 --gate-safety --json --out saved.json
```

All three commands should exit 0. The harness writes the same passing JSON to stdout and `report.json`. The benchmark prints JSON by default. With `--out`, read the JSON from `saved.json` instead. Expect `evaluation.verdict` to be `PASS`, both checks to have `passed=true` and `embedding_check.mismatches` to be empty. Legacy rows omit both checks. P1 alone adds only the citation check.

| Independent change on a fresh copy | Expected evidence |
|---|---|
| Set only `observed_calls[1].arguments.metadata_filter` to `department="sales"` | Exit 1 with `--gate`, `RETRIEVAL_FILTER_MISMATCH` on turn 2, `trajectory_ok=false` and `passed=false`. Without the gate the failed report exits 0. |
| Set only `[0].embedding_policy.query.dimensions` to 1536 | Exit 1 even without score gates. Expect `FAIL_EMBEDDING`, `["dimensions"]` and a passing citation check. |
| Supply an invalid retrieval scope | Exit 1 with `INVALID_INPUT`. |
| Supply a partial embedding descriptor | Exit 2 with a one-based row number before creating or replacing the report. |

To roll back only P2, remove `trajectory.retrieval_scope` and each row's `embedding_policy`. Keep the P1 answer and registry intact. The changed filter now passes the legacy policy. Changing the P1 registry to `[1]` must still fail with `FAIL_CITATION` and unregistered ID 9. Restore the saved fixtures after the controls. Keep mandatory evaluation jobs blocked if rollback disables required checks.

Run `python3 -m pytest -q tests/ai/test_rag_migration_guide.py` for [automated replay](../../tests/ai/test_rag_migration_guide.py). See the [trajectory tests](../../tests/ai/test_agent_aut_harness.py), [benchmark tests](../../tests/lint/test_ai_eval_sentinel.py) and [tools runbook](../../tools/TOOLS_RUNBOOK.md) for further evidence.

## Using the same fixtures with /solo

Use a runner and host skill that both support task context. From a Hub checkout, check `node bin/agent-qa.js solo --help` for `--task-context` and `--rag-input`. An older installed CLI or cached skill may need updating separately. Use the explicit replay commands above if the installed runner lacks these options.

Place a single trusted case set under `tests/eval/` or `tests/fixtures/rag/` in the client project. Use the filenames above for the four active inputs. Keep alternative examples outside those directories. The host supplies CLI arguments for these chat requests.

| Request | Expected behavior |
|---|---|
| `/solo test login` | Continue login testing without RAG checks or questions, even if chatbot cases exist. |
| `/solo evaluate chatbot` | With only the legacy row saved as `cases.json`, check safety and answer quality. No vector or store details are needed. |
| `/solo evaluate RAG` | With the combined cases, cassette, transcript and policy, run one benchmark and one trajectory replay. Quality, citations, embeddings and scope should pass without questions. |
| `/solo audit citations` | With the P1 example missing only its registry, ask once which source IDs are approved for row 1. Use the owner's answer for that row only. Never copy an ID from the answer being tested. |

The CLI reads local data and never prompts on stdin. Exit 0 covers passing checks and unrelated work. Inspect `rag.status` and `executed_count` to distinguish them. Exit 1 means verification failed or was blocked. For `needs_input`, select a bundle or supply only the listed missing facts. For `invalid`, correct the fixture. For `failed`, inspect the rule and row or turn. For `error`, check the evaluator and its output. Exit 2 indicates invalid CLI usage.

A code task still requires its normal test and review evidence. For evaluation alone the host can run the checks without a code change. Replay the host and CLI contracts with `python3 -m pytest -q tests/ai/test_solo_rag_workflow.py`.
