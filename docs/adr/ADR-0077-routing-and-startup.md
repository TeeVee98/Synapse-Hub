<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0077 — Skill budgets and versioned startup measurements

## Context

A single total cap can hide a particularly expensive skill. Aggregate routing metrics also mix selection, workspace detection and presentation. CLI timing alone cannot show when an MCP client can actually discover tools.

## Decision

Keep workspace evidence, candidate ordering, pruning and report formatting separate. The estimator emits each full skill body's cost during its existing hydration pass. The router applies an optional positive integer ceiling to every candidate before applying the existing total cap.

```shell
python tools/core/rules_router.py . --task-type locator --skill-token-cap 4000 --json
```

The Python API accepts `route_rules(..., skill_token_cap=4000)`. Omitting the option keeps the previous selection policy. The report includes `skill_token_cap` and a `skill_context` entry for each candidate.

| Field | Meaning |
| --- | --- |
| `body_tokens` | Offline cost of the entire skill before pruning, including omitted skills |
| `source` | `file` for a local document or `estimate` for the missing-file fallback |
| `decision` | `selected`, `skill_cap` or `total_cap` |

A mandatory skill above the per-skill ceiling raises `TokenCapExceededError` even with `--allow-partial`. That switch only applies to the aggregate floor. A selected primary skill can receive a smaller allocation under the existing untyped total budget. Full-body sizes describe potential cost and cannot measure provider usage or actual billed savings.

## Startup evidence

Run the probe against trusted checkouts or unpacked Hub packages. Each root must contain the package manifest and both entry points. The default is the current checkout.

```shell
python scripts/benchmark_hub_startup.py --runs 10 --output startup.json ../previous-hub .
```

Each sample starts a fresh process with a temporary home and workspace, offline mode and host auto-sync disabled. CLI time covers Node startup through exit for `--version`. MCP time covers Python startup, initialization and the first valid nonempty `tools/list` reply over stdio. Both must match the root's package version. A failed probe exits nonzero without publishing a partial report.

Retain the JSON with each build. Compare the same OS, Python, Node and run count. The report keeps each root separately, including builds with identical version strings. P50 and P90 use nearest rank in milliseconds. File-system caches, background load and installed dependencies can affect results. These measurements exclude npm downloads, agent UI startup and provider latency.

## Compatibility

`python -m pytest tests/core/test_host_sync.py` exercises local to npx to local transitions under a temporary home. Codex uses TOML, Claude Code, Cursor and Windsurf use JSON, and Antigravity uses the installed plugin, agent catalog and ownership metadata. The tests preserve independent server entries. Live desktop applications and external registry availability are outside this contract.
