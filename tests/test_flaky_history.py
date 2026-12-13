# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
from dataclasses import replace
from datetime import timedelta
from concurrent.futures import ProcessPoolExecutor
import pytest
from test_flaky_events import parse, xml
from tools.lint.flaky_events import timestamp


def write(path, event):
    from tools.core import flaky_history as h

    return h._record_batch_at(path, (event,), timestamp(event.completed_utc))


def test_positive_restarts(tmp_path):
    event = parse(tmp_path, xml())[0]
    path = tmp_path / "history.db"
    assert write(path, event) == 1 and write(path, event) == 0
    from tools.core import flaky_history as h

    with h.store(path, event.repo_id) as db:
        assert h.history(db, event.test_key) == (event,)
        assert db.execute("pragma integrity_check").fetchone()[0] == "ok"


def test_negative_conflict(tmp_path):
    event = parse(tmp_path, xml())[0]
    path = tmp_path / "history.db"
    assert write(path, event) == 1
    for bad in (
        replace(event, outcome="SKIP"),
        replace(event, repo_id="gh:44"),
        replace(event, shards=2),
        replace(event, trusted=False),
    ):
        with pytest.raises(ValueError):
            write(path, bad)


def test_boundary_retention(tmp_path):
    from tools.core import flaky_history as h

    event = parse(tmp_path, xml())[0]
    path = tmp_path / "history.db"
    cutoff = timestamp(event.completed_utc) + timedelta(days=30)
    assert h._record_batch_at(path, (event,), cutoff) == 1
    with pytest.raises(ValueError):
        h._record_batch_at(path, (event,), cutoff + timedelta(seconds=1))
    with pytest.raises(ValueError):
        h._record_batch_at(path, (), cutoff)


def test_resilience_concurrent(tmp_path):
    event = parse(tmp_path, xml())[0]
    path = tmp_path / "history.db"
    with ProcessPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, [path, path], [event, event]))
    assert sorted(results) == [0, 1]
    from tools.core import flaky_history as h

    with pytest.raises(RuntimeError), h.store(path, event.repo_id) as db:
        db.execute("DELETE FROM events")
        raise RuntimeError("transaction interrupted")
    with h.store(path, event.repo_id) as db:
        assert h.history(db, event.test_key) == (event,)


def test_database_contract(tmp_path):
    import sqlite3
    from contextlib import closing
    from tools.core import flaky_history as h

    path = tmp_path / "db"
    with h.store(path, "gh:1") as db:
        assert db.in_transaction
        assert db.execute("pragma foreign_keys").fetchone() == (1,)
        assert db.execute("pragma user_version").fetchone() == (1,)
        objects = {x[0] for x in db.execute("select name from sqlite_master")}
        assert {"scope", "events", "batches", "episodes", "outbox", "evidence"} <= objects
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("pragma user_version=2")
    with pytest.raises(ValueError, match="Unsupported"), h.store(path, "gh:1") as opened:
        assert opened.in_transaction
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("pragma user_version=0")
    with pytest.raises(ValueError, match="Unrecognized"), h.store(path, "gh:1") as opened:
        assert opened.in_transaction
    with pytest.raises(ValueError, match="Missing"), h.store(path, "") as opened:
        assert opened.in_transaction


def test_matrix_batches(tmp_path):
    from tools.core import flaky_history as h

    path = tmp_path / "history.db"
    event = parse(tmp_path, xml())[0]
    other = parse(tmp_path, xml(), env_key="windows")[0]
    lab = parse(tmp_path, xml(name="labcase"), lane="lab")[0]
    for e in (event, other, lab):
        assert write(path, e) == 1
    with pytest.raises(ValueError, match="Mixed"):
        h._record_batch_at(path, (event, other), timestamp(event.completed_utc))
    with pytest.raises(ValueError, match="Ambiguous"):
        h._record_batch_at(path, (event, event), timestamp(event.completed_utc))
    with pytest.raises(ValueError, match="retention"):
        h._record_batch_at(path, (event,), timestamp(event.completed_utc) - timedelta(seconds=1))

    with pytest.raises(ValueError, match="workflow"):
        write(path, replace(event, workflow="another"))
    with pytest.raises(ValueError, match="lane"):
        write(path, replace(event, lane="lab"))


def test_public_batch_contract(tmp_path):
    from tools.core import flaky_history as h
    from datetime import datetime, timezone
    from inspect import signature

    assert tuple(signature(h.record_batch).parameters) == ("database", "events")
    when = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    event = parse(tmp_path, xml(), started_utc=when, completed_utc=when)[0]
    path = tmp_path / "ci.db"
    assert h.record_batch(path, (event,)) == 1
    assert h.record_batch(database=path, events=(event,)) == 0
    with pytest.raises(ValueError, match="No events"):
        h.record_batch(path, ())
