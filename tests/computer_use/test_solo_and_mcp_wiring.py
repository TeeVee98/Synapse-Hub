# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Integration tests for M10 opt-in MCP server wiring and /solo SurfaceRouter hook."""

from __future__ import annotations

import json
from pathlib import Path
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


def test_m51_positive_negative_boundary_resilience_mcp_shared_runtime(tmp_path: Path) -> None:
    """M51: McpRun routes observe/live/testcases through shared runtime while preserving default-off and stdio framing."""
    from dataclasses import FrozenInstanceError
    import sys
    from tests.helpers.cli_harness import run_cli_inprocess

    assert hasattr(mcp_cu_tools, "McpRun")
    mr = mcp_cu_tools.McpRun(run_id="mcp-1", tool="synapse_cu_live_run", terminal=True)
    assert mr.terminal is True
    with pytest.raises(FrozenInstanceError):
        mr.terminal = False  # type: ignore[misc]

    # Positive: synapse_cu_observe uses shared NativeDesktopDriver by default (no hardcoded Freefall)
    obs = json.loads(mcp_cu_tools.dispatch_cu_mcp_tool("synapse_cu_observe", {"app_name": "Notes"}))
    assert obs["ok"] is True
    assert obs.get("surface") == "desktop_ax"
    assert obs.get("transport") in ("native_helper", "jxa_legacy", "non_darwin")
    assert isinstance(obs.get("tree_hash"), str)

    live = json.loads(
        mcp_cu_tools.dispatch_cu_mcp_tool(
            "synapse_cu_live_run",
            {"goal": "Check form", "mode": "dry-run", "backend": "host_mcp", "evidence_dir": str(tmp_path / "ev_m51")},
        )
    )
    assert live["mcp_run"]["tool"] == "synapse_cu_live_run"
    assert live["mcp_run"]["terminal"] is True

    md = tmp_path / "tc.md"
    md.write_text("| TC ID | Step | Action | Test Data | Expected Result |\n|---|---|---|---|---|\n| TC-1 | 1 | Check | - | OK |\n", encoding="utf-8")
    tc = json.loads(
        mcp_cu_tools.dispatch_cu_mcp_tool(
            "synapse_cu_run_testcases",
            {"testcase_path": str(md), "goal": "Run TC", "mode": "dry-run", "backend": "host_mcp", "evidence_dir": str(tmp_path / "ev_tc51")},
        )
    )
    assert tc["mcp_run"]["tool"] == "synapse_cu_run_testcases"
    assert tc["mcp_run"]["run_id"] == "ev_tc51"
    assert tc["mcp_run"]["terminal"] is True

    # Negative: invalid surface rejected cleanly; real stdio server keeps CU tools hidden by default
    with pytest.raises(ValueError):
        mcp_cu_tools.dispatch_cu_mcp_tool("synapse_cu_observe", {"app_name": "Notes", "surface": "bogus"})

    repo_root = __import__("pathlib").Path(__file__).resolve().parents[2]
    reqs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    proc = run_cli_inprocess(
        [sys.executable, str(repo_root / "tools" / "mcp" / "mcp_server.py")],
        input="\n".join(json.dumps(r) for r in reqs) + "\n",
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert len(lines) == 2
    listed = {str(t["name"]) for t in lines[1]["result"]["tools"]}
    assert "synapse_cu_live_run" not in listed

    # Boundary & Resilience: opt-in stdio server exposes CU tool and handles tools/call cleanly with clean EOF
    proc_opt = run_cli_inprocess(
        [sys.executable, str(repo_root / "tools" / "mcp" / "mcp_server.py"), "--tools", "synapse_cu_observe"],
        input="\n".join(
            json.dumps(r)
            for r in (
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "synapse_cu_observe", "arguments": {"app_name": "Notes"}}},
            )
        )
        + "\n",
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert proc_opt.returncode == 0, proc_opt.stderr
    opt_lines = [json.loads(line) for line in proc_opt.stdout.splitlines() if line.strip()]
    assert len(opt_lines) == 2
    assert opt_lines[1]["id"] == 2
    call_body = json.loads(opt_lines[1]["result"]["content"][0]["text"])
    assert call_body["ok"] is True
    assert call_body["surface"] == "desktop_ax"
    assert call_body["transport"] in ("native_helper", "jxa_legacy", "non_darwin")
    assert mcp_server.cancel_cu_request("req-x") is True
    assert "req-x" in mcp_server._CANCELLED_CU_REQUESTS
    assert mcp_server.cancel_cu_request("") is False
    assert mcp_server.cancel_cu_request("   ") is False


def test_m53_positive_negative_boundary_resilience_cu_live_skill_contract() -> None:
    """M53: cu-live skill describes shared Hub MCP-first/CLI-fallback runtime without source-relative imports."""
    import pathlib

    skill_path = pathlib.Path(__file__).resolve().parents[2] / ".agent" / "skills" / "cu-live" / "SKILL.md"
    text = skill_path.read_text(encoding="utf-8")
    # Positive: MCP-first + installed CLI fallback + doctor + desktop & web shared runtime
    for token in (
        "agent-qa cu doctor --json",
        "synapse_cu_live_run",
        "synapse_cu_observe",
        "synapse_cu_browser_open",
        "agent-qa cu observe --app",
        "agent-qa cu live --goal",
        "--cu-opt-in --cu-goal",
        "StopBarrier",
        "evidence_chain_valid",
    ):
        assert token in text, f"Missing required cu-live contract token: {token}"
    # Negative: zero source-relative CLI commands or parallel worker spawning instructions
    assert "python3 -m tools.core.cli" not in text
    assert "swarm" not in text.lower()
    # Boundary & Resilience: policies keep localhost-only + workspace-sandbox + UTF-8 no BOM
    assert not skill_path.read_bytes().startswith(b"\xef\xbb\xbf")
    assert "network: localhost-only" in text
    assert "version: 2.0.0" in text
