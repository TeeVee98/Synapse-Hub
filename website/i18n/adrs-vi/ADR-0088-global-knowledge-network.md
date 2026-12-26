<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0088: Mạng lưới Tri thức Toàn cầu (Kiến trúc GitHub-First)

- **Trạng thái:** Đã chấp nhận cho triển khai cục bộ (v9.1.0; các repository trực tiếp và việc tham gia vẫn ở trạng thái `HOLD`)
- **Ngày:** 2026-12-23
- **Người quyết định:** Nhóm duy trì Synapse Hub (`Thế Vị (@TeeVee98)`)
- **Liên quan:** [ADR-0084](ADR-0084-case-evidence-and-release-decisions.md), [ADR-0085](ADR-0085-recursive-harness-evolution-boundaries.md), [ADR-0086](ADR-0086-harness-governance-and-federation.md)

## Bối cảnh

Sau khi `v9.0.0` cung cấp cơ chế thăng hạng có quản trị (governed promotion) và liên kết ẩn danh ngoại tuyến (`M76`), các nhóm cần một phương thức có kiểm soát để trao đổi các mẫu bài học QA tối thiểu đã được xác minh mà không cần vận hành một dịch vụ backend luôn bật hoặc làm lộ lịch sử dự án thô.

## Quyết định

1. **Ưu tiên GitHub (GitHub-first), không thêm backend luôn bật mới:** Chỉ phân phối `LocalProvider` (mặc định) và `GitHubProvider` trong runtime. Các repository tri thức chuyên dụng (tạm thời là `TeeVee98/Synapse-Knowledge` cho Community, các repository riêng tư tách biệt cho Organization) lưu trữ các PR chỉ chứa thẻ (card-only PRs), các kiểm tra Actions được ghim SHA, và các GitHub Releases được ký bằng Ed25519. Trì hoãn các nhà cung cấp tự lưu trữ (self-hosted providers) cho đến khi có lý do chính đáng từ yêu cầu cư trú dữ liệu hoặc giới hạn thông lượng duy trì.
2. **Mặc định riêng tư (Private by default):** Cài đặt, nâng cấp, thiếu thiết lập, cấu hình không hợp lệ, từ chối tham gia (opt-out), và các đường dẫn kế thừa luôn phân giải về `Private` sử dụng `LocalProvider` và không có bất kỳ yêu cầu GitHub nào. Quyền nhận và đóng góp là các quyền cấp độc lập.
3. **Schema đóng và sự đồng thuận tiết lộ rõ ràng:** Chỉ các tuple `LessonCard` chính tắc có giới hạn từ một danh mục được đánh phiên bản (`<= 4096` byte, không có trường bổ sung/lồng nhau, không có khóa JSON trùng lặp, không có đánh dấu được bảo vệ) mới có thể được xem trước hoặc gửi đi. Mọi đóng góp đều yêu cầu bản xem trước tiết lộ chính xác và một `ContributionGrant` tương tác, gắn với bản băm (digest-bound) được lưu trữ bên ngoài repository đang hoạt động.
4. **Gốc tin cậy độc lập và bằng chứng cục bộ:** Các manifest phát hành và danh sách thu hồi tích lũy được xác minh bằng các khóa công khai Ed25519 được ghim của Node `crypto` (`tools/network_signature.js`). Các gói tải về sẽ đi vào vùng cách ly (`unverified`) và yêu cầu xác minh Tier-1 cục bộ với thời hạn thuê (lease) 24 giờ cùng các kiểm tra thu hồi/hết hạn trực tiếp trước khi sử dụng.
5. **Không tạo repository hoặc kích hoạt ngầm định:** ADR này không cấp quyền tạo các repository từ xa, mở PR công khai, xuất bản bản phát hành, hay tự động đưa người dùng tham gia.

## Hệ quả

- **Tích cực:** Không phát sinh hạ tầng máy chủ mới hay bí mật (secrets) trên client cho các lượt đọc công khai; cô lập repository mạnh mẽ, phòng chống tấn công phát lại (replay defense), và theo dõi thu hồi.
- **Tiêu cực / Đánh đổi:** Các quan sát chưa được ánh xạ sẽ giữ nguyên ở cục bộ; việc thu hồi trên GitHub không thể xóa các bản fork, clone, hoặc các lượt tải xuống trong lịch sử đã tồn tại.
- **Hoàn tác (Rollback):** Chạy `qa network disable`, tạm dừng gửi PR/phát hành, xoay vòng các khóa ký bị xâm phạm qua kênh ngoài (out of band), xuất bản một chuỗi thu hồi có chữ ký cao hơn, và tiếp tục làm việc ngoại tuyến với `LocalProvider`.
