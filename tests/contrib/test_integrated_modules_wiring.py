#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-Scenario Battery verifying deep integration of all 12 consolidated modules & session_snapshot CLI."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _run_main_inprocess(module_func, argv):
    orig_argv = list(sys.argv)
    out_buf, err_buf = io.StringIO(), io.StringIO()
    rc = 0
    try:
        sys.argv = argv
        with redirect_stdout(out_buf), redirect_stderr(err_buf):
            try:
                ret = module_func()
                if isinstance(ret, int):
                    rc = ret
            except SystemExit as exc:
                rc = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    finally:
        sys.argv = orig_argv
    return rc, out_buf.getvalue(), err_buf.getvalue()


def test_session_snapshot_standalone_cli_help() -> None:
    """Positive & CLI: tools/core/session_snapshot.py runs standalone without PYTHONPATH."""
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "core" / "session_snapshot.py"), "--help"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
        env=env,
    )
    assert res.returncode == 0, f"session_snapshot --help failed: {res.stderr}"
    assert "ModuleNotFoundError" not in res.stderr


def test_tms_sync_bridge_export_testrail_and_xray(tmp_path: Path) -> None:
    """Positive & Negative: tms_sync_bridge export dispatches to testrail_exporter and xray_exporter."""
    from tools.contrib import tms_sync_bridge

    md_file = tmp_path / "suite.md"
    md_file.write_text(
        "| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| TC-01 | REQ-1 | Auth | High | Valid Login | Active user | 1. Open login 2. Submit | Dashboard loads | P0 | user@test.com | Yes | UI |\n",
        encoding="utf-8",
    )

    for fmt, ext in [("testrail-csv", "csv"), ("testrail-xml", "xml"), ("xray-csv", "csv"), ("xray-json", "json")]:
        out_path = tmp_path / f"out_{fmt}.{ext}"
        rc, out, _ = _run_main_inprocess(
            tms_sync_bridge.main,
            ["tms_sync_bridge.py", "export", "--format", fmt, "--input", str(md_file), "--output", str(out_path), "--json"],
        )
        assert rc == 0
        payload = json.loads(out)
        assert payload["status"] == "EXPORTED"
        assert out_path.is_file() and out_path.stat().st_size > 0

    rc_err, out_err, _ = _run_main_inprocess(
        tms_sync_bridge.main,
        ["tms_sync_bridge.py", "export", "--format", "testrail-csv", "--input", str(tmp_path / "missing.md"), "--json"],
    )
    assert rc_err == 2
    assert json.loads(out_err)["status"] == "ERROR"


def test_welcome_page_wizard_and_count_tokens_transcript_audit(tmp_path: Path) -> None:
    """Positive & Boundary: welcome_page --wizard and count_tokens --audit-transcript work cleanly."""
    from tools.contrib import welcome_page
    from tools.core import count_tokens

    rc_w, out_w, _ = _run_main_inprocess(
        welcome_page.main,
        ["welcome_page.py", "--wizard", "--role", "starter", "--json"],
    )
    assert rc_w == 0
    w_data = json.loads(out_w)
    assert w_data["role"] == "starter"
    assert isinstance(w_data["skills"], list) and len(w_data["skills"]) >= 1

    tr_file = tmp_path / "empty_transcript.jsonl"
    tr_file.write_text("", encoding="utf-8")
    rc_t, out_t, _ = _run_main_inprocess(
        count_tokens.main,
        ["count_tokens.py", "--audit-transcript", str(tr_file), "--json"],
    )
    assert rc_t == 0
    t_data = json.loads(out_t)
    assert "prefix_alignment_pct" in t_data
    assert t_data["total_turns"] == 0


def test_eval_runner_decontaminate_and_ci_summary_release_pilot(tmp_path: Path) -> None:
    """Positive: eval_runner --decontaminate and ci_summary_generator --release-pilot execute cleanly."""
    from benchmarks.qa_eval import eval_runner
    from tools.report import ci_summary_generator

    rc_d, out_d, _ = _run_main_inprocess(
        eval_runner.main,
        ["eval_runner.py", "--decontaminate", "--json"],
    )
    assert rc_d == 0
    d_data = json.loads(out_d)
    assert d_data["status"] == "CLEAN"
    assert set(d_data["scanned_domains"]) == {"heal", "lint", "security", "api"}
    assert d_data["source_files_scanned"] >= 20
    assert d_data["matches_count"] == 0

    pilot_path = tmp_path / "pilot.json"
    pilot_path.write_text(json.dumps({"release_version": "5.2.1", "domains": {}}), encoding="utf-8")
    rc_p, out_p, _ = _run_main_inprocess(
        ci_summary_generator.main,
        ["ci_summary_generator.py", "--artifacts-dir", str(tmp_path), "--release-pilot", str(pilot_path)],
    )
    assert "Release Pilot Scorecard" in out_p
    assert rc_p in (0, 1)


def test_deep_ship_sop_runtime_and_hitl_approval_gate(tmp_path: Path, monkeypatch) -> None:
    """Deep SOP: run_ship_workflow enforces SOPWorkflowRuntime stages & fail-closed HITL ApprovalGate."""
    from tools.orchestration import workflow_cli

    fake_gate = {"passed": True, "snapshot_digest": "sha256_abc", "certificates": []}
    monkeypatch.setattr(workflow_cli, "_verify_ship_review_receipt", lambda *a, **k: (True, fake_gate))
    from tools.core import debt_harvester, verify_all

    monkeypatch.setattr(
        verify_all,
        "run_all_gates_detailed",
        lambda **k: (0, {"all_passed": True, "verification_completeness": "FULL_DOD", "summary": {"skipped": 0}}),
    )
    monkeypatch.setattr(debt_harvester, "run_debt_harvest", lambda *a, **k: {"status": "CLEAN", "debt_items": []})

    # Negative (Fail-closed): require_approval=True without approver blocks ship with pending ApprovalReceiptDTO
    blocked = workflow_cli.run_ship_workflow(
        repo_root=str(tmp_path),
        dry_run=True,
        require_approval=True,
        approver="",
    )
    assert blocked["passed"] is False
    assert blocked["approval_receipt"]["decision"] == "pending"
    assert blocked["sop_runtime"]["completed"] is False
    assert blocked["sop_runtime"]["current_stage"] == "dod_gate"

    # Positive: require_approval=True WITH approver advances all 4 SOP stages to shipped
    approved = workflow_cli.run_ship_workflow(
        repo_root=str(tmp_path),
        dry_run=True,
        require_approval=True,
        approver="qa_release_lead",
        approval_reason="All gates green",
    )
    assert approved["passed"] is True
    assert approved["approval_receipt"]["decision"] == "approved"
    assert approved["approval_receipt"]["approver"] == "qa_release_lead"
    assert approved["sop_runtime"]["completed"] is True
    assert approved["sop_runtime"]["current_stage"] == "shipped"
    assert len(approved["sop_runtime"]["history"]) == 3

    # Custom --spec SOP CLI execution (positive + fail-closed negative)
    spec_ok = tmp_path / "sop_ok.json"
    spec_ok.write_text(
        json.dumps({
            "sop_id": "qa_release_sop",
            "initial_stage": "draft",
            "final_stage": "done",
            "stages": {
                "draft": {"actor_role": "QA", "required_evidence_fields": ["plan_ok"], "transitions": ["done"], "approval_required": True},
                "done": {"actor_role": "LEAD", "required_evidence_fields": [], "transitions": []},
            },
            "steps": [{"next_stage": "done", "evidence": {"plan_ok": True}, "approver": "lead"}],
        }),
        encoding="utf-8",
    )
    rc_ok, out_ok, _ = _run_main_inprocess(lambda: workflow_cli.main(["sop", "--spec", str(spec_ok), "--json"]), ["workflow_cli.py"])
    assert rc_ok == 0
    assert json.loads(out_ok)["completed"] is True

    spec_fail = tmp_path / "sop_fail.json"
    spec_fail.write_text(
        json.dumps({
            "sop_id": "qa_release_sop",
            "initial_stage": "draft",
            "final_stage": "done",
            "stages": {
                "draft": {"actor_role": "QA", "required_evidence_fields": ["plan_ok"], "transitions": ["done"]},
                "done": {"actor_role": "LEAD", "required_evidence_fields": [], "transitions": []},
            },
            "steps": [{"next_stage": "done", "evidence": {}}],
        }),
        encoding="utf-8",
    )
    rc_fail, out_fail, _ = _run_main_inprocess(lambda: workflow_cli.main(["sop", "--spec", str(spec_fail), "--json"]), ["workflow_cli.py"])
    assert rc_fail == 1
    assert json.loads(out_fail)["passed"] is False


def test_deep_self_improve_ratchet_and_live_benchmark(tmp_path: Path) -> None:
    """Deep Improve: workflow_cli improve enforces monotonic SelfImproveHarness on custom cases & live benchmark."""
    from tools.orchestration import workflow_cli

    # Positive: candidate beats baseline -> accepted (rc == 0)
    cases_accept = tmp_path / "accept.json"
    cases_accept.write_text(
        json.dumps({
            "suite_name": "real_ratchet",
            "cases": [
                {"case_id": "c1", "input_text": "login", "expected_substring": "PASS"},
                {"case_id": "c2", "input_text": "checkout", "expected_substring": "PASS"},
            ],
            "baseline_outputs": {"login": "PASS", "checkout": "FAIL"},
            "candidate_outputs": {"login": "PASS", "checkout": "PASS"},
            "rubric_weights": {"correctness": 1.0},
            "critic_scores": {"correctness": 0.95},
        }),
        encoding="utf-8",
    )
    rc_a, out_a, _ = _run_main_inprocess(lambda: workflow_cli.main(["improve", "--cases", str(cases_accept), "--json"]), ["workflow_cli.py"])
    assert rc_a == 0
    assert json.loads(out_a)["result"]["verdict"] == "accepted"

    # Negative (Fail-closed ratchet): candidate regresses below baseline -> rejected_regression (rc == 1)
    cases_reg = tmp_path / "regress.json"
    cases_reg.write_text(
        json.dumps({
            "suite_name": "real_ratchet",
            "cases": [
                {"case_id": "c1", "input_text": "login", "expected_substring": "PASS"},
                {"case_id": "c2", "input_text": "checkout", "expected_substring": "PASS"},
            ],
            "baseline_outputs": {"login": "PASS", "checkout": "PASS"},
            "candidate_outputs": {"login": "PASS", "checkout": "FAIL"},
            "rubric_weights": {"correctness": 1.0},
            "critic_scores": {"correctness": 0.95},
        }),
        encoding="utf-8",
    )
    rc_r, out_r, _ = _run_main_inprocess(lambda: workflow_cli.main(["improve", "--cases", str(cases_reg), "--json"]), ["workflow_cli.py"])
    assert rc_r == 1
    assert json.loads(out_r)["result"]["verdict"] == "rejected_regression"

    # Live 45-vector benchmark ratchet
    rc_b, out_b, _ = _run_main_inprocess(
        lambda: workflow_cli.main(["improve", "--eval-benchmark", "--baseline-rate", "90.0", "--json"]),
        ["workflow_cli.py"],
    )
    assert rc_b == 0
    b_data = json.loads(out_b)
    assert b_data["total_challenges"] == 45
    assert b_data["candidate_rate_pct"] >= 90.0


def test_deep_mcp_full_a2a_bridge_council_and_property_evidence(tmp_path: Path) -> None:
    """Deep A2A, Council & Property Evidence: full A2A RPC via mcp_server, live cross-LLM council, and record()+inspect()."""
    from tools.mcp import mcp_server
    from tools.orchestration import senior_code_review, solo_runner, typed_prompt_signatures

    # 1. Full A2A 1.0 RPC bridge inside mcp_server (handshake, tools.list, tools.call, ping, unknown)
    hs = mcp_server.process_message({"jsonrpc": "2.0", "id": 1, "method": "a2a/handshake", "params": {"client": "test"}})
    assert hs["result"]["protocol"] == "A2A/1.0"

    tl = mcp_server.process_message({"jsonrpc": "2.0", "id": 2, "method": "a2a.tools.list", "params": {}})
    assert any(t["name"] == "verify_quality_gates" for t in tl["result"]["tools"])

    tc = mcp_server.process_message({
        "jsonrpc": "2.0", "id": 3, "method": "a2a/tools/call",
        "params": {"tool": "run_qa_sop", "arguments": {"sop_path": "standards/sop/smoke.yaml"}},
    })
    assert tc["result"]["status"] == "QUEUED"

    # Real SOPWorkflowRuntime execution through A2A run_qa_sop (positive + fail-closed blocked)
    sop_spec_ok = {
        "sop_id": "a2a_live_sop",
        "initial_stage": "audit",
        "final_stage": "ready",
        "stages": {
            "audit": {"actor_role": "QA", "required_evidence_fields": ["tests_ok"], "transitions": ["ready"]},
            "ready": {"actor_role": "LEAD", "required_evidence_fields": [], "transitions": []},
        },
        "steps": [{"next_stage": "ready", "evidence": {"tests_ok": True}}],
    }
    tc_exec = mcp_server.process_message({
        "jsonrpc": "2.0", "id": 31, "method": "a2a.tools.call",
        "params": {"tool": "run_qa_sop", "arguments": {"spec": sop_spec_ok}},
    })
    assert tc_exec["result"]["status"] == "COMPLETED"
    assert tc_exec["result"]["completed"] is True

    sop_spec_blocked = {**sop_spec_ok, "steps": [{"next_stage": "ready", "evidence": {}}]}
    tc_blk = mcp_server.process_message({
        "jsonrpc": "2.0", "id": 32, "method": "a2a.tools.call",
        "params": {"tool": "run_qa_sop", "arguments": {"spec": sop_spec_blocked}},
    })
    assert tc_blk["result"]["status"] == "BLOCKED"
    assert tc_blk["result"]["completed"] is False

    pg = mcp_server.process_message({"jsonrpc": "2.0", "id": 4, "method": "a2a.ping", "params": {}})
    assert pg["result"]["pong"] is True

    bad = mcp_server.process_message({"jsonrpc": "2.0", "id": 5, "method": "a2a.nonexistent", "params": {}})
    assert bad["error"]["code"] == -32601

    # 2. Live senior_code_review --cross-llm auto-adjudicates via LLMCouncilEngine (isolated git repo)
    mini_repo = tmp_path / "council_repo"
    mini_repo.mkdir()
    subprocess.run(["git", "init"], cwd=str(mini_repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "qa@example.com"], cwd=str(mini_repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "QA Bot"], cwd=str(mini_repo), check=True, capture_output=True)
    app_py = mini_repo / "calc.py"
    app_py.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    subprocess.run(["git", "add", "calc.py"], cwd=str(mini_repo), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(mini_repo), check=True, capture_output=True)
    app_py.write_text("def add(a: int, b: int) -> int:\n    return int(a) + int(b)\n", encoding="utf-8")

    fake_cross = {
        "executed": True,
        "verified": True,
        "status": "VERIFIED",
        "provider": "anthropic",
        "model": "claude-orthogonal",
        "findings": [],
    }
    with patch.object(senior_code_review, "_merge_cross_llm_findings", return_value=fake_cross):
        out_buf = io.StringIO()
        with redirect_stdout(out_buf):
            senior_code_review.run_review(
                str(mini_repo),
                "uncommitted",
                as_json=True,
                write_receipt=False,
                cross_llm=True,
                offline=True,
            )
    rev_payload = json.loads(out_buf.getvalue())
    assert "council_consensus" in rev_payload["cross_llm_audit"]
    assert "llm_council_consensus" in rev_payload["tool_execution_summary"]["executed_tools"]

    # Disagreement escalation: unverified cross-LLM audit triggers council disagreement finding
    fake_disagree = {
        "executed": True,
        "verified": False,
        "status": "DISAGREEMENT",
        "provider": "anthropic",
        "model": "claude-orthogonal",
        "findings": [],
    }
    with patch.object(senior_code_review, "_merge_cross_llm_findings", return_value=fake_disagree):
        out_buf2 = io.StringIO()
        with redirect_stdout(out_buf2):
            senior_code_review.run_review(
                str(mini_repo),
                "uncommitted",
                as_json=True,
                write_receipt=False,
                cross_llm=True,
                offline=True,
            )
    rev_disagree = json.loads(out_buf2.getvalue())
    assert rev_disagree["cross_llm_audit"]["council_consensus"]["disagreement_escalated"] is True
    assert any(f["title"] == "Cross-Family LLM Council Disagreement" for f in rev_disagree["findings"])

    # 3. solo_runner --property-evidence record() + inspect() + negative validation
    ev_db = tmp_path / "prop_evidence.sqlite3"
    contract_mod = tmp_path / "contract_sample.py"
    contract_mod.write_text('def identity(x):\n    """Ensures: result == x"""\n    return x\n', encoding="utf-8")
    with patch.object(solo_runner, "_REPO_ROOT", str(tmp_path)):
        rc_rec, out_rec, _ = _run_main_inprocess(
            solo_runner.main,
            [
                "solo_runner.py",
                "--target", "contract_sample.py",
                "--property-evidence", str(ev_db),
                "--property-key", "prop_identity",
                "--property-function", "identity",
                "--property-predicate", "result == x",
                "--json",
            ],
        )
        assert rc_rec == 0
        rec_data = json.loads(out_rec)
        assert rec_data["id"] == "prop_identity"
        assert rec_data["state"] == "passed"
        assert ev_db.is_file()

        rc_insp, out_insp, _ = _run_main_inprocess(
            solo_runner.main,
            ["solo_runner.py", "--property-evidence", str(ev_db), "--property-key", "prop_identity", "--json"],
        )
        assert rc_insp == 0
        insp_data = json.loads(out_insp)
        assert insp_data["id"] == "prop_identity"
        assert insp_data["state"] == "passed"

        # Negative: missing --property-key returns structured exit code 2
        rc_bad, out_bad, _ = _run_main_inprocess(
            solo_runner.main,
            ["solo_runner.py", "--property-evidence", str(ev_db), "--property-function", "identity", "--json"],
        )
        assert rc_bad == 2
        assert json.loads(out_bad)["status"] == "ERROR"

        # Negative: uncontracted function without contract returns structured exit code 2 (no crash)
        uncon_mod = tmp_path / "uncon.py"
        uncon_mod.write_text("def plain(x):\n    return x\n", encoding="utf-8")
        rc_uncon, out_uncon, _ = _run_main_inprocess(
            solo_runner.main,
            [
                "solo_runner.py",
                "--target", "uncon.py",
                "--property-evidence", str(ev_db),
                "--property-key", "prop_uncontracted",
                "--property-function", "plain",
                "--json",
            ],
        )
        assert rc_uncon == 2
        assert json.loads(out_uncon)["status"] == "ERROR"

    # 4. typed_prompt_signatures --textgrad-target
    sample_prompt = tmp_path / "sample_skill.md"
    sample_prompt.write_text("# Sample Skill\nAlways run pytest.\n", encoding="utf-8")
    rc_tg, out_tg, _ = _run_main_inprocess(
        typed_prompt_signatures.main,
        ["typed_prompt_signatures.py", "--textgrad-target", str(sample_prompt), "--textgrad-iterations", "1"],
    )
    assert rc_tg == 0
    assert json.loads(out_tg)


def test_tms_cli_utf8_and_nested_output(tmp_path: Path) -> None:
    """Keep JSON readable on non-UTF-8 consoles and reuse nested export directories."""
    from tools.contrib import xray_exporter

    source = tmp_path / "cases.md"
    title = "Caf\u00e9 \u2713"
    source.write_text(f"| ID | Title |\n|---|---|\n| TC-1 | {title} |\n", encoding="utf-8")
    dest = tmp_path / "reports" / "xray" / "cases.json"
    for _ in range(2):
        result = xray_exporter.export_xray_json_file(str(source), str(dest))
        assert result[0]["fields"]["summary"] == title
        assert title in dest.read_text(encoding="utf-8")

    output = io.BytesIO()
    with io.TextIOWrapper(output, encoding="ascii") as console, redirect_stdout(console):
        assert xray_exporter.main([str(source), "-f", "json"]) == 0
        console.flush()
        assert output.getvalue() == dest.read_bytes()
