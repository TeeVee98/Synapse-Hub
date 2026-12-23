#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Pure-stdlib loopback HTTP warm browser session daemon for instant Host-Agent chat control."""

from __future__ import annotations

import argparse
import asyncio
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Callable, Dict, List, Optional, Tuple

from tools.computer_use.contracts import CuMode
from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver
from tools.computer_use.evidence_collector import CuEvidenceCollector
from tools.computer_use.policy_guard import evaluate_cu_policy
from tools.computer_use.testcase_executor import build_bug_comment_preview

DEFAULT_STATE_FILE = Path(".synapse/runtime/computer_use/warm_session.json")
DEFAULT_EVIDENCE_DIR = Path(".synapse/runtime/computer_use/warm_session")
TOKEN_HEADER = "X-Synapse-Session-Token"
MAX_BATCH_STEPS = 8
_LOGGER = logging.getLogger(__name__)

DriverFactory = Callable[[Optional[Path], bool, Path], VisiblePlaywrightDriver]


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


def _default_driver_factory(
    profile_dir: Optional[Path],
    headless: bool,
    screenshot_dir: Path,
) -> VisiblePlaywrightDriver:
    return VisiblePlaywrightDriver(
        profile_dir=profile_dir,
        headless=headless,
        screenshot_dir=screenshot_dir,
    )


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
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


def _write_state_file(state_file: Path, payload: Dict[str, object]) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(state_file)
    os.chmod(state_file, 0o600)


def _remove_state_file(state_file: Path) -> None:
    try:
        state_file.unlink(missing_ok=True)
    except OSError as exc:
        _LOGGER.debug("Failed to unlink state file %s: %s", state_file, exc)


def _verify_jsonl_chain(stream_file: Path) -> bool:
    if not stream_file.is_file():
        return False
    prev_hash: Optional[str] = None
    for line in stream_file.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if not isinstance(entry, dict):
            return False
        if prev_hash is not None and entry.get("prev_hash") != prev_hash:
            return False
        cur_hash = entry.get("event_hash")
        if not isinstance(cur_hash, str) or len(cur_hash) != 64:
            return False
        prev_hash = cur_hash
    return prev_hash is not None


class WarmBrowserSessionState:
    """Thread-safe controller owning one persistent VisiblePlaywrightDriver."""

    def __init__(
        self,
        *,
        state_file: Path,
        token: str,
        driver_factory: Optional[DriverFactory] = None,
        idle_timeout_s: float = 600.0,
    ) -> None:
        self.state_file = state_file.resolve()
        self.token = token
        self._driver_factory: DriverFactory = driver_factory or _default_driver_factory
        self.idle_timeout_s = max(5.0, idle_timeout_s)
        self.started_at = time.monotonic()
        self.last_activity = self.started_at
        self._lock = threading.Lock()
        self.driver: Optional[VisiblePlaywrightDriver] = None
        self.collector: Optional[CuEvidenceCollector] = None
        self.evidence_dir: Optional[Path] = None
        self.current_url: str = ""
        self.step_seq: int = 0
        self.closing = False

    def touch(self) -> None:
        self.last_activity = time.monotonic()

    def status(self) -> Dict[str, object]:
        with self._lock:
            return {
                "ok": True,
                "running": self.driver is not None,
                "pid": os.getpid(),
                "url": self.current_url,
                "evidence_dir": str(self.evidence_dir) if self.evidence_dir else None,
                "uptime_s": round(time.monotonic() - self.started_at, 3),
                "step_seq": self.step_seq,
            }

    def open_browser(self, body: Dict[str, object]) -> Dict[str, object]:
        url = str(body.get("url", "")).strip()
        if not url:
            return {"ok": False, "error": "url is required"}
        headless = bool(body.get("headless", False))
        raw_profile = body.get("profile_dir")
        profile_path = (
            Path(str(raw_profile)).resolve()
            if isinstance(raw_profile, str) and raw_profile.strip()
            else None
        )
        ev_dir = Path(str(body.get("evidence_dir", DEFAULT_EVIDENCE_DIR))).resolve()
        shots_dir = ev_dir / "shots"

        with self._lock:
            self.touch()
            if self.driver is None:
                drv = self._driver_factory(profile_path, headless, shots_dir)
                launch_res = asyncio.run(drv.launch(start_url=url))
                if not launch_res.get("ok"):
                    return {"ok": False, "error": launch_res}
                self.driver = drv
                self.evidence_dir = ev_dir
                self.collector = CuEvidenceCollector(output_dir=ev_dir, session_id="cu-session")
                self.current_url = str(launch_res.get("url", url))
                self.step_seq = 0
                return {
                    "ok": True,
                    "reused": False,
                    "launch": launch_res,
                    "evidence_dir": str(ev_dir),
                }
            goto_res = asyncio.run(
                self.driver.dispatch("goto", url, mode="drive", capture_screenshot=False)
            )
            self.current_url = url
            return {
                "ok": goto_res.ok,
                "reused": True,
                "evidence_dir": str(self.evidence_dir or ev_dir),
            }

    def observe(self, body: Dict[str, object]) -> Dict[str, object]:
        raw_max = body.get("max_nodes", 120)
        max_nodes = int(raw_max) if isinstance(raw_max, (int, float)) else 120
        with self._lock:
            self.touch()
            if self.driver is None:
                return {"ok": False, "error": "No warm browser open. Call open first."}
            obs = asyncio.run(self.driver.observe_masked("Google Chrome", max_nodes=max_nodes))
            if isinstance(obs.get("url"), str):
                self.current_url = str(obs["url"])
            return obs

    def act(self, body: Dict[str, object]) -> Dict[str, object]:
        raw_steps = body.get("steps", [])
        if not isinstance(raw_steps, list) or len(raw_steps) > MAX_BATCH_STEPS:
            return {"ok": False, "error": f"steps must be a list of at most {MAX_BATCH_STEPS} items"}
        mode = _as_mode(body.get("mode", "drive"))
        confirm_external = bool(body.get("confirm_external", False))
        shot_every = bool(body.get("screenshot_every_step", False))

        with self._lock:
            self.touch()
            if self.driver is None or self.collector is None:
                return {"ok": False, "error": "No warm browser open. Call open first."}

            results: List[Dict[str, object]] = []
            passed = 0
            failed = 0
            batch_len = len(raw_steps)
            for idx, raw_step in enumerate(raw_steps):
                if not isinstance(raw_step, dict):
                    return {"ok": False, "error": "Each step must be an object"}
                action = str(raw_step.get("action", "")).strip()
                target = str(raw_step.get("target", "")).strip()
                value = str(raw_step.get("value", ""))
                req_confirm = bool(raw_step.get("requires_confirmation", False))
                policy = evaluate_cu_policy(
                    action,
                    value or target,
                    target,
                    mode=mode,
                    app_name="Google Chrome",
                    allowed_apps=(),
                    deny_apps=("1Password", "Keychain Access", "Terminal"),
                    capabilities=self.driver.capabilities(),
                    target_env=self.current_url,
                )
                if not policy.allowed:
                    failed += 1
                    results.append(
                        {
                            "action": action,
                            "target": target,
                            "ok": False,
                            "error_code": policy.error_code,
                            "reason": policy.reason,
                        }
                    )
                    return {
                        "ok": False,
                        "status": "stopped",
                        "passed_steps": passed,
                        "failed_steps": failed,
                        "steps": results,
                        "evidence_chain_valid": _verify_jsonl_chain(self.collector.stream_file),
                    }
                if (policy.requires_confirmation or req_confirm) and not confirm_external:
                    draft = build_bug_comment_preview(
                        issue_ref=target,
                        target_url=self.current_url,
                        failed_steps=(value or f"{action} on {target}",),
                        evidence_dir=str(self.collector.output_dir),
                    )
                    return {
                        "ok": False,
                        "status": "needs_human",
                        "bug_draft": draft,
                        "passed_steps": passed,
                        "failed_steps": failed,
                        "steps": results,
                        "evidence_chain_valid": _verify_jsonl_chain(self.collector.stream_file),
                    }

                want_shot = shot_every or idx == batch_len - 1 or action.lower().startswith("assert_")
                receipt = asyncio.run(
                    self.driver.dispatch(
                        action,
                        target,
                        mode=policy.effective_mode,
                        value=value,
                        capture_screenshot=want_shot,
                    )
                )
                self.step_seq += 1
                self.collector.record_action(
                    action_id=f"sess-{self.step_seq}",
                    action=action,
                    selector=target,
                    value=value,
                    mode=policy.effective_mode,
                    surface="playwright",
                    ok=receipt.ok,
                    latency_ms=receipt.latency_ms,
                    error_code=receipt.error_code,
                )
                if receipt.ok:
                    passed += 1
                else:
                    failed += 1
                results.append(
                    {
                        "action": action,
                        "target": target,
                        "ok": receipt.ok,
                        "latency_ms": round(receipt.latency_ms, 2),
                        "error_code": receipt.error_code,
                    }
                )

            shots_dir = self.collector.output_dir / "shots"
            shots = sorted(str(p) for p in shots_dir.glob("*.png")) if shots_dir.is_dir() else []
            return {
                "ok": failed == 0,
                "status": "done" if failed == 0 else "step_failed",
                "passed_steps": passed,
                "failed_steps": failed,
                "steps": results,
                "evidence_chain_valid": _verify_jsonl_chain(self.collector.stream_file),
                "screenshots": shots,
            }

    def close_browser(self) -> Dict[str, object]:
        with self._lock:
            self.closing = True
            drv = self.driver
            self.driver = None
            self.collector = None
            self.current_url = ""
            if drv is not None:
                try:
                    asyncio.run(drv.close())
                except (OSError, ValueError, RuntimeError) as exc:
                    _LOGGER.debug("Warm browser close failed: %s", exc)
            _remove_state_file(self.state_file)
            return {"ok": True, "closed": True}


class SessionLoopbackServer(ThreadingHTTPServer):
    """Loopback ThreadingHTTPServer carrying WarmBrowserSessionState."""

    allow_reuse_address = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        state: WarmBrowserSessionState,
    ) -> None:
        self.state = state
        super().__init__(server_address, _SessionRequestHandler)


class _SessionRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        _LOGGER.debug(format, *args)

    def _send_json(self, status_code: int, payload: Dict[str, object]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authorized(self) -> bool:
        srv = self.server
        if not isinstance(srv, SessionLoopbackServer):
            return False
        provided = self.headers.get(TOKEN_HEADER, "")
        return bool(provided) and hmac.compare_digest(provided, srv.state.token)

    def _read_body_dict(self) -> Dict[str, object]:
        raw_len = self.headers.get("Content-Length", "0")
        length = int(raw_len) if raw_len.isdigit() else 0
        if length <= 0:
            return {}
        data = json.loads(self.rfile.read(length).decode("utf-8"))
        return dict(data) if isinstance(data, dict) else {}

    def do_GET(self) -> None:
        if not self._authorized():
            self._send_json(403, {"ok": False, "error": "Unauthorized"})
            return
        srv = self.server
        assert isinstance(srv, SessionLoopbackServer)
        if self.path == "/status":
            self._send_json(200, srv.state.status())
            return
        self._send_json(404, {"ok": False, "error": "Not found"})

    def do_POST(self) -> None:
        if not self._authorized():
            self._send_json(403, {"ok": False, "error": "Unauthorized"})
            return
        srv = self.server
        assert isinstance(srv, SessionLoopbackServer)
        try:
            body = self._read_body_dict()
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": f"Invalid JSON: {exc}"})
            return

        if self.path == "/open":
            res = srv.state.open_browser(body)
            self._send_json(200 if res.get("ok") else 400, res)
            return
        if self.path == "/observe":
            res = srv.state.observe(body)
            self._send_json(200 if res.get("ok") else 400, res)
            return
        if self.path == "/act":
            res = srv.state.act(body)
            self._send_json(200, res)
            return
        if self.path == "/close":
            res = srv.state.close_browser()
            self._send_json(200, res)
            threading.Thread(target=srv.shutdown, daemon=True).start()
            return
        self._send_json(404, {"ok": False, "error": "Not found"})


def create_daemon_server(
    *,
    state_file: Path = DEFAULT_STATE_FILE,
    driver_factory: Optional[DriverFactory] = None,
    idle_timeout_s: float = 600.0,
) -> Tuple[SessionLoopbackServer, Dict[str, object]]:
    """Create loopback HTTP daemon bound to 127.0.0.1:0 and write 0600 state file."""
    token = secrets.token_hex(32)
    resolved_state = state_file.resolve()
    state = WarmBrowserSessionState(
        state_file=resolved_state,
        token=token,
        driver_factory=driver_factory,
        idle_timeout_s=idle_timeout_s,
    )
    server = SessionLoopbackServer(("127.0.0.1", 0), state)
    port = int(server.server_address[1])
    info: Dict[str, object] = {
        "host": "127.0.0.1",
        "port": port,
        "pid": os.getpid(),
        "token": token,
        "started_at": time.time(),
    }
    _write_state_file(resolved_state, info)
    return server, info


def session_request(
    method: str,
    endpoint: str,
    body: Optional[Dict[str, object]] = None,
    *,
    state_file: Path = DEFAULT_STATE_FILE,
    timeout_s: float = 20.0,
) -> Dict[str, object]:
    """Send an authenticated loopback request to the warm browser session daemon."""
    resolved = state_file.resolve()
    info = _read_state_file(resolved)
    if info is None:
        return {"ok": False, "error": "No active warm browser session"}
    raw_pid = info.get("pid")
    if isinstance(raw_pid, int) and not _pid_alive(raw_pid):
        _remove_state_file(resolved)
        return {"ok": False, "error": "Stale warm browser session cleaned up"}
    host = str(info.get("host", "127.0.0.1"))
    if host not in ("127.0.0.1", "::1", "localhost"):
        return {"ok": False, "error": "Refusing non-loopback session host"}
    port = info.get("port")
    token = str(info.get("token", ""))
    url = f"http://{host}:{port}{endpoint}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {TOKEN_HEADER: token}
    if data is not None:
        headers["Content-Type"] = "application/json"

    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _NoRedirectHandler(),
    )
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=timeout_s) as resp:  # nosec B310
            parsed = json.loads(resp.read().decode("utf-8"))
            return dict(parsed) if isinstance(parsed, dict) else {"ok": False, "error": "Bad JSON reply"}
    except urllib.error.HTTPError as exc:
        try:
            err_data = json.loads(exc.read().decode("utf-8"))
            if isinstance(err_data, dict):
                return dict(err_data)
        except ValueError:
            pass
        return {"ok": False, "http_status": exc.code, "error": str(exc.reason)}
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def start_daemon_background(
    *,
    state_file: Path = DEFAULT_STATE_FILE,
    idle_timeout_s: float = 600.0,
    ready_timeout_s: float = 5.0,
) -> Dict[str, object]:
    """Ensure a warm loopback session daemon is running in the background (shell=False)."""
    resolved = state_file.resolve()
    existing = _read_state_file(resolved)
    if existing is not None:
        raw_pid = existing.get("pid")
        if isinstance(raw_pid, int) and _pid_alive(raw_pid):
            st = session_request("GET", "/status", state_file=resolved, timeout_s=1.0)
            if st.get("ok"):
                return st
        _remove_state_file(resolved)

    repo_root = str(Path(__file__).resolve().parents[2])
    subprocess.Popen(  # nosec B603
        [
            sys.executable,
            "-m",
            "tools.computer_use.session_daemon",
            "--state-file",
            str(resolved),
            "--idle-timeout",
            str(idle_timeout_s),
        ],
        cwd=repo_root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        shell=False,
    )
    deadline = time.monotonic() + max(0.5, ready_timeout_s)
    while time.monotonic() < deadline:
        st = session_request("GET", "/status", state_file=resolved, timeout_s=0.5)
        if st.get("ok"):
            return st
        time.sleep(0.05)  # noqa: S101 - bounded readiness poll waiting for daemon socket
    return {"ok": False, "error": "Timed out waiting for warm browser session daemon"}


def session_open(
    url: str,
    *,
    headless: bool = False,
    profile_dir: Optional[str] = None,
    evidence_dir: str = str(DEFAULT_EVIDENCE_DIR),
    state_file: Path = DEFAULT_STATE_FILE,
) -> Dict[str, object]:
    """Start daemon if needed and open/reuse a warm visible Chrome window."""
    started = start_daemon_background(state_file=state_file)
    if not started.get("ok"):
        return started
    body: Dict[str, object] = {
        "url": url,
        "headless": headless,
        "evidence_dir": evidence_dir,
    }
    if profile_dir:
        body["profile_dir"] = profile_dir
    return session_request("POST", "/open", body, state_file=state_file, timeout_s=30.0)


def session_observe(
    *,
    max_nodes: int = 120,
    state_file: Path = DEFAULT_STATE_FILE,
) -> Dict[str, object]:
    """Observe live @eN elements and errors from the active warm browser."""
    return session_request(
        "POST",
        "/observe",
        {"max_nodes": max_nodes},
        state_file=state_file,
        timeout_s=15.0,
    )


def session_act(
    steps: List[Dict[str, object]],
    *,
    mode: CuMode = "drive",
    confirm_external: bool = False,
    screenshot_every_step: bool = False,
    state_file: Path = DEFAULT_STATE_FILE,
) -> Dict[str, object]:
    """Execute a batched action/assert request on the active warm browser."""
    return session_request(
        "POST",
        "/act",
        {
            "steps": steps,
            "mode": mode,
            "confirm_external": confirm_external,
            "screenshot_every_step": screenshot_every_step,
        },
        state_file=state_file,
        timeout_s=45.0,
    )


def session_status(*, state_file: Path = DEFAULT_STATE_FILE) -> Dict[str, object]:
    """Inspect active warm browser daemon status."""
    return session_request("GET", "/status", state_file=state_file, timeout_s=2.0)


def session_close(*, state_file: Path = DEFAULT_STATE_FILE) -> Dict[str, object]:
    """Close warm browser and shut down the loopback daemon."""
    res = session_request("POST", "/close", {}, state_file=state_file, timeout_s=10.0)
    _remove_state_file(state_file.resolve())
    return res


def _serve_forever(state_file: Path, idle_timeout_s: float) -> int:
    server, _info = create_daemon_server(state_file=state_file, idle_timeout_s=idle_timeout_s)

    def _stop_handler(_signum: int, _frame: object) -> None:
        server.state.close_browser()
        threading.Thread(target=server.shutdown, daemon=True).start()

    for sig_name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            signal.signal(sig, _stop_handler)

    def _idle_watchdog() -> None:
        while not server.state.closing:
            if (time.monotonic() - server.state.last_activity) >= idle_timeout_s:
                server.state.close_browser()
                threading.Thread(target=server.shutdown, daemon=True).start()
                return
            time.sleep(1.0)  # noqa: S101 - background daemon idle timer

    threading.Thread(target=_idle_watchdog, daemon=True).start()
    try:
        server.serve_forever()
    finally:
        server.state.close_browser()
        server.server_close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Synapse warm loopback browser session daemon")
    parser.add_argument("--state-file", default=str(DEFAULT_STATE_FILE))
    parser.add_argument("--idle-timeout", type=float, default=600.0)
    args = parser.parse_args()
    return _serve_forever(Path(args.state_file), float(args.idle_timeout))


if __name__ == "__main__":
    raise SystemExit(main())
