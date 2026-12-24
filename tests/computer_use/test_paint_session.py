# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Drawing plans must be complete and use a bounded visual vocabulary."""
import json
from unittest.mock import Mock
import pytest
from tools.computer_use import instant_launcher as il
from tools.computer_use.drivers import native_desktop_driver as nd

GOAL = "Vẽ 1 bàn cờ có đầy đủ quân cờ"

def test_positive_art_intent_is_independent_of_subject():
    for goal in (GOAL, "Draw a castle", "Mở Paint rồi vẽ một cây cầu", "Draw a chessboard with all pieces"):
        assert il.detect_desktop_app_intent(goal, platform="win32") == ("Paint", "mspaint.exe")
        assert nd.try_compile_desktop_command(goal, platform="win32") is None


def test_negative_no_partial_task_or_misrouting():
    for goal in ("Explain chess", "Vẽ bàn cờ tướng", "Vẽ bàn cờ trống", "Draw a chessboard then email it"):
        assert nd.try_compile_desktop_command(goal, platform="win32") is None
    assert il.detect_desktop_app_intent("Draw on https://example.com", platform="win32") is None


def test_boundary_empty_and_untrusted_shapes():
    from tools.computer_use.drivers import paint_plan as pp
    assert il.detect_desktop_app_intent("", platform="win32") is None
    for data in ("", "line #123456 -1 600 120 2", "exec echo hi", "rect #123456 10 5 0 90",
                 "circle #000000 400 400 5;open calc.exe", "grid #FAFAFA #000000 100 10 70 12 12",
                 "row #112233 100 100 40 A" * 20, "rect #FFFFFF 0 0 800 600;" * 130):
        with pytest.raises(ValueError):
            pp.validate(data)


def test_integration_observe_replan_act_and_confirm(tmp_path, monkeypatch):
    from tools.computer_use.live_operator import run_autonomous_qa_session
    d = nd.NativeDesktopDriver(platform="win32")
    d.requested_target = "mspaint.exe"
    d.allow_drawing = True
    ok = dict(ok=True, verified=True, hwnd=22, pid=33)
    bridge = Mock(side_effect=[dict(ok, detail="Rendered"), dict(ok, elements=[])])
    monkeypatch.setattr(d, "_windows_call", bridge)
    plans = []
    def planner(argv, prompt, env, timeout):
        plans.append(prompt)
        return json.dumps({"steps":[dict(surface="desktop_ax", action="draw", target="canvas",
                         value="rect #003366 10 20 300 200" if len(plans)>1 else "circle #AA1122 0 0 99")],
                         "done":True})
    result = run_autonomous_qa_session("Draw a blue rectangle", mode="drive", backend="codex_cli",
        max_turns=3, desktop_driver=d, evidence_dir=tmp_path/"ev", planner_runner=planner, prefer_planner=True)
    assert result.status == "done" and result.passed_steps == 1
    assert len(plans) == 2 and "800" in plans[0] and "Invalid" in plans[1]
    assert [call.args[0]["action"] for call in bridge.call_args_list] == ["open_app","observe"]
    assert bridge.call_args_list[0].args[0]["value"] == "draw:scene:rect #003366 10 20 300 200"


def test_generic_grid_rows_shapes_and_text():
    from tools.computer_use.drivers import paint_plan as pp
    data = "grid #B0D0E0 #FAFAFA 20 20 50 6 4;row #102030 20 20 50 ABCDEF;text #445566 50 340 28 Hello"
    assert pp.validate(data) == data
    assert pp.validate("poly #FF0000 1 1 10 10 18 2;circle #000000 20 20 12")
    assert pp.validate("row #000000 0 0 60 ♜♞♝♛♚♝♞♜")


def test_desktop_replans_from_fresh_controls_instead_of_stale_batch(tmp_path, monkeypatch):
    from tools.computer_use.live_operator import run_autonomous_qa_session
    d = nd.NativeDesktopDriver(platform="win32")
    d.requested_target = "mspaint.exe"
    ok = dict(ok=True, verified=True, hwnd=22, pid=33)
    view = dict(ref="@win1", role="ControlType.TabItem", label="View", navigation=True)
    bridge = Mock(side_effect=[ok, dict(ok, elements=[view]), dict(ok, elements=[view]), ok, dict(ok, elements=[])])
    monkeypatch.setattr(d, "_windows_call", bridge)
    prompts = []
    def plan(argv, prompt, env, timeout):
        prompts.append(prompt)
        steps = [dict(surface="desktop_ax", action="click", target="@win1")]
        if len(prompts) == 1:
            steps = [dict(surface="desktop_ax", action="open_app", target="mspaint.exe"),
                     dict(surface="desktop_ax", action="click", target="stale")]
        return json.dumps(dict(steps=steps, done=True))
    result = run_autonomous_qa_session("Use Paint", mode="drive", backend="codex_cli",
        max_turns=3, desktop_driver=d, evidence_dir=tmp_path/"ev", planner_runner=plan, prefer_planner=True)
    assert result.status == "done" and result.passed_steps == 2
    assert len(prompts)==2 and "@win1" in prompts[1]
    assert all(c.args[0]["target"] != "stale" for c in bridge.call_args_list)


def test_resilience_cli_provider_cannot_draw_outside_user_scope(monkeypatch):
    import asyncio
    d = nd.NativeDesktopDriver(platform="win32")
    d.requested_target = "notepad.exe"
    bridge = Mock()
    monkeypatch.setattr(d, "_windows_call", bridge)
    assert not asyncio.run(d.dispatch("draw", "canvas", value="rect #FFF000 1 1 20 20")).ok
    bridge.assert_not_called()
