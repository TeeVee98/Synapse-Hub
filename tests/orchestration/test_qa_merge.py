# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Shadow run integrity and serial evidence parity."""
from importlib.util import find_spec
import json
from pathlib import Path
import secrets

import pytest

from tools.orchestration import qa_execution, qa_platform, qa_workers
from tools.orchestration.qa_shards import Work, plan_shards

KEY = secrets.token_bytes(32)
REV = "b" * 40
TREE = "d" * 64
SCOPE = dict(project="demo", revision=REV, source_digest=TREE, key=KEY)
PROFILE = ("linux", "pytest", "default")


@pytest.fixture
def api():
    assert find_spec("tools.orchestration.qa_merge"), "Missing distributed run merge"
    from tools.orchestration import qa_merge
    return qa_merge


def setup_run():
    plan = plan_shards([Work("test_a.py", TREE, 3, 0), Work("test_b.py", TREE, 1, 1)],
                       run_id="trial", budget=2, expires_at="2030-01-01T00:00:00Z", **SCOPE)
    c = qa_workers.Coordinator(plan, now=1, ttl=10, **SCOPE)
    return c, [c.pull(w, now=1, profile=PROFILE, **SCOPE) for w in ("one", "two")]


def packet(api, c, job, outcomes=("passed",), **changes):
    attempts = [dict(case_id="a" * 24, param_token="param-a", attempt=i, outcome=state)
                for i, state in enumerate(outcomes, 1)]
    row = dict(path=job.unit_id, sha256=TREE, status="passed", exit_code=0, attempts=attempts)
    return api.delivery(c.plan, job, [{**row, **changes}], KEY)


def merge(api, c, *data, **changes):
    return api.merge(c, data, **{**SCOPE, "now": 2, **changes})


def test_positive_complete_idempotent_and_immutable(api):
    c, jobs = setup_run()
    a, b = [packet(api, c, j) for j in jobs]
    result = merge(api, c, b, a, b)
    assert (result.verdict, result.received, result.missing) == ("passed", 2, 0)
    assert result.manifest_id == c.plan.plan_id and result.workers == ("one", "two")
    assert result.attempts == (("test_a.py", "a" * 24, "param-a", 1, "passed"),
                               ("test_b.py", "a" * 24, "param-a", 1, "passed"))
    with pytest.raises(AttributeError):
        result.verdict = "failed"
    with pytest.raises(ValueError, match="conflict"):
        merge(api, c, a, a + b" ")


def test_negative_tamper_scope_and_fences(api):
    c, (one, two) = setup_run()
    a = packet(api, c, one)
    for bad in (a.replace(b"passed", b"failed"), b"null", b"{}", b""):
        with pytest.raises(ValueError):
            merge(api, c, bad)
    for delta in (dict(project="other"), dict(key=secrets.token_bytes(32)), dict(revision="0" * 40),
                  dict(source_digest="f" * 64), dict(now=11)):
        with pytest.raises(ValueError):
            merge(api, c, a, **delta)
    for invalid in (dict(path=two.unit_id), dict(sha256="bad"), dict(status="ok"),
                    dict(attempts=None), dict(attempts=[]), dict(attempts=[None]),
                    dict(attempts=[{"case_id": "id", "param_token": "", "outcome": "passed", "attempt": 2}])):
        with pytest.raises(ValueError):
            merge(api, c, packet(api, c, one, **invalid))
    new = c.pull("three", now=11, profile=PROFILE, **SCOPE)
    assert new.generation == 2
    with pytest.raises(ValueError, match="fenced"):
        merge(api, c, a, now=12)


def test_boundary_empty_missing_retry_failures_and_skips(api):
    c, (one, two) = setup_run()
    assert merge(api, c).missing == 2
    first = packet(api, c, one, ("failed", "passed"))
    partial = merge(api, c, first)
    assert (partial.verdict, partial.missing) == ("blocked", 1)
    assert partial.attempts[0][-1] == "failed"
    result = merge(api, c, first, packet(api, c, two))
    assert result.verdict == "failed" and len(result.attempts) == 3
    for change in (dict(outcomes=("skipped",)), dict(exit_code=3), dict(status="blocked")):
        c, (one, two) = setup_run()
        assert merge(api, c, packet(api, c, one), packet(api, c, two, **change)).verdict == "blocked"


def test_cli_shadow_serial_parity_and_denial(api, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(qa_workers, "checkout", lambda root: (REV, TREE))
    monkeypatch.setenv("SYNAPSE_QA_KEY", KEY.hex())
    for name in ("test_a.py", "test_b.py"):
        (tmp_path / name).write_text("def test_ok(): assert 1 + 1 == 2\n", encoding="utf8")

    def invoke(argv, cwd, env, timeout):
        xml = Path(argv[4].split("=", 1)[1])
        xml.write_text('<testsuite><testcase classname="c" name="test_f[red]"/>'
                       '<testcase classname="c" name="test_f[blue]"><skipped/></testcase></testsuite>',
                       encoding="utf8")
        return 0

    monkeypatch.setattr(qa_workers, "invoke", invoke)
    monkeypatch.setattr(qa_execution, "invoke", invoke)
    paths = ["test_a.py", "test_b.py"]
    assert qa_platform.main(["run", *paths, "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["producer"] == "local"
    common = ["--distributed", "trial", "--project", "demo", "--json"]

    def call(*args, code=0):
        assert qa_platform.main([*args, *common]) == code
        return json.loads(capsys.readouterr().out)

    created = call("run", *paths, "--workers", "2")
    assert created["shadow"] and created["slots"] == 2
    assert call("run", "--merge", code=2)["missing"] == 2
    for slot in (1, 2):
        assert call("worker", "--slot", str(slot))["worker"] == f"worker-{slot}"
    bundle = call("run", "--merge", code=2)
    assert bundle["verdict"] == "blocked" and bundle["missing"] == 0
    reference = []
    for item in qa_platform.plan(tmp_path, paths, []):
        row = qa_execution.run_file(tmp_path, item, 10, project_id="demo", secret=KEY)
        reference.extend([item["path"], a["case_id"], a["param_token"], a["attempt"], a["outcome"]]
                         for a in row["attempts"])
    assert sorted(reference) == sorted(bundle["attempts"])
    assert len({a[2] for a in reference}) == 2
    assert "error" in call("worker", "--slot", "0", code=2)
    assert "error" in call("run", *paths, "--heal", "local", code=2)
    monkeypatch.delenv("SYNAPSE_QA_KEY")
    assert "error" in call("run", "--merge", code=2)


@pytest.mark.parametrize("delta", [dict(param_token=None), dict(attempt=True), dict(attempt=2),
                                   dict(outcome="unknown"), dict(case_id="unknown")])
def test_negative_attempt_integrity_and_atomicity(api, delta):
    c, (one, two) = setup_run()
    attempt = dict(param_token="", attempt=1, outcome="passed", case_id="a" * 24)
    with pytest.raises(ValueError):
        merge(api, c, packet(api, c, one), packet(api, c, two, attempts=[{**attempt, **delta}]))
    assert not c.completed
    merge(api, c, packet(api, c, one))
    assert set(c.completed) == {one.unit_id}


def test_worker_preserves_installed_python_packages_with_isolated_home(api, tmp_path, monkeypatch):
    import site
    path = tmp_path / "test_user.py"
    path.write_text("def test_add(): assert 1 + 1 == 2\n", encoding="utf8")
    data = tmp_path / "private"
    data.mkdir()

    def invoke(argv, cwd, env, timeout):
        assert env["HOME"] == str(data)
        assert env.get("PYTHONUSERBASE") == site.getuserbase()
        (data / "result.xml").write_text(
            '<testsuite><testcase classname="test_user" name="test_add"/></testsuite>', encoding="utf8")
        return 0

    monkeypatch.setattr(qa_workers, "invoke", invoke)
    row = qa_workers._pytest(tmp_path, Work(path.name, qa_execution.digest(path), 1, 0),
                             data, "one", "demo", KEY, 1)
    assert row["status"] == "passed"
