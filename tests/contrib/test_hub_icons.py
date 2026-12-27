# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""Shared line icons must work in standalone exports without browser scripts."""
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree as ET

import pytest

from tests.helpers.cli_harness import run_cli_inprocess

ROOT = Path(__file__).resolve().parents[2]


def test_positive_standalone_views_share_the_registry():
    from scripts import sync_icons as icons
    paths = json.loads((ROOT / "assets/design/icons.json").read_text(encoding="utf-8"))
    assert len(paths) >= 32
    for name, path in paths.items():
        node = ET.fromstring(icons.svg(name, paths))
        assert node.attrib["viewBox"] == "0 0 24 24"
        assert node.attrib["aria-hidden"] == "true"
        assert node[0].attrib["d"] == path
    for name in icons.FILES:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert 'data-hub-icon="' in text, name
        assert icons.render(text, paths) == text, name
        assert not re.search("[\U0001F1E6-\U0001FAFF\u2705\u274c\u26a1]", text), name
    desktop = (ROOT / "desktop/ui/app.js").read_text(encoding="utf-8")
    assert icons.render_desktop(desktop, paths) == desktop


def test_negative_markup_unknown_and_malformed_icons():
    from scripts import sync_icons as icons
    for name, path in [("bad", 'M0 0" onload="x'), ("invalid id", "M0 0"), ("empty", ""), ("x", None)]:
        with pytest.raises(ValueError):
            icons.svg(name, {name: path})
    with pytest.raises(ValueError):
        icons.render('<svg data-hub-icon="unknown"></svg>', {})
    with pytest.raises(ValueError):
        icons.render('<svg data-hub-icon="bad">', {"bad": "M1 1"})


def test_boundary_no_match_empty_and_multiple_slots():
    from scripts import sync_icons as icons
    for raw in ["", "No controls", '<svg viewBox="0 0 32 32"></svg>']:
        assert icons.render(raw, {}) == raw
        with pytest.raises(ValueError):
            icons.render_desktop(raw, {})
    source = '<svg data-hub-icon="test"></svg>'
    paths = {"test": "M1 2h3"}
    result = icons.render(source + "Label" + source, paths)
    assert result.count('d="M1 2h3"') == 2 and "Label" in result
    assert icons.render(result, paths) == result


def test_cli_checks_drift_without_writes():
    command = [sys.executable, "scripts/sync_icons.py", "--check"]
    result = run_cli_inprocess(command, cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "in sync" in result.stdout
