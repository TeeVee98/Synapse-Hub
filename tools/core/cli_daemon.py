#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/core/cli_daemon.py — Local Persistent CLI Daemon (Zero-Startup Fast-Path)
-------------------------------------------------------------------------------
Keeps a warm, loopback-only (127.0.0.1) Python process alive with a per-session
256-bit HMAC token so repeated CLI calls (`lint`, `verify`, `analyze`, `distill`,
`tokens`, `completion`, etc.) skip CPython startup and module import overhead.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import importlib
import io
import json
import logging
import os
import secrets
import shlex
import socket
import stat
import subprocess
import sys
import threading
import time
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _ensure_utf8_stream(stream: Any) -> None:
    if isinstance(stream, io.TextIOWrapper):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            return


_ensure_utf8_stream(sys.stdout)
_ensure_utf8_stream(sys.stderr)

logger = logging.getLogger("synapse.cli_daemon")

DAEMON_HOST: str = "127.0.0.1"
DAEMON_PROTOCOL_VERSION: int = 1
DEFAULT_IDLE_TIMEOUT_SEC: float = 1800.0
MAX_REQUEST_BYTES: int = 65536
CLIENT_TIMEOUT_SEC: float = 120.0

CI_ENV_MARKERS: Tuple[str, ...] = (
    "CI",
    "GITHUB_ACTIONS",
    "GITLAB_CI",
    "JENKINS_URL",
    "BUILDKITE",
    "CIRCLECI",
    "TF_BUILD",
    "PYTEST_CURRENT_TEST",
)

DAEMON_ALLOWED_COMMANDS: FrozenSet[str] = frozenset({
    "lint",
    "verify",
    "analyze",
    "distill",
    "tokens",
    "completion",
    "help",
    "version",
    "check-env",
    "doctor",
    "audit-invariants",
})

SAFE_ENV_KEYS: FrozenSet[str] = frozenset({
    "NO_COLOR",
    "FORCE_COLOR",
    "SYNAPSE_LANG",
    "SYNAPSE_OFFLINE",
    "SYNAPSE_NO_CACHE",
    "TERM",
})


def is_ci_environment(env: Optional[Dict[str, str]] = None) -> bool:
    """Returns True when running inside a CI/CD pipeline or automated test runner."""
    source = os.environ if env is None else env
    for key in CI_ENV_MARKERS:
        val = str(source.get(key, "")).strip().lower()
        if val and val not in ("0", "false", "no"):
            return True
    return False


def read_hub_version(repo_root: Optional[str] = None) -> str:
    """Reads current Synapse Hub semantic version from skills_manifest.json or package.json."""
    root = os.path.abspath(repo_root or _REPO_ROOT)
    for rel in ("skills_manifest.json", "package.json"):
        candidate = os.path.join(root, rel)
        try:
            with open(candidate, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and isinstance(data.get("version"), str) and data["version"].strip():
                return str(data["version"]).strip()
        except (OSError, json.JSONDecodeError):
            continue
    return "0.0.0"


def resolve_user_runtime_dir(
    platform_name: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
    home_dir: Optional[str] = None,
) -> str:
    """Returns the OS-native user-private runtime directory (Windows, macOS, Linux/BSD)."""
    plat = (platform_name or sys.platform).lower()
    source = os.environ if env is None else env
    home = home_dir or os.path.expanduser("~")
    if plat.startswith("win"):
        local_app_data = str(source.get("LOCALAPPDATA", "")).strip()
        if local_app_data:
            return os.path.join(local_app_data, "synapse-hub", "runtime")
        return os.path.join(home, ".synapse-hub", "runtime")
    if plat == "darwin":
        return os.path.join(home, "Library", "Application Support", "synapse-hub", "runtime")
    xdg_runtime = str(source.get("XDG_RUNTIME_DIR", "")).strip()
    if xdg_runtime:
        return os.path.join(xdg_runtime, "synapse-hub")
    xdg_cache = str(source.get("XDG_CACHE_HOME", "")).strip()
    if xdg_cache:
        return os.path.join(xdg_cache, "synapse-hub", "runtime")
    return os.path.join(home, ".cache", "synapse-hub", "runtime")


def _workspace_state_hash(repo_root: str, platform_name: Optional[str] = None) -> str:
    plat = (platform_name or sys.platform).lower()
    norm = os.path.abspath(repo_root).replace("\\", "/")
    if plat.startswith("win"):
        norm = norm.lower()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:12]


def load_daemon_policy(
    repo_root: Optional[str] = None,
    cwd: Optional[str] = None,
) -> Dict[str, Any]:
    """Reads optional corporate `daemon` policy from synapse.config.json (cwd overrides hub root)."""
    policy: Dict[str, Any] = {
        "enabled": True,
        "auto_start": True,
        "idle_timeout_sec": DEFAULT_IDLE_TIMEOUT_SEC,
    }
    candidates: List[str] = []
    if repo_root:
        candidates.append(os.path.join(os.path.abspath(repo_root), "synapse.config.json"))
    else:
        candidates.append(os.path.join(_REPO_ROOT, "synapse.config.json"))
    if cwd:
        cwd_cfg = os.path.join(os.path.abspath(cwd), "synapse.config.json")
        if cwd_cfg not in candidates:
            candidates.append(cwd_cfg)
    for cfg_path in candidates:
        try:
            with open(cfg_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        section = data.get("daemon") if isinstance(data, dict) else None
        if not isinstance(section, dict):
            continue
        if isinstance(section.get("enabled"), bool):
            policy["enabled"] = section["enabled"]
        if isinstance(section.get("auto_start"), bool):
            policy["auto_start"] = section["auto_start"]
        raw_idle = section.get("idle_timeout_sec")
        if isinstance(raw_idle, (int, float)) and raw_idle > 0:
            policy["idle_timeout_sec"] = float(raw_idle)
    return policy


def _is_forbidden_cwd(cwd: str) -> bool:
    """Rejects filesystem root (/, C:\\) and user $HOME as daemon execution cwd."""
    abs_cwd = os.path.abspath(cwd)
    if abs_cwd == os.path.dirname(abs_cwd):
        return True
    try:
        home = os.path.abspath(os.path.expanduser("~"))
        if os.path.normcase(abs_cwd) == os.path.normcase(home):
            return True
    except OSError:
        return False
    return False


def default_state_file(repo_root: Optional[str] = None) -> str:
    """Returns the OS-private user runtime daemon state path (overridable via SYNAPSE_DAEMON_STATE)."""
    env_override = os.environ.get("SYNAPSE_DAEMON_STATE", "").strip()
    if env_override:
        return os.path.abspath(env_override)
    root = os.path.abspath(repo_root or _REPO_ROOT)
    runtime_dir = resolve_user_runtime_dir()
    return os.path.join(runtime_dir, f"daemon-{_workspace_state_hash(root)}.json")


def _is_secure_state_path(state_file: str) -> bool:
    """Rejects symlinks and (on POSIX) files owned by another UID or readable by group/others."""
    try:
        st = os.lstat(state_file)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return False
    if os.name != "nt":
        getuid = getattr(os, "getuid", None)
        if callable(getuid) and st.st_uid != getuid():
            return False
        if (st.st_mode & 0o077) != 0:
            return False
    return True


def read_state_file(state_file: str) -> Optional[Dict[str, Any]]:
    """Reads and security-validates the persisted daemon connection metadata."""
    if not _is_secure_state_path(state_file):
        return None
    try:
        with open(state_file, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    host = data.get("host")
    port = data.get("port")
    token = data.get("token")
    if host != DAEMON_HOST or not isinstance(port, int) or port <= 0 or not isinstance(token, str) or not token:
        return None
    return data


def _write_state_file_atomic(state_file: str, state: Dict[str, Any]) -> None:
    abs_state = os.path.abspath(state_file)
    parent = os.path.dirname(abs_state)
    if os.path.islink(abs_state) or os.path.islink(parent):
        raise PermissionError(f"Refusing to write daemon state through symlink: {abs_state}")
    os.makedirs(parent, mode=0o700, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(parent, 0o700)
        except OSError as chmod_err:
            logger.debug("Skipping chmod 0700 on daemon runtime dir: %s", chmod_err)
    tmp_path = f"{abs_state}.{os.getpid()}.{secrets.token_hex(4)}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(tmp_path, flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(state, fh, indent=2)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError as rm_err:
            logger.debug("Cleanup of temp state file %s failed: %s", tmp_path, rm_err)
        raise
    os.replace(tmp_path, abs_state)


def _remove_state_if_owned(state_file: str, expected_token: Optional[str] = None) -> None:
    if expected_token is not None:
        current = read_state_file(state_file)
        if current is not None and current.get("token") != expected_token:
            return
    try:
        os.remove(state_file)
    except OSError:
        return


def send_daemon_request(
    state: Dict[str, Any],
    payload: Dict[str, Any],
    timeout: float = CLIENT_TIMEOUT_SEC,
) -> Dict[str, Any]:
    """Sends a single authenticated NDJSON request to the local daemon and parses its JSON reply."""
    req = dict(payload)
    req["token"] = state["token"]
    wire = (json.dumps(req, separators=(",", ":")) + "\n").encode("utf-8")
    with socket.create_connection((str(state["host"]), int(state["port"])), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(wire)
        chunks: List[bytes] = []
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
            if b"\n" in chunk:
                break
    raw = b"".join(chunks).split(b"\n", 1)[0].decode("utf-8", errors="replace").strip()
    if not raw:
        return {"ok": False, "error": "empty_response", "exit_code": 1}
    parsed = json.loads(raw)
    return parsed if isinstance(parsed, dict) else {"ok": False, "error": "invalid_response", "exit_code": 1}


def _read_request_frame(conn: socket.socket) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Reads one bounded NDJSON request line from an accepted loopback socket."""
    conn.settimeout(5.0)
    buf = bytearray()
    while len(buf) <= MAX_REQUEST_BYTES:
        chunk = conn.recv(4096)
        if not chunk:
            break
        nl_idx = chunk.find(b"\n")
        if nl_idx != -1:
            buf.extend(chunk[:nl_idx])
            break
        buf.extend(chunk)
    if len(buf) > MAX_REQUEST_BYTES:
        return None, "payload_too_large"
    try:
        parsed = json.loads(buf.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, "invalid_json"
    if not isinstance(parsed, dict):
        return None, "invalid_json"
    return parsed, None


def _run_cli_in_process(
    subcommand: str,
    args: List[str],
    cwd: str,
    env_overrides: Dict[str, str],
) -> Tuple[int, str, str]:
    """Executes an allowlisted Synapse Hub CLI subcommand in-process with isolated stdio, argv, cwd, and env."""
    hub_cli = importlib.import_module("tools.core.cli")

    orig_cwd = os.getcwd()
    orig_argv = list(sys.argv)
    orig_stdout = sys.stdout
    orig_stderr = sys.stderr
    saved_env: Dict[str, Optional[str]] = {}

    out_buf = io.StringIO()
    err_buf = io.StringIO()
    exit_code = 0

    try:
        for key in SAFE_ENV_KEYS:
            saved_env[key] = os.environ.get(key)
            if key in env_overrides and env_overrides[key] is not None:
                os.environ[key] = str(env_overrides[key])
        os.chdir(cwd)
        sys.argv = ["synapse-hub", subcommand, *args]
        sys.stdout = out_buf
        sys.stderr = err_buf
        try:
            hub_cli.main()
        except SystemExit as exc:
            if exc.code is None:
                exit_code = 0
            elif isinstance(exc.code, int):
                exit_code = exc.code
            else:
                exit_code = 1
    finally:
        sys.stdout = orig_stdout
        sys.stderr = orig_stderr
        sys.argv = orig_argv
        try:
            os.chdir(orig_cwd)
        except OSError as chdir_err:
            logger.debug("Failed to restore daemon cwd %s: %s", orig_cwd, chdir_err)
        for key, prev_val in saved_env.items():
            if prev_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev_val

    return exit_code, out_buf.getvalue(), err_buf.getvalue()


def _snapshot_repo_module_fingerprints(repo_root: str) -> Dict[str, Tuple[int, int]]:
    """Records (mtime_ns, size) for loaded Python modules residing under repo_root."""
    norm_root = os.path.normcase(os.path.realpath(repo_root))
    prefix = norm_root + os.sep
    fingerprints: Dict[str, Tuple[int, int]] = {}
    for mod in list(sys.modules.values()):
        mod_file = getattr(mod, "__file__", None)
        if not isinstance(mod_file, str) or not mod_file.endswith(".py"):
            continue
        real_path = os.path.realpath(mod_file)
        if not os.path.normcase(real_path).startswith(prefix):
            continue
        try:
            st = os.stat(real_path)
        except OSError:
            continue
        fingerprints[real_path] = (st.st_mtime_ns, st.st_size)
    return fingerprints


def _detect_stale_fingerprints(recorded: Dict[str, Tuple[int, int]]) -> bool:
    """Returns True if any recorded module file changed size/mtime or vanished."""
    for path, prev_fp in recorded.items():
        try:
            st = os.stat(path)
        except OSError:
            return True
        if (st.st_mtime_ns, st.st_size) != prev_fp:
            return True
    return False


class CliDaemonServer:
    """Loopback-only persistent Python CLI daemon with HMAC token authentication and idle shutdown."""

    def __init__(
        self,
        state_file: str,
        repo_root: str = _REPO_ROOT,
        idle_timeout: float = DEFAULT_IDLE_TIMEOUT_SEC,
        prewarm: bool = True,
    ) -> None:
        self.state_file = os.path.abspath(state_file)
        self.repo_root = os.path.abspath(repo_root)
        self.idle_timeout = max(0.1, float(idle_timeout))
        self.prewarm = bool(prewarm)
        self.token = secrets.token_hex(32)
        self.version: str = read_hub_version(self.repo_root)
        self.port: int = 0
        self.started_at: float = time.time()
        self._started_mono: float = time.monotonic()
        self._last_activity: float = self._started_mono
        self._stop_event = threading.Event()
        self._exec_lock = threading.Lock()
        self._sock: Optional[socket.socket] = None
        self._requests_served: int = 0
        self._total_exec_ms: float = 0.0
        self._module_fingerprints: Dict[str, Tuple[int, int]] = {}

    def bind_and_write_state(self) -> Dict[str, Any]:
        """Binds an ephemeral 127.0.0.1 TCP port and writes atomic connection metadata."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((DAEMON_HOST, 0))
        sock.listen(16)
        sock.settimeout(0.25)
        self._sock = sock
        self.port = int(sock.getsockname()[1])
        self.started_at = time.time()
        self._started_mono = time.monotonic()
        self._last_activity = self._started_mono

        state = {
            "pid": os.getpid(),
            "host": DAEMON_HOST,
            "port": self.port,
            "token": self.token,
            "version": self.version,
            "started_at": self.started_at,
            "idle_timeout": self.idle_timeout,
            "repo_root": self.repo_root,
            "protocol": DAEMON_PROTOCOL_VERSION,
        }
        _write_state_file_atomic(self.state_file, state)
        if self.prewarm:
            self._prewarm_modules()
        self._refresh_module_fingerprints()
        return state

    def _refresh_module_fingerprints(self) -> None:
        """Tracks newly loaded repo modules without overwriting existing baselines."""
        for path, fp in _snapshot_repo_module_fingerprints(self.repo_root).items():
            if path not in self._module_fingerprints:
                self._module_fingerprints[path] = fp

    def _has_stale_loaded_modules(self) -> bool:
        return _detect_stale_fingerprints(self._module_fingerprints)

    def _prewarm_modules(self) -> None:
        """Pre-imports core CLI and linter modules so the first client call executes hot."""
        for mod_name in ("tools.core.cli", "tools.lint.infer_linter"):
            try:
                importlib.import_module(mod_name)
            except ImportError as imp_err:
                logger.debug("Skipping prewarm for %s: %s", mod_name, imp_err)

    def request_stop(self) -> None:
        """Signals the server loop to terminate cleanly."""
        self._stop_event.set()

    def _build_status_payload(self) -> Dict[str, Any]:
        avg_ms = round(self._total_exec_ms / self._requests_served, 2) if self._requests_served else 0.0
        return {
            "ok": True,
            "running": True,
            "pid": os.getpid(),
            "host": DAEMON_HOST,
            "port": self.port,
            "version": self.version,
            "uptime_sec": round(max(0.0, time.monotonic() - self._started_mono), 2),
            "idle_timeout": self.idle_timeout,
            "requests_served": self._requests_served,
            "avg_exec_ms": avg_ms,
        }

    def _handle_exec(self, req: Dict[str, Any]) -> Dict[str, Any]:
        subcommand = str(req.get("subcommand", "")).strip()
        if subcommand not in DAEMON_ALLOWED_COMMANDS:
            return {"ok": False, "error": "command_not_allowed", "exit_code": 2}
        raw_args = req.get("args", [])
        if not isinstance(raw_args, list) or not all(isinstance(a, str) and "\x00" not in a for a in raw_args):
            return {"ok": False, "error": "invalid_args", "exit_code": 2}
        cwd = str(req.get("cwd") or self.repo_root)
        if not os.path.isdir(cwd) or _is_forbidden_cwd(cwd):
            return {"ok": False, "error": "invalid_cwd", "exit_code": 2}
        raw_env = req.get("env", {})
        env_overrides = {
            str(k): str(v) for k, v in raw_env.items() if isinstance(k, str) and k in SAFE_ENV_KEYS
        } if isinstance(raw_env, dict) else {}

        if self._has_stale_loaded_modules():
            self._stop_event.set()
            return {"ok": False, "error": "stale_modules", "exit_code": 0}

        t0 = time.perf_counter()
        with self._exec_lock:
            exit_code, stdout_text, stderr_text = _run_cli_in_process(subcommand, raw_args, cwd, env_overrides)
            self._refresh_module_fingerprints()
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self._requests_served += 1
        self._total_exec_ms += elapsed_ms
        return {
            "ok": True,
            "exit_code": exit_code,
            "stdout": stdout_text,
            "stderr": stderr_text,
            "elapsed_ms": elapsed_ms,
        }

    def _dispatch_request(self, req: Dict[str, Any]) -> Dict[str, Any]:
        provided_token = str(req.get("token", ""))
        if not hmac.compare_digest(provided_token, self.token):
            return {"ok": False, "error": "unauthorized", "exit_code": 1}

        action = str(req.get("action", "")).strip()
        if action == "status":
            return self._build_status_payload()
        if action == "stop":
            self._stop_event.set()
            return {"ok": True, "status": "stopping", "pid": os.getpid()}
        if action == "exec":
            return self._handle_exec(req)
        return {"ok": False, "error": "unknown_action", "exit_code": 2}

    def _handle_connection(self, conn: socket.socket) -> None:
        try:
            peer = conn.getpeername()
            if not peer or peer[0] != DAEMON_HOST:
                return
            req, err = _read_request_frame(conn)
            if err or req is None:
                reply: Dict[str, Any] = {"ok": False, "error": err or "invalid_json", "exit_code": 2}
            else:
                self._last_activity = time.monotonic()
                reply = self._dispatch_request(req)
                self._last_activity = time.monotonic()
            wire = (json.dumps(reply, separators=(",", ":")) + "\n").encode("utf-8")
            conn.sendall(wire)
        except OSError:
            return
        finally:
            try:
                conn.close()
            except OSError as close_err:
                logger.debug("Ignoring client socket close error: %s", close_err)

    def serve_forever(self) -> None:
        """Accepts loopback connections until stopped or idle_timeout expires."""
        if self._sock is None:
            self.bind_and_write_state()
        assert self._sock is not None
        try:
            while not self._stop_event.is_set():
                if time.monotonic() - self._last_activity >= self.idle_timeout:
                    break
                try:
                    conn, _ = self._sock.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                self._handle_connection(conn)
        finally:
            try:
                self._sock.close()
            except OSError as close_err:
                logger.debug("Ignoring server socket close error: %s", close_err)
            self._sock = None
            _remove_state_if_owned(self.state_file, expected_token=self.token)


def daemon_status(state_file: Optional[str] = None) -> Dict[str, Any]:
    """Probes live daemon health and cleans up stale unreachable state files."""
    target = os.path.abspath(state_file or default_state_file())
    state = read_state_file(target)
    if state is None:
        return {"ok": True, "running": False, "status": "stopped", "state_file": target}
    try:
        reply = send_daemon_request(state, {"action": "status"}, timeout=2.0)
        if reply.get("ok") and reply.get("running"):
            reply["state_file"] = target
            reply["status"] = "running"
            return reply
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as probe_err:
        logger.debug("Daemon status probe failed for %s: %s", target, probe_err)
    _remove_state_if_owned(target, expected_token=str(state.get("token", "")))
    return {"ok": True, "running": False, "status": "stopped", "state_file": target, "stale_cleaned": True}


def daemon_stop(state_file: Optional[str] = None) -> Dict[str, Any]:
    """Stops the running local daemon cleanly (idempotent if already stopped)."""
    target = os.path.abspath(state_file or default_state_file())
    state = read_state_file(target)
    if state is None:
        return {"ok": True, "status": "already_stopped", "state_file": target}
    try:
        send_daemon_request(state, {"action": "stop"}, timeout=3.0)
    except (OSError, json.JSONDecodeError, KeyError, ValueError):
        _remove_state_if_owned(target, expected_token=str(state.get("token", "")))
        return {"ok": True, "status": "already_stopped", "state_file": target}
    waiter = threading.Event()
    deadline = time.monotonic() + 3.0
    while os.path.exists(target) and time.monotonic() < deadline:
        waiter.wait(0.05)
    _remove_state_if_owned(target, expected_token=str(state.get("token", "")))
    return {"ok": True, "status": "stopped", "state_file": target}


_NO_WINDOW_GUARD_INSTALLED: bool = False


def _install_windows_no_window_guard() -> None:
    """Ensures every child subprocess (git, ruff, python) spawned by the Windows daemon runs with CREATE_NO_WINDOW."""
    global _NO_WINDOW_GUARD_INSTALLED
    if os.name != "nt" or _NO_WINDOW_GUARD_INSTALLED:
        return
    no_window_flag = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if not no_window_flag:
        return
    orig_popen = subprocess.Popen

    class _NoWindowPopen(orig_popen):  # type: ignore[valid-type, misc]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            flags = int(kwargs.get("creationflags", 0) or 0)
            kwargs["creationflags"] = flags | no_window_flag
            super().__init__(*args, **kwargs)

    subprocess.Popen = _NoWindowPopen  # type: ignore[misc]
    _NO_WINDOW_GUARD_INSTALLED = True


def daemon_start(
    state_file: Optional[str] = None,
    idle_timeout: float = DEFAULT_IDLE_TIMEOUT_SEC,
    foreground: bool = False,
    no_wait: bool = False,
) -> Dict[str, Any]:
    """Starts the local CLI daemon in foreground or detached background mode."""
    policy = load_daemon_policy(repo_root=_REPO_ROOT, cwd=os.getcwd())
    if not policy["enabled"]:
        return {"ok": False, "running": False, "status": "disabled_by_policy"}
    target = os.path.abspath(state_file or default_state_file())
    current = daemon_status(target)
    if current.get("running"):
        current["status"] = "already_running"
        return current

    if foreground:
        _install_windows_no_window_guard()
        server = CliDaemonServer(state_file=target, repo_root=_REPO_ROOT, idle_timeout=idle_timeout, prewarm=True)
        state = server.bind_and_write_state()
        server.serve_forever()
        return {"ok": True, "status": "stopped", "pid": state["pid"], "state_file": target}

    cmd = [
        sys.executable,
        os.path.abspath(__file__),
        "start",
        "--foreground",
        "--idle-timeout",
        str(idle_timeout),
        "--state-file",
        target,
    ]
    spawn_kwargs: Dict[str, Any] = {
        "cwd": _REPO_ROOT,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        # Use CREATE_NO_WINDOW (not DETACHED_PROCESS) so Windows does not pop up or allocate
        # a conhost.exe window for the daemon or any child subprocess it spawns.
        creation_flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        spawn_kwargs["creationflags"] = creation_flags
    else:
        spawn_kwargs["start_new_session"] = True

    subprocess.Popen(cmd, **spawn_kwargs)

    if no_wait:
        return {"ok": True, "running": False, "status": "starting", "state_file": target}

    waiter = threading.Event()
    deadline = time.monotonic() + 6.0
    while time.monotonic() < deadline:
        st = daemon_status(target)
        if st.get("running"):
            st["status"] = "started"
            return st
        waiter.wait(0.05)

    return {"ok": False, "running": False, "status": "start_timeout", "state_file": target}


def daemon_restart(
    state_file: Optional[str] = None,
    idle_timeout: float = DEFAULT_IDLE_TIMEOUT_SEC,
) -> Dict[str, Any]:
    """Stops any running daemon and starts a fresh instance with current Hub code."""
    daemon_stop(state_file=state_file)
    res = daemon_start(state_file=state_file, idle_timeout=idle_timeout, foreground=False)
    if res.get("ok"):
        res["status"] = "restarted"
    return res


def refresh_daemon_if_local(
    state_file: Optional[str] = None,
    idle_timeout: float = DEFAULT_IDLE_TIMEOUT_SEC,
    env: Optional[Dict[str, str]] = None,
    cwd: Optional[str] = None,
) -> Dict[str, Any]:
    """Auto-restarts/warms the local CLI daemon after setup or update on non-CI local machines."""
    source = os.environ if env is None else env
    if str(source.get("SYNAPSE_NO_DAEMON", "")).strip() == "1":
        return {"ok": True, "status": "skipped_disabled"}
    policy = load_daemon_policy(repo_root=_REPO_ROOT, cwd=cwd or os.getcwd())
    if not policy["enabled"] or not policy["auto_start"]:
        return {"ok": True, "status": "skipped_by_policy"}
    auto_flag = str(source.get("SYNAPSE_DAEMON_AUTO_START", "")).strip()
    if auto_flag == "0":
        return {"ok": True, "status": "skipped_disabled"}
    if auto_flag != "1" and is_ci_environment(dict(source)):
        return {"ok": True, "status": "skipped_ci"}
    effective_idle = idle_timeout if idle_timeout != DEFAULT_IDLE_TIMEOUT_SEC else float(policy["idle_timeout_sec"])
    try:
        return daemon_restart(state_file=state_file, idle_timeout=effective_idle)
    except OSError as err:
        logger.debug("Post-setup/update daemon refresh skipped: %s", err)
        return {"ok": False, "status": "refresh_failed", "error": str(err)}


def daemon_batch(
    commands: List[str],
    cwd: Optional[str] = None,
    continue_on_error: bool = False,
) -> Dict[str, Any]:
    """Runs multiple allowlisted CLI commands in one warm Python process (zero background process, CI-safe)."""
    exec_cwd = os.path.abspath(cwd or os.getcwd())
    if not os.path.isdir(exec_cwd) or _is_forbidden_cwd(exec_cwd):
        return {"ok": False, "exit_code": 2, "error": "invalid_cwd", "results": [], "total_elapsed_ms": 0.0}
    if not commands:
        return {"ok": False, "exit_code": 2, "error": "no_commands", "results": [], "total_elapsed_ms": 0.0}

    results: List[Dict[str, Any]] = []
    overall_rc = 0
    t_total = time.perf_counter()

    for raw_cmd in commands:
        try:
            tokens = shlex.split(raw_cmd)
        except ValueError as err:
            results.append({"command": raw_cmd, "exit_code": 2, "error": f"parse_error: {err}", "elapsed_ms": 0.0})
            overall_rc = 2
            if not continue_on_error:
                break
            continue
        if not tokens:
            continue
        subcmd, sub_args = tokens[0], tokens[1:]
        if subcmd not in DAEMON_ALLOWED_COMMANDS:
            results.append({"command": raw_cmd, "exit_code": 2, "error": "command_not_allowed", "elapsed_ms": 0.0})
            overall_rc = 2
            if not continue_on_error:
                break
            continue
        if any("\x00" in a for a in sub_args):
            results.append({"command": raw_cmd, "exit_code": 2, "error": "invalid_args", "elapsed_ms": 0.0})
            overall_rc = 2
            if not continue_on_error:
                break
            continue

        t0 = time.perf_counter()
        rc, out_text, err_text = _run_cli_in_process(subcmd, sub_args, exec_cwd, {})
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        results.append({
            "command": raw_cmd,
            "subcommand": subcmd,
            "exit_code": rc,
            "elapsed_ms": elapsed_ms,
            "stdout": out_text,
            "stderr": err_text,
        })
        if rc != 0:
            if overall_rc == 0:
                overall_rc = rc
            if not continue_on_error:
                break

    total_ms = round((time.perf_counter() - t_total) * 1000.0, 2)
    return {
        "ok": overall_rc == 0,
        "exit_code": overall_rc,
        "status": "batch_passed" if overall_rc == 0 else "batch_failed",
        "commands_executed": len(results),
        "total_elapsed_ms": total_ms,
        "results": results,
    }


def _print_result(res: Dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(res, indent=2))
        return
    status = res.get("status", "unknown")
    if status in ("started", "restarted", "already_running", "running"):
        print(
            f"Synapse Hub CLI Daemon: {status} "
            f"(v{res.get('version', 'unknown')}, pid={res.get('pid')}, host={res.get('host')}:{res.get('port')}, "
            f"requests={res.get('requests_served', 0)}, avg={res.get('avg_exec_ms', 0.0)}ms)"
        )
    elif status in ("stopped", "already_stopped"):
        print(f"Synapse Hub CLI Daemon: {status}")
    else:
        print(f"Synapse Hub CLI Daemon: {status}", file=sys.stderr)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="synapse-hub daemon",
        description="Manage the local persistent Synapse Hub CLI daemon for low-latency command execution.",
    )
    parser.add_argument(
        "action",
        choices=("start", "stop", "status", "restart", "batch"),
        help="Daemon lifecycle action: start, stop, status, restart, or batch (CI in-process runner)",
    )
    parser.add_argument(
        "batch_commands",
        nargs="*",
        help="Commands to execute in-process when action is 'batch' (e.g. 'lint tests/' 'tokens --json')",
    )
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="In batch mode, continue executing remaining commands even if one fails",
    )
    parser.add_argument(
        "--idle-timeout",
        type=float,
        default=DEFAULT_IDLE_TIMEOUT_SEC,
        help="Auto-shutdown idle timeout in seconds (default: 1800)",
    )
    parser.add_argument(
        "--foreground",
        action="store_true",
        help="Run daemon in foreground instead of detaching",
    )
    parser.add_argument(
        "--no-wait",
        action="store_true",
        help="Return immediately after spawning the background daemon without waiting for readiness",
    )
    parser.add_argument(
        "--state-file",
        default=None,
        help="Override daemon state file path (default: .synapse/runtime/daemon.json)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output daemon status as structured JSON",
    )
    args = parser.parse_args(argv)

    if args.action == "start":
        res = daemon_start(
            state_file=args.state_file,
            idle_timeout=args.idle_timeout,
            foreground=args.foreground,
            no_wait=args.no_wait,
        )
        if not args.foreground:
            _print_result(res, args.json)
        return 0 if res.get("ok") else 1
    if args.action == "restart":
        res = daemon_restart(state_file=args.state_file, idle_timeout=args.idle_timeout)
        _print_result(res, args.json)
        return 0 if res.get("ok") else 1
    if args.action == "stop":
        res = daemon_stop(state_file=args.state_file)
        _print_result(res, args.json)
        return 0 if res.get("ok") else 1
    if args.action == "batch":
        batch_res = daemon_batch(args.batch_commands, continue_on_error=args.continue_on_error)
        if args.json:
            print(json.dumps(batch_res, indent=2))
        else:
            for item in batch_res.get("results", []):
                if item.get("stdout"):
                    sys.stdout.write(str(item["stdout"]))
                if item.get("stderr"):
                    sys.stderr.write(str(item["stderr"]))
                if item.get("error"):
                    print(f"Error ({item['command']}): {item['error']}", file=sys.stderr)
            print(
                f"Synapse Hub CLI Batch: {batch_res['status']} "
                f"({batch_res['commands_executed']} cmd(s) in {batch_res['total_elapsed_ms']}ms)"
            )
        return int(batch_res.get("exit_code", 1))
    res = daemon_status(state_file=args.state_file)
    _print_result(res, args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
