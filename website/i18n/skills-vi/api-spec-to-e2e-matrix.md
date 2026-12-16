## Sinh ma trận test API từ OpenAPI / Swagger

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Chuyển đặc tả OpenAPI / Swagger hoặc JSON Schema thành ma trận kiểm thử tự động bao phủ đủ case hợp lệ (positive), giá trị biên (boundary) và case lỗi (negative).
- **Phạm vi:** Các quy trình thuộc nhóm `03-api-and-contracts` liên quan tới `api-spec-to-e2e-matrix`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không chỉ sinh mỗi happy path; bắt buộc phủ đủ giá trị biên và các mã lỗi (`400`, `401`, `403`, `409`, `422`).
  - Không sinh test từ file OpenAPI cũ mà chưa kiểm tra schema diff.
  - Không viết cứng token hay tài khoản test vào ma trận.
- **Phân tách với kỹ năng lân cận:** `consumer-driven-contract-testing` kiểm tra contract Pact/BDCT; kỹ năng này sinh ma trận kiểm thử chức năng đầy đủ từ OpenAPI.

### 3. Quy trình thực thi

#### Quy tắc sinh dữ liệu biên theo từng kiểu trường

| Kiểu dữ liệu | Ràng buộc trong Schema | Bộ dữ liệu biên cần sinh |
| :--- | :--- | :--- |
| **Chuỗi (Code / ID)** | `minLength: 3, maxLength: 20` | Chuỗi rỗng `""`, 2 ký tự, đúng 3 ký tự, 20 ký tự, 21 ký tự, `<script>`, `' OR 1=1--` |
| **Số nguyên / Số thực** | `minimum: 0, maximum: 1000` | `-1`, `0`, `1`, `999`, `1000`, `1001`, số thập phân `10.5` |
| **Ngày / Thời gian** | `format: date-time` | Ngày quá khứ, hôm nay, tương lai, năm nhuận `2024-02-29`, sai định dạng `31/12/2026` |
| **Enum** | `["ACTIVE", "INACTIVE"]` | Đúng `"ACTIVE"`, chữ thường `"active"`, `null`, giá trị ngoài enum `"DELETED"` |
| **Trường bắt buộc** | `required: ["code", "name"]` | Bỏ thiếu `code`, bỏ thiếu `name`, truyền giá trị `null` |

#### Checklist kiểm chứng case lỗi (Negative)

Mỗi dòng trong ma trận nên ghi rõ **tầng quan sát** (API, DB hay UI) và **nguồn kỳ vọng** (OpenAPI hay AC nghiệp vụ):

| Kịch bản | Tầng quan sát | Assert bắt buộc |
|---|---|---|
| Gửi mã khách hàng sai qua API | API & DB | HTTP `422` kèm mã lỗi `INVALID_CUSTOMER_CODE` và không có dòng nào được ghi mới vào DB |
| Gửi cùng mã sai đó qua form UI | API, DB & UI | Cùng assert API/DB như trên, đồng thời form hiện đúng thông báo lỗi và giữ nguyên các ô đã nhập |

#### Kiểm tra đồng thời & Idempotency cho endpoint ghi dữ liệu (`POST`/`PUT`/`PATCH`/`DELETE`)
1. **Gửi song song cùng lúc:** Bắn đồng thời `Promise.all([req1, req2])` với delay `0ms`; với tài nguyên giới hạn (tồn kho/số dư), đúng 1 request trả `200/201`, các request còn lại trả `409 Conflict` hoặc `422`.
2. **Kiểm tra `Idempotency-Key`:** Gửi lặp request có cùng header `Idempotency-Key` và xác nhận server trả lại kết quả cũ, không tạo bản ghi trùng.
3. **Optimistic Locking (`ETag` / `If-Match`):** Gửi bản cập nhật kèm ETag cũ và xác nhận server từ chối bằng `412 Precondition Failed` hoặc `409 Conflict`.

#### Lệnh CLI tự động hóa

```bash
# 1. Sinh ma trận API dạng Markdown hoặc JSON từ OpenAPI
python3 tools/api/generate_api_matrix.py --spec path/to/openapi.json --format md -o docs/api_matrix.md
python3 tools/api/generate_api_matrix.py --spec path/to/openapi.json --format json -o reports/api_matrix.json

# 2. Xuất thẳng Postman Collection v2.1.0 kèm AJV JSON Schema & file CSV DDT
synapse export-postman --spec path/to/openapi.json -o postman_collection.json --env-output postman_env.json --ddt-output test_data.csv

# 3. Sinh mẫu tự động theo domain khi chưa có file spec
agent-qa export-postman --domain banking -o banking_col.json --env-output env.json --ddt-output ddt.csv

# 4. Chạy Newman & áp cổng chất lượng CI/CD
newman run postman_collection.json -e postman_env.json -d test_data.csv -r cli,json --reporter-json-export report.json
agent-qa analyze-newman report.json --max-failures 0 --sla-avg 500 --markdown pr_report.md
```

Có thể kết hợp `tools/api/pairwise_generator.py` để sinh tổ hợp tham số gọn, `tools/transpiler/traffic_session_converter.py` để chuyển HAR đã làm sạch thành case replay và `tools/api/e2e_flow_prober.py` để chạy smoke flow.

#### Bổ sung ma trận hợp đồng OpenAPI 3.1 / 3.2
- **Bao phủ phương thức `QUERY`:** Kiểm thử các endpoint `QUERY` an toàn, bất biến có kèm request body (khả năng cache, lỗi body không hợp lệ 400/422 và tính idempotent).
- **Streaming & SSE (`itemSchema`):** Kiểm chứng schema từng chunk sự kiện, kết thúc luồng sạch và khôi phục lỗi giữa luồng cho các endpoint khai báo `itemSchema` của OpenAPI 3.2.
- **Tag phân cấp & OAuth 2.0 Device Flow:** Tôn trọng nhóm tag lồng nhau khi khoanh vùng suite và bổ sung test biên thăm dò cấp quyền thiết bị (`authorization_pending`, `slow_down`, `expired_token`).

### 4. Tiêu chí nghiệm thu (DoD)

1. Mọi endpoint và HTTP method đều có đủ kịch bản positive, boundary và negative.
2. Mọi luật validate (`min`, `max`, `pattern`, `required`, `enum`) đều gắn assertion tương ứng.
3. Ma trận biên dịch được thành khung test chạy được trên Pytest / Playwright / Postman.

### 5. Bàn giao

- **Đầu ra:** Tài liệu ma trận API, bộ Postman/Newman hoặc spec Pytest/Playwright API chạy được.
- **Bước tiếp theo:** `api-engineer` / `test-runner`.
