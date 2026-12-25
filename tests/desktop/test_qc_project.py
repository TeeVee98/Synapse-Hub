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


def test_m2_positive_runtime_diagnostics_and_rebind_without_restart(tmp_path):
    import hashlib
    from desktop import workspace

    hub = tmp_path / "hub"
    (hub / "desktop").mkdir(parents=True)
    svc = hub / "desktop" / "service.py"
    svc.write_text("# service stub\n", encoding="utf-8")
    svc_sha = hashlib.sha256(svc.read_bytes()).hexdigest()

    fake_py = tmp_path / "trusted_python.exe"
    fake_py.write_bytes(b"python-bytes")
    py_sha = hashlib.sha256(fake_py.read_bytes()).hexdigest()

    pw = tmp_path / "playwright-core"
    pw.mkdir()
    (pw / "package.json").write_text('{"name":"playwright-core"}', encoding="utf-8")

    # Initial probe with missing bindings reports missing cleanly while manual stays offline
    empty_env = {}
    before = workspace.runtime_capabilities(empty_env)
    assert before["hub"] == "missing"
    assert before["python"] == "missing"
    assert before["manual"] == "offline"
    assert before["missing_count"] >= 2
    assert before["hint"] == "reviewBindings"
    assert "arch" in before and "platform" in before

    # Explicit rebind + matching SHA-256 pins resolves on re-probe without restart
    bound_env = {
        "SYNAPSE_HUB_ROOT": str(hub),
        "SYNAPSE_HUB_SERVICE_SHA256": svc_sha,
        "SYNAPSE_HUB_PYTHON": str(fake_py),
        "SYNAPSE_HUB_PYTHON_SHA256": py_sha,
        "SYNAPSE_PLAYWRIGHT_PATH": str(pw),
    }
    after = workspace.runtime_capabilities(bound_env)
    assert after["hub"] == "matched"
    assert after["python"] == "matched"
    assert after["playwright"] == "detected"
    assert after["manual"] == "offline"
    assert str(hub) not in str(after)
    assert str(fake_py) not in str(after)
    assert str(pw) not in str(after)

    # Catalog dispatch attaches runtime capabilities alongside skills and sources
    class _FakeState:
        _recording = None
        def backend_status(self, force=False):
            return [{"id": "deterministic_only", "installed": True}]

    catalog = workspace.dispatch(_FakeState(), {"op": "catalog"})
    assert "runtime" in catalog
    assert catalog["runtime"]["manual"] == "offline"
    assert set(("hub", "python", "playwright", "node", "browser", "helper")) <= set(catalog["runtime"])


def test_m2_negative_spoofed_interpreter_and_unverified_bindings_refused(tmp_path, monkeypatch):
    import subprocess
    from desktop import qc_project, workspace

    proj = tmp_path / "proj"
    proj.mkdir()
    spoof = tmp_path / "outside_spoof.exe"
    spoof.write_bytes(b"not-sys-executable")

    called = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: called.append(a))

    # Relative path and spoofed external binary MUST be refused BEFORE subprocess.run
    rel = qc_project.probe_trusted_runtime("python3", project_root=proj)
    assert rel["ready"] is False
    assert called == []

    res_spoof = qc_project.probe_trusted_runtime(str(spoof), project_root=proj)
    assert res_spoof["ready"] is False
    assert str(spoof) not in res_spoof["reason"]
    assert called == []

    # Missing binary leaks no host path
    missing = tmp_path / "secret_dir" / "no_such_python.exe"
    res_miss = qc_project.probe_trusted_runtime(str(missing), project_root=proj)
    assert res_miss["ready"] is False
    assert "secret_dir" not in res_miss["reason"]

    # Wrong SHA-256 pin yields unverified (never auto-trusted)
    hub = tmp_path / "hub"
    (hub / "desktop").mkdir(parents=True)
    (hub / "desktop" / "service.py").write_text("# svc\n", encoding="utf-8")
    diag = workspace.runtime_capabilities({
        "SYNAPSE_HUB_ROOT": str(hub),
        "SYNAPSE_HUB_SERVICE_SHA256": "0" * 64,
        "SYNAPSE_HUB_PYTHON": str(spoof),
    })
    assert diag["hub"] == "unverified"
    assert diag["python"] == "unverified"
    assert diag["hint"] == "reviewBindings"
    assert diag["missing_count"] >= 2


def test_m2_boundary_three_stale_historical_bindings_allow_offline_manual(tmp_path):
    from desktop import qc_api, workspace

    stale_env = {
        "SYNAPSE_HUB_ROOT": str(tmp_path / "gone-hub"),
        "SYNAPSE_HUB_PYTHON": str(tmp_path / "gone-python"),
        "SYNAPSE_PLAYWRIGHT_PATH": str(tmp_path / "gone-playwright"),
    }
    diag = workspace.runtime_capabilities(stale_env)
    assert diag["hub"] == "missing"
    assert diag["python"] == "missing"
    assert diag["playwright"] == "missing"
    assert diag["missing_count"] >= 3
    assert diag["manual"] == "offline"
    assert "gone-hub" not in str(diag)
    assert "gone-python" not in str(diag)

    # Offline manual QA still works when all three historical paths are absent
    vault = tmp_path / "vault"
    caps = qc_api.handle(vault, {"op": "qc_capabilities"})
    assert caps["offline_only"] is True
    assert "qc_project_save" in caps["enabled_ops"]


def test_m2_resilience_plan_uses_verified_interpreter_and_sanitizes_probe_errors(tmp_path, monkeypatch):
    import subprocess
    from desktop import qc_project

    proj = tmp_path / "p"
    proj.mkdir()
    test_file = proj / "test_one.py"
    test_file.write_text("def test_a(): assert True\n", encoding="utf-8")

    spoof = tmp_path / "spoof.exe"
    spoof.write_bytes(b"x")
    plan_bad = qc_project.plan_project_regression(proj, ["test_one.py"], [], hub_python=str(spoof))
    assert plan_bad.runtime_ready is False
    assert plan_bad.interpreter == ""

    def _boom(*a, **kw):
        raise OSError("C:\\private\\secret\\path failed")

    monkeypatch.setattr(subprocess, "run", _boom)
    probe_err = qc_project.probe_trusted_runtime(sys.executable, project_root=proj)
    assert probe_err["ready"] is False
    assert "private" not in probe_err["reason"]
    assert "secret" not in probe_err["reason"]


def test_m2_platform_browser_and_helper_detection_and_size_boundary(tmp_path, monkeypatch):
    import hashlib
    import shutil
    from desktop import workspace

    # 512-byte file > 256 bytes kills `256 * 1024 // 1024` size-limit mutants
    payload = b"p" * 512
    fake_py = tmp_path / "py.exe"
    fake_py.write_bytes(payload)
    py_sha = hashlib.sha256(payload).hexdigest()
    diag_sz = workspace.runtime_capabilities({
        "SYNAPSE_HUB_PYTHON": str(fake_py),
        "SYNAPSE_HUB_PYTHON_SHA256": py_sha,
    })
    assert diag_sz["python"] == "matched"

    # Windows Chrome detection via PROGRAMFILES
    pf = tmp_path / "pf"
    chrome_win = pf / "Google/Chrome/Application/chrome.exe"
    chrome_win.parent.mkdir(parents=True)
    chrome_win.write_bytes(b"chrome")
    monkeypatch.setattr(workspace.sys, "platform", "win32")
    assert workspace.runtime_capabilities({"PROGRAMFILES": str(pf)})["browser"] == "detected"
    assert workspace.runtime_capabilities({"PROGRAMFILES": str(tmp_path / "empty_pf")})["browser"] == "missing"

    # Linux/POSIX Chrome via shutil.which (google-chrome only, chromium missing)
    monkeypatch.setattr(workspace.sys, "platform", "linux")
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/google-chrome" if name == "google-chrome" else None)
    assert workspace.runtime_capabilities({})["browser"] == "detected"
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert workspace.runtime_capabilities({})["browser"] == "missing"

    # macOS branch rejects linux fallback and only checks Mac Chrome bundle
    monkeypatch.setattr(workspace.sys, "platform", "darwin")
    orig_is_file = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda self: False if "Google Chrome" in str(self) else orig_is_file(self))
    assert workspace.runtime_capabilities({})["browser"] == "missing"

    # Helper detection via _MEIPASS base directory (root helper OR drivers/ helper)
    meipass = tmp_path / "meipass"
    meipass.mkdir()
    monkeypatch.setattr(workspace.sys, "platform", "win32")
    monkeypatch.setattr(workspace.sys, "_MEIPASS", str(meipass), raising=False)
    monkeypatch.setattr(Path, "is_file", orig_is_file)
    assert workspace.runtime_capabilities({})["helper"] == "missing"
    (meipass / "studio-uia.exe").write_bytes(b"uia")
    assert workspace.runtime_capabilities({})["helper"] == "detected"
    (meipass / "studio-uia.exe").unlink()
    drv = meipass / "tools/computer_use/drivers"
    drv.mkdir(parents=True)
    (drv / "studio-uia.exe").write_bytes(b"uia")
    assert workspace.runtime_capabilities({})["helper"] == "detected"
