## Kiểm thử hồi quy giao diện (Visual Regression)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** So sánh ảnh chụp màn hình để phát hiện lỗi vỡ layout, lệch CSS, mất ảnh/icon hoặc trượt bố cục trên các kích thước màn hình khác nhau kèm che vùng động (anti-flake masking).
- **Phạm vi:** Các quy trình thuộc nhóm `06-healing-and-resilience` liên quan tới `visual-regression-sentinel`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không chụp ảnh mẫu (golden baseline) khi animation đang chạy hoặc còn đồng hồ/timestamp động chưa che.
  - Không nới rộng ngưỡng lệch pixel tùy tiện thay vì mask đúng vùng động.
  - Không tự ý ghi đè ảnh baseline khi chưa có người xem và duyệt thay đổi thiết kế.
- **Phân tách với kỹ năng lân cận:** `wcag-audit-patterns` kiểm tra chuẩn tiếp cận WCAG; kỹ năng này chuyên bắt sai lệch giao diện theo điểm ảnh và bố cục.

### 3. Quy trình thực thi

#### Nguyên tắc cốt lõi
1. **Che vùng động (Anti-Flake Masking):** Luôn mask đồng hồ, timestamp, banner quảng cáo, avatar ngẫu nhiên và con trỏ nhấp nháy trước khi chụp.
2. **Chuẩn hóa khung hình & tắt animation:** Cố định viewport (`1920x1080` cho Desktop, `390x844` cho Mobile) và bật `animations: 'disabled'`.
3. **Phân biệt rõ `threshold` và `maxDiffPixelRatio`:**

| Tham số | Ý nghĩa | Component chặt (DoD mặc định) | Full-page có mask |
| :--- | :--- | :--- | :--- |
| `threshold` | Độ nhạy chênh màu từng pixel (`0.0–1.0`, giảm nhiễu khử răng cưa GPU) | `0.1` | `0.2` |
| `maxDiffPixelRatio` | Tỷ lệ phần trăm pixel thay đổi tối đa trên toàn ảnh | `0.001` (`<= 0.1%`) | `0.005` (`<= 0.5%`, chỉ nới tới `0.02` khi có lý do font đa OS) |
| `maxDiffPixels` | Số pixel lệch tuyệt đối tối đa (cho widget nhỏ cố định) | `<= 25` px | Dùng `maxDiffPixelRatio` |

*(Ví dụ: ảnh lệch `1.0%` pixel sẽ **FAIL** ở cả mức `0.1%` và `0.5%` để soi `*-diff.png`, nhưng sẽ bị lọt nếu nới bừa lên `2.0%`.)*

#### Mẫu chuẩn trên Playwright

```typescript
// Toàn trang kèm che vùng động
await expect(page).toHaveScreenshot('landing-page.png', {
  fullPage: true,
  animations: 'disabled',
  mask: [
    page.locator('.dynamic-timestamp'),
    page.locator('.live-ticker-banner'),
    page.locator('[data-testid="unique-id-badge"]')
  ],
  threshold: 0.2,
  maxDiffPixelRatio: 0.005
});

// Riêng một component quan trọng (ngưỡng chặt 0.1%)
const dataTable = page.locator('.custom-data-table');
await expect(dataTable).toHaveScreenshot('table-component-default.png', {
  animations: 'disabled',
  threshold: 0.1,
  maxDiffPixelRatio: 0.001
});

// Kiểm tra thêm Dark Mode
await page.emulateMedia({ colorScheme: 'dark' });
await expect(page).toHaveScreenshot('dashboard-dark.png');
```

#### Quy trình xử lý khi Visual Test fail
1. Mở ảnh so sánh `*-diff.png`.
2. Phân loại: **Lỗi hồi quy thật** (vỡ CSS/layout) hay **Thay đổi thiết kế có chủ đích**.
3. Nếu cố ý đổi thiết kế (đã được duyệt): cập nhật baseline bằng `npx playwright test --update-snapshots`.
4. Nếu là lỗi: log bug kèm ảnh đối chiếu trước/sau.
- Với vùng động và kiểm tra bố cục độc lập, có thể dùng thêm `tools/design/smart_visual_masker.py`, `tools/design/visual_diff_canvas.py` và `tools/design/mechanical_ui_gate.py`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Mọi vùng động (spinner, timestamp, animation) đã được che trước khi chụp.
2. Tỷ lệ lệch nằm trong ngưỡng chuẩn (`<= 0.1%` cho component, `<= 0.5%` cho full-page).
3. Báo cáo fail khoanh rõ vùng tọa độ pixel bị lệch.

### 5. Bàn giao

- **Đầu ra:** Bộ ảnh baseline, ảnh diff đánh dấu vùng lệch và báo cáo phân tích hồi quy giao diện.
- **Bước tiếp theo:** `quality-gatekeeper`.
