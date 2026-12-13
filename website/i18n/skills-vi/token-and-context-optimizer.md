## Tối ưu ngữ cảnh, cắt gọn log & chống trôi context

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Giảm lượng token tiêu thụ trong phiên làm việc dài, lọc bỏ log terminal thừa, chống suy giảm chất lượng suy luận (context rot / Lost-in-the-Middle) và sắp xếp prompt tối ưu KV-cache.
- **Phạm vi:** Các quy trình thuộc nhóm `11-ai-and-prompting` liên quan tới `token-and-context-optimizer`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không đọc nguyên cả file lớn (> 150 dòng) vào context khi chỉ cần grep hoặc đọc theo khoảng dòng.
  - Không đổ nguyên log build/test hàng nghìn dòng từ KRE, Playwright hay Gradle vào hội thoại mà chưa lọc.
  - Không vượt ngưỡng trần token của từng chế độ vận hành.
- **Phân tách với kỹ năng lân cận:** `lean-code-ladder` thu gọn code đầu ra; kỹ năng này thu gọn ngữ cảnh đầu vào nhờ truy xuất thưa, cắt lát AST và lọc log.

### 3. Quy trình thực thi (6 giao thức tối ưu)

1. **Truy xuất ngữ cảnh thưa (Sparse Retrieval):** Cấm `cat` file lớn; dùng `grep -n` / `ripgrep` hoặc bản đồ rút gọn `python tools/core/repo_map.py`, rồi chỉ đọc đúng `20–50` dòng mục tiêu.
2. **Lọc log terminal (`tools/core/distill_log.py`):** Lọc bỏ các bước PASSED, log INFO và thanh tiến trình; chỉ giữ lại đúng khối lỗi ngắn gọn kèm đường dẫn trỏ về file log gốc trên đĩa:
   ```text
   [FAILED] TC-xxx at Line <LineNumber>
   Exception: <ExceptionName> (<Message>)
   [Full raw log saved to file://<path>; verbose lines omitted]
   ```
3. **Đẩy trạng thái lớn xuống đĩa:** Lưu danh sách test case, tiến độ và bảng lỗi ra file Markdown (`PROJECT_STATE.md`, `KNOWN_ISSUES.md` hoặc `scratch/`) thay vì nhồi mãi vào lịch sử chat.
4. **Chống tụt chú ý ở giữa phiên (Attention U-Curve):** Mô hình nhớ rõ nhất phần đầu và phần cuối phiên dài (`> 4.000` token) — đặt quy tắc cốt lõi ở đầu, mục tiêu hiện tại ở cuối, và cắt mạch ngay nếu phát hiện giả định sai để bám lại trạng thái đã kiểm chứng trên đĩa.
5. **Thứ tự thân thiện với KV-Cache:** Giữ cố định phần prefix tĩnh ở đầu prompt và luôn nối thêm quan sát động mới ở cuối để tối đa hóa tỷ lệ cache hit.
6. **Cắt lát ngữ cảnh theo AST (`tools/context/context_slicer.py`):** Chỉ lấy đúng symbol/đoạn lỗi cần thiết, chỉ mở rộng thêm caller hoặc exception header khi thật sự cần giải thích lỗi:
   ```bash
   python tools/context/context_slicer.py <file>
   python tools/context/context_slicer.py --diff
   agent-qa slice <file>
   python tools/core/count_tokens.py --current --json
   python tools/context/token_telemetry.py --report --json
   ```

### 4. Tiêu chí nghiệm thu (DoD)

1. Log chạy test đã được lọc sạch nhiễu dependency và thanh tiến trình, chỉ giữ thông tin lỗi trọng tâm.
2. Đọc file theo khoảng dòng/AST thay vì nạp toàn bộ file lớn.
3. Tổng dung lượng ngữ cảnh phiên nằm gọn trong ngưỡng ngân sách token.

### 5. Bàn giao

- **Đầu ra:** Bản tóm tắt log đã lọc, báo cáo telemetry token JSON và xác nhận tuân thủ KV-cache prefix.
- **Bước tiếp theo:** `orchestrator`.
