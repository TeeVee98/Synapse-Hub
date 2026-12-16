# Model Context Protocol (MCP) Server Setup Guide — Synapse Hub

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Introduction

Synapse Hub provides a standard **Model Context Protocol (MCP 2025/2026)** server supporting **MCP Tools**, **MCP Resources** (`synapse://...`), **MCP Prompts** (`/solo`, `/super-plan`, `/manual`, `/review`, `/debug`, `/ship`, `/teamwork`), and both **stdio** and **Streamable HTTP (`--transport http`)** transports. It negotiates protocol versions (`2025-06-18`, `2025-03-26`, and backward-compatible `2024-11-05`) with Cursor, Claude Desktop, Claude Code, Windsurf, Google Antigravity, OpenAI Codex, Docker, and GitHub Codespaces.

### Core 5 MCP Tools (Tier-S Standard):

| Tool Name | Capability Description | Input Parameters |
|---|---|---|
| `synapse_lint` | Runs static defect sentinel and AST analyzer catching fake passes, static sleeps, empty catches. | `target_path`: file or directory path. |
| `synapse_verify` | Validates the 11 Definition-of-Done (DoD) Quality Gates with pre-flight integrity check. | `repo_path`: repository root path (default: CWD). |
| `synapse_mutate` | Executes AST micro-mutation testing measuring test assertion sensitivity against bugs. | `test_file`: test file path, `sample_rate`: sample rate (0.0-1.0). |
| `synapse_distill_logs` | Distills noisy test logs (>500 lines) into a token-efficient root cause summary. | `log_path`: path to log file. |
| `synapse_security_scan` | Audits Python/NPM dependencies and credentials in fail-closed strict mode. | `repo_path`: repository directory, `strict`: boolean (default: true). |

---

## 2. 1-Minute Quick Setup Guides

### 2.0 Zero-Touch 1-Command Auto-Sync Across All AI Hosts (Recommended)

Instead of manually editing config files for Codex, Antigravity, Claude Code, Cursor, or Windsurf, run a single command to auto-detect installed AI hosts and non-destructively synchronize global rules, skills, and MCP server entries:

```bash
# Read-only drift check across installed AI hosts
npx @teevee98/synapse-hub sync-hosts --check

# Preview changes without modifying disk
npx @teevee98/synapse-hub sync-hosts --dry-run

# Synchronize all detected AI hosts automatically
npx @teevee98/synapse-hub sync-hosts

# Remove Synapse-managed global assets while preserving personal settings
npx @teevee98/synapse-hub sync-hosts --uninstall
```

Once configured, Synapse Hub automatically refreshes stale global host assets in the background on `git pull` inside the Hub checkout, after `agent-qa update`, and during deferred MCP server startup (opt out via `SYNAPSE_AUTO_SYNC_HOSTS=0`).

### 2.1 Cursor IDE (`.cursor/mcp.json`)

Create or update `.cursor/mcp.json` in your project root or user config:

```json
{
  "mcpServers": {
    "synapse-hub": {
      "command": "node",
      "args": ["bin/agent-qa.js", "mcp"],
      "env": {
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

*Or invoke Python directly:*

```json
{
  "mcpServers": {
    "synapse-hub": {
      "command": "python",
      "args": ["tools/mcp/mcp_server.py"],
      "env": {
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

---

### 2.2 Claude Desktop (`claude_desktop_config.json`)

- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "synapse-hub": {
      "command": "python",
      "args": ["D:/Synapse Hub/tools/mcp/mcp_server.py"],
      "env": {
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

---

### 2.3 Windsurf (`~/.codeium/windsurf/mcp_config.json`)

```json
{
  "mcpServers": {
    "synapse-hub": {
      "command": "npx",
      "args": ["@teevee98/synapse-hub", "mcp"]
    }
  }
}
```

---

### 2.4 Google Antigravity

In plugin manifest or IDE settings (`antigravity.config.json`):

```json
{
  "mcpServers": {
    "synapse-hub": {
      "command": "python",
      "args": ["tools/mcp/mcp_server.py"]
    }
  }
}
```

---

### 2.5 OpenAI Codex (`.codex/config.toml` / `~/.codex/config.toml`)

**Option 1 — 1-click project bootstrap (recommended):**
Run inside any target project to automatically generate `AGENTS.md`, `.codex/config.toml` (MCP), and export Synapse skills into `.agents/skills/`:

```bash
npx @teevee98/synapse-hub setup --target . --ide codex
```

**Option 2 — Manual configuration in `~/.codex/config.toml` (Client Mode via `npx`):**

```toml
[mcp_servers.synapse-hub]
command = "npx"
args = ["-y", "@teevee98/synapse-hub", "mcp"]
# Windows note: if Codex cannot resolve `npx` on PATH, set command = "npx.cmd"

[mcp_servers.synapse-hub.env]
PYTHONIOENCODING = "utf-8"
SYNAPSE_MODE = "client"
```

*Or register via Codex CLI / run directly from a local Hub checkout:*

```bash
codex mcp add synapse-hub -- npx -y @teevee98/synapse-hub mcp
```

```toml
# Local Synapse Hub repository (.codex/config.toml):
[mcp_servers.synapse-hub]
command = "python"
args = ["tools/mcp/mcp_server.py"]

[mcp_servers.synapse-hub.env]
PYTHONIOENCODING = "utf-8"
SYNAPSE_MODE = "hub"
```

---

## 3. MCP 2025/2026 Resources, Prompts & Streamable HTTP

### 3.1 MCP Resources (`resources/list`, `resources/templates/list`, `resources/read`)

AI IDEs and agents can read Synapse Hub knowledge assets and live workspace telemetry directly over allowlisted `synapse://` URIs:

| Resource URI / Template | MIME Type | Description |
|---|---|---|
| `synapse://skills/index` | `application/json` | Catalog of all 51 QA skills and routing triggers (`skills_index.json`). |
| `synapse://skills/{skill_id}` | `text/markdown` | Full `SKILL.md` guide for any indexed skill (e.g. `synapse://skills/mcp-server-and-bridge-qa`). |
| `synapse://personas/index` | `application/json` | Catalog of all 15 personas/specialists and FSM stages (`agents_manifest.json`). |
| `synapse://personas/{persona_id}` | `text/markdown` | Full protocol markdown for any persona or specialist (e.g. `synapse://personas/orchestrator`). |
| `synapse://reports/health` | `text/markdown` | Live workspace `PROJECT_HEALTH_REPORT.md` (graceful guidance when not yet generated). |
| `synapse://telemetry/roi` | `application/json` | 100% local Executive ROI metrics + skill telemetry summary (zero network calls). |

### 3.2 MCP Prompts (`prompts/list`, `prompts/get`)

Invoke Synapse Hub's 7 native workflows directly from Claude Desktop, Cursor, Windsurf, or Antigravity without copy-pasting bridge files:

- `solo` (`task` required, `plan_path`, `files`)
- `super-plan` (`task` required, `files`, `profile`: `code|manual`)
- `manual` (`spec_path` required, `scope`)
- `review` (`target`, `plan_path`)
- `debug` (`symptom` required, `trace_path`)
- `ship` (`plan_path`, `scope`)
- `teamwork` (`plan_path` required, `max_workers`: `1..8`)

### 3.3 Streamable HTTP Transport (`--transport http` — Docker, Codespaces & Remote Agents)

Run the zero-dependency Python stdlib Streamable HTTP endpoint (`POST /mcp`, `DELETE /mcp`, `GET /healthz`):

```bash
# Local loopback (127.0.0.1:8765)
python tools/mcp/mcp_server.py --transport http --port 8765

# Or via unified CLI
agent-qa mcp --transport http --port 8765

# Docker / GitHub Codespaces / Remote Agent (fail-closed: requires >=16-char Bearer token on non-loopback bind)
export SYNAPSE_MCP_AUTH_TOKEN="$(openssl rand -hex 24)"
python tools/mcp/mcp_server.py --transport http --host 0.0.0.0 --port 8765 \
  --allowed-origins "https://your-codespace.app.github.dev"
```

Security guarantees enforced by `tools/mcp/mcp_http_transport.py`:
- **Fail-closed non-loopback auth:** Refuses to bind outside `127.0.0.1`/`localhost`/`::1` unless `--auth-token` or `SYNAPSE_MCP_AUTH_TOKEN` (`>= 16` chars) is configured.
- **DNS rebinding & CORS defense:** Validates both `Origin` and loopback `Host` headers (`403 Forbidden` on untrusted callers), handles `OPTIONS /mcp` CORS preflight (`204`), and validates inbound `MCP-Protocol-Version` headers (`400` on unsupported versions).
- **Session, annotations & completions:** Issues cryptographic `Mcp-Session-Id` tokens with TTL eviction, caps request bodies at `1 MiB` (`413`), supports `Accept: text/event-stream` SSE framing, attaches MCP 2025 `annotations` (`readOnlyHint`/`destructiveHint`) to all tools, serves `completion/complete` autocomplete for skills/personas/prompts, and exposes port `8765` in `Dockerfile` (available on both `mcp_server.py` and `synapse_meta_mcp.py`).

---

## 4. Verifying Connection

Run the following commands to confirm MCP server availability:

```bash
# Verify via Node CLI launcher
node bin/agent-qa.js mcp --help

# Verify via Python engine (stdio & Streamable HTTP flags)
python tools/mcp/mcp_server.py --help
```
