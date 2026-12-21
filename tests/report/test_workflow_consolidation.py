# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Routing and monitoring contracts for the consolidated GitHub Actions workflows."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

from tools.hub import hub_publisher as hp
from tools.hub.package_release import MANDATORY_ARCHIVE_ENTRIES

DIRECTORY = Path(__file__).resolve().parents[2] / ".github/workflows"
TARGET = hp.ReleaseMonitorTargetDTO("owner", "repo", "1.0.0")
TAG = "v1.0.0"
PUSH = {"head_branch": TAG, "event": "push", "status": "completed", "conclusion": "success"}


def workflow(name):
    return yaml.load((DIRECTORY / f"{name}.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def test_positive_release_owner_and_archive():
    paths = [p for p in DIRECTORY.iterdir() if p.suffix in {".yml", ".yaml"}]
    assert len(paths) == 16
    assert ".github/workflows/release.yml" in MANDATORY_ARCHIVE_ENTRIES
    release = workflow("release")
    assert release["on"]["push"] == {"tags": ["v*"]}
    assert workflow("release_recovery")["on"]["workflow_run"]["workflows"] == [release["name"]]
    assert workflow("ci_auto_heal")["on"]["workflow_run"]["workflows"] == [workflow("ci_quality_gates")["name"]]
    inputs = release["on"]["workflow_dispatch"]["inputs"]
    assert inputs["mode"]["options"] == ["release", "npm", "pypi", "vscode", "release-pr"]
    assert inputs["publish"]["default"] == "false"


def test_negative_manual_success_cannot_mask_a_failed_tag():
    manual = dict(PUSH, event="workflow_dispatch")
    failed = dict(PUSH, conclusion="failure")
    runs = {"release.yml": [manual, dict(PUSH, head_branch="v2"), failed]}
    assert hp.resolve_release_workflow_run(runs, TAG, TARGET) == failed
    assert hp.resolve_release_workflow_run({"release.yml": [manual]}, TAG, TARGET) is None


@pytest.mark.parametrize("runs", [[], [dict(PUSH, status="queued")], [dict(PUSH, head_branch="other")]])
def test_boundary_absent_or_pending_tag_has_no_terminal_result(runs):
    with patch.object(hp, "_fetch_workflow_runs", return_value=runs) as fetch:
        assert hp._poll_release_workflow_status(TARGET, TAG, "") is None
        fetch.assert_called_once_with("owner", "repo", "release.yml", "")


def test_cli_monitor_queries_only_push_runs_and_handles_invalid_entries():
    response = MagicMock()
    payload = {"workflow_runs": [None, dict(PUSH, event="workflow_dispatch", conclusion="failure"), PUSH]}
    response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
    with patch.object(hp.urllib.request, "urlopen", return_value=response) as request:
        assert hp._poll_release_workflow_status(TARGET, TAG, "test") == "success"
        request.assert_called_once()
        assert "event=push" in request.call_args.args[0].full_url


@pytest.mark.parametrize(("name", "routes"), [
    ("nightly_evolution", [("nightly-evolution", "evolution", "0 0 * * *"), ("nightly-mutation", "mutation", "0 2 * * *")]),
    ("weekly_qa_radar", [("scan-and-verify", "radar", "0 2 * * 1"), ("skill-canary-audit", "canary", "0 4 1 * *")]),
])
def test_resilience_independent_schedules_and_manual_tasks(name, routes):
    data = workflow(name)
    assert data["permissions"] == {"contents": "read"}
    assert data["on"]["schedule"] == [{"cron": cron} for _, _, cron in routes]
    assert data["on"]["workflow_dispatch"]["inputs"]["task"]["options"] == [task for _, task, _ in routes]
    for job, task, cron in routes:
        guard = data["jobs"][job]["if"]
        assert f"github.event.schedule == '{cron}'" in guard
        assert f"inputs.task == '{task}'" in guard
        assert guard.count("github.event.schedule") == guard.count("inputs.task") == 1
