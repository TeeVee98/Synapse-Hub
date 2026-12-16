---
name: mcp-server-and-bridge-qa
description: "Audit Model Context Protocol servers, stdio JSON-RPC framing, DOCX/Excel bridge tools, and path-traversal or timeout fail-closed bounds. Use when testing MCP servers or stdio bridges."
category: verification_and_resilience
version: "2.0.0"
policies:
  network: none
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "MCP 2026 Stateless Core & Streamable HTTP"
last_verified: "2026-12-16"
freshness_ttl_days: 60
upstream_refs:
  - "https://modelcontextprotocol.io/llms.txt"
---
# MCP Server & Document Bridge QA (JSON-RPC 2.0 Framing, Sandboxing & OpenXML Guards)

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Activate whenever testing Model Context Protocol (MCP) stdio JSON-RPC 2.0 servers, verifying DOCX/XLSX inspection bridges, auditing tool parameter schemas, or validating fail-closed security boundaries (path traversal, zip bombs, malformed frames, subprocess timeouts).
- **Activation Scope:** Domain workflows for `10-agent-orchestration` covering MCP server protocol compliance, stdio transport hygiene, and OpenXML document bridge resilience.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT test HTTP/REST web endpoints here (`api-network-mocking-interception` owns HTTP stubbing; `security-dast-sentinel` owns OWASP web DAST).
  - Do NOT rely solely on unit mocks of Python handler functions without exercising real stdio JSON-RPC 2.0 serialization and EOF lifecycle over a subprocess pipe.
  - Do NOT write diagnostic `print()` messages to `stdout` inside an MCP stdio server (corrupts JSON-RPC framing; route all logs strictly to `stderr`).
- **Sibling Skill Boundaries:** `skillspector-security-guard` scans static `.md`/JSON configs for 71 threat patterns; `file-and-report-validator` asserts exported business spreadsheet totals; `mcp-server-and-bridge-qa` verifies the MCP server protocol and document bridge binaries themselves.

---

## 3. Ordered Execution Workflow

### 6 Mandatory Fail-Closed Security & Protocol Boundaries

| Boundary Layer | Positive Contract | Adversarial / Negative Probe | Required Fail-Closed Outcome |
|---|---|---|---|
| **1. JSON-RPC 2.0 Stdio Framing** | `initialize -> tools/list -> tools/call` returns matching `id` and `jsonrpc: "2.0"` | Truncated JSON, missing `id`, unknown method `foo/bar`, stray stdout noise | Structured JSON-RPC error (`-32700`, `-32601`, `-32602`); zero stdout corruption |
| **2. Workspace Path Containment** | Relative paths within workspace root resolve via `Path.resolve()` | Parent-traversal (`../`), symlink escape, absolute system paths, Windows UNC paths | Explicit rejection error before opening file descriptor; exit non-zero |
| **3. OpenXML Archive Guards** | Valid `.docx`/`.xlsx` files inspect cleanly (`inspect`, `tables`, `read_sheet`) | Corrupted ZIP, high compression-ratio zip bomb, oversized entry, XML entity expansion (XXE) | Blocked by `openxml_guard.py` size/ratio/entity limits; zero memory spike |
| **4. Parameter Schema Validation** | Strict JSON Schema type enforcement (`string`, `integer`, required fields) | Null arguments, unexpected extra types, shell metacharacters in path args | Rejected with JSON-RPC `-32602` (`Invalid params`); zero `shell=True` execution |
| **5. Bounded Execution & Timeouts** | Fast tools return within SLA; slow operations honor explicit timeout | Hung child tool or infinite read loop | Process terminated cleanly with structured timeout error and zero zombie children |
| **6. Clean EOF & Descriptor Hygiene** | Closing client stdin terminates server cleanly (`exit_code == 0`) | Rapid batch calls followed by abrupt EOF | All file handles and temp files closed/cleaned cleanly; zero resource warnings |

### Step-by-Step Execution

1. **Audit Stdio Lifecycle & Schema Registry:** Spawn the MCP server subprocess with piped `stdin`/`stdout`/`stderr`, send `initialize`, `tools/list`, and valid `tools/call`, and assert every `stdout` line parses as valid JSON-RPC 2.0 with matching `id`.
2. **Execute Adversarial Negative Matrix:** Send all 6 negative categories (malformed JSON, unknown method, missing required params, parent-traversal path, symlink escape, corrupted OpenXML archive) from [references/mcp-jsonrpc-security-matrix.md](references/mcp-jsonrpc-security-matrix.md) and assert fail-closed error responses with zero unhandled Python tracebacks.
3. **Verify DOCX & Excel Bridge Operations:** Exercise `inspect`, `read`, `tables`, `search`, `read_sheet`, `get_metadata`, and `run_audit` against valid and malformed fixtures via `openxml_guard.py`.
4. **Verify Subprocess Shutdown & Leak Hygiene:** Close `stdin`, wait with bounded timeout (`<= 5s`), verify exit code `0`, and confirm zero orphan processes or leftover temp files.

### Practical CLI & Pytest Stdio Harness Recipes

<!-- classification: illustrative -->
```bash
# Client-Project Mode (SYNAPSE_MODE=client) — Native Pytest / Global CLI:
pytest tests/ -k "mcp or openxml" -q
agent-qa verify --json

# Hub-Internal Mode (SYNAPSE_MODE=hub) — Canonical MCP & OpenXML Scripts:
python3 tools/mcp/mcp_server.py --help
python3 tools/mcp/mcp_docx_server.py inspect fixtures/sample.docx
python3 tools/contrib/openxml_guard.py --help
```

<!-- classification: illustrative -->
```python
import json
import subprocess
import sys


def call_mcp_stdio(server_cmd: list[str], requests: list[dict]) -> list[dict]:
    payload = "\n".join(json.dumps(r) for r in requests) + "\n"
    proc = subprocess.run(
        server_cmd,
        input=payload,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 0, f"Server crashed: {proc.stderr}"
    responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert len(responses) == len(requests), "Framing mismatch: stdout line count != request count"
    return responses


def test_mcp_unknown_method_fails_closed():
    res = call_mcp_stdio(
        [sys.executable, "tools/mcp/mcp_server.py"],
        [{"jsonrpc": "2.0", "id": 99, "method": "nonexistent/method", "params": {}}],
    )
    assert res[0]["id"] == 99
    assert res[0]["error"]["code"] == -32601
```

### Anti-Patterns to Reject Immediately
- **Printing Debug Text to Stdout:** Breaks every MCP host client immediately; write logs only to `stderr`.
- **String Prefix Path Check (`path.startswith(root)`):** Vulnerable to sibling-directory prefix confusion (`/workspace-evil`); always compare `Path.resolve().is_relative_to(root.resolve())`.
- **Using `xml.etree.ElementTree` Directly on Untrusted DOCX/XLSX:** Always validate ZIP ratios and XML entities via `safe_xml.py` / `openxml_guard.py`.

See the [worked case](examples/worked_case.md) and the full [MCP JSON-RPC & OpenXML adversarial matrix](references/mcp-jsonrpc-security-matrix.md).

---

### MCP 2026 Stateless Core & Streamable HTTP Verification
- **Stateless Header Routing & Cacheable Lists:** Verify Streamable HTTP servers handle stateless header-based routing without brittle sticky session assumptions and honor cache headers on `tools/list` and `resources/list`.
- **Authorization Hardening & Extensions:** Validate explicit allowlist URI enforcement (`synapse://`), reject unauthorized origin/host headers, and verify declared protocol extensions degrade fail-closed when unsupported.

## 4. Verification Points & DoD

1. Every `stdout` frame from the MCP server is valid JSON-RPC 2.0 with matching request `id` and zero diagnostic pollution.
2. Path traversal, symlink escape, malformed JSON, unknown methods, and corrupted OpenXML archives fail closed with structured error codes and non-zero CLI exits.
3. Subprocess shuts down cleanly on `stdin` EOF within `<= 5s` with zero orphan workers or leaked descriptors.

---

## 5. Handoff Protocol

- **Deliverables:** MCP JSON-RPC 2.0 compliance ledger, DOCX/XLSX adversarial boundary report, and timeout/shutdown hygiene proof.
- **Next Subagent:** `quality-gatekeeper`
- **Output Format:** Structured JSON-RPC compliance telemetry and Pytest CLI evidence.
