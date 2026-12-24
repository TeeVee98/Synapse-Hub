# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Private request handler shared by the Tauri shell and the scheduled importer."""
import json
import os
from pathlib import Path
import sys

from desktop.storage import decrypt, encrypt, locked, offline, private, settings, vault
from scripts import m23s_control as control, m23s_offline as off, m23s_review as review


__all__ = ["dashboard", "decrypt", "encrypt", "home", "locked", "main", "offline", "private",
           "queue", "request", "settings", "vault"]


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
    if isinstance(cmd, dict) and isinstance(cmd.get("op"), str) and cmd["op"].startswith("qc_"):
        from desktop import qc_api
        return qc_api.handle(root, cmd)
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


def main():
    os.umask(0o077)
    if sys.argv[1:] == ["--workspace"]:
        from desktop import workspace
        return workspace.main()
    if sys.argv[1:] == ["--project-worker"]:
        from desktop import qc_project
        try:
            raw = sys.stdin.buffer.read(65537)
            if len(raw) > 65536:
                raise ValueError("Payload exceeds limit")
            response = qc_project.project_worker(json.loads(raw))
        except (ValueError, OSError, TypeError, KeyError):
            response = {"ok": False, "error": "invalid"}
        print(json.dumps(response))
        return 0
    root = home()
    if len(sys.argv) > 1:
        from desktop import collector
        return collector.scheduled(root, sys.argv[1:])
    sys.addaudithook(offline)
    try:
        result = request(root, json.loads(sys.stdin.buffer.read(65537)))
        print(json.dumps(result))
        return 0
    except Exception as exc:
        from desktop import qc_store
        if isinstance(exc, BlockingIOError):
            return 3
        if isinstance(exc, (review.Conflict, qc_store.ConflictError)):
            return 4
        if isinstance(exc, (off.Capacity, qc_store.CapacityError)):
            return 5
        raise


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        # No traceback or untrusted report text crosses the desktop boundary.
        raise SystemExit(2) from None
