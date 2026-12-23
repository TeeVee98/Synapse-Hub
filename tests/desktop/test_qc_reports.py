# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Behavioral, source-separation, formula-injection, and export tests for desktop/qc_reports.py."""
from dataclasses import FrozenInstanceError

import pytest


def test_compose_reports_separates_sources_discloses_zero_denom_and_neutralizes_formulas(tmp_path):
    from desktop import qc_reports, qc_runs, qc_store, service

    vault = tmp_path.resolve() / "qa"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Analytics")
        empty_summary = qc_reports.compose_report_summary(store, pid, build_id="B1")
        assert empty_summary["manual"]["pass_ratio"] == "unknown"
        assert empty_summary["manual"]["denominator"] == 0
        assert empty_summary["vault"]["attached"] is False
        assert empty_summary["hub"]["attached"] is False
        assert len(empty_summary["stale_gaps"]) == 3
        assert empty_summary["release_authorization"] is False
        assert "performance" in empty_summary and "vault" in empty_summary and "hub" in empty_summary

        c1 = store.save_case_draft(pid, "TC-R1", "Formula =SUM(A1:A2)", (qc_store.StepDraft(1, "Run", "OK"),))
        qc_store.approve_case(store, c1, expected_revision=1, request_id="r-app-1")
        run = qc_runs.start_manual(store, pid, [("TC-R1", 1)], "B1", "staging", request_id="r-run-1")
        att = run["attempts"][0]
        qc_runs.append_step(store, run["run_id"], att["attempt_id"], 1, "done password=Secret1", "passed", expected_revision=1, request_id="r-s1")
        qc_runs.finish_attempt(store, run["run_id"], att["attempt_id"], expected_revision=2, request_id="r-f1")

        # Frozen ReportSlice check
        scope = qc_store.WorkScope(pid, "B1", "staging", 1)
        rs = qc_reports.ReportSlice(scope, "manual", 1, 1, "1/1", 0, 0, 0, "all", (), "passed/(passed+failed)")
        with pytest.raises(FrozenInstanceError):
            rs.numerator = 9  # type: ignore[misc]

        summary = qc_reports.compose_report_summary(
            store,
            pid,
            build_id="B1",
            m23s_counts={"observations": 300, "pending": 5, "sample_limit": 100},
            project_projection={"source": "hub", "runner_invoked": False, "quality_view": {"available": False}},
            load_metrics=[{"framework": "k6", "requests": 50, "p95": 70, "source": "local"}],
        )
        assert summary["manual"]["passed"] == 1 and summary["manual"]["pass_ratio"] == "1/1"
        assert summary["vault"]["attached"] is True and summary["vault"]["observations"] == 300
        assert summary["hub"]["attached"] is True and summary["hub"]["runner_invoked"] is False
        assert summary["stale_gaps"] == []
        assert summary["performance"]["samples"] == 1
        assert summary["release_authorization"] is False
        # Never average P95s across separate load samples!
        assert "avg_p95" not in summary["performance"]

        # Formula injection neutralization + secret redaction in Markdown export
        assert qc_reports.neutralize_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
        assert qc_reports.neutralize_cell("+1+1") == "'+1+1"
        assert qc_reports.neutralize_cell("-1+1") == "'-1+1"
        assert qc_reports.neutralize_cell("@SUM(1)") == "'@SUM(1)"
        assert qc_reports.neutralize_cell("normal") == "normal"

        md = qc_reports.export_report_markdown(summary)
        assert "Secret1" not in md
        assert "| Pass Ratio | 1/1 |" in md
        assert "never implies release authorization" in md.lower()

        # Byte bound enforced
        with pytest.raises(ValueError, match="limit|size|bytes"):
            qc_reports.export_report_markdown(summary, max_bytes=10)

        # Excel capability reports offline stdlib OpenXML support with no openpyxl needed.
        cap = qc_reports.excel_export_capability()
        assert cap["supported"] is True
        assert cap["engine"] == "stdlib_openxml"

        # Stdlib .xlsx export: valid OpenXML ZIP, neutralized formulas, redacted secrets, Hub readable.
        import base64
        import zipfile
        from tools.mcp import mcp_excel_server

        poisoned_summary = {
            **summary,
            "project_id": "=CMD|' /C calc'!A0",
            "stale_gaps": ["password=SecretLeak99", "@SUM(1,2)"],
        }
        xlsx_bytes = qc_reports.export_report_xlsx(poisoned_summary)
        xlsx_path = tmp_path.resolve() / "report.xlsx"
        xlsx_path.write_bytes(xlsx_bytes)
        with zipfile.ZipFile(xlsx_path, "r") as zf:
            names = set(zf.namelist())
            assert {"[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"} <= names
            sheet1_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            assert "'=CMD" in sheet1_xml
            assert "'@SUM(1,2)" in sheet1_xml
            assert "SecretLeak99" not in sheet1_xml
            assert "never implies release authorization" in sheet1_xml.lower()
            assert "k6" in zf.read("xl/worksheets/sheet2.xml").decode("utf-8")
            assert mcp_excel_server.get_sheet_names(zf) == ["Summary", "Performance"]

        # Byte bound enforced for .xlsx too.
        with pytest.raises(ValueError, match="limit|size|bytes"):
            qc_reports.export_report_xlsx(summary, max_bytes=32)

    # API route check (Markdown default + format="xlsx")
    res_sum = service.request(vault, {"op": "qc_report_summary", "project_id": pid, "build_id": "B1"})
    assert res_sum["manual"]["pass_ratio"] == "1/1"
    res_exp = service.request(vault, {"op": "qc_report_export", "project_id": pid, "build_id": "B1"})
    assert "markdown" in res_exp and res_exp["excel_capability"]["supported"] is True
    res_xl = service.request(vault, {"op": "qc_report_export", "project_id": pid, "build_id": "B1", "format": "xlsx"})
    assert res_xl["filename"].endswith(".xlsx")
    assert base64.b64decode(res_xl["xlsx_base64"]).startswith(b"PK\x03\x04")
    with pytest.raises(Exception):
        service.request(vault, {"op": "qc_report_export", "project_id": pid, "build_id": "B1", "format": "pdf"})
