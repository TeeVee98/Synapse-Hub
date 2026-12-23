<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0086: Quản trị Harness, Thăng cấp có người duyệt và Liên thông ẩn danh

- **Trạng thái:** Đã chấp nhận (xác minh cục bộ v9.0.0; phát hành chính thức vẫn cần phê duyệt con người)
- **Ngày:** 2026-12-23
- **Người quyết định:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Liên quan:** [ADR-0085](../../../docs/adr/ADR-0085-recursive-harness-evolution-boundaries.md), [ADR-0084](../../../docs/adr/ADR-0084-case-evidence-and-release-decisions.md), [ADR-0087](../../../docs/adr/ADR-0087-guided-qa.md)

## Bối cảnh

Các phiên bản `v8.1.0` đến `v8.3.0` đã thiết lập bề mặt harness có thể chỉnh sửa, cơ chế chống rò rỉ, vòng tiến hóa `Propose-Probe-Compose` trong sandbox, lựa chọn Hai Tầng và thư viện kinh nghiệm nhân quả có TTL. Trước khi một bản vá harness có thể đi vào nhánh phát hành hoặc chia sẻ liên dự án, tầng quản trị cần đảm bảo:

1. **Quan sát chỉ đọc:** Phải công bố tỷ lệ `KEEP_BASE`, tỷ lệ fallback, độ đa dạng `mean_line_jaccard`, tỷ lệ `confounded`, độ lệch chi phí/token và ngưỡng nhiễu `k=1` mà không ghi thay đổi vào dự án.
2. **Thăng cấp có người duyệt:** Bản vá thắng cuộc chỉ được đóng gói thành bản nháp ký HMAC gắn với `candidate_digest`, `policy_hash` và biên nhận xác minh; không tự gộp vào `main`, không sửa CI workflow hay tệp cốt lõi bất biến và không tự bật hook/plugin.
3. **Liên thông ẩn danh, cấm thực thi:** Chia sẻ giữa các dự án phải opt-in rõ ràng, lọc đường dẫn tuyệt đối, khóa bí mật và canary ADR-0084, từ chối mọi mã thực thi/plugin/hook, và cách ly bài học nhập khẩu ở trạng thái `unverified` cho đến khi kiểm chứng lại cục bộ.
4. **Cổng đánh giá vượt ngưỡng nhiễu:** Không mặc định bật tiến hóa nếu pilot giữ ngoài (`>= 30` tác vụ độc lập trên `web_pom`, `api_contract`, `flaky_triage`) không vượt ngưỡng nhiễu `k=1` hoặc có bất kỳ hồi quy giả đạt nào.

## Quyết định

1. Mở rộng `tools/hub/harness_sentinel.py` từ 6 bước lên 7 bước với Bước 7 chỉ đọc (`Recursive Harness Evolution Health`) và dataclass bất biến `SentinelHealth`, giữ nguyên tương thích ngược với 6 khóa bước cũ.
2. Bổ sung `tools/harness/promotion_bridge.py` để tạo gói `PromotionDraft` ký HMAC-SHA256 chỉ ở chế độ nháp, tái sử dụng định dạng PR của `heal_pr_automator`, từ chối nguồn lỗi thời và chống trùng lặp tất định.
3. Kiểm tra `PromotionDraft` chỉ đọc trong `tools/orchestration/qa_policy.py::evaluate_promotion` và `/ship` (`tools/orchestration/workflow_cli.py`), chặn với 0 tác dụng phụ dọn dẹp hoặc xuất bản nếu sai HMAC, lỗi thời digest, lệch chính sách, chứa plugin/hook thực thi hoặc thiếu chữ ký chủ sở hữu phát hành.
4. Bổ sung `tools/harness/federation.py` tái sử dụng `FederatedKnowledgeLake` cho gói bài học ẩn danh opt-in, không nhập tệp thực thi và luôn cách ly ở mức `unverified`.
5. Bổ sung `tools/report/harness_pilot.py` áp cổng `>= 30` tác vụ, đủ 3 miền, 0 hồi quy giả đạt và vượt ngưỡng nhiễu `k=1`.

## Hệ quả

- **Tích cực:** Ngăn chặn tự sửa đổi ngầm, thực thi plugin chưa duyệt, thăng cấp theo nhiễu và rò rỉ canary liên dự án trong khi giữ luồng mặc định ngoại tuyến 0 token.
- **Đánh đổi:** Yêu cầu khóa HMAC và xác nhận của con người cho mọi lượt thăng cấp qua `/ship`, đồng thời tăng `HarnessSentinel.run_full_audit()` từ 6 lên 7 bước.
- **Hoàn tác:** Đặt `SYNAPSE_HARNESS_EVOLVE=0`, đóng băng `promotion_bridge`, thu hồi bundle dưới `policy_hash` cũ và giữ nguyên nhật ký kiểm toán.
