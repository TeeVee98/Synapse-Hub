<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0073 | Phân biệt lỗi cấp máy macOS và độ trễ kiểm thử

Áp dụng cho máy tiêu chuẩn. Nhóm CI phụ trách điều tra và hoàn tác. Chủ kho mã duyệt chi phí.

## Căn cứ và quyết định

Hai lượt 50086259519 và 50075587428 cần ba lần thử để có máy ARM. Lượt tạo bản dựng 50075591563 cần hai lần. Cả năm job thiếu máy đều kết thúc sau 901 giây và chưa chạy bước nào. Kéo dài thời gian thực thi không giúp cấp máy. Trên Intel, job 154420471613 mất 143,57 ms để chuẩn hóa dữ liệu trong khi giới hạn là 100 ms. Lần tiếp theo, khâu thiết lập vượt 30 giây. Lần thứ ba đạt sau 303,69 giây. Mẫu này chưa đủ để ước lượng tỷ lệ lỗi hoặc khẳng định các tiến trình tranh chấp CPU.

Chạy tuần tự hai nhóm nhạy với độ trễ ở phần 1. Loại cả sáu tệp tuần tự khỏi hai phần song song. Đối chiếu từng mã kiểm thử và số lần xuất hiện. Giữ nguyên giới hạn thời gian. Dùng báo cáo JUnit lưu bảy ngày để so sánh cấu hình tự động và hai tiến trình trên các máy Intel tương đương, cả khi có và chưa có bộ nhớ đệm. Chỉ chuyển sang hai tiến trình nếu nhanh hơn, không tăng lỗi và vẫn trong 30 phút. Luôn kiểm tra ARM trên máy ARM và xác minh kiến trúc tệp thực thi.

## Điều tra

Lấy RUN_ID, N và JOB_ID của lần lỗi. Đối chiếu head_sha với mã commit cần kiểm tra. Đọc đủ các trang dữ liệu.

```sh
repo=repos/TeeVee98/Synapse-Hub
gh api "$repo/actions/runs/$RUN_ID" --jq '{head_sha,run_attempt,conclusion}'
gh api --paginate "$repo/actions/runs/$RUN_ID/attempts/$N/jobs" --jq '.jobs[] | {id,name,runner_name,started_at,steps,conclusion}'
gh api --paginate "$repo/check-runs/$JOB_ID/annotations" --jq '.[].message'
```

Chỉ kết luận thiếu máy khi job bị huỷ, tên máy trống, chưa chạy bước nào và GitHub xác nhận không cấp được máy. Tách riêng trường hợp người dùng huỷ hoặc lượt mới thay thế lượt cũ. Tra nhật ký với process_timeout, assertion và timed_out. Xếp trường hợp thiếu bằng chứng vào unknown. Không tự chạy lại các trường hợp này. Nếu chỉ thiếu máy cho commit hiện tại trên main và chế độ tự động đang tắt, kiểm tra xem đã có lần thử mới chưa rồi dùng GitHub Actions chạy lại riêng job đó cùng các job phụ thuộc.

## Triển khai và hoàn tác

Mặc định tắt cả hai biến. Xem kết quả chỉ đọc trước. MACOS_CAPACITY_RECOVERY=true cho phép thử lại một lần khi lỗi độc lập duy nhất là thiếu máy ARM ở lần kiểm tra đầu tiên của lượt đẩy lên main hiện tại. Bước tổng hợp DoD phụ thuộc có thể thất bại theo. Nếu vẫn thiếu máy, người phụ trách cần xem xét. Không tự chạy lại PR, phát hành hoặc tạo bản dựng.

Đo 20 lượt đẩy hợp lệ trước và sau thay đổi. Thống kê lần đầu theo từng nhóm, lượt bị loại, số lần thiếu máy, số lần thử lại theo SHA, số phút tính phí, trung vị và p95 thời gian tới bước đầu, cùng p95 thời gian chạy từng phần. Dùng thời điểm gốc và các bước để loại bản sao. Mục tiêu mỗi nhóm đạt ngay ít nhất 19/20 lượt, không tái diễn hai lỗi độ trễ, không sót bài hay báo đạt sai.

Nếu thiếu máy ARM hai lần trong mười lượt, kiểm tra quyền sử dụng và giá macos-latest-xlarge do GitHub cung cấp. Ngân sách tăng thêm bằng 0 cho tới khi chủ kho mã phê duyệt. MACOS_ARM_XLARGE=true chỉ đổi máy ARM khi kiểm tra lượt đẩy lên main và tạo bản dựng từ thẻ phiên bản tin cậy. Giữ nguyên việc kiểm tra kiến trúc và chứng thực. Xóa biến hoặc đặt false để tắt. Dừng thử nghiệm khi vượt ngân sách, thiếu bằng chứng hoặc p95 thời gian chạy tăng trên 10%. Nếu cần, hoàn tác thay đổi tách nhóm cùng các kiểm thử liên quan rồi đối chiếu lại danh sách bài.
