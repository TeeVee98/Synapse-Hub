# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Integration tests for M10 opt-in MCP server wiring and /solo SurfaceRouter hook."""

from __future__ import annotations

import json
import pytest

from tools.computer_use import cmd_cu, cmd_voice
from tools.mcp import mcp_cu_tools, mcp_server
from tools.orchestration import solo_runner


def test_solo_and_mcp_wiring_positive_opt_in_and_surface_hook() -> None:
    """Positive: opt-in CU MCP tools register/dispatch and /solo hook routes when enabled."""
    cfg = mcp_server.parse_mcp_server_cli_args(
        ["--tools", "synapse_cu_doctor,synapse_cu_route_intent"],
        env={},
    )
    selected = mcp_server._select_mcp_tools(cfg)
    selected_names = [str(t["name"]) for t in selected]
    assert selected_names == ["synapse_cu_doctor", "synapse_cu_route_intent"]

    resp = mcp_server._handle_rpc_tools_call(
        1,
        {
            "name": "synapse_cu_route_intent",
            "arguments": {"text": "open new tab", "is_browser": True},
        },
        cfg,
        spill_dir=None,
    )
    assert resp["result"]["isError"] is False
    payload = json.loads(resp["result"]["content"][0]["text"])
    assert payload["matched_instant"] is True
    assert payload["target_surface"] == "playwright"

    # Opt-in env flag exposes all baseline + CU tools
    env_cfg = mcp_server.parse_mcp_server_cli_args([], env={"SYNAPSE_MCP_INCLUDE_CU": "1"})
    env_names = {str(t["name"]) for t in mcp_server._select_mcp_tools(env_cfg)}
    assert set(mcp_cu_tools.CU_MCP_TOOL_NAMES).issubset(env_names)

    # /solo hook when explicitly enabled routes web task to playwright (never desktop_ax)
    assert hasattr(solo_runner, "resolve_solo_execution_surface")
    sel = solo_runner.resolve_solo_execution_surface(
        "Test checkout page",
        has_dom=True,
        has_desktop_ax=True,
        sidecar_available=True,
        enabled_override=True,
    )
    assert sel is not None
    assert sel.surface == "playwright"
    assert sel.requires_sidecar is False


def test_solo_and_mcp_wiring_negative_default_unchanged_and_disabled_noop() -> None:
    """Negative: default MCP omits CU tools and /solo hook is a no-op when disabled."""
    default_tools = mcp_server._select_mcp_tools(None)
    default_names = {str(t["name"]) for t in default_tools}
    assert len(default_tools) == len(mcp_server.MCP_TOOLS)
    assert default_names.isdisjoint(set(mcp_cu_tools.CU_MCP_TOOL_NAMES))

    # Allowlist excluding CU rejects direct call
    restricted_cfg = mcp_server.parse_mcp_server_cli_args(["--tools", "synapse_lint"], env={})
    denied = mcp_server._handle_rpc_tools_call(
        2,
        {"name": "synapse_cu_doctor", "arguments": {}},
        restricted_cfg,
        spill_dir=None,
    )
    assert denied["result"]["isError"] is True

    # Default synapse.config.json has computer_use.enabled = false -> hook returns None
    assert hasattr(solo_runner, "resolve_solo_execution_surface")
    assert solo_runner.resolve_solo_execution_surface("Any task", has_dom=True) is None


def test_solo_and_mcp_wiring_boundary_invalid_tools_and_web_isolation() -> None:
    """Boundary: rejects empty/unknown --tools and prevents web task OS drop."""
    with pytest.raises(ValueError):
        mcp_server.parse_mcp_server_cli_args(["--tools", ""], env={})

    with pytest.raises(ValueError):
        mcp_server.parse_mcp_server_cli_args(["--tools", "synapse_cu_nonexistent"], env={})

    assert hasattr(solo_runner, "resolve_solo_execution_surface")
    api_sel = solo_runner.resolve_solo_execution_surface(
        "Check REST endpoint",
        has_api=True,
        has_dom=True,
        enabled_override=True,
    )
    assert api_sel is not None
    assert api_sel.surface == "cli_api"


def test_solo_and_mcp_wiring_cli_resilience_cu_and_voice_commands(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Resilience & Contract: lazy CLI entrypoints emit valid JSON gracefully."""
    rc = cmd_cu(["doctor", "--json"])
    assert rc == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["core_dependencies_preserved"] is True
    assert doc["websocket_transport"] == "pure_stdlib_rfc6455_loopback"

    rc_voice = cmd_voice(["listen", "--language", "vi", "--json"])
    voice_out = json.loads(capsys.readouterr().out)
    assert voice_out["language"] == "vi"
    assert rc_voice in (0, 1)
