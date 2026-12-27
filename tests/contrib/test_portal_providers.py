# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Portal provider and portability contracts."""
from io import BytesIO
from unittest.mock import MagicMock

from tools.contrib.ui_server import DashboardHTTPHandler
from tools.dashboard import serve_dashboard


def test_provider_controls():
    html = serve_dashboard.generate_dashboard_html({})
    for name in ("ai-provider", "ai-status", "load-history", "share-layout", "load-layout"):
        assert html.count(f'id="{name}"') == 1
    assert "Antigravity" in html and "Codex" in html
    assert "X-Synapse-Portal" in html


def test_portal_origin():
    handler = DashboardHTTPHandler.__new__(DashboardHTTPHandler)
    handler.path = "/api/portal"
    handler.headers = {"Host": "localhost:8088", "Origin": "https://foreign.invalid", "X-Synapse-Portal": "1"}
    handler.rfile = BytesIO()
    handler.wfile = BytesIO()
    handler.send_response = MagicMock()
    handler.send_header = MagicMock()
    handler.end_headers = MagicMock()
    handler.do_POST()
    handler.send_response.assert_called_once_with(403)
