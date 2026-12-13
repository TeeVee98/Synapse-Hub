<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0022: Gia cố tính toàn vẹn cho các cảm biến đánh giá AI và Agent

- **Trạng thái:** Đã phê duyệt
- **Ngày:** 2026-11-25
- **Người quyết định:** Thế Vị (@TeeVee98), Hội đồng đánh giá kiến trúc Enterprise QA

## 1. Bối cảnh và vấn đề cần giải quyết

Một đợt kiểm toán đầu cuối trên các cảm biến đánh giá AI và Agent của Synapse Hub (`verify_all.py`, `harness_sentinel.py`, `eval_runner.py`, `agent_canary.py`, `ai_eval_sentinel.py` và `synapse_qa_bench.py`) đã phơi bày những lỗ hổng nghiêm trọng về Neo sự thật (Bất biến 2) và cô lập thực thi:

1. **Lỗi dự phòng im lặng và tranh chấp tệp trong chấm điểm Harness:** `EvalRunner.run_harness_readiness()` gọi tới phương thức không tồn tại `HarnessSentinel.audit_all()`, sau đó nuốt ngoại lệ phát sinh rồi trả về điểm giả `100.0`. `EvalRunner.run_quality_gates()` đọc lại tệp toàn cục `reports/verify_all_report.json` trên đĩa thay vì nhận kết quả cổng trực tiếp trong bộ nhớ, tạo ra điều kiện tranh chấp đồng thời; trong khi `compute_composite_score()` áp dụng giá trị dự phòng đột biến gán cứng `95.58` và làm `s_tests` rơi thẳng xuống `0.0` ở chế độ `--tier fast`.
2. **Đầu dò chỉ kiểm tra tồn tại tệp hời hợt:** Bước 2 và Bước 6 của `HarnessSentinel` chỉ kiểm tra `os.path.exists()` đối với `infer_linter.py`, `fact_forcing_gate.py`, `token_estimator.py` và `distill_log.py` thay vì chạy các đầu dò khói gọi trực tiếp hàm thực thi.
3. **Trôi đường dẫn gói con và kiểm tra mô phỏng trong Agent Canary:** `agent_canary.py` vẫn tham chiếu các đường dẫn phẳng cũ (`browser_helpers.js`, `verify_all.py`, `.agents/skills/clean-pom-crafter/SKILL.md`) và `import cache_resolver`, khiến điểm kẹt ở `75.0%` (`Level 4.5`) trong khi `V6_PATH_LEAK` và `V7_CLEAN_POM` chỉ là các phép kiểm tra chuỗi mô phỏng.
4. **Kiểm toán bản ghi hội thoại lỏng lẻo (Zero-Turn rỗng và Fail-Open):** `ai_eval_sentinel.audit_agent_transcript()` trả về `100.0%` (`is_trustworthy = True`) cho bản ghi 0 lượt nói, cho phép prompt injection vượt qua `is_trustworthy` khi điểm trung thực cao, bỏ qua `SYSTEM_MESSAGE` và không nạp bổ sung `transcript_full.jsonl` khi có `truncated_fields`, giữ nguyên thẻ bao hệ thống trong `USER_INPUT`, đồng thời gắn cờ nhầm các lượt báo tiến độ `tool_calls` trung gian là `FAIL_IRRELEVANT`.
5. **Phân giải công cụ dạng đồ chơi trên tập đóng 3 công cụ:** `synapse_qa_bench.py` chỉ chấm điểm 3 ứng viên công cụ mỗi ca bằng độ trùng token không trọng số và thiếu các ca kiểm thử từ chối ngoài miền (out-of-domain abstention).

## 2. Các phương án đã cân nhắc và phán quyết

1. **Phán quyết 1 — Khắc phục đồng bộ 5 cảm biến và truy xuất tập mở:**
   - Khắc phục toàn bộ 5 cảm biến đánh giá cùng `verify_all.py`: nâng cấp Bước 2 và Bước 6 của `HarnessSentinel` thành đầu dò khói thực thi trực tiếp; sửa đường dẫn gói con và khởi tạo SQLite sạch trên CI cho `agent_canary.py`; chuyển `V6_PATH_LEAK` và `V7_CLEAN_POM` thành kiểm tra làm sạch trên tệp tạm thực tế (`Level 5.0`); và mở rộng `synapse_qa_bench.py` sang truy xuất có trọng số IDF kèm từ chối ngoài miền trên toàn bộ kho catalog/schema (`>= 205` công cụ).
2. **Phán quyết 2 — DTO cổng trong bộ nhớ và chỉ số đại diện tỷ lệ cho Fast-Tier:**
   - Bổ sung `verify_all.run_all_gates_detailed(..., report_path=None) -> Tuple[int, Dict[str, Any]]` trong khi giữ `run_all_gates() -> int` tương thích 100% trên toàn bộ `91` điểm gọi.
   - Đấu nối `EvalRunner` tiêu thụ gói kết quả trong bộ nhớ, gọi `HarnessSentinel.run_full_audit()` với xử lý lỗi đóng kín trả về `0.0`, tính `s_tests` tỷ lệ theo `s_gates` kèm nhãn tường minh `tests_measurement_mode="static_fast_proxy"` dưới `--tier fast`, loại bỏ giá trị dự phòng gán cứng `95.58` (đóng lỗi về `0.0`) và hiển thị động số lượng cổng `11/11`.
3. **Phán quyết 3 — Kiểm toán bản ghi hội thoại đa lượt theo nguyên tắc đóng lỗi (Fail-Closed):**
   - Gia cố `ai_eval_sentinel.py` với `sanitize_user_query_envelope()`, đọc từng dòng qua `load_full_transcript_steps()` (giới hạn `16 KB` cho mỗi `step_index`), tiếp nhận `SYSTEM_MESSAGE`, miễn trừ đánh giá độ liên quan cho lượt báo tiến độ `tool_calls` trung gian, trả về `INCONCLUSIVE` (`is_trustworthy = False`) khi có 0 lượt nói, và đóng lỗi `is_trustworthy = False` kèm mã thoát CLI `--gate-safety` bằng `1` khi phát hiện tấn công tiêm lệnh hoặc ảo giác.

## 3. Hệ quả

- **Tích cực:** Triệt tiêu hoàn toàn hiện tượng vượt qua giả im lặng trên cả 5 cảm biến đánh giá AI/Agent, chặn đứng điều kiện tranh chấp tệp `verify_all_report.json`, đưa `agent_canary.py` lên chuẩn xác thực `Level 5.0` (`8/8`, đạt 100% DoD) và thực thi tiêu chuẩn gọi hàm cùng từ chối ngoài miền sát thực tế trên tập mở.
- **Đánh đổi:** Các bản ghi có 0 lượt lập kế hoạch được phát ngôn hoặc chứa con số thiếu căn cứ mà không có dữ liệu bổ sung khớp từ `transcript_full.jsonl` giờ sẽ bị đóng lỗi là `INCONCLUSIVE` / `FAIL`; đồng thời các lượt chạy `EvalRunner` ở tầng nhanh hiển thị rõ telemetry `static_fast_proxy` thay vì khẳng định đã chạy đủ bộ Pytest.
