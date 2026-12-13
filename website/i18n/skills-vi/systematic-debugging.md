## Debug có hệ thống qua 4 pha (Systematic Debugging)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT (chuyển thể từ `superpowers/systematic-debugging`, MIT License).

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Khi test fail bất ngờ, xuất hiện bug chưa rõ nguyên nhân, hoặc đã thử vá một lần nhưng vẫn lỗi và dễ rơi vào bẫy đoán mò.
- **Phạm vi:** Nhóm `06-healing-and-resilience` cho mọi lỗi logic, test và cấu hình.

### 2. Ranh giới & điều cần tránh

- **Nguyên tắc sắt:** **KHÔNG ĐỀ XUẤT BẢN SỬA KHI CHƯA ĐIỀU TRA XONG NGUYÊN NHÂN GỐC.**
- **Không được làm:**
  - Không sửa nhiều thứ cùng lúc theo kiểu "đổi thử vài chỗ xem có hết không".
  - Không đụng vào file ngoài phạm vi hay viết đường vòng để ép test pass.
- **Phân tách với kỹ năng lân cận:** `failure-autopsy-and-healing` tự động phân tích JUnit/locator; `flaky-test-sentinel-and-quarantine` chấm điểm test chập chờn; kỹ năng này là kỷ luật điều tra nguyên nhân gốc 4 pha trước khi đụng tay sửa code.

### 3. Quy trình thực thi (4 pha bắt buộc)

#### Pha 1: Điều tra nguyên nhân gốc (trước mọi chỉnh sửa)
1. **Đọc trọn vẹn thông báo lỗi** — stack trace, số dòng và mã lỗi thường chỉ thẳng nguyên nhân.
2. **Tái hiện ổn định** — từng bước chính xác. Nếu không tái hiện được đều đặn thì đo thêm bằng `tools/lint/flaky_detector.py`, không đoán mò.
3. **Xem thay đổi gần nhất** — `git diff`, commit mới, dependency hoặc cấu hình vừa đổi.
4. **Đặt mốc quan sát ở biên từng tầng** (CI → build → run; API → service → DB) để biết chính xác tầng nào bị gãy.
5. **Lần ngược dòng dữ liệu:** Giá trị sai sinh ra từ đâu thì sửa đúng ở nguồn, không đắp vá ở chỗ hiện triệu chứng.

#### Pha 2: So sánh mẫu đang chạy đúng
- Tìm một luồng tương tự đang chạy xanh trong cùng codebase và liệt kê từng điểm khác biệt dù nhỏ nhất.

#### Pha 3: Đặt đúng 1 giả thuyết & kiểm chứng tối giản
- Phát biểu rõ: *"X là nguyên nhân gốc vì Y."*
- Thử thay đổi nhỏ nhất để kiểm chứng **1 biến số tại một thời điểm**. Sai thì loại bỏ và lập giả thuyết mới, không chồng vá nối tiếp.

#### Pha 4: Sửa gọn & ngắt mạch an toàn (Circuit Breaker)
1. **Viết test tái hiện lỗi trước (RED)** theo `test-driven-development`.
2. **Sửa đúng 1 chỗ tại nguyên nhân gốc** — không tiện tay refactor ngoài lề.
3. **Kiểm chứng lại toàn bộ suite** theo `verification-before-completion`.
4. **Ngắt mạch sau 2 lần thất bại trên cùng mục tiêu (`circuit_breaker.max_fix_attempts = 2`):** Nếu đã thử sửa 2 lần liên tiếp trên cùng 1 locator/hàm mà vẫn lỗi, **dừng ngay**, rollback đúng phạm vi file đã đụng và báo cáo lên người dùng thay vì lao vào lần vá mù thứ 3.
5. **Leo thang kiến trúc:** Nếu 3 giả thuyết ở các tầng khác nhau liên tiếp thất bại — hoặc sửa chỗ này lại lộ bug ở tầng khác — dừng vá và rà lại kiến trúc với người dùng.

#### Thang xóa triệt để lỗi lặp lại
Khi cùng một kiểu lỗi xảy ra từ 2 lần trở lên, luôn ưu tiên chặn ở tầng cao nhất có thể:
1. **Kiến trúc** (mỗi trạng thái 1 chủ sở hữu, xóa mẫu cũ dễ copy nhầm) → 2. **Kiểu dữ liệu / Schema** → 3. **Linter / Gate tự động** → 4. **Test hành vi** → 5. **Tài liệu / Rule** (giải pháp cuối cùng).

#### Chuỗi công cụ hỗ trợ trên Hub
- `python3 tools/report/pinpoint_failure.py` — trích nhanh dòng lỗi & stack trace từ JUnit XML.
- `python3 tools/core/cache_resolver.py query "<error>"` — tra cứu lỗi đã từng giải quyết (0 token).
- `python3 tools/lint/flaky_detector.py` — tách test flaky khỏi lỗi thật.
- `python3 tools/report/bug_reporter.py` — sinh bug ticket kèm phân tích nguyên nhân gốc.

> **Chế độ Client (`SYNAPSE_MODE=client`):** Dùng runner gốc của dự án hoặc `npx @teevee98/synapse-hub verify` thay cho `./tools/`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Pha 1 xác định chính xác tác nhân và dòng code gây lỗi.
2. Mỗi giả thuyết được kiểm chứng độc lập với thay đổi tối giản.
3. Test tái hiện chuyển từ đỏ sang xanh và không gây hồi quy cho phần còn lại.

### 5. Bàn giao

- **Đầu ra:** Nhật ký điều tra 4 pha, test tái hiện tối giản và diff bản vá đã kiểm chứng.
- **Bước tiếp theo:** `failure-analyst` / `pom-crafter`.
