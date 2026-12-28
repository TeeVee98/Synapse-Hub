# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Evidence handling for portal summaries, follow-up questions and full runs."""

import json
import os

from tools.dashboard import serve_dashboard as portal


def test_portal_followup_preserves_only_a_topic():
    from tools.dashboard._portal_answers import _topic

    assert _topic("con 10 thi sao", "gate-3") == "gate-10"
    assert _topic("what about 7", "gates") == "gate-7"
    assert _topic("what about 7", {"topic": "gates"}) == "help"
    assert _topic("do not run 11 gates", "gates") == "stop"


def test_junit_skip_categories_are_private_and_match_the_report(tmp_path):
    folder = tmp_path / "reports"
    folder.mkdir()
    xml = folder / "junit_test_report.xml"
    xml.write_text('<testsuite><skipped message="Docker daemon: private"/><skipped message="private"/></testsuite>')
    report = "reports/verify_all_report.json"
    (tmp_path / report).write_text("{}")
    metrics = {"junit_report_path": "reports/junit_test_report.xml", "skipped": 2}
    assert portal._skip_groups(tmp_path, metrics, report) == {"Docker": 1, "other": 1}
    assert portal._skip_groups(tmp_path, dict(metrics, skipped=1), report) == {}
    assert portal._skip_groups(tmp_path, dict(metrics, junit_report_path="../unsafe"), report) == {}
    xml.write_text("<broken>")
    assert portal._skip_groups(tmp_path, metrics, report) == {}


def test_junit_rewrite_with_same_timestamp_and_length(tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    xml = reports / "junit_test_report.xml"
    report = "reports/verify_all_report.json"
    metrics = {"junit_report_path": "reports/junit_test_report.xml", "skipped": 1}
    data = b'<testsuite><skipped message="Docker daemon"/></testsuite>'
    xml.write_bytes(data)
    (tmp_path / report).write_text("{}", encoding="utf-8")
    stamp = xml.stat().st_mtime_ns
    assert portal._skip_groups(tmp_path, metrics, report) == {"Docker": 1}
    for content, expected in (
        (data.replace(b"Docker daemon", b"private issue"), {"other": 1}),
        (b"<broken>".ljust(len(data)), {}),
    ):
        xml.write_bytes(content)
        os.utime(xml, ns=(stamp, stamp))
        assert xml.stat().st_size == len(data)
        assert portal._skip_groups(tmp_path, metrics, report) == expected


def test_fast_report_is_not_a_zero_failure_suite(tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    data = dict(verification_scope="scoped", pytest_metrics={"collected": 0, "passed": 0})
    (reports / "verify_all_report.json").write_text(json.dumps(data))
    result = portal.collect_hub_telemetry(str(tmp_path), include_roi=False)
    assert result["verification_scope"] == "scoped"
    assert result["test_suite_summary"]["total_failed"] is None
    assert result["quality_series"] == []


def test_quality_series_recovers_invalid_storage(tmp_path):
    from tools.dashboard import _portal_history as history

    counts = dict(passed=1, failed=0, errors=0, skipped=0)
    report = dict(timestamp="2026-12-27T10:00:00", pytest_metrics=counts)
    history.record_quality(tmp_path, dict(report, timestamp="not-a-date"))
    assert history.quality_series(tmp_path) == []
    history.record_quality(tmp_path, report)
    path = tmp_path / ".synapse/runtime/portal/quality.json"
    path.write_text('["bad", {}, null, {"timestamp": 123}]')
    assert not history.quality_series(tmp_path)
    history.record_quality(tmp_path, dict(report, pytest_metrics=dict(counts, passed=0, errors=1)))
    assert history.quality_series(tmp_path)[0]["failed"] == 1


def test_portal_answers_distinguish_last_full_run_from_current_results():
    from tools.dashboard._portal_answers import _metrics

    data = dict(test_suite_summary={}, quality_series=[
        dict(timestamp="2026-12-27T10:00:00", passed=2, failed=1, skipped=0),
    ])
    _, vi, en = _metrics("suite", data)
    assert "1 failed" in en and "Last full run" in en
    assert "10:00" in vi and "chưa chạy" in vi


def test_local_analysis_never_routes_a_command(monkeypatch):
    from unittest.mock import Mock
    from tests.contrib.test_dashboard_chat import create_mock_handler
    from tools.contrib.ui_server import DASHBOARD_JOB_MANAGER
    from tools.dashboard import _portal_answers as answers

    run = Mock()
    model = Mock(return_value="Review the report.")
    monkeypatch.setattr(answers, "local_model", model)
    monkeypatch.setattr(DASHBOARD_JOB_MANAGER, "start_job", run)
    for origin, preview, expected in (("https://example.org", True, 403), ("", False, 403), ("", True, 200)):
        payload = dict(message="doctor", local_ai=True, preview=preview, context=["x" * 500] * 8)
        handler = create_mock_handler(body=json.dumps(payload).encode())
        handler.headers["Origin"] = origin
        handler.do_POST()
        handler.send_response.assert_called_once_with(expected)
        if expected == 200:
            data = json.loads(handler.wfile.getvalue())
            assert data["model"] and data["action"] is None and not data["job"]
    run.assert_not_called()
    model.assert_called_once()
    assert model.call_args.args[0]["conversation"] == ["x" * 480] * 4


def test_local_analysis_timeout_releases_capacity(monkeypatch):
    from unittest.mock import Mock
    from tools.dashboard import _portal_answers as answers

    monkeypatch.setattr(answers.sys, "platform", "darwin")
    handle = Mock(side_effect=[answers.subprocess.TimeoutExpired("swift", 22), Mock(returncode=0, stdout="ready")])
    monkeypatch.setattr(answers.subprocess, "run", handle)
    payload = {"question": "private draft"}
    assert not answers.local_model(payload)
    assert answers.local_model(payload) == "ready"
    assert "private draft" not in str(handle.call_args.args)
    assert json.loads(handle.call_args.kwargs["input"]) == payload


def test_local_skip_question_only_supplies_matching_evidence(monkeypatch):
    from unittest.mock import Mock
    from tools.dashboard import _portal_answers as answers

    data = dict(test_suite_summary=dict(skip_groups={"Docker": 2, "LLM": 1}), quality_gates=[],
                quality_series=[{"timestamp": "2026-12-27T00:01:02", "passed": 100}])
    model = Mock(return_value="Check the daemon.")
    monkeypatch.setattr(answers, "local_model", model)
    monkeypatch.setattr(portal, "collect_hub_telemetry", lambda *args, **kw: data)
    result = answers.analyze("What about Docker?", [], ".", "en")
    facts = model.call_args.args[0]
    assert "recent" not in facts and facts["skipped"] == {"Docker": 2}
    assert "daemon" in facts["checks"] and "LLM" not in facts["checks"]
    assert "2 skipped" in result["reply"]
    assert result["action"] is None


def test_swift_program_preserves_utf8_instructions():
    from tools.dashboard import _portal_answers as answers

    assert "tiếng Việt" in answers._SWIFT
    assert "\\u1ebf" not in answers._SWIFT


def test_gate_report_roundtrip_preserves_latest_and_last_full_suite(tmp_path, monkeypatch):
    from tools.core.verify_all import _persist_gate_report

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("SYNAPSE_VERIFY_TIER", "full")
    full = dict(mode="HUB", timestamp="2026-12-27T10:00:00",
                pytest_metrics=dict(passed=9, failed=1, errors=2, skipped=1))
    partial = dict(mode="HUB", timestamp="2026-12-27T11:00:00",
                   pytest_metrics=dict(passed=3, failed=0, errors=0, skipped=0))
    root = str(tmp_path)
    _persist_gate_report(root, full, None, scoped=False)
    _persist_gate_report(root, partial, None, scoped=True)
    result = portal.collect_hub_telemetry(root, include_roi=False)
    assert result["verification_scope"] == "scoped"
    assert result["test_suite_summary"]["total_passed"] == 3
    assert result["report_time"] == partial["timestamp"]
    assert result["quality_series"] == [
        {"timestamp": full["timestamp"], "passed": 9, "failed": 3, "skipped": 1}]
    assert result["daily"] == result["quality_series"]


def test_custom_report_and_missing_suite_do_not_seed_history(tmp_path, monkeypatch):
    from tools.core.verify_all import _persist_gate_report

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("SYNAPSE_VERIFY_TIER", "full")
    output = tmp_path / "custom.json"
    data = dict(mode="HUB", timestamp="2026-12-27T10:00:00",
                pytest_metrics=dict(passed=8, failed=0, errors=0, skipped=0))
    _persist_gate_report(str(tmp_path), data, str(output), scoped=False)
    assert json.loads(output.read_text())["verification_scope"] == "full"
    telemetry = {"test_suite_summary": {}}
    assert portal._collect_test_results(str(tmp_path), telemetry, [], "prior") == "prior"
    assert telemetry["quality_series"] == [] and telemetry["daily"] == []
