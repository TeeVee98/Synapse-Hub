<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Ma trận 17 nguyên tắc bất biến (Universal Invariants)

> *"Những nguyên tắc chỉ nằm trên giấy sẽ không thể trụ vững trước tốc độ sinh code của AI Agent. Mỗi dòng trong bảng dưới đây đều gắn trực tiếp với một bộ kiểm tra tự động."*  
> — Lấy cảm hứng từ UNICEF ADT-Studio (`docs/INVARIANTS.md`), PostHog Quality Ratchets và kiến trúc Twenty CRM.

Tài liệu này là sổ đăng ký chính thức các nguyên tắc kiến trúc bất biến của Synapse Hub. Mọi nguyên tắc phổ quát khai báo trong `AGENTS.md` đều được ánh xạ cơ học tới một bộ cảm biến, linter, bộ kiểm thử tự động hoặc cổng kiểm định DoD.

---

## 1. Danh mục 17 nguyên tắc bất biến

| # | Nguyên tắc | Mô tả yêu cầu | Bộ kiểm tra (Sensor) | Cổng thực thi |
|---|-----------|---------------|----------------------|---------------|
| **1** | **100% UTF-8 không BOM** | Không tồn tại byte BOM (`0xEF, 0xBB, 0xBF`) trên toàn bộ file mã nguồn & tài liệu | `tools/core/gates/gate_01_utf8.py` | Gate 1 (`verify_all.py`), pre-commit |
| **2** | **Neo sự thật (Chặn pass ảo)** | Cấm nới lỏng assertion, bỏ qua bước kiểm tra, viết test 0 assert hoặc bắt rồi nuốt ngoại lệ (`except: pass`) | `tools/lint/infer_linter.py` | Gate 7 (`verify_all.py`), pre-commit |
| **3** | **Chỉ dùng chờ thông minh (Smart Waits)** | Cấm dùng sleep cứng (`Thread.sleep`, `time.sleep`, `waitForTimeout`) trong script test | `tools/lint/infer_linter.py` (AST sleep checker) | Gate 7 (`verify_all.py`), pre-commit |
| **4** | **Dữ liệu test động & lặp lại an toàn** | Luôn gắn timestamp/mã duy nhất (`BasePage.uniqueCode()`, `DataGenerator`) và dọn sạch sau test | `tests/unit/test_data_generator.py` | Bộ test Pytest |
| **5** | **Bảo mật thông tin đăng nhập nghiêm ngặt** | Tuyệt đối không commit mật khẩu dạng văn bản thuần, API key hay khóa bí mật lên repo | `tools/core/gates/gate_06_credentials.py` | Gate 6 (`verify_all.py`), pre-commit |
| **6** | **Cô lập lỗi ngoài phạm vi** | Gặp lỗi cũ nằm ngoài phạm vi task thì dừng lại báo cáo kèm bằng chứng, không tự ý sửa lấn hoặc lách cổng | `tools/core/fsm_enforcer.py` (Scope isolation) | Gate 4 (`verify_all.py`) |
| **7** | **Bắt buộc đọc Skill trước khi làm** | Khi gặp yêu cầu thuộc phạm vi skill, lượt đầu tiên phải đọc `skills_index.json` và `SKILL.md` tương ứng | `tools/core/skill_router.py`, `tools/lint/skill_collision_guard.py` | Skill router / Gate 9 (`verify_all.py`) |
| **8** | **Phân tách rõ ý định người dùng** | Phân biệt rạch ròi giữa Thực thi (Action), Chẩn đoán chỉ đọc (Diagnostic) và Hỏi đáp (Inquiry) trước khi sửa file | `tools/reasoning/self_discover_engine.py` | AI Prompt harness |
| **9** | **Hỏi trước khi làm thay đổi rủi ro** | Dừng lại xin xác nhận trước khi xóa dữ liệu/script test, đổi dependency hoặc sửa `BasePage` dùng chung | `tools/core/agent_runner.py` (Interactive guard) | Harness runtime |
| **10** | **Bảo toàn quyền tác giả & giấy phép MIT** | Không xóa hoặc sửa thông tin tác giả **Thế Vị (@TeeVee98)** và giấy phép MIT | `tools/core/author_integrity.py` | Pre-flight `author_integrity.py` (`verify_all.py`) |
| **11** | **Nguyên tắc chỉ tăng chất lượng (Ratchet)** | Sau mỗi lần sửa lỗi phải siết thêm rule hoặc test; cấm gỡ rule hay hạ tiêu chuẩn để ép xanh | `tools/lint/ratchet_sentinel.py` | CI Gate, `ratchet_sentinel.py` |
| **12** | **Bắt buộc tự kiểm chứng thực tế** | Trước khi báo hoàn thành phải chạy trực tiếp bộ kiểm tra/test và đưa ra log kết quả mới nhất | `tools/core/verify_all.py` | Toàn bộ 11 cổng DoD |
| **13** | **Cầu chì ngắt vòng lặp & Rollback gọn** | Thử sửa sai 2 lần liên tiếp trên cùng mục tiêu thì ngắt mạch, rollback đúng file đã chạm, không để code hỏng nửa chừng | `tools/core/circuit_breaker.py` | Hub runtime & test harness |
| **14** | **Chặn báo xong sớm & Đủ 4 nhóm kịch bản** | Không báo hoàn thành nếu chưa có bằng chứng chạy đủ 4 nhóm: Tích cực, Tiêu cực, Giá trị biên và Cờ CLI / Khả năng chịu lỗi | `tools/lint/infer_linter.py`, `test_reference_enhancements_e2e.py` | Nghiệm thu DoD |
| **15** | **Quy trình tự kiểm chứng `/solo`** | Tự chạy trọn chuỗi 4 bước: biên lai Red (test fail thật), Green (pass), Mutation score >= 80% và 11 cổng DoD | `tools/orchestration/solo_runner.py` | Nghiệm thu DoD, `solo_runner.py` |
| **16** | **Kỷ luật mã nguồn & bộ luật tiếng Anh** | Toàn bộ mã nguồn, test script, docstring và file luật giữ 100% tiếng Anh để ổn định KV cache (trừ tài liệu hướng dẫn người dùng và dữ liệu test i18n) | `tools/lint/invariant_checker.py` (Rule 16) | Gate 1 (`verify_all.py`), CI |
| **17** | **Tự phản biện đối kháng trước khi giao** | Tự đóng vai kiểm toán viên bảo mật chạy `--purple`, soi 4 hướng lỗi hiểm và đính kèm biên lai kiểm toán | `tools/orchestration/solo_runner.py --purple`, `senior_code_review.py` | Nghiệm thu DoD, `solo_runner.py` |

---

## 2. Chạy kiểm tra tự động các nguyên tắc bất biến

Bạn có thể chạy bộ kiểm định tự động trên toàn repo hoặc kiểm tra riêng từng nguyên tắc:

```bash
# Kiểm tra toàn bộ các nguyên tắc bất biến
python tools/lint/invariant_checker.py --json

# Kiểm tra riêng từng quy tắc cụ thể
python tools/lint/invariant_checker.py --rule 1 --json
python tools/lint/invariant_checker.py --rule 11 --json
python tools/lint/invariant_checker.py --rule 16 --json
```

---

## 3. Ba làn thực thi theo đặc tả (SDD Execution Lanes)

Lấy cảm hứng từ giao thức Spec-Driven Development của UNICEF ADT-Studio:

1. **Làn nhanh (`--lane fast`):** Dùng cho sửa lỗi vặt, sửa chính tả hoặc vá phiên bản nhỏ. Chạy các cổng kiểm định nhanh.
2. **Làn đặc tả (`--lane spec`, mặc định):** Dùng cho thay đổi kiến trúc, tính năng mới hoặc sửa công cụ lõi. Bắt buộc đi qua đủ 5 chặng chuyển trạng thái FSM có ký xác thực HMAC-SHA256.
3. **Làn thử nghiệm (`--lane experiment`):** Dùng cho bản mẫu (POC) hoặc nghiên cứu cô lập. Bị chặn nghiệm thu `ACCEPTANCE_DOD` và không thể đưa thẳng vào nhánh `main`.

### 3.1 Quy chuẩn lập kế hoạch theo đặc tả (`/plan`)

Mỗi khi bước vào chế độ lập kế hoạch (`/plan`), viết `implementation_plan.md` hoặc thiết kế thay đổi nhiều file, AI Agent phải bám sát 4 trụ cột lập kế hoạch (`AGENTS.md §5` và `standards/qa-process/plan-protocol.md`):

- Dựa trên dữ liệu đã đọc thực tế: Không lên kế hoạch sửa file mà chưa đọc nội dung thật.
- Mẫu kế hoạch bắt buộc: Danh sách file ảnh hưởng, luồng dữ liệu / chữ ký hàm, các mốc công việc nguyên tử (`<= 3` file/mốc) và ma trận kiểm chứng.
- Công thức giao việc: `Ngữ cảnh (@file) + Nguyên tắc bất biến + Trường hợp biên + Tiêu chí hoàn thành`.
- Thiết kế bài test trước: Xác định rõ lệnh kiểm chứng cụ thể ngay từ bước lập kế hoạch.
- Bộ kiểm tra định dạng kế hoạch: `python tools/lint/plan_schema_sentinel.py --file <plan.md> --json`.
