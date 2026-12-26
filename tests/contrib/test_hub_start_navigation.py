# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""First-use navigation must keep commands opt-in and accessible without a mouse."""

import re
from pathlib import Path

from tools.contrib.welcome_page import generate_welcome_html
from tools.dashboard.serve_dashboard import generate_dashboard_html

ROOT = Path(__file__).resolve().parents[2]


def test_welcome_describes_real_commands_and_never_runs_them():
    page = generate_welcome_html()
    ids = re.findall(r'<button [^>]*role="tab"[^>]*aria-controls="(tab-[^"]+)"', page)
    assert ids[:3] == ["tab-doctor", "tab-verify", "tab-dashboard"]
    assert len(set(ids)) == len(ids) == 10
    for key in ids:
        assert page.count(f'id="{key}"') == 1
    assert page.count('data-i18n="copy_label"') == len(ids)
    assert 'role="status"' in page
    assert 'fetch(' not in page[page.index('function copyCmd'):page.index('function showToast')]


def test_mission_starts_with_diagnostics_and_preserves_all_tasks():
    page = (ROOT / "templates/ui/index.html").read_text()
    actions = re.findall(r'button [^>]*onclick="triggerJob\(\'([^\']+)', page)
    assert len(set(actions)) == 8
    assert actions[0] == "doctor"


def test_portal_links_switch_views_without_running_a_job():
    page = generate_dashboard_html({})
    for name in ("gates", "tools", "skills"):
        assert f"""onclick="switchTab('tab-{name}', true)" """ in page
        assert f'id="tab-{name}"' in page
