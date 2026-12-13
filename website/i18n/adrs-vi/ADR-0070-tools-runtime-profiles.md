<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT -->
# ADR-0070: Tách công cụ thành ba gói cài đặt

Đề xuất thử nghiệm ngày 13/12/2026.

Giữ chung mã nguồn và cách phát hành mặc định. Một lần chạy mẫu chưa đủ để kết luận rằng có thể xóa một lệnh công khai. Người dùng có thể cài riêng các công cụ cần thiết.

## Đóng gói và sử dụng

Chạy từ kho Git có Python 3.10 trở lên, Node.js và npm. Chọn thư mục giải nén mới. Cần có openpyxl để xuất Excel.

```sh
python3 scripts/package_dist.py --split-tools reports/tools-round6/bundles
python3 -m zipfile -e reports/tools-round6/bundles/core.zip reports/client
node reports/client/bin/agent-qa.js solo --status
```

Gói lõi hỗ trợ sáu lệnh trong `tools/TOOL_CORE_PROFILE.json`, máy chủ của tiện ích VS Code và GitHub Action xuất SARIF. Gói này bao gồm các tệp npm, mã của tiện ích, các module tương thích và các phụ thuộc Python. Khai báo thêm các lệnh gọi động hoặc tiến trình con trong `_runtime_entries`. Dùng kho đầy đủ để chạy CI của Hub, xây dựng tiện ích và phát triển công cụ.

Giải nén thêm `optional.zip` vào cùng thư mục nếu cần tích hợp chuyên biệt. Gói này cũng cung cấp lệnh `ui`, bảng điều khiển và biểu đồ xu hướng. Nếu chỉ cài gói lõi, lệnh `ui` sẽ hướng dẫn cài thêm và trả mã 2. Giải nén `experimental.zip` cuối cùng để dùng các bộ đo thử nghiệm và tối ưu câu lệnh. Dùng cả ba gói từ cùng một lần đóng gói. Để quay lại bản trước, giải nén bản đó vào thư mục mới.

## Kiểm tra

Chạy `python3 -m pytest -q tests/test_npm_package_budget_sentinel.py tests/test_domain_packages.py tests/test_package_release.py`. Mỗi tệp Python trong `tools/` thuộc đúng một gói. Gói lõi được phép chứa tối đa 70% số dòng Python hiện tại, tính cả chú thích và dòng trống. Thống kê riêng số dòng đã xóa khỏi mã nguồn và số dòng được tách khỏi gói lõi.
