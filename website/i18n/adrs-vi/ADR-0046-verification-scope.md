<!--
SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT
-->

# ADR-0046: Xác minh có chứng nhân, độ tươi của thuộc tính và đánh giá mù theo cặp

**Ngày quyết định:** 2026-11-30. Các công cụ Python này sử dụng bộ xác minh hiện có của Hub và cơ chế lưu trữ cục bộ. Thiết kế tham chiếu là [100x Engineer Skill tại 9147d79](https://github.com/DeadInternetStudios/100x-engineer-skill/tree/9147d7959c78612e1d5e4f0ea8c83c83f2c2b63b). Mô hình đơn hàng mẫu của nó đạt 13 trạng thái. Các phép kiểm tra của Hub trình bày tại đây áp dụng cho những miền đầu vào riêng biệt.

## Diễn giải kết quả

Một hàm Python khai báo `Requires: x == 12345` sẽ có 0 chứng nhân (witness) trong 10 mẫu đơn tham số mặc định. Mô-đun ghi nhận một hàm chưa thể kết luận (`inconclusive`). CLI `/solo` trả về mã thoát 1. Đối với hàm đồng nhất kèm `Ensures: result == x`, chính lượt chạy đó kiểm tra đủ 10 mẫu và báo cáo đạt theo mẫu (sampled pass). Một mô-đun phi chu trình không có chú thích hợp đồng vẫn có thể vượt qua kiểm tra tô-pô trong khi trạng thái hợp đồng là `not_applicable`. Biên nhận Purple, đầu ra theo lô và JSON luôn giữ phán quyết hợp đồng song song bên cạnh kết quả tô-pô.

Với hai tác nhân (actor), mỗi tác nhân gồm hai bước FIFO, bộ lập lịch thực thi lần lượt 5, 6 và 6 lịch trình tương ứng với các mức ngân sách 5, 6 và 7. Phạm vi kiểm tra ở mức 5 là có chặn biên (bounded) và đạt mức vét cạn (exhaustive) ở mức 6 hoặc 7. Bất biến quan sát trạng thái cuối cùng của mô hình hành động được cung cấp. Nếu lịch trình đầu tiên vi phạm bất biến, kết quả vẫn ghi nhận chuỗi hành động đó ngay cả khi còn các lịch trình khác chưa duyệt. Một khối lượng công việc không có bước nào được xếp loại chưa kiểm tra (`unexamined`).

## Kiểm tra thuộc tính sau khi chỉnh sửa

Với một kho mã chứa tệp `sample.py` có hàm `identity(x)` khai báo `Ensures: result == x` trong docstring, hãy chạy các lệnh sau từ bản checkout của Hub. Thay `PROJECT` bằng đường dẫn tới kho mã đích.

```sh
python3 tools/reasoning/property_evidence.py --root PROJECT record identity sample.py identity --predicate 'result == x'
python3 tools/reasoning/property_evidence.py --root PROJECT status identity
python3 tools/reasoning/property_evidence.py --root PROJECT status
python3 tools/reasoning/property_evidence.py --root PROJECT history identity
```

Thêm `--covers helpers.py fixture.json` vào lần ghi đầu tiên cho các tệp khác mà tuyên bố phụ thuộc vào. Mỗi ID gắn chặt với mô-đun, hàm, vị từ tùy chọn và danh sách đường dẫn đã khai báo; hãy dùng ID mới nếu muốn ràng buộc khác đi. Phép đo sử dụng bộ thông dịch AST an toàn. Một lượt kiểm tra thất bại sẽ lưu lại phản ví dụ (counterexample). Lịch sử SQLite cục bộ theo dự án lưu giữ toàn bộ kết quả các lần trước. Lệnh `status` so sánh trực tiếp nội dung byte hiện tại của mọi tệp đầu vào đã khai báo cùng cả hai tệp bộ kiểm tra. Bất kỳ sửa đổi hay xóa tệp nào đều trả về trạng thái `stale` kèm danh sách các đường dẫn liên quan. Chạy lại lệnh `record` để làm mới bằng chứng. Đây là cơ chế vô hiệu hóa theo cấp độ tệp cho từng thuộc tính. Các phụ thuộc bên ngoài chưa khai báo và tính xác thực trước hành vi ghi cục bộ nằm ngoài phạm vi bảo đảm của sổ cái này. Biên nhận milestone có chữ ký mật mã vẫn là nguồn thẩm quyền cao nhất cho khâu xác minh phát hành.

## So sánh đầu ra giữa bật skill và tắt skill

Sử dụng cùng một mô hình, bản mô tả yêu cầu, dữ liệu đầu vào và giới hạn tài nguyên để tạo ra cả hai artifact. Cố định thang chấm điểm (rubric) trước khi so sánh và gỡ bỏ mọi siêu dữ liệu định danh khỏi văn bản artifact. Giữ nguyên các đầu ra bị thiếu dưới dạng `null`. Công cụ này chuẩn bị và chấm điểm các artifact do người vận hành cung cấp.

```json
{"rubric":"Prefer the conclusion supported by the observed test.","cases":[{"id":"sample","brief":"Summarize the check.","on":"One input exercised.","off":"The check passed."}]}
```

```sh
python3 benchmarks/qa_eval/blind_comparison.py prepare cases.json comparison --seed 83
python3 benchmarks/qa_eval/blind_comparison.py score comparison votes-1.json votes-2.json
```

Cấp cho mỗi người đánh giá độc lập một tệp `reviewer-N.json`. Giữ `private.json`, đầu vào gốc và bản trình bày còn lại ở phía điều phối viên. Thu thập các mảng phiếu bầu theo dạng `[{"token":"<presentation token>","choice":"A"}]`. Mỗi người đánh giá có thể chọn `A`, `B` hoặc hòa (`tie`). Việc đảo ngược thứ tự hiển thị mà vẫn giữ nguyên lựa chọn vào cùng một artifact được tính là một chiến thắng cho nhánh đó. Ngược lại, lựa chọn đi theo vị trí hiển thị sẽ được tính vào nhóm hòa và biến đếm `order_flips`. Báo cáo cả các bản build thất bại và phiếu bầu chưa hoàn tất bên cạnh tổng số. Kiểm định dấu chính xác hai phía (two-sided exact sign test) chỉ tính trên các cặp có kết quả phân thắng bại. Mã băm gói dữ liệu (packet digest) phát hiện các chỉnh sửa vô ý dựa trên bản kê tin cậy của điều phối viên. Các fixture đi kèm giúp kiểm thử quy trình chấm điểm. Việc đo lường chất lượng skill thực chất đòi hỏi các artifact được tạo độc lập và đánh giá từ con người thực tế.

## Bằng chứng hồi quy

Các bộ kiểm thử theo miền bao phủ cả mẫu hợp đồng quan sát được lẫn mẫu rỗng, lỗi bộ kiểm tra được tiêm chủ động, biên nhận Purple lưu trữ bền vững, cơ chế lan truyền lỗi theo lô, liệt kê FIFO có trần, hai thuộc tính sổ cái độc lập, biểu mẫu cân bằng đối xứng có thể tái lập và các phiếu bầu hoàn tất một phần. Hãy chạy lại các bộ kiểm thử cùng cổng Hub impact trên đúng phiên bản ứng viên.

## Định danh bằng chứng chứng chỉ

Phong bì pha phiên bản 3 (Version 3 phase envelopes) ràng buộc toàn bộ tuyên bố, kết quả theo thứ tự, tập đích đã chuẩn hóa, ảnh chụp bản ứng viên, bản kê kiểm thử và mã băm cha vào một khóa HMAC cục bộ. Bản kê mục tiêu sử dụng đường dẫn tương đối theo kho mã phân tách bằng dấu gạch chéo thuận. Các khóa được định danh qua mã băm SHA-256 của chính chúng. Người đọc độc lập tự tính lại mã băm payload và chữ ký dựa trên khóa sẵn có. Một bên xác minh không thể gán nguồn gốc cho một tổ chức khác chỉ nhờ việc cùng nắm giữ một khóa đối xứng. Các định dạng pha lịch sử vẫn giữ nguyên quy tắc xác minh gốc của chúng. Một kết quả lịch sử cần bằng chứng mới, đúng phạm vi trước khi có thể cấp phép cho một bản phát hành nghiêm ngặt.
