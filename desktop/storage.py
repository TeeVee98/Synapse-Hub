# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Local encrypted context, locking and private storage."""
import base64
from contextlib import contextmanager
import json
import os
import secrets

from Crypto.Cipher import AES
from scripts import m23s_control as control, m23s_offline as off


def encrypt(key, values):
    result = {}
    for name, text in values.items():
        nonce = secrets.token_bytes(12)
        cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
        cipher.update(name.encode())
        data, tag = cipher.encrypt_and_digest(text.encode())
        result[name] = base64.b64encode(nonce + data + tag).decode()
    return result


def decrypt(key, name, encoded):
    try:
        data = base64.b64decode(encoded, validate=True)
        cipher = AES.new(key, AES.MODE_GCM, nonce=data[:12])
        cipher.update(name.encode())
        return json.loads(cipher.decrypt_and_verify(data[12:-16], data[-16:]))
    except (ValueError, TypeError):
        return None


def private(path):
    control.check(path.resolve() == path and not path.is_symlink())
    if path.exists():
        info = path.stat()
        control.check(path.is_dir() or (path.is_file() and info.st_nlink == 1))
        if os.name == "posix":
            control.check(info.st_uid == os.getuid() and not info.st_mode & 0o077)


@contextmanager
def locked(root, wait=False):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    private(root)
    path = root / "cycle.lock"
    private(path)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_RDWR, 0o600), "r+b") as stream:
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise BlockingIOError from exc
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def settings(root):
    path = root / "sources.json"
    folder = root / "private"
    key = folder / "review.key"
    history = root / "schedule.json"
    db = folder / "observations.sqlite3"
    for entry in (path, history, folder, key, folder / "key", db):
        private(entry)
    folder.mkdir(mode=0o700, exist_ok=True)
    if not key.exists():
        control.check(not db.exists())
        with os.fdopen(os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as output:
            output.write(secrets.token_bytes(32))
    control.check(key.stat().st_size == 32)
    if not path.exists():
        control.check(not db.exists())
        control.save(path, control.migrate({"roots": {}, "repositories": {}}))
    return json.loads(path.read_bytes()), json.loads(history.read_bytes()) if history.exists() else {}


def vault(root, cfg, read=False):
    db = root / "private/observations.sqlite3"
    limit = max(cfg["limit"], db.stat().st_size) if read and db.exists() else cfg["limit"]
    store = off.Store(root / "private", limit)
    store.sealer = lambda values: encrypt((root / "private/review.key").read_bytes(), values)
    return store


def offline(event, args):
    if event.startswith("socket.") and event not in ("socket.__new__", "socket.gethostname"):
        raise PermissionError("Network disabled")
