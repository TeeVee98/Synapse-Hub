## Chặn bắt, mock API & kiểm thử chịu lỗi mạng

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Chặn lưu lượng HTTP/GraphQL, trả về mock response cố định hoặc giả lập lỗi mạng (timeout, rớt mạng, HTTP 502/503/504) ngay trong bộ test UI/API.
- **Phạm vi:** Các quy trình thuộc nhóm `03-api-and-contracts` liên quan tới `api-network-mocking-interception`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không mock chính endpoint đang là đối tượng cần kiểm chứng (tránh tự mock rồi tự assert).
  - Không để wildcard chặn nhầm các file bundle tĩnh của Vite/Webpack hay request không liên quan.
  - Không dùng payload JSON cũ đã lệch với schema thật hiện tại.
- **Phân tách với kỹ năng lân cận:** `consumer-driven-contract-testing` kiểm tra contract giữa microservice; kỹ năng này tập trung stub route và tiêm lỗi mạng ngay trên trình duyệt.

### 3. Quy trình thực thi

#### Nguyên tắc cốt lõi

1. **Tách UI test khỏi dữ liệu staging chập chờn:** Dùng `page.route()` để trả về đúng JSON dự đoán được (`200`, `400`, `500`) khi kiểm tra khả năng render và xử lý trạng thái của frontend.
2. **Tăng tốc chạy 3–5 lần:** Chặn hoặc stub các dịch vụ analytics, telemetry bên thứ 3 và media nặng không phục vụ test.
3. **Kiểm tra khả năng chịu lỗi (Chaos):** Bắt buộc kiểm thử xem UI có bị màn hình trắng (WSOD) hay hiện raw JSON khi mạng chập chờn, mất kết nối hoặc gateway trả `502`/`503`/`504` hay không.

#### Các mẫu chặn & giả lập mạng trên Playwright

##### Mẫu A: Trả về JSON stub cố định
```typescript
await page.route('**/api/v1/user/profile', async (route) => {
  await route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      id: 'USR_AUTO_99',
      username: 'qa_sentinel',
      roles: ['ADMIN_OPERATOR'],
      permissions: ['READ', 'WRITE', 'EXECUTE']
    })
  });
});
```

##### Mẫu B: Chỉnh sửa response thật (Passthrough Mutation)
```typescript
await page.route('**/api/v1/reports', async (route) => {
  const response = await route.fetch();
  const json = await response.json();
  json.totalItems = 999999; // Kiểm tra biên phân trang / tràn số trên UI
  await route.fulfill({ response, json });
});
```

##### Mẫu C: Giả lập lỗi 500 & mạng chậm
```typescript
await page.route('**/api/v1/checkout', async (route) => {
  await route.fulfill({
    status: 500,
    contentType: 'application/json',
    body: JSON.stringify({ errorCode: 'ERR_PAYMENT_DOWN', message: 'Gateway unreachable' })
  });
});
```

##### Mẫu D: Giả lập 3G chậm bằng CDP & kiểm tra nút submit bị khóa khi đang gửi
```typescript
const client = await page.context().newCDPSession(page);
await client.send('Network.emulateNetworkConditions', {
  offline: false,
  latency: 3500,
  downloadThroughput: ((500 * 1024) / 8),
  uploadThroughput: ((500 * 1024) / 8),
  connectionType: 'cellular3g',
});

await page.goto('/orders');
const submitBtn = page.locator('button[type="submit"]');
if (await submitBtn.isVisible()) {
  await expect(submitBtn).toBeDisabled();
}
```

##### Mẫu E: Giả lập rớt mạng (offline) rồi kết nối lại
```typescript
const draftId = crypto.randomUUID();
const title = 'Offline draft ' + draftId;
await draftPage.open();

try {
  await context.setOffline(true);
  await draftPage.saveLocalDraft({ draftId, title });
  const row = draftPage.rowFor(draftId);
  await expect(row).toContainText('Pending sync');

  await context.setOffline(false);
  await expect(row).toContainText('Synced');
  await draftPage.reload();
  await expect(draftPage.rowFor(draftId)).toContainText(title);
} finally {
  try {
    await context.setOffline(false);
  } finally {
    await draftStore.removeIfPresent(draftId);
  }
}
```

#### Checklist thực hành tốt
- Luôn khai báo `page.route()` **trước** khi gọi `page.goto()`.
- Form quan trọng phải disable nút submit trong lúc đang gửi request để tránh bấm đúp.
- Lỗi `502/503/504` phải hiện thông báo thân thiện cho người dùng, không để trắng trang.
- Sinh fixture route mẫu qua `tools/api/network_mock_shield.py` và rà soát file HAR đã ghi bằng `tools/api/vcr_cassette_guard.py` trước khi commit.

### 4. Tiêu chí nghiệm thu (DoD)

1. Route mock khớp đúng URL pattern, phương thức HTTP và status code.
2. Kịch bản tiêm lỗi mạng xác nhận giao diện xuống cấp nhẹ nhàng, không crash.
3. Toàn bộ route handler được dọn sạch hoặc reset context sau mỗi test.

### 5. Bàn giao

- **Đầu ra:** Bộ route handler Playwright/HAR, mock payload và kịch bản kiểm thử chịu lỗi mạng.
- **Bước tiếp theo:** `api-engineer` / `test-runner`.
