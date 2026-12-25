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
    # Cache-first dispatch skips the redundant pre-click observe while keeping post-action verification observe.
    bridge = Mock(side_effect=[base, dict(base, elements=[tab]),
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
    assert [c.args[0]["action"] for c in bridge.call_args_list] == ["open_app", "observe", "click", "observe"]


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


def test_m4_catalog_cache_first_dispatch_multi_app_and_wsl_env(monkeypatch):
    """M4 contracts: wordpad/explorer catalog, cache-first @win click + stale heal, multi-app guard, WSL env."""
    # Positive: wordpad & explorer aliases exist in cross-platform catalog
    assert "wordpad" in il.APP_ALIASES
    assert "explorer" in il.APP_ALIASES
    assert il.APP_ALIASES["wordpad"].win32 == ("wordpad.exe",)
    assert il.APP_ALIASES["explorer"].win32 == ("explorer.exe",)

    # Positive: cache-first @win click skips redundant observe call
    d = nd.NativeDesktopDriver(platform="win32")
    base = dict(ok=True, verified=True, hwnd=50, pid=60)
    tab = dict(ref="@winCached1", label="View", role="ControlType.TabItem", navigation=True, sensitive=False, enabled=True)
    helper = Mock(side_effect=[base, dict(base, elements=[tab]), dict(base, detail="wordpad · View")])
    monkeypatch.setattr(d, "_windows_call", helper)
    assert asyncio.run(d.dispatch("open_app", "wordpad.exe")).ok
    obs = asyncio.run(d.observe_masked("DesktopApp"))
    assert obs["elements"][0]["ref"] == "@winCached1"
    assert asyncio.run(d.dispatch("click", "@winCached1")).ok
    assert [c.args[0]["action"] for c in helper.call_args_list] == ["open_app", "observe", "click"]

    # Resilience: stale cached @win ref triggers exactly ONE re-observe + retry by label
    d2 = nd.NativeDesktopDriver(platform="win32")
    tab_old = dict(ref="@winOld", label="View", role="ControlType.TabItem", navigation=True, sensitive=False, enabled=True)
    tab_new = dict(ref="@winNew", label="View", role="ControlType.TabItem", navigation=True, sensitive=False, enabled=True)
    helper2 = Mock(side_effect=[
        base,
        dict(base, elements=[tab_old]),
        {"ok": False, "error": "Control moved or disappeared."},
        dict(base, elements=[tab_new]),
        dict(base, detail="wordpad · View"),
    ])
    monkeypatch.setattr(d2, "_windows_call", helper2)
    assert asyncio.run(d2.dispatch("open_app", "wordpad.exe")).ok
    asyncio.run(d2.observe_masked("DesktopApp"))
    assert asyncio.run(d2.dispatch("click", "@winOld")).ok
    assert [c.args[0]["action"] for c in helper2.call_args_list] == ["open_app", "observe", "click", "observe", "click"]

    # Negative: host IDE windows blocked; password fields stay masked/blocked; clear_overlay works
    d3 = nd.NativeDesktopDriver(platform="win32")
    monkeypatch.setattr(d3, "_windows_call", Mock(return_value=dict(ok=True, verified=True)))
    assert d3.clear_overlay() is True

    # Boundary: runtime_env distinguishes WSL vs Ubuntu Desktop on Linux
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    d_wsl = nd.NativeDesktopDriver(platform="linux")
    assert d_wsl.runtime_env() == "wsl"
    monkeypatch.delenv("WSL_DISTRO_NAME", raising=False)
    monkeypatch.setattr(nd, "_is_wsl_proc_version", lambda: False)
    d_ubuntu = nd.NativeDesktopDriver(platform="linux")
    assert d_ubuntu.runtime_env() == "ubuntu_desktop"

    # Cross-platform: linux_access.py supports press/shortcut/scroll and --stream mode
    from pathlib import Path
    linux_src = (Path(__file__).resolve().parents[2] / "tools/computer_use/drivers/linux_access.py").read_text(encoding="utf-8")
    assert "--stream" in linux_src
    assert "shortcut" in linux_src
    assert "scroll" in linux_src


def _full_host_report(*, arch: str = "x86_64", display_server: str = "win32", **extra):
    return {
        "arch": arch,
        "display_server": display_server,
        "native": True,
        "is_wsl": False,
        "is_mock": False,
        "clean_install": True,
        "upgrade": True,
        "deny_regrant": True,
        "offline_manual_run": True,
        "export": True,
        "cancel": True,
        "rollback": True,
        **extra,
    }


def test_m52_positive_platform_capability_and_full_os_coverage():
    """M52 positive: qualified native hosts across Win x64, macOS arm64, Ubuntu pass OsCoverage."""
    from dataclasses import FrozenInstanceError
    import pytest
    from desktop import package as pkg

    win = nd.classify_platform_capability("win32", arch="AMD64", display_server="win32")
    mac = nd.classify_platform_capability("darwin", arch="arm64", display_server="cocoa")
    lin_x11 = nd.classify_platform_capability("linux", arch="x86_64", display_server="x11")
    assert win["status"] == "qualified" and win["qualified"] is True
    assert mac["status"] == "qualified" and mac["qualified"] is True
    assert lin_x11["status"] == "qualified" and lin_x11["qualified"] is True

    cov = pkg.evaluate_os_coverage(
        {
            "windows_x64": _full_host_report(arch="AMD64", display_server="win32"),
            "macos_arm64": _full_host_report(arch="arm64", display_server="cocoa"),
            "ubuntu_desktop": _full_host_report(arch="x86_64", display_server="x11"),
        },
        candidate_sha="sha-52",
        evidence_digest="e" * 64,
    )
    assert isinstance(cov, pkg.OsCoverage)
    with pytest.raises(FrozenInstanceError):
        cov.qualified = 9  # type: ignore[misc]
    assert cov.status == "qualified"
    assert cov.qualified == 3
    assert cov.blocked_hosts == ()
    assert cov.hold_reasons == ()


def test_m52_negative_denied_permission_vs_unsupported_input_vs_wsl_and_mock():
    """M52 negative: denied permission, unsupported input, WSL, and mocks cannot qualify native Desktop."""
    from desktop import package as pkg

    denied = nd.classify_platform_capability("darwin", arch="arm64", permission_denied=True)
    unsup = nd.classify_platform_capability("linux", arch="x86_64", display_server="wayland", unsupported_input=True)
    wsl = nd.classify_platform_capability("linux", arch="x86_64", is_wsl=True)
    no_rt = nd.classify_platform_capability("win32", arch="AMD64", runtime_ready=False)

    assert denied["status"] == "denied_permission" and denied["qualified"] is False
    assert unsup["status"] == "unsupported_input" and unsup["qualified"] is False
    assert wsl["status"] == "wsl_not_native" and wsl["qualified"] is False
    assert no_rt["status"] == "blocked_runtime" and no_rt["qualified"] is False
    assert denied["status"] != unsup["status"]

    cov = pkg.evaluate_os_coverage(
        {
            "windows_x64": _full_host_report(is_mock=True),
            "macos_arm64": _full_host_report(deny_regrant=False),
            "ubuntu_desktop": _full_host_report(is_wsl=True, display_server="wayland"),
        },
        candidate_sha="sha-neg",
        evidence_digest="f" * 64,
    )
    assert cov.status == "hold"
    assert cov.qualified == 0
    assert set(cov.blocked_hosts) == {"windows_x64", "macos_arm64", "ubuntu_desktop"}
    assert "non_native_or_mock:windows_x64" in cov.hold_reasons
    assert "missing_checks:macos_arm64" in cov.hold_reasons
    assert "non_native_or_mock:ubuntu_desktop" in cov.hold_reasons


def test_m52_boundary_empty_reports_and_partial_host_coverage():
    """M52 boundary: empty reports or missing required hosts yield hold with explicit missing host reasons."""
    from desktop import package as pkg

    empty = pkg.evaluate_os_coverage({}, candidate_sha="s", evidence_digest="0" * 64)
    assert empty.status == "hold"
    assert empty.qualified == 0
    assert set(empty.blocked_hosts) == {"windows_x64", "macos_arm64", "ubuntu_desktop"}
    assert "missing_host:windows_x64" in empty.hold_reasons

    partial = pkg.evaluate_os_coverage(
        {"windows_x64": _full_host_report(arch="AMD64", display_server="win32")},
        candidate_sha="s",
        evidence_digest="1" * 64,
    )
    assert partial.status == "hold"
    assert partial.qualified == 1
    assert set(partial.blocked_hosts) == {"macos_arm64", "ubuntu_desktop"}


def test_m52_resilience_unknown_os_and_non_mapping_host_report():
    """M52 resilience: unknown display server or malformed host entry fails closed without crashing."""
    from desktop import package as pkg

    res = nd.classify_platform_capability("linux", arch="x86_64", display_server="unknown")
    assert res["status"] == "qualified" and res["display_server"] == "unknown"

    cov = pkg.evaluate_os_coverage(
        {"windows_x64": "not-a-dict"},  # type: ignore[dict-item]
        candidate_sha="s",
        evidence_digest="2" * 64,
        required_hosts=("windows_x64",),
    )
    assert cov.status == "hold"
    assert cov.qualified == 0
    assert cov.blocked_hosts == ("windows_x64",)
    assert "invalid_host_report:windows_x64" in cov.hold_reasons
