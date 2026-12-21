# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Constrain recovery to an unambiguous, verified pre-publication failure."""
from pathlib import Path

import pytest
import yaml

from scripts import release_recovery as recovery

ROOT = Path(__file__).resolve().parents[2]
REPO = "example/hub"
SHA = "a" * 40


@pytest.fixture
def run():
    return dict(id=12, event="push", head_repository={"full_name": REPO}, head_sha=SHA,
                path=".github/workflows/release.yml", head_branch="v5.13.1",
                run_attempt=1, status="completed", conclusion="failure")


@pytest.fixture
def jobs():
    return [
        dict(id=42, name=recovery.RECEIPT, conclusion="success"),
        dict(id=43, name="Publish to GitHub Packages", conclusion="success"),
        dict(id=44, name="Publish to NPM Registry (OIDC Provenance)", conclusion="failure", steps=[
            dict(name="Checkout repository", conclusion="failure"),
            dict(name="Publish the tested tarball via npm trusted publishing", conclusion="skipped"),
        ]),
    ]


@pytest.mark.parametrize("change", [
    {"head_branch": "main"}, {"head_branch": "v1.2.3/x"}, {"event": "pull_request"},
    {"run_attempt": 2}, {"status": "in_progress"}, {"conclusion": "success"},
    {"head_repository": None}, {"head_repository": {"full_name": "fork/hub"}},
    {"path": ".github/workflows/build.yml"}, {"head_sha": "b" * 40}, {"id": 13},
])
def test_untrusted_run(run, change):
    assert not recovery.trusted(run | change, REPO, 12, SHA)


@pytest.mark.parametrize("state", ["success", "failure", "cancelled", None])
def test_publication_must_be_skipped(jobs, state):
    jobs[-1]["steps"][-1]["conclusion"] = state
    assert recovery.candidate(jobs) is None


def test_missing_or_multiple_failures(jobs):
    assert recovery.candidate([]) is None
    assert recovery.candidate(jobs[1:]) is None
    assert recovery.candidate(jobs + [jobs[-1]]) is None
    jobs[0]["conclusion"] = "skipped"
    assert recovery.candidate(jobs) is None
    jobs[0]["conclusion"] = "success"
    jobs[-1]["steps"].pop()
    assert recovery.candidate(jobs) is None


def test_boundaries_match_workflow_definitions(jobs):
    def load(name):
        return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf8"))

    release = load("release.yml")
    workflow = load("ci_auto_heal.yml")
    assert "ci_auto_heal.yml" in release["jobs"]["request-recovery"]["steps"][0]["run"]
    assert workflow["jobs"]["recover-release"]["if"] == "needs.resolve.outputs.release == 'true'"
    assert workflow["jobs"]["recover-release"]["concurrency"] == {
        "group": "release-recovery-${{ needs.resolve.outputs.run_id }}", "cancel-in-progress": False
    }
    assert workflow["jobs"]["recover-release"]["permissions"] == {"contents": "read", "actions": "write"}
    assert workflow["jobs"]["recover-release"]["steps"][0]["with"]["ref"] == "${{ github.sha }}"
    definitions = {job["name"]: job for job in release["jobs"].values()}
    docker = load("docker.yml")["jobs"]["build-and-push"]
    definitions[definitions.pop("Build & Push Docker Image (GHCR)")["name"] + " / " + docker["name"]] = docker
    assert len(recovery.CHANNELS) == 7
    for channel, publish in recovery.CHANNELS.items():
        names = [step.get("name") for step in definitions[channel]["steps"]]
        assert names.index("Checkout repository" if "Homebrew" not in channel
                           else "Download Verified Homebrew Formula Artifact") < names.index(publish)
        jobs[-1]["name"] = channel
        jobs[-1]["steps"][0]["name"] = "Set up job"
        jobs[-1]["steps"][-1]["name"] = publish
        assert recovery.candidate(jobs) == 44
        jobs[-1]["steps"][0]["name"] = "Build and push Docker image"
        assert recovery.candidate(jobs) is None


def test_only_failed_job_is_retried_once(monkeypatch, run, jobs):
    monkeypatch.setenv("RUN_ID", "12")
    monkeypatch.setenv("HEAD_SHA", SHA)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    requests = []
    data = {"actions/runs/12": run, "commits/refs/tags/v5.13.1": {"sha": SHA},
            "actions/runs/12/attempts/1/jobs?per_page=100": {"total_count": len(jobs), "jobs": jobs}}

    def api(path, *, post=False):
        if post:
            requests.append(path)
            return {}
        return data[path]

    monkeypatch.setattr(recovery, "api", api)
    recovery.main()
    assert requests == ["actions/jobs/44/rerun"]
    data["commits/refs/tags/v5.13.1"]["sha"] = "b" * 40
    recovery.main()
    data["commits/refs/tags/v5.13.1"]["sha"] = SHA
    data["actions/runs/12"] = run | {"run_attempt": 2}
    recovery.main()
    assert len(requests) == 1
