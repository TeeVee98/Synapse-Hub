## Kiểm thử GraphQL & gRPC / Protobuf

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Khi có thay đổi trên GraphQL schema/resolver, file `.proto` của gRPC, chính sách timeout/deadline RPC, bảng ánh xạ mã lỗi hoặc vòng đời streaming (gRPC / WebSocket / SSE).
- **Phạm vi:** Nhóm `03-api-and-contracts` kiểm tra lan truyền giá trị `null` trong GraphQL, chống DoS theo độ sâu query, tương thích ngược wire-format Protobuf và đóng stream sạch.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không coi HTTP `200 OK` từ GraphQL là test pass khi mảng `response["errors"]` có lỗi.
  - Không chấp nhận lỗi GraphQL thiếu `errors[].path` hoặc `extensions.code`.
  - Không gộp REST OpenAPI hay Pact HTTP vào đây (đã có `api-spec-to-e2e-matrix` và `consumer-driven-contract-testing`).
- **Phân tách với kỹ năng lân cận:** `api-network-mocking-interception` mock GraphQL trên trình duyệt; kỹ năng này kiểm chứng trực tiếp schema và runtime contract của GraphQL & gRPC.

### 3. Quy trình thực thi

#### Ma trận kiểm chứng hai giao thức

| Giao thức | Hạng mục kiểm tra | Lỗi hay gặp cần bắt | Assert bắt buộc |
|---|---|---|---|
| **GraphQL** | **Lan truyền `null` (Nullable vs Non-Null)** | Lỗi ở trường nullable con làm bay luôn cả object cha | `order.note` lỗi → `data.order.id` vẫn còn, `data.order.note == null`, `errors[0].path == ["order","note"]` |
| **GraphQL** | **Chống DoS độ sâu query & alias** | Query lồng vòng lặp hoặc lặp 500 alias làm treo CPU | Query vượt `--max-depth` bị chặn trước khi chạy với mã `QUERY_DEPTH_EXCEEDED` |
| **GraphQL** | **N+1 Query & Introspection** | Resolver phát sinh `1 + N` câu SQL; production để hở `__schema` | Số truy vấn DB bị chặn ngưỡng (`<= 2`); tắt introspection trên prod |
| **gRPC / Protobuf** | **Tương thích ngược wire-format** | Tái sử dụng số tag đã xóa hoặc đổi `int64 -> string` làm lỗi client cũ | `--wire-diff` chặn trùng tag, đổi wire-type hoặc xóa field mà không khai báo `reserved` |
| **gRPC** | **Deadline & mã trạng thái chuẩn** | Handler chậm chạy lố deadline mà vẫn trả `OK` | Quá hạn trả `DEADLINE_EXCEEDED` (`code=4`); sai dữ liệu trả `INVALID_ARGUMENT` (`code=3`), không trả `UNKNOWN` (`code=2`) |
| **Stream (gRPC/WS/SSE)** | **Đúng thứ tự & đóng sạch** | Mất thứ tự khung, thiếu tín hiệu kết thúc hoặc rớt `1006` | `seq` tăng đơn điệu và đóng sạch (`OK` / WebSocket `1000`) |

#### Mẫu kiểm tra bằng Pytest & CLI

```python
def assert_graphql_partial_data(payload: dict, expected_order_id: str, fault_path: list[str]) -> None:
    """Kiểm tra lỗi ở field nullable vẫn giữ dữ liệu hợp lệ cùng cấp và báo đúng path."""
    assert "data" in payload and payload["data"] is not None, "Non-null bubbling wiped entire root"
    assert payload["data"]["order"]["id"] == expected_order_id
    assert payload["data"]["order"]["note"] is None
    errors = payload.get("errors", [])
    assert len(errors) == 1, f"Expected single field error, got: {errors}"
    assert errors[0].get("path") == fault_path
    assert errors[0].get("extensions", {}).get("code") is not None
```

```bash
# Chế độ Client (grpcurl / pytest):
grpcurl -plaintext -max-time 2 -d '{"order_id":"ORD-1"}' localhost:50051 orders.v1.OrderService/GetOrder
pytest tests/ -k "graphql or grpc" -q
agent-qa verify --json

# Chế độ Hub (công cụ probe tích hợp sẵn):
python3 tools/api/graphql_grpc_probe.py --sample --json
python3 tools/api/graphql_grpc_probe.py --graphql fixtures/gql_partial_error.json --max-depth 6 --json
python3 tools/api/graphql_grpc_probe.py --wire-diff proto/orders_v1.json proto/orders_v2.json --json
python3 tools/api/graphql_grpc_probe.py --grpc fixtures/grpc_deadlines.json --json
```

#### Các anti-pattern cần loại bỏ ngay
- Chỉ assert `resp.status_code == 200` trên GraphQL mà bỏ qua `errors[]`.
- Xóa field trong `.proto` mà không giữ `reserved` cho số tag cũ.
- Trả mã gRPC `UNKNOWN (2)` cho lỗi validate dữ liệu thay vì mã chuẩn (`INVALID_ARGUMENT`, `NOT_FOUND`, `PERMISSION_DENIED`).

#### Đồng bộ đặc tả 2026 (GraphQL September 2026)
- Kiểm chứng validate schema, chỉ thị deprecation, lan truyền null và cơ chế phân phối tăng dần (incremental delivery) theo chu kỳ phát hành thường niên của **GraphQL Specification (September 2026)** (`https://spec.graphql.org/September2026/`).

### 4. Tiêu chí nghiệm thu (DoD)

1. Test GraphQL assert cả `data`, `errors[].path`, `extensions.code` và giới hạn độ sâu `--max-depth`.
2. So sánh Protobuf `--wire-diff` không tái dùng tag, không đổi wire-type phá vỡ tương thích và có `reserved` cho field đã bỏ.
3. Test gRPC kiểm tra rõ deadline (`DEADLINE_EXCEEDED`), mã lỗi chuẩn và đóng stream sạch (`1000` / `OK`).

### 5. Bàn giao

- **Đầu ra:** Báo cáo diff tương thích wire-format, bộ fixture GraphQL/gRPC và kết quả JSON từ `graphql_grpc_probe.py`.
- **Bước tiếp theo:** `api-engineer`.
