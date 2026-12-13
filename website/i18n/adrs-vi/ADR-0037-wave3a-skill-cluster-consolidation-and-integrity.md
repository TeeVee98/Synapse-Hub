<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0037: Hợp nhất cụm skill Đợt 3A, duy trì bí danh tương thích và toàn vẹn hợp đồng

- **Trạng thái:** Đã phê duyệt (đạt chuẩn DoD)
- **Ngày:** 2026-11-29
- **Kế hoạch nguồn:** `.synapse/plans/skill-audit-wave3a-consolidation-and-fixes.md`
- **Người quyết định:** Synapse Hub Autonomous Agent Core & đội ngũ kỹ thuật

---

## Bối cảnh

Tiếp nối Đợt 1 (`ADR-0036`), đợt kiểm toán skill toàn kho mã (`docs/reports/skill-audit-2026-11-29.vi.md`) đã xác định hai rủi ro bảo trì mang tính hệ thống trên 57 skill miền và 7 skill quy trình của Synapse Hub:

1. **Trôi quy tắc giữa các cụm skill chồng lấn:** Ba cụm skill lặp lại quy tắc chuẩn tắc trên nhiều tệp (`surgical-coding-principles` với `lean-code-ladder` kèm đường dẫn chuẩn bị hỏng ở dòng 13; `antigravity-test-sentinel` với `verification-before-completion` kèm con số cổng `10/10` gán cứng; và `lean-impact-scoreboard` với `commands/synapse-gain.toml` kèm bảng trùng lặp và số liệu giả lập theo từng kho mã). Việc xóa ngay các ID cũ sẽ làm gãy `skills_index.json`, `skills_manifest.json`, `skills-lock.json` cùng các bộ kiểm thử hạ nguồn.
2. **Các lỗi xác minh và hợp đồng cụ thể trên 13 skill và quy trình:**
   - Tiêu chí chấp nhận yếu (`count() > 0` trong `playwright-live-interaction`, bỏ sót ngoại lệ kích thước đích `< 24px` và kiểm tra vòng lặp bẫy tiêu điểm chưa đủ trong `wcag-audit-patterns`, tệp CSV chỉ có dòng tiêu đề vẫn vượt qua giả trong `file-and-report-validator`).
   - Phân loại chưa đầy đủ và xung đột ngưỡng chính sách (6/32 chuỗi `N=5` chưa được phân loại trong `flaky-test-sentinel-and-quarantine`, xung đột cầu chì 3 lần thử với quy định 2 lần của Hub trong `systematic-debugging` và `persistent-planning-files`, xung đột tỷ lệ sai khác hình ảnh `0.02` so với `0.1%` trong `visual-regression-sentinel`).
   - Ví dụ thực thi bị lỗi (kết nối cơ sở dữ liệu không đóng khi assertion thất bại trong `db-state-verifier-and-seeder`, biểu thức không phải JSON `"A".repeat(255)` nằm trong khối mã `json` ở `synthetic-test-data-generator`, image Katalon không ghim phiên bản `:latest` và thiếu assertion JUnit theo từng shard trong các mẫu GitLab/Jenkins/GitHub Actions, cùng cú pháp CLI `init --db-path` đặt sai vị trí trong `qa-memory-os` và `tools/core/test_memory_os.py`).
   - Lệch biên nhận giữa bên tạo và bên tiêu thụ trên `/ship`, `/review` và `/solo`, nơi trạng thái `0 Must fix` có thể lọt qua phán quyết `--strict` là `CHANGES_REQUESTED` hoặc tái sử dụng biên nhận của commit cũ.

---

## Quyết định

Chúng tôi áp dụng mô hình **Chủ sở hữu chuẩn kết hợp giữ lại bí danh tương thích ngược** (Nhánh B) cùng các chốt bảo vệ hồi quy toàn vẹn cơ học:

1. **Bảo toàn toàn bộ 57 ID skill và đầy đủ ghi công:** Hợp nhất các quy tắc chuẩn tắc về một chủ sở hữu duy nhất (`lean-code-ladder`, `verification-before-completion`, và `commands/synapse-gain.toml` + `sample_scoreboard.md`) trong khi giữ các ID cũ (`surgical-coding-principles`, `antigravity-test-sentinel`, `lean-impact-scoreboard`) dưới dạng tài liệu chuyển hướng/chuyển tiếp súc tích, bảo toàn thông báo bản quyền của Thế Vị (`@TeeVee98`) và các nguồn MIT thượng nguồn (`andrej-karpathy-skills`, `ponytail`, `superpowers`, `@poteto`).
2. **Cưỡng chế hợp đồng skill có thể kiểm chứng bằng máy (`tests/test_wave3_skill_integrity.py`):** Khóa chặt kiểm tra tự động cho toàn bộ 32 chuỗi flaky `N=5` cộng trạng thái `INSUFFICIENT_DATA` khi `N<5`, tính phân tích JSON RFC-8259 nghiêm ngặt (độ dài biên `0, 1, 255, 1024`), tương đương CLI `--db-path <tmp> init` và cô lập giữa các cơ sở dữ liệu, xác thực `expected_count` cho CSV chỉ có dòng tiêu đề, phân giải liên kết chuẩn với 0 phát hiện SkillSpector, và đồng nhất biên nhận bên tạo–bên tiêu thụ giữa `/ship`, `/review` và `/solo`.
3. **Đồng bộ mã băm lockfile chuẩn:** Tính lại toàn bộ 57/57 mã băm SHA-256 thư mục skill trong `skills-lock.json` bằng lệnh `tools/core/check_version_sync.py --update-hashes`.

---

## Hệ quả

- **Tích cực:** Xóa bỏ hiện tượng trôi quy tắc giữa nhiều tệp trong khi giữ tương thích ngược 100% với `skills_index.json`, `skills_manifest.json`, `skills-lock.json` và các thành phần gọi hiện có; thay thế cam kết rà soát bằng văn xuôi bằng các bài kiểm thử hồi quy tất định (`40 passed` trên các bộ Đợt 3A + schema + SkillSpector + Memory OS) và `/review` nghiêm ngặt (`APPROVED`, `0` phát hiện).
- **Đánh đổi:** Các thư mục skill bí danh cũ vẫn được giữ trong danh mục tối thiểu một chu kỳ phát hành trước khi cân nhắc ngừng hỗ trợ ID; cộng tác viên khi cập nhật quy tắc đã hợp nhất phải chỉnh sửa tại chủ sở hữu chuẩn thay vì tệp bí danh chuyển hướng.
