<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0060: Gia cố hiệu quả thực tế của 51 kỹ năng & 15 agent và cổng đánh giá liên tục

- **Trạng thái:** Đã phê duyệt (Chứng nhận DoD)
- **Ngày:** 2026-12-13
- **Tác giả:** Thế Vị (@TeeVee98)
- **Thay thế / Mở rộng:** Mở rộng `ADR-0049` (bằng chứng suy luận QA thực tế) và `ADR-0052` (benchmark theo cặp)

## Bối cảnh

Đợt kiểm toán hiệu quả thực tế trên toàn bộ 51 kỹ năng (`skills_index.json`) và 15 agent (`agents_manifest.json`: 9 persona + 6 specialist) đã bộc lộ khoảng cách lớn giữa mức tuân thủ tĩnh (~9.0/10) và độ sẵn sàng vận hành thực tế (**5.49/10**):

1. **Lệch tham chiếu và các agent "bóng ma":** 6/9 persona vẫn tham chiếu tới 15 ID kỹ năng đã bị xóa hoặc gộp mà `lint_ai_docs.py` bỏ qua âm thầm; 7/51 kỹ năng đang hoạt động bị mồ côi (không agent nào gắn); 8/9 persona thiếu mục `## Prompt Defense Baseline`; cả 6 specialist đều có 0 khai báo `skills:`, 0 phân tách chế độ Client-Mode, 0 hook FSM và 0 điểm nối điều phối từ orchestrator.
2. **Kiểm toán viên trực giao (Orthogonal Auditor) chỉ nằm trên siêu dữ liệu:** `fsm_enforcer.py` chỉ trả về siêu dữ liệu `requires_orthogonal_auditor` mà không chặn hành vi cùng một họ mô hình tự chứng nhận cho chính mình trong `advance_stage()`.
3. **Lệch định tuyến song ngữ và benchmark:** `bilingual_vi_intent_bench.py` trượt cổng (`87.12% < 90.0%`, ECE `0.0932`) do 13 kỳ vọng kỹ năng cũ và các điểm va chạm đang tồn tại (`SHORT-14`, `HOM-05`); bộ định tuyến 102 prompt tự nhiên EN+VI chỉ đạt `85.3%` Top-1, trong đó `token-and-context-optimizer` bị phân loại nhầm thành `INQUIRY` thuần túy (`0.0`).
4. **Tính di động Client-Mode và phình token:** 22/51 kỹ năng còn dẫn lệnh thô `python tools/...` mà thiếu hướng dẫn tương đương cho chế độ khách hàng (`SYNAPSE_MODE=client`); riêng `rbt-manual-testing` phình lên tới 5.506 token ước tính.
5. **Thiếu kịch bản quỹ đạo và độ phủ đánh giá 11 lĩnh vực:** 0/15 agent có cassette quỹ đạo nhiều lượt trên `agent_aut_harness.py`, và `real_user_client_tasks.json` mới chỉ phủ 8 tác vụ.

## Quyết định

1. **Cổng toàn vẹn Agent–Skill thế giới đóng (`tools/lint/lint_ai_docs.py`):** Cưỡng chế `validate_agent_manifest_integrity()` ngay trong `lint_docs()` để kiểm tra không còn tham chiếu kỹ năng hỏng, không còn kỹ năng mồ côi, đủ 15/15 Prompt Defense & phân tách chế độ, và nối 100% specialist vào FSM + bộ điều phối.
2. **Hook FSM cho specialist và cổng Orthogonal Auditor chặn cứng (`agents_manifest.json`, `tools/core/fsm_enforcer.py`):** Gắn đủ cả 6 specialist vào `specialist_hooks` theo từng chặng và thực thi `enforce_orthogonal_auditor()` trong `FsmEnforcer.advance_stage()` (tương thích ngược bằng tham số tùy chọn kèm hỗ trợ miễn trừ tường minh có lý do).
3. **Hiệu chuẩn bộ định tuyến kỹ năng song ngữ và benchmark chuẩn (`tools/core/skill_router.py`, `tools/core/skill_utterances_registry.py`, `benchmarks/qa_eval/bilingual_vi_intent_bench.py`):** Mở rộng danh sách động từ mệnh lệnh hành động (`distill`, `shrink`, `prune`, `minify`), bổ sung luật phân tách đích danh (`skillspector-security-guard`, `file-and-report-validator`, `review-spec`, `actor-qa-swarm`), làm giàu câu mẫu VI+EN và căn chỉnh toàn bộ 132 ca benchmark về đúng 51 ID kỹ năng chuẩn.
4. **Tính di động Client-Mode và cổng mở dần theo trần 3.200 token (`tools/lint/validate_skills_schema.py`, `tools/core/sync_skills_manifest.py`):** Thực thi `validate_client_mode_portability()` (`--check-portability`), bổ sung hướng dẫn CLI hai chế độ phù hợp cho cả 22 kỹ năng từng phụ thuộc Hub (`--fix-client-mode`) và tách `rbt-manual-testing/SKILL.md` (`5,506 -> 1,812` token) sang `references/field-validation-25.md`.
5. **Đấu trường đánh giá thực tế liên tục (`benchmarks/qa_eval/skill_agent_real_eval.py`, `benchmarks/qa_eval/real_user_client_tasks.json`):** Đánh giá toàn bộ 51 kỹ năng (102 bài thử tự nhiên EN+VI + tính di động) và cả 15 agent (cassette nhiều lượt trên `agent_aut_harness.py` + kiểm tra trực giao FSM) sau cờ `--gate --json`, song song với bản khai báo A/B thực tế 22 tác vụ phủ đủ 11 lĩnh vực cùng thang chấm trích dẫn gọn chống phình.

## Kiểm chứng và tác động thực nghiệm

| Chỉ số | Trước nâng cấp (Baseline) | Sau chứng nhận (Certified) |
|---|---:|---:|
| Điểm đánh giá hiệu quả thực tế tổng hợp | `5.49 / 10` | **`9.98 / 10`** (`--gate PASS`) |
| `bilingual_vi_intent_bench.py` Top-1 / ECE | `87.12%` / `0.0932` (`FAIL`) | **`99.24%` / `0.0406` (`PASS`)** |
| Định tuyến 102 prompt tự nhiên (EN / VI / Tổng) | `90.2%` / `80.4%` / `85.3%` | **`98.04%` / `100.0%` / `99.02%`** |
| Tham chiếu kỹ năng hỏng / Kỹ năng mồ côi | `15` / `7` | **`0` / `0`** |
| Specialist đã nối / Cổng Orthogonal Auditor | `0/6` / Chỉ metadata | **`6/6` / Cưỡng chế Fail-Closed** |
| Kỹ năng tương thích Client-Mode (`<= 3,200` token) | `29/51` (tối đa `5,506`) | **`51/51` (tối đa `3,120`)** |
| Cassette quỹ đạo nhiều lượt của Agent đạt | `0/15` | **`15/15`** |
