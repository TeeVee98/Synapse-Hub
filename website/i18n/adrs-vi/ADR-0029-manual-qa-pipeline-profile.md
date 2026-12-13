<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0029: Hồ sơ pipeline kiểm thử thủ công (`--profile manual`) cho `/super-plan`, `/solo` và `/review`

- **Trạng thái:** Đã phê duyệt
- **Ngày:** 2026-11-27
- **Tác giả:** Thế Vị (@TeeVee98)
- **Phạm vi:** `tools/manual/manual_pipeline_adapter.py`, `tools/lint/plan_schema_sentinel.py`, `tools/design/super_plan_engine.py`, `tools/orchestration/solo_runner.py`, `tools/orchestration/plan_dag_bridge.py`, `tools/orchestration/plan_review_auditor.py`, `tools/orchestration/senior_code_review.py`

## Bối cảnh

Mặt phẳng điều khiển khép kín `/super-plan` -> `/solo` -> `/review` ban đầu được gắn chặt hoàn toàn với các tạo tác mã nguồn (`.py`, `.ts`, `.js`, `.groovy`, `.java`), kiểm tra DTO AST Python, bộ chạy test `pytest` / JS và đột biến cú pháp mã (`micro_mutator.py`). Khi chạy trực tiếp các lệnh này cho luồng kiểm thử thủ công Manual QA (phân tích BRD, bộ test case Markdown/Excel chuẩn ISO/IEC/IEEE 29119-3, truy vết ma trận RTM), hệ thống phát sinh hàng loạt từ chối dương tính giả (`FAKE_RED_REJECTED`, `UNVERIFIABLE_MATRIX_ROW`, `MISSING_SOLO_RECEIPTS`).

Trong khi đó, Synapse Hub đã tích hợp sẵn các bộ cảm biến Manual QA tất định:
- `tools/lint/manual_tc_linter.py` (cấu trúc 12/13 cột theo ISO 29119-3, danh sách đen kết quả mong đợi mơ hồ, tỷ lệ vàng 40/40/20)
- `tools/orchestration/goldfish_review.py` (`--mode brd` rà soát đặc tả không mang ngữ cảnh thiên kiến)
- `tools/manual/checklist_query.py` (25 bộ quy tắc kiểm tra hợp lệ trường nhập liệu chuẩn và các bất biến khả năng chịu lỗi)

## Quyết định

Bổ sung chế độ `--profile manual` theo hướng mở rộng thêm, hoàn toàn tương thích ngược trên cả `/super-plan`, `/solo` và `/review`, điều phối thông qua một **module adapter lá** duy nhất (`tools/manual/manual_pipeline_adapter.py`):

1. **Tính phi chu trình nghiêm ngặt ở tầng lá:** `tools/manual/manual_pipeline_adapter.py` chỉ kết hợp các cảm biến lá (`manual_tc_linter`, `goldfish_review`, `checklist_query`, `solo_contracts`) và không bao giờ import `solo_runner`, `plan_review_auditor`, `senior_code_review` hay `super_plan_engine`.
2. **Giá trị mặc định tương thích ngược:** Toàn bộ trình tạo và trình thực thi mặc định `profile="code"`, còn các bộ kiểm định và đánh giá mặc định `profile="auto"` (tự hiểu là `"code"` trừ khi bản kế hoạch khai báo rõ `Profile: manual`). Các bên gọi hiện có (`fan_in=61`) không cần sửa bất kỳ dòng mã nào.
3. **Biên lai Manual Red -> Green -> Spec-Mutation:**
   - **Pha Red (`--profile manual --red --spec <brd.md>`):** Tính mã băm SHA-256 `spec_hash` và khóa toàn bộ mã định danh `AC-`/`REQ-` trích xuất được vào biên lai ký HMAC để không một yêu cầu nào bị bỏ sót âm thầm.
   - **Pha Green (`--profile manual --green`):** Xác minh trạng thái đạt của `manual_tc_linter.py` (hỗ trợ cả bảng Markdown chuẩn ISO 29119-3 lẫn sổ tính `.xlsx` nhiều sheet của doanh nghiệp), tính nguyên tử của test case (chặn `COMPOUND_TEST_CASE`), liên kết truy vết RTM đạt 100% yêu cầu, không có test case mồ côi, và phủ đủ kịch bản tiêu cực/biên của 25 loại trường nhập liệu.
   - **Pha Purple / Mutation (`--profile manual --mutation`):** Chạy **Spec-Mutation** tiêm lỗi tất định (bỏ sót yêu cầu, đảo ngược điều kiện biên, vượt rào RBAC/IDOR, vượt khóa OTP, xung đột gửi trùng lặp double-submit, nhiễu trường nhập liệu) với cơ chế đối khớp token song ngữ tiếng Anh và tiếng Việt bỏ dấu ASCII, bắt buộc tỷ lệ tiêu diệt đột biến `>= 80.0%` kèm biên lai ký HMAC.
4. **Đánh giá Manual QA theo nguyên tắc Zero-Trust (`/review --profile manual`):** Đối chiếu tập ghi trên cả bộ test `.md` và `.xlsx` doanh nghiệp, độ phủ AC/REQ/YC, lỗi linter, tính nguyên tử TC (`COMPOUND_TEST_CASE_BUNDLING`), độ sâu bộ test (`SHALLOW_TC_DEPTH` < 2.0 TC/yêu cầu đối với đặc tả có >= 4 yêu cầu), nguồn gốc biên lai HMAC chỉ đọc (`get_receipt_hmac_key_readonly()`), và điểm Spec-Mutation vào bản biên lai ký số `reports/code_review_receipt.json`.

## Hệ quả

- **Tích cực:** Đội ngũ Manual QA được thừa hưởng cùng mức độ kỷ luật khép kín, cổng chặn đặc tả mơ hồ, biên lai chống sửa đổi và quy trình `/review` độc lập như kỹ sư automation mà không làm phân mảnh thêm một bộ CLI thứ hai.
- **Đánh đổi:** Spec-Mutation tĩnh đánh giá độ phủ theo từ khóa/quy tắc tất định trên các bảng Markdown; các trường hợp biên phức tạp về nghiệp vụ sâu vẫn nên kết hợp cùng `review-spec` và `tot-exploratory-testing`.
