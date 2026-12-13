<!-- closure-id: 5c5789612a9b15b018ec4573e4a0d77c581db2fb9ca7765fc141a401b154a968 -->
<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# ADR-0045: Trích xuất sạch các mẫu runtime từ LearnHarness theo quy trình clean-room

- **Ngày:** 2026-11-30
- **Trạng thái:** Đã phê duyệt (đạt chuẩn DoD)

## Nguồn gốc và tính pháp lý (Provenance)

Synapse Hub tiếp nhận năm hành vi được đặc tả trong kế hoạch triển khai. Quá trình triển khai chỉ dựa trên các hợp đồng giao diện trong kế hoạch, các điểm gọi sẵn có của Synapse Hub và giao diện thư viện chuẩn Python. Người triển khai không mở bản checkout của LearnHarness, không sao chép mã nguồn hay prompt, và không đưa thêm bất kỳ phụ thuộc thượng nguồn nào. LearnHarness được ghi nhận trong kế hoạch mang giấy phép AGPL-3.0-only. Mã nguồn Python nguyên bản và bộ kiểm thử đi kèm mang thông báo giấy phép MIT của Synapse Hub ghi công Thế Vị (@TeeVee98).

Phạm vi triển khai loại trừ giao diện người dùng thượng nguồn, ứng dụng desktop, các prompt hướng dẫn và đồ thị tri thức mệnh đề.

## Các quyết định và hệ quả

| Hợp đồng | Quyết định và hệ quả quan sát được |
| --- | --- |
| `ArgumentHealReceiptDTO` | Ranh giới meta-tool chỉ giải mã một chuỗi khi thuộc tính khai báo chấp nhận giá trị đã khôi phục. Các trường tập hợp thành viên cũng chấp nhận dấu câu bao quanh do sao chép. Giá trị không khớp được chuyển tiếp tới bộ tuần tự hóa và trình xác thực CLI hiện có. Biên nhận liệt kê các trường đã thay đổi. |
| `UsageAnchoredEstimateDTO` | Số liệu sử dụng hợp lệ gần nhất của trợ lý đóng vai trò điểm neo ước lượng. Bộ ước lượng tính phần nội dung theo sau ở mức xấp xỉ bốn ký tự mỗi token và dừng truy ngược tại dấu mốc nén ngữ cảnh gần nhất. Điểm cắt bảo toàn trọn vẹn các lượt của người dùng. Phương thức mới trên trình quản lý bộ nhớ ủy quyền điều kiện cắt tỉa cho phép kiểm tra toàn vẹn đĩa hiện có. |
| `NarrationCheckResultDTO` | Bên gọi có thể mang theo chốt bảo vệ qua các lần thử lại. Một lệnh gọi công cụ được bảo vệ theo sau thuần túy phần suy luận có thể bị chặn hai lần. Văn bản đã phát ra sẽ đặt lại bộ đếm. Gateway streaming đánh giá phản hồi hoàn chỉnh để văn bản phát sau sự kiện gọi công cụ vẫn được tính. |
| `PublicAddressCheckDTO` | Các yêu cầu đám mây xác thực mọi bản ghi trả về từ DNS và kết nối trực tiếp tới địa chỉ số đã kiểm duyệt trong khi giữ nguyên tên máy chủ gốc cho HTTP và TLS. Kết nối đám mây trực tiếp từ chối chuyển hướng và bỏ qua định tuyến proxy. Nhà cung cấp cục bộ tương thích OpenAI giữ nguyên endpoint đã cấu hình. Kiểm tra giới hạn thư mục tệp phân giải symlink trên các thư mục cha tồn tại trước khi so sánh từng thành phần đường dẫn. |
| `AdmissionStatsDTO` | Một bể dùng chung tám giấy phép tiếp nhận các luồng theo thứ tự FIFO. Bên gọi có thể cung cấp bể riêng và điều chỉnh kích thước bể. Mỗi giấy phép duy trì hiệu lực cho đến khi phản hồi đóng hoàn toàn, bao gồm cả nhánh lỗi. Khi giảm sức chứa, các lượt tiếp nhận mới sẽ chờ trong lúc những luồng đang chạy hoàn tất. |

## Hồ sơ xác minh

Năm bộ kiểm thử theo mốc kiểm chứng khả năng khôi phục lược đồ, ranh giới nén ngữ cảnh, thử lại giao nhận, từ chối DNS và đường dẫn, tiếp nhận đồng thời và tính tương thích gateway. Mỗi mốc đều có bản ghi terminal Red, Green, đột biến động và Purple. Bộ kiểm thử hợp nhất đạt 94 ca và bỏ qua ca smoke test tùy chọn gọi nhà cung cấp trực tiếp. Bộ kiểm tra bất biến ghi nhận 0 vi phạm trên 9 quy tắc, còn bước xác minh lược đồ CLI ghi nhận 0 sai lệch trên 101 công cụ. Kiểm định tác động chế độ Hub đạt 104 ca kiểm thử với 1 ca bỏ qua, báo cáo 9 cổng đạt trực tiếp, 1 heuristic tĩnh và 1 cổng tải HTTP bỏ qua. Năm lượt chạy đột biến động riêng biệt lần lượt diệt được 17/20, 19/20, 9/10, 20/20 và 7/7 biến thể.

Phép so sánh chữ ký dạng văn bản của harvester gắn cờ bốn hàm vì trình kết xuất AST bỏ qua giá trị mặc định và chuẩn hóa khoảng trắng nhiều dòng, trong khi mã triển khai sử dụng chú thích kiểu generic dựng sẵn. Một phép so sánh AST độc lập đã xác nhận đầy đủ toàn bộ mười một khai báo ở Mục 2, bao gồm tên tham số, kiểu dữ liệu, giá trị mặc định, kiểu trả về và các trường DTO.

```json
{"mit_clean_room": true, "dod_passed": true}
```
