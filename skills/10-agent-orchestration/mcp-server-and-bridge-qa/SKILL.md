---
name: mcp-server-and-bridge-qa
description: "Audit Model Context Protocol servers, stdio JSON-RPC framing, DOCX/Excel bridge tools, and path-traversal or timeout fail-closed bounds. Use when testing MCP servers or stdio bridges."
category: verification_and_resilience
version: "2.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
---
# MCP Server & Document Bridge QA

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Verify Model Context Protocol (MCP) stdio JSON-RPC 2.0 servers, DOCX/XLSX inspection bridges, tool parameter schemas, and fail-closed security boundaries (path traversal, oversized files, malformed frames).
- **Activation Scope:** Domain workflows for `10-agent-orchestration` involving MCP server contracts and document bridges.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT evaluate web-page HTTP endpoints here (delegate HTTP/REST mocking to `api-network-mocking-interception` and DAST to `security-dast-sentinel`).
  - Do NOT treat stubbed or mocked JSON-RPC responses as proof that the live stdio MCP server deserializes frames and enforces path limits cleanly.
  - Do NOT bypass `workspace-sandbox` filesystem constraints or expose host directories outside the target root.
- **Sibling Skill Boundaries:**
  - `skillspector-security-guard` audits static prompt injection & 71 skill vulnerability vectors across `.md` configs.
  - `file-and-report-validator` validates downloaded business CSV/XLSX/PDF content; `mcp-server-and-bridge-qa` verifies the MCP server & bridge tools serving document inspection over JSON-RPC / CLI.

---

## 3. Ordered Execution Workflow

1. **Tool Schema & Capabilities Audit (`tools/mcp/mcp_server.py`):**
   - Inspect registered MCP tool definitions (`tools/list`), required parameter types, and deterministic stdio JSON-RPC 2.0 framing (`jsonrpc: "2.0"`, matching `id`, clean `result` or structured JSON-RPC `-32602` / `-32603` error).
   - Verify unknown tool names, invalid JSON frames, and missing required arguments fail closed with structured errors rather than uncaught tracebacks.
2. **DOCX & Excel Bridge Boundary Verification (`tools/mcp/mcp_docx_server.py`, `tools/mcp/mcp_excel_server.py`):**
   - Exercise positive inspection (`inspect`, `read`, `tables`, `search`, `read_sheet`, `get_metadata`, `run_audit`) against fixtures.
   - Inject path-traversal (`../../etc/passwd`), missing file paths, and corrupted ZIP/OpenXML archives (`tools/contrib/openxml_guard.py`) verifying exit non-zero and structured error output without crashes.
3. **Timeout & Shutdown Hygiene:**
   - Send bounded request batches over stdio with EOF close, ensuring worker subprocesses terminate cleanly without orphan Python processes or partial temp artifacts.

<!-- classification: illustrative -->
```bash
# 1. Inspect MCP DOCX server operations & CLI help
python3 tools/mcp/mcp_docx_server.py --help
python3 tools/mcp/mcp_docx_server.py inspect fixtures/sample.docx

# 2. Verify JSON-RPC 2.0 stdio handshake & invalid-method fail-closed handling
python3 tools/mcp/mcp_server.py --help

# 3. Run OpenXML ZIP-bomb / archive boundary verification
python3 tools/contrib/openxml_guard.py --help
```

See the [worked case](examples/worked_case.md) for JSON-RPC request/response frames and fail-closed traversal checks.

---


### Client-Mode Execution Parity (`mcp-server-and-bridge-qa`)
- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `10-agent-orchestration` do not bundle `./tools/`; run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `tools/contrib/openxml_guard.py`.

## 4. Verification Points & DoD

1. All MCP tools deserialize valid JSON-RPC 2.0 requests and return matching `id` payloads cleanly on stdout without stray debug logs corrupting stdio framing.
2. Path-traversal, malformed JSON frames, missing files, and unsupported methods fail closed with explicit error codes.
3. DOCX and Excel bridges close file descriptors cleanly across `inspect`, `tables`, `read_sheet`, and `run_audit`.

---

## 5. Handoff Protocol

- **Deliverables:** MCP JSON-RPC contract log, DOCX/XLSX bridge boundary test results, and timeout/shutdown hygiene summary.
- **Next Subagent:** quality-gatekeeper
- **Output Format:** Structured JSON-RPC compliance ledger and CLI test evidence.
