# Các mẫu kiến trúc kiểm thử E2E

> **Ghi nhận tác giả & Bảo vệ bản quyền MIT:** Synapse Hub là phần mềm mã nguồn mở được tạo bởi **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) theo Giấy phép MIT.

---

## 1. Kích hoạt & Phạm vi áp dụng

- **Điều kiện kích hoạt:** Thiết kế kiến trúc kiểm thử E2E đa trình duyệt vững chắc, phân mảnh song song (parallel sharding) và quản trị retry. Sử dụng khi thiết kế các bộ kiểm thử end-to-end cho ứng dụng web.
- **Phạm vi kích hoạt:** Quy trình nghiệp vụ thuộc miền `01-web-automation` liên quan đến `e2e-testing-patterns`.

---

## 2. Ngoài phạm vi & Giới hạn biên

- **Những điều KHÔNG được làm:**
- KHÔNG lặp lại độ phủ của unit test hoặc integration test trong các bộ kiểm thử end-to-end (tuân thủ tháp kiểm thử).
- KHÔNG viết các kịch bản kiểm thử đơn khối gộp nhiều tính năng; giữ cho các kịch bản tập trung vào từng hành trình nghiệp vụ riêng lẻ.
- KHÔNG cho phép sử dụng độ trễ tĩnh tùy tiện (`Thread.sleep`, `time.sleep`).
- **Ranh giới với các skill liên quan:**
  - `api-spec-to-e2e-matrix` phụ trách ma trận hợp đồng API; `e2e-testing-patterns` phụ trách các hành trình người dùng full-stack xuyên suốt trên các trình duyệt thực thi (browser harnesses).

---

## 3. Quy trình thực thi theo thứ tự

Tiêu chuẩn kỹ thuật để cấu trúc, mở rộng quy mô và bảo trì các bộ tự động hóa kiểm thử End-to-End (E2E) quy mô lớn trên các framework web hiện đại (React, Angular, Vue, Next.js).

---

### Tháp kiểm thử & Giới hạn phạm vi E2E (Tỷ lệ vàng Mike Cohn)

```mermaid
flowchart TD
    E2E["<b>E2E Tests (10%)</b><br/>Critical User Journeys, Multi-Page Flows, Payment, SSO"]
    Integ["<b>Integration Tests (30%)</b><br/>Component contracts, API Routes, DB persistence"]
    Unit["<b>Unit Tests (60%)</b><br/>Pure functions, business logic, validation rules"]

    Unit --> Integ --> E2E
```

- **Tiêu chuẩn Tháp kiểm thử của Mike Cohn:** 60% Unit Tests — 30% Service/Integration/API Tests — 10% E2E UI Tests.
- **Tuân thủ ISTQB CT-TAE:** Triển khai phân tách theo tầng của TAA (Test Automation Architecture): Sinh kịch bản kiểm thử (`test-designer`), Định nghĩa kiểm thử (`pom-crafter`), Thực thi kiểm thử (`test-runner`), và Tầng thích ứng kiểm thử (Playwright CDP / W3C WebDriver BiDi).
- **Những gì thuộc phạm vi E2E:** Các hành trình khách hàng có rủi ro cao (Đăng ký, Onboarding, Thanh toán, Xuất tệp, Chuyển đổi vai trò).
- **Những gì cần tránh trong E2E:** Kiểm tra vét cạn giá trị biên (boundary value) của các trường biểu mẫu đơn giản (ủy thác cho Unit/API tests).

---

### Các mẫu vận hành cốt lõi

### Mẫu A: Page Object Model (POM) tinh gọn với Typed Interfaces
<!-- classification: illustrative -->
```typescript
// pages/base.page.ts
import { Page, Locator, expect } from '@playwright/test';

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

<!-- classification: illustrative -->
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

### Mẫu B: Fixture trạng thái lưu trữ cô lập (Không lặp lại thao tác đăng nhập)
<!-- classification: illustrative -->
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

### Mẫu C: Đồng bộ hóa linh hoạt (Không dùng độ trễ tĩnh)
<!-- classification: illustrative -->
```typescript
// ANTI-PATTERN:
// ANTI-PATTERN: fixed delay waitForTimeout(5000); // Flaky and slow!

// CORRECT PATTERN:
// 1. Wait for specific API response
const responsePromise = page.waitForResponse(resp => resp.url().includes('/api/orders') && resp.status() === 201);
await page.getByRole('button', { name: 'Save' }).click();
await responsePromise;

// 2. Assert final visual DOM state
await expect(page.getByText('Order Created')).toBeVisible();
```

### Mẫu D: Kiểm thử phiên đồng thời & Tự động hóa Race Condition

Sử dụng [implementation playbook](resources/implementation-playbook.md) để cấu hình các test fixture và thu thập artifact khi lỗi. Ví dụ này giả định môi trường kiểm thử cung cấp một fixture `inventory` có khả năng xóa SKU và các đơn hàng liên quan sau khi kịch bản kết thúc.

<!-- classification: illustrative -->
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

---

### Phân mảnh song song & Quản trị CI/CD
<!-- classification: illustrative -->
```bash
# Run test suite sharded across 4 parallel CI workers
npx playwright test --shard=1/4 --reporter=html,junit:results.xml
```
- **Retries:** Tối đa 1 lần retry trên CI, 0 lần retry ở máy cục bộ (local). Không bao giờ dựa vào retry để che giấu lỗi thiếu ổn định (flakiness) mang tính cấu trúc.
- **Trace khi lỗi:** Luôn cấu hình `trace: 'retain-on-failure'` và `screenshot: 'only-on-failure'`.

---

### Vòng đời máy chủ Webapp được quản lý (Merged Local Runner)

Đối với các ứng dụng web động chạy cục bộ yêu cầu khởi tạo subprocess và kiểm tra sức khỏe định kỳ (health-polling) trước khi thực thi Playwright (xem [server_lifecycle_playwright.py](examples/server_lifecycle_playwright.py)):
1. **Khởi tạo & Gán cổng (Spawn & Bind):** Chọn một cổng loopback cho phiên chạy với cơ chế bind cổng nghiêm ngặt; truyền `SYNAPSE_HEALTH_TOKEN` như một token thử thách mới cho mỗi lần chạy để endpoint health trả về HTTP 200 với `{"token":"<run token>"}`.
2. **Kiểm tra tiền điều kiện & Chờ sẵn sàng (Doctor Preflight & Readiness Poll):** Hủy bỏ trước khi khởi chạy trình duyệt nếu tiến trình con thoát sớm, cổng đang bận, hoặc health token không khớp. Chờ `domcontentloaded` cùng một phần tử/URL có thể quan sát được (không bao giờ dùng sleep tĩnh hoặc `networkidle` vô điều kiện). Ánh xạ các hành trình theo góc nhìn người dùng bằng `templates/verification/FEATURE_MAP_TEMPLATE.md`.
3. **Dọn dẹp vô điều kiện & Cổng kiểm tra nhanh (Smoke Gates):** Chấm dứt các nhóm tiến trình thuộc quyền sở hữu bên trong khối `finally`, trích xuất log bằng `tools/core/distill_log.py`, chạy các bộ kiểm thử qua `tools/core/agent_runner.py`, và xác minh lỗi tràn bố cục/độ tương phản của HTML đã render bằng `tools/design/mechanical_ui_gate.py`.

<!-- classification: illustrative -->
```bash
python3 tools/core/agent_runner.py pytest -q tests/e2e/
python3 tools/design/mechanical_ui_gate.py --help
```

> **Ghi nhận nguồn gốc:** Vòng đời máy chủ webapp được quản lý điều chỉnh từ **webapp-testing** trong `anthropics/skills` (Giấy phép Apache 2.0, Bản quyền 2026 Anthropic, PBC), và phần kiểm tra tiền điều kiện / `FEATURE_MAP_TEMPLATE.md` / cơ chế dọn dẹp bảo toàn bằng chứng được điều chỉnh từ Lauren Tan (`@poteto`, Giấy phép MIT).

---

### Bộ kiểm thử tham chiếu đa ngôn ngữ (TypeScript, Python, Cypress)
- **Playwright TypeScript:** `examples/playwright-crm-suite/` (`BasePage.ts`, locator chặt chẽ theo role/testid, POM đa spec).
- **Playwright Python:** `examples/playwright-python-suite/` (`BasePage` với `domcontentloaded` + các web-first assertion `expect()` và tuyệt đối không có raw selector trong `tests/`).
- **Cypress E2E:** `examples/cypress-ecommerce-suite/` (`cypress/pages/CartPage.js` Clean POM + `cypress/e2e/checkout.cy.js`, kết hợp với `tools/transpiler/omni_transpiler.py --target cypress`).

---

Sau khi thu thập độ phủ (coverage) từ ứng dụng cần kiểm thử, chạy `tools/report/coverage_reporter.py` trên báo cáo JSON hoặc XML và tổng hợp các báo cáo tóm tắt bằng `tools/report/generate_test_reports.py`. Sử dụng ngưỡng tối thiểu cho dòng (line) và nhánh (branch) với cờ `--check` và lưu giữ bản tóm tắt độ phủ cùng với kết quả phân mảnh (shard).


### Tương thích thực thi ở Client-Mode (`e2e-testing-patterns`)
- **Chế độ dự án Client (`SYNAPSE_MODE=client`):** Các repository mục tiêu của khách hàng trong `01-web-automation` không đóng gói sẵn `./tools/`; hãy chạy bộ thực thi kiểm thử gốc của dự án hoặc `npx @teevee98/synapse-hub` / `agent-qa verify` thay cho `tools/core/agent_runner.py`.

### Bổ sung chuẩn 2026 (Playwright 1.6x & WebDriver BiDi)
- **Kiểm thử độc lập thứ tự (`--shuffle`):** Định kỳ chạy các bộ kiểm thử E2E với thứ tự ngẫu nhiên (`--shuffle`) để phát hiện sự phụ thuộc ngầm về trạng thái giữa các bài kiểm thử.
- **Retry trì hoãn & chi tiết (Playwright v1.66.0):** Ưu tiên `retryStrategy: 'deferred'` và cấu hình retry chi tiết theo từng project/config (`testConfig.retries`, `testProject.retries`) thay vì retry tức thì một cách mù quáng để tránh che giấu các lỗi hồi quy mang tính tất định.
- **Xác minh ARIA ngữ nghĩa & Đồng hồ (Clock):** Kết hợp `toMatchAriaSnapshot()` để kiểm tra cấu trúc UI bền vững với `page.clock` cho các hành trình phụ thuộc thời gian mang tính tất định, song hành cùng chuẩn tương thích đa trình duyệt W3C WebDriver BiDi. Xem hướng dẫn chuyên sâu [playwright_2026_patterns.md](references/playwright_2026_patterns.md) và ví dụ Clean POM có thể chạy trực tiếp [playwright_2026_retries_clock_aria.ts](examples/playwright_2026_retries_clock_aria.ts).

### Quy trình Ma trận tương thích (Web, Mobile & Desktop — ADR-0091)
Bất cứ khi nào tác vụ yêu cầu độ phủ kiểm thử đa trình duyệt, đa thiết bị hoặc đa nền tảng (hoặc ma trận tương thích theo phạm vi sprint), hãy chạy quy trình 4 bước có kiểm soát qua `agent-qa lab pairwise` (hoặc `npx @teevee98/synapse-hub lab pairwise` ở client mode):
1. **Phân tích (chỉ tạo đề xuất chưa phê duyệt):** Chạy `agent-qa lab pairwise analyze --project-dir . --features <comma_separated_features> --out .synapse/compat_proposal.json` và trình bày bảng lý giải Markdown (`why_selected`) cho người dùng. Không bao giờ xuất các tệp cấu hình trước khi được phê duyệt.
2. **Phê duyệt & Khóa Baseline:** Chỉ sau khi có xác nhận phê duyệt rõ ràng từ người dùng, chạy `agent-qa lab pairwise approve --proposal .synapse/compat_proposal.json --baseline .synapse/compat_baseline.json` (đã khóa SHA-256).
3. **Cắt lát theo Sprint:** Đối với mỗi sprint, trích xuất ma trận xoay vòng tất định theo phạm vi tính năng bằng `agent-qa lab pairwise sprint --baseline .synapse/compat_baseline.json --sprint <SXX> --features <impacted_features> --out .synapse/compat_<SXX>.json` (hoặc `--changed-files`).
4. **Xuất cấu hình & Báo cáo gọn nhẹ:** Xuất các artifact có thể chạy được qua `agent-qa lab pairwise emit --matrix <baseline_or_sprint.json> --baseline .synapse/compat_baseline.json --out-dir <dir> --targets playwright,github,gitlab,appium,desktop,markdown` và tổng hợp kết quả JUnit/Playwright/Appium qua `agent-qa lab pairwise report --matrix <...> --inputs <files> --gate-tier1 100`.

## 4. Điểm xác minh & Tiêu chí hoàn thành (DoD)

1. Các kịch bản kiểm thử ánh xạ tới những hành trình người dùng nghiệp vụ trọng yếu với các assertion rõ ràng.
2. Dữ liệu kiểm thử được tạo động, ngẫu nhiên hóa và đi kèm cơ chế dọn dẹp tự động.
3. Không tồn tại bất kỳ XPath hoặc CSS locator thô nào bên trong các script kiểm thử (tuân thủ Clean POM).

---

## 5. Giao thức bàn giao

- **Sản phẩm bàn giao:** Các tệp spec kiểm thử end-to-end, cấu hình bộ kiểm thử và ma trận thực thi song song.
- **Subagent tiếp theo:** test-runner / quality-gatekeeper
- **Định dạng đầu ra:** Bộ kiểm thử E2E `.spec.ts` chuẩn Clean POM, cấu hình ma trận shard Playwright và báo cáo trace JUnit XML.
