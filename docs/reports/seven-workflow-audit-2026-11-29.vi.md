<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
-->

# Đánh giá 7 lệnh Synapse Hub · 29/11/2026

**Điểm tổng 7,7/10.** Hub có thể nối kế hoạch với kiểm thử theo milestone, đưa bằng chứng vào review và chặn ship khi snapshot đổi. Rủi ro tập trung ở ba quyết định mà người dùng dựa vào để đi tiếp: một plan có đủ điều kiện chia việc hay chưa, review đã đọc hết phần thay đổi hay chưa, và kết quả review nào cho phép đóng việc.

**Phạm vi.** Checkout `8b2d87f` cùng các thay đổi cục bộ hiện có. Đối chiếu bảy skill chuẩn, bộ dispatch CLI, runner, kiểm thử và ADR-0035. Kiểm thử và fixture chạy offline trên bản sao cô lập. Các số liệu chỉ mô tả hành vi cục bộ trong mẫu đã kiểm tra. Chưa đo hiệu năng ở quy mô sản xuất, trải nghiệm trên IDE khác, worker thật hay toàn bộ CI đa nền tảng.

## Luồng sử dụng

- **Luồng code** đi từ `/super-plan` qua `/solo` đến `/review`. Nếu review yêu cầu sửa, quay về `/solo` và tạo bằng chứng mới. `/ship` kiểm tra receipt và trạng thái workspace trước khi thu hoạch ADR, dọn bản nháp hoặc worktree.
- **Nhánh điều tra** dùng `/debug` khi có lỗi. Kết quả triage cung cấp dấu vết và giả thuyết cho ca Red. Việc xác nhận bản sửa diễn ra ở bước thực thi và review.
- **Nhánh QA thủ công** dùng `/manual` cho BRD, test case, mức bao phủ yêu cầu và spec mutation. Luồng lập kế hoạch, thực thi và review có profile manual tương ứng.
- **Nhánh song song** dùng `/teamwork` khi người dùng yêu cầu và phạm vi ghi của các milestone độc lập. Broker giao việc, worker hoàn tất và diff tích hợp qua review là ba mốc cần bằng chứng riêng.

## Thang điểm

Bốn cột có trọng số bằng nhau. **Chức năng** đo khả năng thực hiện mục tiêu chính. **Ca biên** đo xử lý dữ liệu thiếu, sai hoặc kết quả chưa đủ. **Bằng chứng** đo mức kết quả phản ánh đúng phần việc đã kiểm tra. **Bàn giao** đo sự nhất quán giữa người dùng CLI, hướng dẫn và bước kế tiếp. Mốc 9–10 dành cho hành vi có kiểm thử trực tiếp và nhất quán trong phạm vi khảo sát, 7–8 khi đường chính đạt nhưng còn thiếu một trường hợp có ảnh hưởng, 5–6 khi người dùng có thể đưa ra quyết định sai từ kết quả hiện tại. Điểm là nhận định kỹ thuật, lấy trung bình trước khi làm tròn. Tỷ lệ test đạt được báo cáo riêng.

| Lệnh | Chức năng | Ca biên | Bằng chứng | Bàn giao | Điểm /10 |
|---|---:|---:|---:|---:|---:|
| /super-plan | 9 | 8 | 7 | 8 | 8,0 |
| /solo | 9 | 8 | 8 | 9 | 8,5 |
| /review | 9 | 8 | 7 | 7 | 7,8 |
| /teamwork | 8 | 6 | 6 | 7 | 6,8 |
| /debug | 8 | 6 | 6 | 8 | 7,0 |
| /manual | 9 | 8 | 8 | 8 | 8,3 |
| /ship | 9 | 8 | 8 | 6 | 7,8 |

## Bằng chứng và điểm nâng cấp

| Lệnh | Năng lực đã đối chiếu | Quan sát trên checkout | Tác động và tiêu chí nghiệm thu |
|---|---|---|---|
| **/super-plan** | Route nhận diện checkout có thay đổi, scaffold sinh DAG, sentinel và mutator kiểm tra cấu trúc. | Bản scaffold của chính tác vụ này ghép Python và skill Markdown vào một gate `py_compile`. Chạy gate cho kết quả exit 1 với `SyntaxError` tại Markdown. Một fixture có khoảng trắng trong tên thư mục cũng cho ra chuỗi gate chưa bao tên đường dẫn. | Chọn sensor theo loại file. Chạy thật gate được sinh trên fixture Python, Markdown, hỗn hợp và đường dẫn có khoảng trắng. Fixture đúng phải đạt và fixture sai phải trượt đúng sensor. |
| **/solo** | Có thứ tự DAG, chặn chu trình, scope guard và bằng chứng Red/Mutation theo milestone. | Với plan chỉ có M1 nhưng khai báo phụ thuộc M404, hàm biên dịch trả về spec `M1 → M404`. Quan sát dừng ở bộ biên dịch. | Từ chối ID phụ thuộc không tồn tại trước khi chạy gate hay ghi receipt. Giữ hỗ trợ khai báo node hợp lệ ở đoạn sau của file. |
| **/review** | Có đối chiếu plan, kiểm tra caller, phân loại finding và ký receipt gắn với snapshot. | File văn bản mới 270.020 byte có dấu kiểm tra ở cuối. Hàm dựng diff chỉ đọc tối đa 262.144 byte và diff trả về thiếu dấu đó. Thử nghiệm đo riêng nội dung diff đầu vào. | Hiển thị số byte đã kiểm tra, tổng số byte và trạng thái cắt ngắn. Chặn chấp thuận toàn phần khi phạm vi còn thiếu. Test đúng ngưỡng và vượt một byte. |
| **/teamwork** | Kiểm tra đường dẫn trùng, quan hệ thư mục cha–con và đường dẫn vượt repo. Có phân biệt đã giao việc với worker hoàn tất. | CLI xác nhận một plan chỉ có milestone tuần tự với `disjoint=true`, exit 0 và `NOT_DISPATCHED`. Trong mã nguồn, không có node đủ điều kiện cũng dẫn đến danh sách xung đột rỗng. | Phân biệt “đủ điều kiện chia việc” và “không có node song song”. Với dispatch có plan, phải xác nhận write set và manifest trước khi cấp worktree hoặc gửi việc. Giữ chức năng kiểm tra sức khỏe broker riêng. |
| **/debug** | Đọc JUnit, tạo fingerprint, sử dụng lịch sử khớp test và giới hạn lượt chạy lặp. | Fixture chỉ đạt nếu chạy trong thư mục đích. Gọi từ thư mục khác với một repeat: nhận 0/1 lượt đạt và `DETERMINISTIC_FAIL`. Hàm chạy subprocess không chuyển cwd sang target. | Chạy lặp trong đúng project. Một lần lỗi phải trả số mẫu và trạng thái chưa đủ bằng chứng. Khi thiếu runner, trả JSON lỗi có thể xử lý. |
| **/manual** | Audit BRD và test suite, kiểm tra đủ input theo mode, đối chiếu REQ/AC và chạy spec mutation. Có test Markdown, XLSX và tiếng Việt. | Tra riêng một tên field không tồn tại cho `CHECKLIST_LOOKUP_ONLY`, `checklist_fields={}`, exit 0. Engine checklist đã giữ danh sách field không hợp lệ, wrapper bỏ thông tin này. | Trả tên field chưa nhận diện. Với danh sách trộn, giữ phần đã khớp và đánh dấu kết quả một phần. Kiểm thử tên hợp lệ, alias, tên sai, hỗn hợp và chuỗi trắng. |
| **/ship** | Có kiểm tra chữ ký, repo và snapshot; tests kiểm tra receipt cũ, sai repo, hỏng, thiếu và tác động trước cleanup. | Với một `Should fix` ở normal mode, hàm verdict trả `APPROVED_WITH_NOTES`, exit 0. Dùng receipt được ký cho fixture đó, CLI ship dry-run trả exit 1. Skill review và ship mô tả normal mode được qua, còn CLI và hướng dẫn ship sinh cho IDE yêu cầu `APPROVED`. | Đề xuất lấy chính sách đang chạy làm chuẩn. Công bố chung ma trận normal/strict từ review sang ship và kiểm thử qua CLI, gồm cả trường hợp snapshot thay đổi. |

**Điểm cần thống nhất trước khi đổi chính sách:** kế hoạch giữ điều kiện `APPROVED` để đóng việc. Nếu sản phẩm muốn cho phép bàn giao có ghi chú, cần thiết kế cách lưu và xác minh mode trong receipt đã ký. Việc cho qua chỉ dựa vào mã thoát của lệnh review sẽ bỏ mất ngữ cảnh này.

Các vị trí đối chiếu trong mã gồm [scaffold](../../tools/design/super_plan_engine.py), [biên dịch DAG](../../tools/orchestration/plan_dag_bridge.py), [dựng diff review](../../tools/orchestration/senior_code_review.py), [xác minh receipt](../../tools/orchestration/plan_review_auditor.py), [workflow CLI](../../tools/orchestration/workflow_cli.py) và [phân loại lượt chạy lặp](../../tools/lint/flaky_detector.py). Quyết định kiến trúc gốc nằm trong [ADR-0035](../adr/ADR-0035-workflow-evidence-and-workspace-ownership.md).

## Kiểm chứng thực nghiệm

| Kiểm tra | Kết quả trong phiên đánh giá |
|---|---|
| Gọi `python3 -m tools.core.cli <lệnh> --help` qua từng entrypoint | 7/7 exit 0 |
| Schema của thư mục skill chuẩn | 7 hợp lệ, 0 lỗi |
| Pytest nhóm workflow, lifecycle, manual, DAG, reconciliation | 57 passed in 24.99s |
| Pytest nhóm senior review và super-plan/harvester | 67 passed in 7.24s |
| Kế hoạch đã chỉnh bằng tay | Super lint đạt, biên dịch 8 node, chỉ M1 sẵn sàng ở đầu DAG. Calibrate trả loss 0. Plan mutation đạt 12/12. |

Hai lệnh tái chạy bộ kiểm thử, từ thư mục gốc của checkout cô lập:

```sh
SYNAPSE_OFFLINE=1 python3 -m pytest -q tests/orchestration/test_workflow_cli_commands.py tests/core/test_workflow_lifecycle_commands.py tests/orchestration/test_review_plan_solo_reconciliation.py tests/orchestration/test_super_plan_solo_review_hardening.py tests/orchestration/test_plan_dag_solo_bridge.py tests/manual/test_manual_pipeline_adapter.py
SYNAPSE_OFFLINE=1 python3 -m pytest -q tests/orchestration/test_senior_code_review.py tests/design/test_super_plan_and_harvester.py
```

## Thứ tự thực hiện

1. **M1–M3** chặn ba trường hợp bước sau có thể dùng bằng chứng thiếu: teamwork chưa có node phù hợp, solo thiếu prerequisite và review chỉ có một phần nội dung file.
2. **M4–M6** sửa kết quả điều tra lỗi, tra cứu checklist và sinh gate theo loại file. Từng milestone cần ca Red trước sửa, ca Green sau sửa và kiểm thử giữ tương thích với caller hiện có.
3. **M7–M8** thống nhất hợp đồng review–ship, chạy fixture qua các CLI công khai, ghi nhận quyết định nối tiếp ADR-0035 rồi chạy impact DoD. Tiêu chí bàn giao gồm kết quả JSON, exit code và trạng thái fixture sau khi một bước bị chặn.

[Kế hoạch thực thi theo milestone](../../.synapse/plans/close-evidence-gaps-across-seven-workflow-handof.md)
