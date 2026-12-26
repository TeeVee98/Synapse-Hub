<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0087 — Bề mặt tư vấn Guided QA, quyền sở hữu bằng chứng và ranh giới phân quyền

## Bối cảnh

Người dùng mới và người dùng không thường xuyên thường mô tả nhu cầu kiểm thử bằng ngôn ngữ tự nhiên (tiếng Việt có dấu hoặc không dấu, hoặc tiếng Anh) mà không biết tên các lệnh con của Synapse Hub. Các thành phần hiện có—ID vai trò của `onboarding_wizard.py`, chuẩn hóa token của `bilingual_intent_normalizer.py`, tra cứu danh mục của `cli_discovery.py`, xác minh của `qa_platform.review`, và `qa_history.list_runs`—đã bao phủ từng cơ chế riêng lẻ. Việc tạo một dịch vụ điều phối riêng, cơ sở dữ liệu `team.md`, bộ lập lịch tác vụ, hoặc bộ phân loại ý định sẽ làm phân mảnh quyền sở hữu bằng chứng và trùng lặp các bước kiểm tra phân quyền.

## Quyết định

1. **Một route `qa guide` chỉ đọc duy nhất.** Cung cấp Guided QA thuần túy như một lệnh con tư vấn dưới `synapse-hub qa guide` trả về một envelope được gắn thẻ `guide_v1`. Giữ nguyên `admin onboard` cho việc thiết lập persona, `help --start` cho các bản xem trước tĩnh, và toàn bộ các luồng thực thi cũng như phê duyệt `qa` hiện có.
2. **Tư vấn so với thực thi và năng lực so với phân quyền.** `qa guide` hoàn toàn chỉ đọc, ngoại tuyến và tất định với không token LLM, không tiến trình con, không gọi mạng, không nhắc nhập stdin và không ghi vào `.synapse/`. Công cụ đã cài đặt hoặc cách diễn đạt mục tiêu của người dùng không bao giờ ngụ ý quyền chạy, quyền ghi hay quyền phát hành. Việc thực thi thực tế luôn ủy quyền cho các quy trình đã được cấp quyền hiện có (`qa plan`, `qa run`, `qa review`, `/manual`).
3. **Quyền riêng tư và đầu vào giới hạn.** Chấp nhận tối đa 5 mục tiêu, 512 ký tự cho mỗi mục tiêu, và các ước tính công sức tùy chọn là số nguyên dương (`1..10000`, từ chối giá trị boolean). Chỉ hỏi tối đa 5 câu hỏi còn thiếu trong một lượt kèm các ví dụ có thể chọn và không bao giờ lặp lại các thông tin đã biết. Văn bản mục tiêu thô không bao giờ được nội suy vào các gợi ý shell, câu hỏi được tạo, tệp lưu trữ, telemetry hoặc thông báo ngoại lệ.
4. **Quyền sở hữu bằng chứng.** Tóm tắt lần chạy (`qa_brief.summarize_run`) chỉ xác thực các run ID tường minh thông qua `qa_platform.review` và giữ nguyên vẹn các phán quyết `passed`/`failed`/`blocked` gốc. So sánh theo tuần (`qa_brief.compare_weeks`) đối chiếu `qa_history.list_runs` với các tệp báo cáo cục bộ, xếp các lần chạy nghiêm ngặt theo `started_ns` đã xác minh trong các cửa sổ 7 ngày UTC liền kề, giới hạn quét ở mức 200 lần chạy, và chỉ trả về các số đếm mô tả khi số lượng hỗ trợ dưới 5 lần chạy mỗi cửa sổ hoặc khi bằng chứng không đầy đủ hay bị cắt bớt.
5. **Khám phá phía client và hoàn tác.** Thêm các gợi ý ngắn tương ứng ngay sau Mục 5 trong `templates/ai_bridges/AGENTS.md` và `templates/ai_bridges/CLAUDE.md` (nguồn cấp cho `rules/AGENTS.md` của Antigravity), bảo toàn các tiền tố bất biến ở Mục `0`–`1.1` và toàn bộ các lệnh gạch chéo tường minh. Các CLI cũ hơn sẽ dự phòng về `help --start`, `qa review`, hoặc một danh sách kiểm tra được đánh dấu tường minh là `unverified`. Để hoàn tác, hãy khôi phục cùng lúc các module hướng dẫn, mục danh mục và gợi ý cầu nối trong khi giữ nguyên các báo cáo QA gốc và các lệnh cũ.

## Hệ quả

Người dùng có thể đi từ các mục tiêu bằng ngôn ngữ tự nhiên đến các tóm tắt lần chạy đã xác minh và so sánh theo tuần mà không cần ghi nhớ các cờ CLI hay tạo ra một cơ sở dữ liệu hoặc bộ lập lịch thứ hai. Các quy trình chỉ dùng chat và chỉ dùng tệp chưa được xác minh vẫn được gắn nhãn trung thực. Các lỗi kiểm thử gốc vẫn bất biến.
