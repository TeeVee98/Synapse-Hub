# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Exercise dispatch routing with GitHub responses, without triggering live retries."""

from unittest.mock import Mock

import pytest

REPO = "example/hub"
SHA = "a" * 40
CI = dict(id=12, path=".github/workflows/ci_quality_gates.yml", status="completed", conclusion="failure",
          event="push", run_attempt=1, head_repository={"full_name": REPO}, head_branch="main",
          head_sha=SHA, actor={"login": "dev"}, display_title="Build")
RELEASE = dict(CI, head_branch="v6.0.1", path=".github/workflows/release.yml")


def resolve(run, attempt="1", run_id="12"):
    from scripts import recovery_request as request

    return request.resolve(REPO, run_id, attempt, lambda path: run)


@pytest.mark.parametrize("run,attempt,routes", [
    (CI, "1", {"heal", "inspect"}),
    (dict(CI, head_branch="develop"), "1", {"heal"}),
    (dict(CI, event="pull_request", head_branch="feature/docs"), "1", {"heal"}),
    (dict(CI, run_attempt=2), "2", {"heal"}),
    (CI, "", {"heal"}),
    (RELEASE, "1", {"release"}),
    (dict(CI, actor={"login": "github-actions[bot]"}), "1", {"inspect"}),
])
def test_positive_routes(run, attempt, routes):
    result = resolve(run, attempt)
    assert result == dict(run_id="12", attempt=attempt or "1", head_sha=SHA,
                          head_branch=run["head_branch"], **dict.fromkeys(routes, "true"))


@pytest.mark.parametrize("run", [
    dict(CI, status="completed", conclusion="success"), dict(CI, conclusion="cancelled"),
    dict(CI, head_repository=None), dict(CI, head_repository={"full_name": "fork/hub"}),
    dict(CI, path=".github/workflows/ci_auto_heal.yml"), dict(CI, id=13),
    dict(CI, run_attempt=2), dict(CI, head_sha="a" * 39), dict(CI, head_sha=SHA+"\n"),
    dict(CI, head_branch="a" * 129), dict(CI, head_branch="a/../x"), dict(CI, head_branch="x.lock"),
    dict(CI, head_branch="x/"), dict(CI, head_branch="x\nrelease=true"), dict(CI, head_branch=""),
    dict(CI, head_branch="auto-heal/123"), dict(CI, head_branch="copilot/repair"),
    dict(CI, display_title="NPM benchmark only"), dict(CI, event="pull_request", actor={"login": "Copilot"}),
    dict(RELEASE, event="workflow_dispatch"), dict(RELEASE, head_branch="main"),
])
def test_negative_rejects_unrelated_or_unsafe_runs(run):
    with pytest.raises(ValueError):
        resolve(run)


@pytest.mark.parametrize("run,attempt", [(RELEASE, ""), (dict(RELEASE, run_attempt=2), "2"),
                                         (dict(CI, run_attempt=0), "")])
def test_negative_manual_and_retry_boundaries(run, attempt):
    with pytest.raises(ValueError):
        resolve(run, attempt)


@pytest.mark.parametrize("run_id,attempt", [("", "1"), ("0", "1"), ("2" * 21, "1"), ("12/../", "1"),
                                             ("12", "0"), ("12", "1/2"), ("12", "-1")])
def test_boundary_bad_inputs_never_reach_api(run_id, attempt):
    from scripts import recovery_request as request

    fetch = Mock()
    with pytest.raises(ValueError):
        request.resolve(REPO, run_id, attempt, fetch)
    fetch.assert_not_called()


def test_cli_resilience_waits_for_the_exact_attempt(monkeypatch, tmp_path):
    from scripts import recovery_request as request

    output = tmp_path / "outputs"
    for name, value in dict(GITHUB_REPOSITORY=REPO, RUN_ID="12", SOURCE_ATTEMPT="1",
                            GITHUB_OUTPUT=str(output)).items():
        monkeypatch.setenv(name, value)
    pending = dict(CI, status="in_progress", conclusion=None)
    fetch = Mock(side_effect=[pending, CI])
    monkeypatch.setattr(request, "fetch_run", fetch)
    monkeypatch.setattr(request, "wait", Mock())
    request.main()
    assert [c.args for c in fetch.call_args_list] == [("actions/runs/12/attempts/1",)] * 2
    assert dict(line.split("=", 1) for line in output.read_text().splitlines()) == resolve(CI)
    stuck = Mock(return_value=pending)
    with pytest.raises(TimeoutError):
        request.resolve(REPO, "12", "1", stuck)
    assert 1 < stuck.call_count <= 60
    manual = Mock(return_value=CI)
    assert request.resolve(REPO, "12", "", manual)["attempt"] == "1"
    manual.assert_called_once_with("actions/runs/12")
