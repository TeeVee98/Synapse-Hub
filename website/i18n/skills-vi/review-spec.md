## Soi đặc tả & yêu cầu trước khi viết code (Goldfish Review)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Thẩm định nghiêm ngặt tài liệu đặc tả (BRD/PRD), User Story và file BDD `.feature` với góc nhìn hoàn toàn độc lập không suy diễn (zero-context) trước khi sinh code hoặc thiết kế test.
- **Phạm vi:** Các quy trình thuộc nhóm `02-test-design` liên quan tới `review-spec`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không chấp nhận các Acceptance Criteria mơ hồ, mâu thuẫn hoặc không thể kiểm chứng mà không gắn cờ lỗi.
  - Không tự bịa thêm logic nghiệp vụ ngoài phạm vi tài liệu đã viết.
  - Không bỏ qua phân tích giá trị biên và kịch bản xử lý lỗi.
- **Phân tách với kỹ năng lân cận:**
  - `review-spec`: Soi lỗi mơ hồ và mâu thuẫn trong BRD / User Story / `.feature` trước khi thiết kế test.
  - `rbt-manual-testing`: Thiết kế bộ test case thủ công 12/13 cột và xuất Excel.
  - `manual-qa-and-rtm-bridge`: Chạy chu kỳ test thủ công, log bug và chốt Go/No-Go.

### 3. Quy trình thực thi

Thứ tự đánh giá theo mô hình Elephant-Goldfish: **Ranh giới hệ thống → Dữ liệu động & dọn dẹp → Độ chặt của assertion → Case biên & lỗi → Mục tiêu cài đặt cụ thể**.

#### Lệnh CLI chạy kiểm tra

```bash
python tools/orchestration/goldfish_review.py path/to/spec.md
python tools/orchestration/goldfish_review.py path/to/feature.feature --json
# Chế độ BRD (miễn kiểm tra hook teardown DB và DOM selector):
python tools/orchestration/goldfish_review.py path/to/brd.md --mode brd
# Hoặc gọi qua CLI tổng hợp:
agent-qa review-spec path/to/spec.md
agent-qa review-spec path/to/brd.md --mode brd
```

#### Hai chế độ chấm điểm

| Chế độ | Đối tượng tài liệu | Trọng số 5 trục đánh giá |
| :--- | :--- | :--- |
| **`automation-ready`** (Mặc định) | Spec dùng để sinh Page Class / script test | Hiểu phạm vi (20%), Dữ liệu động & teardown (20%), Độ chặt assertion (25%), Case biên & lỗi (20%), Mục tiêu cài đặt (15%) |
| **`brd`** | Tài liệu nghiệp vụ (BRD / PRD / User Story) | Phạm vi & vai trò (25%), Luật nghiệp vụ (25%), Độ rõ & kiểm chứng được (25%), Biên & ngoại lệ (25%) — **không bắt buộc teardown DB hay DOM selector** |

#### Bước tiền kiểm tra NFR & tính đo lường (ISO 29148 & ISO 25010)
- **Không dùng tính từ mơ hồ:** Gắn cờ ngay các từ kiểu *"nhanh"*, *"mượt"*, *"hợp lý"* và yêu cầu quy đổi ra con số đo được.
- **Đủ 3 nhánh cho mỗi `REQ_ID`:** Luồng chuẩn (Happy), Validate/Lỗi (Negative) và Phục hồi khi sự cố (timeout, rớt mạng, hủy giữa chừng).
- **Có NFR đi kèm cho luồng nhạy cảm:** Với Auth, Thanh toán hoặc tải cao, bắt buộc có chuẩn bảo mật (RBAC, chống IDOR, che PII, rate-limit), ngưỡng SLA (P95 Read/Write, CCU/RPS) và ma trận thiết bị/trình duyệt.

#### Trục điều kiện số 6: Kiểm tra sẵn sàng cho Race Condition (tự kích hoạt)
- **Chỉ bật khi** spec liên quan đến tiền/số dư, tồn kho/voucher giới hạn, nhiều người sửa chung bản ghi, chuyển trạng thái hoặc API có retry.
- Kiểm tra xem spec đã định nghĩa rõ cách xử lý khi **bấm gửi trùng (double-submit)** và khi **2 người cùng cập nhật 1 tài nguyên** (`409 Conflict`, optimistic locking, atomic decrement) chưa. Nếu thiếu, gắn cờ `[CONCURRENCY GAP]` trước khi cho sinh code test.

#### Luồng ra phán quyết
1. Nạp file đặc tả (`.md`, `.feature` hoặc mô tả User Story) và chạy `goldfish_review.py`.
2. Không chỉ nhìn điểm số — luôn tự rà soát các blocker nghiệp vụ còn mở. Ví dụ: điểm đạt 89/100 nhưng spec không nói rõ nếu thanh toán đã trừ tiền mà response bị timeout thì retry ra sao → vẫn phải phán quyết **`BLOCKED`** và hỏi lại chủ yêu cầu.
3. Chỉ cho chuyển sang viết code khi đạt ngưỡng điểm và toàn bộ blocker đã được chốt.

### 4. Tiêu chí nghiệm thu (DoD)

1. Tài liệu được chấm đủ các trục trọng số của chế độ đã chọn, kèm danh sách blocker nghiệp vụ còn mở.
2. Mọi điểm mơ hồ có câu hỏi làm rõ cụ thể và mức rủi ro tương ứng.
3. Đưa ra phán quyết rõ ràng: `APPROVED`, `BLOCKED` hoặc `REVISE`.

### 5. Bàn giao

- **Đầu ra:** Báo cáo kiểm định đặc tả Zero-Context, danh sách câu hỏi làm rõ cho BA/Dev và cảnh báo rủi ro Gherkin.
- **Bước tiếp theo:** `test-designer` / `orchestrator`.
