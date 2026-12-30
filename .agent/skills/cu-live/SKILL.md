---
name: cu-live
version: 2.0.0
category: test_automation_and_execution
description: "Autonomous in-chat Computer Use QA workflow using the host agent's own quota (zero API keys): drives the shared Hub browser and desktop runtime via opt-in synapse_cu_* MCP tools or installed agent-qa cu CLI until every goal and assertion is independently verified."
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

# /cu-live (Autonomous Shared Hub Computer Use QA Loop)

> **Core Objective:** Let the user issue natural-language web or desktop QA goals directly inside chat (without requiring Synapse Studio to be open) while the host agent (Antigravity, Codex, Claude Code, Cursor) drives the shared Hub runtime safely using its own quota — zero API keys and zero parallel worker spawning.

## 1. Preferred Transport Order (Single Shared Runtime)

1. **Preflight readiness:** Run `agent-qa cu doctor --json` (or `synapse_cu_doctor` when enabled) to inspect actual CLI availability, optional packages, `native_helper` status, and OS permission remediation hints. Never claim unsupported capabilities or prompt TCC automatically.
2. **Preferred — explicitly enabled scoped MCP tools** (zero subprocess overhead, default-off until host enables them):
   - Web warm session: `synapse_cu_browser_open`, `synapse_cu_browser_observe`, `synapse_cu_browser_act`, `synapse_cu_browser_export_playwright`, `synapse_cu_browser_close`
   - Shared live/desktop/testcases: `synapse_cu_observe`, `synapse_cu_live_run`, `synapse_cu_run_testcases`, `synapse_cu_comment_bug_draft`, `synapse_cu_policy_check`, `synapse_cu_select_surface`
3. **Fallback — installed Hub CLI** (works headless from any client directory with Studio closed):
   - Web warm session: `agent-qa cu session open --url "<url>" --json` (add `--headless --storage-state "<path>"` to reuse saved auth state; save current auth state with `agent-qa cu session save-state --out "<path>" --json`), `observe --json`, `act --steps-json '[...]' --mode drive --json`, `close --json`
   - Shared live / desktop: `agent-qa cu observe --app "<app>" --json`, `agent-qa cu live --goal "<goal>" --desktop-app "<app>" --mode dry-run --json` (add `--surface freefall` only when a loopback sidecar is explicitly opted in)
   - Never rely on source-relative checkout paths or repo-local imports in client instructions.

Keep the authorized session warm across turns until the user goal is verified complete, then close it cleanly.

## 2. Autonomous Observe -> Verify -> Act -> Confirm Loop

1. Confirm explicit user authorization and scope (`computer_use.enabled` stays `false` by default; `/solo` requires explicit `--cu-opt-in --cu-goal`).
2. Prefer deterministic routes (`instant`, `cli_api`, DOM/Playwright for web, native AX for desktop) before scoped visual grounding.
3. Observe fresh `@eN` / `@axN` element references, `aria_snapshot`, `console_errors`, `network_errors`, or window identity before acting.
4. Batch consecutive low-risk steps (up to 8 per call) and verify outcomes using independent postconditions (`assert_text`, `assert_url`, external state, or digest) before reporting completion.
5. Re-observe immediately on state changes, ambiguity, or errors; halt and inspect `screenshots` when visual confirmation helps.
6. Safe resumption requires a matching scope/owner, fresh observation hash, and explicit resume confirmation — never replay uncertain writes.

## 3. Hard Safety, Cancellation & Truth Anchor Boundaries

- **Login / 2FA / CAPTCHA:** If `challenge_detected` is non-null (`status == "needs_human"`), pause immediately and ask the user to complete verification directly. Never bypass bot checks or anti-bot challenges.
- **External comments / posts / submissions:** Show the exact redacted preview (`bug_draft`) and wait for explicit confirmation before re-running with `--confirm-external` (`confirm_external: true`).
- **Global Stop & Cancellation:** Honor immediate stop (`Esc`, `cancel`, `StopBarrier`, or MCP request cancellation), release held inputs, and reject late replies.
- **Truth Anchor (zero fake passes):** Report missing helpers, denied OS permissions, failed assertions, console errors, and HTTP `>= 400` responses honestly with `evidence_chain_valid`.
- **Clean shutdown:** Always call `close` when finished so no orphaned browser or helper process stays running.
