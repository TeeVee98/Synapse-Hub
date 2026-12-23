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
