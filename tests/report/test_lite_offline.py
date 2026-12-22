# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Bounded, opt-in, event-driven local import."""
import json
import os

import pytest

from scripts import m23s_offline as m
from tests.report.test_m23s_offline import packed, report, xml


def test_positive_new_project_only_imports_changed_reports(tmp_path):
    folder = tmp_path / "results"
    folder.mkdir()
    (folder / "suite.xml").write_bytes(xml())
    first = (folder / "suite.xml").stat().st_mtime_ns
    (folder / "wrong-result.json").write_bytes(b"null")
    with m.Store(tmp_path / "vault") as db:
        assert db.changed(78, folder, "junit", first)["read"] == 0
        assert db.changed(78, folder, "junit", first - 1)["read"] == 1
        db.changed(78, folder, "junit", 0)
        assert db.summary()["observations"] == 2
        assert db.changed(91, folder, "junit", 0)["read"] == 1
        assert db.summary()["observations"] == 4
        db.archive(92, "b", "a", 0, 0, [92, 1], packed({"results.xml": xml()}), kind="junit")
        assert db.summary()["observations"] == 6


def test_negative_links_and_unsafe_scope(tmp_path):
    folder = tmp_path / "results"
    folder.mkdir()
    target = tmp_path / "private.xml"
    target.write_bytes(xml())
    (folder / "x.xml").symlink_to(target)
    os.link(target, folder / "y.xml")
    with m.Store(tmp_path / "vault") as db:
        assert db.changed(5, folder, "junit", 0)["excluded"] == 2
        for bad in (0, -1, True):
            with pytest.raises(ValueError):
                db.changed(bad, folder, "junit", 0)
        with pytest.raises(ValueError):
            db.changed(5, folder, "*", 0)
        assert db.summary()["observations"] == 0


def test_boundary_quota_atomic_rollback_and_resume(tmp_path):
    root = tmp_path / "vault"
    with m.Store(root) as db:
        db.archive(1, "r", "v", 1, 1, "old", packed({"r.xml": xml()}))
    limit = (root / "observations.sqlite3").stat().st_size
    with m.Store(root, limit) as db:
        with pytest.raises(m.Capacity):
            db.record(5, "local", "batch", None, 0, 0, 1, "new", [(5000, [
                (i, 1, "pass", 1, "unknown") for i in range(5000)])])
        assert db.known(["old", "new"]) == [True, False]
        assert db.summary()["observations"] == 2
    assert (root / "observations.sqlite3").stat().st_size == limit
    with m.Store(root, limit + 2**20) as db:
        db.archive(2, "r", "v", 1, 1, "new", packed({"index.html": report()}))
        assert db.known(["old", "new"]) == [True, True]


def test_resilience_allure_browser_and_sanitized_review(tmp_path):
    folder = tmp_path / "results"
    folder.mkdir()
    obj = {"uuid": "secret", "historyId": "person", "status": "failed", "start": 1, "stop": 4}
    (folder / "test-result.json").write_text(json.dumps(obj))
    (folder / "index.html").write_bytes(report())
    with m.Store(tmp_path / "vault") as db:
        assert db.changed(55, folder, "allure", 0)["read"] == 1
        assert db.changed(55, folder, "playwright", 0)["read"] == 1
        assert db.changed(55, folder / "missing", "junit", 0)["missing"] == 1
        page = db.recent(55)
        assert len(page) == 3 and {x["outcome"] for x in page} == {"pass", "fail"}
        assert db.recent(56) == []
        assert "person" not in str(page) and "secret" not in str(page)
