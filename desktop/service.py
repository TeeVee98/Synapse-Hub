# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Private request handler shared by the Tauri shell and the scheduled importer."""
import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import sys

from Crypto.Cipher import AES
from scripts import m23s_control as control, m23s_offline as off, m23s_review as review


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


def queue(root, cfg, db, query):
    page = review.handle(db, query)
    review.attach_boxes(db, page, cfg["sources"])
    key = (root / "private/review.key").read_bytes()
    for row in page["rows"]:
        if "box" in row:
            row["detail"] = decrypt(key, row["id"], row.pop("box"))
    page["used"] = (root / "private/observations.sqlite3").stat().st_size
    return page


def dashboard(root, cfg, history, source):
    control.check(type(source) is int and source >= 0)
    with vault(root, cfg, read=True) as store:
        result = off.respond(store, {"view": source})
        page = queue(root, cfg, store.db, dict(op="list", filter="pending", source=0, page=0))
    entries = []
    for slot, item in cfg["sources"].items():
        event = history.get("daily" if item.get("repo") else slot, {})
        name = item.get("folder") or str(item["repo"]) + " / " + ", ".join(item["artifacts"])
        entries.append(dict(id=slot, name=name, scope=item.get("scope", int(slot)), kind=item["kind"],
                            ci=bool(item.get("repo")), at=event.get("at", 0),
                            issue=any(event.get(k) for k in ("failed", "missing", "invalid"))))
    level = "full" if history.get("level") == "full" else control.level(page["used"], cfg["limit"])
    return dict(result, queue=page, entries=entries, used=page["used"], limit=cfg["limit"], level=level,
                enabled=cfg["enabled"], projects=control.project_names(cfg["sources"]))


def request(root, cmd):
    control.check(isinstance(cmd, dict) and cmd.get("op") in (
        "view", "list", "set", "preview", "pause", "resume", "limit", "add", "project", "remove", "github"))
    op = cmd["op"]
    with locked(root):
        cfg, history = settings(root)
        if op in ("list", "set"):
            review.validate(cmd)
            with vault(root, cfg, read=op == "list") as store:
                return queue(root, cfg, store.db, cmd)
        if op != "view":
            from desktop import collector
            if op == "preview":
                return collector.preview(root, cfg, cmd)
            cfg = collector.configure(root, cfg, history, cmd)
        return dashboard(root, cfg, history, cmd.get("source", 0))


def home():
    if os.name == "nt":
        return Path(os.environ["LOCALAPPDATA"]) / "SynapseQA"
    return Path.home() / ".local/share/m23s-collector"


def offline(event, args):
    if event.startswith("socket.") and event not in ("socket.__new__", "socket.gethostname"):
        raise PermissionError("Network disabled")


def main():
    os.umask(0o077)
    root = home()
    if len(sys.argv) > 1:
        from desktop import collector
        return collector.scheduled(root, sys.argv[1:])
    sys.addaudithook(offline)
    try:
        result = request(root, json.loads(sys.stdin.buffer.read(65537)))
        print(json.dumps(result))
        return 0
    except (BlockingIOError, review.Conflict, off.Capacity) as exc:
        return 3 if isinstance(exc, BlockingIOError) else 4 if isinstance(exc, review.Conflict) else 5


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        # No traceback or untrusted report text crosses the desktop boundary.
        raise SystemExit(2) from None
