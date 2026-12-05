#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Emit host-specific SessionStart workspace snapshot, 24KB rule-cap notice, and release notice."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

# Registration binds this script to the installation; project imports are unnecessary.
INSTALL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(INSTALL))
from tools.context.output_budget import truncate_utf8_bytes
from tools.core import session_snapshot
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
        subprocess.Popen(
            [sys.executable, "-I", str(INSTALL / "tools/lint/update_sentinel.py"), "--update"],
            cwd=workspace or INSTALL,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=os.name != "nt",
        )
    except OSError as exc:
        print(f"Could not start Synapse-Hub update worker: {exc}", file=sys.stderr)
    return message


def _compose_session_message(workspace: Path | None, update_message: str) -> str:
    snapshot_text = ""
    if workspace is not None and os.environ.get("SYNAPSE_SESSION_SNAPSHOT", "1").strip().lower() not in ("0", "off", "false"):
        try:
            snap = session_snapshot.build_workspace_snapshot(
                str(workspace),
                max_bytes=session_snapshot.MAX_SNAPSHOT_BYTES,
            )
            if snap is not None and snap.snapshot_text:
                snapshot_text = snap.snapshot_text
        except (OSError, ValueError) as exc:
            print(f"Could not build workspace snapshot: {exc}", file=sys.stderr)

    parts = [p for p in (snapshot_text, update_message) if p]
    if not parts:
        return ""
    combined = "\n".join(parts)
    if len(combined.encode("utf-8")) <= session_snapshot.MAX_SNAPSHOT_BYTES:
        return combined
    if update_message and snapshot_text:
        notice_bytes = len(update_message.encode("utf-8")) + 1
        snap_budget = session_snapshot.MAX_SNAPSHOT_BYTES - notice_bytes
        if snap_budget >= 64:
            return f"{truncate_utf8_bytes(snapshot_text, snap_budget)}\n{update_message}"
    return truncate_utf8_bytes(combined, session_snapshot.MAX_SNAPSHOT_BYTES)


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
        update_message = session_notice(workspace)
    except (ValueError, OSError) as exc:
        print(f"Could not read Synapse-Hub release status: {exc}", file=sys.stderr)
        update_message = ""
    message = _compose_session_message(workspace, update_message)
    if args.host == "claude":
        payload = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": message}} if message else {}
    else:
        step = {"systemMessage": {"systemMessage": message, "metadata": {"user_markdown": message}}}
        payload = {"injectSteps": [step] if message else []}
    print(json.dumps(payload))


if __name__ == "__main__":
    main()
