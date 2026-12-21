<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0079 — Learning from repair outcomes

## Context

The previous verifier recorded a lesson after a successful trial and only the final unsuccessful attempt after exhausting retries. Looking up a repair could recommend the same patch it listed as failed.

## Decision

Keep repair evidence in `.synapse/cache.db` for the current project. The closed-loop healer records completed verifier results. Exceptions, malformed results and unsuccessful synthesis contribute no votes. Callers must raise an exception for infrastructure failures and return a boolean and a message for a conclusive trial. A verifier pass describes that callback's result, not proof of general correctness.

Report a result manually after running the test. Use the same run ID for retries of the report. Each combination of context, patch and run ID counts once. A conflicting report is rejected. Use a fresh ID for a new test run.

```bash
synapse-hub lab heal feedback --error "ReceiptGridError after 3s" --module Grid --patch "readTotal()" --outcome pass --run-id ci-184
synapse-hub lab heal query --error "ReceiptGridError after 1s" --module Grid --json
```

If the next run fails, repeat the first command with `--outcome fail --run-id ci-185`. The next lookup withholds that patch until a later pass. A legacy `record-failed` entry continues to veto a matching repair. The response shows at most ten failed attempts while filtering against the full set. Agents can use MCP `query_memory_cache` with `error_signature` and the optional `module_name` (default `GLOBAL`). Pass the same `page_context` to the healer and the diagnosis.

## Consequences

- Match the exact module and diagnostic after normalizing line numbers and durations following “after”. Rank eligible patches by `(passes + 1) / (passes + failures + 2)`, then verifier passes and recency. This score orders suggestions. It is not a calibrated probability. Lookups never count as successes.
- The outcomes table stores hashes for the diagnostic context and run ID, and stores the proposed patch as text. Never submit secrets. The input filter rejects common credential patterns and patches above 4,096 UTF-8 bytes. Existing human-readable lesson storage is separate.
- Ignore outcomes aged 90 days or more. A new write removes expired evidence and retains at most 2,048 observations. Outcomes stay out of the shared cache and export. For separate projects inside one repository, set `SYNAPSE_PROJECT_ROOT` to the exact project directory before startup. If a global or custom cache is configured, put `--local` before `query` to read local outcomes.
- Set `SYNAPSE_REPAIR_LEARNING=0` to stop recording and reading outcomes. Existing legacy cache matches remain available. The feedback loop does not train model weights or run suggested code. Review and retest the suggestion.
- Run `python -m pytest tests/core/test_repair_learning.py tests/core/test_repair_replay.py` to replay controlled failures. These fixtures measure retrieval behavior only.
