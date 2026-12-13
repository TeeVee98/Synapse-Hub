<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0021: Đồng bộ toàn diện bộ quy tắc lõi, cầu nối IDE và kỹ năng chuyên môn

- **Trạng thái:** Đã phê duyệt (Accepted)
- **Ngày:** 2026-11-25
- **Người quyết định:** Thế Vị (@TeeVee98), Hội đồng đánh giá kiến trúc QA doanh nghiệp

## 1. Bối cảnh và vấn đề

Đợt kiểm toán toàn diện kho mã nguồn trải dài qua các nhóm Quy tắc lõi (Core Rules), Manual QA, Automation/Resilience, Bảo mật/Tuân thủ và Hiệu năng/Chịu tải đã chỉ ra 5 điểm nghẽn mang tính cấu trúc:
1. **Lệch đồng bộ quy tắc tĩnh:** `tools/core/sync_agent_rules.py` duy trì chuỗi hardcode `CANONICAL_INVARIANTS_MD` thay vì phân tích trực tiếp từ `AGENTS.md`, khiến các tệp cầu nối (`CLAUDE.md`, `.cursorrules`, `synapse-qa.mdc`) bị lệch âm thầm khi Nguyên tắc bất biến 16 và 17 được cập nhật dù công cụ vẫn báo `100% in sync`.
2. **Xung đột lược đồ 12 cột trong Manual QA:** `.cursor/rules/manual-qa.mdc` quy định cấu trúc 12 cột không tương thích với `rbt-manual-testing/SKILL.md`, `tools/lint/manual_tc_linter.py`, `spec_reconciler.py` và `md_to_xlsx.py`.
3. **Anti-pattern về cơ chế chờ và Clean POM ngay trong tài liệu:** `.cursor/rules/playwright.mdc` khuyến nghị dùng `waitForLoadState('networkidle')`, đi ngược lại Nguyên tắc bất biến 3; đồng thời các khối mã chuẩn trong kỹ năng (`web-vitals-and-performance-profiler`, `wcag-audit-patterns`) vẫn chứa `waitForTimeout(500)` và `networkidle` được che chắn bởi `<!-- classification: illustrative -->`.
4. **Khe hở biên ở cổng bảo mật và SLA:** `ai-agents/hooks/pre_tool_use.py` rơi vào trạng thái mở mặc định (fail-open) khi gặp JSON sai định dạng hoặc thiếu `pre_bash_guard`; `tools/security/safety_firewall.py` chặn luôn thao tác dọn dữ liệu `AUTO_` đơn lẻ và luồng checkout trên staging ngang mức với lệnh phá hủy hàng loạt như `Delete All`/`Purge`; `gate_10_perf_sla.py` kích hoạt microbenchmark CPU cục bộ ngay cả khi chạy ở chế độ `CLIENT`.
5. **Lệch phân loại kỹ năng và quy tắc song ngữ:** `lean-impact-scoreboard` bị đặt nhầm dưới `04-performance-and-load` (trigger `perf`), thư mục `testing/**/*.md` còn chứa các đoạn tiếng Việt chưa chuyển ngữ nằm ngoài phạm vi kiểm tra Quy tắc 16 của `invariant_checker.py`, và `gherkin_suite.py` bỏ qua khai báo `# language: vi`.

## 2. Phương án xem xét và quyết định

1. **Quyết định 1 — Chuẩn hóa lược đồ 12 cột + thẻ `@REQ-xxx` + tùy chọn cột thứ 13 `REQ ID`:**
   - Đồng nhất `.cursor/rules/manual-qa.mdc` theo chuẩn `STANDARD_12_COLUMNS` (`TC ID | Module | Risk Level | Test Title | Pre-Condition | Test Steps | Expected Result | Priority | Test Data | Automatable | Auto Type | Tags`), theo dõi thẻ `@REQ-xxx` trong cột `Tags` và cho phép bảng 13 cột tùy chọn (`REQ ID`) trong `manual_tc_linter.py` (chỉ số `rtm_linked_cases`).
   - *Lý do:* Không gây phá vỡ tương thích với các bộ test case 12 cột hiện có và công cụ xuất Excel, đồng thời vẫn đảm bảo truy vết yêu cầu RTM đầy đủ.
2. **Quyết định 2 — Tách chế độ cho Cổng 10 SLA và tường lửa an toàn phân tầng rủi ro:**
   - Giới hạn cơ chế `auto_benchmark_fallback` trong `gate_10_perf_sla.py` chỉ áp dụng cho chế độ `HUB`; chế độ `CLIENT`/`TARGET` sẽ chặn cứng (fail-closed) nếu thiếu hoặc hết hạn báo cáo load test.
   - Chuyển `pre_tool_use.py` sang cơ chế chặn cứng (`deny`, exit `1`) khi payload không rỗng bị sai cú pháp hoặc thiếu `pre_bash_guard`, đồng thời phân tách `safety_firewall.py` thành lớp chặn tuyệt đối cho thao tác phá hủy hàng loạt và lớp xét ngữ cảnh cho thao tác đơn thực thể trên `localhost`/`staging` hoặc dữ liệu test `AUTO_`.
3. **Quyết định 3 — Trích xuất quy tắc bằng AST/Markdown, sắp xếp lại kỹ năng và hỗ trợ Gherkin song ngữ:**
   - Triển khai `extract_agents_md_sections()` trong `sync_agent_rules.py`, `check_skill_code_fences()` trong `lint_ai_docs.py`, mở rộng phạm vi quét Quy tắc 16 của `invariant_checker.py` sang `standards/` và `testing/`, di chuyển `lean-impact-scoreboard` về `skills/08-code-quality/` và bổ sung hỗ trợ `# language: vi` trong `gherkin_suite.py`.

## 3. Hệ quả

- **Tích cực:** Triệt tiêu hoàn toàn tình trạng lệch âm thầm ở các tệp cầu nối quy tắc, thực thi chuẩn Clean POM và cơ chế chờ thông minh (Dynamic Smart Waits) ngay trong tài liệu kỹ năng, bịt kín khe hở fail-open của hook, ngăn báo cáo đạt SLA giả lập trong kho mã khách hàng, và hỗ trợ biên dịch `.feature` BDD tiếng Việt bản địa mà không tốn token LLM.
- **Đánh đổi:** Các kho mã khách hàng bật Cổng 10 bắt buộc phải cung cấp tệp báo cáo `.jtl` hoặc `k6` thực tế còn trong hạn `max_artifact_age_hours` (hoặc chủ động tắt `gate_10_performance_sla` với các pipeline không chạy kiểm thử hiệu năng).
