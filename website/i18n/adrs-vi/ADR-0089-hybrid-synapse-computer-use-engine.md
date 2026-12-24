<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0089: Engine Computer Use lai của Synapse (Branch B v2.0)

- **Trạng thái:** Đã được chấp nhận để triển khai cục bộ (trên nhánh `develop`)
- **Ngày:** 2026-12-23
- **Người quyết định:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Liên quan:** [ADR-0071](ADR-0071-runtime-artifact-containment.md), [ADR-0088](ADR-0088-global-knowledge-network.md)

## Bối cảnh

Synapse Hub cần bổ sung các năng lực Computer Use tùy chọn theo phong cách Skydive—tự động hóa trình duyệt hiển thị trực tiếp, điều khiển desktop macOS, định tuyến lệnh thoại tiếng Việt, và tự phục hồi dựa trên thị giác/AX—mà không làm phình to các dependency cốt lõi (`dependencies = []`), không làm suy yếu các cổng bảo mật, không thu thập trái phép token gói đăng ký, và không sao chép kiến trúc brain Python nguyên khối của Freefall (`brain/loop.py`).

## Quyết định

Áp dụng **Branch B: Hybrid Sidecar + Visible Playwright + Subscription CLI Brains**:

1. **Bảo toàn lõi không dependency:** Giữ nguyên `dependencies = []` trong `pyproject.toml`. Các gói mở rộng tùy chọn (`computer-use` cho `Pillow>=10.0.0`, `voice` cho `sounddevice>=0.5.0`) hoàn toàn mang tính tùy chọn. Giao tiếp WebSocket loopback với `freefall-client` đã biên dịch trên macOS sử dụng đóng khung RFC 6455 thuần thư viện chuẩn (pure-stdlib) mà không bắt buộc cài đặt gói `websockets`.
2. **Hai tay thực thi đằng sau thang định tuyến tất định:** Định tuyến hành động theo thứ tự `instant -> cli_api -> playwright -> appium -> desktop_ax -> visual_som -> coordinate`. Các tác vụ web và API không bao giờ hạ cấp xuống nhấp pixel OS thô khi vẫn còn đường dẫn DOM hoặc API tất định.
   - **Tay thực thi Web:** Trình duyệt Playwright hiển thị trực tiếp (`headless=False`, hồ sơ bền vững) được điều khiển qua cầu nối JSON-RPC stdio Node.js gọn nhẹ (`playwright_bridge.mjs`) có chèn `tools/browser_helpers.js`.
   - **Tay thực thi Desktop macOS:** Sidecar `freefall-client` đã biên dịch của Freefall gắn qua WebSocket `127.0.0.1` với đóng khung nhị phân `>BdI` và các nonce dùng một lần `owner_proof` HMAC-SHA256 hai chiều.
3. **Ủy quyền hạn mức gói đăng ký không cần API key:** Hỗ trợ truyền qua `host_mcp` (hạn mức host của Antigravity, Claude Code, Codex) và các tiến trình con CLI chính thức `codex` / `claude` được khóa chặt (`shell=False`, loại bỏ các biến môi trường `*_API_KEY`, tuyệt đối không đọc/sao chép thông tin xác thực). Các màn hình đăng nhập, 2FA và CAPTCHA luôn tạm dừng an toàn ở trạng thái `needs_human`.
4. **Khóa an toàn đóng khi lỗi (fail-closed), quyền riêng tư và Truth Anchor:** Mặc định `computer_use.enabled = false` và `default_mode = "dry-run"`. Thiếu khả năng che mật khẩu hoặc công tắc ngắt khẩn cấp sẽ đóng an toàn (fail closed); Wayland hạ cấp xuống `read-only`; bình luận lỗi ra bên ngoài yêu cầu xác nhận xem trước; cơ chế tự phục hồi locator nghiêm cấm biến đổi assertion (`CU_E010_ASSERTION_MUTATION_FORBIDDEN`).
5. **Tái sử dụng MIT có chọn lọc & nguồn gốc:** Ghi nhận Freefall và `aievolutionpl/Voice-control-agent` trong `NOTICE` cho các phần điều chỉnh có chọn lọc (logic VAD/bản ghi âm sớm, ánh xạ tọa độ, quy tắc từ chối ở cấp OS). Từ chối port các thành phần `brain/loop.py`, `server/session.py`, `local_speech.py` chỉ chạy CPU, `point/dexter.py` của Freefall và shell SwiftUI `FreefallApp`.
6. **Khắc phục pipeline giọng nói tiếng Việt:** Chuyển tiếp tường minh `language="vi"` và `initial_prompt` chứa từ vựng QA song ngữ tới các backend STT có thể cắm thay thế, đồng thời khớp các nhãn khả năng truy cập (accessibility labels) tiếng Việt chuẩn Unicode/NFC.
7. **Trì hoãn P3:** Gia cố runtime cho Windows/Linux Wayland, trình chạy thăm dò Desktop Tree-of-Thoughts, và các bảng điều khiển UI HITL tùy chỉnh trên Tauri/VS Code được trì hoãn cho đến khi có phê duyệt benchmark trên mô hình thực tế sau giai đoạn MVP.

## Hệ quả

- **Tích cực:** Bảo toàn lõi không dependency của Synapse Hub, bề mặt MCP mặc định 8 công cụ, và biên nhận HMAC Đỏ/Xanh; mang lại định tuyến tất định nhanh (`<50ms`), cô lập bảo mật nghiêm ngặt, và quy trình QA trực tiếp không cần API key.
- **Tiêu cực / Đánh đổi:** Các hành động desktop qua sidecar yêu cầu tệp nhị phân `freefall-client` đã biên dịch sẵn từ bên ngoài trên macOS; cầu nối Playwright Node.js phụ thuộc vào gói `playwright` được cài đặt cục bộ khi chạy các phiên web trực tiếp.
- **Hoàn tác (Rollback):** Đặt `computer_use.enabled = false` hoặc hoàn nguyên các commit trên `develop` mà không ảnh hưởng đến `main` hay chức năng cốt lõi của Hub.
