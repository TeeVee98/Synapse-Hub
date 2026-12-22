<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Lập kế hoạch và chạy kiểm thử với Synapse Hub

Mở thư mục gốc của dự án tin cậy đã có Python 3.10 trở lên và pytest hoặc Playwright. Nếu dùng bản mã nguồn trên Windows trước khi phát hành, thay `synapse-hub` bằng `node "D:\Synapse Hub\bin\agent-qa.js"`.

```sh
synapse-hub qa plan tests --changed src/cart.py
synapse-hub qa run tests --changed src/cart.py --timeout 120 --json
synapse-hub qa review
```

- `plan` chỉ xem thứ tự. Dùng thêm `--changed` cho từng tệp vừa thay đổi. Mặc định Hub tìm trong `tests`. Có thể truyền nhiều tệp hoặc thư mục trong dự án.
- `run` tính lại kế hoạch và chạy lần lượt từng tệp, mặc định tối đa 120 giây mỗi tệp. Hub chạy pytest với `test_*.py`, `*_test.py` và Playwright cài trong dự án với `.spec.ts`, `.spec.js`, `.spec.mjs`, `.spec.mts`. Tệp được ưu tiên thấp vẫn chạy.
- `review` xem lần gần nhất. Dùng `qa review RUN_ID --json` để xem lần cụ thể. `regression` cho biết tệp từng đạt nay lỗi. `recovered` cho biết tệp từng lỗi nay đạt. So sánh với lần chạy bị chặn sẽ cho kết quả chưa đủ căn cứ.

## Ghi nhận nguyên nhân

Thay `RUN_ID` và đường dẫn bằng dữ liệu từ báo cáo. Chỉ phân loại tệp lỗi hoặc bị chặn.

```sh
synapse-hub qa feedback RUN_ID --test tests/test_cart.py --label defect
synapse-hub qa plan tests
synapse-hub qa run tests/test_cart.py
```

Chọn `defect` cho lỗi cần sửa, `flaky` cho lỗi chập chờn, `environment` cho lỗi môi trường. Mỗi tệp trong một lần chạy chỉ có một nhãn. Gửi lại cùng nhãn không tạo bản sao. Phản hồi ảnh hưởng đến thứ tự kiểm thử tiếp theo và giữ nguyên kết quả cũ.

Hub xét kết quả mới nhất của mỗi đường dẫn trong 30 lần chạy gần nhất. Tệp liên quan đến thay đổi được cộng 50 điểm, tệp từng lỗi cộng 40, tệp bị chặn cộng 15. Ba nhãn trên lần lượt cộng 100, 20 và 10 điểm. Khi chạy lại đạt, tệp sẽ hết điểm ưu tiên do lỗi cũ.

## Dùng trong CI và với AI

Cả bốn lệnh đều hỗ trợ `--json`. Mã thoát của `run` và `review` là 0 khi đạt, 1 khi có lỗi và 2 khi bị chặn hoặc dữ liệu không hợp lệ. Nếu có cả lỗi và tệp bị chặn, mã thoát là 1. Báo cáo rỗng, thiếu, không nhất quán hoặc có ca bỏ qua không được tính đạt.

AI có thể gọi `synapse_qa_review` với `{}` hoặc `{"run_id":"RUN_ID"}` để đọc kết quả trong dự án hiện tại. Công cụ này không chạy test hay thay đổi nhãn.

Giữ riêng tư thư mục `.synapse/runtime/qa/`. Hub lưu kết quả đã chuẩn hóa và nhãn riêng, không lưu nhật ký thô. Tránh ghi bí mật trong tên test và đường dẫn. Mỗi báo cáo XML và bản tổng hợp JSON có giới hạn 8 MiB. Chia nhỏ phạm vi khi vượt giới hạn.
