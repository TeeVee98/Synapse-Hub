# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Offline controls for comparisons, QA memory and skill routing."""

import json
from pathlib import Path

import pytest

from tools.context.paired_provider_benchmark import save_immutable_receipt
from tools.core.provider_usage_adapter import parse_provider_usage
from tools.core.qa_memory_os import TestMemoryOS
from tools.core.skill_router import resolve_context_skills_and_tools
from tools.report import ai_upgrade


def snapshot(version, found, clean=None):
    return {"suite": "access", "version": version, "cases": [
        {"id": "edit", "steps": ["Revoke edit", "Retry save"], "expected": {"D1": "Reject save", "D2": "Keep data"},
         "found": found, "estimated_tokens": 50 if version == "1" else 35},
        {"id": "view", "steps": ["Read data"], "expected": {}, "found": clean or [], "estimated_tokens": 20},
    ]}


def invoke(tmp_path, capsys, before, after, *flags):
    args = []
    for name, doc in (("base", before), ("next", after)):
        path = tmp_path / (name + ".json")
        path.write_text(json.dumps(doc), encoding="utf-8")
        args.append(str(path))
    status = ai_upgrade.main([*args, *map(str, flags)])
    return status, json.loads(capsys.readouterr().out)


def receipts(tmp_path, **changes):
    for version, tokens, ms, cost in (("1", 50, 100, 0.02), ("2", 40, 80, 0.015)):
        for case in ("edit", "view"):
            usage = parse_provider_usage({"model": "gpt-test", "usage": {
                "prompt_tokens": tokens, "completion_tokens": 5, "total_tokens": tokens + 5,
            }}).to_dict()
            usage.update(version=version, workload_id=case, decoding_config_hash="temp0", tool_schema_hash="tools",
                         latency_ms=ms, cost_usd=cost, quality_passed=True)
            if version == "2" and case == "edit":
                usage.update(changes)
            save_immutable_receipt({"optimized": usage}, str(tmp_path / version), case)
    return ("--baseline-receipts", tmp_path / "1", "--candidate-receipts", tmp_path / "2", "--gate")


def test_positive_cli_paired_usage_and_quality(tmp_path, capsys):
    status, report = invoke(tmp_path, capsys, snapshot("1", ["D2"]), snapshot("2", ["D1", "D2"]), *receipts(tmp_path))
    assert status == 0 and report["gate_passed"] is True
    assert report["baseline"]["recall"] == 0.5
    assert report["candidate"]["miss_rate"] == 0
    assert report["candidate"]["precision"] == 1
    assert report["usage"]["observed_saved"] == 20
    assert report["usage"]["estimated_saved"] == 15
    assert report["usage"]["estimate_error"] == -5
    assert report["usage"]["cost_delta_usd"] == -0.01
    assert report["usage"]["mean_latency_delta_ms"] == -20


def test_negative_new_miss_and_false_alarm_despite_equal_recall(tmp_path, capsys):
    status, report = invoke(tmp_path, capsys, snapshot("1", ["D2"]), snapshot("2", ["D1"], ["extra"]),
                            *receipts(tmp_path))
    assert status == 1
    assert report["candidate"]["false_positive_rate"] == 1
    assert report["candidate"]["precision"] == 0.5
    assert report["candidate"]["miss_rate"] == 0.5
    assert report["new_misses"] == [["edit", "D2"]]
    assert report["new_false_alarms"] == [["view", "extra"]]


def test_boundary_empty_predictions_offline_no_claim(tmp_path, capsys):
    status, report = invoke(tmp_path, capsys, snapshot("1", []), snapshot("2", []), "--gate")
    assert status == 1 and report["gate_passed"] is False
    assert report["usage"]["observed_saved"] is None
    assert report["candidate"]["precision"] is None
    assert report["candidate"]["missed"] == 2
    assert report["candidate"]["false_positive_rate"] == 0


@pytest.mark.parametrize("change", [
    {"model": "different"}, {"workload_id": "view"}, {"version": "1"}, {"decoding_config_hash": ""},
    {"tool_schema_hash": "different"}, {"cost_usd": -1}, {"latency_ms": float("nan")},
    {"measurement_kind": "offline_dry_run"}, {"total_provider_tokens": 0}, {"raw_usage": {}},
    {"provider_reported_input_tokens": True}, {"quality_passed": "true"},
])
def test_negative_bad_receipt(tmp_path, capsys, change):
    status, report = invoke(tmp_path, capsys, snapshot("1", []), snapshot("2", []), *receipts(tmp_path, **change))
    assert status == 2 and report["error"]


def test_negative_tampered_receipt_no_memory_write(tmp_path, capsys):
    flags = receipts(tmp_path)
    path = tmp_path / "2/edit.json"
    path.write_text(path.read_text(encoding="utf-8").replace("temp0", "temp1"), encoding="utf-8")
    db = tmp_path / "qa.db"
    status, report = invoke(tmp_path, capsys, snapshot("1", []), snapshot("2", []), *flags, "--memory-db", db)
    assert status == 2 and "integrity" in report["error"].lower()
    assert not db.exists()


@pytest.mark.parametrize("change", [
    {"cost_usd": None}, {"latency_ms": None}, {"quality_passed": False}, {"latency_ms": 200}, {"cost_usd": 1},
])
def test_negative_gate_rejects_incomplete_or_regressed_usage(tmp_path, capsys, change):
    status, report = invoke(tmp_path, capsys, snapshot("1", []), snapshot("2", ["D1", "D2"]),
                            *receipts(tmp_path, **change))
    assert status == 1 and report["blockers"]


@pytest.mark.parametrize("field,value", [
    ("expected", {}), ("steps", []), ("steps", ["Different"]), ("estimated_tokens", True), ("found", None),
    ("id", "../x"), ("id", "view"), ("found", ["D2", "D2"]),
])
def test_negative_invalid_or_changed_oracle(tmp_path, capsys, field, value):
    after = snapshot("2", [])
    after["cases"][0][field] = value
    status, report = invoke(tmp_path, capsys, snapshot("1", []), after)
    assert status == 2 and report["error"]


def test_boundary_empty_cases_and_mismatched_versions(tmp_path, capsys):
    for invalid in [None, {}, snapshot("1", []), dict(snapshot("2", []), suite="other"),
                    dict(snapshot("2", []), cases=[])]:
        status, report = invoke(tmp_path, capsys, snapshot("1", []), invalid)
        assert status == 2 and report["error"]


def test_positive_memory_replay_deduplicates_and_detects_dropped_case(tmp_path, capsys):
    db = tmp_path / "qa.db"
    before, after = snapshot("1", ["D1"]), snapshot("2", ["D1", "D2"])
    for doc in (before, after):
        doc["cases"][0]["steps"].append("token=examplevalue")
    for _ in range(2):
        status, report = invoke(tmp_path, capsys, before, after, "--memory-db", db)
        assert status == 0
        assert report["regressions"] == [{"case": "edit", "defect": "D2", "expected": "Keep data",
                                          "steps": ["Revoke edit", "Retry save", "[REDACTED_SECRET]"],
                                          "status": "detected"}]
    assert len(TestMemoryOS(str(db)).list_core()) == 1
    for doc in (before, after):
        doc["cases"].pop(0)
    _, report = invoke(tmp_path, capsys, before, after, "--memory-db", db)
    assert report["regressions"][0]["status"] == "uncovered"
    assert "uncovered_regression" in report["blockers"]


def test_positive_route_from_checked_domain_outcomes_only(tmp_path):
    root = Path(__file__).resolve().parents[2]
    (tmp_path / "skills_index.json").write_bytes((root / "skills_index.json").read_bytes())
    ledger = tmp_path / "reports/session_telemetry_ledger.json"
    ledger.parent.mkdir()

    def first():
        route = resolve_context_skills_and_tools(target_files=["pages/cart.ts"], repo_root=str(tmp_path), max_skills=1)
        return route["recommended_skills"][0]["id"]

    assert first() == "clean-pom-crafter"
    rows = [{"task_type": "01-web-automation", "session_id": str(i), "skill_id": skill, "skill_outcome": outcome,
             "skill_read": "observed_true", "output_check_completed": "observed_true"}
            for skill, outcome in [("clean-pom-crafter", "FAIL"), ("e2e-testing-patterns", "PASS")]
            for i in range(3)]
    for noise in ({"task_type": "other"}, {"skill_read": "unobserved"}, {"output_check_completed": "observed_false"},
                  {"session_id": "same"}, {"skill_outcome": "unobserved"}):
        ledger.write_text(json.dumps([dict(row, **noise) for row in rows]), encoding="utf-8")
        assert first() == "clean-pom-crafter"
    ledger.write_text(json.dumps(rows[:-1]), encoding="utf-8")
    assert first() == "clean-pom-crafter"
    ledger.write_text(json.dumps(rows), encoding="utf-8")
    assert first() == "e2e-testing-patterns"
    ledger.write_text("{", encoding="utf-8")
    assert first() == "clean-pom-crafter"
    assert ledger.read_text(encoding="utf-8") == "{"
