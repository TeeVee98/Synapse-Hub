## Kiểm thử Mobile bằng Maestro & Detox

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Viết hoặc refactor flow kiểm thử UI mobile bằng YAML trên Maestro (`.maestro/*.yaml`), xây dựng bộ gray-box test tốc độ cao bằng Detox (`e2e/*.e2e.ts`) cho React Native, xử lý deep link, quyền hệ điều hành và tình huống gián đoạn app trên iOS Simulator / Android Emulator.
- **Phạm vi:** Nhóm `01-web-automation` cho ứng dụng native iOS/Android, React Native và Flutter.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không chạm theo tọa độ màn hình (`point: "50%,80%"` hay `{ x: 100, y: 200 }`) khi đã có `testID` hoặc accessibility label.
  - Không chèn sleep cứng; dùng cơ chế tự chờ của Maestro (`extendedWaitUntil`) hoặc đồng bộ gray-box tự động của Detox.
  - Không commit file binary mobile (`.apk`, `.aab`, `.ipa`) hay mật khẩu test vào Git.
- **Phân tách với kỹ năng lân cận:** `mobile-appium-som` dành cho bộ Appium SOM doanh nghiệp; kỹ năng này tập trung vào Maestro YAML gọn nhẹ và Detox gray-box.

### 3. Quy trình thực thi

#### Ma trận chọn công cụ (Maestro vs Detox vs Appium SOM)

| Tiêu chí | Maestro (YAML) | Detox (Gray-Box Jest/TS) | Appium SOM (WebDriver) |
|---|---|---|---|
| **Phù hợp nhất** | Smoke test & luồng người dùng nhanh trên iOS/Android/Flutter/RN | E2E tốc độ cao cho React Native, đồng bộ sâu với JS bridge | Bộ test doanh nghiệp đa app / device farm phức tạp |
| **Chống flaky** | Cao (tự chờ view ổn định + `extendedWaitUntil`) | Rất cao (theo dõi network, timer, animation) | Trung bình (phụ thuộc explicit wait) |
| **Reset trạng thái** | `launchApp: { clearState: true }` vs `false` | `device.launchApp({ newInstance: true, delete: true })` | `noReset: false` |
| **Deep link & quyền** | `openLink` + `permissions: { all: allow }` | `device.launchApp({ url, permissions: { notifications: 'YES' } })` | Lệnh `mobile:` theo driver |

#### Thứ tự ưu tiên selector

1. **Bậc 1 (`testID` / Accessibility ID):** `id: "btn_submit"` (React Native `testID`, Android `content-desc`, iOS `accessibilityIdentifier`).
2. **Bậc 2 (Nhãn hiển thị ổn định):** `tapOn: "Complete Purchase"` (tránh chuỗi động chứa giá tiền hoặc ngày giờ).
3. **Bậc 3 (Regex có phạm vi):** `tapOn: { text: "Order #\\d+" }` trong container cha chỉ khi không có Bậc 1–2.

#### Các bước triển khai

1. **Tách rõ Cold-Start và Warm-Start:** Test đăng nhập sạch bắt buộc xóa dữ liệu cũ (`clearState: true` trên Maestro / `delete: true` trên Detox) và assert thấy màn hình login trước khi nhập `${TEST_EMAIL}` / `${TEST_PASSWORD}`.
2. **Tái sử dụng subflow / Screen Object:** Tách bước login, onboarding, checkout vào `.maestro/subflows/login.yaml` (gọi qua `runFlow`) hoặc Detox Screen Object để không copy-paste.
3. **Xử lý animation vô hạn & gián đoạn app:** Trên Detox, nếu màn hình có animation chạy mãi hoặc WebSocket mở liên tục, chỉ gọi `device.disableSynchronization()` quanh đúng thao tác đó rồi bật lại ngay trong `finally`. Luôn có ít nhất 1 test đưa app xuống nền rồi mở lại để kiểm tra trạng thái form không bị mất.
4. **Kiểm tra cấu hình Manifest/Plist & chạy CI headless.**

#### Ví dụ Maestro YAML & Detox TypeScript

```yaml
# .maestro/checkout_e2e.yaml
appId: com.example.shop
---
- launchApp:
    clearState: true
    permissions:
      notifications: allow
- runFlow: subflows/login_user.yaml
- openLink: "shopapp://cart/checkout?promo=WELCOME"
- extendedWaitUntil:
    visible:
      id: "checkout_summary_card"
    timeout: 10000
- tapOn:
    id: "btn_confirm_order"
- assertVisible:
    id: "order_confirmation_badge"
```

```typescript
// e2e/auth_and_resume.e2e.ts
import { by, device, element, expect } from 'detox';

describe('Mobile Authentication & Lifecycle Resume', () => {
  beforeEach(async () => {
    await device.launchApp({ newInstance: true, delete: true, permissions: { notifications: 'YES' } });
  });

  it('logs in cleanly and preserves catalog state across app backgrounding', async () => {
    await expect(element(by.id('login_screen'))).toBeVisible();
    await element(by.id('input_email')).typeText(process.env.TEST_EMAIL!);
    await element(by.id('input_password')).typeText(process.env.TEST_PASSWORD! + '\n');
    await element(by.id('btn_submit')).tap();

    await expect(element(by.id('product_catalog_list'))).toBeVisible();
    await device.sendToHome();
    await device.launchApp({ newInstance: false });
    await expect(element(by.id('product_catalog_list'))).toBeVisible();
  });
});
```

```bash
# Chạy trên repo dự án (Client Mode):
maestro test .maestro/checkout_e2e.yaml --format junit --output reports/maestro-junit.xml
npx detox test --configuration ios.sim.release --artifacts-location reports/detox
agent-qa verify --json

# Kiểm tra OWASP MASVS v2.1 (Manifest/Network Security Config/Info.plist) & Hiệu năng Android Vitals/MetricKit:
synapse lab mobile-guard --audit-manifest AndroidManifest.xml \
  --audit-network-config network_security_config.xml \
  --audit-plist Info.plist --audit-perf-report gfxinfo.txt --gate --json
```

#### Các lỗi cần tránh ngay
- Tắt đồng bộ Detox ở mức global làm che mất lỗi race condition thật.
- Tưởng `newInstance: true` tự xóa Keychain/SharedPreferences — luôn truyền thêm `delete: true` cho test cold-start.
- Cuộn vòng lặp không giới hạn — luôn đặt `maxAttempts` / `timeout` cho `scrollUntilVisible`.

#### Chuẩn hóa bảo mật Mobile 2026 (OWASP MASTG v2.0.0)
- Đối chiếu các luồng xác thực và deep-link của Maestro/Detox với bộ test case di động tái cấu trúc của **OWASP MASTG v2.0.0** để phát hiện sớm lỗi lưu token thiếu an toàn và giả mạo deep-link.

### 4. Tiêu chí nghiệm thu (DoD)

1. Flow `.yaml` của Maestro và spec `.e2e.ts` của Detox pass linter và chạy xanh trên simulator/emulator kèm báo cáo JUnit.
2. 100% locator dùng Bậc 1–2 (`testID` / accessibility), không hardcode tọa độ hay sleep cứng.
3. Luồng cold-start xóa sạch trạng thái cũ; luồng background resume giữ nguyên dữ liệu màn hình.

### 5. Bàn giao

- **Đầu ra:** File `.maestro/*.yaml`, spec Detox E2E, log JUnit XML và báo cáo kiểm tra manifest/plist.
- **Bước tiếp theo:** `test-runner` / `quality-gatekeeper`.
