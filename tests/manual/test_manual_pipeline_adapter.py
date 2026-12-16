# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Four-scenario test suite for tools/manual/manual_pipeline_adapter.py (M1)."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import importlib
import json
import os
from pathlib import Path
import sys
from typing import Any

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)


def _load_adapter() -> Any:
    return importlib.import_module("tools.manual.manual_pipeline_adapter")


SAMPLE_BRD = """# Feature: User Checkout Authentication

## Actor & Preconditions
- As a registered customer with an active account
- Precondition: User has at least 1 item in cart and email/password credentials registered.

## Business Rules & Acceptance Criteria
- AC-01: User submits registered email and matching password; system returns HTTP 200 and issues session token.
- AC-02: System must reject malformed email format or password shorter than 8 characters with HTTP 400 validation error.
- AC-03: System must reject invalid or expired OTP code and lock login after 5 failed attempts with HTTP 429.
- AC-04: Standard user must be denied access to another user's order checkout via RBAC/IDOR check returning HTTP 403; double-submit checkout must remain idempotent.
"""


COMPLIANT_TEST_CASES = """<!-- synapse-linter-profile: auth-payment -->
# Manual Test Suite: Checkout Authentication

| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| TC-01 | AC-01 | Auth | High | Login with registered email and password | Active customer account seeded in staging DB | 1. Open login page 2. Enter email and password 3. Click Sign In | HTTP 200 returned, session cookie set, user redirected to /checkout | P0 | `user_01@example.com` / `Str0ng!Pass9` | Yes | UI+API | @smoke @happy @req-ac-01 |
| TC-02 | AC-01 | Auth | Medium | Verify OTP confirmation completes checkout login | User passed step 1 and received 6-digit OTP | 1. Enter 6-digit OTP within 60s 2. Click Confirm | HTTP 200 returned and checkout summary displays order total | P0 | `otp=482910` | Yes | API | @happy @req-ac-01 |
| TC-03 | AC-02 | Auth | High | Reject empty email and null password boundary | User is on /login page unauthenticated | 1. Leave email empty and password empty 2. Click Sign In | HTTP 400 returned with explicit message "Email and password are required" | P0 | `email=""`, `password=""` | Yes | API | @negative @boundary @req-ac-02 |
| TC-04 | AC-02 | Auth | High | Reject malformed email and 7-char password boundary | User is on /login page unauthenticated | 1. Enter invalid email format and 7-char password 2. Click Sign In | HTTP 400 returned stating email format invalid and min length is 8 | P1 | `bad-email`, `Abc123!` | Yes | API | @negative @boundary @req-ac-02 |
| TC-05 | AC-02 | Auth | Medium | Reject 255+ char Unicode IME email input | User is on /login page unauthenticated | 1. Paste 260-char Unicode NFC/NFD string with emoji into email 2. Submit | HTTP 400 validation error returned without truncation crash or 500 | P1 | 260-char Unicode IME payload | Yes | API | @negative @boundary @unicode @req-ac-02 |
| TC-06 | AC-03 | Auth | Critical | Reject expired OTP and trigger 5-attempt lockout | Account exists with expired OTP timestamp | 1. Submit wrong OTP 5 consecutive times 2. Attempt 6th login | HTTP 429 Too Many Requests returned and account locked for 15 minutes | P0 | `otp=000000` x5 | Yes | API | @negative @security @req-ac-03 |
| TC-07 | AC-04 | Security | Critical | Block IDOR cross-user checkout access via RBAC | User A logged in with valid JWT; User B owns order ORD-99 | 1. Send GET /api/v1/checkout/ORD-99 with User A token | HTTP 403 Forbidden returned and User B order data is absent from body | P0 | `order_id=ORD-99`, `role=customer` | Yes | API | @security @rbac @idor @req-ac-04 |
| TC-08 | AC-04 | Security | Critical | Guard double-submit checkout race condition | User A on final checkout step with idempotency key | 1. Click Pay twice within 100ms using same idempotency key | Single order created, second request returns HTTP 409 Conflict with zero duplicate charge | P0 | `idempotency_key=idem-1001` | Yes | API | @security @resilience @race @req-ac-04 |
| TC-09 | AC-02 | Security | High | Block SQL injection payload in password and email | User is on /login page unauthenticated | 1. Enter SQLi payload in email field 2. Click Sign In | HTTP 400 invalid email returned, query parameterized, zero DB error leaked | P1 | `' OR 1=1 --` | Yes | API | @security @req-ac-02 |
"""


def _write_sample_workspace(tmp_path: Path, brd_text: str = SAMPLE_BRD, tc_text: str = COMPLIANT_TEST_CASES) -> tuple[Path, Path]:
    (tmp_path / ".git").mkdir(exist_ok=True)
    spec_file = tmp_path / "docs" / "checkout_brd.md"
    spec_file.parent.mkdir(parents=True, exist_ok=True)
    spec_file.write_text(brd_text, encoding="utf-8")

    tc_file = tmp_path / "docs" / "checkout_testcases.md"
    tc_file.write_text(tc_text, encoding="utf-8")
    return spec_file, tc_file


def test_manual_adapter_positive_full_loop(tmp_path: Path) -> None:
    """Positive: BRD inventory, HMAC Red lock, Green linter+RTM, Spec-Mutation >= 80%, and Review pass."""
    adapter = _load_adapter()
    spec_file, tc_file = _write_sample_workspace(tmp_path)

    inv = adapter.extract_manual_spec_inventory(str(spec_file), repo_root=str(tmp_path))
    assert inv.goldfish_passed is True
    assert inv.goldfish_score >= 60.0
    assert set(inv.requirement_ids) == {"AC-01", "AC-02", "AC-03", "AC-04"}
    assert "email" in inv.detected_fields
    assert "password" in inv.detected_fields
    assert "otp" in inv.detected_fields
    assert len(inv.spec_hash) == 64

    red = adapter.certify_manual_red_phase(
        spec_path=str(spec_file),
        milestone_id="M1",
        repo_root=str(tmp_path),
        plan_slug="checkout-manual",
    )
    assert red.status == "CERTIFIED_RED"
    assert red.profile == "manual"
    assert red.spec_hash == inv.spec_hash
    assert len(red.receipt_hmac) == 64

    green = adapter.verify_manual_green_phase(
        spec_path=str(spec_file),
        tc_files=(str(tc_file),),
        milestone_id="M1",
        repo_root=str(tmp_path),
    )
    assert green.passed is True
    assert green.linter_passed is True
    assert green.uncovered_req_ids == ()
    assert green.orphan_tc_ids == ()
    assert set(green.covered_req_ids) == {"AC-01", "AC-02", "AC-03", "AC-04"}

    mut = adapter.run_spec_mutation_audit(
        spec_path=str(spec_file),
        tc_files=(str(tc_file),),
        threshold=80.0,
        repo_root=str(tmp_path),
        milestone_id="M1",
    )
    assert mut.passed is True
    assert mut.total_mutants >= 4
    assert mut.kill_score >= 80.0
    assert len(mut.receipt_hmac) == 64

    review = adapter.audit_manual_delivery(
        repo_root=str(tmp_path),
        plan_path=None,
        changed_files=("docs/checkout_testcases.md",),
        milestone_id="M1",
        strict_solo=True,
        spec_path=str(spec_file),
    )
    assert review.passed is True
    assert review.receipt_verified is True
    assert review.profile == "manual"

    # Immutability contracts for all 5 frozen DTOs
    with pytest.raises(FrozenInstanceError):
        inv.goldfish_score = 0.0  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        red.status = "MUTATED"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        green.passed = False  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        mut.kill_score = 0.0  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        review.passed = False  # type: ignore[misc]

    # Alias-based field detection & path normalization
    alias_spec = tmp_path / "docs" / "alias_brd.md"
    alias_spec.write_text("# Feature: FX\n- AC-01: Validate exchange_rate and passkey token.\n", encoding="utf-8")
    inv_alias = adapter.extract_manual_spec_inventory(str(alias_spec), repo_root=str(tmp_path))
    assert inv_alias.spec_path == "docs/alias_brd.md"
    assert "currency" in inv_alias.detected_fields
    assert "biometric" in inv_alias.detected_fields

    # Profile detection contract
    assert adapter.detect_plan_profile("Profile: manual\n# Plan", "auto") == "manual"
    assert adapter.detect_plan_profile("# Normal Code Plan\nNo profile header", "auto") == "code"
    assert adapter.detect_plan_profile("", "auto") == "code"
    assert adapter.detect_plan_profile("# Code Plan", "manual") == "manual"
    assert adapter.detect_plan_profile("Profile: manual", "code") == "code"
    assert adapter.detect_plan_profile("Profile: manual", "") == "manual"

    # HMAC sensitivity to requirement_ids and ttl_seconds
    base_payload = {
        "milestone_id": "M1",
        "profile": "manual",
        "status": "CERTIFIED_RED",
        "spec_path": "docs/checkout_brd.md",
        "spec_hash": inv.spec_hash,
        "requirement_ids": ["AC-01"],
        "certified_at": "2026-11-27T00:00:00+00:00",
        "ttl_seconds": 900,
    }
    sig_base = adapter.compute_manual_red_hmac(base_payload, key=b"secret-key")
    sig_diff_req = adapter.compute_manual_red_hmac({**base_payload, "requirement_ids": ["AC-02"]}, key=b"secret-key")
    sig_diff_ttl = adapter.compute_manual_red_hmac({**base_payload, "ttl_seconds": 1800}, key=b"secret-key")
    assert sig_base != sig_diff_req
    assert sig_base != sig_diff_ttl
    assert adapter.verify_manual_red_hmac({"receipt_hmac": 12345}, key=b"secret-key") is False


def test_manual_adapter_negative_drift_uncovered_and_vague(tmp_path: Path) -> None:
    """Negative: Spec drift after Red, uncovered AC-03, vague oracle, and tampered HMAC fail closed."""
    adapter = _load_adapter()
    weak_tc = """<!-- synapse-linter-profile: default -->
| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| TC-01 | AC-01 | Auth | Low | Basic login | User exists | 1. Login | System works properly as expected | P1 | valid data | No | Manual | @happy |
| TC-02 | AC-99 | Auth | Low | Unmapped feature | User exists | 1. Click | Returns 200 | P2 | sample | No | Manual | @happy |
"""
    spec_file, tc_file = _write_sample_workspace(tmp_path, tc_text=weak_tc)

    adapter.certify_manual_red_phase(
        spec_path=str(spec_file),
        milestone_id="M1",
        repo_root=str(tmp_path),
    )
    # Tamper spec content after Red lock
    spec_file.write_text(SAMPLE_BRD + "\n- AC-05: Sneaky uncertified requirement.\n", encoding="utf-8")

    green = adapter.verify_manual_green_phase(
        spec_path=str(spec_file),
        tc_files=(str(tc_file),),
        milestone_id="M1",
        repo_root=str(tmp_path),
    )
    assert green.passed is False
    assert "AC-03" in green.uncovered_req_ids
    assert "TC-02" in green.orphan_tc_ids
    assert green.linter_passed is False
    assert len(green.linter_defects) >= 1

    mut = adapter.run_spec_mutation_audit(
        spec_path=str(spec_file),
        tc_files=(str(tc_file),),
        threshold=80.0,
        repo_root=str(tmp_path),
        milestone_id="M1",
    )
    assert mut.passed is False
    assert mut.kill_score < 80.0
    assert len(mut.survived_mutants) >= 1

    review = adapter.audit_manual_delivery(
        repo_root=str(tmp_path),
        plan_path=None,
        changed_files=("docs/checkout_testcases.md",),
        milestone_id="M1",
        strict_solo=True,
        spec_path=str(spec_file),
    )
    assert review.passed is False
    codes = {f.get("code") for f in review.findings}
    assert "SPEC_DRIFT_AFTER_RED" in codes


def test_manual_adapter_boundary_empty_missing_and_zero_requirements(tmp_path: Path) -> None:
    """Boundary: Empty spec, missing file, and zero-AC spec fail closed without crashes."""
    adapter = _load_adapter()
    (tmp_path / ".git").mkdir(exist_ok=True)
    empty_spec = tmp_path / "docs" / "empty.md"
    empty_spec.parent.mkdir(parents=True, exist_ok=True)
    empty_spec.write_text("", encoding="utf-8")

    inv_empty = adapter.extract_manual_spec_inventory(str(empty_spec), repo_root=str(tmp_path))
    assert inv_empty.goldfish_passed is False
    assert inv_empty.requirement_ids == ()
    assert len(inv_empty.findings) >= 1

    missing_spec = tmp_path / "docs" / "does_not_exist.md"
    inv_missing = adapter.extract_manual_spec_inventory(str(missing_spec), repo_root=str(tmp_path))
    assert inv_missing.goldfish_passed is False
    assert inv_missing.spec_hash == ""

    mut_zero = adapter.run_spec_mutation_audit(
        spec_path=str(empty_spec),
        tc_files=(),
        threshold=80.0,
        repo_root=str(tmp_path),
    )
    assert mut_zero.total_mutants == 0
    assert mut_zero.kill_score == 0.0
    assert mut_zero.passed is False


def test_manual_adapter_resilience_readonly_key_and_tampered_hmac(tmp_path: Path) -> None:
    """Resilience/CLI: Read-only audit never creates key file; tampered receipt HMAC is rejected."""
    adapter = _load_adapter()
    spec_file, tc_file = _write_sample_workspace(tmp_path)
    key_file = tmp_path / ".git" / "synapse_receipt_hmac.key"

    # Read-only review before any key exists must not create key file
    review_no_key = adapter.audit_manual_delivery(
        repo_root=str(tmp_path),
        plan_path=None,
        changed_files=("docs/checkout_testcases.md",),
        milestone_id="M1",
        strict_solo=True,
        spec_path=str(spec_file),
    )
    assert review_no_key.passed is False
    assert review_no_key.receipt_verified is False
    assert not key_file.exists()

    # Certify Red then tamper the HMAC on disk
    adapter.certify_manual_red_phase(
        spec_path=str(spec_file),
        milestone_id="M1",
        repo_root=str(tmp_path),
    )
    receipt_file = tmp_path / "reports" / "solo_receipts" / "M1_red.json"
    assert receipt_file.is_file()
    data = json.loads(receipt_file.read_text(encoding="utf-8"))
    data["receipt_hmac"] = "0" * 64
    receipt_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    review_tampered = adapter.audit_manual_delivery(
        repo_root=str(tmp_path),
        plan_path=None,
        changed_files=("docs/checkout_testcases.md",),
        milestone_id="M1",
        strict_solo=True,
        spec_path=str(spec_file),
    )
    assert review_tampered.passed is False
    assert review_tampered.receipt_verified is False
    codes = {f.get("code") for f in review_tampered.findings}
    assert "TAMPERED_MANUAL_RED_RECEIPT" in codes

    # Expired TTL Red receipt must fail closed even with a valid HMAC signature
    adapter.certify_manual_red_phase(
        spec_path=str(spec_file),
        milestone_id="M2",
        repo_root=str(tmp_path),
        ttl_seconds=60,
    )
    exp_file = tmp_path / "reports" / "solo_receipts" / "M2_red.json"
    exp_data = json.loads(exp_file.read_text(encoding="utf-8"))
    exp_data["certified_at"] = "2020-01-01T00:00:00+00:00"
    exp_data["receipt_hmac"] = adapter.compute_manual_red_hmac(exp_data, repo_root=str(tmp_path))
    exp_file.write_text(json.dumps(exp_data, indent=2), encoding="utf-8")

    review_expired = adapter.audit_manual_delivery(
        repo_root=str(tmp_path),
        plan_path=None,
        changed_files=("docs/checkout_testcases.md",),
        milestone_id="M2",
        strict_solo=True,
        spec_path=str(spec_file),
    )
    assert review_expired.passed is False
    assert review_expired.receipt_verified is False
    assert "EXPIRED_MANUAL_RED_RECEIPT" in {f.get("code") for f in review_expired.findings}


def test_manual_adapter_vietnamese_bilingual_spec_mutation(tmp_path: Path) -> None:
    """Vietnamese-only BRD and TC suite must trigger and kill Spec-Mutation faults accurately."""
    adapter = _load_adapter()
    (tmp_path / ".git").mkdir(exist_ok=True)
    vi_brd = (
        "# Chức năng: Thanh toán chuyển khoản nội bộ\n\n"
        "## Bối cảnh & Tiền điều kiện\n"
        "- Vai trò: Người dùng đã đăng nhập và có tài khoản ngân hàng hoạt động.\n"
        "- Tiền điều kiện: Số dư khả dụng lớn hơn 100.000 VND.\n\n"
        "## Quy tắc nghiệp vụ & Tiêu chí chấp nhận\n"
        "- YC-01: Người dùng nhập số tiền và mật khẩu chính xác để thực hiện chuyển khoản thành công.\n"
        "- YC-02: Hệ thống từ chối khi bỏ trống mật khẩu hoặc nhập sai định dạng số điện thoại vượt quá độ dài tối đa.\n"
        "- YC-03: Hệ thống khóa tài khoản khi nhập sai mã xác thực quá 5 lần hoặc mã xác thực hết hạn.\n"
        "- YC-04: Hệ thống cấm truy cập trái phép vào giao dịch của người dùng khác và chống nhấn đúp gửi trùng giao dịch đồng thời.\n"
    )
    vi_tc = (
        "<!-- synapse-linter-profile: auth-payment -->\n"
        "# Bộ Test Case: Thanh toán chuyển khoản\n\n"
        "| Mã TC | Mã REQ | Chức năng | Mức rủi ro | Tiêu đề | Tiền điều kiện | Các bước thực hiện | Kết quả mong đợi | Độ ưu tiên | Dữ liệu | Tự động hóa | Loại | Nhãn |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| TC-01 | YC-01 | Chuyển khoản | Cao | Chuyển khoản thành công khi nhập đúng số tiền và mật khẩu | Tài khoản có số dư 500.000 VND | 1. Mở màn hình chuyển khoản 2. Nhập số tiền 100.000 và mật khẩu 3. Xác nhận | Giao dịch hoàn tất, số dư còn 400.000 VND và hiện biên lai mã GD-01 | P0 | `so_tien=100000`, `mat_khau=Abc@1234` | Yes | UI+API | @happy @smoke @yc-01 |\n"
        "| TC-02 | YC-01 | Chuyển khoản | Trung bình | Xác nhận chuyển khoản bằng mã xác thực trong hạn 60 giây | Đã qua bước nhập số tiền | 1. Nhập đúng mã xác thực 6 chữ số 2. Nhấn xác nhận | Hiển thị thông báo chuyển khoản thành công và lưu lịch sử giao dịch | P0 | `ma_xac_thuc=654321` | Yes | API | @happy @yc-01 |\n"
        "| TC-03 | YC-02 | Chuyển khoản | Cao | Từ chối khi bỏ trống mật khẩu và số tiền bằng 0 | Người dùng đang ở màn hình chuyển khoản | 1. Để trống mật khẩu và nhập số tiền 0 2. Nhấn xác nhận | Hệ thống từ chối và báo lỗi bắt buộc nhập mật khẩu và số tiền lớn hơn 0 | P0 | `mat_khau=""`, `so_tien=0` | Yes | API | @negative @boundary @yc-02 |\n"
        "| TC-04 | YC-02 | Chuyển khoản | Cao | Từ chối số điện thoại sai định dạng vượt quá độ dài tối đa 15 ký tự | Người dùng đang ở màn hình chuyển khoản | 1. Nhập số điện thoại 20 chữ số sai định dạng 2. Nhấn xác nhận | Hệ thống từ chối và báo lỗi sai định dạng số điện thoại vượt quá độ dài tối đa | P1 | `sdt=09876543210987654321` | Yes | API | @negative @boundary @yc-02 |\n"
        "| TC-05 | YC-02 | Chuyển khoản | Trung bình | Từ chối số tiền vượt quá hạn mức tối đa 500 triệu | Người dùng đang ở màn hình chuyển khoản | 1. Nhập số tiền 600.000.000 2. Nhấn xác nhận | Hệ thống từ chối và báo lỗi vượt quá hạn mức giao dịch tối đa | P1 | `so_tien=600000000` | Yes | API | @negative @boundary @yc-02 |\n"
        "| TC-06 | YC-03 | Bảo mật | Nghiêm trọng | Khóa tài khoản khi nhập sai mã xác thực 5 lần liên tiếp | Tài khoản có phiên chuyển khoản đang chờ xác thực | 1. Nhập sai mã xác thực 5 lần liên tiếp 2. Thử xác nhận lần thứ 6 | Hệ thống từ chối mã xác thực hết hạn và tạm khóa tài khoản 15 phút | P0 | `ma_xac_thuc=000000` x5 | Yes | API | @negative @security @yc-03 |\n"
        "| TC-07 | YC-04 | Bảo mật | Nghiêm trọng | Chặn truy cập trái phép vào lịch sử giao dịch của người dùng khác | Đã đăng nhập tài khoản A; giao dịch GD-99 thuộc tài khoản B | 1. Gửi yêu cầu xem chi tiết giao dịch GD-99 bằng phiên của tài khoản A | Hệ thống cấm truy cập vì không có quyền xem dữ liệu người dùng khác | P0 | `gd=GD-99`, `vai_tro=user_a` | Yes | API | @security @yc-04 |\n"
        "| TC-08 | YC-04 | Bảo mật | Nghiêm trọng | Chống nhấn đúp nút chuyển khoản gửi trùng giao dịch đồng thời | Tài khoản có số dư 500.000 VND tại bước xác nhận cuối | 1. Nhấn đúp nút xác nhận chuyển khoản hai lần liên tiếp trong 100ms | Chỉ tạo đúng 1 giao dịch, yêu cầu trùng lặp bị từ chối và không trừ tiền 2 lần | P0 | `khoa_chong_trung=tx-001` | Yes | API | @security @resilience @yc-04 |\n"
        "| TC-09 | YC-02 | Bảo mật | Cao | Chặn chuỗi ký tự đặc biệt độc hại ở trường mật khẩu và số điện thoại | Người dùng đang ở màn hình chuyển khoản | 1. Nhập ký tự đặc biệt SQLi vào ô số điện thoại và mật khẩu 2. Gửi biểu mẫu | Hệ thống từ chối do sai định dạng và không rò rỉ thông báo lỗi cơ sở dữ liệu | P1 | `' OR 1=1 --` | Yes | API | @security @yc-02 |\n"
    )
    spec_file = tmp_path / "docs" / "chuyen_khoan_brd.md"
    spec_file.parent.mkdir(parents=True, exist_ok=True)
    spec_file.write_text(vi_brd, encoding="utf-8")
    tc_file = tmp_path / "docs" / "chuyen_khoan_tc.md"
    tc_file.write_text(vi_tc, encoding="utf-8")

    inv = adapter.extract_manual_spec_inventory(str(spec_file), repo_root=str(tmp_path))
    assert inv.goldfish_passed is True
    assert set(inv.requirement_ids) == {"YC-01", "YC-02", "YC-03", "YC-04"}
    assert "password" in inv.detected_fields
    assert "phone" in inv.detected_fields
    assert "otp" in inv.detected_fields
    assert "number" in inv.detected_fields

    red = adapter.certify_manual_red_phase(str(spec_file), milestone_id="M1", repo_root=str(tmp_path))
    assert red.status == "CERTIFIED_RED"

    green = adapter.verify_manual_green_phase(
        spec_path=str(spec_file),
        tc_files=(str(tc_file),),
        milestone_id="M1",
        repo_root=str(tmp_path),
    )
    assert green.passed is True
    assert green.field_checklist_gaps == ()

    mut = adapter.run_spec_mutation_audit(
        spec_path=str(spec_file),
        tc_files=(str(tc_file),),
        threshold=80.0,
        repo_root=str(tmp_path),
        milestone_id="M1",
    )
    # Must generate boundary, lockout, rbac, race, and field mutants for Vietnamese BRD
    assert mut.total_mutants >= 11
    assert mut.passed is True
    assert mut.kill_score == 100.0

    # Negative: Vietnamese vague oracle must NOT kill M_REQ_OMIT
    vague_vi_tc = (
        "<!-- synapse-linter-profile: default -->\n"
        "| Mã TC | Mã REQ | Chức năng | Mức rủi ro | Tiêu đề | Tiền điều kiện | Các bước thực hiện | Kết quả mong đợi | Độ ưu tiên | Dữ liệu | Tự động hóa | Loại | Nhãn |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| TC-01 | YC-01 | Chuyển khoản | Thấp | Kiểm tra nhanh | Có tài khoản | 1. Mở trang | Hệ thống hoạt động bình thường như mong đợi | P1 | mẫu | No | Manual | @happy |\n"
    )
    vague_file = tmp_path / "docs" / "vague_vi_tc.md"
    vague_file.write_text(vague_vi_tc, encoding="utf-8")
    mut_vague = adapter.run_spec_mutation_audit(
        spec_path=str(spec_file),
        tc_files=(str(vague_file),),
        threshold=80.0,
        repo_root=str(tmp_path),
        milestone_id="M1",
    )
    assert mut_vague.passed is False
    assert "M_REQ_OMIT::YC-01" in mut_vague.survived_mutants
    assert "M_BOUNDARY_INVERT::YC-02" in mut_vague.survived_mutants
    assert "M_LOCKOUT_BYPASS::YC-03" in mut_vague.survived_mutants
    assert "M_RBAC_BYPASS::YC-04" in mut_vague.survived_mutants
    assert "M_RACE_DOUBLE_SUBMIT::YC-04" in mut_vague.survived_mutants

    # Regression guard: reports/ stage plans with generic ID tables must not be mistaken for TC suites
    stage_plan = tmp_path / "reports" / "plan_stages" / "03_implementation_plan.md"
    stage_plan.parent.mkdir(parents=True, exist_ok=True)
    stage_plan.write_text(
        "| ID | Target | Notes |\n| :--- | :--- | :--- |\n| **TC-01** | Demo | Matrix row |\n",
        encoding="utf-8",
    )
    rev_clean = adapter.audit_manual_delivery(
        repo_root=str(tmp_path),
        plan_path=None,
        changed_files=("docs/chuyen_khoan_tc.md", "reports/plan_stages/03_implementation_plan.md"),
        milestone_id="M1",
        strict_solo=True,
        spec_path=str(spec_file),
    )
    assert rev_clean.passed is True
    assert rev_clean.coverage_audit.orphan_tc_ids == ()


def test_manual_adapter_atomicity_and_xlsx_workbook_audit(tmp_path: Path) -> None:
    """Atomicity guard flags compound TCs; .xlsx enterprise workbooks audit end-to-end."""
    openpyxl = pytest.importorskip("openpyxl")
    adapter = _load_adapter()
    from tools.lint.manual_tc_linter import lint_test_case_file

    (tmp_path / ".git").mkdir(exist_ok=True)
    spec_file = tmp_path / "docs" / "ltcq_brd.md"
    spec_file.parent.mkdir(parents=True, exist_ok=True)
    spec_file.write_text(
        "# Feature: Archive Submission\n\n"
        "## Actor & Preconditions\n"
        "- Actor: Department staff and archive admin.\n"
        "- Precondition: Account active.\n\n"
        "## Business Rules & Acceptance Criteria\n"
        "- YC-01: Submit archive within 60 days; reject expired archive exceeding max 60 days.\n"
        "- YC-02: Reader Search API denies unauthorized access to confidential records returning 403.\n",
        encoding="utf-8",
    )

    # 1. Atomicity guard on Markdown (compound A-vs-B + dual action bundling)
    bundled_md = tmp_path / "docs" / "bundled_tc.md"
    bundled_md.write_text(
        "<!-- synapse-linter-profile: default -->\n"
        "## Ambiguity & Assumptions Log\n"
        "- [QA-01] Day 60 is inclusive.\n\n"
        "| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| TC-01 | YC-01 | Archive | High | Boundary day 60 vs day 61 archive submission | Record ready | 1. Submit day 60 2. Submit day 61 | Day 60 succeeds and day 61 is rejected exceeding max 60 days | P0 | `days=60,61` | Yes | API | @negative @yc-01 |\n"
        "| TC-02 | YC-02 | Security | Critical | Approve and reject reader access on confidential archive | Reader logged in | 1. Query confidential record | HTTP 403 Forbidden denied access returned | P0 | `role=reader` | Yes | API | @security @rbac @yc-02 |\n",
        encoding="utf-8",
    )
    lint_warn = lint_test_case_file(str(bundled_md))
    assert lint_warn["metrics"]["compound_cases"] == 2
    assert any(w.get("type") == "COMPOUND_TEST_CASE" for w in lint_warn["warnings"])

    lint_strict = lint_test_case_file(str(bundled_md), strict_semantic=True)
    assert lint_strict["passed"] is False
    assert any(d.get("type") == "COMPOUND_TEST_CASE" for d in lint_strict["defects"])

    # 2. Direct .xlsx enterprise workbook audit (multi-sheet with Q&A + corporate headers)
    wb = openpyxl.Workbook()
    ws_qa = wb.active
    ws_qa.title = "Q&A"
    ws_qa.append(["STT", "Question", "Answer"])
    ws_qa.append([1, "Is day 60 inclusive?", "Confirmed inclusive"])

    ws_tc = wb.create_sheet("Nop luu co quan")
    ws_tc.append(["TEST CASE REPORT"])
    ws_tc.append([
        "Testcase_ID", "REQ ID", "Tên testcase", "Tiền điều kiện",
        "Các bước thực hiện", "Data test", "Kết quả mong đợi", "Độ ưu tiên", "Nhãn",
    ])
    ws_tc.append([
        "TC_XLS_01", "YC-01", "Submit archive on day 60 within limit",
        "Department account active", "1. Open Publish 2. Click send",
        "days=60", "Archive submitted successfully with status Pending",
        "High", "@happy @yc-01",
    ])
    ws_tc.append([
        "TC_XLS_02", "YC-01", "Reject expired archive exceeding max 60 days",
        "Department account active", "1. Open Publish 2. Click send on day 61 record",
        "days=61", "System rejects submission with HTTP 400 max 60 days error",
        "High", "@negative @yc-01",
    ])
    ws_tc.append([
        "TC_XLS_03", "YC-02", "Deny unauthorized reader access to confidential archive",
        "Reader account active", "1. Call Search API with reader token",
        "role=reader", "HTTP 403 Forbidden returned with zero confidential data",
        "High", "@security @rbac @yc-02",
    ])
    xlsx_path = tmp_path / "docs" / "enterprise_tc.xlsx"
    wb.save(str(xlsx_path))

    # Lint .xlsx directly
    xls_lint = lint_test_case_file(str(xlsx_path))
    assert xls_lint["has_test_cases"] is True
    assert xls_lint["total_test_cases"] == 3
    assert xls_lint["passed"] is True
    assert xls_lint["metrics"]["compound_cases"] == 0

    # Full Manual Red -> Green -> Spec-Mutation -> Zero-Trust Review on .xlsx
    red = adapter.certify_manual_red_phase(str(spec_file), milestone_id="M1", repo_root=str(tmp_path))
    assert red.status == "CERTIFIED_RED"

    green = adapter.verify_manual_green_phase(
        spec_path=str(spec_file),
        tc_files=(str(xlsx_path),),
        milestone_id="M1",
        repo_root=str(tmp_path),
    )
    assert green.passed is True
    assert green.total_test_cases == 3
    assert set(green.covered_req_ids) == {"YC-01", "YC-02"}
    assert green.compound_tc_warnings == ()

    mut = adapter.run_spec_mutation_audit(
        spec_path=str(spec_file),
        tc_files=(str(xlsx_path),),
        threshold=80.0,
        repo_root=str(tmp_path),
        milestone_id="M1",
    )
    assert mut.passed is True
    assert mut.kill_score == 100.0

    rev_xls = adapter.audit_manual_delivery(
        repo_root=str(tmp_path),
        plan_path=None,
        changed_files=("docs/enterprise_tc.xlsx",),
        milestone_id="M1",
        strict_solo=True,
        spec_path=str(spec_file),
    )
    assert rev_xls.passed is True
    assert rev_xls.receipt_verified is True
    assert "SHALLOW_TC_DEPTH" not in {f.get("code") for f in rev_xls.findings}

    # Negative: .xlsx containing vague oracle ("hoặc") fails closed
    ws_tc.append([
        "TC_XLS_04", "YC-01", "Check boundary vs invalid",
        "Account active", "1. Submit", "days=61",
        "Báo lỗi hoặc chặn submit", "Medium", "@negative @yc-01",
    ])
    bad_xlsx = tmp_path / "docs" / "bad_enterprise_tc.xlsx"
    wb.save(str(bad_xlsx))
    bad_lint = lint_test_case_file(str(bad_xlsx))
    assert bad_lint["passed"] is False
    assert bad_lint["metrics"]["speculative_oracles"] >= 1
    assert bad_lint["metrics"]["compound_cases"] >= 1

    # Audit of bundled markdown surfaces COMPOUND_TEST_CASE_BUNDLING Should fix finding
    rev_bundled = adapter.audit_manual_delivery(
        repo_root=str(tmp_path),
        plan_path=None,
        changed_files=("docs/bundled_tc.md",),
        milestone_id="M1",
        strict_solo=True,
        spec_path=str(spec_file),
    )
    assert "COMPOUND_TEST_CASE_BUNDLING" in {f.get("code") for f in rev_bundled.findings}

    # 3. Shallow TC depth guard: >= 4 requirements with < 2.0 TCs/req emits SHALLOW_TC_DEPTH
    deep_spec = tmp_path / "docs" / "four_req_brd.md"
    deep_spec.write_text(
        "# Feature: Multi-Screen Workflow\n\n"
        "## Actor & Preconditions\n"
        "- Actor: Staff and Admin.\n"
        "- Precondition: Account active.\n\n"
        "## Business Rules & Acceptance Criteria\n"
        "- YC-01: Create archive record successfully.\n"
        "- YC-02: Submit archive within 60 days.\n"
        "- YC-03: Approve archive transfer to agency.\n"
        "- YC-04: View approved PDF document.\n",
        encoding="utf-8",
    )
    shallow_tc = tmp_path / "docs" / "shallow_tc.md"
    shallow_tc.write_text(
        "<!-- synapse-linter-profile: default -->\n"
        "## Ambiguity & Assumptions Log\n"
        "- [QA-01] Baseline assumptions confirmed.\n\n"
        "| TC ID | REQ ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
        "| TC-01 | YC-01 | Archive | High | Create record happy path | Staff logged in | 1. Fill form 2. Save | Record created with HTTP 201 | P0 | `code=A1` | Yes | UI | @happy @yc-01 |\n"
        "| TC-02 | YC-02 | Archive | High | Submit archive within limit | Record exists | 1. Click send 2. Confirm | Status changes to Submitted | P0 | `days=10` | Yes | UI | @happy @yc-02 |\n"
        "| TC-03 | YC-03 | Approval | High | Approve archive transfer | Admin logged in | 1. Enter reason 2. Approve | Ownership transferred to agency | P0 | `reason=OK` | Yes | UI | @happy @yc-03 |\n"
        "| TC-04 | YC-04 | Viewer | High | View approved PDF file | Borrow approved | 1. Open viewer 2. Click PDF | PDF document rendered with HTTP 200 | P0 | `file=a.pdf` | Yes | UI | @happy @yc-04 |\n",
        encoding="utf-8",
    )
    adapter.certify_manual_red_phase(str(deep_spec), milestone_id="M2", repo_root=str(tmp_path))
    rev_shallow = adapter.audit_manual_delivery(
        repo_root=str(tmp_path),
        plan_path=None,
        changed_files=("docs/shallow_tc.md",),
        milestone_id="M2",
        strict_solo=True,
        spec_path=str(deep_spec),
    )
    shallow_findings = [f for f in rev_shallow.findings if f.get("code") == "SHALLOW_TC_DEPTH"]
    assert len(shallow_findings) == 1
    assert shallow_findings[0]["file_path"] == "docs/shallow_tc.md"
    assert "1.0 TCs/req" in shallow_findings[0]["title"]

    # Boundary: 0 TCs on 4 reqs must not emit SHALLOW_TC_DEPTH (covered by UNCOVERED_REQUIREMENTS)
    rev_empty = adapter.audit_manual_delivery(
        repo_root=str(tmp_path),
        plan_path=None,
        changed_files=(),
        milestone_id="M2",
        strict_solo=True,
        spec_path=str(deep_spec),
    )
    assert "SHALLOW_TC_DEPTH" not in {f.get("code") for f in rev_empty.findings}

    # Boundary: exactly 2.0 TCs/req (8 TCs across 4 reqs) must not emit SHALLOW_TC_DEPTH
    exact_tc = tmp_path / "docs" / "exact_depth_tc.md"
    exact_tc.write_text(
        shallow_tc.read_text(encoding="utf-8")
        + "| TC-05 | YC-01 | Archive | High | Reject empty code | Staff logged in | 1. Leave empty 2. Save | Rejected HTTP 400 | P0 | `code=\"\"` | Yes | UI | @negative @yc-01 |\n"
        + "| TC-06 | YC-02 | Archive | High | Reject day 61 | Record expired | 1. Click send | Rejected exceeding 60 days | P0 | `days=61` | Yes | UI | @negative @yc-02 |\n"
        + "| TC-07 | YC-03 | Approval | High | Reject empty reason | Admin logged in | 1. Leave empty 2. Approve | Rejected empty reason | P0 | `reason=\"\"` | Yes | UI | @negative @yc-03 |\n"
        + "| TC-08 | YC-04 | Viewer | High | Deny pending PDF | Borrow pending | 1. Open viewer 2. Click PDF | HTTP 403 Forbidden denied | P0 | `status=pending` | Yes | API | @security @rbac @yc-04 |\n",
        encoding="utf-8",
    )
    rev_exact = adapter.audit_manual_delivery(
        repo_root=str(tmp_path),
        plan_path=None,
        changed_files=("docs/exact_depth_tc.md",),
        milestone_id="M2",
        strict_solo=True,
        spec_path=str(deep_spec),
    )
    assert "SHALLOW_TC_DEPTH" not in {f.get("code") for f in rev_exact.findings}


def test_m7_xlsx_brd_spec_extraction_sheet_provenance_and_corrupt_rejection(tmp_path: Path) -> None:
    """M7 Red/Green: Reads multi-sheet XLSX BRD specs with sheet provenance, rejects corrupt/empty XLSX, and passes XLSX target."""
    import openpyxl

    adapter = _load_adapter()
    from tools.orchestration.goldfish_review import review_file

    # 1. Positive: Multi-sheet BRD XLSX with REQ-123 and AC-007 on separate sheets
    brd_xlsx = tmp_path / "brd_spec.xlsx"
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Overview"
    ws1.append(["ID", "Requirement", "Expected"])
    ws1.append(["REQ-123", "User submits valid email and password", "Returns HTTP 200 session"])
    ws2 = wb.create_sheet("SecurityRules")
    ws2.append(["ID", "Acceptance Criteria", "Boundary"])
    ws2.append(["AC-007", "System rejects invalid OTP after 5 attempts", "Locks for 15 minutes HTTP 429"])
    wb.create_sheet("EmptySheet")
    wb.save(str(brd_xlsx))

    inv = adapter.extract_manual_spec_inventory(str(brd_xlsx), repo_root=str(tmp_path))
    assert inv.requirement_ids == ("REQ-123", "AC-007")
    assert "REQ-123" in inv.requirement_sources
    assert "AC-007" in inv.requirement_sources
    assert any("Overview" in loc for loc in inv.requirement_sources["REQ-123"])
    assert any("SecurityRules" in loc for loc in inv.requirement_sources["AC-007"])

    gf_res = review_file(str(brd_xlsx), mode="brd")
    assert gf_res["status"] != "ERROR"
    assert gf_res["score"] > 0

    # 2. Move AC-007 to a third sheet -> still extracted with updated sheet provenance
    wb2 = openpyxl.Workbook()
    s1 = wb2.active
    s1.title = "Overview"
    s1.append(["REQ-123", "Valid login returns HTTP 200"])
    s3 = wb2.create_sheet("MovedRules")
    s3.append(["AC-007", "Reject invalid OTP HTTP 429"])
    moved_xlsx = tmp_path / "brd_moved.xlsx"
    wb2.save(str(moved_xlsx))
    inv_moved = adapter.extract_manual_spec_inventory(str(moved_xlsx), repo_root=str(tmp_path))
    assert set(inv_moved.requirement_ids) == {"REQ-123", "AC-007"}
    assert any("MovedRules" in loc for loc in inv_moved.requirement_sources["AC-007"])

    # 3. Negative: Corrupted XLSX cannot certify Red
    corrupt_xlsx = tmp_path / "corrupt.xlsx"
    corrupt_xlsx.write_bytes(b"NOT_A_VALID_ZIP_XLSX_BYTES")
    red_corrupt = adapter.certify_manual_red_phase(str(corrupt_xlsx), milestone_id="M7", repo_root=str(tmp_path))
    assert red_corrupt.status == "REJECTED_INVALID_SPEC"

    # 4. Negative: Numeric workbook with zero requirements cannot certify Red
    budget_xlsx = tmp_path / "budget.xlsx"
    wb_num = openpyxl.Workbook()
    ws_num = wb_num.active
    ws_num.append(["Quarter", "Budget"])
    ws_num.append(["Q1", 150000])
    wb_num.save(str(budget_xlsx))
    red_budget = adapter.certify_manual_red_phase(str(budget_xlsx), milestone_id="M7", repo_root=str(tmp_path))
    assert red_budget.status == "REJECTED_INVALID_SPEC"

    # 5. XLSX as both spec and target manual suite passes Green
    tc_xlsx = tmp_path / "suite_target.xlsx"
    wb_tc = openpyxl.Workbook()
    ws_tc = wb_tc.active
    ws_tc.title = "TestCases"
    ws_tc.append(["TC ID", "REQ ID", "Test Title", "Pre-Condition", "Test Steps", "Expected Result", "Priority", "Test Data", "Tags"])
    ws_tc.append(["TC-01", "REQ-123", "Login with valid email", "Account exists", "1. Enter email 2. Submit", "HTTP 200 session created", "P0", "a@b.com", "@smoke @req-123"])
    ws_tc.append(["TC-02", "AC-007", "Reject 5 wrong OTP attempts", "Account active", "1. Enter wrong OTP 5x", "HTTP 429 locked 15m", "P0", "otp=000000", "@negative @ac-007"])
    wb_tc.save(str(tc_xlsx))

    red_ok = adapter.certify_manual_red_phase(str(brd_xlsx), milestone_id="M7_OK", repo_root=str(tmp_path))
    assert red_ok.status == "CERTIFIED_RED"
    green_ok = adapter.verify_manual_green_phase(
        spec_path=str(brd_xlsx),
        tc_files=(str(tc_xlsx),),
        milestone_id="M7_OK",
        repo_root=str(tmp_path),
    )
    assert green_ok.passed is True
    assert set(green_ok.covered_req_ids) == {"REQ-123", "AC-007"}







def test_m7_manual_rtm_rejects_unknown_link_alongside_known_link(tmp_path, monkeypatch):
    from tools.manual import manual_pipeline_adapter as adapter

    spec = tmp_path / "spec.md"
    suite = tmp_path / "suite.md"
    spec.write_text("- AC-01: Return a receipt for a valid request.\n", encoding="utf-8")
    suite.write_text("# Suite\n", encoding="utf-8")
    monkeypatch.setattr(adapter, "lint_test_case_file", lambda *a, **k: {"has_test_cases": True, "passed": True})
    monkeypatch.setattr(adapter, "_extract_tc_rows", lambda *a: [
        {"tc_id": "TC-1", "req_raw": "AC-01, AC-99", "blob": "Returns a receipt", "source": "Cases!12"}
    ])
    result = adapter.verify_manual_green_phase(str(spec), (str(suite),), "M7", str(tmp_path))
    assert result.covered_req_ids == ("AC-01",)
    assert result.passed is False
    assert result.unknown_requirement_links == (("TC-1", "AC-99", "Cases!12"),)


def test_m7_manual_duplicate_declaration_requires_reconciliation(tmp_path):
    from tools.manual import manual_pipeline_adapter as adapter

    spec = tmp_path / "spec.md"
    spec.write_text(
        "- AC-01: Return a receipt for a valid request.\n"
        "- Reference AC-01 in the checkout flow.\n"
        "- AC-01: Refuse all receipt generation.\n",
        encoding="utf-8",
    )
    inventory = adapter.extract_manual_spec_inventory(str(spec), str(tmp_path))
    assert inventory.conflicting_requirement_ids == ("AC-01",)
    assert inventory.requirement_sources["AC-01"] == ("line:1", "line:2", "line:3")
    assert adapter.certify_manual_red_phase(str(spec), "M7", str(tmp_path)).status == "REJECTED_INVALID_SPEC"


def test_m8_manual_mutation_uses_expected_outcomes_not_title_keywords(tmp_path):
    from tools.manual import manual_pipeline_adapter as adapter

    spec = tmp_path / "spec.md"
    suite = tmp_path / "suite.md"
    spec.write_text("- AC-01: Reject input longer than 8 characters.\n", encoding="utf-8")
    head = (
        "| TC ID | REQ ID | Title | Steps | Expected Result | Test Data | Tags |\n"
        "| --- | --- | --- | --- | --- | --- | --- |\n"
    )
    suite.write_text(head + "| TC-1 | AC-01 | Negative boundary | Reject input | Works properly | 9 chars | @boundary |\n")
    weak = adapter.run_spec_mutation_audit(str(spec), (str(suite),), repo_root=str(tmp_path))
    assert "M_BOUNDARY_INVERT::AC-01" in weak.survived_mutants
    assert weak.killed_mutants == 0

    suite.write_text(head + "| TC-1 | AC-01 | Size limit | Submit input | HTTP 400 rejects input over max length | 42 chars | @boundary |\n")
    far = adapter.run_spec_mutation_audit(str(spec), (str(suite),), repo_root=str(tmp_path))
    assert "M_BOUNDARY_INVERT::AC-01" in far.survived_mutants

    suite.write_text(head + "| TC-1 | AC-01 | Size limit | Submit input | HTTP 400 rejects input over max length | 9 chars | @boundary |\n")
    strong = adapter.run_spec_mutation_audit(str(spec), (str(suite),), repo_root=str(tmp_path))
    assert strong.passed
    assert strong.kill_evidence["M_BOUNDARY_INVERT::AC-01"] == ("TC-1",)


def test_m8_manual_requires_field_and_failure_oracle_in_the_same_case(tmp_path):
    from tools.manual import manual_pipeline_adapter as adapter

    spec = tmp_path / "spec.md"
    suite = tmp_path / "suite.md"
    spec.write_text("- AC-01: Reject invalid email addresses.\n", encoding="utf-8")
    head = (
        "| TC ID | REQ ID | Title | Steps | Expected Result | Test Data | Tags |\n"
        "| --- | --- | --- | --- | --- | --- | --- |\n"
    )
    cases = [
        ("Check name field", "HTTP 400 denies the request", False, True),
        ("Check email field", "A receipt appears with a tracking reference", False, False),
        ("Check email field", "HTTP 400 denies the request", True, True),
    ]
    for title, expected, field_killed, boundary_killed in cases:
        suite.write_text(head + f"| TC-1 | AC-01 | {title} | Submit input | {expected} | - | - |\n", encoding="utf-8")
        result = adapter.run_spec_mutation_audit(str(spec), (str(suite),), repo_root=str(tmp_path))
        assert ("M_FIELD_FAULT::email" in result.kill_evidence) is field_killed
        assert ("M_BOUNDARY_INVERT::AC-01" in result.kill_evidence) is boundary_killed
