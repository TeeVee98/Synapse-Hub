# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Four-scenario TDD suite for /manual 10/10 upgrades:
1. Condition-Action-Outcome (CAO) Spec-Mutation anti-false-positive & synonym alignment
2. Bounded stdlib/optional PDF BRD reader
3. Dynamic header/column/metadata template Excel exporter
4. One-command /manual enterprise flags (--openapi, --export-xlsx, --template, --run-review)
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import zlib

import openpyxl
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _build_minimal_pdf(pages: list[str], compress: bool = False) -> bytes:
    """Builds a minimal standards-compliant PDF 1.4 document with optional FlateDecode streams."""
    objs: list[bytes] = []
    # Object 1: Catalog, Object 2: Pages
    page_ids = [3 + i * 2 for i in range(len(pages))]
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objs.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objs.append(f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>\nendobj\n".encode("ascii"))

    for idx, page_text in enumerate(pages):
        page_id = 3 + idx * 2
        content_id = page_id + 1
        lines = [ln for ln in page_text.splitlines() if ln.strip()]
        stream_parts = [b"BT /F1 12 Tf 72 720 Td "]
        for line in lines:
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream_parts.append(f"({escaped}) Tj T* ".encode("latin-1"))
        stream_parts.append(b"ET")
        raw_stream = b"".join(stream_parts)
        if compress:
            payload = zlib.compress(raw_stream)
            stream_header = f"<< /Length {len(payload)} /Filter /FlateDecode >>".encode("ascii")
        else:
            payload = raw_stream
            stream_header = f"<< /Length {len(payload)} >>".encode("ascii")
        objs.append(
            f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R /Contents {content_id} 0 R >>\nendobj\n".encode("ascii")
        )
        objs.append(
            f"{content_id} 0 obj\n".encode("ascii")
            + stream_header
            + b"\nstream\n"
            + payload
            + b"\nendstream\nendobj\n"
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


SAMPLE_OPENAPI = {
    "openapi": "3.0.0",
    "info": {"title": "Checkout API", "version": "1.0.0"},
    "paths": {
        "/api/v1/orders": {
            "post": {
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["email", "quantity", "currency"],
                                "properties": {
                                    "email": {"type": "string", "format": "email", "maxLength": 100},
                                    "quantity": {"type": "integer", "minimum": 1, "maximum": 99},
                                    "currency": {"type": "string", "enum": ["USD", "VND"]},
                                },
                            }
                        }
                    },
                }
            }
        }
    },
}


SAMPLE_SUITE_MD = """<!-- synapse-linter-profile: default -->
# Manual Test Suite: Checkout Orders

| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| TC-01 | AC-01 | Orders | High | Create order with registered email | Customer logged in on checkout page | 1. Fill email and quantity 2. Click Submit | Order created with confirmation code displayed | P0 | `email="user@example.com"`, `quantity=2` | Yes | UI+API | @smoke @happy @req-ac-01 |
| TC-02 | AC-02 | Orders | High | Reject invalid email format on submit | Customer logged in on checkout page | 1. Enter malformed email 2. Click Submit | Validation fails and warning shown blocking order submission | P0 | `email="not-an-email"` | Yes | API | @negative @boundary @req-ac-02 |
| TC-03 | AC-01 | Orders | High | Reject quantity zero and 256-char email boundary | Customer logged in on checkout page | 1. Enter 256 chars email and quantity=0 2. Click Submit | HTTP 400 validation error blocking invalid quantity and max length exceeded | P1 | `quantity=0`, 256 chars email | Yes | API | @negative @boundary @req-ac-01 |
"""


def test_pillar1_cao_mutation_positive_and_negative_false_positive_defense(tmp_path: Path) -> None:
    """Positive & Negative: CAO mutation kills natural business outcomes while blocking negated-error happy-path false positives."""
    from tools.manual.manual_pipeline_adapter import run_spec_mutation_audit

    (tmp_path / ".git").mkdir(exist_ok=True)
    spec = tmp_path / "brd.md"
    spec.write_text(
        "# Feature: Checkout Email\n"
        "- Actor: Customer\n"
        "- Precondition: Logged in\n"
        "- AC-01: Customer submits email to create order.\n"
        "- AC-02: System must reject invalid email format with HTTP 400.\n",
        encoding="utf-8",
    )

    # Negative (False-Positive Defense): Happy-path TC whose expected result uses negated error wording
    # ("without error", "no 400 invalid message") MUST NOT kill M_BOUNDARY_INVERT::AC-02!
    fp_suite = tmp_path / "fp_suite.md"
    fp_suite.write_text(
        "| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| TC-01 | AC-01 | Orders | High | Create valid order | Logged in | 1. Enter valid email 2. Submit | Order created successfully without error | P0 | `email=\"a@b.com\"` | Yes | API | @happy @req-ac-01 |\n"
        "| TC-02 | AC-02 | Orders | High | Submit normal email happy path | Logged in | 1. Enter valid email 2. Submit | Order succeeds with no 400 invalid error message and khong bao loi | P0 | `email=\"a@b.com\"` | Yes | API | @happy @req-ac-02 |\n",
        encoding="utf-8",
    )
    fp_res = run_spec_mutation_audit(str(spec), (str(fp_suite),), repo_root=str(tmp_path))
    assert "M_BOUNDARY_INVERT::AC-02" in fp_res.survived_mutants
    assert any("TC-02" in item for item in fp_res.rejected_false_positives)

    # Positive (Natural Synonym Alignment): Natural outcome phrasing ("validation fails", "warning shown", "blocking")
    # paired with negative test input kills M_BOUNDARY_INVERT::AC-02 and M_FIELD_FAULT::email cleanly.
    good_suite = tmp_path / "good_suite.md"
    good_suite.write_text(SAMPLE_SUITE_MD, encoding="utf-8")
    good_res = run_spec_mutation_audit(str(spec), (str(good_suite),), repo_root=str(tmp_path))
    assert good_res.passed is True
    assert "M_BOUNDARY_INVERT::AC-02" in good_res.kill_evidence
    assert "M_FIELD_FAULT::email" in good_res.kill_evidence


def test_pillar2_pdf_spec_reader_positive_negative_and_boundary(tmp_path: Path) -> None:
    """Positive, Negative & Boundary: Reads plain & compressed .pdf BRDs with page provenance; rejects corrupt and image-only PDFs."""
    from tools.manual.manual_pipeline_adapter import extract_manual_spec_inventory
    from tools.orchestration.goldfish_review import read_bounded_spec_document, review_file

    brd_pages = [
        "# Feature: Enterprise PDF Checkout\nActor: Registered Customer\nPrecondition: User logged in",
        "AC-01: Customer submits valid email and quantity to create order.\nAC-02: System must reject invalid email format with HTTP 400.",
    ]

    # Positive: both uncompressed and FlateDecode compressed PDFs
    for compress in (False, True):
        pdf_path = tmp_path / f"brd_{'zlib' if compress else 'raw'}.pdf"
        pdf_path.write_bytes(_build_minimal_pdf(brd_pages, compress=compress))

        content, err, sources = read_bounded_spec_document(str(pdf_path))
        assert err is None
        assert content is not None
        assert "AC-01" in content and "AC-02" in content
        assert any(loc.startswith("page:1") for loc, _ in sources)
        assert any(loc.startswith("page:2") for loc, _ in sources)

        gf = review_file(str(pdf_path), mode="brd")
        assert gf["status"] != "ERROR"
        assert gf["score"] >= 60

        inv = extract_manual_spec_inventory(str(pdf_path), repo_root=str(tmp_path))
        assert set(inv.requirement_ids) == {"AC-01", "AC-02"}
        assert "email" in inv.detected_fields

    # Negative: corrupted non-PDF bytes fail closed
    corrupt_pdf = tmp_path / "corrupt.pdf"
    corrupt_pdf.write_bytes(b"NOT_A_PDF_HEADER_AT_ALL")
    content_c, err_c, _ = read_bounded_spec_document(str(corrupt_pdf))
    assert content_c is None
    assert err_c and "PDF" in err_c

    # Boundary: image-only PDF (valid PDF header/structure but zero text operators) fails closed with OCR hint
    empty_text_pdf = tmp_path / "scanned_image_only.pdf"
    empty_text_pdf.write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n")
    content_e, err_e, _ = read_bounded_spec_document(str(empty_text_pdf))
    assert content_e is None
    assert err_e and "OCR" in err_e


def test_pillar3_dynamic_template_excel_exporter_custom_layout_and_boundary(tmp_path: Path) -> None:
    """Positive & Boundary: Dynamic template detection handles custom header row, arbitrary column order, and labeled metadata without overwriting wrong cells."""
    from tools.contrib.template_excel_exporter import (
        clone_and_export_template,
        detect_template_layout,
        parse_testcases_from_markdown,
    )

    # Custom corporate template: metadata labels on rows 1-2, headers on row 4, custom column order
    tpl_path = tmp_path / "custom_corp_template.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "QA_Template"
    ws["A1"] = "Module Code"
    ws["B1"] = "OLD_MOD"
    ws["C1"] = "Author"
    ws["D1"] = "OLD_AUTHOR"
    ws["A2"] = "Module Name"
    ws["B2"] = "OLD_NAME"
    ws["E2"] = "DO_NOT_OVERWRITE_ME"

    # Row 4 custom header order (REQ ID first, TC ID second, etc.)
    custom_headers = ["REQ ID", "TC ID", "Test Title", "Test Steps", "Expected Result", "Priority", "Test Data"]
    for idx, col_title in enumerate(custom_headers, start=1):
        ws.cell(4, idx, col_title)
    ws.cell(5, 1, "STALE_REQ")
    ws.cell(5, 2, "STALE_TC")
    wb.save(str(tpl_path))

    wb_check = openpyxl.load_workbook(str(tpl_path))
    layout = detect_template_layout(wb_check["QA_Template"])
    assert layout["is_legacy"] is False
    assert layout["header_row"] == 4
    assert layout["start_row"] == 5
    assert layout["column_map"]["req_id"] == 1
    assert layout["column_map"]["case_id"] == 2
    assert layout["column_map"]["expected"] == 5
    assert layout["metadata_cells"]["module_code"] == "B1"
    assert layout["metadata_cells"]["author"] == "D1"

    rows = parse_testcases_from_markdown(SAMPLE_SUITE_MD)
    out_xlsx = tmp_path / "dynamic_out.xlsx"
    clone_and_export_template(
        rows=rows,
        output_path=str(out_xlsx),
        template_path=str(tpl_path),
        sample_sheet_name="QA_Template",
        target_sheet_name="Orders_QA",
        module_code="ORD-01",
        module_name="Checkout Orders",
        author="QA Lead",
    )

    wb_out = openpyxl.load_workbook(str(out_xlsx))
    out_ws = wb_out["Orders_QA"]
    assert out_ws["B1"].value == "ORD-01"
    assert out_ws["D1"].value == "QA Lead"
    assert out_ws["B2"].value == "Checkout Orders"
    assert out_ws["E2"].value == "DO_NOT_OVERWRITE_ME"
    assert out_ws.cell(4, 1).value == "REQ ID"
    assert out_ws.cell(5, 1).value == "AC-01"
    assert out_ws.cell(5, 2).value == "TC-01"
    assert out_ws.cell(6, 1).value == "AC-02"
    assert out_ws.cell(6, 2).value == "TC-02"

    # Boundary: empty workbook with no headers raises clear ValueError
    empty_wb = openpyxl.Workbook()
    with pytest.raises(ValueError, match="header"):
        detect_template_layout(empty_wb.active)


def test_pillar4_cli_one_command_openapi_export_xlsx_and_run_review(tmp_path: Path) -> None:
    """CLI & Resilience: agent-qa manual executes PDF BRD + --openapi + --export-xlsx + --run-review in one command and fails closed on missing OpenAPI."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "QA"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "qa@example.test"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text(".synapse/\nreports/\n", encoding="utf-8")

    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    pdf_spec = docs / "checkout_brd.pdf"
    pdf_spec.write_bytes(
        _build_minimal_pdf(
            [
                "# Feature: Checkout Orders\nActor: Customer\nPrecondition: Logged in",
                "AC-01: Customer creates order with required email (max 255 chars) and quantity.\n"
                "AC-02: System rejects invalid email format with HTTP 400.",
            ],
            compress=True,
        )
    )
    suite_md = docs / "checkout_suite.md"
    suite_md.write_text(SAMPLE_SUITE_MD, encoding="utf-8")
    openapi_file = docs / "openapi.json"
    openapi_file.write_text(json.dumps(SAMPLE_OPENAPI), encoding="utf-8")
    out_xlsx = tmp_path / "exports" / "checkout_cases.xlsx"

    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=tmp_path, check=True)

    proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "orchestration" / "workflow_cli.py"),
            "manual",
            "--repo-root", str(tmp_path),
            "--spec", str(pdf_spec),
            "--target", str(suite_md),
            "--openapi", str(openapi_file),
            "--export-xlsx", str(out_xlsx),
            "--sheet-name", "Orders",
            "--run-review",
            "--mode", "full",
            "--milestone", "M1",
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["passed"] is True
    assert payload["manual_red"]["status"] == "CERTIFIED_RED"
    assert payload["manual_green"]["passed"] is True
    assert payload["spec_mutation"]["passed"] is True
    assert payload["openapi_reconciliation"]["endpoint"] == "/api/v1/orders"
    assert payload["openapi_reconciliation"]["discrepancies_count"] >= 1
    assert payload["xlsx_export"]["passed"] is True
    assert out_xlsx.is_file()
    assert payload["manual_review"]["verdict"] in ("APPROVED", "APPROVED_WITH_NOTES")

    # Negative CLI: nonexistent --openapi path fails closed
    proc_bad = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "orchestration" / "workflow_cli.py"),
            "manual",
            "--repo-root", str(tmp_path),
            "--spec", str(pdf_spec),
            "--target", str(suite_md),
            "--openapi", str(docs / "missing_openapi.json"),
            "--mode", "audit",
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc_bad.returncode == 1
    bad_payload = json.loads(proc_bad.stdout)
    assert bad_payload["passed"] is False
    assert "OpenAPI" in bad_payload["error"]
