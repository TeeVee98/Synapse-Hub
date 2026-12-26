# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Synapse Hub by Thế Vị (@TeeVee98) | MIT
"""Check drift and atomic preflight with isolated templates."""
import pytest

from scripts import sync_icons as icons


def test_check_and_sync_with_drift(tmp_path, capsys):
    catalog = tmp_path / "assets/design/icons.json"
    catalog.parent.mkdir(parents=True)
    catalog.write_text('{"ok":"M0 0h10"}', encoding="utf-8")
    desktop = tmp_path / "desktop/ui/app.js"
    desktop.parent.mkdir(parents=True)
    desktop.write_text("const icons = {};", encoding="utf-8")
    for name in icons.FILES:
        destination = tmp_path / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text('<svg data-hub-icon="ok"></svg>', encoding="utf-8")
    assert icons.sync(tmp_path, True) == 1
    assert "app.js" in capsys.readouterr().out
    assert desktop.read_text(encoding="utf-8") == "const icons = {};"
    assert icons.sync(tmp_path, False) == 0
    assert '"ok": "M0 0h10"' in desktop.read_text(encoding="utf-8")
    for name in icons.FILES:
        assert '<path d="M0 0h10"/>' in (tmp_path / name).read_text(encoding="utf-8")
    assert icons.sync(tmp_path, True) == 0
    catalog.write_text('{"ok":"M0 0h11"}', encoding="utf-8")
    destination.write_text('<svg data-hub-icon="absent"></svg>', encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown icon"):
        icons.sync(tmp_path, False)
    assert "M0 0h10" in desktop.read_text(encoding="utf-8")


@pytest.mark.parametrize("count", [0, 2])
def test_desktop_rejects_missing_or_duplicate_catalog(count):
    with pytest.raises(ValueError, match="Expected one"):
        icons.render_desktop("const icons = {};" * count, {"ok": "M1 1"})
