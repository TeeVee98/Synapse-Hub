# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Pure-stdlib RFC 6455 loopback WebSocket sidecar driver for Freefall client."""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import logging
import re
import secrets
import socket
import struct
import time
from typing import Dict, Optional, Set, Tuple
from urllib.parse import urlparse

from tools.computer_use.contracts import (
    CuActionReceiptDTO,
    CuMode,
    CuSidecarCapabilitiesDTO,
)
from tools.computer_use.policy_guard import evaluate_cu_policy, redact_sensitive_summary

OWNER_APP_ROLE: bytes = b"freefall owner app\n"
OWNER_BRAIN_ROLE: bytes = b"freefall owner brain\n"
MEDIA_HEADER: struct.Struct = struct.Struct(">BdI")
MAX_WS_PAYLOAD_BYTES: int = 16 * 1024 * 1024
_NONCE_RE = re.compile(r"^[A-Za-z0-9]{32,128}$")
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_LOGGER = logging.getLogger(__name__)


def _validate_loopback_ws_url(ws_url: str) -> tuple[str, int, str]:
    """Validate strict loopback ws:// URL and return (host, port, path)."""
    parsed = urlparse((ws_url or "").strip())
    if parsed.scheme != "ws":
        raise ValueError("Freefall sidecar driver requires ws:// loopback scheme")
    host = (parsed.hostname or "").lower()
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(f"Freefall sidecar rejects non-loopback host: '{host}'")
    port = parsed.port or 8765
    path = parsed.path or "/v1/session"
    return host, port, path


def encode_media_frame(
    kind: int,
    timestamp_s: float,
    stream_id: int,
    payload: bytes,
) -> bytes:
    """Encode a binary media frame with Freefall's >BdI header."""
    return MEDIA_HEADER.pack(kind & 0xFF, float(timestamp_s), stream_id & 0xFFFFFFFF) + payload


def decode_media_frame(raw: bytes) -> Tuple[int, float, int, bytes]:
    """Decode a binary media frame prefixed with >BdI header."""
    if len(raw) < MEDIA_HEADER.size:
        raise ValueError(f"Truncated binary media frame: {len(raw)} < {MEDIA_HEADER.size}")
    kind, ts, stream_id = MEDIA_HEADER.unpack_from(raw, 0)
    return int(kind), float(ts), int(stream_id), raw[MEDIA_HEADER.size :]


def build_protocol_envelope(
    msg_type: str,
    msg_id: str,
    session_id: str,
    data: Dict[str, object],
) -> Dict[str, object]:
    """Build strict 5-key Freefall protocol JSON envelope."""
    return {
        "type": msg_type,
        "id": msg_id,
        "session": session_id,
        "ts": time.time(),
        "data": data,
    }


def build_ws_frame(
    opcode: int,
    payload: bytes,
    *,
    mask_key: Optional[bytes] = None,
) -> bytes:
    """Build a single FIN RFC 6455 WebSocket frame."""
    if len(payload) > MAX_WS_PAYLOAD_BYTES:
        raise ValueError("WebSocket frame exceeds MAX_WS_PAYLOAD_BYTES")
    first = 0x80 | (opcode & 0x0F)
    length = len(payload)
    mask_bit = 0x80 if mask_key is not None else 0x00
    header = bytearray([first])
    if length < 126:
        header.append(mask_bit | length)
    elif length <= 0xFFFF:
        header.append(mask_bit | 126)
        header.extend(struct.pack(">H", length))
    else:
        header.append(mask_bit | 127)
        header.extend(struct.pack(">Q", length))
    if mask_key is not None:
        if len(mask_key) != 4:
            raise ValueError("RFC 6455 mask_key must be exactly 4 bytes")
        header.extend(mask_key)
        masked = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        return bytes(header) + masked
    return bytes(header) + payload


def parse_ws_frame(raw: bytes) -> Tuple[int, bytes]:
    """Parse one unfragmented RFC 6455 WebSocket frame."""
    if len(raw) < 2:
        raise ValueError("Truncated RFC 6455 frame header")
    opcode = raw[0] & 0x0F
    masked = bool(raw[1] & 0x80)
    length = raw[1] & 0x7F
    offset = 2
    if length == 126:
        if len(raw) < offset + 2:
            raise ValueError("Truncated 16-bit RFC 6455 length")
        length = int(struct.unpack_from(">H", raw, offset)[0])
        offset += 2
    elif length == 127:
        if len(raw) < offset + 8:
            raise ValueError("Truncated 64-bit RFC 6455 length")
        length = int(struct.unpack_from(">Q", raw, offset)[0])
        offset += 8
    if length > MAX_WS_PAYLOAD_BYTES:
        raise ValueError("Incoming WebSocket frame exceeds size bound")
    mask_key = b""
    if masked:
        if len(raw) < offset + 4:
            raise ValueError("Truncated RFC 6455 mask key")
        mask_key = raw[offset : offset + 4]
        offset += 4
    if len(raw) < offset + length:
        raise ValueError("Truncated RFC 6455 payload")
    payload = raw[offset : offset + length]
    if masked:
        payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    return opcode, payload


class OwnerProofVerifier:
    """Bidirectional HMAC-SHA256 owner proof signer/verifier with replay protection."""

    def __init__(self, shared_secret: bytes) -> None:
        if len(shared_secret) < 16:
            raise ValueError("owner_proof shared_secret must be at least 16 bytes")
        self._secret = shared_secret
        self._used_nonces: Set[str] = set()

    def sign(self, role: bytes, nonce: str) -> str:
        """Sign role + nonce into hex HMAC-SHA256 digest."""
        if not _NONCE_RE.match(nonce):
            raise ValueError("owner_proof nonce must be 32..128 alphanumeric ASCII chars")
        mac = hmac.new(self._secret, role + nonce.encode("ascii"), hashlib.sha256)
        return mac.hexdigest()

    def verify_once(self, role: bytes, nonce: str, signature: str) -> bool:
        """Verify HMAC signature and consume nonce so replays always fail."""
        if not _NONCE_RE.match(nonce):
            return False
        if nonce in self._used_nonces:
            return False
        expected = self.sign(role, nonce)
        if not hmac.compare_digest(expected, signature):
            return False
        self._used_nonces.add(nonce)
        return True


@dataclass(frozen=True)
class PrivateAppBinding:
    """Binds sidecar actions to an exact process instance (PID + start time)."""

    pid: int
    start_time_epoch: float
    bundle_id: str

    def matches(self, *, pid: int, start_time_epoch: float) -> bool:
        """Verify process identity matches without PID-reuse confusion."""
        return self.pid == pid and abs(self.start_time_epoch - start_time_epoch) < 1.0


def _default_macos_caps() -> CuSidecarCapabilitiesDTO:
    return CuSidecarCapabilitiesDTO(
        os_name="macos",
        display_server="quartz",
        supports_private_app=True,
        supports_background_ax=True,
        supports_password_mask=True,
        supports_killswitch=True,
        supports_draw=True,
    )


class FreefallWsSidecarDriver:
    """Loopback RFC 6455 client binding Synapse Hub to compiled freefall-client."""

    def __init__(
        self,
        *,
        ws_url: str = "ws://127.0.0.1:8765/v1/session",
        capabilities: Optional[CuSidecarCapabilitiesDTO] = None,
        shared_secret: Optional[bytes] = None,
        allowed_apps: Tuple[str, ...] = (),
        deny_apps: Tuple[str, ...] = ("1Password", "Keychain Access", "Terminal"),
        timeout_s: float = 5.0,
    ) -> None:
        self._host, self._port, self._path = _validate_loopback_ws_url(ws_url)
        self.ws_url = ws_url.strip()
        self._caps = capabilities or _default_macos_caps()
        self._secret = shared_secret or secrets.token_bytes(32)
        self._allowed_apps = allowed_apps
        self._deny_apps = deny_apps
        self._timeout_s = max(0.1, timeout_s)
        self._session_id = f"cu-{secrets.token_hex(6)}"
        self._stopped = False

    @property
    def stopped(self) -> bool:
        """Return True after emergency_stop has been invoked."""
        return self._stopped

    def capabilities(self) -> CuSidecarCapabilitiesDTO:
        """Return negotiated sidecar security and interaction capabilities."""
        return self._caps

    def _send_loopback_request(self, envelope: Dict[str, object]) -> Optional[Dict[str, object]]:
        """Perform bounded single-shot RFC 6455 handshake + frame exchange on loopback."""
        sock: Optional[socket.socket] = None
        try:
            sock = socket.create_connection((self._host, self._port), timeout=self._timeout_s)
            sock.settimeout(self._timeout_s)
            ws_key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
            req = (
                f"GET {self._path} HTTP/1.1\r\n"
                f"Host: {self._host}:{self._port}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {ws_key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            ).encode("ascii")
            sock.sendall(req)
            resp_buf = sock.recv(4096)
            if b"101 " not in resp_buf:
                return None
            expected_accept = base64.b64encode(
                hashlib.sha1((ws_key + _WS_GUID).encode("ascii"), usedforsecurity=False).digest()
            )
            if expected_accept not in resp_buf:
                return None
            payload = json.dumps(envelope).encode("utf-8")
            sock.sendall(build_ws_frame(0x1, payload, mask_key=secrets.token_bytes(4)))
            raw_reply = sock.recv(65536)
            if not raw_reply:
                return None
            _opcode, body = parse_ws_frame(raw_reply)
            parsed = json.loads(body.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else None
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError as exc:
                    _LOGGER.debug("Failed to close loopback sidecar socket: %s", exc)

    async def observe_masked(
        self,
        app_name: str,
        *,
        max_nodes: int = 1500,
    ) -> Dict[str, object]:
        """Request a privacy-masked desktop AX observation from the sidecar."""
        if self._stopped:
            return {"ok": False, "error_code": "CU_E007_KILLSWITCH_TRIPPED", "nodes": []}
        if not self._caps.supports_password_mask:
            return {"ok": False, "error_code": "CU_E004_PASSWORD_MASK_HOLD", "nodes": []}
        env = build_protocol_envelope(
            msg_type="observe",
            msg_id=f"obs-{secrets.token_hex(4)}",
            session_id=self._session_id,
            data={"app_name": app_name, "max_nodes": min(max_nodes, 1500)},
        )
        reply = await asyncio.to_thread(self._send_loopback_request, env)
        if reply is None:
            return {"ok": False, "error_code": "CU_E001_SIDECAR_UNAVAILABLE", "nodes": []}
        return reply

    async def dispatch(
        self,
        action: str,
        target: str,
        *,
        mode: CuMode,
    ) -> CuActionReceiptDTO:
        """Validate policy/capabilities then dispatch action over loopback WS."""
        t0 = time.perf_counter()
        action_id = f"act-{secrets.token_hex(4)}"
        if self._stopped:
            return CuActionReceiptDTO(
                action_id=action_id,
                ok=False,
                mode=mode,
                surface="desktop_ax",
                latency_ms=0.0,
                evidence_sha256="",
                redacted_summary=redact_sensitive_summary(action, "", target),
                error_code="CU_E007_KILLSWITCH_TRIPPED",
            )
        policy = evaluate_cu_policy(
            action,
            "",
            target,
            mode=mode,
            app_name=target.split(":", 1)[0] if ":" in target else "DesktopApp",
            allowed_apps=self._allowed_apps,
            deny_apps=self._deny_apps,
            capabilities=self._caps,
        )
        if not policy.allowed:
            return CuActionReceiptDTO(
                action_id=action_id,
                ok=False,
                mode=policy.effective_mode,
                surface="desktop_ax",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                evidence_sha256="",
                redacted_summary=redact_sensitive_summary(action, "", target),
                error_code=policy.error_code,
            )
        if mode in ("read-only", "dry-run"):
            return CuActionReceiptDTO(
                action_id=action_id,
                ok=True,
                mode=mode,
                surface="desktop_ax",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                evidence_sha256=hashlib.sha256(f"{action_id}|{mode}|{target}".encode("utf-8")).hexdigest(),
                redacted_summary=f"[SIMULATED:{mode}] {redact_sensitive_summary(action, '', target)}",
            )
        env = build_protocol_envelope(
            msg_type="act",
            msg_id=action_id,
            session_id=self._session_id,
            data={"action": action, "target": target, "mode": mode},
        )
        reply = await asyncio.to_thread(self._send_loopback_request, env)
        latency = (time.perf_counter() - t0) * 1000.0
        if reply is None:
            return CuActionReceiptDTO(
                action_id=action_id,
                ok=False,
                mode=mode,
                surface="desktop_ax",
                latency_ms=latency,
                evidence_sha256="",
                redacted_summary=redact_sensitive_summary(action, "", target),
                error_code="CU_E001_SIDECAR_UNAVAILABLE",
            )
        ok = bool(reply.get("ok", True))
        return CuActionReceiptDTO(
            action_id=action_id,
            ok=ok,
            mode=mode,
            surface="desktop_ax",
            latency_ms=latency,
            evidence_sha256=hashlib.sha256(json.dumps(reply, sort_keys=True).encode("utf-8")).hexdigest(),
            redacted_summary=redact_sensitive_summary(action, "", target),
        )

    async def emergency_stop(self) -> None:
        """Latch stopped state and send best-effort stop notice to loopback sidecar."""
        self._stopped = True
        env = build_protocol_envelope(
            msg_type="emergency_stop",
            msg_id=f"stop-{secrets.token_hex(4)}",
            session_id=self._session_id,
            data={"reason": "kill_switch"},
        )
        await asyncio.to_thread(self._send_loopback_request, env)
