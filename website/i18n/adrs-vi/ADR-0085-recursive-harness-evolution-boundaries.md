<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0085 — Bề mặt harness có thể chỉnh sửa, quy tắc clean-room và ranh giới bất biến

## Bối cảnh

Từ phiên bản v8.1.0, Synapse Hub chính thức hóa bề mặt harness có thể chỉnh sửa dựa trên thiết kế clean-room, đồng thời giữ nguyên giấy phép MIT, cơ chế kiểm chứng tất định ưu tiên và quản trị phát hành bất biến. Nếu không có ranh giới tường minh, các thay đổi đề xuất có thể làm suy yếu cổng chất lượng, xóa thông tin tác giả, để sót tham chiếu script lỗi thời, làm phình hướng dẫn luôn bật hoặc làm rò rỉ thông tin xác thực và đáp án chấm điểm.

## Quyết định

1. **Ranh giới clean-room theo giấy phép MIT.** Toàn bộ mô-đun trong `tools/harness/` được viết mới theo giấy phép MIT ghi nhận tác giả Thế Vị (@TeeVee98). Nghiêm cấm sao chép nguyên văn Apache-2.0, chèn `third_party/` và mọi cờ bỏ qua quyền/sandbox (`--dangerously-*`, `--no-sandbox`, `--disable-sandbox`).
2. **Danh sách tệp cốt lõi bất biến.** Mọi thay đổi ứng viên đều bị từ chối tuyệt đối nếu chạm vào:
   - `tools/core/author_integrity.py`
   - `tools/core/verify_all.py`
   - `tools/orchestration/qa_policy.py`
   - Phần tiền tố neo bộ nhớ đệm của `AGENTS.md` (Mục `0` đến `1.1`, trước `## 2. RECOMMENDED`).
3. **`SurfaceSpec` tường minh với ngữ nghĩa kế thừa khi bỏ qua.** Đọc lớp phủ bề mặt luôn giữ nguyên các tệp nền không bị sửa. Mọi thao tác ghi hoặc kiểm định đều chặn duyệt thư mục (`..`), đường dẫn tuyệt đối, ký tự ổ đĩa Windows, byte NUL và đường dẫn bất biến.
4. **Giới hạn prompt luôn bật, kích hoạt skill và khép kín script.** Tệp luôn bật không vượt quá `always_on_max` ký tự. Mọi tệp skill Markdown trong `skill_roots` phải có YAML frontmatter với `name` và `description` khác rỗng và xuất hiện nguyên văn trong nội dung luôn bật. Mọi đường dẫn script được tham chiếu trong skill hoặc tệp luôn bật phải tồn tại trong cây ứng viên.
5. **Định danh lần chạy, lọc biến môi trường và chống rò rỉ mặc định.** Định danh nội dung dùng SHA-256 đầy đủ trên cây tệp, đầu vào tác vụ và `policy_hash` kèm khóa tệp đa nền tảng (`fcntl` trên POSIX, `msvcrt` trên Windows). Tiến trình con mặc định bị lọc biến môi trường nhạy cảm qua `env_scrubber`, còn ngữ cảnh đề xuất bị chặn bởi `leak_tripwire` đối với tên tệp đáp án, dấu vết chấm điểm, mẫu canary ADR-0084 và các từ đo lường bị cấm (`benchmark`, `evaluation`, `grader`, `rubric`, `score`).
6. **Hoàn tác dưới sự kiểm soát của con người.** v8.1.0 chỉ mở hai lệnh chỉ đọc `qa harness inspect` và `qa harness validate` với 0 LLM token. Để hoàn tác, ngừng sử dụng `tools/harness/` (hoặc đặt `SYNAPSE_HARNESS_EVOLVE=0` ở các bản sau) và giữ nguyên harness tĩnh v8.0.0.

## Hệ quả

Mọi đề xuất thay đổi harness vi phạm cổng bất biến, giới hạn prompt, quy tắc kích hoạt skill, tính khép kín script hoặc ranh giới chống rò rỉ đều thất bại đóng với thông báo cụ thể trước khi thực thi. Các cổng phát hành v8.0.0 và mã nguồn cốt lõi được giữ nguyên vẹn.
