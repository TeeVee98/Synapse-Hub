<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0061: Chuẩn hóa độ sâu đồng đều cho kỹ năng (1.500–3.200 token) và tiêu chuẩn mở dần nội dung

- **Trạng thái:** Đã phê duyệt (Chứng nhận DoD)
- **Ngày:** 2026-12-13
- **Tác giả:** Thế Vị (@TeeVee98)
- **Mở rộng từ:** `ADR-0060` (`docs/adr/ADR-0060-real-world-skill-agent-effectiveness-and-eval-gate.md`)

## Bối cảnh

Sau `ADR-0060`, đợt kiểm kê toàn bộ 51 kỹ năng cho thấy độ sâu vận hành không đồng đều: trong khi các kỹ năng QA lõi chứa 2.000–3.100 token kèm danh mục `references/` và ma trận quyết định, vẫn còn **12 trên 51 kỹ năng** ở dạng khung mỏng (`612–1,496` token ước tính, `0` tệp `references/` và `11/12` thiếu bảng quyết định/xử lý lỗi có cấu trúc). Nếu mở rộng nội tuyến thiếu kỷ luật, chúng sẽ vượt trần 3.200 token đặt ra ở `ADR-0060` và tái diễn tình trạng phình ngữ cảnh (`ADR-0049`).

## Quyết định

1. **Tiêu chuẩn độ sâu hai tầng theo nguyên tắc mở dần (Progressive Disclosure):**
   - **Tầng 1 (Lõi `SKILL.md`, `1,500–3,200` token ước tính):** Mọi kỹ năng phải nêu rõ phạm vi không đảm nhận (non-goals), bảng ma trận quyết định/lỗi có cấu trúc, công thức chạy cụ thể cho cả Client-Mode (`SYNAPSE_MODE=client`) và Hub-Mode, danh sách anti-pattern cần loại bỏ và tiêu chí DoD kiểm chứng được.
   - **Tầng 2 (`references/*.md`, nạp theo nhu cầu):** Các bộ vector kiểm thử chuẩn, bảng mã trạng thái giao thức, danh mục ca đối kháng tiêu cực và mẫu sao chép sẵn nằm trong các playbook `references/*.md` riêng của từng kỹ năng và chỉ nạp khi cần.
2. **Đào sâu toàn bộ 12 kỹ năng mỏng:** Nâng cấp nhóm P0 (`localization-and-i18n-qa`, `observability-and-chaos-qa`, `ai-rag-and-llm-eval`), P1 (`architecture-decision-records`, `mcp-server-and-bridge-qa`, `graphql-and-grpc-testing`, `concurrency-and-payment-interop-qa`, `skillspector-security-guard`, `mobile-maestro-detox-patterns`) và P2 (`event-stream-qa-orchestrator`, `qa-aci-interface`, `actor-qa-swarm`), đồng thời bổ sung 12 playbook `references/*.md` mới.
3. **Cổng kiểm soát độ sâu tự động (`tools/lint/validate_skills_schema.py`):** Bổ sung `SkillDepthParityFindingDTO`, `SkillDepthParityReportDTO`, `validate_skill_depth_parity()` và cờ `--check-depth` cưỡng chế khoảng `[1,500..3,200]` token ước tính cùng `>= 2` thành phần có cấu trúc (khối mã, bảng, tài liệu tham khảo) trên toàn bộ 51 kỹ năng.

## Hệ quả

- **Tích cực:** 51/51 kỹ năng hiện nằm gọn đồng đều trong khoảng `[1,546..3,115]` token lõi, không còn kỹ năng khung mỏng, không còn kỹ năng phình quá trần, không va chạm kỹ năng cùng nhóm, không phát hiện cảnh báo SkillSpector và có thêm 12 playbook `references/` đạt chuẩn sản xuất.
- **Chi phí / Ràng buộc:** Mọi kỹ năng mới tạo trong tương lai phải cung cấp đủ bảng chuyên môn, công thức thực thi và tài liệu tham khảo thật để vượt qua `--check-depth`, thay vì bản nháp sơ sài 50 dòng.
- **Điều kiện xem xét lại:** Đánh giá lại sàn `1,500` token nếu thử nghiệm A/B theo cặp thực tế (`real_user_client_tasks.json`) chứng minh thẻ kỹ năng siêu gọn `< 1,000` token mang lại tỷ lệ Pass@1 cao hơn trên một số mô hình cụ thể.

## Kiểm chứng thực nghiệm

- `python3 tools/lint/validate_skills_schema.py --check-portability --check-depth --json`: `51/51` PASS (`min=1,546`, `max=3,115` token).
- `python3 tools/core/skillspector.py --scan-skills --format json`: `SAFE` (`0` cảnh báo trên `152` tệp đã quét).
- `python3 tools/lint/skill_collision_guard.py --json`: `PASS` (`0` va chạm).
- `python3 benchmarks/qa_eval/skill_agent_real_eval.py --gate --json`: `9.98 / 10` (`PASS`).
- `python3 tools/core/verify_all.py --mode hub --tier impact`: Toàn bộ 11 Cổng chất lượng đều được xác minh đạt.
