# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Only authorized, page-local sealed context is available to the native viewer."""
import io
import json
import os
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import m23s_offline as off
from scripts import m23s_review as api
from tests.report.test_m23s_private_context import sample, seal
from tests.report.test_m23s_review import query, change


@pytest.fixture
def db(tmp_path):
    with off.Store(tmp_path / "vault") as store:
        store.sealer = seal
        for src, origin in [(1, "ci"), (2, "local"), (3, "local")]:
            store.record(src, origin, "run", None, 1, 1, src, src, sample())
        yield store.db


def test_positive_read_only_scoped_ciphertext_and_no_plaintext(db):
    page = api.handle(db, query())
    before = db.total_changes
    grants = {"1": {"repo": 77}, "8": {"scope": 2, "folder": "local"}}
    api.attach_boxes(db, page, grants)
    assert [bool(r.get("box")) for r in page["rows"]] == [False, True, True]
    assert db.total_changes == before
    assert "customer-secret" not in json.dumps(page)
    for row in page["rows"][1:]:
        batch, pos = row["id"].split(".")
        assert row["box"] == db.execute("select box from local_context where batch=? and position=?", (batch, pos)).fetchone()[0]


def test_negative_no_grant_or_wrong_origin(db):
    page = api.handle(db, query())
    api.attach_boxes(db, page, {"1": {"folder": "local"}, "2": {"repo": 10}})
    assert not any("box" in row for row in page["rows"])
    api.attach_boxes(db, page, {})
    assert not any("box" in row for row in page["rows"])


def test_boundary_empty_and_old_database(tmp_path):
    with off.Store(tmp_path / "empty") as store:
        page = api.handle(store.db, query())
        api.attach_boxes(store.db, page, {})
        assert page["rows"] == []
        store.record(1, "ci", "x", None, 0, 0, 1, "b", sample())
        page = api.handle(store.db, query())
        api.attach_boxes(store.db, page, {"1": {"repo": 2}})
        assert "box" not in page["rows"][0]


def test_resilience_edit_does_not_change_details_or_leak_to_general_queries(db):
    row = api.handle(db, query(source=1))["rows"][0]
    assert "box" not in row
    page = api.handle(db, change(row, "environment", filter="reviewed"))
    api.attach_boxes(db, page, {"1": {"repo": 55}})
    assert len(page["rows"]) == 1 and page["rows"][0]["box"]
    assert page["rows"][0]["id"] == row["id"]
    assert api.handle(db, query())["pending"] == 2


def test_cli_attaches_only_encrypted_context_to_native_response(tmp_path, monkeypatch, capsys):
    home = tmp_path.resolve()
    root = home / ".local/share/m23s-collector"
    with off.Store(root / "private") as store:
        store.sealer = seal
        store.record(1, "ci", "run", None, 1, 1, 2, 1, sample())
    (root / "sources.json").write_text(json.dumps({"sources": {"1": {"repo": 20}}}))
    monkeypatch.setattr(api.Path, "home", classmethod(lambda cls: home))
    if os.name != "posix":
        # Simulate the macOS owner and mode bits for the native viewer contract.
        stat_fn = api.Path.stat
        dbfile = root / "private/observations.sqlite3"

        def mac_stat(path, *args, **kwargs):
            info = stat_fn(path, *args, **kwargs)
            if path == dbfile:
                return SimpleNamespace(st_uid=0, st_mode=0o600, st_size=info.st_size)
            return info

        monkeypatch.setattr(api.os, "getuid", lambda: 0, raising=False)
        monkeypatch.setattr(api.Path, "stat", mac_stat)
    monkeypatch.setattr(api.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(query()).encode())))
    lock = SimpleNamespace(LOCK_SH=1, LOCK_EX=2, LOCK_NB=4, flock=Mock())
    monkeypatch.setitem(api.sys.modules, "fcntl", lock)
    old = os.umask(0o077)
    try:
        assert api.main() == 0
    finally:
        os.umask(old)
    result = capsys.readouterr()
    assert lock.flock.call_args.args[1] == 5
    assert not result.err and "customer-secret" not in result.out
    assert json.loads(result.out)["rows"][0]["box"]
