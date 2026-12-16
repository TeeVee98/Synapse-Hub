# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Four-scenario TDD test suite for /manual workflow and pipeline adapter optimizations."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


MULTILINE_VI_BRD = """# Feature: Quan ly phieu giao dich va phe duyet

## Actor & Preconditions
- Vai tro: Nhan vien kho va Quan ly phe duyet
- Tien dieu kien: Nguoi dung da dang nhap hop le vao he thong ERP.

## Business Rules & Acceptance Criteria
- REQ-01: Tao moi don hang voi ghi chu va danh sach chon nhieu muc:
  - Mat khau xac nhan toi thieu 8 ky tu va toi da 20 ky tu.
  - Khong cho phep bo trong truong bat buoc, tra ve HTTP 400.
- REQ-02: Phan quyen truy cap don hang:
  - Nhan vien thuong khong co quyen xem don cua nguoi dung khac, tra ve HTTP 403.
- REQ-03: Gui don hang dong thoi:
  - Bam dup nut xac nhan khong tao trung don hang, tra ve HTTP 409.
- REQ-04: Cau hinh lich dinh ky, trinh soan thao van ban, thanh truot han muc, bang du lieu, va bieu thuc cong thuc:
  - Ho tro chon danh sach tha xuong, o chon nhieu, o kiem, mo ta chi tiet, thanh truot, trinh soan thao, goi y tu dong, lich dinh ky, ma json, va luoi du lieu.
"""


SUITE_PART_1 = """<!-- synapse-linter-profile: auth-payment -->
# Manual Test Suite Part 1

| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| TC-01 | REQ-01 | Order | High | Create order with valid password and details | Authenticated ERP staff on create order screen | 1. Fill required order details and 10-char password 2. Click Submit | HTTP 201 returned and order status displays Created | P0 | `pass="Abcd123456"` | Yes | UI+API | @smoke @happy @req-req-01 |
| TC-02 | REQ-01 | Order | High | Reject password below minimum length | Authenticated ERP staff on create order screen | 1. Enter 7-character password and submit | HTTP 400 validation error returned stating password minimum length is 8 | P0 | `pass="Abc123!"` | Yes | API | @negative @boundary @req-req-01 |
| TC-03 | REQ-01 | Order | High | Reject whitespace-only order notes | Authenticated ERP staff on create order screen | 1. Enter spaces only in notes field 2. Click Submit | HTTP 400 validation error returned after trim rejecting empty notes | P1 | `notes="   "` | Yes | API | @negative @boundary @req-req-01 |
| TC-04 | REQ-02 | Security | Critical | Block cross-user order access via RBAC | Staff A logged in; Staff B owns order ORD-88 | 1. Request GET /api/orders/ORD-88 as Staff A | HTTP 403 Forbidden returned and Staff B data is denied | P0 | `order_id="ORD-88"` | Yes | API | @security @rbac @idor @req-req-02 |
"""


SUITE_PART_2 = """<!-- synapse-linter-profile: auth-payment -->
# Manual Test Suite Part 2

| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| TC-05 | REQ-03 | Order | Critical | Prevent duplicate order on rapid double submit | Staff A on order confirmation modal | 1. Double-click Submit within 100ms with same Idempotency-Key | Single order created, duplicate request rejected with HTTP 409 Conflict | P0 | `idempotency_key="idem-42"` | Yes | API | @security @resilience @race @req-req-03 |
| TC-06 | REQ-03 | Order | High | Preserve pending state on Slow 3G browser refresh interrupt | Staff A submitting order under Slow 3G network | 1. Click Submit 2. Press F5 refresh before gateway response returns | Pending reconciliation state preserved without duplicate charge or timeout crash | P1 | `network="slow-3g"` | Yes | UI | @resilience @req-req-03 |
| TC-07 | REQ-04 | Config | Medium | Reject malformed cron schedule and invalid JSON formula | Admin on schedule configuration page | 1. Enter invalid cron expression and broken JSON 2. Click Save | HTTP 400 validation error returned rejecting invalid schedule and JSON syntax | P1 | `cron="99 * *"`, `json="{bad"` | Yes | API | @negative @req-req-04 |
"""


def _setup_workspace(tmp_path: Path) -> tuple[Path, Path, Path]:
    (tmp_path / ".git").mkdir(exist_ok=True)
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    spec = docs / "order_brd.md"
    spec.write_text(MULTILINE_VI_BRD, encoding="utf-8")
    part1 = docs / "suite_part1.md"
    part1.write_text(SUITE_PART_1, encoding="utf-8")
    part2 = docs / "suite_part2.md"
    part2.write_text(SUITE_PART_2, encoding="utf-8")
    return spec, part1, part2


def test_manual_optimization_positive_multiline_mutants_vi_fields_and_multi_target(tmp_path: Path) -> None:
    """Positive: Multi-line REQ blocks generate mutants, concrete literal lengths kill boundary mutants, 25 VI aliases work, and multi-target CLI passes."""
    from tools.manual.manual_pipeline_adapter import (
        _VI_FIELD_ALIASES,
        _build_spec_mutants,
        _extract_req_lines,
        _matches_length_boundary,
        extract_manual_spec_inventory,
    )
    from tools.manual.checklist_query import CANONICAL_FIELDS
    from tools.orchestration.workflow_cli import run_manual_workflow

    # 1. All 25 canonical fields must have Vietnamese aliases
    missing_vi = set(CANONICAL_FIELDS.keys()) - set(_VI_FIELD_ALIASES.keys())
    assert missing_vi == set(), f"Missing Vietnamese aliases for fields: {sorted(missing_vi)}"

    spec, part1, part2 = _setup_workspace(tmp_path)
    inv = extract_manual_spec_inventory(str(spec), repo_root=str(tmp_path))
    for expected_field in ("dropdown", "multi-select", "checkbox-radio", "textarea", "slider", "richtext", "autocomplete", "cron", "json-code", "data-grid"):
        assert expected_field in inv.detected_fields, f"Expected VI field '{expected_field}' detected in {inv.detected_fields}"

    # 2. Multi-line requirement block extraction feeds spec mutants
    req_lines = _extract_req_lines(MULTILINE_VI_BRD)
    assert "toi thieu 8 ky tu" in req_lines["REQ-01"].lower()
    assert "403" in req_lines["REQ-02"]
    assert "bam dup" in req_lines["REQ-03"].lower()

    mutants = {mid for mid, _, _ in _build_spec_mutants(inv, MULTILINE_VI_BRD)}
    assert "M_BOUNDARY_INVERT::REQ-01" in mutants
    assert "M_RBAC_BYPASS::REQ-02" in mutants
    assert "M_RACE_DOUBLE_SUBMIT::REQ-03" in mutants

    # 3. Concrete quoted literal length (7 chars: "Abc123!") matches boundary candidate {7, 21} without explicit "7 chars" prose
    assert _matches_length_boundary({"observed_input": 'pass="Abc123!"'}, {7, 21}) is True
    assert _matches_length_boundary({"observed_input": 'pass="Abcd123456"'}, {7, 21}) is False

    # 4. Multi-file --target and --invariants work via run_manual_workflow
    lookup = run_manual_workflow(
        repo_root=str(tmp_path),
        fields_csv="email,otp",
        invariants_csv="unicode-ime,payment-ui-latency",
        mode="audit",
    )
    assert lookup["passed"] is True
    assert lookup["status"] == "CHECKLIST_LOOKUP_ONLY"
    assert set(lookup["checklist_invariants"].keys()) == {"unicode-ime", "payment-ui-latency"}
    assert lookup["invalid_invariants"] == []

    full_res = run_manual_workflow(
        repo_root=str(tmp_path),
        spec_path=str(spec),
        target_path=[str(part1), str(part2)],
        mode="full",
        milestone_id="M1",
        linter_profile="auth-payment",
        strict_semantic=True,
        threshold=50.0,
    )
    assert full_res["manual_red"]["status"] == "CERTIFIED_RED"
    assert full_res["manual_green"]["passed"] is True
    assert full_res["manual_green"]["total_test_cases"] == 7
    assert set(full_res["manual_green"]["covered_req_ids"]) == {"REQ-01", "REQ-02", "REQ-03", "REQ-04"}
    assert full_res["spec_mutation"]["passed"] is True
    assert full_res["passed"] is True


def test_manual_optimization_negative_strict_semantic_strict_solo_and_field_gaps(tmp_path: Path) -> None:
    """Negative: --strict-semantic blocks missing S1/S2/S3, --strict-solo blocks missing Red receipt, threshold & field_checklist_gaps surface in audit."""
    from tools.manual.manual_pipeline_adapter import audit_manual_delivery
    from tools.orchestration.workflow_cli import run_manual_workflow

    (tmp_path / ".git").mkdir(exist_ok=True)
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    spec = docs / "pay_brd.md"
    spec.write_text(
        "# Feature: Payment\n- Actor: Customer\n- Precondition: Logged in\n"
        "- AC-01: Customer pays with email receipt and OTP code.\n"
        "  - Reject invalid email with HTTP 400.\n",
        encoding="utf-8",
    )
    # Missing S1 double-submit & S2 latency for auth-payment, and missing negative OTP check
    tc = docs / "pay_suite.md"
    tc.write_text(
        "| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| TC-01 | AC-01 | Pay | High | Reject invalid email on checkout | User logged in | 1. Enter malformed email 2. Submit | HTTP 400 validation error stating email format invalid | P0 | `email=\"bad\"` | Yes | API | @negative @req-ac-01 |\n",
        encoding="utf-8",
    )

    # Strict semantic under auth-payment must fail because S1/S2/S3 are missing
    green_strict = run_manual_workflow(
        repo_root=str(tmp_path),
        spec_path=str(spec),
        target_path=str(tc),
        mode="green",
        linter_profile="auth-payment",
        strict_semantic=True,
    )
    assert green_strict["passed"] is False
    assert green_strict["manual_green"]["linter_passed"] is False
    assert any("SEMANTIC_S1" in d for d in green_strict["manual_green"]["linter_defects"])

    # Strict solo without Red receipt fails closed in audit mode & surfaces FIELD_CHECKLIST_GAPS for otp
    audit_strict = run_manual_workflow(
        repo_root=str(tmp_path),
        spec_path=str(spec),
        target_path=str(tc),
        mode="audit",
        milestone_id="M9",
        strict_solo=True,
        threshold=95.0,
    )
    assert audit_strict["passed"] is False
    finding_codes = {f["code"] for f in audit_strict["delivery_audit"]["findings"]}
    assert "MISSING_MANUAL_RED_RECEIPT" in finding_codes
    assert "FIELD_CHECKLIST_GAPS" in finding_codes
    assert audit_strict["delivery_audit"]["spec_mutation"]["threshold"] == 95.0

    # Direct adapter call respects custom threshold
    direct = audit_manual_delivery(
        repo_root=str(tmp_path),
        plan_path=None,
        changed_files=(str(tc),),
        spec_path=str(spec),
        threshold=99.0,
    )
    assert direct.spec_mutation is not None
    assert direct.spec_mutation.threshold == 99.0


def test_manual_optimization_boundary_empty_invariants_and_enforce_brd_score(tmp_path: Path) -> None:
    """Boundary: Invalid invariants fail closed; --enforce-brd-score blocks weak BRD; empty target list reports missing inputs."""
    from tools.orchestration.workflow_cli import run_manual_workflow

    bad_inv = run_manual_workflow(
        repo_root=str(tmp_path),
        invariants_csv="nonexistent-invariant",
        mode="audit",
    )
    assert bad_inv["passed"] is False
    assert bad_inv["status"] == "CHECKLIST_NO_MATCH"
    assert bad_inv["invalid_invariants"] == ["nonexistent-invariant"]

    # Weak BRD (low goldfish score) fails when enforce_brd_score=True
    (tmp_path / ".git").mkdir(exist_ok=True)
    weak_spec = tmp_path / "weak_brd.md"
    weak_spec.write_text("- AC-01: Do something.\n", encoding="utf-8")
    red_enforced = run_manual_workflow(
        repo_root=str(tmp_path),
        spec_path=str(weak_spec),
        mode="red",
        milestone_id="M2",
        enforce_brd_score=True,
    )
    assert red_enforced["goldfish_brd"]["passed"] is False
    assert red_enforced["passed"] is False

    # Empty list for target_path is treated as missing --target
    missing = run_manual_workflow(
        repo_root=str(tmp_path),
        spec_path=str(weak_spec),
        target_path=[],
        mode="green",
    )
    assert missing["passed"] is False
    assert missing["status"] == "MISSING_REQUIRED_INPUTS"
    assert "--target" in missing["missing_inputs"]


def test_manual_optimization_cli_flags_text_summary_and_doc_links(tmp_path: Path) -> None:
    """CLI & Resilience: workflow_cli manual supports new flags, emits detailed non-JSON text summary, and SKILL.md links exist on disk."""
    spec, part1, part2 = _setup_workspace(tmp_path)

    # 1. CLI --json with multi-file --target and --invariants
    proc_json = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "orchestration" / "workflow_cli.py"),
            "manual",
            "--repo-root", str(tmp_path),
            "--spec", str(spec),
            "--target", str(part1), str(part2),
            "--fields", "email",
            "--invariants", "unicode-ime",
            "--linter-profile", "auth-payment",
            "--strict-semantic",
            "--mode", "full",
            "--threshold", "50",
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc_json.returncode == 0, proc_json.stdout + proc_json.stderr
    data = json.loads(proc_json.stdout)
    assert data["passed"] is True
    assert data["manual_green"]["total_test_cases"] == 7
    assert "unicode-ime" in data["checklist_invariants"]

    # 2. Non-JSON text output must include actionable details (mode, RTM, mutation score) on failure
    proc_text = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "orchestration" / "workflow_cli.py"),
            "manual",
            "--repo-root", str(tmp_path),
            "--spec", str(spec),
            "--target", str(part1),
            "--mode", "audit",
            "--strict-solo",
            "--milestone", "M99",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc_text.returncode == 1
    assert "[FAIL] /manual" in proc_text.stdout
    assert "MISSING_MANUAL_RED_RECEIPT" in proc_text.stdout or "Uncovered" in proc_text.stdout
    assert "Spec-Mutation" in proc_text.stdout

    # 3. SKILL.md and sync_agent_rules.py references resolve to real paths on disk
    skill_md = (REPO_ROOT / ".agent" / "skills" / "manual" / "SKILL.md").read_text(encoding="utf-8")
    assert "playbooks/testing/manual/manual_testing_rules.md" in skill_md
    assert "references/field-validation-25.md#5-standard-table-output-specification-1213-column-iso-29119-3" in skill_md
    assert (REPO_ROOT / "playbooks" / "testing" / "manual" / "manual_testing_rules.md").is_file()
    assert (REPO_ROOT / "skills" / "02-test-design" / "rbt-manual-testing" / "references" / "field-validation-25.md").is_file()
