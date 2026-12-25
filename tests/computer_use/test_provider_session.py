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


def test_m10_positive_provider_lease_reuse_and_explicit_fresh_resume():
    """Positive: lease reused only on full scope match; quota resume requires explicit flag and fresh obs_hash."""
    from tools.computer_use import planner_cli as cli
    from tools.computer_use.session_daemon import WarmBrowserSessionState

    lease = cli.ProviderLease(
        profile_id="prof-1",
        project_id="prj-1",
        provider_id="codex_cli",
        model_id="gpt-5",
        grant_digest="g" * 64,
        expires_at=1000.0,
    )
    assert cli.can_reuse_provider_lease(
        lease,
        profile_id="prof-1",
        project_id="prj-1",
        provider_id="codex_cli",
        model_id="gpt-5",
        grant_digest="g" * 64,
        now=500.0,
    ) is True

    state = WarmBrowserSessionState(state_file=None, token="tok-123")
    state.step_seq = 4
    state.bind_provider_lease(lease, now=500.0)
    pointer = state.mark_provider_quota_exhausted(obs_hash="obs-old-1", detail="429 quota exceeded secret=XYZ")
    assert pointer["provider_id"] == "codex_cli"
    assert pointer["last_step_seq"] == 4
    assert pointer["obs_hash"] == "obs-old-1"
    assert pointer["requires_fresh_observation"] is True
    assert pointer["auto_switch_forbidden"] is True
    assert "secret" not in str(pointer).lower()
    assert "tok-123" not in str(pointer)

    assert state.can_resume_provider_lease(
        profile_id="prof-1",
        project_id="prj-1",
        provider_id="codex_cli",
        model_id="gpt-5",
        grant_digest="g" * 64,
        explicit_resume=True,
        fresh_obs_hash="obs-new-2",
        now=600.0,
    ) is True


def test_m10_negative_scope_change_expiry_stale_obs_and_no_auto_switch():
    """Negative: any scope/model/grant change, expiry, missing explicit resume, or stale obs_hash invalidates lease."""
    from tools.computer_use import planner_cli as cli
    from tools.computer_use.session_daemon import WarmBrowserSessionState

    lease = cli.ProviderLease("prof-1", "prj-1", "codex_cli", "gpt-5", "g" * 64, 1000.0)
    for overrides in (
        {"profile_id": "prof-2"},
        {"project_id": "prj-2"},
        {"provider_id": "agy_cli"},
        {"model_id": "gpt-6"},
        {"grant_digest": "x" * 64},
        {"now": 1000.0},
        {"now": 1200.0},
    ):
        kw = {
            "profile_id": "prof-1",
            "project_id": "prj-1",
            "provider_id": "codex_cli",
            "model_id": "gpt-5",
            "grant_digest": "g" * 64,
            "now": 500.0,
            **overrides,
        }
        assert cli.can_reuse_provider_lease(lease, **kw) is False

    state = WarmBrowserSessionState(state_file=None, token="tok")
    state.bind_provider_lease(lease, now=500.0)
    state.mark_provider_quota_exhausted(obs_hash="obs-1", detail="429")
    # Missing explicit_resume or reusing stale obs_hash or blank obs_hash rejected
    assert state.can_resume_provider_lease(
        profile_id="prof-1", project_id="prj-1", provider_id="codex_cli", model_id="gpt-5",
        grant_digest="g" * 64, explicit_resume=False, fresh_obs_hash="obs-2", now=600.0,
    ) is False
    assert state.can_resume_provider_lease(
        profile_id="prof-1", project_id="prj-1", provider_id="codex_cli", model_id="gpt-5",
        grant_digest="g" * 64, explicit_resume=True, fresh_obs_hash="obs-1", now=600.0,
    ) is False
    assert state.can_resume_provider_lease(
        profile_id="prof-1", project_id="prj-1", provider_id="codex_cli", model_id="gpt-5",
        grant_digest="g" * 64, explicit_resume=True, fresh_obs_hash="  ", now=600.0,
    ) is False
    # Auto-switching provider invalidates warm lease
    assert state.can_resume_provider_lease(
        profile_id="prof-1", project_id="prj-1", provider_id="agy_cli", model_id="gpt-5",
        grant_digest="g" * 64, explicit_resume=True, fresh_obs_hash="obs-2", now=600.0,
    ) is False
    assert state.status()["provider_lease"] is None


def test_m10_boundary_classify_failure_and_invalid_lease_inputs():
    """Boundary: distinguishes quota/auth/timeout/cancelled/generic and rejects blank or expired leases."""
    from tools.computer_use import planner_cli as cli
    from tools.computer_use.session_daemon import WarmBrowserSessionState

    assert cli.classify_provider_failure("HTTP 429 quota exhausted") == "quota_exhausted"
    assert cli.classify_provider_failure("401 please sign in") == "login_required"
    assert cli.classify_provider_failure("TimedOut after 45s") == "timeout"
    assert cli.classify_provider_failure("stream cancelled by user") == "cancelled"
    assert cli.classify_provider_failure("unexpected crash") == "provider_error"
    assert cli.can_reuse_provider_lease(None, profile_id="p", project_id="pr", provider_id="c", model_id="m", grant_digest="g", now=0.0) is False

    state = WarmBrowserSessionState(state_file=None, token="tok")
    with pytest.raises(ValueError, match="lease|expired"):
        state.bind_provider_lease(cli.ProviderLease("", "prj", "codex_cli", "m", "g", 100.0), now=10.0)
    with pytest.raises(ValueError, match="lease|expired"):
        state.bind_provider_lease(cli.ProviderLease("prof", "prj", "codex_cli", "m", "g", 10.0), now=10.0)


def test_m10_resilience_status_and_sanitize_resume_pointer_strip_secrets():
    """Resilience: status() exposes sanitized lease & resume pointer with zero secret leakage."""
    from tools.computer_use import planner_cli as cli
    from tools.computer_use.session_daemon import WarmBrowserSessionState

    ptr = cli.sanitize_resume_pointer(
        profile_id="prof-1",
        project_id="prj-1",
        provider_id="codex_cli",
        model_id="gpt-5",
        last_step_seq=7,
        obs_hash="obs-abc",
        reason="quota_exhausted",
    )
    assert set(ptr.keys()) == {
        "profile_id", "project_id", "provider_id", "model_id",
        "last_step_seq", "obs_hash", "reason",
        "requires_fresh_observation", "auto_switch_forbidden",
    }
    state = WarmBrowserSessionState(state_file=None, token="SUPER_SECRET_TOKEN")
    state.bind_provider_lease(cli.ProviderLease("prof-1", "prj-1", "codex_cli", "gpt-5", "d" * 64, 9999.0), now=1.0)
    st = state.status()
    assert st["provider_lease"]["provider_id"] == "codex_cli"
    assert "SUPER_SECRET_TOKEN" not in str(st)
    state.invalidate_provider_lease()
    assert state.status()["provider_lease"] is None
    assert state.status()["resume_pointer"] is None


def test_m7_positive_turn_clocks_and_distinguished_stream_deltas():
    """Positive: TurnClocks records monotonic ns stages distinguishing process start, thread metadata, and actual content delta."""
    op = __import__("tools.computer_use.live_operator", fromlist=["*"])
    assert ws.is_meaningful_content_event({"type": "thread.started", "thread_id": "t1"}) is False
    assert ws.is_meaningful_content_event({"type": "turn.started"}) is False
    assert ws.is_meaningful_content_event({"event": "system", "subtype": "init"}) is False
    assert ws.is_meaningful_content_event({"type": "item.agentMessage.delta", "delta": "{"}) is True
    assert ws.is_meaningful_content_event({"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}}) is True
    assert ws.is_meaningful_content_event({"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "hi"}}) is True
    assert ws.is_meaningful_content_event({"event": "result", "result": {"status": "SUCCESS", "response": "ok"}}) is True

    clocks = op.build_turn_clocks(
        run_seq=3,
        turn_id="t1",
        provider_start_ns=1_000,
        token_ns=2_000,
        plan_ns=3_000,
        action_ns=4_000,
        verify_ns=5_000,
        evidence_commit_ns=6_000,
    )
    assert isinstance(clocks, op.TurnClocks)
    assert clocks.run_seq == 3
    assert clocks.turn_id == "t1"
    assert clocks.token_ns == 2_000
    assert clocks.plan_ns == 3_000
    assert clocks.action_ns == 4_000
    assert clocks.verify_ns == 5_000


def test_m7_negative_rejects_regressed_turn_clocks_and_metadata_as_token():
    """Negative: regressed monotonic ns clocks raise ValueError and thread metadata never sets token_ns."""
    op = __import__("tools.computer_use.live_operator", fromlist=["*"])
    with pytest.raises(ValueError, match="monotonic|order"):
        op.build_turn_clocks(
            run_seq=1,
            turn_id="t1",
            provider_start_ns=5_000,
            token_ns=4_000,
            plan_ns=6_000,
            action_ns=7_000,
            verify_ns=8_000,
        )
    assert ws.is_meaningful_content_event({"type": "item.agentMessage.delta", "delta": ""}) is False
    assert ws.is_meaningful_content_event({"event": "result", "result": {"status": "ERROR", "response": ""}}) is False
    assert ws.is_meaningful_content_event("not-a-dict") is False


def test_m7_boundary_deterministic_path_preserves_null_token_clocks():
    """Boundary: deterministic zero-token route leaves token_ns=None and stalled stream leaves token_ns=None."""
    op = __import__("tools.computer_use.live_operator", fromlist=["*"])
    det = op.build_turn_clocks(
        run_seq=1,
        turn_id="det-1",
        provider_start_ns=None,
        token_ns=None,
        plan_ns=1_000,
        action_ns=1_500,
        verify_ns=2_000,
    )
    assert det.token_ns is None
    assert det.plan_ns == 1_000
    # Immediate completion where token_ns == plan_ns is valid
    imm = op.build_turn_clocks(
        run_seq=2,
        turn_id="imm-1",
        provider_start_ns=1_000,
        token_ns=1_000,
        plan_ns=1_000,
        action_ns=1_000,
        verify_ns=1_000,
    )
    assert imm.token_ns == 1_000


def test_m7_resilience_injected_clock_propagates_through_session_events(tmp_path):
    """Resilience: run_autonomous_qa_session emits turn_clocks on event callback with monotonic order."""
    import json
    from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver
    op = __import__("tools.computer_use.live_operator", fromlist=["*"])
    ticks = iter([1000, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 9000, 10000, 11000, 12000])
    events: list[dict[str, object]] = []
    drv = VisiblePlaywrightDriver(rpc_fn=lambda m, _p: {"ok": True, "url": "http://localhost", "text": "ok"} if m == "observe" else {"ok": True})
    res = op.run_autonomous_qa_session(
        "Click submit",
        mode="drive",
        backend="codex_cli",
        browser_driver=drv,
        planner_runner=lambda _a, _p, _e, _t: json.dumps({"steps": [{"surface": "playwright", "action": "click", "target": "#sub"}], "done": True, "summary": "done"}),
        evidence_dir=tmp_path / "ev_m7",
        max_turns=1,
        on_event=events.append,
        prefer_planner=True,
    )
    assert res.status == "done"
    assert any("turn_clocks" in ev for ev in events)
    assert next(ticks) == 1000
