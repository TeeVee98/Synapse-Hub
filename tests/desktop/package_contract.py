# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Check that build staging is private to the current build."""
from pathlib import Path
import sys

import pytest


def test_failure_cleans_only_our_staging_area(tmp_path, monkeypatch):
    from desktop import package
    host = tmp_path / "host"
    host.mkdir()
    (tmp_path / "ui").mkdir()
    (tmp_path / "strings.vi.md").write_text("| key | example |\n")
    monkeypatch.setattr(package, "HERE", tmp_path)
    monkeypatch.setattr(package, "HOST", host)
    monkeypatch.setattr(sys, "argv", ["package.py"])
    seen = []

    def fail(cli, work):
        assert Path(work).is_dir()
        seen.append(work)
        (host / "engine/build").write_bytes(b"partial")
        raise RuntimeError("Packaging failed")

    monkeypatch.setattr(package, "package", fail)
    with pytest.raises(RuntimeError, match="Packaging failed"):
        package.main()
    assert len(seen) == 1 and not seen[0].exists() and not (host / "engine").exists()
    (host / "engine").mkdir()
    retained = host / "engine/other"
    retained.write_bytes(b"existing")
    with pytest.raises(ValueError, match="in use"):
        package.main()
    assert retained.read_bytes() == b"existing" and len(seen) == 1
