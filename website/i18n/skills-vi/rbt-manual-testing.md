# RBT Manual Testing (AI-Driven Risk-Based Testing Engine)

> **Ghi nhận tác giả & Bản quyền MIT License:** Synapse Hub là phần mềm nguồn mở được phát triển bởi **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) theo giấy phép MIT License.

---

## 1. Điều kiện Kích hoạt & Phạm vi (Trigger & Activation)

- **Điều khoản kích hoạt:** Quy trình Kiểm thử dựa trên rủi ro toàn diện (AI-RBT) tạo test case thủ công qua 6 giai đoạn, phân tích Q&A làm rõ yêu cầu còn mơ hồ (Ambiguity Q&A), lập Ma trận truy xuất nguồn gốc (Traceability Matrix), Checklist kiểm tra hợp lệ cấp trường dữ liệu (Field-Level Validation Checklist cho 25 loại trường nhập liệu), các kịch bản phi chức năng (Double-Submit, Race Conditions), và định dạng xuất file Excel. Sử dụng khi cần tạo test suite thủ công dựa trên rủi ro và các exploratory charter.
- **Phạm vi kích hoạt:** Các workflow thuộc domain `02-test-design` liên quan đến `rbt-manual-testing`.

---

## 2. Giới hạn Phạm vi & Ranh giới (Non-Goals & Boundary Constraints)

- KHÔNG gán điểm rủi ro cao một cách đồng loạt cho tất cả các tính năng; bắt buộc phải phân hóa dựa trên mức độ tác động kinh doanh (business impact) và khả năng xảy ra (likelihood).
- KHÔNG tạo test suite thủ công mà thiếu các bước thực hiện chi tiết rõ ràng, dữ liệu kiểm thử cụ thể và kết quả mong đợi có thể kiểm chứng được.
- KHÔNG bỏ qua các bước thiết lập/dọn dẹp môi trường (prerequisite setup/teardown) hoặc bảng bắt buộc `## Ambiguity & Assumptions Log`.
- **Ranh giới với Skill liên quan:** `gherkin-to-suite` chịu trách nhiệm biên dịch các test suite BDD tự động; `rbt-manual-testing` tập trung thiết kế test suite thủ công có trọng số rủi ro và xuất ma trận ra file Excel.

---

## 3. Quy trình Thực thi Tuần tự (Ordered Execution Workflow)

### Các chế độ & Điều hướng (Tuân thủ chuẩn ISO/IEC/IEEE 29119-2 & 29119-3)

| Chế độ (Mode) | Khi nào sử dụng | Đặc điểm nhận diện |
| :--- | :--- | :--- |
| **QUICK Mode** | Màn hình đơn, form độc lập, làm mẫu thử nhanh (rapid prototyping) | Pipeline 5 bước với Ambiguity Checkpoint bắt buộc, kỹ thuật EP/BVA và tiêu chí hoàn thành (exit criteria) nhanh gọn |
| **FULL RBT Mode** | Luồng nghiệp vụ doanh nghiệp, tài liệu BRD đa màn hình, phạm vi kiểm toán | Pipeline tuần tự 6 giai đoạn với Ambiguity Q&A, RTM, chấm điểm RPN và các cổng điều kiện (conditional gates) |

- **Trigger kích hoạt QUICK Mode:** `"quick test cases"`, `"generate test cases for registration form"`, các phạm vi nhỏ và độc lập.
- **Trigger kích hoạt FULL RBT Mode:** `"/generate_manual_testcases_rbt"`, `"6-step RBT process"`, `"risk-based test plan"`, các luồng phức tạp liên kết nhiều module.

---

### Chế độ 1: QUICK Mode (Pipeline 5 bước)

1. **Phân tích yêu cầu & Xác định biên (Requirement Analysis & Boundary Mapping):** Phân rã các luồng chức năng thành Luồng chuẩn (Happy Paths), Luồng phủ định (Negative Paths), Điều kiện biên (Boundary Conditions) và Trường hợp ngoại biên (Edge Cases).
2. **Ambiguity Checkpoint & Nhật ký Giả định bắt buộc:** Gắn cờ các điểm chưa rõ, giới hạn còn thiếu, thông báo lỗi chưa xác định và các quy tắc ngầm định vào bảng `## Ambiguity & Assumptions Log` (`ID | Requirement Reference | Ambiguity / Gap | Working Assumption | Impact / Risk`). Tạm dừng ngay nếu có mâu thuẫn nghiêm trọng; ghi nhận các giả định làm việc (working assumptions) cho những khoảng trống không gây tắc nghẽn (non-blocking).
3. **Kỹ thuật thiết kế kiểm thử (Test Design Techniques):** Áp dụng Phân vùng tương đương (EP), BVA 2 giá trị / 3 giá trị (`Min-1`, `Min`, `Min+1`, `Max-1`, `Max`, `Max+1`), Bảng quyết định (Decision Tables) và Chuyển trạng thái (State Transitions).
4. **Kiểm tra 25 loại trường tối ưu Token:** Với <= 8 loại trường, chỉ truy vấn các quy tắc cần thiết qua lệnh `agent-qa checklist --fields <f1,f2> --invariants <invs>` (thêm `--invariants payment-ui-latency` đối với luồng thanh toán/checkout). Chỉ tải [references/field_validation_checklist.md](references/field_validation_checklist.md) khi có > 8 loại trường hoặc khi có yêu cầu kiểm toán toàn diện. Tách biệt kiểm tra của từng trường thành từng TC riêng lẻ.
5. **Bảng chuẩn ISO 29119-3 & Tiêu chí hoàn thành (Exit Criteria):** Tuân thủ [manual_testing_rules.md](../../../playbooks/testing/manual/manual_testing_rules.md), [checkout walkthrough](examples/checkout_rbt_manual_suite.md) (chuẩn 13 cột có `REQ ID` tường minh), và [regression fixture](examples/checkout_rbt_manual_testcases.md) (chuẩn 12 cột cũ). Yêu cầu tối thiểu >= 1 Happy, >= 1 Negative, và >= 1 Boundary/Whitespace TC kèm siêu dữ liệu tự động hóa (`Automatable`, `Auto Type`, `@Tags`).

---

### Chế độ 2: FULL RBT (Pipeline tuần tự 6 giai đoạn)

1. **Giai đoạn 1 — Bối cảnh & Định hình (Context & Framing):** Thống nhất mục tiêu hệ thống, chân dung người dùng (personas), tiêu chuẩn kỹ thuật, và phạm vi phát hành (MVP vs Bản đầy đủ).
2. **Giai đoạn 2 — Phân tích & Ambiguity Q&A:** Lập bản đồ Happy/Alternate/Exception paths. Khi có đặc tả OpenAPI, thực hiện đối soát các ràng buộc (`minLength`, `maxLength`, `pattern`, `enum`, `required`) qua `agent-qa review-spec` hoặc Hub `spec_reconciler.py`. Xuất bảng câu hỏi đánh số `Q1..Qn` và tạm dừng tại Checkpoint nếu tồn tại lỗ hổng nghiêm trọng cần làm rõ.
3. **Giai đoạn 3 — Phân rã hệ thống (System Decomposition):** Phân tích chi tiết theo cấu trúc Modules -> Sub-modules -> Components và ranh giới quản lý trạng thái chia sẻ (shared state).
4. **Giai đoạn 4 — RTM & Phân tích khoảng trống (Gap Analysis):** Liên kết từng `REQ-xxx`/`AC-xxx` với các kịch bản kiểm thử, loại bỏ triệt để các yêu cầu mồ côi (orphan) hoặc chưa được bao phủ.
5. **Giai đoạn 5 — Viết Test Case theo trọng số rủi ro & Cổng điều kiện:**
   - Gán `Risk Level` định tính (`High`: doanh thu/thanh toán/xác thực/mất dữ liệu; `Medium`: CRUD/tìm kiếm/bộ lọc; `Low`: giao diện thẩm mỹ/tooltips) và chỉ số định lượng `RPN = Xác suất (Probability) x Mức độ ảnh hưởng (Impact)` trong ma trận rủi ro.
   - Kích hoạt có điều kiện **Ma trận Đồng thời/Tranh chấp (Concurrency/Race Matrix)**, **Bảng Quyết định/Trạng thái/Pairwise theo chuẩn ISTQB**, và **Checklist toàn vẹn dữ liệu** từ [references/field-validation-25.md](references/field-validation-25.md) khi xuất hiện logic giao dịch, đa điều kiện hoặc phụ thuộc trạng thái.
6. **Giai đoạn 6 — Ánh xạ Template, Xuất Excel & Độ tin cậy Không cần rà soát (Zero-Review Trust):**
   - Áp dụng đặc tả bảng 12/13 cột theo ISO 29119-3, xuất file `.xlsx` có định dạng chuyên nghiệp (`agent-qa export-excel`), Cổng Linter Triple-Filter, kiểm tra Auto-Sanity, và cổng chất lượng TMMi Level 3+ (`agent-qa tmmi --gate-level 3`) được quy định trong [references/field-validation-25.md](references/field-validation-25.md).
   - **Cổng Rà soát Nhân bản hóa 2 Lượt bắt buộc (2-Pass Humanize Deliverable Gate):** Trên mọi sản phẩm bàn giao TC định dạng `.md`, `.docx`, hoặc `.xlsx`, tự động chạy `python3 tools/lint/humanize_linter.py --file <deliverable> --min-severity warning --lang auto` (Lượt 1), viết lại bất kỳ nội dung sáo rỗng do AI sinh ra (AI slop) hoặc văn phong QA mơ hồ bị gắn cờ, sau đó chạy lại để tự kiểm tra (Lượt 2) trước khi chính thức bàn giao.

---

### Phân biệt Chế độ Vận hành (Client-Project vs Hub-Internal)

- **Chế độ Client-Project (`SYNAPSE_MODE=client`, mặc định):** Sử dụng các CLI command `agent-qa checklist`, `agent-qa export-excel`, `agent-qa tmmi`, hoặc `npx @teevee98/synapse-hub ...` (tuyệt đối không gọi trực tiếp `./tools/`).
- **Chế độ Hub-Internal (`SYNAPSE_MODE=hub`):** Thực thi trực tiếp các script chuẩn trong subpackage (`python3 tools/manual/checklist_query.py`, `python3 tools/lint/manual_tc_linter.py`, `python3 tools/api/spec_reconciler.py`).

---

### Chuẩn hóa theo Tiêu chuẩn 2026 (ISTQB CT-GenAI & ISO/IEC 29119-11)
- Khi đánh giá rủi ro cho các tính năng tích hợp AI hoặc Generative AI, mở rộng các chiều phân tích rủi ro của RBT theo **ISTQB CT-GenAI** và **ISO/IEC 29119-11** để kiểm soát các vấn đề ảo giác/từ chối phản hồi (hallucination/abstention), prompt injection, rò rỉ dữ liệu riêng tư, và sự sai lệch đầu ra do tính bất định (non-deterministic output variance).

## 4. Điểm Kiểm chứng & Tiêu chí Hoàn thành (DoD)

1. Mọi test case đều phải ánh xạ tới một ID yêu cầu (`REQ-xxx`/`AC-xxx`) trong hợp đồng bảng 12/13 cột và có điểm số `RPN` định lượng trong ma trận rủi ro.
2. Các bước thực hiện phải bao gồm tiền điều kiện cụ thể, dữ liệu kiểm thử thực tế và kết quả mong đợi có tính xác định tuyệt đối (không chấp nhận kết quả mơ hồ).
3. Sản phẩm bàn giao bắt buộc phải chứa bảng `## Ambiguity & Assumptions Log` áp dụng cho cả hai chế độ QUICK và FULL.
4. Tuân thủ chuẩn ISO/IEC/IEEE 29119-2/3, Tỷ lệ Vàng (40% Happy / 40% Negative / 20% Security & Resilience), và đạt chuẩn TMMi Level 3+ (`agent-qa tmmi --gate-level 3`).
5. Xuất trơn tru sang định dạng Excel định dạng chuẩn (`.xlsx`), CSV, hoặc Markdown.
6. Mọi sản phẩm bàn giao định dạng `.md`, `.docx`, và `.xlsx` đều phải vượt qua Cổng rà soát 2 Lượt `humanize_linter.py --file <deliverable> --min-severity warning --lang auto` (Lượt 1 -> Sửa lỗi -> Lượt 2 tái kiểm tra).

---

## 5. Giao thức Bàn giao (Handoff Protocol)

- **Sản phẩm bàn giao:** Test suite thủ công dựa trên rủi ro (định dạng bảng 12/13 cột theo chuẩn ISO 29119-3 + bảng `## Ambiguity & Assumptions Log`) và file bảng tính `.xlsx` được định dạng hoàn chỉnh.
- **Subagent tiếp nhận:** `test-designer`
- **Định dạng đầu ra:** Ma trận kiểm thử Markdown 12/13 cột theo ISO 29119-3, file xuất TestRail/Xray định dạng `.xlsx`, và log truy xuất rủi ro gắn liền chỉ số RPN.
