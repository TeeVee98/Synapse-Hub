#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Unit Tests for tools/template_excel_exporter.py
------------------------------------------------
Validates:
  1. Markdown test case parser (sections, subsections, preconditions, table rows)
  2. Project config discovery (.synapse.json)
  3. Template cloning, metadata injection, and formula updates
"""

import json
import os
import sys
import tempfile
import unittest

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import tools.contrib.template_excel_exporter as tee
import openpyxl


class TestTemplateExcelExporter(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        # Build a minimal mock template workbook
        self.template_path = os.path.join(self.temp_dir.name, "mock_template.xlsx")
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "TemplateSheet"

        # Headers and formulas
        ws["B2"] = "OLD_CODE"
        ws["D2"] = "OLD_NAME"
        ws["B3"] = "OLD_AUTHOR"
        ws["H3"] = "Pass"
        ws["H4"] = "Fail"
        ws["I2"] = "High"
        ws["J2"] = "Medium"
        ws["K2"] = "Low"

        # Headers at row 9-10
        ws["A9"] = "Testcase_ID"
        ws["B9"] = "Tên testcase"
        ws["I9"] = "Độ ưu tiên"
        ws["T9"] = "Kết quả hiện tại"

        # Mock initial row 11
        ws["A11"] = "TC_OLD_01"
        ws["I11"] = "High"
        ws["T11"] = "Pass"

        wb.save(self.template_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_parse_markdown_tables(self):
        md = """
### 1. Màn hình [Quản lý người dùng]
## Truy cập và kiểm tra
Tiền điều kiện: Đăng nhập thành công với admin.

| Testcase_ID | Tên testcase | Tiền điều kiện | Các bước thực hiện | Data test | Kết quả mong đợi | Mức độ nghiêm trọng lỗi | Độ ưu tiên | Kết quả hiện tại | Ghi chú |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| TC_01 | Kiểm tra đăng nhập | Đã có tài khoản | 1. Nhập user<br>2. Nhập pass | user=admin | Đăng nhập thành công | Major | High | Pass | Note A |
| TC_02 | Kiểm tra tìm kiếm | Đang ở màn hình | 1. Nhập từ khóa | kw=abc | Tìm thấy kết quả | Minor | Medium | Pass | Note B |
"""
        rows = tee.parse_testcases_from_markdown(md)
        self.assertGreaterEqual(len(rows), 4)
        self.assertEqual(rows[0]["type"], "section")
        self.assertIn("1. Màn hình", rows[0]["text"])
        self.assertEqual(rows[1]["type"], "subsection")
        self.assertEqual(rows[2]["type"], "precondition")

        case_rows = [r for r in rows if r.get("type") == "case"]
        self.assertEqual(len(case_rows), 2)
        self.assertEqual(case_rows[0]["testcase_id"], "TC_01")
        self.assertEqual(case_rows[1]["testcase_id"], "TC_02")

    def test_clone_and_export_template(self):
        rows = [
            {"type": "section", "text": "1. Màn hình [Test Feature]"},
            {"type": "precondition", "text": "Đăng nhập admin"},
            {
                "type": "case",
                "testcase_id": "TC_NEW_01",
                "tên testcase": "Verify New Flow",
                "các bước thực hiện": "1. Step 1\n2. Step 2",
                "kết quả mong đợi": "Expected result",
                "mức độ nghiêm trọng lỗi": "Major",
                "độ ưu tiên": "High",
                "kết quả hiện tại": "Pass",
                "ghi chú": "Verified"
            }
        ]

        out_path = os.path.join(self.temp_dir.name, "exported_result.xlsx")
        result = tee.clone_and_export_template(
            rows=rows,
            output_path=out_path,
            template_path=self.template_path,
            sample_sheet_name="TemplateSheet",
            target_sheet_name="New Feature",
            module_code="NEW_MOD",
            module_name="New Module Name",
            author="Phạm Thế Vị"
        )

        self.assertTrue(os.path.exists(result))

        # Check workbook contents
        wb = openpyxl.load_workbook(result, data_only=False)
        self.assertIn("New Feature", wb.sheetnames)
        ws = wb["New Feature"]
        self.assertEqual(ws["B2"].value, "NEW_MOD")
        self.assertEqual(ws["D2"].value, "New Module Name")
        self.assertEqual(ws["B3"].value, "Phạm Thế Vị")
        self.assertIn("COUNTIFS", ws["I3"].value)

    def test_find_project_config_found(self):
        """Validates finding .synapse.json in the specified start directory."""
        cfg_path = os.path.join(self.temp_dir.name, ".synapse.json")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump({"project": {"name": "DemoApp"}}, f)

        cfg = tee.find_project_config(self.temp_dir.name)
        self.assertIsNotNone(cfg)
        self.assertEqual(cfg.get("project", {}).get("name"), "DemoApp")
        self.assertEqual(cfg.get("_config_dir"), str(os.path.realpath(self.temp_dir.name)))

    def test_find_project_config_parent_traversal(self):
        """Validates finding .synapse.json by walking up parent directories."""
        cfg_path = os.path.join(self.temp_dir.name, ".synapse.json")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump({"project": {"author": "Tester"}}, f)

        sub_dir = os.path.join(self.temp_dir.name, "deep", "nested", "path")
        os.makedirs(sub_dir, exist_ok=True)

        cfg = tee.find_project_config(sub_dir)
        self.assertIsNotNone(cfg)
        self.assertEqual(cfg.get("project", {}).get("author"), "Tester")
        self.assertEqual(cfg.get("_config_dir"), str(os.path.realpath(self.temp_dir.name)))

    def test_find_project_config_not_found(self):
        """Validates that find_project_config returns None when no .synapse.json exists."""
        with tempfile.TemporaryDirectory() as empty_dir:
            cfg = tee.find_project_config(empty_dir)
            self.assertIsNone(cfg)

    def test_find_project_config_corrupt_json_fallback(self):
        """Validates that corrupt .synapse.json does not raise unhandled exception and falls back to None."""
        with tempfile.TemporaryDirectory() as isolated_dir:
            cfg_path = os.path.join(isolated_dir, ".synapse.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                f.write("{ invalid json corrupted content }")

            cfg = tee.find_project_config(isolated_dir)
            self.assertIsNone(cfg)

    def test_find_project_config_non_dict_json(self):
        """Validates that non-dict JSON (e.g. array) is caught gracefully and returns None."""
        with tempfile.TemporaryDirectory() as isolated_dir:
            cfg_path = os.path.join(isolated_dir, ".synapse.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                f.write("[\"not\", \"a\", \"dict\"]")

            cfg = tee.find_project_config(isolated_dir)
            self.assertIsNone(cfg)

    def test_fallback_to_default_exporter_without_template(self):
        """Validates that main() falls back to md_to_xlsx.convert_markdown_to_xlsx when template is missing."""
        md_path = os.path.join(self.temp_dir.name, "sample_testcases.md")
        out_xlsx = os.path.join(self.temp_dir.name, "exported_default.xlsx")
        with open(md_path, "w", encoding="utf-8") as f:
            f.write("# Module\n\n| TC ID | Summary | Step | Expected | Status |\n|---|---|---|---|---|\n| TC_01 | Check | Do | Pass | Pass |\n")

        saved_argv = sys.argv
        try:
            sys.argv = [
                "template_excel_exporter.py",
                md_path,
                "-o", out_xlsx
            ]
            ret = tee.main()
            self.assertEqual(ret, 0)
            self.assertTrue(os.path.exists(out_xlsx))
        finally:
            sys.argv = saved_argv

    def test_header_label_resolution_and_profile_preservation(self):
        """Validates generic profile + header label lookup without overwriting formulas or sheet order."""
        wb = openpyxl.Workbook()
        s_sum = wb.active
        s_sum.title = "SummaryTab"
        s_sum["A1"] = "Banner"
        s_sum.merge_cells("A1:C1")
        s_sum["B2"] = "=COUNTA(CasesTab!A2:A3)"

        s_cases = wb.create_sheet("CasesTab")
        s_cases.append(["CaseKey", "Component", "ReqLinks", "TraceDisposition", "CandidateBuild", "Notes"])
        s_cases.append(["CASE-1", "Auth", "", "", "", "Keep me"])
        s_cases.append(["CASE-2", "Billing", "", "", "", "Keep me 2"])

        s_extra = wb.create_sheet("ReferenceData")
        s_extra["A1"] = "Preserved"

        src_xlsx = os.path.join(self.temp_dir.name, "multi_sheet.xlsx")
        out_xlsx = os.path.join(self.temp_dir.name, "multi_sheet_out.xlsx")
        wb.save(src_xlsx)

        profile = tee.resolve_template_profile(
            profile_config={
                "column_labels": {
                    "case_id": ["CaseKey"],
                    "requirement_id": ["ReqLinks"],
                    "disposition": ["TraceDisposition"],
                    "candidate_build": ["CandidateBuild"],
                },
            },
            cfg={"trace_profile": {"detail_sheet": "CasesTab", "summary_sheet": "SummaryTab"}},
        )
        self.assertEqual(profile["detail_sheet"], "CasesTab")
        single_wb = openpyxl.Workbook()
        single_ws = single_wb.active
        single_ws.append(["Ignored", "TraceDisposition", "CaseKey"])
        hdr_row, col_map = tee.find_header_columns(single_ws, profile["column_labels"])
        self.assertEqual(hdr_row, 1)
        self.assertEqual(col_map["case_id"], 3)
        self.assertEqual(col_map["disposition"], 2)
        trace_matrix = {
            "candidate_build": "rc-900",
            "rows": [
                {
                    "document_id": "URD",
                    "document_version": "v2.0",
                    "requirement_id": "REQ-01",
                    "source_anchor": "p:1",
                    "linked_cases": ["CASE-1"],
                    "executed_on_candidate": True,
                    "passed_on_candidate": True,
                    "changed_review_requested": False,
                    "disposition": "passed",
                }
            ],
        }
        report = tee.export_versioned_trace_workbook(
            template_path=src_xlsx,
            output_path=out_xlsx,
            trace_matrix=trace_matrix,
            profile=profile,
        )
        self.assertTrue(report["comparison"]["passed"])
        reopened = openpyxl.load_workbook(out_xlsx, data_only=False)
        self.assertEqual(reopened.sheetnames, ["SummaryTab", "CasesTab", "ReferenceData"])
        self.assertEqual(reopened["SummaryTab"]["B2"].value, "=COUNTA(CasesTab!A2:A3)")
        self.assertEqual(reopened["CasesTab"]["F2"].value, "Keep me")
        self.assertEqual(reopened["CasesTab"]["D2"].value, "passed")
        self.assertEqual(reopened["CasesTab"]["D3"].value, "unmapped")


if __name__ == "__main__":
    unittest.main()



def test_positive_cli_template_and_existing_file_boundary(tmp_path, monkeypatch, capsys):
    import json
    from pathlib import Path
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["export-excel", "--json"])
    assert tee.main() == 0
    output = json.loads(capsys.readouterr().out)
    path = Path(output["output_path"])
    sheet = openpyxl.load_workbook(path).active
    assert path.parent == tmp_path and sheet.max_row == 1 and sheet.max_column == 12
    assert {"Risk Probability", "Risk Impact"} <= {c.value for c in sheet[1]}
    saved = path.read_bytes()
    assert tee.main() == 1 and path.read_bytes() == saved


def test_negative_cli_markdown_and_actual_dimensions(tmp_path, monkeypatch, capsys):
    import json
    monkeypatch.chdir(tmp_path)
    md = tmp_path / "case input.md"
    dest = tmp_path / "case output.xlsx"
    monkeypatch.setattr(sys, "argv", ["export-excel", str(md), "-o", str(dest), "--json"])
    for content in ["As a user I want a receipt", "| A | B |\n|---|---|\n"]:
        md.write_text(content, encoding="utf-8")
        assert tee.main() == 1 and not dest.exists()
    md.write_text("| Case | Outcome |\n|---|---|\n| Pay | Receipt |\n", encoding="utf-8")
    capsys.readouterr()
    assert tee.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["columns"] == 2 and report["case_count"] == 1
    assert list(openpyxl.load_workbook(dest).active.values) == [("Case", "Outcome"), ("Pay", "Receipt")]

def test_cli_error_paths_keep_output_unchanged(tmp_path, monkeypatch, capsys):
    from tools.contrib import md_to_xlsx
    monkeypatch.chdir(tmp_path)
    output = tmp_path / "target.xlsx"
    source = tmp_path / "input.md"
    monkeypatch.setattr(sys, "argv", ["export-excel", str(source), "-o", str(output)])
    assert tee.main() == 1 and not output.exists()
    monkeypatch.setattr(sys, "argv", ["export-excel", "--template", "missing.xlsx"])
    assert tee.main() == 1 and "missing.xlsx" in capsys.readouterr().err
    template = tmp_path / "template.xlsx"
    openpyxl.Workbook().save(template)
    monkeypatch.setattr(sys, "argv", ["export-excel", "--template", str(template)])
    assert tee.main() == 1 and "Markdown" in capsys.readouterr().err
    monkeypatch.setattr(sys, "argv", ["export-excel", "-o", str(output)])
    monkeypatch.setattr(md_to_xlsx, "OPENPYXL_AVAILABLE", False)
    assert tee.main() == 1 and not output.exists()
    assert "openpyxl" in capsys.readouterr().err


def test_conflicting_tables_require_distinct_column_mappings(tmp_path):
    import pytest
    from tools.contrib.md_to_xlsx import create_styled_excel
    path = tmp_path / "mixed.xlsx"
    with pytest.raises(ValueError, match="column"):
        create_styled_excel([(["Case"], [["Pay"]]), (["Amount"], [["20"]])], path)
    assert not path.exists()


def test_workbook_save_failure_removes_partial_new_file(tmp_path, monkeypatch):
    import pytest
    from tools.contrib.md_to_xlsx import create_styled_excel

    def fail_save(_workbook, output):
        output.write(b"partial workbook")
        raise OSError("disk full")

    monkeypatch.setattr(openpyxl.Workbook, "save", fail_save)
    dest = tmp_path / "failed.xlsx"
    with pytest.raises(OSError, match="disk full"):
        create_styled_excel([(["A"], [])], dest, exclusive=True)
    assert not dest.exists()


def test_markdown_export_preserves_named_sheet_and_explicit_overwrite(tmp_path, monkeypatch, capsys):
    from tools.contrib.md_to_xlsx import create_styled_excel

    dest = tmp_path / "existing.xlsx"
    dest.write_bytes(b"old content")
    assert create_styled_excel([(["Case"], [["Payment"]])], dest) == 1
    assert openpyxl.load_workbook(dest).active["A2"].value == "Payment"

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["export-excel", "--sheet-name", "Payments"])
    assert tee.main() == 0
    assert "12 columns" in capsys.readouterr().out
    assert openpyxl.load_workbook(tmp_path / "test_cases_exported.xlsx").active.title == "Payments"


def test_markdown_export_keeps_badge_colors_and_dynamic_width(tmp_path):
    from tools.contrib.md_to_xlsx import create_styled_excel

    dest = tmp_path / "badges.xlsx"
    tables = [(["Risk", "Automatable", "Notes"], [
        ["critical", "yes", "Short"],
        ["medium", "partially", "A longer line to size\nshort"],
        ["low", "false", "Other"],
        ["unrated", "manual", "Last"],
    ])]
    assert create_styled_excel(tables, dest) == 4
    wb = openpyxl.load_workbook(dest)
    try:
        sheet = wb.active
        assert [sheet[f"A{row}"].fill.fgColor.rgb for row in range(2, 6)] == [
            "00FCE4D6", "00FFF2CC", "00E2EFDA", "00000000",
        ]
        assert [sheet[f"B{row}"].fill.fgColor.rgb for row in range(2, 6)] == [
            "00E2EFDA", "00FFF2CC", "00F2F2F2", "00000000",
        ]
        assert sheet.column_dimensions["C"].width == len("A longer line to size") + 3
    finally:
        wb.close()


def test_template_excel_exporter_runs_humanize_auto_audit(tmp_path, monkeypatch, capsys):
    import json as _json
    import sys

    src = tmp_path / "cases.md"
    src.write_text(
        "| TC ID | Title | Expected Result |\n"
        "| --- | --- | --- |\n"
        "| TC-01 | Submit order | System works properly and handles all edge cases. |\n",
        encoding="utf-8",
    )
    out = tmp_path / "out.xlsx"
    monkeypatch.setattr(sys, "argv", ["export-excel", str(src), "-o", str(out), "--json"])
    assert tee.main() == 0
    payload = _json.loads(capsys.readouterr().out)
    assert payload["humanize_audit"]["clean"] is False
    assert payload["humanize_audit"]["issue_count"] >= 2


def test_html_break_normalization_legacy_and_dynamic(tmp_path):
    """Ensures <br> variants become newlines across text columns in both legacy and dynamic templates."""
    import re

    br_pat = re.compile(r"<br\s*/?>", re.IGNORECASE)

    # 1. Legacy corporate layout
    legacy_tpl = tmp_path / "legacy_tpl.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sample"
    ws["A9"], ws["B9"], ws["I9"], ws["T9"] = "Testcase_ID", "Tên testcase", "Độ ưu tiên", "Kết quả hiện tại"
    wb.save(legacy_tpl)

    rows = [
        {"type": "precondition", "text": "Line A<br>Line B"},
        {
            "type": "case",
            "testcase_id": "TC_01",
            "tên testcase": "Check line breaks<br/>in title",
            "tiền điều kiện": "Pre 1<BR />Pre 2",
            "các bước thực hiện": "1. Open",
            "data test": "k1: v1<br>k2: v2<br/>k3: v3<BR />k4: v4<br>k5: v5",
            "kết quả mong đợi": "OK<br>Done",
            "notes": "Note 1<br/>Note 2",
            "ghi chú": "Env 1<BR />Env 2",
        },
        {
            "type": "case",
            "testcase_id": "TC_02",
            "tên testcase": "Plain row",
            "tiền điều kiện": "",
            "các bước thực hiện": "1. Submit",
            "data test": "single=1",
            "kết quả mong đợi": "",
            "notes": "",
            "ghi chú": "",
        },
    ]
    legacy_out = tmp_path / "legacy_out.xlsx"
    tee.clone_and_export_template(
        rows=rows,
        output_path=str(legacy_out),
        template_path=str(legacy_tpl),
        sample_sheet_name="Sample",
        target_sheet_name="Out",
        keep_other_sheets=False,
    )
    wb_leg = openpyxl.load_workbook(legacy_out, data_only=False)
    try:
        ws_leg = wb_leg["Out"]
        assert ws_leg.cell(11, 3).value == "Line A\nLine B"
        assert ws_leg.cell(12, 2).value == "Check line breaks\nin title"
        assert ws_leg.cell(12, 3).value == "Pre 1\nPre 2"
        assert ws_leg.cell(12, 5).value == "k1: v1\nk2: v2\nk3: v3\nk4: v4\nk5: v5"
        assert ws_leg.cell(12, 6).value == "OK\nDone"
        assert ws_leg.cell(12, 14).value == "Note 1\nNote 2"
        assert ws_leg.cell(12, 21).value == "Env 1\nEnv 2"
        assert ws_leg.row_dimensions[12].height >= 5 * 18
        assert ws_leg.cell(13, 5).value == "single=1"
        assert ws_leg.cell(13, 6).value in ("", None)
        for row in ws_leg.iter_rows(values_only=True):
            for val in row:
                if isinstance(val, str):
                    assert not br_pat.search(val), f"Found literal <br> in legacy cell: {val!r}"
    finally:
        wb_leg.close()

    # 2. Dynamic custom template layout
    dyn_tpl = tmp_path / "dyn_tpl.xlsx"
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    ws2.title = "Custom"
    ws2.append(["TC ID", "Title", "Precondition", "Steps", "Test Data", "Expected Result", "Notes"])
    wb2.save(dyn_tpl)

    dyn_out = tmp_path / "dyn_out.xlsx"
    tee.clone_and_export_template(
        rows=[rows[1]],
        output_path=str(dyn_out),
        template_path=str(dyn_tpl),
        sample_sheet_name="Custom",
        target_sheet_name="CustomOut",
        keep_other_sheets=False,
    )
    wb_dyn = openpyxl.load_workbook(dyn_out, data_only=False)
    try:
        ws_dyn = wb_dyn["CustomOut"]
        assert ws_dyn.cell(2, 2).value == "Check line breaks\nin title"
        assert ws_dyn.cell(2, 3).value == "Pre 1\nPre 2"
        assert ws_dyn.cell(2, 5).value == "k1: v1\nk2: v2\nk3: v3\nk4: v4\nk5: v5"
        assert ws_dyn.cell(2, 6).value == "OK\nDone"
        assert ws_dyn.cell(2, 7).value == "Env 1\nEnv 2"
        for row in ws_dyn.iter_rows(values_only=True):
            for val in row:
                if isinstance(val, str):
                    assert not br_pat.search(val), f"Found literal <br> in dynamic cell: {val!r}"
    finally:
        wb_dyn.close()
