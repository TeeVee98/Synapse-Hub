#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario TDD tests for tools/mcp/mcp_http_transport.py (MCP 2025 Streamable HTTP)."""

from __future__ import annotations

import ast
import http.client
import json
import threading
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import Any, Dict, Optional

import pytest

HUB_ROOT = str(Path(__file__).resolve().parent.parent.parent)


def _echo_rpc_handler(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    method = msg.get("method")
    msg_id = msg.get("id")
    if method == "initialize":
        req_ver = (msg.get("params") or {}).get("protocolVersion") or "2025-06-18"
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"protocolVersion": req_ver, "capabilities": {"tools": {}, "resources": {}, "prompts": {}}},
        }
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Unknown: {method}"}}


def _start_ephemeral_server(config: Any) -> Any:
    from tools.mcp.mcp_http_transport import create_mcp_http_server

    server, store = create_mcp_http_server(config, _echo_rpc_handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    return server, store, thread


def _http_request(
    port: int,
    method: str,
    path: str,
    body: Optional[bytes] = None,
    headers: Optional[Dict[str, str]] = None,
) -> tuple[int, Dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, data
    finally:
        conn.close()


def test_positive_streamable_http_handshake_sse_batch_notification_and_teardown() -> None:
    """Positive: initialize session, JSON & SSE responses, batch RPC, 202 notification, DELETE 204, /healthz."""
    from tools.mcp.mcp_http_transport import McpHttpTransportConfigDTO

    cfg = McpHttpTransportConfigDTO(host="127.0.0.1", port=0)
    server, store, thread = _start_ephemeral_server(cfg)
    try:
        port = server.server_address[1]

        # 1. Initialize -> issues Mcp-Session-Id and MCP-Protocol-Version
        init_body = json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
        ).encode("utf-8")
        status, hdrs, raw = _http_request(
            port,
            "POST",
            "/mcp",
            body=init_body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        assert status == 200
        assert "mcp-session-id" in hdrs
        assert hdrs["mcp-protocol-version"] == "2025-06-18"
        session_id = hdrs["mcp-session-id"]
        assert len(session_id) >= 16
        assert json.loads(raw)["result"]["protocolVersion"] == "2025-06-18"
        assert store.active_count() == 1

        # 2. Notification returns 202 Accepted with empty body
        notif_body = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode("utf-8")
        status, _, raw = _http_request(
            port,
            "POST",
            "/mcp",
            body=notif_body,
            headers={"Content-Type": "application/json", "Mcp-Session-Id": session_id},
        )
        assert status == 202
        assert raw == b""

        # 3. SSE response framing when Accept: text/event-stream
        ping_body = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}).encode("utf-8")
        status, hdrs, raw = _http_request(
            port,
            "POST",
            "/mcp",
            body=ping_body,
            headers={
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "Mcp-Session-Id": session_id,
            },
        )
        assert status == 200
        assert "text/event-stream" in hdrs["content-type"]
        sse_text = raw.decode("utf-8")
        assert "event: message\n" in sse_text
        assert "data: " in sse_text
        data_line = [ln for ln in sse_text.splitlines() if ln.startswith("data: ")][0]
        assert json.loads(data_line[len("data: ") :])["id"] == 2

        # 4. JSON-RPC batch request
        batch_body = json.dumps(
            [
                {"jsonrpc": "2.0", "id": 10, "method": "ping"},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 11, "method": "ping"},
            ]
        ).encode("utf-8")
        status, _, raw = _http_request(
            port,
            "POST",
            "/mcp",
            body=batch_body,
            headers={"Content-Type": "application/json", "Mcp-Session-Id": session_id},
        )
        assert status == 200
        batch_resp = json.loads(raw)
        assert isinstance(batch_resp, list)
        assert [item["id"] for item in batch_resp] == [10, 11]

        # 5. OPTIONS /mcp CORS preflight for trusted loopback Origin
        status, hdrs, _ = _http_request(
            port,
            "OPTIONS",
            "/mcp",
            headers={"Origin": "http://localhost:3000"},
        )
        assert status == 204
        assert hdrs.get("access-control-allow-origin") == "http://localhost:3000"
        assert "POST" in hdrs.get("access-control-allow-methods", "")
        assert "MCP-Protocol-Version" in hdrs.get("access-control-allow-headers", "")

        # 6. /healthz probe
        status, _, raw = _http_request(port, "GET", "/healthz")
        assert status == 200
        health = json.loads(raw)
        assert health["status"] == "ok"
        assert health["transport"] == "streamable-http"
        assert health["active_sessions"] == 1

        # 7. DELETE /mcp terminates session -> 204
        status, _, _ = _http_request(port, "DELETE", "/mcp", headers={"Mcp-Session-Id": session_id})
        assert status == 204
        assert store.active_count() == 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def test_negative_security_auth_origin_payload_cap_and_non_loopback_guard() -> None:
    """Negative / Security: fail-closed non-loopback without auth, 401 auth, 403 Origin, 405 GET, 413 body, 400 JSON."""
    from tools.mcp.mcp_http_transport import (
        McpHttpTransportConfigDTO,
        is_loopback_host,
        validate_http_transport_security,
        validate_origin_header,
    )

    assert is_loopback_host("127.0.0.1") is True
    assert is_loopback_host("localhost") is True
    assert is_loopback_host("::1") is True
    assert is_loopback_host("0.0.0.0") is False

    # Fail-closed non-loopback without strong token
    with pytest.raises(ValueError, match="auth_token"):
        validate_http_transport_security(McpHttpTransportConfigDTO(host="0.0.0.0", port=8765, auth_token=None))
    with pytest.raises(ValueError, match="at least 16"):
        validate_http_transport_security(McpHttpTransportConfigDTO(host="0.0.0.0", port=8765, auth_token="short"))
    validate_http_transport_security(
        McpHttpTransportConfigDTO(host="0.0.0.0", port=8765, auth_token="secret-token-1234567890")
    )

    # Origin allowlist unit checks
    assert validate_origin_header(None, ()) is True
    assert validate_origin_header("http://localhost:3000", ()) is True
    assert validate_origin_header("http://127.0.0.1:8080", ()) is True
    assert validate_origin_header("https://evil.example", ()) is False
    assert validate_origin_header("https://trusted.example", ("https://trusted.example",)) is True

    token = "synapse-bearer-token-0123456789"
    cfg = McpHttpTransportConfigDTO(
        host="127.0.0.1",
        port=0,
        auth_token=token,
        allowed_origins=("https://ide.trusted.local",),
        max_body_bytes=256,
    )
    server, _, thread = _start_ephemeral_server(cfg)
    try:
        port = server.server_address[1]
        ping_body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode("utf-8")

        # Missing Bearer token -> 401
        status, hdrs, _ = _http_request(port, "POST", "/mcp", body=ping_body, headers={"Content-Type": "application/json"})
        assert status == 401
        assert hdrs.get("www-authenticate") == "Bearer"

        # Wrong Bearer token -> 401
        status, _, _ = _http_request(
            port,
            "POST",
            "/mcp",
            body=ping_body,
            headers={"Content-Type": "application/json", "Authorization": "Bearer wrong-token-00000000"},
        )
        assert status == 401

        # Untrusted Origin -> 403 DNS rebinding defense
        status, _, _ = _http_request(
            port,
            "POST",
            "/mcp",
            body=ping_body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
                "Origin": "https://evil.attacker.example",
            },
        )
        assert status == 403

        # Spoofed non-loopback Host header -> 403 DNS rebinding defense
        status, _, _ = _http_request(
            port,
            "POST",
            "/mcp",
            body=ping_body,
            headers={
                "Host": "evil.attacker.example:8765",
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
        )
        assert status == 403

        # Unsupported inbound MCP-Protocol-Version header -> 400 Bad Request
        status, _, _ = _http_request(
            port,
            "POST",
            "/mcp",
            body=ping_body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
                "MCP-Protocol-Version": "1999-01-01",
            },
        )
        assert status == 400

        # Valid inbound MCP-Protocol-Version header + allowed Origin -> 200 with CORS headers
        status, hdrs, _ = _http_request(
            port,
            "POST",
            "/mcp",
            body=ping_body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
                "Origin": "https://ide.trusted.local",
                "MCP-Protocol-Version": "2025-06-18",
            },
        )
        assert status == 200
        assert hdrs.get("access-control-allow-origin") == "https://ide.trusted.local"

        # Wrong Content-Type -> 415
        status, _, _ = _http_request(
            port,
            "POST",
            "/mcp",
            body=ping_body,
            headers={"Content-Type": "text/plain", "Authorization": f"Bearer {token}"},
        )
        assert status == 415

        # Oversized body (> 256 bytes) -> 413
        big_body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"x": "A" * 400}}).encode("utf-8")
        status, _, _ = _http_request(
            port,
            "POST",
            "/mcp",
            body=big_body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        )
        assert status == 413

        # Malformed JSON -> 400 with JSON-RPC -32700
        status, _, raw = _http_request(
            port,
            "POST",
            "/mcp",
            body=b"{not-json",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        )
        assert status == 400
        assert json.loads(raw)["error"]["code"] == -32700

        # GET /mcp -> 405 Method Not Allowed with Allow: POST, DELETE
        status, hdrs, _ = _http_request(
            port,
            "GET",
            "/mcp",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert status == 405
        assert "POST" in hdrs.get("allow", "") and "DELETE" in hdrs.get("allow", "")

        # Unknown path -> 404
        status, _, _ = _http_request(port, "POST", "/unknown", body=ping_body, headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
        assert status == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def test_boundary_session_ttl_expiry_capacity_eviction_and_unknown_session_404() -> None:
    """Boundary: expired sessions return 404, max_sessions evicts oldest, invalid config fails closed."""
    from tools.mcp.mcp_http_transport import (
        McpHttpSessionStore,
        McpHttpTransportConfigDTO,
        validate_http_transport_security,
    )

    now_clock = [100.0]
    store = McpHttpSessionStore(ttl_seconds=5.0, max_sessions=2, clock=lambda: now_clock[0])
    s1 = store.create_session("2025-06-18")
    now_clock[0] += 1.0
    s2 = store.create_session("2025-06-18")
    now_clock[0] += 1.0
    s3 = store.create_session("2025-06-18")
    # Capacity=2 evicted oldest s1
    assert store.active_count() == 2
    assert store.validate_and_touch(s1.session_id) is None
    assert store.validate_and_touch(s2.session_id) is not None
    assert store.validate_and_touch(s3.session_id) is not None

    # Advance deterministic clock past TTL expiration (zero static sleep)
    now_clock[0] += 6.0
    assert store.validate_and_touch(s2.session_id) is None
    assert store.active_count() == 0

    # Invalid config boundaries
    with pytest.raises(ValueError, match="port"):
        validate_http_transport_security(McpHttpTransportConfigDTO(port=70000))
    with pytest.raises(ValueError, match="max_body_bytes"):
        validate_http_transport_security(McpHttpTransportConfigDTO(max_body_bytes=64))
    with pytest.raises(ValueError, match="endpoint_path"):
        validate_http_transport_security(McpHttpTransportConfigDTO(endpoint_path="no-leading-slash"))

    # Live HTTP unknown session ID returns 404
    cfg = McpHttpTransportConfigDTO(host="127.0.0.1", port=0)
    server, _, thread = _start_ephemeral_server(cfg)
    try:
        port = server.server_address[1]
        ping_body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode("utf-8")
        status, _, _ = _http_request(
            port,
            "POST",
            "/mcp",
            body=ping_body,
            headers={"Content-Type": "application/json", "Mcp-Session-Id": "nonexistent-session-id"},
        )
        assert status == 404

        status, _, _ = _http_request(port, "DELETE", "/mcp", headers={"Mcp-Session-Id": "nonexistent-session-id"})
        assert status == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)


def test_resilience_dto_immutability_concurrent_requests_and_zero_cycle() -> None:
    """Resilience / Contract: frozen DTOs, concurrent threaded requests, and zero import of mcp_server."""
    from tools.mcp.mcp_http_transport import McpHttpSessionDTO, McpHttpTransportConfigDTO

    cfg = McpHttpTransportConfigDTO()
    assert cfg.host == "127.0.0.1"
    assert cfg.port == 8765
    assert cfg.endpoint_path == "/mcp"
    sess = McpHttpSessionDTO("sid", "2025-06-18", 1.0, 1.0)
    for immutable_dto, field_name in ((cfg, "host"), (sess, "session_id")):
        with pytest.raises(FrozenInstanceError):
            setattr(immutable_dto, field_name, "mutated")

    live_cfg = McpHttpTransportConfigDTO(host="127.0.0.1", port=0)
    server, _, thread = _start_ephemeral_server(live_cfg)
    try:
        port = server.server_address[1]
        results: list[int] = []
        lock = threading.Lock()

        def _worker(req_id: int) -> None:
            body = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": "ping"}).encode("utf-8")
            st, _, raw = _http_request(port, "POST", "/mcp", body=body, headers={"Content-Type": "application/json"})
            assert st == 200
            assert json.loads(raw)["id"] == req_id
            with lock:
                results.append(req_id)

        workers = [threading.Thread(target=_worker, args=(i,)) for i in range(6)]
        for w in workers:
            w.start()
        for w in workers:
            w.join(timeout=5.0)
        assert sorted(results) == list(range(6))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)

    src_path = Path(HUB_ROOT) / "tools" / "mcp" / "mcp_http_transport.py"
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "mcp_server" not in alias.name
        elif isinstance(node, ast.ImportFrom):
            assert "mcp_server" not in (node.module or "")


def test_rejection_close_positive_negative_boundary_cli_resilience():
    import secrets
    from tools.mcp.mcp_http_transport import McpHttpTransportConfigDTO

    token = secrets.token_hex(20)
    cfg = McpHttpTransportConfigDTO(port=0, auth_token=token, max_body_bytes=128)
    server, store, thread = _start_ephemeral_server(cfg)
    base = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
    try:
        ping = json.dumps({"id": 1, "method": "ping", "jsonrpc": "2.0"}).encode()
        for headers, body, expected in [
            (base, ping, 200),
            ({**base, "Authorization": "Bearer " + secrets.token_hex(20)}, ping, 401),
            ({}, b"", 401),
            ({**base, "Origin": "https://invalid.example"}, ping, 403),
            (base, b"x" * 129, 413),
            ({**base, "Content-Type": "text/plain"}, ping, 415),
        ]:
            status, response_headers, raw = _http_request(server.server_address[1], "POST", "/mcp", body, headers)
            assert status == expected
            assert len(raw) == int(response_headers["content-length"])
            if expected == 401:
                assert response_headers["www-authenticate"] == "Bearer"
            if expected != 200:
                assert response_headers["connection"] == "close"
                assert "error" in json.loads(raw)
        assert store.active_count() == 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert not thread.is_alive()


def test_rejection_close_bounded_drain():
    import socket
    from unittest.mock import Mock
    from tools.mcp.mcp_http_transport import _McpStreamableHttpHandler

    handler = object.__new__(_McpStreamableHttpHandler)
    handler.connection = Mock()
    handler.connection.recv.side_effect = [b"body", b""]
    handler._finish_rejected_post()
    handler.connection.shutdown.assert_called_once_with(socket.SHUT_WR)
    assert handler.connection.recv.call_count == 2
    assert 0 < handler.connection.settimeout.call_args.args[0] <= 0.25
    handler.connection = Mock()
    handler.connection.recv.return_value = b"a" * 8192
    handler._finish_rejected_post()
    assert handler.connection.recv.call_count == 8
    handler.connection.recv.assert_called_with(8192)
    handler.connection = Mock()
    handler.connection.recv.side_effect = TimeoutError("client withheld body")
    handler._finish_rejected_post()
    handler.connection.recv.assert_called_once()


def test_rejection_close_only_for_failed_posts():
    from unittest.mock import Mock
    from tools.mcp.mcp_http_transport import _McpStreamableHttpHandler

    for method, code in (("POST", 400), ("GET", 400), ("POST", 200)):
        handler = object.__new__(_McpStreamableHttpHandler)
        handler.command = method
        handler.headers = {}
        handler.close_connection = False
        handler.server = Mock()
        handler.send_header = Mock()
        handler.send_response = Mock()
        handler.end_headers = Mock()
        handler.wfile = Mock()
        handler._finish_rejected_post = Mock()
        handler._send_bytes(code, b"response")
        handler.wfile.write.assert_called_once_with(b"response")
        if method == "POST" and code == 400:
            assert handler.close_connection is True
            handler._finish_rejected_post.assert_called_once()
        else:
            assert handler.close_connection is False
            handler._finish_rejected_post.assert_not_called()
