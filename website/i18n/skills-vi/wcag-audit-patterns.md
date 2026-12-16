## Kiểm tra khả năng tiếp cận WCAG 2.2 (A/AA)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Kiểm tra mức độ tuân thủ WCAG 2.2 (cấp A và AA), điều hướng bàn phím (`Tab` / `Shift+Tab` / `Esc`), độ tương phản màu, kích thước vùng bấm và vai trò ARIA trên ứng dụng web.
- **Phạm vi:** Các quy trình thuộc nhóm `05-security-and-compliance` liên quan tới `wcag-audit-patterns`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không chỉ dựa vào quét tự động bằng `axe-core` (công cụ tự động chỉ bắt được khoảng 30–40% tiêu chí WCAG).
  - Không bỏ qua kiểm tra luồng bấm phím `Tab`, bẫy focus trong modal và trải nghiệm screen reader.
  - Không bỏ qua kiểm tra độ tương phản ở cả hai giao diện Sáng (Light) và Tối (Dark).
- **Phân tách với kỹ năng lân cận:** `playwright-live-interaction` soi DOM selector; kỹ năng này đánh giá tuân thủ chuẩn WCAG 2.2 A/AA.

### 3. Quy trình thực thi

#### Bảng tiêu chí WCAG 2.2 trọng yếu

| Tiêu chí | Mã quy tắc | Cấp | Yêu cầu kiểm chứng |
| :--- | :--- | :--- | :--- |
| **Nội dung phi văn bản** | WCAG 1.1.1 | A | Ảnh mang nghĩa phải có `alt` mô tả; ảnh trang trí dùng `alt=""`, `role="presentation"` hoặc `aria-hidden="true"` |
| **Liên kết nhãn form** | WCAG 1.3.1 | A | `<input>`, `<select>` gắn với `<label>` qua `id/for` hoặc `aria-label` |
| **Độ tương phản chữ** | WCAG 1.4.3 | AA | Chữ thường `>= 4.5:1`; chữ lớn (`>= 18pt` hoặc đậm `14pt`) `>= 3:1` |
| **Điều hướng bàn phím** | WCAG 2.1.1 | A | Mọi thành phần tương tác đều focus được bằng `Tab` và thấy rõ viền focus |
| **Không bẫy bàn phím** | WCAG 2.1.2 | A | Modal phải thoát được bằng `Esc` và trả focus về nút mở ban đầu |
| **Focus không bị che** | WCAG 2.4.11 | AA | Phần tử đang focus không bị thanh sticky header/footer che khuất (WCAG 2.2) |
| **Kích thước vùng bấm** | WCAG 2.5.8 | AA | Nút/link tối thiểu `24 × 24 px` hoặc đủ khoảng cách bù tâm 24px (WCAG 2.2) |
| **Đăng nhập dễ tiếp cận** | WCAG 3.3.8 | AA | Hỗ trợ dán mật khẩu / password manager / passkey, không ép giải đố nhận thức (WCAG 2.2) |

#### Mẫu A: Quét tự động bằng `@axe-core/playwright` (ghi log rõ vùng loại trừ)
```typescript
import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

test('verify WCAG 2.2 Level AA compliance on dashboard', async ({ page, dashboardPage }, testInfo) => {
  await dashboardPage.open();
  await page.waitForLoadState('domcontentloaded');

  const excludedSelectors = [
    { selector: '.legacy-third-party-widget', reason: 'Vendor iframe tracked under A11Y-412; audited manually' },
  ];

  let builder = new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']);
  for (const entry of excludedSelectors) {
    builder = builder.exclude(entry.selector);
  }
  const results = await builder.analyze();

  await testInfo.attach('axe-exclusions.json', {
    body: JSON.stringify({ excludedSelectors, scannedUrl: page.url() }, null, 2),
    contentType: 'application/json',
  });

  expect(results.violations).toEqual([]);
});
```

#### Mẫu B: Kiểm tra vòng lặp `Tab` / `Shift+Tab` và phím `Escape` trong Modal
```typescript
test('modal dialog traps keyboard focus on Tab/Shift+Tab and closes on Escape', async ({ page }) => {
  await page.goto('/settings');
  const trigger = page.getByRole('button', { name: 'Edit Profile' });
  await trigger.click();

  const modal = page.getByRole('dialog', { name: 'Edit Profile' });
  await expect(modal).toBeVisible();

  const firstFocusable = modal.getByRole('textbox', { name: 'Username' });
  const lastFocusable = modal.getByRole('button', { name: 'Save Changes' });

  await expect(firstFocusable).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(lastFocusable).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(firstFocusable).toBeFocused();

  await page.keyboard.press('Escape');
  await expect(modal).toBeHidden();
  await expect(trigger).toBeFocused();
});
```

#### Lệnh CLI kiểm toán WCAG & xuất báo cáo VPAT 2.5
```bash
# Quét file HTML cục bộ hoặc URL trực tiếp
python tools/contrib/wcag_audit.py path/to/page.html -o docs/wcag_audit_report.md
python tools/contrib/wcag_audit.py https://staging.example.com --url -o docs/wcag_audit_report.md
agent-qa wcag-audit path/to/page.html

# Xuất báo cáo chuẩn Section 508 & EN 301 549 VPAT 2.5
agent-qa vpat --url https://staging.example.com --out-md docs/VPAT_REPORT.md
```

#### Ghi chú ISO/IEC 40500:2025 (Tiêu chuẩn quốc tế WCAG 2.2)
- **Đồng bộ ISO:** WCAG 2.2 đã được chuẩn hóa chính thức thành **ISO/IEC 40500:2025**; coi tiêu chí cũ `4.1.1 Parsing` là lỗi thời và chuyển sang kiểm chứng role/state ARIA ngữ nghĩa (`toMatchAriaSnapshot()` + `axe-core`).

### 4. Tiêu chí nghiệm thu (DoD)

1. Quét tự động `axe-core` / Playwright đạt `0` vi phạm WCAG 2.2 Level A & AA.
2. Đã kiểm tra thủ công thứ tự phím `Tab`, viền focus rõ ràng và trả focus sau khi đóng modal.
3. Báo cáo ánh xạ rõ từng lỗi về mã tiêu chí WCAG 2.2 kèm đoạn CSS/HTML sửa lỗi và hỗ trợ xuất VPAT 2.5.

### 5. Bàn giao

- **Đầu ra:** Báo cáo kiểm tra WCAG 2.2 AA, danh sách selector vi phạm, snippet sửa lỗi và spec Clean POM a11y.
- **Bước tiếp theo:** `quality-gatekeeper`.
