## Kiểm toán sức khỏe toàn diện kho mã nguồn

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT (chuyển thể từ `ponytail-audit` & `ponytail-debt`, MIT License).

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Đánh giá sức khỏe tổng thể cả một repository, soi lỗi tiềm ẩn, lỗ hổng bảo mật, điểm nghẽn hiệu năng, code phình to và lập danh sách ưu tiên trả nợ kỹ thuật.
- **Phạm vi:** Các quy trình thuộc nhóm `08-code-quality` liên quan tới `repo-quality-audit`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không đưa ra báo cáo đếm dòng hời hợt mà không đánh giá kiến trúc và rủi ro thật.
  - Không đọc toàn bộ file khổng lồ vào context LLM; luôn lập bản đồ repo bằng AST trước.
  - Không nêu lỗi chung chung thiếu đường dẫn file và số dòng cụ thể.
- **Phân tách với kỹ năng lân cận:** `senior-code-review` soi từng diff/PR cụ thể; kỹ năng này kiểm toán tổng thể cả repo theo 6 chiều.

### 3. Quy trình thực thi

Thứ tự ưu tiên khi đánh giá: **Đúng đắn (Correctness) → An toàn (Safety) → Khả năng chịu tải (Scale) → Kiểm thử (Tests) → Tốc độ (Speed) → Tinh gọn (Lean)**. Luôn chốt rõ một phán quyết **"Sửa mục này đầu tiên"**.

#### 6 chiều kiểm toán cốt lõi

| Chiều kiểm toán | Trọng tâm soi | Dấu hiệu đỏ (Red Flags) |
|---|---|---|
| **1. Lỗi & Logic** | Edge case, lệch kiểu trả về, xử lý ngoại lệ | Nuốt exception, lỗi null, làm gãy caller |
| **2. Bảo mật & Dữ liệu** | Ranh giới tin cậy, phân quyền, secret | Hardcode token, nguy cơ SQLi/RCE, thiếu sanitize input |
| **3. Đồng thời & Chịu tải** | Tranh chấp tài nguyên, vòng đời bộ nhớ | Race condition, sleep cứng, cache phình vô hạn, quên đóng kết nối DB |
| **4. Thiếu kiểm thử** | Logic nghiệp vụ trọng yếu chưa có test | Nhánh điều kiện phức tạp hoặc parser có 0 assertion |
| **5. Hiệu năng** | Đường dẫn nóng (hot path) | Query thiếu index, gọi API trùng lặp, vòng lặp `O(n^2)` |
| **6. Phình to & Code chết** | Code không nên tồn tại | Dependency không dùng, hàm helper nhân bản, interface chỉ có 1 lớp cài đặt |

#### Cấu trúc báo cáo đầu ra
1. **Tổng quan & phạm vi đã lấy mẫu:** Nêu rõ bối cảnh vận hành, các thư mục đã soi và phần chưa lấy mẫu.
2. **Danh sách phát hiện xếp hạng (tối đa 20 mục rõ nhất):**
   - **Must fix (Chặn release):** Mất dữ liệu, CVE bảo mật, crash chưa bắt lỗi.
   - **Should fix (Độ tin cậy):** Race condition, thiếu regression test, wait flaky.
   - **Nice to have (Dọn dẹp):** Xóa code chết, cắt dependency thừa, gom code trùng.
3. **Phán quyết & ước tính tinh gọn:** Chỉ rõ mục #1 cần sửa ngay, ước lượng số dòng/dependency có thể cắt bỏ và ghi rõ tổng số phát hiện vs số mục hiển thị.

#### Lệnh CLI hỗ trợ kiểm toán & thu hoạch nợ kỹ thuật (`shortcut:`)
```bash
python3 tools/core/analyze_project.py
python3 tools/context/trace_data_flow.py tests/
python3 tools/core/debt_harvester.py --output DEBT_LEDGER.md
python3 tools/core/debt_harvester.py --json
```

### 4. Tiêu chí nghiệm thu (DoD)

1. Đã lập bản đồ kiến trúc/entry point bằng AST trước khi soi chi tiết.
2. Báo cáo ghi rõ phạm vi đã kiểm tra cho Clean POM, coverage, bảo mật và nợ kỹ thuật.
3. Mỗi phát hiện đều có `file:line`, tác động thực tế, bằng chứng và hướng xử lý cụ thể.

### 5. Bàn giao

- **Đầu ra:** Báo cáo sức khỏe kho mã nguồn (`PROJECT_HEALTH_REPORT.md`) và sổ nợ kỹ thuật (`DEBT_LEDGER.md`).
- **Bước tiếp theo:** `orchestrator`.
