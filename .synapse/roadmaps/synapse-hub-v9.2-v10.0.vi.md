<!-- Copyright (c) 2026 Thế Vị (@TeeVee98). MIT License. -->
# Synapse Hub và Synapse Studio · Lộ trình v9.2.0 → v10.0.0

**Kế hoạch 1.0** · Nền `main` phiên bản 9.1.2, commit `72b24e6b` · 9 phiên bản · 60 mốc · Chưa triển khai

[Bản kỹ thuật cho AI và người triển khai](../plans/synapse-hub-v9-2-0-to-v10-0-0-autonomous-qa-plat.md) có phạm vi sửa, điều kiện phụ thuộc, bài kiểm thử, cách khôi phục và bằng chứng cần thu cho từng mốc. Tài liệu này dùng để quyết định ưu tiên và nghiệm thu. Các con số mục tiêu bên dưới là đề xuất cần thống nhất trước khi đo.

## Đích đến

Một QA nhận yêu cầu “Kiểm thử thay đổi phân quyền của bản mới, so với bản trước và lập báo cáo”. Studio giúp xác nhận dự án, môi trường và quyền thao tác. Hub tìm quy tắc nghiệp vụ, truy vết ca bị ảnh hưởng, đề xuất phạm vi kiểm thử và thực thi phần đã duyệt. QA xem bằng chứng, duyệt bản nháp lỗi, kiểm thử lại và quyết định có nên phát hành. Nếu thiếu bằng chứng, kết quả phải nói rõ còn thiếu gì.

**Giữ Studio làm nơi làm việc của QA.** Hub quản lý nghiệp vụ kiểm thử, quyền, lịch sử, học hỏi và chính sách phát hành. Studio dùng lại phần lõi cho người thích giao diện. Người dùng CLI và CI vẫn làm việc độc lập. Tester vẫn nhập Excel, chạy thủ công, ghi lỗi và xuất báo cáo khi không có AI. Computer Use là một cách thực thi có thể tắt riêng.

### Thứ tự ưu tiên

| Phiên bản | Mốc | Kết quả người dùng nhận được | Điều kiện quyết định |
|---|---|---|---|
| v9.2.0 | M1–M7 | Cài, đổi thư mục, khôi phục dữ liệu và làm bài QA đầu tiên | Không mất lịch sử hay ghi đè dữ liệu |
| v9.3.0 | M8–M14 | Thao tác nhanh, thấy tiến độ và dừng được | Đo đủ từng nhà cung cấp trên ứng dụng thật |
| v9.4.0 | M15–M20 | Tra cứu nghiệp vụ có nguồn, thấy khoảng trống kiểm thử | Không lẫn dự án hay bịa câu trả lời |
| v9.5.0 | M21–M26 | Đề xuất bộ hồi quy có lý do | So với bộ đầy đủ trước khi cho phép rút gọn |
| v9.6.0 | M27–M34 | Giao việc từ yêu cầu đến báo cáo, tiếp tục được sau gián đoạn | Không lặp thao tác, số liệu khớp từng lần chạy |
| v9.7.0 | M35–M42 | Đẩy lỗi đã duyệt và đồng bộ kết quả | Xác minh riêng từng nơi nhận |
| v9.8.0 | M43–M49 | Học từ dự án khác khi được phép | Chứng minh có lợi trên dữ liệu chưa dùng để học |
| v9.9.0 | M50–M55 | Thử với người dùng thật, chốt nền tảng hỗ trợ | Quyết định đầu tư Studio dựa trên số liệu |
| v10.0.0 | M56–M60 | Đánh giá nghiệm thu độc lập cho phạm vi đã công bố | Có thể truy vết và khôi phục trước khi phát hành |

## 1. v9.2.0 · Ưu tiên sự ổn định

**Dùng lại** bộ đóng gói Tauri, worker Python, kho QA cục bộ, sao lưu, nhập Excel, báo cáo và hướng dẫn QA có sẵn.

- **M1–M2.** Gắn mã bản dựng vào gói. Kiểm tra nguồn Hub, Python và Playwright thực sự được nạp. Tệp khởi động tại `delivery-v2/Start-Studio-Release.cmd` trỏ tới ba đường dẫn đã mất trên máy khảo sát. Sửa tại công cụ sinh gói, giữ nguyên bản cũ làm đối chứng.
- **M3–M5.** Kiểm tra khôi phục giữa hai bản. Chuẩn hóa thông báo Việt và Anh. Người mới thấy ngay lựa chọn tạo dự án, nhập bảng tính hoặc tiếp tục lần kiểm thử đang dở.
- **M6–M7.** Dùng hồ sơ sạch, nhập bộ 100 ca có cả dòng lỗi và tên trùng. Ghi một lỗi ở bản A, kiểm thử lại đạt ở B, mở lại app rồi xuất Excel. Lịch sử A vẫn phải phản ánh đúng thất bại.

**Điểm dừng R92.** Nếu mất bằng chứng hoặc kết quả bị gộp sai giữa hai bản, dừng nâng cấp kho và thử khôi phục. Thu thời gian gốc cho đợt v9.9 ngay từ đây.

## 2. v9.3.0 · Điều khiển máy tính đáng tin cậy

**Dùng lại** cơ chế dò provider, phiên đã khởi tạo, đọc thay đổi giao diện, con trỏ, lớp điều khiển hệ điều hành và kiểm tra quyền.

- **M8–M10.** Đo từ nút Chạy đến kết quả đã xác minh. Xử lý lỗi gõ tiếng Việt, phản hồi AI không đúng cấu trúc, hết hạn mức và tiếp tục đúng phiên. Người dùng tự quyết định đổi nhà cung cấp.
- **M11–M12.** Kiểm tra đúng cửa sổ và trạng thái sau nhấp. Thử gom tối đa ba thao tác ít rủi ro khi từng thao tác vẫn được kiểm tra. Gặp hộp thoại bất ngờ thì quan sát lại.
- **M13–M14.** Kiểm tra con trỏ, DPI, vùng ảnh được phép, ưu tiên người dùng khi giành chuột. Phân biệt vẽ trực tiếp với tạo ảnh rồi mở tệp. Ghi rõ AI có thực sự tham gia hay chỉ dùng lệnh tại máy.

**Điểm dừng R93.** Bản thử cũ chạy qua engine ghi nhận Antigravity 21 đạt và 9 lỗi. Codex 4 đạt, 5 lỗi và 21 bị chặn do quota. Đây là mốc tham khảo. Cần chạy lại từ giao diện bản mới với 30 nhiệm vụ cho mỗi provider, trong đó có 6 đề mới. Mục tiêu tối thiểu 27/30 mỗi đường chạy, ít nhất 10 tác vụ thực sự gọi AI mỗi bên với tỷ lệ đạt từ 90%, không có báo đạt sai hoặc thao tác trái phép. Giữ riêng các ca bị chặn. Thiếu quota thì chưa kết luận.

Mục tiêu tốc độ gồm p95 phản hồi giao diện dưới 100 ms, trạng thái đầu dưới 300 ms và thao tác tại máy sau khởi động dưới 500 ms. Phấn đấu hoàn thành ba bước WordPad qua AI dưới 5 giây theo trung vị. Chỉ so sánh Skydive khi chạy cùng điều kiện.

## 3. v9.4.0 · Hiểu nghiệp vụ theo dự án

**Dùng lại** phiên bản ca kiểm thử, lịch sử thực thi, liên kết bằng chứng, kho bài học cục bộ và tính độ bao phủ.

- **M15–M16.** Nối yêu cầu → chức năng → vai trò → ca kiểm thử → bản dựng → lỗi → lần kiểm thử lại. Tên trùng không được đồng nhất hai đối tượng.
- **M17–M18.** Hiển thị tài liệu hết hiệu lực, quy tắc mâu thuẫn và quyền chưa có ca kiểm thử. Khi thu hồi quyền, kiểm tra ngay, sau tải lại và sau đăng nhập lại. Xác minh cả kết quả lưu tại nguồn.
- **M19–M20.** Cho QA hỏi lý do của một đề xuất và mở được bằng chứng đúng phiên bản. Thiếu nguồn thì yêu cầu bổ sung. Chỉnh sửa đi qua lịch sử duyệt hiện có.

**R94.** Dùng 30 câu hỏi trên hai dự án. Ít nhất 17/18 câu có dữ kiện được trả lời đúng kèm nguồn. Cả 12 câu còn thiếu hoặc mâu thuẫn phải được nhận diện. Không lộ dữ liệu giữa dự án.

## 4. v9.5.0 · Chọn phạm vi kiểm thử hồi quy

**Dùng lại** phân tích tệp bị ảnh hưởng, xếp hạng, chia dữ liệu theo thời gian, bằng chứng lỗi và bước duyệt phạm vi trong Studio.

- **M21–M22.** Tìm thay đổi trực tiếp, gián tiếp, đổi tên, xóa tệp và sửa quy tắc nghiệp vụ. Luôn giữ các ca quan trọng về phân quyền, hợp đồng giao tiếp và lỗi nghiêm trọng cũ.
- **M23–M24.** Chạy xếp hạng ở chế độ đối chiếu. Trình bày lý do chọn, lý do loại, thời gian dự kiến và phần chưa biết. Duyệt lại nếu bản dựng hoặc phạm vi đổi.
- **M25–M26.** Cho QA chuyển về bộ đầy đủ. So sánh lỗi thực phát hiện độc lập giữa hai bộ trên cùng bản dựng. Không dùng nhãn tương lai để dự đoán quá khứ.

**R95.** Ít nhất 20 cặp bản dựng trên hai dự án, có tối thiểu 10 lỗi đã xác nhận. Giữ 100% lỗi nghiêm trọng, ít nhất 95% tổng lỗi và giảm từ 25% thời gian trung vị. Khi chưa đủ bằng chứng, chỉ gợi ý thứ tự chạy và vẫn giữ bộ đầy đủ.


## 5. v9.6.0 · Từ một yêu cầu đến báo cáo nghiệm thu

**Dùng lại** hướng dẫn tiếp nhận yêu cầu, chu kỳ QA, quản lý quyền trong ứng dụng, chuẩn hóa kết quả, bản nháp lỗi và xuất báo cáo.

- **M27–M28.** Xác nhận mục tiêu, phạm vi, giới hạn chi phí và thao tác được phép. Lưu dấu từng bước để sau khi khởi động lại có thể xác định việc đã làm và việc cần đối soát.
- **M29–M30.** Nối ca thủ công với kết quả tự động và bằng chứng. Chỉ đóng vòng kiểm thử lại khi có kết quả đúng ca, đúng bản, đúng môi trường.
- **M31–M32.** Tách rõ quyền xem dữ liệu tại máy và quyền chạy lệnh trong dự án. Thử giả mạo đường dẫn, đổi nội dung sau khi duyệt và gửi lại một yêu cầu.
- **M33–M34.** Đưa tiến độ, điểm cần người duyệt, khả năng tiếp tục và so sánh hai bản dựng vào Studio. Excel và Markdown cùng xuất từ một ảnh chụp dữ liệu nhất quán.

**R96.** Thử thủ công ngoại tuyến, web có AI, API và hồi quy kết hợp. Ngắt tại mỗi ranh giới ghi dữ liệu, tiếp tục hai lần. Không có tác dụng phụ lặp, không báo đạt khi thiếu bằng chứng, không lệch số liệu báo cáo.

## 6. v9.7.0 · Kết nối hệ thống của đội QA

**Dùng lại** bộ kết nối Jira, hàng đợi chống gửi trùng, liên kết lỗi, đồng bộ vòng đời và xuất nhập JUnit.

- **M35–M37.** Chuẩn hóa bước xem trước, gửi, tìm lại và đối chiếu. Dùng Jira làm mẫu cho GitHub Issues và GitLab Issues. Tách quyền tạo lỗi khỏi quyền chia sẻ kinh nghiệm.
- **M38–M39.** Hoàn thiện một cấu hình quản lý kiểm thử mà đội thực sự sử dụng. Đồng bộ trạng thái mở lại, kiểm thử lại và xử lý xung đột khi hai phía cùng sửa.
- **M40–M42.** Xem chính xác đích nhận, trường bị ẩn và tệp được phép gửi. Xác nhận gắn với nội dung cụ thể. Mất kết nối sau khi gửi thì tìm lại kết quả trước khi thử lại.

**R97.** Chạy trên môi trường thử riêng được phép của từng hệ thống. Một lỗi đã duyệt chỉ sinh một liên kết hợp lệ. Không có quyền thì chỉ xuất bản nháp tại máy, ghi rõ phần chưa kiểm chứng.

## 7. v9.8.0 · Chứng minh việc học liên dự án hữu ích

**Dùng lại** Global Knowledge Network v9.1.0, kho học cục bộ, cơ chế duyệt, cách ly, thu hồi và đánh giá hiện có. Tiếp tục dùng GitHub làm hạ tầng trước mắt.

- **M43–M44.** Chỉ rút mẫu kinh nghiệm từ kết quả đã kiểm tra. Loại tên khách hàng, dữ liệu thật và nội dung có thể thực thi. Người dùng xem trước và duyệt từng đóng góp.
- **M45–M46.** Duyệt độc lập, xác minh gói, cách ly ở nơi nhận, kiểm tra phù hợp trước khi áp dụng. Rút lại bài học thì các đề xuất mới không được dùng bài học đó nữa.
- **M47–M49.** So ba chế độ cùng điều kiện gồm không dùng bài học, chỉ học trong dự án và dùng thêm bài học đã duyệt từ dự án khác. Studio phải cho biết vì sao một bài học được dùng, đang chờ hay đã bị thu hồi.

**R98.** Thử ít nhất 10 tác vụ riêng cho mỗi nhóm web, hợp đồng API và phân tích kiểm thử thiếu ổn định. Dữ liệu thử phải độc lập với dữ liệu học. Lợi ích vượt biến động tự nhiên, không tăng kết quả đạt sai, không lộ dữ liệu, không dùng bài học đã thu hồi. Cần bằng chứng GitHub thử nghiệm và phê duyệt từ QA, người phụ trách quyền riêng tư và người bảo trì. Thiếu điều kiện thì tiếp tục học cục bộ.

## 8. v9.9.0 · Quyết định có nên mở rộng Studio

**Dùng lại** báo cáo tuần, lịch sử, chính sách sẵn sàng phát hành, kiểm tra nền tảng và đồng bộ có sẵn.

- **M50–M51.** Thử 2–4 tuần trên ít nhất ba dự án được phép và năm người dùng, có QA thủ công, tự động và trưởng nhóm. So sánh cách làm hiện tại với Studio qua ít nhất 30 cặp công việc tương đương. Đảo thứ tự để giảm lợi thế do đã quen bài.
- **M52–M53.** Cài thật trên Windows, macOS và Ubuntu Desktop. Ghi riêng X11, Wayland và WSL. Mô phỏng mất mạng, đầy đĩa, hai người cùng đồng bộ. Đo tải trên dịch vụ HTTP thử riêng.
- **M54–M55.** Kiểm tra bộ cài, chữ ký và hạ phiên bản. Chốt phạm vi hỗ trợ, số người chủ động quay lại và những bước làm người dùng phải rời app.

| Kết quả thử | Quyết định đề xuất |
|---|---|
| Tiết kiệm trung vị từ 25%, tự hoàn thành từ 90%, ít nhất 4/5 người mới có kết quả trong 10 phút, từ 60% tự quay lại tuần cuối và không giảm chất lượng | Đầu tư tiếp vào các quy trình đã chứng minh hiệu quả |
| Tiết kiệm từ 10% đến dưới 25%, ít quay lại hoặc mất nhiều công sửa tay | Thu hẹp vào các bước hữu ích nhất, sửa trở ngại và thử thêm một vòng |
| Dưới 10% sau hai đợt thử đầy đủ | Tạm dừng mở rộng, cân nhắc giữ giao diện xem và duyệt bằng chứng cùng Hub CLI |
| Thiếu mẫu, số liệu mâu thuẫn hoặc vi phạm an toàn | Chưa kết luận. Nếu có vi phạm thì ngừng tính năng liên quan ngay |

Thời gian tính cả chờ AI, khởi động, thao tác lại, sửa lỗi và xuất báo cáo. Không loại những người đã bỏ cuộc. Một bộ 100 ca là một khối lượng công việc, không phải 100 người thử độc lập.

## 9. v10.0.0 · Nghiệm thu nền tảng

- **M56.** Chốt tập tính năng, quyền, hệ điều hành và provider chính thức hỗ trợ trước khi thi. Không sửa tiêu chí sau khi thấy kết quả.
- **M57.** Chạy ba hành trình mới từ đầu đến cuối. Tester thủ công làm việc không có AI. Automation QA xử lý thay đổi và tiếp tục sau khi provider bị ngắt. QA Lead phát hiện thiếu bằng chứng, yêu cầu bổ sung và kiểm tra lại.
- **M58–M59.** Đối chiếu đúng bản dựng, duyệt độc lập, kiểm tra dữ liệu thật và diễn tập quay lại bản ổn định trong tối đa 30 phút, không mất kết quả đã ghi nhận.
- **M60.** Ra quyết định có căn cứ. Phần bắt buộc còn lỗi nghiêm trọng, thiếu phê duyệt hoặc chưa kiểm chứng thì giữ lại. Công bố phiên bản, bật mạng tri thức và gửi dữ liệu ra ngoài đều có quyền riêng.

**R100.** Cả ba hành trình phải đạt. Bằng chứng phải truy ngược về đúng phiên bản, dự án và người duyệt. Cơ chế tự động chỉ đưa khuyến nghị phát hành. Người có thẩm quyền quyết định triển khai từng nhóm, theo dõi tối thiểu 48 giờ trước khi mở rộng.

## Cách giao việc cho Antigravity hoặc Codex

> Đọc kế hoạch kỹ thuật tại `.synapse/plans/synapse-hub-v9-2-0-to-v10-0-0-autonomous-qa-plat.md` và lộ trình tiếng Việt này. Kiểm tra mã nguồn hiện tại trước khi sửa. Nếu chưa có lần chạy thì bắt đầu M1 của v9.2.0. Nếu đã triển khai, xác minh bằng chứng và tiếp tục mốc đầu tiên chưa đạt. Dùng một phiên /solo tuần tự trong worktree riêng. Đối chiếu ký hiệu và phạm vi sửa, tái sử dụng phần hiện có, chạy kiểm thử và ghi bằng chứng từng mốc. Cuối mỗi phiên bản ghi rõ phần đạt, phần bị chặn và quyết định có chuyển tiếp được không. Không coi kiểm thử tự động thay cho sử dụng thật. Không tự chuyển nhà cung cấp, tự công bố hay gửi dữ liệu ra ngoài.

Khi cần tiếp tục ở phiên khác, ghi lại mã nguồn, mốc đã xác minh, thay đổi đang dở, đường dẫn bằng chứng, quyền đã cấp, thao tác chưa rõ kết quả, lệnh tiếp theo và phương án khôi phục. Git theo dõi cả hai tài liệu trong `.synapse`. Khi tạo worktree mới, kiểm tra đúng phiên bản kế hoạch trước khi tiếp tục.
