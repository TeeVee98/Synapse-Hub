<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0089: Hybrid Synapse Computer Use Engine (Branch B v2.0)

- **Status:** Accepted for local implementation (on branch `develop`)
- **Date:** 2026-12-23
- **Deciders:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Related:** [ADR-0071](ADR-0071-runtime-artifact-containment.md), [ADR-0088](ADR-0088-global-knowledge-network.md)

## Context

Synapse Hub needs optional Skydive-style Computer Use capabilities—live visible browser automation, macOS desktop control, Vietnamese voice command routing, and visual/AX self-healing—without inflating core dependencies (`dependencies = []`), weakening security gates, scraping subscription tokens, or duplicating Freefall's monolithic Python brain (`brain/loop.py`).

## Decision

Adopt **Branch B: Hybrid Sidecar + Visible Playwright + Subscription CLI Brains**:

1. **Zero-dependency core preserved:** Keep `dependencies = []` in `pyproject.toml`. Optional extras (`computer-use` for `Pillow>=10.0.0`, `voice` for `sounddevice>=0.5.0`) stay strictly optional. Loopback WebSocket communication with Freefall's compiled macOS `freefall-client` uses pure-stdlib RFC 6455 framing with zero mandatory `websockets` package.
2. **Dual execution hands behind a deterministic ladder:** Route actions in order `instant -> cli_api -> playwright -> appium -> desktop_ax -> visual_som -> coordinate`. Web and API tasks never drop down to raw OS pixel clicking when deterministic DOM or API paths exist.
   - **Web Hand:** Visible Playwright browser (`headless=False`, persistent profile) driven through a lightweight Node.js stdio JSON-RPC bridge (`playwright_bridge.mjs`) injecting `tools/browser_helpers.js`.
   - **macOS Desktop Hand:** Freefall's compiled `freefall-client` sidecar bound over `127.0.0.1` WebSocket with `>BdI` binary framing and bidirectional HMAC-SHA256 `owner_proof` single-use nonces.
3. **Zero-API-key subscription quota delegation:** Support `host_mcp` pass-through (Antigravity, Claude Code, Codex host quotas) and locked-down official `codex` / `claude` CLI subprocesses (`shell=False`, stripped `*_API_KEY` env vars, zero credential reading/copying). Login, 2FA, and CAPTCHA screens always pause cleanly as `needs_human`.
4. **Fail-closed safety, privacy, and Truth Anchor locks:** Default `computer_use.enabled = false` and `default_mode = "dry-run"`. Missing password mask or kill-switch capabilities fail closed; Wayland downgrades to `read-only`; external bug comments require preview confirmation; locator healing forbids assertion mutation (`CU_E010_ASSERTION_MUTATION_FORBIDDEN`).
5. **Selective MIT reuse & provenance:** Credit Freefall and `aievolutionpl/Voice-control-agent` in `NOTICE` for selective adaptations (VAD/early transcript logic, coordinate mapping, OS deny rules). Reject porting Freefall's `brain/loop.py`, `server/session.py`, CPU-only `local_speech.py`, `point/dexter.py`, and `FreefallApp` SwiftUI shell.
6. **Vietnamese voice pipeline fixes:** Forward `language="vi"` and bilingual QA vocabulary `initial_prompt` explicitly to pluggable STT backends and match Unicode/NFC Vietnamese accessibility labels.
7. **P3 deferred:** Windows/Linux Wayland runtime hardening, Tree-of-Thoughts Desktop Exploratory Runner, and custom Tauri/VS Code HITL UI panels are deferred until post-MVP real-model benchmark sign-off.

## Consequences

- **Positive:** Preserves Synapse Hub's zero-dep core, default 8-tool MCP surface, and Red/Green HMAC receipts; delivers fast deterministic routing (`<50ms`), strict security containment, and zero-API-key live QA workflows.
- **Negative / Trade-offs:** Sidecar desktop actions require an external compiled `freefall-client` binary on macOS; Node.js Playwright bridge relies on a locally installed `playwright` package when running live web sessions.
- **Rollback:** Set `computer_use.enabled = false` or revert `develop` commits without affecting `main` or core Hub functionality.
