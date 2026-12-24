# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Offline discovery never starts a CLI or opens an authentication file."""
from pathlib import Path

from tools.computer_use import planner_cli as cli
from tools.computer_use.chat_ui import ChatState


def env(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(cli, "discover_local_cli_adapters", lambda **kwargs: {})
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    for key in ("LOCALAPPDATA", "APPDATA", "ProgramFiles", "USERPROFILE"):
        monkeypatch.setenv(key, str(tmp_path))


def stub(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    path.chmod(0o700)
    return str(path)


def test_positive_shared_provider_discovery_without_path(monkeypatch, tmp_path):
    env(monkeypatch, tmp_path)
    path = stub(tmp_path / ".gemini/bin/agy.exe")
    codex = stub(tmp_path / "OpenAI/Codex/bin/build123/codex.exe")
    found = cli.discover_subscription_cli_backends(platform="win32")
    assert found["agy_cli"] == path and found["codex_cli"] == codex


def test_negative_desktop_helper_and_backup_are_not_cli(monkeypatch, tmp_path):
    env(monkeypatch, tmp_path)
    for name in ("Programs/antigravity/Antigravity.exe", ".gemini/bin/agy.exe.old", "agy.exe"):
        stub(tmp_path / name)
    assert cli.discover_subscription_cli_backends(platform="win32")["agy_cli"] is None


def test_boundary_path_precedes_versioned_folder(monkeypatch, tmp_path):
    env(monkeypatch, tmp_path)
    stub(tmp_path / ".gemini/bin/agy.exe")
    expected = stub(tmp_path / "trusted/agy.exe")
    monkeypatch.setattr(cli.shutil, "which", lambda name: expected if name == "agy" else None)
    assert cli.discover_subscription_cli_backends(platform="win32")["agy_cli"] == expected


def test_integration_catalog_refresh_uses_same_cli_as_models(monkeypatch, tmp_path):
    import sys
    env(monkeypatch, tmp_path)
    state = ChatState(tmp_path / "chat", None, None)
    path = stub(tmp_path / (".gemini/bin/agy.exe" if sys.platform == "win32" else ".gemini/bin/agy"))
    assert any(s["installed"] and s["id"] == "agy_cli" for s in state.backend_status(force=True))
    assert state._discover_backends()["agy_cli"] == path
    state.close_workspace()


def test_m3_probe_provider_health_auth_quota_and_cache(monkeypatch):
    """Exercise every branch of probe_provider_health, quota tracking, and auth detection."""
    from types import SimpleNamespace
    # Exact capability matrix assertions (vision, streaming, persistent_session)
    assert cli._provider_capabilities("agy_cli") == (True, True, True)
    assert cli._provider_capabilities("codex_cli") == (True, True, True)
    assert cli._provider_capabilities("claude_cli") == (True, False, False)
    assert cli._provider_capabilities("gemini_cli") == (True, False, False)
    assert cli._provider_capabilities("ollama_local") == (False, True, False)
    assert cli._provider_capabilities("unknown") == (False, False, False)

    cli._HEALTH_CACHE.clear()
    cli._QUOTA_STATE.clear()

    # host_mcp and missing binary
    h_missing = cli.probe_provider_health("codex_cli", None, force=True)
    assert not h_missing.installed and not h_missing.available and h_missing.detail == "not_installed"
    h_host = cli.probe_provider_health("host_mcp", "host-agent-mcp", force=True)
    assert h_host.installed and not h_host.available and h_host.detail == "host_bridge"

    # Auth & quota error detectors
    assert cli.is_auth_error("Not logged in - run login") is True
    assert cli.is_auth_error("HTTP 401 unauthorized") is True
    assert cli.is_auth_error("normal output") is False
    assert cli.is_quota_error("resource_exhausted") is True
    assert cli.is_quota_error("429 too many requests") is True
    assert cli.is_quota_error("clean output") is False
    q = cli.QuotaExceededError("agy_cli", "limit reached")
    assert q.provider == "agy_cli" and q.detail == "limit reached" and str(q) == "limit reached"
    assert cli.QuotaExceededError("agy_cli").provider == "agy_cli"

    # codex_cli signed_in + cache hit
    calls = []
    def fake_run(argv, **kw):
        calls.append(argv)
        if "login" in argv:
            return SimpleNamespace(returncode=0, stdout="Logged in using ChatGPT", stderr="")
        if "models" in argv:
            return SimpleNamespace(returncode=0, stdout="gemini-4\tGemini 4\n", stderr="")
        if "list" in argv:
            return SimpleNamespace(returncode=0, stdout="NAME ID\n", stderr="")
        return SimpleNamespace(returncode=0, stdout="1.0.0\n", stderr="")

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    h_codex = cli.probe_provider_health("codex_cli", "/bin/codex", force=True)
    assert h_codex.authenticated == "signed_in" and h_codex.available is True and h_codex.supports_streaming is True
    assert cli.probe_provider_health("codex_cli", "/bin/codex") == h_codex
    assert len(calls) == 1

    # agy_cli ready + quota exhaustion invalidates cache
    h_agy = cli.probe_provider_health("agy_cli", "/bin/agy", force=True)
    assert h_agy.authenticated == "signed_in" and h_agy.available is True and h_agy.detail == "models_ready"
    cli.record_provider_quota_status("agy_cli", "quota_exhausted")
    h_agy2 = cli.probe_provider_health("agy_cli", "/bin/agy", force=False)
    assert h_agy2.quota_status == "quota_exhausted" and h_agy2.available is False

    # ollama_local, claude_cli, gemini_cli
    assert cli.probe_provider_health("ollama_local", "/bin/ollama", force=True).detail == "local_daemon_ready"
    assert cli.probe_provider_health("claude_cli", "/bin/claude", force=True).detail == "1.0.0"
    assert cli.probe_provider_health("gemini_cli", "/bin/gemini", force=True).detail == "1.0.0"
    assert cli.build_cli_argv("gemini_cli", binary_path="/bin/gemini") == ["/bin/gemini", "--output-format", "text"]

    # login_required & ollama daemon down & OSError probe failure
    monkeypatch.setattr(cli.subprocess, "run", lambda argv, **kw: SimpleNamespace(returncode=1, stdout="Not logged in", stderr=""))
    assert cli.probe_provider_health("codex_cli", "/bin/codex", force=True).authenticated == "login_required"
    assert cli.probe_provider_health("ollama_local", "/bin/ollama", force=True).available is False
    monkeypatch.setattr(cli.subprocess, "run", lambda argv, **kw: SimpleNamespace(returncode=1, stdout="quota exhausted", stderr=""))
    assert cli.probe_provider_health("agy_cli", "/bin/agy", force=True).detail == "quota_exhausted"
    def boom(*a, **kw):
        raise OSError("missing")
    monkeypatch.setattr(cli.subprocess, "run", boom)
    assert cli.probe_provider_health("codex_cli", "/bin/codex", force=True).detail == "probe_OSError"

    # Exact capability matrix assertions (vision, streaming, persistent_session)
    assert cli._provider_capabilities("agy_cli") == (True, True, True)
    assert cli._provider_capabilities("codex_cli") == (True, True, True)
    assert cli._provider_capabilities("claude_cli") == (True, False, False)
    assert cli._provider_capabilities("gemini_cli") == (True, False, False)
    assert cli._provider_capabilities("ollama_local") == (False, True, False)
    assert cli._provider_capabilities("unknown") == (False, False, False)

    cli._HEALTH_CACHE.clear()
    cli._QUOTA_STATE.clear()
