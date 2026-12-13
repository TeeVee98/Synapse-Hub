<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# ADR-0040: Ghi nhận mức độ sử dụng skill quan sát được theo cửa sổ phát hành

- **Trạng thái:** Đã chấp nhận (Đạt chứng nhận DoD)
- **Ngày:** 2026-11-29
- **Kế hoạch nguồn:** `skill-audit-wave4-usage-telemetry.md`
- **Quyết định liên quan:** `docs/adr/ADR-0036-skill-truthfulness-and-usage-telemetry.md`

## Bối cảnh

Một đề xuất từ bộ định tuyến (router) chỉ cho biết skill nào phù hợp để áp dụng. Việc agent có thực sự đọc skill đó hay không và đầu ra của nó có vượt qua bước kiểm tra hay không là những quan sát hoàn toàn tách biệt. Các bản ghi phiên làm việc hiện có chỉ mô tả mức tiêu thụ token cùng thời gian sửa lỗi và có thể khuyết cả ba quan sát này.

## Quyết định

Bổ sung các trường skill tùy chọn vào cuối bản ghi sổ cái (ledger) hiện có, giữ nguyên toàn bộ 18 tham số theo vị trí. Biểu diễn trạng thái đề xuất, đã đọc và hoàn tất kiểm tra bằng ba giá trị `observed_true`, `observed_false` và `unobserved`. Lưu kết quả đầu ra dưới dạng `PASS`, `FAIL` hoặc `unobserved`. Bộ định tuyến chỉ ghi nhận đề xuất và phiên bản skill khi telemetry được bật một cách tường minh.

| Chỉ số | Tử số | Mẫu số |
|---|---|---|
| Tỷ lệ sử dụng (Usage rate) | Số tác vụ được đề xuất có quan sát xác nhận đã đọc | Số tác vụ được đề xuất có quan sát tường minh là đã đọc hoặc không đọc |
| Tỷ lệ đầu ra đạt (Output pass rate) | Số lượt kiểm tra hoàn tất đạt kết quả pass tường minh | Tổng số lượt kiểm tra đã hoàn tất một cách tường minh |
| Độ phủ quan sát (Observation coverage) | Số bản ghi xác định một skill với ít nhất một bước được quan sát | Tổng số bản ghi trong cửa sổ được chọn |

Báo cáo đầy đủ các số đếm đi kèm tỷ lệ, cả ở mức tổng thể lẫn phân rã theo mã skill và phiên bản. Khi mẫu số bằng 0, trả về `null` cho các tỷ lệ tương ứng. Một cửa sổ rỗng có độ phủ quan sát bằng 0. Bản ghi cũ chưa có nhãn phát hành vẫn được tính vào mẫu số độ phủ của cửa sổ toàn thời gian (all-window). Mỗi dòng trong sổ cái đại diện cho một tác vụ hoặc một lượt chạy được ghi nhận.

## Hệ quả

Một lượt đọc ở trạng thái chưa quan sát (`unobserved`) không làm thay đổi mẫu số của tỷ lệ sử dụng. Một bước kiểm tra đã hoàn tất nhưng chưa rõ kết quả chỉ đóng góp vào số đếm đã kiểm tra. Các bản ghi chỉ mang thông tin skill giữ nguyên vẹn thống kê về token và thời gian sửa lỗi. Các tiến trình ghi giữ khóa sổ cái xuyên suốt chu trình đọc, ghi nối và thay thế nguyên tử (atomic replacement), đồng thời sử dụng tên tệp tạm duy nhất cho mỗi lượt ghi.

## Xác minh

Quy trình rà soát kế hoạch nghiêm ngặt đã phê duyệt toàn bộ 6 tệp triển khai và xác thực 4 biên nhận Red của các milestone. Các bộ kiểm thử hồi quy về telemetry, ước lượng token và bộ định tuyến vượt qua 88 ca test, bao gồm cả bộ đánh giá tiếng Việt độc lập (held-out). Kịch bản 8 tiến trình ghi đồng thời bảo toàn nguyên vẹn toàn bộ 24 bản ghi. Kiểm thử đột biến trực tiếp tiêu diệt 18 trên 20 mutant của telemetry, và các ca test chỉ số đã bắt trọn 4 thay đổi bổ sung nhắm vào công thức tỷ lệ và độ phủ. Đợt kiểm toán Purple vượt qua thành công.

Worktree vượt qua cổng impact của Hub với 9 cổng đạt trực tiếp, 1 cổng heuristic tĩnh và 1 cổng hiệu năng bị bỏ qua do bản checkout không có artifact kiểm thử tải HTTP.
