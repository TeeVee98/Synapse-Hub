## Thang ưu tiên tái sử dụng 7 bậc (Lean Code Ladder)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT (chuyển thể từ `ponytail` và `andrej-karpathy-skills`, MIT License).

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Trước khi viết thêm helper mới, thêm phương thức Page Class, cài thêm thư viện hay mở rộng bất kỳ đoạn code nào — áp dụng thang 7 bậc để tạo ra thay đổi nhỏ nhất nhưng hoàn chỉnh trọn vẹn.
- **Phạm vi:** Nhóm `08-code-quality` liên quan tới `lean-code-ladder`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không tạo wrapper dự phòng, cờ tùy chọn không ai hỏi hay lớp trừu tượng "để dành sau này" (YAGNI).
  - Không nhảy cóc các bậc dưới của thang 7 bậc (luôn tìm trong codebase và thư viện chuẩn trước).
  - **Không bao giờ cắt giảm an toàn để đổi lấy code ngắn:** luôn giữ nguyên validate ở ranh giới tin cậy, xử lý lỗi chống mất dữ liệu, kiểm tra bảo mật, accessibility và mọi thứ người dùng yêu cầu rõ.

### 3. Quy trình thực thi

#### Thang ưu tiên 7 bậc (dừng ở bậc đầu tiên giải quyết trọn vẹn bài toán)

| Bậc | Câu hỏi tự kiểm tra | Hành động |
|:---:|---|---|
| **0** | Có thực sự cần viết không? | Bỏ mọi tính năng/option không được yêu cầu và nêu rõ trong 1 dòng |
| **1** | Codebase đã có sẵn chưa? | Đã có helper, Page Class hay fixture sẵn thì gọi lại đúng kiểu code xung quanh |
| **2** | Thư viện chuẩn (stdlib) làm được không? | Dùng stdlib trừ khi dự án có chuẩn riêng |
| **3** | Framework test hỗ trợ sẵn chưa? | Dùng tính năng gốc (Playwright auto-wait, web-first `expect`) thay vì tự chế |
| **4** | Thư viện đã cài sẵn làm được không? | Dùng sẵn; không cài dependency mới chỉ để đỡ vài dòng |
| **5** | Viết gọn 1 dòng dễ đọc được không? | Nếu đọc liếc qua hiểu ngay thì viết 1 dòng (không viết one-liner khó giải mã) |
| **6** | Code mới tối giản nhất | Viết đúng mức tối thiểu chạy tốt, không thừa |

#### Ví dụ so sánh (Bậc 4 vs Tự chế cồng kềnh)
```typescript
// ❌ Cồng kềnh: tự viết CustomRetryManager 30 dòng với policy class
// ✅ Gọn (Bậc 4 & 5): dùng ngay tùy chọn retry có sẵn của Playwright
// shortcut: fixed retry count of 2; upgrade to exponential backoff if 429 rate limits occur
const response = await page.request.get('/api/v1/health', { maxRetries: 2 });
```

#### 4 nguyên tắc sửa code chính xác (Surgical Principles)
1. **Nghĩ trước khi gõ:** Nêu rõ giả định, rà hết mọi nơi gọi hàm trước khi sửa; chốt gọn **Hợp đồng 3 dòng** (*Mục tiêu / Không làm / Xong khi nào*).
2. **Đơn giản là ưu tiên số 1:** Không thêm lớp bọc dùng đúng 1 lần.
3. **Sửa đúng điểm chạm:** Không tiện tay format lại dòng không liên quan; xóa import/biến dư do chính sửa đổi của mình sinh ra, nhưng không tự ý dọn code cũ ngoài phạm vi nếu không được yêu cầu.
4. **Hoàn chỉnh toàn bộ hành vi:** Nếu đổi chữ ký 1 hàm dùng chung có 2 caller, bắt buộc cập nhật cả 2 caller lẫn test liên quan thay vì vá 1 chỗ hay chế wrapper tương thích thừa.

#### Tự rà trước khi nộp diff
- Mọi dòng đổi trong `git diff` có truy thẳng về yêu cầu người dùng không?
- Nếu có rút gọn có chủ đích, đã gắn comment `shortcut: <giới hạn>, <khi nào cần nâng cấp>` chưa?
- Đã chạy kiểm chứng bằng `python3 tools/lint/infer_linter.py` và `python3 tools/core/test_impact.py --git-diff` (hoặc `agent-qa verify` ở chế độ Client) chưa?

### 4. Tiêu chí nghiệm thu (DoD)

1. Giải pháp dừng đúng bậc thấp nhất trên thang 7 bậc thỏa mãn đủ yêu cầu.
2. Không thêm option thừa, wrapper dùng 1 lần hay sửa lan sang code không liên quan.
3. Mọi điểm đánh đổi đơn giản hóa đều có ghi chú `shortcut:`.

### 5. Bàn giao

- **Đầu ra:** Bản vá tối giản nhưng hoàn chỉnh cả caller + test kèm ghi chú đánh giá thang 7 bậc.
- **Bước tiếp theo:** `orchestrator`.
