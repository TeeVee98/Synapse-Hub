## Biên dịch Gherkin `.feature` sang bộ test (0 token LLM)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Biên dịch các file BDD Gherkin (`.feature`) thành ma trận test case mở rộng, Universal IR và báo cáo phần còn thiếu phủ (`proven-vs-owed`) hoàn toàn không tốn token LLM. Dùng khi đã có sẵn đặc tả BDD hoặc cần rà soát bộ `.feature` trước khi viết code test.
- **Phạm vi:** Các quy trình thuộc nhóm `02-test-design` liên quan tới `gherkin-to-suite`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không viết CSS/XPath selector hay chi tiết cài đặt kỹ thuật vào các bước Given/When/Then trong file `.feature`.
  - Không sinh bộ test khi chưa rà soát đủ acceptance criteria và giá trị biên.
  - Không để câu Given-When-Then mơ hồ, không thể assert được.
- **Phân tách với kỹ năng lân cận:** `review-spec` soi User Story/BRD; `gherkin-to-suite` biên dịch `.feature` sang ma trận/IR (0 token); `clean-pom-crafter` nhận ma trận/IR đó để viết Page Class và script test.

### 3. Quy trình thực thi

#### Luồng biên dịch 4 bước

1. **Đọc Gherkin (`stdlib`):** Parse `Feature`, `Rule`, `Background`, `Scenario Outline`, `Examples`, `Tags`, Doc Strings và Data Tables; hỗ trợ cả Tiếng Anh và Tiếng Việt (khi khai báo `# language: vi`).
2. **Mở rộng `Scenario Outline`:** Mỗi dòng trong bảng `Examples` tạo thành 1 test case cụ thể, thay thế `<param>` xuyên suốt các bước; báo lỗi cứng nếu tên tham số bị gõ sai hoặc không khớp cột.
3. **Ánh xạ sang Universal IR (0 token):** Tự động ánh xạ `navigate/open -> GOTO`, `fill/enter -> FILL`, `click/tap -> CLICK`, `Then + chuỗi ngoặc kép -> ASSERT contains_text`; các câu không khớp mẫu giữ nguyên dưới dạng `CUSTOM_CALL` để không mất ngữ nghĩa.
4. **Kiểm tra lỗ hổng độ phủ (`proven-vs-owed`):** Đánh dấu các scenario thiếu `Then`, thiếu nhánh lỗi (negative) hoặc bảng `Examples` quá mỏng.

#### Lệnh CLI sử dụng

```bash
# Biên dịch 1 file .feature (xuất tóm tắt & kế hoạch Markdown ra stdout)
python tools/transpiler/gherkin_suite.py tests/bdd/checkout.feature

# Biên dịch cả thư mục chứa nhiều file .feature
python tools/transpiler/gherkin_suite.py tests/bdd/

# Xuất JSON report hoặc Universal IR cho omni_transpiler
python tools/transpiler/gherkin_suite.py tests/bdd/ --json
python tools/transpiler/gherkin_suite.py tests/bdd/ --emit-ir

# Gọi qua CLI tổng hợp
agent-qa gherkin tests/bdd/
```

Mã thoát: `0` = biên dịch xong (có thể có cảnh báo gap) · `1` = lỗi cú pháp hoặc thiếu tham số `<param>`.

#### Các quy tắc phát hiện lỗ hổng độ phủ

| Quy tắc | Khi nào báo | Gợi ý khắc phục |
| :--- | :--- | :--- |
| `G1-MISSING_ASSERTION` | Test case không có bước `Then`/assert | Thêm bước kiểm tra kết quả quan sát được |
| `G2-MISSING_NEGATIVE_PATH` | Feature không có scenario lỗi / dữ liệu sai | Thêm ít nhất 1 kịch bản negative |
| `G3-THIN_EXAMPLES` | Bảng `Examples` có ít hơn 2 dòng | Bổ sung giá trị biên & dữ liệu lỗi (rỗng, quá dài, ký tự đặc biệt) |
| *(lỗi cứng)* `<param>` chưa giải được | Cột `Examples` không khớp tên tham số đang dùng | Sửa lỗi chính tả tiêu đề cột hoặc bỏ tham số thừa |

#### Ví dụ cảnh báo gap trong JSON
```json
{
  "gaps": [
    {
      "severity": "WARNING",
      "rule": "G1-MISSING_ASSERTION",
      "target": "TC-001",
      "message": "Case has no Then/assert step - add an observable outcome assertion."
    }
  ]
}
```

#### Phạm vi & giới hạn thực tế
- Hỗ trợ mặc định Tiếng Anh và Tiếng Việt (`# language: vi`).
- Bước ánh xạ sang IR dùng luật từ khóa xác định (không gọi LLM), câu nào ngoài mẫu sẽ chuyển thành `CUSTOM_CALL` và giữ nguyên văn bản gốc.
- Kỹ năng này tạo kế hoạch và IR; việc chạy trên app thật do Playwright/Katalon và `clean-pom-crafter` đảm nhận.

### 4. Tiêu chí nghiệm thu (DoD)

1. Các kịch bản Gherkin viết hoàn toàn bằng ngôn ngữ nghiệp vụ, 0 locator kỹ thuật.
2. Báo cáo bàn giao ghi rõ số lượng `gaps`, số bước `CUSTOM_CALL` và các case còn thiếu assert. Chỉ tuyên bố phủ hoàn toàn khi có kết quả chạy test pass thật.
3. Khung test sinh ra khớp phương thức Clean POM.

### 5. Bàn giao

- **Đầu ra:** Ma trận kịch bản mở rộng từ `.feature`, file Universal IR JSON và báo cáo khoảng trống độ phủ.
- **Bước tiếp theo:** `test-designer` / `pom-crafter`.
