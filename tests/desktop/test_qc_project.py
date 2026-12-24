# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Behavioral, runtime-trust, drift, and projection tests for desktop/qc_project.py."""
from dataclasses import FrozenInstanceError
from pathlib import Path
import sys

import pytest


def test_probe_trusted_runtime_rejects_frozen_and_project_local(tmp_path, monkeypatch):
    from desktop import qc_project

    proj = tmp_path / "proj"
    proj.mkdir()
    local_py = proj / "python3"
    local_py.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    assert qc_project.probe_trusted_runtime(str(local_py), project_root=proj)["ready"] is False

    # Missing binary, empty/non-str interpreter, and project root itself rejected
    assert qc_project.probe_trusted_runtime("", project_root=proj)["ready"] is False
    assert qc_project.probe_trusted_runtime(123, project_root=proj)["ready"] is False  # type: ignore[arg-type]
    assert qc_project.probe_trusted_runtime(str(proj), project_root=proj)["ready"] is False
    assert qc_project.probe_trusted_runtime(str(tmp_path / "missing-python"), project_root=proj)["ready"] is False

    # Subprocess failure / non-zero returncode rejected honestly; verify kwargs
    import subprocess
    seen_kw = {}
    with monkeypatch.context() as mp:
        def _fail_rc(*a, **kw):
            seen_kw.update(kw)
            return type("P", (), {"returncode": 1})()
        mp.setattr(subprocess, "run", _fail_rc)
        assert qc_project.probe_trusted_runtime(sys.executable, project_root=proj)["ready"] is False
    assert seen_kw.get("capture_output") is True and seen_kw.get("text") is True and seen_kw.get("check") is False
    # Exact file path equal to project_root rejected
    assert qc_project.probe_trusted_runtime(sys.executable, project_root=Path(sys.executable))["ready"] is False
    with monkeypatch.context() as mp:
        def _boom(*a, **kw):
            raise OSError("cannot exec")
        mp.setattr(subprocess, "run", _boom)
        assert qc_project.probe_trusted_runtime(sys.executable, project_root=proj)["ready"] is False

    # Current non-frozen interpreter with Hub repo passes
    ok = qc_project.probe_trusted_runtime(sys.executable, project_root=proj)
    assert ok["ready"] is True

    # Frozen PyInstaller flag rejected even for current executable
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert qc_project.probe_trusted_runtime(sys.executable, project_root=proj)["ready"] is False


def test_plan_drift_execute_consent_and_projection(tmp_path):
    from desktop import qc_project

    proj = tmp_path / "sample-proj"
    proj.mkdir()
    t1 = proj / "test_alpha.py"
    t2 = proj / "test_beta.py"
    t1.write_text("def test_ok():\n    assert 1 == 1\n", encoding="utf-8")
    t2.write_text("def test_fail():\n    assert 1 == 2\n", encoding="utf-8")

    plan = qc_project.plan_project_regression(
        proj, ["test_alpha.py", "test_beta.py"], ["test_alpha.py"], hub_python=sys.executable
    )
    assert isinstance(plan, qc_project.ProjectPlan)
    assert plan.paths == ("test_alpha.py", "test_beta.py")
    assert plan.runtime_ready is True
    assert len(plan.selection_digest) == 64
    with pytest.raises(FrozenInstanceError):
        plan.runtime_ready = False  # type: ignore[misc]

    # Unconfirmed execute must fail closed without invoking runner
    called = []
    with pytest.raises(ValueError, match="confirm"):
        qc_project.execute_project_regression(
            plan, confirmed=False, runner_fn=lambda cmd, cwd, timeout: called.append(cmd) or (0, "ok", "")
        )
    assert called == []

    # Valid execute runs once with fixed args
    res = qc_project.execute_project_regression(
        plan,
        confirmed=True,
        runner_fn=lambda cmd, cwd, timeout: called.append((cmd, cwd)) or (0, "passed", ""),
    )
    assert res["ok"] is True and res["selection_digest"] == plan.selection_digest
    assert len(called) == 1

    # File drift after planning must fail closed BEFORE launching runner!
    t1.write_text("def test_ok():\n    assert 2 == 2\n", encoding="utf-8")
    assert qc_project.verify_selection_digest(plan) is False
    with pytest.raises(ValueError, match="drift|digest"):
        qc_project.execute_project_regression(
            plan,
            confirmed=True,
            runner_fn=lambda cmd, cwd, timeout: called.append(cmd) or (0, "ok", ""),
        )
    assert len(called) == 1

    # Read-only projection never invokes a runner
    proj_view = qc_project.project_quality_projection(proj)
    assert proj_view["runner_invoked"] is False
    assert proj_view["source"] == "hub"

    # Missing file inside project root fails planning
    with pytest.raises(ValueError, match="missing|outside"):
        qc_project.plan_project_regression(proj, ["missing_test.py"], [], hub_python=sys.executable)


def test_positive_worker_plan_execute_and_negative_drift(tmp_path):
    import json
    import subprocess

    root = tmp_path / "QA files"
    root.mkdir()
    test = root / "test tax.py"
    marker = root / "ran.txt"
    test.write_text("from pathlib import Path\ndef test_ok():\n    Path('ran.txt').write_text('ok')\n    assert 2+2==4\n")

    def call(**args):
        proc = subprocess.run([sys.executable, "-m", "desktop.service", "--project-worker"],
                              input=json.dumps(dict(project_root=str(root), **args)),
                              capture_output=True, text=True, timeout=40)
        assert proc.returncode == 0, (proc.returncode, proc.stderr)
        return json.loads(proc.stdout)

    plan = call(op="project-plan", paths=[test.name])
    assert plan["runtime_ready"] and not marker.exists()
    data = {"op": "project-execute", "paths": plan["paths"], "selection_digest": plan["selection_digest"],
            "expires_at": plan["expires_at"], "runtime_id": plan["runtime_id"]}
    assert call(**data, confirmed=False)["error"] == "consent_required"
    assert call(**dict(data, expires_at=0), confirmed=True)["error"] == "expired"
    assert call(**dict(data, runtime_id="different"), confirmed=True)["error"] == "stale"
    assert not marker.exists()
    result = call(**data, confirmed=True)
    assert result["ok"] and result["exit_code"] == 0 and marker.read_text() == "ok"
    test.write_text("def test_error():\n    assert False\n")
    assert call(**data, confirmed=True)["error"] == "stale"
    fresh = call(op="project-plan", paths=[test.name])
    failed = call(**dict(data, selection_digest=fresh["selection_digest"], expires_at=fresh["expires_at"]), confirmed=True)
    assert not failed["ok"] and failed["exit_code"] == 1
    assert "stdout" not in failed and "stderr" not in failed
    assert call(op="project-plan", paths=[])["error"] == "invalid"
    assert call(op="project-plan", paths=[test.name], hub_python="untrusted")["error"] == "invalid"


def test_boundary_no_pytest_options_or_project_interpreter(tmp_path):
    from desktop import qc_project
    (tmp_path / "-x").write_text("test")
    with pytest.raises(ValueError):
        qc_project.plan_project_regression(tmp_path, ["-x"], [], hub_python=sys.executable)


def test_cli_resilience_malformed_project_input():
    import json
    import subprocess
    proc = subprocess.run([sys.executable, "-m", "desktop.service", "--project-worker"],
                          input="{bad input", capture_output=True, text=True, timeout=20)
    assert proc.returncode == 0 and json.loads(proc.stdout) == {"ok": False, "error": "invalid"}
    assert "bad input" not in proc.stderr
