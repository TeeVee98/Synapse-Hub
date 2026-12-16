# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
import json
import pytest
from test_policy_pack import company

from tools.core import verify_all as verify
from tools.core.gates import gate_07_infer_linter as lint
from unittest.mock import patch


@pytest.mark.parametrize("parallel", [True, False])
def test_positive_cli_snapshot(tmp_path, monkeypatch, parallel):
    child, pin = company(tmp_path, quality_gates={"mutation_min_score": 90})
    path = child.rename(tmp_path / "p.json")
    monkeypatch.setenv("SYNAPSE_REQUIRED_POLICY_SHA256", pin)
    monkeypatch.setattr(verify, "verify_engine_preflight", lambda *a, **kw: True)
    seen = {}

    def capture(key):
        def invoke(*args, **kwargs):
            seen[key] = kwargs
            return key != "gate_8_micro_mutator"

        return invoke

    for key in json.loads((tmp_path / "company.json").read_text())["quality_gates"]["gates"]:
        monkeypatch.setattr(verify, key, capture(key))
    code, report = verify.run_all_gates_detailed(
        str(tmp_path), "TARGET", output_format="json", config_path=str(path), parallel=parallel
    )
    assert code == 1 and report["policy"]["digest"] == pin
    assert seen["gate_8_micro_mutator"]["config"]["quality_gates"]["mutation_min_score"] == 90
    assert seen["gate_7_infer_linter"]["config_path"] == str(path)


def test_negative_boundary_removed(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SYNAPSE_REQUIRED_POLICY_SHA256", "0" * 64)
    code, result = verify.run_all_gates_detailed(str(tmp_path), output_format="json")
    assert code == 2 and result["return_code"] == 2 and not result["all_passed"] and not result["gates"]
    assert json.loads(capsys.readouterr().out)["error"]


def test_resilience_config_subprocess(tmp_path):
    path, pin = company(tmp_path)
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "sample.py").write_text("def sample(n): return n")
    with (
        patch.object(lint, "check_python_ast_integrity", return_value=[]),
        patch.object(lint, "_run_ruff_gate_check", return_value=True),
        patch.object(lint, "resolve_tool_path", return_value=__file__),
        patch.object(lint.subprocess, "run") as run,
    ):
        run.return_value.returncode = 0
        assert lint.gate_7_infer_linter(str(tmp_path), "TARGET", config_path=str(path), policy_digest=pin)
        args = run.call_args.args[0]
        assert args[args.index("--format") + 1] == "json"
        assert args[args.index("--config") + 1] == str(path)
        assert run.call_args.kwargs["text"] is True
        assert run.call_args.kwargs["env"]["SYNAPSE_REQUIRED_POLICY_SHA256"] == pin


def test_invalid_formats(tmp_path, monkeypatch, capsys):
    import xml.etree.ElementTree as ET

    monkeypatch.setenv("SYNAPSE_REQUIRED_POLICY_SHA256", "0" * 64)
    for style in ("junit", "text"):
        code, result = verify.run_all_gates_detailed(str(tmp_path), output_format=style)
        assert code == 2 and result["summary"]["failed"] == 1 and result["summary"]["passed"] == 0
        text = capsys.readouterr().out
        if style == "junit":
            assert ET.fromstring(text).find(".//failure") is not None
        else:
            assert "Invalid policy" in text


def test_lint_transport_failures(tmp_path, monkeypatch):
    path, pin = company(tmp_path)
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools/.infer_baseline.json").write_text("{}")
    monkeypatch.setattr(lint, "check_python_ast_integrity", lambda root, fast: [])
    monkeypatch.setattr(lint, "_run_ruff_gate_check", lambda root, mode, fast: not fast)
    monkeypatch.setattr(lint, "resolve_tool_path", lambda *args: __file__)
    for error in (OSError("unavailable"), None):
        with patch.object(lint.subprocess, "run", side_effect=error) as run:
            run.return_value.returncode = 1
            run.return_value.stdout = "invalid"
            assert not lint.gate_7_infer_linter(str(tmp_path), "HUB", config_path=str(path), policy_digest=pin)
            assert run.called and run.call_args.kwargs["env"]["SYNAPSE_REQUIRED_POLICY_SHA256"] == pin
            assert run.call_args.kwargs["text"] is True


def test_auto_resolution_and_restore(tmp_path, monkeypatch):
    path, pin = company(tmp_path)
    from tools.core.gates.base import ACTIVE_CONFIG

    previous = ACTIVE_CONFIG.get()
    seen = {}

    def invocation(name):
        def gate(*args, **kwargs):
            seen[name] = kwargs
            return True

        return gate

    monkeypatch.setattr(verify, "verify_engine_preflight", lambda *a, **kw: True)
    monkeypatch.setattr(verify, "detect_repo_mode", lambda root: "TARGET")
    for name in json.loads((tmp_path / "company.json").read_text())["quality_gates"]["gates"]:
        monkeypatch.setattr(verify, name, invocation(name))
    code, report = verify.run_all_gates_detailed(str(tmp_path), output_format="json")
    assert code == 0 and report["policy"]["digest"] == pin
    assert ACTIVE_CONFIG.get() is previous
    assert seen["gate_7_infer_linter"]["config_path"] == str(path)
    assert seen["gate_8_micro_mutator"]["config"]["quality_gates"]["mutation_min_score"] == 85
    assert seen["gate_7_infer_linter"]["mode"] == "TARGET"


@pytest.mark.parametrize("style", ["sarif", "json"])
def test_negative_cli_policy_and_sarif(tmp_path, monkeypatch, capsys, style):
    from tools.core.gates.base import GateFindingDTO, record_gate_finding

    child, _ = company(tmp_path)
    monkeypatch.setenv("SYNAPSE_REQUIRED_POLICY_SHA256", "0" * 64)
    record_gate_finding(GateFindingDTO("stale", "SYNAPSE001", "previous run", "old.py"))
    target = tmp_path / "reports" / "failure.sarif"
    code, result = verify.run_all_gates_detailed(
        str(tmp_path), output_format=style, config_path=str(child), sarif_out=str(target)
    )
    assert code == 2 and result["gates"] == [] and not result["all_passed"]
    assert target.is_file() and result["sarif_path"] == str(target)
    doc = json.loads(target.read_text())
    assert doc["version"] == "2.1.0"
    findings = doc["runs"][0]["results"]
    assert len(findings) == 1 and findings[0]["level"] == "error"
    assert findings[0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == child.name
    assert "previous run" not in target.read_text() and "0" * 64 not in target.read_text()
    assert json.loads(capsys.readouterr().out) == (doc if style == "sarif" else result)
