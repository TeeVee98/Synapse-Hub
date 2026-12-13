<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0035: Gia cố 7 cổng quy trình, quyền sở hữu workspace và bằng chứng gắn snapshot

- **Trạng thái:** Đã phê duyệt (đạt chuẩn DoD)
- **Ngày:** 2026-11-28
- **Kế hoạch nguồn:** `.synapse/plans/harden-7-workflow-gates-workspace-ownership-hmac.md`
- **Người quyết định:** Synapse Hub Autonomous Agent Core & đội ngũ kỹ thuật

---

## 1. Bối cảnh và vấn đề cần giải quyết

Bảy điểm vào quy trình cốt lõi (`/super-plan`, `/solo`, `/review`, `/debug`, `/manual`, `/ship` và `/teamwork`) cùng tồn tại một số lỗ hổng lỗi im lặng và rò rỉ phạm vi khi chạy trên bản checkout còn thay đổi chưa commit, bản cài wheel bên ngoài, định tuyến đa miền, kiểm toán bằng LLM thứ hai và đóng gói phía client:

1. **Rò rỉ workspace và thư mục gốc client:** Cơ chế hoàn tác và chốt bảo vệ phạm vi thiếu đường cơ sở trạng thái bẩn trước phiên (`WorkspaceBaseline`), dễ vô tình hoàn tác thay đổi của người dùng hoặc báo nhầm vi phạm trên kho mã đang có sửa đổi dở; `solo_runner.py` khi cài từ wheel có thể phân giải nhầm về thư mục cài gói thay vì thư mục gốc git của client.
2. **Biên nhận cổng cũ hoặc không gắn kết trạng thái:** `/ship` chấp nhận biên nhận chưa ký hoặc đã lệch diff mà không kiểm chứng `snapshot_digest` trực tiếp hay `repo_identity`; `/teamwork` có thể phát trạng thái điều phối trước khi từ chối đường dẫn chồng lấn hoặc thoát khỏi thư mục gốc; `/manual` và `/debug` có thể vượt qua im lặng khi thiếu đầu vào, đọc nhầm byte ZIP của `.xlsx`, gán nhãn sai lỗi đơn lẻ thành lỗi tất định hoặc gặp JUnit XML sai định dạng.
3. **Khoảng trống ở bộ định tuyến, trình xác thực và đóng gói:** Định tuyến miền làm đói các miền thứ cấp và bỏ sót phân loại `06-healing-and-resilience`; `validate_skills_schema.py` tự chuyển về manifest 57 skill khi trỏ vào `.agent/skills` hoặc thư mục rỗng; bản checkout nông trên CI bỏ sót kiểm thử tác động `base..head`; các gói npm và Python wheel thiếu tệp `.windsurf/workflows/*.md`.

---

## 2. Các quyết định kiến trúc

### 2.1 Quyền sở hữu workspace trước phiên và phân giải thư mục gốc client theo nguyên tắc đóng lỗi

- `tools/design/dag_self_healer.py` chụp `WorkspaceBaseline` (`WorkspaceEntrySnapshot` gồm SHA-256 và trạng thái) trước khi thực thi mốc, ghi nhận tường minh `session_owned_paths`, và hủy thao tác hoàn tác (`aborted_before_write=True`) khi thiếu quyền sở hữu hoặc phát hiện chỉnh sửa đồng thời từ bên ngoài.
- `tools/orchestration/solo_runner.py::resolve_client_git_root` phân giải đúng cấp gốc git của bên gọi (trên cả thư mục con lẫn linked worktree) thay vì `site-packages` khi chạy từ bản cài wheel, và báo lỗi rõ ràng ngoài kho mã nếu đường dẫn tương đối bị nhập nhằng.

### 2.2 Biên nhận HMAC gắn snapshot và các cổng `/ship`, `/teamwork`, `/manual`, `/debug` đóng lỗi

- `tools/orchestration/plan_review_auditor.py` nâng `REVIEW_RECEIPT_VERSION = 2` bổ sung `repo_identity`, `base_sha`, `head_sha` và `snapshot_digest` (bao phủ cả tệp chưa commit, chưa theo dõi, đã xóa, đã stage và diff nhánh) trong khi vẫn đọc tương thích siêu dữ liệu v1.
- `tools/orchestration/workflow_cli.py` và `validate_ship_review_receipt_payload` cưỡng chế xác minh HMAC chỉ đọc và đối khớp `snapshot_digest` trực tiếp trước khi cho `/ship` vượt qua; `/teamwork` chuẩn hóa đường dẫn và kiểm tra ràng buộc chứa trong write-set trước khi tạo worktree hoặc phân phối shard qua broker; `/manual` xác thực đầy đủ đầu vào/pha bắt buộc theo từng chế độ và trích xuất các dòng BRD `.xlsx` qua `openpyxl` có giới hạn (`read_only=True`); `/debug` phân tích JUnit XML nghiêm ngặt bằng `xml.etree.ElementTree` và yêu cầu lịch sử khớp `test_id` (`>= 2` lượt chạy) trước khi kết luận ca kiểm thử mang tính tất định hay flaky.

### 2.3 Tách bạch nghiêm ngặt đầu ra khuyến nghị, đã thực thi và đã xác minh

- `tools/core/skill_router.py` xếp hạng tín hiệu ngữ cảnh đa miền với cơ chế đại diện vòng tròn giữa các miền, mẫu ranh giới token/thư mục và nhánh phân loại `06-healing-and-resilience`.
- `tools/design/super_plan_engine.py` lưu giữ `context_routing`, `signal_sources`, `profile` và `external_research_status` (`PENDING_EXTERNAL_RESEARCH` khi số học liệu cục bộ bằng `0`).
- `tools/orchestration/solo_runner.py::run_domain_verification_adapters` chỉ thực thi các bộ thích ứng cục bộ chỉ đọc có đầu vào tồn tại trên đĩa, giữ lại các công cụ ghi/gọi mạng/thiếu đầu vào ở mức đề xuất có lập luận.
- `tools/orchestration/senior_code_review.py` thống nhất kiểm tra ngoại tuyến qua `multi_model_gateway.is_offline_mode`, phân tích các phát hiện có cấu trúc từ gateway, phân biệt rõ `NOT_RUN` / `OFFLINE_SKIPPED` / `UNAVAILABLE` / `UNPARSEABLE` / `COMPLETED`, đọc `synapse.config.json::planning.critical_paths` theo thành phần đường dẫn, và tách riêng `tool_execution_summary` (`recommended_skills`/`recommended_tools` với `executed_tools` và `verified_outputs`) cùng `provenance_depth`.

### 2.4 Trình xác thực nhận biết bố cục, lịch sử CI và đồng nhất đóng gói toàn diện đa IDE

- `tools/lint/validate_skills_schema.py` và `tools/lint/skill_collision_guard.py` phân biệt bố cục quy trình 1 cấp (`.agent/skills` -> 7 quy trình) với danh mục miền 2 cấp (`skills` -> 57 skill miền) và `.agents/skills` do client quản lý, đóng lỗi rõ ràng trên thư mục rỗng thay vì tự thay thế bằng `skills_manifest.json`.
- `.github/workflows/ci_quality_gates.yml` cấu hình `fetch-depth: 0` kèm `SYNAPSE_BASE_SHA`/`SYNAPSE_HEAD_SHA` đấu nối vào `tools/core/gates/gate_07_infer_linter.py::collect_impact_diff_files`.
- `package.json`, `pyproject.toml` và `tools/core/setup_project.py` đóng gói và triển khai lũy đẳng toàn bộ 7 `.agent/skills`, 7 `.claude/commands` và 7 `.windsurf/workflows` trên cả gói npm tarball lẫn Python wheel mà vẫn bảo toàn các tệp tùy biến của người dùng.

---

## 3. Hệ quả

- **Tích cực:** Các bản checkout đang có thay đổi dở không bao giờ bị cơ chế hoàn tác tự động ghi đè; biên nhận cũ hoặc bị chỉnh sửa không thể qua mặt `/ship`; phản hồi không phân tích được từ LLM chéo hay đầu vào rỗng không bao giờ tạo kết quả đạt giả; cả hai kênh phân phối client đều cung cấp đầy đủ độ tương đương quy trình trên cả 3 IDE.
- **Đánh đổi:** Ràng buộc snapshot v2 nghiêm ngặt yêu cầu chạy lại `/review` sau khi chỉnh sửa tệp được theo dõi hoặc chưa theo dõi trước khi `/ship` thành công; kiểm thử tác động trên CI sẽ chặn lại nếu không phân giải được `SYNAPSE_BASE_SHA` tường minh trong bản clone nông trừ khi chủ động bật `SYNAPSE_IMPACT_SMOKE=1`.
