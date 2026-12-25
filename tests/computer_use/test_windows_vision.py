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


def test_m13_positive_dpi_multi_display_mapping_roi_and_drawing_modes():
    """Positive: DPI/multi-display mapping, drawing mode normalization, ROI binding, and fresh delta."""
    import importlib
    op = importlib.import_module("tools.computer_use.live_operator")

    assert nd.map_window_canvas_point(0.5, 0.5, window_rect={"x": 0, "y": 0, "width": 800, "height": 600}) == (400, 300)
    assert nd.map_window_canvas_point(0.5, 0.5, window_rect={"width": 100, "height": 80}) == (50, 40)
    assert nd.map_window_canvas_point(0.5, 0.5, window_rect={"x": 0, "y": 0, "width": 1, "height": 1}, dpi_scale=0.1) == (0, 0)
    assert nd.map_window_canvas_point(0.5, 0.5, window_rect={"x": 0, "y": 0, "width": 800, "height": 600}, dpi_scale=1.0) == (400, 300)
    assert nd.map_window_canvas_point(0.5, 0.5, window_rect={"x": 0, "y": 0, "width": 800, "height": 600}, dpi_scale=1.5) == (600, 450)
    assert nd.map_window_canvas_point(0.25, 0.5, window_rect={"x": 1920, "y": 0, "width": 800, "height": 600}, dpi_scale=1.5) == (2220, 450)
    assert nd.map_window_canvas_point(0.5, 0.5, window_rect={"x": -1920, "y": 0, "width": 800, "height": 600}, dpi_scale=1.0) == (-1520, 300)

    assert nd.satisfies_drawing_mode("direct_strokes", "direct_strokes") is True
    assert nd.satisfies_drawing_mode("direct_canvas", "direct_strokes") is True
    assert nd.satisfies_drawing_mode("rendered_file", "file_render") is True
    assert nd.satisfies_drawing_mode("file_render", "rendered_file") is True

    driver = nd.NativeDesktopDriver(platform="win32")
    driver._binding = {"hwnd": 42, "pid": 99}
    driver.active_app = "mspaint"
    roi = driver.capture_visual_roi(region={"x": 10, "y": 20, "width": 200, "height": 150})
    assert roi["ok"] is True and roi["hwnd"] == 42 and roi["pid"] == 99
    assert roi["external_vision"] is False and driver.roi_count == 1

    fresh = op.compute_observation_delta(
        {"app": "mspaint", "hwnd": 42, "elements": []},
        {"app": "mspaint", "hwnd": 42, "elements": []},
    )
    assert fresh["stale"] is False


def test_m13_negative_external_vision_without_consent_png_cannot_satisfy_direct_and_stale_delta():
    """Negative: external vision requires explicit consent, PNG cannot satisfy direct strokes, stale delta detected."""
    import importlib
    op = importlib.import_module("tools.computer_use.live_operator")

    driver = nd.NativeDesktopDriver(platform="win32")
    assert driver.external_vision_consent is False
    driver._binding = {"hwnd": 42, "pid": 99}
    driver.active_app = "mspaint"

    denied = driver.capture_visual_roi(region={"x": 0, "y": 0, "width": 100, "height": 100}, external_vision=True)
    assert denied["ok"] is False and driver.roi_count == 0
    assert "consent" in str(denied.get("error", "")).lower()

    driver.external_vision_consent = True
    allowed = driver.capture_visual_roi(region={"x": 0, "y": 0, "width": 100, "height": 100}, external_vision=True)
    assert allowed["ok"] is True and allowed["external_vision"] is True and driver.roi_count == 1

    assert nd.satisfies_drawing_mode("direct_strokes", "rendered_file") is False
    assert nd.satisfies_drawing_mode("direct_canvas", "file_render") is False
    assert nd.satisfies_drawing_mode("rendered_file", "direct_strokes") is False
    assert nd.satisfies_drawing_mode("unknown", "direct_strokes") is False

    stale_app = op.compute_observation_delta(
        {"app": "mspaint", "hwnd": 42, "elements": []},
        {"app": "notepad", "hwnd": 42, "elements": []},
    )
    stale_hwnd = op.compute_observation_delta(
        {"app": "mspaint", "hwnd": 42, "elements": []},
        {"app": "mspaint", "hwnd": 99, "elements": []},
    )
    assert stale_app["stale"] is True
    assert stale_hwnd["stale"] is True


def test_m13_boundary_mapping_clamping_and_invalid_dimensions():
    """Boundary: out-of-range ratios clamp inside rect; invalid dimensions/dpi/binding fail cleanly."""
    import pytest

    assert nd.map_window_canvas_point(-0.5, 1.5, window_rect={"x": 10, "y": 20, "width": 100, "height": 80}, dpi_scale=1.0) == (10, 99)
    assert nd.map_window_canvas_point(1.2, -0.1, window_rect={"x": 10, "y": 20, "width": 100, "height": 80}, dpi_scale=1.5) == (159, 20)

    for bad_rect, bad_dpi in (
        ({"x": 0, "y": 0, "height": 100}, 1.0),
        ({"x": 0, "y": 0, "width": 100}, 1.0),
        ({"x": 0, "y": 0, "width": 0, "height": 100}, 1.0),
        ({"x": 0, "y": 0, "width": 100, "height": -5}, 1.0),
        ({"x": 0, "y": 0, "width": 100, "height": 100}, 0.0),
        ({"x": 0, "y": 0, "width": 100, "height": 100}, -1.5),
    ):
        with pytest.raises(ValueError):
            nd.map_window_canvas_point(0.5, 0.5, window_rect=bad_rect, dpi_scale=bad_dpi)

    driver = nd.NativeDesktopDriver(platform="win32")
    assert driver.capture_visual_roi(region={"x": 0, "y": 0, "width": 50, "height": 50})["ok"] is False
    driver._binding = {"hwnd": 42, "pid": 99}
    assert driver.capture_visual_roi(region={"x": 0, "y": 0, "width": 0, "height": 50})["ok"] is False
    assert driver.capture_visual_roi(region={"x": 0, "y": 0, "width": 50, "height": -1})["ok"] is False
    assert driver.roi_count == 0


def test_m13_resilience_human_interference_clears_overlay_immediately(monkeypatch):
    """Resilience: human interference immediately clears overlay; last_render_mode reports honestly."""
    driver = nd.NativeDesktopDriver(platform="win32")
    driver._binding = {"hwnd": 55, "pid": 66}
    driver.active_app = "mspaint"
    cleared = {"n": 0}
    monkeypatch.setattr(driver, "clear_overlay", lambda: (cleared.__setitem__("n", cleared["n"] + 1) or True))
    monkeypatch.setattr(driver, "_windows_call", lambda _p: {"ok": False, "human_interference": True, "error": "Paused"})
    assert driver._windows_action("mouse_drag", "canvas", "1,1>10,10") == {}
    assert driver.last_human_interference is True
    assert cleared["n"] == 1

    monkeypatch.setattr(driver, "_windows_call", lambda _p: {"ok": True, "verified": True, "hwnd": 55, "pid": 66, "mode": "direct_canvas"})
    assert driver._windows_action("draw_strokes", "canvas", "[]").get("ok") is True
    assert driver.last_render_mode == "direct_strokes"

    monkeypatch.setattr(driver, "_windows_call", lambda _p: {"ok": True, "verified": True, "hwnd": 55, "pid": 66, "mode": "file_render"})
    assert driver._windows_action("draw_strokes", "canvas", "[]").get("ok") is True
    assert driver.last_render_mode == "rendered_file"
