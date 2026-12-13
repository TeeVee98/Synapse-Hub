## Kiểm thử đa ngôn ngữ & bản địa hóa (i18n / l10n)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Khi giá trị gốc lưu trong hệ thống (timestamp UTC, số tiền theo đơn vị nhỏ nhất, bộ đếm số nhiều hoặc khóa bản dịch) phải hiển thị chính xác trên nhiều locale, bộ chữ, múi giờ và hướng viết (`LTR` / `RTL`).
- **Phạm vi:** Nhóm `07-data-and-state` kiểm tra định dạng CLDR, tiền tệ, vỡ layout khi chữ dài, giao diện RTL, bộ gõ IME (Telex/VNI/CJK) và cơ chế fallback ngôn ngữ.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không trộn sinh mã thực thể ngẫu nhiên ở đây (`synthetic-test-data-generator` lo phần đó); dùng dữ liệu cố định qua các locale để mọi sai lệch hiển thị đều chỉ thẳng lỗi i18n.
  - Không so sánh chuỗi đã format theo locale bằng regex cứng kiểu `en-US`; luôn đối chiếu với `Intl.*` hoặc CLDR oracle.
  - Không để thao tác đổi ngôn ngữ trên UI làm sai lệch ngày ISO-8601 hay số tiền gốc lưu ở DB.
- **Phân tách với kỹ năng lân cận:** `wcag-audit-patterns` lo tương phản/screen-reader; `visual-regression-sentinel` lo diff pixel; kỹ năng này lo tính đúng đắn ngôn ngữ, định dạng và layout đa ngôn ngữ.

### 3. Quy trình thực thi

#### 7 chiều kiểm thử i18n trọng yếu

| Hạng mục | Dữ liệu chuẩn đầu vào | Lỗi hay gặp | Cách kiểm chứng |
|---|---|---|---|
| **1. Ngày giờ & DST** | ISO-8601 UTC (`2026-04-03T01:30:00Z`) | Đảo ngày/tháng (`03/04` vs `04/03`), lỗi giờ đổi mùa DST | Đối chiếu `Intl.DateTimeFormat(locale, opts)` hoặc `cldr_l10n_verifier.py` |
| **2. Tiền tệ & làm tròn** | Đơn vị nhỏ nhất kiểu int (`1500000` VND, `1999` USD, `1250` KWD) | Sai số chữ số thập phân (`0` cho VND/JPY, `2` cho USD/EUR, `3` cho KWD), nhầm `.` và `,` | Kiểm tra bằng `Intl.NumberFormat` và lưu lại không bị lệch số |
| **3. Số nhiều ICU** | Số nguyên (`0`, `1`, `2`, `5`, `21`) | Giả định chỉ có 2 dạng số ít/nhiều làm hỏng tiếng Nga/Ả Rập | Kiểm tra đủ nhóm `zero/one/two/few/many/other` |
| **4. Giãn chữ (Pseudo-l10n)** | Kéo dài chuỗi gốc thêm `+35%–40%` | Cắt chữ nút CTA, đè tiêu đề bảng, sót chữ hardcode | Chạy `--pseudo --expand 35` và assert `scrollWidth <= clientWidth` |
| **5. Giao diện RTL & BiDi** | `dir="rtl"` (`ar-SA`, `he-IL`) trộn số điện thoại/mã hóa đơn LTR | Icon mũi tên không lật, dùng `margin-left` thay vì `margin-inline-start`, đảo ngược số | Assert `dir === 'rtl'` và bọc mã LTR trong `<bdi>` |
| **6. Bộ gõ IME & Unicode** | Telex/VNI tiếng Việt, CJK IME, chuẩn NFC vs NFD | Ô input React/Angular làm rớt ký tự khi gõ dấu; tìm kiếm DB trượt do lẫn NFD/NFC | Bắn sự kiện `compositionstart..compositionend` và assert chuẩn NFC |
| **7. Fallback & thiếu key** | Locale nhánh (`fr-CA`, `pt-BR`, `es-MX`) | Lộ raw key (`checkout.btn.submit`) ra màn hình hoặc nút trắng trơn | Xác minh fallback rõ ràng (`fr-CA → fr → en`), 0 key thô |

#### Lệnh CLI & mẫu test Playwright đa locale

```bash
# Chế độ Client:
agent-qa cldr --locale vi-VN --verify-date "03/04/2026" --verify-currency "1.500.000 ₫" --json
agent-qa cldr --pseudo "Save Checkout" --expand 35 --json

# Chế độ Hub:
python3 tools/contrib/cldr_l10n_verifier.py --locale de-DE --verify-date "03.04.2026" --verify-currency "1.234,56 €" --json
```

```typescript
import { test, expect } from '@playwright/test';

const LOCALES = [
  { locale: 'vi-VN', tz: 'Asia/Ho_Chi_Minh', dir: 'ltr', expectedTotal: '1.500.000' },
  { locale: 'de-DE', tz: 'Europe/Berlin', dir: 'ltr', expectedTotal: '1.500.000' },
  { locale: 'ar-SA', tz: 'Asia/Riyadh', dir: 'rtl', expectedTotal: '1,500,000' },
];

for (const cfg of LOCALES) {
  test.describe(`i18n checkout [${cfg.locale}]`, () => {
    test.use({ locale: cfg.locale, timezoneId: cfg.tz });

    test('renders locale currency, directionality, and zero overflow', async ({ page }) => {
      await page.goto('/checkout?amountMinor=1500000');
      await expect(page.locator('html')).toHaveAttribute('dir', cfg.dir);
      await expect(page.getByTestId('order-total')).toContainText(cfg.expectedTotal);
      const overflowPx = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflowPx).toBeLessThanOrEqual(0);
    });
  });
}
```

### 4. Tiêu chí nghiệm thu (DoD)

1. Mỗi lỗi fail in đủ `(locale, timezone, canonical_input, expected_display, observed_display)` để tái hiện ngay.
2. Đổi locale rồi bấm lưu lại không làm lệch timestamp ISO-8601 hay số tiền gốc trong DB.
3. Pseudo-localization (`+35%`) và RTL không tràn ngang (`scrollWidth <= clientWidth`) và không lộ raw key.

### 5. Bàn giao

- **Đầu ra:** Báo cáo JSON kiểm tra CLDR, bảng kiểm tra tràn layout, danh sách lỗi RTL/IME và key thiếu bản dịch.
- **Bước tiếp theo:** `test-designer`.
