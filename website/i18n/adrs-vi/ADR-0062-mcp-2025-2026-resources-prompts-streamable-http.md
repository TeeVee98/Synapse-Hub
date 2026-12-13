<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0062: Nâng cấp máy chủ MCP 2025/2026 (Resources, Prompts gốc và tầng truyền tải Streamable HTTP thuần thư viện chuẩn)

- **Trạng thái:** Đã phê duyệt (đạt chứng nhận DoD)
- **Ngày:** 2026-12-13
- **Tác giả:** Thế Vị (@TeeVee98)
- **Liên quan:** `ADR-0054` (`docs/adr/ADR-0054-zero-cycle-strict-typing-hermetic-supply-chain.md`), `ADR-0055` (`docs/adr/ADR-0055-zero-waiver-strict-mypy-80pct-coverage-nesting-ceiling.md`), `ADR-0058` (`docs/adr/ADR-0058-cli-cold-start-latency-fast-path-and-lazy-dispatch.md`)

## Bối cảnh

`tools/mcp/mcp_server.py` (1.033 dòng mã, `fan_in=25`, `transitive_fan_in=52`) trước đây chỉ cung cấp MCP Tools qua stdio với phiên bản giao thức gán cứng là `"2024-11-05"`. Các AI IDE hiện đại và máy chủ agent từ xa (Claude Desktop, Cursor, Windsurf, Google Antigravity, OpenAI Codex, Docker và GitHub Codespaces) ngày càng dựa vào ba năng lực của chuẩn MCP 2025/2026:

1. **MCP Resources (`resources/list`, `resources/templates/list`, `resources/read`)** để truy xuất tri thức tinh tuyển của kho mã nguồn (`skills_index.json`, 51 skill, 15 vai trò/chuyên gia, `PROJECT_HEALTH_REPORT.md` và phép đo ROI cục bộ) theo nhu cầu thông qua các URI chuẩn hóa.
2. **MCP Prompts (`prompts/list`, `prompts/get`)** để gọi trực tiếp các quy trình gốc (`/solo`, `/super-plan`, `/manual`, `/review`, `/debug`, `/ship`, `/teamwork`) qua giao thức mà không cần duy trì các file cầu nối sao chép rời rạc cho từng IDE.
3. **Streamable HTTP Transport (`--transport http`)** để phục vụ endpoint MCP bên trong container, Codespaces và các mô hình triển khai agent từ xa nơi đường ống stdio không phù hợp.

Đồng thời, Synapse Hub vẫn bắt buộc đóng gói lõi không phụ thuộc ngoài (`pyproject.toml::dependencies = []`), không vòng lặp import (`ADR-0054`), `mypy` và `bandit` nghiêm ngặt không miễn trừ (`ADR-0055`), và tương thích ngược trọn vẹn với cả 25 bên gọi hiện có cùng các client stdio dùng bản `2024-11-05`.

## Quyết định

1. **Phân tách phi chu trình bảo toàn Facade (Nhánh B — Kiến trúc sạch):**
   - Tạo `tools/mcp/mcp_resources.py`: danh mục và trình đọc URI `synapse://` theo danh sách trắng nghiêm ngặt, cung cấp 51 skill, 15 vai trò/chuyên gia, `PROJECT_HEALTH_REPORT.md` trực tiếp từ không gian làm việc (kèm phương án xử lý mượt khi thiếu file) và dữ liệu đo lường ROI + skill 100% cục bộ (`analyze_git_roi_history` + `get_telemetry_summary`), hỗ trợ phân trang con trỏ (cursor pagination), mẫu URI chuẩn RFC 6570, giới hạn byte UTF-8 và chặn thoát symlink/duyệt đường dẫn ngược (`-32602`/`-32002`).
   - Tạo `tools/mcp/mcp_prompts.py`: danh mục và trình kết xuất đã lọc sạch cho cả 7 quy trình gốc (`solo`, `super-plan`, `manual`, `review`, `debug`, `ship`, `teamwork`) lấy nguồn từ `.agent/skills/<name>/SKILL.md` kèm kiểm tra độ dài/kiểu/đường dẫn tham số.
   - Tạo `tools/mcp/mcp_http_transport.py`: máy chủ Streamable HTTP viết 100% bằng thư viện chuẩn Python (`http.server.ThreadingHTTPServer`) cài đặt `POST /mcp`, `DELETE /mcp`, `GET /mcp -> 405` (theo đúng đặc tả MCP 2025-03-26), `GET /healthz`, kho phiên `Mcp-Session-Id` an toàn đa luồng có TTL/LRU, xử lý lô JSON-RPC, phản hồi `202 Accepted` cho thông báo, và đóng khung phản hồi SSE khi có header `Accept: text/event-stream`.
2. **Tư thế bảo mật HTTP đóng lỗi nghiêm ngặt (Fail-Closed):**
   - Mặc định lắng nghe trên loopback `127.0.0.1:8765` (sạch Bandit, 0 bỏ qua).
   - Từ chối lắng nghe trên địa chỉ ngoài loopback (ví dụ `0.0.0.0`) ngay lúc khởi động trừ khi có Bearer token (`>= 16` ký tự, so khớp bằng `hmac.compare_digest`) truyền qua `--auth-token` hoặc `SYNAPSE_MCP_AUTH_TOKEN`.
   - Phòng chống DNS rebinding bằng cách xác thực đồng thời header `Origin` và header `Host` loopback (`403 Forbidden`), hỗ trợ CORS preflight cho trình duyệt/Codespaces (`OPTIONS /mcp`), kiểm tra header `MCP-Protocol-Version` đầu vào (`400 Bad Request` với phiên bản không hỗ trợ), và chặn kích thước thân yêu cầu HTTP tối đa `1 MiB` (`413 Payload Too Large`).
3. **Thương lượng giao thức, chú thích an toàn công cụ, gợi ý hoàn thiện và đồng bộ Meta-MCP:**
   - Cập nhật `tools/mcp/mcp_server.py` với `negotiate_protocol_version` hỗ trợ `("2025-06-18", "2025-03-26", "2024-11-05")`, khai báo năng lực `tools`, `resources`, `prompts` và `completions`, gắn `annotations` an toàn chuẩn MCP 2025 (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) cho toàn bộ công cụ, xử lý `completion/complete` (`ref/resource` và `ref/prompt`), phân tích các cờ `--transport/--host/--port/--auth-token/--allowed-origins`, và phơi bày hàm `main()`.
   - Đồng bộ `tools/mcp/synapse_meta_mcp.py` (`SynapseMetaMCPServer`) đạt chuẩn ngang bằng MCP 2025/2026 (tái sử dụng `mcp_resources`, `mcp_prompts`, `mcp_http_transport`, `completion/complete` và `annotations` siêu gọn nằm trong giới hạn `< 350` token của Gate 11), đồng thời mở cổng `8765` trong `Dockerfile`.
   - Giữ `run_stdio_server(runtime_config=None)` tương thích ngược 100%, duy trì nạp trễ PEP 562 ở `tools/mcp/__init__.py` (không làm tăng độ trễ khởi động nguội), và chuyển kết nối `tools/core/cli_specs.json::registry.cmd_mcp_serve` từ `run_stdio_server` sang `main`.

## Hệ quả

- **Tích cực:** Các AI IDE và container từ xa sở hữu đầy đủ MCP Resources, workflow Prompts gốc và Streamable HTTP gia cố bảo mật mà không cần thêm bất kỳ gói phụ thuộc Python bên ngoài nào hay làm hỏng bất kỳ client stdio cũ nào.
- **Tiêu cực / Chi phí:** Cơ chế máy chủ chủ động đẩy sự kiện qua SSE trên `GET /mcp` được cố ý tắt (`405 Method Not Allowed`) để giữ số luồng trong thư viện chuẩn luôn có giới hạn và không rò rỉ tài nguyên; `POST /mcp` vẫn hỗ trợ `Accept: text/event-stream` đúng theo đặc tả MCP 2025-03-26.
- **Điểm kích hoạt xem xét lại:** Cân nhắc bổ sung đăng ký SSE đẩy sự kiện bền vững từ máy chủ (`resources.subscribe = true`) nếu các IDE client về sau yêu cầu thông báo theo dõi thay đổi file theo thời gian thực.

## Kiểm chứng thực nghiệm

- `python3 -m pytest tests/test_mcp_resources.py tests/test_mcp_prompts.py tests/test_mcp_http_transport.py tests/test_mcp_unified_server.py tests/test_mcp_inline_cap_and_compat.py tests/test_gepa_and_mcp_reasoning.py tests/test_mcp_scope_consent.py tests/test_domain_packages.py -q`: Tất cả đều đạt.
- Kiểm thử đột biến động (`tools/orchestration/solo_runner.py --mutation`): `mcp_resources.py` `100.0%`, `mcp_prompts.py` `80.0%`, `mcp_http_transport.py` `95.0%`, `mcp_server.py` (phạm vi diff) `100.0%`.
- `python3 -m mypy tools/mcp/mcp_resources.py tools/mcp/mcp_prompts.py tools/mcp/mcp_http_transport.py tools/mcp/mcp_server.py tools/mcp/__init__.py`: Chế độ strict đạt `0` lỗi.
- `python3 tools/lint/cli_schema_sentinel.py --check --json`, `python3 tools/lint/infer_linter.py tools/mcp/`, `python3 tools/orchestration/solo_runner.py --purple --json` và `python3 tools/core/verify_all.py --mode hub --tier impact`: Đều đã xác minh đạt xanh.
