# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""User-scoped schedules and an allowlisted GET-only artifact relay."""
import datetime
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
from urllib.parse import urlsplit

import certifi

from desktop import storage
from scripts import m23s_collect as relay, m23s_control as ctl


NETWORK_ERRORS = relay.HANDLED + (http.client.HTTPException,)


def executable():
    return str(Path(sys.executable).resolve())


def approved_download(url):
    target = urlsplit(url)
    host = target.hostname or ""
    return (target.scheme == "https" and target.username is None and target.port in (None, 443)
            and host.endswith((".blob.core.windows.net", ".actions.githubusercontent.com", ".githubusercontent.com")))


def read_api(route, token):
    host, path = "api.github.com", "/" + route
    headers = {"User-Agent": "Synapse-QA-Desktop", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    for _ in range(3):
        connection = http.client.HTTPSConnection(host, timeout=60, context=ssl.create_default_context(cafile=certifi.where()))
        try:
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            if response.status == 200:
                data = response.read(relay.LIMIT + 1)
                ctl.check(len(data) <= relay.LIMIT)
                return data
            ctl.check(response.status in (301, 302, 303, 307, 308))
            url = response.getheader("Location")
            ctl.check(url and approved_download(url))
            target = urlsplit(url)
            host, path = target.hostname, target.path + ("?" + target.query if target.query else "")
            headers = {"User-Agent": "Synapse-QA-Desktop"}
        finally:
            connection.close()
    raise ValueError("Redirect limit")


def fetcher(repo, token):
    def fetch(route):
        ctl.check(re.fullmatch(
            rf"repositories/{repo}/actions/artifacts/(?:[0-9]+/zip)|"
            rf"repositories/{repo}/actions/artifacts\?per_page=100&page=[0-9]+&name=[A-Za-z0-9._-]+", route))
        return read_api(route, token)
    return fetch


def should_start(cfg):
    return cfg["enabled"] and bool(cfg["sources"])


def mac_plan(cfg):
    plan = ctl.jobs(cfg)
    for job in plan.values():
        args = job["ProgramArguments"]
        prefix = args[:3] if args[0] == "/usr/bin/sandbox-exec" else []
        job["ProgramArguments"] = [*prefix, executable(), *args[-2:]]
    return plan


def child(args, **kwargs):
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    return subprocess.Popen([executable(), *args], creationflags=flags, stderr=subprocess.DEVNULL, **kwargs)


def update(old, new):
    if sys.platform == "darwin":
        if should_start(new):
            ctl.AGENTS.mkdir(mode=0o700, parents=True, exist_ok=True)
            ctl.check(not ctl.AGENTS.is_symlink() and ctl.AGENTS.resolve() == ctl.AGENTS.absolute())
        ctl.apply(old, new, planner=mac_plan)
        return
    enabled = should_start(new)
    if os.name == "nt":
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as reg:
            if enabled:
                winreg.SetValueEx(reg, "Synapse QA Desktop", 0, winreg.REG_SZ, f'"{executable()}" watch')
            else:
                names = [winreg.EnumValue(reg, i)[0] for i in range(winreg.QueryInfoKey(reg)[1])]
                if "Synapse QA Desktop" in names:
                    winreg.DeleteValue(reg, "Synapse QA Desktop")
    else:
        directory = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart"
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        entry = directory / "local.synapse.qa.desktop.desktop"
        ctl.check(not entry.is_symlink())
        if enabled:
            ctl.check(not any(c in executable() for c in '"\n\\$' + chr(96) + '%'))
            text = f'[Desktop Entry]\nType=Application\nName=Synapse QA Desktop\nExec="{executable()}" watch\n'
            ctl.atomic(entry, text.encode())
        elif entry.exists():
            entry.unlink()
    if enabled and not should_start(old):
        child(["watch"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)


def daily(root, cfg):
    stats = dict(added=0, known=0, failed=0)
    if not should_start(cfg):
        return stats

    def process(request, data=b""):
        env = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
        args = [executable(), "import"]
        if sys.platform == "darwin":
            args = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)", *args]
        result = subprocess.run(args, input=json.dumps(request).encode() + b"\n" + data,
                                capture_output=True, timeout=180, env=env)
        if result.returncode:
            raise RuntimeError("Offline import failed")
        return json.loads(result.stdout)

    for slot, item in cfg["sources"].items():
        if not item.get("repo"):
            continue
        try:
            source, repo = int(slot), item["repo"]
            ctl.check(type(repo) is int and repo > 0)
            token = os.environ.get("GH_TOKEN", "")
            if item.get("credential"):
                key = (root / "private/review.key").read_bytes()
                token = storage.decrypt(key, f"repo:{repo}", item["credential"])
                ctl.check(token)
            fetch = fetcher(repo, token)
            if sys.platform == "darwin" and not token and Path("/opt/homebrew/bin/gh").is_file():
                fetch = relay.github
            items = relay.listing(source, repo, item, fetch=fetch)
            counts = relay.transfer(source, repo, items, fetch, process, item)
            for name, count in counts.items():
                stats[name] += count
        except NETWORK_ERRORS:
            stats["failed"] += 1
    return stats


def watch(root):
    from desktop.watch import observe
    try:
        with storage.locked(root / "watcher"):
            return observe(root, child, datetime.datetime.now)
    except BlockingIOError:
        return 0
