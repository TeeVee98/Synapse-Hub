# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Cross-platform discovery and dispatch with synthetic native application registries."""
import asyncio
from unittest.mock import Mock
from tools.computer_use import instant_launcher as il
from tools.computer_use.drivers import native_desktop_driver as nd


def test_positive_linux_desktop_file_and_observation(tmp_path, monkeypatch):
    app = tmp_path / "org.test.Example.desktop"
    app.write_text("[Desktop Entry]\nType=Application\nName=Example Editor\nExec=/usr/bin/example %U\n", encoding="utf-8")
    found = il.discover_installed_apps("linux", roots=(tmp_path,))
    assert found["example editor"] == ("Example Editor", str(app))
    assert il.is_allowed_app_target(str(app), platform="linux", roots=(tmp_path,))
    plan = nd.try_compile_desktop_command("Open Example Editor and inspect controls", platform="linux", installed_apps=found)
    assert plan and plan.steps[0].target == str(app)
    monkeypatch.setattr(il, "discover_installed_apps", lambda *a, **kw: found)
    driver = nd.NativeDesktopDriver(platform="linux",active_app="Example Editor")
    bridge = Mock(return_value=dict(ok=True,app="Example Editor",pid=17,elements=[
        dict(ref="@ax1",role="button",label="Test",sensitive=False)]))
    monkeypatch.setattr(driver, "_linux_call", bridge)
    obs = asyncio.run(driver.observe_masked("DesktopApp"))
    assert obs["app"] == "Example Editor" and obs["elements"][0]["label"] == "Test"


def test_negative_no_shell_or_hidden_launchers(tmp_path):
    for name, body in (("hidden","Hidden=true\nExec=hidden"),("terminal","Terminal=true\nExec=term"),
                       ("shell","Exec=/bin/sh -c test"),("link","Type=Link\nURL=file:///tmp/a")):
        p = tmp_path / (name+".desktop")
        p.write_text("[Desktop Entry]\nName="+name+"\nType=Application\n"+body+"\n",encoding="utf-8")
        assert not il.is_allowed_app_target(str(p),platform="linux",roots=(tmp_path,))
    assert not il.is_allowed_app_target(str(tmp_path/"missing.desktop"),platform="linux",roots=(tmp_path,))


def test_boundary_macos_controls_and_focus():
    catalog = {"preview": ("Preview", "/Applications/Preview.app")}
    plan = nd.try_compile_desktop_command("Open Preview and inspect controls",platform="darwin",installed_apps=catalog)
    assert plan and [s.action for s in plan.steps]==["open_app","observe"]
    assert "frontmost" in nd._JXA_TYPE and "frontmost" in nd._JXA_KEY
    assert "AXSecureTextField" in nd._JXA_TYPE


def test_resilience_windows_channel_fails_closed_and_reuses_transport(monkeypatch):
    from tools.computer_use.drivers.windows_channel import WindowsChannel
    import io
    child = Mock()
    child.stdin = io.BytesIO()
    child.stdout = io.BytesIO(b'{"ok":true}\n{"ok":true}\nnot-json\n')
    child.poll.return_value = None
    launch = Mock(return_value=child)
    channel = WindowsChannel(launch)
    assert channel.request({"action":"observe"}) == {"ok":True}
    assert channel.request({"action":"observe"}) == {"ok":True}
    assert "error" in channel.request({"action":"observe"})
    assert launch.call_count == 1
    child.kill.assert_called_once()


def test_positive_paint_open_is_not_routed_to_browser():
    assert il.is_unresolved_open_request("Mở Paint vẽ căn nhà đơn giản", platform="win32") is None
    assert il.detect_desktop_app_intent("Mở Paint vẽ căn nhà đơn giản",platform="win32")[1] == "mspaint.exe"


def test_registered_linux_launcher_does_not_require_executable_bit(tmp_path, monkeypatch):
    path = tmp_path / "sample.desktop"
    path.write_text("[Desktop Entry]\nName=Sample\nType=Application\nExec=sample", encoding="utf-8")
    from tools.computer_use import desktop_catalog
    monkeypatch.setattr(desktop_catalog, "LINUX_ROOTS", (tmp_path,))
    run = Mock(return_value=Mock(returncode=0))
    monkeypatch.setattr(il.subprocess, "run", run)
    cmd = il.InstantCommand("open_app", str(path), "Sample", "Open Sample")
    assert il.execute_instant_command(cmd, platform="linux")["ok"]
    assert run.call_args.args[0] == ["/usr/bin/gio", "launch", str(path)]


def test_observe_plan_act_rechecks_before_done(tmp_path, monkeypatch):
    import json
    from tools.computer_use.live_operator import run_autonomous_qa_session
    d = nd.NativeDesktopDriver(platform="win32")
    base = dict(ok=True, verified=True, hwnd=22, pid=33)
    tab = dict(ref="@win01", label="View", role="ControlType.TabItem", navigation=True)
    bridge = Mock(side_effect=[base, dict(base, elements=[tab]), dict(base, elements=[tab]),
                               base, {"error": "Window disappeared"}])
    monkeypatch.setattr(d, "_windows_call", bridge)
    def plan(argv, prompt, env, timeout):
        click = "@win01" in prompt
        return json.dumps({"steps": [dict(surface="desktop_ax", action="click" if click else "open_app",
                                         target="@win01" if click else "mspaint.exe", value="")],
                           "done": click, "summary": "Select View"})
    result = run_autonomous_qa_session("Use Paint to select View", mode="drive", backend="codex_cli",
                                       max_turns=3, browser_driver=None, desktop_driver=d,
                                       evidence_dir=tmp_path / "ev", planner_runner=plan)
    assert result.status == "error" and result.turns == 2
    assert [c.args[0]["action"] for c in bridge.call_args_list] == ["open_app", "observe", "observe", "click", "observe"]


def test_interruptible_channel_timer_cannot_hold_workspace_open(monkeypatch):
    from tools.computer_use.drivers import windows_channel
    clock = Mock()
    monkeypatch.setattr(windows_channel.threading, "Timer", clock)
    process = Mock()
    process.stdout.readline.return_value = b'{"ok":true}\n'
    process.poll.return_value = None
    channel = windows_channel.WindowsChannel(lambda: process)
    assert channel.request({"action": "observe"})["ok"]
    timer = clock.return_value
    assert timer.daemon is True
    timer.start.assert_called_once()
    timer.cancel.assert_called_once()
    channel.close()
    process.kill.assert_called_once()
    process.stdin.close.assert_called_once()


def test_planner_switching_target_does_not_launch_external_app(monkeypatch):
    d = nd.NativeDesktopDriver(platform="win32")
    d.requested_target = "mspaint.exe"
    launch = Mock(side_effect=AssertionError("Unexpected app change"))
    monkeypatch.setattr(d, "_windows_call", launch)
    for action, target in (("open_app", "notepad.exe"), ("open_url", "https://example.test")):
        receipt = asyncio.run(d.dispatch(action, target))
        assert not receipt.ok and receipt.error_code == "CU_E005_POLICY_BLOCKED"
    launch.assert_not_called()


def test_ambiguous_linux_control_is_not_invoked(monkeypatch):
    d = nd.NativeDesktopDriver(platform="linux", active_app="editor")
    d._linux_pid = 14
    bridge = Mock(return_value=dict(ok=True, app="editor", pid=14, elements=[
        dict(label="Save", ref="@ax1", role="button"), dict(label="Save", ref="@ax2", role="button")]))
    monkeypatch.setattr(d, "_linux_call", bridge)
    assert not asyncio.run(d.dispatch("click", "Save")).ok
    bridge.assert_called_once_with("observe")
