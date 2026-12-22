<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Plan, run and review a local QA suite

Use a trusted project root with Python 3.10+ and the test engines already installed. For a development checkout, replace `synapse-hub` with `node /path/to/Synapse-Hub/bin/agent-qa.js` while staying in the project directory.

## From a change to a verified result

```sh
synapse-hub qa plan tests --changed src/cart.py
synapse-hub qa run tests --changed src/cart.py --timeout 120 --json
synapse-hub qa review
```

1. Preview the order without executing tests or writing history. Pass one or more relative test files or directories. The default is `tests`. Repeat `--changed` for each changed source. The graph is an estimate and all selected files still run.
2. Run from the same directory. Each invocation builds a fresh plan. The runner starts pytest for `test_*.py` and `*_test.py`, or the project's `node_modules/@playwright/test/cli.js` for `.spec.ts`, `.spec.js`, `.spec.mjs` and `.spec.mts`. Files run sequentially with a 1–3600 second timeout per file. Project tests and their configuration execute with your normal account permissions.
3. Use `qa review` for the most recent run or `qa review RUN_ID --json` for a specific one. The report includes per-file priority, reason, cases, elapsed time, source and JUnit digests, previous run, trend and next action. Compare a regression with its last pass. A blocked comparison is inconclusive.

## Classify a failure

Replace `RUN_ID` and the test path with values from the report. Choose one label per failed or blocked file.

```sh
synapse-hub qa feedback RUN_ID --test tests/test_cart.py --label defect
synapse-hub qa plan tests --json
synapse-hub qa run tests/test_cart.py
```

| Label | Recommended follow-up | Priority bonus |
| --- | --- | ---: |
| `defect` | Fix the behavior and retest | 100 |
| `flaky` | Isolate the instability and repeat | 20 |
| `environment` | Restore the missing prerequisite | 10 |

The latest result for each path within 30 runs contributes 40 for a failure or 15 for a blocked file. Changed or impacted files add 50. Ties are sorted by path. Repeating the same label is safe. Conflicting labels are rejected. A new passing run clears the prior priority bonus while preserving earlier evidence.

## CI and AI tools

All four actions support `--json`. Run and review return 0 for passed, 1 for failed and 2 for blocked or invalid input. Failure takes precedence if another file is blocked. Missing, empty, contradictory or skipped evidence cannot produce a pass. Feedback returns 0 when recorded even if the original result failed.

The read-only MCP tool `synapse_qa_review` accepts `{}` or `{"run_id":"RUN_ID"}`. Use the active workspace or set `SYNAPSE_PROJECT_ROOT` in the server environment. Test names are untrusted data. Keep secrets out of paths and titles. The tool cannot run tests or change classifications.

Reports live under `.synapse/runtime/qa/` with separate label files. Keep this directory private and preserve it between CI runs if historical ranking is desired. Raw logs and JUnit files are temporary. Inspect failures by rerunning the file directly in the test engine. The 8 MiB report limit applies per XML file and per combined JSON record. Split oversized suites into smaller selections.
