<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Kiểm chứng hợp đồng hình thức (`formal-contract-verification`)

> **Thuộc tính tác giả & Giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) sáng lập theo Giấy phép MIT.

## 1. Phạm vi kích hoạt

Sử dụng kỹ năng này khi thiết kế hợp đồng lúc chạy (`@requires`/`@ensures`), kiểm thử thuộc tính có trạng thái (seeded stateful property tests), kiểm tra tương đương (differential parity) giữa bản tăng tốc native và fallback thuần Python, hoặc rà soát đặc tả hình thức kiểu Rattle/AnTT.

## 2. Ranh giới & điều KHÔNG làm

- Không khuyến nghị chuyển đổi toàn bộ ứng dụng Python/Node.js đa nền tảng sang **Rattle** vì Rattle (`anthropics/rattle`) hiện chỉ là bản xem trước nghiên cứu không duy trì trên **x86-64 Linux (AVX2)**, chưa qua kiểm toán bảo mật.
- Không thêm phụ thuộc solver nặng bắt buộc (`z3-solver`, `hypothesis`, `cargo`/`rustc`) khi stdlib Python đã đáp ứng đủ.
- Không nới lỏng assertion, không nuốt ngoại lệ hợp đồng và không xem cờ `--unproved` là bằng chứng đúng đắn.

## 3. Quy trình 4 giai đoạn

1. **Khai báo tiền điều kiện (`requires`), hậu điều kiện (`ensures`) và bất biến (`invariant`):**
   Mọi chuyển trạng thái rủi ro cao phải kiểm tra đầu vào trước khi biến đổi trạng thái, kiểm tra đầu ra trước khi trả về và rollback nguyên tử khi bất biến thất bại.
2. **Chạy bộ kiểm thử thuộc tính có seed:**
   Cố định `seed` và giới hạn số bước lặp để tái lập chính xác phản ví dụ đầu tiên (`first_counterexample`) khi có lỗi.
3. **Kiểm tra tương đương đối chiếu (Differential Oracle):**
   Cung cấp cờ `force_python=True`, đối chiếu kết quả từng byte trên chuỗi rỗng, Unicode, ký tự thoát, comment chưa đóng và lỗi ngoại lệ tương ứng.
4. **Checklist rà soát đặc tả hình thức Rattle/AnTT:**
   Kiểm tra ranh giới TCB, đảm bảo không có escape hatch (`--unproved`, `unsafe`, `admit`, `sorry`), tránh hậu điều kiện hiển nhiên (`ensures true`) và ghi rõ giới hạn nền tảng.

## 4. Đầu ra & Kiểm chứng

- Bảng hợp đồng (`requires`/`ensures`/`invariant`), báo cáo fuzzing có seed (`failed_cases == 0`), kiểm thử tương đương và biên nhận kiểm tra checklist TCB.
