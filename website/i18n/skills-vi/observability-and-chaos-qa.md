## Kiểm thử Observability, Telemetry & Chaos Engineering

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Kiểm tra độ bền dịch vụ khi tiêm sự cố có kiểm soát (chaos), xác minh tương quan giữa trace/log/metric (`traceparent`), kiểm tra cảnh báo bắn/tắt đúng lúc và đo thời gian phục hồi (RTO) cùng mức mất dữ liệu (RPO).
- **Phạm vi:** Nhóm `04-performance-and-load` kiểm chứng circuit breaker, phạm vi ảnh hưởng có giới hạn (blast radius) và rà soát che secret trong log lỗi.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không chạy chaos lên production hoặc môi trường dùng chung khi chưa khóa phạm vi trong sandbox cô lập (`staging-isolated` / container cục bộ).
  - Không nhầm lẫn load test đo thông lượng (`backend-load-and-stress-patterns`) với chaos drill kiểm tra hồi phục sau sự cố.
  - Không cho pass nếu hệ thống tự hồi phục trong im lặng nhưng thiếu `trace_id`, không bắn cảnh báo hoặc thiếu mốc thời gian phục hồi.
- **Phân tách với kỹ năng lân cận:** `backend-load-and-stress-patterns` đo SLA tải; `api-network-mocking-interception` giả lập lỗi trên trình duyệt; kỹ năng này tiêm lỗi ở tầng dịch vụ backend và kiểm tra telemetry/RTO/RPO.

### 3. Quy trình thực thi

#### 6 kịch bản sự cố Chaos & tiêu chí kiểm chứng

| Kịch bản sự cố | Cách tiêm lỗi | Hành vi mong đợi | Assert telemetry & SLA |
|---|---|---|---|
| **1. Dịch vụ phụ thuộc trả 503 / sập** | Toxiproxy / Chaos Mesh / `chaos_resilience_probe.py` | Circuit breaker mở sau `N` lỗi, trả fallback, không treo thread pool | Chuyển `OPEN → HALF_OPEN → CLOSED`; hồi phục `<= target_rto` |
| **2. Trễ mạng đuôi dài & rớt gói** | `tc netem` / Toxiproxy (`+1500ms`, jitter `300ms`) | Timeout kích hoạt gọn, retry có exponential backoff + jitter | Thời lượng span khớp độ trễ tiêm; không gây bão retry |
| **3. Cạn DB connection pool** | Giữ kết nối hoặc khóa query chậm | Trả fail-fast `503` kèm `Retry-After` thay vì dồn RAM | Metric bão hòa pool bắn cảnh báo; lưu lượng sạch lại trong RTO |
| **4. Lỗi DNS / chứng chỉ TLS hết hạn** | Mock DNS NXDOMAIN hoặc cert hết hạn trong sandbox | Phân loại lỗi rõ (`TLS_HANDSHAKE_FAILED` / `DNS_RESOLUTION_ERROR`) | Log lỗi có `trace_id`, 0 lộ secret hay raw stack trace |
| **5. Nghẽn hàng đợi / restart broker** | Tạm dừng consumer hoặc restart broker | Áp dụng backpressure / outbox, không rớt message (`RPO = 0`) | Cảnh báo DLQ kích hoạt; tổng message đầu vào == xử lý xong + DLQ |
| **6. Lệch đồng hồ / hết hạn token** | Dịch đồng hồ sandbox `+120s` hoặc hết hạn signing key | Refresh token xử lý êm trong khoảng leeway | Không từ chối nhầm trong leeway; trả rõ `401` ngoài cửa sổ |

#### Quy trình 4 bước

1. **Chốt trạng thái nền (Steady-State) & ngưỡng tự dừng:** Ghi lại availability nền (`>= 99.9%`), P95, `target_rto`, `target_rpo` và ngưỡng tự ngắt trước khi tiêm lỗi.
2. **Kiểm tra truyền `traceparent` xuyên suốt:** Gửi header W3C `traceparent` (`00-<32hex>-<16hex>-01`) qua ingress → service → DB/queue để phân biệt lỗi thiếu instrumentation (`TRACE_GAP`) với lỗi thật của app (`SERVICE_ERROR`).
3. **Chạy cửa sổ sự cố có giới hạn:** Ghi chính xác 4 mốc `(t_fault_start, t_alert_fired, t_fault_end, t_first_healthy)` và kiểm tra `RTO = t_first_healthy - t_fault_end <= target_rto`.
4. **Quét rò rỉ secret trong log sự cố:** Xác nhận 0 token `Bearer`, AWS key hay mật khẩu lọt vào span/log lỗi.

#### Lệnh CLI & mẫu kiểm chứng

```bash
# Chế độ Client:
curl -sS -H "traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01" \
  https://staging-sandbox.internal/api/v1/health
agent-qa verify --json

# Chế độ Hub:
python3 tools/perf/observability_tester.py --sample
python3 tools/perf/chaos_resilience_probe.py \
  --scenario gateway_outage_circuit_breaker \
  --service checkout-api \
  --blast-radius "staging-isolated" \
  --target-rto 5 \
  --max-error-rate 1.0 \
  --min-availability 99.0 \
  --out-json reports/chaos_probe.json
```

#### Bổ sung đối chiếu Telemetry 2026 (Grafana k6 v2.4.0)
- **Tương quan đầu-cuối từ tải đến trace:** Xuất các span OpenTelemetry cấp run/scenario/VU/iteration của k6 v2.4.0 song song với trace ứng dụng để khoanh vùng chính xác cửa sổ tiêm lỗi và độ trễ hồi phục.

### 4. Tiêu chí nghiệm thu (DoD)

1. Thời gian hồi phục thực đo `RTO <= target_rto` với đầy đủ mốc thời gian không null.
2. `trace_id` / `traceparent` đi xuyên suốt mọi dịch vụ, không đứt đoạn (`0 TRACE_GAP`).
3. Log lỗi và trace sạch 100%, không rò rỉ token hay mật khẩu.
4. Cảnh báo bắn và tự đóng đúng ngưỡng SLO; hệ thống quay lại đúng mức ổn định nền sau khi kết thúc.

### 5. Bàn giao

- **Đầu ra:** Dòng thời gian sự cố, báo cáo kiểm tra log/trace (`reports/chaos_probe.json`), kết quả RTO/RPO và bằng chứng cảnh báo.
- **Bước tiếp theo:** `perf-engineer`.
