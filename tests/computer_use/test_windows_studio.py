# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Windows Studio control contracts. No operating system input in unit tests."""
import asyncio
from unittest.mock import Mock

from tools.computer_use import instant_launcher as il
from tools.computer_use.drivers import native_desktop_driver as nd


def test_positive_open_and_type_preserves_input(monkeypatch):
    plan = nd.try_compile_desktop_command("Mở Notepad rồi nhập Chào Synapse 731!", platform="win32")
    assert [(s.action, s.target, s.value) for s in plan.steps] == [
        ("open_app", "notepad.exe", ""), ("type", "focused", "Chào Synapse 731!")
    ]
    driver = nd.NativeDesktopDriver(platform="win32")
    helper = Mock(side_effect=[{"ok": True, "hwnd": 10, "pid": 20, "verified": True},
                               {"ok": True, "hwnd": 10, "pid": 20, "verified": True}])
    monkeypatch.setattr(driver, "_windows_call", helper)
    for s in plan.steps:
        assert asyncio.run(driver.dispatch(s.action, s.target, value=s.value, mode="drive")).ok
    assert helper.call_args.args[0]["hwnd"] == 10
    assert helper.call_args.args[0]["pid"] == 20


def test_negative_missing_window_and_unsafe_target(monkeypatch):
    driver = nd.NativeDesktopDriver(platform="win32")
    helper = Mock(return_value={"ok": True, "verified": False})
    monkeypatch.setattr(driver, "_windows_call", helper)
    for action, target in (("type", "focused"), ("open_app", "../notepad.exe"), ("click", "password")):
        assert not asyncio.run(driver.dispatch(action, target, mode="drive")).ok
    helper.assert_not_called()
    assert not asyncio.run(driver.dispatch("open_app", "notepad.exe", mode="drive")).ok
    assert helper.call_count == 1


def test_boundary_plan_and_simulation(monkeypatch):
    for text in ("", " ", "Open Notepad then type ", "open calculator and calculate 1+2;quit",
                 "open LibreOffice Calc and delete all data"):
        assert nd.try_compile_desktop_command(text, platform="win32") is None
    driver = nd.NativeDesktopDriver(platform="win32")
    helper = Mock()
    monkeypatch.setattr(driver, "_windows_call", helper)
    assert asyncio.run(driver.dispatch("open_app", "notepad.exe", mode="dry-run")).ok
    driver.interrupt()
    assert not asyncio.run(driver.dispatch("open_app", "notepad.exe", mode="drive")).ok
    helper.assert_not_called()


def test_integration_calc_and_calculator():
    for alias, exe in (("LibreOffice Calc", "scalc.exe"), ("Libre Office", "soffice.exe"),
                       ("LibreOffice Writer", "swriter.exe"), ("Calculator", "calc.exe")):
        cmd = il.resolve_instant_command("Mở " + alias, platform="win32")
        assert cmd and cmd.target == exe
    for text, target, value in (
        ("Mở Libre Office, tạo một file excel mẫu đi", "scalc.exe", "sample-file:Product"),
        ("Mở LibreOffice Calc, tạo bảng Excel mẫu và nhập SYNAPSE TEST vào ô A1, không lưu",
         "scalc.exe", "sample:SYNAPSE TEST"),
        ("Mở Calculator rồi tính 17 + 25", "calc.exe", "calculate:17+25"),
    ):
        plan = nd.try_compile_desktop_command(text, platform="win32")
        assert plan and len(plan.steps) == 1
        assert (plan.steps[0].action, plan.steps[0].target, plan.steps[0].value) == ("open_app", target, value)


def test_resilience_observation_is_bound_and_masked(monkeypatch):
    driver = nd.NativeDesktopDriver(platform="win32")
    helper = Mock(side_effect=[{"ok": True, "hwnd": 33, "pid": 8, "verified": True},
        {"ok": True, "hwnd": 33, "pid": 8, "verified": True,
         "elements": [{"ref": "@ax1", "role": "Edit", "label": "Password", "sensitive": True}]},
        {"ok": True, "hwnd": 33, "pid": 99, "verified": True}])
    monkeypatch.setattr(driver, "_windows_call", helper)
    assert asyncio.run(driver.dispatch("open_app", "notepad.exe")).ok
    obs = asyncio.run(driver.observe_masked("DesktopApp"))
    assert obs["elements"][0]["label"] == "[REDACTED_PASSWORD_FIELD]"
    assert not asyncio.run(driver.dispatch("type", "@ax1", value="test")).ok
    assert not asyncio.run(driver.dispatch("type", "focused", value="test")).ok
    assert helper.call_count == 3
