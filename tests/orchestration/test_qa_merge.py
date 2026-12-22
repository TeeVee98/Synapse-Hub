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


def test_positive_dispatch_only_two_host_proof():
    import yaml

    root = Path(__file__).resolve().parents[2]
    path = root / ".github/workflows/ci_quality_gates.yml"
    workflow = yaml.load(path.read_text(encoding="utf8"), Loader=yaml.BaseLoader)
    inputs = workflow["on"]["workflow_dispatch"]["inputs"]
    assert "distributed_proof" in inputs and inputs["distributed_proof"]["default"] == "false"
    jobs = workflow["jobs"]
    assert jobs["shadow-workers"]["strategy"]["matrix"]["slot"] == ["1", "2"]
    assert jobs["shadow-workers"]["needs"] == "shadow-plan"
    assert jobs["shadow-proof"]["needs"] == ["shadow-plan", "shadow-workers"]
    for job in ("shadow-plan", "shadow-workers", "shadow-proof"):
        steps = json.dumps(jobs[job]["steps"])
        assert "github.event_name == 'workflow_dispatch' && inputs.distributed_proof" in jobs[job]["if"]
        assert "--require-hashes -r requirements.lock" in steps and "host_phase" in steps
        assert "secrets." not in steps and "persist-credentials" in steps
    assert "distributed_proof" in (root / ".github/WORKFLOWS.md").read_text(encoding="utf8")


def test_negative_host_identity_dependency_and_source_mismatch():
    assert "verify_hosts" in globals()
    expected = dict(revision=REV, source=TREE, lock="f" * 64, packages="a" * 64)
    a, b = [dict(expected, host=value) for value in ("one", "two")]
    assert verify_hosts(expected, [a, b]) == 2
    for change in (dict(host="one"), dict(host=""), dict(revision="other"), dict(source="foreign"),
                   dict(lock="unlocked"), dict(packages="drift")):
        with pytest.raises(ValueError):
            verify_hosts(expected, [a, {**b, **change}])
    with pytest.raises(ValueError):
        verify_hosts(expected, [a])


def verify_hosts(expected, receipts):
    hosts = {r["host"] for r in receipts}
    if len(receipts) != 2 or len(hosts) != 2 or not all(hosts):
        raise ValueError("Two independent hosts required")
    for row in receipts:
        if any(row.get(key) != value for key, value in expected.items()):
            raise ValueError("Runner checkout or locked dependencies differ")
    return len(hosts)


def _proof_files(root):
    fixture = root / ".synapse/runtime/host-fixture"
    fixture.mkdir(parents=True, exist_ok=True)
    files = []
    for index in range(40):
        path = fixture / f"test_shadow_{index:02}.py"
        path.write_text(
            'import pytest\n@pytest.mark.parametrize("n", [1, 2])\n'
            'def test_square(n): assert n * n in (1, 4)\n', encoding="utf8")
        files.append(path.relative_to(root).as_posix())
    return files


def host_phase(stage):
    """Run only under explicit workflow dispatch. Use a disposable fixture key per attempt."""
    import hashlib
    import importlib.metadata
    import os
    import shutil
    import time
    from tools.orchestration import qa_merge
    from tools.orchestration.qa_shards import sign

    root = Path.cwd().resolve()
    exchange = Path(os.environ["RUNNER_TEMP"]) / "shadow"
    exchange.mkdir(exist_ok=True)
    files = _proof_files(root)
    revision, tree = qa_workers.checkout(root)
    assert revision == os.environ["GITHUB_SHA"]
    packages = sorted((p.metadata["Name"], p.version) for p in importlib.metadata.distributions())
    binding = dict(revision=revision, source=tree, lock=qa_execution.digest(root / "requirements.lock"),
                   packages=hashlib.sha256(json.dumps(packages).encode()).hexdigest())
    run = "proof-" + os.environ["GITHUB_RUN_ID"] + "-" + os.environ["GITHUB_RUN_ATTEMPT"]
    folder = root / ".synapse/runtime/distributed" / run
    common = ["--distributed", run, "--project", "fixture", "--json"]
    if stage == "plan":
        (exchange / "fixture.hex").write_text(secrets.token_hex(32), encoding="ascii")
    key = bytes.fromhex((exchange / "fixture.hex").read_text(encoding="ascii"))
    if stage == "plan":
        os.environ["SYNAPSE_QA_KEY"] = key.hex()
        assert qa_platform.main(["run", *files, "--workers", "2", *common]) == 0
        shutil.copyfile(folder / "state.json", exchange / "state.json")
        return
    scope = dict(project="fixture", revision=revision, source_digest=tree, key=key)
    state = json.loads((exchange / "state.json").read_bytes())
    coordinator = qa_workers.Coordinator.restore(state, now=time.time(), **scope)
    assert coordinator.plan.run_id == run and coordinator.plan.units == tuple(files)
    if stage == "worker":
        slot = int(os.environ["SLOT"])
        folder.mkdir(parents=True)
        shutil.copyfile(exchange / "state.json", folder / "state.json")
        os.environ["SYNAPSE_QA_KEY"] = key.hex()
        assert qa_platform.main(["worker", "--slot", str(slot), *common]) == 0
        raw = (folder / f"worker-{slot}.json").read_text(encoding="utf8")
        receipt = dict(binding, slot=slot, host=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                       delivery=raw)
        (exchange / f"slot-{slot}.json").write_text(
            json.dumps([receipt, sign(key, "host-proof", receipt)]), encoding="utf8")
        return
    assert stage == "verify"
    receipts = []
    for slot in (1, 2):
        row, signature = json.loads((exchange / f"slot-{slot}.json").read_bytes())
        assert signature == sign(key, "host-proof", row) and row["slot"] == slot
        assert json.loads(row["delivery"])[0]["lease"]["worker"] == f"worker-{slot}"
        receipts.append(row)
    distinct = verify_hosts(binding, receipts)
    raw_rows = [r["delivery"].encode() for r in receipts]
    lost = qa_merge.merge(coordinator, raw_rows[:1], now=time.time(), **scope)
    assert lost.verdict == "blocked" and lost.missing == 20
    bundle = qa_merge.merge(coordinator, raw_rows, now=time.time(), **scope)
    reference = []
    for item in qa_platform.plan(root, files, []):
        result = qa_execution.run_file(root, item, 120, project_id="fixture", secret=key)
        assert result["status"] == "passed"
        reference.extend((item["path"], a["case_id"], a["param_token"], a["attempt"], a["outcome"])
                         for a in result["attempts"])
    assert bundle.verdict == "passed" and bundle.received == 40 and len(reference) == 80
    assert tuple(sorted(reference)) == bundle.attempts
    assert qa_workers.checkout(root) == (revision, tree)
    proof = dict(binding, plan_id=bundle.manifest_id, distinct_hosts=distinct, parity=True,
                 lost_delivery=lost.verdict, files=bundle.received, attempts=len(reference))
    (exchange / "proof.json").write_text(json.dumps(proof), encoding="utf8")


def test_negative_no_release_or_recovery_during_proof():
    import yaml

    root = Path(__file__).resolve().parents[2]
    path = root / ".github/workflows/ci_quality_gates.yml"
    jobs = yaml.load(path.read_text(encoding="utf8"), Loader=yaml.BaseLoader)["jobs"]
    for name in ("shadow-plan", "shadow-workers", "shadow-proof"):
        assert "!inputs.release_candidate" in jobs[name]["if"]
    assert "!inputs.distributed_proof" in jobs["request-recovery"]["if"]
