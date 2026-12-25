<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0092: Synapse Studio Live Parity Architecture on macOS (Branch C)

- **Status:** Accepted for phased local implementation (branch `feat/studio-live-parity`)
- **Date:** 2026-12-25
- **Deciders:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Extends:** [ADR-0089](ADR-0089-hybrid-synapse-computer-use-engine.md), [ADR-0090](ADR-0090-qa-desktop-workflows.md)
- **Related:** [ADR-0071](ADR-0071-runtime-artifact-containment.md)

## Context

[ADR-0089](ADR-0089-hybrid-synapse-computer-use-engine.md) introduced Synapse Hub's hybrid Computer Use engine (`dependencies = []`, deterministic-first ladder, zero-API-key subscription CLIs, fail-closed safety), and [ADR-0090](ADR-0090-qa-desktop-workflows.md) established the thin desktop workflow adapter architecture inside the existing Tauri shell (`desktop/service.py` offline vault, `desktop/workspace.py` AI/browser worker, `desktop/qc_project.py` consented project runner).

To achieve interactive accuracy, control fidelity, and end-to-end speed on macOS matching or beating the local FlashCUA Live build (`/Applications/Live.app`, `dev.openlive.mac`, plus local `FlashCUA` bridge revision `963db43d376a270ca5e14d1bdd87da684d288d15`), Synapse Studio needs:

1. Persistent native macOS Accessibility, input dispatch, window capture, global stop hotkey, and floating nonactivating panel without repeated JXA subprocess spawning (baseline empty JXA call median observed at 27.57 ms).
2. Strict identity binding (`TargetIdentity`, `WindowBinding`, `FrameStamp`, `DispatchTicket`) so stale refs, UI mutations, or PID reuse can never retarget an action or produce a false success verdict.
3. Scoped persistent provider sessions (`codex app-server --stdio` and hardened `agy stream-json`) without permission bypasses or silent provider switches.
4. A reproducible, independent paired benchmark harness (`benchmarks/computer_use/live_parity.py`) separating real provider invocations from simulator/blocked trials.

## Decision

Adopt **Branch C: Reuse Synapse Hub with a Persistent Native macOS Helper (`LiveHelper`)**:

1. **Reuse-first ownership:** Extend existing Hub entry points rather than creating a second planner, tool registry, vault, WebSocket server, or standalone app:
   - `desktop/src-tauri/src/workspace.rs` and `desktop/workspace.py`: single persistent workspace worker.
   - `tools/computer_use/chat_ui.py` and `tools/computer_use/_chat_ui_exec.py`: single session, pause/resume/redirect/stop, confirmations, and evidence propagation.
   - `tools/computer_use/instant_launcher.py`, `tools/computer_use/fast_compiler.py`, `tools/computer_use/grounding/ax_matcher.py`: deterministic EN/VI discovery and routing.
   - `tools/computer_use/drivers/native_desktop_driver.py` (+ `_native_desktop_helpers.py`), `live_browser_driver.py`, `playwright_bridge.mjs`: ActionDriver and Web DOM authority.
   - `tools/computer_use/live_operator.py`, `planner_cli.py`, `policy_guard.py`, `killswitch.py`, `evidence_collector.py`, `coordinate_mapping.py`, `grounding/visual_healer_bridge.py`: safety, planning, and verification invariants.
   - `tools/computer_use/voice/vad.py` and `voice/stt_providers.py`: bilingual Vietnamese/English speech pipeline with reviewable confirmation before commit.
2. **Private framed child helper (zero new network listeners):** Compile `desktop/mac/{LiveHelper,AXSession,WindowCapture,LivePanel}.swift` using `swiftc` and Apple frameworks only during macOS staging. Communicate over bounded private stdin/stdout envelopes (`64 KiB` control, `4 MiB` masked crop, 1 pending input, 2 image buffers, 128 coalesced status messages, non-droppable priority stop). Keep zero-dependency core (`pyproject.toml` `dependencies = []`) and preserve Windows, Linux, CLI, MCP, and JXA reduced fallback paths.
3. **Pinned reference & baseline integrity:** Pin the Hub baseline SHA (`69185328` incorporating the coherent `native_desktop_driver.py` / `_native_desktop_helpers.py` refactor), FlashCUA commit `963db43d376a270ca5e14d1bdd87da684d288d15`, the 5 local FlashCUA overlay file SHA-256 digests (`live/providers.py`, `live/local_bridge.py`, `live/start_local.sh`, `live/mac/Sources/Live/App.swift`, `live/mac/Sources/Live/Hands.swift`), `/Applications/Live.app/Contents/MacOS/Live` digest (`60f7e929...`), `Info.plist` (`dev.openlive.mac`, executable `Live`), `liblivenet.dylib` digest (`63f833ca...`), and OS TCC grant state. Reject clean upstream clones, drifted signatures, remote paths, and unrecorded provider/model switches.
4. **FlashCUA lessons & explicit rejections:**
   - Adopt selectively (independent Hub implementations): event-loop persistent helper, `mark` event tagging to exclude agent input from global StopKey, explicit `flagsChanged` modifier release (`letGo`), nonactivating floating `NSPanel` with capture exclusion and focus return, newest-frame 32px tile delta diffing, and persistent scoped `codex app-server --stdio` / `agy stream-json` streaming.
   - Reject explicitly: reference network listener, `--dangerously-skip-permissions`, broad `--add-dir` grants, silent provider fallback, stale timeout frame returns, prose wrapped as `done!`, and automatic TCC prompting or mutation.
5. **Attribution & Licensing Guard:** Preserve MIT copyright notices crediting **Thế Vị (@TeeVee98)** across all Hub files. Keep FlashCUA strictly read-only as an external reference benchmark target; never modify `/Applications/Live.app` or FlashCUA sources. Add scoped provenance notes before adapting any third-party source verbatim.
6. **Non-negotiable Acceptance Gates:** Accuracy (100% first-target and independently verified completion on unambiguous cases, zero unintended inputs, zero duplicate effects, zero false QA passes, zero stale actions) and speed (`p50` and `p95` candidate minus Live `<= 0 ms` with one-sided 95% upper confidence bound `<= 0 ms` per stratum via 10,000 paired block bootstrap resamples) are simultaneous requirements. Missing prerequisites or incomplete cohorts must be reported honestly as `HOLD`, never fabricated as `PASS`.

## Consequences

- **Positive:** Single Studio authority and QA evidence chain; native macOS responsiveness without JXA spawn overhead; strict zero-dependency core; cross-platform Windows/Linux parity preserved.
- **Negative / Trade-offs:** Requires `swiftc` on macOS for helper compilation and macOS-specific native mutation tests (M15, M17, M19, M30) alongside Rust (`cargo test` at M31) and packaging smoke checks (M34).
- **Rollback:** Apply reverse per-milestone patches (`git apply --reverse .synapse/runtime/live-parity/rollback/M<k>.patch`), withdraw affected helper capabilities to legacy reduced paths, keep installed user bundles untouched, and never restore expired grants or pending actions.

## Continuation M39-M61: Shared Hub Computer Use Runtime

- **Owner & Isolation:** Branch `feat/studio-live-parity` in the existing dedicated worktree only; single-agent sequential `/solo`; no parallel writers, merges, pushes, releases, or edits to `main`, `FlashCUA`, or `/Applications/Live.app`.
- **Pinned Digests:**
  - Original Studio v1 plan SHA-256: `86efd2115c57cf6ea5586a85eeb75fc5ffb23340d37ea1f3deb33346168d8251` (M1-M38 preserved; M38 recorded as `HOLD` in `.synapse/runtime/live-parity/acceptance.json`).
  - Continuation plan SHA-256: `c7666fc44ea23b225228800d96355e67fb8bd9731e5c2e444312158341d766ba` (M39-M61 tracked separately under `.synapse/runtime/hub-cu-live/`).
  - Extension baseline commit: `222b984777074d131eb8bf8a27415ede7b2715ea`.
- **Authorization & Defaults:** Default `computer_use.enabled = false`, MCP live tools opt-in only, `/solo` never infers desktop authority from plans or titles, and npm packaging stays strictly inside existing P2 limits (`3,500,000` packed, `12,000,000` unpacked, `800` files) with zero new dependencies.
- **Inherited Gaps Verified at M39:** `cli_desktop_uses_freefall`, `mcp_observe_uses_freefall`, `solo_surface_unwired`, `npm_missing_cu_runtime`, and `m38_verdict_hold`. Routing success alone cannot clear gaps without independent effect verification.
- **Closure Status (M39-M61):** All 23 extension milestones are implemented under `.synapse/runtime/hub-cu-live/` with:
  - Shared runtime contract (`tools/computer_use/runtime.py`), scoped lease registry, Studio/CLI/MCP/explicit-`/solo` convergence, and `cu-live` v2.0.0 skill.
  - Native macOS Swift helper wiring (`observe_ax`, `latest_frame`, `action`, `panel`, `stop`) verified with `swiftc` 100% mutation receipts (`M42`–`M45`).
  - Deterministic offline `tools/core/cu_runtime.tar.xz` payload + lossless JSON whitespace compaction in `prepack`/`postpack` passing P2 budget (`800/800` files, `11.84 MB` unpacked, `3.22 MB` packed), lazy SHA-256 `0o700` cache materializer (`tools/__init__.py`), and verified empty-client offline install (`--ignore-scripts`, bin, `npx`, stdio MCP, zero checkout fallback, corrupt refusal).
  - Joint acceptance verdict remains honestly **`HOLD`** in `.synapse/runtime/hub-cu-live/acceptance.json` until the 11,200-pair disposable-Mac live holdout, TCC grants, and Codex/Antigravity live quota are provisioned.
