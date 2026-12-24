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


def test_m3_persistent_stream_resume_quota_and_delta_prompt(monkeypatch):
    """M3 contracts: QuotaExceededError, gemini_cli discovery, persistent agy stream, codex resume, and delta prompt."""
    from tools.computer_use import planner_cli as cli

    # Positive: gemini_cli in discovery & probe_provider_health DTO
    discovered = cli.discover_subscription_cli_backends(platform="win32")
    assert "gemini_cli" in discovered
    health = cli.probe_provider_health("agy_cli", None, force=True)
    assert health.provider_id == "agy_cli"
    assert health.installed is False
    assert health.available is False
    assert health.supports_vision is True
    assert health.supports_persistent_session is True

    # Negative: quota/rate-limit errors raise QuotaExceededError (never silently swallowed or switched)
    assert cli.is_quota_error("HTTP 429 rate limit exceeded: quota exhausted") is True
    assert cli.is_quota_error("Usage limit reached, please try again later") is True
    assert cli.is_quota_error("SyntaxError in prompt") is False
    qerr = cli.QuotaExceededError("codex_cli", "429 quota exhausted")
    assert qerr.provider == "codex_cli"

    # Boundary: codex resume argv places flags BEFORE session_id and omits exec-only flags
    resume_argv = ws.codex_resume_arguments("codex", "thread-abc", ws.validate({}, [], False), None)
    assert "resume" in resume_argv
    assert "thread-abc" in resume_argv
    assert "--no-read-memories" not in resume_argv
    assert "--web-search" not in resume_argv
    assert resume_argv.index("--effort") < resume_argv.index("thread-abc")

    # Resilience: desktop prompt supports compact batching and delta observation format
    prompt = cli._build_fenced_prompt(
        "Switch tabs",
        {"surface": "desktop_ax", "app": "wordpad", "window_bound": True, "delta_mode": True,
         "added": [{"ref": "@win1", "label": "View"}], "removed": [], "elements": []},
        (),
    )
    assert "delta_mode" in prompt
    assert "draw_strokes" in prompt
    assert "up to 5" in prompt.lower() or "1-5" in prompt
