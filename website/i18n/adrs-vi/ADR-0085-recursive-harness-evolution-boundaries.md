<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0085 — Bề mặt khai thác có thể chỉnh sửa, quy tắc phòng sạch và ranh giới bất biến

## Ngữ cảnh

Bắt đầu từ v8.1.0, Synapse Hub chuẩn hóa một bề mặt khai thác (harness surface) có thể chỉnh sửa lấy cảm hứng từ các ý tưởng thích ứng khai thác đệ quy theo phòng sạch (clean-room), đồng thời duy trì giấy phép MIT nghiêm ngặt, cơ chế xác thực ưu tiên tính tất định (deterministic-first), và quản trị phát hành bất biến. Nếu không có hợp đồng ranh giới rõ ràng, các chỉnh sửa khai thác tự động hoặc có hỗ trợ có thể làm suy yếu các cổng chất lượng (quality gates), ghi đè nguồn gốc tác giả (author provenance), đưa vào các tập lệnh kỹ năng mồ côi (dangling skill scripts), làm phình to các prompt luôn bật (always-on prompts), hoặc làm rò rỉ thông tin xác thực và các hiện vật đánh giá vào ngữ cảnh của bên đề xuất (proposer contexts).

## Quyết định

1. **Ranh giới phòng sạch MIT.** Tất cả các mô-đun thuộc `tools/harness/` được sáng tác theo phương pháp phòng sạch dưới Giấy phép MIT, ghi công cho Thế Vị (@TeeVee98). Việc sao chép nguyên văn Apache-2.0, đưa mã nguồn vào `third_party/` (vendoring), và các cờ bỏ qua quyền (như `--dangerously-*`, `--no-sandbox`, hoặc `--disable-sandbox`) bị nghiêm cấm tuyệt đối.
2. **Các ngoại lệ cốt lõi bất biến.** Các chỉnh sửa khai thác tự động hoặc ứng viên sẽ bị từ chối kiên quyết nếu chúng sửa đổi:
   - `tools/core/author_integrity.py`
   - `tools/core/verify_all.py`
   - `tools/orchestration/qa_policy.py`
   - Tiền tố mỏ neo bộ nhớ đệm prompt của `AGENTS.md` (Từ Mục `0` đến `1.1`, kết thúc trước `## 2. RECOMMENDED`).
3. **`SurfaceSpec` có thể chỉnh sửa tường minh với ngữ nghĩa bị bỏ qua nghĩa là kế thừa.** Việc đọc một lớp phủ bề mặt (surface overlay) sẽ giữ nguyên vẹn các tệp cơ sở không bị sửa đổi. Mọi thao tác ghi hoặc xác thực đều từ chối việc duyệt đường dẫn (path traversal - `..`), đường dẫn tuyệt đối, tiền tố ổ đĩa Windows, ký tự NUL, và các chỉnh sửa nhắm vào các đường dẫn bất biến.
4. **Ngân sách luôn bật, tự động kích hoạt kỹ năng và đóng tập lệnh.** Các tệp prompt luôn bật phải nằm trong giới hạn `always_on_max` ký tự. Mọi tệp Markdown kỹ năng nằm dưới `skill_roots` phải khai báo phần đầu YAML (YAML frontmatter) chứa các trường `name` và `description` không được để trống, đồng thời xuất hiện nguyên văn dưới dạng tham chiếu kích hoạt trong văn bản luôn bật. Mọi đường dẫn tập lệnh được tham chiếu dưới `script_roots` hoặc `tools/` phải phân giải nằm bên trong cây ứng viên.
5. **Định danh phiên chạy, cơ chế làm sạch và mặc định chống rò rỉ.** Định danh nội dung sử dụng SHA-256 toàn bộ trên các byte của cây, đầu vào tác vụ, và mã băm chính sách với cơ chế khóa chéo hệ điều hành (`fcntl` trên POSIX, `msvcrt` trên Windows). Các tiến trình con tự động loại bỏ thông tin xác thực theo mặc định thông qua `env_scrubber`, và ngữ cảnh bên đề xuất sẽ thất bại đóng (fail closed) theo `leak_tripwire` đối với các tên tệp đáp án (answer-key), điểm đánh dấu kết quả của bộ chấm điểm (grader-verdict), các mẫu canary của ADR-0084, và các thuật ngữ đo lường bị cấm (`benchmark`, `evaluation`, `grader`, `rubric`, `score`).
6. **Cơ chế hoàn tác do con người kiểm soát (Human-gated rollback).** v8.1.0 cung cấp các lệnh `qa harness inspect` và `qa harness validate` hoàn toàn chỉ đọc với chi phí token LLM bằng không. Để hoàn tác, hãy để nguyên `tools/harness/` không sử dụng (hoặc đặt `SYNAPSE_HARNESS_EVOLVE=0` trong các bản phát hành sau) và giữ nguyên bộ khai thác tĩnh v8.0.0 không đổi.

## Hậu quả

Bất kỳ chỉnh sửa khai thác ứng viên nào vi phạm các cổng bất biến, giới hạn prompt, vệ sinh kích hoạt, tính đóng của tập lệnh, hoặc các bất biến chống rò rỉ đều sẽ thất bại đóng với các chẩn đoán có thể hành động trước khi thực thi. Các cổng phát hành v8.0.0 hiện tại và các tệp thời gian chạy cốt lõi vẫn không bị chạm đến.
