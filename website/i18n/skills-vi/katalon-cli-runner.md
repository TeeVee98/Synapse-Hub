## Chạy bộ test Katalon CLI & KRE headless

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Chạy các bộ test Katalon và Gradle ở chế độ headless, tích hợp Katalon Runtime Engine (KRE) vào CI/CD và tự động dọn dẹp driver trình duyệt sau khi chạy.
- **Phạm vi:** Các quy trình thuộc nhóm `01-web-automation` liên quan tới `katalon-cli-runner`.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không để sót tiến trình Katalon hoặc browser driver chạy ngầm sau khi kết thúc.
  - Không viết cứng license API key trong script lệnh; luôn đọc qua biến môi trường (`$KATALON_API_KEY`).
  - Không bỏ qua bước kiểm tra nhanh (UTF-8 No BOM, môi trường) trước khi chạy suite nặng.
- **Phân tách với kỹ năng lân cận:**
  - `e2e-testing-patterns` xử lý Playwright/Cypress; `katalon-cli-runner` phụ trách riêng CLI của Katalon Studio / KRE.

### 3. Quy trình thực thi

#### Chiến lược chọn chế độ chạy theo license

| Trạng thái license | Chế độ khuyên dùng | Tốc độ phản hồi | Chi phí |
|---|---|:---:|:---:|
| **Có KRE License** | **Chế độ 1: Headless KRE CLI** (CI/CD hoặc Terminal) | Chạy theo batch | Có phí |
| **Không có License** | **Chế độ 2A: Katalon Studio GUI (Free)** (nghiệm thu suite) | 5–10 phút | **$0** |
| **Không có License** | **Chế độ 2B: Playwright Live Interaction** (soi selector / check logic) | **< 200 ms** | **$0** |

#### Bước 1: Kiểm tra tiền trạm (UTF-8 No BOM)

```bash
python3 -c "
import glob
for p in glob.glob('Keywords/**/*.groovy', recursive=True) + glob.glob('Scripts/**/*.groovy', recursive=True):
    with open(p, 'rb') as fp:
        assert fp.read(3) != b'\xef\xbb\xbf', f'BOM detected: {p}'
print('[PASS] Pre-flight passed: 100% UTF-8 No BOM')
"
```

#### Bước 2: Xử lý hết hạn license & dọn tiến trình theo đúng phạm vi lượt chạy

1. **Khi hết quota license:** Nếu gặp `License quota exceeded`, dừng retry ngay và chuyển sang kiểm tra trực tiếp bằng Playwright hoặc GUI cục bộ.
2. **Chỉ tắt đúng cây tiến trình (PGID/PID) của lượt chạy hiện tại:** Không bao giờ dùng lệnh kill toàn máy (`pkill` theo tên tiến trình chung) vì sẽ làm chết các job CI khác đang chạy song song trên cùng runner.

```powershell
# Windows: Theo dõi đúng PID con và tắt cây tiến trình của riêng lượt chạy này
$proc = Start-Process -FilePath "katalonc" -ArgumentList @("-noSplash", "-runMode=console", "-projectPath=$PWD\project.prj") -PassThru -NoNewWindow
try {
    $proc.WaitForExit()
} finally {
    if ($proc -and -not $proc.HasExited) {
        taskkill /PID $proc.Id /T /F
    }
}
```

```bash
# macOS / Linux: Khởi chạy trong process group riêng và chỉ dọn đúng -$PGID khi thoát
setsid katalonc -noSplash -runMode=console \
  -projectPath="$(pwd)/project.prj" \
  -retry=0 \
  -testSuitePath="Test Suites/TS_SmokeTest" \
  -browserType="Chrome (headless)" \
  -executionProfile="default" \
  -apiKey="$KATALON_API_KEY" &
KATALON_PGID=$!
cleanup_katalon_run() {
  kill -- -$KATALON_PGID 2>/dev/null || true
  wait "$KATALON_PGID" 2>/dev/null || true
  kill -KILL -- -$KATALON_PGID 2>/dev/null || true
}
trap cleanup_katalon_run EXIT INT TERM
wait "$KATALON_PGID"
```

#### Bước 3: Lệnh chạy Web & Mobile qua KRE CLI

```bash
# Chạy Web Test Suite ở chế độ headless
katalonc -noSplash -runMode=console \
  -projectPath="$(pwd)/project.prj" \
  -retry=0 \
  -testSuitePath="Test Suites/TS_SmokeTest" \
  -browserType="Chrome (headless)" \
  -executionProfile="default" \
  -apiKey="$KATALON_API_KEY"
```

```bash
# Chạy Mobile Test Suite trên Android emulator / thiết bị thật
katalonc -noSplash -runMode=console \
  -projectPath="$(pwd)/project.prj" \
  -retry=0 \
  -testSuitePath="Test Suites/TS_Mobile_Smoke" \
  -browserType="Android" \
  -deviceId="emulator-5554" \
  -appId="com.example.app" \
  -executionProfile="default" \
  -apiKey="$KATALON_API_KEY"
```

- Với Mobile trên Katalon, luôn tách riêng keyword `Mobile.*` vào `Keywords/<namespace>/pages/*_mobile.groovy`, lưu đối tượng trong `Object Repository/Mobile/<platform>/<screen>/`, ưu tiên Accessibility ID / Android `resource-id` / iOS predicate string.

#### Bước 4: Xuất báo cáo Allure & chẩn đoán khi fail

```bash
allure generate ./allure-results -o ./Reports/allure-report --clean
# Hoặc trên Hub:
python3 tools/report/generate_allure_report.py --results-dir allure-results --report-dir allure-report
python3 tools/report/pinpoint_failure.py
```

> **Chế độ Client (`SYNAPSE_MODE=client`):** Dùng lệnh runner gốc của dự án hoặc `npx @teevee98/synapse-hub verify` thay cho các script nội bộ trong `./tools/`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Lệnh KRE kết thúc với exit code `0` và file JUnit XML có `0` thẻ `<failure>` / `<error>`.
2. Kiểm tra tiền trạm xác nhận đủ binary, license và chuẩn UTF-8 No BOM.
3. Trap dọn tiến trình chỉ dọn đúng PGID/PID của lượt chạy hiện tại, không ảnh hưởng job chạy song song.

### 5. Bàn giao

- **Đầu ra:** Script chạy Katalon CLI, execution profile và báo cáo JUnit / Allure.
- **Bước tiếp theo:** `test-runner`.
