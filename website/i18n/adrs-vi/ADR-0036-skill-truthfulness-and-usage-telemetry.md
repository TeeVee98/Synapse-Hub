<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0036: Hợp đồng trung thực đầu ra của skill/công cụ và phép đo mức sử dụng

- **Trạng thái:** Đã phê duyệt (đạt chứng nhận DoD)
- **Ngày:** 2026-11-29
- **Kế hoạch nguồn:** `.synapse/plans/skill-audit-wave1-truthfulness.md`
- **Người quyết định:** Đội ngũ kỹ sư và lõi Agent tự chủ Synapse Hub

---

## Bối cảnh

Một đợt kiểm toán thực nghiệm trên 57 skill chuyên miền, các công cụ runtime đi kèm và plugin tùy chỉnh mẫu của Synapse Hub (`docs/reports/skill-audit-2026-11-29.vi.md`) đã phát hiện sáu lỗ hổng nghiêm trọng về tính trung thực đầu ra và an toàn thực thi vi phạm Nguyên tắc bất biến 2 (Neo sự thật — Chặn pass ảo):

1. **Diệt tiến trình phạm vi toàn máy chủ (`katalon-cli-runner`):** Các đoạn lệnh dọn dẹp sử dụng `pkill -f chromedriver` / `pkill -f katalon` không giới hạn phạm vi và lệnh dừng `Get-Process` không lọc trên Windows có thể vô tình tắt luôn các job CI khác đang chạy song song trên cùng runner, đồng thời ba tài liệu tham khảo đính kèm bị bỏ sót liên kết.
2. **Chứng nhận giả từ chế độ mô phỏng (`browsergym_eval.py` / `web-agent-gym-benchmarking`):** Các lần chạy mô phỏng ngoại tuyến vẫn xuất `certification: "APPROVED"` và `database_assertion_pass_rate: 1.0` mà không hề khởi chạy trình duyệt hay truy vấn cơ sở dữ liệu.
3. **Đánh đồng sàng lọc heuristic với đột biến thật (`mipro_assertion_tuner.py` / `mipro-prompt-compiler` / `assertion_optimizer.py`):** Bước sàng lọc heuristic ngoại tuyến lại xuất ra trường `optimized_mutation_score`, `evaluate_with_mutator` mặc định trả về `0.85` khi `total_mutants == 0`, `evaluate` phê duyệt các tạo tác mới chỉ qua sàng lọc, và `assertion_optimizer.py::run_tune_cmd` đọc các khóa cũ (`best_score`, `best_instruction`).
4. **Pass ảo INP do mặc định bằng 0 (`web-vitals-and-performance-profiler`):** Mẫu Pattern B gán mặc định thời lượng tương tác chưa đo được về `0` (`|| 0`) trước khi kiểm tra `< 200ms`, khiến các lần chạy có 0 mẫu tương tác vẫn âm thầm đạt.
5. **Mặc định bằng 0 cho phân vị k6 bị thiếu (`k6_analyzer.py` / `backend-load-and-stress-patterns`):** Các phân vị không có trong báo cáo (đặc biệt là `p(99)`, vốn bị k6 bỏ qua theo mặc định) bị ép về `0.0 ms` nên âm thầm vượt qua ngưỡng SLA.
6. **Thổi phồng kết quả kiểm tra cú pháp và âm thầm rơi về mock (`swe_qa_aci.py` / `qa-aci-interface` & `sample-custom-plugin`):** Thuật toán cân bằng ngoặc vẫn trả về `"SYNTAX_VALID"` cho mã JavaScript sai cú pháp (`const = 1;`) và file TypeScript; trong khi plugin mẫu kiểm tra security headers trỏ tới đường dẫn fixture bị gãy và âm thầm dùng mock header hợp lệ khi thiếu cờ `--headers`.

---

## Quyết định

Áp dụng hợp đồng **Neo sự thật đóng lỗi nghiêm ngặt (Fail-Closed Truth Anchor)** trên toàn bộ skill, công cụ CLI và cổng kiểm thử hồi quy của Hub (các đợt Waves 1–4):

1. **Cô lập tiến trình theo phạm vi phiên chạy (`katalon-cli-runner`):** Mọi tài liệu và harness dọn tiến trình BẮT BUỘC giới hạn việc dừng tiến trình trong nhóm tiến trình POSIX do phiên chạy sở hữu (`setsid` + `kill -- -$PGID`) hoặc cây PID con trên Windows (`taskkill /PID ... /T /F`), đồng thời gắn đầy đủ liên kết tới các tài liệu tham khảo đính kèm.
2. **Tách bạch chế độ thực thi và chứng nhận (`BrowserGymVerdictDTO`):** Các lần chạy thử mô phỏng phải xuất `execution_mode="simulated"`, `certification="SIMULATED_ONLY"`, `observed_dom_checks=0`, `observed_db_checks=0` và `database_assertion_pass_rate=None` — tuyệt đối không bao giờ là `APPROVED`. Chứng nhận thực tế đòi hỏi `--live-browser --base-url` (và xác minh SQLite `--db-path`), đóng lỗi nghiêm ngặt với `unavailable` hoặc `REJECTED` bất cứ khi nào kiểm tra runtime, DOM hoặc DB thất bại.
3. **Tách bạch sàng lọc heuristic với đột biến đo thực tế (`MiproCompileReceiptDTO`):** Hàm `compile_module` ngoại tuyến phải trả về `measurement_kind="heuristic_screening"`, `heuristic_screening_score`, `mutation_score=None`, `mutation_status="UNMEASURED"` và `certification="SCREENED_ONLY"`. Cả `evaluate` và `evaluate_with_mutator` đều phải đóng lỗi nghiêm ngặt khi `applicable_mutants == 0` (không có điểm mặc định gán cứng) và chỉ cấp `APPROVED` cho các lần chạy đột biến trực tiếp mang trạng thái `MEASURED`.
4. **Lớp bảo vệ mẫu dương và chỉ số hiện diện (`WebVitals`, `K6LatencyMetricsDTO`):** Kiểm tra INP trong phòng lab phải khởi tạo `maxDuration` là `null` và đóng lỗi với `UNMEASURED_INP` khi `observedCount === 0`. `k6_analyzer.py` giữ nguyên `None` đối với phân vị vắng mặt, ghi nhận `missing_metrics`, hiển thị `N/A (missing)`, và đánh trượt kiểm định SLA mỗi khi ngưỡng cấu hình nhắm vào một chỉ số bị thiếu.
5. **Kiểm tra cú pháp phân tầng (`AciSyntaxVerdictDTO`):** `SweQaAci` phân biệt rạch ròi `ast_parser` (`.py`), `json_parser` (`.json`), `node_check` (`.js`/`.mjs`/`.cjs` qua `node --check` trên file tạm duy nhất với timeout 5 giây), và `bracket_balance_only` (`.ts`/`.tsx`/`.groovy`/`.java` hoặc môi trường thiếu Node), tuyệt đối không trả về `SYNTAX_VALID` chỉ từ phép cân bằng ngoặc.
6. **Đầu vào plugin đóng lỗi nghiêm ngặt (`PluginHeaderAuditDTO`) & chuẩn đo mức sử dụng:** Plugin mẫu BẮT BUỘC thoát với mã khác 0 (`2`, `status="INPUT_ERROR"`) khi thiếu hoặc không đọc được `--headers`, từ chối các giá trị header rỗng với mã `EMPTY_VALUE`, và giữ cam kết trong skill khớp tuyệt đối với hành vi đã triển khai. Các cặp kiểm thử hồi quy trung thực xuyên công cụ được khóa chặt trong `tests/test_skill_contract_truthfulness.py` và mã băm skill chuẩn được đồng bộ trong `skills-lock.json`.

---

## Hệ quả

- **Tích cực:** Triệt tiêu hoàn toàn các trạng thái xanh ảo âm thầm trên các luồng benchmark, đột biến, hiệu năng, cú pháp và plugin; bảo vệ các CI runner dùng chung khỏi bị tắt nhầm tiến trình toàn máy; thiết lập bộ kiểm thử hồi quy hợp đồng tất định phủ đủ các cặp mô phỏng vs thực tế, heuristic vs đo thật, và fixture thiếu vs hợp lệ.
- **Đánh đổi:** Các script hạ nguồn hoặc job CI vốn phụ thuộc vào giá trị mặc định xanh ảo cũ (như báo cáo k6 thiếu `p(99)`, module MIPRO mới qua sàng lọc truyền vào `evaluate`, hay chạy plugin thiếu cờ `--headers`) giờ đây sẽ báo lỗi đóng chặt và bắt buộc phải cung cấp dữ liệu đo thực tế rõ ràng (`summaryTrendStats`, biên lai đột biến trực tiếp hoặc đường dẫn fixture hợp lệ).
