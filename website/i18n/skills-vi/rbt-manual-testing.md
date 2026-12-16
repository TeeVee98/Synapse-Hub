## Thiết kế test case thủ công theo rủi ro (AI-RBT)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Thiết kế bộ test case thủ công 6 bước theo phương pháp Risk-Based Testing (RBT), soi điểm mơ hồ Q&A trong tài liệu yêu cầu, lập ma trận truy vết RTM, kiểm tra validation cho 25 kiểu trường nhập liệu, bổ sung kịch bản phi chức năng (double-submit, race condition) và xuất file Excel chuẩn 12/13 cột.
- **Phạm vi:** Các quy trình thuộc nhóm `02-test-design` liên quan tới `rbt-manual-testing`.

### 2. Ranh giới & điều cần tránh

- Không chấm điểm rủi ro cao dàn trải cho mọi chức năng; phải phân tầng rõ theo tác động nghiệp vụ và xác suất lỗi.
- Không viết test case sơ sài thiếu từng bước thao tác, dữ liệu mẫu cụ thể hoặc kết quả mong đợi kiểm chứng được.
- Không bao giờ bỏ qua điều kiện tiên quyết, bước dọn dữ liệu hay bảng `## Ambiguity & Assumptions Log`.
- **Phân tách với kỹ năng lân cận:** `gherkin-to-suite` biên dịch bộ BDD tự động; `rbt-manual-testing` thiết kế bộ test case thủ công theo trọng số rủi ro và xuất Excel.

### 3. Quy trình thực thi

#### Chọn chế độ QUICK hay FULL RBT (chuẩn ISO/IEC/IEEE 29119-2 & 29119-3)

| Chế độ | Khi nào nên dùng | Đặc điểm |
| :--- | :--- | :--- |
| **QUICK Mode** | Một màn hình đơn, form độc lập, cần ra nhanh test case | Quy trình 5 bước có chốt chặn soi điểm mơ hồ, EP/BVA và tiêu chí hoàn thành gọn |
| **FULL RBT Mode** | Luồng nghiệp vụ lớn, BRD nhiều màn hình, phạm vi audit | Quy trình 6 bước đầy đủ gồm bảng Q&A mơ hồ, RTM, chấm điểm RPN và các cổng điều kiện |

#### Chế độ 1: QUICK Mode (5 bước)

1. **Phân tích yêu cầu & ranh giới:** Tách rõ Happy Path, Negative Path, giá trị biên và Edge Case.
2. **Chốt chặn soi điểm mơ hồ (`## Ambiguity & Assumptions Log`):** Liệt kê mọi điểm mập mờ, thiếu giới hạn, chưa rõ câu báo lỗi vào bảng (`ID | Tham chiếu yêu cầu | Điểm mơ hồ | Giả định tạm thời | Tác động/Rủi ro`). Dừng hỏi lại nếu có mâu thuẫn nghiêm trọng.
3. **Kỹ thuật thiết kế test:** Áp dụng phân vùng tương đương (EP), phân tích giá trị biên 2/3 điểm (`Min-1`, `Min`, `Min+1`, `Max-1`, `Max`, `Max+1`), bảng quyết định và chuyển đổi trạng thái.
4. **Checklist 25 kiểu trường tiết kiệm token:** Khi màn hình có <= 8 kiểu trường, chỉ truy vấn đúng rule cần thiết qua `agent-qa checklist --fields <f1,f2> --invariants <invs>` (thêm `--invariants payment-ui-latency` cho luồng thanh toán). Mỗi quy tắc validate tách thành 1 TC riêng để dễ trace.
5. **Xuất bảng chuẩn ISO 29119-3 (12/13 cột):** Bảo đảm tối thiểu có >= 1 Happy, >= 1 Negative, >= 1 Boundary/Whitespace kèm cột metadata automation (`Automatable`, `Auto Type`, `@Tags`).

#### Chế độ 2: FULL RBT Mode (6 bước tuần tự)

1. **Bước 1 — Khung ngữ cảnh:** Chốt mục tiêu hệ thống, vai trò người dùng, chuẩn áp dụng và phạm vi MVP hay Full.
2. **Bước 2 — Phân tích & Q&A điểm mơ hồ:** Vẽ luồng chính/phụ/ngoại lệ; nếu có OpenAPI spec thì đối chiếu `minLength`, `maxLength`, `pattern`, `enum`, `required` qua `agent-qa review-spec` hoặc `spec_reconciler.py`. Tạm dừng hỏi BA/Dev nếu có gap chặn thiết kế.
3. **Bước 3 — Phân rã hệ thống:** Tách Module → Sub-module → Component và ranh giới dữ liệu dùng chung.
4. **Bước 4 — Ma trận RTM & soát thiếu phủ:** Gắn mọi `REQ-xxx` / `AC-xxx` với kịch bản tương ứng, không để sót yêu cầu mồ côi.
5. **Bước 5 — Viết TC theo trọng số rủi ro:**
   - Chấm mức rủi ro (`High`: thanh toán/doanh thu/phân quyền/mất dữ liệu; `Medium`: CRUD/tìm kiếm/lọc; `Low`: giao diện phụ) và tính `RPN = Xác suất x Tác động`.
   - Kích hoạt thêm bảng **Concurrency/Race**, **Decision/State/Pairwise** và **Toàn vẹn dữ liệu** khi luồng có giao dịch hoặc trạng thái phức tạp.
6. **Bước 6 — Ánh xạ mẫu, xuất Excel & kiểm định chất lượng:**
   - Xuất file `.xlsx` đẹp bằng `agent-qa export-excel`, chạy bộ linter 3 tầng và cổng TMMi Level 3+ (`agent-qa tmmi --gate-level 3`).

#### Khác biệt chế độ Client vs Hub
- **Client Mode (`SYNAPSE_MODE=client`):** Dùng `agent-qa checklist`, `agent-qa export-excel`, `agent-qa tmmi` hoặc `npx @teevee98/synapse-hub ...`.
- **Hub Mode (`SYNAPSE_MODE=hub`):** Dùng trực tiếp `tools/manual/checklist_query.py`, `tools/lint/manual_tc_linter.py`, `tools/api/spec_reconciler.py`.

#### Chuẩn hóa 2026 (ISTQB CT-GenAI & ISO/IEC 29119-11)
- Khi đánh giá rủi ro cho tính năng có hỗ trợ AI hoặc AI tạo sinh, mở rộng chiều rủi ro RBT theo **ISTQB CT-GenAI** và **ISO/IEC 29119-11** để bao phủ ảo giác/từ chối trả lời (hallucination/abstention), tiêm prompt (prompt injection), rò rỉ dữ liệu riêng tư và độ biến thiên đầu ra không tất định.

### 4. Tiêu chí nghiệm thu (DoD)

1. Mọi test case đều gắn `REQ-xxx` / `AC-xxx` trong bảng 12/13 cột và có điểm `RPN` rõ ràng.
2. Mỗi bước có precondition, dữ liệu mẫu cụ thể và kết quả mong đợi đo lường được.
3. Luôn kèm bảng `## Ambiguity & Assumptions Log` ở cả hai chế độ QUICK và FULL.
4. Tuân thủ tỷ lệ vàng (40% Happy / 40% Negative / 20% Bảo mật & Chịu lỗi), ISO 29119-2/3 và đạt cổng TMMi Level 3+.
5. Xuất sạch sang Excel (`.xlsx`), CSV hoặc Markdown.

### 5. Bàn giao

- **Đầu ra:** Bộ test case thủ công theo rủi ro (Markdown 12/13 cột + `Ambiguity & Assumptions Log`) và file Excel `.xlsx` sẵn sàng import vào TestRail/Xray.
- **Bước tiếp theo:** `test-designer`.
