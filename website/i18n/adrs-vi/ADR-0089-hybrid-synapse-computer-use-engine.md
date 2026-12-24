<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0089: Động cơ Computer Use lai của Synapse (Nhánh B v2.0)

- **Trạng thái:** Đã chấp nhận cho triển khai cục bộ (nhánh `develop`)
- **Ngày:** 2026-12-23
- **Người quyết định:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Liên quan:** [ADR-0071](../../../docs/adr/ADR-0071-runtime-artifact-containment.md), [ADR-0088](../../../docs/adr/ADR-0088-global-knowledge-network.md)

## Bối cảnh

Synapse Hub cần bổ sung tùy chọn năng lực Computer Use theo phong cách Skydive — tự động hóa trình duyệt hiển thị trực tiếp, điều khiển màn hình nền macOS, định tuyến lệnh giọng nói tiếng Việt và tự chữa lành trực quan/AX — mà không làm phình phụ thuộc lõi (`dependencies = []`), không nới lỏng cổng bảo mật, không thu thập token gói đăng ký và không sao chép vòng lặp Python nguyên khối của Freefall (`brain/loop.py`).

## Quyết định

Áp dụng **Nhánh B: Sidecar lai + Playwright hiển thị + CLI gói đăng ký**:

1. **Bảo toàn lõi không phụ thuộc:** Giữ `dependencies = []` trong `pyproject.toml`. Các phần mở rộng (`computer-use` cho `Pillow>=10.0.0`, `voice` cho `sounddevice>=0.5.0`) hoàn toàn tùy chọn. Kết nối WebSocket loopback với `freefall-client` đã biên dịch trên macOS dùng giao thức RFC 6455 thuần stdlib.
2. **Hai nhánh thực thi sau thang định tuyến xác định:** Thứ tự `instant -> cli_api -> playwright -> appium -> desktop_ax -> visual_som -> coordinate`. Nhánh Web dùng Playwright hiển thị (`headless=False`) qua cầu Node.js stdio JSON-RPC (`playwright_bridge.mjs`); nhánh Desktop macOS dùng `freefall-client` qua WebSocket `127.0.0.1` với khung nhị phân `>BdI` và xác thực HMAC-SHA256 `owner_proof` dùng một lần.
3. **Ủy quyền hạn mức gói đăng ký không cần API key:** Hỗ trợ `host_mcp` pass-through (Antigravity, Claude Code, Codex) và gọi subprocess CLI chính thức (`codex`/`claude`) với `shell=False`, lọc bỏ `*_API_KEY`. Các màn hình đăng nhập, 2FA và CAPTCHA luôn tạm dừng ở `needs_human`.
4. **Ranh giới an toàn đóng chặt (fail-closed):** Mặc định `computer_use.enabled = false` và `default_mode = "dry-run"`. Thiếu mặt nạ mật khẩu hoặc công tắc dừng khẩn cấp sẽ từ chối an toàn; Wayland hạ về `read-only`; bình luận lỗi bên ngoài cần xác nhận bản xem trước; sửa locator cấm biến đổi assertion (`CU_E010_ASSERTION_MUTATION_FORBIDDEN`).
5. **Tái sử dụng MIT chọn lọc & ghi nguồn:** Ghi nhận Freefall và `aievolutionpl/Voice-control-agent` trong `NOTICE`; không bê nguyên `brain/loop.py`, `server/session.py`, `local_speech.py`, `point/dexter.py` hay `FreefallApp`.
6. **Sửa lỗi đường ống giọng nói tiếng Việt:** Truyền tường minh `language="vi"` và `initial_prompt` từ vựng QA song ngữ vào backend STT có thể cắm thay thế và khớp nhãn trợ năng tiếng Việt Unicode/NFC.
7. **Hoãn P3:** Gia cố runtime Windows/Linux Wayland, bộ chạy thăm dò Desktop ToT và bảng điều khiển HITL riêng cho Tauri/VS Code được hoãn tới sau khi ký duyệt benchmark mô hình thật.

## Hệ quả

- **Tích cực:** Giữ nguyên lõi không phụ thuộc, bề mặt MCP 8 công cụ mặc định và biên lai HMAC Red/Green; định tuyến xác định nhanh (`<50ms`), cô lập bảo mật chặt và không cần API key.
- **Đánh đổi:** Tác vụ desktop qua sidecar cần bản nhị phân `freefall-client` biên dịch sẵn trên macOS; cầu Node.js Playwright cần gói `playwright` cài cục bộ khi chạy phiên web thật.
- **Hoàn tác:** Đặt `computer_use.enabled = false` hoặc hoàn nguyên các commit trên nhánh `develop` mà không ảnh hưởng lõi Hub.
