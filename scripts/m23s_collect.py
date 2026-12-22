# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""macOS read-only Actions relay. Report parsing runs in a network-denied process."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlencode

ROOT = Path.home() / ".local/share/m23s-collector"
LIMIT = 48 * 1024 * 1024
HANDLED = (ValueError, TypeError, KeyError, OSError, RuntimeError, subprocess.TimeoutExpired)
execute = subprocess.run


def eligible(source, repo, x):
    if source not in (1, 2) or not isinstance(x, dict) or x.get("expired") is not False:
        return False
    run = x.get("workflow_run")
    if not isinstance(run, dict) or run.get("repository_id") != repo or run.get("head_repository_id") != repo:
        return False
    if not all(type(n) is int and n > 0 for n in (repo, run.get("id"), x.get("id"), x.get("size_in_bytes"))):
        return False
    if x["size_in_bytes"] > LIMIT or not re.fullmatch(r"sha256:[a-f0-9]{64}", str(x.get("digest"))):
        return False
    if not re.fullmatch(r"[a-f0-9]{40}", str(run.get("head_sha"))):
        return False
    pattern = r"mac-timings-[12]-[1-9][0-9]*" if source == 1 else "playwright-report"
    return bool(re.fullmatch(pattern, str(x.get("name"))))


def github(route):
    if not re.fullmatch(r"repositories/[0-9]+/actions/artifacts(?:/[0-9]+/zip|\?per_page=100&page=[0-9]+&name=[a-z0-9-]+)", route):
        raise ValueError("not a report route")
    result = execute(["/opt/homebrew/bin/gh", "api", "--hostname", "github.com", "--method", "GET", route],
                     capture_output=True, timeout=100)
    if result.returncode or len(result.stdout) > LIMIT:
        raise RuntimeError("report unavailable")
    return result.stdout


def isolated(request, data=b""):
    env = {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"}
    worker = Path(__file__).with_name("m23s_offline.py")
    result = execute(["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
                      sys.executable, "-IB", str(worker)], input=json.dumps(request).encode() + b"\n" + data,
                     capture_output=True, timeout=180, env=env)
    if result.returncode:
        raise RuntimeError("offline processing failed")
    return json.loads(result.stdout)


def listing(source, repo):
    if source not in (1, 2) or type(repo) is not int or repo <= 0:
        raise ValueError("invalid source")
    names = ["playwright-report"] if source == 2 else [
        f"mac-timings-{shard}-{attempt}" for shard in (1, 2) for attempt in (1, 2)]
    items = {}
    for name in names:
        for page in range(1, 51):
            query = urlencode({"per_page": 100, "page": page, "name": name})
            batch = json.loads(github(f"repositories/{repo}/actions/artifacts?{query}"))
            for obj in batch["artifacts"]:
                if eligible(source, repo, obj):
                    items[obj["id"]] = obj
            if page * 100 >= batch["total_count"]:
                break
        else:
            raise RuntimeError("incomplete pagination")
    return sorted(items.values(), key=lambda x: x["created_at"])


def deliver(source, repo, obj, handle, fetch, process):
    raw = fetch(f"repositories/{repo}/actions/artifacts/{obj['id']}/zip")
    if len(raw) != obj["size_in_bytes"] or "sha256:" + hashlib.sha256(raw).hexdigest() != obj["digest"]:
        raise ValueError("archive integrity failure")
    run = obj["workflow_run"]
    shard, execution = (map(int, obj["name"].split("-")[-2:]) if source == 1 else (0, 0))
    created = datetime.fromisoformat(obj["created_at"].replace("Z", "+00:00"))
    request = {"archive": [source, run["id"], run["head_sha"], execution, shard, handle],
               "day": int(created.timestamp() // 86400)}
    if process(request, raw).get("stored") is not True:
        raise RuntimeError("missing acknowledgement")


def transfer(source, repo, items, fetch, process):
    stats = {"failed": 0, "known": 0, "added": 0}
    items = [x for x in items if eligible(source, repo, x)]
    if not items:
        return stats
    handles = [[source, x["id"], x["digest"]] for x in items]
    seen = process({"handles": handles})
    for obj, handle, exists in zip(items, handles, seen, strict=True):
        if exists:
            stats["known"] += 1
            continue
        try:
            deliver(source, repo, obj, handle, fetch, process)
            stats["added"] += 1
        except HANDLED:
            stats["failed"] += 1
    return stats


def cycle(config):
    stats = {"failed": 0, "known": 0, "added": 0, "ready": False, "sources": {}}
    for key, repo in config["repositories"].items():
        try:
            src = int(key)
            counts = transfer(src, repo, listing(src, repo), github, isolated)
            stats["sources"][key] = counts
            for field in counts:
                stats[field] += counts[field]
        except HANDLED:
            stats["failed"] += 1
            stats["sources"][key] = {"failed": 1}
    try:
        stats.update(isolated({"roots": config["roots"]}))
    except HANDLED:
        stats["failed"] += 1
        stats["local_error"] = True
    stats["finished_utc"] = datetime.now(timezone.utc).isoformat()
    temp = ROOT / "status.new"
    temp.write_text(json.dumps(stats, indent=2) + "\n", encoding="ascii")
    temp.replace(ROOT / "status.json")
    return stats


def main():
    import fcntl

    os.umask(0o077)
    with (ROOT / "cycle.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = cycle(json.loads((ROOT / "settings.json").read_bytes()))
        return int(bool(result["failed"] or result.get("invalid") or result.get("missing_roots")))


if __name__ == "__main__":
    raise SystemExit(main())
