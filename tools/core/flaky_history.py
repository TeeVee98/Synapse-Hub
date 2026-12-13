# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Single-repository event ledger with atomic finalization and bounded lock waits."""

from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from typing import Iterator
from tools.lint.flaky_events import RunEvent, timestamp, fingerprint


@contextmanager
def store(database: Path, repo_id: str) -> Iterator[sqlite3.Connection]:
    if not repo_id:
        raise ValueError("Missing repository")
    with closing(sqlite3.connect(database, timeout=5)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            if db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                raise ValueError("Unrecognized database")
            db.execute("CREATE TABLE scope(repo TEXT PRIMARY KEY)")
            db.execute("INSERT INTO scope VALUES(?)", (repo_id,))
            db.execute("CREATE TABLE producers(environment TEXT PRIMARY KEY,workflow TEXT NOT NULL)")
            db.execute("CREATE TABLE batches(id TEXT PRIMARY KEY, digest TEXT NOT NULL, completed TEXT NOT NULL)")
            db.execute(
                "CREATE TABLE events(batch TEXT REFERENCES batches(id) ON DELETE CASCADE,test_key TEXT,started TEXT,payload TEXT NOT NULL,PRIMARY KEY(batch,test_key))"
            )
            db.execute("CREATE INDEX evidence ON events(test_key, started)")
            db.execute("CREATE TABLE episodes(test_key TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            db.execute(
                "CREATE TABLE outbox(id TEXT PRIMARY KEY, state TEXT NOT NULL, payload TEXT NOT NULL, lease_until REAL DEFAULT 0, lease_id TEXT, reference TEXT, attempts INTEGER DEFAULT 0, created INTEGER DEFAULT (CAST(strftime('%s','now') AS INTEGER)))"
            )
            db.execute("PRAGMA user_version=1")
        elif version != 1:
            raise ValueError("Unsupported history version")
        if db.execute("SELECT repo FROM scope").fetchall() != [(repo_id,)]:
            raise ValueError("Repository mismatch")
        yield db


def append(db: sqlite3.Connection, events: tuple[RunEvent, ...], now: datetime) -> int:
    if not events or len(events) > 100000:
        raise ValueError("Invalid batch size")
    first = events[0]
    cutoff = now - timedelta(days=30)
    if not cutoff <= timestamp(first.completed_utc) <= now:
        raise ValueError("Run outside retention window")
    if db.execute("SELECT repo FROM scope").fetchone()[0] != first.repo_id:
        raise ValueError("Repository mismatch")
    db.execute("INSERT OR IGNORE INTO producers VALUES(?,?)", (first.env_key, first.workflow))
    if (
        db.execute("SELECT workflow FROM producers WHERE environment=?", (first.env_key,)).fetchone()[0]
        != first.workflow
    ):
        raise ValueError("Unapproved workflow change")
    batch = fingerprint(first.workflow, first.run_id, str(first.attempt), first.env_key, first.lane)
    rows = {}
    shards = set()
    for event in events:
        if not event.trusted or any(
            getattr(first, k) != getattr(event, k)
            for k in (
                "repo_id",
                "workflow",
                "env_key",
                "run_id",
                "attempt",
                "pr",
                "sha",
                "started_utc",
                "completed_utc",
                "shards",
                "lane",
                "definition",
            )
        ):
            raise ValueError("Mixed or untrusted batch")
        shards.add(event.shard)
        if event.test_key in rows:
            raise ValueError("Ambiguous duplicate test")
        rows[event.test_key] = json.dumps(asdict(event), sort_keys=True)
    if len(shards) != first.shards:
        raise ValueError("Incomplete shards")
    other_lane = "lab" if first.lane == "main" else "main"
    peer = fingerprint(first.workflow, first.run_id, str(first.attempt), first.env_key, other_lane)
    if any(key in rows for (key,) in db.execute("SELECT test_key FROM events WHERE batch=?", (peer,))):
        raise ValueError("Test appears in both lanes")
    digest = fingerprint(*sorted(rows.values()))
    prior = db.execute("SELECT digest FROM batches WHERE id=?", (batch,)).fetchone()
    if prior:
        if prior[0] != digest:
            raise ValueError("Conflicting replay")
        return 0
    db.execute("DELETE FROM batches WHERE completed < ?", (cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"),))
    db.execute("INSERT INTO batches VALUES(?,?,?)", (batch, digest, first.completed_utc))
    db.executemany(
        "INSERT INTO events VALUES(?,?,?,?)",
        ((batch, key, first.started_utc, payload) for key, payload in rows.items()),
    )
    return len(rows)


def history(db: sqlite3.Connection, test_key: str) -> tuple[RunEvent, ...]:
    rows = db.execute("SELECT payload FROM events WHERE test_key=? ORDER BY started,batch", (test_key,))
    return tuple(RunEvent(**json.loads(row[0])) for row in rows)


def record_batch(database: Path, events: tuple[RunEvent, ...]) -> int:
    """Commit a complete CI batch against the writer's current UTC clock."""
    return _record_batch_at(database, events, datetime.now(timezone.utc))


def _record_batch_at(database: Path, events: tuple[RunEvent, ...], now: datetime) -> int:
    if not events:
        raise ValueError("No events")
    with store(database, events[0].repo_id) as db:
        return append(db, events, now)
