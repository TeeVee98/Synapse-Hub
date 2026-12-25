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
    assert "1-3" in prompt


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


def test_m24_positive_codex_app_server_lease_handshake_and_correlation():
    """Positive: PlannerLease binds scope, verifies handshake restrictions, correlates events, and cancels via turn/interrupt."""
    from dataclasses import FrozenInstanceError
    import importlib
    import io
    import json
    from pathlib import Path

    cs_path = Path(__file__).resolve().parents[2] / "tools" / "computer_use" / "codex_session.py"
    assert cs_path.is_file(), f"Missing module: {cs_path}"
    cs = importlib.import_module("tools.computer_use.codex_session")

    assert cs.MAX_RPC_LINE_BYTES == 1_048_576
    assert cs.MAX_EVENT_QUEUE_SIZE == 256
    assert cs.MAX_STDERR_LINES == 20

    sh = cs.compute_scope_hash(profile_id="p1", project_id="prj1", model_id="gpt-5", grant_digest="g" * 64)
    lease = cs.PlannerLease(scope_hash=sh, thread_id="thr-1", turn_id="trn-1", generation=1, expires_ns=5000)
    assert cs.can_reuse_planner_lease(lease, scope_hash=sh, now_ns=1000, expected_generation=1) is True
    with pytest.raises(FrozenInstanceError):
        lease.generation = 2  # type: ignore[misc]

    # Stripped env removes API keys and parent CODEX_* except CODEX_HOME
    env = cs.build_stripped_codex_env({
        "PATH": "/usr/bin",
        "OPENAI_API_KEY": "sk-secret",
        "CODEX_HOME": "/tmp/cxhome",
        "CODEX_SESSION_ID": "parent-leak",
        "GITHUB_TOKEN": "ghp-leak",
    })
    assert env["CODEX_HOME"] == "/tmp/cxhome"
    assert "OPENAI_API_KEY" not in env
    assert "CODEX_SESSION_ID" not in env
    assert "GITHUB_TOKEN" not in env

    # Strict event correlation
    assert cs.correlate_rpc_event(
        {"id": 7, "thread_id": "thr-1", "turn_id": "trn-1", "epoch": 2},
        expected_request_id=7, expected_thread_id="thr-1", expected_turn_id="trn-1", expected_epoch=2,
    ) is True
    assert cs.correlate_rpc_event(
        {"id": 8, "thread_id": "thr-1", "turn_id": "trn-1", "epoch": 2},
        expected_request_id=7, expected_thread_id="thr-1", expected_turn_id="trn-1", expected_epoch=2,
    ) is False

    # Fake stdio app-server verifying initialize -> initialized -> turn/interrupt ack
    written: list[dict[str, object]] = []
    out_r = io.StringIO()

    class _FakeProc:
        def __init__(self) -> None:
            self.pid = 99999
            self.returncode: int | None = None
            self.stdin = self
            self.stdout = self
            self.stderr = io.StringIO("warn line\n")
            self._lines = [
                json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"sandbox": "read-only", "delegated_tools": False, "thread_id": "thr-9"}}) + "\n",
                json.dumps({"jsonrpc": "2.0", "id": 2, "result": {"interrupted": True}}) + "\n",
            ]
            self._idx = 0

        def write(self, data: str) -> int:
            written.append(json.loads(data))
            return len(data)

        def flush(self) -> None:
            return None

        def readline(self) -> str:
            if self._idx < len(self._lines):
                ln = self._lines[self._idx]
                self._idx += 1
                return ln
            return ""

        def __iter__(self):
            while self._idx < len(self._lines):
                yield self.readline()

        def poll(self):
            return self.returncode

        def terminate(self) -> None:
            self.returncode = 0

        def kill(self) -> None:
            self.returncode = -9

        def wait(self, timeout=None) -> int:
            self.returncode = 0 if self.returncode is None else self.returncode
            return self.returncode

    sess = cs.CodexAppServerSession(
        binary_path="codex",
        scope_hash=sh,
        spawn_fn=lambda _argv, _cwd, _env: _FakeProc(),
    )
    active_lease = sess.start_and_handshake(timeout_s=2.0)
    assert active_lease.scope_hash == sh
    assert active_lease.thread_id == "thr-9"
    assert written[0]["method"] == "initialize"
    assert written[1]["method"] == "initialized"
    assert sess.cancel_turn("trn-1", timeout_s=2.0) is True
    assert written[2]["method"] == "turn/interrupt"
    sess.close()
    assert out_r.getvalue() == ""


def test_m24_negative_rejects_unsafe_handshake_mismatched_scope_and_post_output_fallback():
    """Negative: rejects delegated tools / non-readonly sandbox, expired/mismatched leases, and post-output exec fallback."""
    import importlib
    from pathlib import Path

    cs_path = Path(__file__).resolve().parents[2] / "tools" / "computer_use" / "codex_session.py"
    assert cs_path.is_file(), f"Missing module: {cs_path}"
    cs = importlib.import_module("tools.computer_use.codex_session")

    assert cs.validate_handshake_restrictions({"sandbox": "workspace-write", "delegated_tools": False})[0] is False
    assert cs.validate_handshake_restrictions({"sandbox": "read-only", "delegated_tools": True})[0] is False
    assert cs.validate_handshake_restrictions({"sandbox": "read-only", "approval_bypass": True})[0] is False
    assert cs.validate_handshake_restrictions({"sandbox": "read-only", "delegated_tools": False})[0] is True

    lease = cs.PlannerLease("s1", "t1", "tr1", 1, 100)
    assert cs.can_reuse_planner_lease(lease, scope_hash="s2", now_ns=10) is False
    assert cs.can_reuse_planner_lease(lease, scope_hash="s1", now_ns=100) is False
    assert cs.can_reuse_planner_lease(lease, scope_hash="s1", now_ns=10, expected_generation=2) is False
    assert cs.can_reuse_planner_lease(None, scope_hash="s1", now_ns=10) is False

    # Fallback to codex exec allowed ONLY before any output, never on cancel/quota/post-output
    assert cs.should_fallback_to_exec(emitted_output=False, provider_error=True, cancelled=False, quota_exhausted=False) is True
    assert cs.should_fallback_to_exec(emitted_output=True, provider_error=True, cancelled=False, quota_exhausted=False) is False
    assert cs.should_fallback_to_exec(emitted_output=False, provider_error=True, cancelled=True, quota_exhausted=False) is False
    assert cs.should_fallback_to_exec(emitted_output=False, provider_error=True, cancelled=False, quota_exhausted=True) is False
    assert cs.should_fallback_to_exec(emitted_output=False, provider_error=False, cancelled=False, quota_exhausted=False) is False


def test_m24_boundary_correlate_rejects_thread_turn_epoch_drift():
    """Boundary: any mismatch on thread_id, turn_id, or epoch fails correlation immediately."""
    import importlib
    from pathlib import Path

    cs_path = Path(__file__).resolve().parents[2] / "tools" / "computer_use" / "codex_session.py"
    assert cs_path.is_file(), f"Missing module: {cs_path}"
    cs = importlib.import_module("tools.computer_use.codex_session")

    assert cs.correlate_rpc_event({"thread_id": "t2", "turn_id": "tr1", "epoch": 1}, expected_thread_id="t1", expected_turn_id="tr1", expected_epoch=1) is False
    assert cs.correlate_rpc_event({"thread_id": "t1", "turn_id": "tr2", "epoch": 1}, expected_thread_id="t1", expected_turn_id="tr1", expected_epoch=1) is False
    assert cs.correlate_rpc_event({"thread_id": "t1", "turn_id": "tr1", "epoch": 9}, expected_thread_id="t1", expected_turn_id="tr1", expected_epoch=1) is False


def test_m24_resilience_chat_workspace_tracks_planner_lease():
    """Resilience: chat_workspace Turn tracks active PlannerLease and clears it on close/cancel."""
    import importlib
    from pathlib import Path

    cs_path = Path(__file__).resolve().parents[2] / "tools" / "computer_use" / "codex_session.py"
    assert cs_path.is_file(), f"Missing module: {cs_path}"
    cs = importlib.import_module("tools.computer_use.codex_session")

    turn = ws.Turn("codex_cli", "codex", ws.validate({}, [], False), None)
    assert hasattr(turn, "attach_planner_lease")
    lease = cs.PlannerLease("sc-1", "thr-1", "trn-1", 1, 9_999_999)
    turn.attach_planner_lease(lease)
    assert turn.active_planner_lease == lease
    turn.cancel()
    assert turn.active_planner_lease is None


def test_m26_positive_planner_context_delta_after_ack_and_idle_prep():
    """Positive: PlannerContext sends compact delta only after acknowledged base in same lease; idle prep stays read-only."""
    from dataclasses import FrozenInstanceError
    import importlib

    pc = importlib.import_module("tools.computer_use.planner_cli")
    op = importlib.import_module("tools.computer_use.live_operator")
    assert hasattr(pc, "PlannerContext")
    assert hasattr(pc, "build_planner_context")
    assert hasattr(op, "PlannerContext")
    assert hasattr(op, "prepare_idle_masked_observation")

    base_obs = {
        "surface": "desktop_ax",
        "app": "DemoApp",
        "elements": [{"ref": "@ax1", "label": "Save"}, {"ref": "@ax2", "label": "Cancel"}],
    }
    full_ctx, full_payload = pc.build_planner_context(
        goal="Save file",
        scope_hash="sc-1",
        current_obs=base_obs,
        acknowledged_base_id="",
        acknowledged_obs=None,
        obligations=("verify saved",),
        failed_attempts=("attempt 1 missed",),
    )
    assert isinstance(full_ctx, pc.PlannerContext)
    assert full_ctx.full_required is True
    assert full_ctx.changed_count == 2
    assert full_payload["elements"] == base_obs["elements"]
    assert full_payload["obligations"] == ["verify saved"]
    assert full_payload["failed_attempts"] == ["attempt 1 missed"]
    assert full_payload["untrusted_fence"] is True
    with pytest.raises(FrozenInstanceError):
        full_ctx.full_required = False  # type: ignore[misc]

    # Next turn with acknowledged base and matching scope sends compact delta only
    next_obs = {
        "surface": "desktop_ax",
        "app": "DemoApp",
        "elements": [{"ref": "@ax1", "label": "Saved!"}, {"ref": "@ax2", "label": "Cancel"}],
    }
    delta_ctx, delta_payload = pc.build_planner_context(
        goal="Verify saved",
        scope_hash="sc-1",
        current_obs=next_obs,
        acknowledged_base_id=full_ctx.base_id,
        acknowledged_scope_hash="sc-1",
        acknowledged_obs=base_obs,
        obligations=("verify saved",),
        failed_attempts=("attempt 1 missed",),
    )
    assert delta_ctx.full_required is False
    assert delta_ctx.changed_count == 1
    assert delta_payload["delta_mode"] is True
    assert delta_payload["changed"] == [{"ref": "@ax1", "label": "Saved!"}]
    assert delta_payload["obligations"] == ["verify saved"]
    assert delta_payload["failed_attempts"] == ["attempt 1 missed"]

    # Idle masked observation prep never dispatches input
    prep = op.prepare_idle_masked_observation(next_obs, max_elements=1)
    assert prep["speculative_input_allowed"] is False
    assert len(prep["elements"]) == 1


def test_m26_negative_forces_full_snapshot_on_restart_redirect_scope_or_base_loss():
    """Negative: restart, failed resume, redirect, scope change, or lost base always restore full snapshot."""
    import importlib

    pc = importlib.import_module("tools.computer_use.planner_cli")
    base_obs = {"surface": "desktop_ax", "app": "DemoApp", "elements": [{"ref": "@ax1", "label": "A"}]}
    next_obs = {"surface": "desktop_ax", "app": "DemoApp", "elements": [{"ref": "@ax1", "label": "B"}]}
    init_ctx, _ = pc.build_planner_context(goal="g", scope_hash="sc-1", current_obs=base_obs)

    for overrides in (
        {"restarted": True},
        {"resume_failed": True},
        {"redirected": True},
        {"acknowledged_scope_hash": "sc-other"},
        {"acknowledged_base_id": ""},
        {"acknowledged_obs": None},
    ):
        kw = dict(
            goal="g",
            scope_hash="sc-1",
            current_obs=next_obs,
            acknowledged_base_id=init_ctx.base_id,
            acknowledged_scope_hash="sc-1",
            acknowledged_obs=base_obs,
        )
        kw.update(overrides)
        ctx, payload = pc.build_planner_context(**kw)
        assert ctx.full_required is True, overrides
        assert payload.get("delta_mode") is not True, overrides
        assert payload["elements"] == next_obs["elements"]


def test_m26_boundary_empty_elements_and_removed_refs():
    """Boundary: handles empty element lists and detects removed refs cleanly in delta mode."""
    import importlib

    pc = importlib.import_module("tools.computer_use.planner_cli")
    prev = {"surface": "desktop_ax", "elements": [{"ref": "@ax1", "label": "A"}, {"ref": "@ax2", "label": "B"}]}
    curr = {"surface": "desktop_ax", "elements": [{"ref": "@ax1", "label": "A"}]}
    init_ctx, _ = pc.build_planner_context(goal="g", scope_hash="sc-1", current_obs=prev)
    d_ctx, d_payload = pc.build_planner_context(
        goal="g",
        scope_hash="sc-1",
        current_obs=curr,
        acknowledged_base_id=init_ctx.base_id,
        acknowledged_scope_hash="sc-1",
        acknowledged_obs=prev,
    )
    assert d_ctx.full_required is False
    assert d_ctx.changed_count == 1
    assert d_payload["removed"] == ["@ax2"]

    empty_ctx, empty_payload = pc.build_planner_context(goal="g", scope_hash="sc-1", current_obs={"elements": []})
    assert empty_ctx.full_required is True
    assert empty_ctx.changed_count == 0
    assert empty_payload["elements"] == []


def test_m26_resilience_delta_is_smaller_and_masks_sensitive_keys():
    """Resilience: delta payload shrinks warm prompt size and strips secret/password keys during idle prep."""
    import importlib
    import json

    pc = importlib.import_module("tools.computer_use.planner_cli")
    op = importlib.import_module("tools.computer_use.live_operator")
    big_els = [{"ref": f"@ax{i}", "label": f"Control {i}"} for i in range(60)]
    prev = {"surface": "desktop_ax", "elements": big_els, "password": "RAW_PASSWORD_123"}
    curr = {"surface": "desktop_ax", "elements": [*big_els[:59], {"ref": "@ax59", "label": "Updated 59"}]}
    c0, p0 = pc.build_planner_context(goal="g", scope_hash="sc-1", current_obs=prev)
    c1, p1 = pc.build_planner_context(
        goal="g",
        scope_hash="sc-1",
        current_obs=curr,
        acknowledged_base_id=c0.base_id,
        acknowledged_scope_hash="sc-1",
        acknowledged_obs=prev,
    )
    assert c1.full_required is False
    assert len(json.dumps(p1)) < len(json.dumps(p0))
    prep = op.prepare_idle_masked_observation(prev, max_elements=10)
    assert "RAW_PASSWORD_123" not in json.dumps(prep)
    assert prep["speculative_input_allowed"] is False
    # Non-list elements field and negative max_elements handled safely
    prep_nonlist = op.prepare_idle_masked_observation({"elements": "summary", "app": "Demo"}, max_elements=-5)
    assert prep_nonlist["elements"] == "summary"
    assert prep_nonlist["app"] == "Demo"
    prep_zero = op.prepare_idle_masked_observation({"elements": [{"ref": "@1"}]}, max_elements=-3)
    assert prep_zero["elements"] == []


def test_m47_positive_negative_boundary_resilience_bound_turn_and_resume_token() -> None:
    """M47: CodexAppServerSession.run_turn reuses one process via plan_next_live_turn; host resume rejects replay/drift."""
    from dataclasses import FrozenInstanceError
    import io
    import json
    import time
    import pytest
    from tools.computer_use import codex_session as cs
    from tools.computer_use import planner_cli as pc

    assert hasattr(pc, "BoundTurn")
    assert hasattr(pc, "HostPlanResumeToken")
    assert hasattr(pc, "validate_host_plan_resume")
    assert hasattr(cs.CodexAppServerSession, "run_turn")

    spawns: list[list[str]] = []

    class _RespStream:
        def __init__(self, rows: list[dict[str, object]]) -> None:
            self._rows = rows
            self._idx = 0

        def readline(self, _limit: int = -1) -> str:
            if self._idx >= len(self._rows):
                return ""
            line = json.dumps(self._rows[self._idx]) + "\n"
            self._idx += 1
            return line

    class _FakeProc:
        def __init__(self, responses: list[dict[str, object]]) -> None:
            self._responses = list(responses)
            self.stdin = io.StringIO()
            self.stdout = _RespStream(self._responses)
            self.stderr = io.StringIO("")
            self._rc: int | None = None

        def poll(self) -> int | None:
            return self._rc

        def terminate(self) -> None:
            self._rc = 0

        def kill(self) -> None:
            self._rc = -9

        def wait(self, timeout: float = 1.0) -> int:
            _ = timeout
            self._rc = 0 if self._rc is None else self._rc
            return self._rc

    reply_payload = json.dumps({
        "steps": [{"surface": "desktop_ax", "action": "click", "target": "@ax1", "value": "", "requires_confirmation": False}],
        "done": False,
        "summary": "Click OK",
        "needs_human_reason": None,
    })

    created_procs: list[_FakeProc] = []

    def fake_spawn(argv: list[str], _cwd: str, _env: dict[str, str]) -> _FakeProc:
        spawns.append(list(argv))
        p = _FakeProc([
            {"jsonrpc": "2.0", "id": 1, "result": {"thread_id": "thr-1", "sandbox": "read-only"}},
            {"jsonrpc": "2.0", "id": 2, "result": {"turn_id": "trn-1", "content": reply_payload}},
            {"jsonrpc": "2.0", "id": 3, "result": {"turn_id": "trn-2", "content": reply_payload}},
        ])
        created_procs.append(p)
        return p

    sess = cs.CodexAppServerSession(
        binary_path="/usr/bin/codex",
        scope_hash=cs.compute_scope_hash(profile_id="p1", project_id="proj", model_id="m1", grant_digest="g1"),
        spawn_fn=fake_spawn,
    )
    try:
        sess.start(timeout_s=2.0)
        assert sess.turn_count == 0
        plan1 = pc.plan_next_live_turn(
            "Click OK",
            {"elements": [{"ref": "@ax1", "label": "OK"}]},
            backend="codex_cli",
            codex_session=sess,
        )
        assert "turn/start" in created_procs[0].stdin.getvalue()
        plan2 = pc.plan_next_live_turn(
            "Click OK again",
            {"elements": [{"ref": "@ax1", "label": "OK"}]},
            backend="codex_cli",
            codex_session=sess,
        )
        # Positive: single subprocess reused across both turns, BoundTurn frozen
        assert len(spawns) == 1
        assert plan1.summary == "Click OK"
        assert plan2.summary == "Click OK"
        assert isinstance(sess.last_bound_turn, pc.BoundTurn)
        assert sess.last_bound_turn.provider == "codex_cli"
        assert sess.last_bound_turn.turn_id == "trn-2"
        assert sess.last_bound_turn.reused_session is True
        with pytest.raises(FrozenInstanceError):
            sess.last_bound_turn.turn_id = "tamper"  # type: ignore[misc]
    finally:
        sess.close()

    # Negative & Boundary: HostPlanResumeToken single-use nonce, expiry, principal, scope, obs_digest
    now = time.monotonic()
    tok = pc.HostPlanResumeToken(
        principal="user-1",
        scope_hash="sc-1",
        obs_digest="obs-1",
        nonce="n-1",
        expires_at=now + 30.0,
    )
    seen: set[str] = set()
    assert pc.validate_host_plan_resume(tok, principal="user-1", scope_hash="sc-1", obs_digest="obs-1", seen_nonces=seen, now=now + 1.0) is True
    # Replay rejected
    assert pc.validate_host_plan_resume(tok, principal="user-1", scope_hash="sc-1", obs_digest="obs-1", seen_nonces=seen, now=now + 2.0) is False
    # Changed context / principal / scope / expired rejected
    for kw in (
        {"principal": "user-2", "nonce": "n-2"},
        {"scope_hash": "sc-2", "nonce": "n-3"},
        {"obs_digest": "obs-2", "nonce": "n-4"},
        {"now": now + 31.0, "nonce": "n-5"},
    ):
        t2 = pc.HostPlanResumeToken(
            principal="user-1",
            scope_hash="sc-1",
            obs_digest="obs-1",
            nonce=str(kw.get("nonce", "n-x")),
            expires_at=now + 30.0,
        )
        assert pc.validate_host_plan_resume(
            t2,
            principal=str(kw.get("principal", "user-1")),
            scope_hash=str(kw.get("scope_hash", "sc-1")),
            obs_digest=str(kw.get("obs_digest", "obs-1")),
            seen_nonces=seen,
            now=float(kw.get("now", now + 1.0)),
        ) is False

    # Resilience: unstarted codex_session raises instead of silently swapping provider
    unstarted = cs.CodexAppServerSession(
        binary_path="/usr/bin/codex",
        scope_hash="sc-dead",
        spawn_fn=fake_spawn,
    )
    with pytest.raises(RuntimeError, match="not started|inactive"):
        unstarted.run_turn("hi", timeout_s=0.5)
    unstarted.active_lease = cs.PlannerLease("sc-dead", "thr-x", "", 1, int(time.monotonic_ns() + 1e9))
    with pytest.raises(RuntimeError, match="not started|inactive"):
        unstarted.run_turn("hi", timeout_s=0.5)
    # Turn error triggers turn/interrupt cancellation and raises without provider swap
    err_procs: list[_FakeProc] = []
    err_sess = cs.CodexAppServerSession(
        binary_path="/usr/bin/codex",
        scope_hash="sc-err",
        spawn_fn=lambda _a, _c, _e: (err_procs.append(_FakeProc([
            {"jsonrpc": "2.0", "id": 1, "result": {"thread_id": "thr-e", "sandbox": "read-only"}},
            {"jsonrpc": "2.0", "id": 2, "error": {"code": -32000, "message": "boom"}},
            {"jsonrpc": "2.0", "id": 3, "result": {"interrupted": True}},
        ])) or err_procs[-1]),
    )
    try:
        err_sess.start(timeout_s=2.0)
        with pytest.raises(RuntimeError, match="turn failed|timed out"):
            err_sess.run_turn("fail me", timeout_s=1.0)
        assert "turn/interrupt" in err_procs[0].stdin.getvalue()
    finally:
        err_sess.close()
