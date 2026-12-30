# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Visible live Playwright browser controller speaking stdio JSON-RPC to Node bridge."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import hashlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from typing import Any, Callable, Dict, Optional, Sequence

MAX_RECORDED_STEPS = 25


@dataclass(frozen=True)
class RecordedDraft:
    session_id: str
    steps: tuple[dict[str, Any], ...]
    paused_reason: str | None = None
    verified: bool = False


@dataclass(frozen=True)
class DomSnapshot:
    """Verified browser DOM snapshot identity guarding reuse across navigation/frame replacement."""

    tab_id: str
    frame_id: str
    document_epoch: int
    target_hash: str


def can_reuse_dom_snapshot(
    snapshot: Optional[DomSnapshot],
    *,
    tab_id: str,
    frame_id: str,
    document_epoch: int,
    navigated: bool = False,
    modal_changed: bool = False,
    rerendered: bool = False,
) -> bool:
    """Reuse a verified DOM snapshot only while tab, frame, epoch, and layout remain unchanged."""
    if snapshot is None or not snapshot.target_hash:
        return False
    if navigated or modal_changed or rerendered:
        return False
    return (
        snapshot.tab_id == tab_id
        and snapshot.frame_id == frame_id
        and snapshot.document_epoch == document_epoch
    )


def allow_web_pixel_fallback(
    *,
    surface: str,
    policy_denied: bool,
    locator_failed: bool,
    explicit_canvas: bool = False,
) -> bool:
    """Forbid downgrading web targets to desktop pixel clicks on policy or locator failure."""
    if surface != "playwright" or policy_denied or locator_failed:
        return False
    return bool(explicit_canvas)


def sanitize_recorded_steps(raw_steps: Sequence[dict[str, Any]]) -> tuple[dict[str, Any], ...]:
    """Strip untrusted or sensitive entries and replace typed values with placeholders."""
    cleaned: list[dict[str, Any]] = []
    input_seq = 0
    for item in raw_steps:
        if len(cleaned) >= MAX_RECORDED_STEPS:
            break
        if not isinstance(item, dict):
            continue
        if item.get("is_trusted") is not True:
            continue
        if item.get("sensitive") is True:
            continue
        action = str(item.get("action") or "").strip().lower()
        if action not in ("click", "fill", "select"):
            continue
        target = str(item.get("target") or "").strip()[:160]
        if not target or "password" in target.lower():
            continue
        entry: dict[str, Any] = {
            "action": action,
            "target": target,
            "verified": False,
        }
        if action in ("fill", "select"):
            input_seq += 1
            entry["value"] = f"{{{{INPUT_{input_seq}}}}}"
        cleaned.append(entry)
    return tuple(cleaned)

from tools.computer_use.contracts import (
    CuActionReceiptDTO,
    CuMode,
    CuSidecarCapabilitiesDTO,
)
from tools.computer_use.policy_guard import redact_sensitive_summary

RpcCallable = Callable[[str, Dict[str, object]], Dict[str, object]]

_DEFAULT_BRIDGE_PATH = Path(__file__).with_name("playwright_bridge.mjs")
_DEFAULT_HELPERS_PATH = Path(__file__).resolve().parents[2] / "browser_helpers.js"
_LOGGER = logging.getLogger(__name__)


def discover_python_playwright_driver_path() -> Optional[str]:
    """Locate Python Playwright's bundled Node driver/package without importing playwright."""
    spec = importlib.util.find_spec("playwright")
    if spec is None or not spec.submodule_search_locations:
        return None
    for location in spec.submodule_search_locations:
        candidate = Path(location) / "driver" / "package"
        if candidate.is_dir() and ((candidate / "index.js").is_file() or (candidate / "package.json").is_file()):
            return str(candidate)
    return None


def detect_human_gate(observation: Dict[str, object]) -> Optional[str]:
    """Detect login, 2FA, or CAPTCHA screens so automation pauses cleanly without bypass."""
    existing = observation.get("challenge_detected")
    if isinstance(existing, str) and existing.strip():
        return existing.strip().lower()
    url = str(observation.get("url", "")).lower()
    text = str(observation.get("text", "")).lower()
    haystack = f"{url} {text}"
    if any(
        marker in haystack
        for marker in ("captcha", "recaptcha", "hcaptcha", "turnstile", "verify you are human")
    ):
        return "captcha"
    if any(
        marker in haystack
        for marker in ("2fa", "otp code", "one-time password", "two-factor", "authenticator app")
    ):
        return "2fa"
    if any(marker in haystack for marker in ("/login", "/signin", "sign in to continue")):
        return "login"
    return None


class VisiblePlaywrightDriver:
    """Controls a visible Chromium session (headless=False) via Node stdio JSON-RPC."""

    def __init__(
        self,
        *,
        profile_dir: Optional[Path] = None,
        storage_state: Optional[Path] = None,
        headless: bool = False,
        channel: Optional[str] = None,
        bridge_path: Optional[Path] = None,
        helpers_path: Optional[Path] = None,
        screenshot_dir: Optional[Path] = None,
        rpc_fn: Optional[RpcCallable] = None,
    ) -> None:
        self.profile_dir = Path(profile_dir) if profile_dir is not None else None
        self.storage_state = Path(storage_state) if storage_state is not None else None
        self.headless = headless
        self.channel = channel.strip() if isinstance(channel, str) and channel.strip() else None
        self.bridge_path = Path(bridge_path) if bridge_path is not None else _DEFAULT_BRIDGE_PATH
        self.helpers_path = Path(helpers_path) if helpers_path is not None else _DEFAULT_HELPERS_PATH
        self.screenshot_dir = Path(screenshot_dir) if screenshot_dir is not None else None
        self.resume_challenge: Optional[Callable[[str], bool]] = None
        self.executable_path: Optional[str] = None
        self._rpc_fn = rpc_fn
        self._proc: Optional[subprocess.Popen[str]] = None
        self._rpc_id = 0
        self._stopped = False
        self.last_result: Dict[str, object] = {}
        self.trace_digest = ""
        self._trace_tmp: Optional[tempfile.TemporaryDirectory[str]] = None
        self.evidence_dir = self.screenshot_dir.resolve().parent if self.screenshot_dir else None

    @property
    def stopped(self) -> bool:
        """Return True after emergency_stop has latched."""
        return self._stopped

    def capabilities(self) -> CuSidecarCapabilitiesDTO:
        """Describe Playwright browser session capabilities."""
        return CuSidecarCapabilitiesDTO(
            os_name="macos",
            display_server="quartz",
            supports_private_app=False,
            supports_background_ax=True,
            supports_password_mask=True,
            supports_killswitch=True,
            supports_draw=False,
        )

    def _ensure_proc(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        node_bin = shutil.which("node")
        if not node_bin:
            raise RuntimeError("Node.js binary not found on PATH for playwright_bridge.mjs")
        env = os.environ.copy()
        if "SYNAPSE_PYTHON_PLAYWRIGHT_PATH" not in env:
            py_pw = discover_python_playwright_driver_path()
            if py_pw:
                env["SYNAPSE_PYTHON_PLAYWRIGHT_PATH"] = py_pw
        popen_kwargs: Dict[str, Any] = {}
        if sys.platform == "win32":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(  # nosec B603
            [node_bin, str(self.bridge_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            shell=False,
            env=env,
            **popen_kwargs,
        )
        return self._proc

    def _call_rpc(self, method: str, params: Dict[str, object]) -> Dict[str, object]:
        if self._stopped:
            return {"ok": False, "error": "Browser stopped"}
        if self._rpc_fn is not None:
            return self._rpc_fn(method, params)
        proc = self._ensure_proc()
        if self._stopped:
            self.interrupt()
            return {"ok": False, "error": "Browser stopped"}
        if proc.stdin is None or proc.stdout is None:
            return {"ok": False, "error": "Playwright bridge stdio pipes unavailable"}
        self._rpc_id += 1
        req = {"jsonrpc": "2.0", "id": self._rpc_id, "method": method, "params": params}
        proc.stdin.write(json.dumps(req) + "\n")
        proc.stdin.flush()
        raw = proc.stdout.readline()
        if not raw:
            return {"ok": False, "error": "Playwright bridge closed unexpectedly"}
        parsed = json.loads(raw)
        if not isinstance(parsed, dict) or parsed.get("id") != self._rpc_id or parsed.get("jsonrpc") != "2.0":
            return {"ok": False, "error": "Mismatched Playwright RPC response"}
        if isinstance(parsed.get("result"), dict):
            return dict(parsed["result"])
        err = parsed.get("error", {})
        return {"ok": False, "error": str(err)}

    async def launch(
        self,
        *,
        start_url: str = "",
        record_trace: bool = False,
        storage_state: Optional[Path | str] = None,
    ) -> Dict[str, object]:
        """Launch Playwright browser with optional persistent profile or storage_state."""
        params: Dict[str, object] = {
            "headless": self.headless,
            "helpers_path": str(self.helpers_path),
            "start_url": start_url,
        }
        if self.evidence_dir:
            self.evidence_dir.mkdir(parents=True, exist_ok=True)
            params["evidence_dir"] = str(self.evidence_dir)
        if record_trace:
            if not self.evidence_dir:
                return {"ok": False, "error": "Recording requires an evidence directory"}
            self._trace_tmp = tempfile.TemporaryDirectory(prefix="cu-trace-")
            params.update(record_trace=True, trace_path=str(Path(self._trace_tmp.name) / "trace.zip"))
        if self.profile_dir is not None:
            params["profile_dir"] = str(self.profile_dir)
        effective_state = storage_state if storage_state is not None else self.storage_state
        if effective_state is not None:
            params["storage_state"] = str(Path(effective_state))
        if self.executable_path:
            params["executable_path"] = self.executable_path
        elif self.channel is not None:
            params["channel"] = self.channel
        reply = await asyncio.to_thread(self._call_rpc, "launch", params)
        if not reply.get("ok") and self._trace_tmp:
            self._trace_tmp.cleanup()
            self._trace_tmp = None
        return reply

    async def save_storage_state(self, path: Path | str) -> Dict[str, object]:
        """Export current browser context cookies and origins to a JSON file via bridge RPC."""
        return await asyncio.to_thread(self._call_rpc, "save_storage_state", {"path": str(Path(path))})

    async def finish_trace(self) -> None:
        """Publish only action records, excluding snapshots, console, resources and network data."""
        if self._trace_tmp is None or self.evidence_dir is None:
            return
        tmp, self._trace_tmp = self._trace_tmp, None
        with tmp as folder:
            result = await asyncio.to_thread(self._call_rpc, "trace_stop", {})
            if not result.get("ok"):
                raise ValueError("Trace recording failed")
            target = self.evidence_dir / "trace.zip"
            with zipfile.ZipFile(Path(folder) / "trace.zip") as archive:
                info = archive.getinfo("trace.trace")
                if info.file_size > 50 * 1024 * 1024:
                    raise ValueError("Trace exceeds size limit")
                lines = []
                for raw in archive.read(info).splitlines():
                    event = json.loads(raw)
                    kind = event.get("type")
                    if kind not in ("context-options", "before", "after"):
                        continue
                    clean = {k: event[k] for k in (
                        "version", "type", "browserName", "platform", "wallTime", "monotonicTime",
                        "callId", "startTime", "endTime", "class", "method", "pageId"
                    ) if k in event}
                    if kind == "before":
                        params = event.get("params", {})
                        # Playwright encodes text filters in waitForSelector. Only the
                        # three Trace2POM actions need parameters in the published trace.
                        keys = {"goto": "url", "click": "selector", "fill": "selector"}
                        key = keys.get(event.get("method"))
                        clean["params"] = {key: params[key]} if key and key in params else {}
                    if kind == "context-options":
                        clean["options"] = {}
                    lines.append(json.dumps(clean))
            with tempfile.TemporaryDirectory(dir=self.evidence_dir) as staging:
                staged = Path(staging) / "trace.zip"
                with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED) as output:
                    output.writestr("trace.trace", "\n".join(lines) + "\n")
                    output.writestr("trace.network", "")
                self.trace_digest = hashlib.sha256(staged.read_bytes()).hexdigest()
                staged.replace(target)

    async def observe_masked(
        self,
        app_name: str,
        *,
        max_nodes: int = 1500,
    ) -> Dict[str, object]:
        """Capture DOM/AOM, console/network errors, and pause cleanly on login/2FA/CAPTCHA."""
        if self._stopped:
            return {"ok": False, "error_code": "CU_E007_KILLSWITCH_TRIPPED", "aom_nodes": []}
        obs = await asyncio.to_thread(
            self._call_rpc,
            "observe",
            {"app_name": app_name, "max_nodes": min(max_nodes, 1500)},
        )
        gate = detect_human_gate(obs)
        if gate is not None:
            obs = dict(obs)
            obs["status"] = "needs_human"
            obs["challenge_detected"] = gate
        return obs

    async def dispatch(
        self,
        action: str,
        target: str,
        *,
        mode: CuMode,
        value: str = "",
        capture_screenshot: bool = True,
    ) -> CuActionReceiptDTO:
        """Dispatch a Playwright UI action or simulate under read-only/dry-run modes."""
        self.last_result = {}
        t0 = time.perf_counter()
        action_id = f"pw-{secrets.token_hex(4)}"
        if self._stopped:
            return CuActionReceiptDTO(
                action_id=action_id,
                ok=False,
                mode=mode,
                surface="playwright",
                latency_ms=0.0,
                evidence_sha256="",
                redacted_summary=redact_sensitive_summary(action, value, target),
                error_code="CU_E007_KILLSWITCH_TRIPPED",
            )
        if mode in ("read-only", "dry-run"):
            digest = hashlib.sha256(f"{action_id}|{mode}|{action}|{target}".encode("utf-8")).hexdigest()
            return CuActionReceiptDTO(
                action_id=action_id,
                ok=True,
                mode=mode,
                surface="playwright",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                evidence_sha256=digest,
                redacted_summary=f"[SIMULATED:{mode}] {redact_sensitive_summary(action, value, target)}",
            )
        params: Dict[str, object] = {
            "action": action,
            "target": target,
            "value": value,
            "capture_screenshot": capture_screenshot,
        }
        if self.screenshot_dir is not None:
            params["screenshot_dir"] = str(self.screenshot_dir)
        reply = await asyncio.to_thread(self._call_rpc, "act", params)
        if self.resume_challenge and reply.get("status") == "needs_human":
            reason = detect_human_gate(reply) or "challenge"
            while not self._stopped and await asyncio.to_thread(self.resume_challenge, reason):
                observed = await self.observe_masked("Google Chrome")
                if observed.get("ok") is not True:
                    break
                if observed.get("status") == "needs_human":
                    reason = detect_human_gate(observed) or "challenge"
                    continue
                # Never repeat a side effect after takeover, or reuse a stale target.
                if reply.get("performed") is True and reply.get("action_ok") is True:
                    reply = {**reply, "ok": True, "status": "resumed", "url": observed.get("url")}
                break
        self.last_result = reply
        ok = reply.get("ok") is True
        digest = hashlib.sha256(json.dumps(reply, sort_keys=True).encode("utf-8")).hexdigest()
        return CuActionReceiptDTO(
            action_id=action_id,
            ok=ok,
            mode=mode,
            surface="playwright",
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            evidence_sha256=digest,
            redacted_summary=redact_sensitive_summary(action, value, target),
            error_code=None if ok else ("CU_E008_HUMAN_TAKEOVER" if reply.get("status") == "needs_human" else "CU_E009_STALE_TARGET"),
        )

    async def close(self) -> None:
        """Close the Node Playwright bridge process cleanly without latching stop."""
        try:
            if self._stopped and self._trace_tmp:
                self._trace_tmp.cleanup()
                self._trace_tmp = None
            else:
                await self.finish_trace()
        finally:
            await self._close_process()

    async def _close_process(self) -> None:
        if self._proc is not None and self._stopped:
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _LOGGER.warning("Interrupted Playwright bridge did not exit, terminating the owned process")
                self._proc.kill()
                self._proc.wait(timeout=5)
            self._proc = None
        if self._proc is not None and self._proc.poll() is None:
            try:
                await asyncio.to_thread(self._call_rpc, "close", {})
            except (OSError, ValueError) as exc:
                _LOGGER.debug("Playwright bridge close RPC failed: %s", exc)
            try:
                self._proc.terminate()
            except OSError as exc:
                _LOGGER.debug("Playwright bridge terminate failed: %s", exc)
            self._proc.wait(timeout=5)
            self._proc = None

    def interrupt(self) -> None:
        """Cancel a blocking bridge read without competing for its RPC stream."""
        self._stopped = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except ProcessLookupError:
                _LOGGER.debug("Bridge exited during stop")
            # Playwright handles SIGTERM, but readline also needs EOF to exit.
            if proc.stdin is not None and not proc.stdin.closed:
                try:
                    proc.stdin.close()
                except BrokenPipeError:
                    _LOGGER.debug("Bridge closed its input during stop")

    async def emergency_stop(self) -> None:
        """Latch stopped state and close the Node Playwright bridge process cleanly."""
        self.interrupt()
        await self.close()

    def start_recording(self, *, opt_in: bool = False) -> Dict[str, object]:
        """Start opt-in draft recording without traces, screenshots, or raw input capture."""
        if opt_in is not True:
            raise ValueError("Recording requires explicit opt_in=True")
        return self._call_rpc("record_start", {"opt_in": True})

    def stop_recording(self) -> RecordedDraft:
        """Stop recording, clean listeners, and return sanitized unverified draft steps."""
        reply = self._call_rpc("record_stop", {})
        raw = reply.get("steps")
        steps = sanitize_recorded_steps(raw if isinstance(raw, list) else [])
        paused = reply.get("paused_reason")
        return RecordedDraft(
            session_id="rec_" + secrets.token_hex(6),
            steps=steps,
            paused_reason=str(paused) if isinstance(paused, str) and paused else None,
            verified=False,
        )

    def discard_recording(self) -> Dict[str, object]:
        """Stop recording and discard all buffered draft steps."""
        return self._call_rpc("record_discard", {})
