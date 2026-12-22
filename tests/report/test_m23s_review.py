# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Private, per-attempt judgments. All examples use isolated temporary stores."""
import json
import sqlite3

import pytest

from scripts import m23s_offline as offline


def api():
    from scripts import m23s_review
    return m23s_review


def query(**changes):
    return dict({"op": "list", "filter": "pending", "source": 0, "page": 0}, **changes)


def change(row, label, **changes):
    return dict(query(op="set", id=row["id"], version=row["version"], label=label), **changes)


def seed(db):
    db.record(1, "ci", "private-run", "rev", 1, 1, 8, "bundle", [(4, [
        ("employee@example.invalid", 1, "fail", 19, "live"),
        ("employee@example.invalid", 2, "pass", 3, "live"),
        ("hidden", 0, "pass", 12, "unknown"),
        ("ignored", 1, "error", 7, "stub"),
        ("ignored", 2, "fail", 3, "live"),
        ("other", 1, "skip", 0, "live")])])
    db.record(1, "ci", "rerun", "rev", 2, 1, 8, "again", [(1, [("x", 0, "fail", 1, "live")])])
    db.record(1, "local", "local", None, 0, 0, 7, "event", [(1, [
        ("employee@example.invalid", 0, "error", 5, "unknown")])])


@pytest.fixture
def db(tmp_path):
    with offline.Store(tmp_path / "vault") as store:
        seed(store)
        yield store.db


def test_positive_queue_retry_context_and_minimization(db):
    before = db.total_changes
    result = api().handle(db, query())
    assert result["pending"] == result["total"] == result["matches"] == 2
    assert result["classified"] == 0
    a, b = result["rows"]
    assert a["token"] == b["token"] and a["id"] != b["id"]
    assert (a["origin"], a["day"], a["duration"], a["position"]) == ("ci", 8, 19, 0)
    assert a["retry"] == "pass" and b["retry"] is None
    assert a["occurrences"] == 2 and a["label"] == "pending" and a["version"] == 0
    assert db.total_changes == before
    assert not db.execute("select 1 from sqlite_master where name='local_reviews'").fetchone()
    for secret in ("employee", "private-run", "example.invalid", "hidden", "revision", "approved"):
        assert secret not in json.dumps(result)


@pytest.mark.parametrize("label", ["product", "automation", "environment", "data"])
def test_positive_persist_only_one_failure_and_no_promotion(tmp_path, label):
    root = tmp_path / "vault"
    with offline.Store(root) as store:
        seed(store)
        snapshot = store.db.execute("select * from observations").fetchall()
        selected = api().handle(store.db, query())["rows"][0]
        result = api().handle(store.db, change(selected, label))
        assert result["pending"] == 1 and result["classified"] == 1
        assert result["rows"][0]["id"] != selected["id"]
    with offline.Store(root) as store:
        row, = api().handle(store.db, query(filter=label))["rows"]
        assert (row["id"], row["label"], row["version"]) == (selected["id"], label, 1)
        assert store.summary()["unreviewed_failures"] == 1 and not store.summary()["ready"]
        assert store.db.execute("select * from observations").fetchall() == snapshot


def test_resilience_correct_and_reopen_append_only(db):
    row = api().handle(db, query())["rows"][0]
    api().handle(db, change(row, "automation"))
    saved = api().handle(db, query(filter="reviewed"))["rows"][0]
    api().handle(db, change(saved, "data"))
    revised = api().handle(db, query(filter="reviewed"))["rows"][0]
    assert revised["version"] == 2 and revised["label"] == "data"
    result = api().handle(db, change(revised, "pending"))
    assert result["pending"] == 2 and result["classified"] == 0
    assert result["rows"][0]["version"] == 3
    assert db.execute("select label from local_reviews order by version").fetchall() == [
        ("automation",), ("data",), ("pending",)]


def test_negative_stale_double_click_same_label_and_aba(db):
    stale = api().handle(db, query())["rows"][0]
    api().handle(db, change(stale, "data"))
    with pytest.raises(api().Conflict):
        api().handle(db, change(stale, "data"))
    saved = api().handle(db, query(filter="data"))["rows"][0]
    with pytest.raises(api().Conflict):
        api().handle(db, change(saved, "data"))
    api().handle(db, change(saved, "pending"))
    with pytest.raises(api().Conflict):
        api().handle(db, change(stale, "product"))
    assert not db.in_transaction and db.execute("select count(*) from local_reviews").fetchone()[0] == 2


def test_negative_reject_non_candidates_and_unknown_batch(db):
    rows = db.execute("select batch,position from observations where case_id in "
                                      "(select case_id from observations where outcome='skip' or tier='stub' "
                                      "or attempt>1) and position>0").fetchall()
    assert sorted(position for _, position in rows) == [1, 3, 4, 5]
    for batch, position in rows:
        with pytest.raises(ValueError):
            api().handle(db, change({"id": f"{batch}.{position}", "version": 0}, "data"))
    with pytest.raises(ValueError):
        api().handle(db, change({"id": "f"*32+".0", "version": 0}, "data"))
    assert api().handle(db, query())["pending"] == 2


@pytest.mark.parametrize("fields", [
    {"op": "approve"}, {"label": None}, {"label": "product\n"}, {"label": "pending", "version": -1},
    {"version": True}, {"id": "0"}, {"id": None}, {"id": "a"*32+".-1"}, {"id": "a"*32+".1\n"},
    {"note": "raw text"}, {"page": True}, {"source": -1}, {"source": True}, {"filter": "unknown"},
    {"filter": None}, {"page": 1_000_001}, {"page": -1}, {"source": 2**63}, {"version": 2**63},
])
def test_boundary_reject_invalid_payloads_without_mutation(db, fields):
    row = api().handle(db, query())["rows"][0]
    payload = change(row, "product")
    payload.update(fields)
    with pytest.raises(ValueError):
        api().handle(db, payload)
    assert api().handle(db, query())["pending"] == 2


def test_cli_paged_source_filter_empty_and_last_page(db):
    empty = api().handle(db, query(source=9))
    assert empty["matches"] == 0 and empty["sources"] == [1]
    with pytest.raises(ValueError):
        api().handle(db, None)
    with pytest.raises(ValueError):
        api().handle(db, {})
    with pytest.raises(ValueError):
        api().handle(db, query(label="product"))
    assert api().handle(db, query(page=1))["page"] == 0


def test_boundary_more_than_one_page_and_new_batch(tmp_path):
    with offline.Store(tmp_path / "vault") as store:
        page = api().handle(store.db, query())
        assert page["total"] == 0 and page["rows"] == [] and page["sources"] == []
        for i in range(101):
            store.record(2, "local", i, None, 0, 0, i, i, [(1, [(i, 0, "fail", 9, "live")])])
        store.record(5, "local", "older", None, 0, 0, 0, "older", [(1, [("older", 0, "fail", 9, "live")])])
        page = api().handle(store.db, query(source=2))
        assert page["sources"] == [2, 5] and page["total"] == 102
        assert len(page["rows"]) == 100 and page["rows"][0]["day"] == 100
        last = api().handle(store.db, query(page=1, source=2))
        assert last["page"] == 1 and len(last["rows"]) == 1
        updated = api().handle(store.db, change(last["rows"][0], "product", page=1, source=2))
        assert updated["page"] == 0 and updated["matches"] == 100 and updated["counts"]["product"] == 1


def test_resilience_transaction_rolls_back_on_storage_error(db):
    row = api().handle(db, query())["rows"][0]
    db.execute("pragma query_only=on")
    with pytest.raises(sqlite3.OperationalError):
        api().handle(db, change(row, "environment"))
    assert not db.in_transaction and api().handle(db, query())["pending"] == 2


def test_positive_legacy_sqlite_full_without_error_code():
    exc = sqlite3.OperationalError("database or disk is full")
    assert offline.is_storage_full(exc)
    assert api().storage_exit_code(exc) == 5


def test_negative_unrelated_sqlite_errors_are_preserved():
    for text in ("database is locked", "database or disk is full\n", "disk I/O error"):
        exc = sqlite3.OperationalError(text)
        assert not offline.is_storage_full(exc)
        assert api().storage_exit_code(exc) == 2


def test_boundary_empty_sqlite_error_is_not_capacity():
    exc = sqlite3.OperationalError()
    assert not offline.is_storage_full(exc)
    assert api().storage_exit_code(exc) == 2


def test_resilience_sqlite_result_code_precedes_message():
    exc = sqlite3.OperationalError("database or disk is full")
    exc.sqlite_errorcode = 5
    assert not offline.is_storage_full(exc)
    assert api().storage_exit_code(exc) == 2
    exc = sqlite3.OperationalError("custom message")
    exc.sqlite_errorcode = 13
    assert offline.is_storage_full(exc)
    assert api().storage_exit_code(exc) == 5
