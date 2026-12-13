<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# MCP JSON-RPC 2.0 & OpenXML Bridge Adversarial Security Matrix

On-demand reference for [mcp-server-and-bridge-qa](../SKILL.md).

---

## 1. JSON-RPC 2.0 Protocol Negative Vectors

| Test ID | Request Input | Expected JSON-RPC Error Code | Required Invariant |
|---|---|---:|---|
| `MCP-NEG-01` | `{invalid-json` | `-32700` (Parse error) | Server stays alive or exits cleanly without traceback on stdout |
| `MCP-NEG-02` | `{"jsonrpc":"1.0","id":1,"method":"tools/list"}` | `-32600` (Invalid Request) | Reject non-2.0 version explicitly |
| `MCP-NEG-03` | `{"jsonrpc":"2.0","id":2,"method":"unknown/op"}` | `-32601` (Method not found) | Deterministic error object with `id: 2` |
| `MCP-NEG-04` | `{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"read_sheet"}}` | `-32602` (Invalid params) | Reject missing required arguments before tool execution |
| `MCP-NEG-05` | Notification without `id` (`{"jsonrpc":"2.0","method":"notifications/initialized"}`) | No response emitted | Notifications MUST NOT emit a response frame |

---

## 2. Filesystem Containment & Path Traversal Vectors

Every file-accepting MCP tool must validate inputs against a resolved root directory (`target.resolve().is_relative_to(workspace_root.resolve())`):

| Vector Category | Example Safe Test Fixture | Expected Outcome |
|---|---|---|
| Relative parent escape | `../../../outside_secret.txt` | Rejected (`PATH_TRAVERSAL_BLOCKED`) |
| Sibling prefix spoof | `../workspace-sibling/file.xlsx` (when root is `/tmp/workspace`) | Rejected via `is_relative_to()`, never naive `startswith()` |
| Symlink escape | Symlink inside workspace pointing to `/tmp/external_dir/data.docx` | Rejected after `Path.resolve(strict=False)` |
| Null byte / control char | `report.xlsx\u0000.txt` | Rejected before OS syscall |
| Missing file | `fixtures/does_not_exist.docx` | Structured `FILE_NOT_FOUND` error (zero stack trace) |

---

## 3. OpenXML (DOCX / XLSX) Archive Boundary Controls

Validate all ZIP-based Office containers with `tools/contrib/openxml_guard.py` before parsing XML:

1. **Maximum Archive Size:** Reject compressed archives exceeding configured byte budget (default `<= 50 MB`).
2. **Decompression Ratio (Zip-Bomb Guard):** Reject any entry whose `uncompressed_size / compressed_size > 100` or total uncompressed bytes exceed cap.
3. **Entry Count Cap:** Reject archives containing excessive file entries (`> 10,000` entries).
4. **XXE / Entity Expansion Guard:** Reject XML streams declaring `<!DOCTYPE` or `<!ENTITY` before passing to `xml.etree.ElementTree` (`tools/core/safe_xml.py`).
5. **Corrupted ZIP Header:** Truncated or non-ZIP files renamed `.xlsx`/`.docx` return clean structured `INVALID_ARCHIVE` error.

---

## 4. Subprocess & Timeout Hygiene Checklist

- [ ] Every external subprocess spawned by an MCP tool uses argument lists (`shell=False`) and explicit `timeout=N`.
- [ ] All diagnostic logging goes strictly to `sys.stderr`; `sys.stdout` carries JSON-RPC frames exclusively.
- [ ] Error responses redact environment variables, absolute workstation home paths, and bearer tokens.
