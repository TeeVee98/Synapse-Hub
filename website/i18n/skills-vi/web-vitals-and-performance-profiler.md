## Đo Core Web Vitals & soi hiệu năng trình duyệt qua CDP

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Đo Core Web Vitals (`LCP`, `CLS`, `INP`, `TTFB`), soi network waterfall qua Chrome DevTools Protocol (CDP), chẩn đoán nguyên nhân trang web tải chậm hoặc áp ngưỡng hiệu năng frontend trong CI.
- **Phạm vi:** Các quy trình thuộc nhóm `04-performance-and-load` liên quan tới `web-vitals-and-performance-profiler`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không đo hiệu năng khi đang mở DevTools hay chạy trên mạng/CPU quá mạnh không phản ánh thiết bị người dùng thật.
  - Không kết luận chỉ từ 1 lượt chạy duy nhất; cần chạy nhiều lần và lấy giá trị trung vị (median).
  - Không chỉ đo thời gian tải trang đầu mà bỏ quên độ mượt khi tương tác (`INP`) và độ lệch bố cục (`CLS`).
- **Phân tách với kỹ năng lân cận:** `backend-load-and-stress-patterns` đo tải server; kỹ năng này đo tốc độ render và trải nghiệm phía trình duyệt.

### 3. Quy trình thực thi

#### Ngưỡng chuẩn Google Core Web Vitals & W3C

- **LCP (Largest Contentful Paint):** Tốt `<= 2.5s`, Kém `> 4.0s`.
- **CLS (Cumulative Layout Shift):** Tốt `<= 0.1`, Kém `> 0.25`.
- **INP (Interaction to Next Paint):** Tốt `<= 200ms`, Kém `> 500ms` (chuẩn chính thức thay cho FID cũ).
- **TTFB (Time to First Byte):** Tốt `<= 800ms` theo W3C Navigation Timing Level 2.

#### Mẫu A: Đo TTFB & Navigation Timing Level 2 trên Playwright
```typescript
import { test, expect } from '@playwright/test';

test('audit navigation timing level 2 and ttfb on dashboard', async ({ page }) => {
  await page.goto('/dashboard');
  await page.waitForLoadState('domcontentloaded');

  const navTiming = await page.evaluate(() => {
    const navEntries = performance.getEntriesByType('navigation') as PerformanceNavigationTiming[];
    if (!navEntries || navEntries.length === 0) return null;
    const nav = navEntries[0];
    return {
      ttfb: Math.round(nav.responseStart - nav.requestStart),
      domContentLoaded: Math.round(nav.domContentLoadedEventEnd - nav.startTime),
      loadComplete: Math.round(nav.loadEventEnd - nav.startTime),
      transferSize: nav.transferSize,
    };
  });

  expect(navTiming).not.toBeNull();
  expect(navTiming!.ttfb).toBeLessThan(800);
});
```

#### Mẫu B: Đo độ trễ tương tác (INP proxy) fail-closed qua `PerformanceObserver`
```typescript
test('audit lab interaction latency (INP proxy) on button click', async ({ page, checkoutPage }) => {
  await checkoutPage.open();
  await page.waitForLoadState('domcontentloaded');

  await page.evaluate(() => {
    (window as any).__labInpState = { observedCount: 0, interactionIds: [] as number[], maxDuration: null as number | null };
    const observer = new PerformanceObserver((list) => {
      const state = (window as any).__labInpState;
      for (const entry of list.getEntries() as any[]) {
        if (typeof entry.duration === 'number') {
          state.observedCount += 1;
          if (entry.interactionId) state.interactionIds.push(entry.interactionId);
          if (state.maxDuration === null || entry.duration > state.maxDuration) state.maxDuration = entry.duration;
        }
      }
    });
    observer.observe({ type: 'event', buffered: true, durationThreshold: 16 } as any);
  });

  await checkoutPage.submitOrder();
  await page.waitForFunction(() => ((window as any).__labInpState?.observedCount ?? 0) > 0, { timeout: 3000 }).catch(() => {});

  const inp = await page.evaluate(() => (window as any).__labInpState);
  if (!inp || inp.observedCount === 0 || inp.maxDuration === null) {
    throw new Error('UNMEASURED_INP: PerformanceObserver captured 0 interaction entries (fail-closed)');
  }
  expect(inp.maxDuration).toBeLessThan(200);
});
```

#### Mẫu C: Giả lập Fast 3G + giảm tốc CPU 4x qua CDP & bắt API chậm
```typescript
const client = await page.context().newCDPSession(page);
await client.send('Network.emulateNetworkConditions', {
  offline: false,
  latency: 150,
  downloadThroughput: (1.6 * 1024 * 1024) / 8,
  uploadThroughput: (750 * 1024) / 8,
});
await client.send('Emulation.setCPUThrottlingRate', { rate: 4 });
```

- Khi cần soi rò rỉ bộ nhớ trình duyệt sau nhiều lần điều hướng, chụp 2 heap snapshot `t0` và `t1` rồi so sánh bằng `tools/perf/heap_leak_analyzer.py --t0 ... --t1 ...`.
- Luôn áp dụng bộ 7 câu hỏi kiểm chứng benchmark (chạy xen kẽ tối thiểu 5 lượt `A, B, A, B…` cùng cấu hình build và throttling) trước khi kết luận trang nhanh lên hay chậm đi.

### 4. Tiêu chí nghiệm thu (DoD)

1. Đo đủ `LCP`, `CLS` và độ trễ tương tác (`INP` có `observedCount > 0`, fail-closed `UNMEASURED_INP` nếu không thu được mẫu).
2. Có giả lập băng thông/CPU phù hợp thiết bị mục tiêu và ghi rõ số mẫu đo.
3. Chỉ rõ phần tử DOM gây `LCP`/`CLS` cao và các endpoint chậm `> 2000ms`.

### 5. Bàn giao

- **Đầu ra:** Báo cáo JSON Core Web Vitals (`LCP`, `CLS`, `INP`), trace network waterfall slow-4G và báo cáo chênh lệch JS heap.
- **Bước tiếp theo:** `perf-engineer`.
