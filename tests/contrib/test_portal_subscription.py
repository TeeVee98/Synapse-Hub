# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Local-only transport, safe CLI inputs and evidence regression tests."""
import json
import subprocess
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tools.computer_use import planner_cli
from tools.core import cu_payload
from tools.dashboard import _portal_diagnosis as diagnosis
from tools.dashboard import _portal_history as history
from tools.dashboard import _portal_providers as providers
from tools.dashboard import _portal_views as views


def request(data, **headers):
    body = json.dumps(data).encode()
    default = {"Host": "127.0.0.1:8088", "Origin": "http://127.0.0.1:8088",
               "X-Synapse-Portal": "1", "Content-Length": str(len(body))}
    send = Mock()
    handler = SimpleNamespace(headers={**default, **headers}, client_address=("127.0.0.1", 44),
                              rfile=BytesIO(body), _send_portal_json=send)
    providers.handle(handler, ".")
    send.assert_called_once()
    return send.call_args.args


def question(**kwargs):
    return {"op": "ask", "provider": "codex_cli", "preview": True, "message": "Analyze failures", **kwargs}


@pytest.mark.parametrize("payload", [None, {}, [], question(provider=[]), question(provider="host_mcp"),
                                     question(message=None), question(preview=False), question(message="a" * 901)])
def test_reject_invalid_request(payload, monkeypatch):
    dispatch = Mock()
    monkeypatch.setattr(providers, "_dispatch", dispatch)
    assert request(payload)[0] == 400
    dispatch.assert_not_called()


def test_reject_remote_or_oversize():
    assert request(question(), **{"X-Synapse-Portal": "0"})[0] == 403
    assert request(question(), Host="remote.invalid", Origin="http://remote.invalid")[0] == 403
    assert request(question(), **{"Content-Length": "65537"})[0] == 400
    assert request(question(), **{"Content-Length": "invalid"})[0] == 400


def test_subscription_rejects_api_key_and_unknown_login(monkeypatch):
    monkeypatch.setattr(planner_cli, "discover_subscription_cli_backends", lambda: {"codex_cli": "/codex"})
    run = Mock(return_value=subprocess.CompletedProcess([], 0, "Logged in with API key", ""))
    monkeypatch.setattr(providers, "_invoke", run)
    assert request(question()) == (200, {"state": "login_required"})
    run.assert_called_once_with(["/codex", "login", "status"])
    assert request(question(provider="agy_cli"))[1] == {"state": "not_installed"}


def test_cli_no_action_redaction_and_quota(monkeypatch, tmp_path):
    from tools.dashboard import serve_dashboard
    report = {"test_suite_summary": {"total_passed": 91, "secret": "redacted", "total_skipped": "secret"},
              "quality_series": [], "target": str(tmp_path)}
    monkeypatch.setattr(serve_dashboard, "collect_hub_telemetry", lambda *a, **kw: report)
    monkeypatch.setattr(planner_cli, "discover_subscription_cli_backends", lambda: {"codex_cli": "/codex"})
    login = subprocess.CompletedProcess([], 0, "", "Logged in using ChatGPT")
    reply = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "91 passed"}})
    run = Mock(side_effect=[login, subprocess.CompletedProcess([], 0, reply, ""),
                            login, subprocess.CompletedProcess([], 1, "", "quota exceeded: redacted")])
    monkeypatch.setattr(providers, "_invoke", run)
    code, result = request(question(context=[None, "redacted", "a", "b", "c", "d"]))
    assert code == 200 and result["reply"] == "91 passed"
    assert result["action"] is None and result["job"] == {}
    args, prompt, timeout = run.call_args.args
    assert "read-only" in args and "shell_tool" in args and args[-1] == "-"
    assert timeout <= 60 and "91" in prompt and "secret" not in prompt
    assert "redacted" not in prompt and str(tmp_path) not in prompt
    assert request(question())[1] == {"state": "quota_exhausted"}
    assert run.call_count == 4


def test_healthy_session_after_timeout(monkeypatch):
    monkeypatch.setattr(providers, "_dispatch", Mock(side_effect=[subprocess.TimeoutExpired("cli", 30), {"state": "ready"}]))
    assert request(question())[1] == {"state": "timeout"}
    assert request(question(op="status"))[1] == {"state": "ready"}


def test_quota_windows():
    payload = {"status": "SUCCESS", "command": {"data": {"groups": [
        {"name": "Gemini", "buckets": [{"window": "weekly", "remaining_fraction": v} for v in [0.545, -1, None, True]]}
    ]}}}
    assert providers._limits(json.dumps(payload)) == [{"group": "Gemini", "window": "weekly", "remaining": 54.5}]


def test_clue_consistency_and_time_window(tmp_path):
    path = tmp_path / "reports/junit_test_report.xml"
    path.parent.mkdir()
    path.write_text('<testsuite timestamp="2026-12-18T12:00:00"><testcase name="private">'
                    '<failure message="Byte mismatch in wheel"/></testcase></testsuite>')
    assert not diagnosis.evidence(tmp_path, 1, "2026-12-19T12:00:00")
    assert not diagnosis.evidence(tmp_path, 1, "2026-12-18T11:59:54")
    for stamp in ("2026-12-18T11:59:55", "2026-12-18T14:00:00", "2026-12-18T12:00:00"):
        assert diagnosis.evidence(tmp_path, 1, stamp) == {"causes": {"package": 1}, "clues": {"wheel": 1}}
    row = dict(timestamp="2026-12-18T12:00:00", passed=1, failed=1, skipped=0, causes={"package": 1})
    for clues in ({"private": 1}, {"wheel": 2}, {"wheel": False}, {"process": 1}):
        assert history._quality_point(dict(row, clues=clues)) == row
    valid = dict(row, clues={"wheel": 1})
    assert history._quality_point(valid) == valid


def test_script_package_parity_and_limit(tmp_path):
    bundle = tmp_path / "assets/theme/theme-bundle.json"
    bundle.parent.mkdir(parents=True)
    script = tmp_path / "tools/portal.js"
    script.parent.mkdir()
    for source in (views.SCRIPT, "a" * 131073):
        script.write_text(source, encoding="utf-8")
        manifest = {}
        cu_payload._embed_portal_art(bundle, manifest)
        bundle.write_text(json.dumps(manifest))
        script.rename(tmp_path / ("saved-" + str(len(source))))
        if source == views.SCRIPT:
            assert views.load_script(tmp_path) == source
        else:
            with pytest.raises(ValueError, match="exceeds"):
                views.load_script(tmp_path)


def test_clue_consistency_for_same_category_and_generic_errors():
    assert diagnosis.signatures(["tarball"]) == {"causes": {"package": 1}}
    assert diagnosis.signatures(["package_dist.py", "byte mismatch", "TimeoutExpired"]) == {
        "causes": {"package": 2, "timeout": 1}, "clues": {"archive": 1, "wheel": 1, "process": 1}}
    assert diagnosis.signatures(["Connection refused: not found in service"]) == {
        "causes": {"network": 1}, "clues": {"refused": 1}}


def test_codex_rate_limits_show_remaining_only():
    values = {"primary": {"usedPercent": 22, "windowDurationMins": 300},
              "secondary": {"usedPercent": 3, "windowDurationMins": 10080},
              "accountId": "private"}
    assert providers._codex_windows(values) == [
        {"group": "Codex", "remaining": 78, "window": "5h"},
        {"group": "Codex", "remaining": 97, "window": "weekly"}]
    for invalid in (None, False, -1, 110):
        assert providers._codex_windows({"primary": {"usedPercent": invalid, "windowDurationMins": 300}}) == []


def test_windows_portal_script_roundtrip(tmp_path):
    script = tmp_path / "tools/portal.js"
    script.parent.mkdir()
    script.write_bytes(b"const a = 1;\r\nconst b = 2;\r\n")
    expected = views.load_script(tmp_path)
    bundle = tmp_path / "assets/theme/theme-bundle.json"
    bundle.parent.mkdir(parents=True)
    manifest = {}
    cu_payload._embed_portal_art(bundle, manifest)
    bundle.write_text(json.dumps(manifest), encoding="utf-8")
    script.rename(tmp_path / "source.js")
    assert expected == "const a = 1;\nconst b = 2;\n"
    assert views.load_script(tmp_path) == expected
