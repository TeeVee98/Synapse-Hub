# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Black-box loopback chat tests. Fake RPC and planner never use subscription quota."""
import http.client
import importlib
import json
from pathlib import Path
import threading
import urllib.parse
import zipfile

import pytest

from tools.computer_use import _build_cu_parser, cmd_cu
from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver


def module():
    import tools.computer_use as cu
    assert (Path(cu.__file__).parent / "chat_ui.py").exists(), "Missing loopback chat server"
    return importlib.import_module("tools.computer_use.chat_ui")


class Browser:
    def __init__(self):
        self.calls = []
        self.plans = []
        self.challenge = False
        self.after_click = False
        self.steps = [{"surface": "playwright", "action": "assert_text", "target": "body", "value": "Saved"}]

    def factory(self, profile, headless, shots):
        assert profile is None and not headless

        def rpc(method, args):
            self.calls.append((method, args))
            if method == "launch":
                assert args["headless"] is False
                self.url = args["start_url"]
                self.trace = args.get("trace_path")
            if method == "observe":
                return {"ok": True, "url": self.url, "text": "CAPTCHA" if self.challenge else "Saved",
                        "network_errors": [{"status": 503}], "console_errors": ["error"],
                        "elements": [{"ref": "@e1", "label": "Save"}]}
            if method == "act":
                if args["action"] == "click" and self.after_click:
                    self.challenge = True
                    return {"ok": False, "status": "needs_human", "challenge_detected": "captcha",
                            "performed": True, "action_ok": True}
                shots.mkdir(parents=True, exist_ok=True)
                shot = shots / "step.png"
                shot.write_bytes(b"\x89PNG\r\n\x1a\nimage")
                return {"ok": True, "url": self.url, "screenshot_path": str(shot)}
            if method == "trace_stop":
                with zipfile.ZipFile(self.trace, "w") as z:
                    z.writestr("trace.trace", json.dumps({"type": "before", "method": "goto", "params": {"url": self.url}}))
            return {"ok": True, "url": self.url}

        return VisiblePlaywrightDriver(screenshot_dir=shots, rpc_fn=rpc)

    def planner(self, argv, prompt, env, timeout_s):
        self.plans.append(argv[0])
        return json.dumps({"done": True, "steps": self.steps, "summary": "do not forward private summary"})


class Client:
    def __init__(self, server):
        self.server = server
        self.after = 0

    def request(self, path, data=None, token=True, headers=None):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        h = dict(headers or {})
        if token:
            h["X-Synapse-Ui-Token"] = self.server.token if token is True else token
        if data is not None and not isinstance(data, bytes):
            data = json.dumps(data).encode()
            h["Content-Type"] = "application/json"
        conn.request("GET" if data is None else "POST", path, data, headers=h)
        res = conn.getresponse()
        if res.getheader("Content-Type", "").startswith("text/event-stream"):
            return conn, res
        body = res.read()
        conn.close()
        if res.getheader("Content-Type", "").startswith("application/json"):
            body = json.loads(body)
        return res.status, body

    def until(self, event):
        conn, res = self.request("/api/events?after=" + str(self.after))
        assert res.status == 200
        seen = []
        try:
            for line in res:
                if line.startswith(b"id:"):
                    self.after = int(line[3:])
                if not line.startswith(b"data:"):
                    continue
                assert self.server.token.encode() not in line and b"private summary" not in line
                payload = json.loads(line[5:])
                seen.append(payload)
                if payload["event"] == event:
                    return seen
                assert payload["event"] not in ("done", "error", "stopped"), seen
                assert len(seen) <= 100
        finally:
            res.close()
            conn.close()
        raise AssertionError(seen)

    def run(self, **extra):
        return self.request("/api/run", {"goal": "Inspect the form", "url": "https://example.test/",
                                         "backend": "auto", "mode": "drive", **extra})


@pytest.fixture
def app(tmp_path, monkeypatch):
    ui = module()
    monkeypatch.chdir(tmp_path)
    browser = Browser()
    monkeypatch.setattr(ui, "discover_subscription_cli_backends", lambda: {
        "agy_cli": None, "codex_cli": "codex", "claude_cli": "claude", "ollama_local": None,
    })
    monkeypatch.setattr("tools.computer_use.planner_cli.discover_subscription_cli_backends",
                        ui.discover_subscription_cli_backends)
    server = ui.create_chat_server(driver_factory=browser.factory, planner_runner=browser.planner)
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
    thread.start()
    try:
        yield Client(server), browser
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)
        assert not thread.is_alive()


def test_positive_stream_screenshots_backend_switch_export_and_close(app):
    c, browser = app
    code, info = c.request("/api/backends")
    assert code == 200
    ready = {b["id"]: b["installed"] for b in info["backends"]}
    assert ready == {"auto": True, "agy_cli": False, "codex_cli": True, "claude_cli": True,
                     "gemini_cli": False, "ollama_local": False, "deterministic_only": True}
    assert c.request("/api/export-playwright", {})[0] == 409
    assert c.run()[0] == 202
    events = c.until("done")
    assert [e["event"] for e in events] == ["session_start", "observed", "planned", "step_done", "verified", "done"]
    step = events[3]
    assert step["ok"] and step["latency_ms"] >= 0 and step["turn"] == 1
    assert step["evidence_chain_valid"] and step["screenshot"] == "step.png"
    assert events[4]["network_errors"] == events[4]["console_errors"] == 1
    assert events[-1]["exportable"] and events[-1]["failed_steps"] == 0
    assert c.request("/api/screenshot?file=step.png") == (200, b"\x89PNG\r\n\x1a\nimage")
    assert c.run(backend="claude_cli", url="")[0] == 202
    assert c.until("done")[-1]["passed_steps"] == 1
    assert browser.plans == ["codex", "claude"]
    assert sum(m == "launch" for m, _ in browser.calls) == 1
    status, out = c.request("/api/export-playwright", {})
    assert status == 200 and out["source"] == "trace.zip" and out["assertions"] == 2
    assert any(Path(f).is_file() and f.endswith(".spec.ts") for f in out["files"])
    assert c.request("/api/close-browser", {})[1]["closed"]
    assert c.request("/api/backends")[0] == 200


def test_negative_auth_origin_traversal_and_destructive_action(app, tmp_path):
    c, browser = app
    assert len(bytes.fromhex(c.server.token)) == 32
    assert c.server.server_address[0] == "127.0.0.1"
    for path in ("backends", "events", "screenshot", "run", "confirm", "stop", "upload-testcase",
                 "export-playwright", "close-browser"):
        data = None if path in ("backends", "events", "screenshot") else {}
        for auth in (False, "incorrect"):
            assert c.request("/api/" + path, data, token=auth)[0] == 403
    assert c.request("/api/backends", headers={"Origin": "https://foreign.test"})[0] == 403
    assert c.request("/api/backends", headers={"Host": "foreign.test"})[0] == 403
    for name in ("../evil", "/abs", "parent\\evil", "..", "bad\x00x", "Z:drive"):
        encoded = urllib.parse.quote(name, safe="")
        assert c.request("/api/screenshot?file=" + encoded + ".png")[0] == 403
        assert c.request("/api/upload-testcase?filename=" + encoded + ".md", b"data")[0] == 403
    assert c.request("/api/upload-testcase?filename=bad.html", b"data")[0] == 400
    assert c.request("/api/screenshot?file=trace.zip")[0] == 403
    assert c.run(testcase_path=str(tmp_path / "outside.md"))[0] == 403
    browser.steps = [{"surface": "playwright", "action": "drop_database", "target": "#wipe"}]
    assert c.run()[0] == 202
    assert c.until("stopped")[-1]["reason"] == "CU_E005_POLICY_BLOCKED"
    assert not any(method == "act" for method, _ in browser.calls)


def test_boundary_approval_overlap_decline_and_stop(app):
    c, browser = app
    browser.steps = [{"surface": "playwright", "action": "submit_comment", "target": "#post",
                      "value": "QA-7 checkout failed"}]
    assert c.request("/api/confirm", {"approved": True})[0] == 409
    assert c.run()[0] == 202
    preview = c.until("needs_human")[-1]
    assert "QA-7 checkout failed" in preview["bug_draft"]
    assert c.run()[0] == 409 and c.request("/api/close-browser", {})[0] == 409
    assert c.request("/api/confirm", {"approved": "false"})[0] == 400
    assert not any(method == "act" for method, _ in browser.calls)
    assert c.request("/api/confirm", {"approved": False})[0] == 200
    c.until("stopped")
    assert not any(method == "act" for method, _ in browser.calls)
    assert c.run()[0] == 202
    c.until("needs_human")
    assert c.request("/api/confirm", {"approved": True})[0] == 200
    assert c.until("done")[-1]["passed_steps"] == 1
    assert sum(method == "act" for method, _ in browser.calls) == 1
    assert c.run()[0] == 202
    c.until("needs_human")
    assert c.request("/api/stop", {})[0] == 200
    assert c.until("stopped")[-1]["event"] == "stopped"
    assert c.request("/api/confirm", {"approved": True})[0] == 409
    assert sum(method == "act" for method, _ in browser.calls) == 1


def test_boundary_human_resume_redetect_and_zero_token(app):
    c, browser = app
    browser.challenge = True
    assert c.run(backend="deterministic_only", goal='assert text "Saved"')[0] == 202
    assert c.until("needs_human")[-1]["reason"] == "captcha"
    assert c.request("/api/confirm", {"approved": True})[0] == 200
    c.until("needs_human")
    assert not any(method == "act" for method, _ in browser.calls)
    browser.challenge = False
    assert c.request("/api/confirm", {"approved": True})[0] == 200
    assert c.until("done")[-1]["exportable"]
    assert c.run(backend="deterministic_only", goal="Explore every possible path")[0] == 202
    c.until("error")
    assert browser.plans == []


def test_positive_upload_dry_run_and_invalid_payload(app, tmp_path):
    c, browser = app
    assert c.request("/api/upload-testcase?filename=big.md", b"x" * (5 * 1024 * 1024 + 1))[0] == 413
    assert c.request("/api/upload-testcase?filename=empty.md", b"")[0] == 400
    for data in (b"{", b"null", {}, {"goal": None}, {"goal": "x", "mode": "unsafe"},
                 {"goal": "x", "backend": "bogus"}, {"goal": "x", "max_turns": 0},
                 {"goal": "x", "url": "file:///private"}, {"goal": "x", "url": "https://user:pass@example.test/"}):
        assert c.request("/api/run", data)[0] == 400
    table = b"| ID | Step | Action | Data | Expected |\n| T1 | 1 | assert_text | body | Saved |"
    code, res = c.request("/api/upload-testcase?filename=case.md", table)
    assert code == 200
    path = Path(res["testcase_path"])
    assert path.resolve().parent == (tmp_path / ".synapse/runtime/computer_use/chat_ui_uploads").resolve()
    assert path.read_bytes() == table
    assert c.request("/api/run", {"goal": "", "testcase_path": str(path), "backend": "deterministic_only",
                                   "url": "https://example.test/"})[0] == 202
    events = c.until("done")
    assert events[0]["mode"] == "dry-run" and not events[-1]["exportable"]
    assert any(e["event"] == "step_done" and e["action"] == "assert_text" for e in events)
    assert not browser.plans and not any(m == "act" for m, _ in browser.calls)
    assert c.request("/api/export-playwright", {})[0] == 409


def test_cli_resilience_lifecycle_no_browser(app, tmp_path, monkeypatch, capsys):
    ui = module()
    args = _build_cu_parser().parse_args(["app", "--no-browser", "--json"])
    assert args.port == 0 and args.host == "127.0.0.1" and args.no_browser and args.json
    for host in ("0.0.0.0", "remote.test", "127.0.0.2", "", "::"):
        with pytest.raises(ValueError):
            ui.create_chat_server(host=host)
    for host in ("localhost", "::1"):
        with ui.create_chat_server(host=host) as chat:
            assert chat.server_address[0] == "127.0.0.1"
    assert cmd_cu(["app", "--host", "0.0.0.0", "--no-browser", "--json"]) != 0
    capsys.readouterr()
    seen = []
    def serve(self):
        seen.append(self)
        assert self.socket.fileno() >= 0
    monkeypatch.setattr(ui.ChatServer, "serve_forever", serve)
    launched = []
    monkeypatch.setattr(ui, "open_window", launched.append)
    assert cmd_cu(["app", "--no-browser", "--json"]) == 0
    assert launched == []
    launch = json.loads(capsys.readouterr().out)
    assert launch["port"] > 0 and launch["host"] == "127.0.0.1"
    assert seen[0].token not in str(launch) and seen[0].socket.fileno() == -1
    assert not Path(launch["launch_file"]).exists()
    c, _ = app
    code, html = c.request("/?token=" + c.server.token, token=False)
    assert code == 200 and c.server.token.encode() not in html
    assert b"history.replaceState" in html and b"X-Synapse-Ui-Token" in html
    assert b"Escape" in html and b"fetch(" in html and b"EventSource(" not in html


def test_boundary_urls_batches_and_auto_without_a_subscription(app, monkeypatch):
    c, _ = app
    ui = module()
    for url in ("https://", "ftp://example.test", "https://example.test/?token=private",
                "http://example.test/a b", "https://user@example.test", "http:///path"):
        assert c.run(url=url)[0] == 400
    for bad in ("", ".", "..", "a:b.md", "../file.md"):
        with pytest.raises(ui.Rejected):
            ui._segment(bad)
    step = {"action": "assert_text", "target": "body", "value": "ok"}
    for batch in ([], [step] * 9, ["bad"], [{"surface": "playwright", "action": None}],
                  [{"surface": "desktop_ax", "action": "click"}], {"steps": None}):
        with pytest.raises(ValueError):
            ui._steps(json.dumps(batch), None)
    plan = ui._steps(json.dumps([step] * 8), None)
    assert plan["done"] and len(plan["steps"]) == 8
    assert ui._source("claude_cli") == "claude_cli"
    with pytest.raises(ui.Rejected):
        ui._source("agy_cli")
    monkeypatch.setattr(ui, "discover_subscription_cli_backends", lambda: {"host_mcp": "host-agent-mcp"})
    assert not next(x for x in ui._backend_status() if x["id"] == "auto")["installed"]
    with pytest.raises(ui.Rejected):
        ui._source("auto")


def test_negative_screenshot_symlink_escape_and_unknown_route(app, tmp_path, filesystem_alias):
    c, _ = app
    assert c.request("/api/unknown")[0] == 404
    assert c.request("/api/upload-testcase?filename=bad.xlsx", b"invalid")[0] == 400
    assert c.run()[0] == 202
    c.until("done")
    path = c.server.browser.evidence_dir / "shots" / "other.png"
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"\x89PNG\r\n\x1a\nprivate")
    filesystem_alias(path, outside)
    assert c.request("/api/screenshot?file=other.png")[0] == 403
    assert c.request("/api/screenshot?file=missing.png")[0] == 404


def test_cli_window_fallback_and_shell_free(monkeypatch):
    ui = module()
    opened = []
    monkeypatch.setattr(ui.shutil, "which", lambda name: "chrome")
    monkeypatch.setattr(ui.subprocess, "Popen", lambda args, **opts: opened.append((args, opts)))
    ui.open_window("http://127.0.0.1:9000/")
    argv, opts = opened.pop()
    assert "--app=http://127.0.0.1:9000/" in argv and opts["shell"] is False
    monkeypatch.setattr(ui.shutil, "which", lambda name: None)
    monkeypatch.setattr(Path, "is_file", lambda self: False)
    monkeypatch.setattr(ui.webbrowser, "open", lambda url: opened.append(url) or True)
    ui.open_window("http://127.0.0.1:9000/")
    assert opened == ["http://127.0.0.1:9000/"]


def test_boundary_challenge_after_click_resumes_without_repeating_action(app):
    c, browser = app
    browser.after_click = True
    browser.steps.insert(0, {"surface": "playwright", "action": "click", "target": "@e1"})
    assert c.run()[0] == 202
    events = c.until("needs_human")
    assert events[-1]["reason"] == "captcha"
    assert not any(e["event"] == "step_done" for e in events)
    browser.challenge = False
    assert c.request("/api/confirm", {"approved": True})[0] == 200
    assert c.until("done")[-1]["passed_steps"] == 2
    assert [a["action"] for method, a in browser.calls if method == "act"] == ["click", "assert_text"]


def test_negative_unsafe_upload_and_untrusted_approval(app):
    c, browser = app
    table = b"| QA | 1 | fill | token=redacted | saved |"
    code, res = c.request("/api/upload-testcase?filename=case.md", table)
    assert code == 200
    assert c.run(testcase_path=res["testcase_path"])[0] == 202
    assert "redacted" not in str(c.until("error"))
    assert not browser.plans
    assert c.request("/api/confirm", {"approved": True})[0] == 409
    assert c.run(url="http://example.test:invalid")[0] == 400
    assert c.run(goal="test", max_turns=True)[0] == 400
    for invalid_path in ([], False, 0, {}):
        assert c.run(testcase_path=invalid_path)[0] == 400


def test_positive_stdlib_excel_sparse_columns_and_immutable_run(app, tmp_path, monkeypatch):
    import sys
    from dataclasses import FrozenInstanceError

    c, browser = app
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    path = tmp_path / "cases.xlsx"
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(path, "w") as book:
        book.writestr("xl/workbook.xml", f'<workbook xmlns="{ns}" xmlns:r="{rel}">'
                      '<sheets><sheet name="Checks" r:id="rId1"/></sheets></workbook>')
        book.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="rId1" '
                      'Target="worksheets/sheet3.xml"/></Relationships>')
        book.writestr("xl/sharedStrings.xml", f'<sst xmlns="{ns}"><si><t>Saved</t></si></sst>')
        book.writestr("xl/worksheets/sheet3.xml", f'<worksheet xmlns="{ns}"><sheetData><row r="2">'
                      '<c r="C2" t="inlineStr"><is><t>assert_text</t></is></c>'
                      '<c r="D2" t="inlineStr"><is><t>body</t></is></c>'
                      '<c r="E2" t="s"><v>0</v></c></row></sheetData></worksheet>')
    status, upload = c.request("/api/upload-testcase?filename=cases.xlsx", path.read_bytes())
    assert status == 200
    params = {"goal": "", "backend": "deterministic_only", "testcase_path": upload["testcase_path"]}
    run = c.server._validate(params)
    with pytest.raises(FrozenInstanceError):
        run.mode = "drive"
    assert c.run(**params)[0] == 202
    assert c.until("done")[-1]["passed_steps"] == 1
    actions = [a for method, a in browser.calls if method == "act"]
    assert [(a["action"], a["target"], a["value"]) for a in actions] == [("assert_text", "body", "Saved")]
    assert browser.plans == []


def test_cli_resilience_stop_releases_bridge_waiting_for_input():
    import asyncio
    import io

    class Bridge:
        def __init__(self):
            self.stdin = io.StringIO()
            self.signaled = False

        def poll(self):
            return None

        def terminate(self):
            self.signaled = True

        def wait(self, timeout):
            assert timeout > 0 and self.signaled
            assert self.stdin.closed, "The bridge is still waiting for input after SIGTERM"
            return 0

    driver = VisiblePlaywrightDriver()
    bridge = Bridge()
    driver._proc = bridge
    asyncio.run(driver.emergency_stop())
    assert driver.stopped and driver._proc is None and bridge.stdin.closed


def test_m6_workspace_pause_resume_redirect_retry_and_quota(tmp_path):
    """M6 contracts: pause/resume/redirect/retry ops and QuotaExceededError stage mapping."""
    from desktop import workspace
    from tools.computer_use.chat_ui import ChatState, Rejected
    from tools.computer_use.planner_cli import QuotaExceededError
    import threading

    state = ChatState(tmp_path / "m6", None, None)
    try:
        # Negative: idle session rejects pause/resume/redirect/retry cleanly
        for op in ("pause", "resume", "retry"):
            with pytest.raises(Rejected):
                workspace.dispatch(state, {"op": op})
        with pytest.raises(Rejected):
            workspace.dispatch(state, {"op": "redirect", "body": {"goal": ""}})

        # Positive: active worker accepts pause/resume/redirect
        gate = threading.Event()
        def _fake_worker():
            gate.wait(timeout=3)
        t = threading.Thread(target=_fake_worker, daemon=True)
        t.start()
        state.worker = t
        try:
            assert workspace.dispatch(state, {"op": "pause"})["paused"] is True
            assert state.pause_event.is_set() is True
            assert workspace.dispatch(state, {"op": "resume"})["paused"] is False
            assert state.pause_event.is_set() is False
            assert workspace.dispatch(state, {"op": "redirect", "body": {"goal": "Next goal"}})["ok"] is True
            assert list(state._redirect_queue) == ["Next goal"]
        finally:
            gate.set()
            t.join(timeout=2)
            state.worker = None

        # Quota error class preserves provider name without auto-switch
        err = QuotaExceededError("codex_cli", "429 limit")
        assert err.provider == "codex_cli"
    finally:
        state.close_workspace()


def test_m28_positive_run_barrier_stop_pause_redirect_and_finality(tmp_path):
    """Positive: RunBarrier serializes pause/resume/redirect, forwards native stop independently, and locks terminal finality."""
    from dataclasses import FrozenInstanceError
    from tools.computer_use.drivers import mac_channel as mc
    from tools.computer_use.chat_ui import ChatState

    assert hasattr(mc, "RunBarrier")
    assert hasattr(mc, "RunBarrierController")
    ctrl = mc.RunBarrierController(run_seq=5, epoch=1)
    snap = ctrl.snapshot()
    assert isinstance(snap, mc.RunBarrier)
    assert snap.run_seq == 5 and snap.stopped is False and snap.pending_approval is None
    with pytest.raises(FrozenInstanceError):
        snap.stopped = True  # type: ignore[misc]

    # Set approval, redirect during planning clears old confirmation
    assert ctrl.set_pending_approval("appr-1") is True
    assert ctrl.redirect("new goal") is True
    assert ctrl.snapshot().pending_approval is None
    assert ctrl.snapshot().epoch == 2

    # Pause & resume require fresh verification before dispatch
    assert ctrl.pause() is True
    assert ctrl.admit_dispatch(epoch=ctrl.snapshot().epoch) is False
    assert ctrl.resume(fresh_verified=False) is False
    assert ctrl.resume(fresh_verified=True) is True
    assert ctrl.admit_dispatch(epoch=ctrl.snapshot().epoch) is True

    # Terminal stop is final
    assert ctrl.stop() is True
    assert ctrl.stop() is False  # duplicate stop idempotent
    assert ctrl.snapshot().stopped is True
    assert ctrl.resume(fresh_verified=True) is False
    assert ctrl.redirect("stale goal") is False
    assert ctrl.admit_dispatch(epoch=ctrl.snapshot().epoch) is False

    # ChatState exposes run barrier integration
    state = ChatState(tmp_path / "m28", None, None)
    try:
        assert hasattr(state, "forward_native_stop")
        bar = state.forward_native_stop(reason="native_hotkey")
        assert isinstance(bar, mc.RunBarrier)
        assert bar.stopped is True
        assert bar.epoch == 1
        assert state.switch.check_state() == "CU_E007_KILLSWITCH_TRIPPED"
        assert state.switch.trip_reason == "native_hotkey"
    finally:
        state.close_workspace()


def test_m28_negative_stale_epoch_and_checkpoint_cannot_revive_stopped_run():
    """Negative: stale epochs and old checkpoints can never reactivate a stopped/terminal goal."""
    from tools.computer_use.drivers import mac_channel as mc

    ctrl = mc.RunBarrierController(run_seq=1, epoch=3)
    assert ctrl.admit_dispatch(epoch=2) is False
    ctrl.stop()
    assert ctrl.reactivate_from_checkpoint(checkpoint_epoch=3) is False
    assert ctrl.reactivate_from_checkpoint(checkpoint_epoch=99) is False
    assert ctrl.snapshot().stopped is True


def test_m28_boundary_duplicate_stop_and_non_mac_preserves_controls(tmp_path):
    """Boundary: duplicate stop preserves epoch after first seal; ChatState works identically without MacChannel."""
    from tools.computer_use.drivers import mac_channel as mc
    from tools.computer_use.chat_ui import ChatState

    ctrl = mc.RunBarrierController(run_seq=2, epoch=0)
    assert ctrl.stop() is True
    e_after = ctrl.snapshot().epoch
    assert ctrl.stop() is False
    assert ctrl.snapshot().epoch == e_after
    assert ctrl.pause() is False

    state = ChatState(tmp_path / "m28_nomac", None, None)
    try:
        assert state.forward_native_stop(reason="sigusr1").stopped is True
        assert state.forward_native_stop(reason="dup").stopped is True
    finally:
        state.close_workspace()


def test_m28_resilience_helper_loss_keeps_barrier_stopped():
    """Resilience: losing the native helper process transitions RunBarrier cleanly into stopped/terminal state."""
    from tools.computer_use.drivers import mac_channel as mc

    default_ctrl = mc.RunBarrierController()
    assert default_ctrl.snapshot().run_seq == 0
    assert default_ctrl.snapshot().epoch == 0
    assert default_ctrl.snapshot().stopped is False
    assert default_ctrl.redirect("   ") is False
    assert default_ctrl.set_pending_approval("ap-1") is True
    assert default_ctrl.snapshot().pending_approval == "ap-1"
    default_ctrl.stop()
    assert default_ctrl.set_pending_approval("ap-2") is False

    ctrl = mc.RunBarrierController(run_seq=7, epoch=1)
    assert ctrl.on_helper_lost() is True
    assert ctrl.snapshot().stopped is True
    assert ctrl.snapshot().pending_approval is None
    assert ctrl.admit_dispatch(epoch=ctrl.snapshot().epoch) is False
