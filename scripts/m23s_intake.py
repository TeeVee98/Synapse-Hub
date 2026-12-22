# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Offline intake for explicitly approved report directories and verified artifacts."""
from __future__ import annotations

from collections import Counter
import hashlib
import os
from pathlib import Path, PurePosixPath
import stat
import zipfile
import zlib

if __package__:
    from scripts import m23s_discovery as discovery, m23s_formats as formats
else:
    import m23s_discovery as discovery
    import m23s_formats as formats


def validate(source, entry):
    if type(source) is not int or source <= 0:
        raise ValueError("invalid source")
    if type(entry.get("since")) is not int or entry["since"] < 0:
        raise ValueError("missing cursor")
    if entry.get("kind") != "auto" or not discovery.authorized(entry):
        raise ValueError("approval no longer matches")


def readable(info):
    return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= formats.LIMIT
            and not getattr(info, "st_flags", 0) & 0x40000000)


def stable_read(fd, name, before):
    descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    with os.fdopen(descriptor, "rb") as stream:
        opened = os.fstat(descriptor)
        if not readable(opened) or not os.path.samestat(before, opened):
            raise ValueError("file changed")
        raw = stream.read(formats.LIMIT + 1)
        after = os.fstat(descriptor)
        if len(raw) != opened.st_size or before.st_mtime_ns != after.st_mtime_ns:
            raise ValueError("report changed during import")
        return raw


def consume(store, source, fd, name, entry):
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    if info.st_mtime_ns <= entry["since"]:
        return "older"
    if not readable(info):
        return "excluded"
    raw = stable_read(fd, name, info)
    hints = entry["hints"]
    hint = hints[0] if len(hints) == 1 else ""
    item = formats.decode(name, raw, hint)
    uid = item.uid or hashlib.sha256(raw).hexdigest()
    handle = ["local", source, uid]
    if store.known([handle])[0]:
        return "known"
    store.record(source, "local", uid, None, 0, 0, int(info.st_mtime // 86400), handle, item.pieces, [item])
    return "read"


def ingest(store, source, entry):
    validate(source, entry)
    counts = Counter(read=0, invalid=0, excluded=0)
    for path, stamp in entry["folders"].items():
        fd = os.open(Path(path), os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if [info.st_dev, info.st_ino] != stamp:
                raise ValueError("directory changed")
            scan(store, source, entry, fd, counts)
        finally:
            os.close(fd)
    return dict(counts)


def scan(store, source, entry, fd, counts):
    with os.scandir(fd) as files:
        for file in files:
            if not discovery.candidate(file.name):
                continue
            try:
                counts[consume(store, source, fd, file.name, entry)] += 1
            except formats.NoAttempts as exc:
                counts["not_executed"] += exc.args[0]
            except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, zlib.error):
                counts["invalid"] += 1


def from_zip(z):
    items = []
    budget = 2 * formats.LIMIT
    for file in z.infolist():
        path = PurePosixPath(file.filename)
        if not discovery.candidate(path.name):
            continue
        budget -= file.file_size
        if budget < 0 or file.file_size > formats.LIMIT or path.is_absolute() or ".." in path.parts:
            raise ValueError("invalid report archive")
        items.append(formats.decode(path.name, z.read(file)))
    if not items:
        raise ValueError("no supported reports")
    return items


def recent(store, source):
    result = store.db.execute("""
        SELECT b.source, b.origin, b.day, r.framework, r.format, r.requests, r.failures, r.avg, r.p95
        FROM report_details r JOIN batches b ON r.batch=b.id
        WHERE (?=0 OR b.source=?) ORDER BY r.rowid DESC LIMIT 100
    """, (source, source))
    fields = [field[0] for field in result.description]
    return [dict(zip(fields, row)) for row in result]
