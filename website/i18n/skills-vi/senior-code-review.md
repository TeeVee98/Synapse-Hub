## Review code & Pull Request chuẩn Senior

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT (chuyển thể từ `ponytail-review`, `simplify` và `poteto/how`).

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Review Pull Request, soi `git diff` hoặc kiểm tra commit trước khi merge theo 6 trụ cột (Logic, Bảo mật, Đồng thời, Test Coverage, Hiệu năng, Tinh gọn) cùng 4 góc nhìn dọn gọn (`simplify`).
- **Phạm vi:** Các quy trình thuộc nhóm `08-code-quality` liên quan tới `senior-code-review`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không bao giờ duyệt code còn test pass ảo, nuốt exception hay sleep cứng.
  - Không soi mói tiểu tiết format mà linter tự động đã xử lý.
  - Không review mù chỉ nhìn mấy dòng diff mà bỏ qua caller và phạm vi ảnh hưởng xung quanh.
- **Phân tách với kỹ năng lân cận:** `repo-quality-audit` kiểm toán tổng thể cả repo; kỹ năng này tập trung review sắc bén trên diff/PR đang mở.

### 3. Quy trình thực thi

Thứ tự ưu tiên: **Đúng đắn → An toàn → Chịu tải → Kiểm thử → Tốc độ → Tinh gọn**.

#### Đọc vượt ra ngoài diff trước khi nhận xét
- Đọc toàn bộ caller của hàm hoặc phương thức Page Class vừa thay đổi, các dịch vụ bị gọi tới và bộ test/fixture đi kèm.
- Lần theo luồng dữ liệu thật: input vào từ đâu, validate ở đâu, lưu trạng thái ở đâu và trả ra gì.

#### 6 trụ cột review chính
1. **Bug & Edge cases:** Sai tính toán, tập rỗng, lệch múi giờ, vỡ chữ ký làm gãy caller, sửa ở 1 caller nhưng quên hàm gốc dùng chung.
2. **Rủi ro & Bảo mật:** SQL/Command/Path injection, secret viết cứng, thiếu validate ở biên tin cậy, nuốt lỗi gây mất dữ liệu.
3. **Đồng thời & Chịu tải:** Race condition (check-then-act không lock), rò rỉ bộ nhớ/cache phình mãi, vòng lặp `O(n^2)` / N+1 query, sleep cứng chặn event loop.
4. **Thiếu kiểm thử:** Nhánh logic phức tạp / thanh toán / phân quyền chưa có test fail khi logic sai; sửa bug nhưng thiếu bằng chứng test tái hiện (RED → GREEN).
5. **Tốc độ & Độ trễ:** I/O đồng bộ thừa, gọi lặp lại cùng 1 API trong vòng lặp.
6. **Tinh gọn & Chống test rác:** Xóa code chết, ưu tiên dùng lại helper/stdlib, loại bỏ test chỉ assert trên mock hoặc nhét cờ chỉ để phục vụ test vào Page Class; kiểm tra văn phong commit/tài liệu bằng `tools/lint/humanize_linter.py`.

#### Mô hình dọn gọn 4 góc nhìn (`simplify`)

| Góc nhìn | Câu hỏi kiểm tra | Hành động |
| :--- | :--- | :--- |
| **1. Tái sử dụng (Reuse)** | Codebase đã có helper/mẫu này chưa? | Gọi lại helper hoặc phương thức `BasePage` có sẵn thay vì viết mới |
| **2. Đơn giản hóa (Simplification)** | Có thể diễn đạt ít tầng hơn không? | Bỏ trạng thái thừa suy diễn được, giảm lồng nhau sâu, xóa copy-paste |
| **3. Hiệu quả (Efficiency)** | Có thao tác dư hoặc giữ bộ nhớ thừa không? | Chạy song song tác vụ độc lập, tránh closure giữ nguyên scope lớn gây leak |
| **4. Đúng tầng (Altitude)** | Đã sửa đúng gốc hay mới dán băng cá nhân? | Sửa ở cơ chế nền thay vì đắp thêm `if/else` ngoại lệ lên hạ tầng dùng chung |

#### Định dạng nhận xét bắt buộc (có kịch bản hỏng cụ thể)
```markdown
#### [Must fix | Should fix | Nice to have] <Tiêu đề vấn đề> (`<file>:<line>`)
- **Đoạn code liên quan:** <1 câu ngắn mô tả đoạn vừa chạm>
- **Vấn đề:** <Input hoặc kịch bản cụ thể làm phát sinh lỗi>
- **Cách sửa:** <Diff nhỏ nhất nhưng trọn vẹn để xử lý>
- **Hậu quả nếu bỏ qua:** <Điều gì sẽ gãy trên CI hoặc production>
```

Khi tổng hợp ý kiến kiến trúc phức tạp, phân loại rõ theo 4 mức: **Act on** (cần sửa ngay) · **Consider** (cân nhắc đánh đổi) · **Noted** (ghi nhận ưu tiên thấp) · **Dismissed** (không phù hợp ngữ cảnh).

#### Lệnh CLI chạy review tự động
```bash
python3 tools/orchestration/senior_code_review.py
python3 tools/orchestration/senior_code_review.py --staged
python3 tools/orchestration/senior_code_review.py --branch main --output-md REVIEW_REPORT.md
```

> **Chế độ Client (`SYNAPSE_MODE=client`):** Dùng `npx @teevee98/synapse-hub verify` hoặc runner gốc của dự án thay cho `./tools/`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Đánh giá đủ 6 trụ cột và 4 góc nhìn `simplify`.
2. Xác nhận 0 locator thô trong script test và 0 rò rỉ secret.
3. Mọi nhận xét đều gắn `file:line`, kịch bản fail cụ thể và hướng sửa rõ ràng.

### 5. Bàn giao

- **Đầu ra:** Báo cáo review xếp theo mức độ (`Must fix` / `Should fix` / `Nice to have`) kèm gợi ý diff cụ thể.
- **Bước tiếp theo:** `quality-gatekeeper`.
