# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""Offline locale parity, drift, safety and the sync command."""
import json
from pathlib import Path
from tests.helpers.cli_harness import run_cli_inprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_positive_skill_catalog():
    from scripts import sync_locales as sync
    from tools.contrib.dashboard_html_renderer import SKILL_DESCRIPTIONS_VI
    en, vi, descriptions = sync.catalog(ROOT)
    assert len(en) >= 60
    assert en.keys() == vi.keys() == descriptions.keys()
    assert descriptions == SKILL_DESCRIPTIONS_VI
    assert en["auth-session-and-cookie-manager"] != vi["auth-session-and-cookie-manager"]
    assert all(name != key and descriptions[key] != name for key, name in vi.items())


@pytest.mark.parametrize("bad", [None, "", " ", "</script>", 42])
def test_negative_missing_or_unsafe_label(bad):
    from scripts import sync_locales as sync
    with pytest.raises(ValueError, match="bad"):
        sync.label({"bad": bad}, "bad")


def test_boundary_unknown_multiple_and_unicode():
    from scripts import sync_locales as sync
    with pytest.raises(ValueError):
        sync.label({}, "unknown")
    for count in (0, 2):
        with pytest.raises(ValueError):
            sync.replace(("left{}right" * count), "left", "right", {"a": "ok"})
    value = {"a": "\u0110\u00e1nh gi\u00e1"}
    rendered = sync.replace("left{}right", "left", "right", value)
    assert json.loads(rendered[4:-5]) == value
    assert sync.replace(rendered, "left", "right", value) == rendered


def test_cli_and_drift(tmp_path):
    from scripts import sync_locales as sync
    item = tmp_path / "sample"
    item.write_text("original", encoding="utf-8")
    assert sync.write({item: "new"}, True) == 1
    assert item.read_text(encoding="utf-8") == "original"
    assert sync.write({item: "new"}, False) == 0
    assert item.read_text(encoding="utf-8") == "new"
    assert sync.write({item: "new"}, True) == 0
    result = run_cli_inprocess([sys.executable, "scripts/sync_locales.py", "--check"],
                            cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "in sync" in result.stdout
