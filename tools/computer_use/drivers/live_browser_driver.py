# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Visible live Playwright browser controller speaking stdio JSON-RPC to Node bridge."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from pathlib import Path
import secrets
import shutil
import subprocess
import time
from typing import Callable, Dict, Optional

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
        headless: bool = False,
        channel: Optional[str] = None,
        bridge_path: Optional[Path] = None,
        helpers_path: Optional[Path] = None,
        screenshot_dir: Optional[Path] = None,
        rpc_fn: Optional[RpcCallable] = None,
    ) -> None:
        self.profile_dir = Path(profile_dir) if profile_dir is not None else None
        self.headless = headless
        self.channel = channel.strip() if isinstance(channel, str) and channel.strip() else None
        self.bridge_path = Path(bridge_path) if bridge_path is not None else _DEFAULT_BRIDGE_PATH
        self.helpers_path = Path(helpers_path) if helpers_path is not None else _DEFAULT_HELPERS_PATH
        self.screenshot_dir = Path(screenshot_dir) if screenshot_dir is not None else None
        self._rpc_fn = rpc_fn
        self._proc: Optional[subprocess.Popen[str]] = None
        self._rpc_id = 0
        self._stopped = False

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
        self._proc = subprocess.Popen(  # nosec B603
            [node_bin, str(self.bridge_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            shell=False,
        )
        return self._proc

    def _call_rpc(self, method: str, params: Dict[str, object]) -> Dict[str, object]:
        if self._rpc_fn is not None:
            return self._rpc_fn(method, params)
        proc = self._ensure_proc()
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
        if isinstance(parsed, dict) and "result" in parsed and isinstance(parsed["result"], dict):
            return dict(parsed["result"])
        err = parsed.get("error", {}) if isinstance(parsed, dict) else {}
        return {"ok": False, "error": str(err)}

    async def launch(self, *, start_url: str = "") -> Dict[str, object]:
        """Launch visible Playwright browser with persistent profile and browser_helpers.js."""
        params: Dict[str, object] = {
            "headless": self.headless,
            "helpers_path": str(self.helpers_path),
            "start_url": start_url,
        }
        if self.profile_dir is not None:
            params["profile_dir"] = str(self.profile_dir)
        if self.channel is not None:
            params["channel"] = self.channel
        return await asyncio.to_thread(self._call_rpc, "launch", params)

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
        ok = bool(reply.get("ok", False))
        digest = hashlib.sha256(json.dumps(reply, sort_keys=True).encode("utf-8")).hexdigest()
        return CuActionReceiptDTO(
            action_id=action_id,
            ok=ok,
            mode=mode,
            surface="playwright",
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            evidence_sha256=digest,
            redacted_summary=redact_sensitive_summary(action, value, target),
            error_code=None if ok else "CU_E009_STALE_TARGET",
        )

    async def close(self) -> None:
        """Close the Node Playwright bridge process cleanly without latching stop."""
        if self._proc is not None and self._proc.poll() is None:
            try:
                await asyncio.to_thread(self._call_rpc, "close", {})
            except (OSError, ValueError) as exc:
                _LOGGER.debug("Playwright bridge close RPC failed: %s", exc)
            try:
                self._proc.terminate()
            except OSError as exc:
                _LOGGER.debug("Playwright bridge terminate failed: %s", exc)
            self._proc = None

    async def emergency_stop(self) -> None:
        """Latch stopped state and close the Node Playwright bridge process cleanly."""
        self._stopped = True
        await self.close()
