# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""Check English and Vietnamese coverage for each project report state."""
import json
import re

import pytest

from tools.contrib import dashboard_html_renderer as ui


@pytest.mark.parametrize("run", [
    None,
    {"available": True, "total": 0},
    {"available": True, "total": 1, "passed": 1},
    {"available": True, "total": 2, "passed": 1, "failures": 1, "suite_name": "</script>"},
])
def test_report_can_switch_each_visible_label(run):
    page = ui.generate_target_project_html("demo", {}, {}, {}, {}, execution=run)
    raw = page.split("const translations = { vi: ", 1)[1]
    vi, end = json.JSONDecoder().raw_decode(raw)
    en, _ = json.JSONDecoder().raw_decode(raw[end:].split("en: ", 1)[1])
    required = set(re.findall(r'data-i18n(?:-placeholder)?="([^"]+)"', page))
    assert required and required <= set(vi) & set(en)
    assert "exec_title" in required or "exec_ready_title" in required
    if run and run["total"]:
        assert en["exec_title"] != vi["exec_title"]
        assert "</script>" not in en["exec_title"] + vi["exec_title"]
        assert en["exec_status_label"] == ("1 FAILED" if run.get("failures") else "100% PASSED")
    else:
        assert en["exec_ready_badge"] == "NOT RUN"
        assert vi["exec_ready_badge"] != en["exec_ready_badge"]


def test_offline_switch_preserves_raw_evidence():
    from tools.report.failure_autopsy import generate_failure_autopsy_html
    from tools.report.health_scorecard import generate_html_scorecard

    failure = generate_failure_autopsy_html([{"reason": "<unknown> timeout", "tc": "Sentinel"}])
    assert "Sentinel" in failure and "&lt;unknown&gt; timeout" in failure
    assert 'data-only="en"' in failure and 'data-only="vi"' in failure
    for page in (failure, generate_html_scorecard({}), ui.render_executive_roi_html({})):
        assert page.count('id="lang-btn"') == 1
        assert "function applyViewLanguage" in page
        assert "data-vi=" in page
        assert "setInterval(" not in page
