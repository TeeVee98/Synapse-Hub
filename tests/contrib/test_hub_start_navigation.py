# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""First-use navigation must keep commands opt-in and accessible without a mouse."""

import re

from tools.contrib.welcome_page import generate_welcome_html
from tools.dashboard.serve_dashboard import generate_dashboard_html


def test_welcome_describes_real_commands_and_never_runs_them():
    page = generate_welcome_html()
    ids = re.findall(r'<button [^>]*role="tab"[^>]*aria-controls="(tab-[^"]+)"', page)
    assert ids == [
        "tab-welcome",
        "tab-kpi",
        "tab-roi",
        "tab-gates",
        "tab-skills",
        "tab-tools",
        "tab-terminal",
        "tab-chat",
    ]
    for key in ids:
        assert page.count(f'id="{key}"') == 1
    assert 'role="status"' in page
    switch_body = page[page.index("function switchTab"):page.index("const tablistEl")]
    assert "fetch(" not in switch_body


def test_mission_starts_with_diagnostics_and_preserves_all_tasks():
    page = generate_dashboard_html({})
    actions = re.findall(r'button [^>]*onclick="runServerCommand\(\'([^\']+)', page)
    assert actions == ["verify", "lint", "mutate", "clean-pom", "doctor", "analyze", "security"]
    assert len(set(actions)) == 7


def test_portal_links_switch_views_without_running_a_job():
    page = generate_dashboard_html({})
    for name in ("gates", "tools", "skills"):
        assert f"""onclick="switchTab('tab-{name}', true)" """ in page
        assert f'id="tab-{name}"' in page
