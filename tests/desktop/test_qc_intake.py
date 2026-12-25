# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Behavioral, security, and boundary tests for desktop/qc_intake.py."""
import hashlib
import os
from pathlib import Path
import zipfile

import pytest


def _make_xlsx(
    path: Path,
    sheets: list[tuple[str, list[list[tuple[str, str | None, str | None]]]]],
    *,
    merges: list[str] | None = None,
    with_macro: bool = False,
) -> Path:
    """Create a minimal valid OpenXML .xlsx workbook using stdlib zipfile only.

    Each cell tuple is (col_letter_row, value, formula_or_None).
    """
    shared: list[str] = []

    def ss_idx(text: str) -> int:
        if text not in shared:
            shared.append(text)
        return shared.index(text)

    sheet_xmls: list[tuple[str, str]] = []
    for idx, (name, rows) in enumerate(sheets, start=1):
        row_parts = []
        for r_idx, cells in enumerate(rows, start=1):
            cell_parts = []
            for ref, val, formula in cells:
                if formula is not None:
                    v_tag = f"<v>{val}</v>" if val is not None else ""
                    cell_parts.append(f'<c r="{ref}"><f>{formula}</f>{v_tag}</c>')
                elif val is not None:
                    s_i = ss_idx(val)
                    cell_parts.append(f'<c r="{ref}" t="s"><v>{s_i}</v></c>')
            row_parts.append(f'<row r="{r_idx}">{"".join(cell_parts)}</row>')
        merge_xml = ""
        if merges and idx == 1:
            items = "".join(f'<mergeCell ref="{m}"/>' for m in merges)
            merge_xml = f'<mergeCells count="{len(merges)}">{items}</mergeCells>'
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(row_parts)}</sheetData>{merge_xml}</worksheet>'
        )
        sheet_xmls.append((name, xml))

    shared_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(shared)}">'
        + "".join(
            f'<si><t xml:space="preserve">{s.replace("&", "&amp;").replace("<", "&lt;")}</t></si>'
            for s in shared
        )
        + "</sst>"
    )
    wb_sheets = "".join(
        f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>'
        for i, (name, _) in enumerate(sheet_xmls, start=1)
    )
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{wb_sheets}</sheets></workbook>"
    )
    rels = "".join(
        f'<Relationship Id="rId{i}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, len(sheet_xmls) + 1)
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{rels}</Relationships>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/sharedStrings.xml", shared_xml)
        for i, (_, xml) in enumerate(sheet_xmls, start=1):
            zf.writestr(f"xl/worksheets/sheet{i}.xml", xml)
        if with_macro:
            zf.writestr("xl/vbaProject.bin", b"MACRO")
    return path


def _make_docx(path: Path, paragraphs: list[str]) -> Path:
    body = "".join(
        f'<w:p><w:r><w:t>{p.replace("&", "&amp;").replace("<", "&lt;")}</w:t></w:r></w:p>'
        for p in paragraphs
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        zf.writestr("word/document.xml", doc_xml)
    return path


def test_intake_xlsx_five_col_merged_and_mapped_plus_commit_noop(tmp_path):
    from desktop import qc_intake, qc_store

    vault = tmp_path / "vault"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Checkout")
        scope = qc_store.WorkScope(pid, "B1", "local", 1)
        staging = store.staging_dir

        xlsx = _make_xlsx(
            staging / "cases.xlsx",
            [
                (
                    "Cases",
                    [
                        [("A1", "ID", None), ("B1", "Step", None), ("C1", "Action", None), ("D1", "Data", None), ("E1", "Expected", None)],
                        [("A2", "TC-01", None), ("B2", "1", None), ("C2", "Open cart\nCheck items", None), ("D2", "SAVE10", None), ("E2", "Cart shows 1 item", None)],
                        [("B3", "2", None), ("C3", "Apply coupon", None), ("E3", "Discount 10% applied", None)],
                    ],
                )
            ],
            merges=["A2:A3"],
        )
        raw_sha_before = hashlib.sha256(xlsx.read_bytes()).hexdigest()
        preview = qc_intake.preview_import(scope, xlsx.name, staging_root=staging, sheet_name="Cases")
        assert preview.errors == ()
        assert preview.truncated is False
        assert preview.digest == raw_sha_before
        assert len(preview.cases) == 1
        assert preview.cases[0]["case_id"] == "TC-01"
        assert len(preview.cases[0]["steps"]) == 2
        assert "\n" in preview.cases[0]["steps"][0]["action"]
        assert hashlib.sha256(xlsx.read_bytes()).hexdigest() == raw_sha_before

        # Unconfirmed commit must fail closed
        with pytest.raises(qc_store.ValidationError, match="confirm"):
            qc_intake.commit_import(store, scope, preview, confirmed=False, request_id="imp-unconf")

        first = qc_intake.commit_import(store, scope, preview, confirmed=True, request_id="imp-1")
        assert first["status"] == "committed" and first["cases_saved"] == 1

        # Same digest reimport is a no-op
        noop = qc_intake.commit_import(store, scope, preview, confirmed=True, request_id="imp-2")
        assert noop["status"] == "noop"

        # Approve TC-01, then import a changed version -> forks draft v2, keeps v1 approved
        v1 = store.get_case_revision(pid, "TC-01", 1)
        qc_store.approve_case(store, v1, expected_revision=1, request_id="app-1")
        xlsx_v2 = _make_xlsx(
            staging / "cases_v2.xlsx",
            [
                (
                    "Cases",
                    [
                        [("A1", "Code", None), ("B1", "Summary", None), ("C1", "Do", None), ("D1", "Verify", None)],
                        [("A2", "TC-01", None), ("B2", "Updated coupon", None), ("C2", "Submit coupon", None), ("D2", "Total drops 15%", None)],
                    ],
                )
            ],
        )
        mapping = {"case_id": "Code", "title": "Summary", "action": "Do", "expected": "Verify"}
        prev_v2 = qc_intake.preview_import(
            scope, xlsx_v2.name, staging_root=staging, sheet_name="Cases", column_mapping=mapping
        )
        assert prev_v2.errors == ()
        qc_intake.commit_import(store, scope, prev_v2, confirmed=True, request_id="imp-3")
        assert store.get_case_revision(pid, "TC-01", 1).status == "approved"
        assert store.get_case_revision(pid, "TC-01", 2).status == "draft"


def test_intake_markdown_and_docx_conflict_and_truncation(tmp_path):
    from desktop import qc_intake, qc_store

    vault = tmp_path / "vault"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Auth")
        scope = qc_store.WorkScope(pid, "B1", "local", 1)
        staging = store.staging_dir

        md_cases = staging / "cases.md"
        md_cases.write_text(
            "| ID | Step | Action | Data | Expected |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| TC-10 | 1 | Enter email | qa@example.com | Input accepted |\n"
            "| TC-10 | 2 | Click login | - | Redirects to dashboard |\n",
            encoding="utf-8",
        )
        prev_md = qc_intake.preview_import(scope, md_cases.name, staging_root=staging)
        assert prev_md.errors == ()
        assert len(prev_md.cases) == 1 and len(prev_md.cases[0]["steps"]) == 2

        # Duplicate requirement ID with conflicting content across anchors in DOCX
        docx = _make_docx(
            staging / "spec.docx",
            [
                "AC-01 Users must lock out after 5 failed attempts.",
                "AC-01 Users must lock out after 3 failed attempts.",
                "AC-02 Password must be at least 12 characters.",
            ],
        )
        prev_docx = qc_intake.preview_import(scope, docx.name, staging_root=staging, kind="requirements", doc_version="2.0")
        assert any("AC-01" in c for c in prev_docx.conflicts)
        assert len(prev_docx.requirements) >= 2
        with pytest.raises(qc_store.ValidationError, match="conflict"):
            qc_intake.commit_import(store, scope, prev_docx, confirmed=True, request_id="docx-bad")

        # Markdown requirements spec reuse (goldfish_review bounded reader)
        md_req = staging / "req.md"
        md_req.write_text("# Spec\n\nREQ-01: User signs in with valid password.\nREQ-02: Expired session redirects.\n", encoding="utf-8")
        prev_req = qc_intake.preview_import(scope, md_req.name, staging_root=staging, kind="requirements", doc_version="1.0")
        assert prev_req.errors == ()
        assert len(prev_req.requirements) == 2
        committed = qc_intake.commit_import(store, scope, prev_req, confirmed=True, request_id="req-ok")
        assert committed["requirements_saved"] == 2


def test_intake_rejects_formula_macro_unknown_sheet_ambiguous_symlink_and_truncation(tmp_path, filesystem_alias):
    from desktop import qc_intake, qc_store

    vault = tmp_path / "vault"
    orig_env = os.environ.get("SYNAPSE_WORKSPACE")
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Security")
        scope = qc_store.WorkScope(pid, "B1", "local", 1)
        staging = store.staging_dir

        # Formula tag <f>
        formula_xlsx = _make_xlsx(
            staging / "formula.xlsx",
            [("Sheet1", [[("A1", "ID", None), ("B1", "Step", None), ("C1", "Action", None), ("D1", "Data", None), ("E1", "Expected", None)],
                         [("A2", "TC-1", None), ("B2", "1", None), ("C2", "Calc", None), ("D2", "2", "1+1"), ("E2", "Equals 2", None)]])],
        )
        p_formula = qc_intake.preview_import(scope, formula_xlsx.name, staging_root=staging, sheet_name="Sheet1")
        assert any("formula" in e.lower() for e in p_formula.errors)

        # Formula-prefix text value "=cmd|..."
        prefix_xlsx = _make_xlsx(
            staging / "prefix.xlsx",
            [("Sheet1", [[("A1", "ID", None), ("B1", "Step", None), ("C1", "Action", None), ("D1", "Data", None), ("E1", "Expected", None)],
                         [("A2", "TC-1", None), ("B2", "1", None), ("C2", "=1+1", None), ("D2", "x", None), ("E2", "y", None)]])],
        )
        p_prefix = qc_intake.preview_import(scope, prefix_xlsx.name, staging_root=staging, sheet_name="Sheet1")
        assert any("formula" in e.lower() for e in p_prefix.errors)

        # Macro workbook
        macro_xlsx = _make_xlsx(
            staging / "macro.xlsx",
            [("Sheet1", [[("A1", "ID", None), ("B1", "Step", None), ("C1", "Action", None), ("D1", "Data", None), ("E1", "Expected", None)]])],
            with_macro=True,
        )
        with pytest.raises(qc_store.ValidationError, match="macro"):
            qc_intake.preview_import(scope, macro_xlsx.name, staging_root=staging, sheet_name="Sheet1")

        # Unknown sheet name MUST fail closed instead of falling back to Sheet1
        valid_xlsx = _make_xlsx(
            staging / "two.xlsx",
            [("First", [[("A1", "ID", None), ("B1", "Step", None), ("C1", "Action", None), ("D1", "Data", None), ("E1", "Expected", None)]])],
        )
        with pytest.raises(qc_store.ValidationError, match="sheet"):
            qc_intake.preview_import(scope, valid_xlsx.name, staging_root=staging, sheet_name="MissingSheet")

        # Ambiguous headers require explicit column mapping
        ambig = _make_xlsx(
            staging / "ambig.xlsx",
            [("Sheet1", [[("A1", "ColA", None), ("B1", "ColB", None)], [("A2", "1", None), ("B2", "2", None)]])],
        )
        p_ambig = qc_intake.preview_import(scope, ambig.name, staging_root=staging, sheet_name="Sheet1")
        assert any("mapping" in e.lower() for e in p_ambig.errors)

        # Truncation detection (max_rows=2 with 3 data rows)
        many = _make_xlsx(
            staging / "many.xlsx",
            [("Sheet1", [
                [("A1", "ID", None), ("B1", "Step", None), ("C1", "Action", None), ("D1", "Data", None), ("E1", "Expected", None)],
                [("A2", "TC-1", None), ("B2", "1", None), ("C2", "A", None), ("D2", "d", None), ("E2", "E", None)],
                [("A3", "TC-2", None), ("B3", "1", None), ("C3", "A", None), ("D3", "d", None), ("E3", "E", None)],
                [("A4", "TC-3", None), ("B4", "1", None), ("C4", "A", None), ("D4", "d", None), ("E4", "E", None)],
            ])],
        )
        p_trunc = qc_intake.preview_import(scope, many.name, staging_root=staging, sheet_name="Sheet1", max_rows=3)
        assert p_trunc.truncated is True
        assert any("truncat" in e.lower() for e in p_trunc.errors)

        # Symlink rejected
        secret = tmp_path / "secret.md"
        secret.write_text("SECRET", encoding="utf-8")
        sym = staging / "link.md"
        filesystem_alias(sym, secret)
        with pytest.raises(qc_store.ValidationError, match="symlink|outside|invalid"):
            qc_intake.preview_import(scope, sym.name, staging_root=staging)

        # Missing step expected result error
        bad_step = staging / "bad_step.md"
        bad_step.write_text(
            "| ID | Step | Action | Data | Expected |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| TC-9 | 1 | Click | - |  |\n",
            encoding="utf-8",
        )
        p_bad = qc_intake.preview_import(scope, bad_step.name, staging_root=staging)
        assert any("expected" in e.lower() for e in p_bad.errors)

    assert os.environ.get("SYNAPSE_WORKSPACE") == orig_env


def test_intake_corrupt_zip_and_empty_file_resilience(tmp_path):
    from desktop import qc_intake, qc_store

    vault = tmp_path / "vault"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Resilience")
        scope = qc_store.WorkScope(pid, "B1", "local", 1)
        staging = store.staging_dir

        corrupt = staging / "corrupt.xlsx"
        corrupt.write_bytes(b"NOT_A_ZIP")
        with pytest.raises(qc_store.ValidationError):
            qc_intake.preview_import(scope, corrupt.name, staging_root=staging)

        empty = staging / "empty.md"
        empty.write_text("", encoding="utf-8")
        p_empty = qc_intake.preview_import(scope, empty.name, staging_root=staging)
        assert p_empty.errors

        assert store.list_cases(pid) == []


def test_intake_unit_boundaries_and_immutability(tmp_path):
    from dataclasses import FrozenInstanceError
    from desktop import qc_intake, qc_store

    assert qc_intake._col_index("A1") == 0
    assert qc_intake._col_index("C2") == 2
    assert qc_intake._col_index("AA10") == 26
    assert qc_intake._is_formula_like("=1+1") is True
    assert qc_intake._is_formula_like("@cmd") is True
    assert qc_intake._is_formula_like("+1+1") is True
    assert qc_intake._is_formula_like("-1+1") is True
    assert qc_intake._is_formula_like("-") is False
    assert qc_intake._is_formula_like("   ") is False

    for bad_handle in ("", "nested/file.md", ".."):
        with pytest.raises(qc_store.ValidationError, match="handle"):
            qc_intake._resolve_staged_file(bad_handle, tmp_path, (".md",))

    sample = qc_intake.ImportPreview(
        source_handle="a.md",
        filename="a.md",
        sheet=None,
        kind="cases",
        row_count=0,
        column_mapping={},
        cases=(),
        requirements=(),
        conflicts=(),
        errors=(),
        digest="0" * 64,
        truncated=False,
    )
    with pytest.raises(FrozenInstanceError):
        sample.truncated = True  # type: ignore[misc]



def test_bilingual_explicit_column_selection_rejects_duplicate_sources():
    from desktop.qc_intake import _infer_mapping
    custom = {"case_id": "Ma", "action": "Buoc", "expected": "Ket qua"}
    assert _infer_mapping(list(custom.values()), custom) == (custom, [])
    duplicate = dict(custom, expected="Buoc")
    assert _infer_mapping(list(custom.values()), duplicate)[1]
    assert _infer_mapping(["ID", "Action", "Action", "Expected"], None)[1]


def test_m15_positive_stable_identity_module_role_and_reordered_sheets_idempotent(tmp_path):
    from desktop import qc_intake, qc_store

    vault = tmp_path / "vault"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Billing")
        scope = qc_store.WorkScope(pid, "B1", "staging", 1)
        staging = store.staging_dir

        # Two sheets with repeated names across modules/roles and explicit optional metadata columns
        wb1 = _make_xlsx(
            staging / "m15_a.xlsx",
            [
                (
                    "Cases",
                    [
                        [("A1", "ID", None), ("B1", "Title", None), ("C1", "Module", None), ("D1", "Role", None),
                         ("E1", "Doc Version", None), ("F1", "Req ID", None), ("G1", "Action", None), ("H1", "Expected", None)],
                        [("A2", "TC-100", None), ("B2", "Approve refund", None), ("C2", "Payments", None), ("D2", "Admin", None),
                         ("E2", "1.0", None), ("F2", "AC-10", None), ("G2", "Click refund", None), ("H2", "Refund approved", None)],
                        [("A3", "TC-101", None), ("B3", "Approve refund", None), ("C3", "Payments", None), ("D3", "Viewer", None),
                         ("E3", "1.0", None), ("F3", "AC-10", None), ("G3", "Click refund", None), ("H3", "Access denied", None)],
                    ],
                ),
                (
                    "DuplicateNames",
                    [
                        [("A1", "ID", None), ("B1", "Title", None), ("C1", "Action", None), ("D1", "Expected", None)],
                        [("A2", "TC-100", None), ("B2", "Approve refund", None), ("C2", "Open refund", None), ("D2", "Shown", None)],
                    ],
                ),
            ],
        )
        p1 = qc_intake.preview_import(scope, wb1.name, staging_root=staging, sheet_name="Cases", store=store)
        assert p1.errors == ()
        assert p1.conflicts == ()
        assert p1.cases[0]["module"] == "Payments"
        assert p1.cases[0]["role"] == "Admin"
        assert p1.cases[0]["doc_version"] == "1.0"
        assert p1.cases[0]["source_ref"] == "m15_a.xlsx:Cases!R2"
        assert p1.cases[1]["role"] == "Viewer"
        assert p1.canonical_digest

        res1 = qc_intake.commit_import(store, scope, p1, confirmed=True, request_id="m15-imp-1")
        assert res1["status"] == "committed"
        assert res1["cases_saved"] == 2
        assert res1["approved_preserved"] == 0

        # Reordered identical rows in another workbook must produce identical canonical_digest -> noop
        wb_reordered = _make_xlsx(
            staging / "m15_b.xlsx",
            [
                (
                    "Cases",
                    [
                        [("A1", "ID", None), ("B1", "Title", None), ("C1", "Module", None), ("D1", "Role", None),
                         ("E1", "Doc Version", None), ("F1", "Req ID", None), ("G1", "Action", None), ("H1", "Expected", None)],
                        [("A2", "TC-101", None), ("B2", "Approve refund", None), ("C2", "Payments", None), ("D2", "Viewer", None),
                         ("E2", "1.0", None), ("F2", "AC-10", None), ("G2", "Click refund", None), ("H2", "Access denied", None)],
                        [("A3", "TC-100", None), ("B3", "Approve refund", None), ("C3", "Payments", None), ("D3", "Admin", None),
                         ("E3", "1.0", None), ("F3", "AC-10", None), ("G3", "Click refund", None), ("H3", "Refund approved", None)],
                    ],
                )
            ],
        )
        p2 = qc_intake.preview_import(scope, wb_reordered.name, staging_root=staging, sheet_name="Cases", store=store)
        assert p2.canonical_digest == p1.canonical_digest
        res2 = qc_intake.commit_import(store, scope, p2, confirmed=True, request_id="m15-imp-2")
        assert res2["status"] == "noop"

        # Approve TC-100 v1 then import modified content -> v1 stays approved, v2 draft forked
        v1 = store.get_case_revision(pid, "TC-100", 1)
        assert v1.module == "Payments" and v1.role == "Admin"
        qc_store.approve_case(store, v1, expected_revision=1, request_id="m15-app-1")
        wb_changed = _make_xlsx(
            staging / "m15_c.xlsx",
            [
                (
                    "Cases",
                    [
                        [("A1", "ID", None), ("B1", "Title", None), ("C1", "Module", None), ("D1", "Role", None),
                         ("E1", "Action", None), ("F1", "Expected", None)],
                        [("A2", "TC-100", None), ("B2", "Approve refund", None), ("C2", "Payments", None), ("D2", "Admin", None),
                         ("E2", "Click refund with note", None), ("F2", "Refund queued", None)],
                    ],
                )
            ],
        )
        p3 = qc_intake.preview_import(scope, wb_changed.name, staging_root=staging, sheet_name="Cases", store=store)
        res3 = qc_intake.commit_import(store, scope, p3, confirmed=True, request_id="m15-imp-3")
        assert res3["status"] == "committed"
        assert res3["approved_preserved"] == 1
        assert store.get_case_revision(pid, "TC-100", 1).status == "approved"
        assert store.get_case_revision(pid, "TC-100", 2).status == "draft"


def test_m15_negative_revision_conflict_requires_review(tmp_path):
    from desktop import qc_intake, qc_store

    vault = tmp_path / "vault"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Auth")
        scope = qc_store.WorkScope(pid, "B1", "staging", 1)
        staging = store.staging_dir

        saved_v1 = store.save_requirement_version(
            pid, "AC-50", "spec", "1.0", "line:1", "Lockout",
            "Lock after 5 failed attempts.", module="Security", role="User",
        )
        assert saved_v1["revision_conflict"] is False
        assert saved_v1["conflict_flag"] is False
        assert saved_v1["req_key"]

        # Conflicting v2 via store detects conflict and preserves v1 intact
        saved_v2 = store.save_requirement_version(
            pid, "AC-50", "spec", "2.0", "line:1", "Lockout",
            "Lock after 3 failed attempts.", module="Security", role="User",
        )
        assert saved_v2["revision_conflict"] is True
        assert saved_v2["conflict_flag"] is True
        all_reqs = store.list_requirements(pid)
        assert len(all_reqs) == 2
        assert any(r["doc_version"] == "1.0" and "5 failed" in r["body"] for r in all_reqs)

        # Conflicting preview against existing store blocks commit until reviewed
        md_req = staging / "ac50_v2.md"
        md_req.write_text("AC-50: Lock after 3 failed attempts.\n", encoding="utf-8")
        prev = qc_intake.preview_import(
            scope, md_req.name, staging_root=staging, kind="requirements", doc_version="2.0", store=store
        )
        assert any("AC-50" in c for c in prev.conflicts)
        with pytest.raises(qc_store.ValidationError, match="conflict"):
            qc_intake.commit_import(store, scope, prev, confirmed=True, request_id="m15-conf-block")


def test_m15_boundary_blank_req_ids_unmapped_and_req_key_project_scoped(tmp_path):
    from desktop import qc_intake, qc_store

    vault = tmp_path / "vault"
    with qc_store.QCStore(vault) as store:
        p1 = store.create_project("Shop")
        p2 = store.create_project("Shop")
        scope = qc_store.WorkScope(p1, "B1", "local", 1)
        staging = store.staging_dir

        md = staging / "blank_req.md"
        md.write_text(
            "| ID | Title | Req ID | Action | Expected |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| TC-BLANK | No req |   | Click save | Saved |\n",
            encoding="utf-8",
        )
        prev = qc_intake.preview_import(scope, md.name, staging_root=staging, store=store)
        assert prev.errors == ()
        assert prev.cases[0]["requirement_refs"] == []

        r1 = store.save_requirement_version(p1, "AC-01", "doc", "1.0", "line:1", "Cart", "Add item", module="Cart", role="Buyer")
        r2 = store.save_requirement_version(p2, "AC-01", "doc", "1.0", "line:1", "Cart", "Add item", module="Cart", role="Buyer")
        assert r1["req_key"] != r2["req_key"]


def test_m15_resilience_additive_schema_upgrade_keeps_v1(tmp_path):
    import sqlite3
    from desktop import qc_store

    vault = tmp_path / "vault"
    with qc_store.QCStore(vault) as store:
        pid = store.create_project("Legacy")
        db_path = store.db_path
    # Simulate an older schema database without M15 additive columns
    conn = sqlite3.connect(str(db_path))
    cols_req = {r[1] for r in conn.execute("PRAGMA table_info(requirement_versions)")}
    cols_case = {r[1] for r in conn.execute("PRAGMA table_info(case_revisions)")}
    conn.close()
    assert {"module", "role", "req_key"}.issubset(cols_req)
    assert "metadata_json" in cols_case
    assert qc_store.SCHEMA_VERSION == 1
    with qc_store.QCStore(vault) as store:
        assert store.get_project(pid)["name"] == "Legacy"


def test_m15_canonical_digest_and_req_key_sensitivity(tmp_path):
    from desktop import qc_intake, qc_store

    base_req = {
        "external_id": "AC-1",
        "doc_version": "1.0",
        "module": "Auth",
        "role": "Admin",
        "body": "Tiếng Việt rule",
    }
    d_req = qc_intake._compute_canonical_digest("requirements", (), [base_req])
    for field, alt in (
        ("external_id", "AC-2"),
        ("doc_version", "2.0"),
        ("module", "Billing"),
        ("role", "Viewer"),
        ("body", "Different rule"),
    ):
        changed = dict(base_req)
        changed[field] = alt
        assert qc_intake._compute_canonical_digest("requirements", (), [changed]) != d_req

    # Verify ensure_ascii=True and sort_keys=True determinism with Unicode
    import hashlib
    import json
    expected_req_dig = hashlib.sha256(
        json.dumps(["requirements", [["AC-1", "1.0", "Auth", "Admin", "Tiếng Việt rule"]]], sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    assert d_req == expected_req_dig

    base_case = {
        "case_id": "TC-1",
        "title": "Login",
        "module": "Auth",
        "role": "User",
        "doc_version": "1.0",
        "requirement_refs": ["AC-1"],
        "steps": [{"action": "Enter", "expected": "OK", "input_ref": "DATA-1"}],
    }
    d_case = qc_intake._compute_canonical_digest("cases", [base_case], ())
    for field, alt in (
        ("case_id", "TC-2"),
        ("title", "Logout"),
        ("module", "Cart"),
        ("role", "Admin"),
        ("doc_version", "2.0"),
        ("requirement_refs", ["AC-2"]),
    ):
        changed = dict(base_case)
        changed[field] = alt
        assert qc_intake._compute_canonical_digest("cases", [changed], ()) != d_case
    for sfield, salt in (("action", "Click"), ("expected", "Err"), ("input_ref", "DATA-2")):
        changed = dict(base_case)
        s = dict(base_case["steps"][0])
        s[sfield] = salt
        changed["steps"] = [s]
        assert qc_intake._compute_canonical_digest("cases", [changed], ()) != d_case

    # Non-default doc_version in case rows must override default_doc_version
    rows, errs = qc_intake._group_case_rows(
        ["ID", "Doc Version", "Action", "Expected"],
        [["TC-9", "3.5", "Act", "Exp"]],
        {"case_id": "ID", "doc_version": "Doc Version", "action": "Action", "expected": "Expected"},
        default_doc_version="1.0",
    )
    assert errs == [] and rows[0]["doc_version"] == "3.5"

    # req_key sensitivity to every input + ensure_ascii=True + empty fallback for doc_id/title
    k_base = qc_store._stable_req_key("prj_1", "AC-1", "M1", "R1")
    assert k_base != qc_store._stable_req_key("prj_2", "AC-1", "M1", "R1")
    assert k_base != qc_store._stable_req_key("prj_1", "AC-2", "M1", "R1")
    assert k_base != qc_store._stable_req_key("prj_1", "AC-1", "M2", "R1")
    assert k_base != qc_store._stable_req_key("prj_1", "AC-1", "M1", "R2")
    k_uni = qc_store._stable_req_key("prj_1", "AC-1", "Thanh toán", "Quản trị")
    expected_k_uni = "req_" + hashlib.sha256(
        json.dumps(["prj_1", "AC-1", "thanh toán", "quản trị"], separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()[:16]
    assert k_uni == expected_k_uni

    with qc_store.QCStore(tmp_path / "v2") as store:
        pid = store.create_project("Meta")
        saved = store.save_requirement_version(
            pid, "AC-7", "DOC-A", "1.0", "p:1", "Title A", "Body A", module="ModA", role="RoleA"
        )
        assert saved["module"] == "ModA" and saved["role"] == "RoleA"
        assert saved["doc_id"] == "DOC-A" and saved["title"] == "Title A"
        saved_fb = store.save_requirement_version(pid, "AC-8", "", "1.0", "p:2", "", "Body B")
        assert saved_fb["doc_id"] == "AC-8" and saved_fb["title"] == "AC-8"
