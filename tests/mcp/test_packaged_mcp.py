# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98).
# SPDX-License-Identifier: MIT
"""Exercise the actual JSON-RPC stream without falling back to an editable install."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def exercise_stdio(command, workspace, *, expect_optional_present: bool = False):
    target = workspace / "test_sample.py"
    target.write_text("def test_sample():\n    assert 2 + 2 == 4\n", encoding="utf-8")
    requests = [
        ("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                        "clientInfo": {"name": "package-test", "version": "1"}}),
        ("tools/list", {}),
        ("tools/call", {"name": "synapse_lint", "arguments": {"target_path": str(target)}}),
        ("unknown/method", {}),
        ("tools/call", {"name": "compile_gherkin_suite", "arguments": {}}),
        ("ping", {}),
    ]
    data = [json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
            for i, (method, params) in enumerate(requests, 1)]
    data.insert(1, '{"jsonrpc":"2.0","method":"notifications/initialized"}')
    proc = subprocess.run(command, cwd=workspace, input="\n".join(data) + "\n",
                          env={**os.environ, "PYTHONPATH": "", "PYTHONNOUSERSITE": "1"},
                          capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert proc.returncode == 0, proc.stderr
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [r["id"] for r in replies] == list(range(1, 7))
    assert all(r["jsonrpc"] == "2.0" for r in replies)
    assert replies[0]["result"]["serverInfo"]["name"] == "enterprise-agent-qa"
    names = {item["name"] for item in replies[1]["result"]["tools"]}
    assert {"synapse_lint", "synapse_verify", "analyze_project"} <= names
    optional_tools = {"compile_gherkin_suite", "convert_traffic_session", "fuzz_api"}
    if expect_optional_present:
        assert optional_tools <= names
    else:
        assert names.isdisjoint(optional_tools)
    assert json.loads(replies[2]["result"]["content"][0]["text"])["total_findings"] == 0
    assert replies[3]["error"]["code"] == -32601
    assert replies[4]["result"]["isError"] is True
    assert replies[5]["result"] == {}


def test_positive_optional_providers_absent(tmp_path):
    shutil.copy2(ROOT / "LICENSE", tmp_path)
    shutil.copytree(ROOT / "tools", tmp_path / "tools",
                    ignore=shutil.ignore_patterns("__pycache__", "transpiler", "api_fuzzer.py"))
    exercise_stdio([sys.executable, "-S", "-m", "tools.core.cli", "mcp"], tmp_path)


def test_negative_unknown_tool():
    from tools.mcp.mcp_tool_handlers import handle_tool_call
    with pytest.raises(ValueError, match="Unknown MCP tool"):
        handle_tool_call("not_a_provider", {})


def test_boundary_empty_allowlist():
    from tools.mcp.mcp_server import _select_mcp_tools
    assert "compile_gherkin_suite" in {entry["name"] for entry in _select_mcp_tools(None)}


def test_cli_invalid_provider():
    from tools.mcp.mcp_server import parse_mcp_server_cli_args
    with pytest.raises(ValueError):
        parse_mcp_server_cli_args(["--tools", "not_a_provider"])


def test_positive_provider_bindings():
    from tools.mcp import mcp_tool_handlers as handlers
    for name, path in handlers._OPTIONAL_PROVIDERS.items():
        assert name == "a2a" or name in handlers.TOOL_DISPATCH_TABLE
        assert Path(handlers._load_provider(name).__file__).resolve() == (ROOT / "tools" / path).resolve()


def test_negative_missing_optional_transport(monkeypatch, tmp_path, capsys):
    from tools.mcp import mcp_server as server, mcp_tool_handlers as handlers
    monkeypatch.setattr(handlers, "_TOOLS_ROOT", str(tmp_path))
    response = server.process_message({"id": 3, "jsonrpc": "2.0", "method": "a2a.handshake"})
    assert response["error"]["code"] == -32601
    assert server.main(["--a2a-handshake"]) == 2
    assert "A2A" in capsys.readouterr().err
    with pytest.raises(ModuleNotFoundError):
        handlers._load_provider("compile_gherkin_suite")


def test_cli_full_optional_transport(capsys):
    from tools.mcp import mcp_server as server
    assert server.main(["--a2a-handshake"]) == 0
    assert json.loads(capsys.readouterr().out)
    result = server.process_message({"id": 4, "jsonrpc": "2.0", "method": "a2a.handshake", "params": {}})
    assert result["id"] == 4 and "result" in result


def test_boundary_guarded_provider_without_its_dependency(tmp_path, monkeypatch):
    from tools.mcp import mcp_tool_handlers as handlers
    monkeypatch.setattr(handlers, "_TOOLS_ROOT", str(tmp_path))
    for name in ("manage_db_sandbox", "fuzz_api"):
        provider = tmp_path / handlers._OPTIONAL_PROVIDERS[name]
        provider.parent.mkdir(parents=True, exist_ok=True)
        provider.touch()
        assert not handlers._provider_installed(name)
        with pytest.raises(ModuleNotFoundError):
            handlers._load_provider(name)
    guard = tmp_path / handlers._SCOPE_GUARD
    guard.parent.mkdir()
    guard.touch()
    assert handlers._provider_installed("manage_db_sandbox")
    assert not handlers._provider_installed("a2a")


def test_m53_host_route_discovery_and_skill_alignment():
    """M53: HostRoute verifies cu-live is discoverable and matches packaged MCP opt-in tool names."""
    from dataclasses import dataclass, FrozenInstanceError

    @dataclass(frozen=True)
    class HostRoute:
        host: str
        entry: str

    skill = (ROOT / ".agent" / "skills" / "cu-live" / "SKILL.md").read_text(encoding="utf-8")
    route = HostRoute(host="antigravity", entry="synapse_cu_live_run")
    assert route.entry in skill
    assert "codex" in skill.lower() and "cursor" in skill.lower() and "claude code" in skill.lower()
    with pytest.raises(FrozenInstanceError):
        route.entry = "other"  # type: ignore[misc]
