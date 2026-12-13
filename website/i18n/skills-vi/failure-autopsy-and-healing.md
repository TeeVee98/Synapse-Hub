## Phân tích lỗi & tự sửa locator (Auto-Heal)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Phân loại nguyên nhân các ca test fail từ `JUnit XML`, screenshot (`FAILED_*.png`) và trace; phân biệt lỗi thật của sản phẩm với lỗi lệch locator; thực hiện sửa tối thiểu trên Page Class và chạy kiểm chứng lại.
- **Phạm vi:** Nhóm `06-healing-and-resilience` cho toàn bộ các stack Playwright, Katalon, Cypress, Pytest và Appium.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không đoán sửa locator khi chưa soi trạng thái DOM hoặc cây Accessibility (AOM) thực tế.
  - Không nhét XPath vị trí dễ vỡ khi sửa selector.
  - Tuyệt đối không che giấu bug thật của ứng dụng bằng cách nới assertion hay đổ lỗi cho locator.
- **Phân tách với kỹ năng lân cận:** `clean-pom-crafter` quy định thang ưu tiên locator 6 bậc; kỹ năng này phụ trách chẩn đoán fail, quy trình vá 3 pha không cần agent và so diff AOM gọn (`<= 500` token) để sửa selector bị đổi.

### 3. Quy trình thực thi

#### Quy trình phân tích & sửa 5 bước

1. **Khoanh vùng nhanh (< 50 token):**
   ```bash
   python3 tools/report/pinpoint_failure.py reports/junit.xml
   ```
2. **Ghép khớp artifact cùng lượt chạy:** Khớp XML, ảnh chụp và trace theo đúng `run_id`, `test_id`, `attempt_id`.
3. **Phân loại dứt khoát nguyên nhân:**
   - *Ví dụ:* `TC-041` timeout vì nút bị đổi tên nhưng nghiệp vụ phía sau vẫn đúng → chuyển sang sửa Page Class và chạy lại.
   - `TC-042` bấm được nút nhưng đơn hàng không được tạo → **giữ nguyên test đỏ** và log bug sản phẩm kèm run/attempt/trace.
4. **Vá tối thiểu & chạy lại:** Sửa nhỏ nhất trong Page Class, giữ nguyên assertion gốc và chạy lại đúng case đó để xác nhận xanh.

#### Bảng ánh xạ nhanh cách xử lý theo module

| Module chức năng | Page Class mục tiêu | Lỗi hay gặp | Hướng xử lý Auto-Heal |
| :--- | :--- | :--- | :--- |
| **Đăng nhập & Phiên** | `LoginPage` | Hết hạn phiên / cookie cũ | Chuyển sang `storageState` / refresh token |
| **Quản trị & Phân quyền** | `UserAdminPage` | Overlay modal che nút | Chờ hiệu ứng dialog & backdrop ẩn hẳn rồi mới click |
| **Danh mục & Bảng lớn** | `CategoryPage` | Bảng ảo hóa lazy-load | Scroll tới phần tử + chờ `domcontentloaded` + chờ row hiển thị |
| **Phê duyệt / Workflow** | `PlanningPage` | Nút bị disabled chờ API | Chờ trạng thái hợp lệ của form trước khi click |
| **Báo cáo & Export** | `ReportPage` | Worker nền sinh file chậm | Poll sự kiện tải file có timeout thay vì sleep cứng |

#### Quy trình vá 3 pha & so diff AOM gọn (`<= 500` token)

- **Vá 3 pha không cần agent (`agentless_patcher.py`):** Đối chiếu `repo_map.txt`, giới hạn phạm vi sửa trong 5–10 dòng bị lỗi (ngân sách `< 2.500` token) và ép mọi sửa đổi selector nằm trong Page Class:
  ```bash
  python3 tools/heal/agentless_patcher.py heal-failure --error-log reports/failed_run.log --repo-map reports/repo_map.txt --max-candidates 3
  ```
- **So diff AOM & đối chiếu trực quan:** Chỉ trích xuất nhánh AOM nhỏ quanh container đang mở (`.modal-content`, `form`) với các thuộc tính `{tag, role, name, label, testId}` — không bao giờ đổ toàn bộ HTML trang (> 50k token) vào prompt. Chấm điểm ứng viên theo thang 6 bậc (`heuristic_locator_matcher.py`) và chỉ chấp nhận khi `count() === 1`.
  ```bash
  python3 tools/heal/heuristic_locator_matcher.py --help
  python3 tools/heal/visual_som_helper.py --help
  python3 -c "from tools.heal.heuristic_locator_matcher import LiveVisualHealer; help(LiveVisualHealer)"
  ```
- Có thể chạy thêm `tools/heal/auto_heal_reflexion.py` để đánh giá phương án sửa và `tools/heal/ci_healing_hook.py` để tạo patch trên CI.

> **Chế độ Client (`SYNAPSE_MODE=client`):** Dùng runner gốc của dự án hoặc `npx @teevee98/synapse-hub verify` thay cho các tool trong `./tools/`.

### 4. Tiêu chí nghiệm thu (DoD)

1. Phân loại rạch ròi nguyên nhân: lỗi sản phẩm (AUT defect) vs lệch locator vs lỗi môi trường.
2. Locator sau khi sửa tuân thủ thang ưu tiên 6 bậc và chuẩn Clean POM.
3. Ca test được chạy lại thực tế và xác nhận pass (nếu là lỗi sản phẩm thì giữ đỏ và mở bug).

### 5. Bàn giao

- **Đầu ra:** Báo cáo phân tích stack trace JUnit, JSON phân loại RCA và diff sửa locator trên Page Class.
- **Bước tiếp theo:** `failure-analyst`.
