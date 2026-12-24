<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Hướng dẫn Mạng lưới Tri thức Toàn cầu (v9.1.0)

[English guide](GLOBAL_KNOWLEDGE_NETWORK.en.md) | [Tiến hóa Harness](HARNESS_EVOLUTION.vi.md) | [ADR-0088](../adr/ADR-0088-global-knowledge-network.md)

Mạng lưới Tri thức Toàn cầu trao đổi các mẫu bài học QA bị chặn theo lược đồ đóng thông qua GitHub mà không cần dựng dịch vụ máy chủ thường trực mới. Mặc định mọi bản cài đặt đều ở chế độ **`Private`** dùng `LocalProvider` với 0 yêu cầu GitHub.

## 1. Chế độ và quyền hạn

- **`Private` (mặc định):** Kích hoạt khi cài đặt, nâng cấp, thiếu/sai cấu hình, opt-out hoặc chạy luồng cũ. Chỉ hỗ trợ ngoại tuyến `status`, `preview`, hướng dẫn `withdraw` và `disable`.
- **`Organization`:** Opt-in vào một kho riêng tư tách biệt do tổ chức kiểm soát. Kiểm tra chính xác mã kho, chủ sở hữu và quyền riêng tư trước khi truy cập; không bao giờ quay về fork công khai.
- **`Community`:** Tải gói miền có chữ ký (đọc công khai không cần `gh` hay quyền ghi). Mọi lượt đóng góp cần `ContributionGrant` tương tác riêng biệt gắn với đúng byte card, tài khoản, mức hiển thị và thời hạn 10 phút.

## 2. Câu lệnh phía máy khách (`qa network`)

```sh
synapse-hub qa network status --json
synapse-hub qa network preview --domain web_pom --trigger after_list_refresh --check repeat_permission_check --expected forbidden_action_stays_denied --json
synapse-hub qa network subscribe --audience community --domain web_pom --json
synapse-hub qa network withdraw --receipt RECEIPT_ID --json
synapse-hub qa network disable --json
```

Chỉ dùng `gh auth login` (hoặc trình quản lý thông tin xác thực của hệ điều hành) khi truy cập kho riêng tư hoặc gửi PR đã được xác nhận rõ ràng. Biên nhận đồng thuận được lưu nghiêm ngặt bên ngoài thư mục gốc của kho dự án.

## 3. Hiển thị công khai, rút lui và giới hạn thu hồi

- **Lộ diện khi fork công khai:** Đẩy nhánh chứa card lên fork công khai làm lộ card và thông tin tác giả ngay trước khi PR được duyệt.
- **Tắt tham gia:** Chạy `synapse-hub qa network disable --json` để chặn ngay mọi yêu cầu mạng tương lai và vô hiệu hóa thời hạn dùng thử trong khu cách ly mà không gửi tín hiệu cuối.
- **Giới hạn thu hồi:** Yêu cầu rút lui sẽ đóng PR chưa gộp hoặc phát hành chuỗi thu hồi ký số cao hơn đối với card đã gộp. Thu hồi loại bỏ card khỏi các bản phát hành sau và truy xuất cục bộ, **nhưng không thể xóa các bản fork, clone, cache hay tệp đã tải trước đó**. Khi nghi ngờ sự cố, báo qua kênh riêng của người duy trì thay vì đăng dữ liệu nhạy cảm lên issue công khai.

## 4. Quy trình khởi tạo kho tri thức tách biệt

**Không** tự tạo hoặc cấu hình kho thật trong lúc cài đặt. Người duy trì khởi tạo kho tách biệt (dự kiến `TeeVee98/Synapse-Knowledge`) sẽ sao chép thủ công các mẫu trung tính từ Hub:

1. Sao chép [validate.yml](../../templates/knowledge_repo/validate.yml) và [release.yml](../../templates/knowledge_repo/release.yml) vào `.github/workflows/` của kho đích. Cả hai mẫu đều ghim SHA cho Actions, dùng `persist-credentials: false`, không chạy mã người đóng góp và không phát hành npm của Hub.
2. Thêm `CODEOWNERS` bảo vệ `templates/`, `registry/revoked.json` và `.github/workflows/`, bắt buộc duyệt độc lập và qua kiểm tra nhánh mặc định đáng tin cậy cho mọi PR.
3. Cấu hình môi trường phát hành bảo vệ (`knowledge-release-approval`) chứa khóa ký Ed25519 ngoài băng; xoay khóa công khai ghim theo `key_id` qua `tools/network_signature.js` và tuân thủ giới hạn tốc độ API / hạn mức Actions của GitHub.
4. Giữ `tools/hub/` tách khỏi gói npm phía máy khách; máy khách chỉ cần `tools/network_signature.js`, xác minh manifest ngoại tuyến trước khi cách ly card (`unverified`) và chỉ dùng sau khi kiểm chứng cục bộ với lease 24 giờ.

## 5. Ràng buộc gói Private và khôi phục sự cố

- **Ràng buộc mặc định `Private`:** Trong chế độ `Private`, không có lưu lượng mạng nào được phát sinh, không chấp nhận tự tạo kho GitHub hoặc tự phát hành bài học, và mọi tệp biên nhận hoặc cách ly đều nằm tách biệt khỏi dữ liệu nguồn của dự án.
- **Khôi phục bản nháp bị ngắt quãng:** Nếu quá trình gửi PR (`submit`) gặp timeout sau khi tạo nhánh hoặc PR, biên nhận chờ bền vững (`submit-*.json`) vẫn được giữ lại; hãy chạy lại cùng lệnh để đối soát PR đã mở thay vì tạo bản trùng.
- **Khôi phục khi nghi ngờ lộ khóa hoặc dữ liệu:** Chạy `synapse-hub qa network disable --json` ngay lập tức, thu hồi khóa công khai bị ảnh hưởng trong danh sách ghim theo `key_id`, xoay khóa Ed25519 ngoài băng, cách ly/xóa vùng nhớ cách ly cục bộ và đối chiếu các PR hoặc bản phát hành trước đó trước khi bật lại.
