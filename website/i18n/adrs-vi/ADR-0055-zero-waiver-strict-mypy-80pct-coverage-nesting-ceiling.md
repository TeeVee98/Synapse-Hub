<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0055: Mypy nghiêm ngặt không ngoại lệ, bánh cóc độ phủ 80% toàn cục và trần độ sâu lồng luồng điều khiển thực tế

- **Trạng thái:** Đã phê duyệt (đạt chứng nhận DoD)
- **Ngày:** 2026-12-12
- **Kế thừa / Xây dựng trên:** `ADR-0053` (gia cố khả năng bảo trì Hub), `ADR-0054` (kiến trúc không chu trình, strict mypy toàn cục và chuỗi cung ứng khép kín)
- **Tác giả:** Thế Vị (@TeeVee98)

---

## Bối cảnh

Sau khi `ADR-0054` đạt được đồ thị phụ thuộc DAG không chu trình (`359/359` module), `requirements.lock` băm 100% đa nền tảng kèm `Dockerfile` cố định phiên bản, mô-đun hóa `bin/native-linter.js` (`340` LOC + 4 file `bin/lib/*.js`), và bật `[tool.mypy] strict = true` toàn cục, vẫn còn ba khoảng trống bảo trì cản trở mức điểm **10.0 / 10** thực thụ:

1. **Đuôi miễn trừ Mypy cũ (`156` module):** `pyproject.toml` vẫn tồn tại một khối `[[tool.mypy.overrides]]` che bớt các mã lỗi strict trên 156 module `tools.*` cũ (`660` lỗi strict bị ẩn).
2. **Quản trị độ sâu lồng luồng điều khiển:** Một số bộ quét bảo mật và bất biến trọng yếu (`tools/lint/invariant_checker.py::check_rule_3_dynamic_waits` và `tools/core/gates/gate_06_credentials.py::gate_6_credential_security`) vẫn giữ các vòng lặp quét lồng sâu dư thừa, đồng thời chưa có trần kiểm tra AST tự động trong bộ test để chặn các hàm mới phát sinh độ sâu lồng cực đoan (`>= 10`).
3. **Sàn độ phủ câu lệnh toàn cục (`75.60%` so với `80%`):** Một số trình điều phối CLI, công cụ phụ trợ trong contrib/perf/api/runtime và máy chủ MCP vẫn ở dải độ phủ `0%–65%`, kéo độ phủ câu lệnh toàn cục của `tools/` xuống dưới ngưỡng doanh nghiệp `80%`.

## Quyết định

Chúng tôi thực hiện đóng kín đơn điệu, không thỏa hiệp cả ba khoảng trống trên và khóa vĩnh viễn từng bất biến vào `tests/test_maintainability_governance.py`:

1. **Mypy nghiêm ngặt toàn cục không miễn trừ (`359/359` module = 100.0%):**
   - Triệt tiêu toàn bộ `660` lỗi strict mypy trên cả 156 module miễn trừ cũ (tái xuất tường minh kiểu `as X` theo PEP-484 ở các module facade, chú thích kiểu đầy đủ cho container, thu hẹp kiểu dữ liệu, loại bỏ xung đột `no-redef` do import kép trong khi vẫn giữ bootstrap `sys.path` bằng `_REPO_ROOT` cho script CLI chạy độc lập).
   - Khắc phục một lỗi production tiềm ẩn thực sự do strict mypy phát hiện trong `tools/heal/auto_heal_reflexion.py` (sửa đối số từ khóa `cache_resolver.record_failed_fix` từ `patch=`/`reason=` thành `attempted_patch=`/`failure_reason=`).
   - Xóa bỏ toàn bộ khối miễn trừ `tools.*` `[[tool.mypy.overrides]]` khỏi `pyproject.toml` và thêm bài kiểm thử quản trị khẳng định không còn miễn trừ mypy nào cho `tools.*` và không còn mục `disable_error_code` nào.
2. **Trần độ sâu lồng luồng điều khiển tổ hợp toàn cục (`<= 9` trên mọi hàm và phương thức của cả 359 module):**
   - Tách hàm `_scan_file_for_static_sleeps(...)` trong `tools/lint/invariant_checker.py` và `_scan_file_for_credentials(...)` trong `tools/core/gates/gate_06_credentials.py` (khử trùng lặp giữa vòng quét nhanh và vòng quét đầy đủ).
   - Khóa cứng bánh cóc kiểm tra độ lồng tổ hợp toàn AST (`If`, `For`, `AsyncFor`, `While`, `With`, `AsyncWith`, `Try`, `Match`, loại trừ chuỗi `elif` phẳng) trong `tests/test_maintainability_governance.py`, bắt buộc `0` hàm/phương thức có độ sâu `>= 10` trên toàn bộ `tools/**/*.py`.
3. **Bánh cóc độ phủ toàn cục 80% (`75.60% -> >= 80.2%`, `fail_under = 80`):**
   - Bổ sung 9 bộ kiểm thử đơn vị và CLI tập trung, chạy nhanh và tất định (`tests/test_wave1_coverage_uplift.py` đến `tests/test_wave9_final_80pct_uplift.py`) bao phủ các CLI lõi, máy chủ MCP, sổ cái bảo mật, bộ chuyển dịch mã, trình phân tích hiệu năng và các module tiện ích ở dải 0%–65%, hoàn toàn không có pass ảo, không sleep cứng và không phụ thuộc mạng.
   - Siết `[tool.coverage.report] fail_under` trong `pyproject.toml` từ `75` lên `80` (`65 -> 70 -> 75 -> 80`) và ép buộc `fail_under >= 80` trong `tests/test_maintainability_governance.py`.

## Hệ quả

- **Tích cực:**
  - `mypy tools` kiểm chứng **100% (`359/359`)** module Python production ở chế độ thuần `strict = true` với **0 ngoại lệ** và **0 lỗi**.
  - Độ sâu lồng luồng điều khiển tổ hợp trên toàn bộ AST bị chặn cơ học ở mức `<= 9` (`0` hàm/phương thức `>= 10`) trên mọi file thuộc `tools/`.
  - Độ phủ câu lệnh toàn cục của `tools/` vượt mốc `80.00%` và được khóa bánh cóc vĩnh viễn ở `fail_under = 80`.
  - Mọi trụ cột khả năng bảo trì (kiến trúc DAG, kiểm tra kiểu, độ phủ, độ phức tạp, an toàn chuỗi cung ứng, lint, đồng bộ tài liệu và kiểm toán đối kháng) nay đều được ép kiểm cơ học trên CI mà không có bất kỳ ngoại lệ miễn trừ nào.
- **Đánh đổi:**
  - Mọi module `tools/**/*.py` tạo mới phải đạt strict mypy, giữ độ sâu lồng luồng điều khiển tổ hợp `<= 9`, duy trì `0` vòng lặp import và giữ độ phủ toàn cục `>= 80.00%` ngay từ ngày đầu tiên.
