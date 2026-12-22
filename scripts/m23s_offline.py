# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Offline, private observations only. No labels, approvals or pilot promotion."""
from __future__ import annotations

import base64
from collections import Counter
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import stat
import subprocess
import sys
import zipfile

from xml.etree.ElementTree import ParseError

if not __package__:
    here = Path(__file__).resolve().parent
    # The installed worker includes the Hub parser in its own private directory.
    sys.path.insert(0, str(here.parent if here.name == "scripts" else here))

if __package__ or here.name == "scripts":
    from scripts.m23s_exports import LIMIT, NoAttempts, allure, browser, junit, member, require, unpack
else:
    from m23s_exports import LIMIT, NoAttempts, allure, browser, junit, member, require, unpack

ROOT = Path.home() / ".local/share/m23s-collector"


def resident(path):
    if path.resolve() != path or path.is_symlink():
        return False
    info = path.stat()
    return stat.S_ISREG(info.st_mode) and not getattr(info, "st_flags", 0) & 0x40000000 and info.st_size <= LIMIT


def paths(source, root):
    if source in (1, 3, 4):
        subdir, pattern = {1: ("reports", "mac-*.xml"), 3: ("allure-results", "*-result.json"),
                           4: ("reports/allure-results", "*-result.json")}[source]
        folder = root / subdir
        if folder.resolve() == folder and folder.is_dir():
            for path in folder.iterdir():
                if path.match(pattern):
                    yield path
    if source in (2, 3):
        html = root / "playwright-report/index.html"
        if html.exists():
            yield html


def intake():
    if __package__ or here.name == "scripts":
        from scripts import m23s_intake
    else:
        import m23s_intake
    return m23s_intake


def is_storage_full(exc):
    """Python 3.10 only exposes SQLite's error message, newer versions expose result code 13."""
    code = getattr(exc, "sqlite_errorcode", None)
    if code is None:
        return exc.args == ("database or disk is full",)
    return code == getattr(sqlite3, "SQLITE_FULL", 13)


def key_write_flags():
    """Keep all 32 random bytes intact when the Windows CRT defaults to text mode."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if os.name == "nt":
        flags |= os.O_BINARY
    return flags


class Capacity(Exception):
    """A transaction exceeded the private database budget."""


PATTERNS = {"allure": "*-result.json", "junit": "*.xml", "playwright": "index.html", "mac": "mac-*.xml"}


class Store:
    """Project-scoped keyed tokens. SQLite receives only whitelisted fields."""

    def __init__(self, root, limit_bytes=256 * 1024 * 1024):
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(root == root.resolve() and (os.name == "nt" or root.stat().st_uid == os.getuid()))
        if os.name != "nt":
            root.chmod(0o700)
        key, db = root / "key", root / "observations.sqlite3"
        require(not key.is_symlink() and not db.is_symlink())
        if not key.exists():
            require(not db.exists())
            with os.fdopen(os.open(key, key_write_flags(), 0o600), "wb") as f:
                f.write(secrets.token_bytes(32))
        self.key = key.read_bytes()
        require(len(self.key) == 32)
        self.db = sqlite3.connect(db)
        if os.name != "nt":
            db.chmod(0o600)
        page = self.db.execute("PRAGMA page_size").fetchone()[0]
        if type(limit_bytes) is not int or limit_bytes < max(db.stat().st_size, page):
            self.db.close()
            raise Capacity()
        self.db.execute(f"PRAGMA max_page_count={limit_bytes // page}")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS batches (
                id TEXT PRIMARY KEY, source INTEGER, origin TEXT, run TEXT, revision TEXT,
                execution INTEGER, shard INTEGER, day INTEGER, declared INTEGER, observed INTEGER, delta INTEGER);
            CREATE TABLE IF NOT EXISTS observations (
                batch TEXT, position INTEGER, case_id TEXT, attempt INTEGER, outcome TEXT, duration INTEGER, tier TEXT,
                PRIMARY KEY(batch,position));
            CREATE TABLE IF NOT EXISTS report_details (
                batch TEXT, framework TEXT, format TEXT, requests INTEGER, failures INTEGER, avg REAL, p95 REAL);
        """)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    def identity(self, source, value):
        return hmac.digest(self.key, json.dumps([source, value]).encode(), "sha256").hex()[:32]

    def known(self, handles):
        return [bool(self.db.execute("SELECT 1 FROM batches WHERE id=?", (self.identity(0, h),)).fetchone())
                for h in handles]

    def archive(self, source, run, rev, execution, shard, handle, raw, day=0, kind=None):
        if kind is None:
            kind = {1: "junit", 2: "playwright"}.get(source)
        require(type(source) is int and source > 0 and kind in ("junit", "playwright", "auto") and run and rev and handle)
        z = unpack(raw)
        pieces = []
        if kind == "auto":
            reports = intake().from_zip(z)
            pieces = [piece for item in reports for piece in item.pieces]
            self.record(source, "ci", run, rev, execution, shard, day, handle, pieces, reports)
            return
        for name in sorted(z.namelist()):
            if kind == "junit" and name.endswith(".xml"):
                pieces.extend(junit(member(z, name)))
            if kind == "playwright" and name.split("/")[-1] == "index.html":
                data = member(z, name)
                if b"UEsDB" in data:
                    pieces.append(browser(data))
        self.record(source, "ci", run, rev, execution, shard, day, handle, pieces)

    def record(self, source, origin, run, rev, execution, shard, day, handle, pieces, reports=()):
        require((pieces or reports) and all(type(i) is int and i >= 0 for i in (execution, shard, day)))
        if self.known([handle])[0]:
            return
        token = self.identity(0, handle)
        data = []
        declared = observed = 0
        for total, rows in pieces:
            parents = sum(row[1] <= 1 for row in rows)
            require(rows and type(total) is int and total >= parents)
            declared += total
            observed += parents
            for key, att, state, duration, tier in rows:
                require(type(duration) is int and 0 <= duration <= 86400000 and 0 <= att <= 100)
                data.append((token, len(data), self.identity(source, ("case", key)), att, state, duration, tier))
        try:
            with self.db:
                self.db.execute("INSERT INTO batches VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
                    token, source, origin, self.identity(source, ("run", run)), self.identity(source, ("rev", rev))
                    if rev else None, execution, shard, day, declared, observed, declared - observed))
                self.db.executemany("INSERT INTO observations VALUES(?,?,?,?,?,?,?)", data)
                if self.sealer and execution <= 1 and any(row[4] in ("fail", "error") for row in data):
                    self.capture(source, origin, handle, pieces)
                for report in reports:
                    self.db.execute("INSERT INTO report_details VALUES(?,?,?,?,?,?,?)",
                                    (token, report.framework, report.format, *(report.load or (None,) * 4)))
        except sqlite3.OperationalError as exc:
            if is_storage_full(exc):
                raise Capacity() from exc
            raise

    sealer = None

    def capture(self, source, origin, handle, pieces):
        """Bind encrypted display text to an existing, exact first failure."""
        batch = self.identity(0, handle)
        existing = self.db.execute("""
            SELECT position, case_id, attempt, outcome, duration, tier
            FROM observations o JOIN batches b ON b.id=o.batch
            WHERE b.id=? AND b.source=? AND b.origin=? AND b.execution<=1
            AND o.attempt<=1 AND o.tier!='stub' AND o.outcome IN ('fail','error')
        """, (batch, source, origin)).fetchall()
        if not existing:
            return 0
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='local_context'").fetchone():
            seen = {pos for (pos,) in self.db.execute("SELECT position FROM local_context WHERE batch=?", (batch,))}
        else:
            seen = set()
        rows = [row for _, group in pieces for row in group]
        pending = {}
        for pos, case, *values in existing:
            if pos in seen or pos >= len(rows):
                continue
            row = rows[pos]
            if case != self.identity(source, ("case", row[0])) or values != list(row[1:]):
                continue
            detail = getattr(row, "detail", None)
            if detail:
                pending[f"{batch}.{pos}"] = json.dumps(detail, ensure_ascii=False)
        if not pending:
            return 0
        encrypted = self.sealer(pending)
        require(isinstance(encrypted, dict) and encrypted.keys() == pending.keys())
        values = []
        for key, box in encrypted.items():
            require(isinstance(box, str) and len(base64.b64decode(box, validate=True)) == len(pending[key].encode()) + 28)
            values.append((batch, int(key.split(".")[1]), box))
        self.db.execute("""CREATE TABLE IF NOT EXISTS local_context(
            batch TEXT, position INTEGER, box TEXT NOT NULL, PRIMARY KEY(batch,position),
            FOREIGN KEY(batch,position) REFERENCES observations(batch,position)) WITHOUT ROWID""")
        self.db.executemany("INSERT INTO local_context VALUES (?,?,?)", values)
        return len(values)

    def recent(self, source):
        cursor = self.db.execute("""
            SELECT source, origin, day, substr(case_id, 1, 10) AS token, outcome, duration, attempt, tier
            FROM batches b JOIN observations o ON o.batch=b.id
            WHERE (?=0 OR source=?) ORDER BY b.rowid DESC, o.position DESC LIMIT 100
        """, (source, source))
        keys = [field[0] for field in cursor.description]
        return [dict(zip(keys, row)) for row in cursor]

    def changed(self, source, folder, kind, since):
        require(type(source) is int and source > 0 and kind in PATTERNS)
        counts = Counter(read=0, excluded=0, invalid=0, missing=0, not_executed=0)
        if folder.resolve() != folder or not folder.is_dir():
            counts["missing"] = 1
            return dict(counts)
        for path in folder.iterdir():
            if not path.match(PATTERNS[kind]):
                continue
            try:
                info = path.lstat()
                if info.st_mtime_ns <= since:
                    continue
                if info.st_nlink != 1 or not resident(path):
                    counts["excluded"] += 1
                    continue
                self.local_file(source, path)
                counts["read"] += 1
            except NoAttempts as exc:
                counts["not_executed"] += exc.args[0]
            except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError,
                    ParseError, zipfile.BadZipFile, RuntimeError, RecursionError):
                counts["invalid"] += 1
        return dict(counts)

    def local_file(self, source, f):
        reader = intake()
        info = f.lstat()
        with reader.open_folder(f.parent, reader.discovery.stamp(f.parent)) as folder:
            raw = reader.stable_read(folder, f.name, info, limit=LIMIT)
        uid = hashlib.sha256(raw).hexdigest()
        if f.suffix == ".json":
            uid, pieces = allure(raw)
        elif f.suffix == ".xml":
            pieces = list(junit(raw))
        else:
            pieces = [browser(raw)]
        self.record(source, "local", uid, None, 0, 0, int(info.st_mtime // 86400),
                    ["local", source, uid], pieces)

    def scan(self, roots):
        counts = Counter(invalid=0, excluded=0, missing_roots=0)
        for source, root in roots.items():
            require(source in (1, 2, 3, 4))
            if not root.is_dir() or root.resolve() != root:
                counts["missing_roots"] += 1
                continue
            for f in paths(source, root):
                try:
                    if not resident(f):
                        counts["excluded"] += 1
                        continue
                    self.local_file(source, f)
                except NoAttempts as exc:
                    counts["not_executed"] += exc.args[0]
                except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError,
                        ParseError, zipfile.BadZipFile, RuntimeError, RecursionError):
                    counts["invalid"] += 1
        return dict(counts)

    def summary(self):
        if __package__:
            from scripts.m23s_review import pending_count
        else:
            from m23s_review import pending_count

        def scalar(sql):
            return self.db.execute(sql).fetchone()[0]
        return {
            "ready": False,
            "observations": scalar("SELECT count(*) FROM observations"),
            "retried": scalar("SELECT count(*) FROM observations WHERE attempt>1"),
            "count_gaps": scalar("SELECT count(*) FROM batches WHERE delta!=0"),
            "unreviewed_failures": pending_count(self.db),
            "archives": scalar("SELECT count(*) FROM batches WHERE origin='ci'"),
        }


def respond(store, request):
    if "approved" in request:
        return intake().ingest(store, request["source"], request["approved"])
    if "changed" in request:
        source, folder, kind, since = request["changed"]
        return store.changed(source, Path(folder), kind, since)
    if "view" in request:
        key = int(request["view"])
        return dict(store.summary(), recent=store.recent(key), reports=intake().recent(store, key))
    if "roots" in request:
        result = store.scan({int(k): Path(v) for k, v in request["roots"].items()})
        result.update(store.summary())
        return result
    if "handles" in request:
        return store.known(request["handles"])
    store.archive(*request["archive"], sys.stdin.buffer.read(LIMIT + 1), request["day"], request.get("kind"))
    return {"stored": True}


def seal(values):
    # The standalone macOS helper must never run without POSIX ownership checks.
    require(getattr(os, "getuid", None) is not None)
    helper = ROOT / "seal-review"
    for path in (helper, ROOT / "private/review.key"):
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077)
    try:
        result = subprocess.run([str(helper)], input=json.dumps(values).encode(), capture_output=True,
                                timeout=10, check=True, env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin"})
    except subprocess.SubprocessError as exc:
        raise ValueError("Private viewer unavailable") from exc
    return json.loads(result.stdout)


def worker():
    os.umask(0o077)
    request = json.loads(sys.stdin.buffer.readline())
    with Store(ROOT / "private", request.get("limit", 256 * 1024 * 1024)) as store:
        if (ROOT / "seal-review").is_file():
            store.sealer = seal
        print(json.dumps(respond(store, request)))


if __name__ == "__main__":
    try:
        worker()
    except Capacity:
        print(json.dumps({"full": True}))
