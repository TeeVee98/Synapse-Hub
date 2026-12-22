# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Explicit teamwork shadow manifests must preserve the serial evidence contract."""
import json
from pathlib import Path
import secrets

import pytest

from tools.orchestration import qa_workers, qa_platform, workflow_cli as cli


@pytest.fixture
def team(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SYNAPSE_QA_KEY", secrets.token_hex(32))
    monkeypatch.setattr(qa_workers, "checkout", lambda root: ("a" * 40, "b" * 64))
    paths = ["test_a.py", "test_b.py"]
    for path in paths:
        Path(path).write_text("def test_sum(): assert 1 + 2 == 3\n", encoding="utf8")

    def invoke(argv, cwd, env, timeout):
        report = Path(argv[4].split("=", 1)[1])
        report.write_text('<testsuite><testcase classname="suite" name="test_sum"/></testsuite>', encoding="utf8")
        return 0

    monkeypatch.setattr(qa_workers, "invoke", invoke)

    def request(action, **changes):
        data = dict(kind="qa-shadow-v1", project="shop", run_id="team", action=action)
        if action == "plan":
            data["tests"] = paths
        Path("team.json").write_text(json.dumps({**data, **changes}), encoding="utf8")
        return cli.run_teamwork_workflow(repo_root=str(tmp_path), manifest_path="team.json")

    return request


def worker(slot):
    return qa_platform.main(["worker", "--slot", str(slot), "--distributed", "team",
                             "--project", "shop", "--json"])


def test_positive_teamwork_loss_duplicate_and_stale_checkout(team, monkeypatch):
    created = team("plan")
    assert created.get("dispatch_status") == "SHADOW_PLANNED"
    assert created["passed"] and not created["worker_completion_verified"]
    assert not created["integration_ready"]
    assert not Path(".synapse/actor_broker.db").exists()
    assert worker(1) == 0
    partial = team("merge")
    assert not partial["passed"] and not partial["team_evidence"]["complete"]
    assert partial["team_evidence"]["distinct_workers"] == 1
    assert worker(2) == 0
    complete = team("merge")
    assert complete["passed"] and complete["worker_completion_verified"]
    assert complete["team_evidence"] == {
        "manifest_id": created["shadow"]["manifest_id"], "build_sha": "a" * 40,
        "distinct_workers": 2, "complete": True}
    assert complete["shadow"]["verdict"] == "passed" and not complete["integration_ready"]
    assert team("merge") == complete
    monkeypatch.setattr(qa_workers, "checkout", lambda root: ("a" * 40, "c" * 64))
    assert "stale_base" in team("merge")["error"]


def test_negative_late_delivery_and_old_failure(team, monkeypatch):
    import time
    start = time.time()
    assert team("plan").get("dispatch_status") == "SHADOW_PLANNED"

    def failing(argv, cwd, env, timeout):
        Path(argv[4].split("=", 1)[1]).write_text(
            '<testsuite><testcase name="failed_case"><failure/></testcase></testsuite>', encoding="utf8")
        return 1

    monkeypatch.setattr(qa_workers, "invoke", failing)
    assert worker(1) == 0 and worker(2) == 0
    failed = team("merge")
    assert not failed["passed"] and failed["shadow"]["verdict"] == "failed"
    assert failed["team_evidence"]["complete"]
    monkeypatch.setattr(time, "time", lambda: start + 4000)
    assert "expired" in team("merge")["error"]


@pytest.mark.parametrize("invalid", [dict(tests=[]), dict(tests=None), dict(tests=[None]),
                                     dict(tests=["test_a.py", "test_a.py"]), dict(tests="test_a.py"),
                                     dict(tests=["../test.py"]), dict(command="forbidden"),
                                     dict(run_id="../bad"), dict(project=""), dict(project=None)])
def test_boundary_reject_invalid_without_side_effects(team, invalid):
    result = team("plan", **invalid)
    assert not result["passed"] and "error" in result
    assert not Path(".synapse/actor_broker.db").exists()
    assert not Path(".synapse/runtime/distributed").exists()


def test_solo_cli_has_no_agent_or_remote_execution(tmp_path, monkeypatch):
    from unittest.mock import Mock
    from tests.helpers.cli_harness import run_cli_inprocess
    from tools.orchestration import autogen_qa_broker, qa_routes

    forbidden = Mock(side_effect=AssertionError("Unexpected dispatch"))
    monkeypatch.setattr(autogen_qa_broker, "ActorQaBroker", forbidden)
    monkeypatch.setattr(qa_routes, "start_shadow", forbidden)
    monkeypatch.setattr(qa_routes, "resume_shadow", forbidden)
    monkeypatch.setattr(cli, "run_teamwork_workflow", forbidden)
    script = Path(__file__).resolve().parents[2] / "tools/core/cli.py"
    result = run_cli_inprocess([script, "solo", "--task-context", "Check local pytest workflows", "--json"],
                               cwd=tmp_path, text=True)
    assert result.returncode == 0 and json.loads(result.stdout)["rag"]["executed_count"] == 0
    forbidden.assert_not_called()
    assert not (tmp_path / ".synapse/runtime/distributed").exists()


def test_cli_explicit_only_and_isolated_worktree(team, tmp_path):
    Path("invalid.md").write_bytes(bytes([255]))
    invalid = cli.run_teamwork_workflow(str(tmp_path), plan_path="invalid.md")
    assert not invalid["passed"] and "unreadable" in invalid["error"]
    assert not team("invalid")["passed"]
    assert not team("merge", tests=["test_a.py"])["passed"]
    assert not team("plan", tests=["missing.py"])["passed"]
    for options in (dict(worktree_branch="new"), dict(task="scaffold"), dict(check_health=True),
                    dict(target_files=["a.py"]), dict(shard_count=0)):
        result = cli.run_teamwork_workflow(repo_root=str(tmp_path), manifest_path="team.json", **options)
        assert not result["passed"] and "shadow" in result["error"].lower()
    assert not Path(".synapse/actor_broker.db").exists()
    assert team("plan")["passed"]
    assert cli.teamwork_main(["--manifest", "team.json", "--json"]) == 1


def test_team_evidence_compares_separate_ci_proof_without_promoting_it(team):
    assert hasattr(cli, "TeamEvidence") and hasattr(cli, "HostProof")
    assert team("plan")["passed"]
    assert worker(1) == 0 and worker(2) == 0
    result = team("merge")
    evidence = cli.TeamEvidence(**result["team_evidence"])
    assert evidence.matches(cli.HostProof(evidence.manifest_id, 2, True))
    assert not evidence.matches(cli.HostProof(evidence.manifest_id, 1, True))
    assert not evidence.matches(cli.HostProof("different", 2, True))
    assert not evidence.matches(cli.HostProof(evidence.manifest_id, 2, False))
    with pytest.raises(AttributeError):
        evidence.complete = False
    assert not result["integration_ready"]
