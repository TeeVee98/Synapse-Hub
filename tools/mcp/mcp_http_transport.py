#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/mcp/mcp_http_transport.py — MCP 2025/2026 Streamable HTTP Transport (Stdlib).

Zero-dependency Streamable HTTP server built exclusively on Python's standard
library (`http.server.ThreadingHTTPServer`) for Docker, GitHub Codespaces, and
Remote AI Agents. Implements:
  - Single MCP endpoint (`POST /mcp`, `DELETE /mcp`, `GET /mcp -> 405`)
  - Container liveness endpoint (`GET /healthz`)
  - Thread-safe `Mcp-Session-Id` lifecycle store with TTL & capacity bounds
  - Fail-closed Bearer token enforcement for non-loopback binds
  - DNS rebinding defense via strict `Origin` header validation
  - JSON-RPC batch dispatch, `202 Accepted` for notifications, and SSE framing

Zero-cycle leaf module: must NOT import `tools.mcp.mcp_server`.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
import socket
import threading
import time
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

DEFAULT_HTTP_HOST: str = "127.0.0.1"
DEFAULT_HTTP_PORT: int = 8765
DEFAULT_HTTP_ENDPOINT: str = "/mcp"
DEFAULT_HTTP_MAX_BODY_BYTES: int = 1_048_576
DEFAULT_PROTOCOL_VERSION: str = "2025-06-18"
SUPPORTED_HTTP_PROTOCOL_VERSIONS: Tuple[str, ...] = ("2025-06-18", "2025-03-26", "2024-11-05")
MIN_AUTH_TOKEN_LENGTH: int = 16
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

logger = logging.getLogger("synapse.mcp_http")

RpcMessageHandler = Callable[[Dict[str, Any]], Optional[Dict[str, Any]]]


@dataclass(frozen=True)
class McpHttpTransportConfigDTO:
    host: str = DEFAULT_HTTP_HOST
    port: int = DEFAULT_HTTP_PORT
    endpoint_path: str = DEFAULT_HTTP_ENDPOINT
    auth_token: Optional[str] = None
    allowed_origins: Tuple[str, ...] = ()
    max_body_bytes: int = DEFAULT_HTTP_MAX_BODY_BYTES
    session_ttl_seconds: float = 3600.0
    max_sessions: int = 256
    protocol_version: str = DEFAULT_PROTOCOL_VERSION
    supported_protocol_versions: Tuple[str, ...] = SUPPORTED_HTTP_PROTOCOL_VERSIONS


@dataclass(frozen=True)
class McpHttpSessionDTO:
    session_id: str
    protocol_version: str
    created_at: float
    last_seen_at: float


class McpHttpSessionStore:
    """Thread-safe bounded Mcp-Session-Id registry with TTL eviction and LRU capacity cap."""

    def __init__(
        self,
        ttl_seconds: float = 3600.0,
        max_sessions: int = 256,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl_seconds = float(ttl_seconds)
        self._max_sessions = int(max_sessions)
        self._clock = clock
        self._lock = threading.Lock()
        self._sessions: Dict[str, McpHttpSessionDTO] = {}

    def _evict_expired_locked(self, now: float) -> None:
        expired = [
            sid for sid, sess in self._sessions.items() if (now - sess.last_seen_at) > self._ttl_seconds
        ]
        for sid in expired:
            del self._sessions[sid]

    def create_session(self, protocol_version: str) -> McpHttpSessionDTO:
        now = self._clock()
        with self._lock:
            self._evict_expired_locked(now)
            while len(self._sessions) >= self._max_sessions and self._sessions:
                oldest_sid = min(self._sessions, key=lambda sid: self._sessions[sid].last_seen_at)
                del self._sessions[oldest_sid]
            sid = secrets.token_urlsafe(24)
            session = McpHttpSessionDTO(
                session_id=sid,
                protocol_version=protocol_version,
                created_at=now,
                last_seen_at=now,
            )
            self._sessions[sid] = session
            return session

    def validate_and_touch(self, session_id: str) -> Optional[McpHttpSessionDTO]:
        now = self._clock()
        with self._lock:
            self._evict_expired_locked(now)
            existing = self._sessions.get(session_id)
            if existing is None:
                return None
            refreshed = McpHttpSessionDTO(
                session_id=existing.session_id,
                protocol_version=existing.protocol_version,
                created_at=existing.created_at,
                last_seen_at=now,
            )
            self._sessions[session_id] = refreshed
            return refreshed

    def delete_session(self, session_id: str) -> bool:
        with self._lock:
            return self._sessions.pop(session_id, None) is not None

    def active_count(self) -> int:
        now = self._clock()
        with self._lock:
            self._evict_expired_locked(now)
            return len(self._sessions)


def is_loopback_host(host: str) -> bool:
    """Returns True strictly for 127.0.0.1, localhost, or ::1."""
    return isinstance(host, str) and host.strip().lower() in _LOOPBACK_HOSTS


def validate_http_transport_security(config: McpHttpTransportConfigDTO) -> None:
    """Fail-closed startup guard enforcing auth token on non-loopback binds and sane bounds."""
    if not isinstance(config.port, int) or isinstance(config.port, bool) or not (0 <= config.port <= 65535):
        raise ValueError(f"Invalid HTTP port: {config.port!r} (expected 0..65535)")
    if config.max_body_bytes < 128:
        raise ValueError(f"Invalid max_body_bytes: {config.max_body_bytes!r} (expected >= 128)")
    if config.session_ttl_seconds <= 0:
        raise ValueError("session_ttl_seconds must be > 0")
    if config.max_sessions < 1:
        raise ValueError("max_sessions must be >= 1")
    if not config.endpoint_path.startswith("/"):
        raise ValueError(f"endpoint_path must start with '/': {config.endpoint_path!r}")

    token = config.auth_token.strip() if isinstance(config.auth_token, str) else ""
    if not is_loopback_host(config.host):
        if not token:
            raise ValueError(
                f"Refusing non-loopback bind {config.host!r} without auth_token. "
                "Provide --auth-token or SYNAPSE_MCP_AUTH_TOKEN (>= 16 chars)."
            )
        if len(token) < MIN_AUTH_TOKEN_LENGTH:
            raise ValueError(f"auth_token must be at least {MIN_AUTH_TOKEN_LENGTH} characters long.")
    elif config.auth_token is not None and len(token) < MIN_AUTH_TOKEN_LENGTH:
        raise ValueError(f"auth_token must be at least {MIN_AUTH_TOKEN_LENGTH} characters long.")


def validate_origin_header(origin: Optional[str], allowed_origins: Tuple[str, ...]) -> bool:
    """DNS rebinding defense: allows absent Origin, loopback origins, or explicit allowlist."""
    if origin is None or not origin.strip():
        return True
    cleaned = origin.strip()
    if cleaned in allowed_origins:
        return True
    parsed = urlparse(cleaned)
    if parsed.scheme in ("http", "https") and parsed.hostname in _LOOPBACK_HOSTS:
        return True
    return False


def validate_host_header(host_header: Optional[str], bound_host: str) -> bool:
    """DNS rebinding defense: when bound to loopback, rejects non-loopback HTTP Host headers."""
    if not is_loopback_host(bound_host):
        return True
    if host_header is None or not host_header.strip():
        return True
    cleaned = host_header.strip()
    parsed = urlparse(f"http://{cleaned}")
    return parsed.hostname in _LOOPBACK_HOSTS


def _cors_headers_for_origin(origin: Optional[str]) -> Dict[str, str]:
    if not origin or not origin.strip():
        return {}
    return {
        "Access-Control-Allow-Origin": origin.strip(),
        "Access-Control-Expose-Headers": "Mcp-Session-Id, MCP-Protocol-Version",
        "Vary": "Origin",
    }


def _verify_bearer_auth(auth_header: Optional[str], expected_token: Optional[str]) -> bool:
    if expected_token is None:
        return True
    if not auth_header or not auth_header.startswith("Bearer "):
        return False
    provided = auth_header[len("Bearer ") :].strip()
    return hmac.compare_digest(provided.encode("utf-8"), expected_token.strip().encode("utf-8"))


class _McpThreadingHttpServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        *,
        config: McpHttpTransportConfigDTO,
        message_handler: RpcMessageHandler,
        session_store: McpHttpSessionStore,
    ) -> None:
        self.mcp_config = config
        self.mcp_message_handler = message_handler
        self.mcp_session_store = session_store
        super().__init__(server_address, handler_cls)


def _format_sse_messages(responses: List[Dict[str, Any]]) -> bytes:
    chunks = [f"event: message\ndata: {json.dumps(item, ensure_ascii=False)}\n\n" for item in responses]
    return "".join(chunks).encode("utf-8")


class _McpStreamableHttpHandler(BaseHTTPRequestHandler):
    server: _McpThreadingHttpServer

    def log_message(self, format: str, *args: object) -> None:
        logger.debug("MCP HTTP %s", format % args)

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        *,
        content_type: Optional[str] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        rejected_post = self.command == "POST" and status >= HTTPStatus.BAD_REQUEST
        self.send_response(status)
        if rejected_post:
            self.close_connection = True
            self.send_header("Connection", "close")
        if content_type is not None:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        origin = self.headers.get("Origin")
        cors = (
            _cors_headers_for_origin(origin)
            if validate_origin_header(origin, self.server.mcp_config.allowed_origins)
            else {}
        )
        merged: Dict[str, str] = {**cors, **(extra_headers or {})}
        for key, val in merged.items():
            self.send_header(key, val)
        self.end_headers()
        if body:
            self.wfile.write(body)
        if rejected_post:
            self._finish_rejected_post()

    def _finish_rejected_post(self) -> None:
        """Send FIN before discarding unread POST bytes to avoid a Windows reset.

        The response is complete. Limit both time and bytes spent waiting for
        the peer to close, without parsing or dispatching the rejected data.
        """
        try:
            self.connection.shutdown(socket.SHUT_WR)
            deadline = time.monotonic() + 0.1
            for _ in range(8):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self.connection.settimeout(remaining)
                if not self.connection.recv(8192):
                    break
        except OSError as exc:
            logger.debug("Rejected POST connection ended during close: %s", exc)

    def _send_json(
        self,
        status: int,
        payload: Any,
        *,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(
            status,
            body,
            content_type="application/json; charset=utf-8",
            extra_headers=extra_headers,
        )

    def _check_origin_and_auth(self) -> bool:
        cfg = self.server.mcp_config
        if not validate_host_header(self.headers.get("Host"), cfg.host):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Host header not allowed"})
            return False
        if not validate_origin_header(self.headers.get("Origin"), cfg.allowed_origins):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Origin not allowed"})
            return False
        if not _verify_bearer_auth(self.headers.get("Authorization"), cfg.auth_token):
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"error": "Unauthorized"},
                extra_headers={"WWW-Authenticate": "Bearer"},
            )
            return False
        client_proto = (self.headers.get("MCP-Protocol-Version") or "").strip()
        if client_proto and client_proto not in cfg.supported_protocol_versions:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": f"Unsupported MCP-Protocol-Version: {client_proto}"},
            )
            return False
        return True

    def do_OPTIONS(self) -> None:
        cfg = self.server.mcp_config
        if urlparse(self.path).path != cfg.endpoint_path:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        if not validate_host_header(self.headers.get("Host"), cfg.host):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Host header not allowed"})
            return
        if not validate_origin_header(self.headers.get("Origin"), cfg.allowed_origins):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Origin not allowed"})
            return
        self._send_bytes(
            HTTPStatus.NO_CONTENT,
            b"",
            extra_headers={
                "Access-Control-Allow-Methods": "POST, DELETE, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type, Accept, Authorization, Mcp-Session-Id, MCP-Protocol-Version",
                "Access-Control-Max-Age": "600",
            },
        )

    def do_GET(self) -> None:
        cfg = self.server.mcp_config
        path = urlparse(self.path).path
        if path == "/healthz":
            if not validate_origin_header(self.headers.get("Origin"), cfg.allowed_origins):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Origin not allowed"})
                return
            self._send_json(
                HTTPStatus.OK,
                {
                    "status": "ok",
                    "transport": "streamable-http",
                    "active_sessions": self.server.mcp_session_store.active_count(),
                },
            )
            return
        if path == cfg.endpoint_path:
            if not self._check_origin_and_auth():
                return
            self._send_json(
                HTTPStatus.METHOD_NOT_ALLOWED,
                {"error": "GET SSE push stream is not enabled; use POST or DELETE."},
                extra_headers={"Allow": "POST, DELETE"},
            )
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_DELETE(self) -> None:
        cfg = self.server.mcp_config
        if urlparse(self.path).path != cfg.endpoint_path:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        if not self._check_origin_and_auth():
            return
        session_id = (self.headers.get("Mcp-Session-Id") or "").strip()
        if not session_id or not self.server.mcp_session_store.delete_session(session_id):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Session not found"})
            return
        self._send_bytes(HTTPStatus.NO_CONTENT, b"")

    def _read_json_payload(self) -> Tuple[bool, Any]:
        cfg = self.server.mcp_config
        content_type = (self.headers.get("Content-Type") or "").lower()
        if "application/json" not in content_type:
            self._send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected Content-Type: application/json"})
            return False, None

        raw_len = self.headers.get("Content-Length")
        if raw_len is None or not raw_len.strip().isdigit():
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing or invalid Content-Length"})
            return False, None
        content_len = int(raw_len.strip())
        if content_len > cfg.max_body_bytes:
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {"error": f"Payload exceeds {cfg.max_body_bytes} byte cap"},
            )
            return False, None

        raw_bytes = self.rfile.read(content_len)
        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
            )
            return False, None
        return True, parsed

    def do_POST(self) -> None:
        cfg = self.server.mcp_config
        if urlparse(self.path).path != cfg.endpoint_path:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        if not self._check_origin_and_auth():
            return

        ok, parsed = self._read_json_payload()
        if not ok:
            return

        is_batch = isinstance(parsed, list)
        messages: List[Any] = parsed if is_batch else [parsed]
        if not messages or not all(isinstance(item, dict) for item in messages):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid JSON-RPC request"}},
            )
            return

        is_initialize = any(item.get("method") == "initialize" for item in messages)
        incoming_sid = (self.headers.get("Mcp-Session-Id") or "").strip()
        active_session: Optional[McpHttpSessionDTO] = None
        if not is_initialize and incoming_sid:
            active_session = self.server.mcp_session_store.validate_and_touch(incoming_sid)
            if active_session is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown or expired Mcp-Session-Id"})
                return

        responses: List[Dict[str, Any]] = []
        negotiated_version = active_session.protocol_version if active_session else cfg.protocol_version
        for item in messages:
            resp = self.server.mcp_message_handler(item)
            if resp is not None:
                responses.append(resp)
                if item.get("method") == "initialize" and isinstance(resp.get("result"), dict):
                    res_ver = resp["result"].get("protocolVersion")
                    if isinstance(res_ver, str) and res_ver:
                        negotiated_version = res_ver

        extra_headers: Dict[str, str] = {"MCP-Protocol-Version": negotiated_version}
        if is_initialize:
            new_sess = self.server.mcp_session_store.create_session(negotiated_version)
            extra_headers["Mcp-Session-Id"] = new_sess.session_id
        elif active_session is not None:
            extra_headers["Mcp-Session-Id"] = active_session.session_id

        if not responses:
            self._send_bytes(HTTPStatus.ACCEPTED, b"", extra_headers=extra_headers)
            return

        accept_header = (self.headers.get("Accept") or "").lower()
        if "text/event-stream" in accept_header:
            self._send_bytes(
                HTTPStatus.OK,
                _format_sse_messages(responses),
                content_type="text/event-stream; charset=utf-8",
                extra_headers=extra_headers,
            )
            return

        payload_out: Any = responses if is_batch else responses[0]
        self._send_json(HTTPStatus.OK, payload_out, extra_headers=extra_headers)


def parse_http_transport_cli_args(
    argv: Sequence[str],
    env: Optional[Dict[str, str]] = None,
) -> Tuple[str, McpHttpTransportConfigDTO]:
    """Zero-cycle CLI/env parser for --transport, --host, --port, --auth-token, --allowed-origins."""
    env_map = dict(os.environ) if env is None else dict(env)
    flag_names = ("--transport", "--host", "--port", "--auth-token", "--allowed-origins")
    values: Dict[str, Optional[str]] = {name: None for name in flag_names}
    it = iter(argv)
    for arg in it:
        for flag in flag_names:
            prefix = f"{flag}="
            if arg.startswith(prefix):
                values[flag] = arg[len(prefix) :]
                break
            if arg == flag:
                values[flag] = next(it, values[flag])
                break

    raw_transport = (
        values["--transport"]
        if values["--transport"] is not None
        else (env_map.get("SYNAPSE_MCP_TRANSPORT", "").strip().lower() or "stdio")
    )
    norm_t = raw_transport.strip().lower()
    if norm_t not in ("stdio", "http"):
        raise ValueError(f"Invalid --transport value: {raw_transport!r} (expected stdio | http)")

    raw_host = values["--host"] if values["--host"] is not None else (env_map.get("SYNAPSE_MCP_HOST", "").strip() or None)
    host = raw_host.strip() if raw_host and raw_host.strip() else DEFAULT_HTTP_HOST

    raw_port = values["--port"] if values["--port"] is not None else (env_map.get("SYNAPSE_MCP_PORT", "").strip() or None)
    port = DEFAULT_HTTP_PORT
    if raw_port is not None:
        try:
            port = int(raw_port.strip())
        except ValueError as exc:
            raise ValueError(f"Invalid --port value: {raw_port!r} (expected integer 0..65535)") from exc
        if not (0 <= port <= 65535):
            raise ValueError(f"Invalid --port value: {port} (expected integer 0..65535)")

    raw_auth = (
        values["--auth-token"]
        if values["--auth-token"] is not None
        else (env_map.get("SYNAPSE_MCP_AUTH_TOKEN", "").strip() or None)
    )
    auth_token = raw_auth.strip() if raw_auth and raw_auth.strip() else None

    raw_origins = (
        values["--allowed-origins"]
        if values["--allowed-origins"] is not None
        else (env_map.get("SYNAPSE_MCP_ALLOWED_ORIGINS", "").strip() or None)
    )
    allowed_origins: Tuple[str, ...] = ()
    if raw_origins is not None:
        allowed_origins = tuple(dict.fromkeys(o.strip() for o in raw_origins.split(",") if o.strip()))

    return norm_t, McpHttpTransportConfigDTO(
        host=host,
        port=port,
        auth_token=auth_token,
        allowed_origins=allowed_origins,
    )


def create_mcp_http_server(
    config: McpHttpTransportConfigDTO,
    message_handler: RpcMessageHandler,
) -> Tuple[ThreadingHTTPServer, McpHttpSessionStore]:
    """Constructs a configured ThreadingHTTPServer bound to (config.host, config.port)."""
    validate_http_transport_security(config)
    store = McpHttpSessionStore(
        ttl_seconds=config.session_ttl_seconds,
        max_sessions=config.max_sessions,
    )
    server = _McpThreadingHttpServer(
        (config.host, config.port),
        _McpStreamableHttpHandler,
        config=config,
        message_handler=message_handler,
        session_store=store,
    )
    return server, store


def run_http_server(
    config: McpHttpTransportConfigDTO,
    message_handler: RpcMessageHandler,
) -> None:
    """Runs the MCP 2025 Streamable HTTP server until interrupted, closing cleanly."""
    server, _ = create_mcp_http_server(config, message_handler)
    bound_host, bound_port = server.server_address[0], server.server_address[1]
    logger.info("Synapse Hub MCP Streamable HTTP listening on http://%s:%s%s", bound_host, bound_port, config.endpoint_path)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        logger.info("Synapse Hub MCP Streamable HTTP stopped by KeyboardInterrupt.")
    finally:
        server.server_close()
