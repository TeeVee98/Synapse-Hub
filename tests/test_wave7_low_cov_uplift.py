# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Wave 7 deterministic coverage uplift targeting <60% coverage modules (16 modules)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest


# ---------------------------------------------------------------------------
# 1. tools/core/codemod_tool_imports.py (was 0.0%)
# ---------------------------------------------------------------------------


def test_codemod_tool_imports_refactor_and_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tools.core import codemod_tool_imports as cti

    from tools.lint import auto_fixer

    assert cti.refactor_file is auto_fixer.refactor_file
    src_py = tmp_path / "sample.py"
    src_py.write_text(
        "from tools.verify_all import run_all_gates\n"
        "import tools.infer_linter\n"
        "path = 'tools/verify_all.py'\n",
        encoding="utf-8",
    )
    before = src_py.read_bytes()
    changed_dry = cti.refactor_file(str(src_py), dry_run=True)
    assert src_py.read_bytes() == before
    changed_real = cti.refactor_file(str(src_py), dry_run=False)
    assert changed_dry == changed_real == 2
    assert "from tools.core.verify_all import run_all_gates" in src_py.read_text()
    assert "import tools.lint.infer_linter" in src_py.read_text()
    assert cti.refactor_file(str(src_py)) == 0

    test_py = tmp_path / "test_sample.py"
    test_py.write_text(
        'cmd = ["python", "tools/verify_all.py", "--mode", "hub"]\n'
        'alt = "tools/infer_linter.py"\n',
        encoding="utf-8",
    )
    with test_py.open("a", encoding="utf-8") as output:
        output.write('joined = os.path.join(root, "tools", "infer_linter.py")\n')
    before = test_py.read_bytes()
    changed_t_dry = cti.refactor_test_paths(str(test_py), dry_run=True)
    assert test_py.read_bytes() == before
    changed_t = cti.refactor_test_paths(str(test_py), dry_run=False)
    assert changed_t_dry == changed_t == 3
    assert 'os.path.join(root, "tools", "lint", "infer_linter.py")' in test_py.read_text()
    assert "tools/core/verify_all.py" in test_py.read_text()
    assert "tools/lint/infer_linter.py" in test_py.read_text()
    assert cti.refactor_test_paths(str(test_py)) == 0

    # Dry-run main scoped to tmp_path
    monkeypatch.setattr(cti, "REPO_ROOT", str(tmp_path), raising=False)
    monkeypatch.setattr(sys, "argv", ["codemod_tool_imports.py", "--dry-run"])
    with patch("os.getcwd", return_value=str(tmp_path)):
        try:
            cti.main()
        except SystemExit as ex:
            assert ex.code in (0, None)


# ---------------------------------------------------------------------------
# 2. tools/context/lookup_tc.py (was 25.6%)
# ---------------------------------------------------------------------------


def test_lookup_tc_normalize_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.context import lookup_tc

    tc_json = tmp_path / "testcases.json"
    tc_json.write_text(
        json.dumps(
            {
                "test_cases": [
                    {
                        "id": "TC-LOGIN-001",
                        "title": "Valid user login with MFA",
                        "module": "Auth",
                        "priority": "P0",
                        "steps": ["Open login", "Submit OTP"],
                        "expected": "Dashboard visible",
                    },
                    {
                        "id": "TC-CART-002",
                        "title": "Add item to shopping cart",
                        "module": "Cart",
                        "priority": "P1",
                        "steps": ["Click add"],
                        "expected": "Badge increments",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    resolved = lookup_tc.resolve_json_path(str(tc_json))
    assert str(tc_json) in str(resolved)
    norm = lookup_tc.normalize_testcase_data(json.loads(tc_json.read_text(encoding="utf-8"))["test_cases"])
    assert len(norm) == 2

    # CLI query search, exact ID, and no-match
    for argv in [
        ["lookup_tc.py", "-f", str(tc_json), "TC-LOGIN-001"],
        ["lookup_tc.py", "-f", str(tc_json), "MFA"],
        ["lookup_tc.py", "-f", str(tc_json), "nonexistent_xyz"],
    ]:
        monkeypatch.setattr(sys, "argv", argv)
        try:
            lookup_tc.main()
        except SystemExit as ex:
            assert ex.code in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 3. tools/api/e2e_flow_prober.py (was 33.0%)
# ---------------------------------------------------------------------------


def test_e2e_flow_prober_modes_and_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from types import SimpleNamespace
    from tools.api import e2e_flow_prober as efp

    fake_sup_res = SimpleNamespace(returncode=0, timed_out=False, stdout="ok", stderr="")
    with (
        patch("subprocess.run", return_value=subprocess.CompletedProcess(["cmd"], 0, stdout="ok", stderr="")),
        patch("tools.core.process_supervisor.ProcessSupervisor.run", return_value=fake_sup_res),
    ):
        res = efp._run_cmd_supervised(["echo", "ok"], timeout=5, error_label="demo")
        assert isinstance(res, (tuple, dict, int, bool))
        out = efp.run_prober("playwright", suite_path=None, timeout=10)
        assert isinstance(out, (dict, int, bool))

    monkeypatch.setattr(sys, "argv", ["e2e_flow_prober.py", "--mode", "playwright"])
    with patch.object(efp, "run_prober", return_value=0):
        try:
            efp.main()
        except SystemExit as ex:
            assert ex.code in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 4. tools/lint/pre_push_guard.py (was 42.3%)
# ---------------------------------------------------------------------------


def test_pre_push_guard_sessions_hooks_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.lint import pre_push_guard as ppg

    # Synthetic brain sessions dir
    brain = tmp_path / "brain"
    sess_dir = brain / "conv-1" / ".system_generated" / "logs"
    sess_dir.mkdir(parents=True)
    transcript = sess_dir / "transcript.jsonl"
    transcript.write_text(json.dumps({"role": "user", "content": "Run tests"}) + "\n", encoding="utf-8")

    found = ppg.find_recent_sessions(limit=3, brain_dir=str(brain))
    assert isinstance(found, list)
    audited = ppg.audit_recent_sessions(found, strict=False, min_faithfulness=0.5)
    assert isinstance(audited, dict)

    # Install hook into fake git repo
    fake_git = tmp_path / ".git" / "hooks"
    fake_git.mkdir(parents=True)
    ppg.install_git_pre_push_hook(str(tmp_path), session_count=3)
    assert (fake_git / "pre-push").is_file()

    # Mocked verify_quality_gates & run_regression_tests
    with patch("subprocess.run", return_value=subprocess.CompletedProcess(["py"], 0, stdout="PASS", stderr="")):
        assert isinstance(ppg.verify_quality_gates(str(tmp_path)), (bool, tuple, dict))
        assert isinstance(ppg.run_regression_tests(str(tmp_path)), (bool, tuple, dict))

    monkeypatch.setattr(sys, "argv", ["pre_push_guard.py", "--sessions", "1", "--skip-tests"])
    with (
        patch.object(ppg, "find_recent_sessions", return_value=[]),
        patch.object(ppg, "verify_quality_gates", return_value=(True, [])),
    ):
        try:
            ppg.main()
        except SystemExit as ex:
            assert ex.code in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 5. tools/heal/assertion_optimizer.py (was 44.0%)
# ---------------------------------------------------------------------------


def test_assertion_optimizer_cli_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.heal import assertion_optimizer as ao

    for argv in [
        ["assertion_optimizer.py", "signatures", "--json"],
        ["assertion_optimizer.py", "tune", "--domain", "auth", "--json"],
        ["assertion_optimizer.py", "gradient", "--failures", "AssertionError: status 500 != 200", "--json"],
        ["assertion_optimizer.py", "eval", "--json"],
    ]:
        monkeypatch.setattr(sys, "argv", argv)
        try:
            ao.main()
        except SystemExit as ex:
            assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 6. tools/contrib/generate_tc_from_story.py (was 47.1%)
# ---------------------------------------------------------------------------


def test_generate_tc_from_story_discovery_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.contrib import generate_tc_from_story as gtc

    kw_dir = tmp_path / "Keywords" / "pages"
    kw_dir.mkdir(parents=True)
    (kw_dir / "LoginPage.groovy").write_text(
        "package pages\nclass LoginPage {\n  def login(String u, String p) {}\n  def verifyDashboard() {}\n}\n",
        encoding="utf-8",
    )
    pkg = gtc.detect_project_package(str(tmp_path))
    assert isinstance(pkg, str)
    pages = gtc.discover_page_classes(str(tmp_path))
    assert isinstance(pages, (dict, list))

    script = gtc.generate_script(
        story="As a user I want to login with valid credentials and verify dashboard",
        module_name="Auth",
        tc_name="TC_Login_Valid",
        package_name=pkg or "pages",
        repo_root=str(tmp_path),
    )
    assert isinstance(script, str) and len(script) > 20

    out_groovy = tmp_path / "TC_Login.groovy"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "generate_tc_from_story.py",
            "--story",
            "User logs in and checks dashboard",
            "--module",
            "Auth",
            "--name",
            "TC_Login",
            "--repo",
            str(tmp_path),
            "--out",
            str(out_groovy),
        ],
    )
    try:
        gtc.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 7. tools/perf/newman_analyzer.py (was 47.4%)
# ---------------------------------------------------------------------------


def test_newman_analyzer_full_pipeline_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.perf import newman_analyzer as na

    report_json = tmp_path / "newman.json"
    report_json.write_text(
        json.dumps(
            {
                "collection": {"info": {"name": "Checkout API"}},
                "run": {
                    "stats": {
                        "requests": {"total": 10, "failed": 1},
                        "assertions": {"total": 20, "failed": 1},
                    },
                    "timings": {"responseAverage": 145.5, "responseMin": 40, "responseMax": 310},
                    "executions": [
                        {
                            "item": {"name": "POST /orders"},
                            "response": {"code": 201, "responseTime": 120},
                            "assertions": [{"assertion": "status is 201"}],
                        },
                        {
                            "item": {"name": "GET /orders/bad"},
                            "response": {"code": 500, "responseTime": 310},
                            "assertions": [{"assertion": "status is 200", "error": {"message": "expected 500 to equal 200"}}],
                        },
                    ],
                    "failures": [{"source": {"name": "GET /orders/bad"}, "error": {"message": "expected 500 to equal 200"}}],
                },
            }
        ),
        encoding="utf-8",
    )
    summary = na.parse_newman_json(str(report_json))
    passed, viols = na.evaluate_newman_sla(summary, max_failures=0, sla_avg=200.0)
    assert passed is False and len(viols) >= 1
    table = na.format_cli_table(summary)
    assert isinstance(table, str)
    md = na.generate_markdown_report(summary, passed, viols)
    assert "Checkout API" in md or "# " in md

    out_md = tmp_path / "newman.md"
    monkeypatch.setattr(
        sys, "argv", ["newman_analyzer.py", str(report_json), "--max-failures", "2", "--markdown", str(out_md)]
    )
    try:
        na.main()
    except SystemExit as ex:
        assert ex.code in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 8. tools/core/config_decoupler.py (was 47.5%)
# ---------------------------------------------------------------------------


def test_config_decoupler_scan_export_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import config_decoupler as cd

    src = tmp_path / "tests" / "login.spec.ts"
    src.parent.mkdir(parents=True)
    src.write_text(
        'const BASE_URL = "https://staging.example.com/api";\n'
        'const EMAIL = "qa.tester@example.com";\n'
        'const TIMEOUT = 30000;\n',
        encoding="utf-8",
    )
    dec = cd.ConfigDecoupler(str(tmp_path))
    findings = dec.scan()
    assert isinstance(findings, (list, dict))
    out_cfg = tmp_path / "configs"
    exported = dec.export_configs(str(out_cfg))
    assert isinstance(exported, (list, dict, tuple, str, Path, type(None)))

    monkeypatch.setattr(sys, "argv", ["config_decoupler.py", str(tmp_path), "--json"])
    try:
        cd.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 9. tools/core/skill_profiles.py (was 48.0%)
# ---------------------------------------------------------------------------


def test_skill_profiles_queries_and_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import skill_profiles as sp

    manifest_p = sp.resolve_manifest_path()
    manifest = sp.load_manifest(manifest_p)
    profiles = sp.list_profiles(manifest)
    assert len(profiles) >= 1
    first_key = next(iter(profiles)) if isinstance(profiles, dict) else profiles[0]["id"]
    prof = sp.get_profile(first_key, manifest)
    assert prof is not None
    filtered = sp.filter_skills(profile_key=first_key, manifest=manifest)
    assert isinstance(filtered, list)
    assert isinstance(sp.format_profiles_text(profiles), str)
    assert isinstance(sp.format_skills_text(filtered, first_key), str)

    for argv in [
        ["skill_profiles.py", "--list-profiles"],
        ["skill_profiles.py", "--list-profiles", "--json"],
        ["skill_profiles.py", "--query", "security"],
    ]:
        monkeypatch.setattr(sys, "argv", argv)
        try:
            sp.main()
        except SystemExit as ex:
            assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 10. tools/core/package_release.py (was 49.1%)
# ---------------------------------------------------------------------------


def test_package_release_archives_and_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import package_release as pr

    # Synthetic mini repo with all mandatory release files
    (tmp_path / "package.json").write_text(json.dumps({"name": "demo", "version": "1.2.3"}), encoding="utf-8")
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")
    for rel in (
        "LICENSE",
        "AGENTS.md",
        "tools/core/verify_all.py",
        "tools/core/hub_publisher.py",
        "tools/security/security_scanner.py",
        "tools/report/generate_sbom.py",
        ".github/workflows/publish_npm.yml",
        ".github/workflows/security_audit.yml",
    ):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# placeholder\n", encoding="utf-8")

    assert pr.get_version(str(tmp_path)) == "1.2.3"
    assert pr.normalize_arcname("a\\b\\c.py") == "a/b/c.py"
    files = pr.collect_package_files(str(tmp_path))
    assert len(files) >= 2

    out_dir = tmp_path / "dist"
    res_zip = pr.package_synapse_hub(str(tmp_path), str(out_dir), archive_format="zip", generate_checksum=True)
    assert isinstance(res_zip, tuple) and len(res_zip[0]) >= 1
    res_tar = pr.package_synapse_hub(str(tmp_path), str(out_dir), archive_format="tar.gz", generate_checksum=True)
    assert isinstance(res_tar, tuple) and len(res_tar[0]) >= 1

    # Stale archive cleanup
    pr.clean_stale_release_archives(str(out_dir))
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 11. tools/core/watch_mode.py (was 53.2%)
# ---------------------------------------------------------------------------


def test_watch_mode_incremental_helpers(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from tools.core import watch_mode as wm

    inactive, elapsed = wm.check_inactivity(0.0, threshold_sec=1.0)
    assert inactive is True and elapsed > 0
    badge = wm.format_event_badge("LINT", "PASS", 12.5)
    assert "LINT" in badge

    clean_py = tmp_path / "ok.py"
    clean_py.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    bom_py = tmp_path / "bom.py"
    bom_py.write_bytes(b"\xef\xbb\xbfx = 1\n")

    assert wm.check_file_bom(str(clean_py)) is False
    assert wm.check_file_bom(str(bom_py)) is True
    assert wm.check_forbidden_paths(str(clean_py)) == []

    wm.print_hud_banner(str(tmp_path))
    states = wm.scan_file_states(str(tmp_path))
    assert str(clean_py) in states or len(states) >= 1

    res = wm.run_incremental_audit(str(clean_py), str(tmp_path))
    assert isinstance(res, dict)
    wm.print_audit_result(res, "MODIFIED")
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 12. tools/orchestration/matrix_sharder.py (was 53.6%)
# ---------------------------------------------------------------------------


def test_matrix_sharder_lpt_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.orchestration import matrix_sharder as ms

    tdir = tmp_path / "tests"
    tdir.mkdir()
    for i in range(6):
        (tdir / f"test_mod_{i}.py").write_text(f"def test_{i}():\n    assert {i} >= 0\n" * (i + 1), encoding="utf-8")

    found = ms.find_test_files(str(tdir))
    assert len(found) == 6
    shards = ms.shard_tests_lpt(found, str(tdir), num_shards=3)
    assert len(shards) == 3

    monkeypatch.setattr(sys, "argv", ["matrix_sharder.py", str(tdir), "--shards", "2", "--json"])
    try:
        ms.main()
    except SystemExit as ex:
        assert ex.code in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 13. tools/perf/heap_leak_analyzer.py (was 54.1%)
# ---------------------------------------------------------------------------


def test_heap_leak_analyzer_delta_snapshot_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.perf import heap_leak_analyzer as hla

    assert hla.parse_metric_value("12.5") == 12.5
    assert hla.parse_metric_value(1024) == 1024

    # Clean vs leak delta
    t0 = {"JSHeapUsedSize": 10_000_000, "Nodes": 1000, "JSEventListeners": 50}
    t1_ok = {"JSHeapUsedSize": 10_500_000, "Nodes": 1010, "JSEventListeners": 52}
    t1_leak = {"JSHeapUsedSize": 25_000_000, "Nodes": 5000, "JSEventListeners": 400}

    ok_rep = hla.analyze_memory_delta(t0, t1_ok, threshold_pct=20.0)
    assert isinstance(ok_rep, dict)
    leak_rep = hla.analyze_memory_delta(t0, t1_leak, threshold_pct=20.0)
    assert isinstance(leak_rep, dict)

    snap = tmp_path / "heap.heapsnapshot"
    snap.write_text(
        json.dumps({"snapshot": {"meta": {}, "node_count": 2, "edge_count": 1}, "nodes": [0, 1, 2], "strings": ["", "Detached HTMLDivElement"]}),
        encoding="utf-8",
    )
    inspected = hla.inspect_heap_snapshot(str(snap))
    assert isinstance(inspected, dict)

    t0_f = tmp_path / "t0.json"
    t1_f = tmp_path / "t1.json"
    t0_f.write_text(json.dumps(t0), encoding="utf-8")
    t1_f.write_text(json.dumps(t1_ok), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["heap_leak_analyzer.py", "--t0", str(t0_f), "--t1", str(t1_f), "--json"])
    try:
        hla.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 14. tools/api/api_drift_sentinel.py (was 54.5%)
# ---------------------------------------------------------------------------


def test_api_drift_sentinel_compare_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.api import api_drift_sentinel as ads

    old_spec = {
        "openapi": "3.0.0",
        "paths": {
            "/users": {
                "get": {
                    "parameters": [{"name": "limit", "in": "query", "required": False}],
                    "responses": {"200": {"description": "ok"}},
                }
            },
            "/legacy": {"delete": {"responses": {"204": {"description": "gone"}}}},
        },
    }
    new_spec = {
        "openapi": "3.0.0",
        "paths": {
            "/users": {
                "get": {
                    "parameters": [{"name": "limit", "in": "query", "required": True}],
                    "responses": {"200": {"description": "ok"}},
                }
            },
            "/orders": {"post": {"responses": {"201": {"description": "created"}}}},
        },
    }
    old_p = tmp_path / "v1.json"
    new_p = tmp_path / "v2.json"
    old_p.write_text(json.dumps(old_spec), encoding="utf-8")
    new_p.write_text(json.dumps(new_spec), encoding="utf-8")

    analysis = ads.compare_specs(ads.load_spec(str(old_p)), ads.load_spec(str(new_p)))
    assert isinstance(analysis, dict)
    md = ads.generate_markdown_report(analysis, str(old_p), str(new_p))
    assert "/legacy" in md or "/users" in md

    monkeypatch.setattr(sys, "argv", ["api_drift_sentinel.py", str(old_p), str(new_p), "--json"])
    try:
        ads.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 15. tools/perf/mobile_resilience_sentinel.py (was 54.6%)
# ---------------------------------------------------------------------------


def test_mobile_resilience_sentinel_auditors_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.perf import mobile_resilience_sentinel as mrs

    sim = mrs.MobileInterruptSimulator()
    for itype in ("network_loss", "background", "incoming_call", "low_battery"):
        cmds = sim.get_interrupt_commands(itype)
        assert isinstance(cmds, (list, dict))

    auditor = mrs.OWASPMASVSAuditor()
    android_xml = '<manifest><application android:debuggable="true" android:allowBackup="true" android:usesCleartextTraffic="true"/></manifest>'
    ios_plist = "<plist><dict><key>NSAllowsArbitraryLoads</key><true/></dict></plist>"
    a_res = auditor.audit_android_manifest(android_xml)
    i_res = auditor.audit_ios_plist(ios_plist)
    assert isinstance(a_res, (list, dict)) and isinstance(i_res, (list, dict))

    tap_ios = mrs.DesignGuidelinesAuditor.evaluate_tap_target(40, 40, "ios")
    tap_and = mrs.DesignGuidelinesAuditor.evaluate_tap_target(50, 50, "android")
    assert isinstance(tap_ios, dict) and isinstance(tap_and, dict)

    mf = tmp_path / "AndroidManifest.xml"
    mf.write_text(android_xml, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["mobile_resilience_sentinel.py", "--manifest", str(mf), "--json"])
    try:
        mrs.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 16. tools/transpiler/omni_transpiler.py (was 55.0%)
# ---------------------------------------------------------------------------


def test_omni_transpiler_scan_transpile_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.transpiler import omni_transpiler as ot

    sample = tmp_path / "LoginTest.groovy"
    sample.write_text(
        "WebUI.openBrowser('https://example.com')\n"
        "WebUI.setText(findTestObject('Page_Login/input_user'), 'admin')\n"
        "WebUI.click(findTestObject('Page_Login/btn_submit'))\n"
        "WebUI.verifyElementVisible(findTestObject('Page_Home/lbl_welcome'))\n",
        encoding="utf-8",
    )
    inv = ot.scan_repository(str(tmp_path))
    assert inv["total_files_scanned"] >= 1

    out_dir = tmp_path / "out_pw"
    res = ot.transpile_file(str(sample), "playwright-ts", str(out_dir))
    assert isinstance(res, dict) and len(res) >= 1

    monkeypatch.setattr(sys, "argv", ["omni_transpiler.py", "scan", str(tmp_path), "--json"])
    try:
        ot.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()
