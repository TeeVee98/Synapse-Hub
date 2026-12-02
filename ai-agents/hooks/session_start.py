#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Emit a host-specific release notice using the canonical installation."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

# Registration binds this script to the installation; project imports are unnecessary.
INSTALL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(INSTALL))
from tools.lint import update_sentinel


def session_notice(workspace: Path | None) -> str:
    status = update_sentinel.read_status(str(INSTALL))
    update_sentinel.schedule_refresh(str(INSTALL))
    if status.state != "available":
        return ""
    target = status.observed_version or "upstream main"
    if status.git_relation == "behind":
        target = "upstream main"
    message = f"Synapse-Hub {target} is available (installed {status.local_version}). Run agent-qa update."
    if os.environ.get("SYNAPSE_AUTO_UPDATE") != "1" or status.stale:
        return message
    try:
        subprocess.Popen([sys.executable, "-I", str(INSTALL / "tools/lint/update_sentinel.py"), "--update"],
                         cwd=workspace or INSTALL, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True, start_new_session=os.name != "nt")
    except OSError as exc:
        print(f"Could not start Synapse-Hub update worker: {exc}", file=sys.stderr)
    return message


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", choices=("claude", "antigravity"), default="antigravity")
    args = parser.parse_args()
    workspace = None
    try:
        event = json.load(sys.stdin)
        cwd = event.get("cwd") if isinstance(event, dict) else None
        if isinstance(cwd, str) and os.path.isabs(cwd) and os.path.isdir(cwd):
            workspace = Path(cwd)
    except (ValueError, OSError):
        workspace = None
    try:
        message = session_notice(workspace)
    except (ValueError, OSError) as exc:
        print(f"Could not read Synapse-Hub release status: {exc}", file=sys.stderr)
        message = ""
    if args.host == "claude":
        payload = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": message}} if message else {}
    else:
        step = {"systemMessage": {"systemMessage": message, "metadata": {"user_markdown": message}}}
        payload = {"injectSteps": [step] if message else []}
    print(json.dumps(payload))


if __name__ == "__main__":
    main()
