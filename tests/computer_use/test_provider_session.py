# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Check real planner wiring without any live provider, credentials or user documents."""
from unittest.mock import Mock
from tools.computer_use import chat_workspace as ws
from tools.computer_use.drivers import paint_plan
import pytest


def test_positive_codex_stdin_for_plans(monkeypatch):
    turn = ws.Turn("codex_cli", "codex", ws.validate({}, [], False), None)
    invoke = Mock(return_value='{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}')
    monkeypatch.setattr(turn, "_invoke", invoke)
    assert turn.planner([], "example", {}, 45) == "ok"
    args, prompt, _, _, timeout = invoke.call_args.args
    assert args[-1] == "-" and "--output-schema" in args and "--ignore-user-config" in args
    assert "example" not in args and prompt == "example"
    assert timeout == 45


def test_negative_no_parent_session_leaks(monkeypatch):
    monkeypatch.setenv("CODEX_SESSION_ID", "parent-session")
    monkeypatch.setenv("CODEX_APP_TOOLS_PIPE_PATH", "parent-pipe")
    monkeypatch.setenv("CODEX_HOME", "user-config")
    env = ws._environment("codex_cli")
    assert env["CODEX_HOME"] == "user-config"
    assert "CODEX_SESSION_ID" not in env and "CODEX_APP_TOOLS_PIPE_PATH" not in env


def test_boundary_coordinates_and_payload_lengths():
    for invalid in (None, 1, ["not text"], "grid #112233 #AA0033 4 0 50 16 6",
                    "row #102030 2 2 20 " + chr(0x10000), "row #000000 1 1 8 " + "X"*100,
                    ";".join(["text #112233 100 100 24 " + "x"*80]*120)):
        with pytest.raises(ValueError):
            paint_plan.validate(invalid)


def test_resilience_canceled_planner_does_not_start_a_child():
    turn = ws.Turn("codex_cli", "missing", ws.validate({}, [], False), None)
    turn.cancel()
    with pytest.raises(InterruptedError):
        turn.planner([], "example", {}, 45)
