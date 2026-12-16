# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98).
# SPDX-License-Identifier: MIT
"""Check profile discovery and evidence across repeated CLI calls."""
import json
from xml.etree import ElementTree

import pytest

from tools.core import verify_all as verify
from tools.core.init_config import build_default_config


def profile(path, name):
    path.write_text(json.dumps(build_default_config(profile=name)), encoding="utf-8")
    return str(path)


def run(root, **kwargs):
    return verify.run_all_gates_detailed(str(root), mode="TARGET", **kwargs)


def test_positive_init_profile_and_precedence(tmp_path, capsys):
    init = profile(tmp_path / ".synapse.json", "starter")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_value.py").write_text("def test_value():\n    assert len('a') == 1\n")
    rc, starter = run(tmp_path)
    assert rc == 0 and starter["summary"]["passed"] == 3
    assert starter["summary"]["skipped"] == 8
    assert starter["verification_completeness"] == "PARTIAL_VERIFICATION"
    assert "100% DoD" not in capsys.readouterr().out
    profile(tmp_path / "synapse.config.json", "standard")
    assert run(tmp_path)[1]["summary"]["passed"] == 6
    assert run(tmp_path, config_path=init)[1]["summary"] == starter["summary"]


@pytest.mark.parametrize("text", [None, "{", "null", "[]", '{"quality_gates":null}',
                                  '{"quality_gates":{"gates":[]}}', '{"quality_gates":{"gates":{"gate_7_infer_linter":"false"}}}'])
def test_negative_invalid_selected_config(tmp_path, text):
    profile(tmp_path / ".synapse.json", "starter")
    selected = tmp_path / "broken.json"
    if text is not None:
        selected.write_text(text, encoding="utf-8")
    rc, report = run(tmp_path, config_path=str(selected), output_format="json")
    assert rc == 2 and report["gates"] == []
    assert report["findings"][0]["gate_key"] == "configuration"


def test_boundary_empty_tests_and_junit(tmp_path, capsys):
    profile(tmp_path / ".synapse.json", "standard")
    rc, report = run(tmp_path, output_format="junit")
    assert rc == 0 and report["summary"]["passed"] == 5
    assert report["gates"][6]["status"] == "SKIPPED"
    assert report["gates"][6]["passed"] is False
    xml = ElementTree.fromstring(capsys.readouterr().out)
    assert xml.attrib["skipped"] == "6"
    assert len(xml.findall("testcase/skipped")) == 6


def test_cli_heuristic_and_skipped_are_disjoint(tmp_path, monkeypatch, capsys):
    def evaluate(key, *args):
        return True, {"gate_8_micro_mutator": "HEURISTIC_PASS",
                      "gate_10_performance_sla": "SKIPPED_NO_LOAD_ARTIFACT"}.get(key, "PASS")

    monkeypatch.setattr(verify, "_evaluate_single_gate", evaluate)
    rc, report = run(tmp_path, output_format="json")
    assert rc == 0
    assert report["summary"] == dict(total=11, passed=9, strict_passed=9, heuristic=1, skipped=1, failed=0)
    assert report == json.loads(capsys.readouterr().out)
    assert report == json.loads((tmp_path / "reports/verify_all_report.json").read_text(encoding="utf-8"))
    assert report["verification_completeness"] == "PARTIAL_VERIFICATION"


def test_boundary_metrics_belong_to_the_current_run(tmp_path):
    profile(tmp_path / ".synapse.json", "starter")
    verify.LAST_GATE_METRICS["gate_8"] = {"status": "HEURISTIC_PASS"}
    rc, report = run(tmp_path)
    assert rc == 0
    assert "assertion_and_mutation_metrics" not in report
    assert all("metrics" not in gate for gate in report["gates"] if gate["status"] == "SKIPPED_BY_CONFIG")
    assert report["gates"][6]["metrics"] == {"status": "SKIPPED", "collected": 0, "passed": 0}
    assert report["pytest_metrics"] == report["gates"][6]["metrics"]
    assert "metrics" not in report["gates"][0]


def test_cli_junit_preserves_quoted_skip_reason(tmp_path):
    reason = 'SKIPPED "optional" & absent'
    xml = verify.format_gates_junit([("Gate 1", True, reason)], str(tmp_path))
    assert ElementTree.fromstring(xml).find("testcase/skipped").attrib["message"] == reason


def test_positive_governed_profile(tmp_path, monkeypatch):
    from tools.core.policy_pack import PolicyReceipt

    policy = PolicyReceipt("abc", "1", True, 80.0, {})
    cfg = build_default_config(profile="starter")
    monkeypatch.setattr(verify, "selected_policy", lambda root, selected: (cfg, policy))
    rc, report = run(tmp_path)
    assert rc == 0
    assert report["policy"]["gates"] == cfg["quality_gates"]["gates"]
    assert report["policy"]["digest"] == policy.digest
    assert report["summary"]["skipped"] == 9


@pytest.mark.parametrize("mode,skips,heuristic", [("HUB", 1, 0), ("HUB", 0, 1), ("TARGET", 0, 0), ("HUB", 0, 0)])
def test_negative_partial_verification_cannot_issue_receipts(tmp_path, monkeypatch, mode, skips, heuristic):
    from tools.core import dod_receipt, project_state

    receipts = []
    monkeypatch.setattr(project_state, "sync_project_state_dod", lambda *args, **kwargs: None)
    monkeypatch.setattr(dod_receipt, "create_receipt", lambda **kwargs: receipts.append(kwargs))
    monkeypatch.setattr(verify, "get_git_commit_sha", lambda root: "a" * 40)
    monkeypatch.setitem(verify.LAST_GATE_METRICS, "gate_7", {"passed": 10})
    strict = 11 - skips - heuristic
    verify._emit_nonfast_dod_artifacts(str(tmp_path), mode, strict, heuristic, skips, {"passed": strict})
    if mode == "HUB" and strict == 11:
        assert len(receipts) == 1 and receipts[0]["gates_passed"] == 11
    else:
        assert receipts == []
