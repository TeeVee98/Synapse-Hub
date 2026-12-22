# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""One event-driven login agent for Windows and Linux; macOS uses launchd."""
from collections import defaultdict
from datetime import timedelta
import json
from pathlib import Path
import queue
import threading
import subprocess

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from scripts import m23s_discovery as discovery


def deadline(now):
    target = now.replace(hour=10, minute=0, second=0, microsecond=0)
    return target if target > now else target + timedelta(days=1)


def folders(cfg):
    paths = defaultdict(set)
    for slot, entry in cfg["sources"].items():
        if "folder" not in entry:
            continue
        for value in entry.get("folders", {entry["folder"]: None}):
            folder = Path(value)
            if discovery.stamp(folder):
                paths[folder].add(slot)
    return paths


def observe(root, child, clock):
    signals = queue.Queue(maxsize=1)
    changes = set()
    mutex = threading.Lock()

    def notify(slots):
        with mutex:
            changes.update(slots)
            if signals.empty():
                signals.put_nowait(True)

    class Handler(FileSystemEventHandler):
        def __init__(self, routes):
            self.routes = routes

        def on_any_event(self, event):
            if event.is_directory or event.event_type not in ("created", "modified", "moved"):
                return
            path = Path(event.dest_path or event.src_path)
            if path == root / "sources.json":
                notify({"reload"})
            elif discovery.candidate(path.name):
                notify(self.routes.get(path.parent, set()))

    while True:
        cfg = json.loads((root / "sources.json").read_bytes())
        if not cfg["enabled"] or not cfg["sources"]:
            return 0
        paths = folders(cfg)
        ci = any(entry.get("repo") for entry in cfg["sources"].values())
        observer = Observer()
        handler = Handler(paths)
        for path in [root, *paths]:
            observer.schedule(handler, str(path), recursive=False)
        observer.start()
        try:
            target = deadline(clock())
            while True:
                delay = max(0, (target - clock()).total_seconds()) if ci else None
                try:
                    signals.get(timeout=delay)
                except queue.Empty:
                    notify({"daily"})
                    target = deadline(clock())
                    continue
                with mutex:
                    pending = changes.copy()
                    changes.clear()
                if "reload" in pending:
                    break
                for slot in sorted(pending):
                    proc = child(["run", slot], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
                    proc.wait()
        finally:
            observer.stop()
            observer.join()
