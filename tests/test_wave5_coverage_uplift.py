# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Wave 5 deterministic unit & CLI coverage uplift tests.

Covers high-ROI branches in:
- tools/orchestration/solo_cli.py
- tools/core/cli.py
- tools/contrib/ui_server.py
- tools/lint/git_pre_commit_guard.py
- tools/lint/infer_linter.py
- tools/lint/micro_mutator.py
- tools/core/count_tokens.py
- tools/lint/validate_skills_schema.py
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List
from unittest.mock import patch

import pytest


# ---------------------------------------------------------------------------
# 1. tools/orchestration/solo_cli.py
# ---------------------------------------------------------------------------


def _make_fake_solo_runner(tmp_path: Path) -> Any:
    from tools.orchestration import solo_runner

    class _FakeSpeculator:
        def prepare_speculative_prompts(
            self, target_file: str, failure_trace: str, count: int
        ) -> tuple[Any, list[Any]]:
            payload = SimpleNamespace(
                target_file=target_file,
                estimated_tokens=42,
                ast_skeleton="def f(): pass\n",
            )
            prompts = [
                SimpleNamespace(
                    candidate_id=f"cand_{i}",
                    persona=f"persona_{i}",
                    temperature=0.2 + i * 0.1,
                    max_tokens=512,
                )
                for i in range(max(1, count))
            ]
            return payload, prompts

    return SimpleNamespace(
        _REPO_ROOT=str(tmp_path),
        _MODULE_REPO_ROOT=str(tmp_path),
        build_parser=solo_runner.build_parser,
        resolve_client_git_root=lambda cwd, plan_path=None: (str(tmp_path), None),
        resolve_active_plan_path=lambda root: None,
        resolve_auto_targets=lambda: ["tools/core/file_lock.py"],
        resolve_test_adapter=lambda *a, **kw: {"runner": "pytest"},
        _resolve_workflow_repair_defaults=lambda root: (0, ""),
        _make_cli_repair_hook=lambda cmd, root: (lambda *a, **kw: None),
        lock_test_files=lambda files, repo_root: list(files),
        unlock_test_files=lambda files, repo_root: list(files),
        get_status=lambda receipt_path: {
            "standards_reference": "AGENTS.md",
            "receipt_file": receipt_path,
            "red_receipt_exists": True,
            "red_details": {"certified_at": "2026-01-01T00:00:00Z", "test_cmd": "pytest -q"},
        },
        run_debate=lambda **kw: {
            "winner": "verifier",
            "nash_equilibrium_score": 0.91,
            "counter_examples_count": 1,
            "structured_test_scenarios": [{"id": "SC-1", "description": "Empty payload"}],
        },
        certify_red_phase=lambda **kw: {
            "status": "CERTIFIED_RED",
            "passed": True,
            "runner": "pytest",
            "test_cmd": kw.get("test_cmd") or "pytest -q",
            "receipt_file": str(tmp_path / "red.json"),
            "message": "Red certified",
        },
        certify_green_phase=lambda **kw: {
            "status": "CERTIFIED_GREEN",
            "passed": True,
            "test_cmd": kw.get("test_cmd") or "pytest -q",
            "message": "Green certified",
        },
        certify_mutation_phase=lambda **kw: {
            "status": "MUTATION_PASSED",
            "passed": True,
            "target_file": kw.get("target_file") or "mod.py",
            "auto_targeted": True,
            "diff_only": kw.get("diff_only", True),
            "mutation_score": 92.5,
            "required_threshold": kw.get("threshold", 80.0),
            "total_mutants": 10,
            "killed": 9,
            "survived": 1,
            "message": "Mutation certified",
        },
        certify_purple_phase=lambda **kw: {
            "status": "CERTIFIED_PURPLE",
            "passed": True,
            "target": "uncommitted",
            "files_analyzed": 2,
            "findings_count": 0,
            "receipt_file": str(tmp_path / "purple.json"),
            "message": "Purple certified",
        },
        shard_test_execution=lambda files, num_shards, target_dir: [
            {"shard_index": i, "total_duration": 1.2, "tests": files[i::num_shards]}
            for i in range(num_shards)
        ],
        run_tournament=lambda **kw: {
            "status": "TOURNAMENT_COMPLETE",
            "passed": True,
            "candidates_count": 2,
            "message": "Winner selected",
            "candidates_evaluated": [
                {
                    "candidate_id": "c1",
                    "green_passed": True,
                    "mutation_score": 90.0,
                    "net_lines_changed": 12,
                    "composite_fitness_score": 0.95,
                }
            ],
            "winner_candidate": {"candidate_id": "c1", "worktree_path": str(tmp_path)},
        },
        AsyncCandidateSpeculator=_FakeSpeculator,
        execute_external_oracle=lambda **kw: {
            "status": "ORACLE_PASSED",
            "passed": True,
            "oracle_cmd": kw.get("oracle_cmd"),
            "message": "Oracle clean",
        },
        verify_neuro_symbolic_constraints=lambda **kw: {
            "status": "VERIFIED",
            "passed": True,
            "target_file": kw.get("target_file"),
            "has_cycle": False,
            "message": "No cycles",
        },
        _load_cli_batch_specs=lambda q, j: ([{"target": "a.py"}], None),
        execute_state_flushing_batch=lambda **kw: {
            "status": "BATCH_PASSED",
            "passed": True,
            "total_targets": 1,
            "targets_passed": 1,
            "total_duration_sec": 0.25,
            "receipt_file": str(tmp_path / "batch.json"),
        },
    )


def test_solo_cli_all_phases_and_modes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from tools.orchestration import solo_cli

    runner = _make_fake_solo_runner(tmp_path)

    # Empty argv prints help and returns 0
    assert solo_cli.run_cli_main(runner, []) == 0

    # Lock / unlock / status / debate / red / green / mutation / purple / shard / tournament / speculate / oracle / neuro / batch
    assert solo_cli.run_cli_main(runner, ["--lock-tests", "tests/a.py"]) == 0
    assert solo_cli.run_cli_main(runner, ["--unlock-tests", "tests/a.py"]) == 0
    assert solo_cli.run_cli_main(runner, ["--status"]) == 0
    assert solo_cli.run_cli_main(runner, ["--proposal", "Add rate limiter"]) == 0
    assert solo_cli.run_cli_main(runner, ["--red", "--test-cmd", "pytest -q"]) == 0
    assert solo_cli.run_cli_main(runner, ["--green", "--test-cmd", "pytest -q", "--no-sandbox"]) == 0
    assert solo_cli.run_cli_main(runner, ["--mutation", "--target", "mod.py", "--test-cmd", "pytest -q"]) == 0
    assert solo_cli.run_cli_main(runner, ["--purple", "--no-review"]) == 0
    assert solo_cli.run_cli_main(runner, ["--shard", "2", "--test-cmd", "pytest tests/a.py tests/b.py"]) == 0
    assert solo_cli.run_cli_main(runner, ["--tournament", "candA", "candB"]) == 0
    assert solo_cli.run_cli_main(runner, ["--speculate", "2", "--target", "mod.py"]) == 0
    assert solo_cli.run_cli_main(runner, ["--oracle-cmd", "echo ok"]) == 0
    assert solo_cli.run_cli_main(runner, ["--neuro-symbolic", "--target", "mod.py"]) == 0
    assert solo_cli.run_cli_main(runner, ["--batch-json", '[{"target":"a.py"}]']) == 0
    assert solo_cli.run_cli_main(runner, ["--status", "--json"]) == 0

    # Failure branches
    runner.certify_red_phase = lambda **kw: {"status": "RED_FAILED", "passed": False, "error": "Tests passed"}
    assert solo_cli.run_cli_main(runner, ["--red", "--test-cmd", "pytest -q"]) == 1

    runner._load_cli_batch_specs = lambda q, j: (None, "invalid json")
    assert solo_cli.run_cli_main(runner, ["--batch-json", "bad"]) == 1

    # Manual profile missing-arg validation branches
    assert solo_cli.run_cli_main(runner, ["--profile", "manual", "--red", "--json"]) == 1
    assert solo_cli.run_cli_main(runner, ["--profile", "manual", "--green", "--json"]) == 1
    assert solo_cli.run_cli_main(runner, ["--profile", "manual", "--mutation", "--json"]) == 1

    # Property evidence error & inspect paths
    ev_db = tmp_path / "prop_evidence.json"
    assert solo_cli.run_cli_main(runner, ["--property-evidence", str(ev_db), "--property-function", "f", "--json"]) == 2
    assert (
        solo_cli.run_cli_main(
            runner,
            ["--property-evidence", str(ev_db), "--property-function", "f", "--property-key", "k1", "--json"],
        )
        == 2
    )
    assert solo_cli.run_cli_main(runner, ["--property-evidence", str(ev_db), "--json"]) == 0

    # run_from_plan_cli error (client_root is None) and success with mocked bridge
    ns = SimpleNamespace(from_plan="plan.md", json=False, no_sandbox=True, sandbox="host")
    rc, payload = solo_cli.run_from_plan_cli(runner, ns, None, "No git root", False)
    assert rc == 1 and payload["status"] == "ERROR"

    fake_summary = SimpleNamespace(
        plan_path="plan.md",
        passed=True,
        milestones_passed=2,
        milestones_total=2,
        halted_at_node=None,
        review_result={"verdict": "APPROVE", "findings_count": 0, "receipt_path": "r.json"},
        decision_log_path="decisions.tsv",
        to_dict=lambda: {"passed": True, "milestones_passed": 2},
    )
    with patch("tools.orchestration.plan_dag_bridge.execute_plan_via_solo", return_value=fake_summary):
        rc2, payload2 = solo_cli.run_from_plan_cli(runner, ns, str(tmp_path), None, False)
    assert rc2 == 0 and payload2["passed"] is True
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 2. tools/core/cli.py
# ---------------------------------------------------------------------------


def test_core_cli_subcommands_and_introspection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import cli

    # Parser introspection & help formats
    parser = cli.build_parser("en")
    cmds = cli.get_registered_commands(parser, "en")
    assert len(cmds) >= 15

    with pytest.raises(SystemExit) as ex_j:
        cli.cmd_help(SimpleNamespace(_parser=parser, json_output=True, md_output=False))
    assert ex_j.value.code == 0
    assert json.loads(capsys.readouterr().out)

    with pytest.raises(SystemExit) as ex_m:
        cli.cmd_help(SimpleNamespace(_parser=parser, json_output=False, md_output=True))
    assert ex_m.value.code == 0
    assert "| Command |" in capsys.readouterr().out

    # cmd_lab --list both text & JSON, and unknown command
    assert cli.cmd_lab(SimpleNamespace(lab_cmd=None, list_lab=True, json_output=True)) == 0
    lab_payload = json.loads(capsys.readouterr().out)
    assert lab_payload["lab_commands_count"] >= 1
    assert cli.cmd_lab(SimpleNamespace(lab_cmd=None, list_lab=True, json_output=False)) == 0
    with pytest.raises(SystemExit) as ex_unk:
        cli.cmd_lab(SimpleNamespace(lab_cmd="nonexistent_lab_xyz", list_lab=False, json_output=False))
    assert ex_unk.value.code == 2

    # cmd_grid, cmd_schedule, cmd_flow, cmd_knowledge_lake, cmd_harvest_journey
    for fn, ns in [
        (cli.cmd_grid, SimpleNamespace(workers=2, json=True)),
        (cli.cmd_grid, SimpleNamespace(workers=2, json=False)),
        (cli.cmd_schedule, SimpleNamespace(json=True)),
        (cli.cmd_flow, SimpleNamespace(json=True)),
        (cli.cmd_flow, SimpleNamespace(json=False)),
        (cli.cmd_knowledge_lake, SimpleNamespace(db_path=str(tmp_path / "lake.db"), query="login", json=True)),
        (cli.cmd_harvest_journey, SimpleNamespace(events_file="", suite_name="Demo", json=True)),
    ]:
        with pytest.raises(SystemExit) as ex:
            fn(ns)
        assert ex.value.code == 0

    # cmd_harvest_journey missing file -> exit 1
    with pytest.raises(SystemExit) as ex_nf:
        cli.cmd_harvest_journey(SimpleNamespace(events_file=str(tmp_path / "missing.json"), suite_name="X", json=True))
    assert ex_nf.value.code == 1

    # cmd_harvest_journey with valid events file
    ev_file = tmp_path / "events.json"
    ev_file.write_text(json.dumps([{"session_id": "s1", "action": "click", "target": "#ok"}]), encoding="utf-8")
    with pytest.raises(SystemExit) as ex_ev:
        cli.cmd_harvest_journey(SimpleNamespace(events_file=str(ev_file), suite_name="Demo", json=False))
    assert ex_ev.value.code == 0

    # cmd_clean scoped to tmp_path so repo __pycache__ is untouched
    cache_dir = tmp_path / "__pycache__"
    cache_dir.mkdir()
    (cache_dir / "x.pyc").write_bytes(b"123")
    (tmp_path / "stale.tmp").write_text("x", encoding="utf-8")
    monkeypatch.setattr(cli, "REPO_ROOT", str(tmp_path))
    cli.cmd_clean(SimpleNamespace(verbose=True))
    assert not cache_dir.exists()
    assert not (tmp_path / "stale.tmp").exists()

    # cmd_version & _strip_interface_lang_flags & dispatch_subcommand unknown
    cli.cmd_version(SimpleNamespace(json=False))
    assert cli._strip_interface_lang_flags(["--lang", "vi", "--json", "--lang=en"]) == ["--json"]
    bad_disp = cli.dispatch_subcommand("__no_such_cmd__", [])
    assert bad_disp.exit_code != 0

    # cmd_set_lang with mocked persist_language_preference
    with patch("tools.core.cli.persist_language_preference", return_value=str(tmp_path / "cfg")):
        with pytest.raises(SystemExit) as ex_lang:
            cli.cmd_set_lang(SimpleNamespace(language="en", local=True))
        assert ex_lang.value.code == 0
    with pytest.raises(SystemExit) as ex_bad_lang:
        cli.cmd_set_lang(SimpleNamespace(language="xx", local=False))
    assert ex_bad_lang.value.code == 2
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 3. tools/contrib/ui_server.py
# ---------------------------------------------------------------------------


def _invoke_handler(
    handler_cls: Any,
    method: str,
    path: str,
    headers: Dict[str, str] | None = None,
    body: bytes = b"",
) -> tuple[int, str]:
    """Invokes a BaseHTTPRequestHandler subclass in-memory without binding any socket."""
    inst = handler_cls.__new__(handler_cls)
    inst.path = path
    inst.command = method
    inst.request_version = "HTTP/1.1"
    hdrs = dict(headers or {})
    if body:
        hdrs.setdefault("Content-Length", str(len(body)))
    inst.headers = hdrs
    inst.rfile = io.BytesIO(body)
    inst.wfile = io.BytesIO()
    inst.close_connection = False
    recorded_status: List[int] = []
    inst.send_response = lambda code, message=None: recorded_status.append(code)
    inst.send_header = lambda k, v: None
    inst.end_headers = lambda: None
    inst.send_error = lambda code, message=None: (
        recorded_status.append(code),
        inst.wfile.write(str(message or "").encode("utf-8")),
    )
    getattr(inst, f"do_{method}")()
    status = recorded_status[0] if recorded_status else 0
    return status, inst.wfile.getvalue().decode("utf-8", errors="replace")


def test_ui_server_handlers_and_job_managers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tools.contrib import ui_server

    assert ui_server._is_allowed_origin("http://localhost:8080") is True
    assert ui_server._is_allowed_origin("http://127.0.0.1:3000") is True
    assert ui_server._is_allowed_origin("https://evil.example.com") is False
    assert ui_server._is_allowed_origin("") is False

    # get_command_for_target across target-scoped commands
    for key in ("verify", "lint", "mutate", "doctor", "analyze", "dashboard", "init-config", "version"):
        cmd = ui_server.get_command_for_target(key, str(tmp_path))
        assert isinstance(cmd, list) and len(cmd) >= 2
    with pytest.raises(ValueError):
        ui_server.get_command_for_target("unknown_xyz", str(tmp_path))

    # JobManager unit paths
    jm = ui_server.JobManager(target_dir=str(tmp_path))
    assert jm.get_job("missing") is None
    with pytest.raises(ValueError):
        jm.start_job("unknown_command_xyz")

    # SynapseUiHandler GET/OPTIONS/POST in-memory
    monkeypatch.setattr(ui_server, "JOB_MANAGER", jm)
    st, _ = _invoke_handler(ui_server.SynapseUiHandler, "OPTIONS", "/api/status", {"Origin": "http://localhost:8080"})
    assert st == 200
    st, body = _invoke_handler(ui_server.SynapseUiHandler, "GET", "/api/status", {"Origin": "http://localhost:8080"})
    assert st == 200 and "ONLINE" in body
    st, _ = _invoke_handler(ui_server.SynapseUiHandler, "GET", "/api/run/missing_id")
    assert st == 404
    st, _ = _invoke_handler(ui_server.SynapseUiHandler, "GET", "/reports/../../etc/passwd")
    assert st == 404
    st, _ = _invoke_handler(ui_server.SynapseUiHandler, "GET", "/no-such-route")
    assert st == 404
    st, _ = _invoke_handler(
        ui_server.SynapseUiHandler,
        "POST",
        "/api/run",
        body=json.dumps({"command": "unknown_xyz"}).encode("utf-8"),
    )
    assert st in (400, 404)

    # DashboardJobManager + DashboardHTTPHandler in-memory
    djm = ui_server.DashboardJobManager()
    assert djm.get_job_update("missing") is None
    assert djm.get_latest_job_update() is None
    ok_cancel, st_cancel, _ = djm.cancel_job("missing")
    assert ok_cancel is False and st_cancel == "NOT_FOUND"
    ok_bad, st_bad, _ = djm.start_job("invalid_cmd_xyz")
    assert ok_bad is False and st_bad == "INVALID_COMMAND"

    monkeypatch.setattr(ui_server, "DASHBOARD_JOB_MANAGER", djm)
    fake_telemetry = {
        "quality_gates": [{"id": 1, "status": "PASS"}],
        "skills_summary": {"total": 51},
        "tools_summary": {"total": 200},
    }
    with (
        patch("tools.dashboard.serve_dashboard.collect_hub_telemetry", return_value=fake_telemetry),
        patch("tools.dashboard.serve_dashboard.generate_dashboard_html", return_value="<html>OK</html>"),
    ):
        assert _invoke_handler(ui_server.DashboardHTTPHandler, "OPTIONS", "/")[0] == 204
        assert _invoke_handler(ui_server.DashboardHTTPHandler, "HEAD", "/")[0] == 200
        st, html = _invoke_handler(ui_server.DashboardHTTPHandler, "GET", "/")
        assert st == 200 and "<html>OK</html>" in html
        assert _invoke_handler(ui_server.DashboardHTTPHandler, "GET", "/api/status")[0] == 200
        assert _invoke_handler(ui_server.DashboardHTTPHandler, "GET", "/api/gates")[0] == 200
        assert _invoke_handler(ui_server.DashboardHTTPHandler, "GET", "/api/skills")[0] == 200
        assert _invoke_handler(ui_server.DashboardHTTPHandler, "GET", "/api/tools")[0] == 200
        assert _invoke_handler(ui_server.DashboardHTTPHandler, "GET", "/api/jobs/latest")[0] == 200
        assert _invoke_handler(ui_server.DashboardHTTPHandler, "GET", "/api/jobs/missing")[0] == 404
        st_sse, sse_body = _invoke_handler(ui_server.DashboardHTTPHandler, "GET", "/api/chat/stream?q=hello")
        assert st_sse == 200 and "data:" in sse_body
        assert _invoke_handler(ui_server.DashboardHTTPHandler, "GET", "/missing")[0] == 404

    st_chat, chat_body = _invoke_handler(
        ui_server.DashboardHTTPHandler,
        "POST",
        "/api/chat",
        body=json.dumps({"message": "hello qa"}).encode("utf-8"),
    )
    assert st_chat == 200 and "SUCCESS" in chat_body
    assert _invoke_handler(ui_server.DashboardHTTPHandler, "POST", "/api/jobs/missing/cancel")[0] == 404
    assert _invoke_handler(ui_server.DashboardHTTPHandler, "POST", "/api/run/invalid_cmd")[0] == 400
    assert _invoke_handler(ui_server.DashboardHTTPHandler, "POST", "/unknown")[0] == 404

    # find_free_port returns a valid ephemeral port
    port = ui_server.find_free_port(start_port=45123, max_attempts=20)
    assert port >= 45123


# ---------------------------------------------------------------------------
# 4. tools/lint/git_pre_commit_guard.py
# ---------------------------------------------------------------------------


def test_git_pre_commit_guard_author_state_and_main(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tools.lint import git_pre_commit_guard as guard

    # check_author_integrity: valid vs missing SPDX
    good = tmp_path / "good.py"
    good.write_text("# SPDX-FileCopyrightText: Thế Vị (@TeeVee98)\n# SPDX-License-Identifier: MIT\nx = 1\n", encoding="utf-8")
    bad = tmp_path / "bad.py"
    bad.write_text("x = 1\n", encoding="utf-8")
    assert guard.check_author_integrity([str(good)]) == []
    assert len(guard.check_author_integrity([str(bad)])) == 1

    # check_project_state_invariants: missing -> ok, corrupt -> violation, missing keys -> violation, drift -> violation
    assert guard.check_project_state_invariants(str(tmp_path)) == []
    ps_json = tmp_path / "project_state.json"
    ps_json.write_text("{bad json", encoding="utf-8")
    assert len(guard.check_project_state_invariants(str(tmp_path))) == 1

    ps_json.write_text(json.dumps({"project": "Demo"}), encoding="utf-8")
    assert len(guard.check_project_state_invariants(str(tmp_path))) == 1

    ps_json.write_text(json.dumps({"schema_version": "1.0", "tasks": [], "project": "Demo"}), encoding="utf-8")
    (tmp_path / "PROJECT_STATE.md").write_text("# State\n- **Project:** `Other`\n", encoding="utf-8")
    assert len(guard.check_project_state_invariants(str(tmp_path))) == 1

    # main() --install into fake git dir
    fake_git = tmp_path / ".git"
    (fake_git / "hooks").mkdir(parents=True)
    monkeypatch.setattr(sys, "argv", ["git_pre_commit_guard.py", "--install"])
    monkeypatch.setattr(
        guard,
        "run_cmd",
        lambda cmd, timeout=30.0: subprocess.CompletedProcess(cmd, 0, stdout=str(fake_git) + "\n", stderr=""),
    )
    with pytest.raises(SystemExit) as ex_inst:
        guard.main()
    assert ex_inst.value.code == 0
    assert (fake_git / "hooks" / "pre-commit").is_file()
    assert (fake_git / "hooks" / "post-merge").is_file()
    assert (fake_git / "hooks" / "pre-push").is_file()

    # main() with no staged files exits 0
    monkeypatch.setattr(sys, "argv", ["git_pre_commit_guard.py"])
    monkeypatch.setattr(
        guard,
        "run_cmd",
        lambda cmd, timeout=30.0: subprocess.CompletedProcess(cmd, 0, stdout="", stderr=""),
    )
    with pytest.raises(SystemExit) as ex_empty:
        guard.main()
    assert ex_empty.value.code == 0

    # main() with staged clean file exits 0; clean up synthetic drift files first
    ps_json.unlink()
    (tmp_path / "PROJECT_STATE.md").unlink()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        guard,
        "run_cmd",
        lambda cmd, timeout=30.0: subprocess.CompletedProcess(
            cmd,
            0,
            stdout="good.py\n" if "--name-only" in str(cmd) else "",
            stderr="",
        ),
    )
    with pytest.raises(SystemExit) as ex_ok:
        guard.main()
    assert ex_ok.value.code == 0

    crumb_file = tmp_path / "crumb.py"
    crumb_tag = b"@" + b"crumbs"
    crumb_file.write_bytes(b"\xef\xbb\xbf# " + crumb_tag + b" temp debug\nx = 1\n")
    monkeypatch.setattr(
        guard,
        "run_cmd",
        lambda cmd, timeout=30.0: subprocess.CompletedProcess(
            cmd,
            0,
            stdout="crumb.py\n" if "--name-only" in str(cmd) else "",
            stderr="",
        ),
    )
    with pytest.raises(SystemExit) as ex_bad:
        guard.main()
    assert ex_bad.value.code == 1


# ---------------------------------------------------------------------------
# 5. tools/lint/infer_linter.py
# ---------------------------------------------------------------------------


def test_infer_linter_formats_baseline_and_scan(tmp_path: Path) -> None:
    from tools.lint import infer_linter

    # Create a Playwright TS test with static sleep + empty catch + raw locator + dangling expect
    bad_ts = tmp_path / "tests" / "checkout.spec.ts"
    bad_ts.parent.mkdir(parents=True)
    bad_ts.write_text(
        "test('checkout', async ({ page }) => {\n"
        "  await page.waitForTimeout(1500);\n"
        "  try { await page.click('#buy'); } catch (e) {}\n"
        "  await expect(page.locator('#done')).toBeVisible;\n"
        "});\n",
        encoding="utf-8",
    )
    # Create a Python test with 0 assertions
    bad_py = tmp_path / "tests" / "test_empty_demo.py"
    bad_py.write_text("def test_does_nothing():\n    x = 1 + 1\n", encoding="utf-8")

    # Run infer linter in JSON, SARIF, JUnit, and baseline-generation modes
    out_json = tmp_path / "report.json"
    baseline_p = tmp_path / "baseline.json"
    html_p = tmp_path / "report.html"

    # Generate baseline first, then run full report output
    rc_base = infer_linter.run_infer_linter(
        target_dir=str(tmp_path / "tests"),
        strict=False,
        generate_baseline_path=str(baseline_p),
        repo_root=str(tmp_path),
    )
    assert rc_base == 0 and baseline_p.is_file()

    rc_lint = infer_linter.run_infer_linter(
        target_dir=str(tmp_path / "tests"),
        output_path=str(out_json),
        strict=False,
        output_format="json",
        html_report=str(html_p),
        repo_root=str(tmp_path),
    )
    assert rc_lint in (0, 1)
    assert out_json.is_file()
    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert isinstance(report, dict)

    sarif_str = infer_linter.format_sarif(report)
    sarif = json.loads(sarif_str)
    assert sarif["version"] == "2.1.0"
    junit_xml = infer_linter.format_junit(report)
    assert "<testsuite" in junit_xml

    # Reload baseline so existing defects are suppressed
    loaded = infer_linter.load_baseline(str(baseline_p))
    assert isinstance(loaded, set)
    card = infer_linter.format_mentorship_card(
        {"type": "HARDCODED_SLEEP", "line": 2, "severity": "CRITICAL", "message": "Static sleep"},
        "tests/checkout.spec.ts",
    )
    assert "HARDCODED_SLEEP" in card or "Static sleep" in card


# ---------------------------------------------------------------------------
# 6. tools/lint/micro_mutator.py
# ---------------------------------------------------------------------------


def test_micro_mutator_polyglot_sarif_junit_and_helpers(tmp_path: Path) -> None:
    from tools.lint import micro_mutator

    # Resolve scoped test cmd
    cmd_res = micro_mutator.resolve_scoped_test_cmd(
        "pytest tests/test_{stem}.py", str(tmp_path / "calc.py"), str(tmp_path)
    )
    assert isinstance(cmd_res, tuple) and len(cmd_res) == 2

    # Quote / comment / mask helpers
    assert micro_mutator.is_inside_quotes('x = "a == b"', 7) is True
    assert micro_mutator.is_inside_quotes('x == y', 2) is False
    assert micro_mutator.is_inside_comment("x = 1  # a == b", 11, ".py") is True
    assert micro_mutator.is_inside_comment("x = 1; // a == b", 12, ".ts") is True
    masked = micro_mutator.mask_non_executable_contexts('x = "hello"\n# comment\ny = 2\n')
    assert "y = 2" in masked

    # Polyglot syntactic mutants (TypeScript & Groovy)
    ts_code = (
        "export function check(a: number, b: number): boolean {\n"
        "  if (a >= b && a !== 0) {\n"
        "    return true;\n"
        "  }\n"
        "  return false;\n"
        "}\n"
    )
    ts_muts = micro_mutator.generate_mutants_for_code(ts_code, "check.ts")
    assert len(ts_muts) >= 3
    static_ts, static_score = micro_mutator.evaluate_mutants_statically(ts_code, ts_muts)
    assert isinstance(static_ts, list) and isinstance(static_score, float)

    # Failure classifier & adaptive score
    assert micro_mutator.classify_test_failure("AssertionError: 1 != 2", "", 1) != ""
    assert micro_mutator.classify_test_failure("", "SyntaxError: invalid syntax", 2) != ""
    assert micro_mutator.classify_test_failure("passed", "", 0) != ""
    passed_adapt, score_adapt, reason_adapt = micro_mutator.evaluate_adaptive_mutation_score(4, 4, 80.0, 5)
    assert passed_adapt is True and score_adapt == 100.0 and isinstance(reason_adapt, str)

    # Audit mutation sample
    sample_audit = micro_mutator.audit_mutation_sample(
        {
            "a.py": {
                "mode": "DYNAMIC",
                "scope_used": "full",
                "baseline_exit": 0,
                "mutants": [
                    {"id": "M1", "file": "a.py", "line": 2, "status": "KILLED", "description": "Flip >="},
                    {"id": "M2", "file": "a.py", "line": 3, "status": "KILLED", "description": "Flip =="},
                ],
            }
        },
        critical_manifest={"a.py": [{"line": 2, "operator": "Flip >="}]},
        threshold=80.0,
    )
    assert sample_audit["passed"] is True and sample_audit["score"] == 100.0

    # SARIF & JUnit formatters
    fake_report = {
        "target": "sample.py",
        "overall_score": 85.0,
        "threshold": 80.0,
        "passed": True,
        "total_mutants": 3,
        "killed": 0,
        "survived": 1,
        "timed_out": 1,
        "invalid_syntax": 1,
        "mutants": [
            {"id": "M1", "file": "sample.py", "line": 2, "status": "SURVIVED", "description": "Flip >=", "original_snippet": ">=", "mutated_snippet": ">"},
            {"id": "M2", "file": "sample.py", "line": 3, "status": "TIMED_OUT", "description": "Loop"},
            {"id": "M3", "file": "sample.py", "line": 4, "status": "INVALID_SYNTAX", "description": "Syntax"},
        ],
    }
    sarif = json.loads(micro_mutator.format_sarif(fake_report))
    assert sarif["version"] == "2.1.0"
    junit = micro_mutator.format_junit(fake_report)
    assert "<testsuite" in junit and "MUTANT_SURVIVED" in junit

    # Directory scan + static evaluate_target
    src_file = tmp_path / "calc.py"
    src_file.write_text("def add(a: int, b: int) -> int:\n    if a > 0 and b > 0:\n        return a + b\n    return 0\n", encoding="utf-8")
    scanned = micro_mutator.scan_directory_for_mutants(str(tmp_path))
    assert any(m["file"] == "calc.py" for m in scanned)
    eval_rep = micro_mutator.evaluate_target(str(src_file), min_score=0.0)
    assert isinstance(eval_rep, dict)


# ---------------------------------------------------------------------------
# 7. tools/core/count_tokens.py
# ---------------------------------------------------------------------------


def test_count_tokens_adapters_formatters_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import count_tokens

    # Budget config read/write isolated in tmp_path
    cfg_path = tmp_path / "synapse.config.json"
    monkeypatch.setattr(count_tokens, "BUDGET_CONFIG_PATH", str(cfg_path), raising=False)
    count_tokens.save_budget_config(budget_5h=2_000_000, budget_7d=10_000_000)
    bcfg = count_tokens.get_budget_config()
    assert isinstance(bcfg, dict) and bcfg.get("budget_5h", 0) > 0

    # Shorthand helpers
    assert count_tokens.parse_token_shorthand("2.5M") == 2_500_000
    assert count_tokens.parse_token_shorthand("500K") == 500_000
    assert "M" in count_tokens.format_token_shorthand(2_500_000)
    assert "K" in count_tokens.format_token_shorthand(5_000)

    # Cost & savings & preflight cards & OTEL spans
    cost = count_tokens.calculate_cost(10_000, 5_000, 2_000, "gemini-2.5-flash")
    assert isinstance(cost, dict) and cost.get("total", 0.0) >= 0.0
    savings = count_tokens.calculate_hub_savings(10_000, 5_000, 2_000, "gemini-2.5-flash", turns_count=4)
    assert isinstance(savings, dict)
    count_tokens.print_savings_card(savings)
    window_stub = {
        "steps": 4,
        "input_tokens": 80_000,
        "output_tokens": 20_000,
        "billable_tokens": 100_000,
        "budget": 2_000_000,
        "pct_used": 5.0,
        "remaining_tokens": 1_900_000,
        "cache_read_tokens": 50_000,
        "cache_hit_rate_pct": 33.3,
        "total_tokens": 150_000,
    }
    count_tokens.print_rolling_quota(
        {"window_5h": window_stub, "window_7d": window_stub},
        "gemini-2.5-flash",
    )

    parsed_sample = {
        "session_id": "sess-1",
        "platform": "antigravity",
        "input_tokens": 4000,
        "cache_read_tokens": 1000,
        "output_tokens": 800,
        "total_tokens": 5800,
        "turns_count": 2,
        "steps_count": 4,
        "cache_hit_rate_pct": 20.0,
        "turns": [
            {"turn_index": 1, "input_tokens": 2000, "cache_read_tokens": 500, "output_tokens": 400, "total_tokens": 2900, "steps": 2, "prompt": "hello"},
            {"turn_index": 2, "input_tokens": 2000, "cache_read_tokens": 500, "output_tokens": 400, "total_tokens": 2900, "steps": 2, "prompt": "world"},
        ],
    }
    count_tokens.format_table(parsed_sample, "Session Demo", "gemini-2.5-flash", show_turns=True, last_task_only=False)
    spans = count_tokens.export_opentelemetry_genai_spans(parsed_sample, "sess-1")
    assert isinstance(spans, dict) and "resourceSpans" in spans

    # Platform detection & ClaudeCodeAdapter / CursorAdapter transcript parsing on temp files
    claude_jsonl = tmp_path / "claude_sess.jsonl"
    claude_jsonl.write_text(
        json.dumps({"type": "user", "message": {"content": "Check auth"}}) + "\n"
        + json.dumps({"type": "assistant", "message": {"content": "Done", "usage": {"input_tokens": 120, "output_tokens": 45, "cache_read_input_tokens": 30}}}) + "\n",
        encoding="utf-8",
    )
    cc_adapter = count_tokens.ClaudeCodeAdapter()
    cc_parsed = cc_adapter.parse_transcript(str(claude_jsonl))
    assert isinstance(cc_parsed, dict) and cc_parsed["total_tokens"] >= 0

    ag_jsonl = tmp_path / "transcript.jsonl"
    ag_jsonl.write_text(
        json.dumps({"role": "user", "content": "Run full audit"}) + "\n"
        + json.dumps({"role": "assistant", "content": "Audit passed with zero defects"}) + "\n",
        encoding="utf-8",
    )
    ag_adapter = count_tokens.AntigravityAdapter()
    ag_parsed = ag_adapter.parse_transcript(str(ag_jsonl))
    assert ag_parsed["input_tokens"] >= 0

    assert count_tokens.detect_platform_from_file(str(claude_jsonl)) in ("claude", "antigravity", "cursor", "claude_code")
    assert count_tokens.get_adapter("claude_code") is not None
    assert count_tokens.get_adapter("cursor") is not None

    # Preflight lines (en & vi)
    with patch.object(
        count_tokens.AntigravityAdapter,
        "get_rolling_usage",
        return_value={"window_5h": window_stub, "window_7d": window_stub},
    ):
        lines_en = count_tokens.get_preflight_block_lines("antigravity", "gemini-2.5-flash", "en")
        lines_vi = count_tokens.get_preflight_block_lines("antigravity", "gemini-2.5-flash", "vi")
    assert isinstance(lines_en, list) and isinstance(lines_vi, list)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 8. tools/lint/validate_skills_schema.py
# ---------------------------------------------------------------------------


def test_validate_skills_schema_full_checks_and_errors(tmp_path: Path) -> None:
    from tools.lint import validate_skills_schema as vss

    # Build a synthetic skill tree with valid & invalid skills
    skills_dir = tmp_path / "skills"
    good_dir = skills_dir / "demo-skill"
    good_dir.mkdir(parents=True)
    good_md = good_dir / "SKILL.md"
    good_md.write_text(
        "---\n"
        "name: demo-skill\n"
        "description: Demonstrates schema validation checks cleanly.\n"
        "---\n\n"
        "# Demo Skill\n\n"
        "## When to Use\nUse when testing validation.\n\n"
        "```python\nprint('ok')\n```\n",
        encoding="utf-8",
    )

    bad_dir = skills_dir / "broken-skill"
    bad_dir.mkdir(parents=True)
    bad_md = bad_dir / "SKILL.md"
    bad_md.write_text(
        "---\n"
        "name: Wrong_Name\n"
        "description: short\n"
        "---\n\n"
        "# Broken Skill\n\n"
        "See [missing ref](nonexistent_file.md).\n"
        "```\nuntagged code block\n```\n",
        encoding="utf-8",
    )

    blocks = vss.classify_code_blocks(good_md.read_text(encoding="utf-8"))
    assert len(blocks) == 1

    good_res = vss.validate_skill(str(good_md), check_links=True)
    bad_res = vss.validate_skill(str(bad_md), check_links=True)
    assert isinstance(good_res, list)
    assert len(bad_res) >= 1

    # Workflow skill validation
    wf_dir = tmp_path / ".agent" / "skills" / "demo-wf"
    wf_dir.mkdir(parents=True)
    wf_md = wf_dir / "SKILL.md"
    wf_md.write_text(
        "---\n"
        "name: demo-wf\n"
        "description: Demo workflow skill with valid link.\n"
        "---\n\n"
        "# Demo Workflow\n\n"
        "See [missing](missing_doc.md).\n",
        encoding="utf-8",
    )
    wf_errs = vss.validate_workflow_skill(str(wf_md), check_links=True)
    assert isinstance(wf_errs, list)

    # Diversity check & layout discovery & detailed run
    div_ok, div_errs = vss.check_handoff_boilerplate_diversity([good_md, bad_md], max_identical=2)
    assert isinstance(div_ok, bool) and isinstance(div_errs, list)
    detailed = vss.run_validation_detailed(skills_dir, check_links=True)
    assert isinstance(detailed, dict)
    summary = vss.run_validation(skills_dir, check_links=True)
    assert isinstance(summary, tuple)
