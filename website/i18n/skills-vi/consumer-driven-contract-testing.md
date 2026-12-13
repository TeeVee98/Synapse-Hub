## Kiểm thử Contract API (Pact & OpenAPI BDCT)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Triển khai Consumer-Driven Contract (CDC) với Pact, kiểm tra contract hai chiều OpenAPI (BDCT) và ngăn các thay đổi phá vỡ schema API giữa frontend/BFF với backend microservice trước khi deploy.
- **Phạm vi:** Ranh giới tích hợp microservice (đa repo hoặc monorepo) và cổng kiểm tra `can-i-deploy` trong CI/CD.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không dùng contract test để thay cho unit test hay kiểm tra logic nghiệp vụ sâu.
  - Không viết cứng tên miền nội bộ không phân giải được; dùng broker cục bộ (`http://localhost:1234`) hoặc mock server độc lập.
  - Không viết tắt payload kiểu `{ ... }` trong contract; luôn khai báo đầy đủ trường request/response hợp lệ.
- **Phân tách với kỹ năng lân cận:** `api-spec-to-e2e-matrix` sinh bộ test chức năng từ OpenAPI; `api-network-mocking-interception` stub route ở trình duyệt; kỹ năng này phụ trách hợp đồng tương thích giữa consumer và provider.

### 3. Quy trình thực thi

#### Các thay đổi phá vỡ tương thích (bắt buộc chặn)
- Xóa một trường đang được consumer sử dụng.
- Thêm trường `required` mới vào request body mà không có giá trị mặc định.
- Đổi kiểu dữ liệu của thuộc tính (ví dụ `id: string` → `integer`, `amount: number` → `string`).
- Thu hẹp danh sách `enum` (bỏ bớt giá trị mà consumer đang gửi hoặc mong đợi).
- Đổi mã HTTP response (ví dụ `201 Created` → `200 OK`) khi consumer chưa cập nhật.
- Siết chặt rule validate (ví dụ giảm `maxLength` thấp hơn dữ liệu consumer đang gửi).

#### Các thay đổi an toàn (được phép)
- Thêm trường tùy chọn (`required: false`) vào response body.
- Thêm endpoint mới mà không đụng vào route cũ.
- Nới rộng giới hạn (tăng `maxLength` hoặc mở rộng thêm giá trị `enum`).

#### Viết Consumer Contract bằng Pact V3 (TypeScript)

Dùng matcher linh hoạt (`like`, `regex`, `integer`, `eachLike`) thay vì so khớp giá trị cứng để tránh flaky:

```typescript
import { PactV3, MatchersV3 } from '@pact-foundation/pact';

const { like, regex, integer, eachLike } = MatchersV3;

const provider = new PactV3({
  consumer: 'SynapseWebFrontend',
  provider: 'OrderService',
  dir: './pacts'
});

describe('Order Service CDC Suite', () => {
  it('validates order creation contract', async () => {
    await provider
      .uponReceiving('a request to create a new order')
      .withRequest({
        method: 'POST',
        path: '/api/v1/orders',
        headers: { 'Content-Type': 'application/json', 'Authorization': regex('Bearer .+') },
        body: {
          customerId: like('CUST_1001'),
          items: eachLike({
            sku: regex('^[A-Z0-9_-]{3,20}$', 'SKU_ITEM_01'),
            quantity: integer(1),
            price: like(49.99)
          })
        }
      })
      .willRespondWith({
        status: 201,
        headers: { 'Content-Type': 'application/json' },
        body: {
          orderId: regex('^ORD-[0-9]{8}$', 'ORD-20261106'),
          status: regex('^(PENDING|CONFIRMED)$', 'CONFIRMED'),
          createdAt: like('2026-11-06T10:00:00Z')
        }
      })
      .executeTest(async (mockserver) => {
        const response = await fetch(`${mockserver.url}/api/v1/orders`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'Authorization': 'Bearer test-contract-token',
          },
          body: JSON.stringify({
            customerId: 'CUST_1001',
            items: [{ sku: 'SKU_ITEM_01', quantity: 1, price: 49.99 }]
          }),
        });
        const data = await response.json();
        expect(response.status).toBe(201);
        expect(data.status).toBe('CONFIRMED');
      });
  });
});
```

#### Xác minh phía Provider & cổng trước khi deploy (`can-i-deploy`)

```bash
# Xác minh provider với các contract đã đăng ký
pact-verifier \
  --provider-base-url="http://localhost:8080" \
  --pact-broker-url="http://localhost:1234" \
  --provider="OrderService" \
  --publish-verification-results \
  --provider-app-version="3.2.0" \
  --provider-version-branch="main"

# Cổng chặn release trước khi đẩy lên production
pact-broker can-i-deploy \
  --pact-broker-url="http://localhost:1234" \
  --pacticipant="SynapseWebFrontend" \
  --version="3.2.0" \
  --to-environment="production"
```

Trước khi chạy provider verification, có thể so diff OpenAPI cũ vs mới bằng `tools/api/api_drift_sentinel.py` và truy vết endpoint thay đổi tới code test bằng `tools/api/spec_drift_sentinel.py`.

### 4. Tiêu chí nghiệm thu (DoD)

1. File contract Pact (`pacts/*.json`) hợp lệ JSON, không thiếu trường hay cắt xén `{ ... }`.
2. Khớp schema OpenAPI của provider với `0` thay đổi phá vỡ tương thích.
3. URL broker và provider chạy độc lập trên localhost/mock.
4. Lệnh `can-i-deploy` trả mã thoát `0` trước khi cho deploy.

### 5. Bàn giao

- **Đầu ra:** File Pact JSON kèm bằng chứng xác minh phiên bản consumer/provider và kết quả `can-i-deploy`.
- **Bước tiếp theo:** `api-engineer` / `quality-gatekeeper`.
