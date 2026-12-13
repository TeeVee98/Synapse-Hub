<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0020: Trích xuất và tích hợp các mẫu quy trình từ hệ sinh thái Lauren Tan (`@poteto`)

- **Trạng thái:** Đã phê duyệt
- **Ngày:** 2026-11-25
- **Kho mã nguồn tham chiếu:** `reference_repos/poteto/{brainmaxxing,noodle,how,verification-skill-example,cursor-plugins/pstack}`

## Bối cảnh

Lauren Tan (`@poteto`, nhóm lõi Grok Bot) đã công bố các quy trình kỹ thuật tác tử mã nguồn mở (`pstack`, `brainmaxxing`, `noodle`, `how`, `verification-skill-example`). Thay vì nhập nguyên khối các plugin bên ngoài vốn dễ xung đột với 57 skill sẵn có và 11 cổng kiểm định tất định (`verify_all.py`) của Synapse Hub, chúng tôi kiểm toán từng kho mã để chắt lọc các cơ chế thực sự mới.

## Quyết định

1. **Tiếp nhận (mở rộng skill hiện có và công cụ dùng thư viện chuẩn):**
   - `show-me-your-work` -> `tools/core/decision_log.py` + `persistent-planning-files` (tệp `decisions.tsv` chỉ ghi nối tiếp có thoát ký tự chống tiêm công thức và chế độ kiểm toán).
   - `create-verification-skill` / `verify-atlas` -> `templates/verification/FEATURE_MAP_TEMPLATE.md` + `playwright-webapp-testing` (kiểm tra tiền điều kiện `Doctor`, bản đồ tính năng theo góc nhìn người dùng `Feature Map`, và bước dọn dẹp `Cleanup` bảo toàn bằng chứng).
   - `benchmark-checklist` -> `web-vitals-and-performance-profiler` và `backend-load-and-stress-patterns` (cổng thẩm định thực nghiệm 7 câu hỏi).
   - `brainmaxxing` -> `tools/core/brain_indexer.py` + `qa-memory-os` (kho tri thức Markdown dùng `[[wikilinks]]` cùng định tuyến ưu tiên cấu trúc `/reflect` và tỉa gọn `/meditate`).
   - `poteto/how` -> `senior-code-review` (chế độ `Explain` 5 phần phục vụ onboarding và phán quyết 4 cấp của Lead: `Act on / Consider / Noted / Dismissed`).
   - `in-your-own-words` và Context-Dump của `arena` -> `surgical-coding-principles` (hợp đồng 3 dòng tiền thực thi) và `meta-prompt-crafter` (mẫu khởi động Context-Dump 4 phần cùng chế độ `sharpen` và `reframe`).
   - `pstack/blast-radius` -> `graphify-impact-analyzer` (Pha 5: Một sự thật an toàn + Thang chứng minh thực nghiệm 5 cấp vượt ra ngoài phạm vi AST grep).
   - `pstack/correct` -> `systematic-debugging` (Thang triệt tiêu lỗi lặp lại ở tầng cấu trúc 5 cấp: Kiến trúc -> Kiểu dữ liệu -> Lint hành động được -> Kiểm thử hành vi -> Tài liệu sau cùng).

2. **Bỏ qua (đã được thực thi sẵn trong Synapse Hub):**
   - Lệnh cấm `sleep` tĩnh của `poteto-mode`, quy tắc đọc skill trước khi hành động và xác minh trước khi kết thúc đã được cưỡng chế cơ học bởi các Bất biến 3, 7, 14 trong `AGENTS.md` và `tools/lint/infer_linter.py`.

## Hệ quả

- Không phát sinh xung đột ID skill nào trong `skills_index.json`.
- Hai tiện ích Python dùng thư viện chuẩn mới (`decision_log.py`, `brain_indexer.py`) được bao phủ đầy đủ bởi unit test và `micro_mutator.py` (điểm đột biến `>= 80%`).
- Các bước gia cố tiếp theo (từ v4.8.4 trở đi):
  - `decision_log.py` sử dụng `FileLock` cho thao tác ghi nối tiếp đồng thời, bắt buộc các ô cốt lõi (`ts`, `phase`, `decision`, `result`) không được rỗng, bổ sung kiểm toán `--strict` cho `why`/`evidence` và phân định ranh giới rõ ràng với `tools/core/decision_ledger.py` (`decisions.tsv` lưu nhật ký tạm theo từng lượt chạy, còn `docs/decisions.jsonl` là sổ cái kiến trúc toàn kho mã).
  - `brain_indexer.py` bỏ qua khối mã rào chắn (`` ``` `` / `~~~`), gắn cờ các `[[wikilinks]]` trùng tên tệp cơ sở gây nhập nhằng, dùng `FileLock` trên `index.md` và bổ sung mã thoát đóng lỗi `--strict`.
  - Cả hai công cụ đều được phơi bày qua các lệnh con CLI thống nhất (`agent-qa brain-index`, `agent-qa decision-log`) trong `tools/core/cli_specs.json` và `bin/agent-qa.js`.
