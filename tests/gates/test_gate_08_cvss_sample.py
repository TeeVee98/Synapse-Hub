# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import json
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import pytest

from tools.core.gates import gate_08_mutation as gate


@pytest.fixture
def sample(tmp_path):
    for name in ("tools/security/cvss_calculator.py", "tests/security/test_cvss_calculator.py",
                 "tools/lint/micro_mutator.py"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return tmp_path


def report(killed, valid):
    return {"mode": "DYNAMIC", "valid_mutants": valid, "total_mutants": valid,
            "killed": killed, "survived": valid - killed,
            "mutation_score": 100 * killed / valid if valid else 0}


def test_positive_cli_runs_tests_against_calculator(sample):
    response = CompletedProcess([], 0, json.dumps(report(4, 5)))
    with patch.object(gate.subprocess, "run", return_value=response) as run:
        assert gate.gate_8_micro_mutator(str(sample), mode="HUB", live_sample=True)
    args = run.call_args.args[0]
    assert Path(args[2]) == sample / "tools/security/cvss_calculator.py"
    assert (sample / "reports").is_dir()
    assert str(sample / "tests/security/test_cvss_calculator.py") in args[args.index("--test-cmd") + 1]


@pytest.mark.parametrize("payload", [{}, report(0, 0), report(3, 5)])
def test_negative_and_boundary_require_measured_passing_score(sample, payload):
    response = CompletedProcess([], 0, json.dumps(payload))
    with patch.object(gate.subprocess, "run", return_value=response):
        assert not gate.gate_8_micro_mutator(str(sample), mode="HUB", live_sample=True)


@pytest.mark.parametrize("missing", ["tests/security/test_cvss_calculator.py", "tools/security/cvss_calculator.py"])
def test_missing_sample_fails_before_launch(sample, missing):
    (sample / missing).unlink()
    with patch.object(gate.subprocess, "run") as run:
        assert not gate.gate_8_micro_mutator(str(sample), mode="HUB", live_sample=True)
    run.assert_not_called()


def test_cli_preserves_custom_command_and_existing_report_folder(sample):
    folder = sample / "reports"
    folder.mkdir()
    with patch.object(gate.subprocess, "run", return_value=CompletedProcess([], 0, json.dumps(report(1, 1)))) as run:
        assert gate.gate_8_micro_mutator(str(sample), mode="HUB", live_sample=True, test_cmd="custom-suite")
    args = run.call_args.args[0]
    assert args[args.index("--test-cmd") + 1] == "custom-suite"
    assert run.call_args.kwargs["capture_output"] is True
    assert run.call_args.kwargs["text"] is True
    assert Path(args[args.index("--baseline") + 1]).parent == folder


@pytest.mark.parametrize("counts", [{"killed": True}, {"valid_mutants": True}, {"killed": -1},
                                     {"killed": 2}, {"mode": "STATIC"}, {"mutation_score": 0}, {"mutation_score": 120}])
def test_negative_inconsistent_live_evidence(sample, counts):
    payload = {**report(1, 1), **counts}
    with patch.object(gate.subprocess, "run", return_value=CompletedProcess([], 0, json.dumps(payload))):
        assert not gate.gate_8_micro_mutator(str(sample), mode="HUB", live_sample=True)


def test_gate_8_records_sarif_finding_on_low_score_and_forwards_config(sample):
    from tools.core.gates.base import clear_gate_findings, get_gate_findings_snapshot

    clear_gate_findings()
    low_payload = report(2, 5)
    with patch.object(gate.subprocess, "run", return_value=CompletedProcess([], 1, json.dumps(low_payload))):
        assert not gate.gate_8_micro_mutator(str(sample), mode="HUB", live_sample=True)
    findings = [f for f in get_gate_findings_snapshot() if f.gate_key == "gate_8_micro_mutator"]
    assert len(findings) >= 1
    assert findings[0].rule_id == "SYNAPSE008"

    cfg = {"quality_gates": {"mutation_min_score": 85.0}}
    with patch.object(gate, "gate_8_micro_mutator", return_value=True) as mock_fn:
        g8 = gate.Gate08Mutation()
        assert g8.run(str(sample), mode="HUB", config=cfg) is True
        assert mock_fn.call_args.kwargs.get("config") == cfg


def test_gate_11_honest_summary_when_simulation_tier_missing_and_sarif_on_failure(tmp_path, capsys):
    import importlib
    g11 = importlib.import_module("tools.core.gates.gate_11_token_reduction")
    from tools.core.gates.base import clear_gate_findings, get_gate_findings_snapshot

    # Missing all subsystems in an empty HUB dir -> fails and records SARIF finding
    clear_gate_findings()
    (tmp_path / "AGENTS.md").write_text("# empty\n", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    assert g11.gate_11_token_reduction(str(tmp_path), mode="HUB") is False
    findings = [f for f in get_gate_findings_snapshot() if f.gate_key == "gate_11_token_reduction"]
    assert len(findings) >= 1

    # Run on real repo with one simulation tier file absent -> still passes production gate,
    # but output must NOT claim "All 15 Tiers operational"
    real_root = str(Path(__file__).resolve().parents[2])
    real_exists = g11.os.path.exists
    def hide_tier12(p):
        if str(p).endswith("symbolic_micro_dsl.py"):
            return False
        return real_exists(p)
    capsys.readouterr()
    with patch.object(g11.os.path, "exists", side_effect=hide_tier12):
        assert g11.gate_11_token_reduction(real_root, mode="HUB") is True
    out = capsys.readouterr().out
    assert "All 15 Tiers operational" not in out
    assert "14/15" in out
