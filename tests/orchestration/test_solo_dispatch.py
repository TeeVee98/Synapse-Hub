# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
"""CLI dispatch order, text and machine-readable contracts."""
import ast
from pathlib import Path
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tools.orchestration import solo_cli as cli, solo_runner as runner


def test_positive_cli_dispatcher_budget():
    tree = ast.parse(Path(cli.__file__).read_text("utf8"))
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_cli_main")
    assert main.end_lineno - main.lineno + 1 <= 100


def test_boundary_empty_and_status(monkeypatch, capsys):
    assert cli.run_cli_main(runner, []) == 0
    assert "--from-plan" in capsys.readouterr().out
    status = dict(receipt_file="receipt", red_receipt_exists=False, red_details=None,
                  standards_reference="standards")
    monkeypatch.setattr(runner, "get_status", lambda path: status)
    assert cli.run_cli_main(runner, ["--status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == status
    assert cli.run_cli_main(runner, ["--status"]) == 0
    out = capsys.readouterr().out
    assert "Red Receipt Exists : False" in out and "Receipt File   : receipt" in out


@pytest.mark.parametrize("option", ["--lock-tests", "--unlock-tests"])
def test_cli_lock_precedence(option, monkeypatch, capsys):
    lock, unlock = Mock(return_value=["a"]), Mock(return_value=["a"])
    monkeypatch.setattr(runner, "lock_test_files", lock)
    monkeypatch.setattr(runner, "unlock_test_files", unlock)
    assert cli.run_cli_main(runner, [option, "--status"]) == 0
    chosen, skipped = (lock, unlock) if option == "--lock-tests" else (unlock, lock)
    chosen.assert_called_once_with(["tests"], repo_root=runner._REPO_ROOT)
    skipped.assert_not_called()
    assert "Test Guard" in capsys.readouterr().out


@pytest.mark.parametrize("failed", ["oracle", "neuro", "batch", "plan", "none"])
def test_negative_cli_combined_results_preserve_order(monkeypatch, capsys, failed):
    events = []

    def result(key):
        events.append(key)
        return {"passed": failed != key}

    monkeypatch.setattr(runner, "execute_external_oracle", lambda **kw: result("oracle"))
    monkeypatch.setattr(runner, "verify_neuro_symbolic_constraints", lambda **kw: result("neuro"))
    monkeypatch.setattr(runner, "_load_cli_batch_specs", lambda *a: ([], None))
    monkeypatch.setattr(runner, "execute_state_flushing_batch", lambda **kw: result("batch"))
    monkeypatch.setattr(cli, "run_from_plan_cli", lambda **kw: (int(failed == "plan"), result("plan")))
    monkeypatch.setattr(runner, "resolve_client_git_root", lambda **kw: (runner._REPO_ROOT, None))
    argv = ["--oracle-cmd", "fixture", "--target", "example.py", "--neuro-symbolic",
            "--batch-json", "[]", "--from-plan", "plan.md", "--json"]
    assert cli.run_cli_main(runner, argv) == int(failed != "none")
    assert events == ["oracle", "neuro", "batch", "plan"]
    data = json.loads(capsys.readouterr().out)
    assert list(data) == ["oracle", "neuro_symbolic", "batch", "plan_execution"]
    assert [v["passed"] for v in data.values()] == [failed != name for name in events]


def test_resilience_bad_batch(capsys):
    assert cli.run_cli_main(runner, ["--batch-json", "{", "--json"]) == 1
    result = json.loads(capsys.readouterr().out)["batch"]
    assert result["status"] == "ERROR" and result["passed"] is False and result["error"]


@pytest.mark.parametrize("target,found,expected", [(None, [], "solution.py"), (None, ["x", "y"], "x"),
                                                  ("a", ["x"], "a")])
def test_positive_target_snapshot(target, found, expected, monkeypatch, capsys):
    discover = Mock(return_value=found)
    monkeypatch.setattr(runner, "resolve_auto_targets", discover)
    engine = Mock()
    engine.prepare_speculative_prompts.side_effect = lambda **kw: (
        SimpleNamespace(target_file=kw["target_file"], estimated_tokens=1, ast_skeleton="x"), [])
    monkeypatch.setattr(runner, "AsyncCandidateSpeculator", lambda: engine)
    verify = Mock(return_value={"passed": True})
    monkeypatch.setattr(runner, "verify_neuro_symbolic_constraints", verify)
    argv = ["--speculate", "--neuro-symbolic", "--json"]
    if target:
        argv.extend(["--target", target])
    assert cli.run_cli_main(runner, argv) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["speculation"]["micro_payload"]["target_file"] == expected
    assert verify.call_args.kwargs["target_file"] == (expected if target or found else "tools/orchestration/solo_runner.py")
    assert discover.call_count == int(target is None)


@pytest.mark.parametrize("phase", ["red", "green", "mutation", "purple"])
def test_negative_verification_phases_fail_closed(phase, monkeypatch, capsys):
    outcome = {"status": "FAILED", "passed": False}
    verify = Mock(return_value=outcome)
    monkeypatch.setattr(runner, f"certify_{phase}_phase", verify)
    assert cli.run_cli_main(runner, ["--" + phase, "--json", "--no-review"]) == 1
    assert json.loads(capsys.readouterr().out) == {phase + "_phase": outcome}
    verify.assert_called_once()


def test_negative_property_error_survives_later_success(monkeypatch, capsys):
    from tools.reasoning import property_evidence
    monkeypatch.setattr(property_evidence, "record", lambda *a: {"state": "failed"})
    monkeypatch.setattr(runner, "verify_neuro_symbolic_constraints", lambda **kw: {"passed": True})
    argv = ["--property-evidence", "fixture", "--property-key", "p", "--property-function", "f",
            "--target", "module.py", "--neuro-symbolic", "--json"]
    assert cli.run_cli_main(runner, argv) == 1
    assert json.loads(capsys.readouterr().out)["property_evidence"]["state"] == "failed"


@pytest.mark.parametrize("exit_status,report", [(1, {"passed": True}), (0, {}), (0, {"passed": False})])
def test_review_failure_and_strict_flags(monkeypatch, capsys, exit_status, report):
    from tools.orchestration import senior_code_review
    audit = Mock(return_value=(exit_status, report, "", None))
    monkeypatch.setattr(senior_code_review, "evaluate_review", audit)
    monkeypatch.setattr(runner, "certify_purple_phase", lambda **kw: {"passed": True})
    assert cli.run_cli_main(runner, ["--purple", "--json"]) == 1
    result = json.loads(capsys.readouterr().out)["auto_review"]
    assert result["passed"] is report.get("passed", False)
    assert result["findings_count"] == 0
    assert audit.call_args.kwargs["strict"] is False
    assert audit.call_args.kwargs["strict_solo"] is True
    assert audit.call_args.kwargs["require_mutation_receipt"] is False
    assert audit.call_args.kwargs["milestone_id"] is None


def test_review_rag_failure_prevents_auto_review(monkeypatch, capsys):
    from tools.orchestration import senior_code_review
    audit = Mock()
    monkeypatch.setattr(senior_code_review, "evaluate_review", audit)
    show = Mock()
    monkeypatch.setattr(cli, "_show_context", show)
    result = {"status": "FAILED", "passed": False, "rag": {"status": "needs_input", "passed": False}}
    monkeypatch.setattr(runner, "certify_purple_phase", lambda **kw: result)
    assert cli.run_cli_main(runner, ["--purple"]) == 1
    assert "FAILED" in capsys.readouterr().out
    show.assert_called_once_with(dict(result["rag"], executed_count=0))
    audit.assert_not_called()


def test_m52_positive_negative_boundary_resilience_solo_cu_opt_in(monkeypatch, capsys):
    """M52: SoloRun wires resolve_solo_execution_surface ONLY on explicit --cu-opt-in; --from-plan never triggers desktop."""
    from dataclasses import FrozenInstanceError

    assert hasattr(runner, "SoloRun")
    sr = runner.SoloRun(run_id="solo-1", opted_in=True, surface="playwright")
    assert sr.opted_in is True
    with pytest.raises(FrozenInstanceError):
        sr.opted_in = False  # type: ignore[misc]

    # Positive: explicit --cu-opt-in calls resolve_solo_execution_surface with enabled_override=True
    captured = {}

    def fake_resolve(task, **kw):
        captured["task"] = task
        captured["kw"] = kw
        return type("Sel", (), {"surface": "playwright", "requires_sidecar": False, "rationale": "dom"})()

    monkeypatch.setattr(runner, "resolve_solo_execution_surface", fake_resolve)
    monkeypatch.setattr(runner, "certify_purple_phase", lambda **kw: {"passed": True})
    rc = cli.run_cli_main(runner, ["--purple", "--no-review", "--cu-opt-in", "--cu-goal", "Open fixture", "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["solo_cu_run"]["opted_in"] is True
    assert out["solo_cu_run"]["surface"] == "playwright"
    assert captured["task"] == "Open fixture"
    assert captured["kw"]["enabled_override"] is True

    # Negative: default / --from-plan / titles NEVER invoke desktop CU
    calls = {"n": 0}
    monkeypatch.setattr(runner, "resolve_solo_execution_surface", lambda *a, **k: (calls.__setitem__("n", calls["n"] + 1) or None))
    rc_off = cli.run_cli_main(runner, ["--purple", "--no-review", "--proposal", "Click desktop button", "--json"])
    assert rc_off == 0
    out_off = json.loads(capsys.readouterr().out)
    assert "solo_cu_run" not in out_off
    assert calls["n"] == 0

    # Boundary: --cu-opt-in without --cu-goal fails closed (no hidden inference from plan/title)
    rc_empty = cli.run_cli_main(runner, ["--purple", "--no-review", "--cu-opt-in", "--json"])
    assert rc_empty == 1
    out_empty = json.loads(capsys.readouterr().out)
    assert out_empty["solo_cu_run"]["opted_in"] is False
    assert out_empty["solo_cu_run"]["error"] == "cu_goal_required"
    assert calls["n"] == 0

    # Resilience: disabled surface returns opted_in=True with surface='disabled' without recursion
    monkeypatch.setattr(runner, "resolve_solo_execution_surface", lambda *a, **k: None)
    rc_dis = cli.run_cli_main(runner, ["--purple", "--no-review", "--cu-opt-in", "--cu-goal", "Test UI", "--json"])
    assert rc_dis == 1
    out_dis = json.loads(capsys.readouterr().out)
    assert out_dis["solo_cu_run"]["surface"] == "disabled"
