# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Authenticated pull protocol and capability fencing."""
from dataclasses import asdict, replace
from importlib.util import find_spec
import json
import secrets

import pytest

from tools.orchestration.qa_shards import Work, plan_shards

KEY = secrets.token_bytes(32)
REV = "1" * 40
TREE = "2" * 64
SETTINGS = dict(project="demo", revision=REV, source_digest=TREE, key=KEY)
PROFILE = ("linux", "pytest", "default")


@pytest.fixture
def api():
    assert find_spec("tools.orchestration.qa_workers"), "Missing fenced pull worker"
    from tools.orchestration import qa_workers
    return qa_workers


def coordinator(api, count=1, **options):
    files = [Work(f"test_{i}.py", TREE, 1, 0) for i in range(count)]
    plan = plan_shards(files, run_id="trial", expires_at="2030-01-01T00:00:00Z",
                       budget=count, **SETTINGS)
    return api.Coordinator(plan, now=100, ttl=10, **SETTINGS, **options)


def pull(c, name="alice", now=100, **changes):
    return c.pull(name, now=now, **{**SETTINGS, "profile": PROFILE, **changes})


def test_positive_authenticated_heartbeat_and_idempotent_delivery(api):
    c = coordinator(api)
    job = pull(c)
    assert job.unit_id == "test_0.py" and job.generation == 1
    assert pull(c) == job
    with pytest.raises(AttributeError):
        job.worker = "mallory"
    renewed = c.heartbeat(job, key=KEY, now=109)
    assert renewed.deadline != job.deadline and renewed.generation == 1
    with pytest.raises(ValueError, match="fenced"):
        c.complete(job, b"old", key=KEY, now=109)
    assert c.complete(renewed, b"first", key=KEY, now=118)
    assert not c.complete(renewed, b"first", key=KEY, now=118)
    with pytest.raises(ValueError, match="conflict"):
        c.complete(renewed, b"second", key=KEY, now=118)
    assert pull(c, "bob", 120) is None


def test_retry_lost_after_execution_late_completion_and_exhaustion(api):
    c = coordinator(api, retries=1)
    old = pull(c)
    assert pull(c, "bob", 109) is None
    replacement = pull(c, "bob", 110)
    assert replacement.worker == "bob" and replacement.generation == 2
    with pytest.raises(ValueError, match="fenced"):
        c.complete(old, b"late", key=KEY, now=111)
    with pytest.raises(ValueError, match="fenced"):
        c.heartbeat(replacement, key=KEY, now=120)
    assert pull(c, "next", 120) is None


def test_boundary_zero_retry_capacity_and_cancellation(api):
    c = coordinator(api, 2, retries=0)
    one, two = pull(c), pull(c, "bob")
    assert one.unit_id != two.unit_id
    assert pull(c, "charlie") is None
    assert pull(c, "charlie", 110) is None
    with pytest.raises(ValueError):
        c.cancel(key=b"")
    c.cancel(key=KEY)
    with pytest.raises(ValueError, match="cancel"):
        pull(c)
    with pytest.raises(ValueError, match="cancel"):
        c.complete(one, b"answer", key=KEY, now=104)
    for bad in (-1, True):
        with pytest.raises(ValueError):
            coordinator(api, retries=bad)


def test_negative_reject_credentials_checkout_path_runner_and_payload(api):
    c = coordinator(api)
    for invalid in (dict(key=secrets.token_bytes(32)), dict(project="other"),
                    dict(revision="0" * 40), dict(source_digest="c" * 64), dict(name="../escape"),
                    dict(name=None), dict(profile=("linux", "bash", "default"))):
        with pytest.raises(ValueError):
            pull(c, **invalid)
    assert pull(c, profile=("windows", "pytest", "default")) is None
    job = pull(c)
    with pytest.raises(TypeError):
        api.Lease(**asdict(job), command="unexpected")
    for forged in (replace(job, worker="bob"), replace(job, unit_id="../test.py"),
                   replace(job, generation=2), replace(job, deadline="2040-01-01T00:00:00Z")):
        with pytest.raises(ValueError):
            c.complete(forged, b"bytes", key=KEY, now=101)
    with pytest.raises(ValueError):
        c.complete(job, b"", key=KEY, now=101)
    with pytest.raises(ValueError):
        c.complete(job, b"payload", key=b"", now=101)


def test_resilience_signed_restart_without_resetting_fences(api):
    c = coordinator(api)
    job = pull(c)
    body = json.loads(json.dumps(c.snapshot()))
    restored = api.Coordinator.restore(body, now=101, **SETTINGS)
    assert pull(restored, now=101) == job
    body["state"]["retries"] = 100
    with pytest.raises(ValueError, match="signature"):
        api.Coordinator.restore(body, now=101, **SETTINGS)
    with pytest.raises(ValueError, match="expired"):
        pull(c, now=1893456000)


def test_worker_isolates_files_and_rejects_dirty_checkout(api, tmp_path, monkeypatch):
    path = tmp_path / "test_ok.py"
    path.write_text("def test_ok(): assert 2 + 2 == 4\n", encoding="utf8")
    from tools.orchestration.qa_execution import digest
    plan = plan_shards([Work(path.name, digest(path), 1, 1)], run_id="real",
                       expires_at="2030-01-01T00:00:00Z", budget=1, **SETTINGS)
    c = api.Coordinator(plan, now=100, **SETTINGS)
    job = pull(c)
    seen = []

    def invoke(argv, cwd, env, timeout):
        assert argv[1:4] == ["-m", "pytest", "-q"]
        assert argv[-2:] == ["--", str(path)] and "SYNAPSE_QA_KEY" not in env
        assert env["SYNAPSE_QA_WORKER"] == "alice" and cwd == tmp_path
        folder = api.Path(env["SYNAPSE_QA_DATA"])
        assert folder.is_dir() and folder.parent != tmp_path
        seen.append(folder)
        (folder / "result.xml").write_text(
            '<testsuite><testcase classname="test_ok" name="test_ok"/></testsuite>', encoding="utf8")
        return 0

    monkeypatch.setattr(api, "invoke", invoke)
    monkeypatch.setattr(api, "checkout", lambda root: (REV, TREE))
    monkeypatch.setenv("SYNAPSE_QA_KEY", "must-stay-local")
    rows = api.run_lease(tmp_path, plan, job, now=101, project="demo", key=KEY, timeout=5)
    assert rows[0]["status"] == "passed" and rows[0]["path"] == path.name
    assert len(seen) == 1 and not seen[0].exists()
    for forged in (replace(job, worker="other"), replace(job, generation=2)):
        with pytest.raises(ValueError):
            api.run_lease(tmp_path, plan, forged, now=101, project="demo", key=KEY, timeout=5)
    path.write_text("changed", encoding="utf8")
    with pytest.raises(ValueError, match="source"):
        api.run_lease(tmp_path, plan, job, now=101, project="demo", key=KEY, timeout=5)
    assert len(seen) == 1
