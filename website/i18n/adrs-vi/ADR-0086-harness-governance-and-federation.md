<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0086: Quản trị Harness, Thăng cấp qua Cổng Con người và Liên kết Ẩn danh

- **Trạng thái:** Đã chấp nhận (xác minh cục bộ v9.0.0; phát hành production vẫn qua cổng kiểm duyệt của con người)
- **Ngày:** 2026-12-23
- **Người quyết định:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Liên quan:** [ADR-0085](ADR-0085-recursive-harness-evolution-boundaries.md), [ADR-0084](ADR-0084-case-evidence-and-release-decisions.md), [ADR-0087](ADR-0087-guided-qa.md)

## Bối cảnh

Từ `v8.1.0` đến `v8.3.0` đã thiết lập các bề mặt harness có thể chỉnh sửa, cơ chế bẫy phát hiện rò rỉ (leak tripwires), quá trình tiến hóa `Propose-Probe-Compose` trong sandbox, cơ chế lựa chọn Two-Tier và thư viện kinh nghiệm nhân quả giới hạn theo TTL. Trước khi bất kỳ bản diff harness đã tiến hóa nào có thể chạm tới nhánh phát hành hoặc chia sẻ bài học giữa các spoke dự án, cơ chế quản trị phải thực thi:

1. **Khả năng quan sát không gây tác dụng phụ:** Telemetry về sức khỏe hệ thống phải phơi bày tình trạng trì trệ (tỷ lệ `KEEP_BASE`), các phương án dự phòng theo giai đoạn, tính đa dạng (`mean_line_jaccard`), tỷ lệ lưu trữ `confounded`, độ trôi USD/token và ngưỡng nhiễu lặp lại `k=1` mà không làm thay đổi trạng thái dự án.
2. **Thăng cấp qua cổng con người:** Các bản diff đã tiến hóa chỉ có thể được đóng gói thành các gói nháp được ký HMAC gắn với `candidate_digest`, `policy_hash` và các biên nhận xác minh—tuyệt đối không tự động hợp nhất vào `main`, không bao giờ chạm vào các quy trình CI hoặc các tệp lõi bất biến, và không bao giờ tự động bật các hook hoặc plugin.
3. **Liên kết ẩn danh, không thực thi:** Việc chia sẻ giữa các spoke hoàn toàn theo cơ chế tự nguyện tham gia (opt-in), loại bỏ các đường dẫn tuyệt đối, thông tin xác thực và các mẫu canary của ADR-0084, từ chối mọi lượt nhập script/plugin/hook có thể thực thi, và cách ly các bài học đã nhập ở trạng thái `unverified` cho đến khi được xác minh lại tại chỗ bởi các cổng Tier-1.
4. **Kiểm soát thử nghiệm theo ngưỡng nhiễu:** Việc kích hoạt mặc định vẫn giữ ở trạng thái `HOLD` trừ khi một đánh giá độc lập (held-out evaluation) bao phủ `>= 30` tác vụ độc lập trên các miền `web_pom`, `api_contract` và `flaky_triage` vượt qua ngưỡng nhiễu `k=1` mà không có bất kỳ hồi quy vượt giả (fake-pass) nào.

## Quyết định

1. Mở rộng `tools/hub/harness_sentinel.py` từ 6 bước lên 7 bước bằng cách thêm Bước 7 chỉ đọc (`Recursive Harness Evolution Health`) và kiểu dữ liệu bất biến có định kiểu `SentinelHealth`, đồng thời giữ khả năng tương thích ngược cho toàn bộ các khóa 6 bước cũ.
2. Giới thiệu `tools/harness/promotion_bridge.py` để phát hành các gói `PromotionDraft` chỉ ở dạng nháp, được ký HMAC-SHA256, tái sử dụng các quy ước định dạng bản nháp của `heal_pr_automator` kèm cơ chế từ chối nguồn lỗi thời và loại bỏ trùng lặp bất biến (idempotent deduplication).
3. Đọc `PromotionDraft` ở chế độ chỉ đọc bên trong `tools/orchestration/qa_policy.py::evaluate_promotion` và `/ship` (`tools/orchestration/workflow_cli.py`), chặn mà không gây ra tác dụng phụ xuất bản hay dọn dẹp nào đối với bất kỳ chữ ký HMAC bị giả mạo, digest lỗi thời, sai lệch chính sách, bản nháp plugin/hook có thể thực thi, hoặc thiếu phê duyệt của người phụ trách phát hành.
4. Giới thiệu `tools/harness/federation.py` tái sử dụng `FederatedKnowledgeLake` cho các gói ẩn danh opt-in với cam kết không nhập mã thực thi và cách ly ở trạng thái `unverified` khi nhập.
5. Giới thiệu `tools/report/harness_pilot.py` thực thi cổng kiểm soát `>= 30` tác vụ, 3 miền, không có fake-pass, vượt ngưỡng nhiễu `k=1` trước khi đề xuất kích hoạt mặc định.

## Hệ quả

- **Tích cực:** Ngăn chặn việc tự sửa đổi âm thầm, thực thi plugin chưa qua đánh giá, các tuyên bố thăng cấp nhiễu loạn, và rò rỉ canary liên dự án trong khi vẫn giữ các giá trị mặc định ngoại tuyến có tính tất định và không tiêu tốn token.
- **Tiêu cực / Đánh đổi:** Yêu cầu khóa HMAC rõ ràng và sự phê duyệt của con người cho bất kỳ quá trình thăng cấp nào qua `/ship`, đồng thời bổ sung thêm một mục Bước 7 vào `HarnessSentinel.run_full_audit()`.
- **Khôi phục (Rollback):** Đặt `SYNAPSE_HARNESS_EVOLVE=0`, đóng băng `promotion_bridge`, thu hồi các gói đã phát hành dưới `policy_hash` trước đó, và giữ lại các dấu vết kiểm toán chỉ đọc.
