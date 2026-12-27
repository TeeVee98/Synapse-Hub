# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""Packaging, motion and status contracts for standalone Hub surfaces."""
import json
from pathlib import Path
from tests.helpers.cli_harness import run_cli_inprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_positive_live_log_and_negative_failure_precedence():
    portal = (ROOT / "tools/dashboard/serve_dashboard.py").read_text(encoding="utf-8")
    assert 'role="log"' in portal
    assert 'aria-live="polite"' in portal
    assert "gate-status-unverified" in portal
    assert 'status_cls = "gate-status" if g_status_raw == "PASS" else "gate-status gate-status-unverified"' in portal


def test_negative_simulation_never_reports_real_pass():
    page = (ROOT / "tools/dashboard/serve_dashboard.py").read_text(encoding="utf-8")
    simulation = page[page.index("function simulateBugFiling"):page.index("function getApiUrl")]
    assert '"status": "SIMULATED"' in simulation
    assert '"status": "PASS"' not in simulation
    assert "v3.2.2 (Now)" not in page
    assert "prefers-reduced-motion" in page


def test_boundary_empty_and_duplicate_blocks_rejected():
    from scripts.sync_design import replace_block
    for value in ["", "/* hub:start */", "/* hub:end *//* hub:start */",
                  "/* hub:start *//* hub:end */" * 2]:
        with pytest.raises(ValueError):
            replace_block(value, "abc")
    assert replace_block("a/* hub:start */old/* hub:end */b", "new") == "a/* hub:start */\nnew\n/* hub:end */b"


def test_cli_json_and_idempotent_generated_assets():
    result = run_cli_inprocess([sys.executable, str(ROOT / "scripts/sync_design.py"), "--check"],
                            cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "in sync" in result.stdout
    for file in ("desktop/ui/app.css", "website/.vitepress/theme/custom.css",
                 "tools/computer_use/chat_window.py", "tools/dashboard/serve_dashboard.py",
                 "tools/contrib/dashboard_html_renderer.py", "tools/report/health_scorecard.py",
                 "tools/report/failure_autopsy.py", "editors/vscode/src/dashboard.js"):
        source = (ROOT / file).read_text(encoding="utf-8")
        assert "--hub-pass" in source and "--hub-fail" in source, file
    count = len(json.loads((ROOT / "skills_index.json").read_text(encoding="utf-8"))["skills"])
    for file in ("website/public/hero-emblem", "docs/diagrams/hero-banner"):
        for suffix in [".svg", ".vi.svg"]:
            assert f">{count} " in (ROOT / (file + suffix)).read_text(encoding="utf-8")
