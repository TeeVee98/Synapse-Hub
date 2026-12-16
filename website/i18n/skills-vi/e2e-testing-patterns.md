## Kiến trúc kiểm thử E2E đa trình duyệt

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Thiết kế kiến trúc bộ test E2E đa trình duyệt bền vững, chia chạy song song (sharding) và thiết lập chính sách retry rõ ràng cho ứng dụng web.
- **Phạm vi:** Các quy trình thuộc nhóm `01-web-automation` liên quan tới `e2e-testing-patterns`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không ôm đồm viết lại các case vốn thuộc tầng Unit hoặc Integration lên E2E UI (tuân thủ kim tự tháp kiểm thử).
  - Không viết một file test dài ngoằng gộp nhiều tính năng; mỗi kịch bản chỉ tập trung vào một luồng nghiệp vụ trọn vẹn.
  - Không chèn lệnh delay cứng (`Thread.sleep`, `time.sleep`, `waitForTimeout`).
- **Phân tách với kỹ năng lân cận:**
  - `api-spec-to-e2e-matrix` xử lý ma trận contract API; `e2e-testing-patterns` tập trung vào hành trình người dùng đầu-cuối trên trình duyệt.

### 3. Quy trình thực thi

#### Kim tự tháp kiểm thử & phạm vi E2E (tỷ lệ Mike Cohn)

- **Tỷ lệ chuẩn:** 60% Unit Test — 30% Service / Integration / API Test — 10% E2E UI Test.
- **Nên đưa vào E2E:** Các hành trình rủi ro cao của người dùng cuối (đăng ký, onboarding, thanh toán, xuất file, chuyển quyền).
- **Không nên nhồi vào E2E:** Kiểm tra chi tiết từng giá trị biên của ô input đơn giản (đẩy về Unit hoặc API test cho nhanh).

#### Các mẫu triển khai chuẩn

##### Mẫu A: Clean POM có kiểu dữ liệu rõ ràng
```typescript
// pages/base.page.ts
import { Page, Locator } from '@playwright/test';

export abstract class BasePage {
  constructor(protected readonly page: Page) {}

  async waitForReady(): Promise<void> {
    await this.page.waitForLoadState('domcontentloaded');
  }

  async clickSafe(locator: Locator): Promise<void> {
    await locator.waitFor({ state: 'visible' });
    await locator.click();
  }
}
```

```typescript
// pages/checkout.page.ts
import { Locator, expect } from '@playwright/test';
import { BasePage } from './base.page';

export class CheckoutPage extends BasePage {
  readonly submitBtn: Locator = this.page.getByRole('button', { name: /Complete Purchase/i });
  readonly confirmationToast: Locator = this.page.getByTestId('checkout-toast');

  async completeOrder(): Promise<void> {
    await this.clickSafe(this.submitBtn);
    await expect(this.confirmationToast).toBeVisible({ timeout: 5000 });
  }
}
```

##### Mẫu B: Tái sử dụng fixture đăng nhập (không lặp lại login)
```typescript
// fixtures/auth.fixture.ts
import { test as base, Page } from '@playwright/test';

export const test = base.extend<{ authedPage: Page }>({
  authedPage: async ({ browser }, use) => {
    const context = await browser.newContext({ storageState: '.auth/user.json' });
    const page = await context.newPage();
    await use(page);
    await context.close();
  },
});
```

##### Mẫu C: Chờ đồng bộ thông minh (không dùng sleep cứng)
```typescript
// 1. Chờ đúng response API tạo đơn
const responsePromise = page.waitForResponse(resp => resp.url().includes('/api/orders') && resp.status() === 201);
await page.getByRole('button', { name: 'Save' }).click();
await responsePromise;

// 2. Assert trạng thái hiển thị cuối cùng trên UI
await expect(page.getByText('Order Created')).toBeVisible();
```

##### Mẫu D: Test race condition hai phiên mua cùng lúc
```typescript
import { randomUUID } from 'node:crypto';
import { test, expect } from '../fixtures/inventory';
import { CheckoutPage } from '../pages/checkout.page';

test('Concurrent checkout on last remaining stock enforces zero overselling', async ({
  browser, baseURL, inventory,
}) => {
  const sku = 'AUTO_' + randomUUID();
  const contexts = [];
  try {
    await inventory.seed({ sku, stock: 1 });
    contexts.push(await browser.newContext({ baseURL }));
    contexts.push(await browser.newContext({ baseURL }));
    const checkouts = await Promise.all(contexts.map(async context => {
      const checkout = new CheckoutPage(await context.newPage());
      await checkout.openForSku(sku);
      return checkout;
    }));
    const outcomes = await Promise.all(checkouts.map(checkout => checkout.completeOrder()));

    expect(outcomes.map(result => result.status).sort()).toEqual([201, 409]);
    expect(await inventory.orderCount(sku)).toBe(1);
  } finally {
    try {
      await Promise.all(contexts.map(context => context.close()));
    } finally {
      await inventory.removeIfPresent(sku);
    }
  }
});
```

#### Chia shard song song & chính sách CI/CD

```bash
# Chia bộ test ra 4 worker chạy song song trên CI
npx playwright test --shard=1/4 --reporter=html,junit:results.xml
```

- **Retry:** Tối đa 1 lần trên CI và 0 lần ở máy local; tuyệt đối không lạm dụng retry để che giấu test flaky.
- **Lưu dấu vết khi fail:** Luôn bật `trace: 'retain-on-failure'` và `screenshot: 'only-on-failure'`.

#### Quản lý vòng đời server ứng dụng cục bộ

1. **Khởi chạy & bind port:** Chọn port loopback riêng, truyền `SYNAPSE_HEALTH_TOKEN` cho từng lượt chạy để endpoint health trả HTTP 200 kèm đúng token.
2. **Kiểm tra sẵn sàng (Readiness Poll):** Dừng ngay trước khi mở trình duyệt nếu process server thoát sớm, trùng port hoặc sai token. Chờ `domcontentloaded` và phần tử mục tiêu thay vì sleep cứng hay `networkidle` vô điều kiện.
3. **Dọn dẹp chắc chắn:** Luôn tắt process group đã khởi chạy trong khối `finally`, rút gọn log bằng `tools/core/distill_log.py` và tổng hợp coverage bằng `tools/report/coverage_reporter.py`.

```bash
python3 tools/core/agent_runner.py pytest -q tests/e2e/
python3 tools/design/mechanical_ui_gate.py --help
```

> **Chế độ Client (`SYNAPSE_MODE=client`):** Trên repo dự án khách hàng không có `./tools/`, hãy chạy runner gốc (`npx playwright test`, `pytest`) hoặc `npx @teevee98/synapse-hub verify`.

#### Bổ sung chuẩn 2026 (Playwright 1.6x & WebDriver BiDi)
- **Kiểm thử độc lập thứ tự (`--shuffle`):** Định kỳ chạy bộ E2E theo thứ tự ngẫu nhiên (`--shuffle`) để phát hiện sớm trạng thái ẩn rò rỉ giữa các test case.
- **Retry trì hoãn & phân mức chi tiết (Playwright v1.66.0):** Ưu tiên `retryStrategy: 'deferred'` cùng cấu hình retry chi tiết theo từng project/config (`testConfig.retries`, `testProject.retries`) thay vì retry mù ngay lập tức để không che khuất lỗi hồi quy tất định.
- **Kiểm chứng ARIA ngữ nghĩa & đồng hồ ảo:** Kết hợp `toMatchAriaSnapshot()` để kiểm tra cấu trúc UI bền vững với `page.clock` cho các luồng phụ thuộc thời gian song song với chuẩn đa trình duyệt W3C WebDriver BiDi. Xem tài liệu chuyên sâu `references/playwright_2026_patterns.md` và ví dụ Clean POM chạy được `examples/playwright_2026_retries_clock_aria.ts`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Kịch bản E2E bám sát hành trình nghiệp vụ quan trọng và có assertion rõ ràng.
2. Dữ liệu test sinh ngẫu nhiên theo thời gian thực và được dọn sạch sau khi chạy.
3. 0 XPath / CSS selector thô nằm trong file test (tuân thủ Clean POM).

### 5. Bàn giao

- **Đầu ra:** Bộ file `.spec.ts` chuẩn Clean POM, cấu hình shard Playwright và báo cáo JUnit XML / trace.
- **Bước tiếp theo:** `test-runner` / `quality-gatekeeper`.
