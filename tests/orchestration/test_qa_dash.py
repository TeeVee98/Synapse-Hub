# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario verification suite for M36 Quality Command Center dashboard."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import http.client
import json
from pathlib import Path
import threading
import time

import pytest

from tools.orchestration import qa_platform, qa_routes
from tools.orchestration.qa_service import SharedEvidenceService, canonical_digest, sign_event
from tools.orchestration.qa_view import QualityQuery, build_service_quality_view

SVC_KEY = bytes.fromhex("11" * 32)
SESS_SECRET = bytes.fromhex("55" * 32)
ALICE_KEY = bytes.fromhex("22" * 32)
BOB_KEY = bytes.fromhex("33" * 32)
CAROL_KEY = bytes.fromhex("44" * 32)


def _dash():
    from tools.dashboard import serve_dashboard
    assert hasattr(serve_dashboard, "DashboardResult"), "Missing DashboardResult contract"
    assert hasattr(serve_dashboard, "render_quality_command_center_html"), "Missing command center renderer"
    assert hasattr(serve_dashboard, "create_quality_dashboard_server"), "Missing read-only dashboard server"
    assert hasattr(serve_dashboard, "issue_dashboard_token"), "Missing dashboard token issuer"
    return serve_dashboard


def _append(svc: SharedEvidenceService, project: str, event_id: str, kind: str, producer: str, key_id: str, key: bytes, payload: dict, recorded_utc: str) -> None:
    dig = canonical_digest(payload)
    sig = sign_event(key, project, event_id, kind, 2, producer, key_id, dig)
    svc.append(project, event_id, kind, 2, producer, key_id, payload, sig, recorded_utc=recorded_utc)


def _seed_service(tmp_path: Path) -> SharedEvidenceService:
    svc = SharedEvidenceService(tmp_path / "svc", service_key=SVC_KEY)
    svc.register_principal("alpha", "alice", "writer", "ak1", ALICE_KEY)
    svc.register_principal("alpha", "carol", "reader", "ck1", CAROL_KEY)
    svc.register_principal("beta", "bob", "writer", "bk1", BOB_KEY)
    for i in range(3):
        _append(
            svc,
            "alpha",
            f"ev-a-{i}",
            "run_summary",
            "alice",
            "ak1",
            ALICE_KEY,
            {
                "run_id": f"run-{i:03d}",
                "build": f"<script>window.__xss={i}</script>b-{i}",
                "branch": "main",
                "engine": "pytest" if i % 2 == 0 else "playwright",
                "recorded_utc": f"2026-12-22T10:0{i}:00Z",
                "cases": [
                    {
                        "case_id": f"c-{i}-1",
                        "name": f'test_<img src=x onerror="window.__xss=9">_{i}',
                        "status": "failed" if i == 0 else "passed",
                        "duration_ms": 100 + i * 10,
                        "category": "product" if i == 0 else None,
                        "issue_key": "QA-77" if i == 0 else None,
                        "decision": "block" if i == 0 else None,
                    }
                ],
            },
            f"2026-12-22T10:0{i}:00Z",
        )
    _append(
        svc,
        "beta",
        "ev-b-0",
        "run_summary",
        "bob",
        "bk1",
        BOB_KEY,
        {
            "run_id": "beta-run-0",
            "build": "bb-0",
            "branch": "main",
            "engine": "pytest",
            "recorded_utc": "2026-12-22T10:05:00Z",
            "cases": [{"case_id": "beta-c1", "name": "test_beta_private", "status": "failed", "duration_ms": 20}],
        },
        "2026-12-22T10:05:00Z",
    )
    return svc


def _http(port: int, method: str, path: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], str]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, headers=headers or {})
        resp = conn.getresponse()
        body = resp.read().decode("utf-8")
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, body
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 1. POSITIVE: Reconciled HTML, escaping, authenticated APIs & deep links
# ---------------------------------------------------------------------------


def test_positive_dashboard_render_escaping_and_authenticated_server(tmp_path: Path) -> None:
    dash = _dash()
    res = dash.DashboardResult(watermark="3", authorized=True, case_count=3, project="alpha", stale=False)
    with pytest.raises(FrozenInstanceError):
        res.authorized = False  # type: ignore[misc]

    svc = _seed_service(tmp_path)
    server = None
    thread = None
    try:
        view = build_service_quality_view(
            svc, project="alpha", principal="alice", key_id="ak1", key=ALICE_KEY,
            query=QualityQuery(project="alpha", page=1, page_size=2),
            max_staleness_s=60,
            now=time.mktime(time.strptime("2026-12-22T11:00:00Z", "%Y-%m-%dT%H:%M:%SZ")) - time.timezone,
        )
        html = dash.render_quality_command_center_html(view)
        assert "<!DOCTYPE html>" in html
        assert 'data-stale="true"' in html
        assert "<script>window.__xss=" not in html
        assert "&lt;script&gt;" in html
        assert "@media" in html
        assert ":focus-visible" in html
        assert "prefers-reduced-motion: reduce" in html
        assert 'role="main"' in html or "<main" in html
        assert 'role="status"' in html
        assert "missing" in html.lower()
        assert "beta-run-0" not in html
        assert "QA-77" in html

        server, _app = dash.create_quality_dashboard_server(svc, session_secret=SESS_SECRET, max_staleness_s=60)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        alice_tok = dash.issue_dashboard_token(SESS_SECRET, "alpha", "alice", "ak1", ALICE_KEY)
        status, hdrs, body = _http(port, "GET", "/api/v1/projects/alpha/overview?page=1&page_size=2", {"Authorization": f"Bearer {alice_tok}"})
        assert status == 200
        assert hdrs.get("x-content-type-options") == "nosniff"
        assert hdrs.get("x-frame-options") == "DENY"
        assert "content-security-policy" in hdrs
        data = json.loads(body)
        assert data["project"] == "alpha"
        assert data["total_cases"] == 3
        assert len(data["runs"]) == 2
        assert data["watermark"] == "3"

        # HTML deep links
        st_ov, _, html_ov = _http(port, "GET", f"/projects/alpha/overview?token={alice_tok}")
        assert st_ov == 200 and "run-000" in html_ov and "beta-run-0" not in html_ov
        st_run, _, body_run = _http(port, "GET", f"/api/v1/projects/alpha/runs/run-000?token={alice_tok}")
        assert st_run == 200 and json.loads(body_run)["run_id"] == "run-000"
        st_case, _, body_case = _http(port, "GET", f"/api/v1/projects/alpha/cases/c-0-1?token={alice_tok}")
        assert st_case == 200 and "QA-77" in json.loads(body_case)["issue_keys"]
        st_case_html, _, html_case = _http(port, "GET", f"/projects/alpha/cases/c-0-1?token={alice_tok}")
        assert st_case_html == 200 and "c-0-1" in html_case and "<img src=x onerror=" not in html_case
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=3)
        svc.close()


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Non-loopback host, write verbs, unauth, cross-project & revocation
# ---------------------------------------------------------------------------


def test_negative_read_only_auth_cross_project_and_revocation(tmp_path: Path) -> None:
    dash = _dash()
    svc = _seed_service(tmp_path)
    server = None
    thread = None
    try:
        with pytest.raises(ValueError):
            dash.create_quality_dashboard_server(svc, host="0.0.0.0", session_secret=SESS_SECRET)

        server, _app = dash.create_quality_dashboard_server(svc, session_secret=SESS_SECRET)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        # Write verbs strictly forbidden (read-only dashboard)
        for verb in ("POST", "PUT", "DELETE", "PATCH"):
            st, _, _ = _http(port, verb, "/api/v1/projects/alpha/overview")
            assert st == 405

        # Missing or malformed token -> 401
        st, _, _ = _http(port, "GET", "/api/v1/projects/alpha/overview")
        assert st == 401
        st, _, _ = _http(port, "GET", "/api/v1/projects/alpha/overview", {"Authorization": "Bearer invalid.tok"})
        assert st == 401

        # Cross-project token denied with zero rows
        bob_tok = dash.issue_dashboard_token(SESS_SECRET, "beta", "bob", "bk1", BOB_KEY)
        st, _, body = _http(port, "GET", "/api/v1/projects/alpha/overview", {"Authorization": f"Bearer {bob_tok}"})
        assert st == 403 and "run-000" not in body
        st, _, body = _http(port, "GET", f"/projects/alpha/cases/c-0-1?token={bob_tok}")
        assert st == 403 and "c-0-1" not in body

        # Revocation takes effect immediately even with unexpired token
        carol_tok = dash.issue_dashboard_token(SESS_SECRET, "alpha", "carol", "ck1", CAROL_KEY)
        st_ok, _, _ = _http(port, "GET", f"/projects/alpha/cases/c-0-1?token={carol_tok}")
        assert st_ok == 200
        svc.revoke_principal("alpha", "carol")
        st_rev, _, body_rev = _http(port, "GET", f"/projects/alpha/cases/c-0-1?token={carol_tok}")
        assert st_rev == 403 and "c-0-1" not in body_rev and "run-000" not in body_rev
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=3)
        svc.close()


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Local offline mode, pagination & empty project
# ---------------------------------------------------------------------------


def test_boundary_local_offline_empty_and_pagination(tmp_path: Path) -> None:
    dash = _dash()
    server, _app = dash.create_quality_dashboard_server(root=tmp_path)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        st, _, html = _http(port, "GET", "/")
        assert st == 200
        assert 'data-stale="true"' in html
        assert "0" in html
        assert not (tmp_path / ".synapse").exists()
        st_api, _, body = _http(port, "GET", "/api/v1/projects/local/overview")
        assert st_api == 200
        payload = json.loads(body)
        assert payload["total_cases"] == 0
        assert payload["stale"] is True
        assert payload["incomplete"] == 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


# ---------------------------------------------------------------------------
# 4. CLI CONTRACT: qa dashboard --json, --export, read-only & invalid args
# ---------------------------------------------------------------------------


def test_cli_qa_dashboard_json_export_and_invalid_args(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _dash()
    monkeypatch.chdir(tmp_path)
    rc = qa_platform.main(["dashboard", "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["authorized"] is True
    assert out["case_count"] == 0
    assert out["mode"] == "local"
    assert not (tmp_path / ".synapse").exists()
    assert qa_routes.route_contract()["dashboard"]["read_only"] is True

    export_file = tmp_path / "cmd-center.html"
    rc2 = qa_platform.main(["dashboard", "--export", str(export_file), "--json"])
    assert rc2 == 0
    out2 = json.loads(capsys.readouterr().out)
    assert export_file.is_file()
    assert "<!DOCTYPE html>" in export_file.read_text(encoding="utf-8")
    assert out2["html_path"] == str(export_file.resolve())

    # Invalid pagination rejected with exit 2
    assert qa_platform.main(["dashboard", "--page", "0", "--json"]) == 2
    capsys.readouterr()
    assert qa_platform.main(["dashboard", "--page-size", "0", "--json"]) == 2
    capsys.readouterr()
    assert qa_platform.main(["dashboard", "--max-staleness", "0", "--json"]) == 2
    capsys.readouterr()


def test_qa_dashboard_service_binding_defaults_and_nested_export(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kill mutants across default args, max_staleness boundary, project binding, and nested export dirs."""
    from types import SimpleNamespace
    from tools.orchestration import qa_sync

    # Direct route call with omitted attributes uses page=1 default
    empty_ws = tmp_path / "empty_ws"
    empty_ws.mkdir()
    payload, rc = qa_routes.run_dashboard(SimpleNamespace(), empty_ws)
    assert rc == 0 and payload["view"]["pagination"]["page"] == 1
    assert payload["mode"] == "local" and payload["project"] == "local"

    # Explicit project name on unbound workspace stays local and preserves project label
    monkeypatch.chdir(empty_ws)
    monkeypatch.delenv("SYNAPSE_QA_SYNC_KEY", raising=False)
    monkeypatch.delenv("SYNAPSE_QA_KEY", raising=False)
    monkeypatch.delenv("SYNAPSE_QA_SERVICE_KEY", raising=False)
    assert qa_platform.main(["dashboard", "--project", "custom-local", "--json"]) == 0
    custom_out = json.loads(capsys.readouterr().out)
    assert custom_out["project"] == "custom-local" and custom_out["mode"] == "local"

    # Nested export path creates missing parent directories cleanly
    nested_html = empty_ws / "nested" / "sub" / "report.html"
    assert qa_platform.main(["dashboard", "--export", str(nested_html), "--json"]) == 0
    capsys.readouterr()
    assert nested_html.is_file() and "<!DOCTYPE html>" in nested_html.read_text(encoding="utf-8")

    # Bound workspace switches to service mode only when project matches and signing key is present
    svc = _seed_service(tmp_path)
    try:
        qa_sync.bind_project(empty_ws, "alpha", tmp_path / "svc", "alice", "ak1")
        # Bound without env keys stays local (never fails or crashes)
        assert qa_platform.main(["dashboard", "--json"]) == 0
        no_key_out = json.loads(capsys.readouterr().out)
        assert no_key_out["mode"] == "local"

        # Bound with only SYNAPSE_QA_SYNC_KEY uses service mode for implicit & matching project
        monkeypatch.setenv("SYNAPSE_QA_SYNC_KEY", ALICE_KEY.hex())
        monkeypatch.setenv("SYNAPSE_QA_SERVICE_KEY", SVC_KEY.hex())
        assert qa_platform.main(["dashboard", "--json"]) == 0
        svc_out = json.loads(capsys.readouterr().out)
        assert svc_out["mode"] == "service" and svc_out["project"] == "alpha" and svc_out["case_count"] == 3

        assert qa_platform.main(["dashboard", "--project", "alpha", "--json"]) == 0
        svc_match = json.loads(capsys.readouterr().out)
        assert svc_match["mode"] == "service" and svc_match["project"] == "alpha" and svc_match["case_count"] == 3

        # Mismatched project does not query alpha binding
        assert qa_platform.main(["dashboard", "--project", "beta", "--json"]) == 0
        mismatch = json.loads(capsys.readouterr().out)
        assert mismatch["mode"] == "local" and mismatch["project"] == "beta" and mismatch["case_count"] == 0
    finally:
        svc.close()
