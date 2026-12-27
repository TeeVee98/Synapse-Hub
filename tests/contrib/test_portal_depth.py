# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Evidence boundaries for historical, local and personalized dashboard analysis."""
import json
from datetime import datetime, timedelta

import pytest

from tools.dashboard import _portal_history as history
from tools.dashboard import serve_dashboard as portal


def report(stamp, n=0):
    return dict(timestamp=stamp, verification_scope="full", pytest_metrics=dict(
        passed=10, failed=n, errors=0, skipped=1, junit_report_path="reports/junit_test_report.xml"))


def test_archive_preserves_daily_close_and_recent_runs(tmp_path):
    start = datetime(2024, 2, 28)
    for i in range(370):
        history.record_quality(tmp_path, report((start + timedelta(days=i)).isoformat()))
    for i in range(30):
        history.record_quality(tmp_path, report((start + timedelta(days=369, minutes=i)).isoformat(), i))
    history.record_quality(tmp_path, dict(report("2026-01-01T00:00:00"), verification_scope="scoped"))
    rows = history.daily(tmp_path)
    assert len(rows) == 365
    assert rows[0]["timestamp"] == (start + timedelta(days=5)).isoformat()
    assert rows[-1]["failed"] == 29 and rows[-2]["failed"] == 0
    assert len(history.quality_series(tmp_path)) == 12
    assert history.daily(tmp_path / "missing") == []


def test_archive_causes_are_bounded_and_private(tmp_path):
    folder = tmp_path / "reports"
    folder.mkdir()
    path = folder / "junit_test_report.xml"
    path.write_text('<testsuite><testcase name="private"><failure message="Byte mismatch in wheel for private"/></testcase>'
                    '<testcase><error message="TimeoutError private"/></testcase></testsuite>')
    event = report("2026-12-26T01:45:00", 1)
    event["pytest_metrics"]["errors"] = 1
    history.record_quality(tmp_path, event)
    latest = history.quality_series(tmp_path)[0]
    assert latest["causes"] == {"package": 1, "timeout": 1}
    assert "private" not in json.dumps(latest)
    assert history.diagnose(tmp_path, 1) == {}
    path.write_text("<invalid>")
    assert history.diagnose(tmp_path, 2) == {}
    assert history.diagnose(tmp_path, 0) == {}


@pytest.mark.parametrize(("text", "expected"), [
    ("TimeoutError", "timeout"), ("locator resolved to 2 elements", "locator"),
    ("Byte mismatch in wheel", "package"), ("ModuleNotFoundError", "dependency"),
    ("Connection refused", "network"), ("AssertionError", "assertion"),
    ("large_files regressed", "budget"), ("unknown", "other"),
])
def test_evidence_categories(text, expected):
    from tools.dashboard._portal_history import category
    assert category(text) == expected
    assert category(text.upper()) == expected


def test_no_arbitrary_categories_or_invalid_daily_payload(tmp_path):
    root = tmp_path / ".synapse/runtime/portal"
    root.mkdir(parents=True)
    row = dict(timestamp="2026-01-01T00:00:00", passed=5, failed=1, skipped=0)
    for causes in ({"secret": 1}, {"timeout": True}, {"timeout": 2}, [1], None):
        (root / "quality.json").write_text(json.dumps([None, "bad", dict(row, causes=causes)]))
        assert history.daily(tmp_path) == [row]


def test_local_ai_grounding_and_no_actions(monkeypatch, tmp_path):
    from tools.dashboard import _portal_answers as answers

    history.record_quality(tmp_path, report("2026-12-26T01:45:00", 2))
    def model(payload):
        assert payload["question"] == "What should I inspect?"
        assert payload["language"] == "en"
        assert payload["recent"][-1]["failed"] == 2
        assert str(tmp_path) not in json.dumps(payload)
        return "<b>Review the failures.</b>"
    monkeypatch.setattr(answers, "local_model", model)
    res = answers.analyze("What should I inspect?", {"previous": 1}, str(tmp_path), "en")
    assert res["action"] is None and res["job"] == {}
    assert res["model"] and "Review the failures" in res["reply"]
    assert res["tab"] == "kpi"


def test_local_ai_abstains_and_preserves_question_mode(monkeypatch, tmp_path):
    from tools.dashboard import _portal_answers as answers
    monkeypatch.setattr(answers, "local_model", lambda payload: "")
    result = answers.analyze("doctor", [], str(tmp_path), "vi")
    assert not result["model"] and result["action"] is None
    assert "AI" in result["reply_vi"] and "AI" in result["reply_en"]
    assert not result["job"]


def test_settings_and_history_are_accessible():
    page = portal.generate_dashboard_html({})
    for element in ("layout-editor", "change-layout", "trend-window", "local-ai", "diagnosis"):
        assert page.count(f'id="{element}"') == 1
    assert "synapse_layout_v1" in page
    assert "local_ai:" in page
