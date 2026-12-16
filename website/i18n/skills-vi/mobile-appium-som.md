## Kiểm thử Mobile Appium theo chuẩn Screen Object Model (SOM)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Viết mới, refactor hoặc chạy bộ test mobile native / hybrid trên Android (UIAutomator2) và iOS (XCUITest) bằng Appium theo kiến trúc Screen Object Model (SOM).
- **Phạm vi:** Các quy trình thuộc nhóm `01-web-automation` liên quan tới `mobile-appium-som`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không dùng tọa độ màn hình cố định hoặc XPath cây dài dễ vỡ (`//android.widget.FrameLayout[1]/...`).
  - Không dùng sleep cứng cho chuyển màn hình; dùng `WebDriverWait` + `ExpectedConditions` của Appium.
  - Không trộn lẫn selector Android và iOS trong cùng một hàm mà không tách lớp SOM theo nền tảng.
- **Phân tách với kỹ năng lân cận:**
  - `clean-pom-crafter` xử lý Web POM; `mobile-appium-som` xử lý Mobile SOM cho Appium; `mobile-maestro-detox-patterns` xử lý Maestro YAML và Detox.

### 3. Quy trình thực thi

#### Các nguyên tắc kiến trúc bắt buộc

1. **Screen Object Model (SOM):** Các class màn hình kết thúc bằng hậu tố `Screen` (`LoginScreen.java`, `HomeScreen.ts`, `CheckoutScreen.py`) và kế thừa từ `BaseScreen`. Mọi `AppiumBy`, thao tác vuốt chạm và wait đều đóng gói bên trong Screen class.
2. **Không để selector thô trong file test:** File test chỉ gọi phương thức nghiệp vụ trên Screen class; cấm `findElement`, `AppiumBy` hay XPath trực tiếp trong file test.
3. **Tách cấu hình thiết bị & driver:** Capabilities nằm trong file config (`caps.json`) hoặc biến môi trường; luôn gọi `driver.quit()` trong khối teardown.
4. **100% UTF-8 No BOM** trên mọi file mã nguồn mobile.

#### Thang ưu tiên selector 5 bậc cho Mobile

| Bậc | Chiến lược selector | Nền tảng | Ví dụ cú pháp | Ghi chú |
|:---:|---|---|---|---|
| **1** | **Accessibility ID / Content-Desc** | Cả Android & iOS | `AppiumBy.accessibilityId("btn_login")` | Ưu tiên số 1, bền vững nhất khi đổi UI |
| **2** | **Resource-ID** | Android (UIAutomator2) | `AppiumBy.id("com.example.app:id/input_user")` | Ổn định qua nhiều ngôn ngữ và bản build |
| **3** | **iOS Predicate String** | iOS (XCUITest) | `AppiumBy.iOSNsPredicateString("label == 'Sign In' AND visible == 1")` | Nhanh, hỗ trợ gốc từ Apple |
| **4** | **iOS Class Chain** | iOS (XCUITest) | `AppiumBy.iOSClassChain("**/XCUIElementTypeButton[\`label == 'Submit'\`]")` | Định vị trực tiếp theo phân cấp |
| **5** | **XPath tương đối (giải pháp cuối)** | Dự phòng | `AppiumBy.xpath("//android.widget.TextView[@text='Confirm']")` | Chỉ lọc theo thuộc tính, tránh cây sâu |

#### Đồng bộ, cuộn thông minh & xử lý bàn phím

1. **0 sleep cứng:** Luôn dùng `WebDriverWait` với timeout rõ ràng.
2. **Cuộn tới phần tử trước khi bấm (Scroll-to-View):**
   - **Android (`UiScrollable`):**
   ```java
   String scrollExpr = "new UiScrollable(new UiSelector().scrollable(true)).scrollIntoView(new UiSelector().text(\"Target Item\"))";
   driver.findElement(AppiumBy.androidUIAutomator(scrollExpr));
   ```
   - **iOS (`mobile: scroll`):**
   ```java
   Map<String, Object> params = new HashMap<>();
   params.put("direction", "down");
   params.put("predicateString", "label == 'Target Item'");
   driver.executeScript("mobile: scroll", params);
   ```
3. **Ẩn bàn phím có điều kiện:** Chỉ ẩn bàn phím khi nó đang che mất nút cần bấm và kịch bản cho phép:
   ```java
   if (mayDismissKeyboard && targetIsOccluded && driver.isKeyboardShown()) {
       driver.hideKeyboard();
   }
   ```

#### Vòng đời ứng dụng & kiểm thử độ bền

- Bật `autoGrantPermissions: true` trong capabilities Android để tránh popup quyền hệ thống chặn pipeline.
- Kiểm tra giữ phiên khi đưa app xuống nền bằng `driver.runAppInBackground(Duration.ofSeconds(5))`.
- Dùng dữ liệu test có timestamp/UUID duy nhất và xóa sạch dữ liệu đã tạo trong teardown.
- Kết hợp kiểm tra bảo mật **OWASP MASVS v2.1** (`AndroidManifest.xml`, `network_security_config.xml`, `Info.plist`), hiệu năng **Android Vitals / iOS MetricKit** (`dumpsys gfxinfo` / JSON SLA) và gián đoạn phần cứng bằng:
  ```bash
  synapse lab mobile-guard --audit-manifest AndroidManifest.xml \
    --audit-network-config network_security_config.xml \
    --audit-perf-report gfxinfo.txt --gate --json
  ```

#### Chuẩn hóa bảo mật Mobile 2026 (OWASP MASTG v2.0.0)
- Kết hợp kiểm thử hồi quy chức năng Appium SOM với bộ kiểm tra **OWASP MASTG v2.0.0** (phiên bản tái cấu trúc mô-đun hoàn tất năm 2026) cho lưu trữ cục bộ an toàn, certificate pinning và chống giả mạo tham số IPC/deep-link. Ma trận đầy đủ: `references/owasp_mastg_v2_matrix.md`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Mọi Screen class kế thừa `BaseScreen` và đóng gói sạch locator native.
2. Thao tác chạm và cuộn dùng cơ chế chờ động, không có sleep cứng.
3. 0 locator thô nằm trong file kịch bản test mobile.

### 5. Bàn giao

- **Đầu ra:** Bộ Screen Object Class (`SOM`), cấu hình W3C capabilities JSON và bộ script test Appium.
- **Bước tiếp theo:** `pom-crafter` / `test-runner`.
