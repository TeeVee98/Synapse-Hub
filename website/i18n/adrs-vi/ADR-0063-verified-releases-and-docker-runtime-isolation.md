<!-- closure-id: 08a6799d7361a5b618d0bfc9882170a6d84a7d63ed454bebe9311fef2ef98159 -->
<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0063: Phát hành đã chứng thực và cô lập môi trường chạy Docker

- **Trạng thái:** Đã phê duyệt (Chứng nhận DoD)
- **Ngày:** 2026-12-13
- **Kế hoạch nguồn:** `release-and-runtime-closure.md`

## Bối cảnh

Các công cụ phục vụ phát hành có đồ thị phụ thuộc tách biệt với gói sản phẩm phân phối tới người dùng. Một tag trên registry có thể bị trỏ sang image khác sau khi xuất bản. Các lệnh QA cần vùng làm việc tạm cho test và báo cáo sinh ra, trong khi bản checkout mã nguồn phải được bảo vệ khỏi mọi chỉnh sửa ngoài ý muốn.

## Quyết định

- Cài đặt VSCE bằng tệp lockfile npm dành riêng cho phát hành và PyInstaller kèm mã băm theo từng nền tảng trong tệp khóa Python. Giữ cả hai hoàn toàn tách khỏi danh sách phụ thuộc sản phẩm.
- Chỉ xuất bản gói lưu trữ npm đã kiểm thử sau khi đối chiếu mã băm SHA-256. Bắt buộc sử dụng OIDC cho cả workflow phát hành lẫn workflow khôi phục. Thiếu danh tính xác thực hoặc xuất bản thất bại sẽ dừng job ngay lập tức.
- Kiểm tra danh mục gói SPDX và nguồn gốc BuildKit, sau đó ký chứng thực (attest) đúng mã digest đã đẩy lên GHCR. Bài smoke test phát hành và script phía người dùng (`scripts/run-verified-release.sh`) bắt buộc xác minh chứng thực GitHub cho kho mã, workflow Docker, tag nguồn và vị từ SLSA trước khi chạy image theo digest.
- Tắt mạng theo mặc định. CLI cấp quyền truy cập mạng và thư mục đầu ra ghi được một cách độc lập. Backend chạy `/solo` chỉ ghi vào một bản sao dùng một lần. Cả hai trình chạy Docker đều giới hạn thời gian thực thi và tự động dọn container quá hạn.
- Vận hành cả 5 dịch vụ Compose với hệ thống tệp gốc và thư mục đầu vào ở chế độ chỉ đọc, không kết nối mạng ngoài, không cấp capability và cấm leo thang đặc quyền. Mỗi dịch vụ bị giới hạn 2 CPU, 2 GiB RAM, 256 tiến trình và thời gian chạy tối đa 30 phút. Vùng staging sử dụng hệ thống tệp tạm 768 MiB và `/tmp` có giới hạn riêng 128 MiB.

## Hệ quả

Image có thể đã xuất hiện trên GHCR trước khi bước ký chứng thực hoàn tất. Phía người dùng phải từ chối mọi image thiếu chứng thực hoặc chứng thực không khớp. Bản phát hành trên GitHub sẽ chờ bài smoke test hoàn thành. Cần cấu hình npm trusted publishing cho từng workflow mà đội ngũ duy trì sử dụng.

Cần chuẩn bị sẵn thư mục đầu vào và thư mục báo cáo trước khi khởi chạy Compose. Sử dụng `SYNAPSE_TARGET_DIR` và `SYNAPSE_REPORTS_DIR` để ghi đè đường dẫn mặc định. Chỉ thư mục báo cáo được lưu giữ bền vững và UID `10001` cần có quyền ghi tại đó. Các dự án quy mô lớn hơn phải nằm trong ngân sách staging hoặc chạy trên runner được cấp phát riêng.

## Kiểm chứng

Chạy `python -m pytest tests/test_release_tool_pins.py tests/test_docker_integration.py tests/test_docker_sandbox_runner.py tests/test_agent_runner.py` cùng Docker daemon để thực thi các ca kiểm thử trực tiếp. Các fixture registry kiểm tra nhánh thành công đã ký chứng thực. Một đợt phát hành thực tế vẫn yêu cầu đủ bước xác minh registry và danh tính trong workflow phát hành (`.github/workflows/release.yml`).
