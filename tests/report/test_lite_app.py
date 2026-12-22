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


def test_positive_project_names_use_approved_scope_without_reading_folders(monkeypatch):
    cfg = empty()
    cfg["sources"] = {
        "1": {"kind": "auto", "repo": 42, "artifacts": ["export"]},
        "10": {"kind": "junit", "scope": 1, "folder": "/private/a/Store front/reports"},
        "11": {"kind": "allure", "scope": 1, "folder": "/private/a/Store front/allure-results"},
        "12": {"kind": "allure", "folder": "/private/b/Mobile/reports/allure-results"},
        "13": {"kind": "auto", "folder": "/private/c/Browser", "folders": {"/private/c/Browser/results": []}},
        "14": {"kind": "auto", "folder": "/private/d/reports", "folders": {"/private/d/reports/results": []}},
    }
    original = json.dumps(cfg)
    requests = []

    def isolated(request):
        requests.append(request)
        return {"recent": [{"source": 1, "token": "test"}], "ready": False}

    monkeypatch.setattr(c.relay, "isolated", isolated)
    monkeypatch.setattr(c, "size", lambda: 0)
    snap = c.view(cfg, {}, "10")
    assert snap["projects"] == {"1": "Store front", "12": "Mobile", "13": "Browser", "14": "reports"}
    assert [item["scope"] for item in snap["entries"]] == [1, 1, 1, 12, 13, 14]
    assert all(item["at"] == 0 for item in snap["entries"])
    assert requests == [{"view": 1, "limit": cfg["limit"]}]
    assert snap["recent"] == [{"source": 1, "token": "test"}]
    assert json.dumps(cfg) == original


def test_boundary_empty_removed_and_ci_only_project_names():
    assert c.project_names({}) == {}
    entries = {"1": {"repo": 44}, "2": {"folder": "/tmp/a/Shop/playwright-report", "scope": 1}}
    assert c.project_names(entries) == {"1": "Shop"}
    del entries["2"]
    assert c.project_names(entries) == {}


def test_negative_ambiguous_or_unsafe_names_do_not_mislabel_projects():
    entries = {"1": {"folder": "/a/Shop/reports"}, "2": {"folder": "/b/Shop/test-results"},
               "3": {"folder": "/a/First"}, "4": {"folder": "/b/Second", "scope": 3},
               "5": {"folder": "/a/bad\nname"}, "6": {"folder": "/a/x\u202etxt"},
               "7": {"folder": None}, "8": {"folder": "/tmp/reports-other"}}
    assert c.project_names(entries) == {"1": "Shop #1", "2": "Shop #2", "8": "reports-other"}


def test_resilience_nested_export_or_direct_project_root():
    entries = {"1": {"folder": "/work/A/target/surefire-reports"},
               "2": {"folder": "/work/B/build/test-results/test"},
               "3": {"folder": "/work/C", "kind": "auto", "folders": {"/work/C": []}},
               "4": {"folder": "/work/D/reports", "folders": {"/work/D/reports": []}}}
    assert c.project_names(entries) == {"1": "A", "2": "B", "3": "C", "4": "D"}
