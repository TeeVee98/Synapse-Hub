<!-- closure-id: b5ad7510c8e750d928f1be6cd4fe28b5ac18fe4a53b2c224c2045ec06bdea319 -->

# ADR-0043: Khắc phục các phát hiện kiểm toán hệ sinh thái skill

- **Trạng thái:** Đã phê duyệt (đạt chuẩn DoD)
- **Ngày:** 2026-11-29
- **Kế hoạch nguồn:** `remediate-skill-ecosystem-audit-findings-from-sk.md`

## Bối cảnh

Ba skill miền bị chồng lấn với các chủ sở hữu hiện có. Danh mục phát hành, các phép kiểm tra phát hành và bộ kiểm thử bộ định tuyến cũng giả định kích thước danh mục khác nhau. Các môi trường client cần nhận được cùng một danh mục skill và câu lệnh dù cài đặt từ wheel, sdist hay npm.

## Quyết định

- Chuyển ví dụ vá mã phẫu thuật sang `lean-code-ladder`, các bước kiểm tra hoàn thành sprint sang `verification-before-completion`, và tài liệu tham chiếu benchmark sang `docs/audits/BENCHMARK_GAIN.md` đi kèm lệnh `/synapse-gain`.
- Đăng ký bốn skill miền mới bao phủ observability và chaos, đánh giá RAG, bản địa hóa (localization), cùng kiểm thử GraphQL và gRPC. Xác minh toàn bộ 58 ID miền đối chiếu với đường dẫn trong chỉ mục và mã băm nội dung SHA-256. Xác minh bảy tuyến quy trình song hành cùng các tuyến miền.
- Giữ phân loại ý định song ngữ ở trạng thái không lưu trạng thái (stateless) giữa các yêu cầu. Cho phép SkillSpector nhận diện liên kết tới các quy trình được phân phối sẵn trong khi vẫn phát hiện các thao tác đọc trái phép sang skill ngang hàng.
- Kiểm chứng hợp đồng phát hành từ các gói mới đóng gói thực tế. Giữ nguyên ký tự đại diện của hồ sơ đầy đủ (`full`) để các client sau khi cài đặt phân giải đủ toàn bộ 58 skill miền.

## Xác minh

Đợt đánh giá có chữ ký đã bao phủ toàn bộ 89 tệp thay đổi tại commit `2a09121` và trả về `APPROVED` với 0 phát hiện. Kiểm định tác động chế độ Hub vượt qua 203 ca kiểm thử trên 21 tệp kiểm thử bị ảnh hưởng. Chín cổng vượt qua trực tiếp, Gate 8 dùng heuristic tĩnh, và Gate 10 bỏ qua do lượt chạy không có artifact tải HTTP. SkillSpector ghi nhận 0 phát hiện trên 150 tệp được quét.

Các mốc mã nguồn đều có bằng chứng Red và đột biến đã ký. Ba mốc chỉ chứa kiểm thử đều phát hiện toàn bộ ba đột biến artifact độc lập. Bằng chứng đột biến của chúng được lưu tách biệt khỏi các biên nhận đột biến DAG bản địa.
