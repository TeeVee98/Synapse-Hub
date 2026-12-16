## Đo chuẩn Web Agent & chứng nhận Page Class (BrowserGym)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Chạy bộ benchmark đánh giá hiệu quả tương tác của Web Agent và kiểm định Page Class trên các bài toán chuẩn với ngưỡng độ trễ headless `< 200ms/bước` và đối chiếu trực tiếp dữ liệu trong DB thật.
- **Phạm vi:** Các quy trình thuộc nhóm `01-web-automation` liên quan tới `web-agent-gym-benchmarking`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không chạy benchmark Web Agent trên môi trường production thật khi chưa có sandbox an toàn.
  - Không báo cáo chỉ số giả lập (simulated) như thể kết quả chạy thật; luôn ghi rõ nguồn gốc lượt chạy và chế độ thực thi.
  - Không sửa baseline điểm chuẩn nếu không có dữ liệu chạy thực tế.
- **Phân tách với kỹ năng lân cận:** Xem `/synapse-gain` (`docs/audits/BENCHMARK_GAIN.md`) cho báo cáo benchmark đã công bố; kỹ năng này chạy trực tiếp bộ đo điều hướng thực tế.

### 3. Quy trình thực thi

> **Nguyên tắc cốt lõi:** Không dừng ở việc thấy toast "Thành công" trên giao diện. Bộ đo yêu cầu vừa xác nhận trạng thái DOM/AOM, vừa giữ độ trễ headless `< 200ms/bước`, vừa đối chiếu bản ghi thay đổi thật trong SQLite DB để loại bỏ pass ảo.

#### Tách bạch chế độ chạy (Fail-Closed)

1. **Chạy khô mô phỏng (mặc định):** Ước lượng bước ngoại tuyến mà không mở trình duyệt hay truy vấn DB. Luôn trả `execution_mode: "simulated"`, `certification: "SIMULATED_ONLY"`, `database_assertion_pass_rate: null` — **không bao giờ** cấp nhãn `APPROVED`.
2. **Chứng nhận chạy thật (`--live-browser --base-url <url> --db-path <sqlite>`):** Chạy Playwright thật vào `--base-url`, kiểm tra DOM và chạy truy vấn chỉ đọc `SELECT COUNT(*)` vào `--db-path`. Nếu thiếu Playwright, không kết nối được URL, sai DOM hoặc thiếu dòng trong DB thì fail-closed ngay (`UNAVAILABLE` hoặc `REJECTED`).
3. **Kiểm định tĩnh Page Class:** Loại ngay mọi Page Class chứa `findTestObject`, XPath thô hoặc lệnh `Thread.sleep`.

#### Lệnh CLI sử dụng

```bash
# 1. Chạy thử ngoại tuyến (trả về SIMULATED_ONLY, không cấp APPROVED)
python3 tools/orchestration/browsergym_eval.py run-suite \
  --tasks "ecommerce_order,crm_lead_create,filter_data_grid" \
  --headless \
  --timeout-sec 30 \
  --report-out reports/browsergym_dryrun.json

# 2. Chạy chứng nhận thật với app cục bộ + SQLite fixture
python3 tools/orchestration/browsergym_eval.py run-suite \
  --tasks "ecommerce_order" \
  --headless \
  --live-browser \
  --base-url "http://127.0.0.1:4173" \
  --db-path "fixtures/gym.sqlite" \
  --report-out reports/browsergym_live.json

# 3. Kiểm định một Page Class cụ thể
python3 tools/orchestration/browsergym_eval.py evaluate-pageclass \
  --page-class src/pages/OrderManagementPage.ts
```

#### Các nguyên tắc bất biến

- **Cấm cấp `APPROVED` cho lượt chạy mô phỏng:** Mọi lượt dry-run bắt buộc trả `SIMULATED_ONLY`.
- **Trần độ trễ headless:** Trung bình mỗi bước tương tác thật phải `< 200ms`.
- **Cấm sleep tĩnh & selector thô ngoài Page Class:** Mọi Page Class chứa `sleep()` bị đánh `REJECTED`.

> **Chế độ Client (`SYNAPSE_MODE=client`):** Trên repo khách hàng không có `./tools/`, hãy dùng runner gốc hoặc `npx @teevee98/synapse-hub verify`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Chạy mô phỏng chỉ trả `SIMULATED_ONLY`; chỉ lượt chạy thật đủ DOM + DB mới có thể đạt `APPROVED`.
2. Thiếu Playwright, URL không truy cập được hoặc sai dữ liệu DB đều trả mã thoát khác `0`.
3. File kết quả JSON đúng cấu trúc kèm bộ đếm số lần kiểm tra DOM/DB thực tế.

### 5. Bàn giao

- **Đầu ra:** Scorecard benchmark JSON, log hành trình DOM/AOM và bảng so sánh tỷ lệ đạt của Page Class.
- **Bước tiếp theo:** `perf-engineer` / `orchestrator`.
