<!-- closure-id: d31b4dc3849066be2febd9c86c74bf93cf39771963679c02c940694d75260797 -->
<!--
SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT
-->

# ADR-0049: Bằng chứng cho kết quả suy luận QA

- Trạng thái: Đã phê duyệt (Accepted)
- Ngày: 2026-12-03

## Quyết định

Một lượt phát lại tất định (deterministic replay) chỉ tính một phép kiểm tra locator là thành công khi selector được suy ra từ các thuộc tính DOM quan sát được khớp với oracle của fixture. Các tác vụ chưa biết hoặc chưa được hỗ trợ vẫn giữ nguyên trong mẫu số. Khi từ chối một phép khẳng định hiển nhiên (tautology), bản sửa dự kiến vẫn giữ trạng thái chưa giải quyết. Các bước nén ngữ cảnh và các chặng bổ sung được mô hình hóa sẽ giữ nguyên phán quyết trước đó trừ khi chúng thực hiện thêm một phép kiểm tra quan sát thực tế mới.

Sử dụng một payload duy nhất cho bảng phát lại, biểu đồ và so sánh Pareto. Đánh dấu rõ số lượng token, chi phí và độ trễ từ nhà cung cấp là các ước lượng mô hình hóa, đồng thời ghi nhận riêng thời gian chạy phát lại thực tế ở cục bộ. Bản công bố phát lại hiện kiểm tra 100 fixture cho mỗi tầng: `C0` khớp 1/100 và các tầng từ `C1` đến `C5` mỗi tầng khớp 14/100; mỗi tầng có 78/100 trường hợp chưa được hỗ trợ. Những con số này mô tả đúng kết quả phát lại fixture tất định.

API đo độ bất định trả về `INSUFFICIENT_EVIDENCE` khi các mẫu rỗng, null hoặc chỉ chứa khoảng trắng không để lại giả thuyết nào để đánh giá. Khi đó, API từ chối quyền ghi và cung cấp một kế hoạch tìm kiếm bằng chứng từ nguồn. Giữ nguyên các trường entropy dạng số cho các hệ thống tiêu thụ hiện hữu. Entropy đo độ phân tán giữa các nhận định được cung cấp; một mẫu không rỗng duy nhất hoặc các nhận định lặp lại y hệt nhau có thể cho entropy bằng 0 mà không cần một bước kiểm chứng thực tế độc lập.

## Bằng chứng chạy thực tế

Áp dụng quy trình đánh giá độc lập có đối trọng trong `ADR-0046` (`docs/adr/ADR-0046-verification-scope.md`) và quy trình đánh giá Hub theo cặp (`benchmarks/qa_eval/README.md#7-paired-hub-evaluation-protocol`). Thiết kế đề xuất gồm 24 tác vụ độc lập với 144 khe đầu ra dự kiến. Toàn bộ bộ tác vụ, thang chấm điểm (rubric), ngân sách và điều kiện dừng phải được đóng băng trước khi thu thập dữ liệu. Hai đợt thí điểm vào ngày 2026-12-03 đã dùng cùng 24 tác vụ tổng hợp với 3 lần lặp lại cho mỗi nhánh. Nhánh thử nghiệm (treatment) được nạp tài liệu hướng dẫn QA cùng một lượt gọi bộ định tuyến kỹ năng (skill router) của Hub. Mỗi mô hình đã hoàn thành đủ 72/72 khe cho từng nhánh:

- `Codex GPT-6.2 Sol` đạt 65/72 ở cả hai nhánh theo thang chấm bằng chứng chính xác đã đóng băng. Chênh lệch theo cặp là `0.00` điểm phần trăm với khoảng tin cậy 95% từ `-5.56` đến `+5.56`. Có 7/72 phản hồi ở mỗi nhánh trượt thang chấm dù mức tự tin từ 80% trở lên.
- `Gemini 4 Hydrogen Medium` đạt 66/72 khi tắt Hub và 63/72 khi bật Hub. Chênh lệch theo cặp là `-4.17` điểm phần trăm với khoảng tin cậy 95% từ `-11.11` đến `+4.17`. Có 6 phản hồi ở nhánh tắt và 9 phản hồi ở nhánh bật bị trượt dù mức tự tin từ 80% trở lên. Cả hai nhánh đều chọn đúng phương án và trích dẫn đủ các nguồn bắt buộc ở 72/72 phản hồi; phần chênh lệch điểm đến từ các trích dẫn dư thừa.

Tiêu chí đầu ra chính chỉ đo câu trả lời và tập trích dẫn chính xác cho cấu hình hướng dẫn và bộ định tuyến đã thử nghiệm. Hai đợt thí điểm này vẫn để mở câu hỏi về tác động của toàn bộ quy trình sửa lỗi và kiểm chứng trên kho mã thực tế.

## Kiểm chứng

Các bài test phát lại bao phủ selector sai, tác vụ chưa được hỗ trợ, trường hợp bị cổng từ chối, tính nhất quán của báo cáo và yêu cầu biên nhận ở chế độ chạy thật. Các bài test độ bất định bao phủ đầu vào rỗng và toàn khoảng trắng, trường hợp một mẫu, mẫu bất đồng và cổng CLI. Các bài test so sánh ẩn danh kiểm tra gói dữ liệu UTF-8 trên môi trường Python mặc định của Windows.
