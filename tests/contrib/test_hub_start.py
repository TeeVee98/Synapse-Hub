# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""First-run guidance should never mistake missing evidence for a clean run."""
import pytest

from tools.contrib import dashboard_html_renderer as dashboard


def guide(report, vi=False):
    return dashboard._execution_labels(report, {}, vi).get("exec_next", "")


def test_positive_complete_run():
    report = {"available": True, "passed": 1, "total": 1}
    assert "archive" in guide(report).lower()
    assert "archive" not in guide(report, True).lower()
    assert guide(report) in dashboard._build_target_exec_banner(report, {}, "en")


@pytest.mark.parametrize("field", ["errors", "failures"])
def test_negative_failed_run(field):
    report = {"available": True, "total": 2, field: 1, "passed": 1}
    assert "rerun" in guide(report).lower()
    assert "rerun" not in guide(report, True).lower()
    assert guide(report) in dashboard._build_target_exec_banner(report, {}, "en")


@pytest.mark.parametrize("report", [None, {}, {"total": 1, "passed": 1},
                                    {"available": False, "total": 2, "errors": 1},
                                    {"available": True}, {"available": True, "total": 0, "passed": 0}])
def test_boundary_empty(report):
    assert "first run" in guide(report).lower()
    assert "first run" not in guide(report, True).lower()
    assert guide(report, True) in dashboard._build_target_exec_banner(report, {}, "vi")


@pytest.mark.parametrize("fields", [{"passed": 1}, {"passed": 3}, {}, {"skipped": 1, "passed": 2}])
def test_resilience_partial_or_inconsistent(fields):
    report = {"available": True, "total": 2, **fields}
    assert "missing" in guide(report).lower()
    assert "missing" not in guide(report, True).lower()
    assert "100%" not in dashboard._execution_labels(report, {}, False)["exec_status_label"]


def test_untrusted_command_is_displayed_as_text():
    from html import escape

    command = 'check "<demo>" && next'
    result = dashboard.generate_target_project_html("Sample", {"run_cmd": command}, {}, {}, {}, default_lang="en")
    assert escape(command) in result and command not in result
