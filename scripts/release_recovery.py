# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Retry one failed setup job after verified tag publication, at most once."""

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

RECEIPT = ("Verify Release Once (11 Gates + Sharded Fast/Slow + >=80% Coverage)"
           " / Enforce >=80% Merged Coverage & Emit Release Receipt")
CHANNELS = {
    "Publish to GitHub Packages": "Publish to GitHub Packages Registry",
    "Publish to NPM Registry (OIDC Provenance)": "Publish the tested tarball via npm trusted publishing",
    "Publish synapse-hub to PyPI via PEP 740 OIDC": "Publish distribution to PyPI via Trusted Publisher",
    "Publish to VS Code Marketplace (OIDC)": "Publish to Visual Studio Marketplace (OIDC)",
    "Build & Push Docker Image (GHCR) / Build & Push Docker Image to GHCR": "Build and push Docker image",
    "Create GitHub Release (SBOM + Archives + Binaries)": "Create GitHub Release",
    "Publish Homebrew Tap Formula (teevee98/homebrew-tap)": "Update Formula/synapse-hub.rb and Push Tap",
}
SETUP = {
    "Set up job", "Checkout repository", "Set up Node.js", "Set up Node.js for GitHub Packages",
    "Set up Node.js for NPM Registry", "Set up Python 3.12 (for Smoke-Test Runtime & Ruff)",
    "Set up Python 3.12", "Set up Docker Buildx", "Set up Python for Release Artifact Generation",
    "Download Cross-Platform Binary Artifacts", "Download Verified Homebrew Formula Artifact",
    "Checkout TeeVee98/homebrew-tap",
}


def trusted(run: dict[str, Any], repo: str, run_id: int, sha: str) -> bool:
    return (
        run.get("id") == run_id and run.get("head_sha") == sha
        and (run.get("head_repository") or {}).get("full_name") == repo
        and run.get("path") == ".github/workflows/release.yml" and run.get("event") == "push"
        and run.get("run_attempt") == 1 and run.get("status") == "completed"
        and run.get("conclusion") == "failure"
        and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", run.get("head_branch") or "") is not None
    )


def candidate(jobs: list[dict[str, Any]]) -> int | None:
    if not any(j.get("name") == RECEIPT and j.get("conclusion") == "success" for j in jobs):
        return None
    failed = [j for j in jobs if j.get("conclusion") not in ("success", "skipped")]
    if len(failed) != 1 or failed[0].get("conclusion") != "failure":
        return None
    job = failed[0]
    publish = CHANNELS.get(job.get("name", ""))
    job_id = job.get("id")
    if not publish or type(job_id) is not int or job_id <= 0:
        return None
    steps = job.get("steps") or []
    faults = [i for i, step in enumerate(steps) if step.get("conclusion") not in ("success", "skipped")]
    if len(faults) != 1:
        return None
    index = faults[0]
    if steps[index].get("name") not in SETUP or steps[index].get("conclusion") != "failure":
        return None
    publication = [i for i, step in enumerate(steps) if step.get("name") == publish]
    if len(publication) != 1 or publication[0] <= index or steps[publication[0]].get("conclusion") != "skipped":
        return None
    return job_id


def api(path: str, *, post: bool = False) -> dict[str, Any]:
    endpoint = f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"
    method = ["--method", "POST"] if post else []
    raw = subprocess.check_output(["gh", "api", *method, endpoint], timeout=30)
    return json.loads(raw or b"{}")


def main() -> None:
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))["workflow_run"]
    repo = os.environ["GITHUB_REPOSITORY"]
    run_id, sha = event["id"], event["head_sha"]
    if type(run_id) is not int or not trusted(event, repo, run_id, sha):
        return
    path = f"actions/runs/{run_id}"
    page = api(f"{path}/attempts/1/jobs?per_page=100")
    jobs = page["jobs"]
    job_id = candidate(jobs) if len(jobs) == page["total_count"] else None
    if not job_id:
        print("No single verified setup failure. Review the original release run.")
        return
    tag = event["head_branch"]
    if api(f"commits/refs/tags/{tag}")["sha"] != sha:
        print("Tag moved. Automatic recovery refused.")
        return
    current = api(path)
    if not trusted(current, repo, run_id, sha) or current["head_branch"] != tag:
        print("Run changed. Automatic recovery refused.")
        return
    api(f"actions/jobs/{job_id}/rerun", post=True)
    print(f"Requested recovery of job {job_id} in release run {run_id}.")


if __name__ == "__main__":
    main()
