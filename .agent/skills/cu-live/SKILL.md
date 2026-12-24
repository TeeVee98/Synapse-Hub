---
name: cu-live
version: 1.0.0
category: test_automation_and_execution
description: "Autonomous in-chat Computer Use QA workflow using the host agent's own quota (zero API keys): drive a warm visible Chrome window via synapse_cu_browser_* MCP tools or `cu session` CLI until every goal and test assertion passes."
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---

<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# /cu-live (Autonomous Host-Quota Computer Use QA Loop)

> **Core Objective:** Let the user issue natural-language web or desktop QA goals directly inside chat while the host agent (Antigravity, Claude Code, Codex) executes every step autonomously using its own subscription quota — zero API keys, zero terminal commands required from the user.

## 1. Preferred Fast Transport

1. **If `synapse_cu_browser_*` MCP tools are available**, call them directly (`0` subprocess overhead):
   - `synapse_cu_browser_open`
   - `synapse_cu_browser_observe`
   - `synapse_cu_browser_act`
   - `synapse_cu_browser_close`
2. **Otherwise**, drive the persistent loopback warm Chrome daemon via `python3 -m tools.core.cli cu session`:
   - `python3 -m tools.core.cli cu session open --url "<url>" --json`
   - `python3 -m tools.core.cli cu session observe --json`
   - `python3 -m tools.core.cli cu session act --steps-json '[...]' --mode drive --json`
   - `python3 -m tools.core.cli cu session close --json`

Always keep the browser session warm across turns until the user goal is verified complete, then close it cleanly.

## 2. Autonomous Observe -> Batch -> Verify Loop

1. Open the target URL in visible Chrome (`headless=false` by default).
2. Observe live `@e1..@eN` element references, `aria_snapshot`, `console_errors`, and `network_errors`.
3. For simple unambiguous EN/VI commands, prefer exact `@eN` refs returned by `observe`.
4. Batch consecutive deterministic steps (up to 8 per call) and always append `assert_text` or `assert_url` verification steps before declaring success.
5. Re-observe after any failure or state transition; inspect `screenshots` when visual confirmation helps.
6. Continue iterating autonomously until every requested goal or `.md`/`.xlsx` test case passes, or a hard safety gate pauses execution.

## 3. Hard Safety & Truth Anchor Boundaries

- **Login / 2FA / CAPTCHA:** If `challenge_detected` is non-null (`status == "needs_human"`), pause immediately and ask the user to complete verification directly in the visible Chrome window. Never bypass bot checks or anti-bot challenges.
- **External comments / posts / submissions:** When `act` returns `status == "needs_human"` with `bug_draft`, show the exact redacted preview to the user and wait for explicit confirmation before re-running with `--confirm-external` (`confirm_external: true`).
- **Truth Anchor (zero fake passes):** Report failed assertions, console errors, and HTTP `>= 400` responses honestly with screenshot evidence and `evidence_chain_valid`.
- **Clean shutdown:** Always call `close` when finished so no orphaned Chrome process stays running.
