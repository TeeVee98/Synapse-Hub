## Load test, Stress test & SLA cho Backend (k6, Locust, JMeter)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Thiết kế và chạy bộ load test, stress test, spike test và soak test dài hạn cho backend bằng k6, Locust hoặc JMeter kèm ngưỡng SLA (P95/P99 latency, tỷ lệ lỗi `< 1.0%`).
- **Phạm vi:** Các quy trình thuộc nhóm `04-performance-and-load` liên quan tới `backend-load-and-stress-patterns`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không bắn load test không kiểm soát lên production khi chưa có lịch và phê duyệt rõ ràng.
  - Không đẩy VUs lên đỉnh ngay lập tức mà thiếu bước warm-up (gây nhiễu số liệu do cold-start).
  - Không bỏ qua tỷ lệ lỗi HTTP 5xx (request trả lỗi nhanh sẽ kéo tụt latency giả tạo).
- **Phân tách với kỹ năng lân cận:** `web-vitals-and-performance-profiler` đo hiệu năng render phía trình duyệt; kỹ năng này đo thông lượng, độ trễ và điểm gãy chịu tải phía backend.

### 3. Quy trình thực thi

#### Các profile tải & ngưỡng SLA chuẩn (`synapse.config.json::performance.sla_profiles`)

| Loại bài test | VUs / Tải | Thời lượng | Mục đích | Ngưỡng SLA chuẩn |
| :--- | :--- | :--- | :--- | :--- |
| **Smoke** (`smoke`) | 1–5 VUs | 1–2 phút | Kiểm tra sức khỏe cơ bản | Error = 0.0%, P95 <= 300ms, P99 <= 600ms |
| **Read API** (`read_api`) | 50–200 VUs | 10–30 phút | Tra cứu GET tần suất cao | Error <= 0.5%, P95 <= 200ms, P99 <= 400ms |
| **Search / Peak** (`search_api`) | 50–200 VUs | 10–30 phút | Tải đỉnh chuẩn & lọc dữ liệu | Error <= 1.0%, P95 <= 500ms, P99 <= 1000ms |
| **Write / Checkout** (`write_checkout`) | 20–100 VUs | 10–30 phút | Giao dịch ghi & thanh toán | Error <= 0.1%, P95 <= 800ms, P99 <= 1500ms |
| **Stress / Spike** | 200 → 2.000 VUs | 10–45 phút | Tìm điểm gãy & khả năng hồi phục | Trả `429/503` sạch (không OOM), hồi phục `< 30s` |
| **Soak (chịu tải bền)** | 50 → 200 VUs | 1–12 giờ | Soi memory leak & độ trượt P95 | Heap không tăng dốc, P95 lệch `<= +15%` |

#### Cách A: Apache JMeter (Headless CLI + JTL Analyzer)
```bash
# 1. Sinh file JMX từ OpenAPI / Postman kèm think-time và target RPS
synapse generate-jmx --spec api.json -o load_plan.jmx --vus 50 --duration 180 --target-rps 40 --sla-p95 500

# 2. Chạy headless và xuất báo cáo HTML
jmeter -n -t load_plan.jmx -Jhost=staging.example.com -Jvus=50 -l results.jtl -e -o ./html_report

# 3. Áp cổng SLA trên cửa sổ steady-state (bỏ qua warm-up/cool-down)
synapse analyze-jtl results.jtl --warmup-sec 30 --cooldown-sec 10 --sla-p95 500 --max-error-rate 1.0
```

#### Cách B: k6 (nhớ bật đủ `p(99)` trong `--summary-trend-stats`)
```bash
k6 run -e BASE_URL=http://localhost:8080 \
  --summary-trend-stats="avg,min,med,max,p(90),p(95),p(99)" \
  --summary-export=summary.json \
  examples/perf-backend-suite/k6/k6_load_test.js

python3 tools/perf/k6_analyzer.py summary.json --sla-p95 500 --sla-p99 1000 --max-error-rate 1.0
```
*(Lưu ý: k6 mặc định không xuất `p(99)` trong `--summary-export`; `k6_analyzer.py` sẽ fail-closed nếu thiếu chỉ số thay vì tự gán `0.0ms`.)*

#### Cách C: Locust (Code-as-Code bằng Python)
```bash
synapse generate-jmx --spec swagger.json --emit-locust locustfile.py \
  --weighted-mix "70,20,10" --think-time-min 500 --think-time-max 1500
locust -f locustfile.py --host=https://api.staging.enterprise.local
```

#### Bộ 7 câu hỏi kiểm chứng số liệu benchmark
Trước khi kết luận hiệu năng tăng hay giảm:
1. **Điểm nghẽn nằm ở đâu?** Soi CPU, I/O, DB lock và máy bắn tải để gọi đúng nút cổ chai.
2. **Đã cấu hình tương đương production chưa?** Kiểm tra release build, connection pool, index DB và trạng thái cache.
3. **Có vượt giới hạn vật lý bất thường không?** Nếu RPS cao phi lý, rất có thể chỉ đang đánh vào cache/no-op.
4. **Có lỗi ẩn không?** Luôn đặt số lỗi `4xx/5xx` ngay cạnh P95/P99.
5. **Có lặp lại ổn định không?** Chạy xen kẽ `A, B, A, B…` (>= 5 lượt nếu chênh sát) và báo trung vị + khoảng dao động.
6. **Có ảnh hưởng luồng người dùng thật không?** Không chỉ nhìn micro-endpoint cô lập.
7. **Việc đo có chạy thật trong cửa sổ thời gian không?** Xác nhận backend nhận request và trả đúng dữ liệu thật.

#### Bổ sung chuẩn 2026 (Grafana k6 v2.4.0)
- **OpenTelemetry Tracing gốc:** Bật tính năng tracing thử nghiệm của k6 v2.4.0 cho từng lượt chạy, kịch bản, VU và vòng lặp để đối chiếu trực tiếp suy giảm p95/p99 với distributed trace của backend.
- **Ký số mật mã cho artifact & payload:** Kiểm chứng luồng xác thực chữ ký Ed25519 trực tiếp bên trong script k6 khi kiểm tải webhook có chữ ký hoặc API gateway zero-trust. Xem tài liệu chuyên sâu `references/k6_v24_tracing_and_crypto.md` và script mẫu `examples/k6_v24_ed25519_signed_load.js`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Kịch bản tải tách rõ 3 pha: ramp-up, steady-state và ramp-down.
2. Ngưỡng chặn rõ ràng cho P95, P99 và tỷ lệ lỗi `< 1%` (không hạ ngưỡng để lấy pass giả).
3. Báo cáo có đủ throughput (RPS), phân phối latency và phân tích lỗi kèm dọn sạch dữ liệu test tạo ra.

### 5. Bàn giao

- **Đầu ra:** Script `k6` (`.js`), `JMeter` (`.jmx`) hoặc `Locust` (`locustfile.py`) cùng báo cáo SLA steady-state và chênh lệch so với baseline.
- **Bước tiếp theo:** `perf-engineer`.
