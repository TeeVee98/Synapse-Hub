# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Exercise the application command protocol with a temporary private vault."""
import io
import json
import os
import sys

import pytest

from scripts import m23s_control as c
from scripts import m23s_offline as worker
from tests.report.test_lite_control import empty


def test_positive_cli_and_boundary_empty_sources(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(c, "ROOT", tmp_path)
    monkeypatch.setattr(c, "SETTINGS", tmp_path / "settings")
    monkeypatch.setattr(c, "STATE", tmp_path / "schedule")
    monkeypatch.setattr(c, "DB", tmp_path / "private/observations.sqlite3")
    monkeypatch.setattr(c, "apply", lambda old, new: None)
    monkeypatch.setattr(c.relay, "isolated", lambda q: {"observations": 0, "ready": False, "recent": []})
    cfg = empty()
    c.save(c.SETTINGS, cfg)
    monkeypatch.setattr(sys, "argv", ["agent", "view"])
    old = os.umask(0o077)
    try:
        assert c.main() == 0
        assert json.loads(capsys.readouterr().out)["entries"] == []
        for op, enabled in (("pause", False), ("resume", True)):
            monkeypatch.setattr(sys, "argv", ["agent", "edit"])
            monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"op": op})))
            assert c.main() == 0
            assert json.loads(capsys.readouterr().out)["enabled"] is enabled
    finally:
        os.umask(old)


def test_negative_invalid_kind_cannot_be_registered(tmp_path):
    with pytest.raises(ValueError):
        c.folder_entry(tmp_path, "csv")


def test_resilience_view_sanitized_rows_and_status(tmp_path, monkeypatch):
    cfg = empty()
    c.edit(cfg, {"op": "add", "kind": "junit", "folder": str(tmp_path)})
    with worker.Store(tmp_path / "private") as db:
        db.record(10, "local", "x", None, 0, 0, 1, "z", [(1, [("sensitive", 1, "pass", 3, "unknown")])])
        monkeypatch.setattr(c.relay, "isolated", lambda q: dict(db.summary(), recent=db.recent(q["view"])))
        monkeypatch.setattr(c, "size", lambda: 225 * 2**20)
        snap = c.view(cfg, {"10": {"missing": 1}}, "10")
    assert snap["level"] == "warning" and snap["entries"][0]["issue"]
    assert snap["recent"][0]["outcome"] == "pass" and "sensitive" not in str(snap)
