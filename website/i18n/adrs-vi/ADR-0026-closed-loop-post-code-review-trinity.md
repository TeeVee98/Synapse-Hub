<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0026: Bộ kiểm toán đối kháng sau lập trình khép kín `/review` (mặt phẳng điều khiển `/super-plan -> /solo -> /review`)

- **Trạng thái:** Đã phê duyệt (đạt chứng nhận DoD)
- **Ngày:** 2026-11-26
- **Kế hoạch nguồn:** `review_super_plan.md`
- **Người quyết định:** Đội ngũ kỹ sư và lõi Agent tự chủ Synapse Hub

---

## Bối cảnh và vấn đề cần giải quyết

Trước đây, Synapse Hub đã cung cấp `/super-plan` (lập kế hoạch kiến trúc định hướng đặc tả với manifest định kiểu, tập ghi DAG và ma trận kiểm chứng) và `/solo` (thực thi đơn agent theo chuỗi Red -> Blue -> Mutation -> Purple kèm biên lai ký HMAC). Tuy nhiên, bước đánh giá mã nguồn sau khi lập trình lại thiếu một bộ đối chiếu tất định theo nguyên tắc không tin cậy mặc định (zero-trust) nhằm xác minh rằng diff mã nguồn từ `/solo`, hợp đồng AST, các điểm gọi hạ nguồn và biên lai mật mã thực sự khớp với hợp đồng `/super-plan` đã phê duyệt.

Khi thiếu một bộ kiểm toán độc lập:
- Các file `[CREATE]` bị thiếu, file `[DELETE]` chưa được xóa, hoặc hiện tượng phình phạm vi âm thầm ngoài tập ghi đã hoạch định dễ lọt qua bước duyệt diff thủ công.
- Hợp đồng DTO/hàm ở Mục 2 có thể bị trôi lệch số lượng tham số, mất `@dataclass(frozen=True)`, hoặc bị nới rộng kiểu cụ thể thành `Any` trần.
- Các file kiểm thử có thể bị chỉnh sửa hay làm yếu đi sau khi chứng nhận Red (trôi lệch `test_tree_hash`) hoặc chứa các assertion hiển nhiên (tautological).
- Chữ ký hàm thay đổi có thể âm thầm làm vỡ các điểm gọi hạ nguồn nằm ngoài diff trực tiếp hoặc vô tình tạo ra vòng lặp import.

---

## Động lực quyết định và các nguyên tắc bất biến

1. **Độc lập theo nguyên tắc Zero-Trust:** Xác minh lại biên lai HMAC-SHA256, ảnh chụp SHA-256 `test_tree_hash`, hợp đồng AST và các điểm gọi hạ nguồn trực tiếp từ trạng thái thực trên đĩa thay vì tin vào lời tường thuật của agent.
2. **Phân tầng phi chu trình nghiêm ngặt:** `solo_runner.py` đã import `senior_code_review.py`; do đó `senior_code_review.py` và `plan_review_auditor.py` TUYỆT ĐỐI KHÔNG ĐƯỢC import `solo_runner.py` (chỉ được dựa vào các module lá gồm `solo_contracts.py`, `call_graph_indexer.py`, `neuro_symbolic_solver.py`, `dag_self_healer.py` và `decision_log.py`).
3. **Tương thích ngược 100% về CLI và mock:** Bảo toàn trọn vẹn 13 bài kiểm thử `TestSeniorCodeReview` hiện có (bao gồm chuyển tiếp chính xác tham số từ khóa `main -> run_review`) và giữ cho lệnh `agent-qa review` chạy độc lập luôn sạch sẽ trên các kho mã có biên lai lịch sử không liên quan.
4. **Vai trò chẩn đoán chỉ đọc nghiêm ngặt:** `/review` (`.agent/skills/review/SKILL.md`) vận hành hoàn toàn ở chế độ chẩn đoán chỉ đọc (DIAGNOSTIC) và không bao giờ va chạm định tuyến với skill kiểm thử độ bền đặc tả (`review-spec`).

---

## Quyết định kiến trúc (Nhánh được chọn: Nhánh B)

Thiết lập `/review` làm trụ cột thứ ba của mặt phẳng điều khiển kỹ thuật khép kín (`/super-plan -> /solo -> /review`):

1. **Bộ máy đối chiếu dạng module (`tools/orchestration/plan_review_auditor.py`):**
   - Cung cấp các DTO bất biến (`PlanReconciliationDTO`, `SoloProvenanceAuditDTO`, `CallerCompatibilityDTO`, `UnifiedReviewReceiptDTO`) và hàm `audit_plan_and_solo_execution(...)`.
   - Đối chiếu tập ghi ở Mục 1 & 3, hợp đồng DTO/hàm AST Python ở Mục 2, các hàm kiểm thử trong Ma trận kiểm chứng ở Mục 4 (thông qua `AstTautologyAnalyzer`), biên lai Red & Mutation ký HMAC-SHA256 của `/solo` (bao gồm phát hiện chỉnh sửa `test_tree_hash` sau pha Red và kiểm toán chặt `decisions.tsv`), cùng các điểm gọi hạ nguồn (`CallGraphIndexer` giới hạn `<= 50` file + `DependencyCycleSolver` kiểm tra import không vòng lặp).
   - Ký nguyên tử `reports/code_review_receipt.json` (`tempfile.mkstemp` + `os.replace`) với xác minh HMAC-SHA256 theo thời gian hằng số.
2. **Nâng cấp bộ đánh giá chuẩn (`tools/orchestration/senior_code_review.py`):**
   - Bổ sung kiểm tra dựa trên AST cho ngoại lệ bị nuốt nhiều dòng, tham số mặc định có thể biến đổi (mutable default), lỗ hổng bảo mật `shell=True`/`eval`/`exec`, lỗi timeout dùng `time.time()` không đơn điệu, bài test chứa assertion hiển nhiên, kiểm tra độ lồng nhau sâu (`> 4`) theo 4 góc nhìn `simplify`, và kiểm tra câu chữ giới hạn bằng `HumanizeLinter`.
   - Bổ sung các cờ CLI `--plan`, `--milestone`, `--strict`, `--strict-solo` và `--receipt-out` bằng cơ chế chuyển tiếp `extra_kwargs` có điều kiện trong `main()`.
3. **Đồng bộ CLI, Schema, Skill Router và đa IDE:**
   - Phơi bày toàn bộ cờ mới trên lệnh `agent-qa review` (`tools/core/cli_specs.json`) và đưa `senior_code_review.py` vào `tools/tools_schema.json` với độ lệch schema bằng 0.
   - Phát hành `.agent/skills/review/SKILL.md`, đăng ký định tuyến `/review` không xung đột trong `tools/core/skill_router.py`, và mở rộng `tools/core/sync_agent_rules.py` để đồng bộ `.claude/commands/review.md` cùng `.windsurf/workflows/review.md` trong khi vẫn giữ hồ sơ client `starter` dưới 35 dòng.

---

## Biện pháp giảm thiểu lỗ hổng

1. **Ghi/đọc biên lai nguyên tử & đồ thị phi chu trình:** Cơ chế ghi ra file tạm rồi `os.replace` ngăn chặn race condition gây vỡ JSON; biên lai hỏng sẽ tạo ra phát hiện có cấu trúc `CORRUPT_SOLO_RECEIPT` thay vì làm sập chương trình; việc không import `solo_runner.py` bảo đảm tuyệt đối tính phi chu trình.
2. **Giới hạn độ trễ AST & đồ thị gọi hàm:** Tái sử dụng `.cache/call_graph_index.json` (`< 5ms`), giới hạn quét AST của bên gọi ở mức `<= 50` phụ thuộc trực tiếp đối với các hàm có chữ ký thay đổi, và chuyển mọi `SyntaxError` thành phát hiện mức `Must fix` rõ ràng.
3. **Chặn hồi quy & bảo vệ xung đột định tuyến:** Chuyển tiếp tham số từ khóa có điều kiện giữ nguyên các mock `main()` cũ; biểu thức `_REVIEW_SPEC_GUARD_RE` ngăn các prompt về `/review-spec`, BRD và `.feature` va chạm với `/review`.

---

## Hệ quả và cam kết đảm bảo

- **Tích cực:** Đạt tính tất định khép kín xuyên suốt từ khâu lập kế hoạch (`/super-plan`), thực thi (`/solo`) đến kiểm toán độc lập (`/review`); đạt tỷ lệ tiêu diệt đột biến trực tiếp `100.0%` trên cả `plan_review_auditor.py` (`20/20`) lẫn `senior_code_review.py` (`20/20`).
- **Ràng buộc:** Mọi thay đổi đối với cờ CLI của `senior_code_review.py` phải luôn đồng bộ với `tools/core/cli_specs.json` và `tools/tools_schema.json` (được ép kiểm bởi `cli_schema_sentinel.py`), và `plan_review_auditor.py` không bao giờ được import `solo_runner.py`.
