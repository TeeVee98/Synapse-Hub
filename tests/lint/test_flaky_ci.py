# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
import json
import os
import hashlib
import secrets
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path
from datetime import datetime, timezone, timedelta
import pytest
from test_policy_pack import company
from test_flaky_events import metadata, xml
from tools.lint.quarantine_manifest import sign


def setup_ci(root):
    child, pin = company(root, flaky_ci={"mode": "enforce", "tracker": "github", "owner": "qa"})
    context = {
        "repo_id": "gh:42",
        "workflow": "suite",
        "env_key": "linux",
        "owner": "qa",
        "mode": "enforce",
        "provider": "github",
        "destination": "org/app",
        "runs_url": "https://ci.example/runs",
        "writes": True,
    }
    return {
        "SYNAPSE_CI_CONTEXT": json.dumps(context),
        "SYNAPSE_CI_KEY": secrets.token_hex(32),
        "SYNAPSE_REQUIRED_POLICY_SHA256": pin,
    }


def batch(root, env, i=1, failed=False, **extra):
    report = root / "suite.xml"
    report.write_text(xml('<failure type="AssertionError">CANARY</failure>' if failed else ""))
    when = (datetime.now(timezone.utc) - timedelta(days=1) + timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = metadata(**dict({"run_id": str(i), "pr": i % 2 + 1, "started_utc": when, "completed_utc": when}, **extra))
    data["reports"] = {report.name: hashlib.sha256(report.read_bytes()).hexdigest()}
    (root / "run.json").write_text(json.dumps(sign(data, bytes.fromhex(env["SYNAPSE_CI_KEY"]))))


def cli(root, env, op, *args):
    cmd = [
        sys.executable,
        str(Path("tools/core/cli.py").absolute()),
        "flaky",
        "--ci",
        op,
        "--db",
        "history.db",
        "--json",
    ]
    if op == "ingest":
        cmd += ["--reports", "*.xml", "--run-meta", "run.json"]
    out = run_cli_inprocess(
        cmd + list(args), cwd=root, env={**os.environ, **env}, capture_output=True, text=True, timeout=15
    )
    assert out.stdout.startswith("{"), out.stderr
    return out.returncode, json.loads(out.stdout)


def test_positive_cli_replay(tmp_path):
    env = setup_ci(tmp_path)
    batch(tmp_path, env)
    code, r = cli(tmp_path, env, "ingest")
    assert code == 0 and r["inserted"] == 1 and r["schema_version"] == 1
    assert cli(tmp_path, env, "ingest")[1]["inserted"] == 0
    assert cli(tmp_path, env, "report")[1]["tests"][0]["samples"] == 1


def test_negative_tamper(tmp_path):
    env = setup_ci(tmp_path)
    batch(tmp_path, env)
    (tmp_path / "suite.xml").write_text(xml("<failure/>"))
    assert cli(tmp_path, env, "ingest")[0] == 2
    assert not (tmp_path / "history.db").exists()


def test_boundary_untrusted(tmp_path):
    env = setup_ci(tmp_path)
    batch(tmp_path, env, trusted=False)
    code, out = cli(tmp_path, env, "ingest")
    assert code == 0 and out["status"] == "ADVISORY"
    assert not (tmp_path / "history.db").exists()


@pytest.mark.parametrize("flag", ["--isolate", "--apply", "--history"])
def test_negative_flags(tmp_path, flag):
    env = setup_ci(tmp_path)
    assert cli(tmp_path, env, "report", flag)[0] == 2


def test_resilience_blocking(tmp_path):
    env = setup_ci(tmp_path)
    assert cli(tmp_path, env, "report")[0] == 3
    batch(tmp_path, env, failed=True)
    code, r = cli(tmp_path, env, "ingest")
    assert code == 1 and "CANARY" not in json.dumps(r)
    assert cli(tmp_path, env, "dispatch", "--dry-run")[0] == 0


def test_legacy_cli_history_and_reports(monkeypatch, capsys):
    from tools.lint import flaky_detector as fd

    items = [
        dict(
            test_id="example",
            total_runs=4,
            pass_count=3,
            fail_count=1,
            retry_pass_count=0,
            flaky_ratio=0.25,
            avg_duration_ms=12,
            quarantine_recommended=True,
        )
    ]
    boards = []
    isolated = []
    runs = []
    monkeypatch.setattr(fd, "get_flaky_telemetry", lambda **kw: items)
    monkeypatch.setattr(fd, "generate_quarantine_replay_artifacts", boards.append)
    monkeypatch.setattr(fd, "auto_quarantine_test_file", lambda name, **kw: isolated.append(name))
    monkeypatch.setattr(sys, "argv", ["flaky", "--history", "--isolate", "--threshold", "0.25"])
    with pytest.raises(SystemExit) as ex:
        fd.main()
    out = capsys.readouterr().out
    assert ex.value.code == 0 and isolated == ["example"] and out.count("25.0%") == 2
    assert boards == [[dict(test_id="example", flips=1, pass_rate=75.0)]]
    items.clear()
    with pytest.raises(SystemExit) as ex:
        fd.main()
    assert ex.value.code == 0 and len(boards) == 1
    monkeypatch.setattr(fd, "get_flaky_telemetry", None)
    with pytest.raises(SystemExit) as ex:
        fd.main()
    assert ex.value.code == 1
    monkeypatch.setattr(sys, "argv", ["flaky", "--reports", "example.xml", "--isolate"])
    monkeypatch.setattr(fd, "parse_junit_reports", lambda report: {"example": [True, False, True, False, True]})
    monkeypatch.setattr(fd, "record_test_telemetry", lambda **kwargs: runs.append(kwargs))
    with pytest.raises(SystemExit) as ex:
        fd.main()
    assert ex.value.code == 1 and len(boards) == 2 and isolated == ["example", "example"]
    assert [r["is_retry"] for r in runs] == [0, 1, 1, 1, 1]


def test_context_and_inventory(tmp_path, monkeypatch):
    from tools.lint import flaky_ci as c
    from dataclasses import FrozenInstanceError
    from argparse import Namespace

    env = setup_ci(tmp_path)
    monkeypatch.chdir(tmp_path)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    ctx, key, _ = c.settings()
    with pytest.raises(FrozenInstanceError):
        ctx.provider = "jira"
    config = Path("synapse.config.json")
    cfg = json.loads(config.read_text())
    for opts in [None, {}, dict(cfg["flaky_ci"], unknown=True), dict(cfg["flaky_ci"], owner="wrong")]:
        config.write_text(json.dumps(dict(cfg, flaky_ci=opts)))
        with pytest.raises(ValueError):
            c.settings()
    config.write_text(json.dumps(cfg))
    raw = json.loads(env["SYNAPSE_CI_CONTEXT"])
    for change in [dict(mode="off"), dict(owner=""), dict(provider="other"), dict(writes="true")]:
        monkeypatch.setenv("SYNAPSE_CI_CONTEXT", json.dumps(dict(raw, **change)))
        with pytest.raises(ValueError):
            c.settings()
    monkeypatch.setenv("SYNAPSE_CI_CONTEXT", json.dumps(dict(raw, mode="observe")))
    assert c.settings()[0].mode == "observe"
    monkeypatch.setenv("SYNAPSE_CI_KEY", secrets.token_hex(31))
    with pytest.raises(ValueError):
        c.settings()
    batch(tmp_path, env)
    meta = Path("run.json")
    data = json.loads(meta.read_text())
    data.pop("hmac")
    args = Namespace(run_meta=str(meta), reports="*.xml")
    for doc in [
        {},
        dict(data, hmac="invalid"),
        *[
            sign(dict(data, **edit), key)
            for edit in [
                dict(reports=None),
                dict(reports={}),
                dict(shards=2),
                dict(repo_id="other"),
                dict(reports={"missing.xml": "bad"}),
            ]
        ],
    ]:
        meta.write_text(json.dumps(doc))
        with pytest.raises(ValueError):
            c.collect(args, ctx, key)


def test_activation_cutoff_and_stable(tmp_path, monkeypatch):
    from tools.lint import flaky_ci as c
    from tools.core.flaky_history import store, append
    from test_flaky_events import parse

    env = setup_ci(tmp_path)
    monkeypatch.chdir(tmp_path)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    ctx, _, policy = c.settings()
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    with store(tmp_path / "db", ctx.repo_id) as db:

        def add(i, lane):
            stamp = (now + timedelta(seconds=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            e = parse(
                tmp_path,
                xml("<failure/>" if i in (-5, -3) else ""),
                run_id=str(i),
                pr=1 + i % 2,
                started_utc=stamp,
                completed_utc=stamp,
                lane=lane,
            )[0]
            assert append(db, (e,), now + timedelta(minutes=1)) == 1
            c.evaluate(db, e, ctx, policy, now.timestamp() + max(i, 0))
            return c.snapshot(db, ctx)[0]

        for i in range(-6, -1):
            row = add(i, "main")
        assert row["state"] == "CANDIDATE" and row["pass_fraction"] == 0.6
        db.execute("UPDATE outbox SET state='SENT',reference='4'")
        c.reconcile(db, ctx, policy, now.timestamp())
        assert add(-1, "lab")["streak"] == 0
        for i in range(1, 11):
            row = add(i, "lab")
            assert row["streak"] == i
        assert row["state"] == "RECOVERED"
        assert add(11, "main")["state"] == "STABLE"
