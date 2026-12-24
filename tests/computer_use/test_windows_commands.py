# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Direct Windows command boundaries and failure reporting."""
import asyncio
from unittest.mock import Mock

from tools.computer_use.drivers import native_desktop_driver as nd


def test_positive_compound_command_uses_verified_editor():
    for request in ('Mở Notepad, nhập "Xin chào!" rồi nhấn Ctrl+A',
                    'Open Notepad and type "Xin chào!" then press Ctrl+A'):
        plan = nd.try_compile_desktop_command(request, platform="win32")
        assert plan and [(s.action, s.target, s.value) for s in plan.steps] == [
            ("open_app", "notepad.exe", ""), ("type", "focused", "Xin chào!"), ("shortcut", "ctrl+a", "")
        ]


def test_negative_no_arbitrary_target_or_unsupported_keys():
    for text in ("Open Notepad and type abc then press alt+f4",
                 "Open Notepad and type abc then press ctrl+s", "Open Notepad and press ctrl+s"):
        assert nd.try_compile_desktop_command(text, platform="win32") is None


def test_boundary_file_in_header_does_not_request_save():
    plan = nd.try_compile_desktop_command("Mở LibreOffice Calc, tạo bảng mẫu và nhập File Name vào ô A1", platform="win32")
    assert plan.steps[0].value == "sample:File Name"
    assert nd.try_compile_desktop_command('Open Notepad and type ""', platform="win32") is None


def test_resilience_list_uses_local_inventory(monkeypatch):
    monkeypatch.setattr(nd.instant_launcher, "windows_inventory", lambda: ["LibreOffice Calc", "Notepad"])
    driver = nd.NativeDesktopDriver(platform="win32")
    helper = Mock(side_effect=AssertionError("Listing must not launch a program"))
    monkeypatch.setattr(driver, "_windows_call", helper)
    assert asyncio.run(driver.dispatch("list_apps", "system", mode="drive")).ok
    assert driver.last_detail == "LibreOffice Calc, Notepad"
    assert asyncio.run(driver.dispatch("list_apps", "system", mode="dry-run")).ok
    helper.assert_not_called()
