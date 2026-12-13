## Phân tích phạm vi ảnh hưởng bằng đồ thị AST (Graphify)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Đánh giá phạm vi ảnh hưởng (blast radius) của thay đổi mã nguồn qua đồ thị phụ thuộc AST (`graphify-out/graph.json`), chọn đúng các test case bị tác động sau khi sửa Page Class/helper thay vì chạy mù cả kho test.
- **Phạm vi:** Nhóm `08-code-quality` cho phân tích phụ thuộc, phát hiện god node và thu hẹp phạm vi chạy test trên CI.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không chạy toàn bộ kho regression một cách mù quáng khi thay đổi chỉ chạm vào một lớp lá cô lập.
  - Không chỉnh sửa thủ công file `graph.json`; luôn đồng bộ lại bằng `graphify update .`.
  - Không chỉ dựa vào grep AST cho những luồng có caller động (plugin, dependency injection, reflection, config/scheduler).
- **Phân tách với kỹ năng lân cận:** `repo-quality-audit` kiểm toán tổng thể cả repo; `senior-code-review` review chi tiết diff PR; kỹ năng này tính toán đồ thị phụ thuộc và danh sách test chịu ảnh hưởng.

### 3. Quy trình thực thi

#### Lệnh phân tích tác động & tra cứu đồ thị

```bash
# Kiểm tra tác động khi sửa 1 Page Class cụ thể
synapse impact -f examples/playwright-crm-suite/pages/CustomerPage.ts

# Tự động phân tích các file vừa sửa trong git diff
synapse impact --git-diff
synapse impact --git-diff --json

# Tra cứu mối liên hệ trên đồ thị Graphify
graphify explain "CustomerPage"
graphify path "CustomerPage" "BasePage"
graphify update .
```

Các báo cáo trực quan nằm tại `graphify-out/graph.html`, `graphify-out/Agent-Skill-callflow.html` và `graphify-out/GRAPH_REPORT.md`.

#### Một bất biến an toàn & Thang chứng minh 5 bậc

Grep AST không nhìn thấy hợp đồng JSON, schema DB, wire format, feature flag hay thứ tự teardown. Với mọi thay đổi có rủi ro:
1. **Gọi tên 1 bất biến an toàn cốt lõi:** Ví dụ *"hàm dọn dẹp này chỉ xóa các mục cache đã hết hạn"*.
2. **Đẩy mức chứng minh lên tối thiểu Bậc 4** thay vì dừng ở suy luận trên giấy:
   - *Bậc 1:* Khẳng định bằng lời (chưa đủ).
   - *Bậc 2:* Trích dẫn chính xác `file:line`.
   - *Bậc 3:* Lần từng bước nhánh lỗi để chứng minh không chạm tới.
   - *Bậc 4:* Chạy script/test nhỏ gọi trực tiếp code thật và kiểm chứng fail ồn ào nếu sai.
   - *Bậc 5:* Xác minh trực tiếp trong ứng dụng đang chạy.
3. **Kiểm tra riêng caller động:** Soi thêm nơi đăng ký plugin, DI, reflection hoặc scheduler; nếu không giải được cạnh động thì mở rộng phạm vi chạy sang integration suite của phân hệ đó và ghi rõ độ bất định trong báo cáo bàn giao.

### 4. Tiêu chí nghiệm thu (DoD)

1. `graphify-out/graph.json` tồn tại, hợp lệ JSON và khớp trạng thái workspace hiện tại.
2. Báo cáo liệt kê rõ caller đã xác minh, đường gọi động chưa giải được và phạm vi test mở rộng tương ứng.
3. Lệnh `synapse impact` thoát mã `0`.

### 5. Bàn giao

- **Đầu ra:** Danh sách JSON các file test chịu ảnh hưởng, báo cáo blast radius và đồ thị kiến thức đã cập nhật.
- **Bước tiếp theo:** `test-runner` / `quality-gatekeeper`.
