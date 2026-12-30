# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Low-level state, ACL, PID, storage_state validation, and daemon-spawn helpers."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from tools.computer_use.contracts import CuMode

_LOGGER = logging.getLogger(__name__)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        raise ValueError(f"HTTP redirect rejected for loopback session safety (code={code})")


def _as_mode(raw: object) -> CuMode:
    if raw == "read-only":
        return "read-only"
    if raw == "dry-run":
        return "dry-run"
    if raw == "background":
        return "background"
    return "drive"


def _windows_pid_alive(pid: int, kernel: Any, *, last_error: Callable[[], int]) -> bool:
    """Check a process handle without signaling it. Access denied is inconclusive."""
    from ctypes import wintypes

    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return last_error() == 5
    try:
        return kernel.WaitForSingleObject(handle, 0) == 258  # WAIT_TIMEOUT
    finally:
        kernel.CloseHandle(handle)


def _pid_alive(pid: int) -> bool:
    if type(pid) is not int or not 0 < pid <= 0x7FFFFFFF:
        return False
    if sys.platform == "win32":
        import ctypes
        return _windows_pid_alive(
            pid,
            ctypes.WinDLL("kernel32", use_last_error=True),
            last_error=ctypes.get_last_error,
        )
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _read_state_file(state_file: Path) -> Optional[Dict[str, object]]:
    if not state_file.is_file():
        return None
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        return dict(data) if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _restrict_file_owner_only(
    path: Path,
    fd: Optional[int] = None,
    *,
    is_windows: Optional[bool] = None,
    run_fn: Callable[..., Any] = subprocess.run,
    fchmod_fn: Optional[Callable[[int, int], None]] = None,
    chmod_fn: Callable[[Path, int], None] = os.chmod,
) -> None:
    """Restrict a credential or session file to owner-only access without flashing a console."""
    win = (os.name == "nt") if is_windows is None else is_windows
    if win:
        # Use os.path.join (pure str) so tests can exercise Windows ACL flags on POSIX runners.
        acl = os.path.join(os.environ["SystemRoot"], "System32", "icacls.exe")
        cflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        # Strip pre-existing explicit ACEs before applying owner-only DACL (prior to writing credentials).
        run_fn([acl, str(path), "/reset"], check=True, capture_output=True, timeout=10, creationflags=cflags)
        run_fn(
            [acl, str(path), "/inheritance:r", "/grant:r", "*S-1-3-4:F"],
            check=True,
            capture_output=True,
            timeout=10,
            creationflags=cflags,
        )
        return
    fchmod = getattr(os, "fchmod", None) if fchmod_fn is None else fchmod_fn
    if fd is not None and callable(fchmod):
        fchmod(fd, 0o600)
    else:
        chmod_fn(path, 0o600)


def _write_state_file(state_file: Path, payload: Dict[str, object]) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=state_file.parent, prefix=".session-")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            _restrict_file_owner_only(tmp, fd=stream.fileno())
            json.dump(payload, stream, indent=2)
        tmp.replace(state_file)
    finally:
        tmp.unlink(missing_ok=True)


def _validate_storage_state_path(raw: object) -> Tuple[Optional[Path], Optional[str]]:
    """Validate an optional Playwright storage_state JSON path without logging its contents."""
    if raw is None:
        return None, None
    if not isinstance(raw, str):
        return None, "Invalid storage_state path"
    cleaned = raw.strip()
    if not cleaned or "\x00" in raw:
        return None, "Invalid storage_state path"
    path = Path(cleaned).expanduser().resolve()
    if not path.is_file():
        return None, "storage_state file not found"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "Invalid storage_state JSON"
    if not isinstance(data, dict):
        return None, "storage_state JSON must be an object"
    if "cookies" in data and not isinstance(data["cookies"], list):
        return None, "storage_state cookies must be a list"
    if "origins" in data and not isinstance(data["origins"], list):
        return None, "storage_state origins must be a list"
    return path, None


def _remove_state_file(state_file: Path) -> None:
    try:
        state_file.unlink(missing_ok=True)
    except OSError as exc:
        _LOGGER.debug("Failed to unlink state file %s: %s", state_file, exc)


def _verify_jsonl_chain(stream_file: Path) -> bool:
    from tools.orchestration.qa_event_stream import QaEventStream

    try:
        result = QaEventStream(repo_root=str(stream_file.parent)).verify_stream(str(stream_file.resolve()))
        return result.get("verified") is True
    except (AttributeError, TypeError, OSError, ValueError):
        return False


def _safe_input(text: str) -> bool:
    return not re.search(
        r"(?i)(?:https?://[^/\s]*@|(?:authorization|cookie|password|secret|token|api[-_]?key)[\s\x22']*[:=]|bearer\s+)",
        text,
    )


def _windows_daemon_creationflags(*, allow_breakaway: bool = True) -> int:
    """Return Windows creation flags detaching the daemon from the parent shell and Job Object."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
    )
    if allow_breakaway:
        flags |= getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)
    return flags


def _daemon_popen_kwargs(*, platform: Optional[str] = None, allow_breakaway: bool = True) -> Dict[str, Any]:
    """Build cross-platform subprocess.Popen kwargs for a detached background daemon."""
    plat = sys.platform if platform is None else platform
    kwargs: Dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
        "shell": False,
    }
    if plat == "win32":
        kwargs["creationflags"] = _windows_daemon_creationflags(allow_breakaway=allow_breakaway)
    else:
        kwargs["start_new_session"] = True
    return kwargs


def _spawn_daemon_process(
    cmd: List[str],
    *,
    cwd: str,
    platform: Optional[str] = None,
    popen_fn: Callable[..., Any] = subprocess.Popen,
) -> Any:
    """Spawn the daemon detached; retry without CREATE_BREAKAWAY_FROM_JOB if the Job denies it."""
    plat = sys.platform if platform is None else platform
    if plat == "win32":
        try:
            return popen_fn(cmd, cwd=cwd, **_daemon_popen_kwargs(platform=plat, allow_breakaway=True))  # nosec B603
        except OSError as exc:
            if isinstance(exc, PermissionError) or getattr(exc, "winerror", None) == 5:
                return popen_fn(cmd, cwd=cwd, **_daemon_popen_kwargs(platform=plat, allow_breakaway=False))  # nosec B603
            raise
    return popen_fn(cmd, cwd=cwd, **_daemon_popen_kwargs(platform=plat, allow_breakaway=False))  # nosec B603
