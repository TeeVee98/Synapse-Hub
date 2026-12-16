<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0062: MCP 2025/2026 Server Upgrade (Resources, Native Prompts & Stdlib Streamable HTTP Transport)

- **Status:** Accepted (DoD Certified)
- **Date:** 2026-12-13
- **Author:** Thế Vị (@TeeVee98)
- **Related:** [ADR-0054](./ADR-0054-zero-cycle-strict-typing-hermetic-supply-chain.md), [ADR-0055](./ADR-0055-zero-waiver-strict-mypy-80pct-coverage-nesting-ceiling.md), [ADR-0058](./ADR-0058-cli-cold-start-latency-fast-path-and-lazy-dispatch.md)

## Context

`tools/mcp/mcp_server.py` (1,033 LOC, `fan_in=25`, `transitive_fan_in=52`) previously exposed only MCP Tools over stdio with a hardcoded `"2024-11-05"` protocol version. Modern AI IDEs and remote agent hosts (Claude Desktop, Cursor, Windsurf, Google Antigravity, OpenAI Codex, Docker, and GitHub Codespaces) increasingly rely on three MCP 2025/2026 capabilities:

1. **MCP Resources (`resources/list`, `resources/templates/list`, `resources/read`)** to fetch curated repository knowledge (`skills_index.json`, 51 skills, 15 personas/specialists, `PROJECT_HEALTH_REPORT.md`, and local ROI telemetry) on demand via standardized URIs.
2. **MCP Prompts (`prompts/list`, `prompts/get`)** to invoke native workflows (`/solo`, `/super-plan`, `/manual`, `/review`, `/debug`, `/ship`, `/teamwork`) directly over the protocol without maintaining copy-pasted per-IDE bridge files.
3. **Streamable HTTP Transport (`--transport http`)** to serve MCP endpoints in containers, Codespaces, and remote agent topologies where stdio pipes are impractical.

At the same time, Synapse Hub enforces strict zero-dependency core packaging (`pyproject.toml::dependencies = []`), zero circular imports (`ADR-0054`), zero-waiver strict `mypy` and `bandit` (`ADR-0055`), and backward compatibility with all 25 existing callers and `2024-11-05` stdio clients.

## Decision

1. **Facade-Preserving Zero-Cycle Decomposition (Branch B — Clean Architecture):**
   - Created `tools/mcp/mcp_resources.py`: strictly allowlisted `synapse://` URI catalog & reader exposing 51 skills, 15 personas/specialists, live workspace `PROJECT_HEALTH_REPORT.md` (with graceful missing-file fallback), and 100% local ROI + skill telemetry (`analyze_git_roi_history` + `get_telemetry_summary`), with cursor pagination, RFC 6570 templates, UTF-8 byte capping, and symlink-escaping/traversal rejection (`-32602`/`-32002`).
   - Created `tools/mcp/mcp_prompts.py`: catalog and sanitized renderer for all 7 native workflows (`solo`, `super-plan`, `manual`, `review`, `debug`, `ship`, `teamwork`) backed by `.agent/skills/<name>/SKILL.md` with argument length/type/path validation.
   - Created `tools/mcp/mcp_http_transport.py`: 100% Python stdlib (`http.server.ThreadingHTTPServer`) Streamable HTTP server implementing `POST /mcp`, `DELETE /mcp`, `GET /mcp -> 405` (per MCP 2025-03-26 spec), `GET /healthz`, thread-safe TTL/LRU `Mcp-Session-Id` store, JSON-RPC batch dispatch, `202 Accepted` for notifications, and `Accept: text/event-stream` SSE response framing.
2. **Fail-Closed HTTP Security Posture:**
   - Defaults to loopback `127.0.0.1:8765` (Bandit-clean, zero skips).
   - Refuses non-loopback bind (e.g., `0.0.0.0`) at startup unless a Bearer token (`>= 16` chars, verified via `hmac.compare_digest`) is supplied via `--auth-token` or `SYNAPSE_MCP_AUTH_TOKEN`.
   - Enforces DNS rebinding defense via both `Origin` and loopback `Host` header validation (`403 Forbidden`), supports browser/Codespaces CORS preflight (`OPTIONS /mcp`), validates inbound `MCP-Protocol-Version` headers (`400 Bad Request` on unsupported versions), and caps HTTP request bodies at `1 MiB` (`413 Payload Too Large`).
3. **Protocol Negotiation, Tool Annotations, Completions & Meta-MCP Parity:**
   - Updated `tools/mcp/mcp_server.py` with `negotiate_protocol_version` supporting `("2025-06-18", "2025-03-26", "2024-11-05")`, advertising `tools`, `resources`, `prompts`, and `completions` capabilities, attaching MCP 2025 tool safety `annotations` (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) across all tools, handling `completion/complete` (`ref/resource` and `ref/prompt`), parsing `--transport/--host/--port/--auth-token/--allowed-origins`, and exposing `main()`.
   - Synchronized `tools/mcp/synapse_meta_mcp.py` (`SynapseMetaMCPServer`) to MCP 2025/2026 parity (reusing `mcp_resources`, `mcp_prompts`, `mcp_http_transport`, `completion/complete`, and ultra-lean tool `annotations` within Gate 11's `< 350`-token cap) and exposed port `8765` in `Dockerfile`.
   - Kept `run_stdio_server(runtime_config=None)` 100% backward-compatible, kept `tools/mcp/__init__.py` PEP 562 lazy-loaded (zero cold-start regression), and rewired `tools/core/cli_specs.json::registry.cmd_mcp_serve` from `run_stdio_server` to `main`.

## Consequences

- **Positive:** AI IDEs and remote containers gain first-class MCP Resources, native workflow Prompts, and hardened Streamable HTTP without adding a single external Python dependency or breaking any legacy stdio client.
- **Negative / Cost:** Server-initiated push over `GET /mcp` SSE is intentionally disabled (`405 Method Not Allowed`) to keep stdlib threading bounded and leak-free; `POST /mcp` still supports `Accept: text/event-stream` per the MCP 2025-03-26 specification.
- **Revisit Trigger:** Re-evaluate adding persistent server-push SSE subscriptions (`resources.subscribe = true`) if real-time file-watcher notifications become required by IDE clients.

## Empirical Verification

- `python3 -m pytest tests/mcp/test_mcp_resources.py tests/mcp/test_mcp_prompts.py tests/mcp/test_mcp_http_transport.py tests/mcp/test_mcp_unified_server.py tests/mcp/test_mcp_inline_cap_and_compat.py tests/lint/test_gepa_and_mcp_reasoning.py tests/mcp/test_mcp_scope_consent.py tests/core/test_domain_packages.py -q`: All passing.
- Dynamic mutation testing (`tools/orchestration/solo_runner.py --mutation`): `mcp_resources.py` `100.0%`, `mcp_prompts.py` `80.0%`, `mcp_http_transport.py` `95.0%`, `mcp_server.py` (diff-scoped) `100.0%`.
- `python3 -m mypy tools/mcp/mcp_resources.py tools/mcp/mcp_prompts.py tools/mcp/mcp_http_transport.py tools/mcp/mcp_server.py tools/mcp/__init__.py`: Strict mode `0` issues.
- `python3 tools/lint/cli_schema_sentinel.py --check --json`, `python3 tools/lint/infer_linter.py tools/mcp/`, `python3 tools/orchestration/solo_runner.py --purple --json`, and `python3 tools/core/verify_all.py --mode hub --tier impact`: Verified green.
