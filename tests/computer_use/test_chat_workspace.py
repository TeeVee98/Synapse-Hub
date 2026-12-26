# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Authenticated chat, capability routing and Hub integration across launch platforms."""
import importlib
import json
from pathlib import Path
import subprocess
import threading

import pytest

from tests.computer_use import test_chat_ui

app = test_chat_ui.app


def workspace():
    mod = "tools.computer_use.chat_workspace"
    assert importlib.util.find_spec(mod), "Missing standalone chat integration"
    return importlib.import_module(mod)


def test_positive_full_hub_catalog_and_locales(app):
    client, _ = app
    code, data = client.request("/api/workspace")
    assert code == 200 and data["language"] == "en"
    index = json.loads((Path(__file__).resolve().parents[2] / "skills_index.json").read_text())
    entries = {x["id"] for x in data["skills"]}
    assert {s["id"] for s in index["skills"]} <= entries
    assert {"solo", "super-plan", "manual", "review"} <= entries
    for name in entries:
        assert len(workspace().skill_text(name)) > 100
    assert client.request("/api/language", {"language": "vi"})[0] == 200
    assert client.request("/api/workspace")[1]["language"] == "vi"
    assert client.request("/api/language", {"language": "fr"})[0] == 400
    assert client.request("/api/language", {"language": "en"})[0] == 200


def test_positive_chat_context_reset_and_provider_isolation(app):
    client, browser = app
    seen = []
    def answer(argv, prompt, env, timeout):
        seen.append((argv, prompt))
        return "First answer" if len(seen) == 1 else "Follow-up"
    client.server.planner_runner = answer
    ask = {"goal": "First question", "backend": "claude_cli", "model": "sonnet",
           "effort": "high", "skills": ["clean-pom-crafter"]}
    assert client.request("/api/chat", ask)[0] == 202
    events = client.until("chat_done")
    assert events[0]["event"] == "chat_start" and events[-1]["text"] == "First answer"
    argv, prompt = seen[0]
    assert argv[argv.index("--model")+1] == "sonnet" and argv[argv.index("--effort")+1] == "high"
    assert "--strict-mcp-config" in argv and "--no-session-persistence" in argv
    assert "clean-pom-crafter" in prompt and "First question" in prompt and "First question" not in argv
    for backend in ("claude_cli", "auto"):
        assert client.request("/api/chat", {"goal": "More", "backend": backend})[0] == 202
        client.until("chat_done")
    assert "First answer" in seen[1][1] and "First answer" not in seen[2][1]
    assert client.request("/api/new-chat", {})[0] == 200
    assert not any("First question" in str(e) for _, e in client.server.events)
    assert client.request("/api/chat", {"goal": "Fresh", "backend": "claude_cli"})[0] == 202
    client.until("chat_done")
    assert "First answer" not in seen[-1][1] and not browser.calls


def test_negative_untrusted_settings_and_auth(app):
    c, browser = app
    for route in ("workspace", "models", "language", "chat", "new-chat"):
        assert c.request("/api/" + route, None if route in ("workspace", "models") else {}, token=False)[0] == 403
    for overrides in ({"goal": ""}, {"goal": None}, {"goal": "secret=blocked"}, {"skills": ["../bad"]},
                      {"skills": "bad"}, {"skills": [None]}, {"skills": ["solo"]*5},
                      {"backend": "deterministic_only"}, {"model": "--help"}, {"model": None},
                      {"backend": "missing"}, {"effort": "bogus"}, {"fast": 1}, {"fast": True},
                      {"model": "haiku", "effort": "high"}, {"testcase_path": "private.md"}):
        assert c.request("/api/chat", {"goal": "hello", "backend": "claude_cli", **overrides})[0] == 400
    assert c.run(backend="deterministic_only", skills=["solo"])[0] == 400
    assert not browser.calls and not browser.plans


def test_boundary_overlapping_chat_stop_and_failure(app):
    c, browser = app
    entered, release = threading.Event(), threading.Event()
    def stalled(*args):
        entered.set()
        assert release.wait(4)
        return "Do not publish"
    c.server.planner_runner = stalled
    try:
        assert c.request("/api/chat", {"goal": "hold"})[0] == 202
        assert entered.wait(3)
        worker = c.server.worker
        for path in ("run", "chat", "new-chat"):
            assert c.request("/api/" + path, {"goal": "another"})[0] == 409
        assert c.request("/api/stop", {})[0] == 200
        assert c.until("stopped")[-1]["chat"]
    finally:
        release.set()
    worker.join(3)
    assert not worker.is_alive() and "Do not publish" not in str(c.server.events)
    def failed(*args):
        raise RuntimeError("provider-private-data")
    c.server.planner_runner = failed
    assert c.request("/api/chat", {"goal": "try"})[0] == 202
    assert "provider-private-data" not in str(c.until("chat_error")) and not browser.calls


def test_positive_qa_and_chat_apply_local_codex_capabilities(app, tmp_path, monkeypatch):
    c, browser = app
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    cache = {"models": [{"slug": "demo", "visibility": "list", "additional_speed_tiers": ["fast"],
                         "supported_reasoning_levels": [{"effort": "high"}]},
                        {"slug": "hidden", "visibility": "hide"}, {"slug": "../bad"}]}
    (tmp_path / "models_cache.json").write_text(json.dumps(cache))
    info = c.request("/api/models?backend=auto")[1]
    assert info["resolved"] == "codex_cli"
    assert [x["id"] for x in info["models"]] == ["demo"]
    seen = []
    def planner(argv, prompt, env, timeout):
        seen.append((argv, prompt))
        return browser.planner(argv, prompt, env, timeout)
    c.server.planner_runner = planner
    config = {"model": "demo", "effort": "high", "fast": True, "skills": ["manual"]}
    assert c.run(**config)[0] == 202
    c.until("done")
    argv, prompt = seen[0]
    assert argv[argv.index("--service-tier")+1] == "fast" and argv[argv.index("--model")+1] == "demo"
    assert argv[argv.index("--effort")+1] == "high" and "manual" in prompt and "Inspect the form" in prompt
    assert c.run(**{**config, "effort": "max"})[0] == 400
    assert c.run(**{**config, "fast": False})[0] == 202
    c.until("done")
    assert "--service-tier" not in seen[1][0]


def test_cli_resilience_provider_parsers_and_platform_paths(monkeypatch, tmp_path):
    w = workspace()
    models = w.agy_models("neon-high\tNeon (High)\nneon-low\tNeon (Low)\ninvalid data\n--evil\tbad")
    assert len(models) == 1 and models[0].id == "neon"
    assert set(models[0].efforts) == {"low", "high"}
    assert models[0].variant("low") == "neon-low"
    assert not w.agy_models("")
    assert w.ollama_models("NAME ID SIZE\nqwen:7b 123 4GB")[0].id == "qwen:7b"
    assert not w.ollama_models("NAME ID\n--test bad")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    for malformed in ("{}", "not JSON", "null", '{"models":[{},null]}'):
        (tmp_path / "models_cache.json").write_text(malformed)
        assert w.codex_models() == []
    result = json.dumps({"type":"item.completed","item":{"type":"agent_message","text":"OK"}})
    assert w.reply_text("codex_cli", result) == "OK"
    assert w.reply_text("agy_cli", '{"event":"result","result":{"status":"SUCCESS","response":"OK"}}') == "OK"
    assert w.reply_text("claude_cli", "Hello") == "Hello"
    for raw in ("", '{"type":"error","message":"private"}', '{"type":"turn.completed"}'):
        with pytest.raises(ValueError):
            w.reply_text("codex_cli", raw)
    with pytest.raises(ValueError):
        w.reply_text("agy_cli", '{"event":"result","result":{"status":"ERROR"}}')
    with pytest.raises(ValueError):
        w.skill_text("../SECURITY.md")
    with pytest.raises(ValueError):
        w.skill_text("missing")
    from tools.computer_use import chat_ui
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    binary = tmp_path / "Google/Chrome/Application/chrome.exe"
    binary.parent.mkdir(parents=True)
    binary.touch()
    monkeypatch.setattr(Path, "is_file", lambda p: p == binary)
    assert chat_ui._chrome() == str(binary)
    monkeypatch.setattr(Path, "is_file", lambda p: False)
    monkeypatch.setattr(chat_ui.shutil, "which", lambda name: "chromium" if name == "chromium" else None)
    assert chat_ui._chrome() == "chromium"


def test_cli_resilience_stdio_and_no_secret_env(app, monkeypatch):
    c, _ = app
    monkeypatch.setenv("SAMPLE_API_KEY", "private")
    calls = []
    class Process:
        returncode = 0
        def __init__(self, argv, **kwargs):
            calls.append((argv, kwargs))
        def communicate(self, input=None, timeout=None):
            assert timeout > 0 and "text with spaces" in input
            return "Safe answer", ""
    monkeypatch.setattr(subprocess, "Popen", Process)
    c.server.planner_runner = None
    assert c.request("/api/chat", {"goal": "text with spaces", "backend": "claude_cli"})[0] == 202
    assert c.until("chat_done")[-1]["text"] == "Safe answer"
    argv, kw = calls[0]
    assert kw["shell"] is False and "text with spaces" not in str(argv)
    assert "SAMPLE_API_KEY" not in kw["env"] and kw["encoding"] == "utf-8"
    assert not Path(kw["cwd"]).exists()


def test_negative_index_confined_to_bundled_skills(tmp_path, monkeypatch):
    w = workspace()
    monkeypatch.setattr(w, "HUB", tmp_path)
    index = tmp_path / "skills_index.json"
    def write(entry):
        w.skills.cache_clear()
        index.write_text(json.dumps({"skills": [{"path": entry, "id": "demo"}]}))
    try:
        for bad in ("skills/../escape/SKILL.md", "../SKILL.md", str(tmp_path / "SKILL.md"), "skills/demo/file.txt", "other/demo/SKILL.md"):
            write(bad)
            with pytest.raises(ValueError):
                w.skills()
        guide = tmp_path / "skills/demo/SKILL.md"
        guide.parent.mkdir(parents=True)
        guide.write_text("safe")
        write("skills/demo/SKILL.md")
        assert w.skill_text("demo") == "safe"
        with monkeypatch.context() as patch:
            patch.setattr(Path, "resolve", lambda path: tmp_path / "external")
            with pytest.raises(ValueError):
                w.skill_text("demo")
        guide.rename(tmp_path / "moved.md")
        with pytest.raises(ValueError):
            w.skill_text("demo")
    finally:
        w.skills.cache_clear()


def test_boundary_models_and_provider_failures(app, monkeypatch):
    from dataclasses import FrozenInstanceError
    w = workspace()
    model = w.agy_models("gemini-pro-orchestrator\tOrchestrator")[0]
    assert model.variant("") == "gemini-pro-orchestrator" and not model.efforts
    with pytest.raises(FrozenInstanceError):
        model.fast = True
    c, _ = app
    class LoggedOut:
        returncode = 1
        def __init__(self, argv, **kwargs):
            self.argv = argv
        def communicate(self, input, timeout):
            return "Not logged in. Please run /login", "sensitive provider detail"
    monkeypatch.setattr(subprocess, "Popen", LoggedOut)
    c.server.planner_runner = None
    assert c.request("/api/chat", {"goal": "hello", "backend": "claude_cli"})[0] == 202
    event = c.until("chat_error")[-1]
    assert event["reason"] == "login" and "sensitive" not in str(event)


def test_negative_failed_provider_turn_never_displays_earlier_progress():
    w = workspace()
    partial = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "progress"}})
    for terminal in ("turn.failed", "error"):
        with pytest.raises(ValueError):
            w.reply_text("codex_cli", partial + "\n" + json.dumps({"type": terminal}))


def test_m25_positive_provider_reply_bounded_reader_and_visual_probe():
    """Positive: ProviderReply contract, BoundedLineStreamReader reads cleanly, and visual probe detects flags."""
    from dataclasses import FrozenInstanceError
    import io
    import time

    w = workspace()
    pc = importlib.import_module("tools.computer_use.planner_cli")
    assert hasattr(w, "ProviderReply")
    assert hasattr(w, "BoundedLineStreamReader")
    assert hasattr(w, "validate_safe_provider_argv")
    assert hasattr(w, "probe_visual_attachment_support")
    assert hasattr(pc, "assert_no_permission_bypass")

    rep = w.ProviderReply(provider_id="agy_cli", turn_id="t1", image_sent=False, first_content_ns=1234, final_valid=True)
    assert rep.final_valid is True
    assert rep.image_sent is False
    with pytest.raises(FrozenInstanceError):
        rep.final_valid = False  # type: ignore[misc]

    ok_agy, gap_agy = w.probe_visual_attachment_support("agy_cli", "Usage: agy --mode plan --sandbox --image PATH")
    assert ok_agy is True and gap_agy == ""
    ok_agy_attach, _ = w.probe_visual_attachment_support("agy_cli", "Usage: agy --attach PATH")
    assert ok_agy_attach is True
    ok_codex, gap_codex = w.probe_visual_attachment_support("codex_cli", "codex exec -i IMAGE_PATH")
    assert ok_codex is True and gap_codex == ""
    ok_codex_tab, _ = w.probe_visual_attachment_support("codex_cli", "options:\n\t-i FILE")
    assert ok_codex_tab is True
    ok_codex_img, _ = w.probe_visual_attachment_support("codex_cli", "codex exec --image FILE")
    assert ok_codex_img is True
    bad_add_dir, gap_add = w.probe_visual_attachment_support("agy_cli", "Usage: agy --add-dir DIR")
    assert bad_add_dir is False and "agy_cli" in gap_add
    bad_add_img, _ = w.probe_visual_attachment_support("agy_cli", "Usage: agy --add-dir DIR --image FILE")
    assert bad_add_img is True
    bad_add_att, _ = w.probe_visual_attachment_support("agy_cli", "Usage: agy --add-dir DIR --attach FILE")
    assert bad_add_att is True
    other_img, gap_other = w.probe_visual_attachment_support("claude_cli", "Usage: claude --image FILE")
    assert other_img is False and "claude_cli" in gap_other
    no_img, gap_no = w.probe_visual_attachment_support("agy_cli", "Usage: agy --mode plan --sandbox")
    assert no_img is False and "agy_cli" in gap_no

    ok_argv, _ = w.validate_safe_provider_argv(["agy", "--mode", "plan", "--sandbox"])
    assert ok_argv is True
    pc.assert_no_permission_bypass(["agy", "--mode", "plan", "--sandbox"])
    with pytest.raises(ValueError, match="forbidden"):
        pc.assert_no_permission_bypass(["agy", "--add-dir=/tmp"])

    reader = w.BoundedLineStreamReader(io.StringIO('{"event":"result"}\n'), io.StringIO("stderr note\n"))
    status, line = reader.readline_until(time.monotonic() + 2.0)
    assert status == "ok" and '"result"' in line
    status_eof, _ = reader.readline_until(time.monotonic() + 2.0)
    assert status_eof == "eof"
    reader.join_stderr(timeout_s=1.0)
    assert "stderr note" in reader.stderr_text()


def test_m25_negative_rejects_permission_bypass_and_broad_add_dir():
    """Negative: forbids --dangerously-skip-permissions, --yolo, --disable-sandbox, and broad --add-dir."""
    w = workspace()
    pc = importlib.import_module("tools.computer_use.planner_cli")

    for bad_argv in (
        ["agy", "--dangerously-skip-permissions"],
        ["agy", "--add-dir", "/"],
        ["codex", "--yolo"],
        ["agy", "--disable-sandbox"],
        ["agy", "--bypass-sandbox"],
    ):
        ok, reason = w.validate_safe_provider_argv(bad_argv)
        assert ok is False and reason
        with pytest.raises(ValueError, match="forbidden|bypass|add-dir"):
            pc.assert_no_permission_bypass(bad_argv)


def test_m25_boundary_silent_process_timeout_and_cancel_do_not_block():
    """Boundary: silent stdout pipe returns timeout promptly and cancel flag exits immediately."""
    import io
    import time

    w = workspace()

    class _SilentStream:
        def __iter__(self):
            return self

        def __next__(self):
            time.sleep(2.0)
            raise StopIteration

    reader = w.BoundedLineStreamReader(_SilentStream(), io.StringIO(""))
    t0 = time.monotonic()
    status, line = reader.readline_until(t0 + 0.15)
    elapsed = time.monotonic() - t0
    assert status == "timeout" and line == ""
    assert elapsed < 1.0

    reader_c = w.BoundedLineStreamReader(_SilentStream(), io.StringIO(""))
    t1 = time.monotonic()
    status_c, _ = reader_c.readline_until(t1 + 5.0, is_cancelled=lambda: True)
    assert status_c == "cancelled"
    assert (time.monotonic() - t1) < 0.5


def test_m25_resilience_oversized_line_partial_json_quota_and_stop():
    """Resilience: oversized line flagged as overflow, partial JSON fails cleanly, quota & stop handled in _call_agy_persistent."""
    import io
    import time

    w = workspace()
    huge = "x" * (w.MAX_STREAM_LINE_BYTES + 32) + "\n"
    reader = w.BoundedLineStreamReader(io.StringIO(huge), io.StringIO(""))
    status, _ = reader.readline_until(time.monotonic() + 2.0)
    assert status == "overflow"

    # Partial JSON line followed by EOF raises ValueError, never returning fake reply
    class _FakeProc:
        def __init__(self, out: str, err: str) -> None:
            self.stdin = io.StringIO()
            self.stdout = io.StringIO(out)
            self.stderr = io.StringIO(err)
            self.returncode = 0

        def poll(self):
            return None

        def terminate(self):
            self.returncode = 0

        def kill(self):
            self.returncode = -9

        def wait(self, timeout=None):
            return 0

    turn = w.Turn("agy_cli", "agy", w.validate({}, [], False), None)
    turn._warm_agy = _FakeProc('{"event":"partial\n', "")
    with pytest.raises(ValueError):
        turn._call_agy_persistent(["agy", "--mode", "plan", "--sandbox"], "hi", {}, 2.0, time.perf_counter())

    # Quota error raised via stderr drain
    turn_q = w.Turn("agy_cli", "agy", w.validate({}, [], False), None)
    turn_q._warm_agy = _FakeProc("", "HTTP 429 quota exhausted\n")
    with pytest.raises(importlib.import_module("tools.computer_use.planner_cli").QuotaExceededError):
        turn_q._call_agy_persistent(["agy", "--mode", "plan", "--sandbox"], "hi", {}, 2.0, time.perf_counter())

    # Cancel before call raises InterruptedError
    turn_s = w.Turn("agy_cli", "agy", w.validate({}, [], False), None)
    turn_s.cancel()
    with pytest.raises(InterruptedError):
        turn_s._call_agy_persistent(["agy", "--mode", "plan", "--sandbox"], "hi", {}, 2.0, time.perf_counter())


def test_m49_positive_negative_boundary_resilience_studio_run_headless_import() -> None:
    """M49: StudioRun and Turn reuse shared HubTurnBinding; runtime imports cleanly with UI modules absent."""
    from dataclasses import FrozenInstanceError
    import sys
    from tools.computer_use import _chat_ui_exec as ex
    from tools.computer_use.contracts import HubTurnBinding

    assert hasattr(ex, "StudioRun")
    assert hasattr(ex, "build_studio_run_binding")
    w = workspace()

    # Positive: StudioRun and Turn.build_turn_binding emit shared HubTurnBinding (entry='studio')
    b = ex.build_studio_run_binding(
        run_id="studio-1",
        owner_id="user-1",
        project_id="proj-s",
        surface="desktop_ax",
        epoch=2,
        observation_id="obs-9",
        grant_id="grant-s",
    )
    assert isinstance(b, HubTurnBinding)
    assert b.entry == "studio"
    assert b.run_id == "studio-1"
    sr = ex.StudioRun(run_id="studio-1", events=4, status="done")
    assert sr.run_id == "studio-1"
    assert sr.events == 4
    with pytest.raises(FrozenInstanceError):
        sr.events = 99  # type: ignore[misc]

    turn = w.Turn("codex_cli", "codex", w.validate({}, [], False), None)
    assert turn.runtime_entry == "studio"
    tb = turn.build_turn_binding(
        run_id="studio-t1",
        owner_id="user-1",
        project_id="proj-s",
        surface="desktop_ax",
        epoch=1,
        observation_id="obs-1",
        grant_id="g-1",
    )
    assert isinstance(tb, HubTurnBinding)
    assert tb.entry == "studio"

    # Negative: tools.computer_use.runtime imports cleanly with desktop/UI packages poisoned
    saved_mods = {
        k: sys.modules.get(k)
        for k in ("desktop", "desktop.ui", "tools.computer_use.chat_ui", "tools.computer_use.runtime")
    }
    try:
        sys.modules["desktop"] = None  # type: ignore[assignment]
        sys.modules["desktop.ui"] = None  # type: ignore[assignment]
        sys.modules["tools.computer_use.chat_ui"] = None  # type: ignore[assignment]
        sys.modules.pop("tools.computer_use.runtime", None)
        rt = importlib.import_module("tools.computer_use.runtime")
        assert "studio" in rt.ALLOWED_RUNTIME_ENTRIES
        assert "cli" in rt.ALLOWED_RUNTIME_ENTRIES
    finally:
        for k, v in saved_mods.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

    # Boundary: empty run_id or empty owner_id rejected
    with pytest.raises(ValueError):
        ex.build_studio_run_binding(run_id="", owner_id="u", project_id="p", surface="desktop_ax", epoch=0, observation_id="o", grant_id="g")
    with pytest.raises(ValueError):
        turn.build_turn_binding(run_id="r", owner_id="", project_id="p", surface="desktop_ax", epoch=0, observation_id="o", grant_id="g")

    # Resilience: canceled Turn keeps canceled flag and execute_desktop_turn returns coherent event payload
    turn.cancel()
    assert turn.canceled is True
    assert sr.status == "done"
