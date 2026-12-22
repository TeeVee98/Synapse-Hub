# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Explicit source grants and isolated, bounded local report collection."""
import copy
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import time

from desktop import storage as service
from scripts import m23s_control as ctl, m23s_discovery as discovery, m23s_formats as formats


def folder(root, value):
    path = Path(value)
    home = Path.home()
    ctl.check(path.is_absolute() and path == path.resolve() and path.is_dir())
    ctl.check(path not in (home, home / "Documents", home / "Downloads", home / "Desktop", home / "Library"))
    ctl.check(root != path and path not in root.parents and root not in path.parents and len(path.parts) >= 3)
    ctl.check(discovery.stamp(path))
    return path


def preview(root, cfg, cmd):
    path = folder(root, cmd["folder"])
    return discovery.preview(path, cfg)


def schedule(old, new):
    from desktop import jobs
    jobs.update(old, new)


def edit(root, cfg, cmd):
    op = cmd["op"]
    if op in ("add", "project"):
        path = folder(root, cmd["folder"])
        if op == "project":
            discovery.register(cfg, cmd)
            return
        ctl.check(cmd["kind"] in ctl.FORMATS)
        ctl.check(all(e.get("folder") != str(path) and str(path) not in e.get("folders", {})
                      for e in cfg["sources"].values()))
        cfg["sources"][str(cfg["next"])] = dict(folder=str(path), kind=cmd["kind"],
                                               identity=discovery.stamp(path), since=time.time_ns())
        cfg["next"] += 1
        return
    if op == "github":
        ctl.check(cmd.get("allow") is True)
    ctl.edit(cfg, cmd)
    if op == "github" and cmd.get("token"):
        token = cmd["token"]
        ctl.check(isinstance(token, str) and token.isascii() and token.isprintable() and len(token) <= 512)
        key = (root / "private/review.key").read_bytes()
        name = f'repo:{cmd["repo"]}'
        box = service.encrypt(key, {name: json.dumps(token)})[name]
        cfg["sources"][str(cfg["next"] - 1)]["credential"] = box


def configure(root, cfg, history, cmd):
    updated = copy.deepcopy(cfg)
    edit(root, updated, cmd)
    op = cmd["op"]
    if op == "resume":
        for entry in updated["sources"].values():
            if "folder" in entry:
                entry["since"] = time.time_ns()
    if op == "limit":
        db = root / "private/observations.sqlite3"
        used = db.stat().st_size if db.exists() else 0
        ctl.check(updated["limit"] >= used)
        if history.get("level") == "full":
            ctl.check(updated["limit"] > cfg["limit"])
        history["level"] = ctl.level(used, updated["limit"])
    if op == "remove":
        history.pop(cmd["id"], None)
    ctl.save(root / "sources.json", updated)
    try:
        schedule(cfg, updated)
    except (OSError, ValueError, RuntimeError):
        ctl.save(root / "sources.json", cfg)
        schedule(updated, cfg)
        raise
    ctl.save(root / "schedule.json", history)
    return updated


def read_file(path, before, limit):
    ctl.check(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit)
    ctl.check(path.resolve() == path and not path.is_symlink())
    ctl.check(not getattr(before, "st_flags", 0) & 0x40000000)
    ctl.check(not getattr(before, "st_file_attributes", 0) & 0x441400)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        ctl.check(os.path.samestat(before, os.fstat(stream.fileno())) and path.resolve() == path)
        data = stream.read(limit + 1)
        ctl.check(len(data) == before.st_size and before.st_mtime_ns == os.fstat(stream.fileno()).st_mtime_ns)
        return data


def save_file(store, entry, source, file, info, data):
    auto = entry["kind"] == "auto"
    if auto:
        hints = entry.get("hints", [])
        report = formats.decode(file.name, data, hints[0] if len(hints) == 1 else "")
        uid = report.uid or hashlib.sha256(data).hexdigest()
        pieces, reports = report.pieces, [report]
    else:
        reports = []
        uid = hashlib.sha256(data).hexdigest()
        if entry["kind"] == "allure":
            uid, pieces = service.off.allure(data)
        elif entry["kind"] == "playwright":
            pieces = [service.off.browser(data)]
        else:
            pieces = list(service.off.junit(data))
    handle = ["local", source, uid]
    if not store.known([handle])[0]:
        store.record(source, "local", uid, None, 0, 0, int(info.st_mtime // 86400), handle, pieces, reports)
        return 1
    return 0


def ingest(store, entry, source, cursor):
    root = Path(entry["folder"])
    token = discovery.stamp(root)
    if not token or token != entry.get("identity", token):
        return {"missing": 1}
    auto = entry["kind"] == "auto"
    if auto and not discovery.authorized(entry):
        return {"missing": 1}
    result = dict(read=0, invalid=0)
    for folder_name in entry["folders"] if auto else [root]:
        path = Path(folder_name)
        for file in path.iterdir():
            if not (discovery.candidate(file.name) if auto else file.match(service.off.PATTERNS[entry["kind"]])):
                continue
            try:
                info = file.lstat()
                if info.st_mtime_ns <= cursor:
                    continue
                data = read_file(file, info, formats.LIMIT if auto else service.off.LIMIT)
                result["read"] += save_file(store, entry, source, file, info, data)
            except (OSError, ValueError, TypeError, KeyError, AttributeError, service.off.ParseError,
                    service.off.zipfile.BadZipFile, RecursionError, OverflowError):
                result["invalid"] += 1
    return result


def collect(root, cfg, slot, history):
    if not cfg["enabled"]:
        return {"state": "off"}
    db = root / "private/observations.sqlite3"
    if history.get("level") == "full" or (db.exists() and db.stat().st_size >= cfg["limit"]):
        return {"full": True}
    if slot == "daily":
        from desktop import jobs
        return jobs.daily(root, cfg)
    entry = cfg["sources"].get(slot)
    if not entry or "folder" not in entry:
        return {"missing": 1}
    cursor = max(entry["since"], history.get(slot, {}).get("since", 0))
    with service.vault(root, cfg) as store:
        return ingest(store, entry, entry.get("scope", int(slot)), cursor)


def scheduled(root, args):
    from desktop import jobs
    if args == ["watch"]:
        return jobs.watch(root)
    if args == ["import"]:
        sys.addaudithook(service.offline)
        request = json.loads(sys.stdin.buffer.readline(16384))
        cfg, _ = service.settings(root)
        with service.vault(root, cfg) as store:
            print(json.dumps(service.off.respond(store, request)))
        return 0
    ctl.check(len(args) == 2 and args[0] == "run")
    slot = args[1]
    if slot != "daily":
        ctl.check(slot.isdecimal())
        sys.addaudithook(service.offline)
        import threading
        threading.Event().wait(3)
    with service.locked(root, wait=True):
        cfg, history = service.settings(root)
        now = time.time_ns()
        try:
            info = collect(root, cfg, slot, history)
        except service.off.Capacity:
            info = {"full": True}
        except (ValueError, OSError, RuntimeError):
            info = {"failed": 1}
        issue = any(info.get(k) for k in ("invalid", "failed", "missing", "state", "full"))
        since = history.get(slot, {}).get("since", 0) if issue else now
        history[slot] = dict(info, at=now // 1_000_000_000, since=since)
        db = root / "private/observations.sqlite3"
        used = db.stat().st_size if db.exists() else 0
        level = "full" if info.get("full") else ctl.level(used, cfg["limit"])
        previous = history.get("level")
        history["level"] = level
        ctl.save(root / "schedule.json", history)
        if sys.platform == "darwin":
            ctl.alert(level, previous)
        return int(issue)
