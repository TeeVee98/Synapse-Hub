#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

from tools.security.asvs_auditor import (
    ASVS_CHAPTERS,
    ASVS_REQUIREMENTS,
    generate_asvs_checklist_markdown,
    run_asvs_audit,
    ASVSProbeRunner,
)


def test_asvs_chapters_and_requirements():
    assert len(ASVS_CHAPTERS) == 14
    assert "V1" in ASVS_CHAPTERS
    assert "V14" in ASVS_CHAPTERS
    assert len(ASVS_REQUIREMENTS) >= 25

    # Verify each requirement has mandatory attributes
    for r in ASVS_REQUIREMENTS:
        assert "id" in r
        assert "chapter" in r
        assert "level" in r
        assert r["level"] in (1, 2, 3)
        assert "cwe" in r
        assert "desc" in r


def test_generate_asvs_checklist_markdown():
    md = generate_asvs_checklist_markdown(level=1)
    assert "# OWASP ASVS 4.0.3 Verification Checklist (Level 1)" in md
    assert "Chapter V1:" in md
    assert "V14.4.1" in md

    md_v14 = generate_asvs_checklist_markdown(level=1, chapter="V14")
    assert "Chapter V14:" in md_v14
    assert "Chapter V1:" not in md_v14


def test_run_asvs_audit_offline():
    report = run_asvs_audit(target_url=None, level=1)
    assert report["asvs_version"] == "4.0.3"
    assert report["level"] == 1
    assert report["summary"]["total_requirements"] > 0
    assert report["summary"]["manual_required"] > 0
    assert len(report["requirements"]) == report["summary"]["total_requirements"]


def test_asvs_probe_evaluations_mock():
    runner = ASVSProbeRunner("https://example.com")
    runner.headers_observed = {
        "strict-transport-security": "max-age=31536000; includeSubDomains",
        "content-security-policy": "default-src 'self'",
        "x-frame-options": "DENY",
        "x-content-type-options": "nosniff",
        "referrer-policy": "strict-origin-when-cross-origin",
    }
    runner.cookies_observed = ["session_id=xyz; Secure; HttpOnly; SameSite=Strict"]
    evals = runner.evaluate_asvs_controls()

    assert evals["V9.1.1"]["status"] == "PASS"
    assert evals["V9.2.1"]["status"] == "PASS"
    assert evals["V14.4.1"]["status"] == "PASS"
    assert evals["V14.4.2"]["status"] == "PASS"
    assert evals["V14.4.3"]["status"] == "PASS"
    assert evals["V14.4.4"]["status"] == "PASS"
    assert evals["V3.4.1"]["status"] == "PASS"
    assert evals["V3.4.2"]["status"] == "PASS"
    assert evals["V3.4.3"]["status"] == "PASS"
    assert evals["V7.1.1"]["status"] == "PASS"


def test_asvs_probe_evaluations_fail_mock():
    runner = ASVSProbeRunner("http://insecure-site.example")
    runner.headers_observed = {}
    runner.verbose_error_detected = True
    runner.cors_vulnerable = True

    evals = runner.evaluate_asvs_controls()
    assert evals["V9.1.1"]["status"] == "FAIL"
    assert evals["V9.2.1"]["status"] == "FAIL"
    assert evals["V14.4.1"]["status"] == "FAIL"
    assert evals["V14.5.1"]["status"] == "FAIL"
    assert evals["V7.1.1"]["status"] == "FAIL"


def test_asvs_execute_probe_mocked_responses_and_cli(tmp_path, monkeypatch, capsys):
    """Covers execute_probe (200, HTTPError, connection error, CORS reflection/error) and main() CLI."""
    import email.message
    import json
    import sys
    import urllib.error
    from unittest.mock import patch
    import tools.security.asvs_auditor as mod

    class _FakeResp:
        def __init__(self, code, headers_dict, body_bytes=b"ok"):
            self._code = code
            self.headers = email.message.Message()
            for k, v in headers_dict.items():
                self.headers[k] = v
            self._body = body_bytes

        def getcode(self):
            return self._code

        def read(self, _n=-1):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    # 1. Positive + CORS vulnerable + verbose stacktrace body
    calls = [
        _FakeResp(
            200,
            {
                "Strict-Transport-Security": "max-age=31536000",
                "Content-Security-Policy": "default-src 'self'",
                "X-Frame-Options": "DENY",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Set-Cookie": "sid=1; Secure; HttpOnly; SameSite=Lax",
            },
            b"Internal java.sql.SQLException stacktrace",
        ),
        _FakeResp(
            200,
            {
                "Access-Control-Allow-Origin": "https://untrusted-attacker-domain.example",
                "Access-Control-Allow-Credentials": "true",
            },
        ),
    ]
    with patch("urllib.request.urlopen", side_effect=calls):
        res = mod.run_asvs_audit("https://secure.example.com", level=1, chapter="V14")
    assert res["summary"]["total_requirements"] > 0
    assert res["summary"]["passed"] >= 1
    assert res["summary"]["failed"] >= 1

    # 2. HTTPError on first probe + exception on CORS probe -> WARN V14.5.1
    hdrs = email.message.Message()
    hdrs["X-Content-Type-Options"] = "nosniff"
    http_err = urllib.error.HTTPError("https://err.example", 403, "Forbidden", hdrs, None)
    with patch("urllib.request.urlopen", side_effect=[http_err, OSError("cors refused")]):
        runner = ASVSProbeRunner("https://err.example")
        ev = runner.execute_probe()
    assert ev["V14.5.1"]["status"] == "WARN"
    assert ev["V3.4.1"]["status"] == "NOT_APPLICABLE"

    # 3. Connection failure returns error dict cleanly
    with patch("urllib.request.urlopen", side_effect=OSError("dns down")):
        err_res = ASVSProbeRunner("https://offline.example").execute_probe()
    assert "error" in err_res

    # 4. CLI: --export-checklist, --json, text scorecard, and --gate-score failure
    md_out = tmp_path / "asvs.md"
    monkeypatch.setattr(sys, "argv", ["asvs_auditor.py", "--level", "1", "--export-checklist", str(md_out)])
    assert mod.main() == 0
    assert md_out.is_file() and "OWASP ASVS" in md_out.read_text(encoding="utf-8")

    json_out = tmp_path / "asvs.json"
    monkeypatch.setattr(sys, "argv", ["asvs_auditor.py", "--level", "1", "--json", str(json_out)])
    assert mod.main() == 0
    assert json.loads(json_out.read_text(encoding="utf-8"))["asvs_version"] == "4.0.3"

    with patch.object(mod, "run_asvs_audit", return_value={
        "asvs_version": "4.0.3",
        "target_url": "https://demo.example",
        "level": 1,
        "compliance_score_pct": 50.0,
        "summary": {"total_requirements": 2, "passed": 1, "failed": 1, "not_applicable": 0, "manual_required": 0},
        "requirements": [
            {"id": "V9.1.1", "level": 1, "desc": "TLS", "status": "PASS", "evidence": "ok"},
            {"id": "V9.2.1", "level": 1, "desc": "HSTS", "status": "FAIL", "evidence": "missing"},
        ],
    }):
        monkeypatch.setattr(sys, "argv", ["asvs_auditor.py", "--probe", "https://demo.example", "--gate-score", "80"])
        assert mod.main() == 1
        out = capsys.readouterr().out
        assert "SYNAPSE HUB" in out and "[PASS]" in out and "[FAIL]" in out
