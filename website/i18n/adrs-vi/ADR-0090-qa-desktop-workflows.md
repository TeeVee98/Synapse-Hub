<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0090: Bàn làm việc QA/QC Desktop của Synapse Hub (Nhánh B — Trình điều hợp quy trình làm việc Desktop tinh gọn)

- **Trạng thái (Status):** Đã chấp nhận triển khai cục bộ theo từng giai đoạn trên nhánh `develop`
- **Ngày (Date):** 2026-12-23
- **Người quyết định (Deciders):** Các Trưởng nhóm bảo trì Synapse Hub (`Thế Vị (@TeeVee98)`)
- **Liên quan (Related):** [ADR-0083](ADR-0083-project-qa-workflow.md), [ADR-0084](ADR-0084-case-evidence-and-release-decisions.md), [ADR-0087](ADR-0087-guided-qa.md), [ADR-0089](ADR-0089-hybrid-synapse-computer-use-engine.md)

## Bối cảnh (Context)

Synapse QA (`desktop/`) đã cung cấp một lớp vỏ Tauri bị khóa ngoại tuyến (offline-locked) bao bọc kho chứa QA riêng tư (`~/.local/share/m23s-collector`, đường cơ sở quan sát được ở mức `324,368` quan sát, `679` lô, `74` bản ghi `local_context` được mã hóa, `46,501,888` byte) cộng với một tiến trình công việc stdio không gian làm việc cô lập (`desktop/workspace.py`) để trò chuyện AI tùy chọn, các kỹ năng và tính năng Sử dụng máy tính Chrome hiển thị trực quan (`tools/computer_use/`).

Để phục vụ các kỹ sư Kiểm thử Thủ công (Manual QC) phi kỹ thuật, kỹ sư QA Tự động hóa và Trưởng nhóm QA mà không cần sao chép các công cụ Hub, làm suy yếu ranh giới kho chứa ngoại tuyến, hoặc yêu cầu đăng ký AI/khóa API, bàn làm việc cần có các trình điều hợp quy trình làm việc trên desktop có cấu trúc xuyên suốt Quản lý Kiểm thử (Test Management), Thực thi Kiểm thử (Test Execution), Studio Tự động hóa (Automation Studio), Phân tích Lỗi (Failure Analysis), Báo cáo & Phân tích (Reports & Analytics), Dự án (Projects) và Cài đặt (Settings).

## Quyết định (Decision)

Áp dụng **Nhánh B: Trình điều hợp quy trình làm việc Desktop tinh gọn (Thin Desktop Workflow Adapters)** bên trong lớp vỏ Tauri nguyên bản hiện có:

1. **Bảo tồn nguyên vẹn kho chứa QA ngoại tuyến hiện có (`~/.local/share/m23s-collector`):**
   - Tuyệt đối không di chuyển, ghi đè, điền bù, hoặc nhân bản các quan sát M23S đã nhập, `sources.json`, `schedule.json`, hoặc `private/review.key`.
   - Lưu trữ dữ liệu tác giả do desktop sở hữu mới (dự án cục bộ, yêu cầu được phiên bản hóa, bản sửa đổi trường hợp, bộ kiểm thử, liên kết độ bao phủ, nhật ký chạy thủ công, tệp đính kèm thủ công được mã hóa, và bản nháp lỗi cục bộ) hoàn toàn trong một kho lưu trữ SQLite bổ sung riêng tư (kho chứa nằm cùng cấp với kho lưu trữ chính).
   - Không di chuyển thông tin xác thực và không có thông tin xác thực dạng văn bản thuần túy trong mã nguồn, nhật ký, ảnh chụp màn hình, hoặc báo cáo.
2. **Thực thi các ranh giới thẩm quyền nghiêm ngặt theo mục đích:**
   - **Tiến trình công việc yêu cầu ngoại tuyến (`desktop/service.py`):** sở hữu các góc nhìn M23S cục bộ, phân loại đánh giá, điều khiển trình thu thập dữ liệu, và các bản ghi QA thủ công bổ sung theo `sys.addaudithook(offline)` và lệnh `sandbox-exec (deny network*)` của macOS.
   - **Tiến trình công việc không gian làm việc (`desktop/workspace.py`):** sở hữu tính năng khám phá/trò chuyện nhà cung cấp AI tùy chọn, lựa chọn hướng dẫn kỹ năng, tự động hóa trình duyệt, bản nháp ghi âm và xuất Playwright. Giữ hoàn toàn không có lệnh đọc/ghi kho chứa nào (`view`, `list`, `set`, `project`, `add`, `remove`, `github`, `shell` bị từ chối).
   - **Trình chạy dự án độc lập (`desktop/qc_project.py` + `src-tauri/src/project.rs`):** sở hữu việc lập kế hoạch/thực thi dự án đáng tin cậy được đồng ý rõ ràng thông qua một trình thông dịch Hub không bị đóng băng (non-frozen). Các quyền cấp nguồn báo cáo không bao giờ ngụ ý quyền chạy mã dự án.
3. **Ưu tiên ủy quyền Hub có thẩm quyền theo hướng tái sử dụng:**
   - Tái sử dụng `qa_guide`, `goldfish_review`, `requirement_trace`, `openxml_guard`, `mcp_excel_server`, `manual_tc_linter`, `checklist_query`, `qa_platform`, `qa_execution`, `qa_evidence`, `qa_case`, `qa_history`, `qa_diagnosis`, `qa_view`, `qa_brief`, `qa_issues`, `bug_reporter`, `md_to_xlsx`, `template_excel_exporter`, `tools/computer_use/*`, và `trace_to_pom`.
   - Chỉ viết mã mới dưới dạng các trình điều hợp có kiểu dữ liệu tinh gọn hoặc dành cho nhật ký thực thi thủ công do desktop sở hữu còn thiếu.
4. **Tính liên tục của tất cả các tuyến đường cũ & UX song ngữ:**
   - Bảo tồn tất cả 10 tab hiện có (`dashboard`, `chat`, `computer`, `skills`, `review`, `results`, `reports`, `performance`, `projects`, `sources`) cộng với `settings` xuyên suốt phần điều hướng bàn làm việc QA/QC đã được tái cấu trúc.
   - Mặc định là tiếng Anh (`EN`) với sự đồng nhất về tiếng Việt (`VI`) được duy trì và xác minh trên mọi bản dựng giao diện (UI fixture); giữ nguyên chế độ sáng/tối, điều hướng bàn phím, khả năng quay lại tiêu điểm và bố cục cửa sổ tối thiểu `840 × 610`.
5. **Khôi phục & Bảo vệ đường cơ sở:**
   - Trước mỗi mốc quan trọng (milestone), hãy chụp ảnh trạng thái trước đó (preimage) và duy trì các bản vá delta cột mốc có thể đảo ngược nằm dưới `.synapse/runtime/qc-rollback/M<n>.patch`.
   - Không bao giờ ghi đè lên các gói đã cài đặt hiện có (`~/Applications/Synapse QA.app`, `~/Applications/Synapse QA Desktop.app`, `~/Applications/Synapse QA Preview/Synapse QA.app`). Giao bản xem trước bàn làm việc cuối cùng tới `~/Applications/Synapse QA Workbench/Synapse QA.app`.
   - Để các lỗi tiền tồn tại không liên quan (ví dụ: chuỗi phiên bản `SECURITY.md` `9.1.x`) nằm ngoài phạm vi tính năng theo Bất biến 6.

## Hệ quả (Consequences)

- **Tích cực:** Người dùng Kiểm thử Thủ công nhận được giá trị ngoại tuyến tức thì mà không cần khóa AI hoặc sử dụng dòng lệnh; hơn 324k+ bản ghi kho chứa hiện tại vẫn không bị chạm đến và được cô lập; các kỹ sư tự động hóa chia sẻ cùng các trường hợp đã đánh giá và đường ống xuất Playwright đã được xác minh.
- **Tiêu cực / Đánh đổi:** Việc duy trì các tiến trình công việc ngoại tuyến, không gian làm việc và dự án riêng biệt bổ sung các bài kiểm tra hợp đồng qua ranh giới (cross-boundary contract tests) và các bước kiểm tra đóng gói trên macOS, Windows và Linux.
- **Khôi phục (Rollback):** Áp dụng các bản vá mốc quan trọng ngược (`git apply --reverse .synapse/runtime/qc-rollback/M<n>.patch`), vô hiệu hóa các mục nhập thủ công/dự án/ghi âm bổ sung, và mở lại gói đã cài đặt trước đó với kho chứa M23S không bị chạm đến.


## Phụ lục sửa chữa Studio (Ứng viên Windows đang được đánh giá)

- Các lệnh ghi bước thủ công yêu cầu một lượt chạy đang hoạt động và một quan sát hoặc giải thích rõ ràng. Một trường hợp đạt yêu cầu (pass) cần phải có một quan sát. Việc thử lại một yêu cầu giống hệt nhau là an toàn. Kết quả cuối cùng là không thể thay đổi (immutable).
- Thêm định danh bản dựng và nguồn gốc có thể mang giá trị null (nullable) vào nhật ký thử nghiệm QC riêng biệt. Các lần thử ban đầu có thể kế thừa định danh lần chạy của chúng. Các lần kiểm tra lại thiếu thông tin nguồn gốc sẽ vẫn chưa được giải quyết ngay cả khi ghi chú giống với một dấu mốc bản dựng. Lịch sử tổng hợp và mẫu số theo từng bản dựng có các phạm vi khác nhau.
- Một dự án và bản dựng được chọn có một chủ sở hữu giao diện người dùng duy nhất. Bản xem trước báo cáo và các tệp xuất chia sẻ một ID ảnh chụp màn hình mờ đục (opaque snapshot ID). Việc lưu nguyên bản (native save) chỉ thành công sau khi một tệp mới do người dùng chọn được ghi và đồng bộ hóa. Việc chiếu một báo cáo không cấp bất kỳ khả năng thực thi nào.
- Bằng chứng mới sử dụng bộ lưu trữ được xác thực cho mỗi lần thử. Các byte cũ cần chuyển đổi được phê duyệt riêng với bản sao lưu đã được xác minh. Kế hoạch giảm thiểu hồi quy được ghim trong trạng thái nguyên bản, hết hạn sau năm phút và bị tiêu thụ khi thực thi. Các bản ghi nháp sử dụng trình điều hợp trình duyệt trực tiếp và không truyền đạt bất kỳ thẩm quyền xác minh nào.
- Quyết định áp dụng vẫn đang chờ xử lý. Yêu cầu cài đặt nguyên bản và biên nhận khôi phục cho từng mục tiêu cùng các quan sát thử nghiệm QA thủ công ẩn danh được ghép đôi trước khi khuyến nghị triển khai diện rộng. Không bao giờ suy luận một thử nghiệm thành công từ thời gian chạy fixture hoặc số lượng bài kiểm tra.

Việc xác thực trên Windows sử dụng một cấu hình dùng một lần (disposable profile) và các dự án tổng hợp. Một khe cắm tiến trình công việc duy nhất sẽ tuần tự hóa quyền truy cập kho chứa cục bộ mà không cấp quyền truy cập vào việc thực thi dự án. Trình kết xuất so sánh giá trị băm đã chuẩn bị với biên nhận lưu nguyên bản. Việc phát lại bản ghi bị giới hạn ở một phiên chỉ nhấp chuột, không thay đổi và đã được đánh giá kèm theo một xác nhận văn bản riêng biệt. Trình duyệt mới và bằng chứng đã được xác minh là bắt buộc để xuất. Việc triển khai vẫn bị tạm giữ chờ bằng chứng đa nền tảng và một thử nghiệm được ghép đôi.
