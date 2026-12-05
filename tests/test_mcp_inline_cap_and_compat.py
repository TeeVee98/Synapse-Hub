# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario TDD suite for M4: MCP 8.8KB Inline Cap, --tools Filter, --schema-compat=minimal & cwd Guard."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from tools.context.output_budget import DEFAULT_INLINE_MAX_BYTES
from tools.mcp import mcp_server
from tools.mcp.synapse_meta_mcp import SynapseMetaMCPServer


# ---------------------------------------------------------------------------
# 1. POSITIVE (Happy Path)
# ---------------------------------------------------------------------------


def test_m4_positive_enforce_mcp_inline_cap_and_spill_footer(tmp_path: Path) -> None:
    huge = "INFO line\n" * 400 + "ERROR root cause: boom\n" + ("漢" * 4_500) + "\nFINAL SUMMARY: 1 failed"
    res = mcp_server.enforce_mcp_inline_cap(
        "synapse_verify",
        huge,
        max_bytes=DEFAULT_INLINE_MAX_BYTES,
        spill_dir=str(tmp_path / "spills"),
    )
    assert res.byte_length == len(res.text.encode("utf-8"))
    assert res.byte_length <= DEFAULT_INLINE_MAX_BYTES
    assert res.truncated is True
    assert res.spill_path is not None
    assert Path(res.spill_path).is_file()
    assert "Full output saved:" in res.text
    assert "FINAL SUMMARY: 1 failed" in res.text


def test_m4_positive_schema_compat_minimal_preserves_pattern_property_name() -> None:
    schema = {
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "minLength": 1, "maxLength": 200},
            "queries": {
                "type": "array",
                "minItems": 1,
                "maxItems": 20,
                "items": {
                    "type": "object",
                    "properties": {
                        "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                        "pattern": {"type": "string", "pattern": "^[a-z]+$"},
                    },
                    "required": ["pattern"],
                },
            },
        },
        "required": ["pattern"],
    }
    minimal = mcp_server.sanitize_schema_to_minimal_subset(schema)
    assert "pattern" in minimal["properties"]
    assert "minLength" not in minimal["properties"]["pattern"]
    assert "maxLength" not in minimal["properties"]["pattern"]
    queries_schema = minimal["properties"]["queries"]
    assert "minItems" not in queries_schema
    assert "maxItems" not in queries_schema
    item_props = queries_schema["items"]["properties"]
    assert "pattern" in item_props
    assert "pattern" not in item_props["pattern"]  # JSON Schema regex constraint stripped
    assert "minimum" not in item_props["limit"]
    assert "maximum" not in item_props["limit"]


def test_m4_positive_tools_filter_and_meta_mcp_inline_cap(tmp_path: Path) -> None:
    cfg = mcp_server.parse_mcp_server_cli_args(
        ["--tools", "synapse_lint,synapse_verify", "--schema-compat=minimal"],
        env={},
    )
    assert cfg.allowed_tools == ("synapse_lint", "synapse_verify")
    assert cfg.schema_compat == "minimal"

    list_resp = mcp_server.process_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, runtime_config=cfg)
    assert list_resp is not None
    names = [t["name"] for t in list_resp["result"]["tools"]]
    assert names == ["synapse_lint", "synapse_verify"]

    meta = SynapseMetaMCPServer(schema_compat="minimal", inline_max_bytes=DEFAULT_INLINE_MAX_BYTES, spill_dir=str(tmp_path / "meta_spills"))
    with patch.object(meta, "_execute_tool_call", return_value={"status": "SUCCESS", "stdout": "Z" * 20_000}):
        resp = meta.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "execute_tool", "arguments": {"name": "verify_all"}},
            }
        )
    assert resp is not None
    text = resp["result"]["content"][0]["text"]
    assert len(text.encode("utf-8")) <= DEFAULT_INLINE_MAX_BYTES
    assert "Full output saved:" in text


# ---------------------------------------------------------------------------
# 2. NEGATIVE (Unknown Tool, Blocked Tool, Non-Workspace CWD)
# ---------------------------------------------------------------------------


def test_m4_negative_rejects_unknown_tools_and_disallowed_tool_calls() -> None:
    with pytest.raises(ValueError, match="Unknown tool"):
        mcp_server.parse_mcp_server_cli_args(["--tools", "nonexistent_tool"], env={})

    cfg = mcp_server.parse_mcp_server_cli_args(["--tools", "synapse_lint"], env={})
    call_resp = mcp_server.process_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "synapse_verify", "arguments": {}},
        },
        runtime_config=cfg,
    )
    assert call_resp is not None
    assert call_resp["result"]["isError"] is True
    assert "not enabled" in call_resp["result"]["content"][0]["text"].lower()


def test_m4_negative_rejects_filesystem_root_and_home_cwd(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fs_root = os.path.abspath(os.sep)
    with pytest.raises(ValueError, match="non-workspace"):
        mcp_server.validate_workspace_cwd_arg(fs_root)

    fake_home = tmp_path / "home_dir"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    with pytest.raises(ValueError, match="non-workspace"):
        mcp_server.validate_workspace_cwd_arg(str(fake_home))


# ---------------------------------------------------------------------------
# 3. BOUNDARY (Exact 8800 B Pass-Through vs 8801 B Cap)
# ---------------------------------------------------------------------------


def test_m4_boundary_exact_8800_bytes_no_spill_vs_8801_bytes_spills(tmp_path: Path) -> None:
    exact = "A" * DEFAULT_INLINE_MAX_BYTES
    r_exact = mcp_server.enforce_mcp_inline_cap("synapse_lint", exact, spill_dir=str(tmp_path / "s1"))
    assert r_exact.truncated is False
    assert r_exact.spill_path is None
    assert r_exact.byte_length == DEFAULT_INLINE_MAX_BYTES

    over = "A" * (DEFAULT_INLINE_MAX_BYTES + 1)
    r_over = mcp_server.enforce_mcp_inline_cap("synapse_lint", over, spill_dir=str(tmp_path / "s2"))
    assert r_over.truncated is True
    assert r_over.byte_length <= DEFAULT_INLINE_MAX_BYTES
    assert r_over.spill_path is not None


# ---------------------------------------------------------------------------
# 4. RESILIENCE / CLI CONTRACT (Env Overrides & process_message Capping)
# ---------------------------------------------------------------------------


def test_m4_cli_contract_env_vars_and_process_message_inline_cap(tmp_path: Path) -> None:
    cfg = mcp_server.parse_mcp_server_cli_args(
        [],
        env={"SYNAPSE_MCP_TOOLS": "synapse_lint", "SYNAPSE_MCP_SCHEMA_COMPAT": "minimal"},
    )
    assert cfg.allowed_tools == ("synapse_lint",)
    assert cfg.schema_compat == "minimal"

    with patch.object(mcp_server, "handle_tool_call", return_value="LOG\n" * 5_000):
        resp = mcp_server.process_message(
            {
                "jsonrpc": "2.0",
                "id": 9,
                "method": "tools/call",
                "params": {"name": "synapse_lint", "arguments": {}},
            },
            runtime_config=cfg,
            spill_dir=str(tmp_path / "rpc_spills"),
        )
    assert resp is not None
    assert resp["result"]["isError"] is False
    out = resp["result"]["content"][0]["text"]
    assert len(out.encode("utf-8")) <= DEFAULT_INLINE_MAX_BYTES
    assert "Full output saved:" in out
