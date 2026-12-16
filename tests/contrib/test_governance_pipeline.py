# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
from argparse import Namespace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import pytest
from test_flaky_ci import setup_ci, batch
from tools.lint import flaky_ci, quarantine_manifest
from tools.contrib import flaky_trackers


def run(op, now, apply=False):
    return flaky_ci.execute(
        Namespace(ci=op, db="history.db", run_meta="run.json", reports="*.xml", apply=apply, output="manifest.json"),
        now,
    )


@pytest.mark.parametrize("provider,project,reference", [("github", "org/app", "17"), ("jira", "QA", "QA-17")])
def test_positive_resilience_full_recovery(tmp_path, monkeypatch, provider, project, reference):
    env = setup_ci(tmp_path)
    ctx = json.loads(env["SYNAPSE_CI_CONTEXT"])
    ctx.update(provider=provider, destination=project)
    env["SYNAPSE_CI_CONTEXT"] = json.dumps(ctx)
    config = tmp_path / "synapse.config.json"
    cfg = json.loads(config.read_text())
    cfg["flaky_ci"]["tracker"] = provider
    config.write_text(json.dumps(cfg))
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.chdir(tmp_path)
    writes = []

    def request(method, path, data):
        if method == "GET":
            return [] if provider == "github" else {"issues": []}
        writes.append((path, data))
        return {"number": 17, "key": "QA-17"}

    monkeypatch.setattr(flaky_trackers, "protected_transport", lambda provider: request)
    now = datetime.now(timezone.utc).replace(microsecond=0)

    def send(i, failed=False, lane="main"):
        when = (now + timedelta(minutes=i - 6)).strftime("%Y-%m-%dT%H:%M:%SZ")
        batch(tmp_path, env, i, failed, lane=lane, started_utc=when, completed_utc=when)
        return run("ingest", now + timedelta(minutes=max(i - 5, 0)))

    for i, value in enumerate("PFPFP", 1):
        rc, out = send(i, value == "F")
        assert rc == int(value == "F")
    assert out["tests"][0]["state"] == "CANDIDATE"
    assert run("manifest", now)[1]["isolated"] == 0
    assert run("dispatch", now)[1]["queue"] == {"PENDING": 1} and not writes
    shutil.copyfile("history.db", "backup.db")
    assert run("dispatch", now, True)[1]["reference"] == reference
    assert run("dispatch", now, True)[1]["reference"] is None and len(writes) == 1
    assert run("manifest", now)[1]["isolated"] == 1
    entries = quarantine_manifest.verify(
        json.loads(Path("manifest.json").read_text()),
        bytes.fromhex(env["SYNAPSE_CI_KEY"]),
        "gh:42",
        "linux",
        env["SYNAPSE_REQUIRED_POLICY_SHA256"],
        now,
    )
    assert len(entries) == 1
    for i in range(7, 17):
        rc, out = send(i, lane="lab")
        assert rc == 0
        if i == 9:
            assert out["tests"][0]["state"] == "PROBATION"
        if i == 15:
            assert out["tests"][0]["streak"] == 9
    assert out["tests"][0]["state"] == "RECOVERED"
    assert run("manifest", now + timedelta(minutes=12))[1]["isolated"] == 0
    assert run("dispatch", now + timedelta(minutes=13), True)[1]["reference"] == reference
    assert len(writes) == 2 and "comment" in writes[-1][0] and "CANARY" not in str(writes)
    shutil.copyfile("backup.db", "history.db")
    assert run("report", now)[1]["tests"][0]["episode"] == next(iter(entries.values()))["episode"]


def test_negative_privileged_checkout():
    path = Path("examples/governance/ci.yml")
    assert path.exists()
    text = path.read_text()
    assert "pull_request_target" not in text and "actions/checkout" not in text
    assert "permissions: {}" in text and "--ci ingest" in text and "--ci manifest" in text
    assert "continue-on-error" not in text


def test_boundary_runbook():
    guide = Path("docs/reference/enterprise-governance.md")
    assert guide.exists()
    text = guide.read_text()
    assert all(
        w in text
        for w in [
            "SYNAPSE_CI_KEY",
            "SYNAPSE_REQUIRED_POLICY_SHA256",
            "SYNAPSE_CI_CONTEXT",
            "UNKNOWN",
            "rollback",
            "20 repositories",
        ]
    )


def test_cli_exact_collection(tmp_path):
    import subprocess
    import sys

    testfile = tmp_path / "test_cases.py"
    testfile.write_text(
        "def test_keep(): assert __name__.endswith('cases')\ndef test_other(): raise RuntimeError('wrong lane')\n"
    )
    command = "import pytest,sys; from tools.lint.quarantine_manifest import PytestSelection; sys.exit(pytest.main(['-q'],plugins=[PytestSelection({'id':'test_cases.py::test_keep'})]))"
    import os

    proc = subprocess.run(
        [sys.executable, "-c", command],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": os.pathsep.join([str(Path.cwd()), *filter(None, sys.path)])},
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0 and "1 passed" in proc.stdout and "1 deselected" in proc.stdout
