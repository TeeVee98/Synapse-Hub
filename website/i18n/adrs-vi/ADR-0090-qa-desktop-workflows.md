<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0090: Bàn làm việc Desktop QA/QC của Synapse (Nhánh B — Bộ chuyển đổi quy trình gọn nhẹ)

- **Trạng thái:** Đã chấp nhận triển khai cục bộ theo giai đoạn (nhánh `develop`)
- **Ngày:** 2026-12-23
- **Người quyết định:** Synapse Hub Maintainers (`Thế Vị (@TeeVee98)`)
- **Liên quan:** [ADR-0083](../../../docs/adr/ADR-0083-project-qa-workflow.md), [ADR-0084](../../../docs/adr/ADR-0084-case-evidence-and-release-decisions.md), [ADR-0087](../../../docs/adr/ADR-0087-guided-qa.md), [ADR-0089](../../../docs/adr/ADR-0089-hybrid-synapse-computer-use-engine.md)

## Bối cảnh

Synapse QA (`desktop/`) đã cung cấp giao diện Tauri khóa ngoại tuyến trên kho bằng chứng QA riêng tư (`~/.local/share/m23s-collector`) cùng worker không gian làm việc stdio tách biệt (`desktop/workspace.py`). Để phục vụ kỹ sư Manual QC, Automation QA và QA Lead mà không nhân đôi bộ máy Hub, không làm yếu ranh giới kho ngoại tuyến và không bắt buộc API key/gói đăng ký AI, bàn làm việc cần các bộ chuyển đổi quy trình Desktop gọn nhẹ cho quản lý ca kiểm thử, thực thi, Automation Studio, phân tích lỗi, báo cáo, dự án và cài đặt.

## Quyết định

Áp dụng **Nhánh B: Bộ chuyển đổi quy trình Desktop gọn nhẹ** bên trong shell Tauri sẵn có:

1. **Giữ nguyên kho bằng chứng QA ngoại tuyến (`~/.local/share/m23s-collector`):** Không di chuyển, ghi đè hay sao chép quan sát M23S, `sources.json`, `schedule.json` hoặc `private/review.key`. Dữ liệu biên soạn mới thuộc desktop được lưu trong cơ sở dữ liệu SQLite bổ sung riêng biệt.
2. **Ranh giới thẩm quyền nghiêm ngặt theo mục đích:**
   - **Offline worker (`desktop/service.py`):** quản lý chế độ xem M23S, phân loại review và bản ghi Manual QA dưới `sys.addaudithook(offline)` và macOS `sandbox-exec`.
   - **Workspace worker (`desktop/workspace.py`):** quản lý trò chuyện AI tùy chọn, kỹ năng, tự động hóa trình duyệt, bản nháp ghi hình và xuất Playwright; không có quyền đọc/ghi kho bằng chứng.
   - **Project runner độc lập (`desktop/qc_project.py` + `src-tauri/src/project.rs`):** thực thi dự án đã được người dùng cho phép rõ ràng qua trình thông dịch Hub.
3. **Ưu tiên tái sử dụng Hub:** Ủy quyền cho các mô-đun có thẩm quyền như `qa_guide`, `manual_tc_linter`, `qa_platform`, `qa_execution`, `qa_evidence`, `qa_case`, `qa_diagnosis`, `qa_view`, `qa_issues`, `md_to_xlsx`, `tools/computer_use/*` và `trace_to_pom`.
4. **Duy trì toàn bộ tuyến cũ & giao diện song ngữ:** Giữ nguyên 10 tab hiện có cộng `settings`, mặc định tiếng Anh với song ngữ tiếng Việt đầy đủ, hỗ trợ giao diện sáng/tối và bố cục tối thiểu `840 × 610`.
5. **Hoàn tác & bảo vệ bản nền:** Lưu bản chụp trước mỗi cột mốc cùng patch đảo ngược tại `.synapse/runtime/qc-rollback/M<n>.patch`; không ghi đè các bản cài đặt hiện có và giữ nguyên các lỗi nền ngoài phạm vi theo Nguyên tắc 6.

## Hệ quả

- **Tích cực:** Manual QC có ngay giá trị ngoại tuyến mà không cần API key hay terminal; hơn 324 nghìn bản ghi trong kho cũ được bảo toàn nguyên vẹn; Automation QA dùng chung ca đã duyệt và luồng xuất Playwright đã xác minh.
- **Đánh đổi:** Duy trì riêng 3 worker (offline, workspace, project) làm tăng chi phí kiểm thử hợp đồng chéo ranh giới và đóng gói trên macOS/Windows/Linux.
- **Hoàn tác:** Áp dụng patch ngược `git apply --reverse .synapse/runtime/qc-rollback/M<n>.patch`, tắt các mục bổ sung và mở lại bản cài đặt trước với kho M23S nguyên vẹn.

## Phụ lục sửa lỗi Studio (ứng viên Windows đang đánh giá)

- Ghi bước thủ công đòi hỏi phiên chạy đang mở kèm quan sát/giải trình rõ ràng (mức `pass` bắt buộc có quan sát), an toàn khi gửi lại cùng yêu cầu và bất biến sau khi chốt kết quả.
- Bổ sung định danh build và nguồn gốc có thể null vào nhật ký lượt thử QC riêng; lượt retest thiếu nguồn gốc giữ trạng thái chưa xác định.
- Một dự án/build đã chọn chỉ có một chủ sở hữu UI; xem trước và xuất báo cáo dùng chung mã snapshot mờ, chỉ thành công sau khi tệp mới do người dùng chọn được ghi và đồng bộ.
- Bằng chứng mới dùng lưu trữ có xác thực theo từng lượt thử; phát lại bản ghi giới hạn cho phiên click đã duyệt chưa thay đổi kèm assertion văn bản riêng; quyết định triển khai vẫn tạm hoãn chờ bằng chứng đa nền tảng và pilot ghép cặp.
