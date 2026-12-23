<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0088: Mạng lưới Tri thức Toàn cầu (Kiến trúc ưu tiên GitHub)

- **Trạng thái:** Đã chấp nhận cho triển khai cục bộ (v9.1.0; kho thật và việc tham gia vẫn giữ `HOLD`)
- **Ngày:** 2026-12-23
- **Người quyết định:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Liên quan:** [ADR-0084](../../../docs/adr/ADR-0084-case-evidence-and-release-decisions.md), [ADR-0085](../../../docs/adr/ADR-0085-recursive-harness-evolution-boundaries.md), [ADR-0086](../../../docs/adr/ADR-0086-harness-governance-and-federation.md)

## Bối cảnh

Sau khi `v9.0.0` hoàn thiện quản trị thăng cấp và liên thông ẩn danh ngoại tuyến (`M76`), các nhóm cần cơ chế chia sẻ mẫu bài học QA tối giản, đã kiểm chứng mà không phải vận hành dịch vụ máy chủ thường trực hay làm lộ lịch sử dự án thô.

## Quyết định

1. **Ưu tiên GitHub, không dựng backend thường trực mới:** Runtime chỉ gồm `LocalProvider` (mặc định) và `GitHubProvider`. Kho tri thức tách biệt (dự kiến `TeeVee98/Synapse-Knowledge` cho cộng đồng, kho riêng tư tách biệt cho từng tổ chức) quản lý PR chỉ chứa card, kiểm tra Actions ghim SHA và GitHub Releases ký Ed25519. Hoãn adapter tự lưu trữ cho đến khi thực sự cần.
2. **Mặc định Private:** Khi cài đặt, nâng cấp, thiếu/sai cấu hình, opt-out hoặc chạy luồng cũ đều quay về `Private` với `LocalProvider` và 0 yêu cầu GitHub. Quyền nhận (`receive`) và quyền đóng góp (`contribute`) tách biệt hoàn toàn.
3. **Lược đồ đóng và xác nhận công khai rõ ràng:** Chỉ thẻ `LessonCard` bị chặn từ danh mục có phiên bản (`<= 4096` byte, cấm trường thừa/lồng, cấm khóa JSON trùng, cấm dấu hiệu bảo vệ) mới được xem trước hoặc gửi. Mỗi đóng góp cần bản xem trước chính xác và `ContributionGrant` gắn digest lưu ngoài repo.
4. **Gốc tin cậy độc lập và chứng minh cục bộ:** Manifest và danh sách thu hồi tích lũy được xác minh bằng khóa công khai Ed25519 ghim sẵn qua Node `crypto` (`tools/network_signature.js`). Gói tải về nằm ở cách ly (`unverified`) và phải xác minh lại cục bộ kèm thời hạn lease 24 giờ trước khi dùng.
5. **Không tự tạo kho hoặc bật ngầm:** ADR này không cấp quyền tạo kho thật, mở PR công khai, phát hành hoặc tự động bật cho người dùng.

## Hệ quả

- **Tích cực:** Không cần máy chủ mới hay thông tin xác thực ghi khi đọc công khai; cô lập kho chặt chẽ, chống phát lại và theo dõi thu hồi rõ ràng.
- **Đánh đổi:** Quan sát chưa ánh xạ sẽ ở lại cục bộ; thu hồi trên GitHub không thể xóa các bản fork, clone hay tệp đã tải trước đó.
- **Hoàn tác:** Chạy `qa network disable`, tạm dừng PR/phát hành, xoay khóa ngoài băng, phát hành chuỗi thu hồi có thứ tự cao hơn và tiếp tục ngoại tuyến bằng `LocalProvider`.
