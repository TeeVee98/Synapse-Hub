#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_sarif_and_pr_annotations.py — 4-Scenario Verification Suite for Findings Bus & SARIF v2.1.0
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path
from typing import Any, Dict

import pytest

from tools.core import verify_all
from tools.core.gates.base import (
    GateFindingDTO,
    clear_gate_findings,
    get_gate_findings_snapshot,
    record_gate_finding,
)
from tools.core.gates.gate_01_utf8 import gate_1_bom_check
from tools.core.gates.gate_02_portability import gate_2_path_portability
from tools.core.gates.gate_03_clean_pom import gate_3_clean_pom
from tools.core.gates.gate_06_credentials import gate_6_credential_security
from tools.core.gates.gate_07_infer_linter import _map_infer_defect_to_rule, _record_infer_json_findings
from tools.report import sarif_exporter


def _build_fixture_repo(tmp_path: Path) -> Path:
    """Creates a minimal target repo containing Clean POM, Credential, BOM, and Machine-Path defects."""
    (tmp_path / "tests").mkdir(parents=True, exist_ok=True)
    # Clean POM violation (SYNAPSE004)
    (tmp_path / "tests" / "login.spec.ts").write_text(
        "test('login', async ({ page }) => {\n"
        "  await page.locator('#submit-btn').click();\n"
        "});\n",
        encoding="utf-8",
    )
    # Credential violation (SYNAPSE005) — constructed dynamically so Gate 6 does not flag this test file
    fake_aws_key = "AKIA" + "1234567890ABCDEF"
    (tmp_path / "tests" / "auth_helper.py").write_text(
        f'API_KEY = "{fake_aws_key}"\n',
        encoding="utf-8",
    )
    # UTF-8 BOM violation (SYNAPSE006)
    (tmp_path / "tests" / "bom_file.py").write_bytes(b"\xef\xbb\xbfx = 1\n")
    # Portability violation (SYNAPSE007) — constructed dynamically so Gate 2 does not flag this test file
    fake_win_path = "C:" + "\\Users\\dev\\project\\data.csv"
    (tmp_path / "tests" / "paths.py").write_text(
        f'LOCAL = "{fake_win_path}"\n',
        encoding="utf-8",
    )
    return tmp_path


# ---------------------------------------------------------------------------
# 1. POSITIVE: Findings Bus -> Gates 1/2/3/6/7 -> SARIF v2.1.0 with Fingerprints
# ---------------------------------------------------------------------------


def test_positive_gates_emit_structured_findings_and_export_valid_sarif(tmp_path: Path) -> None:
    repo = _build_fixture_repo(tmp_path)
    clear_gate_findings()

    assert gate_1_bom_check(str(repo), mode="TARGET") is False
    assert gate_2_path_portability(str(repo), mode="TARGET") is False
    assert gate_3_clean_pom(str(repo), mode="TARGET") is False
    assert gate_6_credential_security(str(repo), mode="TARGET") is False

    # Also verify Gate 7 infer_linter JSON ingestion bridge
    infer_payload = json.dumps({
        "all_defects": [
            {
                "file": str(repo / "tests" / "login.spec.ts"),
                "line": 2,
                "type": "STATIC_SLEEP",
                "severity": "CRITICAL",
                "message": "Static waitForTimeout detected",
            }
        ]
    })
    assert _record_infer_json_findings(infer_payload, str(repo)) == 1
    assert _map_infer_defect_to_rule("FAKE_PASS") == "SYNAPSE001"
    assert _map_infer_defect_to_rule("SWALLOWED_EXCEPTION") == "SYNAPSE002"
    assert _map_infer_defect_to_rule("UNAWAITED_EXPECT") == "SYNAPSE009"

    findings = get_gate_findings_snapshot()
    rule_ids = {f.rule_id for f in findings}
    assert {"SYNAPSE003", "SYNAPSE004", "SYNAPSE005", "SYNAPSE006", "SYNAPSE007"}.issubset(rule_ids)

    # Ensure zero raw credential value leaked into finding messages
    fake_aws_key = "AKIA" + "1234567890ABCDEF"
    for f in findings:
        assert fake_aws_key not in f.message

    sarif_path = tmp_path / "reports" / "out.sarif"
    report_doc: Dict[str, Any] = {
        "all_passed": False,
        "gates": [{"name": "Gate 6: Credential Security", "passed": False, "status": "FAIL"}],
        "findings": [f.to_dict() for f in findings],
    }
    meta = sarif_exporter.export_verify_report_to_sarif(report_doc, str(sarif_path), repo_root=str(repo))
    with pytest.raises(FrozenInstanceError):
        meta.findings_count = 99  # type: ignore[misc]
    assert meta.findings_count == len(findings)
    assert meta.rules_count == 12
    assert meta.schema_version == "2.1.0"
    assert meta.fingerprints_generated == len(findings)

    # Verify security-severity metadata presence vs absence
    assert sarif_exporter.RULE_DEFINITIONS["SYNAPSE005_CREDENTIAL_LEAK"]["properties"]["security-severity"] == "9.0"
    assert "security-severity" not in sarif_exporter.RULE_DEFINITIONS["SYNAPSE001_FAKE_PASS"]["properties"]

    # Verify URI normalization, level normalization, rule fallback, and line/column clamping
    assert sarif_exporter._normalize_uri("", "") == "repository"
    assert sarif_exporter._normalize_uri("./", "") == "repository"
    assert sarif_exporter._normalize_uri("/tmp/work/a.py", "") == "/tmp/work/a.py"
    assert sarif_exporter._normalize_uri(str(repo / "tests" / "a.py"), str(repo)) == "tests/a.py"
    assert sarif_exporter._normalize_level("") == "error"
    assert sarif_exporter._normalize_level("warning") == "warning"
    assert sarif_exporter._normalize_level("note") == "note"
    assert sarif_exporter._normalize_level("critical") == "error"
    assert sarif_exporter._normalize_level("medium") == "warning"
    assert sarif_exporter._normalize_level("info") == "note"

    res_known = sarif_exporter.format_result("SYNAPSE004", "raw sel", "tests/x.ts", start_line=-5, start_column=-2, level="warn")
    assert res_known["ruleId"] == "SYNAPSE004"
    assert res_known["level"] == "warning"
    assert res_known["locations"][0]["physicalLocation"]["region"] == {"startLine": 1, "startColumn": 1}

    res_exact = sarif_exporter.format_result("UNKNOWN_X", "msg", "tests/x.ts", start_line=7, start_column=4, level="note")
    assert res_exact["ruleId"] == "SYNAPSE012"
    assert res_exact["level"] == "note"
    assert res_exact["locations"][0]["physicalLocation"]["region"] == {"startLine": 7, "startColumn": 4}

    sarif_doc = json.loads(sarif_path.read_text(encoding="utf-8"))
    assert sarif_doc["version"] == "2.1.0"
    run = sarif_doc["runs"][0]
    assert len(run["tool"]["driver"]["rules"]) == 12
    assert len(run["results"]) == len(findings)
    for res in run["results"]:
        fp = res["partialFingerprints"]["primaryLocationLineHash"]
        assert len(fp) == 32
        loc = res["locations"][0]["physicalLocation"]
        assert not loc["artifactLocation"]["uri"].startswith("/")
        assert loc["region"]["startLine"] >= 1


def test_positive_verify_all_detailed_writes_findings_and_sarif(tmp_path: Path) -> None:
    repo = _build_fixture_repo(tmp_path)
    sarif_out = tmp_path / "reports" / "verify.sarif"
    report_json = tmp_path / "reports" / "verify_all_report.json"

    rc, res_doc = verify_all.run_all_gates_detailed(
        str(repo),
        mode="TARGET",
        output_format="json",
        report_path=str(report_json),
        sarif_out=str(sarif_out),
    )
    assert rc == 1
    assert isinstance(res_doc["findings"], list)
    assert len(res_doc["findings"]) >= 3
    assert sarif_out.is_file()
    sarif_data = json.loads(sarif_out.read_text(encoding="utf-8"))
    assert len(sarif_data["runs"][0]["results"]) >= 3


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Malformed inputs fail closed without silent corruption
# ---------------------------------------------------------------------------


def test_negative_sarif_exporter_rejects_empty_output_and_invalid_report() -> None:
    with pytest.raises(ValueError):
        sarif_exporter.export_sarif([], "")
    with pytest.raises(ValueError):
        sarif_exporter.export_sarif([], "   ")
    with pytest.raises(ValueError):
        sarif_exporter.export_verify_report_to_sarif({"findings": []}, "   ")
    with pytest.raises(ValueError):
        sarif_exporter.export_verify_report_to_sarif("not-a-dict", "out.sarif")  # type: ignore[arg-type]

    # Malformed infer_linter stdout is handled gracefully (returns 0, zero crash)
    assert _record_infer_json_findings("not-json{{{", ".") == 0


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Empty findings -> valid SARIF with results=[] & deterministic fingerprints
# ---------------------------------------------------------------------------


def test_boundary_empty_findings_produces_valid_empty_sarif(tmp_path: Path) -> None:
    clear_gate_findings()
    out_path = tmp_path / "empty.sarif"
    meta = sarif_exporter.export_verify_report_to_sarif(
        {"all_passed": True, "gates": [{"name": "Gate 1", "passed": True, "status": "PASS"}], "findings": []},
        str(out_path),
    )
    assert meta.findings_count == 0
    assert meta.fingerprints_generated == 0
    doc = json.loads(out_path.read_text(encoding="utf-8"))
    assert doc["version"] == "2.1.0"
    assert doc["runs"][0]["results"] == []

    # Deterministic fingerprint stability & line clamping (0 -> 1)
    fp1 = sarif_exporter.compute_partial_fingerprint("SYNAPSE004", "tests/a.ts", 10, "Raw locator")
    fp2 = sarif_exporter.compute_partial_fingerprint("SYNAPSE004", "tests/a.ts", 10, "Raw locator")
    assert fp1 == fp2
    assert sarif_exporter.compute_partial_fingerprint("SYNAPSE004", "tests/a.ts", 0, "m") == sarif_exporter.compute_partial_fingerprint("SYNAPSE004", "tests/a.ts", 1, "m")

    # Verify export_sarif defaults missing line/col to 1 and preserves explicit line=8
    lines_out = tmp_path / "lines.sarif"
    sarif_exporter.export_sarif(
        [
            {"rule_id": "SYNAPSE004", "message": "zero", "file_path": "a.ts", "line": 0, "column": 0},
            {"rule_id": "SYNAPSE004", "message": "missing", "file_path": "b.ts"},
            {"rule_id": "SYNAPSE004", "message": "exact", "file_path": "c.ts", "line": 8, "column": 5},
        ],
        str(lines_out),
    )
    lines_doc = json.loads(lines_out.read_text(encoding="utf-8"))
    regs = [r["locations"][0]["physicalLocation"]["region"] for r in lines_doc["runs"][0]["results"]]
    assert regs == [
        {"startLine": 1, "startColumn": 1},
        {"startLine": 1, "startColumn": 1},
        {"startLine": 8, "startColumn": 5},
    ]


def test_boundary_non_failing_gate_statuses_do_not_emit_synapse012(tmp_path: Path) -> None:
    """HEURISTIC_PASS and SKIPPED* gates must not emit false-positive SYNAPSE012 SARIF errors."""
    non_failing_out = tmp_path / "non_failing.sarif"
    non_failing_report: Dict[str, Any] = {
        "all_passed": True,
        "gates": [
            {"name": "Gate 1: UTF-8 No BOM", "passed": True, "status": "PASS"},
            {"name": "Gate 8: Assertion Sensitivity & Syntactic Mutation Sentinel", "passed": False, "status": "HEURISTIC_PASS"},
            {"name": "Gate 10: Performance SLA", "passed": False, "status": "SKIPPED_NO_LOAD_ARTIFACT"},
            {"name": "Gate 11: Token Reduction", "passed": False, "status": "SKIPPED"},
            {"name": "Gate 9: Skill Collision", "passed": False, "status": "SKIPPED_BY_CONFIG"},
            {"name": "Gate 8 Lower", "passed": False, "status": " heuristic_pass "},
        ],
        "findings": [],
    }
    meta = sarif_exporter.export_verify_report_to_sarif(
        non_failing_report,
        str(non_failing_out),
        repo_root=str(tmp_path),
    )
    assert meta.findings_count == 0
    assert meta.fingerprints_generated == 0
    doc = json.loads(non_failing_out.read_text(encoding="utf-8"))
    assert doc["runs"][0]["results"] == []

    # Genuine failure (FAIL or empty/missing status) must still synthesize SYNAPSE012
    failing_out = tmp_path / "failing.sarif"
    failing_report: Dict[str, Any] = {
        "all_passed": False,
        "gates": [
            {"name": "Gate 8: Mutation Sentinel", "passed": False, "status": "FAIL"},
        ],
        "findings": [],
    }
    fail_meta = sarif_exporter.export_verify_report_to_sarif(
        failing_report,
        str(failing_out),
        repo_root=str(tmp_path),
    )
    assert fail_meta.findings_count == 1
    fail_doc = json.loads(failing_out.read_text(encoding="utf-8"))
    assert fail_doc["runs"][0]["results"][0]["ruleId"] == "SYNAPSE012"
    assert fail_doc["runs"][0]["results"][0]["level"] == "error"

    missing_status_out = tmp_path / "missing_status.sarif"
    missing_meta = sarif_exporter.export_verify_report_to_sarif(
        {
            "all_passed": False,
            "gates": [{"name": "Gate 7: Infer Linter", "passed": False, "status": ""}],
            "findings": [],
        },
        str(missing_status_out),
        repo_root=str(tmp_path),
    )
    assert missing_meta.findings_count == 1


# ---------------------------------------------------------------------------
# 4. RESILIENCE & CLI CONTRACT: sarif_exporter.py --json CLI and verify_all --format sarif
# ---------------------------------------------------------------------------


def test_resilience_sarif_cli_json_flag_and_clear_isolation(tmp_path: Path) -> None:
    in_file = tmp_path / "report.json"
    out_file = tmp_path / "cli.sarif"
    in_file.write_text(
        json.dumps({
            "gates": [{"name": "Gate 3: Clean POM", "passed": False, "status": "FAIL"}],
            "findings": [
                {
                    "gate_key": "gate_3_clean_pom",
                    "rule_id": "SYNAPSE004",
                    "message": "Raw CSS selector",
                    "file_path": "tests/demo.spec.ts",
                    "line": 12,
                    "level": "error",
                }
            ],
        }),
        encoding="utf-8",
    )
    proc = run_cli_inprocess(
        [sys.executable, "tools/report/sarif_exporter.py", "--input", str(in_file), "--output", str(out_file), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["findings_count"] == 1
    assert payload["rules_count"] == 12
    assert Path(payload["output_path"]).is_file()

    # Thread-safe clear_gate_findings resets state between runs
    record_gate_finding(GateFindingDTO("gate_3_clean_pom", "SYNAPSE004", "tmp", "a.ts", 1))
    assert len(get_gate_findings_snapshot()) >= 1
    clear_gate_findings()
    assert get_gate_findings_snapshot() == []
