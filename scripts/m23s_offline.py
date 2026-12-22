# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Offline, private observations only. No labels, approvals or pilot promotion."""
from __future__ import annotations

import base64
from collections import Counter
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import sys
import zipfile

if not __package__:
    # The installed worker includes the Hub parser in its own private directory.
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here.parent if here.name == "scripts" else here))

from tools.core.safe_xml import ParseError, safe_fromstring

LIMIT = 48 * 1024 * 1024
ROOT = Path.home() / ".local/share/m23s-collector"
STATES = {"passed": "pass", "failed": "fail", "skipped": "skip", "broken": "error",
          "unknown": "unknown", "timedOut": "fail", "interrupted": "error"}


def require(ok):
    if not ok:
        raise ValueError("invalid observation")


def member(z, name):
    require(z.getinfo(name).file_size <= LIMIT)
    return z.read(name)


def unpack(raw):
    require(len(raw) <= LIMIT)
    z = zipfile.ZipFile(io.BytesIO(raw))
    names = z.namelist()
    require(len(names) == len(set(names)) <= 10000)
    require(sum(i.file_size for i in z.infolist() if i.filename.endswith((".xml", ".json", "index.html"))) <= 4 * LIMIT)
    return z


def junit(raw):
    require(b"\x00" not in raw)
    root = safe_fromstring(raw)
    for suite in root.iter("testsuite"):
        rows = []
        for case in suite.findall("testcase"):
            # JUnit can count multiple subreports for one parent. Keep both
            # denominators and never manufacture the missing case identities.
            status = next((state for tag, state in (("error", "error"), ("failure", "fail"), ("skipped", "skip"))
                           if case.find(tag) is not None), "pass")
            duration = float(case.attrib["time"])
            require(0 <= duration <= 86400 and case.get("name"))
            rows.append(((case.get("classname", ""), case.get("name")), 0, status, round(duration * 1000), "unknown"))
        counts = Counter(row[2] for row in rows)
        for attr, state in (("errors", "error"), ("failures", "fail"), ("skipped", "skip")):
            require(int(suite.attrib[attr]) == counts[state])
        yield int(suite.attrib["tests"]), rows


class NoAttempts(ValueError):
    """A valid local summary with no attempts to import."""


def browser(raw):
    match = re.search(rb"UEsDB[A-Za-z0-9+/=]{64,}", raw)
    require(match)
    z = unpack(base64.b64decode(match[0], validate=True))
    info = json.loads(member(z, "report.json"))
    rows = []
    empty = 0
    for group in info["files"]:
        for test in json.loads(member(z, group["fileId"] + ".json"))["tests"]:
            require(test["testId"] and isinstance(test["results"], list))
            if not test["results"]:
                empty += 1
            for i, attempt in enumerate(test["results"]):
                require(attempt["retry"] == i)
                rows.append((test["testId"], i + 1, STATES[attempt["status"]], attempt["duration"], "unknown"))
    if empty and not rows and empty == info["stats"]["total"] == info["stats"]["skipped"]:
        raise NoAttempts(empty)
    require(not empty)
    return info["stats"]["total"], rows


def allure(raw):
    obj = json.loads(raw)
    require(isinstance(obj, dict) and obj["uuid"] and obj["historyId"])
    tags = {x["value"].lower() for x in obj.get("labels", []) if x.get("name") == "tag"}
    tier = "live" if "live" in tags else "unknown"
    if any(t.startswith(("stub", "mock")) for t in tags):
        tier = "stub"
    attempt = next((int(p["value"]) + 1 for p in obj.get("parameters", []) if p["name"].lower() == "retry"), 0)
    row = obj["historyId"], attempt, STATES[obj["status"]], obj["stop"] - obj["start"], tier
    return obj["uuid"], [(int(attempt <= 1), [row])]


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


class Capacity(Exception):
    """A transaction exceeded the private database budget."""


PATTERNS = {"allure": "*-result.json", "junit": "*.xml", "playwright": "index.html", "mac": "mac-*.xml"}


class Store:
    """Project-scoped keyed tokens. SQLite receives only whitelisted fields."""

    def __init__(self, root, limit_bytes=256 * 1024 * 1024):
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(root == root.resolve() and root.stat().st_uid == os.getuid())
        root.chmod(0o700)
        key, db = root / "key", root / "observations.sqlite3"
        require(not key.is_symlink() and not db.is_symlink())
        if not key.exists():
            require(not db.exists())
            with os.fdopen(os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                f.write(secrets.token_bytes(32))
        self.key = key.read_bytes()
        require(len(self.key) == 32)
        self.db = sqlite3.connect(db)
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
        require(type(source) is int and source > 0 and kind in ("junit", "playwright") and run and rev and handle)
        z = unpack(raw)
        pieces = []
        for name in sorted(z.namelist()):
            if kind == "junit" and name.endswith(".xml"):
                pieces.extend(junit(member(z, name)))
            if kind == "playwright" and name.split("/")[-1] == "index.html":
                data = member(z, name)
                if b"UEsDB" in data:
                    pieces.append(browser(data))
        self.record(source, "ci", run, rev, execution, shard, day, handle, pieces)

    def record(self, source, origin, run, rev, execution, shard, day, handle, pieces):
        require(pieces and all(type(i) is int and i >= 0 for i in (execution, shard, day)))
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
        except sqlite3.OperationalError as exc:
            if getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
                raise Capacity() from exc
            raise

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
        with os.fdopen(os.open(f, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= LIMIT)
            raw = stream.read(LIMIT + 1)
            require(len(raw) == info.st_size and info.st_mtime_ns == os.fstat(stream.fileno()).st_mtime_ns)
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
        def scalar(sql):
            return self.db.execute(sql).fetchone()[0]
        return {
            "ready": False,
            "observations": scalar("SELECT count(*) FROM observations"),
            "retried": scalar("SELECT count(*) FROM observations WHERE attempt>1"),
            "count_gaps": scalar("SELECT count(*) FROM batches WHERE delta!=0"),
            "unreviewed_failures": scalar(
                "SELECT count(*) FROM observations JOIN batches ON batch=id WHERE outcome IN ('fail','error') "
                "AND tier!='stub' AND attempt<=1 AND execution<=1"),
            "archives": scalar("SELECT count(*) FROM batches WHERE origin='ci'"),
        }


def worker():
    os.umask(0o077)
    request = json.loads(sys.stdin.buffer.readline())
    with Store(ROOT / "private", request.get("limit", 256 * 1024 * 1024)) as store:
        if "changed" in request:
            source, folder, kind, since = request["changed"]
            result = store.changed(source, Path(folder), kind, since)
        elif "view" in request:
            result = dict(store.summary(), recent=store.recent(int(request["view"])))
        elif "roots" in request:
            result = store.scan({int(k): Path(v) for k, v in request["roots"].items()})
            result.update(store.summary())
        elif "handles" in request:
            result = store.known(request["handles"])
        else:
            store.archive(*request["archive"], sys.stdin.buffer.read(LIMIT + 1), request["day"], request.get("kind"))
            result = {"stored": True}
        print(json.dumps(result))


if __name__ == "__main__":
    try:
        worker()
    except Capacity:
        print(json.dumps({"full": True}))
