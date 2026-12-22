# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Private macOS scheduler. No listener, polling service, or dependency on a checkout."""
from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import plistlib
import sys
import tempfile
import time

if __package__:
    from scripts import m23s_collect as relay, m23s_discovery as discovery
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import m23s_collect as relay
    import m23s_discovery as discovery

ROOT = relay.ROOT
MIB = 1024 * 1024
DB = ROOT / "private/observations.sqlite3"
AGENTS = Path.home() / "Library/LaunchAgents"
PREFIX = "local.synapse.qa."
SETTINGS = ROOT / "sources.json"
STATE = ROOT / "schedule.json"
BASE = ["/opt/homebrew/bin/python3", "-IB", str(ROOT / "m23s_control.py")]
FORMATS = ("allure", "junit", "playwright")


def check(valid):
    if not valid:
        raise ValueError("invalid source or setting")


def level(used, limit):
    if used >= limit:
        return "full"
    return "warning" if used * 5 >= limit * 4 else "ok"


def folder_entry(folder, kind):
    path = Path(folder)
    home = Path.home()
    check(kind in FORMATS and path.is_absolute() and path.is_dir())
    check(path == path.resolve() and len(path.parts) >= 4)
    check(path not in {home, home / "Documents", home / "Desktop", home / "Downloads", home / "Library"})
    check(path != ROOT and ROOT not in path.parents and path not in ROOT.parents)
    check(discovery.stamp(path) is not None)
    return {"folder": str(path), "kind": kind, "since": time.time_ns()}


def ci_entry(repo, artifact, kind):
    entry = {"repo": repo, "kind": kind, "artifacts": [artifact]}
    check(type(repo) is int and repo > 0 and kind in ("junit", "playwright", "auto"))
    check(relay.names_for(10, repo, entry))
    return entry


def edit(cfg, request):
    op = request["op"]
    entries = cfg["sources"]
    if op == "project":
        folder_entry(request["folder"], "junit")
        discovery.register(cfg, request)
    elif op in ("pause", "resume"):
        cfg["enabled"] = op == "resume"
    elif op == "limit":
        n = request["mib"]
        check(type(n) is int and 64 <= n <= 4096)
        cfg["limit"] = n * MIB
    elif op == "remove":
        key = request["id"]
        check(key in entries)
        del entries[key]
    else:
        check(op in ("add", "github"))
        add_source(cfg, request)


def add_source(cfg, request):
    entries = cfg["sources"]
    if request["op"] == "add":
        entry = folder_entry(request["folder"], request["kind"])
        check(all(e.get("folder") != entry["folder"] and entry["folder"] not in e.get("folders", {})
                  for e in entries.values()))
    else:
        if request["kind"] == "auto":
            check(request.get("allow") is True)
        entry = ci_entry(request["repo"], request["artifact"], request["kind"])
        check(all(e.get("repo") != entry["repo"] or request["artifact"] not in e["artifacts"]
                  for e in entries.values()))
    entries[str(cfg["next"])] = entry
    cfg["next"] += 1


def migrate(old):
    """Separate the previous roots and repositories while keeping their dedupe namespaces."""
    result = {"enabled": True, "limit": 256 * MIB, "next": 10, "sources": {}}
    entries = result["sources"]
    for key, repo in old["repositories"].items():
        kind = {"1": "mac", "2": "playwright"}[key]
        entries[key] = {"repo": repo, "kind": kind, "artifacts": relay.names_for(int(key), repo, None)}
    locations = {"1": [("reports", "mac")], "2": [("playwright-report", "playwright")],
                 "3": [("allure-results", "allure"), ("playwright-report", "playwright")],
                 "4": [("reports/allure-results", "allure")]}
    for key, root in old["roots"].items():
        for suffix, kind in locations[key]:
            slot = key
            if slot in entries:
                slot = str(result["next"])
                result["next"] += 1
            entries[slot] = {"folder": str(Path(root) / suffix), "kind": kind,
                             "scope": int(key), "since": time.time_ns()}
    return result


def job(key):
    return {"Label": PREFIX + key, "ProgramArguments": BASE + ["run", key], "WorkingDirectory": str(ROOT),
            "Umask": 0o077, "ProcessType": "Background", "LowPriorityIO": True, "Nice": 10,
            "StandardOutPath": "/dev/null", "StandardErrorPath": "/dev/null"}


def jobs(cfg):
    planned = {}
    if not cfg["enabled"]:
        return planned
    for key, entry in cfg["sources"].items():
        check(key.isdecimal())
        if entry.get("repo"):
            planned["daily"] = dict(job("daily"), StartCalendarInterval={"Hour": 10, "Minute": 0})
            continue
        folder = Path(entry["folder"])
        spec = job(key)
        spec["WatchPaths"] = [str(folder)]
        if entry["kind"] == "auto":
            spec["WatchPaths"] = discovery.watches(entry)
        elif entry["kind"] == "playwright":
            spec["WatchPaths"].append(str(folder / "index.html"))
        elif entry["kind"] in ("mac", "junit") and folder.is_dir() and folder.resolve() == folder:
            spec["WatchPaths"].extend(str(f) for f in sorted(folder.glob("*.xml"))[:64] if not f.is_symlink())
        spec["ThrottleInterval"] = 15
        spec["ProgramArguments"] = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
                                    *spec["ProgramArguments"]]
        planned[key] = spec
    return planned


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, path)


def save(path, data):
    atomic(path, json.dumps(data, sort_keys=True).encode())


def launch(*args, required=True):
    p = relay.execute(["/bin/launchctl", *args], capture_output=True, timeout=30)
    if required and p.returncode:
        raise RuntimeError("launch service failed")
    return p.returncode == 0


def apply(old, new, planner=None):
    domain = f"gui/{os.getuid()}"
    build = planner or jobs
    previous, desired = build(old), build(new)
    for key in previous.keys() | desired.keys():
        label = PREFIX + key
        dest = AGENTS / (label + ".plist")
        check(not dest.is_symlink())
        active = launch("print", domain + "/" + label, required=False)
        content = plistlib.dumps(desired[key]) if key in desired else None
        if active and content and dest.is_file() and dest.read_bytes() == content:
            continue
        if active:
            launch("bootout", domain + "/" + label)
        if content:
            atomic(dest, content)
            launch("bootstrap", domain, str(dest))
        elif dest.exists():
            check(plistlib.loads(dest.read_bytes())["Label"] == label)
            dest.unlink()


def run(cfg, key, used):
    if not cfg["enabled"]:
        return {"state": "off"}
    if used >= cfg["limit"]:
        return {"state": "full"}
    if key == "daily":
        return relay.daily(cfg)
    entry = cfg["sources"].get(key)
    if not entry or "folder" not in entry:
        return {"state": "removed"}
    if entry["kind"] == "auto":
        if not discovery.authorized(entry):
            return {"missing": 1}
        return relay.isolated({"limit": cfg["limit"], "approved": entry, "source": int(key)})
    return relay.isolated({"limit": cfg["limit"], "changed": [
        entry.get("scope", int(key)), entry["folder"], entry["kind"], entry["since"]]})


def size():
    return DB.stat().st_size if DB.is_file() else 0


def alert(state, previous):
    if state == "ok" or state == previous:
        return
    msg = "Storage is at least 80% full." if state == "warning" else "Storage full. Collection paused."
    relay.execute(["/usr/bin/osascript", "-e", f'display notification "{msg}" with title "Synapse QA"'],
                  timeout=10, capture_output=True)


def event(cfg, key, history):
    if history.get("level") == "full":
        return 0
    now = time.time_ns()
    seen = history.get(key, {})
    entry = cfg["sources"].get(key)
    if entry:
        entry["since"] = max(entry["since"], seen.get("since", 0))
    before = history.get("level")
    try:
        result = run(cfg, key, size())
    except relay.HANDLED:
        result = {"failed": 1}
    state = "full" if result.get("full") else level(size(), cfg["limit"])
    bad = any(result.get(k) for k in ("invalid", "missing", "failed", "full", "state"))
    if entry:
        result["since"] = entry["since"] if bad else now
    history[key] = dict(result, at=now // 10**9)
    history["level"] = state
    save(STATE, history)
    alert(state, before)
    return int(bool(result.get("failed") or result.get("invalid")))


def configure(cfg, request, history):
    import copy

    updated = copy.deepcopy(cfg)
    edit(updated, request)
    if request["op"] == "limit":
        check(updated["limit"] >= size())
        if history.get("level") == "full":
            check(updated["limit"] > cfg["limit"])
    if request["op"] == "resume":
        for entry in updated["sources"].values():
            if "folder" in entry:
                entry["since"] = time.time_ns()
    save(SETTINGS, updated)
    try:
        apply(cfg, updated)
    except (OSError, ValueError, RuntimeError, relay.subprocess.TimeoutExpired):
        save(SETTINGS, cfg)
        apply(updated, cfg)
        raise
    if request["op"] == "remove":
        history.pop(request["id"], None)
    if request["op"] == "limit":
        state = level(size(), updated["limit"])
        alert(state, history.get("level"))
        history["level"] = state
    save(STATE, history)
    return updated


def project_names(entries):
    """Derive display names from active local grants, without touching the projects."""
    names = {}
    suffixes = sorted(discovery.FOLDERS, key=len, reverse=True)
    for slot, item in entries.items():
        folder = item.get("folder")
        if not folder:
            continue
        path = Path(folder)
        if not any(child != folder for child in item.get("folders", {})):
            for suffix in suffixes:
                if path.match(suffix):
                    path = path.parents[len(Path(suffix).parts) - 1]
                    break
        name = path.name
        if name.strip() and name.isprintable() and path != Path.home():
            scope = str(item.get("scope", slot))
            names.setdefault(scope, set()).add(name)
    unique = {scope: next(iter(values)) for scope, values in names.items() if len(values) == 1}
    counts = Counter(unique.values())
    return {scope: name if counts[name] == 1 else f"{name} #{scope}" for scope, name in unique.items()}


def view(cfg, history, key):
    used = size()
    selected = cfg["sources"].get(key, {})
    scope = selected.get("scope", int(key))
    data = relay.isolated({"view": scope, "limit": max(used, cfg["limit"])})
    status = level(used, cfg["limit"])
    if history.get("level") == "full":
        status = "full"
    entries = []
    for slot, item in cfg["sources"].items():
        event_info = history.get("daily" if item.get("repo") else slot, {})
        title = str(item["repo"]) + " / " + ", ".join(item["artifacts"]) if item.get("repo") else item["folder"]
        entries.append({"id": slot, "scope": item.get("scope", int(slot)), "name": title,
                        "kind": item["kind"], "at": event_info.get("at", 0),
                        "issue": bool(event_info.get("failed") or event_info.get("missing") or event_info.get("invalid"))})
    return dict(data, enabled=cfg["enabled"], used=used, limit=cfg["limit"], level=status,
                entries=entries, projects=project_names(cfg["sources"]))


def lock_cycle(lock, read, wait):
    """Keep the lock until the calling context closes the file."""
    if os.name == "nt":
        import msvcrt
        lock.seek(0)
        mode = (msvcrt.LK_RLCK if wait else msvcrt.LK_NBRLCK) if read else (
            msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK)
        try:
            msvcrt.locking(lock.fileno(), mode, 1)
        except OSError as exc:
            raise BlockingIOError from exc
    else:
        import fcntl
        flags = fcntl.LOCK_SH if read else fcntl.LOCK_EX
        fcntl.flock(lock, flags if wait else flags | fcntl.LOCK_NB)


def main():
    os.umask(0o077)
    check(discovery.stamp(ROOT) is not None)
    action, *args = sys.argv[1:]
    if action == "run" and args[0] != "daily":
        # Coalesce bursts of new files before inspecting completed reports.
        import select
        select.select([], [], [], 3)
    with (ROOT / "cycle.lock").open("a+b") as lock:
        read = action in ("view", "preview")
        lock_cycle(lock, read, action == "run")
        cfg = json.loads(SETTINGS.read_bytes())
        history = json.loads(STATE.read_bytes()) if STATE.exists() else {}
        if action == "preview":
            folder = json.load(sys.stdin)["folder"]
            folder_entry(folder, "junit")
            print(json.dumps(discovery.preview(Path(folder), cfg)))
            return 0
        if action == "run":
            return event(cfg, args[0], history)
        if action == "edit":
            cfg = configure(cfg, json.load(sys.stdin), history)
        else:
            check(read)
        print(json.dumps(view(cfg, history, args[0] if args else "0")))
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BlockingIOError:
        raise SystemExit(3) from None
    except relay.HANDLED:
        raise SystemExit(2) from None
