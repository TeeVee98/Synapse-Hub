# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Real headless Chrome CDP end-to-end probe suite for M37 Quality Command Center."""
from __future__ import annotations

import base64
from dataclasses import FrozenInstanceError, dataclass
import json
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import urllib.request

import pytest

from tools.dashboard.serve_dashboard import (
    create_quality_dashboard_server,
    issue_dashboard_token,
)
from tools.orchestration.qa_service import SharedEvidenceService, canonical_digest, sign_event

SVC_KEY = bytes.fromhex("11" * 32)
SESS_SECRET = bytes.fromhex("66" * 32)
ALICE_KEY = bytes.fromhex("22" * 32)
BOB_KEY = bytes.fromhex("33" * 32)
CAROL_KEY = bytes.fromhex("44" * 32)


@dataclass(frozen=True)
class DashboardProbe:
    """Receipt summarizing real-browser team dashboard verification."""

    accounts: int
    pages: int
    accessible: bool


def _find_chrome() -> str:
    env_bin = os.environ.get("CHROME_PATH")
    if env_bin and Path(env_bin).is_file():
        return env_bin
    for candidate in (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        shutil.which("chromium") or "",
        shutil.which("chromium-browser") or "",
        shutil.which("google-chrome") or "",
        shutil.which("chrome") or "",
        shutil.which("msedge") or "",
    ):
        if candidate and Path(candidate).is_file():
            return candidate
    raise FileNotFoundError("Real headless Chrome/Chromium binary not found; cannot satisfy M37 browser probe")


class _CdpClient:
    """Minimal stdlib RFC 6455 WebSocket client for headless Chrome CDP."""

    def __init__(self, ws_url: str, timeout: float = 15.0) -> None:
        parsed = urllib.parse.urlparse(ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\n"
            f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self._sock.sendall(req.encode("ascii"))
        self._buf = b""
        while b"\r\n\r\n" not in self._buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise RuntimeError("WebSocket handshake closed unexpectedly")
            self._buf += chunk
        header, self._buf = self._buf.split(b"\r\n\r\n", 1)
        if b"101 " not in header.splitlines()[0]:
            raise RuntimeError(f"WebSocket upgrade rejected: {header!r}")
        self._next_id = 0
        self.events: list[dict] = []

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            return

    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise RuntimeError("WebSocket EOF while reading frame")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _send_text(self, text: str) -> None:
        payload = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        size = len(payload)
        if size < 126:
            header.append(0x80 | size)
        elif size < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", size))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", size))
        header.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def _recv_message(self) -> dict:
        fragments: list[bytes] = []
        while True:
            b0, b1 = self._read_exact(2)
            fin = bool(b0 & 0x80)
            opcode = b0 & 0x0F
            length = b1 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            data = self._read_exact(length)
            if opcode == 0x8:
                raise RuntimeError("WebSocket closed by browser")
            if opcode == 0x9:
                # Reply pong masked
                self._sock.sendall(bytes([0x8A, 0x80, 0, 0, 0, 0]))
                continue
            if opcode in (0x1, 0x0):
                fragments.append(data)
                if fin:
                    return json.loads(b"".join(fragments).decode("utf-8"))

    def call(self, method: str, params: dict | None = None) -> dict:
        self._next_id += 1
        req_id = self._next_id
        self._send_text(json.dumps({"id": req_id, "method": method, "params": params or {}}))
        while True:
            msg = self._recv_message()
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} error: {msg['error']}")
                return msg.get("result", {})
            self.events.append(msg)

    def wait_for_event(self, event_name: str, start_idx: int = 0) -> dict:
        for ev in self.events[start_idx:]:
            if ev.get("method") == event_name:
                return ev
        while True:
            msg = self._recv_message()
            if "method" in msg:
                self.events.append(msg)
                if msg["method"] == event_name:
                    return msg

    def eval_js(self, expr: str):
        res = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True})
        return res.get("result", {}).get("value")


def _launch_chrome(chrome_bin: str, user_data: Path) -> tuple[subprocess.Popen, str]:
    args = [
        chrome_bin,
        "--headless=new",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-gpu",
        "--disable-extensions",
        "--remote-debugging-port=0",
        f"--user-data-dir={user_data}",
    ]
    if sys.platform.startswith("linux"):
        args.append("--no-sandbox")
    args.append("about:blank")
    proc = subprocess.Popen(
        args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    debug_port = ""
    for _ in range(120):
        line = proc.stderr.readline() if proc.stderr else ""
        m = re.search(r"ws://127\.0\.0\.1:(\d+)/", line)
        if m:
            debug_port = m.group(1)
            break
    if not debug_port:
        proc.terminate()
        raise RuntimeError("Headless Chrome did not expose a CDP debugging port")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{debug_port}/json/list", timeout=10) as resp:
        targets = json.loads(resp.read().decode("utf-8"))
    page_ws = next(t["webSocketDebuggerUrl"] for t in targets if t.get("type") == "page")
    return proc, page_ws


def _append(svc: SharedEvidenceService, project: str, event_id: str, producer: str, key_id: str, key: bytes, payload: dict, recorded_utc: str) -> None:
    dig = canonical_digest(payload)
    sig = sign_event(key, project, event_id, "run_summary", 2, producer, key_id, dig)
    svc.append(project, event_id, "run_summary", 2, producer, key_id, payload, sig, recorded_utc=recorded_utc)


def _seed_browser_service(tmp_path: Path) -> SharedEvidenceService:
    svc = SharedEvidenceService(tmp_path / "svc", service_key=SVC_KEY)
    svc.register_principal("alpha", "alice", "writer", "ak1", ALICE_KEY)
    svc.register_principal("alpha", "carol", "reader", "ck1", CAROL_KEY)
    svc.register_principal("beta", "bob", "writer", "bk1", BOB_KEY)
    _append(
        svc, "alpha", "ev-a-0", "alice", "ak1", ALICE_KEY,
        {
            "run_id": "run-000",
            "build": "<script>window.__xss=1</script>b-0",
            "branch": "main",
            "engine": "pytest",
            "recorded_utc": "2026-12-20T08:00:00Z",
            "cases": [
                {"case_id": "c-0-1", "name": '<img src=x onerror="window.__xss=2">', "status": "failed", "duration_ms": 120, "issue_key": "QA-99"},
                {"case_id": "c-0-2", "name": "test_ok", "status": "passed", "duration_ms": 80},
            ],
        },
        "2026-12-20T08:00:00Z",
    )
    _append(
        svc, "alpha", "ev-a-1", "alice", "ak1", ALICE_KEY,
        {
            "run_id": "run-001",
            "build": "b-1",
            "branch": "main",
            "engine": "playwright",
            "recorded_utc": "2026-12-20T09:00:00Z",
            "cases": [
                {"case_id": "c-1-1", "name": "test_pw_ok", "status": "passed", "duration_ms": 200},
            ],
        },
        "2026-12-20T09:00:00Z",
    )
    _append(
        svc, "beta", "ev-b-0", "bob", "bk1", BOB_KEY,
        {
            "run_id": "beta-run-0",
            "build": "bb-0",
            "branch": "main",
            "engine": "pytest",
            "recorded_utc": "2026-12-20T09:00:00Z",
            "cases": [{"case_id": "beta-c1", "name": "test_secret", "status": "failed", "duration_ms": 40}],
        },
        "2026-12-20T09:00:00Z",
    )
    return svc


def _navigate_and_status(cdp: _CdpClient, url: str) -> int:
    start = len(cdp.events)
    cdp.call("Page.navigate", {"url": url})
    cdp.wait_for_event("Page.loadEventFired", start)
    for ev in cdp.events[start:]:
        if ev.get("method") == "Network.responseReceived":
            resp = ev["params"].get("response", {})
            if ev["params"].get("type") == "Document":
                return int(resp.get("status", 0))
    return 0


def _shutdown_chrome(cdp: _CdpClient | None, proc: subprocess.Popen | None) -> None:
    if cdp is not None:
        try:
            cdp.call("Browser.close")
        except (OSError, RuntimeError) as exc:
            sys.stderr.write(f"Browser.close failed during teardown: {exc}\n")
        finally:
            cdp.close()
    if proc is not None:
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        if proc.stderr is not None:
            proc.stderr.close()


def test_real_browser_command_center_probe(tmp_path: Path) -> None:
    chrome_bin = _find_chrome()
    svc = _seed_browser_service(tmp_path)
    server, _app = create_quality_dashboard_server(svc, session_secret=SESS_SECRET, max_staleness_s=60)
    port = server.server_address[1]
    srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
    srv_thread.start()
    proc = None
    cdp = None
    pages_visited: list[str] = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile_dir:
        try:
            proc, page_ws = _launch_chrome(chrome_bin, Path(profile_dir))
            cdp = _CdpClient(page_ws)
            cdp.call("Page.enable")
            cdp.call("Network.enable")
            cdp.call("Runtime.enable")

            alice_tok = issue_dashboard_token(SESS_SECRET, "alpha", "alice", "ak1", ALICE_KEY)
            carol_tok = issue_dashboard_token(SESS_SECRET, "alpha", "carol", "ck1", CAROL_KEY)
            bob_tok = issue_dashboard_token(SESS_SECRET, "beta", "bob", "bk1", BOB_KEY)

            # 1. Alice overview: reconciliation, stale banner & XSS safety
            ov_url = f"http://127.0.0.1:{port}/projects/alpha/overview?token={alice_tok}"
            assert _navigate_and_status(cdp, ov_url) == 200
            pages_visited.append("overview")
            assert cdp.eval_js("window.__xss === undefined") is True
            assert cdp.eval_js("document.querySelector('[data-stale=\"true\"]') !== null") is True
            body_text = cdp.eval_js("document.body.textContent") or ""
            assert "<script>window.__xss=1</script>b-0" in body_text
            assert "beta-run-0" not in body_text
            assert "QA-99" in body_text
            total_val = cdp.eval_js("document.querySelector('.card .val').textContent")
            assert total_val == "3"

            # ARIA landmarks check
            assert cdp.eval_js("document.querySelector('main[role=\"main\"]') !== null") is True
            assert cdp.eval_js("document.querySelector('nav') !== null") is True
            assert cdp.eval_js("document.querySelector('[role=\"status\"]') !== null") is True

            # 2. Filter submission updates visible rows to match scoped API
            start_idx = len(cdp.events)
            cdp.eval_js(
                "document.getElementById('filter-engine').value = 'pytest';"
                "document.getElementById('filter-status').value = 'failed';"
                "document.querySelector('form.filters').submit();"
            )
            cdp.wait_for_event("Page.loadEventFired", start_idx)
            pages_visited.append("filtered_overview")
            assert cdp.eval_js("document.querySelector('.card .val').textContent") == "1"
            filt_text = cdp.eval_js("document.body.textContent") or ""
            assert "run-000" in filt_text and "run-001" not in filt_text

            # 3. Real keyboard Tab traversal (no traps)
            focused: list[str] = []
            for _ in range(8):
                cdp.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9})
                cdp.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9})
                tag = cdp.eval_js("document.activeElement ? document.activeElement.tagName + ':' + (document.activeElement.id || document.activeElement.textContent.trim().slice(0,20)) : ''")
                focused.append(str(tag))
            assert len(set(focused)) >= 4

            # 4. Narrow mobile viewport (375x812) has zero horizontal overflow
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 375, "height": 812, "deviceScaleFactor": 2, "mobile": True})
            scroll_w = cdp.eval_js("document.documentElement.scrollWidth")
            assert isinstance(scroll_w, (int, float)) and scroll_w <= 375
            assert cdp.eval_js("document.getElementById('runs-section').getBoundingClientRect().width > 0") is True

            # 5. Deep-link access as carol -> revoke -> reload returns 403 and zero rows
            case_url = f"http://127.0.0.1:{port}/projects/alpha/cases/c-0-1?token={carol_tok}"
            assert _navigate_and_status(cdp, case_url) == 200
            pages_visited.append("case_deep_link")
            assert "QA-99" in (cdp.eval_js("document.body.textContent") or "")
            svc.revoke_principal("alpha", "carol")
            rev_start = len(cdp.events)
            cdp.call("Page.reload", {"ignoreCache": True})
            cdp.wait_for_event("Page.loadEventFired", rev_start)
            pages_visited.append("revoked_deep_link")
            rev_status = next(
                int(ev["params"]["response"]["status"])
                for ev in cdp.events[rev_start:]
                if ev.get("method") == "Network.responseReceived" and ev["params"].get("type") == "Document"
            )
            assert rev_status == 403
            rev_text = cdp.eval_js("document.body.textContent") or ""
            assert "c-0-1" not in rev_text and "run-000" not in rev_text

            # 6. Cross-project bob denied on alpha overview & deep link
            bob_url = f"http://127.0.0.1:{port}/projects/alpha/overview?token={bob_tok}"
            assert _navigate_and_status(cdp, bob_url) == 403
            pages_visited.append("cross_project_denied")
            bob_text = cdp.eval_js("document.body.textContent") or ""
            assert "run-000" not in bob_text and "c-0-1" not in bob_text

            probe = DashboardProbe(accounts=3, pages=len(pages_visited), accessible=True)
            assert probe.accounts == 3 and probe.pages == 5 and probe.accessible is True
            with pytest.raises(FrozenInstanceError):
                probe.accessible = False  # type: ignore[misc]
        finally:
            _shutdown_chrome(cdp, proc)
            server.shutdown()
            server.server_close()
            srv_thread.join(timeout=3)
            svc.close()


def test_positive_live_log_and_negative_failure_precedence():
    from tools.dashboard.serve_dashboard import generate_dashboard_html

    script = generate_dashboard_html({})
    logic = script[script.index("function detectLineClass"):script.index("function appendConsoleText")]
    cases = ["[PASS] Done", "[FAIL] 100% failed", "NOT OK", "5 passed, 1 failed",
             "[WARN] 100% checked", "0 failed, 3 passed", "token", "", None, "100%"]
    js = logic + "\nconsole.log(JSON.stringify(" + json.dumps(cases) + ".map(detectLineClass)))"
    result = subprocess.run(["node", "-e", js], capture_output=True, check=True, text=True)
    assert json.loads(result.stdout) == ["line-pass", "line-fail", "line-fail", "line-fail",
                                         "line-warn", "line-pass", "line-info", "line-info", "line-info", "line-info"]
