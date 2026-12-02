<!--
SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
SPDX-License-Identifier: MIT
Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0047: Safe End-User Release Notifications, Ownership Boundaries, and Detached Lease Protocol

- **Decision date:** 2026-12-01
- **Status:** Accepted (DoD Certified)
- **Plan:** `.synapse/plans/deliver-safe-end-user-release-notifications-veri-2.md`

## Context

When Synapse Hub publishes new releases to PyPI, npm, or GitHub, end-user installations run across diverse hosts (`git clone`, `npm -g`, project-local `node_modules`, ephemeral `npx`, `pip`/`pipx`/`uv`, Antigravity/Claude session hooks, MCP servers, Native Node.js fallback CLI, and the VS Code extension). Silent background upgrades without install-ownership verification or user consent risk overwriting local edits, corrupting pinned project lockfiles, mixing incompatible host/CLI versions, or blocking interactive workflows on network I/O.

## Decision

1. **Owner-Scoped Shared Cache & Atomic Directory Leases:**
   - Persist per-installation release observations at `~/.agent_memory/update_cache.<sha256[:24]>.json`, keyed by canonical normalized `realpath` of the owning installation directory.
   - Coordinate concurrent refresh (180s TTL) and apply (600s TTL) across Python and Node.js runtimes using identical atomic staged directory renames (`update_cache.<digest>.refresh` and `update_cache.<digest>.apply`) with bounded mtime reclamation.
2. **Non-Blocking Interactive Reads & Explicit Upgrade Consent:**
   - Interactive entrypoints (CLI status checks, SessionStart hooks, MCP `initialize`, Native Node.js `lint`/`fix`/`doctor`, and VS Code `activate`) read cached `ReleaseStatus` locally without network stalls and emit concise, deduplicated upgrade guidance.
   - Detached refresh workers run strictly asynchronously with stdio detached so JSON-RPC (`stdout`) and interactive exit codes are never disrupted.
   - Silent self-upgrades only proceed when `SYNAPSE_AUTO_UPDATE=1` is explicitly opted in, cached observations are fresh (`not stale`), and the installation owns itself cleanly.
3. **Install-Ownership & Workspace Trust Boundaries:**
   - Reject automatic upgrades (`MANUAL_REQUIRED`) for ephemeral `npx`, pinned workspace `node_modules`, and non-owning global plugin or workspace targets, guiding users to the matching channel command instead of falling back to `npm install -g`.
   - Enforce workspace trust (`vscode.workspace.isTrusted === false`) in VS Code and path validation (`_validate_safe_path`) in MCP background asset reconciliation.
   - Reconcile managed skills/bridges/plugins exclusively via baseline-hash-verified `_OwnedAssets` and git hooks bound via local `git config` (`synapse.setupScript`, `synapse.python`), preserving user customizations cleanly.

## Consequences

- Python, Node.js, MCP, packaging, and editor clients share one interoperable cache/lease contract with zero external dependencies.
- Release notifications remain non-intrusive, deterministic under offline/firewalled environments, and verifiable across clean wheel and npm tarball distributions without performing live external releases.
