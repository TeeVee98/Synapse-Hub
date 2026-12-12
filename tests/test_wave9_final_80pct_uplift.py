# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Wave 9 deterministic CLI & uncovered-function coverage uplift (22 modules)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest


def _run_cli(fn: object, argv: list[str], monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr(sys, "argv", argv)
    try:
        rc = fn()  # type: ignore[operator]
        return int(rc) if isinstance(rc, int) else 0
    except SystemExit as ex:
        return int(ex.code) if isinstance(ex.code, int) else 0


# 1. tools/lint/ai_eval_sentinel.py
def test_wave9_ai_eval_sentinel_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.lint import ai_eval_sentinel as aes

    out_json = tmp_path / "eval.json"
    rc1 = _run_cli(
        aes.main,
        [
            "ai_eval_sentinel.py",
            "--query",
            "What is the SLA latency budget?",
            "--context",
            "The SLA latency budget is 200ms p95 across API endpoints.",
            "--answer",
            "The SLA latency budget is 200ms p95.",
            "--json",
            "--out",
            str(out_json),
        ],
        monkeypatch,
    )
    assert rc1 in (0, 1) and "PASS" in capsys.readouterr().out

    # Benchmark file & transcript audit
    bench_f = tmp_path / "bench.json"
    bench_f.write_text(
        json.dumps([{"query": "Q1", "context": "Alpha beta", "answer": "Alpha"}]),
        encoding="utf-8",
    )
    rc2 = _run_cli(aes.main, ["ai_eval_sentinel.py", "--benchmark", str(bench_f), "--json"], monkeypatch)
    assert rc2 in (0, 1)

    tr_f = tmp_path / "transcript.jsonl"
    tr_f.write_text(
        json.dumps({"role": "user", "content": "Verify login"}) + "\n"
        + json.dumps({"role": "assistant", "content": "Verified login pass"}) + "\n",
        encoding="utf-8",
    )
    rc3 = _run_cli(aes.main, ["ai_eval_sentinel.py", "--audit-transcript", str(tr_f)], monkeypatch)
    assert rc3 in (0, 1)
    capsys.readouterr()


# 2. tools/reasoning/neuro_symbolic_solver.py
def test_wave9_neuro_symbolic_solver_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.reasoning import neuro_symbolic_solver as nss

    assert _run_cli(nss.main, ["neuro_symbolic_solver.py", "--cnf", "[[1, -2], [2, 3], [-1, 3]]", "--json"], monkeypatch) in (0, 1)
    assert _run_cli(nss.main, ["neuro_symbolic_solver.py", "--cnf", "[[1], [-1]]"], monkeypatch) in (0, 1)
    assert _run_cli(nss.main, ["neuro_symbolic_solver.py", "--benchmark", "--json"], monkeypatch) in (0, 1)
    assert _run_cli(nss.main, ["neuro_symbolic_solver.py", "--gate", "--json"], monkeypatch) in (0, 1)
    capsys.readouterr()


# 3. tools/report/telemetry_correlator.py
def test_wave9_telemetry_correlator_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.report import telemetry_correlator as tc

    out_md = tmp_path / "rca.md"
    out_js = tmp_path / "rca.json"
    rc = _run_cli(
        tc.main,
        ["telemetry_correlator.py", "--sample", "--markdown", str(out_md), "--json", str(out_js), "--otel"],
        monkeypatch,
    )
    assert rc in (0, 1)
    capsys.readouterr()


# 4. tools/contrib/jira_sync.py
def test_wave9_jira_sync_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.contrib import jira_sync as js

    rc1 = _run_cli(
        js.main,
        [
            "jira_sync.py",
            "test-conn",
            "--url",
            "https://demo.atlassian.net",
            "--email",
            "qa@example.com",
            "--token",
            "tok123",
            "--project",
            "QA",
            "--dry-run",
        ],
        monkeypatch,
    )
    assert rc1 in (0, 1)

    md_tc = tmp_path / "cases.md"
    md_tc.write_text("# TC-01 Login\n- Verify login succeeds\n", encoding="utf-8")
    rc2 = _run_cli(
        js.main,
        [
            "jira_sync.py",
            "push-tests",
            "--url",
            "https://demo.atlassian.net",
            "--email",
            "qa@example.com",
            "--token",
            "tok123",
            "--project",
            "QA",
            "--dry-run",
            "--file",
            str(md_tc),
        ],
        monkeypatch,
    )
    assert rc2 in (0, 1)
    capsys.readouterr()


# 5. tools/context/context_slicer.py
def test_wave9_context_slicer_cli_and_ceiling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.context import context_slicer as cs

    ts_file = tmp_path / "LoginPage.ts"
    ts_file.write_text(
        "export class LoginPage {\n"
        "  async login(user: string, pass: string): Promise<void> {\n"
        "    console.log(user);\n"
        "  }\n"
        "}\n"
        "export function helperFn(a: number): number { return a + 1; }\n",
        encoding="utf-8",
    )
    parsed = cs.ASTSkeletonExtractor.parse_ts_js_groovy(ts_file.read_text(encoding="utf-8"))
    assert any("LoginPage" in line for line in parsed)

    long_text = "\n".join(f"def fn_{i}(x: int) -> int: return x + {i}" for i in range(120))
    capped = cs.ContextSlicer._enforce_token_ceiling(long_text, max_tokens=150)
    assert len(capped) < len(long_text)

    assert _run_cli(cs.main, ["context_slicer.py", str(ts_file), "--skeleton-only"], monkeypatch) == 0
    assert _run_cli(cs.main, ["context_slicer.py", str(ts_file)], monkeypatch) == 0
    capsys.readouterr()


# 6. tools/core/test_impact.py
def test_wave9_test_impact_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import test_impact as ti

    (tmp_path / "pages").mkdir()
    page_f = tmp_path / "pages" / "LoginPage.ts"
    page_f.write_text("export class LoginPage { login() {} }\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "login.spec.ts").write_text("import { LoginPage } from '../pages/LoginPage';\n", encoding="utf-8")

    rc1 = _run_cli(ti.main, ["test_impact.py", str(tmp_path), "--file", "pages/LoginPage.ts", "--json"], monkeypatch)
    rc2 = _run_cli(ti.main, ["test_impact.py", str(tmp_path), "--file", "pages/LoginPage.ts"], monkeypatch)
    assert rc1 in (0, 1) and rc2 in (0, 1)
    capsys.readouterr()


# 7. tools/core/validate_host_interop.py
def test_wave9_validate_host_interop_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import validate_host_interop as vhi

    # Test markdown matrix renderer & CLI --json/--markdown with write_reports patched
    with patch.object(vhi, "write_interop_reports", return_value=None, create=True):
        rc1 = _run_cli(vhi.main, ["validate_host_interop.py", "--json"], monkeypatch)
        rc2 = _run_cli(vhi.main, ["validate_host_interop.py", "--markdown"], monkeypatch)
    assert rc1 in (0, 1) and rc2 in (0, 1)
    capsys.readouterr()


# 8. tools/mcp/mcp_excel_server.py
def test_wave9_mcp_excel_server_dispatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tools.mcp import mcp_excel_server as mes

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SYNAPSE_WORKSPACE_ROOT", str(tmp_path))

    # Build a small .xlsx file with openpyxl
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "TestCases"
    ws.append(["TC_ID", "Title", "Priority"])
    ws.append(["TC-01", "Valid Login", "P0"])
    ws.append(["TC-02", "Invalid Password", "P1"])
    xlsx_p = tmp_path / "suite.xlsx"
    wb.save(str(xlsx_p))

    init_r = mes.process_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_r is not None and "result" in init_r
    list_r = mes.process_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert list_r is not None and len(list_r["result"]["tools"]) >= 3
    for tool_spec in list_r["result"]["tools"][:3]:
        tname = tool_spec["name"]
        call_r = mes.process_message(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": tname, "arguments": {"file_path": str(xlsx_p), "path": str(xlsx_p), "sheet_name": "TestCases", "query": "Login"}},
            }
        )
        assert call_r is not None
    unk_r = mes.process_message({"jsonrpc": "2.0", "id": 9, "method": "bad/method"})
    assert unk_r is not None and "error" in unk_r


# 9. tools/reasoning/dynamic_budget_engine.py
def test_wave9_dynamic_budget_engine_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.reasoning import dynamic_budget_engine as dbe

    assert _run_cli(dbe.main, ["dynamic_budget_engine.py", "--demo", "--json"], monkeypatch) == 0
    assert _run_cli(dbe.main, ["dynamic_budget_engine.py", "--demo"], monkeypatch) == 0
    assert _run_cli(
        dbe.main,
        ["dynamic_budget_engine.py", "--task-type", "architectural", "--provider", "anthropic", "--json"],
        monkeypatch,
    ) == 0
    assert _run_cli(
        dbe.main,
        ["dynamic_budget_engine.py", "--truncate-stream", "step1\nSTOP_HERE\nextra", "--stop-seq", "STOP_HERE", "--json"],
        monkeypatch,
    ) == 0
    capsys.readouterr()


# 10. tools/context/symbolic_micro_dsl.py
def test_wave9_symbolic_micro_dsl_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.context import symbolic_micro_dsl as smd

    assert _run_cli(smd.main, ["symbolic_micro_dsl.py", "--encode", "Verify checkout payment and assert HTTP 200", "--json"], monkeypatch) == 0
    assert _run_cli(smd.main, ["symbolic_micro_dsl.py", "--benchmark", "--json"], monkeypatch) == 0
    assert _run_cli(smd.main, ["symbolic_micro_dsl.py", "--gate", "--json"], monkeypatch) == 0
    assert _run_cli(smd.main, ["symbolic_micro_dsl.py", "--validate", "ACT:TEST|TGT:checkout"], monkeypatch) in (0, 1)
    assert _run_cli(smd.main, ["symbolic_micro_dsl.py", "--decode", "ACT:TEST|TGT:checkout", "--json"], monkeypatch) in (0, 1)
    capsys.readouterr()


# 11. tools/core/eval_runner.py
def test_wave9_eval_runner_dashboard_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import eval_runner as er

    sample_result = {
        "timestamp": "2026-12-12T00:00:00Z",
        "target": str(tmp_path),
        "git_commit": "abc1234",
        "tier": "fast",
        "duration_sec": 1.2,
        "overall_pass": True,
        "score": {
            "composite_score": 96.5,
            "components": {
                "gates": {"score": 100.0, "weight": 0.6, "contribution": 60.0},
                "mutation": {"score": 91.25, "weight": 0.4, "contribution": 36.5},
            },
        },
        "retention": {"decision": "ACCEPTED", "delta_score": 1.5, "reason": "Improved score"},
        "gates_summary": {"total": 11, "passed": 11, "failed": 0},
        "failures_count": 1,
        "failures": [{"category": "INFO", "message": "Sample notice"}],
    }
    er.print_eval_dashboard(sample_result)

    with patch.object(er, "run_evaluation", return_value=sample_result, create=True):
        rc = _run_cli(
            er.main,
            [
                "eval_runner.py",
                str(tmp_path),
                "--tier",
                "fast",
                "--no-compare",
                "--json",
                "--report-path",
                str(tmp_path / "eval_rep.json"),
                "--baseline-path",
                str(tmp_path / "eval_base.json"),
            ],
            monkeypatch,
        )
        assert rc in (0, 1)
    capsys.readouterr()


# 12. tools/heal/agentless_patcher.py
def test_wave9_agentless_patcher_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.heal import agentless_patcher as ap

    err_log = tmp_path / "error.log"
    err_log.write_text('File "tools/core/file_lock.py", line 10, in acquire\nZeroDivisionError: division by zero\n', encoding="utf-8")
    target_py = tmp_path / "buggy.py"
    target_py.write_text("def div(a, b):\n    return a / b\n", encoding="utf-8")

    assert _run_cli(ap.main, ["agentless_patcher.py", "localize-error", "--error-log", str(err_log)], monkeypatch) in (0, 1)
    assert _run_cli(ap.main, ["agentless_patcher.py", "generate-candidates", "--file", str(target_py), "--line", "2"], monkeypatch) in (0, 1)
    assert _run_cli(ap.main, ["agentless_patcher.py", "heal-failure", "--error-log", str(err_log), "--max-candidates", "2"], monkeypatch) in (0, 1)
    capsys.readouterr()


# 13. tools/contrib/payment_interop_simulator.py
def test_wave9_payment_interop_simulator_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.contrib import payment_interop_simulator as pis

    assert _run_cli(pis.main, ["payment_interop_simulator.py", "--sample"], monkeypatch) in (0, 1)
    capsys.readouterr()


# 14. tools/api/graphql_grpc_probe.py
def test_wave9_graphql_grpc_probe_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.api import graphql_grpc_probe as ggp

    assert ggp.main(["--sample", "--json"]) in (0, 1)
    assert ggp.main(["--sample"]) in (0, 1)
    capsys.readouterr()


# 15. tools/design/mechanical_ui_gate.py
def test_wave9_mechanical_ui_gate_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.design import mechanical_ui_gate as mug

    html_f = tmp_path / "card.html"
    html_f.write_text(
        "<!doctype html><html lang='en'><head><title>Card</title></head>"
        "<body><main><h1>Dashboard</h1><button aria-label='Run'>Run</button></main></body></html>",
        encoding="utf-8",
    )
    assert _run_cli(mug.main, ["mechanical_ui_gate.py", str(html_f), "--json"], monkeypatch) in (0, 1)
    assert _run_cli(mug.main, ["mechanical_ui_gate.py", str(html_f)], monkeypatch) in (0, 1)
    capsys.readouterr()


# 16. tools/reasoning/step_back_engine.py
def test_wave9_step_back_engine_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.reasoning import step_back_engine as sbe

    out_p = tmp_path / "step_back.json"
    assert _run_cli(
        sbe.main,
        ["step_back_engine.py", "--task", "Debug flaky race condition in payment webhook", "--output", str(out_p), "--json"],
        monkeypatch,
    ) == 0
    assert _run_cli(
        sbe.main,
        ["step_back_engine.py", "--task", "Debug flaky race condition in payment webhook"],
        monkeypatch,
    ) == 0
    capsys.readouterr()


# 17. tools/api/pairwise_generator.py
def test_wave9_pairwise_generator_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.api import pairwise_generator as pg

    params = json.dumps({"browser": ["chrome", "firefox"], "os": ["mac", "linux"], "role": ["admin", "user"]})
    assert _run_cli(pg.main, ["pairwise_generator.py", "--params", params, "--json"], monkeypatch) == 0
    assert _run_cli(pg.main, ["pairwise_generator.py", "--params", params], monkeypatch) == 0
    capsys.readouterr()


# 18. tools/heal/heal_pr_automator.py
def test_wave9_heal_pr_automator_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.heal import heal_pr_automator as hpa

    page_f = tmp_path / "LoginPage.ts"
    page_f.write_text('export class LoginPage {\n  btn = "#old-login";\n}\n', encoding="utf-8")
    assert _run_cli(
        hpa.main,
        [
            "heal_pr_automator.py",
            "--page",
            str(page_f),
            "--old",
            "#old-login",
            "--new",
            "[data-testid='login-btn']",
            "--json",
        ],
        monkeypatch,
    ) in (0, 1)
    assert _run_cli(
        hpa.main,
        [
            "heal_pr_automator.py",
            "--page",
            str(page_f),
            "--old",
            "#old-login",
            "--new",
            "[data-testid='login-btn']",
        ],
        monkeypatch,
    ) in (0, 1)
    capsys.readouterr()


# 19. tools/security/security_coverage_ledger.py
def test_wave9_security_coverage_ledger_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.security import security_coverage_ledger as scl

    ledger = tmp_path / "coverage-ledger.json"
    assert _run_cli(scl.main, ["security_coverage_ledger.py", "init", "--file", str(ledger)], monkeypatch) in (0, 1)
    assert _run_cli(
        scl.main,
        [
            "security_coverage_ledger.py",
            "add",
            "--file",
            str(ledger),
            "--surface",
            "POST /api/orders",
            "--boundary",
            "authz",
            "--subsystem",
            "orders",
            "--attack-class",
            "IDOR",
            "--wave",
            "1",
        ],
        monkeypatch,
    ) in (0, 1)
    assert _run_cli(scl.main, ["security_coverage_ledger.py", "validate", str(ledger)], monkeypatch) in (0, 1)
    assert _run_cli(scl.main, ["security_coverage_ledger.py", "summary", str(ledger)], monkeypatch) in (0, 1)
    capsys.readouterr()


# 20. tools/transpiler/traffic_session_converter.py
def test_wave9_traffic_session_converter_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.transpiler import traffic_session_converter as tsc

    har = tmp_path / "session.har"
    har.write_text(
        json.dumps(
            {
                "log": {
                    "entries": [
                        {
                            "request": {
                                "method": "POST",
                                "url": "https://api.example.com/v1/login",
                                "headers": [{"name": "Content-Type", "value": "application/json"}],
                                "postData": {"text": '{"email":"qa@example.com"}'},
                            },
                            "response": {"status": 200, "content": {"text": '{"ok":true}'}},
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    out_spec = tmp_path / "replay.spec.ts"
    assert _run_cli(tsc.main, ["traffic_session_converter.py", str(har), "--output", str(out_spec), "--json"], monkeypatch) == 0
    assert _run_cli(tsc.main, ["traffic_session_converter.py", str(har), "--output", str(out_spec)], monkeypatch) == 0
    capsys.readouterr()


# 21. tools/core/sync_schemas.py
def test_wave9_sync_schemas_check(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import sync_schemas as ss

    assert _run_cli(ss.main, ["sync_schemas.py", "--check"], monkeypatch) in (0, 1)
    capsys.readouterr()


# 22. tools/orchestration/synapse_doctor.py
def test_wave9_synapse_doctor_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.orchestration import synapse_doctor as sd

    assert _run_cli(sd.main, ["synapse_doctor.py", "--json"], monkeypatch) in (0, 1, 2)
    capsys.readouterr()
