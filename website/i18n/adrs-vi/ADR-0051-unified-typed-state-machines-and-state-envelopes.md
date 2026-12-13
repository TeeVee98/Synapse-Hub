<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0051: Nhân StateMachine định kiểu thống nhất, phong bì trạng thái tự mô tả và lộ trình hội tụ 3 đợt cho các FSM ngầm

- **Trạng thái:** Đã phê duyệt (Chứng nhận DoD)
- **Ngày:** 2026-12-11
- **Tác giả:** Thế Vị (@TeeVee98)
- **Động lực:** Đợt kiểm toán toàn bộ 356 tệp mã nguồn phát hiện 14 máy trạng thái hữu hạn (FSM) tồn tại ngầm trải khắp 5 tầng (Workflow/Bàn giao, Lưu trữ/Khôi phục, Bộ máy thực thi, Giao diện UI/IDE/MCP và Tri thức Chất lượng/Bảo mật), gây lệch trạng thái UX, hỏng trạng thái âm thầm về DX và mơ hồ bước tiếp theo cho AI Agent (AX).

## Bối cảnh

Trước thay đổi này, vòng đời trạng thái hữu hạn trên khắp Synapse Hub được mã hóa ngầm thông qua các phép so sánh chuỗi tự phát, cờ toàn cục rời rạc và logic trùng lặp giữa Python và JavaScript:
1. **Phân mảnh ở tầng Workflow và Bàn giao:** `FsmEnforcer` / `FsmMiddleware` tồn tại trạng thái lệch `"ACTIVE"` và bất đồng tên khóa `signed_at` với `timestamp`, trong khi `solo_runner` và `workflow_cli` thiếu một phép chiếu trạng thái bàn giao chỉ đọc thống nhất xuyên suốt chuỗi `Plan -> Red -> Green -> Mutation -> Purple -> Review -> Ship`.
2. **Khoảng trống lưu trữ, khôi phục và khả năng chống chịu:** `TaskGraphMemory` cho phép chuyển đổi từ trạng thái kết thúc mà không có rào chắn; `LocatorRetryCircuitBreaker` khóa mục tiêu vĩnh viễn không có cơ chế hồi phục theo thời gian chờ (`HALF_OPEN`); `project_state.py` coi Markdown là nguồn chuẩn và nuốt âm thầm lỗi đồng bộ JSON; `ExecutionSandbox` ghi đè dòng WAL khi rollback; `UnifiedMemoryBus` thiếu cơ chế xác nhận hộp thư hai pha (`IN_FLIGHT` / `DEAD_LETTER`) và giữ `_savepoint_depth` như một biến chết.
3. **Lệch đồng bộ UX, MCP và IDE:** `ui_server.py` trùng lặp cả `JobManager` lẫn `DashboardJobManager`, còn `serve_dashboard.py` làm mất trạng thái tác vụ đang chạy khi mạng chập chờn hoặc nhấn F5 tải lại trang; `mcp_server.py` dựa vào các biến toàn cục khởi động thiếu phối hợp thay vì một máy trạng thái sẵn sàng; `update_sentinel.py` và `editors/vscode/src/extension.js` tự suy luận trùng lặp trạng thái cập nhật semver/git.
4. **Vòng đời Chất lượng và Bảo mật:** `flaky_detector.py` chỉ có đường cách ly một chiều mà không có lộ trình thoát `PROBATION -> RECOVERED`; `security_coverage_ledger.py` thay đổi trạng thái đơn vị mà thiếu lớp chặn chuyển đổi trước khi lưu và thiếu theo dõi `prior_status`/`attempts`; `synapse_grid.py`, `autogen_qa_broker.py` và `qa_task_scheduler.py` dùng các bộ từ vựng trạng thái job khác nhau.

## Quyết định

Áp dụng chiến lược di chuyển kiểu strangler gồm 3 đợt, thuần thư viện chuẩn, không phá vỡ tương thích ngược, đặt nền móng trên nhân `StateMachine` định kiểu dùng chung và hợp đồng mở rộng `StateEnvelopeDTO`:

### Đợt 1 — Nhân StateMachine và các điểm nóng UX/AX/DX trọng yếu
1. **Nhân định kiểu thống nhất (`tools/core/state_machine.py`):** Đưa vào lớp `StateMachine[S]` an toàn đa luồng, ngoại lệ chặn cứng `TransitionGuardError`, cấu trúc `StateEnvelopeDTO` (`machine`, `current_state`, `allowed_next`, `terminal`, `blocked_reason`, `recommended_action`, `state_version`), hàm `build_state_envelope()` và các bộ từ vựng `(str, Enum)` dùng chung (`FsmSessionStatus`, `JobStatus`, `McpStartupState`).
2. **FSM Enforcer và Middleware (`tools/core/fsm_enforcer.py`, `python -m tools.core.fsm_middleware`):** Loại bỏ trạng thái ảo `"ACTIVE"`, chuẩn hóa `signed_at`/`timestamp` và đính kèm trường mở rộng `state_envelope`.
3. **Chuyển đổi trạng thái đồ thị tác vụ (`tools/core/task_graph_memory.py`):** Áp đặt bảng chuyển đổi tường minh, chặn `claim_task()` với tác vụ đã kết thúc hoặc đang bị chặn, và bắt buộc truyền tường minh `reopen=True` khi muốn mở lại tác vụ đã kết thúc.
4. **Hợp nhất quản lý Job trên Portal và tự khôi phục Frontend (`tools/contrib/ui_server.py`, `tools/dashboard/serve_dashboard.py`):** Gộp `JobManager`/`DashboardJobManager` thành `PortalJobStateMachine` có endpoint `/api/jobs/{id}/cancel`, tự khôi phục trạng thái sau F5 qua `/api/jobs/latest`, cơ chế lùi thời gian khi mất mạng tạm thời (`reconnecting`) và kiểm tra nhịp tim định kỳ.
5. **Trạng thái sẵn sàng khởi động MCP (`tools/mcp/mcp_server.py`):** Thay thế các biến boolean khởi động toàn cục bằng `McpLifecycleStateMachine` (`UNINITIALIZED -> INITIALIZED -> RECONCILING -> READY | DEGRADED`) và cơ chế chờ sẵn sàng có giới hạn bằng `threading.Event`.

### Đợt 2 — Phép chiếu bàn giao, hồi phục cooldown, nguồn chuẩn JSON và WAL chỉ nối thêm
6. **Hợp nhất cầu dao ngắt mạch (`tools/core/circuit_breaker.py`, `tools/core/fsm_enforcer.py`):** Hợp nhất `LocatorRetryCircuitBreaker` và cầu dao khẩn cấp của middleware về chung `CircuitBreakerState` (`CLOSED -> OPEN -> HALF_OPEN`) với cơ chế tự hồi phục theo TTL UTC và nạp tệp trạng thái tương thích ngược.
7. **Đưa `project_state.json` thành nguồn chuẩn duy nhất (`tools/core/project_state.py`):** Đảo ngược vai trò để `project_state.json` trở thành nguồn sự thật duy nhất (SOT) có bảo toàn các khóa mở rộng (`coupling_memory`), kết xuất tất định `PROJECT_STATE.md` (`< 50` dòng), hiển thị rõ lỗi ghi tệp và bổ sung `verify_state_consistency()`.
8. **Chuyển đổi WAL theo cơ chế chỉ nối thêm (`tools/heal/reversible_sandbox.py`):** Bổ sung `WalEntryState` (`PREPARED -> COMMITTED -> ROLLING_BACK -> ROLLED_BACK | ROLLBACK_FAILED | ABORTED`), gộp bản ghi sau sự cố theo `action_id` trong `recover_from_wal()`, tùy chọn mặc định `compact_on_complete=True` và hàm `get_wal_state_summary()`.
9. **Phép chiếu trạng thái bàn giao chỉ đọc (`tools/orchestration/delivery_state.py`, `tools/orchestration/solo_runner.py`, `tools/orchestration/workflow_cli.py`):** Bổ sung phép chiếu `DeliveryPhase` 8 pha (`resolve_delivery_state`), gắn trường mở rộng `delivery_state` vào `solo_runner.get_status()`, phong bì `ShipDodStatus` vào `run_ship_workflow()` và lệnh chỉ đọc `workflow_cli.py delivery-status --json`.

### Đợt 3 — Hệ sinh thái, xác nhận hai pha, gỡ cách ly flaky, bảo vệ sổ cái và hội tụ IDE
10. **Dùng chung `JobStatus` trên các bộ điều phối (`tools/core/state_machine.py`, `tools/orchestration/synapse_grid.py`, `tools/orchestration/autogen_qa_broker.py`, `tools/orchestration/qa_task_scheduler.py`):** Mở rộng `JobStatus` thêm `PENDING`/`COMPLETED` và `build_job_envelope()`, xuất trường mở rộng `state_envelope` trên cả Grid, Broker và Scheduler mà vẫn giữ 100% tương đương chuỗi cũ.
11. **Xác nhận hộp thư hai pha và theo dõi độ sâu savepoint (`tools/core/memory_bus.py`):** Bổ sung `MailboxMessageStatus`, chế độ chọn tham gia `ack_mode="two_phase"` với lease nguyên tử `IN_FLIGHT`, các hàm `ack_message()`, `nack_message()`, `reclaim_expired_leases()`, `get_mailbox_state_envelope()`, theo dõi chính xác `savepoint_depth` và sửa thứ tự `ALTER TABLE` trước `CREATE INDEX` cho DB cũ.
12. **Vòng đời cách ly flaky hai chiều (`tools/lint/flaky_detector.py`):** Bổ sung `QuarantineLifecycleState` (`QUARANTINED -> PROBATION -> RECOVERED -> STABLE`), `evaluate_quarantine_transition()`, thao tác an toàn `remove_quarantine_tag()` và trường mở rộng `state_envelope` trong `calculate_flakiness()`.
13. **Lớp bảo vệ sổ cái độ phủ bảo mật (`tools/security/security_coverage_ledger.py`):** Bổ sung `CoverageUnitStatus`, `COVERAGE_UNIT_TRANSITIONS`, theo dõi `prior_status`/`attempts`, chế độ tùy chọn `strict=True` chặn trước khi lưu kèm rollback trên bộ nhớ khi vi phạm, `get_unit_state_envelope()` và `state_envelope` cho phần chỉ số.
14. **Trạng thái cập nhật chuẩn từ Python sang VSCode (`tools/lint/update_sentinel.py`, `editors/vscode/src/extension.js`):** Xuất `computed_state`, `computed_for_local_version` và `state_envelope` chuẩn vào tệp cache JSON cập nhật; nâng cấp tiện ích VSCode để đọc trực tiếp `cache.computed_state` có kiểm tra lệch phiên bản và dự phòng cho định dạng cũ.

## Hệ quả

- **Tích cực (Cộng hưởng UX + DX + AX):**
  - **UX:** Portal giữ nguyên trạng thái qua thao tác tải lại trang và sự cố mạng thoáng qua, hỗ trợ hủy job, đồng thời CLI và VSCode chia sẻ một trạng thái cập nhật chuẩn duy nhất.
  - **DX:** Mọi chuyển đổi trạng thái trái phép đều chặn cứng kèm thông báo chẩn đoán rõ ràng qua `TransitionGuardError`; không thêm phụ thuộc ngoài; kiểm chứng 100% tương thích ngược trên 370 bài test phạm vi ảnh hưởng và 11/11 Cổng chất lượng DoD.
  - **AX:** Mọi payload mang trạng thái giờ đây đều công bố một `state_envelope` đồng nhất (`current_state`, `allowed_next`, `terminal`, `blocked_reason`, `recommended_action`), giúp AI Agent khôi phục tất định sau khi nén ngữ cảnh mà không phải rà quét nhiều tệp.
- **Đánh đổi:**
  - Các lớp bảo vệ mở rộng (`ack_mode="two_phase"`, `strict=True`) mặc định giữ chế độ cũ (`"auto"`, `False`) để caller và fixture hiện hữu không phải sửa đổi phá vỡ; các mức mặc định chặt hơn có thể kích hoạt ở phiên bản lớn tiếp theo.
  - Các tệp kế hoạch tạm `.synapse/plans/wave{1,2,3}-unified-state-machines.md` được dọn sạch khi đóng `/ship`, còn toàn bộ quyết định kiến trúc được lưu giữ lâu dài trong ADR này.
