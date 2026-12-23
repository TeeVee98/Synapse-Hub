<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0087 — Guided QA chỉ đọc, ranh giới tư vấn và quyền sở hữu bằng chứng

## Bối cảnh

Người dùng mới hoặc không thường xuyên dùng CLI thường mô tả nhu cầu kiểm thử bằng ngôn ngữ tự nhiên (tiếng Việt có dấu, không dấu hoặc tiếng Anh) mà chưa nhớ tên lệnh của Synapse Hub. Các thành phần hiện có—danh sách vai trò trong `onboarding_wizard.py`, bộ chuẩn hóa ý định `bilingual_intent_normalizer.py`, tra cứu danh mục `cli_discovery.py`, kiểm chứng `qa_platform.review` và `qa_history.list_runs`—đã xử lý tốt từng phần riêng lẻ. Tạo thêm dịch vụ điều phối thứ hai, cơ sở dữ liệu `team.md`, bộ lập lịch hoặc bộ phân loại ý định mới sẽ làm phân mảnh quyền sở hữu bằng chứng và lặp lại kiểm tra phân quyền.

## Quyết định

1. **Một tuyến `qa guide` chỉ đọc duy nhất.** Cung cấp Guided QA như một lệnh tư vấn con thuộc `synapse-hub qa guide` với phong bì dữ liệu gắn nhãn `guide_v1`. Giữ nguyên `admin onboard` cho thiết lập vai trò, `help --start` cho hướng dẫn tĩnh và toàn bộ đường chạy/duyệt `qa` hiện có.
2. **Tách biệt tư vấn với thực thi và năng lực với quyền hạn.** `qa guide` mặc định chỉ đọc, chạy ngoại tuyến, tất định, dùng 0 LLM token, không mở tiến trình con, không gọi mạng, không chờ stdin và không ghi tệp dưới `.synapse/`. Công cụ đã cài hoặc câu mô tả mục tiêu không bao giờ tự cấp quyền chạy test hay ghi dữ liệu; hành động thực tế luôn chuyển về workflow hiện có đã được cấp quyền (`qa plan`, `qa run`, `qa review`, `/manual`).
3. **Bảo vệ riêng tư và giới hạn đầu vào.** Cho phép tối đa 5 mục tiêu, 512 ký tự mỗi mục tiêu và ước tính effort tùy chọn là số nguyên dương (`1..10000`, từ chối kiểu boolean). Hỏi tối đa 5 câu còn thiếu trong một lượt kèm gợi ý trả lời và không hỏi lại thông tin đã biết. Không bao giờ chèn nguyên văn nội dung mục tiêu vào lệnh gợi ý, câu hỏi, tệp lưu trữ, telemetry hoặc thông báo lỗi.
4. **Quyền sở hữu bằng chứng.** Tóm tắt lần chạy (`qa_brief.summarize_run`) chỉ xác minh mã chạy tường minh thông qua `qa_platform.review` và giữ nguyên phán quyết `passed`/`failed`/`blocked`. Tổng kết 7 ngày (`qa_brief.compare_weeks`) đối chiếu `qa_history.list_runs` với tệp báo cáo nội bộ, phân cửa sổ UTC theo `started_ns` đã xác minh, giới hạn tối đa 200 lần chạy và chỉ mô tả số liệu khi mỗi tuần có dưới 5 lần chạy tương thích hoặc dữ liệu không đầy đủ/bị cắt bớt.
5. **Hướng dẫn trên host và hoàn tác.** Bổ sung đoạn gợi ý ngắn đồng bộ sau Mục 5 trong `templates/ai_bridges/AGENTS.md` và `templates/ai_bridges/CLAUDE.md` (nguồn cho `rules/AGENTS.md` của Antigravity), giữ nguyên tiền tố bất biến Mục `0`–`1.1` và mọi lệnh gạch chéo hiện có. Khi CLI cũ chưa có `qa guide`, quay về `help --start`, `qa review` hoặc checklist ghi rõ `unverified`. Để hoàn tác, gỡ bỏ các tệp guide, mục catalog và gợi ý cầu nối cùng lúc, giữ nguyên báo cáo QA gốc và lệnh cũ.

## Hệ quả

Người dùng có thể đi từ mô tả tự nhiên tới tóm tắt 5 dòng từ bằng chứng xác thực và so sánh 2 tuần mà không cần nhớ cú pháp hay tạo cơ sở dữ liệu thứ hai. Các quy trình chỉ có chat hoặc chỉ có tệp được gắn nhãn `unverified` trung thực. Các lần chạy lỗi ban đầu luôn bất biến.
