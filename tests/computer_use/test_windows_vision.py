# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Windows visual automation, local planning and guarded actions."""
import asyncio
from unittest.mock import Mock

from tools.computer_use.drivers import native_desktop_driver as nd


def compile_goal(goal):
    return nd.try_compile_desktop_command(goal, platform="win32")


def test_positive_paint_direct_commands_and_shape_variants():
    for goal, shape in (
        ("Mở paint và vẽ 1 căn nhà đơn giản", "house"),
        ("mở Paint rồi vẽ một ngôi nhà đi", "house"),
        ("Open Microsoft Paint and draw a simple house", "house"),
        ("Mở Paint, vẽ hình tròn", "circle"),
        ("Mở Paint vẽ một hình vuông", "square"),
        ("Open Paint then draw a triangle", "triangle"),
        ("Mở Paint và vẽ ngôi sao", "star"),
    ):
        plan = compile_goal(goal)
        assert plan and plan.done
        assert [(s.action, s.target, s.value) for s in plan.steps] == [("open_app", "mspaint.exe", "draw:" + shape)]
    assert nd.NativeDesktopDriver(platform="win32").capabilities().supports_draw


def test_negative_never_draw_on_other_program_or_accept_extra_instructions():
    for bad in ("Open Paint and draw a house then send it", "Open cmd and draw a house",
                "Mở Paint rồi vẽ nhà và xóa hết", "Open Paint and draw a house; exit",
                "Open Paint and draw a house on the current document"):
        assert compile_goal(bad) is None
    assert nd.try_compile_desktop_command("Open Paint and draw a house", platform="darwin") is None


def test_boundary_target_matching_requires_unique_actionable_observation():
    from tools.computer_use.drivers.windows_plan import match_control
    button = dict(ref="@win1", role="ControlType.Button", label="View", sensitive=False)
    assert match_control([button], "view") == "@win1"
    assert match_control([button], "@win1") == "@win1"
    for target in ("", None, "Vie", "@win2", "View more"):
        assert match_control([button], target) is None
    assert match_control([], "View") is None
    assert match_control([button, dict(button, ref="@win2")], "View") is None
    assert match_control([dict(button, sensitive=True)], "@win1") is None
    assert match_control([dict(button, enabled=False)], "View") is None


def test_resilience_windows_reobserves_and_fails_closed(monkeypatch):
    driver = nd.NativeDesktopDriver(platform="win32")
    plan = compile_goal("Mở Paint rồi bấm View")
    assert plan and [s.action for s in plan.steps] == ["open_app", "click"]
    base = dict(ok=True, verified=True, hwnd=111, pid=12)
    item = dict(ref="@winA", label="View", role="ControlType.TabItem", sensitive=False)
    helper = Mock(side_effect=[base, dict(base, elements=[item]), dict(base, detail="View"), dict(base, elements=[])])
    monkeypatch.setattr(driver, "_windows_call", helper)
    for step in plan.steps:
        assert asyncio.run(driver.dispatch(step.action, step.target, value=step.value)).ok
    assert not asyncio.run(driver.dispatch("click", "View")).ok
    calls = [c.args[0] for c in helper.call_args_list]
    assert [c["action"] for c in calls] == ["open_app", "observe", "click", "observe"]
    assert calls[2]["target"] == "@winA"


def test_integration_requires_refresh_for_privileged_controls(monkeypatch):
    driver = nd.NativeDesktopDriver(platform="win32")
    base = dict(ok=True, verified=True, hwnd=12, pid=34)
    item = dict(ref="@winB", role="ControlType.Button", label="Send", sensitive=False)
    helper = Mock(side_effect=[base, dict(base, elements=[item])])
    monkeypatch.setattr(driver, "_windows_call", helper)
    assert asyncio.run(driver.dispatch("open_app", "mspaint.exe")).ok
    assert not asyncio.run(driver.dispatch("click", "Send")).ok
    assert helper.call_count == 2


def test_positive_windows_observe_and_click_plans():
    plan = compile_goal("Open Paint and inspect controls")
    assert plan and [(s.action, s.target) for s in plan.steps] == [("open_app", "mspaint.exe"), ("observe", "window")]
    plan = compile_goal("Mở Paint, bấm View rồi bấm Home")
    assert plan and [s.target for s in plan.steps] == ["mspaint.exe", "View", "Home"]
    assert compile_goal("Open Paint and click ") is None


def test_m2_overlay_sta_thread_human_interference_and_direct_canvas():
    """M2 contracts: dedicated non-blocking STA overlay, human-interference pause, direct_canvas & file_render disclosure."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "desktop"
    draw_src = (root / "WindowsDrawing.cs").read_text(encoding="utf-8")
    scene_src = (root / "WindowsScene.cs").read_text(encoding="utf-8")

    # Positive: dedicated STA thread with BeginInvoke, click-through WS_EX flags, ripple & highlight rect
    assert "ApartmentState.STA" in draw_src
    assert "BeginInvoke" in draw_src
    assert "0x08000000" in draw_src  # WS_EX_NOACTIVATE
    assert "0x00000020" in draw_src  # WS_EX_TRANSPARENT
    assert "HighlightRect" in draw_src
    assert "ShowClick" in draw_src
    assert "ShowDrag" in draw_src

    # Negative/Safety: human-interference check aborts stroke and flags reply
    assert "human_interference" in draw_src
    assert "GetCursorPos" in draw_src

    # Boundary/Disclosure: generalized draw_strokes + explicit direct_canvas vs file_render modes
    assert "draw_strokes" in draw_src or "DrawStrokes" in draw_src
    assert "direct_canvas" in draw_src
    assert "file_render" in scene_src
    assert "file_render" in draw_src

    # Resilience: clean shutdown disposes overlay thread cleanly
    assert "DisposeOverlay" in draw_src or "Hide()" in draw_src
