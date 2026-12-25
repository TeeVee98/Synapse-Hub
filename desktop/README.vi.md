# Synapse Studio cho máy tính

Synapse Hub của Thế Vị (@TeeVee98), giấy phép MIT.

## Dùng ứng dụng

Mở **Synapse Studio** bản Tauri. Chọn **VI** ở góc phải để đổi từ tiếng Anh sang tiếng Việt. Ứng dụng nhớ lựa chọn này. Trên Mac có thể giữ các bản cũ. Các bản dùng chung dữ liệu QA của tài khoản hiện tại. Chỉ thay đổi cài đặt nguồn từ một ứng dụng tại một thời điểm. Nếu vừa sửa nhãn ở cửa sổ khác, hãy bấm Làm mới.

- **Tổng quan** hiển thị số liệu trong kho và các kết quả gần nhất. **Dự án** nhóm các nguồn theo dự án. **Hiệu năng** chỉ hiện số liệu tải trong 100 báo cáo gần nhất của phạm vi đang chọn.
- **Trò chuyện AI** dùng CLI đã cài và đăng nhập trên máy. Chọn nhà cung cấp, cho phép kết nối, rồi chọn mô hình. Các tùy chọn suy luận và tăng tốc phụ thuộc vào mô hình. Lịch sử ngắn nằm trong bộ nhớ từng nhà cung cấp đến khi đóng ứng dụng hoặc tạo chat mới.
- **Kỹ năng** cho phép chọn tối đa bốn hướng dẫn của Hub cho mỗi lần dùng với Chat hoặc điều khiển web bằng AI. Việc chọn một quy trình chỉ thêm hướng dẫn cho AI. Quy trình không tự chạy lệnh trên máy.
- **Điều khiển máy tính & web (không cần nhập URL)** tự quét các ứng dụng đã cài trên máy (macOS: `/Applications`, `/System/Applications`, `~/Applications`) và định tuyến linh hoạt giữa mở ứng dụng cục bộ, điều khiển ứng dụng desktop qua Accessibility/JXA (`native_desktop_driver.py`, yêu cầu quyền Accessibility của macOS nếu thao tác sâu bên trong cửa sổ) và trình duyệt web (Playwright). Các tác vụ mở đơn lẻ chạy tức thì 0-token; nếu ứng dụng không tồn tại trên máy, ứng dụng báo lỗi rõ ràng thay vì tự mở trình duyệt khác. Vẫn hỗ trợ đính kèm Markdown/Excel đến 5 MiB và xuất Playwright sau khi thao tác thật có xác minh.
- **Đánh giá** hiển thị các lượt lỗi kèm tên test, dự án và tối đa 2.400 ký tự thông báo nếu còn quyền xem. Chọn nhóm bằng phím 1–4, sau đó bấm **Lưu và tiếp** hoặc Ctrl/⌘ + Enter. **Bỏ qua** giữ nguyên nhãn. Lọc **Đã đánh giá** để sửa hoặc đưa về hàng chờ. Mỗi thay đổi tạo thêm một phiên bản. Tìm kiếm áp dụng cho trang đang mở.
- **Kết quả** và **Báo cáo** hiển thị tối đa 100 dòng mỗi bảng. Dùng ô chọn dự án để thu hẹp danh sách. Việc đổi tab giữ nguyên dữ liệu đã tải. Dùng nút Làm mới sau khi nhập thêm.
- **Nguồn** cho phép chọn thư mục báo cáo, nhận diện dự án hoặc thêm một gói GitHub Actions cụ thể. Chọn đúng thư mục con rồi xác nhận. Bộ thu thập trên máy theo dõi báo cáo mới hoặc thay đổi sau thời điểm cho phép. Khi gỡ nguồn, lịch sử vẫn còn và quyền mở chi tiết phụ thuộc vào các nguồn còn được phép.
- **Cài đặt** cho phép tạm dừng, tiếp tục và chỉnh giới hạn kho từ 64 đến 4.096 MiB. Kho đầy sẽ dừng nhập. Tạm dừng trước khi gỡ ứng dụng để ngừng lịch chạy của tài khoản.

## Dữ liệu trên máy

Giao diện và bộ đọc báo cáo chạy tại máy, không dùng máy chủ web, không gửi nhãn, mã nguồn, báo cáo hay nội dung lỗi. Nút **Hỏi AI** cho xem trước số liệu của lỗi rồi thêm vào bản nháp. Chỉ bấm gửi khi đồng ý chia sẻ với nhà cung cấp đã chọn. Chat và điều khiển web chạy trong một tiến trình riêng có thể dùng mạng. Nội dung tin nhắn, kỹ năng, dữ liệu trang và bước kiểm thử có thể được gửi đến nhà cung cấp khi dùng AI. Tệp đính kèm, ảnh và bản ghi thao tác lưu riêng trong `~/.local/share/synapse-qa-workspace` hoặc `%LOCALAPPDATA%\SynapseQA-workspace`. Tránh nhập bí mật và dùng dữ liệu thử.

Trong phần thu thập QA, bộ tải CI theo lịch cần mạng khi có nguồn GitHub được duyệt. Bộ này dùng quyền đọc Actions, kiểm tra mã kho và tên gói, sau đó chuyển dữ liệu sang tiến trình xử lý riêng. Trên Mac có thể dùng phiên GitHub CLI sẵn có. Tránh dùng token có quyền ghi.

Trên macOS và Linux, kho nằm tại `~/.local/share/m23s-collector`. Trên Windows, kho nằm tại `%LOCALAPPDATA%\SynapseQA`. Thông báo, tên test trong phần chi tiết và token nhập vào được mã hóa. Tên đường dẫn, cấu hình và một số thống kê nằm ở dạng đọc được. Khóa lưu cùng tài khoản. Người có quyền truy cập tài khoản có thể xem dữ liệu. Không đồng bộ thư mục này ra ngoài. Không xóa khóa khi còn cần dữ liệu.

Trên Mac, cài ứng dụng tại vị trí cố định trước khi thêm nguồn. Mở app giữ nguyên lịch hiện có. Khi cập nhật nguồn hoặc tiếp tục thu thập, lịch macOS dùng bộ xử lý trong gói mới. Windows và Linux dùng một trình theo dõi sự kiện trong phiên đăng nhập khi đã bật nguồn. Lịch CI đặt lúc 10 giờ theo giờ máy. Máy cần hoạt động và có mạng để tải CI. Khi không có nguồn, không cần chạy dự án nào.

## Đóng gói cho từng hệ điều hành

Người dùng cuối mở gói đã dựng cho đúng hệ điều hành và kiến trúc. Phần quản lý kho QA không cần cài Rust, Node hoặc Python. Gói Windows chọn trình cài WebView2 ngoại tuyến. Gói Linux dùng WebKitGTK của hệ thống và có thể cần các gói hệ thống của bản phân phối. Bản Mac cục bộ được ký trên máy và chưa được Apple công chứng.

Chỉ máy tạo bộ cài cần bộ công cụ [Tauri 2](https://v2.tauri.app/start/prerequisites/), Rust stable, Node, npm và Python 3.14. Từ thư mục chứa `desktop`, tạo môi trường Python riêng, kích hoạt nó rồi chạy các lệnh dưới đây. Lần dựng đầu cần tải phụ thuộc. Không chạy các lệnh này trong kho báo cáo.

```sh
python -m venv .venv
# macOS / Linux
. .venv/bin/activate
# Windows PowerShell instead
# .\.venv\Scripts\Activate.ps1
python -m pip install --require-hashes --only-binary=:all: -r .github/release-tools/pyinstaller.lock -r desktop/requirements.txt
npm ci --prefix desktop
python desktop/package.py
```

Gói ứng dụng nằm trong `desktop/src-tauri/target/release/bundle` hoặc `$CARGO_TARGET_DIR/release/bundle`. macOS tạo `.app`, Windows tạo bộ cài NSIS `.exe`, Linux tạo `.deb` và `.rpm`. Mỗi gói cần dựng và kiểm tra trên đúng hệ điều hành. Bộ tạo gói không phát hành hoặc tải mã nguồn lên nơi khác.

### Tự động build khi `git pull` / cập nhật Hub

Repo tích hợp sẵn `tools/hub/sync_desktop_app.py` trong hook `post-merge` (cài bằng `python3 tools/lint/git_pre_commit_guard.py --install`):

- Khi `git pull` có thay đổi trong `desktop/`, `skills_index.json` hoặc `.github/release-tools/pyinstaller.lock`, hook tự động build lại bản mới của **Synapse Studio**, xác minh chữ ký (`codesign`) và `bundle-identity.json` rồi cài vào `~/Applications/Synapse Studio/Synapse Studio.app` (Windows/Linux: thư mục dữ liệu ứng dụng cục bộ).
- Sau khi xác minh thành công, thư mục cache biên dịch `desktop/src-tauri/target` (~1.2 GB) được tự động xoá để tiết kiệm ổ đĩa (nếu xác minh lỗi sẽ giữ nguyên cache và bản app cũ).
- Nếu máy thiếu `python3.14`, `cargo`, `rustc` hoặc `npm`, hook bỏ qua êm (không làm lỗi `git pull`).
- Tắt tự build khi pull: đặt biến môi trường `SYNAPSE_AUTO_BUILD_DESKTOP=0`.
- Lệnh tay: `npm run sync:desktop` (chỉ build nếu nguồn đổi), `npm run build:desktop` (ép build lại), hoặc thêm `--keep-target` nếu muốn giữ lại cache Rust.

Để kiểm tra sau khi dựng, dùng Chrome với `node desktop/ui-contract.mjs`. Với pytest trong môi trường kiểm thử, chạy `python -m pytest -q tests/desktop/service_contract.py tests/desktop/collector_contract.py tests/desktop/jobs_contract.py tests/desktop/watch_contract.py tests/desktop/package_contract.py tests/desktop/test_workspace.py`. Các bài này dùng dữ liệu thử riêng. Khi xác minh gói thật, thử lần đầu với kho trống, cấp quyền một thư mục thử, nhập JUnit, lưu nhãn, mở lại, thu hồi nguồn rồi kiểm tra không còn đọc được chi tiết. Kiểm tra lịch chạy sau khi đăng nhập và thử lại khi mất mạng.

## Bổ sung QA/QC Workbench (M1–M28)

Bản **Synapse Studio** mở rộng ứng dụng Tauri hiện có thành bàn làm việc QA/QC cục bộ (offline-first), giữ nguyên kiến trúc native và toàn bộ kho M23S cũ.

### 5 ranh giới quyền độc lập

1. **Thu thập báo cáo (`Selected`)**: chỉ đọc báo cáo trong thư mục người dùng cấp quyền; không bao giờ cho phép chạy mã dự án.
2. **Nhập / Xuất tệp (`QcGrants`)**: hộp thoại native `pick_qc_file` / `pick_qc_export` sao chép tệp vào thư mục staging riêng (`0700`/`0600`), gắn SHA-256, hạn dùng và nonce dùng một lần, chặn symlink và tệp > 5 MiB.
3. **Trợ lý AI ngữ cảnh (`allow_ai`)**: tách riêng khỏi kho QA; dữ liệu lỗi được che bí mật/đường dẫn trước khi xem trước và luôn cần xác nhận trước khi gửi.
4. **Tự động hóa trình duyệt & Ghi thao tác (`allow_browser` + `opt_in`)**: mặc định tắt ghi thao tác; chặn sự kiện giả mạo (`!isTrusted`), thay giá trị nhập bằng `{{INPUT_N}}`, tạm dừng ở trường mật khẩu/OTP/chuyển domain và chỉ cho phép xuất Playwright sau khi replay có kiểm chứng thật.
5. **Chạy hồi quy dự án (`ProjectGrants`)**: dùng trình thông dịch Python ngoài gói PyInstaller và ngoài thư mục dự án, đối chiếu SHA-256 của tập tệp kiểm thử trước khi thực thi và cần xác nhận riêng.

### Vị trí dữ liệu & Khôi phục

- Kho quan sát M23S giữ nguyên tại `~/.local/share/m23s-collector` (Windows: `%LOCALAPPDATA%\SynapseQA`).
- Dữ liệu QA/QC thủ công (yêu cầu, ca kiểm thử, bộ kiểm thử, lượt chạy, bản nháp lỗi) lưu tách riêng tại `~/.local/share/m23s-collector-qc` (Windows: `%LOCALAPPDATA%\SynapseQA-qc`) với khóa AES-GCM độc lập (`qc.key`).
- Bản dựng macOS mới nằm riêng tại `~/Applications/Synapse Studio/Synapse Studio.app`, không ghi đè các bản cài cũ.
- Xuất báo cáo hỗ trợ cả **Markdown** lẫn **Excel (`.xlsx`) ngoại tuyến bằng thư viện chuẩn Python** (`stdlib_openxml`, không cần cài `openpyxl`), tự động khử công thức độc hại (`=`, `+`, `-`, `@`) và che bí mật.

### Kiểm thử thủ công và kiểm tra báo cáo

1. Ở Tổng quan, chọn **Tạo dự án cục bộ** hoặc **Nhập ca kiểm thử**. Khi nhập bảng tính, sửa tên trang và ánh xạ cột nếu cần. Sau mỗi thay đổi, xem trước lại rồi mới xác nhận.
2. Duyệt ca cần dùng. Khi bắt đầu lượt chạy, chọn bộ ca, một ca cụ thể hoặc toàn bộ ca đã duyệt. Kiểm tra tên bản dựng và môi trường trước khi bắt đầu.
3. Chọn kết quả cho từng bước. Muốn đánh dấu Đạt phải nhập kết quả quan sát được. Các kết quả khác cần có nhận xét hoặc lý do. Khi tạm dừng, hãy tiếp tục lượt chạy trước khi lưu bước hay kết thúc.
4. Sau khi ghi lỗi, tạo bản nháp và chọn kiểm thử lại trên bản dựng mới. Ghi chú không làm thay đổi mã bản dựng. Các lượt kiểm thử lại đời cũ thiếu thông tin được liệt kê riêng trong phần cảnh báo. Tổng lịch sử vẫn bao gồm các lượt này. Báo cáo theo bản dựng loại các lượt chưa xác định khỏi mẫu số.
5. Mở Báo cáo, chọn dự án và bản dựng hoặc chọn toàn bộ lịch sử. Khi số liệu thay đổi sau lúc xem trước, tải lại trước khi lưu. Chọn tên tệp mới cho từng lần xuất Markdown hoặc Excel. Kiểm tra số lượt, tỷ lệ và các nguồn còn thiếu trước khi bàn giao.

### Điều kiện dùng tính năng tùy chọn

- **Minh chứng** được lưu mã hóa với khóa của kho QA cho các tệp đính kèm mới. Hãy giữ bản sao lưu riêng tư của cả thư mục và khóa trước khi nâng cấp. Bản sao lưu cũ và tệp đính kèm cũ có thể còn ở dạng đọc được. Phiên bản này không tự ghi đè các tệp đó. Thử khôi phục vào thư mục trống riêng trước khi chuyển dữ liệu thật.
- **Hồi quy** cần môi trường Python của Hub do quản trị viên tin cậy. Trước khi mở Studio, cấu hình `SYNAPSE_HUB_PYTHON` trỏ đến tệp thực thi Python và `SYNAPSE_HUB_ROOT` trỏ đến thư mục mã nguồn Hub đã kiểm tra. Cả hai phải là đường dẫn tuyệt đối nằm ngoài dự án được chọn. Môi trường cần pytest và các thư viện của Hub. Chỉ chạy mã từ dự án tin cậy. Chọn thư mục, nhập từng đường dẫn tệp kiểm thử trên một dòng, xem trước và xác nhận trong 5 phút. Thay đổi tệp cần xem trước lại. Khi chưa cấu hình, chức năng thực thi bị khóa.
- **Ghi thao tác** cần một phiên trình duyệt đang mở. Với 1–7 lần nhấp trong phiên độc lập, hãy nhập nội dung cần kiểm tra rồi duyệt địa chỉ và các thao tác trước khi phát lại trong phiên sạch. Phiên có dữ liệu nhập, bước chưa ánh xạ hoặc liên kết với ca kiểm thử phải được đối chiếu thủ công. Studio chỉ cho xuất sau khi điều kiện kiểm tra và chuỗi minh chứng đều hợp lệ.
- **Lưu báo cáo** yêu cầu tên tệp mới. Nếu hủy hộp thoại, Studio giữ nguyên báo cáo để bạn chọn lại. Đổi dự án hoặc build sẽ làm bản xem trước cũ hết hiệu lực.

### Trạng thái đa nền tảng

Bản thử Windows dùng hồ sơ và dữ liệu tổng hợp riêng. Chưa có số liệu về thời gian tiết kiệm khi làm việc hằng ngày.

| Hệ điều hành | Trạng thái | Ghi chú |
| --- | --- | --- |
| macOS (arm64) | Đã dựng & kiểm chứng smoke cục bộ | Ký ad-hoc cục bộ; chưa công chứng Apple |
| Windows (x64) | Đã dựng và cài thử bằng Cargo, Tauri và NSIS | Đã thử WebView2, mở lại kết quả và xem trước tệp Excel trên một máy. Chưa ký phát hành. |
| Linux (x64) | Đang chờ máy chủ Linux xác minh | Đã cấu hình trong `.github/workflows/build_desktop.yml` |

### Thử nghiệm và khôi phục

- Chạy kiểm tra nội bộ với dữ liệu tổng hợp theo bài thi P0 (`AC-01/02/03`, build `B1` -> fail `TC-02` -> bản nháp lỗi đã che bí mật -> mở lại -> retest `B2`). Phản hồi từ người dùng thử nghiệm thực tế vẫn cần thu thập thêm trước khi phát hành chính thức.
- Mời 4 kiểm thử viên thủ công, 1 trưởng nhóm và 1 kỹ sư tự động hóa. Đảo thứ tự dùng Excel và Studio với hai bộ 20 ca tương đương. Ghi thời gian đến lúc tự mở lại báo cáo, cả thời gian sửa sai. Chỉ đề xuất áp dụng khi không mất dữ liệu, không nhầm phạm vi, không báo đạt sai, truy được mọi lỗi, ít nhất 5/6 người tự hoàn tất và trung vị tiết kiệm từ 20%.
- Trước khi nâng cấp, đóng Studio và sao lưu kho QA cùng khóa. Khi cần quay lại, dùng thư mục riêng và bản sao tương ứng với phiên bản cũ. Không ghi đè kho đang dùng hoặc dùng bản cũ để mở dữ liệu đã chuyển đổi.
