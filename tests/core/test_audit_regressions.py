#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Regression coverage for report, workflow, CLI and state integrity."""
import json
import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from tools.core import analyze_project, debt_harvester, project_state
from tools.report import ci_summary_generator as ci
from tools.report import pinpoint_failure

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/ci_quality_gates.yml"


@pytest.mark.parametrize("data,ok", [
    ({"critical_defects": 0}, True), ({"critical_defects_count": 0}, True),
    ({"critical_defects": 3}, False), ({}, False), ({"critical_defects": False}, False),
    ({"critical_defects": -1}, False), ({"critical_defects": "0"}, False),
    ({"critical_defects": 1, "critical_defects_count": 0}, False),
    ({"all_passed": "false"}, False), ({"all_passed": False}, False),
    ({"all_passed": True, "summary": {"total": 11, "passed": 11}}, True),
])
def test_positive_and_negative_static_results(tmp_path, data, ok):
    name = "verify_all" if "all_passed" in data else "infer_linter"
    (tmp_path / (name + ".json")).write_text(json.dumps(data), encoding="utf8")
    md, _ = ci.generate_markdown_summary(str(tmp_path))
    row = next(line for line in md.splitlines() if "Tier 1:" in line)
    assert ("PASS" if ok else "FAIL") in row
    if "summary" in data:
        assert "11/11" in row


@pytest.mark.parametrize("xml,code", [
    ("<bad", 2), ("<testsuite/>", 2),
    ("<testsuite><testcase><skipped/></testcase></testsuite>", 2),
    ("<testsuite><testcase/></testsuite>", 0),
    ("<testsuites><testsuite><testsuite><testcase><failure/></testcase></testsuite></testsuite></testsuites>", 1),
    ("<testsuite><testsuite><testcase><error/></testcase></testsuite></testsuite>", 1),
])
def test_cli_junit_boundary(tmp_path, monkeypatch, capsys, xml, code):
    report = tmp_path / "test.xml"
    report.write_text(xml, encoding="utf8")
    monkeypatch.setattr(sys, "argv", ["pinpoint", str(report)])
    with pytest.raises(SystemExit) as exit_info:
        pinpoint_failure.main()
    assert exit_info.value.code == code
    assert ("100% PASSED" in capsys.readouterr().out) == (code == 0)


@pytest.mark.parametrize("count", [None, 0, 1, 10, 11])
def test_negative_partial_state(tmp_path, count):
    root = str(tmp_path)
    project_state.sync_project_state_dod(root, "11/11 PASS", 420)
    project_state.update_state(root, watchpoint="pending", sync_memory_os=False)
    project_state.sync_project_state_dod(root, "9 PASS / 1 HEURISTIC / 1 SKIPPED", count)
    state = project_state.read_state_json(root)
    md = project_state.render_project_state_markdown(state)
    assert "100% PASS" not in md and "420 passed" not in md and "1,768" not in md
    assert state["watchpoints"] and state["overall_status"] != "READY"
    assert state["quality_verification"]["clean_pom_integrity"] != "VERIFIED"
    assert ("unavailable" if count is None else f"{count} passed") in md
    assert project_state.verify_state_consistency(root)["consistent"]


@pytest.mark.parametrize("bad", ["{", "null", "[]"])
def test_negative_state_status_preserves_bytes(tmp_path, bad):
    path = tmp_path / "project_state.json"
    path.write_bytes(bad.encode())
    assert project_state.main(["status", str(tmp_path), "--json"]) != 0
    assert path.read_bytes() == bad.encode()
    with pytest.raises(ValueError):
        project_state.add_task(str(tmp_path), "new")
    assert path.read_bytes() == bad.encode()


@pytest.mark.parametrize("disabled,passed,expected", [(False, False, 1), (True, False, 0), (False, True, 0)])
def test_integration_analyzer(tmp_path, monkeypatch, capsys, disabled, passed, expected):
    v = analyze_project.verify_all
    monkeypatch.setattr(v, "detect_repo_mode", lambda *_: "TARGET")
    monkeypatch.setattr(v, "verify_engine_preflight", lambda *a, **kw: True)
    monkeypatch.setattr(v, "load_synapse_config", lambda *_: {"quality_gates": {"gates": {"gate_11_token_reduction": not disabled}}})
    monkeypatch.setattr(analyze_project.check_env.DiagnosticRunner, "run_all", lambda *_: 0)
    monkeypatch.setattr(analyze_project.repo_map, "build_repo_map", lambda **kw: dict(classes_count=0, methods_count=0, source_lines=0, output_file="map.txt"))
    for gate in v.ALL_GATES:
        monkeypatch.setattr(v, gate.key, lambda *a, key=gate.key, **kw: passed or key != "gate_11_token_reduction")
    assert analyze_project.run_full_analysis(str(tmp_path)) == expected
    text = capsys.readouterr().out
    assert ("10/11" if disabled or not passed else "11/11") in text
    assert "11 Quality Gates" in (tmp_path / "PROJECT_HEALTH_REPORT.md").read_text(encoding="utf8")


@pytest.mark.parametrize("command,module", [
    ("grid", "tools.orchestration.synapse_grid"), ("schedule", "tools.orchestration.qa_task_scheduler"),
    ("flow", "tools.hub.synapse_flow"),
])
def test_cli_optional_modules(command, module):
    program = (
        "import sys; from tools.core import cli; from argparse import Namespace; "
        f"sys.modules[{module!r}] = None; cli.cmd_{command}(Namespace(json=True))"
    )
    run = subprocess.run([sys.executable, "-c", program], cwd=ROOT, capture_output=True, text=True, timeout=30)
    exit_code = run.returncode
    assert exit_code == 2
    assert "Traceback" not in run.stderr
    assert "pip install synapse-hub" in json.loads(run.stdout)["error"]


def test_cli_debt_boundary(tmp_path, capsys):
    assert debt_harvester.run_cli([str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "CLEAN"
    target = tmp_path / "source.py"
    for exists in (False, True):
        if exists:
            target.write_text("# shortcut: capacity, upgrade: scale\n", encoding="utf8")
        assert debt_harvester.run_cli([str(target), "--json"]) == 2
        assert json.loads(capsys.readouterr().out)["status"] == "INCOMPLETE"
    with patch("builtins.open", side_effect=PermissionError("denied")):
        assert debt_harvester.run_cli([str(tmp_path)]) == 2
        assert "denied" in capsys.readouterr().err
    assert debt_harvester.run_cli([str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["total"] == 1


def test_integration_ci_scope():
    source = WORKFLOW.read_text(encoding="utf8")
    pattern = re.search(r"NON_DOC=.*grep -Ev '([^']+)'", source).group(1)
    assert re.search(pattern, "docs/guide.md")
    for path in ("docs/schemas/a.json", "requirements.txt", "src/main.py", "docs/build.js"):
        assert not re.search(pattern, path)
    assert "workflow-release-acceptance" in source.split("  dod-acceptance:")[1].split("runs-on:")[0]


@pytest.mark.parametrize("result,code", [("success", 0), ("failure", 1), ("cancelled", 1), ("skipped", 1)])
def test_cli_platform_verdict(result, code, tmp_path):
    script = ROOT / "tools/report/ci_summary_generator.py"
    run = subprocess.run([sys.executable, str(script), "--docs-only", "--platform-result", result,
                          "--output", str(tmp_path / "out.md")], capture_output=True, text=True, timeout=30)
    assert run.returncode == code
    md = (tmp_path / "out.md").read_text(encoding="utf8")
    assert result in md and ("Verified" in md) == (code == 0)


def test_integration_document_links():
    doc = ROOT / "docs/INVARIANTS.md"
    links = re.findall(r"\]\(([^):#]+\.md)(?:#[^)]*)?\)", doc.read_text(encoding="utf8"))
    assert links
    assert not [link for link in links if not (doc.parent / link).is_file()]
