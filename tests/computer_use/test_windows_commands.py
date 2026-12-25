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


def test_m11_positive_verified_tab_transitions_noop_and_window_identity():
    """Positive: verifies already-selected tab no-op, View->Home/Home->View transitions, and expected values."""
    binding = {"hwnd": 101, "pid": 202}
    # Already-selected tab is a verified no-op
    ok_noop, reason_noop = nd.verify_native_effect(
        "click", "@winView",
        {"ok": True, "verified": True, "hwnd": 101, "pid": 202, "selected": True, "noop": True},
        expected_binding=binding,
    )
    assert ok_noop is True and "noop" in reason_noop

    # Tab transition View -> Home verified after window move (same hwnd/pid)
    ok_tab, reason_tab = nd.verify_native_effect(
        "click", "@winHome",
        {"ok": True, "verified": True, "hwnd": 101, "pid": 202, "selected": True, "noop": False},
        expected_binding=binding,
    )
    assert ok_tab is True and "verified" in reason_tab

    # Matching expected value verified
    ok_val, _ = nd.verify_native_effect(
        "type", "focused",
        {"ok": True, "verified": True, "hwnd": 101, "pid": 202, "observed_value": "Hello QA"},
        expected_binding=binding,
        expected_value="Hello QA",
    )
    assert ok_val is True


def test_m11_negative_wrong_tab_identity_drift_value_mismatch_and_reobserve(monkeypatch):
    """Negative: unchanged wrong tab, hwnd/pid drift, value mismatch fail; stale/ambiguous re-observe once."""
    binding = {"hwnd": 101, "pid": 202}
    # Invocation returned ok=True, verified=True, yet selected=False MUST fail
    ok_unsel, reason_unsel = nd.verify_native_effect(
        "click", "@winView",
        {"ok": True, "verified": True, "hwnd": 101, "pid": 202, "selected": False},
        expected_binding=binding,
    )
    assert ok_unsel is False and "tab" in reason_unsel.lower()

    # Window identity mismatch fails
    ok_hwnd, _ = nd.verify_native_effect(
        "click", "@winView",
        {"ok": True, "verified": True, "hwnd": 999, "pid": 202},
        expected_binding=binding,
    )
    assert ok_hwnd is False

    ok_pid, _ = nd.verify_native_effect(
        "click", "@winView",
        {"ok": True, "verified": True, "hwnd": 101, "pid": 999},
        expected_binding=binding,
    )
    assert ok_pid is False

    # Value mismatch fails
    ok_val, reason_val = nd.verify_native_effect(
        "type", "focused",
        {"ok": True, "verified": True, "hwnd": 101, "pid": 202, "observed_value": "Wrong"},
        expected_binding=binding,
        expected_value="Expected",
    )
    assert ok_val is False and "value" in reason_val.lower()

    # Stale focus triggers ONE re-observe + retry inside _windows_action
    driver = nd.NativeDesktopDriver(platform="win32")
    driver._binding = dict(binding)
    driver.active_app = "wordpad"
    driver._last_elements = {"@winV": {"ref": "@winV", "label": "View", "enabled": True, "sensitive": False}}
    calls = []

    def _fake_win(payload):
        calls.append(payload.get("action"))
        if len(calls) == 1:
            return {"ok": False, "verified": False, "stale_focus": True, "error": "Stale focus"}
        if payload.get("action") == "observe":
            return {
                "ok": True, "verified": True, "hwnd": 101, "pid": 202,
                "elements": [{"ref": "@winV2", "label": "View", "enabled": True, "sensitive": False}],
            }
        return {"ok": True, "verified": True, "hwnd": 101, "pid": 202, "selected": True, "detail": "wordpad · View"}

    monkeypatch.setattr(driver, "_windows_call", _fake_win)
    res = driver._windows_action("click", "@winV", "")
    assert res.get("ok") is True and res.get("selected") is True
    assert calls == ["click", "observe", "click"]

    # Ambiguous duplicate control fails closed if still ambiguous after retry
    driver2 = nd.NativeDesktopDriver(platform="win32")
    driver2._binding = dict(binding)
    driver2.active_app = "wordpad"
    driver2._last_elements = {"@winD": {"ref": "@winD", "label": "Dup", "enabled": True, "sensitive": False}}
    calls2 = []

    def _ambiguous_win(payload):
        calls2.append(payload.get("action"))
        if payload.get("action") == "observe":
            return {
                "ok": True, "verified": True, "hwnd": 101, "pid": 202,
                "elements": [
                    {"ref": "@winD1", "label": "Dup", "enabled": True, "sensitive": False},
                    {"ref": "@winD2", "label": "Dup", "enabled": True, "sensitive": False},
                ],
            }
        return {"ok": False, "verified": False, "ambiguous": True, "error": "Duplicate control name"}

    monkeypatch.setattr(driver2, "_windows_call", _ambiguous_win)
    assert driver2._windows_action("click", "@winD", "") == {}
    assert calls2 == ["click", "observe"]


def test_m11_boundary_empty_binding_and_non_tab_compat():
    """Boundary: rejects empty binding and permits non-tab replies without 'selected'."""
    ok_empty, _ = nd.verify_native_effect(
        "click", "@win1", {"ok": True, "verified": True, "hwnd": 1, "pid": 2}, expected_binding={},
    )
    assert ok_empty is False
    ok_notab, _ = nd.verify_native_effect(
        "click", "@winBtn", {"ok": True, "verified": True, "hwnd": 1, "pid": 2}, expected_binding={"hwnd": 1, "pid": 2},
    )
    assert ok_notab is True
    ok_notok, _ = nd.verify_native_effect(
        "click", "@winBtn", {"ok": False, "verified": False, "hwnd": 1, "pid": 2}, expected_binding={"hwnd": 1, "pid": 2},
    )
    assert ok_notok is False


def test_m11_resilience_windows_controls_cs_compiles_and_contains_guards(tmp_path):
    """Resilience: verifies WindowsControls.cs compiles cleanly via csc.exe (on Windows) with M11 guards."""
    import sys
    from pathlib import Path

    cs_path = Path(__file__).resolve().parents[2] / "desktop" / "WindowsControls.cs"
    cs_text = cs_path.read_text(encoding="utf-8")
    assert 'Reply["noop"] = true' in cs_text
    assert 'Reply["ambiguous"] = true' in cs_text
    assert 'Reply["observed_value"] = value' in cs_text
    if sys.platform == "win32":
        from desktop import package
        bridge = package.build_windows_bridge(tmp_path)
        assert bridge.is_file() and bridge.stat().st_size > 0
