# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""Server-side navigation regression."""


def test_server_pagination_keeps_scope_and_has_no_nested_pager():
    from tools.dashboard.serve_dashboard import render_quality_command_center_html

    html = render_quality_command_center_html(
        {"project": "QA", "pagination": {"page": 2, "page_size": 20, "total_runs": 45}},
        active_filters={"branch": "release/a&b", "status": "failed", "other": "ignore"},
    )
    assert html.count("branch=release%2Fa%26b&amp;status=failed") == 2
    assert 'data-report-list="runs"' not in html
    assert 'data-report-list="cases"' in html
    assert "other=ignore" not in html
