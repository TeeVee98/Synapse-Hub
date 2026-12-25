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

    # Windows Chrome detection via PROGRAMFILES (stub shutil.which since py3.14 accesses _winapi when sys.platform == 'win32')
    pf = tmp_path / "pf"
    chrome_win = pf / "Google/Chrome/Application/chrome.exe"
    chrome_win.parent.mkdir(parents=True)
    chrome_win.write_bytes(b"chrome")
    monkeypatch.setattr(shutil, "which", lambda name: None)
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


def test_m24_positive_explain_scope_and_legacy_digest_compat(tmp_path):
    import hashlib
    import json
    from desktop import qc_project
    from tools.orchestration import qa_platform

    proj = tmp_path / "proj"
    tests_dir = proj / "tests"
    tests_dir.mkdir(parents=True)
    t1 = tests_dir / "test_smoke.py"
    t2 = tests_dir / "test_extra.py"
    t1.write_text("def test_s(): assert True\n", encoding="utf-8")
    t2.write_text("def test_e(): assert True\n", encoding="utf-8")

    # Legacy default digest matches original SHA-256 contract byte-for-byte
    h1 = hashlib.sha256(t1.read_bytes()).hexdigest()
    expected_legacy = hashlib.sha256(
        json.dumps({"root": str(proj.resolve()), "files": [{"path": "tests/test_smoke.py", "sha256": h1}]}, sort_keys=True).encode("utf-8")
    ).hexdigest()
    assert qc_project._compute_selection_digest(proj, ("tests/test_smoke.py",)) == expected_legacy

    expl = qa_platform.explain_regression_scope(
        proj, ["tests"], ["tests/test_smoke.py"],
        base_rev="r0", candidate_sha="r1", env="staging", role="qa",
        budget_ms=1000, selection_mode="full",
        floor_inputs={"smoke_tests": ["tests/test_smoke.py"]},
        durations_ms={"tests/test_smoke.py": 120, "tests/test_extra.py": 80},
    )
    assert expl["approved_scope"] == ["tests/test_extra.py", "tests/test_smoke.py"]
    assert expl["excluded_inventory"] == []
    assert expl["runtime_estimate_ms"] == 200
    assert expl["source_revisions"] == {"base_rev": "r0", "candidate_sha": "r1"}
    assert expl["file_reasons"]["tests/test_smoke.py"] == ["smoke", "impacted"]
    assert expl["file_reasons"]["tests/test_extra.py"] == ["full_suite_default"]
    assert expl["shadow_result"]["mode"] == "deterministic_fallback"
    assert expl["shadow_result"]["merged_into_approved"] is False
    assert "shadow_order" in expl["shadow_result"]
    assert expl["risk_floor"]["required"] == 1
    assert len(expl["policy_digest"]) == 64

    # Mandatory reduction surfaces excluded_untouched and exact runtime estimate for approved subset only
    expl_mand = qa_platform.explain_regression_scope(
        proj, ["tests"], ["tests/test_smoke.py"],
        base_rev="r0", candidate_sha="r1", env="staging", role="qa",
        budget_ms=1000, selection_mode="mandatory",
        floor_inputs={"smoke_tests": ["tests/test_smoke.py"]},
        durations_ms={"tests/test_smoke.py": 120, "tests/test_extra.py": 80},
    )
    assert expl_mand["approved_scope"] == ["tests/test_smoke.py"]
    assert expl_mand["excluded_inventory"] == ["tests/test_extra.py"]
    assert expl_mand["file_reasons"]["tests/test_smoke.py"] == ["smoke", "impacted"]
    assert expl_mand["file_reasons"]["tests/test_extra.py"] == ["excluded_untouched"]
    assert expl_mand["runtime_estimate_ms"] == 120

    # Default ProjectPlan omits policy binding so legacy digest stays byte-for-byte identical
    legacy_plan = qc_project.plan_project_regression(
        proj, ["tests/test_smoke.py"], [], hub_python=sys.executable,
    )
    assert legacy_plan.selection_digest == expected_legacy
    assert legacy_plan.policy_digest == ""
    assert legacy_plan.source_revisions is None
    assert legacy_plan.runtime_estimate_ms == 0

    plan = qc_project.plan_project_regression(
        proj,
        ["tests/test_smoke.py", "tests/test_extra.py"],
        ["tests/test_smoke.py"],
        hub_python=sys.executable,
        base_rev="r0",
        candidate_sha="r1",
        env="staging",
        role="qa",
        selection_mode="full",
        floor_inputs={"smoke_tests": ["tests/test_smoke.py"]},
        durations_ms={"tests/test_smoke.py": 120, "tests/test_extra.py": 80},
    )
    assert plan.candidate_sha == "r1"
    assert plan.selection_mode == "full"
    assert plan.runtime_estimate_ms == 200
    assert plan.source_revisions == {"base_rev": "r0", "candidate_sha": "r1"}
    assert len(plan.policy_digest) == 64
    assert plan.evidence_digest == plan.risk_floor["evidence_digest"]
    assert plan.selection_digest != expected_legacy
    assert plan.shadow_result["mode"] == "deterministic_fallback"
    assert qc_project.verify_selection_digest(plan) is True


def test_m24_negative_policy_or_file_change_denies_execution(tmp_path):
    from desktop import qc_project
    from tools.orchestration import qa_platform

    proj = tmp_path / "proj"
    tests_dir = proj / "tests"
    tests_dir.mkdir(parents=True)
    t1 = tests_dir / "test_a.py"
    t1.write_text("def test_a(): assert True\n", encoding="utf-8")

    with pytest.raises(ValueError):
        qa_platform.explain_regression_scope(proj, ["tests"], [], selection_mode="unsafe_bypass")

    plan = qc_project.plan_project_regression(
        proj, ["tests/test_a.py"], [], hub_python=sys.executable,
        base_rev="r0", candidate_sha="r1", selection_mode="full",
    )
    # Tampering policy_digest, selection_mode, or source_revisions invalidates SelectionProof
    tampered_pol = qc_project.ProjectPlan(**{**plan.__dict__, "policy_digest": "0" * 64})
    assert qc_project.verify_selection_digest(tampered_pol) is False
    tampered_mode = qc_project.ProjectPlan(**{**plan.__dict__, "selection_mode": "mandatory"})
    assert qc_project.verify_selection_digest(tampered_mode) is False
    tampered_rev = qc_project.ProjectPlan(**{**plan.__dict__, "source_revisions": {"base_rev": "r0", "candidate_sha": "r9"}})
    assert qc_project.verify_selection_digest(tampered_rev) is False

    # Worker preview -> file modified -> execute MUST fail closed with stale
    preview = qc_project.project_worker({
        "op": "project-plan",
        "project_root": str(proj),
        "paths": ["tests/test_a.py"],
        "selection_mode": "full",
        "candidate_sha": "r1",
    })
    assert "file_reasons" in preview
    assert "excluded_inventory" in preview
    assert "shadow_result" in preview
    assert "policy_digest" in preview
    assert "selection_digest" in preview

    # Changing policy/mode in execute payload without matching fresh preview is denied
    stale_mode = qc_project.project_worker({
        "op": "project-execute",
        "project_root": str(proj),
        "paths": ["tests/test_a.py"],
        "confirmed": True,
        "expires_at": preview["expires_at"],
        "runtime_id": preview["runtime_id"],
        "selection_digest": preview["selection_digest"],
        "selection_mode": "mandatory",
        "policy_digest": preview["policy_digest"],
        "source_revisions": preview["source_revisions"],
    })
    assert stale_mode == {"ok": False, "error": "stale"}

    # Modifying selected file after preview is also denied
    t1.write_text("def test_a(): assert 1 == 1\n", encoding="utf-8")
    stale_file = qc_project.project_worker({
        "op": "project-execute",
        "project_root": str(proj),
        "paths": ["tests/test_a.py"],
        "confirmed": True,
        "expires_at": preview["expires_at"],
        "runtime_id": preview["runtime_id"],
        "selection_digest": preview["selection_digest"],
        "selection_mode": preview["selection_mode"],
        "policy_digest": preview["policy_digest"],
        "source_revisions": preview["source_revisions"],
    })
    assert stale_file == {"ok": False, "error": "stale"}


def test_m24_boundary_missing_runtime_permits_manual_review_and_separates_shadow(tmp_path):
    from desktop import qc_project

    proj = tmp_path / "proj"
    tests_dir = proj / "tests"
    tests_dir.mkdir(parents=True)
    (tests_dir / "test_smoke.py").write_text("def test_s(): assert True\n", encoding="utf-8")
    (tests_dir / "test_opt.py").write_text("def test_o(): assert True\n", encoding="utf-8")

    spoof = tmp_path / "missing_python.exe"
    plan = qc_project.plan_project_regression(
        proj, ["tests/test_smoke.py", "tests/test_opt.py"], ["tests/test_smoke.py"],
        hub_python=str(spoof),
        base_rev="b0", candidate_sha="b1", env="ci", role="qa",
        selection_mode="shadow",
        floor_inputs={"smoke_tests": ["tests/test_smoke.py"]},
        durations_ms={"tests/test_smoke.py": 50, "tests/test_opt.py": 60},
    )
    assert plan.runtime_ready is False
    assert plan.status == "manual_review_ready"
    assert plan.risk_floor["mandatory_files"] == ["tests/test_smoke.py"]
    assert "smoke" in plan.file_reasons["tests/test_smoke.py"]
    assert plan.shadow_result["mode"] == "deterministic_fallback"
    assert "tests/test_smoke.py" in plan.file_reasons
    assert "tests/test_opt.py" in plan.file_reasons
    assert plan.shadow_result.get("merged_into_approved", False) is False


def test_m24_resilience_corrupt_history_and_digest_binding(tmp_path, monkeypatch):
    from tools.orchestration import qa_platform, qa_rank

    proj = tmp_path / "proj"
    (proj / "tests").mkdir(parents=True)
    (proj / "tests/test_a.py").write_text("def test_a(): assert True\n", encoding="utf-8")
    qa_dir = proj / ".synapse/runtime/qa"
    qa_dir.mkdir(parents=True)
    (qa_dir / "history.sqlite3").write_bytes(b"corrupt-sqlite")

    e1 = qa_platform.explain_regression_scope(proj, ["tests"], [], candidate_sha="c1", selection_mode="full")
    e2 = qa_platform.explain_regression_scope(proj, ["tests"], [], candidate_sha="c2", selection_mode="full")
    assert e1["policy_digest"] != e2["policy_digest"]
    assert e1["shadow_result"]["fallback_to_deterministic"] is True
    assert e1["approved_scope"] == ["tests/test_a.py"]

    def _boom(*a, **kw):
        raise ValueError("corrupt shadow model")

    monkeypatch.setattr(qa_rank, "evaluate_shadow_ranking", _boom)
    e_err = qa_platform.explain_regression_scope(proj, ["tests"], [], candidate_sha="c3", selection_mode="full")
    assert e_err["shadow_result"]["fallback_to_deterministic"] is True
    assert e_err["shadow_result"]["fallback_reason"] == "history_unavailable"
    assert e_err["shadow_result"]["merged_into_approved"] is False


# ---------------------------------------------------------------------------
# M32: Shared cycle commands via bounded trusted worker
# ---------------------------------------------------------------------------


def test_m32_positive_cycle_lifecycle_and_request_id_idempotency(tmp_path):
    from dataclasses import FrozenInstanceError
    from desktop import qc_project
    from tools.orchestration import qa_cycle as qc

    proj = tmp_path / "proj-m32"
    proj.mkdir()

    # Start via worker with privileged fields supplied in request — none may leak in output!
    r_start = qc_project.project_worker({
        "op": "project-cycle-start",
        "project_root": str(proj),
        "cycle_id": "cyc32",
        "project": "shop",
        "candidate_sha": "a" * 40,
        "request_id": "req-start-1",
        "grant_digest": "SUPER_SECRET_GRANT_DIGEST",
        "secret": "SUPER_SECRET_VALUE",
        "scope_digest": "b" * 64,
    })
    assert r_start["ok"] is True
    assert r_start["status"] == "running"
    assert r_start["stage"] == "plan"
    assert r_start["cursor"] == 0
    assert r_start["cycle_id"] == "cyc32"
    assert r_start["candidate_sha"] == "a" * 40
    assert r_start["recoverable"] is True
    assert len(r_start["evidence_digest"]) == 64
    assert "SUPER_SECRET_GRANT_DIGEST" not in str(r_start)
    assert "SUPER_SECRET_VALUE" not in str(r_start)
    assert "grant_digest" not in r_start
    assert "scope_digest" not in r_start
    assert "secret" not in r_start

    # Repeating the exact same start request_id is strictly idempotent (zero duplicate start)
    r_dup = qc_project.project_worker({
        "op": "project-cycle-start",
        "project_root": str(proj),
        "cycle_id": "cyc32",
        "project": "shop",
        "candidate_sha": "a" * 40,
        "request_id": "req-start-1",
    })
    assert r_dup["ok"] is True
    assert r_dup["evidence_digest"] == r_start["evidence_digest"]
    assert r_dup["cursor"] == 0

    # Status, pause, and resume round-trip cleanly
    r_stat = qc_project.project_worker({
        "op": "project-cycle-status",
        "project_root": str(proj),
        "cycle_id": "cyc32",
    })
    assert r_stat["ok"] is True and r_stat["status"] == "running"

    r_pause = qc_project.project_worker({
        "op": "project-cycle-pause",
        "project_root": str(proj),
        "cycle_id": "cyc32",
        "request_id": "req-pause-1",
    })
    assert r_pause["ok"] is True and r_pause["status"] == "paused"

    # Repeated pause request_id stays idempotent
    r_pause_dup = qc_project.project_worker({
        "op": "project-cycle-pause",
        "project_root": str(proj),
        "cycle_id": "cyc32",
        "request_id": "req-pause-1",
    })
    assert r_pause_dup["ok"] is True and r_pause_dup["status"] == "paused"

    r_resume = qc_project.project_worker({
        "op": "project-cycle-resume",
        "project_root": str(proj),
        "cycle_id": "cyc32",
        "request_id": "req-res-1",
    })
    assert r_resume["ok"] is True and r_resume["status"] == "running"
    assert r_resume["cursor"] == 1 and r_resume["stage"] == "execute"

    # Frozen CycleView contract
    view = qc.cycle_command_status(proj, cycle_id="cyc32")
    assert isinstance(view, qc.CycleView)
    assert view.stage == "execute"
    with pytest.raises(FrozenInstanceError):
        view.status = "paused"  # type: ignore[misc]


def test_m32_negative_fake_root_stale_request_cancel_and_daemon_outage(tmp_path):
    from desktop import qc_project

    # Fake / nonexistent project root returns recoverable error (no crash)
    fake = qc_project.project_worker({
        "op": "project-cycle-start",
        "project_root": str(tmp_path / "does-not-exist"),
        "cycle_id": "c-fake",
        "candidate_sha": "c" * 40,
        "request_id": "r-fake",
    })
    assert fake["ok"] is False and fake["recoverable"] is True and fake["error"] == "invalid_project_root"

    # Relative project root returns recoverable error
    rel = qc_project.project_worker({
        "op": "project-cycle-status",
        "project_root": "relative/proj",
        "cycle_id": "c-rel",
    })
    assert rel["ok"] is False and rel["recoverable"] is True and rel["error"] == "invalid_project_root"

    # hub_python override denied
    proj = tmp_path / "proj-neg"
    proj.mkdir()
    inj = qc_project.project_worker({
        "op": "project-cycle-start",
        "project_root": str(proj),
        "cycle_id": "c-inj",
        "candidate_sha": "c" * 40,
        "request_id": "r-inj",
        "hub_python": "evil.exe",
    })
    assert inj["ok"] is False and inj["recoverable"] is True and inj["error"] == "invalid_project_root"

    # Cancelled review returns recoverable error and does NOT create cycle
    cancelled = qc_project.project_worker({
        "op": "project-cycle-start",
        "project_root": str(proj),
        "cycle_id": "c-cancel",
        "candidate_sha": "c" * 40,
        "request_id": "r-cancel",
        "cancelled": True,
    })
    assert cancelled["ok"] is False and cancelled["recoverable"] is True and cancelled["error"] == "review_cancelled"
    assert qc_project.project_worker({
        "op": "project-cycle-status",
        "project_root": str(proj),
        "cycle_id": "c-cancel",
    })["error"] == "unknown_cycle"

    # Daemon outage returns recoverable error across all operations
    out = qc_project.project_worker({
        "op": "project-cycle-start",
        "project_root": str(proj),
        "cycle_id": "c-down",
        "candidate_sha": "c" * 40,
        "request_id": "r-down",
        "daemon_available": False,
    })
    assert out["ok"] is False and out["recoverable"] is True and out["error"] == "daemon_unavailable"
    assert qc_project.project_worker({
        "op": "project-cycle-status", "project_root": str(proj), "cycle_id": "c-down", "daemon_available": False,
    })["error"] == "daemon_unavailable"
    assert qc_project.project_worker({
        "op": "project-cycle-pause", "project_root": str(proj), "cycle_id": "c-down", "request_id": "rp", "daemon_available": False,
    })["error"] == "daemon_unavailable"
    assert qc_project.project_worker({
        "op": "project-cycle-resume", "project_root": str(proj), "cycle_id": "c-down", "request_id": "rr", "daemon_available": False,
    })["error"] == "daemon_unavailable"

    # Reusing a request_id for a conflicting operation/cycle fails with stale_request_id
    ok = qc_project.project_worker({
        "op": "project-cycle-start",
        "project_root": str(proj),
        "cycle_id": "c-one",
        "candidate_sha": "d" * 40,
        "request_id": "shared-req",
    })
    assert ok["ok"] is True
    stale = qc_project.project_worker({
        "op": "project-cycle-start",
        "project_root": str(proj),
        "cycle_id": "c-two",
        "candidate_sha": "d" * 40,
        "request_id": "shared-req",
    })
    assert stale["ok"] is False and stale["recoverable"] is True and stale["error"] == "stale_request_id"


def test_m32_boundary_invalid_ids_duplicate_cycle_and_stage_cap(tmp_path):
    from tools.orchestration import qa_cycle as qc

    proj = tmp_path / "proj-bnd"
    proj.mkdir()

    # Blank / unsafe cycle_id, request_id, candidate_sha return recoverable error
    bad_id = qc.cycle_command_start(proj, cycle_id="", project="p", candidate_sha="a" * 40, request_id="r1")
    assert bad_id.status == "error" and bad_id.error == "invalid_cycle_request" and bad_id.recoverable is True
    bad_req = qc.cycle_command_start(proj, cycle_id="c1", project="p", candidate_sha="a" * 40, request_id="  ")
    assert bad_req.error == "invalid_cycle_request"
    bad_sha = qc.cycle_command_start(proj, cycle_id="c1", project="p", candidate_sha="", request_id="r1")
    assert bad_sha.error == "invalid_cycle_request"

    # Duplicate active cycle with new request_id returns cycle_already_exists
    v0 = qc.cycle_command_start(proj, cycle_id="c1", project="p", candidate_sha="a" * 40, request_id="r-init")
    assert v0.status == "running" and v0.cursor == 0
    dup = qc.cycle_command_start(proj, cycle_id="c1", project="p", candidate_sha="a" * 40, request_id="r-other")
    assert dup.status == "error" and dup.error == "cycle_already_exists"

    # Cancel during resume leaves cycle paused and recoverable
    paused = qc.cycle_command_pause(proj, cycle_id="c1", request_id="r-p1")
    assert paused.status == "paused"
    res_cancel = qc.cycle_command_resume(proj, cycle_id="c1", request_id="r-rc", cancelled=True)
    assert res_cancel.status == "error" and res_cancel.error == "review_cancelled"
    assert qc.cycle_command_status(proj, cycle_id="c1").status == "paused"

    # Pause/resume missing cycle returns unknown_cycle
    assert qc.cycle_command_pause(proj, cycle_id="nope", request_id="r-np").error == "unknown_cycle"
    assert qc.cycle_command_resume(proj, cycle_id="nope", request_id="r-nr").error == "unknown_cycle"

    # Cursor caps cleanly at final stage
    last = qc.cycle_command_start(proj, cycle_id="c-last", project="p", candidate_sha="e" * 40, stage=qc.CYCLE_STAGES[-1], request_id="rl-1")
    assert last.stage == qc.CYCLE_STAGES[-1]
    qc.cycle_command_pause(proj, cycle_id="c-last", request_id="rl-2")
    res_last = qc.cycle_command_resume(proj, cycle_id="c-last", request_id="rl-3")
    assert res_last.stage == qc.CYCLE_STAGES[-1] and res_last.cursor == len(qc.CYCLE_STAGES) - 1


def test_m32_resilience_cycle_view_serialization_and_restart_persistence(tmp_path):
    from desktop import qc_project
    from tools.orchestration import qa_cycle as qc

    proj = tmp_path / "proj-res"
    proj.mkdir()
    started = qc.cycle_command_start(proj, cycle_id="c-res", project="p", candidate_sha="caf\u00e9", request_id="rr-1")
    d = qc.cycle_view_to_dict(started)
    assert d["ok"] is True
    assert d["candidate_sha"] == "caf\u00e9"
    assert set(("ok", "candidate_sha", "evidence_digest", "status", "stage", "cycle_id", "cursor", "recoverable", "error", "request_id")) == set(d.keys())

    # Canonical digest is deterministic & Unicode-safe
    import hashlib
    import json
    raw_dig = hashlib.sha256(
        json.dumps(
            {
                "cycle_id": "c-res",
                "candidate_sha": "caf\u00e9",
                "status": "running",
                "stage": "plan",
                "cursor": 0,
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    ).hexdigest()
    assert started.evidence_digest == raw_dig

    # Error dict carries ok=False
    err_d = qc.cycle_view_to_dict(qc.cycle_command_status(proj, cycle_id="missing"))
    assert err_d["ok"] is False and err_d["error"] == "unknown_cycle" and err_d["recoverable"] is True

    # Worker status persists across calls and exposes no secret fields
    via_worker = qc_project.project_worker({
        "op": "project-cycle-status",
        "project_root": str(proj),
        "cycle_id": "c-res",
    })
    assert via_worker["ok"] is True and via_worker["candidate_sha"] == "caf\u00e9"
    assert via_worker["evidence_digest"] == raw_dig


def test_m41_positive_connector_preview_offline_and_dispatch_authorized(tmp_path):
    """M41 positive: preview makes zero network calls; confirmed dispatch returns DispatchReceipt."""
    import hashlib
    import json
    from desktop import qc_project

    proj = tmp_path / "proj-m41"
    proj.mkdir()
    body = {"title": "Payment crash café", "description": "Stack trace redacted"}
    preview = qc_project.project_worker({
        "op": "project-connector-preview",
        "project_root": str(proj),
        "adapter": "github",
        "operation": "create",
        "destination": "github:acme/qa",
        "account": "qa-bot",
        "candidate_sha": "sha-41",
        "evidence_digest": "e" * 64,
        "payload": body,
    })
    assert preview["status"] == "preview_only"
    assert preview["pending"] is False
    assert preview["candidate_sha"] == "sha-41"
    assert preview["evidence_digest"] == "e" * 64
    assert preview["reconcile_required"] is False
    assert qc_project.DispatchReceipt("c", "e", "s", False).reconcile_required is False
    with pytest.raises(Exception):
        qc_project.DispatchReceipt("c", "e", "s", False).status = "x"  # type: ignore[misc]
    expected_dig = hashlib.sha256(
        json.dumps(
            {"adapter": "github", "operation": "create", "destination": "github:acme/qa", "account": "qa-bot", "payload": body},
            sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        ).encode("utf-8")
    ).hexdigest()
    assert preview["payload_digest"] == expected_dig

    called: list[dict] = []

    def fake_adapter(req: dict) -> dict:
        called.append(req)
        return {"remote_id": "acme/qa#41", "status": "dispatched"}

    rcpt = qc_project._dispatch_connector_worker({
        "op": "project-connector-dispatch",
        "project_root": str(proj),
        "adapter": "github",
        "operation": "create",
        "destination": "github:acme/qa",
        "account": "qa-bot",
        "candidate_sha": "sha-41",
        "evidence_digest": "e" * 64,
        "confirmed": True,
        "payload_digest": expected_dig,
        "payload": body,
    }, adapter_fn=fake_adapter)
    assert isinstance(rcpt, qc_project.DispatchReceipt)
    assert rcpt.status == "dispatched"
    assert rcpt.remote_id == "acme/qa#41"
    assert rcpt.pending is False
    assert rcpt.reconcile_required is False
    assert len(called) == 1

    # Status and withdraw ops
    st = qc_project.project_worker({
        "op": "project-connector-status",
        "project_root": str(proj),
        "payload_digest": expected_dig,
    })
    assert st["status"] == "dispatched" and st["remote_id"] == "acme/qa#41"


def test_m41_negative_grant_refusal_substitution_and_credential_in_payload(tmp_path):
    """M41 negative: missing consent, payload substitution, unknown adapter, or raw credential rejected."""
    from desktop import qc_project

    proj = tmp_path / "proj-m41-neg"
    proj.mkdir()
    body = {"title": "Bug", "description": "Clean"}
    preview = qc_project.project_worker({
        "op": "project-connector-preview",
        "project_root": str(proj),
        "adapter": "jira",
        "operation": "create",
        "destination": "jira:DEMO",
        "account": "qa-bot",
        "payload": body,
    })
    # Missing consent
    denied = qc_project.project_worker({
        "op": "project-connector-dispatch",
        "project_root": str(proj),
        "adapter": "jira",
        "operation": "create",
        "destination": "jira:DEMO",
        "account": "qa-bot",
        "confirmed": False,
        "payload_digest": preview["payload_digest"],
        "payload": body,
    })
    assert denied["status"] == "denied" and denied["reason"] == "consent_required"

    # Payload substitution rejected
    sub = qc_project.project_worker({
        "op": "project-connector-dispatch",
        "project_root": str(proj),
        "adapter": "jira",
        "operation": "create",
        "destination": "jira:DEMO",
        "account": "qa-bot",
        "confirmed": True,
        "payload_digest": preview["payload_digest"],
        "payload": {"title": "Tampered!", "description": "Clean"},
    })
    assert sub["status"] == "rejected" and sub["reason"] == "payload_digest_mismatch"

    # Raw credentials in payload rejected (adapter resolves creds outside offline vault)
    for key in ("token", "api_token", "password", "secret", "pat"):
        cred_body = {"title": "Bug", key: "raw-val"}
        cred_prev = qc_project.project_worker({
            "op": "project-connector-preview",
            "project_root": str(proj),
            "adapter": "jira",
            "operation": "create",
            "destination": "jira:DEMO",
            "account": "qa-bot",
            "payload": cred_body,
        })
        assert cred_prev["status"] == "rejected" and cred_prev["reason"] == "credentials_forbidden_in_payload"

    # Disallowed adapter rejected
    bad_ad = qc_project.project_worker({
        "op": "project-connector-preview",
        "project_root": str(proj),
        "adapter": "evil",
        "operation": "create",
        "destination": "evil:x",
        "account": "qa-bot",
        "payload": body,
    })
    assert bad_ad["status"] == "rejected" and bad_ad["reason"] == "unsupported_adapter"


def test_m41_boundary_post_dispatch_cancellation_and_withdraw(tmp_path):
    """M41 boundary: cancellation after dispatch marks pending=True and reconcile_required=True; withdraw works."""
    from desktop import qc_project

    proj = tmp_path / "proj-m41-bnd"
    proj.mkdir()
    body = {"title": "Timeout test"}
    preview = qc_project.project_worker({
        "op": "project-connector-preview",
        "project_root": str(proj),
        "adapter": "gitlab",
        "operation": "create",
        "destination": "gitlab:gl.local/a/b",
        "account": "qa-bot",
        "payload": body,
    })

    def cancel_after_send(_req: dict) -> dict:
        raise TimeoutError("cancelled after dispatch")

    cancelled = qc_project._dispatch_connector_worker({
        "op": "project-connector-dispatch",
        "project_root": str(proj),
        "adapter": "gitlab",
        "operation": "create",
        "destination": "gitlab:gl.local/a/b",
        "account": "qa-bot",
        "confirmed": True,
        "payload_digest": preview["payload_digest"],
        "payload": body,
    }, adapter_fn=cancel_after_send)
    assert cancelled.status == "reconcile_required"
    assert cancelled.pending is True
    assert cancelled.reconcile_required is True

    # Withdraw queued/pending dispatch cleanly
    wd = qc_project.project_worker({
        "op": "project-connector-withdraw",
        "project_root": str(proj),
        "payload_digest": preview["payload_digest"],
    })
    assert wd["status"] == "withdrawn" and wd["pending"] is False


def test_m41_resilience_invalid_root_and_hub_python_injection_rejected(tmp_path):
    """M41 resilience: fake root or hub_python injection returns recoverable error dict."""
    from desktop import qc_project

    proj = tmp_path / "proj-m41-res"
    proj.mkdir()
    r1 = qc_project.project_worker({"op": "project-connector-preview", "project_root": "relative/bad"})
    assert r1["status"] == "rejected" and r1["reason"] == "invalid_project_root" and r1["pending"] is False
    # Nested credential inside list rejected
    nested = qc_project.project_worker({
        "op": "project-connector-preview",
        "project_root": str(proj),
        "adapter": "jira",
        "operation": "create",
        "destination": "jira:DEMO",
        "account": "qa-bot",
        "payload": {"items": [{"secret": "nested-val"}]},
    })
    assert nested["status"] == "rejected" and nested["reason"] == "credentials_forbidden_in_payload"
    r2 = qc_project.project_worker({"op": "project-connector-preview", "project_root": str(proj), "hub_python": "/evil/python"})
    assert r2["status"] == "rejected" and r2["reason"] == "invalid_project_root"
    r3 = qc_project.project_worker({"op": "project-connector-status", "project_root": str(proj), "payload_digest": "missing"})
    assert r3["status"] == "not_found"


def test_m48_positive_network_status_review_and_authorized_scope(tmp_path):
    """M48 positive: clean metadata projected, offline review allowed, ALLOW+network grant opens scope."""
    from desktop import qc_project
    from tools.orchestration import network_client as ncli
    from tools.orchestration import network_policy as np_mod

    proj = tmp_path / "proj-m48"
    proj.mkdir()
    pol = np_mod.SharingPolicy("community", True, True, 1, "repo-101", "github")
    scope = ncli.project_network_status(
        candidate_sha="sha-48",
        evidence_digest="e" * 64,
        policy=pol,
        trial_verdict="ALLOW",
        metadata={"domain": "web_pom", "token": "TOP_SECRET", "nested": {"password": "pw", "ok": 1}},
    )
    assert isinstance(scope, ncli.NetworkScope)
    default_scope = ncli.NetworkScope("c", "e", "hold_offline_only", False)
    assert default_scope.receive_enabled is False
    assert default_scope.contribute_enabled is False
    assert default_scope.disabled is False
    with pytest.raises(FrozenInstanceError):
        scope.opt_in = False  # type: ignore[misc]
    assert scope.opt_in is True
    assert scope.status == "ready"
    assert scope.receive_enabled is True
    assert scope.contribute_enabled is True
    assert "TOP_SECRET" not in str(scope.metadata)
    assert "pw" not in str(scope.metadata)
    assert scope.metadata["domain"] == "web_pom"
    assert scope.metadata["nested"] == {"ok": 1}

    # Receive-only policy stays opt_in=True; disabled or managed_disabled shuts off cleanly; HOLD disables both directions
    ro_scope = ncli.project_network_status(
        candidate_sha="sha-ro",
        evidence_digest="e" * 64,
        policy=np_mod.SharingPolicy("community", True, False, 1, "repo-101", "github"),
        trial_verdict="ALLOW",
    )
    assert ro_scope.opt_in is True and ro_scope.receive_enabled is True and ro_scope.contribute_enabled is False
    dis_scope = ncli.project_network_status(
        candidate_sha="sha-dis",
        evidence_digest="e" * 64,
        policy=pol,
        trial_verdict="ALLOW",
        disabled=True,
    )
    assert dis_scope.status == "disabled" and dis_scope.opt_in is False
    assert dis_scope.receive_enabled is False and dis_scope.contribute_enabled is False and dis_scope.disabled is True
    mdis_scope = ncli.project_network_status(
        candidate_sha="sha-mdis",
        evidence_digest="e" * 64,
        policy=np_mod.SharingPolicy("community", True, True, 1, "repo-101", "github", managed_disabled=True),
        trial_verdict="ALLOW",
        disabled=False,
    )
    assert mdis_scope.status == "disabled" and mdis_scope.disabled is True and mdis_scope.opt_in is False
    hold_scope = ncli.project_network_status(
        candidate_sha="sha-h",
        evidence_digest="e" * 64,
        policy=pol,
        trial_verdict="HOLD",
    )
    assert hold_scope.status == "hold_offline_only" and hold_scope.opt_in is False
    assert hold_scope.receive_enabled is False and hold_scope.contribute_enabled is False and hold_scope.disabled is False

    rev = qc_project.project_worker({
        "op": "project-network-review",
        "project_root": str(proj),
        "candidate_sha": "sha-48",
        "evidence_digest": "e" * 64,
        "metadata": {"domain": "web_pom", "secret": "HIDE_ME", "api_key": "k-1"},
    })
    assert rev["status"] == "preview_only"
    assert rev["opt_in"] is False
    assert rev["candidate_sha"] == "sha-48"
    assert rev["evidence_digest"] == "e" * 64
    assert "HIDE_ME" not in str(rev)
    assert "k-1" not in str(rev)
    assert rev["metadata"]["domain"] == "web_pom"

    allowed_pull = qc_project.project_worker({
        "op": "project-network-pull",
        "project_root": str(proj),
        "candidate_sha": "sha-48",
        "evidence_digest": "e" * 64,
        "grant_kind": "network",
        "confirmed": True,
        "trial_verdict": "ALLOW",
    })
    assert allowed_pull["status"] == "ready"
    assert allowed_pull["opt_in"] is True
    assert allowed_pull["receive_enabled"] is True
    assert allowed_pull["contribute_enabled"] is False


def test_m48_negative_tracker_connector_ai_grants_cannot_authorize_network(tmp_path):
    """M48 negative: connector/tracker/ai/missing grants are denied; HOLD blocks live traffic."""
    from desktop import qc_project

    proj = tmp_path / "proj-m48-neg"
    proj.mkdir()
    for bad_grant in ("connector", "tracker", "ai", "", None):
        res = qc_project.project_worker({
            "op": "project-network-contribute",
            "project_root": str(proj),
            "candidate_sha": "sha-48",
            "evidence_digest": "e" * 64,
            "grant_kind": bad_grant,
            "confirmed": True,
            "trial_verdict": "ALLOW",
        })
        assert res["status"] == "denied"
        assert res["opt_in"] is False
        assert res["reason"] == "network_grant_required"

    # Unconfirmed network grant also denied
    unconf = qc_project.project_worker({
        "op": "project-network-pull",
        "project_root": str(proj),
        "grant_kind": "network",
        "confirmed": False,
        "trial_verdict": "ALLOW",
    })
    assert unconf["status"] == "denied" and unconf["reason"] == "network_grant_required"

    # HOLD blocks live transfer even with valid network grant
    held = qc_project.project_worker({
        "op": "project-network-contribute",
        "project_root": str(proj),
        "grant_kind": "network",
        "confirmed": True,
        "trial_verdict": "HOLD",
    })
    assert held["status"] == "hold_offline_only"
    assert held["opt_in"] is False
    assert held["reason"] == "trial_hold_offline_only"

    # Reviewed offline fixture pull allowed under HOLD
    fix = qc_project.project_worker({
        "op": "project-network-pull",
        "project_root": str(proj),
        "grant_kind": "network",
        "confirmed": True,
        "trial_verdict": "HOLD",
        "offline_fixture": True,
    })
    assert fix["status"] == "preview_only"
    assert fix["opt_in"] is False
    assert fix["reason"] == "offline_fixture_only"


def test_m48_boundary_no_route_cancelled_cache_expired_stale_card_and_disable(tmp_path):
    """M48 boundary: transport/cache edge states return clean status; disable persists across calls."""
    from desktop import qc_project

    proj = tmp_path / "proj-m48-bnd"
    proj.mkdir()
    for flag, exp_status in (
        ("no_route", "no_route"),
        ("cancelled", "cancelled"),
        ("cache_expired", "cache_expired"),
        ("stale_card", "stale_card"),
    ):
        res = qc_project.project_worker({
            "op": "project-network-pull",
            "project_root": str(proj),
            "grant_kind": "network",
            "confirmed": True,
            "trial_verdict": "ALLOW",
            flag: True,
        })
        assert res["status"] == exp_status
        assert res["opt_in"] is False

    wd = qc_project.project_worker({
        "op": "project-network-withdraw",
        "project_root": str(proj),
        "grant_kind": "network",
        "confirmed": True,
    })
    assert wd["status"] == "withdrawn" and wd["opt_in"] is False

    dis = qc_project.project_worker({
        "op": "project-network-disable",
        "project_root": str(proj),
        "candidate_sha": "sha-48",
        "evidence_digest": "e" * 64,
    })
    assert dis["status"] == "disabled" and dis["disabled"] is True and dis["opt_in"] is False
    assert dis["candidate_sha"] == "sha-48" and dis["evidence_digest"] == "e" * 64
    scope_file = proj / ".synapse" / "runtime" / "network_scope.json"
    assert scope_file.is_file()
    import json
    assert json.loads(scope_file.read_text(encoding="utf-8")) == {"disabled": True}

    # Subsequent pull/contribute remain blocked after disable
    blocked = qc_project.project_worker({
        "op": "project-network-pull",
        "project_root": str(proj),
        "grant_kind": "network",
        "confirmed": True,
        "trial_verdict": "ALLOW",
    })
    assert blocked["status"] == "disabled" and blocked["disabled"] is True and blocked["opt_in"] is False

    # Corrupt network_scope.json fails closed as disabled
    scope_file.write_text("{corrupt", encoding="utf-8")
    corrupt_st = qc_project.project_worker({"op": "project-network-status", "project_root": str(proj)})
    assert corrupt_st["status"] == "disabled" and corrupt_st["disabled"] is True and corrupt_st["opt_in"] is False


def test_m48_resilience_invalid_root_hub_python_and_private_default_status(tmp_path):
    """M48 resilience: invalid root/hub_python denied; default status holds offline with opt_in=False."""
    from desktop import qc_project

    proj = tmp_path / "proj-m48-res"
    proj.mkdir()
    r1 = qc_project.project_worker({"op": "project-network-status", "project_root": "relative/bad", "candidate_sha": "c1", "evidence_digest": "d1"})
    assert r1["status"] == "denied" and r1["reason"] == "invalid_project_root" and r1["opt_in"] is False
    assert r1["candidate_sha"] == "c1" and r1["evidence_digest"] == "d1"
    r_missing = qc_project.project_worker({"op": "project-network-status", "project_root": str(tmp_path / "no-such-dir")})
    assert r_missing["status"] == "denied" and r_missing["reason"] == "invalid_project_root" and r_missing["opt_in"] is False
    r2 = qc_project.project_worker({"op": "project-network-status", "project_root": str(proj), "hub_python": "evil"})
    assert r2["status"] == "denied" and r2["reason"] == "invalid_project_root" and r2["opt_in"] is False
    st = qc_project.project_worker({"op": "project-network-status", "project_root": str(proj)})
    assert st["status"] == "hold_offline_only"
    assert st["opt_in"] is False
    assert st["disabled"] is False
    bad_op = qc_project.project_worker({"op": "project-network-unknown", "project_root": str(proj)})
    assert bad_op["status"] == "denied" and bad_op["reason"] == "unsupported_operation" and bad_op["opt_in"] is False
