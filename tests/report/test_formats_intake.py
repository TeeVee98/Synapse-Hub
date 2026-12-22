# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Privacy, persistence and delivery boundaries for authorized exports."""
import json
import os
import time

import pytest

from scripts import m23s_control as control
from scripts import m23s_offline as offline
from tests.report.test_lite_control import empty
from tests.report.test_m23s_offline import packed, xml


def access():
    from scripts import m23s_intake
    return m23s_intake


def source(tmp_path):
    cfg = empty()
    root = tmp_path / "example"
    reports = root / "reports"
    reports.mkdir(parents=True)
    (root / "appium.yml").touch()
    control.edit(cfg, {"op": "project", "allow": True, "folder": str(root), "folders": [str(reports)]})
    return cfg["sources"]["10"], reports


def test_positive_offline_only_storage_and_replay(tmp_path):
    entry, folder = source(tmp_path)
    (folder / "results.jtl").write_text("elapsed,success,label\n100,true,secret\n200,false,secret")
    (folder / "junit.xml").write_bytes(xml(2))
    entry["since"] = 0
    with offline.Store(tmp_path / "db") as store:
        for _ in range(2):
            answer = offline.respond(store, {"source": 10, "approved": entry})
            assert answer["invalid"] == 0
        snapshot = offline.respond(store, {"view": 10})
        assert snapshot["observations"] == 2 and snapshot["unreviewed_failures"] == 1
        loads = [r for r in snapshot["reports"] if r["framework"] == "JMeter"]
        assert len(loads) == 1 and loads[0]["requests"] == 2 and loads[0]["failures"] == 1
        assert loads[0]["avg"] == 150
        assert any(r["framework"] == "Appium" and r["format"] == "JUnit" for r in snapshot["reports"])
        assert offline.respond(store, {"view": 12})["reports"] == []
    for private in (b"secret", b"appium.yml", b"client-private", bytes(tmp_path)):
        assert private not in (tmp_path / "db/observations.sqlite3").read_bytes()


def test_negative_scope_changed_and_links(tmp_path):
    m = access()
    entry, folder = source(tmp_path)
    entry["since"] = 0
    external = tmp_path / "external"
    external.write_bytes(xml())
    (folder / "junit.xml").symlink_to(external)
    os.link(external, folder / "results.xml")
    (folder / "test.xml").write_bytes(b"<!DOCTYPE foo><bad/>")
    (folder / "credentials.json").write_bytes(b"private")
    with offline.Store(tmp_path / "db") as store:
        r = m.ingest(store, 10, entry)
        assert r["read"] == 0 and r["excluded"] == 2 and r["invalid"] == 1
        entry["folders"][str(tmp_path)] = [1, 2]
        with pytest.raises(ValueError):
            m.ingest(store, 10, entry)
        assert store.summary()["observations"] == 0


def test_boundary_before_consent_never_read_and_invalid_source(tmp_path):
    m = access()
    entry, folder = source(tmp_path)
    (folder / "results.xml").write_bytes(b"malformed")
    entry["since"] = time.time_ns() + 1_000_000
    with offline.Store(tmp_path / "db") as store:
        assert m.ingest(store, 10, entry)["invalid"] == 0
        for n in (0, -1, None, True):
            with pytest.raises(ValueError):
                m.ingest(store, n, entry)
        assert m.recent(store, 0) == []


def test_resilience_mixed_ci_with_duplicate_data_and_bad_zip(tmp_path):
    m = access()
    body = {"metrics": {"http_req_duration": {"avg": 5}, "http_reqs": {"count": 10},
                        "http_req_failed": {"value": .2}}}
    raw = packed({"reports/junit.xml": xml(2), "load/k6.json": json.dumps(body), "data/token.txt": "secret"})
    with offline.Store(tmp_path / "db") as store:
        for _ in range(2):
            store.archive(92, "run", "rev", 1, 1, "handle", raw, kind="auto")
        assert store.summary()["archives"] == 1
        assert len(m.recent(store, 92)) == 2
        assert store.summary()["observations"] == 2
        for files in ({"test.xml": xml(), "summary.json": "null"}, {"../test.xml": xml()}, {"misc.js": "bad"}):
            with pytest.raises(ValueError):
                store.archive(92, "r", "v", 1, 1, "bad", packed(files), kind="auto")
        assert not store.known(["bad"])[0]
        assert len(m.recent(store, 0)) == 2


def test_negative_handle_limits_and_null(tmp_path):
    m = access()
    entry, folder = source(tmp_path)
    entry["since"] = 0
    (folder / "results.xml").write_bytes(xml())
    with offline.Store(tmp_path / "db") as store:
        with pytest.raises(ValueError):
            m.ingest(store, 10, dict(entry, since=-1))
        assert m.ingest(store, 10, entry)["read"] == 1
        assert m.recent(store, 0)[0]["requests"] is None
