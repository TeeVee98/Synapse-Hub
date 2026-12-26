# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""Regression checks for dense offline reports."""
import pytest

from tools.report import view_locale
from tools.report.health_scorecard import generate_html_scorecard
from tools.report.failure_autopsy import generate_failure_autopsy_html


def test_positive_critical_first_without_editing_source():
    items = [{"message": "first"}, {"severity": "CRITICAL", "message": "danger"},
             {"severity": "WARNING", "message": "second"}, {"severity": "CRITICAL", "message": "urgent"}]
    page = generate_html_scorecard({"total_scripts": 4, "all_defects": items})
    assert page.index(">danger<") < page.index(">urgent<") < page.index(">first<") < page.index(">second<")
    assert items[0]["message"] == "first"
    assert 'data-report-list="findings"' in page


def test_negative_untrusted_failure_text():
    page = generate_failure_autopsy_html([{"tc": "<script>bad()</script>", "reason": "failed"}])
    assert "<script>bad()" not in page
    assert "&lt;script&gt;bad()" in page
    assert 'data-report-list="failures"' in page


@pytest.mark.parametrize("items", [None, [], ()])
def test_boundary_no_findings(items):
    assert view_locale.priority_findings(items) == []


def test_resilience_unknown_severity_and_duplicates():
    a = {"severity": "critical"}
    b = {"severity": None}
    c = {"severity": "CRITICAL"}
    assert view_locale.priority_findings([a, b, c, a]) == [a, c, a, b]
    assert view_locale.priority_findings([b, a]) == [a, b]
    assert view_locale.priority_findings([{}, {"severity": "unknown"}]) == [{}, {"severity": "unknown"}]


def test_resilience_print_and_search():
    assert "beforeprint" in view_locale.SCRIPT and "afterprint" in view_locale.SCRIPT
    assert "report-pager" in view_locale.STYLE
    assert "innerHTML" not in view_locale.PAGE_SCRIPT
