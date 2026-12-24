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
