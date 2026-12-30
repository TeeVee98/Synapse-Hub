# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Purple-phase mutation-hardening tests for tools/computer_use/session_daemon.py."""

from __future__ import annotations

from pathlib import Path
import subprocess

from tools.computer_use import session_daemon


def test_restrict_file_owner_only_windows_flags_and_fallback(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Verify Windows icacls calls enforce /reset, owner-only ACE, timeout, and CREATE_NO_WINDOW fallback."""
    target = tmp_path / "f.json"
    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> None:
        calls.append((cmd, kwargs))

    monkeypatch.setattr(session_daemon.os, "name", "nt")
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    monkeypatch.setattr(session_daemon.subprocess, "run", fake_run)

    expected_flag = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    session_daemon._restrict_file_owner_only(target)
    assert len(calls) == 2
    assert "/reset" in calls[0][0]
    assert "/inheritance:r" in calls[1][0]
    assert "*S-1-3-4:F" in calls[1][0]
    for _cmd, kw in calls:
        assert kw["check"] is True
        assert kw["capture_output"] is True
        assert kw["timeout"] == 10
        assert kw["creationflags"] == expected_flag

    calls.clear()
    monkeypatch.delattr(session_daemon.subprocess, "CREATE_NO_WINDOW", raising=False)
    session_daemon._restrict_file_owner_only(target)
    assert len(calls) == 2
    for _cmd, kw in calls:
        assert kw["check"] is True
        assert kw["capture_output"] is True
        assert kw["timeout"] == 10
        assert kw["creationflags"] == 0


def test_restrict_file_owner_only_posix_fchmod_and_chmod_branches(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Verify POSIX branch chooses fchmod(fd, 0o600) only when fd is provided and fchmod is callable."""
    target = tmp_path / "posix_secret.json"
    fchmod_calls: list[tuple[int, int]] = []
    chmod_calls: list[tuple[Path, int]] = []

    def fake_fchmod(fd: int, mode: int) -> None:
        fchmod_calls.append((fd, mode))

    def fake_chmod(path: Path, mode: int) -> None:
        chmod_calls.append((path, mode))

    monkeypatch.setattr(session_daemon.os, "name", "posix")
    monkeypatch.setattr(session_daemon.os, "fchmod", fake_fchmod, raising=False)
    monkeypatch.setattr(session_daemon.os, "chmod", fake_chmod)

    # Case 1: fd provided and fchmod callable -> fchmod only
    session_daemon._restrict_file_owner_only(target, fd=7)
    assert fchmod_calls == [(7, 0o600)]
    assert chmod_calls == []

    # Case 2: fd=None and fchmod callable -> chmod only
    fchmod_calls.clear()
    chmod_calls.clear()
    session_daemon._restrict_file_owner_only(target, fd=None)
    assert fchmod_calls == []
    assert chmod_calls == [(target, 0o600)]

    # Case 3: fd provided and fchmod not callable -> chmod fallback
    fchmod_calls.clear()
    chmod_calls.clear()
    monkeypatch.setattr(session_daemon.os, "fchmod", None, raising=False)
    session_daemon._restrict_file_owner_only(target, fd=7)
    assert fchmod_calls == []
    assert chmod_calls == [(target, 0o600)]


def test_validate_storage_state_path_exact_error_messages() -> None:
    """Verify whitespace, NUL-byte, and empty storage_state paths fail with exact diagnostic error."""
    assert session_daemon._validate_storage_state_path("   ") == (None, "Invalid storage_state path")
    assert session_daemon._validate_storage_state_path("bad\x00file.json") == (None, "Invalid storage_state path")
    assert session_daemon._validate_storage_state_path("") == (None, "Invalid storage_state path")
