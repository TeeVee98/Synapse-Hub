# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Portal presentation, intent and job state contracts."""

import json
import sys
from pathlib import Path
import subprocess
from unittest.mock import Mock

import pytest

from tests.contrib.test_dashboard_chat import create_mock_handler
from tools.contrib import ui_server
from tools.dashboard import serve_dashboard as portal
from tools.reasoning.qa_model_router import QAModelRouter


def test_positive_preview_has_no_side_effects(monkeypatch):
    start = Mock(return_value=(True, "STARTED", {"job_id": "unexpected"}))
    monkeypatch.setattr(ui_server.DASHBOARD_JOB_MANAGER, "start_job", start)
    handler = create_mock_handler(body=json.dumps({"message": "run 11 gates", "preview": True}).encode())
    handler.do_POST()
    response = json.loads(handler.wfile.getvalue())
    start.assert_not_called()
    assert response["job"]["job_status"] == "PREVIEW"
    assert response["action"] == "hub-verify"


@pytest.mark.parametrize("prompt", [
    "11 cổng là gì?", "Đừng chạy 11 cổng", "Giải thích Clean POM", "do not run smoke",
    "what is smoke testing", "don't run doctor", "không chạy verify all", "explain clean pom",
    "run doctor?", "run smoke\ndo not run smoke", "no smoke", "never run doctor", "inference",
])
def test_negative_questions_and_negations(prompt):
    assert QAModelRouter().extract_intended_qa_action(prompt) is None


@pytest.mark.parametrize(("prompt", "expected"), [
    ("run smoke", "fast-gate"), ("chạy 11 cổng", "hub-verify"), ("check fake pass", "infer-lint"),
    ("kiểm tra pom", "clean-pom"), ("doctor", "doctor"), ("run security", "security"),
    ("đánh giá kho mã", "analyze"), ("check flaky", "flaky"), ("run mutation", "mutate"),
    ("jira", "alm-status"), ("quét bảo mật", "security"), ("  RUN 11 GATES ", "hub-verify"),
])
def test_positive_explicit_actions(prompt, expected):
    assert QAModelRouter().extract_intended_qa_action(prompt) == expected


def test_boundary_empty_and_null():
    router = QAModelRouter()
    for value in ("", None, "   ", {}, 1, ["run smoke"]):
        assert router.extract_intended_qa_action(value) is None
    page = portal.generate_dashboard_html({})
    assert "job-summary" in page
    assert "document.documentElement.outerHTML" not in page
    assert "127.0.0.1:8088" not in page


def test_cli_resilience_generated_script_and_theme():
    page = portal.generate_dashboard_html({"quality_gates": [{"status": "FAIL", "gate": 1}]})
    config = Path(portal.__file__).parents[2] / "assets/theme/theme-bundle.json"
    themes = json.loads(config.read_text(encoding="utf-8"))["themes"]
    for mode in ("dark", "light"):
        for key in ("background", "foreground", "primary", "card", "sidebar", "success", "warning", "error"):
            assert themes[f"themes/synapse-neural-qa-{mode}.json"]["seeds"][key] in page
    script = page.split("<script>\n", 1)[1].split("</script>", 1)[0]
    fragment = script[script.index("function detectLineClass"):script.index("function appendConsoleText")]
    result = subprocess.run(["node", "-e", fragment + """
console.log(JSON.stringify(['[DoD BLOCKED] 1 OF 11 QUALITY GATES FAILED.',
    'Finished with exit code: 1', 'Finished with exit code: 0', '0 failed, 100 passed'].map(detectLineClass)))"""],
                            text=True, capture_output=True, check=True)
    assert json.loads(result.stdout) == ["line-fail", "line-fail", "line-pass", "line-pass"]


def test_positive_completed_job_timing():
    manager = ui_server.DashboardJobManager()
    manager.jobs["a"] = dict(id="a", command="doctor", status="FAILED", exit_code=1, logs=["error"],
                             start_time=10, end_time=15, fsm=ui_server._new_running_job_fsm())
    update = manager.get_job_update("a")
    assert update["start_time"] == 10 and update["end_time"] == 15
    assert update["exit_code"] == 1 and update["lines"] == ["error"]


def test_positive_restart_private_summaries(tmp_path):
    path = tmp_path / "private" / "runs.json"
    manager = ui_server.DashboardJobManager(history_path=path)
    record = dict(status="PASSED", command="doctor", start_time=10, end_time=11)
    manager.record_completion(dict(record, logs=["private"], cmd_list=["private"], proc=object()))
    recovered = ui_server.DashboardJobManager(history_path=path)
    assert recovered.history == [record]
    assert json.loads(path.read_text(encoding="utf-8")) == [record]
    assert recovered.latest_job_id is None and recovered.active_job_id is None
    if sys.platform != "win32":
        assert path.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("invalid", [
    None, [], {}, {"status": "FAILED"}, {"status": "RUNNING"}, {"status": []},
    {"command": "arbitrary text"}, {"command": None}, {"start_time": False},
    {"start_time": -1}, {"end_time": 9}, {"end_time": float("inf")}, {"end_time": "11"},
])
def test_negative_invalid_history_entries(tmp_path, invalid):
    path = tmp_path / "runs.json"
    good = dict(status="FAILED", command="doctor", start_time=10, end_time=11)
    bad = {**good, **invalid} if invalid else invalid
    if invalid == {"status": "FAILED"}:
        bad = invalid
    path.write_text(json.dumps([bad, {**good, "logs": ["secret"]}]), encoding="utf-8")
    assert ui_server.DashboardJobManager(history_path=path).history == [good]


def test_boundary_history_window_and_restoration(tmp_path):
    path = tmp_path / "runs.json"
    manager = ui_server.DashboardJobManager(history_path=path)
    for i in range(14):
        manager.record_completion(dict(command="doctor", status="CANCELLED", start_time=i, end_time=i))
    recent = list(range(2, 14))
    assert [row["start_time"] for row in manager.history] == recent
    assert [row["end_time"] for row in ui_server.DashboardJobManager(history_path=path).history] == recent


def test_cli_resilience_unavailable_or_broken_storage(tmp_path):
    path = tmp_path / "runs.json"
    path.write_bytes(b"not-json")
    assert ui_server.DashboardJobManager(history_path=path).history == []
    manager = ui_server.DashboardJobManager(history_path=path / "unwritable")
    record = dict(command="doctor", status="FAILED", start_time=1, end_time=3)
    manager.record_completion(record)
    assert manager.history == [record] and manager.history_error


def test_positive_new_chat_offline_art_and_preview():
    import base64
    import re
    page = portal.generate_dashboard_html({})
    images = re.findall(r'--hub-home:url\(data:image/svg\+xml;base64,([\w+/=]+)\)', page)
    assert len(images) == 2
    for mode, encoded in zip(("dark", "light"), images):
        original = (Path(portal.__file__).parents[2] / f"assets/theme/verify-{mode}.svg").read_text(encoding="utf-8")
        from xml.etree import ElementTree

        rendered = base64.b64decode(encoded).decode()
        art = ElementTree.fromstring(rendered)
        assert "antigravity" not in rendered.lower()
        assert " infinite" not in rendered
        assert "MIT License" in rendered and "@TeeVee98" in rendered
        assert len(art.findall('.//*[@id="synapse-mark"]')) == 1
        assert art.find('.//*[@id="synapse-mark"]').get("transform") == "scale(2.24) translate(-38 -38)"
        assert art.find('.//*[@id="hub-emblem"]').get("transform") == "translate(0 0)"
        assert art.find('.//*[@id="orbit"]') is not None
        assert original.split('<g id="synapse-mark"', 1)[1].replace(" infinite", " 1") == rendered.split('<g id="synapse-mark"', 1)[1]
    assert 'id="quick-request"' in page and 'for="quick-request"' in page
    assert 'id="chat-input"' in page and "preview:true" in page


def test_history_time_limits_and_non_numeric_values():
    from tools.dashboard import _portal_history

    entry = dict(command="lint", status="PASSED", start_time=0, end_time=253402300799)
    assert _portal_history.summary(entry) == entry
    for bad in (False, True, None, "0", -1, [], float("nan"), float("inf"), 253402300800):
        assert _portal_history.summary(dict(entry, start_time=bad)) is None
        assert _portal_history.summary(dict(entry, end_time=bad)) is None
