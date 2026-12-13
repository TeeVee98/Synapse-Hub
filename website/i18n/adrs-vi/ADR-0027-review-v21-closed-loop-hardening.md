<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0027: Gia cố quy trình `/review` v2.1 vòng khép kín (diff tệp untracked, chặn hằng đúng, chuẩn `/solo` nghiêm ngặt và AST đa dòng)

- **Trạng thái:** Đã chấp nhận (Đạt chứng nhận DoD)
- **Ngày:** 2026-11-26
- **Kế hoạch nguồn:** `implementation_plan.md`
- **Người quyết định:** Synapse Hub Autonomous Agent Core & Đội ngũ Kỹ thuật

---

## Bối cảnh và vấn đề cần giải quyết

Tiếp nối ADR-0026 (`/review` v2.0), một đợt kiểm toán chuyên sâu đối với bộ đánh giá vòng khép kín đã phát hiện nhiều điểm mù cụ thể xuyên suốt các khâu nạp diff, kiểm tra AST, cưỡng chế nguồn gốc `/solo` và đối chiếu ma trận xác minh (Verification Matrix):

1. `get_git_diff(..., "uncommitted")` chỉ dùng `git diff HEAD`, khiến các tệp `[CREATE]` mới tạo (untracked) bị bỏ sót khỏi quá trình phân tích AST, kiểm tra tràn phạm vi và quét cú pháp/vòng lặp phụ thuộc. Đồng thời, `OutputDiffSentinel.audit_git_diff` cũng bỏ qua các mục tiêu `--staged` và `--branch`.
2. `AstTautologyAnalyzer` chỉ gắn cờ các assertion hằng sai tĩnh `False` (phục vụ chống gian lận `--red`), để lọt các assertion vượt qua giả kiểu hằng đúng (`assert True`, `assert 1 == 1`) qua cửa `/review` và kiểm tra ma trận Mục 4 mà không bị phát hiện.
3. Cờ `--strict-solo` không bắt buộc phải có biên nhận Mutation hợp lệ hoặc tệp `decisions.tsv` khi đã tồn tại `M*_red.json`, chấp nhận biên nhận mutation chưa ký hoặc miễn trừ `AST_CONTRACT_VERIFIED` chưa được kiểm chứng khi `total_generated > 0`, và `plan_dag_bridge.py` ghi đè tệp `M*_mutation.json` trên các milestone chứa nhiều tệp.
4. Tầng 2 và Tầng 5 bỏ sót phương thức trong lớp, hiện tượng nới rộng kiểu trả về (return-type widening), chữ ký `def` trải nhiều dòng, vòng lặp import đi qua `pkg/__init__.py`, và chưa giới hạn đối chiếu điểm gọi (call-site) theo đối tượng tiếp nhận (receiver).
5. Cờ `--verify-cove` lại dùng các quy tắc CoVe dành cho mã/test để kiểm tra chính tệp báo cáo Markdown xuất ra, thay vì xác minh các tuyên bố `file:line`, phán quyết và số lượng phát hiện (finding count) đối chiếu với sự thật trên đĩa.

---

## Động lực quyết định và các bất biến

1. **Không hồi quy và phân tầng phi chu trình:** Duy trì sự tách biệt giữa `plan_review_auditor.py` và `solo_runner.py`, đồng thời giữ nguyên không sai lệch (zero-drift) mọi cờ lệnh trong `cli_specs.json` / `tools_schema.json`.
2. **Tra cứu khóa thuần chỉ đọc (True Read-Only Key Lookup):** Đọc khóa HMAC hiện có qua `get_receipt_hmac_key_readonly()` trong quá trình chạy `/review` mà tuyệt đối không tự sinh mới tệp `.git/synapse_receipt_hmac.key`.
3. **Siết chặt có tương thích ngược:** Đặt mặc định `AstTautologyAnalyzer(flag_true_tautologies=False)` cho chế độ chống gian lận `--red`, trong khi `/review` và `plan_review_auditor` bật `flag_true_tautologies=True` (miễn trừ bên trong các khối `except`). Chế độ chạy độc lập `solo_runner.py --purple` giữ tương thích với luồng `--red -> --purple` cũ thông qua `require_mutation_receipt=False`.

---

## Các quyết định kiến trúc (v2.1)

1. **Hợp đồng pháp y tầng lá và diff (`solo_contracts.py`, `output_diff_sentinel.py`):**
   - Bổ sung `flag_true_tautologies`, `get_receipt_hmac_key_readonly`, `compute_mutation_receipt_hmac`, và `verify_mutation_receipt_hmac`.
   - Tham số hóa `OutputDiffSentinel.audit_git_diff(repo_root, target=...)` để hỗ trợ đồng bộ các đích `uncommitted`, `staged`, và tham chiếu nhánh (branch refs).
2. **Diff lõi, tinh gọn AST và kiểm chứng sự thật CoVe (`senior_code_review.py`):**
   - Tổng hợp unified diff có giới hạn kích thước cho tệp untracked (`build_untracked_file_diff`), sửa lỗi lệch dòng `\ No newline at end of file` và đường dẫn có ngoặc kép trong `parse_diff`, kiểm tra độ lồng nhau `> 4` đối với các hàm có chỉnh sửa phần thân, gắn cờ các import cấp đỉnh không dùng tới, khoanh vùng kiểm tra comment mã chết chỉ áp dụng cho tệp mã nguồn, và xác minh tuyên bố trong báo cáo Markdown xuất ra đối chiếu với sự thật trên đĩa (`verify_review_markdown_claims`).
3. **Đối chiếu không tin cậy mặc định (`plan_review_auditor.py`):**
   - Kiểm toán phương thức lớp, cặp khóa `(file, symbol)`, hiện tượng nới rộng kiểu trả về, và các hợp đồng Mục 2 gắn phạm vi theo milestone.
   - Hỗ trợ đường dẫn test đa ngôn ngữ (`.spec.ts`/`.test.js`) và biểu thức boolean `and`/`or` cho cờ `-k` ở Mục 4.
   - Cưỡng chế các mã lỗi `MISSING_MUTATION_RECEIPT`, `MISSING_DECISION_LOG`, `TAMPERED_MUTATION_RECEIPT`, `INVALID_RED_RECEIPT`, và giới hạn miễn trừ `AST_CONTRACT_VERIFIED` (`total_generated == 0`) dưới chế độ `--strict-solo`.
   - Phân tích chữ ký `def` đa dòng (kết hợp AST từ `HEAD` và bộ phân tích diff cân bằng ngoặc), phát hiện vòng lặp import qua `pkg/__init__.py`, và khoanh vùng kiểm tra điểm gọi hàm theo đối tượng receiver đã được import.
4. **Tổng hợp cầu nối và ký biên nhận mutation (`plan_dag_bridge.py`, `solo_runner.py`):**
   - Tổng hợp kết quả mutation của các milestone đa tệp qua `_aggregate_milestone_mutation_results` thành một biên nhận `M*_mutation.json` duy nhất có chữ ký HMAC (`AggregatedMutationReceiptDTO`), đồng thời ký mật mã các biên nhận độc lập từ `certify_mutation_phase`.

---

## Xác minh và cam kết đảm bảo

- Các bộ test `tests/test_senior_code_review.py`, `tests/test_review_plan_solo_reconciliation.py`, `tests/test_plan_dag_solo_bridge.py`, và `tests/test_solo_runner.py` xác minh đầy đủ các kịch bản tích cực, tiêu cực, biên và cờ CLI/khả năng chịu lỗi.
- Kiểm thử đột biến động trực tiếp đạt tỷ lệ tiêu diệt `>= 80.0%` trên cả `senior_code_review.py`, `plan_review_auditor.py`, và `plan_dag_bridge.py`.
