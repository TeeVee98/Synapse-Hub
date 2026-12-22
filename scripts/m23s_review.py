# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Local individual judgments. Never create ground truth, training labels or approvals."""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time

LABELS = ("product", "automation", "environment", "data")
FILTERS = ("all", "reviewed", "pending", *LABELS)
PAGE_SIZE = 100
ELIGIBLE = """
WITH eligible AS (
SELECT o.batch, o.position, o.case_id, o.outcome, o.duration, o.attempt, o.tier,
       b.source, b.origin, b.day
FROM observations o JOIN batches b ON b.id=o.batch
WHERE o.outcome IN ('fail','error') AND o.tier!='stub' AND o.attempt<=1 AND b.execution<=1
), m23_candidates AS (
"""
WITHOUT_REVIEWS = """
    SELECT c.*, 'pending' label, 0 version FROM eligible c
)
"""
WITH_REVIEWS = """
    SELECT c.*, coalesce(r.label,'pending') label, coalesce(r.version,0) version
    FROM eligible c LEFT JOIN local_reviews r
    ON r.batch=c.batch AND r.position=c.position AND r.version=(
        SELECT max(h.version) FROM local_reviews h WHERE h.batch=c.batch AND h.position=c.position)
)
"""
SCHEMA = """
CREATE TABLE IF NOT EXISTS local_reviews(
    batch TEXT NOT NULL, position INTEGER NOT NULL, version INTEGER NOT NULL,
    label TEXT NOT NULL CHECK(label IN ('product','automation','environment','data','pending')),
    changed_at INTEGER NOT NULL,
    PRIMARY KEY(batch,position,version),
    FOREIGN KEY(batch,position) REFERENCES observations(batch,position)
) WITHOUT ROWID
"""


class Conflict(ValueError):
    """An existing decision changed since the last view."""


def validate(req):
    if type(req) is not dict or req.get("op") not in ("list", "set"):
        raise ValueError("Unknown action")
    write = req["op"] == "set"
    keys = {"op", "source", "page", "filter"}
    if write:
        keys.update(("id", "label", "version"))
    if set(req) != keys or req["filter"] not in FILTERS:
        raise ValueError("Invalid fields")
    for name in ("page", "source", "version"):
        value = req.get(name, 0)
        if type(value) is not int or not 0 <= value <= 1_000_000:
            raise ValueError("Invalid integer")
    if write:
        if req["label"] not in (*LABELS, "pending"):
            raise ValueError("Invalid classification")
        if not isinstance(req["id"], str) or not re.fullmatch(r"[a-f0-9]{32}\.(?:0|[1-9][0-9]{0,8})", req["id"]):
            raise ValueError("Invalid observation")


def has_history(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_reviews'").fetchone())


# Compile both fixed query sets at import. Request fields only bind to placeholders.
_STATEMENTS = {
    "pending": "SELECT count(*) FROM m23_candidates WHERE label='pending'",
    "current": "SELECT label, version FROM m23_candidates WHERE batch=? AND position=?",
    "totals": "SELECT label, source, count(*) FROM m23_candidates GROUP BY label, source",
    "count": """SELECT count(*) FROM m23_candidates WHERE (?=0 OR source=?) AND
                (?='all' OR label=? OR (?='reviewed' AND label!='pending'))""",
    "page": """
        , history AS (
            SELECT *, count(*) OVER (PARTITION BY source,case_id) occurrences FROM m23_candidates
        ), visible AS (
            SELECT * FROM history WHERE (?=0 OR source=?) AND
            (?='all' OR label=? OR (?='reviewed' AND label!='pending'))
            ORDER BY day DESC, batch, position LIMIT ? OFFSET ?
        )
        SELECT v.batch||'.'||v.position id, v.position, substr(v.case_id,1,10) token, v.source,
               v.origin, v.day, v.duration, v.attempt, v.tier, v.outcome, v.occurrences,
               v.label, v.version,
               (SELECT a.outcome FROM observations a
                WHERE a.batch=v.batch AND a.case_id=v.case_id AND v.attempt=1 AND a.attempt>1
                ORDER BY a.attempt DESC, a.position DESC LIMIT 1) retry
        FROM visible v ORDER BY v.day DESC, v.batch, v.position
    """,
}
_QUERIES = {
    present: {name: "".join((ELIGIBLE, history, statement)) for name, statement in _STATEMENTS.items()}
    for present, history in ((False, WITHOUT_REVIEWS), (True, WITH_REVIEWS))
}


def pending_count(db):
    return db.execute(_QUERIES[has_history(db)]["pending"]).fetchone()[0]


def append(db, req):
    batch, pos = req["id"].split(".")
    key = (batch, int(pos))
    row = db.execute(_QUERIES[has_history(db)]["current"], key).fetchone()
    if row is None:
        raise ValueError("Not a candidate")
    if row[1] != req["version"] or row[0] == req["label"]:
        raise Conflict("Reload before saving")
    db.execute(SCHEMA)
    db.execute("INSERT INTO local_reviews VALUES (?,?,?,?,?)",
               (*key, row[1] + 1, req["label"], int(time.time())))


def snapshot(db, req):
    # Only failure candidates enter the window, never the complete observation history.
    queries = _QUERIES[has_history(db)]
    counts = dict.fromkeys((*LABELS, "pending"), 0)
    sources = set()
    for label, source, count in db.execute(queries["totals"]):
        counts[label] += count
        sources.add(source)
    total, pending = sum(counts.values()), counts["pending"]
    params = (req["source"], req["source"], req["filter"], req["filter"], req["filter"])
    matches = db.execute(queries["count"], params).fetchone()[0]
    page = min(req["page"], max(0, (matches - 1) // PAGE_SIZE))
    cur = db.execute(queries["page"], (*params, PAGE_SIZE, page * PAGE_SIZE))
    names = [col[0] for col in cur.description]
    rows = [dict(zip(names, row)) for row in cur]
    return dict(rows=rows, sources=sorted(sources), counts=counts, matches=matches, total=total, pending=pending,
                classified=total - pending, page=page, page_size=PAGE_SIZE)


def handle(db, request):
    validate(request)
    write = request["op"] == "set"
    with db:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write:
            append(db, request)
        return snapshot(db, request)


def attach_boxes(db, page, entries):
    """Expose only sealed cells for visible rows with a current source grant."""
    if not entries or not db.execute("SELECT 1 FROM sqlite_master WHERE name='local_context'").fetchone():
        return
    active = {(int(slot), "ci") for slot, entry in entries.items() if entry.get("repo")}
    active.update((int(item.get("scope", slot)), "local") for slot, item in entries.items() if item.get("folder"))
    for row in page["rows"]:
        if (row["source"], row["origin"]) not in active:
            continue
        batch, position = row["id"].split(".")
        cell = db.execute("SELECT box FROM local_context WHERE batch=? AND position=?", (batch, int(position))).fetchone()
        if cell:
            row["box"] = cell[0]


def storage_exit_code(exc):
    """Keep the standalone review CLI independent of the collector on Python 3.10."""
    code = getattr(exc, "sqlite_errorcode", None)
    if code is None:
        return 5 if exc.args == ("database or disk is full",) else 2
    return 5 if code == getattr(sqlite3, "SQLITE_FULL", 13) else 2


def main():
    import fcntl
    # No report files, source credentials, free text or command-line identifiers.
    os.umask(0o077)
    root = Path.home() / ".local/share/m23s-collector"
    file = root / "private/observations.sqlite3"
    if file.resolve() != file or file.stat().st_uid != os.getuid() or file.stat().st_mode & 0o077:
        raise ValueError("Unsafe database")
    request = json.loads(sys.stdin.buffer.readline(2048))
    validate(request)
    write = request["op"] == "set"
    with (root / "cycle.lock").open("a") as lock:
        fcntl.flock(lock, (fcntl.LOCK_EX if write else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        mode = "rw" if write else "ro"
        with contextlib.closing(sqlite3.connect(file.as_uri() + "?mode=" + mode, uri=True, timeout=1)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("PRAGMA foreign_keys=ON")
            config = json.loads((root / "sources.json").read_bytes())
            if write:
                limit = config["limit"]
                page_size = db.execute("PRAGMA page_size").fetchone()[0]
                if type(limit) is not int or limit < file.stat().st_size:
                    return 5
                db.execute(f"PRAGMA max_page_count={limit // page_size}")
            result = handle(db, request)
            attach_boxes(db, result, config.get("sources", {}))
            result["used"] = file.stat().st_size
            print(json.dumps(result))
            return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Conflict:
        raise SystemExit(4) from None
    except BlockingIOError:
        raise SystemExit(3) from None
    except sqlite3.Error as exc:
        raise SystemExit(storage_exit_code(exc)) from None
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise SystemExit(2) from None
