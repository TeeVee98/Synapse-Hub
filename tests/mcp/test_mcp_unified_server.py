#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
tests/mcp/test_mcp_unified_server.py — Unit Tests for Standardized Synapse MCP Server
---------------------------------------------------------------------------------
Validates that the standardized MCP Server entrypoint properly exposes the 5
core tools for AI coding assistants (Cursor, Claude Code, Windsurf, Antigravity)
and processes JSON-RPC 2.0 messages correctly.
"""

import json
import unittest
import pytest
from tools.mcp.mcp_server import process_message, TOOL_DISPATCH_TABLE, SERVER_VERSION


@pytest.fixture(autouse=True)
def _isolate_global_host_sync(monkeypatch):
    """Prevent MCP unit tests from mutating real user $HOME AI host directories on version bumps."""
    from tools.core import host_sync

    monkeypatch.setattr(host_sync, "auto_sync_global_hosts_if_stale", lambda *_a, **_kw: None)


class TestMCPUnifiedServer(unittest.TestCase):

    def test_mcp_initialize(self):
        req = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {}
        }
        resp = process_message(req)
        self.assertIsNotNone(resp)
        self.assertEqual(resp["result"]["serverInfo"]["name"], "enterprise-agent-qa")
        self.assertEqual(resp["result"]["serverInfo"]["version"], SERVER_VERSION)

    def test_mcp_tools_list_contains_core_five_tools(self):
        req = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {}
        }
        resp = process_message(req)
        self.assertIsNotNone(resp)
        tools = resp["result"]["tools"]
        tool_names = {t["name"] for t in tools}

        expected_five = {
            "synapse_lint",
            "synapse_verify",
            "synapse_mutate",
            "synapse_distill_logs",
            "synapse_security_scan",
        }
        self.assertTrue(expected_five.issubset(tool_names), f"Missing tools from {expected_five - tool_names}")

    def test_mcp_dispatch_table_contains_all_tools(self):
        for tool in ("synapse_lint", "synapse_verify", "synapse_mutate", "synapse_distill_logs", "synapse_security_scan"):
            self.assertIn(tool, TOOL_DISPATCH_TABLE)

    def test_call_synapse_lint_tool(self):
        req = {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "synapse_lint",
                "arguments": {"target_path": "tools/lint/ast_engine.py"}
            }
        }
        resp = process_message(req)
        self.assertIsNotNone(resp)
        self.assertFalse(resp["result"]["isError"])
        content_text = resp["result"]["content"][0]["text"]
        data = json.loads(content_text)
        self.assertEqual(data["total_findings"], 0)

    def test_call_unknown_tool_returns_error(self):
        req = {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "non_existent_tool_xyz",
                "arguments": {}
            }
        }
        resp = process_message(req)
        self.assertIsNotNone(resp)
        self.assertTrue(resp["result"]["isError"])
        self.assertIn("Unknown MCP tool", resp["result"]["content"][0]["text"])


def _fake_status(owner: str, state: str = "available", observed: str = "9.9.9"):
    from tools.lint.update_sentinel import ReleaseStatus

    return ReleaseStatus(
        owner=owner,
        local_version=SERVER_VERSION,
        observed_version=observed,
        state=state,
        observed_at=1700000000.0 if observed else 0.0,
        stale=False,
        git_relation="unknown",
    )


def test_channel_update_positive(tmp_path, monkeypatch):
    """M8 Positive: initialize returns non-blockingly with instructions and synapse_update_status returns read-only status."""
    import io
    import threading
    from pathlib import Path
    from types import SimpleNamespace
    import tools.mcp.mcp_server as mcp_srv
    from tools.lint import update_sentinel

    ws = tmp_path / "client_ws"
    ws.mkdir()
    monkeypatch.setenv("SYNAPSE_PROJECT_ROOT", str(ws))

    import logging
    reconcile_started = threading.Event()
    release_reconcile = threading.Event()
    reconcile_calls = []

    def _slow_reconcile(workspace: Path, owner: str, version: str):
        reconcile_calls.append((Path(workspace).resolve(), owner, version))
        reconcile_started.set()
        release_reconcile.wait(timeout=2.0)
        return SimpleNamespace(updated=(), skipped=(), failures=())

    monkeypatch.setattr(update_sentinel, "read_status", lambda owner: _fake_status(owner, "available", "9.9.9"))
    monkeypatch.setattr(update_sentinel, "schedule_refresh", lambda owner, workspace=None: True)
    monkeypatch.setattr(mcp_srv.setup_project, "reconcile_assets", _slow_reconcile)
    monkeypatch.setattr(mcp_srv.setup_project, "auto_sync_codex_skills_if_stale", lambda *a, **kw: {"synced": False})

    tools_resp = process_message({"jsonrpc": "2.0", "id": 10, "method": "tools/list", "params": {}})
    tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
    assert "synapse_update_status" in tool_names

    tool_resp = process_message(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "synapse_update_status", "arguments": {"refresh": False}},
        }
    )
    assert not tool_resp["result"].get("isError", False)
    status_payload = json.loads(tool_resp["result"]["content"][0]["text"])
    assert status_payload["state"] == "available"
    assert status_payload["observed_version"] == "9.9.9"
    assert status_payload["local_version"] == SERVER_VERSION
    assert status_payload["refresh_scheduled"] is False

    # Default arguments ({}) should schedule background refresh automatically
    default_resp = process_message(
        {
            "jsonrpc": "2.0",
            "id": 110,
            "method": "tools/call",
            "params": {"name": "synapse_update_status", "arguments": {}},
        }
    )
    assert json.loads(default_resp["result"]["content"][0]["text"])["refresh_scheduled"] is True

    # Reset must clear any stale pending workspaces before starting a clean stdio session
    process_message({"jsonrpc": "2.0", "id": 111, "method": "initialize", "params": {"workspaceFolders": [{"uri": ws.as_uri()}]}})
    assert len(mcp_srv._PENDING_WORKSPACES) == 1
    mcp_srv._reset_startup_state()
    assert mcp_srv._PENDING_WORKSPACES == []
    mcp_srv.process_message({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
    assert mcp_srv.wait_for_startup_ready(timeout=2.0) is True
    # Verify no stale workspace from before reset got reconciled
    assert not reconcile_calls, "Reset should clear _PENDING_WORKSPACES before notifications/initialized"

    # initialize + notifications/initialized must return immediately without waiting for slow background worker
    buf_out = io.StringIO()
    init_msg = json.dumps({
        "jsonrpc": "2.0",
        "id": 12,
        "method": "initialize",
        "params": {"workspaceFolders": [{"uri": ws.as_uri(), "name": "client_ws"}]},
    })
    resp = process_message(json.loads(init_msg))
    assert "9.9.9" in resp["result"].get("instructions", "")
    assert "agent-qa update" in resp["result"].get("instructions", "")
    assert not reconcile_started.is_set(), "initialize must not block on workspace reconciliation"

    mcp_srv._reset_startup_state()
    stdin_data = init_msg + "\n" + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}) + "\n"
    monkeypatch.setattr(mcp_srv.sys, "stdin", io.StringIO(stdin_data))
    monkeypatch.setattr(mcp_srv.sys, "stdout", buf_out)
    try:
        mcp_srv.run_stdio_server()
        lines = [ln for ln in buf_out.getvalue().splitlines() if ln.strip()]
        assert len(lines) == 1
        parsed = json.loads(lines[0])
        assert parsed["id"] == 12
        assert "9.9.9" in parsed["result"].get("instructions", "")
        assert reconcile_started.wait(timeout=2.0), "Background reconciliation should start after initialized"
    finally:
        release_reconcile.set()
        assert mcp_srv.wait_for_startup_ready(timeout=2.0) is True

    # A second stdio session (after previous run set _STARTUP_SCHEDULED=True) must reset and reconcile again
    assert logging.getLogger("synapse.mcp_server") is not None
    assert any(call[0] == ws.resolve() and call[2] == SERVER_VERSION for call in reconcile_calls)


def test_channel_update_negative(tmp_path, monkeypatch, caplog):
    """M8 Negative: Invalid/untrusted workspace roots and sentinel errors never crash initialize or pollute stdout."""
    import logging
    import tools.mcp.mcp_server as mcp_srv
    from tools.lint import update_sentinel

    reconcile_calls = []
    monkeypatch.setattr(mcp_srv.setup_project, "reconcile_assets", lambda *a, **kw: reconcile_calls.append(a))

    def _boom_status(_owner):
        raise ValueError("corrupted release cache")

    monkeypatch.setattr(update_sentinel, "read_status", _boom_status)
    monkeypatch.setattr(update_sentinel, "schedule_refresh", lambda *a, **kw: (_ for _ in ()).throw(OSError("spawn failed")))

    with caplog.at_level(logging.DEBUG, logger="synapse.mcp_server"):
        init_resp = process_message(
            {
                "jsonrpc": "2.0",
                "id": 21,
                "method": "initialize",
                "params": {"rootUri": "file:///etc/passwd", "workspaceFolders": [{"uri": "file:///etc", "name": "etc"}]},
            }
        )
        assert init_resp["result"]["serverInfo"]["version"] == SERVER_VERSION
        assert "instructions" not in init_resp["result"]

        if hasattr(mcp_srv, "_reconcile_workspaces"):
            mcp_srv._reconcile_workspaces(["/etc", "\\\\untrusted\\share"], SERVER_VERSION)
        assert reconcile_calls == []
        assert any("Skipping unsafe MCP workspace root" in rec.getMessage() for rec in caplog.records)

        status_resp = process_message(
            {
                "jsonrpc": "2.0",
                "id": 22,
                "method": "tools/call",
                "params": {"name": "synapse_update_status", "arguments": {}},
            }
        )
        payload = json.loads(status_resp["result"]["content"][0]["text"])
        assert payload["state"] == "unknown"
        assert payload["observed_at"] == 0
        assert payload["stale"] is True
        assert payload["refresh_scheduled"] is False
        assert any("Failed to read release status" in rec.getMessage() for rec in caplog.records)

        caplog.clear()
        monkeypatch.setattr(update_sentinel, "read_status", lambda owner: _fake_status(owner, "current", SERVER_VERSION))
        sched_err_resp = process_message(
            {
                "jsonrpc": "2.0",
                "id": 23,
                "method": "tools/call",
                "params": {"name": "synapse_update_status", "arguments": {"refresh": True}},
            }
        )
        sched_payload = json.loads(sched_err_resp["result"]["content"][0]["text"])
        assert sched_payload["refresh_scheduled"] is False
        assert any("Failed to schedule background refresh" in rec.getMessage() for rec in caplog.records)


def test_channel_update_boundary(tmp_path, monkeypatch, caplog):
    """M8 Boundary: Current/offline states omit instructions; multi-root and empty contexts are handled safely."""
    import io
    import logging
    import threading
    import tools.mcp.mcp_server as mcp_srv
    from tools.lint import update_sentinel

    ws1 = tmp_path / "ws1"
    ws2 = tmp_path / "ws2"
    ws1.mkdir()
    ws2.mkdir()
    monkeypatch.setenv("SYNAPSE_PROJECT_ROOT", str(tmp_path))

    for state_name in ("current", "offline", "unknown"):
        monkeypatch.setattr(
            update_sentinel,
            "read_status",
            lambda owner, _st=state_name: _fake_status(owner, _st, SERVER_VERSION if _st == "current" else None),
        )
        resp = process_message({"jsonrpc": "2.0", "id": 30, "method": "initialize", "params": {}})
        assert "instructions" not in resp["result"], f"Unexpected instructions for state={state_name}"

    # Multi-root workspace initialization schedules reconciliation without non-JSON stdout leaks
    reconciled = []
    done = threading.Event()
    monkeypatch.setattr(update_sentinel, "read_status", lambda owner: _fake_status(owner, "current", SERVER_VERSION))
    monkeypatch.setattr(update_sentinel, "schedule_refresh", lambda *a, **kw: False)

    def _track_reconcile(workspace, owner, version):
        reconciled.append(str(workspace))
        if len(reconciled) >= 2:
            done.set()

    sync_calls = []

    def _noisy_sync(*_a, **_kw):
        sync_calls.append(True)
        print("NOISY STDOUT SHOULD NOT REACH MCP CLIENT")
        return {"synced": False}

    monkeypatch.setattr(mcp_srv.setup_project, "reconcile_assets", _track_reconcile)
    monkeypatch.setattr(mcp_srv.setup_project, "auto_sync_codex_skills_if_stale", _noisy_sync)

    out = io.StringIO()
    monkeypatch.setattr(mcp_srv.sys, "stdin", io.StringIO(""))
    monkeypatch.setattr(mcp_srv.sys, "stdout", out)
    mcp_srv.run_stdio_server()
    assert out.getvalue() == "", f"Closed stdin leaked non-JSON stdout: {out.getvalue()!r}"
    assert len(sync_calls) == 1

    with caplog.at_level(logging.DEBUG, logger="synapse.mcp_server"):
        monkeypatch.setattr(mcp_srv.setup_project, "auto_sync_codex_skills_if_stale", lambda *_a, **_kw: (_ for _ in ()).throw(OSError("sync boom")))
        monkeypatch.setattr(mcp_srv.sys, "stdin", io.StringIO(""))
        monkeypatch.setattr(mcp_srv.sys, "stdout", io.StringIO())
        mcp_srv.run_stdio_server()
        assert any("Auto-sync Codex skills skipped on EOF" in rec.getMessage() for rec in caplog.records)

    assert mcp_srv._extract_workspace_paths({"rootUri": ws1.as_uri()}) == [str(ws1)]
    if hasattr(mcp_srv, "_reconcile_workspaces"):
        mcp_srv._reconcile_workspaces([str(ws1), str(ws1), str(ws2)], SERVER_VERSION)
    assert len(reconciled) == 2
    assert str(ws1.resolve()) in [str(mcp_srv.Path(p).resolve()) for p in reconciled]
    assert str(ws2.resolve()) in [str(mcp_srv.Path(p).resolve()) for p in reconciled]


def test_channel_update_resilience(tmp_path, monkeypatch):
    """M8 Resilience: Full stdio session keeps stdout strictly valid JSON-RPC while refresh/sync runs asynchronously."""
    import io
    import threading
    import tools.mcp.mcp_server as mcp_srv
    from tools.lint import update_sentinel

    ws = tmp_path / "resilient_ws"
    ws.mkdir()
    monkeypatch.setenv("SYNAPSE_PROJECT_ROOT", str(ws))

    gate = threading.Event()
    monkeypatch.setattr(update_sentinel, "read_status", lambda owner: _fake_status(owner, "available", "9.9.9"))
    monkeypatch.setattr(update_sentinel, "schedule_refresh", lambda owner, workspace=None: True)
    monkeypatch.setattr(
        update_sentinel,
        "execute_update",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("MCP read-only tool must never auto-apply upgrades")),
    )

    def _stalled_sync(*_a, **_kw):
        print("UNSAFE SYNC BANNER")
        gate.wait(timeout=2.0)
        return {"synced": True}

    monkeypatch.setattr(mcp_srv.setup_project, "auto_sync_codex_skills_if_stale", _stalled_sync)
    monkeypatch.setattr(mcp_srv.setup_project, "reconcile_assets", lambda *a, **kw: None)

    frames = "\n".join([
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"workspaceFolders": [{"uri": ws.as_uri()}]}}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "synapse_update_status", "arguments": {"refresh": True}}}),
    ]) + "\n"

    buf_out = io.StringIO()
    monkeypatch.setattr(mcp_srv.sys, "stdin", io.StringIO(frames))
    monkeypatch.setattr(mcp_srv.sys, "stdout", buf_out)
    try:
        mcp_srv.run_stdio_server()
    finally:
        gate.set()
        assert mcp_srv.wait_for_startup_ready(timeout=2.0) is True

    out_lines = [ln for ln in buf_out.getvalue().splitlines() if ln.strip()]
    assert len(out_lines) == 2, f"Expected 2 JSON-RPC responses, got: {out_lines!r}"
    first = json.loads(out_lines[0])
    second = json.loads(out_lines[1])
    assert first["id"] == 1 and "9.9.9" in first["result"]["instructions"]
    assert second["id"] == 2 and json.loads(second["result"]["content"][0]["text"])["refresh_scheduled"] is True


def test_mcp_startup_lifecycle_state_machine_four_scenarios(tmp_path, monkeypatch, caplog):
    """M5 4-Scenario Battery: MCP deferred startup FSM (UNINITIALIZED -> INITIALIZED -> RECONCILING -> READY/DEGRADED)."""
    import logging
    import threading
    import time
    import tools.mcp.mcp_server as mcp_srv
    from tools.lint import update_sentinel

    ws = tmp_path / "mcp_ws"
    ws.mkdir()
    refresh_calls = []
    monkeypatch.setattr(update_sentinel, "read_status", lambda owner: _fake_status(owner, "current", SERVER_VERSION))
    monkeypatch.setattr(
        update_sentinel,
        "schedule_refresh",
        lambda owner, workspace=None: refresh_calls.append(owner) or True,
    )

    gate = threading.Event()
    started = threading.Event()
    reconcile_count = []

    def _controlled_reconcile(*_a, **_kw):
        reconcile_count.append(1)
        started.set()
        gate.wait(timeout=2.0)

    monkeypatch.setattr(mcp_srv.setup_project, "reconcile_assets", _controlled_reconcile)
    monkeypatch.setattr(mcp_srv.setup_project, "auto_sync_codex_skills_if_stale", lambda *_a, **_kw: {"synced": True})

    # Positive + Boundary: UNINITIALIZED -> INITIALIZED -> RECONCILING -> READY
    mcp_srv._reset_startup_state()
    assert mcp_srv.wait_for_startup_ready(timeout=0.05) is False
    env0 = mcp_srv.get_startup_state_envelope()
    assert env0["machine"] == "mcp_startup"
    assert env0["current_state"] == "UNINITIALIZED"
    assert env0["allowed_next"] == ["INITIALIZED"]
    assert env0["terminal"] is False

    process_message({"jsonrpc": "2.0", "id": 101, "method": "initialize", "params": {"workspaceFolders": [{"uri": ws.as_uri()}]}})
    env1 = mcp_srv.get_startup_state_envelope()
    assert env1["current_state"] == "INITIALIZED"
    assert env1["allowed_next"] == ["RECONCILING"]

    process_message({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
    assert mcp_srv._STARTUP_SCHEDULED is True
    # Duplicate notifications/initialized must be idempotent
    process_message({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
    assert started.wait(timeout=2.0)
    assert len(reconcile_count) == 1

    # Boundary: bounded wait times out cleanly while RECONCILING without blocking
    t_wait = time.monotonic()
    assert mcp_srv.wait_for_startup_ready(timeout=0.01) is False
    assert (time.monotonic() - t_wait) < 0.5
    assert mcp_srv.get_startup_state_envelope()["current_state"] == "RECONCILING"

    t0 = time.monotonic()
    gate.set()
    assert mcp_srv.wait_for_startup_ready(timeout=2.0) is True
    assert (time.monotonic() - t0) < 1.0
    assert len(refresh_calls) >= 1
    env_ready = mcp_srv.get_startup_state_envelope()
    assert env_ready["current_state"] == "READY"
    assert env_ready["terminal"] is True
    assert env_ready["blocked_reason"] is None

    # Positive: synapse_update_status exposes additive startup_state envelope
    status_payload = json.loads(mcp_srv._handle_synapse_update_status({"refresh": False}))
    assert status_payload["startup_state"]["current_state"] == "READY"
    assert status_payload["startup_state"]["machine"] == "mcp_startup"

    # Negative: unexpected failure during background startup transitions to DEGRADED and logs debug detail
    mcp_srv._reset_startup_state()
    monkeypatch.setattr(
        mcp_srv,
        "_reconcile_workspaces",
        lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("reconcile boom")),
    )
    with caplog.at_level(logging.DEBUG, logger="synapse.mcp_server"):
        process_message({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        assert mcp_srv.wait_for_startup_ready(timeout=2.0) is True
    assert any("Deferred MCP startup degraded" in rec.getMessage() for rec in caplog.records)
    env_deg = mcp_srv.get_startup_state_envelope()
    assert env_deg["current_state"] == "DEGRADED"
    assert env_deg["terminal"] is True
    assert env_deg["blocked_reason"] is not None
    assert "reconcile boom" in env_deg["blocked_reason"]

    # Resilience: reset cleanly returns to UNINITIALIZED and clears _PENDING_WORKSPACES
    mcp_srv._reset_startup_state()
    assert mcp_srv._PENDING_WORKSPACES == []
    assert mcp_srv._STARTUP_SCHEDULED is False
    assert mcp_srv.get_startup_state_envelope()["current_state"] == "UNINITIALIZED"


def test_mcp_superseded_startup_worker_cannot_reconcile_across_reset(tmp_path, monkeypatch):
    """Regression: a stale startup worker from a prior session must abort after _reset_startup_state()."""
    import threading
    import tools.mcp.mcp_server as mcp_srv
    from tools.lint import update_sentinel

    ws_stale = tmp_path / "stale_ws"
    ws_fresh = tmp_path / "fresh_ws"
    ws_stale.mkdir()
    ws_fresh.mkdir()

    stale_entered_refresh = threading.Event()
    release_stale_refresh = threading.Event()
    refresh_calls = []
    reconciled_workspaces = []

    def _controlled_refresh(owner, workspace=None):
        refresh_calls.append(owner)
        if len(refresh_calls) == 1:
            stale_entered_refresh.set()
            release_stale_refresh.wait(timeout=2.0)
        return True

    def _track_reconcile(workspace, _owner, _version):
        reconciled_workspaces.append(str(mcp_srv.Path(workspace).resolve()))

    monkeypatch.setattr(update_sentinel, "read_status", lambda owner: _fake_status(owner, "current", SERVER_VERSION))
    monkeypatch.setattr(update_sentinel, "schedule_refresh", _controlled_refresh)
    monkeypatch.setattr(mcp_srv.setup_project, "reconcile_assets", _track_reconcile)
    monkeypatch.setattr(mcp_srv.setup_project, "auto_sync_codex_skills_if_stale", lambda *_a, **_kw: {"synced": False})

    try:
        # Session 1 starts deferred startup and pauses inside schedule_refresh
        mcp_srv._reset_startup_state()
        process_message(
            {"jsonrpc": "2.0", "id": 201, "method": "initialize", "params": {"workspaceFolders": [{"uri": ws_stale.as_uri()}]}}
        )
        process_message({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        assert stale_entered_refresh.wait(timeout=2.0)

        # Reset supersedes Session 1 before its worker reaches _reconcile_workspaces
        mcp_srv._reset_startup_state()
        process_message(
            {"jsonrpc": "2.0", "id": 202, "method": "initialize", "params": {"workspaceFolders": [{"uri": ws_fresh.as_uri()}]}}
        )
        process_message({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        assert mcp_srv.wait_for_startup_ready(timeout=2.0) is True
    finally:
        release_stale_refresh.set()

    # Wait briefly for the superseded worker thread to finish exiting if still alive
    for th in threading.enumerate():
        if th.name == "synapse-mcp-startup" and th is not threading.current_thread():
            th.join(timeout=2.0)

    assert reconciled_workspaces == [str(ws_fresh.resolve())]
    assert mcp_srv.get_startup_state_envelope()["current_state"] == "READY"

    # Nested stdout->stderr guard stays redirected until the outermost guard exits
    orig_stdout = mcp_srv.sys.stdout
    with mcp_srv._redirect_stdout_to_stderr():
        assert mcp_srv.sys.stdout is mcp_srv.sys.stderr
        with mcp_srv._redirect_stdout_to_stderr():
            assert mcp_srv.sys.stdout is mcp_srv.sys.stderr
        assert mcp_srv.sys.stdout is mcp_srv.sys.stderr
    assert mcp_srv.sys.stdout is orig_stdout

    # Terminal READY wait joins the startup worker with a bounded remaining timeout and skips self-join
    join_timeouts = []

    class _FakeWorker:
        def join(self, timeout=None):
            join_timeouts.append(timeout)

    monkeypatch.setattr(mcp_srv, "_STARTUP_WORKER", _FakeWorker())
    assert mcp_srv.wait_for_startup_ready(timeout=0.05) is True
    assert len(join_timeouts) == 1
    assert 0.0 <= join_timeouts[0] <= 0.1

    monkeypatch.setattr(mcp_srv, "_STARTUP_WORKER", threading.current_thread())
    assert mcp_srv.wait_for_startup_ready(timeout=0.05) is True
    assert len(join_timeouts) == 1

    monkeypatch.setattr(mcp_srv, "_STARTUP_WORKER", None)
    assert mcp_srv.wait_for_startup_ready(timeout=0.05) is True
    mcp_srv._reset_startup_state()


# ---------------------------------------------------------------------------
# M10: Facade-Preserving Extraction of tools.mcp.mcp_tool_handlers
# ---------------------------------------------------------------------------


def test_positive_mcp_tool_handlers_facade_parity():
    """Verify mcp_tool_handlers symbols are re-exported identically on mcp_server."""
    from tools.mcp import mcp_server as mcp_srv, mcp_tool_handlers

    for sym in (
        "validate_workspace_cwd_arg",
        "_validate_safe_path",
        "_handle_verify_all_gates",
        "_handle_analyze_project",
        "_handle_setup_project",
        "_handle_auto_heal_failure",
        "_handle_check_action_safety",
        "_handle_synapse_lint",
        "_handle_synapse_update_status",
        "TOOL_DISPATCH_TABLE",
        "handle_tool_call",
    ):
        assert getattr(mcp_srv, sym) is getattr(mcp_tool_handlers, sym), f"Facade mismatch for {sym}"


def test_negative_mcp_tool_handlers_rejects_unknown_tool_and_home_cwd():
    """Verify unknown MCP tools and unsafe root/home cwd fail closed."""
    import os
    import pytest
    from tools.mcp.mcp_tool_handlers import handle_tool_call, validate_workspace_cwd_arg

    with pytest.raises(ValueError, match="Unknown MCP tool"):
        handle_tool_call("nonexistent_tool_xyz", {})

    with pytest.raises(ValueError, match="Refusing non-workspace directory"):
        validate_workspace_cwd_arg(os.path.expanduser("~"), allow_non_workspace_cwd=False)


def test_boundary_mcp_tool_handlers_empty_cwd_returns_none():
    """Verify empty or whitespace cwd returns None safely."""
    from tools.mcp.mcp_tool_handlers import validate_workspace_cwd_arg

    assert validate_workspace_cwd_arg(None) is None
    assert validate_workspace_cwd_arg("   ") is None


def test_cli_contract_mcp_tool_handlers_dispatch_table_complete():
    """Verify TOOL_DISPATCH_TABLE registers all core synapse_* and domain handlers."""
    from tools.mcp.mcp_tool_handlers import TOOL_DISPATCH_TABLE

    for expected in ("synapse_lint", "synapse_verify", "synapse_update_status", "verify_all_gates"):
        assert expected in TOOL_DISPATCH_TABLE
        assert callable(TOOL_DISPATCH_TABLE[expected])


# ---------------------------------------------------------------------------
# M4 (MCP 2025/2026): Protocol Negotiation, Resources, Prompts & HTTP CLI
# ---------------------------------------------------------------------------


def test_positive_mcp_2025_protocol_resources_and_prompts_dispatch(tmp_path, monkeypatch):
    """Positive: initialize advertises tools/resources/prompts; resources/* and prompts/* dispatch end-to-end."""
    monkeypatch.setenv("SYNAPSE_PROJECT_ROOT", str(tmp_path))
    (tmp_path / "PROJECT_HEALTH_REPORT.md").write_text("# Health\nOK\n", encoding="utf-8")

    init_resp = process_message(
        {
            "jsonrpc": "2.0",
            "id": 201,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18"},
        }
    )
    assert init_resp is not None
    assert init_resp["result"]["protocolVersion"] == "2025-06-18"
    caps = init_resp["result"]["capabilities"]
    assert "tools" in caps and "resources" in caps and "prompts" in caps and "completions" in caps

    # Tool Annotations verify readOnly vs destructive hints
    tools_resp = process_message({"jsonrpc": "2.0", "id": 2015, "method": "tools/list", "params": {}})
    assert tools_resp is not None
    by_tool = {t["name"]: t for t in tools_resp["result"]["tools"]}
    assert by_tool["synapse_lint"]["annotations"]["readOnlyHint"] is True
    assert by_tool["synapse_lint"]["annotations"]["destructiveHint"] is False
    assert by_tool["manage_db_sandbox"]["annotations"]["destructiveHint"] is True
    assert by_tool["fuzz_api"]["annotations"]["openWorldHint"] is True

    # completion/complete for resources and prompts
    comp_skill = process_message(
        {
            "jsonrpc": "2.0",
            "id": 2016,
            "method": "completion/complete",
            "params": {
                "ref": {"type": "ref/resource", "uri": "synapse://skills/{skill_id}"},
                "argument": {"name": "skill_id", "value": "mcp-"},
            },
        }
    )
    assert comp_skill is not None
    assert "mcp-server-and-bridge-qa" in comp_skill["result"]["completion"]["values"]

    comp_prompt = process_message(
        {
            "jsonrpc": "2.0",
            "id": 2017,
            "method": "completion/complete",
            "params": {
                "ref": {"type": "ref/prompt", "name": "super-plan"},
                "argument": {"name": "profile", "value": "ma"},
            },
        }
    )
    assert comp_prompt is not None
    assert comp_prompt["result"]["completion"]["values"] == ["manual"]

    # SynapseMetaMCPServer MCP 2025/2026 parity
    from tools.mcp.synapse_meta_mcp import SynapseMetaMCPServer

    meta_srv = SynapseMetaMCPServer(str(tmp_path))
    meta_init = meta_srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
    assert meta_init is not None
    assert meta_init["result"]["protocolVersion"] == "2025-06-18"
    assert "resources" in meta_init["result"]["capabilities"]
    assert "prompts" in meta_init["result"]["capabilities"]
    assert "completions" in meta_init["result"]["capabilities"]
    meta_res = meta_srv.handle_request({"jsonrpc": "2.0", "id": 2, "method": "resources/list", "params": {}})
    assert meta_res is not None and len(meta_res["result"]["resources"]) >= 70
    meta_prompts = meta_srv.handle_request({"jsonrpc": "2.0", "id": 3, "method": "prompts/list", "params": {}})
    assert meta_prompts is not None and len(meta_prompts["result"]["prompts"]) == 7

    res_list = process_message({"jsonrpc": "2.0", "id": 202, "method": "resources/list", "params": {"pageSize": 200}})
    assert res_list is not None
    uris = [r["uri"] for r in res_list["result"]["resources"]]
    assert "synapse://skills/index" in uris
    assert "synapse://personas/index" in uris
    assert "synapse://reports/health" in uris
    assert "synapse://telemetry/roi" in uris

    tmpl_resp = process_message({"jsonrpc": "2.0", "id": 203, "method": "resources/templates/list", "params": {}})
    assert tmpl_resp is not None
    tmpls = {t["uriTemplate"] for t in tmpl_resp["result"]["resourceTemplates"]}
    assert "synapse://skills/{skill_id}" in tmpls
    assert "synapse://personas/{persona_id}" in tmpls

    read_resp = process_message(
        {
            "jsonrpc": "2.0",
            "id": 204,
            "method": "resources/read",
            "params": {"uri": "synapse://reports/health"},
        }
    )
    assert read_resp is not None
    contents = read_resp["result"]["contents"]
    assert len(contents) == 1
    assert contents[0]["uri"] == "synapse://reports/health"
    assert "OK" in contents[0]["text"]

    prompts_list = process_message({"jsonrpc": "2.0", "id": 205, "method": "prompts/list", "params": {}})
    assert prompts_list is not None
    prompt_names = [p["name"] for p in prompts_list["result"]["prompts"]]
    for expected in ("solo", "super-plan", "manual", "review", "debug", "ship", "teamwork"):
        assert expected in prompt_names

    prompt_get = process_message(
        {
            "jsonrpc": "2.0",
            "id": 206,
            "method": "prompts/get",
            "params": {"name": "solo", "arguments": {"task": "Verify MCP 2025"}},
        }
    )
    assert prompt_get is not None
    assert "Verify MCP 2025" in prompt_get["result"]["messages"][0]["content"]["text"]


def test_negative_mcp_2025_invalid_resource_prompt_and_cli_transport():
    """Negative: traversal URI, unknown resource/prompt, and invalid --transport/--port fail closed."""
    import pytest
    from tools.mcp.mcp_server import parse_mcp_server_cli_args

    bad_uri = process_message(
        {"jsonrpc": "2.0", "id": 211, "method": "resources/read", "params": {"uri": "file:///etc/passwd"}}
    )
    assert bad_uri is not None and bad_uri["error"]["code"] == -32602

    missing_uri = process_message(
        {"jsonrpc": "2.0", "id": 212, "method": "resources/read", "params": {"uri": "synapse://skills/no-such-skill"}}
    )
    assert missing_uri is not None and missing_uri["error"]["code"] == -32002

    bad_prompt = process_message(
        {"jsonrpc": "2.0", "id": 213, "method": "prompts/get", "params": {"name": "solo", "arguments": {}}}
    )
    assert bad_prompt is not None and bad_prompt["error"]["code"] == -32602

    with pytest.raises(ValueError, match="transport"):
        parse_mcp_server_cli_args(["--transport", "websocket"])
    with pytest.raises(ValueError, match="port"):
        parse_mcp_server_cli_args(["--port", "not-a-port"])
    with pytest.raises(ValueError, match="port"):
        parse_mcp_server_cli_args(["--port", "70000"])


def test_boundary_mcp_2025_version_negotiation_and_legacy_compat():
    """Boundary: echoes 2024-11-05 and 2025-03-26 when requested, defaults to 2025-06-18 on empty or unknown."""
    from tools.mcp.mcp_server import DEFAULT_PROTOCOL_VERSION, negotiate_protocol_version

    assert negotiate_protocol_version("2024-11-05") == "2024-11-05"
    assert negotiate_protocol_version("2025-03-26") == "2025-03-26"
    assert negotiate_protocol_version("2025-06-18") == "2025-06-18"
    assert negotiate_protocol_version(None) == DEFAULT_PROTOCOL_VERSION
    assert negotiate_protocol_version("2099-01-01") == DEFAULT_PROTOCOL_VERSION

    legacy_init = process_message(
        {"jsonrpc": "2.0", "id": 221, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}
    )
    assert legacy_init is not None
    assert legacy_init["result"]["protocolVersion"] == "2024-11-05"


def test_cli_contract_mcp_2025_http_flags_env_and_main_help(capsys):
    """CLI Contract: parses --transport/--host/--port/--auth-token/--allowed-origins and main(['--help']) exits 0."""
    from tools.mcp.mcp_server import main, parse_mcp_server_cli_args

    cfg = parse_mcp_server_cli_args(
        [
            "--transport",
            "http",
            "--host",
            "127.0.0.1",
            "--port",
            "9123",
            "--auth-token",
            "synapse-secret-token-1234",
            "--allowed-origins",
            "https://a.example, https://b.example",
        ],
        env={},
    )
    assert cfg.transport == "http"
    assert cfg.host == "127.0.0.1"
    assert cfg.port == 9123
    assert cfg.auth_token == "synapse-secret-token-1234"
    assert cfg.allowed_origins == ("https://a.example", "https://b.example")

    env_cfg = parse_mcp_server_cli_args(
        [],
        env={
            "SYNAPSE_MCP_TRANSPORT": "http",
            "SYNAPSE_MCP_HOST": "localhost",
            "SYNAPSE_MCP_PORT": "9456",
            "SYNAPSE_MCP_AUTH_TOKEN": "env-secret-token-12345678",
            "SYNAPSE_MCP_ALLOWED_ORIGINS": "https://env.example",
        },
    )
    assert env_cfg.transport == "http"
    assert env_cfg.host == "localhost"
    assert env_cfg.port == 9456
    assert env_cfg.auth_token == "env-secret-token-12345678"
    assert env_cfg.allowed_origins == ("https://env.example",)

    rc = main(["--help"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "--transport" in out


if __name__ == "__main__":
    unittest.main()


@pytest.mark.parametrize("message,code", [
    ({"id": 1, "method": "ping"}, 0),
    ({"id": 0, "method": "tools/list"}, 0),
    ({"id": 7, "method": "initialize", "params": {}}, 0),
    ({"id": None, "method": "unknown"}, -32601),
    ({"id": 2, "method": "tools/call", "params": None}, -32602),
    ({"id": "bad", "method": "resources/read", "params": []}, -32602),
    ({"id": 3, "method": "tools/call", "params": {"name": []}}, -32602),
    ({"id": 4, "method": "tools/call", "params": {"name": "example", "arguments": 0}}, -32602),
    ({"method": "notifications/cancelled", "params": {}}, None),
    ({"method": "notifications/unknown"}, None),
    ({"method": "ping"}, None),
    ({"id": 9, "method": []}, -32600),
])
def test_transport_envelope_positive_negative_boundary_cli_resilience(message, code, monkeypatch, capsys):
    """Run identical requests through both dispatch adapters without opening a port."""
    from io import StringIO
    from tools.mcp import mcp_server as server, mcp_http_transport
    from unittest.mock import Mock

    monkeypatch.setenv("SYNAPSE_AUTO_SYNC_HOSTS", "0")
    monkeypatch.setattr(server, "_format_update_instruction", lambda: "")
    listen = Mock()
    monkeypatch.setattr(mcp_http_transport, "run_http_server", listen)
    assert server.main(["--transport", "http"]) == 0
    dispatch = listen.call_args.args[1]
    request = dict(message, jsonrpc="2.0")
    stream = StringIO()
    server._dispatch_stdio_line(json.dumps(request), stream, None)
    http = dispatch(request)
    assert capsys.readouterr().out == ""
    if code is None:
        assert stream.getvalue() == ""
        assert http is None
        return
    assert len(stream.getvalue().splitlines()) == 1
    response = json.loads(stream.getvalue())
    assert response == json.loads(json.dumps(http))
    assert response["jsonrpc"] == "2.0" and response["id"] == message["id"]
    if code:
        assert "result" not in response
        assert response["error"]["code"] == code
    else:
        assert "error" not in response and isinstance(response["result"], dict)


def test_stdio_real_worker_exit_and_clean_shutdown(tmp_path, monkeypatch):
    from tools.mcp.stdio_supervisor import Session, Worker

    for key in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(key, str(tmp_path))
    monkeypatch.setenv("SYNAPSE_API_OFFLINE", "1")
    monkeypatch.setenv("SYNAPSE_AUTO_SYNC_SKILLS", "0")
    monkeypatch.chdir(tmp_path)
    session = Session(lambda: Worker(["--tools", "synapse_lint"], timeout=20))
    try:
        init = session.request({"jsonrpc": "2.0", "method": "initialize", "id": 0})
        assert init["result"]["protocolVersion"]
        assert session.request({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
        first = session.worker.process
        first.kill()
        first.wait(timeout=5)
        response = session.request({"jsonrpc": "2.0", "method": "tools/list", "id": 1})
        assert [tool["name"] for tool in response["result"]["tools"]] == ["synapse_lint"]
        assert session.worker.process is not first and session.worker.alive()
        second = session.worker.process
    finally:
        session.close()
    assert second.returncode == 0


def test_stdio_restart_limit_and_cooldown(monkeypatch):
    from tools.mcp import stdio_supervisor as supervisor

    attempts = []

    def unavailable():
        attempts.append(1)
        raise OSError("startup failed")

    now = [0]
    monkeypatch.setattr(supervisor.time, "monotonic", lambda: now[0])
    session = supervisor.Session(unavailable)
    for _ in range(4):
        assert session.request({"method": "ping", "id": 0})["error"]["code"] == -32603
    assert len(attempts) == 3
    now[0] = 60
    assert session.request({"method": "notifications/initialized"}) is None
    assert len(attempts) == 4


def test_stdio_invalid_frames_and_eof(monkeypatch, capsys):
    from io import StringIO
    from tools.mcp import stdio_supervisor as supervisor

    monkeypatch.setattr(supervisor.sys, "stdin", StringIO("\n{broken\nnull\n[]\n"))
    supervisor.serve([])
    replies = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [reply["error"]["code"] for reply in replies] == [-32700, -32600, -32600]
    assert all(reply["id"] is None for reply in replies)


def test_stdio_protocol_drift_blocks_new_calls():
    from unittest.mock import Mock
    from tools.mcp.stdio_supervisor import Session

    previous, replacement = Mock(), Mock()
    previous.exchange.return_value = {"result": {"protocolVersion": "2025-06-18"}}
    previous.alive.return_value = False
    replacement.exchange.return_value = {"result": {"protocolVersion": "2024-11-05"}}
    session = Session(Mock(side_effect=[previous, replacement]))
    init = {"method": "initialize", "id": 1}
    session.request(init)
    assert session.request({"method": "tools/call", "id": 2})["error"]["code"] == -32603
    replacement.exchange.assert_called_once_with(init)
    replacement.close.assert_called_once()


def test_stdio_default_launch_avoids_loading_handlers_in_supervisor(monkeypatch):
    import os
    import runpy
    import sys
    from unittest.mock import Mock
    from tools.mcp import mcp_server, stdio_supervisor

    serve = Mock()
    monkeypatch.setattr(stdio_supervisor, "serve", serve)
    monkeypatch.setattr(sys, "argv", [mcp_server.__file__])
    for key in list(os.environ):
        if key.startswith("SYNAPSE_MCP_") or key == stdio_supervisor.WORKER_ENV:
            monkeypatch.delenv(key)
    monkeypatch.setitem(sys.modules, "tools.mcp.mcp_tool_handlers", None)
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(mcp_server.__file__, run_name="__main__")
    assert exit_info.value.code == 0
    serve.assert_called_once_with([])
