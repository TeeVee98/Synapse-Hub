# Worked Case: MCP JSON-RPC Stdio & Document Bridge Verification

> **Scope:** Validating `tools/mcp/mcp_server.py`, `tools/mcp/mcp_docx_server.py`, and `tools/mcp/mcp_excel_server.py` under Positive, Negative (traversal & malformed JSON), and Boundary (EOF close) inputs.

---

## 1. JSON-RPC 2.0 Initialize & Unknown-Method Probe (`tools/mcp/mcp_server.py`)

Send a framed `initialize` request followed by an invalid tool name on stdin:

<!-- classification: illustrative -->
```json
{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}
{"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "nonexistent_tool", "arguments": {}}}
```

**Expected Verification Assertions:**
- Line 1 yields `"id": 1` with `"result"` capabilities (no traceback or unframed print statements on stdout).
- Line 2 fails closed with `"id": 2` and a JSON-RPC `"error"` object (`code` < 0, descriptive message).
- Process exits with code `0` cleanly upon stdin EOF.

---

## 2. Document Bridge Fail-Closed Traversal Check (`tools/mcp/mcp_docx_server.py` & `mcp_excel_server.py`)

<!-- classification: illustrative -->
```bash
# Negative: non-existent document or path traversal MUST fail closed (non-zero or JSON error)
python3 tools/mcp/mcp_docx_server.py inspect ../../etc/passwd
```

- Assert unhandled `ZipFile` stack traces do not leak host paths and temp extraction directories remain inside the scoped workspace.
