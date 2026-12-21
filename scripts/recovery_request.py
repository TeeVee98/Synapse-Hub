# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Resolve failure-only dispatches against GitHub before granting any recovery job."""

import json
import os
import re
import subprocess
from collections.abc import Callable
from time import sleep as wait
from typing import Any


def fetch_run(path: str) -> dict[str, Any]:
    endpoint = f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"
    return json.loads(subprocess.check_output(["gh", "api", endpoint], timeout=30))


def resolve(repo: str, run_id: str, attempt: str, fetch: Callable[[str], dict[str, Any]]) -> dict[str, str]:
    """Manual requests target failed CI only. Automatic requests pin the originating attempt."""
    if not re.fullmatch(r"[1-9][0-9]{0,19}", run_id) or (attempt and not re.fullmatch(r"[1-9][0-9]*", attempt)):
        raise ValueError("Invalid source run or attempt")
    path = f"actions/runs/{run_id}"
    if attempt:
        path += f"/attempts/{attempt}"

    # Dispatch is the last job in the source run. Wait for its final status and logs.
    for _ in range(40):
        run = fetch(path)
        if run.get("status") == "completed":
            break
        wait(3)
    else:
        raise TimeoutError("Source run did not complete within the recovery window")

    number = str(run.get("run_attempt"))
    branch = run.get("head_branch") or ""
    sha = run.get("head_sha") or ""
    if (run.get("id") != int(run_id) or run.get("conclusion") != "failure"
            or (run.get("head_repository") or {}).get("full_name") != repo
            or not re.fullmatch(r"[1-9][0-9]*", number) or (attempt and number != attempt)
            or not re.fullmatch(r"[0-9a-fA-F]{40}", sha)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}", branch)
            or ".." in branch or branch.endswith(("/", ".lock"))):
        raise ValueError("Untrusted failure or invalid target ref")

    routes = {}
    source = run.get("path")
    first_push = attempt == "1" and run.get("event") == "push"
    if source == ".github/workflows/ci_quality_gates.yml" and (not attempt or run.get("display_title") != "NPM benchmark only"):
        if first_push and branch == "main":
            routes["inspect"] = "true"
        actor = (run.get("actor") or {}).get("login")
        if not attempt or (not branch.lower().startswith(("auto-heal/", "copilot/"))
                           and actor and actor.lower() not in ("github-actions[bot]", "copilot")):
            routes["heal"] = "true"
    elif source == ".github/workflows/release.yml" and first_push and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", branch):
        routes["release"] = "true"
    if not routes:
        raise ValueError("Source is not eligible for recovery")
    return dict(run_id=run_id, attempt=number, head_sha=sha, head_branch=branch, **routes)


def main() -> None:
    outputs = resolve(os.environ["GITHUB_REPOSITORY"], os.environ["RUN_ID"],
                      os.environ.get("SOURCE_ATTEMPT", ""), fetch_run)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        for key, value in outputs.items():
            print(f"{key}={value}", file=stream)


if __name__ == "__main__":
    main()
