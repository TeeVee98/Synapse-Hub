<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0022: Cổng chất lượng đa trạng thái, bảo vệ shell theo chiều sâu và quản trị một nguồn chuẩn

- **Ngày:** 2026-11-25
- **Trạng thái:** Đã phê duyệt (Accepted)
- **Phạm vi:** Bộ máy Cổng chất lượng (`tools/core/verify_all.py`, các cổng 8/9/10/11), Bảo mật shell (`tools/lint/pre_bash_guard.py`), Bộ quy tắc & Manual QA (`AGENTS.md`, `testing/manual/manual_testing_rules.md`), SLA hiệu năng (`synapse.config.json`) và vệ sinh danh mục 57 kỹ năng (`skills_index.json`, `validate_skills_schema.py`).

## Bối cảnh

Đợt kiểm toán thực nghiệm kho mã nguồn (`synapse_hub_audit.md`) đã phát hiện nhiều khoảng trống về tính trung thực (truth-anchor) trong hệ thống kiểm định tự động và lớp bảo vệ:
1. Tùy chọn `--tier fast` bỏ qua bộ test hồi quy nhưng vẫn in `"100% DoD COMPLIANT"`; trong khi đó Cổng 10 tự sinh tệp JTL `local://benchmark` từ phép tuần tự hóa JSON để vượt qua kiểm tra HTTP SLA và trả về `True` ngay cả khi không import được `jtl_analyzer`.
2. Phân tích tĩnh heuristic của Cổng 8 và các tầng mô phỏng nghiên cứu của Cổng 11 gắn nhãn `"PASS"` / `"VERIFIED"` không thể phân biệt với kiểm định chạy thực tế; còn Cổng 9 lại chạy kiểm tra hoàn thiện UI trên một kho mã CLI/thư viện.
3. Cơ chế chỉ dùng biểu thức chính quy (regex) trong `pre_bash_guard.py` đã bỏ lọt 10/16 vector tấn công đối kháng (`rm -rf /*`, `rm -r -f /`, `bash -c`, `git push origin main --force`, `.env | curl`, `curl | sh`, `pip install`).
4. Ngưỡng SLA bị phân mảnh giữa tệp cấu hình, bộ quy tắc và kỹ năng; thư mục `testing/manual/` thiếu tệp quy tắc độc lập với từng AI agent; hơn 40 kỹ năng lặp lại cùng một dòng Handoff mẫu; và `solo_runner.py` đã phình vượt mốc 3.900 dòng.

## Quyết định

1. **Cổng chất lượng đa trạng thái (`PASS`, `HEURISTIC_PASS`, `SKIPPED_NO_LOAD_ARTIFACT`, `SKIPPED_BY_CONFIG`, `FAIL`):**
   - Tắt mặc định `auto_benchmark_fallback`, loại bỏ hoàn toàn các artifact giả lập `local://benchmark`, bổ sung kiểm tra độ trượt P95 so với baseline (`max_p95_regression_pct: 15.0`) và buộc lỗi import `jtl_analyzer` phải chặn cứng (fail-closed).
   - Lượt chạy ở tầng fast chỉ xuất trạng thái `[PARTIAL PASS - FAST TIER | Regression Suite Not Run]` (`verification_completeness = "PARTIAL_FAST_TIER"`) và không bao giờ ghi biên nhận mật mã DoD.
   - Tách riêng 6 tầng `RESEARCH_SIMULATION_TIERS` của Cổng 11 dưới nhãn `[INFO / SIMULATION]`, chỉ đánh giá đạt/trượt dựa trên 9 tầng đang vận hành thực tế.
2. **Bảo vệ shell bằng tách token (`shlex` + bóc tách đệ quy):**
   - Thay thế regex thuần bằng tách token `shlex`, chuẩn hóa cờ lệnh, bóc tách đệ quy có giới hạn cho `bash -c`/`sh -c`/`eval`/`$(...)`, phát hiện rò rỉ bí mật qua pipeline, chặn `git push --force` bất kể vị trí tham số và thêm lớp bảo vệ thay đổi gói Python/JS.
3. **Quy tắc một nguồn chuẩn, Manual QA, chuẩn hóa danh mục 57 kỹ năng và tách mô-đun:**
   - Nối `sync_agent_rules.sync_all(check_only=True)` vào Cổng 4, tạo `testing/manual/manual_testing_rules.md` kèm tiêu chí thoát chế độ QUICK (`check_quick_exit_criteria`), sắp xếp và bỏ cắt xén `skills_index.json` đồng thời thay thế 40 dòng Handoff khuôn mẫu bằng định dạng đặc thù từng lĩnh vực được kiểm soát bởi `check_handoff_boilerplate_diversity`, và tách `tools/orchestration/solo_contracts.py`.

## Hệ quả

- Đầu ra của các cổng chất lượng trở nên trung thực theo bằng chứng thực tế trên cả CI, CLI lẫn báo cáo xuất JSON/JUnit.
- Toàn bộ định danh thư mục của 57 kỹ năng và hợp đồng đóng gói wheel giữ nguyên 100%, không có liên kết hỏng hay xung đột trigger.
- `solo_runner.py` tái xuất (re-export) toàn bộ symbol hợp đồng đã tách từ `solo_contracts.py` để bảo đảm tương thích ngược tuyệt đối.
