# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Controller policy and launchd contract, without contacting user services."""
from pathlib import Path
from unittest.mock import Mock

import pytest


def control():
    from scripts import m23s_control
    return m23s_control


def empty():
    return {"enabled": True, "sources": {}, "limit": 256 * 2**20, "next": 10}


def test_positive_daily_and_only_approved_event_paths(tmp_path):
    c = control()
    cfg = empty()
    c.edit(cfg, {"op": "add", "kind": "playwright", "folder": str(tmp_path)})
    c.edit(cfg, {"op": "github", "kind": "junit", "repo": 876, "artifact": "unit-xml"})
    jobs = c.jobs(cfg)
    assert len(jobs) == 2
    ci = jobs["daily"]
    assert ci["StartCalendarInterval"] == {"Hour": 10, "Minute": 0}
    assert "WatchPaths" not in ci and "RunAtLoad" not in ci
    local = jobs["10"]
    assert "StartInterval" not in local and "StartCalendarInterval" not in local
    assert str(tmp_path) in local["WatchPaths"]
    assert str(tmp_path / "index.html") in local["WatchPaths"]
    assert "sandbox-exec" in local["ProgramArguments"][0]
    assert not local.get("RunAtLoad")
    c.edit(cfg, {"op": "pause"})
    assert not c.jobs(cfg)
    c.edit(cfg, {"op": "resume"})
    assert c.jobs(cfg) == jobs
    c.edit(cfg, {"op": "remove", "id": "10"})
    assert list(c.jobs(cfg)) == ["daily"]
    c.edit(cfg, {"op": "remove", "id": "11"})
    assert c.jobs(cfg) == {} and not cfg["sources"]
    assert tmp_path.exists()


def test_negative_unsafe_folder_duplicate_and_artifact(tmp_path):
    c = control()
    cfg = empty()
    link = tmp_path / "alias"
    link.symlink_to(tmp_path, target_is_directory=True)
    for path in [link, tmp_path / "missing", Path("/"), Path.home(), Path.home() / "Documents", c.ROOT]:
        with pytest.raises(ValueError):
            c.edit(cfg, {"op": "add", "folder": str(path), "kind": "junit"})
    for name in ("", "a/b", "bad&key=1", "..", "A" * 101):
        with pytest.raises(ValueError):
            c.edit(cfg, {"op": "github", "repo": 7, "artifact": name, "kind": "junit"})
    obj = {"op": "add", "kind": "junit", "folder": str(tmp_path)}
    c.edit(cfg, obj)
    with pytest.raises(ValueError):
        c.edit(cfg, obj)
    with pytest.raises(ValueError):
        c.edit(cfg, {"op": "remove", "id": "99"})
    assert len(cfg["sources"]) == 1


def test_boundary_storage_and_empty_sources():
    c = control()
    cfg = empty()
    assert c.jobs(cfg) == {}
    for used, level in ((0, "ok"), (79, "ok"), (80, "warning"), (99, "warning"), (100, "full"), (101, "full")):
        assert c.level(used, 100) == level
    for bad in (0, -10, 63, 4097, True, None):
        with pytest.raises(ValueError):
            c.edit(cfg, {"op": "limit", "mib": bad})
    for good in (64, 4096):
        c.edit(cfg, {"op": "limit", "mib": good})
        assert cfg["limit"] == good * 2**20


def test_resilience_missing_local_and_pause_prevent_requests(tmp_path, monkeypatch):
    c = control()
    cfg = empty()
    c.edit(cfg, {"op": "add", "kind": "allure", "folder": str(tmp_path)})
    worker = Mock(return_value={"read": 1, "invalid": 0, "missing": 0})
    monkeypatch.setattr(c.relay, "isolated", worker)
    forbidden = Mock()
    monkeypatch.setattr(c.relay, "daily", forbidden)
    cfg["enabled"] = False
    assert c.run(cfg, "10", 0)["state"] == "off"
    cfg["enabled"] = True
    assert c.run(cfg, "11", 0)["state"] == "removed"
    assert c.run(cfg, "10", cfg["limit"])["state"] == "full"
    worker.assert_not_called()
    assert c.run(cfg, "10", 0)["read"] == 1
    worker.assert_called_once()
    forbidden.assert_not_called()
    assert worker.call_args.args[0]["changed"][:3] == [10, str(tmp_path), "allure"]


def test_cli_migration_preserves_ids_without_making_sources_mandatory(tmp_path):
    c = control()
    config = c.migrate({"roots": {"1": str(tmp_path), "4": str(tmp_path)}, "repositories": {"1": 7}})
    assert config["sources"]["1"]["repo"] == 7
    assert config["sources"]["4"]["kind"] == "allure"
    assert config["sources"]["4"]["folder"] == str(tmp_path / "reports/allure-results")
    assert c.migrate({"roots": {}, "repositories": {}})["sources"] == {}


def test_negative_registration_rejects_an_untrusted_folder_stamp(tmp_path, monkeypatch):
    c = control()
    monkeypatch.setattr(c.discovery, "stamp", lambda path: None)
    with pytest.raises(ValueError):
        c.folder_entry(tmp_path, "junit")
