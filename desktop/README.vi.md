# Synapse QA Desktop

Synapse Hub của Thế Vị (@TeeVee98), giấy phép MIT.

## Dùng ứng dụng

Mở **Synapse QA Desktop**. Trên Mac có thể giữ **Synapse QA** cũ. Cả hai cùng dùng dữ liệu của tài khoản hiện tại. Chỉ thay đổi cài đặt nguồn từ một ứng dụng tại một thời điểm. Nếu vừa sửa nhãn ở cửa sổ khác, hãy bấm Làm mới.

- **Đánh giá** hiển thị các lượt lỗi kèm tên test, dự án và tối đa 2.400 ký tự thông báo nếu còn quyền xem. Chọn nhóm bằng phím 1–4, sau đó bấm **Lưu và tiếp** hoặc Ctrl/⌘ + Enter. **Bỏ qua** giữ nguyên nhãn. Lọc **Đã đánh giá** để sửa hoặc đưa về hàng chờ. Mỗi thay đổi tạo thêm một phiên bản. Tìm kiếm áp dụng cho trang đang mở.
- **Kết quả** và **Báo cáo** hiển thị tối đa 100 dòng mỗi bảng. Dùng ô chọn dự án để thu hẹp danh sách. Việc đổi tab giữ nguyên dữ liệu đã tải. Dùng nút Làm mới sau khi nhập thêm.
- **Nguồn** cho phép chọn thư mục báo cáo, nhận diện dự án hoặc thêm một gói GitHub Actions cụ thể. Chọn đúng thư mục con rồi xác nhận. Bộ thu thập trên máy theo dõi báo cáo mới hoặc thay đổi sau thời điểm cho phép. Khi gỡ nguồn, lịch sử vẫn còn và quyền mở chi tiết phụ thuộc vào các nguồn còn được phép.
- **Cài đặt** cho phép tạm dừng, tiếp tục và chỉnh giới hạn kho từ 64 đến 4.096 MiB. Kho đầy sẽ dừng nhập. Tạm dừng trước khi gỡ ứng dụng để ngừng lịch chạy của tài khoản.

## Dữ liệu trên máy

Giao diện và bộ đọc báo cáo chạy tại máy, không dùng máy chủ web, không gửi nhãn, mã nguồn, báo cáo hay nội dung lỗi. Chỉ bộ tải CI theo lịch cần mạng khi có nguồn GitHub được duyệt. Bộ này dùng quyền đọc Actions, kiểm tra mã kho và tên gói, sau đó chuyển dữ liệu sang tiến trình xử lý riêng. Trên Mac có thể dùng phiên GitHub CLI sẵn có. Tránh dùng token có quyền ghi.

Trên macOS và Linux, kho nằm tại `~/.local/share/m23s-collector`. Trên Windows, kho nằm tại `%LOCALAPPDATA%\SynapseQA`. Thông báo, tên test trong phần chi tiết và token nhập vào được mã hóa. Tên đường dẫn, cấu hình và một số thống kê nằm ở dạng đọc được. Khóa lưu cùng tài khoản. Người có quyền truy cập tài khoản có thể xem dữ liệu. Không đồng bộ thư mục này ra ngoài. Không xóa khóa khi còn cần dữ liệu.

Trên Mac, cài ứng dụng tại vị trí cố định trước khi thêm nguồn. Mở app giữ nguyên lịch hiện có. Khi cập nhật nguồn hoặc tiếp tục thu thập, lịch macOS dùng bộ xử lý trong gói mới. Windows và Linux dùng một trình theo dõi sự kiện trong phiên đăng nhập khi đã bật nguồn. Lịch CI đặt lúc 10 giờ theo giờ máy. Máy cần hoạt động và có mạng để tải CI. Khi không có nguồn, không cần chạy dự án nào.

## Đóng gói cho từng hệ điều hành

Người dùng cuối mở gói đã dựng cho đúng hệ điều hành và kiến trúc. Không cần cài Rust, Node hoặc Python. Gói Windows chọn trình cài WebView2 ngoại tuyến. Gói Linux dùng WebKitGTK của hệ thống và có thể cần các gói hệ thống của bản phân phối. Bản Mac cục bộ được ký trên máy và chưa được Apple công chứng.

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

Để kiểm tra sau khi dựng, dùng Chrome với `node desktop/ui-contract.mjs`. Với pytest trong môi trường kiểm thử, chạy `python -m pytest -q tests/desktop/service_contract.py tests/desktop/collector_contract.py tests/desktop/jobs_contract.py tests/desktop/watch_contract.py`. Các bài này dùng dữ liệu thử riêng. Khi xác minh gói thật, thử lần đầu với kho trống, cấp quyền một thư mục thử, nhập JUnit, lưu nhãn, mở lại, thu hồi nguồn rồi kiểm tra không còn đọc được chi tiết. Kiểm tra lịch chạy sau khi đăng nhập và thử lại khi mất mạng.
