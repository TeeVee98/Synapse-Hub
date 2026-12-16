<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
SPDX-License-Identifier: MIT -->

# Đánh giá nội dung và mức khai thác skill của Synapse Hub

Ngày 29/11/2026 · Khảo sát router tại `4761d92` · Rà soát nội dung và ví dụ tại `ddae98f` · 57 skill chuyên môn, 7 workflow và 1 skill mẫu plugin.

**Hub đã đưa đầy đủ 64 skill vận hành vào gói phân phối và router gọi được từng skill bằng tên. Chưa thể kết luận Hub khai thác 100% trong công việc thực tế.** Với một yêu cầu tiếng Việt cho mỗi skill, router chọn đúng mục tiêu ở **26/64** lượt. Quan trọng hơn, có hướng dẫn cho phép nhận kết quả xanh khi chưa thu được phép đo mà chính skill yêu cầu.

**Điểm nội dung sau khi đối chiếu ví dụ và công cụ là 8,0/10** cho 64 skill vận hành. Nhóm chuyên môn đạt 7,9/10, nhóm workflow 9,3/10. Skill mẫu plugin đạt 5/10, tính riêng. Điểm vòng trước là 8,3/10. Bảng tổng hợp dưới đây ghi điểm đã cập nhật theo cùng ba tiêu chí. Mỗi hàng có liên kết tới phần đọc sâu của chính skill đó.

**Quyết định đề xuất.** Ưu tiên sửa sáu skill có rủi ro ảnh hưởng trực tiếp đến môi trường chạy hoặc độ tin cậy của kết quả. Ba ứng viên có thể gộp sau khi bảo toàn cách gọi là `surgical-coding-principles`, `antigravity-test-sentinel` và `lean-impact-scoreboard`. Chưa có căn cứ xóa ngay ID nào hay thêm một skill tổng quát nữa. Giá trị lớn hơn nằm ở việc tìm đúng skill đang có và xác nhận đầu ra đúng như tài liệu mô tả.

## Mức khai thác đo được đến đâu?

| Câu hỏi | Bằng chứng tại checkout | Ý nghĩa |
|---|---|---|
| Đã được lập chỉ mục và đóng gói? | 57/57 ID chuyên môn có trong index, manifest và trên đĩa. Bản dựng thử npm chứa 103/103 tệp Markdown ở `skills/` và 7/7 workflow. | Người dùng gói có thể nhận cả tài liệu chính lẫn tài liệu kèm theo. |
| Có thể gọi đúng tên? | 64/64 lệnh `/<id>` trả về đúng ID qua router. Registry có 64 route. | Đường vào tường minh hoạt động. Chú thích đầu registry còn ghi 60. |
| Có tìm được bằng ngôn ngữ tự nhiên? | 26 đúng, 15 chọn ID khác, 23 không chọn. Nhóm chuyên môn 25/57, workflow 1/7. Có 15/23 lượt không chọn được phân loại `INQUIRY`. | Với mẫu này, nhận diện ý định hành động trong tiếng Việt đáng sửa trước khi chỉ điều chỉnh ngưỡng tương đồng. |
| Có cơ hội được dùng từ workflow? | Nội dung 7 workflow nhắc đích danh 8/57 ID chuyên môn. Hợp các profile liệt kê ID tường minh bao phủ 57/57. | Hai đường tiếp cận khác nhau. Workflow còn gọi tool trực tiếp. Đếm tên chỉ phản ánh liên kết hiển thị. |
| Có tìm được tài liệu phụ đúng lúc? | 14/46 tệp Markdown phụ có tên tệp xuất hiện trong SKILL.md cha, gồm 4/26 ví dụ, 9/16 tài liệu tham chiếu và 1/4 playbook. | 32 tệp còn lại có thể đến qua thư mục, tìm kiếm hoặc tài liệu khác. Nên nối theo tình huống sử dụng. |
| Bao nhiêu tác vụ thật đã dùng và hưởng lợi? | Ledger phiên có stack, token và kết quả test. Cấu trúc này thiếu ID/version skill đã đọc và kết quả theo từng skill. Receipt của một workflow chỉ phản ánh lần chạy đó. | Chưa xác định được tần suất sử dụng, tỷ lệ hoàn thành có trợ giúp hay mức giảm công sức trên tác vụ thật. |

Nguồn đối chiếu gồm danh mục, profile, bộ nhận diện ý định và định dạng ledger của chính Hub. [Index](../../skills_index.json) · [Manifest và profile](../../skills_manifest.json) · [Registry song ngữ](../../tools/core/skill_utterances_registry.py) · [Router](../../tools/core/skill_router.py) · [SessionTelemetryRecord](../../tools/core/telemetry.py)

## Sáu sửa đổi ưu tiên

| Skill | Bằng chứng và ảnh hưởng | Điều kiện nghiệm thu đề xuất |
|---|---|---|
| `katalon-cli-runner` | Mục dọn tiến trình dùng bộ lọc theo tên cho Katalon và ChromeDriver, trong khi DoD yêu cầu dừng tiến trình con. Trên runner dùng chung, một lượt có thể dừng lượt khác. Phát hiện từ đọc mã ví dụ. | Khởi tạo hai nhóm tiến trình thử nghiệm độc lập. Dọn nhóm A khi thành công, khi lỗi và khi timeout. Nhóm B còn sống cả ba lần. [Skill, mục License Recovery & Process Cleanup](../../skills/01-web-automation/katalon-cli-runner/SKILL.md) |
| `web-agent-gym-benchmarking` | Chạy một task bằng lệnh headless theo mẫu cho `execution_mode=simulated`, `database_assertion_pass_rate=1.0`, `certification=APPROVED`. Trong `run_suite`, nhánh live kiểm tra import Playwright rồi dùng chung vòng lặp đọc `sim_ms`, đặt kết quả DB thành công và ghi DOM PASS. Chỉ đổi cờ CLI vẫn thiếu phép đo. | Tách kết quả mô phỏng khỏi chứng nhận thật. Ca trình duyệt không thực hiện được thao tác hoặc DB khác kỳ vọng phải thất bại, kèm quan sát tương ứng. [Skill](../../skills/01-web-automation/web-agent-gym-benchmarking/SKILL.md) · [run_suite](../../tools/orchestration/browsergym_eval.py) |
| `mipro-prompt-compiler` | Mẫu compile 20 trial trả `optimized_mutation_score=0.96`, baseline 0.68. Luồng compile gọi `evaluate_candidate` để chấm instruction và số demo. Hàm mutation riêng còn có nhánh cho 0,85 khi tổng mutant bằng 0. Dễ hiểu nhầm 0,96 là đã diệt 96% mutant. | Tách trường điểm heuristic, số mutant áp dụng, số bị diệt và số điểm chưa đo. Chỉ cấp verdict theo mutation khi có mẫu số dương, target và bằng chứng chạy. [Skill](../../skills/11-ai-and-prompting/mipro-prompt-compiler/SKILL.md) · [Compiler](../../tools/lint/mipro_assertion_tuner.py) |
| `web-vitals-and-performance-profiler` | Mẫu INP khởi tạo `__maxEventDuration=0`, đọc lại với `\|\| 0` và chỉ kiểm tra nhỏ hơn 200. Khi thiếu sự kiện, số 0 thỏa assertion. Mẫu thực hiện một tương tác và lấy thời lượng sự kiện lớn nhất. Phát hiện từ đọc snippet. | Ca không có sự kiện phải trả “thiếu mẫu”, ca tương tác chậm phải trượt. Gắn nhãn phép đo lab, ghi số tương tác và phương pháp trước khi báo chỉ số INP. [Skill, Pattern B](../../skills/04-performance-and-load/web-vitals-and-performance-profiler/SKILL.md) |
| `backend-load-and-stress-patterns` | Với 10 request, p95=100 ms và thiếu p99, analyzer đọc p99 thành 0,0 ms và trả đạt SLA. | Summary thiếu percentile bắt buộc phải báo thiếu mẫu. Chỉ so với ngưỡng khi metric thực sự có mặt. [Chi tiết](#chi-tiet-backend-load-and-stress-patterns) |
| `qa-aci-interface` | ACI trả SYNTAX_VALID cho JS `const = 1`. Node từ chối cùng nội dung với SyntaxError. | Phân biệt kiểm ngoặc với kiểm cú pháp ngôn ngữ, và tránh cấp verdict cú pháp từ kiểm ngoặc. [Chi tiết](#chi-tiet-qa-aci-interface) |

**Skill mẫu plugin cũng có một lỗi tái hiện được.** Lệnh trong SKILL.md dùng `examples/audit_fixture.json` tính từ gốc plugin. Fixture thực ở `skills/custom-security-headers-audit/examples/`. Khi đường dẫn thiếu, tool dùng dữ liệu mặc định và trả **80/100, COMPLIANT, mã thoát 0**. Tool ghi JSON, kiểm tra sự hiện diện của năm header. Tài liệu còn hứa kiểm tra giá trị, Permissions-Policy, CVSS và báo cáo Markdown. Sửa đường dẫn, làm rõ phạm vi kiểm tra và để lỗi thiếu fixture trả mã khác 0. Giữ mẫu trong khu vực plugin để dạy cách tích hợp. [Skill mẫu](../../examples/plugins/sample-custom-plugin/skills/custom-security-headers-audit/SKILL.md) · [Fixture](../../examples/plugins/sample-custom-plugin/skills/custom-security-headers-audit/examples/audit_fixture.json) · [Tool](../../examples/plugins/sample-custom-plugin/tools/custom_security_headers.py)

## Phần nào thực sự trùng?

Bộ kiểm tra độ giống nhau của **description** trả 0 cảnh báo ở ngưỡng 0,50 cho 57 skill chuyên môn. Trong **thân bài**, nhiều skill tự ghi “Canonical Delegation” và skill cha có riêng một mục “Integrated from”. Quyết định dưới đây dựa trên việc mỗi skill còn tạo ra sản phẩm riêng nào.

| Cụm | Phần riêng cần bảo toàn | Quyết định |
|---|---|---|
| `surgical-coding-principles` và `lean-code-ladder` | Checklist kiểm từng dòng diff, ví dụ scope creep và ghi công upstream. Bốn nguyên tắc đã có trong mục cuối của ladder. Đường dẫn canonical ở dòng 13 của surgical trỏ đến vị trí cũ. | Ứng viên gộp mạnh nhất. Chuyển checklist và ví dụ sang ladder, giữ ID cũ dạng chỉ dẫn ngắn. Có test hash/SkillSpector gọi đích danh thư mục. [Test phụ thuộc](../../tests/test_audit_skills_and_kv_sentinel.py) |
| `antigravity-test-sentinel` và `verification-before-completion` | Header trạng thái riêng của Antigravity, bảng claim → bằng chứng dùng chung cho host. | Gộp quy tắc xác minh, giữ adapter cho host còn dùng header. Kiểm tra tương thích với các tier gate của từng dự án. |
| `lean-impact-scoreboard`, `repo-quality-audit` và lệnh gain | Scoreboard hiển thị số benchmark, audit tạo phát hiện theo repo. Lệnh gain đã có nội dung trình bày bộ số công bố. | Giữ lệnh gain, chuyển bảng và nguồn dữ liệu thành tài liệu tham chiếu. Chỉ bỏ hướng dẫn độc lập khi lệnh và nguồn ghi công còn hoạt động. [Lệnh gain](../../commands/synapse-gain.toml) |
| `failure-autopsy-and-healing`, `agentless-qa-repair`, `self-healing-locator` | Autopsy xác định nguyên nhân từ artifact. Patcher xếp hạng diff. Locator giải quyết định danh phần tử và xác minh tính duy nhất. | Thu gọn agentless thành recipe có thể gọi trực tiếp. Giữ locator như chuyên đề khi đã biết nguyên nhân. Giữ cả ba bộ ví dụ để test handoff. |
| `clean-pom-crafter`, `lam-script-generator`, `gherkin-to-suite` | Lần lượt sinh Page Class, truy vết story tới các method đã có và biên dịch .feature thành IR. | Giữ ba lối vào. Đặt quy tắc locator tại clean-pom, chuyển phần lặp về liên kết. |
| `e2e-testing-patterns`, `playwright-webapp-testing`, `playwright-live-interaction` | Kiến trúc suite, quản lý vòng đời server và thăm dò DOM của phiên đang mở có ba điều kiện khởi động khác nhau. | Giữ riêng. Dùng ba điều kiện này làm câu phân luồng ở đầu từng skill. |
| `/manual`, `review-spec`, `rbt-manual-testing`, `manual-qa-and-rtm-bridge` | Workflow điều phối toàn chuỗi. Ba skill chuyên môn hỗ trợ đọc BRD, thiết kế test và báo cáo thực thi/RTM. | Giữ cả bốn. Dùng ví dụ chung có REQ xuyên suốt và giải thích biến thể bảng 12/13 cột. [Chuẩn Manual QA của Hub](../../testing/manual/manual_testing_rules.md) |
| `/review` và `senior-code-review`, ba skill CI, hai skill mobile | Workflow review xác minh provenance, skill review đánh giá nội dung diff. CI có cú pháp và artifact theo nhà cung cấp. Mobile có Screen Object và flow Maestro/Detox. | Giữ các lối vào độc lập. Chuyển checklist chung sang nguồn dùng lại khi phát hiện lệch giữa các bản. |

**Điều kiện xóa trong tương lai.** Thống kê caller trong index, profile, registry, docs, lệnh, test và gói phát hành. Chạy lại mọi lối vào cũ trên cùng bộ tác vụ, so sánh artifact, kiểm tra số lần dùng alias qua một chu kỳ phát hành rồi mới cân nhắc bỏ ID. Bảo toàn thông báo bản quyền của Thế Vị (@TeeVee98) và của các tác giả upstream khi chuyển nội dung. [Manifest](../../skills_manifest.json) · [Lockfile](../../skills-lock.json) · [LICENSE](../../LICENSE)

## Điểm và hành động cho từng skill

Điểm biên tập bằng tổng ba thành phần hiện trong ngoặc. **P** là phạm vi và giá trị riêng (0–3). **H** là hướng dẫn thực hiện, độ khớp với tool và cách xử lý lỗi (0–4). **K** là khả năng kiểm chứng đầu ra, kể cả trường hợp thất bại (0–3). Điểm tối đa ở một trục nghĩa là tài liệu đáp ứng mục tiêu chính của trục đó. Điểm 0–1 phản ánh thiếu cơ chế hoặc có mâu thuẫn đáng kể. Điểm là nhận định khi đọc và đối chiếu checkout, không quy đổi từ số dòng, lượt gọi hoặc kết quả router. Mỗi ID dẫn tới tệp nguồn.

### Web và mobile

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [auth-session-and-cookie-manager](../../skills/01-web-automation/auth-session-and-cookie-manager/SKILL.md) | **8** (3/3/2) | Cập nhật | Đã ghi đường dẫn .auth và vòng đời phiên. Teardown mẫu xóa thư mục chung và chưa chứng minh thu hồi token phía server. [Đọc sâu](#chi-tiet-auth-session-and-cookie-manager) |
| [bats-testing-patterns](../../skills/01-web-automation/bats-testing-patterns/SKILL.md) | **9** (3/4/2) | Cập nhật | Mẫu kiểm lỗi tham số tốt. Test retry chưa đếm số lần gọi mock. [Đọc sâu](#chi-tiet-bats-testing-patterns) |
| [clean-pom-crafter](../../skills/01-web-automation/clean-pom-crafter/SKILL.md) | **8** (2/3/3) | Giữ | Thứ tự sáu loại locator và quy tắc đặt selector vào Page Class có giá trị dùng chung. Thu phần chuyển story thành script về một liên kết tới LAM để tránh hai bản hướng dẫn. [Đọc sâu](#chi-tiet-clean-pom-crafter) |
| [e2e-testing-patterns](../../skills/01-web-automation/e2e-testing-patterns/SKILL.md) | **8** (2/3/3) | Giữ | Có sharding, tranh chấp phiên và điều kiện chờ. Rút phần khởi động server thành hợp đồng bàn giao cho playwright-webapp-testing. [Đọc sâu](#chi-tiet-e2e-testing-patterns) |
| [katalon-cli-runner](../../skills/01-web-automation/katalon-cli-runner/SKILL.md) | **6** (3/1/2) | Sửa ưu tiên | DoD yêu cầu chỉ dọn tiến trình con, ví dụ Unix lại dừng theo tên trên cả máy. Dùng PID thuộc lượt chạy và kiểm tra tiến trình của lượt chạy thứ hai vẫn sống. [Đọc sâu](#chi-tiet-katalon-cli-runner) |
| [lam-script-generator](../../skills/01-web-automation/lam-script-generator/SKILL.md) | **7** (2/3/2) | Thu gọn | Khác biệt nằm ở bảng AC → action → phương thức → Proven/Owed. Giữ bước truy vết, bỏ bản sao quy tắc sinh mã và nói rõ cách bàn giao AC còn Owed. [Đọc sâu](#chi-tiet-lam-script-generator) |
| [mobile-appium-som](../../skills/01-web-automation/mobile-appium-som/SKILL.md) | **9** (3/3/3) | Giữ | Screen Object tách biệt capability, ví dụ cuộn Android/iOS cụ thể. Thêm tình huống bàn phím đã ẩn để kiểm tra bước dismiss trên hai nền tảng. [Đọc sâu](#chi-tiet-mobile-appium-som) |
| [mobile-maestro-detox-patterns](../../skills/01-web-automation/mobile-maestro-detox-patterns/SKILL.md) | **9** (3/3/3) | Giữ | Maestro có flow khai báo, Detox có đồng bộ và assertion riêng. Gắn cùng một ca nghiệp vụ vào hai ví dụ để người dùng thấy điều kiện chọn runner. [Đọc sâu](#chi-tiet-mobile-maestro-detox-patterns) |
| [playwright-live-interaction](../../skills/01-web-automation/playwright-live-interaction/SKILL.md) | **8** (3/3/2) | Sửa | Bước thăm dò chấp nhận count lớn hơn 0, DoD yêu cầu đúng một phần tử. Dùng ca hai nút cùng nhãn để kiểm chứng selector trước khi chuyển sang POM. [Đọc sâu](#chi-tiet-playwright-live-interaction) |
| [playwright-webapp-testing](../../skills/01-web-automation/playwright-webapp-testing/SKILL.md) | **8** (2/3/3) | Giữ hẹp | Hợp đồng yêu cầu nhận diện server của run. Ví dụ dùng cổng 5173 cố định và chỉ kiểm TCP, nên có thể lái sang app khác. [Đọc sâu](#chi-tiet-playwright-webapp-testing) |
| [web-agent-gym-benchmarking](../../skills/01-web-automation/web-agent-gym-benchmarking/SKILL.md) | **5** (3/1/1) | Sửa ưu tiên | Ví dụ headless trả APPROVED ở chế độ simulated. Chỉ công nhận benchmark trình duyệt khi có thao tác và bằng chứng DOM, DB quan sát được. [Đọc sâu](#chi-tiet-web-agent-gym-benchmarking) |

### Thiết kế kiểm thử

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [architecture-decision-records](../../skills/02-test-design/architecture-decision-records/SKILL.md) | **8** (3/3/2) | Cập nhật | Vòng đời ADR và phần hệ quả rõ. Mẫu ADR đi kèm kết thúc ở Decision dù DoD yêu cầu Consequences. Thêm chi phí, đánh đổi và liên kết quyết định thay thế. [Đọc sâu](#chi-tiet-architecture-decision-records) |
| [gherkin-to-suite](../../skills/02-test-design/gherkin-to-suite/SKILL.md) | **10** (3/4/3) | Giữ | Có đầu vào .feature, đầu ra IR, mã lỗi coverage, quy tắc xử lý tham số và giới hạn CUSTOM_CALL. Giữ ca tham số không được khai báo trong bộ kiểm tra mẫu. [Đọc sâu](#chi-tiet-gherkin-to-suite) |
| [manual-qa-and-rtm-bridge](../../skills/02-test-design/manual-qa-and-rtm-bridge/SKILL.md) | **9** (3/3/3) | Giữ | Có rubric chọn ca tự động hóa, exit report và charter khám phá. Thêm ví dụ truy ngược một lỗi trong exit report tới TC và REQ. [Đọc sâu](#chi-tiet-manual-qa-and-rtm-bridge) |
| [rbt-manual-testing](../../skills/02-test-design/rbt-manual-testing/SKILL.md) | **8** (3/3/2) | Cập nhật | QUICK/FULL có RPN, Q&A và checklist theo loại trường. Một số mục chỉ nêu bảng 12 cột trong khi hợp đồng cho phép 13. Dùng một định nghĩa và hai ví dụ hợp lệ. [Đọc sâu](#chi-tiet-rbt-manual-testing) |
| [review-spec](../../skills/02-test-design/review-spec/SKILL.md) | **8** (3/3/2) | Cập nhật | BRD có chế độ đánh giá riêng và kết quả APPROVED/BLOCKED/REVISE. Tên năm trục ở DoD khác tên năm trục trong workflow. Đồng bộ tiêu chí trước khi dùng ngưỡng 80. [Đọc sâu](#chi-tiet-review-spec) |
| [tot-exploratory-testing](../../skills/02-test-design/tot-exploratory-testing/SKILL.md) | **8** (3/3/2) | Giữ | Tách mở nhánh từ story và lập giả thuyết RCA. Liên kết một giả thuyết với quan sát, kết luận bị bác bỏ và điều kiện dừng phiên. [Đọc sâu](#chi-tiet-tot-exploratory-testing) |

### API và hợp đồng

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [api-network-mocking-interception](../../skills/03-api-and-contracts/api-network-mocking-interception/SKILL.md) | **9** (3/3/3) | Giữ | Có stub, passthrough, gateway lỗi và offline/reconnect. Ghép một ca có mock với phép kiểm tra sau khi bỏ mock để biết UI đã phục hồi. [Đọc sâu](#chi-tiet-api-network-mocking-interception) |
| [api-spec-to-e2e-matrix](../../skills/03-api-and-contracts/api-spec-to-e2e-matrix/SKILL.md) | **9** (3/3/3) | Giữ | Ma trận từ schema có boundary, lỗi và idempotency. Thêm ví dụ ghi rõ kết quả nào suy ra từ OpenAPI và kết quả nào cần xác nhận nghiệp vụ. [Đọc sâu](#chi-tiet-api-spec-to-e2e-matrix) |
| [consumer-driven-contract-testing](../../skills/03-api-and-contracts/consumer-driven-contract-testing/SKILL.md) | **9** (3/4/2) | Cập nhật | Chuỗi Pact và can-i-deploy rõ ràng. Chữ ký artifact trong handoff thiếu bước tạo và kiểm. [Đọc sâu](#chi-tiet-consumer-driven-contract-testing) |

### Hiệu năng và tải

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [backend-load-and-stress-patterns](../../skills/04-performance-and-load/backend-load-and-stress-patterns/SKILL.md) | **7** (3/3/1) | Sửa ưu tiên | Đối chiếu error rate và latency tốt. Thiếu p99 trong summary vẫn có thể qua phép chấm SLA. [Đọc sâu](#chi-tiet-backend-load-and-stress-patterns) |
| [web-vitals-and-performance-profiler](../../skills/04-performance-and-load/web-vitals-and-performance-profiler/SKILL.md) | **6** (3/2/1) | Sửa ưu tiên | Mẫu đặt thời lượng ban đầu bằng 0 rồi chỉ assert nhỏ hơn 200. Nếu observer không nhận sự kiện, ca vẫn xanh. Bắt buộc có mẫu đo và ghi rõ phép đo trên tương tác thử. [Đọc sâu](#chi-tiet-web-vitals-and-performance-profiler) |

### Bảo mật và khả năng tiếp cận

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [security-dast-sentinel](../../skills/05-security-and-compliance/security-dast-sentinel/SKILL.md) | **8** (3/3/2) | Giữ | Tách đánh giá thụ động, giới hạn môi trường và báo cáo phát hiện. Bổ sung mẫu kết quả ngoài phạm vi hoặc thiếu bằng chứng và cách chuyển sang rà soát thủ công. [Đọc sâu](#chi-tiet-security-dast-sentinel) |
| [skillspector-security-guard](../../skills/05-security-and-compliance/skillspector-security-guard/SKILL.md) | **9** (3/3/3) | Giữ | Giải thích xử lý phủ định, ký tự ẩn và chế độ strict. Ghép mẫu chính sách hợp lệ với mẫu vi phạm để kiểm tra cả cảnh báo nhầm lẫn bỏ sót. [Đọc sâu](#chi-tiet-skillspector-security-guard) |
| [wcag-audit-patterns](../../skills/05-security-and-compliance/wcag-audit-patterns/SKILL.md) | **8** (3/3/2) | Sửa | Có axe, bàn phím và tiêu chí target size. Ví dụ focus trap chỉ thử focus đầu và Escape. Bổ sung Tab/Shift+Tab ở hai đầu và ghi nhận phần tử được loại khỏi axe. [Đọc sâu](#chi-tiet-wcag-audit-patterns) |

### Điều tra lỗi và độ ổn định

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [agentless-qa-repair](../../skills/06-healing-and-resilience/agentless-qa-repair/SKILL.md) | **8** (2/3/3) | Thu gọn | Phần có giá trị riêng là tạo ba phương án và kiểm tra diff tối thiểu bằng agentless_patcher. Đưa quy trình vào recipe của failure-autopsy-and-healing, giữ lối gọi cũ. [Đọc sâu](#chi-tiet-agentless-qa-repair) |
| [antigravity-test-sentinel](../../skills/06-healing-and-resilience/antigravity-test-sentinel/SKILL.md) | **6** (2/2/2) | Gộp có điều kiện | Mẫu sentinel gắn cứng 10/10 và quy trình tự sửa chồng với verification-before-completion. Giữ biểu mẫu Antigravity làm phụ lục, lấy danh sách gate thực chạy từ receipt. [Đọc sâu](#chi-tiet-antigravity-test-sentinel) |
| [failure-autopsy-and-healing](../../skills/06-healing-and-resilience/failure-autopsy-and-healing/SKILL.md) | **9** (3/3/3) | Giữ | Có chuỗi artifact lỗi → bước hỏng → Page Class → chạy lại trên nhiều stack. Handoff nên phân biệt lỗi ứng dụng cần báo và lỗi test có thể sửa. [Đọc sâu](#chi-tiet-failure-autopsy-and-healing) |
| [flaky-test-sentinel-and-quarantine](../../skills/06-healing-and-resilience/flaky-test-sentinel-and-quarantine/SKILL.md) | **8** (3/3/2) | Sửa | Tiêu chí tốt nghiệp rõ. Sáu trong 32 chuỗi N=5 chưa thuộc loại nào trong bảng quyết định. [Đọc sâu](#chi-tiet-flaky-test-sentinel-and-quarantine) |
| [self-healing-locator](../../skills/06-healing-and-resilience/self-healing-locator/SKILL.md) | **8** (2/3/3) | Giữ hẹp | AOM rút gọn, xếp hạng và kiểm tra count bằng 1 là thao tác riêng. Chuyển phần điều tra lỗi về skill cha và thêm trường hợp hai ứng viên đồng hạng. [Đọc sâu](#chi-tiet-self-healing-locator) |
| [systematic-debugging](../../skills/06-healing-and-resilience/systematic-debugging/SKILL.md) | **8** (3/3/2) | Sửa | Bốn pha điều tra có bằng chứng. Chu kỳ ba lần thử lệch giới hạn hai lần cùng target của /debug. [Đọc sâu](#chi-tiet-systematic-debugging) |
| [test-driven-development](../../skills/06-healing-and-resilience/test-driven-development/SKILL.md) | **9** (3/3/3) | Cập nhật | Điều kiện Red đúng nguyên nhân rất rõ. Quy tắc xóa code viết trước test cần giới hạn theo quyền sở hữu. [Đọc sâu](#chi-tiet-test-driven-development) |
| [verification-before-completion](../../skills/06-healing-and-resilience/verification-before-completion/SKILL.md) | **9** (3/3/3) | Cập nhật | Ma trận claim và bằng chứng có giá trị dùng chung. Thay số gate cố định bằng số thực chạy theo tier. [Đọc sâu](#chi-tiet-verification-before-completion) |
| [visual-regression-sentinel](../../skills/06-healing-and-resilience/visual-regression-sentinel/SKILL.md) | **8** (3/3/2) | Sửa | Mẫu cho maxDiffPixelRatio 0.02 tương đương 2%, trong khi DoD ghi tối đa 0,1%. Chọn ngưỡng theo baseline, minh họa một ảnh qua và một ảnh trượt. [Đọc sâu](#chi-tiet-visual-regression-sentinel) |

### Dữ liệu và trạng thái

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [db-state-verifier-and-seeder](../../skills/07-data-and-state/db-state-verifier-and-seeder/SKILL.md) | **8** (3/3/2) | Sửa | Có query theo mã riêng, kiểm tra UI/DB và rollback. Một mẫu chỉ đóng connection sau assert. Dùng quản lý tài nguyên để đóng cả khi assert lỗi. [Đọc sâu](#chi-tiet-db-state-verifier-and-seeder) |
| [file-and-report-validator](../../skills/07-data-and-state/file-and-report-validator/SKILL.md) | **8** (3/3/2) | Sửa | Kiểm tra schema Excel và đọc CSV theo dòng có ích. Mẫu CSV có thể in PASS với tệp chỉ chứa header. Thêm số dòng mong đợi và ca export rỗng hợp lệ. [Đọc sâu](#chi-tiet-file-and-report-validator) |
| [synthetic-test-data-generator](../../skills/07-data-and-state/synthetic-test-data-generator/SKILL.md) | **7** (3/2/2) | Sửa | Dữ liệu sát biên hữu ích. Ví dụ gắn nhãn JSON chứa biểu thức JavaScript nên không phân tích cú pháp được. [Đọc sâu](#chi-tiet-synthetic-test-data-generator) |

### Chất lượng mã

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [code-refactoring-refactor-clean](../../skills/08-code-quality/code-refactoring-refactor-clean/SKILL.md) | **7** (2/3/2) | Giữ hẹp | Có danh mục code smell và playbook refactor. Xác định đầu vào là mã đã chạy cùng baseline hành vi, để tách khỏi việc chọn cách viết mới ở lean-code-ladder. [Đọc sâu](#chi-tiet-code-refactoring-refactor-clean) |
| [graphify-impact-analyzer](../../skills/08-code-quality/graphify-impact-analyzer/SKILL.md) | **9** (3/3/3) | Giữ | Đường gọi AST, danh sách test chịu ảnh hưởng và thang bằng chứng tạo đầu ra cụ thể. Thêm ca caller động bị bỏ sót và cách mở rộng phạm vi test. [Đọc sâu](#chi-tiet-graphify-impact-analyzer) |
| [lean-code-ladder](../../skills/08-code-quality/lean-code-ladder/SKILL.md) | **9** (3/3/3) | Giữ | Bảy bậc tái sử dụng kèm những phần không được cắt. Chọn làm nguồn chính cho quyết định tối giản và liên kết ví dụ so sánh diff. [Đọc sâu](#chi-tiet-lean-code-ladder) |
| [lean-impact-scoreboard](../../skills/08-code-quality/lean-impact-scoreboard/SKILL.md) | **5** (2/2/1) | Gộp có điều kiện | Bảng 39 tác vụ nêu mức giảm token 45%. Ví dụ chép lại các con số mà không kèm dữ liệu từng tác vụ. Chuyển bảng sang mẫu benchmark có nguồn và giữ lệnh tra cứu. [Đọc sâu](#chi-tiet-lean-impact-scoreboard) |
| [repo-quality-audit](../../skills/08-code-quality/repo-quality-audit/SKILL.md) | **9** (3/3/3) | Giữ | Sáu chiều đánh giá và giới hạn 20 phát hiện phù hợp khảo sát toàn repo. Bổ sung cách lấy mẫu và phạm vi chưa xem để người nhận hiểu verdict. [Đọc sâu](#chi-tiet-repo-quality-audit) |
| [senior-code-review](../../skills/08-code-quality/senior-code-review/SKILL.md) | **9** (3/3/3) | Giữ | Sáu trụ cột soi diff bổ sung cho workflow /review kiểm receipt. Dùng một ví dụ nhận xét gắn dòng lỗi, hậu quả và cách xác minh bản sửa. [Đọc sâu](#chi-tiet-senior-code-review) |
| [surgical-coding-principles](../../skills/08-code-quality/surgical-coding-principles/SKILL.md) | **6** (1/3/2) | Gộp có điều kiện | Bốn nguyên tắc đã nằm trong lean-code-ladder. Giữ checklist trước diff và ví dụ scope creep, sửa đường dẫn cũ trong thông báo chuyển giao, bảo toàn ID. [Đọc sâu](#chi-tiet-surgical-coding-principles) |
| [technical-debt-harvester](../../skills/08-code-quality/technical-debt-harvester/SKILL.md) | **9** (3/3/3) | Giữ | Có cú pháp shortcut và lệnh xuất ledger. Hai ví dụ ledger nên chỉ rõ cái nào là đầu ra CLI và cái nào là mẫu người dùng bổ sung. [Đọc sâu](#chi-tiet-technical-debt-harvester) |

### CI/CD

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [github-actions-templates](../../skills/09-ci-and-devops/github-actions-templates/SKILL.md) | **9** (3/3/3) | Giữ | Ví dụ pin action theo SHA, tách artifact theo shard và mô tả hủy run cũ. Thêm kiểm tra có báo cáo từng shard khi một shard thất bại. [Đọc sâu](#chi-tiet-github-actions-templates) |
| [gitlab-ci-templates](../../skills/09-ci-and-devops/gitlab-ci-templates/SKILL.md) | **8** (3/3/2) | Sửa | Đã cấu hình artifacts.reports.junit, nhưng lệnh test mẫu phụ thuộc reporter của dự án để có đúng file. Khai báo reporter và tránh tag latest ở image Katalon. [Đọc sâu](#chi-tiet-gitlab-ci-templates) |
| [jenkins-pipeline-templates](../../skills/09-ci-and-devops/jenkins-pipeline-templates/SKILL.md) | **8** (3/3/2) | Sửa | Hai shard chạy song song, hậu xử lý dùng allowEmptyResults. Tách file JUnit theo shard, chỉ chấp nhận trống với stage được bỏ qua có chủ đích. [Đọc sâu](#chi-tiet-jenkins-pipeline-templates) |

### Điều phối agent

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [actor-qa-swarm](../../skills/10-agent-orchestration/actor-qa-swarm/SKILL.md) | **9** (3/3/3) | Giữ hẹp | Có giao thức mailbox, publish/subscribe và shard manifest. Giữ làm tham chiếu cho /teamwork, thêm ví dụ khôi phục khi worker dừng giữa chừng. [Đọc sâu](#chi-tiet-actor-qa-swarm) |
| [agent-orchestration-multi-agent-optimize](../../skills/10-agent-orchestration/agent-orchestration-multi-agent-optimize/SKILL.md) | **6** (2/2/2) | Thu gọn | Có hướng dẫn giảm context giữa các worker. Ví dụ chia shard theo số lượng, không xét thời lượng và lỗi khi số worker bằng 0. [Đọc sâu](#chi-tiet-agent-orchestration-multi-agent-optimize) |
| [event-stream-qa-orchestrator](../../skills/10-agent-orchestration/event-stream-qa-orchestrator/SKILL.md) | **8** (3/3/2) | Cập nhật | Chuỗi hash có lệnh xác minh. Backend file ghi thêm sự kiện rollback cùng payload checkpoint. Nêu rõ thành phần nào phải tự phục hồi trạng thái nghiệp vụ. [Đọc sâu](#chi-tiet-event-stream-qa-orchestrator) |
| [persistent-planning-files](../../skills/10-agent-orchestration/persistent-planning-files/SKILL.md) | **6** (2/2/2) | Sửa | Bảng chính dùng task_plan/findings/progress nhưng handoff liệt kê bộ tên khác. Thống nhất tên và ưu tiên circuit breaker hai lần của Hub khi lỗi cùng đích. [Đọc sâu](#chi-tiet-persistent-planning-files) |
| [qa-memory-os](../../skills/10-agent-orchestration/qa-memory-os/SKILL.md) | **7** (3/2/2) | Sửa | Có phân tầng và quy tắc lọc metadata. Lệnh init trong tài liệu đặt sai vị trí cờ chọn DB. [Đọc sâu](#chi-tiet-qa-memory-os) |

### Prompt và context

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [meta-prompt-crafter](../../skills/11-ai-and-prompting/meta-prompt-crafter/SKILL.md) | **7** (2/3/2) | Cập nhật | Tách bối cảnh, yêu cầu và cấu trúc prompt. Handoff còn mô tả đầu ra Clean POM quá chung. Thay bằng prompt, ca đánh giá và điều kiện chấp nhận. [Đọc sâu](#chi-tiet-meta-prompt-crafter) |
| [mipro-prompt-compiler](../../skills/11-ai-and-prompting/mipro-prompt-compiler/SKILL.md) | **5** (3/1/1) | Sửa ưu tiên | Lệnh compile chấm heuristic theo instruction và số demo rồi xuất optimized_mutation_score. Dán nhãn điểm thay thế và yêu cầu số mutant thực trước khi tuyên bố kill rate. [Đọc sâu](#chi-tiet-mipro-prompt-compiler) |
| [qa-aci-interface](../../skills/11-ai-and-prompting/qa-aci-interface/SKILL.md) | **7** (3/3/1) | Sửa ưu tiên | Thao tác đọc và chỉnh sửa có scope. Với JS, kiểm cân bằng ngoặc có thể trả SYNTAX_VALID cho câu sai cú pháp. [Đọc sâu](#chi-tiet-qa-aci-interface) |
| [token-and-context-optimizer](../../skills/11-ai-and-prompting/token-and-context-optimizer/SKILL.md) | **9** (3/3/3) | Giữ | Có distill log, truy xuất thưa và context_slicer. Liên kết guide đi kèm và kiểm tra traceback gốc vẫn truy ra được từ bản tóm tắt. [Đọc sâu](#chi-tiet-token-and-context-optimizer) |

### Workflow của Hub

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [debug](../../.agent/skills/debug/SKILL.md) | **9** (3/3/3) | Giữ | Từ fingerprint, cache tới tái hiện đỏ và xác minh xanh có bàn giao rõ. Thêm một ví dụ cache hit vẫn cần tái hiện ở phiên bản hiện tại. [Đọc sâu](#chi-tiet-debug) |
| [manual](../../.agent/skills/manual/SKILL.md) | **9** (3/3/3) | Cập nhật | Khóa spec_hash, yêu cầu RTM và đột biến đặc tả. Nêu vì sao workflow chọn biến thể 13 cột và cách nhận bộ 12 cột hợp lệ theo chuẩn Hub. [Đọc sâu](#chi-tiet-manual) |
| [review](../../.agent/skills/review/SKILL.md) | **10** (3/4/3) | Giữ | Có ranh giới chỉ đọc, lớp đối chiếu plan–diff–receipt và verdict rõ. Thêm ví dụ receipt thuộc commit khác để minh họa một lần từ chối bàn giao. [Đọc sâu](#chi-tiet-review) |
| [ship](../../.agent/skills/ship/SKILL.md) | **8** (3/3/2) | Sửa | Quy trình lưu và dọn đúng thứ tự. Điều kiện 0 Must fix có thể chấp nhận verdict bị chặn trong chế độ strict. [Đọc sâu](#chi-tiet-ship) |
| [solo](../../.agent/skills/solo/SKILL.md) | **10** (3/4/3) | Giữ | Có receipt theo milestone, yêu cầu mutation và audit, nối trực tiếp với plan. Thêm mục tra nhanh cách tiếp tục sau khi một milestone bị gián đoạn. [Đọc sâu](#chi-tiet-solo) |
| [super-plan](../../.agent/skills/super-plan/SKILL.md) | **9** (3/3/3) | Cập nhật | Phân tier, kiểm fork, DAG và điều kiện bàn giao rõ. Tách bảng khuyến nghị model dễ đổi ra nguồn cấu hình, giữ đường ngắn cho yêu cầu chỉ cần báo cáo. [Đọc sâu](#chi-tiet-super-plan) |
| [teamwork](../../.agent/skills/teamwork/SKILL.md) | **10** (3/4/3) | Giữ | Chỉ kích hoạt có chủ đích, kiểm write set tách biệt và chia shard LPT. Minh họa hai worker cùng chạm một file phát sinh khi chạy và cách thu hồi milestone. [Đọc sâu](#chi-tiet-teamwork) |

### Plugin mẫu

| Skill | Điểm (P/H/K) | Đề xuất | Căn cứ và điều chỉnh |
|---|---|---|---|
| [custom-security-headers-audit](../../examples/plugins/sample-custom-plugin/skills/custom-security-headers-audit/SKILL.md) | **5** (3/1/1) | Sửa mẫu | Mẫu plugin có fixture riêng nhưng lệnh trỏ nhầm thư mục. Công cụ chỉ xét sự hiện diện của năm header và ghi JSON. Sửa cam kết về giá trị header, CVSS và Markdown. [Đọc sâu](#chi-tiet-custom-security-headers-audit) |

## Đọc sâu từng skill

Mỗi mục xem xét liệu người dùng làm theo ví dụ có tạo được đầu ra và bằng chứng mà skill cam kết hay không. Mỗi mục trích một đoạn nên giữ, một đoạn cần sửa và chỉ vị trí của skill liên quan. Phần nghiệm thu mô tả phép thử sau khi sửa.

**Các phép thử đã chạy ở vòng rà soát này**

| Đối tượng | Đầu vào và kết quả quan sát |
|---|---|
| File validator | Gọi nguyên hàm CSV trong Pattern B với header hợp lệ và 0 dòng dữ liệu. Hàm in `[PASS] Verified 0 streamed CSV rows without memory overflow.` |
| Synthetic data | Đưa nguyên khối Recipe B gắn nhãn JSON vào `json.loads`. Parser báo `Expecting ',' delimiter` ở dòng 6, cột 8 của khối, tại biểu thức repeat. |
| Bộ chia shard | Gọi nguyên hàm mẫu với một file và `max_agents=0`. Kết quả là `ZeroDivisionError`. |
| QA Memory | Cú pháp mẫu `init --db-path <db>` trả mã 2. Đưa cờ lên trước, `--db-path <db> init` trả mã 0 và tạo được DB tạm. |
| Phân loại flaky | Liệt kê hết 32 chuỗi P/F dài 5 và áp đúng bảng Health Tier trong tài liệu. Sáu chuỗi chưa có loại là PPPFF, PPFFF, PFFFF, FFPPP, FFFPP và FFFFP. Phép thử đánh giá bảng trong Markdown. |
| k6 | Với summary có 10 request, p95=100 ms, error rate=0 và thiếu p99, parser trả `latency_p99=0.0`. Lệnh analyzer theo mẫu trả mã 0, báo p99 bằng 0,0 ms và SLA PASS với ngưỡng p99 mặc định 1000 ms. |
| ACI | Với cùng chuỗi JS `const = 1`, `validate_syntax` trả `(True, "SYNTAX_VALID")`, còn `node --check` báo `SyntaxError: Unexpected token '='`. |

P và F trong bảng lần lượt là lượt đạt và lượt lỗi. Các kết quả trên dùng fixture cục bộ. Các nhận xét còn lại ghi hành vi của văn bản, ví dụ hoặc nhánh mã đã đọc. Báo cáo chưa chạy các suite trên dịch vụ CI, Katalon, thiết bị di động hay ứng dụng thật.

### Web và mobile · Đối chiếu nguồn

<a id="chi-tiet-auth-session-and-cookie-manager"></a>

#### auth-session-and-cookie-manager · 8/10

- **Phần tốt.** `Authenticate once per role` — Quy trình đã ghi rõ thư mục .auth, cách tách vai trò, thời điểm kiểm tra hạn và dọn file. Đây là hợp đồng đủ cụ thể để dùng chung fixture. [SKILL.md, dòng 53](../../skills/01-web-automation/auth-session-and-cookie-manager/SKILL.md#L53)
- **Vấn đề.** `fs.rmSync(authDir` — Mẫu teardown xóa cả thư mục. Hai lượt chạy cùng checkout có thể xóa phiên của nhau. Xóa file cục bộ cũng chưa chứng minh token phía server đã bị thu hồi. [SKILL.md, dòng 124](../../skills/01-web-automation/auth-session-and-cookie-manager/SKILL.md#L124)
- **Đối chiếu với qa-memory-os.** Hai bên cùng mô tả vòng đời phiên. Skill auth nên sở hữu đăng nhập và thu hồi, memory chỉ giữ tham chiếu và thời hạn. [qa-memory-os, dòng 116](../../skills/10-agent-orchestration/qa-memory-os/SKILL.md#L116)
- **Sửa và nghiệm thu.** Cấp thư mục theo run ID và role. Minh họa hai lượt A/B song song, dọn A sau lỗi và kiểm tra B còn hoạt động. Ghi kết quả thu hồi từ nhà cung cấp nếu có hỗ trợ.

<a id="chi-tiet-bats-testing-patterns"></a>

#### bats-testing-patterns · 9/10

- **Phần tốt.** `ERROR: Missing --target environment` — Ca thiếu tham số kiểm cả exit code và thông báo cụ thể. Cách này bắt được trường hợp chương trình thất bại vì một lỗi khác. [SKILL.md, dòng 83](../../skills/01-web-automation/bats-testing-patterns/SKILL.md#L83)
- **Vấn đề.** `Retry attempt 2 failed` — Mock luôn trả lỗi và assertion chỉ đọc dòng log cuối. Script có thể in dòng đó sau một lần gọi mà test vẫn xanh. [SKILL.md, dòng 111](../../skills/01-web-automation/bats-testing-patterns/SKILL.md#L111)
- **Đối chiếu với github-actions-templates.** Bats sở hữu ngữ nghĩa của CLI và số lần gọi. Workflow CI chỉ cần chạy suite và thu kết quả. [github-actions-templates, dòng 81](../../skills/09-ci-and-devops/github-actions-templates/SKILL.md#L81)
- **Sửa và nghiệm thu.** Cho mock ghi một dòng mỗi lần được gọi. Kiểm đúng số lần theo hợp đồng của cờ retries, rồi thêm trường hợp lần thử sau thành công và vòng lặp dừng.

<a id="chi-tiet-clean-pom-crafter"></a>

#### clean-pom-crafter · 8/10

- **Phần tốt.** `Credible Regression` — Bốn câu hỏi trước khi thêm test buộc tác giả chỉ ra lỗi nghiệp vụ mà test có thể bắt. Đây là tiêu chí mạnh hơn việc chỉ kiểm locator có nằm đúng file. [SKILL.md, dòng 123](../../skills/01-web-automation/clean-pom-crafter/SKILL.md#L123)
- **Vấn đề.** `Story-to-Script LAM Generation` — Pha 8 dạy lại cách chia story thành động tác và sinh script. Người chỉnh logic ánh xạ phải nhớ cập nhật cả hai tài liệu. [SKILL.md, dòng 127](../../skills/01-web-automation/clean-pom-crafter/SKILL.md#L127)
- **Đối chiếu với lam-script-generator.** LAM nhận AC và lập bảng ánh xạ. Clean POM nhận yêu cầu bổ sung phương thức Page Class. Phần trùng là chiều story → method. [lam-script-generator, dòng 43](../../skills/01-web-automation/lam-script-generator/SKILL.md#L43)
- **Sửa và nghiệm thu.** Thay pha 8 bằng một ví dụ bàn giao tên method, tiền điều kiện và trạng thái sau thao tác. Giữ hierarchy locator và luật đóng gói tại đây.

<a id="chi-tiet-e2e-testing-patterns"></a>

#### e2e-testing-patterns · 8/10

- **Phần tốt.** `o.status === 409` — Ca hai người mua món cuối kiểm chính xác một giao dịch thành công và một giao dịch bị từ chối. Oracle gắn trực tiếp với việc chống bán vượt tồn. [SKILL.md, dòng 161](../../skills/01-web-automation/e2e-testing-patterns/SKILL.md#L161)
- **Vấn đề.** `LAST_ITEM_1` — Cả hai phiên dùng cùng mã cố định, nhưng ví dụ không tạo tồn kho một đơn vị cho riêng lượt thử. Chạy lại sau khi đã bán hoặc chạy hai shard có thể làm sai tiền điều kiện. [SKILL.md, dòng 148](../../skills/01-web-automation/e2e-testing-patterns/SKILL.md#L148)
- **Đối chiếu với playwright-webapp-testing.** Đoạn lifecycle server có thể bàn giao cho skill webapp. Việc tạo fixture cho hai phiên tranh chấp thuộc suite E2E. [playwright-webapp-testing, dòng 41](../../skills/01-web-automation/playwright-webapp-testing/SKILL.md#L41)
- **Sửa và nghiệm thu.** Seed một SKU riêng có tồn kho bằng một, đưa cùng SKU cho hai context và dọn bằng finally. Chạy hai bản của ca đồng thời, mỗi bản phải thấy đúng một đơn.

<a id="chi-tiet-katalon-cli-runner"></a>

#### katalon-cli-runner · 6/10

- **Phần tốt.** `Clean JUnit XML` — Đối chiếu cả mã thoát và lỗi trong JUnit giúp phát hiện runner khởi động được nhưng test thất bại. [SKILL.md, dòng 131](../../skills/01-web-automation/katalon-cli-runner/SKILL.md#L131)
- **Vấn đề.** `pkill -f chromedriver` — Bộ lọc tìm theo tên tiến trình trên máy, không gắn với job sở hữu. Đây là sai lệch giữa ví dụ và DoD chỉ nói đến tiến trình con. [SKILL.md, dòng 79](../../skills/01-web-automation/katalon-cli-runner/SKILL.md#L79)
- **Đối chiếu với playwright-webapp-testing.** Cả hai runner cần dọn tài nguyên khi lỗi. Webapp đã mô tả nguyên tắc chỉ dọn PID do lượt chạy tạo. Phần riêng của Katalon là KRE, license và driver. [playwright-webapp-testing, dòng 46](../../skills/01-web-automation/playwright-webapp-testing/SKILL.md#L46)
- **Sửa và nghiệm thu.** Thay khối cleanup bằng quản lý PID hoặc nhóm tiến trình theo job trên từng hệ điều hành. Dùng hai job giả lập để kiểm A timeout mà B vẫn chạy.

<a id="chi-tiet-lam-script-generator"></a>

#### lam-script-generator · 7/10

- **Phần tốt.** `unmapped criteria remain` — Trạng thái Owed giữ lại AC chưa có method hoặc test đạt. Điều này hữu ích khi sinh script trước khi toàn bộ ứng dụng sẵn sàng. [SKILL.md, dòng 47](../../skills/01-web-automation/lam-script-generator/SKILL.md#L47)
- **Vấn đề.** `Every Acceptance Criterion is traced as` — DoD yêu cầu mọi AC là Proven, trong khi workflow cho phép Owed. Nếu không tách trạng thái bàn giao và nghiệm thu, người đọc dễ ghi Proven quá sớm. [SKILL.md, dòng 56](../../skills/01-web-automation/lam-script-generator/SKILL.md#L56)
- **Đối chiếu với clean-pom-crafter.** Hai tài liệu đều mô tả ánh xạ sang method. LAM có giá trị riêng ở danh sách AC và bằng chứng của từng hàng. [clean-pom-crafter, dòng 131](../../skills/01-web-automation/clean-pom-crafter/SKILL.md#L131)
- **Sửa và nghiệm thu.** Cho phép xuất bản nháp còn Owed, chặn verdict hoàn thành khi còn Owed. Ví dụ hai AC, chỉ một có kết quả test đạt và liên kết đến lần chạy.

<a id="chi-tiet-mobile-appium-som"></a>

#### mobile-appium-som · 9/10

- **Phần tốt.** `Driver & Capability Isolation` — Tách cấu hình driver theo nền tảng và đóng gói thao tác màn hình giúp cùng kịch bản nghiệp vụ chạy trên Android và iOS. [SKILL.md, dòng 48](../../skills/01-web-automation/mobile-appium-som/SKILL.md#L48)
- **Vấn đề.** `Always dismiss the virtual on-screen keyboard` — Quy tắc bắt buộc ẩn bàn phím trước cả assertion làm mất trường hợp bàn phím chính là trạng thái cần kiểm tra. Đoạn này chưa phân nhánh khi bàn phím đã ẩn. [SKILL.md, dòng 93](../../skills/01-web-automation/mobile-appium-som/SKILL.md#L93)
- **Đối chiếu với mobile-maestro-detox-patterns.** Hai skill dùng lại nguyên tắc accessibility ID. Appium sở hữu Screen Object và capability, Maestro/Detox sở hữu flow và đồng bộ của runner. [mobile-maestro-detox-patterns, dòng 42](../../skills/01-web-automation/mobile-maestro-detox-patterns/SKILL.md#L42)
- **Sửa và nghiệm thu.** Chỉ ẩn khi bàn phím che mục tiêu và ca test không kiểm chính bàn phím. Nêu kết quả mong đợi cho ba trạng thái đang hiện, đã ẩn và cần giữ để xác minh.

<a id="chi-tiet-mobile-maestro-detox-patterns"></a>

#### mobile-maestro-detox-patterns · 9/10

- **Phần tốt.** `- extendedWaitUntil:` — Flow Maestro chờ đúng trạng thái Product Catalog với thời hạn xác định. Người đọc biết màn hình nào chứng minh đăng nhập đã xong. [SKILL.md, dòng 70](../../skills/01-web-automation/mobile-maestro-detox-patterns/SKILL.md#L70)
- **Vấn đề.** `newInstance: true` — DoD đặt newInstance cạnh clearState như hai cách cô lập tương đương. Khởi tạo tiến trình mới chưa chứng minh dữ liệu đăng nhập của lượt trước đã được xóa. [SKILL.md, dòng 93](../../skills/01-web-automation/mobile-maestro-detox-patterns/SKILL.md#L93)
- **Đối chiếu với mobile-appium-som.** Cùng cần dữ liệu di động độc lập. Cách xóa dữ liệu theo runner thuộc skill này, quy tắc Screen Object thuộc Appium. [mobile-appium-som, dòng 109](../../skills/01-web-automation/mobile-appium-som/SKILL.md#L109)
- **Sửa và nghiệm thu.** Mô tả rõ reset tiến trình và reset dữ liệu ứng dụng. Chạy flow ngay sau một phiên đã đăng nhập, xác minh màn hình đăng nhập xuất hiện trước khi nhập fixture qua biến môi trường.

<a id="chi-tiet-playwright-live-interaction"></a>

#### playwright-live-interaction · 8/10

- **Phần tốt.** `matches exactly 1 target` — DoD đặt điều kiện định lượng cho locator được bàn giao. Bước quan sát, thao tác và trích trạng thái cho phép xác nhận tác động thực tế. [SKILL.md, dòng 83](../../skills/01-web-automation/playwright-live-interaction/SKILL.md#L83)
- **Vấn đề.** `count() > 0` — Ví dụ thăm dò chấp nhận hai phần tử cùng tên. Nếu dùng làm điều kiện chốt locator, nó yếu hơn DoD và có thể trỏ nhầm nút trong dialog. [SKILL.md, dòng 54](../../skills/01-web-automation/playwright-live-interaction/SKILL.md#L54)
- **Đối chiếu với self-healing-locator.** Live interaction xác minh ứng viên trên DOM hiện tại. Healing so sánh với phần tử cũ và đưa ra ứng viên. Cả hai cần cùng điều kiện duy nhất. [self-healing-locator, dòng 43](../../skills/06-healing-and-resilience/self-healing-locator/SKILL.md#L43)
- **Sửa và nghiệm thu.** Tách tìm ứng viên khỏi chấp nhận locator, giới hạn theo dialog rồi kiểm đúng một phần tử và hậu điều kiện sau click. Fixture phải có hai nút cùng nhãn.

<a id="chi-tiet-playwright-webapp-testing"></a>

#### playwright-webapp-testing · 8/10

- **Phần tốt.** `port owned by this run` — Doctor preflight yêu cầu xác minh tiến trình, bản build và quyền sở hữu cổng. Đây là điểm khác biệt đáng giữ so với skill kiến trúc suite. [SKILL.md, dòng 43](../../skills/01-web-automation/playwright-webapp-testing/SKILL.md#L43)
- **Vấn đề.** `PORT = 5173` — Ví dụ được dẫn chính thức dùng cổng cố định và xem TCP kết nối được là sẵn sàng. Nếu cổng đã do app khác chiếm, test có thể lái nhầm app. Teardown tác động vào tiến trình npm trực tiếp. [server_lifecycle_playwright.py, dòng 19](../../skills/01-web-automation/playwright-webapp-testing/examples/server_lifecycle_playwright.py#L19)
- **Đối chiếu với e2e-testing-patterns.** Phần server lifecycle đã có ở E2E. Chỉ skill này cần duy trì một ví dụ runnable về tạo, nhận diện và dọn server. [e2e-testing-patterns, dòng 181](../../skills/01-web-automation/e2e-testing-patterns/SKILL.md#L181)
- **Sửa và nghiệm thu.** Cấp cổng cho run, truyền cùng URL vào browser, kiểm token/build của server ở health endpoint. Thêm ca cổng đã bận và ca npm thoát sớm. Cả hai phải dừng trước click.

<a id="chi-tiet-web-agent-gym-benchmarking"></a>

#### web-agent-gym-benchmarking · 5/10

- **Phần tốt.** `Ground-Truth Dual Verification` — Tách bằng chứng UI và DB là thiết kế tốt cho tác vụ tạo đơn. Nó ngăn thông báo thành công trên trình duyệt che lỗi lưu dữ liệu. [SKILL.md, dòng 58](../../skills/01-web-automation/web-agent-gym-benchmarking/SKILL.md#L58)
- **Vấn đề.** `db_assert_passed = True` — Vòng tính kết quả gán thành công cho kiểm tra DB rồi cộng số lần đạt. Cờ live kiểm import Playwright nhưng vẫn đi đến vòng dùng thời lượng mô phỏng này. [browsergym_eval.py, dòng 152](../../tools/orchestration/browsergym_eval.py#L152)
- **Đối chiếu với lean-impact-scoreboard.** Gym cần tạo phép đo theo task. Scoreboard chỉ trình bày kết quả đã có nguồn. Hai bên sẽ nhân đôi sai số nếu bảng tổng hợp nhận chứng nhận giả lập. [lean-impact-scoreboard, dòng 82](../../skills/08-code-quality/lean-impact-scoreboard/SKILL.md#L82)
- **Sửa và nghiệm thu.** Đầu ra cần phân biệt simulated, observed và unavailable. Chỉ cấp chứng nhận thật khi có thao tác, quan sát DOM và truy vấn fixture DB của run. Thử trường hợp UI thành công nhưng DB thiếu dòng.

### Thiết kế kiểm thử · Đối chiếu nguồn

<a id="chi-tiet-architecture-decision-records"></a>

#### architecture-decision-records · 8/10

- **Phần tốt.** `Consequences section explicitly lists tradeoffs` — DoD yêu cầu cả chi phí của quyết định. Nhờ vậy người xem sau có thể hiểu vì sao nhóm chấp nhận một bất lợi cụ thể. [SKILL.md, dòng 102](../../skills/02-test-design/architecture-decision-records/SKILL.md#L102)
- **Vấn đề.** `We will use Markdown ADR files` — Tệp mẫu dừng sau câu quyết định này. Người sao chép nguyên mẫu sẽ thiếu chính mục Consequences dùng để nghiệm thu. [0001-record-architecture-decisions.md, dòng 12](../../skills/02-test-design/architecture-decision-records/examples/0001-record-architecture-decisions.md#L12)
- **Đối chiếu với ship.** Ship quyết định lúc nào thu hoạch ADR từ công việc đã xong. Skill ADR sở hữu cấu trúc, trạng thái và liên kết tới quyết định bị thay thế. [ship, dòng 56](../../.agent/skills/ship/SKILL.md#L56)
- **Sửa và nghiệm thu.** Thêm một hệ quả tốt, một chi phí và điều kiện xem lại vào mẫu. Kiểm mẫu bằng cùng checklist áp cho ADR mới.

<a id="chi-tiet-gherkin-to-suite"></a>

#### gherkin-to-suite · 10/10

- **Phần tốt.** `unmapped phrasing degrades to` — Giữ nguyên văn bước lạ dưới dạng CUSTOM_CALL bảo toàn ý định BA và giúp người tiếp nhận biết phần nào phải ánh xạ thủ công. [SKILL.md, dòng 111](../../skills/02-test-design/gherkin-to-suite/SKILL.md#L111)
- **Vấn đề.** `compiled (warnings allowed)` — Mã 0 có thể đi cùng cảnh báo. Nếu downstream dùng exit code làm bằng chứng suite sẵn sàng, feature thiếu assertion vẫn có thể được chuyển tiếp. [SKILL.md, dòng 87](../../skills/02-test-design/gherkin-to-suite/SKILL.md#L87)
- **Đối chiếu với lam-script-generator.** Trình biên dịch xác định bước và khoảng trống, LAM xác nhận AC bằng lần chạy test. Tên Proven/Owed xuất hiện ở cả hai nhưng bằng chứng khác nhau. [lam-script-generator, dòng 47](../../skills/01-web-automation/lam-script-generator/SKILL.md#L47)
- **Sửa và nghiệm thu.** Thêm ví dụ JSON biên dịch thành công nhưng còn G1-MISSING_ASSERTION. Trong hướng dẫn bàn giao, yêu cầu hiển thị số gap và CUSTOM_CALL trước khi công bố mức bao phủ.

<a id="chi-tiet-manual-qa-and-rtm-bridge"></a>

#### manual-qa-and-rtm-bridge · 9/10

- **Phần tốt.** `Bug_ID` — Mẫu sự cố bảo toàn liên kết từ bug về REQ và TC. Hai ví dụ framework giữ mã yêu cầu qua tag hoặc decorator. [SKILL.md, dòng 44](../../skills/02-test-design/manual-qa-and-rtm-bridge/SKILL.md#L44)
- **Vấn đề.** `` Each `TC_ID` maps to one explicit test function `` — Quy tắc một-một chưa giải thích test tham số hóa hay một TC được chạy trên hai thiết bị. Đếm từng kết quả chạy có thể nhân đôi coverage. [SKILL.md, dòng 69](../../skills/02-test-design/manual-qa-and-rtm-bridge/SKILL.md#L69)
- **Đối chiếu với rbt-manual-testing.** RBT xây quan hệ yêu cầu → tình huống khi thiết kế. Bridge duy trì quan hệ đó qua thực thi, sự cố và sign-off. [rbt-manual-testing, dòng 124](../../skills/02-test-design/rbt-manual-testing/SKILL.md#L124)
- **Sửa và nghiệm thu.** Đưa một TC chạy trên hai browser vào ví dụ. Báo hai execution, một TC duy nhất và một REQ đã chạy. Nếu một browser lỗi, báo trạng thái hỗn hợp cùng defect.

<a id="chi-tiet-rbt-manual-testing"></a>

#### rbt-manual-testing · 8/10

- **Phần tốt.** `13-column with explicit` — Cho phép cột REQ ID tường minh, hữu ích khi xuất Excel và khi người đánh giá muốn lọc theo yêu cầu. [SKILL.md, dòng 90](../../skills/02-test-design/rbt-manual-testing/SKILL.md#L90)
- **Vấn đề.** `All generated test cases must adhere to the 12-column` — Chỉ dẫn bắt buộc 12 cột ở phần schema mâu thuẫn với lựa chọn 13 ở phần QUICK và với workflow manual. Mẫu chuẩn cũng thiếu cột số RPN riêng dù DoD yêu cầu RPN tường minh. [SKILL.md, dòng 186](../../skills/02-test-design/rbt-manual-testing/SKILL.md#L186)
- **Đối chiếu với manual.** RBT sở hữu cấu trúc test case. Workflow manual dùng cấu trúc đó để chứng nhận RTM. Chép lại số cột ở hai chỗ khiến hướng dẫn lệch. [manual, dòng 58](../../.agent/skills/manual/SKILL.md#L58)
- **Sửa và nghiệm thu.** Dẫn một hợp đồng chung, cung cấp hai hàng tương đương ở hai định dạng và chỉ rõ vị trí ghi RPN. Linter phải nhận cả hai, đồng thời phát hiện hàng mất REQ.

<a id="chi-tiet-review-spec"></a>

#### review-spec · 8/10

- **Phần tốt.** `or blocking gaps are found` — Điều kiện chặn ngoài tổng điểm giúp một đặc tả tổng thể khá nhưng còn thiếu điều kiện nghiệp vụ quan trọng vẫn phải quay lại BA. [SKILL.md, dòng 115](../../skills/02-test-design/review-spec/SKILL.md#L115)
- **Vấn đề.** `Ambiguity, Testability, Completeness, Consistency, Boundary` — Tên trục ở DoD khác năm trục có trọng số trong phần Goldfish. Người chấm tay khó tái tạo điểm do tool trả về hoặc biết lý do hai verdict khác nhau. [SKILL.md, dòng 122](../../skills/02-test-design/review-spec/SKILL.md#L122)
- **Đối chiếu với manual.** Workflow manual gọi bước kiểm BRD, còn review-spec sở hữu rubric. Ánh xạ trục và ý nghĩa ngưỡng chỉ cần một nguồn. [manual, dòng 47](../../.agent/skills/manual/SKILL.md#L47)
- **Sửa và nghiệm thu.** Thêm bảng trục → mã trường trong JSON → trọng số theo mode. Cho một ví dụ tổng trên 80 nhưng còn blocker và ghi rõ verdict.

<a id="chi-tiet-tot-exploratory-testing"></a>

#### tot-exploratory-testing · 8/10

- **Phần tốt.** `Hypotheses must be grounded directly` — Đòi gắn giả thuyết với log là nguyên tắc tốt cho phiên khám phá, nhất là khi timeout và lỗi dữ liệu có triệu chứng giống nhau. [SKILL.md, dòng 90](../../skills/02-test-design/tot-exploratory-testing/SKILL.md#L90)
- **Vấn đề.** `ranked by confidence scores` — Hướng dẫn nói xếp hạng confidence nhưng chưa chỉ cách phân biệt hai giả thuyết cùng phù hợp với một log. Con số đứng đầu chưa đủ để kết luận nguyên nhân. [SKILL.md, dòng 61](../../skills/02-test-design/tot-exploratory-testing/SKILL.md#L61)
- **Đối chiếu với systematic-debugging.** ToT sinh nhánh và giả thuyết. Debugging điều tra một giả thuyết bằng phép thử tại ranh giới thành phần. Chuyển dữ liệu giữa hai bước sẽ có ích hơn lặp lại RCA. [systematic-debugging, dòng 64](../../skills/06-healing-and-resilience/systematic-debugging/SKILL.md#L64)
- **Sửa và nghiệm thu.** Thêm bảng mỗi giả thuyết gồm quan sát ủng hộ, quan sát phản bác và phép thử phân biệt. Cho phép kết quả chưa phân định được khi hết timebox.

### API và hợp đồng · Đối chiếu nguồn

<a id="chi-tiet-api-network-mocking-interception"></a>

#### api-network-mocking-interception · 9/10

- **Phần tốt.** `context.setOffline(true)` — Mẫu chuyển đổi trạng thái mạng trong cùng browser context nên có thể kiểm cả lúc mất mạng lẫn lúc phục hồi mà vẫn giữ phiên người dùng. [SKILL.md, dòng 157](../../skills/03-api-and-contracts/api-network-mocking-interception/SKILL.md#L157)
- **Vấn đề.** `toBeGreaterThan(20)` — Oracle “trang không trắng” chỉ đếm ký tự. Trang lỗi dài hơn 20 ký tự vẫn thỏa, và một h1 hiển thị sau reconnect chưa chứng minh dữ liệu đã đồng bộ. [SKILL.md, dòng 162](../../skills/03-api-and-contracts/api-network-mocking-interception/SKILL.md#L162)
- **Đối chiếu với e2e-testing-patterns.** E2E sở hữu hành trình mua hàng. Skill mocking nên mô tả lỗi mạng được đưa vào và quan sát nào cho thấy ứng dụng phục hồi. [e2e-testing-patterns, dòng 127](../../skills/01-web-automation/e2e-testing-patterns/SKILL.md#L127)
- **Sửa và nghiệm thu.** Dùng một bản nháp có mã riêng. Khi offline xác minh trạng thái chờ, khi online xác minh dữ liệu đúng và chỉ có một bản ghi sau retry. Giữ kiểm tra trang trắng như tín hiệu phụ.

<a id="chi-tiet-api-spec-to-e2e-matrix"></a>

#### api-spec-to-e2e-matrix · 9/10

- **Phần tốt.** `without re-executing business side effects` — Quy tắc idempotency kiểm cả kết quả nghiệp vụ sau yêu cầu lặp. Nó bắt được lỗi tạo hai bản ghi dù hai response cùng thành công. [SKILL.md, dòng 96](../../skills/03-api-and-contracts/api-spec-to-e2e-matrix/SKILL.md#L96)
- **Vấn đề.** `Every negative test case must assert two distinct layers` — Bắt buộc toast ở mọi ca âm tính làm API thuần hoặc job máy-máy không thể đạt DoD. OpenAPI cũng thường không mô tả nội dung toast. [SKILL.md, dòng 71](../../skills/03-api-and-contracts/api-spec-to-e2e-matrix/SKILL.md#L71)
- **Đối chiếu với consumer-driven-contract-testing.** Cả hai đọc hợp đồng API. Matrix sinh ca biên theo endpoint, Pact kiểm tương thích giữa consumer và provider qua phiên bản. [consumer-driven-contract-testing, dòng 73](../../skills/03-api-and-contracts/consumer-driven-contract-testing/SKILL.md#L73)
- **Sửa và nghiệm thu.** Thêm cột nguồn kỳ vọng và lớp quan sát áp dụng. Cho ví dụ API-only chỉ kiểm status, payload và trạng thái lưu, cùng ví dụ có UI dùng cùng endpoint và thêm toast.

<a id="chi-tiet-consumer-driven-contract-testing"></a>

#### consumer-driven-contract-testing · 9/10

- **Phần tốt.** `pact-broker can-i-deploy` — Đặt quyết định phát hành sau xác minh provider và gắn phiên bản consumer với môi trường đích. Đầu ra này giải quyết bài toán riêng của Pact. [SKILL.md, dòng 173](../../skills/03-api-and-contracts/consumer-driven-contract-testing/SKILL.md#L173)
- **Vấn đề.** `Signed Pact contract JSON` — Handoff yêu cầu Pact có chữ ký, còn chuỗi ví dụ chỉ mô tả tạo, publish, verify và kiểm khả năng triển khai. Không có bước xác minh chữ ký được hứa ở đầu ra. [SKILL.md, dòng 194](../../skills/03-api-and-contracts/consumer-driven-contract-testing/SKILL.md#L194)
- **Đối chiếu với api-spec-to-e2e-matrix.** Matrix kiểm hành vi endpoint trong ca cụ thể. Pact kiểm một consumer có còn tương thích sau thay đổi. Có cùng schema vẫn cần hai bằng chứng khác nhau. [api-spec-to-e2e-matrix, dòng 95](../../skills/03-api-and-contracts/api-spec-to-e2e-matrix/SKILL.md#L95)
- **Sửa và nghiệm thu.** Nếu cần chữ ký, chỉ rõ ai ký, dữ liệu nào được ký và cách từ chối chữ ký sai. Nếu mục tiêu là provider đã verify, đổi tên artifact và gắn version cùng broker result.

### Hiệu năng và tải · Đối chiếu nguồn

<a id="chi-tiet-backend-load-and-stress-patterns"></a>

#### backend-load-and-stress-patterns · 7/10

- **Phần tốt.** `fast 4xx/5xx rejections artificially lower latency` — Yêu cầu đọc lỗi cạnh percentile ngăn báo cải thiện hiệu năng khi hệ thống trả lỗi sớm. Việc kiểm cả máy phát tải cũng giúp diễn giải đúng nút thắt. [SKILL.md, dòng 132](../../skills/04-performance-and-load/backend-load-and-stress-patterns/SKILL.md#L132)
- **Vấn đề.** `dur_values.get("p(99)", 0.0)` — Lệnh mẫu giao việc chấm SLA cho analyzer. Ở nhánh đọc summary, thiếu p(99) được biểu diễn bằng 0, có thể khiến riêng phép kiểm ngưỡng p99 đạt dù thiếu phép đo. [k6_analyzer.py, dòng 189](../../tools/perf/k6_analyzer.py#L189)
- **Đối chiếu với web-vitals-and-performance-profiler.** Hai skill lặp checklist benchmark. Giữ checklist chung một chỗ, còn workload, đơn vị đo và yêu cầu về phân vị thuộc từng skill. [web-vitals-and-performance-profiler, dòng 166](../../skills/04-performance-and-load/web-vitals-and-performance-profiler/SKILL.md#L166)
- **Sửa và nghiệm thu.** Ghi cấu hình xuất p99 và phân biệt “thiếu metric” với 0 ms. Dùng hai summary giống nhau ngoài trường p99, chỉ bản đủ mẫu được đưa ra verdict p99.

<a id="chi-tiet-web-vitals-and-performance-profiler"></a>

#### web-vitals-and-performance-profiler · 6/10

- **Phần tốt.** `durationThreshold: 16` — Ví dụ có tương tác thật và ngưỡng thu sự kiện rõ, hữu ích cho đo độ trễ trong lab khi trình duyệt hỗ trợ API. [SKILL.md, dòng 103](../../skills/04-performance-and-load/web-vitals-and-performance-profiler/SKILL.md#L103)
- **Vấn đề.** `expect(maxInp).toBeLessThan(200)` — Biến khởi tạo 0 và đọc lại với giá trị dự phòng 0. Không nhận entry cũng vượt qua phép thử. Một tương tác trong lab còn thiếu cơ sở để khái quát thành INP toàn trang. [SKILL.md, dòng 112](../../skills/04-performance-and-load/web-vitals-and-performance-profiler/SKILL.md#L112)
- **Đối chiếu với backend-load-and-stress-patterns.** Cả hai phải xác nhận có mẫu hợp lệ trước khi so ngưỡng. Bên frontend cần số tương tác quan sát được, bên backend cần số request và tỷ lệ lỗi. [backend-load-and-stress-patterns, dòng 132](../../skills/04-performance-and-load/backend-load-and-stress-patterns/SKILL.md#L132)
- **Sửa và nghiệm thu.** Ghi counter và mã tương tác, đợi entry có liên quan trong thời hạn. Trả “chưa đo được” nếu rỗng. Chỉ so 200 ms cho kết quả hợp lệ và ghi rõ đây là phép đo lab.

### Bảo mật và khả năng tiếp cận · Đối chiếu nguồn

<a id="chi-tiet-security-dast-sentinel"></a>

#### security-dast-sentinel · 8/10

- **Phần tốt.** `explicit written authorization` — Tài liệu yêu cầu xác nhận phạm vi bằng văn bản và kiểm allowlist. Phần phân loại thụ động đủ dùng cho người chỉ có hợp đồng API hoặc header lưu sẵn. [SKILL.md, dòng 40](../../skills/05-security-and-compliance/security-dast-sentinel/SKILL.md#L40)
- **Vấn đề.** `Security audit covers passive OpenAPI contract checks plus active` — DoD gộp cả hai chế độ vào một kết quả. Báo cáo thụ động đúng phạm vi có thể bị hiểu là chưa hoàn thành hoặc bị ghi nhầm thành đã đánh giá động. [SKILL.md, dòng 169](../../skills/05-security-and-compliance/security-dast-sentinel/SKILL.md#L169)
- **Đối chiếu với skillspector-security-guard.** DAST đọc bằng chứng của ứng dụng. SkillSpector đọc nội dung gói skill. Hai loại kết luận có đối tượng, phạm vi và bằng chứng khác nhau. [skillspector-security-guard, dòng 80](../../skills/05-security-and-compliance/skillspector-security-guard/SKILL.md#L80)
- **Sửa và nghiệm thu.** Thêm mẫu báo cáo riêng cho passive-only, gồm phạm vi, bằng chứng, phần chưa đánh giá và lý do. Khi thiếu quyền, nghiệm thu được phần phân tích tài liệu đã yêu cầu.

<a id="chi-tiet-skillspector-security-guard"></a>

#### skillspector-security-guard · 9/10

- **Phần tốt.** `Negative Imperatives` — Nhận biết câu phủ định trong nội dung đào tạo có ích cho giảm báo nhầm. Đây là hành vi cụ thể có thể kiểm bằng hai fixture đối lập. [SKILL.md, dòng 69](../../skills/05-security-and-compliance/skillspector-security-guard/SKILL.md#L69)
- **Vấn đề.** `All skills pass permission and policy boundary enforcement` — Kết quả quét file hoặc đối chiếu frontmatter chưa tự chứng minh host đã cưỡng chế quyền lúc chạy. DoD đang dùng một câu cho hai loại bằng chứng. [SKILL.md, dòng 93](../../skills/05-security-and-compliance/skillspector-security-guard/SKILL.md#L93)
- **Đối chiếu với security-dast-sentinel.** Cả hai xét ranh giới quyền. SkillSpector có thể kết luận về khai báo và phát hiện tĩnh, DAST cần bằng chứng phạm vi của ứng dụng. [security-dast-sentinel, dòng 168](../../skills/05-security-and-compliance/security-dast-sentinel/SKILL.md#L168)
- **Sửa và nghiệm thu.** Chia đầu ra thành phát hiện tĩnh, policy khai báo và trạng thái cưỡng chế đã quan sát. Khi chỉ chạy scanner, cột cuối ghi “chưa kiểm tra”.

<a id="chi-tiet-wcag-audit-patterns"></a>

#### wcag-audit-patterns · 8/10

- **Phần tốt.** `WCAG 2.5.8 Exceptions` — Tài liệu mô tả ngoại lệ về khoảng cách và phần tử nội dòng. Phần modal cũng có kiểm focus trở về nút mở sau Escape. [SKILL.md, dòng 101](../../skills/05-security-and-compliance/wcag-audit-patterns/SKILL.md#L101)
- **Vấn đề.** `toBeGreaterThanOrEqual(24)` — Trong cùng skill, mẫu áp chiều rộng và chiều cao tối thiểu cho mọi nút hiển thị. Một mục tiêu nhỏ nhưng đủ khoảng cách theo ngoại lệ vừa nêu vẫn bị đánh trượt. [SKILL.md, dòng 115](../../skills/05-security-and-compliance/wcag-audit-patterns/SKILL.md#L115)
- **Đối chiếu với visual-regression-sentinel.** Ảnh chụp chứng minh bố cục ở một kích thước. WCAG cần kiểm thứ tự focus, kích thước tương tác và ngoại lệ theo ngữ cảnh. [visual-regression-sentinel, dòng 69](../../skills/06-healing-and-resilience/visual-regression-sentinel/SKILL.md#L69)
- **Sửa và nghiệm thu.** Cho hai fixture mục tiêu nhỏ, một đủ khoảng cách và một sát mục tiêu khác. Đánh dấu ngoại lệ hoặc chuyển kiểm tay khi thiếu bằng chứng. Kiểm thêm Tab/Shift+Tab trong dialog.

### Điều tra lỗi và độ ổn định · Đối chiếu nguồn

<a id="chi-tiet-agentless-qa-repair"></a>

#### agentless-qa-repair · 8/10

- **Phần tốt.** `Syntax + Clean POM + Diff` — Ba lớp lọc loại các patch lỗi cú pháp, sai vị trí hoặc chạm quá rộng trước khi chạy lại. Danh sách ứng viên là đầu ra riêng hữu ích. [SKILL.md, dòng 52](../../skills/06-healing-and-resilience/agentless-qa-repair/SKILL.md#L52)
- **Vấn đề.** `fewest altered lines that passes verification` — Số dòng thay đổi chỉ hợp lý để phá hòa sau khi xác minh đúng hành vi. Một selector ngắn có thể trỏ đúng một phần tử nhưng là phần tử khác nghiệp vụ. [SKILL.md, dòng 101](../../skills/06-healing-and-resilience/agentless-qa-repair/SKILL.md#L101)
- **Đối chiếu với self-healing-locator.** Locator đã có bước kiểm ứng viên bằng AOM. Agentless sở hữu lựa chọn giữa locator, đồng bộ và hướng sửa khác. Phân tích nguyên nhân ban đầu thuộc autopsy. [self-healing-locator, dòng 43](../../skills/06-healing-and-resilience/self-healing-locator/SKILL.md#L43)
- **Sửa và nghiệm thu.** Thêm bảng cho từng candidate gồm định danh mục tiêu, assert gốc, test âm tính và diff. Loại patch đổi đối tượng hoặc làm yếu assertion trước khi so số dòng.

<a id="chi-tiet-antigravity-test-sentinel"></a>

#### antigravity-test-sentinel · 6/10

- **Phần tốt.** `backed by fresh terminal execution logs` — Quy tắc buộc agent xuất trình bằng chứng mới sau khi sửa test. Có thể giữ header để tích hợp với host. [SKILL.md, dòng 100](../../skills/06-healing-and-resilience/antigravity-test-sentinel/SKILL.md#L100)
- **Vấn đề.** `10/10 Gates PASS` — Header có thể được chép nguyên ngay khi chỉ chạy một phần gate. Tài liệu khác trong Hub còn có ví dụ 11/11, cho thấy cả tử số lẫn mẫu số cần lấy từ runner. [SKILL.md, dòng 93](../../skills/06-healing-and-resilience/antigravity-test-sentinel/SKILL.md#L93)
- **Đối chiếu với verification-before-completion.** Hai bên cùng kiểm output, exit code và trạng thái hoàn thành. Phần riêng đáng giữ tại đây là cách host hiển thị và chặn bàn giao. [verification-before-completion, dòng 56](../../skills/06-healing-and-resilience/verification-before-completion/SKILL.md#L56)
- **Sửa và nghiệm thu.** Sinh header từ danh sách gate thực chạy, kèm tier, số đạt, số lỗi và số không áp dụng. Thử đầu vào có một gate bị bỏ qua để tránh hiển thị 10/10.

<a id="chi-tiet-failure-autopsy-and-healing"></a>

#### failure-autopsy-and-healing · 9/10

- **Phần tốt.** `Extract stacktrace and exception messages` — Nối ảnh lỗi với stack trace theo từng runner tạo đường truy ngược rõ. Bảng Katalon/Playwright/Cypress giúp chọn đúng artifact để bắt đầu. [SKILL.md, dòng 58](../../skills/06-healing-and-resilience/failure-autopsy-and-healing/SKILL.md#L58)
- **Vấn đề.** `Inspect the latest error screenshot` — Ảnh mới nhất theo thời gian có thể thuộc một shard khác. Sơ đồ chuyển thẳng từ đọc XML sang sửa Page Class, dù bằng chứng có thể chỉ ra lỗi ứng dụng. [SKILL.md, dòng 57](../../skills/06-healing-and-resilience/failure-autopsy-and-healing/SKILL.md#L57)
- **Đối chiếu với agentless-qa-repair.** Autopsy quyết định loại lỗi và chủ sở hữu. Patcher chỉ nhận trường hợp đã định vị nguyên nhân ở code test. Hai skill đang cùng trình bày bước sửa. [agentless-qa-repair, dòng 61](../../skills/06-healing-and-resilience/agentless-qa-repair/SKILL.md#L61)
- **Sửa và nghiệm thu.** Ghép ảnh, XML và trace bằng run ID, test ID và attempt. Ví dụ hai test cùng lỗi, chỉ một là drift locator. Với lỗi sản phẩm, bàn giao defect và giữ test đỏ.

<a id="chi-tiet-flaky-test-sentinel-and-quarantine"></a>

#### flaky-test-sentinel-and-quarantine · 8/10

- **Phần tốt.** `10 consecutive iterations` — Tiêu chí đưa test trở lại suite được ghi rõ, kèm trạng thái GRADUATED. Sau cách ly vẫn có đường quay lại kiểm PR. [SKILL.md, dòng 139](../../skills/06-healing-and-resilience/flaky-test-sentinel-and-quarantine/SKILL.md#L139)
- **Vấn đề.** `MILD FLAKE` — Bảng N=5 để hở chuỗi PASS, PASS, PASS, FAIL, FAIL. Tỷ lệ đạt 60% với một lần đổi trạng thái không vào hàng mild, severe hay dead. Tài liệu giới hạn N ≥ 5, nhưng vẫn còn sáu chuỗi hợp lệ chưa có hàng tương ứng. [SKILL.md, dòng 63](../../skills/06-healing-and-resilience/flaky-test-sentinel-and-quarantine/SKILL.md#L63)
- **Đối chiếu với systematic-debugging.** Flaky skill phân loại chuỗi lần chạy. Systematic debugging truy tìm nguyên nhân sau khi nhận bằng chứng, không cần lặp lại bảng phân loại. [systematic-debugging, dòng 127](../../skills/06-healing-and-resilience/systematic-debugging/SKILL.md#L127)
- **Sửa và nghiệm thu.** Định nghĩa trạng thái “chưa đủ dữ liệu/cần điều tra” hoặc bổ sung quy tắc cho khoảng trống. Liệt kê đủ 32 chuỗi N=5, mỗi chuỗi thuộc đúng một hàng. N=1 trả chưa đủ dữ liệu.

<a id="chi-tiet-self-healing-locator"></a>

#### self-healing-locator · 8/10

- **Phần tốt.** `count === 1` — Kiểm tính duy nhất trước khi sửa Page Class giúp loại selector trỏ đến nhiều phần tử. [SKILL.md, dòng 43](../../skills/06-healing-and-resilience/self-healing-locator/SKILL.md#L43)
- **Vấn đề.** `80\%` — Ngưỡng confidence chưa nói cách chứng minh ứng viên đơn nhất vẫn giữ đúng vai trò nghiệp vụ cũ. Một nút duy nhất cùng nhãn ở dialog khác có thể đạt điều kiện đếm. [SKILL.md, dòng 51](../../skills/06-healing-and-resilience/self-healing-locator/SKILL.md#L51)
- **Đối chiếu với failure-autopsy-and-healing.** Skill cha đã có semantic AOM diffing. Giữ ở đây phương pháp so ứng viên, và để cha quyết định có phải locator drift hay không. [failure-autopsy-and-healing, dòng 102](../../skills/06-healing-and-resilience/failure-autopsy-and-healing/SKILL.md#L102)
- **Sửa và nghiệm thu.** Ghi role, accessible name, container và hậu điều kiện gốc của hành động. Nếu thiếu một tín hiệu quyết định hoặc có hai ứng viên ngang nhau, đưa ra ứng viên để xét thay vì tự vá.

<a id="chi-tiet-systematic-debugging"></a>

#### systematic-debugging · 8/10

- **Phần tốt.** `Gather evidence at component boundaries` — Truy đầu vào và đầu ra tại từng lớp cho phép xác định nơi dữ liệu bắt đầu sai. Đây là bước phương pháp mà /debug có thể tái sử dụng. [SKILL.md, dòng 64](../../skills/06-healing-and-resilience/systematic-debugging/SKILL.md#L64)
- **Vấn đề.** `Fewer than 3` — Vòng thử lại cho phép quay lại sau lần thứ hai, trong khi /debug đặt circuit breaker ở hai lần trên cùng mục tiêu. Đây là xung đột cụ thể khi cả hai lần cùng một locator. [SKILL.md, dòng 83](../../skills/06-healing-and-resilience/systematic-debugging/SKILL.md#L83)
- **Đối chiếu với debug.** Workflow quản lý bộ đếm và thời điểm dừng. Skill phương pháp chỉ cần quy trình đặt, bác bỏ và thay giả thuyết. [debug, dòng 63](../../.agent/skills/debug/SKILL.md#L63)
- **Sửa và nghiệm thu.** Dẫn tới giới hạn trong cấu hình theo target. Sau hai lần cùng đích phải lưu chứng cứ và dừng sửa. Phân biệt với điều tra giả thuyết ở thành phần khác.

<a id="chi-tiet-test-driven-development"></a>

#### test-driven-development · 9/10

- **Phần tốt.** `fails for the expected reason` — Một test đỏ chỉ có ý nghĩa khi lỗi phản ánh đúng hành vi còn thiếu. Loại được lỗi typo hay fixture hỏng là điểm nên giữ nguyên. [SKILL.md, dòng 67](../../skills/06-healing-and-resilience/test-driven-development/SKILL.md#L67)
- **Vấn đề.** `Code written before the test is deleted` — Mệnh lệnh xóa thiếu giới hạn quyền sở hữu. Khi worktree có code người dùng đang viết hoặc đang bổ sung test hồi quy cho code cũ, diễn giải theo nghĩa đen có thể làm mất thay đổi. [SKILL.md, dòng 48](../../skills/06-healing-and-resilience/test-driven-development/SKILL.md#L48)
- **Đối chiếu với solo.** TDD định nghĩa chất lượng của bước đỏ/xanh. Solo quản chứng cứ theo milestone. TDD không cần tự quy định cách xóa hay rollback trong workspace. [solo, dòng 104](../../.agent/skills/solo/SKILL.md#L104)
- **Sửa và nghiệm thu.** Giới hạn chỉ dẫn làm lại ở phần nháp chính agent vừa tạo và có thể khôi phục. Với mã có sẵn, chứng minh test bắt lỗi bằng baseline hoặc checkout cô lập và giữ nguyên diff của người dùng.

<a id="chi-tiet-verification-before-completion"></a>

#### verification-before-completion · 9/10

- **Phần tốt.** `full output, exit code, failure count` — Đọc output cùng mã thoát và số lỗi cho phép người đọc thấy một lượt chạy chỉ thu được 0 test. Ma trận claim → bằng chứng là phần nên dùng chung. [SKILL.md, dòng 56](../../skills/06-healing-and-resilience/verification-before-completion/SKILL.md#L56)
- **Vấn đề.** `fresh output with the 10/10 line quoted` — Một số tier có tập gate khác. Điều kiện phải trích đúng dòng cố định sẽ từ chối receipt hợp lệ khác tier hoặc khuyến khích chép nhãn chuẩn. [SKILL.md, dòng 102](../../skills/06-healing-and-resilience/verification-before-completion/SKILL.md#L102)
- **Đối chiếu với antigravity-test-sentinel.** Trùng tiêu chí bằng chứng mới và số gate. Chỉ một skill nên định nghĩa ý nghĩa của verdict, sentinel còn nhiệm vụ hiển thị trên host. [antigravity-test-sentinel, dòng 93](../../skills/06-healing-and-resilience/antigravity-test-sentinel/SKILL.md#L93)
- **Sửa và nghiệm thu.** Đổi ví dụ thành lệnh, tier, số kiểm tra được chọn, số thật sự chạy và kết quả. Nếu runner thu 0 test, không dùng exit 0 để khẳng định test đã đạt.

<a id="chi-tiet-visual-regression-sentinel"></a>

#### visual-regression-sentinel · 8/10

- **Phần tốt.** `maxDiffPixelRatio: 0.02` — Ví dụ dùng tỷ lệ pixel và che vùng biến động giúp tách thay đổi hiển thị có ý nghĩa khỏi đồng hồ, ID ngẫu nhiên. [SKILL.md, dòng 65](../../skills/06-healing-and-resilience/visual-regression-sentinel/SKILL.md#L65)
- **Vấn đề.** `0.1\%` — DoD ghi tối đa 0,1%, mẫu cho phép 2%. Với ảnh đổi 1% số pixel, hai nơi cho hai kết quả khác nhau. Tham số threshold theo từng pixel trong ví dụ kế tiếp cũng là đại lượng khác. [SKILL.md, dòng 121](../../skills/06-healing-and-resilience/visual-regression-sentinel/SKILL.md#L121)
- **Đối chiếu với wcag-audit-patterns.** Visual kiểm ảnh và vùng hiển thị. WCAG kiểm focus và khả năng thao tác. Hai phép kiểm bổ sung nhau kể cả khi snapshot không đổi. [wcag-audit-patterns, dòng 91](../../skills/05-security-and-compliance/wcag-audit-patterns/SKILL.md#L91)
- **Sửa và nghiệm thu.** Đặt một bảng đơn vị cho độ lệch từng pixel và tỷ lệ pixel khác nhau. Chọn ngưỡng có lý do theo baseline, kèm ảnh 1% sai khác để minh họa verdict.

### Dữ liệu và trạng thái · Đối chiếu nguồn

<a id="chi-tiet-db-state-verifier-and-seeder"></a>

#### db-state-verifier-and-seeder · 8/10

- **Phần tốt.** `assert row[2] is False` — Kiểm trạng thái xóa mềm cùng giá trị bản ghi giúp bắt lỗi mà toast hoặc việc chỉ tìm thấy ID không thể phát hiện. [SKILL.md, dòng 73](../../skills/07-data-and-state/db-state-verifier-and-seeder/SKILL.md#L73)
- **Vấn đề.** `conn.close()` — Trong Pattern A, close nằm sau các assert. Nếu bản ghi thiếu hoặc trạng thái sai, hàm thoát trước khi đóng kết nối. Mẫu Mongo cũng đặt đóng client sau assert. [SKILL.md, dòng 75](../../skills/07-data-and-state/db-state-verifier-and-seeder/SKILL.md#L75)
- **Đối chiếu với synthetic-test-data-generator.** Generator tạo ID và payload. Seeder sở hữu vòng đời DB, phạm vi transaction và việc đóng tài nguyên. Tách như vậy tránh hai nơi cùng xóa dữ liệu. [synthetic-test-data-generator, dòng 44](../../skills/07-data-and-state/synthetic-test-data-generator/SKILL.md#L44)
- **Sửa và nghiệm thu.** Đưa cursor/connection vào khối bảo đảm đóng khi lỗi. Thêm ca cố ý sai expected_status, xác minh report còn lỗi ban đầu và số kết nối mở trở về baseline.

<a id="chi-tiet-file-and-report-validator"></a>

#### file-and-report-validator · 8/10

- **Phần tốt.** `assert list(df.columns) == expected_headers` — Mẫu Excel kiểm thứ tự cột, số dòng tối thiểu và tính đầy đủ của khóa. Đây là ba quan sát khác nhau về nội dung nghiệp vụ. [SKILL.md, dòng 85](../../skills/07-data-and-state/file-and-report-validator/SKILL.md#L85)
- **Vấn đề.** `Verified {row_count} streamed CSV rows` — Mẫu CSV không so số dòng với kỳ vọng. Chạy nguyên hàm với tệp chỉ có header đã in PASS với 0 dòng. Cùng dữ liệu đó có thể hợp lệ cho bộ lọc rỗng hoặc là lỗi mất toàn bộ bản ghi. [SKILL.md, dòng 107](../../skills/07-data-and-state/file-and-report-validator/SKILL.md#L107)
- **Đối chiếu với db-state-verifier-and-seeder.** Một bên sở hữu dữ liệu nguồn, một bên kiểm nội dung tệp xuất. Có thể dùng chung tập ID mong đợi để đối soát, không cần nhúng lại bộ seeder vào parser. [db-state-verifier-and-seeder, dòng 71](../../skills/07-data-and-state/db-state-verifier-and-seeder/SKILL.md#L71)
- **Sửa và nghiệm thu.** Nhận expected_count hoặc tập khóa theo bộ lọc. Thêm hai ca cùng CSV rỗng, một ca kỳ vọng 0 phải đạt và một ca kỳ vọng 1 phải trượt.

<a id="chi-tiet-synthetic-test-data-generator"></a>

#### synthetic-test-data-generator · 7/10

- **Phần tốt.** `Close ring` — Ví dụ GIS đóng polygon bằng cách lặp lại tọa độ đầu. Đây là quy tắc hình dạng cụ thể giúp fixture hợp lệ trước khi test nghiệp vụ. [SKILL.md, dòng 110](../../skills/07-data-and-state/synthetic-test-data-generator/SKILL.md#L110)
- **Vấn đề.** `"A".repeat(255)` — Biểu thức JavaScript nằm trong block gắn nhãn JSON. Chạy json.loads trên nguyên block báo lỗi ở dòng 6, cột 8. Người sao chép làm fixture không thể load nó. [SKILL.md, dòng 89](../../skills/07-data-and-state/synthetic-test-data-generator/SKILL.md#L89)
- **Đối chiếu với db-state-verifier-and-seeder.** Generator sở hữu tính hợp lệ và khả năng tái tạo payload. Seeder nhận payload đã hợp lệ để đưa vào DB và dọn sau test. [db-state-verifier-and-seeder, dòng 169](../../skills/07-data-and-state/db-state-verifier-and-seeder/SKILL.md#L169)
- **Sửa và nghiệm thu.** Chuyển recipe thành JavaScript sinh JSON hoặc cung cấp fixture JSON thực. Nghiệm thu bằng parser chuẩn, sau đó assert độ dài các chuỗi là 0, 1, 255 và 1024.

### Chất lượng mã · Đối chiếu nguồn

<a id="chi-tiet-code-refactoring-refactor-clean"></a>

#### code-refactoring-refactor-clean · 7/10

- **Phần tốt.** `maintain backward compatibility` — Đặt tương thích ngược và kiểm hồi quy trong quy trình là đúng mục tiêu refactor. Nó cung cấp điều kiện dừng khi một thay đổi gọn hơn làm hỏng caller. [SKILL.md, dòng 61](../../skills/08-code-quality/code-refactoring-refactor-clean/SKILL.md#L61)
- **Vấn đề.** `Proposed changes and expected impact` — Mục định dạng có thể hoàn thành bằng danh sách đề xuất, trong khi handoff kỳ vọng source đã refactor và log xác minh. Người dùng khó biết mình vừa nhận audit hay bản sửa. [SKILL.md, dòng 89](../../skills/08-code-quality/code-refactoring-refactor-clean/SKILL.md#L89)
- **Đối chiếu với repo-quality-audit.** Hai skill cùng lập danh sách code smell và ưu tiên nợ. Audit tạo danh sách, refactor nhận một vấn đề đã chọn và chịu trách nhiệm cho diff. [repo-quality-audit, dòng 74](../../skills/08-code-quality/repo-quality-audit/SKILL.md#L74)
- **Sửa và nghiệm thu.** Khai báo hai nhánh “đánh giá” và “thực hiện”. Nhánh thực hiện cần caller tiêu biểu, hành vi trước/sau và một ca lỗi cũ vẫn được xử lý giống nhau.

<a id="chi-tiet-graphify-impact-analyzer"></a>

#### graphify-impact-analyzer · 9/10

- **Phần tốt.** `Name the One Safety Fact` — Buộc gọi tên bất biến cần bảo vệ giúp chọn đúng mức bằng chứng cho thay đổi. Danh sách caller nhờ vậy có mục đích rõ hơn một biểu đồ phụ thuộc. [SKILL.md, dòng 113](../../skills/08-code-quality/graphify-impact-analyzer/SKILL.md#L113)
- **Vấn đề.** `accurately identifies callers` — DoD dùng chính kết luận cần chứng minh làm tiêu chí. Exit 0 của công cụ chỉ chứng minh lệnh chạy, chưa đo trường hợp thiếu cạnh đồ thị như plugin được nạp theo tên. [SKILL.md, dòng 131](../../skills/08-code-quality/graphify-impact-analyzer/SKILL.md#L131)
- **Đối chiếu với repo-quality-audit.** Graphify tính phạm vi ảnh hưởng cho một thay đổi. Audit xem thiếu test trên toàn repo. Một danh sách impacted tests rỗng không đủ để kết luận coverage đầy đủ. [repo-quality-audit, dòng 63](../../skills/08-code-quality/repo-quality-audit/SKILL.md#L63)
- **Sửa và nghiệm thu.** Cung cấp fixture có một import trực tiếp và một đăng ký động. Đối chiếu kết quả với caller đã biết và ghi cách mở rộng suite khi còn cạnh không phân giải được.

<a id="chi-tiet-lean-code-ladder"></a>

#### lean-code-ladder · 9/10

- **Phần tốt.** `List every place the change must reach` — Bắt đầu bằng caller, test, fixture và export trước khi tối giản giúp tránh patch ngắn nhưng chỉ sửa một đường vào. [SKILL.md, dòng 68](../../skills/08-code-quality/lean-code-ladder/SKILL.md#L68)
- **Vấn đề.** `The Four Surgical Principles` — Bốn nguyên tắc được chép từ surgical-coding-principles, trong khi skill đó cũng tự hướng về ladder. Cùng một quy tắc có hai vị trí sửa. [SKILL.md, dòng 135](../../skills/08-code-quality/lean-code-ladder/SKILL.md#L135)
- **Đối chiếu với surgical-coding-principles.** Ladder có quyết định dùng lại theo bảy bậc. Surgical có checklist đối chiếu từng dòng diff. Phần bị trùng là bốn nguyên tắc, không phải toàn bộ ví dụ. [surgical-coding-principles, dòng 80](../../skills/08-code-quality/surgical-coding-principles/SKILL.md#L80)
- **Sửa và nghiệm thu.** Giữ một bản chuẩn của bốn nguyên tắc và một liên kết từ ID cũ. Kiểm một thay đổi phải sửa cả hai caller để cho thấy “tối thiểu” áp cho toàn bộ hành vi.

<a id="chi-tiet-lean-impact-scoreboard"></a>

#### lean-impact-scoreboard · 5/10

- **Phần tốt.** `Never hallucinate synthetic per-repo savings figures` — Nêu được giới hạn của số liệu benchmark khi áp cho repo khác. Phần phân biệt số công bố và số đo nội bộ đáng giữ. [SKILL.md, dòng 68](../../skills/08-code-quality/lean-impact-scoreboard/SKILL.md#L68)
- **Vấn đề.** `Output Tokens Consumed` — Hàng 45% đặt cạnh mô tả 39 tác vụ. Skill và bảng mẫu không cung cấp tập quan sát theo từng task để người đọc tính lại số này. Nguồn và điều kiện so sánh cần đặt cạnh bảng. [SKILL.md, dòng 51](../../skills/08-code-quality/lean-impact-scoreboard/SKILL.md#L51)
- **Đối chiếu với lean-code-ladder.** Ladder hướng dẫn ra quyết định viết code. Scoreboard trình bày tác động đã đo. Dùng bảng số như chỉ tiêu bắt buộc cho mỗi patch sẽ làm lệch mục tiêu của ladder. [lean-code-ladder, dòng 96](../../skills/08-code-quality/lean-code-ladder/SKILL.md#L96)
- **Sửa và nghiệm thu.** Chuyển bảng sang tài liệu tham chiếu có nguồn, cỡ mẫu, baseline, phép tổng hợp và giới hạn. Nếu không có dữ liệu gốc, ghi “số liệu công bố” và để trống cột đo tại repo.

<a id="chi-tiet-repo-quality-audit"></a>

#### repo-quality-audit · 9/10

- **Phần tốt.** `Ranked Findings (Max 20` — Giới hạn danh sách và xếp mức độ giúp người phụ trách có thể xử lý phát hiện nghiêm trọng trước. [SKILL.md, dòng 74](../../skills/08-code-quality/repo-quality-audit/SKILL.md#L74)
- **Vấn đề.** `Audit covers architecture, Clean POM separation` — DoD nói bao phủ nhiều mặt nhưng chưa yêu cầu liệt kê file hoặc lớp hệ thống chưa lấy mẫu. Giới hạn 20 mục có thể khiến reader tưởng toàn bộ phần còn lại đã sạch. [SKILL.md, dòng 113](../../skills/08-code-quality/repo-quality-audit/SKILL.md#L113)
- **Đối chiếu với senior-code-review.** Cả hai cần tình huống lỗi cụ thể. Audit đánh giá hệ thống và khai báo mẫu khảo sát, review chỉ chịu trách nhiệm cho diff và caller liên quan. [senior-code-review, dòng 109](../../skills/08-code-quality/senior-code-review/SKILL.md#L109)
- **Sửa và nghiệm thu.** Thêm cột phạm vi đã xem, chưa xem, căn cứ ưu tiên và số phát hiện bị cắt sau top 20. Chỉ kết luận về phạm vi có bằng chứng.

<a id="chi-tiet-senior-code-review"></a>

#### senior-code-review · 9/10

- **Phần tốt.** `concrete, reproducible failure scenario` — Mẫu gắn phát hiện với file, dòng, dữ liệu và hậu quả thay vì chỉ gọi code là “xấu”. Định dạng này đủ cụ thể để tác giả phản hồi. [SKILL.md, dòng 109](../../skills/08-code-quality/senior-code-review/SKILL.md#L109)
- **Vấn đề.** `Every bug fix must include a regression test` — Mệnh lệnh tuyệt đối có thể dẫn đến thêm một test giống hệt test sẵn có, dù test đó đã tái hiện lỗi. Tiêu chí đúng cần một bằng chứng hồi quy phân biệt bản lỗi và bản sửa. [SKILL.md, dòng 76](../../skills/08-code-quality/senior-code-review/SKILL.md#L76)
- **Đối chiếu với review.** Skill chuyên môn xét hành vi diff và test. Workflow /review xác nhận provenance và phạm vi. Một test cũ đổi đỏ → xanh vẫn có thể cấp bằng chứng cho cả hai. [review, dòng 57](../../.agent/skills/review/SKILL.md#L57)
- **Sửa và nghiệm thu.** Cho phép dẫn test hiện hữu nếu thất bại trên baseline, đạt trên patch và đúng nguyên nhân. Ví dụ review nên ghi test ID, input và kết quả của cả hai lượt.

<a id="chi-tiet-surgical-coding-principles"></a>

#### surgical-coding-principles · 6/10

- **Phần tốt.** `every changed line must trace directly` — Liên kết từng dòng sửa với yêu cầu là tiêu chí kiểm tra được bằng diff. Ví dụ scope creep giúp người học thấy cả phần nên loại bỏ. [SKILL.md, dòng 80](../../skills/08-code-quality/surgical-coding-principles/SKILL.md#L80)
- **Vấn đề.** `standards/coding-standards/lean-code-ladder/SKILL.md` — Thông báo canonical trỏ sai đường dẫn trong checkout, đúng tại điểm người đọc cần chuyển sang skill chính. Nội dung bốn nguyên tắc vẫn xuất hiện ở cả hai. [SKILL.md, dòng 13](../../skills/08-code-quality/surgical-coding-principles/SKILL.md#L13)
- **Đối chiếu với lean-code-ladder.** Đây là trường hợp gộp có bằng chứng từ cả hai tài liệu. Checklist trước diff và ghi công upstream vẫn cần giữ. [lean-code-ladder, dòng 135](../../skills/08-code-quality/lean-code-ladder/SKILL.md#L135)
- **Sửa và nghiệm thu.** Sửa liên kết sang thư mục cùng domain. Chuyển checklist và ví dụ sang một nơi, giữ ID này như mục chuyển tiếp. Test phải mở được nguồn chính từ cả hai ID.

<a id="chi-tiet-technical-debt-harvester"></a>

#### technical-debt-harvester · 9/10

- **Phần tốt.** `no-trigger` — Gắn cờ shortcut thiếu điều kiện nâng cấp khiến khoản nợ có thể được theo dõi. Đây là đầu ra cụ thể hơn việc gom mọi TODO. [SKILL.md, dòng 55](../../skills/08-code-quality/technical-debt-harvester/SKILL.md#L55)
- **Vấn đề.** `prioritizes items by operational risk` — DoD hứa xếp theo rủi ro vận hành. Ledger mặc định ghi vị trí, giới hạn, trigger, owner, SLA và trạng thái, nhưng số lượng trigger thiếu chưa cho biết mục nào rủi ro hơn. [SKILL.md, dòng 108](../../skills/08-code-quality/technical-debt-harvester/SKILL.md#L108)
- **Đối chiếu với lean-code-ladder.** Ladder dạy lúc nào viết chú thích shortcut. Harvester trích xuất và tạo ledger. Hai bên cần cùng cú pháp, chỉ harvester cần mô tả thứ tự báo cáo. [lean-code-ladder, dòng 81](../../skills/08-code-quality/lean-code-ladder/SKILL.md#L81)
- **Sửa và nghiệm thu.** Mô tả đúng đầu ra hiện tại, hoặc bổ sung quy tắc xếp hạng và nguồn rủi ro. Cho hai shortcut cùng có trigger nhưng mức ảnh hưởng khác nhau để kiểm thứ tự.

### CI/CD · Đối chiếu nguồn

<a id="chi-tiet-github-actions-templates"></a>

#### github-actions-templates · 9/10

- **Phần tốt.** `strategy.job-index` — Mỗi shard có tên artifact riêng và bước upload dùng always(). Điều đó giúp truy đúng báo cáo của một shard lỗi. [SKILL.md, dòng 87](../../skills/09-ci-and-devops/github-actions-templates/SKILL.md#L87)
- **Vấn đề.** `Pipeline successfully executes test matrix and uploads artifacts` — Mẫu chỉ tải thư mục playwright-report. Nếu cấu hình reporter của repo không sinh thư mục này, tiêu chí có báo cáo của từng shard chưa được đảm bảo. [SKILL.md, dòng 106](../../skills/09-ci-and-devops/github-actions-templates/SKILL.md#L106)
- **Đối chiếu với gitlab-ci-templates.** Hai mẫu cùng cần hợp đồng “mỗi shard có bằng chứng”. GitHub dùng artifact theo job, GitLab còn nhận JUnit có cấu trúc. Cú pháp riêng đáng giữ. [gitlab-ci-templates, dòng 83](../../skills/09-ci-and-devops/gitlab-ci-templates/SKILL.md#L83)
- **Sửa và nghiệm thu.** Chỉ rõ reporter và đường dẫn đầu ra, báo lỗi khi thiếu artifact bắt buộc. Ví dụ một assertion trượt phải giữ được báo cáo của shard đó và trạng thái thất bại gốc.

<a id="chi-tiet-gitlab-ci-templates"></a>

#### gitlab-ci-templates · 8/10

- **Phần tốt.** `junit: test-results/results.xml` — Khai báo file JUnit giúp GitLab đọc kết quả từng test thay vì chỉ nhìn exit code của job. [SKILL.md, dòng 83](../../skills/09-ci-and-devops/gitlab-ci-templates/SKILL.md#L83)
- **Vấn đề.** `npx playwright test --shard=` — Dòng chạy không cấu hình JUnit reporter hoặc đường dẫn XML. Mẫu chỉ tự đủ nếu repo đã có config tương ứng. Image Katalon dùng latest cũng làm lần chạy sau khó đối chiếu. [SKILL.md, dòng 75](../../skills/09-ci-and-devops/gitlab-ci-templates/SKILL.md#L75)
- **Đối chiếu với github-actions-templates.** Chia shard là mục tiêu chung. Biến CI_NODE_INDEX và trường artifacts.reports.junit là giao diện riêng của GitLab. [github-actions-templates, dòng 87](../../skills/09-ci-and-devops/github-actions-templates/SKILL.md#L87)
- **Sửa và nghiệm thu.** Đặt reporter, đường dẫn và version image ngay trong ví dụ hoặc nêu rõ hợp đồng config. Chạy một test lỗi và kiểm XML xuất hiện trong báo cáo MR.

<a id="chi-tiet-jenkins-pipeline-templates"></a>

#### jenkins-pipeline-templates · 8/10

- **Phần tốt.** `buildDiscarder(logRotator` — Giới hạn số build và số artifact là chính sách lưu trữ cụ thể, hữu ích trên runner tự quản. [SKILL.md, dòng 53](../../skills/09-ci-and-devops/jenkins-pipeline-templates/SKILL.md#L53)
- **Vấn đề.** `allowEmptyResults: true` — Jenkins được phép tiếp tục khi không tìm thấy XML. Hai shard trong ví dụ chưa khai báo tên báo cáo riêng. Nếu mất XML, bước publish không xác nhận được kết quả từng shard. [SKILL.md, dòng 104](../../skills/09-ci-and-devops/jenkins-pipeline-templates/SKILL.md#L104)
- **Đối chiếu với gitlab-ci-templates.** Cả hai dùng JUnit nhưng lifecycle của Jenkins gồm post và cleanWs. Giữ trong Jenkins điều kiện thất bại khi mất bằng chứng trước lúc dọn workspace. [gitlab-ci-templates, dòng 83](../../skills/09-ci-and-devops/gitlab-ci-templates/SKILL.md#L83)
- **Sửa và nghiệm thu.** Tách file theo shard, kiểm số file kỳ vọng trước publish và chỉ cho phép trống với stage thật sự skipped. Mô phỏng mất một XML để kiểm hậu xử lý báo lỗi.

### Điều phối agent · Đối chiếu nguồn

<a id="chi-tiet-actor-qa-swarm"></a>

#### actor-qa-swarm · 9/10

- **Phần tốt.** `private mailbox` — Mailbox theo actor và lệnh fetch giúp tách giao việc khỏi người xử lý. Đây là cơ chế riêng mà một bảng phân công tĩnh không có. [SKILL.md, dòng 56](../../skills/10-agent-orchestration/actor-qa-swarm/SKILL.md#L56)
- **Vấn đề.** `300s timeout ceilings` — Timeout chỉ cho biết worker chưa phản hồi. Hướng dẫn chưa xác định xử lý kết quả đến trễ sau khi công việc đã giao lại. Cùng một shard có thể được tổng hợp hai lần. [SKILL.md, dòng 105](../../skills/10-agent-orchestration/actor-qa-swarm/SKILL.md#L105)
- **Đối chiếu với teamwork.** Teamwork chọn milestone nào được song song và cấp worktree. Broker quản giao nhận, nên ví dụ retry và nhận kết quả trễ thuộc skill này. [teamwork, dòng 51](../../.agent/skills/teamwork/SKILL.md#L51)
- **Sửa và nghiệm thu.** Bổ sung một ví dụ với shard ID, attempt ID và kết quả được chấp nhận. Worker A trễ, B hoàn tất sau khi giao lại, sau đó kết quả của A đến. Chỉ ghi một kết quả cuối.

<a id="chi-tiet-agent-orchestration-multi-agent-optimize"></a>

#### agent-orchestration-multi-agent-optimize · 6/10

- **Phần tốt.** `pointers to logs on disk` — Yêu cầu worker trả tóm tắt cùng liên kết artifact giảm chi phí truyền context mà vẫn cho phép kiểm lại nguồn. [SKILL.md, dòng 57](../../skills/10-agent-orchestration/agent-orchestration-multi-agent-optimize/SKILL.md#L57)
- **Vấn đề.** `shards[idx % max_agents]` — Hàm phân theo số file, bỏ qua thời lượng dù docstring nói giảm wall-clock. Chạy nguyên hàm với một file và max_agents=0 sinh ZeroDivisionError. [SKILL.md, dòng 73](../../skills/10-agent-orchestration/agent-orchestration-multi-agent-optimize/SKILL.md#L73)
- **Đối chiếu với teamwork.** Teamwork đã có LPT theo trọng số. Skill optimize nên so sánh throughput và chi phí, dẫn đến bộ chia hiện hữu khi có dữ liệu thời gian. [teamwork, dòng 51](../../.agent/skills/teamwork/SKILL.md#L51)
- **Sửa và nghiệm thu.** Định nghĩa miền max_agents ≥1. So round-robin và LPT trên các file thời lượng 10, 1, 10, 1 với hai worker, công bố makespan và thời gian điều phối.

<a id="chi-tiet-event-stream-qa-orchestrator"></a>

#### event-stream-qa-orchestrator · 8/10

- **Phần tốt.** `` Appends a `ROLLBACK_EXECUTED` event `` — Ghi thêm sự kiện rollback giữ được lịch sử và dấu vết checkpoint. Đây là cơ chế tốt cho người cần giải thích quá trình khôi phục. [SKILL.md, dòng 59](../../skills/10-agent-orchestration/event-stream-qa-orchestrator/SKILL.md#L59)
- **Vấn đề.** `"restored_state": target_checkpoint.get("payload")` — Ở backend file, hàm lấy payload checkpoint rồi ghi sự kiện. Verdict PASS ở đây chứng minh đã ghi rollback logic, chưa xác nhận trình duyệt hay dữ liệu ứng dụng đã quay về trạng thái cũ. [qa_event_stream.py, dòng 287](../../tools/orchestration/qa_event_stream.py#L287)
- **Đối chiếu với qa-memory-os.** Event stream giữ thứ tự và hash để kiểm lịch sử. Memory lưu, tìm lại tri thức theo tầng. Chúng có vòng đời và mục đích khác nhau. [qa-memory-os, dòng 59](../../skills/10-agent-orchestration/qa-memory-os/SKILL.md#L59)
- **Sửa và nghiệm thu.** Ghi rõ backend nào có undo adapter. Xuất hai trạng thái “checkpoint đã ghi nhận” và “trạng thái ngoài đã xác minh”. Dùng một ca chỉ có log để minh họa khác biệt.

<a id="chi-tiet-persistent-planning-files"></a>

#### persistent-planning-files · 6/10

- **Phần tốt.** `One plan owner` — Một người ghi plan và worker ghi ledger riêng giúp tránh mất cập nhật khi khôi phục phiên dài. [SKILL.md, dòng 70](../../skills/10-agent-orchestration/persistent-planning-files/SKILL.md#L70)
- **Vấn đề.** `Durable planning files` — Handoff liệt kê task.md, progress.md, BRIEFING.md và handoff.md, trong khi bảng quy ước lấy task_plan.md, findings.md và progress.md. Phiên kế tiếp có thể mở nhầm bộ file. [SKILL.md, dòng 160](../../skills/10-agent-orchestration/persistent-planning-files/SKILL.md#L160)
- **Đối chiếu với super-plan.** Super-plan sở hữu plan DAG trong .synapse/plans. Skill này sở hữu ghi chú để tiếp tục công việc. Không cần tạo hai plan chính cho một tác vụ. [super-plan, dòng 97](../../.agent/skills/super-plan/SKILL.md#L97)
- **Sửa và nghiệm thu.** Chọn một bảng tên và owner chuẩn, dẫn lại từ handoff. Với tác vụ đã có DAG chỉ lưu đường dẫn tới DAG. Nghiệm thu bằng khởi động phiên mới và xác định đúng bước chưa xong.

<a id="chi-tiet-qa-memory-os"></a>

#### qa-memory-os · 7/10

- **Phần tốt.** `Never store raw plaintext JWTs` — Memory chỉ cần role, hạn và dấu tham chiếu. Điều này giữ giá trị chẩn đoán mà giảm nguy cơ lưu nhầm dữ liệu nhạy cảm. [SKILL.md, dòng 61](../../skills/10-agent-orchestration/qa-memory-os/SKILL.md#L61)
- **Vấn đề.** `init --db-path` — Lệnh init mẫu đặt cờ DB sau subcommand. Chạy bằng DB tạm nhận exit 2, unrecognized arguments. Parser khai báo cờ ở cấp lệnh chính. Người theo ví dụ chưa tạo được DB chỉ định. [SKILL.md, dòng 80](../../skills/10-agent-orchestration/qa-memory-os/SKILL.md#L80)
- **Đối chiếu với auth-session-and-cookie-manager.** Auth quản vòng đời token và file phiên. Memory chỉ nên lưu metadata đã lọc và đường dẫn logic, không hứa thay auth thu hồi token. [auth-session-and-cookie-manager, dòng 53](../../skills/01-web-automation/auth-session-and-cookie-manager/SKILL.md#L53)
- **Sửa và nghiệm thu.** Sửa cú pháp thành python3 tools/hub/test_memory_os.py --db-path <db> init. Dùng lại cùng cờ cho các lệnh ghi/đọc và chứng minh truy vấn ở DB khác không thấy bản ghi.

### Prompt và context · Đối chiếu nguồn

<a id="chi-tiet-meta-prompt-crafter"></a>

#### meta-prompt-crafter · 7/10

- **Phần tốt.** `One Good Example` — Yêu cầu một đầu ra mẫu giúp biến ý định thành thứ có thể đối chiếu. Phần sửa prompt còn đòi ghi đúng thay đổi đã thực hiện. [SKILL.md, dòng 138](../../skills/11-ai-and-prompting/meta-prompt-crafter/SKILL.md#L138)
- **Vấn đề.** `consistent output format adherence across test runs` — DoD chỉ nói nhất quán về định dạng. Prompt có thể luôn trả đúng JSON nhưng gán sai verdict nghiệp vụ. Skill thiếu cặp đầu vào giúp phân biệt hai loại chất lượng này. [SKILL.md, dòng 165](../../skills/11-ai-and-prompting/meta-prompt-crafter/SKILL.md#L165)
- **Đối chiếu với mipro-prompt-compiler.** Crafter xác định mục tiêu, ví dụ và tiêu chí. Compiler thử các biến thể. Nếu mục tiêu chỉ là parse được JSON, tối ưu compiler khó sửa sai nội dung. [mipro-prompt-compiler, dòng 53](../../skills/11-ai-and-prompting/mipro-prompt-compiler/SKILL.md#L53)
- **Sửa và nghiệm thu.** Bàn giao schema kèm hai fixture có định dạng giống nhau nhưng kết luận đúng khác nhau. Báo riêng tỷ lệ đúng định dạng và tỷ lệ đúng kết luận.

<a id="chi-tiet-mipro-prompt-compiler"></a>

#### mipro-prompt-compiler · 5/10

- **Phần tốt.** `test-set provenance` — Yêu cầu provenance của tập đánh giá là điều kiện cần để so prompt trước và sau thay đổi. Artifact frozen hữu ích nếu có thể tái tạo cùng điều kiện. [SKILL.md, dòng 105](../../skills/11-ai-and-prompting/mipro-prompt-compiler/SKILL.md#L105)
- **Vấn đề.** `score, tokens = self.evaluate_candidate(inst, selected_shots)` — Luồng compile chấm instruction và số demo từ pool tĩnh. Kết quả điền vào optimized_mutation_score dù trial không dùng target test hay tập mutant. Kết quả 0,96 đã quan sát ở phần ưu tiên của báo cáo. [mipro_assertion_tuner.py, dòng 162](../../tools/lint/mipro_assertion_tuner.py#L162)
- **Đối chiếu với meta-prompt-crafter.** Crafter cung cấp ví dụ tiêu biểu. Compiler chỉ tạo thêm giá trị đo lường khi đánh giá trên task hoặc mutant độc lập với ví dụ chọn prompt. [meta-prompt-crafter, dòng 138](../../skills/11-ai-and-prompting/meta-prompt-crafter/SKILL.md#L138)
- **Sửa và nghiệm thu.** Đổi tên score hiện tại thành điểm sàng lọc. Bảng đánh giá cần nêu tập test giữ lại, số mutant, số bị diệt và điểm chưa đo khi mẫu số 0. Chỉ so sánh cùng target và điều kiện.

<a id="chi-tiet-qa-aci-interface"></a>

#### qa-aci-interface · 7/10

- **Phần tốt.** `default 40 lines` — Cửa sổ đọc có kích thước hữu hạn và có số dòng giúp người dùng kiểm đúng ngữ cảnh trước khi thay đoạn mã. [SKILL.md, dòng 51](../../skills/11-ai-and-prompting/qa-aci-interface/SKILL.md#L51)
- **Vấn đề.** `Zero syntax errors permitted` — DoD mô tả đảm bảo cú pháp cho mọi file. Tool dùng ast.parse cho Python nhưng chỉ cân bằng ngoặc cho JS/TS/Groovy. Một câu JS sai mà cân ngoặc vẫn có thể nhận verdict hợp lệ. [SKILL.md, dòng 96](../../skills/11-ai-and-prompting/qa-aci-interface/SKILL.md#L96)
- **Đối chiếu với surgical-coding-principles.** Surgical quy định phạm vi diff. ACI thực hiện thay đoạn và báo mức kiểm tra thực sự. Một thay đổi đúng phạm vi vẫn có thể sai cú pháp. [surgical-coding-principles, dòng 80](../../skills/08-code-quality/surgical-coding-principles/SKILL.md#L80)
- **Sửa và nghiệm thu.** Trả rõ mức parser hay bracket-only theo phần mở rộng. Với JS dùng fixture “const = 1” để chứng minh cần parser của dự án trước khi khẳng định cú pháp hợp lệ.

<a id="chi-tiet-token-and-context-optimizer"></a>

#### token-and-context-optimizer · 9/10

- **Phần tốt.** `Targeted line-range reads` — Đọc đúng vùng code và giữ đường dẫn tới artifact hữu hiệu hơn nạp toàn bộ log vào mỗi lượt. Đây là mục tiêu riêng có thể đo bằng số byte và khả năng truy lại lỗi. [SKILL.md, dòng 116](../../skills/11-ai-and-prompting/token-and-context-optimizer/SKILL.md#L116)
- **Vấn đề.** `< 100 tokens` — Giới hạn tuyệt đối trước khi sửa có thể cắt mất caller, nhánh exception hoặc phần còn lại của một hợp đồng. Số token nhỏ tự nó không chứng minh ngữ cảnh đủ. [SKILL.md, dòng 105](../../skills/11-ai-and-prompting/token-and-context-optimizer/SKILL.md#L105)
- **Đối chiếu với qa-aci-interface.** ACI cung cấp cửa sổ vật lý. Optimizer nên quyết định khi nào mở tiếp cửa sổ hoặc tra caller, thay vì lặp lại một giới hạn kích thước khác. [qa-aci-interface, dòng 51](../../skills/11-ai-and-prompting/qa-aci-interface/SKILL.md#L51)
- **Sửa và nghiệm thu.** Thêm điều kiện mở rộng nếu thiếu định nghĩa, caller hoặc dòng đầu của exception. Đánh giá trên log có lỗi ở giữa, đo cả kích thước sau rút và khả năng khôi phục file/dòng lỗi.

### Workflow của Hub · Đối chiếu nguồn

<a id="chi-tiet-debug"></a>

#### debug · 9/10

- **Phần tốt.** `2 consecutive fix attempts` — Giới hạn theo cùng target và yêu cầu Red trước Green ngăn vá mò. Truy cache theo fingerprint giúp định hướng mà vẫn cần chứng cứ hiện tại. [SKILL.md, dòng 63](../../.agent/skills/debug/SKILL.md#L63)
- **Vấn đề.** `pinpoint_failure.py --help` — Hai trong ba dòng minh họa bước chẩn đoán chỉ hiển thị help. Người theo block không thu được dòng lỗi hay dữ liệu phân biệt flaky với lỗi tất định. [SKILL.md, dòng 53](../../.agent/skills/debug/SKILL.md#L53)
- **Đối chiếu với systematic-debugging.** Debug là đường vào có tool và receipt. Systematic debugging mô tả thiết kế phép thử để loại giả thuyết. Ví dụ fingerprint và artifact nên nằm ở workflow. [systematic-debugging, dòng 64](../../skills/06-healing-and-resilience/systematic-debugging/SKILL.md#L64)
- **Sửa và nghiệm thu.** Thay block help bằng fixture JUnit có một lỗi và kết quả triage kỳ vọng. Cho cache hit thuộc phiên bản cũ, yêu cầu chứng minh lại trước khi chọn bản sửa.

<a id="chi-tiet-manual"></a>

#### manual · 9/10

- **Phần tốt.** `zero orphan TCs` — Kiểm cả yêu cầu chưa có test lẫn test không truy ra yêu cầu giúp RTM có ý nghĩa hai chiều. Khóa hash của đặc tả làm mốc cho quá trình này. [SKILL.md, dòng 70](../../.agent/skills/manual/SKILL.md#L70)
- **Vấn đề.** `atomic 13-column` — Workflow chỉ gọi tên 13 cột. Quy tắc Hub và skill thiết kế cũng nhận 12 cột với tag REQ. Chưa rõ tác vụ tiếp nhận suite cũ phải bảo toàn hay chuyển đổi khi nào. [SKILL.md, dòng 58](../../.agent/skills/manual/SKILL.md#L58)
- **Đối chiếu với rbt-manual-testing.** RBT sở hữu schema và cách viết case. Workflow xác định điều kiện khóa spec, kiểm trace và ký kết quả, nên chỉ cần giải thích chính sách nhập/xuất. [rbt-manual-testing, dòng 90](../../skills/02-test-design/rbt-manual-testing/SKILL.md#L90)
- **Sửa và nghiệm thu.** Ghi rõ 13 cột là đầu ra workflow nếu cần REQ riêng. Với suite cũ 12 cột, thử chuyển một hàng có tag và một hàng mất tag, báo lỗi theo TC ID thay vì bác toàn file.

<a id="chi-tiet-review"></a>

#### review · 10/10

- **Phần tốt.** `test_tree_hash` — Xác minh chữ ký và hash giúp phát hiện việc nới test sau khi đã chứng nhận Red. Đây là giá trị riêng mà một lượt đọc diff bằng mắt khó thay thế. [SKILL.md, dòng 30](../../.agent/skills/review/SKILL.md#L30)
- **Vấn đề.** `` or Exit `1` under `--strict` `` — Bảng verdict cho phép APPROVED_WITH_NOTES có exit 1, và CHANGES_REQUESTED cũng có exit 1. Caller chỉ đọc exit code sẽ không phân biệt được ghi chú với yêu cầu sửa. [SKILL.md, dòng 78](../../.agent/skills/review/SKILL.md#L78)
- **Đối chiếu với ship.** Review sở hữu quan hệ giữa findings, verdict và exit. Ship là caller quyết định có đóng việc. Chỉ kiểm “không có Must fix” chưa đủ khi dùng strict. [ship, dòng 48](../../.agent/skills/ship/SKILL.md#L48)
- **Sửa và nghiệm thu.** Thêm bảng ví dụ máy đọc cho cùng một Should fix ở chế độ thường và strict. Handoff ghi cả mode, verdict và blockers, chỉ đóng việc theo policy đã chọn.

<a id="chi-tiet-ship"></a>

#### ship · 8/10

- **Phần tốt.** `once harvested` — Điều kiện lưu quyết định trước khi xóa bản nháp giúp bảo toàn lịch sử. Yêu cầu worktree chỉ được dọn sau khi thay đổi đã land là điểm cần giữ. [SKILL.md, dòng 62](../../.agent/skills/ship/SKILL.md#L62)
- **Vấn đề.** `` or zero `Must fix` findings `` — Điều kiện đầu vào có thể nhận một kết quả vẫn CHANGES_REQUESTED trong strict do Should fix. Một receipt cũ có 0 Must fix cũng chưa chứng minh đang nói về diff hiện tại. [SKILL.md, dòng 48](../../.agent/skills/ship/SKILL.md#L48)
- **Đối chiếu với review.** Đây là chỗ hợp đồng producer–consumer chưa nhất quán. Review đưa verdict theo mức strict. Ship chịu trách nhiệm quyết định lưu và dọn artifact. [review, dòng 79](../../.agent/skills/review/SKILL.md#L79)
- **Sửa và nghiệm thu.** Trước cleanup, xác minh receipt thuộc plan/diff hiện tại rồi xét verdict và mode. Giữ nguyên plan/worktree khi strict yêu cầu sửa, kể cả nếu Must fix bằng 0.

<a id="chi-tiet-solo"></a>

#### solo · 10/10

- **Phần tốt.** `it does not synthesize code` — Hướng dẫn phân vai rõ giữa runner xác minh và agent viết code. Cấu trúc receipt theo milestone giúp kiểm được bước nào đã thực hiện. [SKILL.md, dòng 104](../../.agent/skills/solo/SKILL.md#L104)
- **Vấn đề.** `also run:` — Sau phần nói runner tự gọi evaluate_review, hướng dẫn agent còn yêu cầu gọi review trực tiếp. Handoff chưa nêu khi nào kết quả thứ nhất dùng lại được, nên có thể sinh hai receipt trên cùng diff. [SKILL.md, dòng 124](../../.agent/skills/solo/SKILL.md#L124)
- **Đối chiếu với review.** Solo sản xuất Red/Green/Mutation, review xác minh độc lập. Hợp đồng cần định danh cùng plan, milestone và diff cho lần kiểm cuối. [review, dòng 29](../../.agent/skills/review/SKILL.md#L29)
- **Sửa và nghiệm thu.** Thêm bảng resume cho ba trường hợp chưa review, review đã ký đúng diff và diff đổi sau review. Dùng lại receipt chỉ khi scope/hash phù hợp, còn lại xác minh lại.

<a id="chi-tiet-super-plan"></a>

#### super-plan · 9/10

- **Phần tốt.** `applicable_mutants` — Mẫu số chỉ tính mutant áp dụng được làm điểm kiểm kế hoạch có ý nghĩa hơn. Quy tắc minh bạch cả trường hợp số mutant áp dụng quá ít. [SKILL.md, dòng 85](../../.agent/skills/super-plan/SKILL.md#L85)
- **Vấn đề.** `GPT-6-Luna / GPT-6.2-Sol` — Mục chọn model gắn nhiều tên host/model cụ thể vào quy trình. Khi bảng model thay đổi, nội dung quy hoạch DAG vẫn đúng nhưng phần chỉ dẫn vận hành dễ lạc hậu. [SKILL.md, dòng 35](../../.agent/skills/super-plan/SKILL.md#L35)
- **Đối chiếu với solo.** Super-plan biên soạn DAG và bàn giao hợp đồng. Solo thực hiện và xác minh từng milestone. Hai tài liệu chỉ cần dùng chung schema bàn giao và ví dụ lệnh. [solo, dòng 104](../../.agent/skills/solo/SKILL.md#L104)
- **Sửa và nghiệm thu.** Đưa mapping host/model về nguồn cấu hình có phiên bản. Viết một ví dụ plan chỉ cần tài liệu và một ví dụ thay đổi runtime để thể hiện khi nào cần sinh DAG và chạy solo.

<a id="chi-tiet-teamwork"></a>

#### teamwork · 10/10

- **Phần tốt.** `parallel nodes have zero write-set overlap` — Kiểm tập file ghi trước khi cấp worktree và kiểm kết quả tổng hợp sau merge tạo hai mốc kiểm soát khác nhau, đều cần cho thực thi song song. [SKILL.md, dòng 48](../../.agent/skills/teamwork/SKILL.md#L48)
- **Vấn đề.** `` check-health` confirms zero deadlocks and every milestone passed `` — Một kết quả sức khỏe broker không cung cấp bằng chứng Red/Green/Mutation cho từng milestone. Bước 3 có yêu cầu kiểm receipt riêng nhưng câu DoD gộp hai nguồn dễ gây hiểu sai. [SKILL.md, dòng 65](../../.agent/skills/teamwork/SKILL.md#L65)
- **Đối chiếu với actor-qa-swarm.** Actor kiểm hạ tầng hộp thư. Teamwork chịu trách nhiệm có đủ receipt và tích hợp mọi shard. Trạng thái khỏe của một bên không suy ra hoàn thành ở bên kia. [actor-qa-swarm, dòng 98](../../skills/10-agent-orchestration/actor-qa-swarm/SKILL.md#L98)
- **Sửa và nghiệm thu.** Bảng nghiệm thu có hai dòng độc lập, sức khỏe broker và receipt theo milestone. Nếu broker khỏe nhưng worker thiếu Mutation, giữ milestone chờ và chưa chạy cleanup.

### Plugin mẫu · Đối chiếu nguồn

<a id="chi-tiet-custom-security-headers-audit"></a>

#### custom-security-headers-audit · 5/10

- **Phần tốt.** `Zero external runtime dependencies` — Fixture cục bộ và tool stdlib là thiết kế phù hợp cho plugin mẫu vì người học có thể chạy lại mà không cần dịch vụ mạng. [SKILL.md, dòng 29](../../examples/plugins/sample-custom-plugin/skills/custom-security-headers-audit/SKILL.md#L29)
- **Vấn đề.** `Emits structured JSON and Markdown audit reports with CVSS severity rankings` — Tool ghi JSON, xét sự hiện diện của năm header và có bộ dữ liệu mặc định khi đường dẫn sai. Chỉ chạy fixture mẫu chưa chứng minh cường độ CSP, preload, CVSS hay Markdown như mô tả. [SKILL.md, dòng 28](../../examples/plugins/sample-custom-plugin/skills/custom-security-headers-audit/SKILL.md#L28)
- **Đối chiếu với security-dast-sentinel.** Phần HTTP header trùng nghiệp vụ với DAST, nhưng mẫu plugin có mục đích minh họa đóng gói riêng. Giữ nó như ví dụ tối thiểu, tránh sao chép toàn bộ tiêu chí DAST. [security-dast-sentinel, dòng 103](../../skills/05-security-and-compliance/security-dast-sentinel/SKILL.md#L103)
- **Sửa và nghiệm thu.** Sửa CLI về đường dẫn fixture trong thư mục skill, ghi đúng định dạng đầu ra. Ca đường dẫn thiếu phải thất bại rõ ràng. Với header có tên nhưng giá trị rỗng, mô tả hoặc kiểm đúng mức bảo đảm.

## Tài liệu đi kèm cũng ảnh hưởng đến chất lượng skill

Trong 46 tệp Markdown phụ, có **26 ví dụ, 16 tài liệu tham chiếu và 4 playbook**. Không có hai tệp trùng byte. Các cơ hội rút gọn nằm ở vai trò và nội dung gần nhau, vì thế xóa theo tên tệp hoặc tiêu đề sẽ làm mất thông tin.

| Tài liệu | Nhận xét khi đọc | Thay đổi đề xuất |
|---|---|---|
| Hai mẫu checkout RBT | Cùng tiêu đề, cùng mở bằng ma trận rủi ro. Bản testcases có chỉ thị linter và các hàng tình huống riêng. Người dùng khó chọn bản để sao chép. | Ghi rõ một mẫu dùng để hướng dẫn, một mẫu là fixture hồi quy, dẫn cả hai từ mục QUICK/FULL. [Suite](../../skills/02-test-design/rbt-manual-testing/examples/checkout_rbt_manual_suite.md) · [Test cases](../../skills/02-test-design/rbt-manual-testing/examples/checkout_rbt_manual_testcases.md) |
| Hai mẫu scoreboard | Hai tệp cùng tiêu đề và dùng lại phần lớn bảng số. Một tệp giải thích thêm lý do thay đổi. | Dùng một bảng chuẩn, giữ phần giải thích và thêm nguồn công bố, cách tính, phạm vi áp dụng. [Bảng mẫu](../../skills/08-code-quality/lean-impact-scoreboard/examples/sample_scoreboard.md) · [Bản giải thích](../../skills/08-code-quality/lean-impact-scoreboard/examples/sample_benchmark_gain.md) |
| Mẫu ADR | Có Status, Context và Decision, thiếu Consequences mà chính skill yêu cầu. | Viết lại mẫu để một người sao chép nó có đủ điều kiện đạt DoD. [Mẫu ADR](../../skills/02-test-design/architecture-decision-records/examples/0001-record-architecture-decisions.md) |
| Playbook Bats, E2E, WCAG và refactor | Có nhiều ví dụ hơn tài liệu chính. Chỉ skill refactor ghi tên playbook trong thân bài. Ba playbook còn lại có các phần hữu ích về fixture, debug và kiểm tra accessibility thủ công. | Thêm liên kết có điều kiện ngay sau bước cần dùng. Giữ tài liệu dài để nạp theo nhu cầu. [Bats](../../skills/01-web-automation/bats-testing-patterns/resources/implementation-playbook.md) · [E2E](../../skills/01-web-automation/e2e-testing-patterns/resources/implementation-playbook.md) · [WCAG](../../skills/05-security-and-compliance/wcag-audit-patterns/resources/implementation-playbook.md) |
| Swarm trong tham chiếu Playwright | Tài liệu tổ chức nhiều vai trò cho đúng 259 test và quy định ngôn ngữ giao tiếp. Phạm vi hẹp hơn skill thăm dò trình duyệt dùng chung. | Gắn nhãn ca triển khai của dự án và dẫn từ /teamwork khi phù hợp. Đặt hướng dẫn đọc accessibility snapshot ngay ở bước Observe. [Swarm](../../skills/01-web-automation/playwright-live-interaction/references/swarm_orchestration.md) · [Snapshot](../../skills/01-web-automation/playwright-live-interaction/references/compact_accessibility_snapshots.md) |
| Ví dụ MIPRO và báo cáo benchmark | Mẫu điền sẵn số liệu có thể bị đọc như bằng chứng vừa chạy. Ví dụ MIPRO mô tả trial 1 và 22 trong khi lệnh mẫu mặc định trong skill dùng 20 trial. | Nêu lệnh, tham số, phiên bản và chế độ sinh ví dụ. Mẫu minh họa nên có nhãn ngay bên cạnh số. [Ví dụ MIPRO](../../skills/11-ai-and-prompting/mipro-prompt-compiler/examples/dspy_assertion_optimizer_case.md) |
| Hướng dẫn context và ma trận nhiều vai trò | Tệp phụ giải thích các nguyên tắc context và biểu diễn trạng thái từng vai trò. Tài liệu chính tương ứng không ghi tên hai tệp. | Dẫn guide sau bước chọn ngân sách context và dẫn ma trận ở bước khởi tạo nhiều phiên. [Context](../../skills/11-ai-and-prompting/token-and-context-optimizer/references/context_engineering_guide.md) · [Ma trận phiên](../../skills/01-web-automation/auth-session-and-cookie-manager/examples/multi_role_auth_matrix.md) |

## Thứ tự thực hiện đề xuất

| Đợt | Việc cần làm | Bằng chứng chấp nhận |
|---|---|---|
| 1 · Sửa sai lệch kết quả | Chủ sở hữu từng tool sửa sáu mục ưu tiên và mẫu plugin. Với bug nằm ở cả tool lẫn Markdown, sửa cả hai ở cùng thay đổi. | Có chứng cứ đỏ trước sửa, xanh sau sửa cho trường hợp thiếu dữ liệu, không có mutant, không có tương tác, thiếu fixture hoặc tiến trình khác chủ sở hữu, tùy skill. |
| 2 · Cải thiện chọn skill | Người duy trì router bổ sung câu giao việc tiếng Việt vào bộ đánh giá độc lập. Phân tách chọn đúng, chọn sibling hợp lý, chọn sai và từ chối đúng. So sánh bản có/không có đường dẫn, giữ nguyên các câu inquiry và slash làm đối chứng. | Công bố kết quả theo domain và bảng nhầm lẫn trước/sau. Chấm trên tập giữ kín nhiều cách diễn đạt, không tối ưu chỉ để đúng 64 câu trong phụ lục. |
| 3 · Thu gọn tài liệu | Mỗi nhóm có một nguồn chính cho từng quy tắc. Áp dụng trước vào nhóm surgical/ladder, sentinel/verification và scoreboard/gain. Nối các tài liệu phụ tại đúng bước dùng. | ID cũ còn mở được, ví dụ còn dùng được, thông báo bản quyền được giữ lại. Chạy schema, link, lockfile, đóng gói và các test phụ thuộc trước khi đổi trạng thái ID. |
| 4 · Đo mức dùng thật | Mở rộng telemetry hiện có với ID/version, loại tác vụ, được đề xuất, được đọc, hoàn tất kiểm tra đầu ra và kết quả. Ghi khi quan sát được từng bước, có trạng thái “không quan sát được”. | Theo dõi theo cửa sổ phát hành. Tỷ lệ dùng = số tác vụ phù hợp đã dùng skill / số tác vụ phù hợp quan sát được. Tỷ lệ đạt = số lượt có đầu ra đạt / số lượt đã kiểm tra đầu ra. Công bố cả tử số, mẫu số và độ phủ ghi nhận. |

**Về việc thêm skill.** Chưa cần mở domain mới. Nên bổ sung một phép kiểm thử cho chính Hub để so lời hứa trong ví dụ với trạng thái tool trả ra, bắt đầu bằng ba cặp “mô phỏng/chứng nhận”, “điểm heuristic/mutant thật” và “fixture thiếu/fixture hợp lệ”. Với đề xuất thêm skill trong tương lai, yêu cầu một tác vụ lặp lại có đầu vào, đầu ra và tiêu chí nghiệm thu mà các skill hiện hữu chưa sở hữu.

## Phạm vi và cách kiểm chứng

- Đơn vị chấm điểm là từng `SKILL.md` được Git theo dõi trong Hub. Kiểm kê có 65 tệp, gồm 57 trong 11 domain, 7 workflow trong `.agent/skills/` và 1 plugin mẫu trong `examples/`. Các tệp ví dụ/tham chiếu được xem trong ngữ cảnh skill cha. Wrapper của host, cache, bản build, worktree phụ và repo tham khảo nằm ngoài mẫu số.
- Phép thử router gọi trực tiếp `evaluate_skill_first_trigger(prompt, target_files=[])` từ thư mục gốc, mỗi lần là một yêu cầu độc lập. Nhãn đích được ấn định theo đầu ra của tác vụ, trước khi so với router. Đây là mẫu biên tập một câu cho mỗi ID, không phải phân bố truy vấn thực tế. Ví dụ yêu cầu orchestration có thể dẫn hợp lý tới cả workflow và skill chuyên môn. Không có phép đo lợi ích nhân quả từ mẫu này.
- Phần nội dung đối chiếu trigger, workflow, ví dụ, điều kiện hoàn thành và handoff. Vòng đầu đã chạy benchmark, compiler và fixture thiếu với đầu ra trong thư mục tạm. Vòng đọc sâu bổ sung bảy phép đối chiếu thực nghiệm ghi ở đầu mục Đọc sâu từng skill. Các nhận xét về Katalon, Web Vitals, CI, mobile và môi trường bên ngoài dựa trên snippet và mã cục bộ. Chưa chạy toàn bộ 65 skill trên từng host, trình duyệt, thiết bị hoặc dịch vụ CI.
- Đếm khả năng tìm tài liệu phụ bằng phép tìm tên tệp chính xác trong SKILL.md cha. Liên kết tương đối trong báo cáo phục vụ truy ngược tại checkout. Mục “đã dùng” yêu cầu dấu vết thực thi hoặc đọc skill tương ứng. Test chạy thành công, tên xuất hiện trong profile và một dòng `Next Subagent` chưa đủ chứng minh điều đó.

| Kiểm chứng đã chạy | Kết quả |
|---|---|
| `python3 tools/design/super_plan_engine.py route` với tác vụ audit và mục tiêu `skills_index.json` | FAST_TRACK, risk score 0.108 cho phạm vi tạo báo cáo. |
| `python3 tools/lint/validate_skills_schema.py --skills-dir skills --check-links --json`, lặp lại với `.agent/skills` | 57/57 và 7/7 hợp lệ, 0 lỗi. |
| `python3 tools/lint/skill_collision_guard.py --dir skills --json` và `python3 tools/lint/lint_ai_docs.py` | 57 mô tả được quét, findings rỗng. Linter tài liệu PASS. Các phép kiểm tra này vẫn bỏ lọt sai lệch trong ví dụ nêu trên. |
| `python3 -m pytest -q tests/core/test_skill_router_precision.py tests/general/test_skills_examples_completeness.py tests/general/test_skills_schema.py` | 27 passed. Test completeness kiểm thư mục examples có tệp. |
| `npm pack --dry-run --ignore-scripts --json` | Danh sách gói có đủ 103 Markdown domain, 7 workflow và SKILL.md của plugin mẫu. |
| Kiểm tra dương, âm, biên và CLI của router | 64/64 slash đúng. Chuỗi rỗng, câu “What is a test?” và slash lạ đều trả ID rỗng. CLI `python3 tools/core/skill_router.py --prompt '/ship' --json` trả skill và đường dẫn tương ứng. |

## Phụ lục · 64 yêu cầu tiếng Việt đã chạy

Có thể tái hiện từng dòng bằng `python3 tools/core/skill_router.py --prompt "<câu thử>" --json` từ gốc repo, rồi so `recommended_skill` với ID đích. Dấu ✓ nghĩa là trùng ID đích. “Không chọn” là giá trị null. Các ID khác được giữ nguyên để người duy trì xem từng nhầm lẫn.

| ID đích | Câu thử | Router chọn |
|---|---|---|
| `auth-session-and-cookie-manager` | Tạo fixture Playwright dùng lại cookie đăng nhập, tách phiên của người duyệt và người lập. | ✓ |
| `bats-testing-patterns` | Viết test Bats để kiểm tra exit code của script bash khi thiếu tham số. | ✓ |
| `clean-pom-crafter` | Tách locator ra khỏi spec thành Page Class dùng chung cho Playwright. | Không chọn |
| `e2e-testing-patterns` | Thiết kế bộ E2E đa trình duyệt có sharding và quy tắc retry cho CI. | `gitlab-ci-templates` |
| `katalon-cli-runner` | Chạy suite Katalon bằng KRE headless và gom kết quả JUnit. | ✓ |
| `lam-script-generator` | Chuyển user story đổi mật khẩu thành script gọi các phương thức Page Object sẵn có. | ✓ |
| `mobile-appium-som` | Tạo Screen Object cho màn hình đăng nhập iOS dùng Appium. | `auth-session-and-cookie-manager` |
| `mobile-maestro-detox-patterns` | Viết flow Maestro đăng ký tài khoản trên ứng dụng React Native. | Không chọn |
| `playwright-live-interaction` | Mở trình duyệt đang chạy và kiểm tra trực tiếp locator Playwright của nút lưu. | ✓ |
| `playwright-webapp-testing` | Khởi động webapp local, chờ health check rồi chạy Playwright và dọn server. | ✓ |
| `web-agent-gym-benchmarking` | Chấm điểm agent duyệt web trên nhiều nhiệm vụ bằng BrowserGym. | Không chọn |
| `architecture-decision-records` | Ghi quyết định thay runner thành ADR kèm các phương án đã cân nhắc. | Không chọn |
| `gherkin-to-suite` | Chuyển Scenario Outline Gherkin có bảng Examples thành bộ test BDD. | ✓ |
| `manual-qa-and-rtm-bridge` | Lập báo cáo kết thúc đợt test thủ công và nối kết quả thực thi với RTM. | Không chọn |
| `rbt-manual-testing` | Thiết kế test case thủ công theo RPN cho chức năng đặt hàng và xuất Excel. | ✓ |
| `review-spec` | Rà soát BRD tìm điều khoản mơ hồ trước khi đội QA viết test. | `repo-quality-audit` |
| `tot-exploratory-testing` | Thiết kế ba nhánh kiểm thử khám phá cho luồng hoàn tiền và lập giả thuyết khi gặp lỗi. | ✓ |
| `api-network-mocking-interception` | Giả lập API trả lỗi 503 bằng Playwright route để kiểm tra màn hình thử lại. | ✓ |
| `api-spec-to-e2e-matrix` | Tạo ma trận test API cho các trường bắt buộc và mã lỗi từ OpenAPI. | ✓ |
| `consumer-driven-contract-testing` | Viết Pact giữa consumer và provider rồi kiểm tra can-i-deploy. | ✓ |
| `backend-load-and-stress-patterns` | Lập kịch bản tăng tải k6 để đo p95 và tỷ lệ lỗi của API. | `api-spec-to-e2e-matrix` |
| `web-vitals-and-performance-profiler` | Đo LCP và INP trên trang thanh toán khi giả lập mạng chậm. | `api-network-mocking-interception` |
| `security-dast-sentinel` | Rà soát thụ động các HTTP security header của môi trường QA. | ✓ |
| `skillspector-security-guard` | Kiểm tra plugin skill tải về có chỉ dẫn nguy hiểm trước khi cài. | ✓ |
| `wcag-audit-patterns` | Kiểm tra khả năng tiếp cận WCAG của hộp thoại bằng bàn phím và axe. | ✓ |
| `agentless-qa-repair` | Định vị dòng hỏng rồi tạo và xếp hạng các bản vá nhỏ cho Page Class. | Không chọn |
| `antigravity-test-sentinel` | Khóa bàn giao của Antigravity khi bộ kiểm tra DoD sau khi sửa test chưa đạt. | Không chọn |
| `failure-autopsy-and-healing` | Phân tích ảnh FAILED và log Allure để xác định bước test hỏng. | Không chọn |
| `flaky-test-sentinel-and-quarantine` | Cách ly test flaky trên CI và đặt điều kiện đưa test trở lại regression. | Không chọn |
| `self-healing-locator` | So sánh hai cây accessibility để phục hồi locator bị đổi tên. | Không chọn |
| `systematic-debugging` | Truy ngược luồng dữ liệu, kiểm chứng từng giả thuyết để tìm nguyên nhân lỗi. | `verification-before-completion` |
| `test-driven-development` | Viết test đỏ trước khi sửa hàm tính phí rồi refactor khi test xanh. | `code-refactoring-refactor-clean` |
| `verification-before-completion` | Đối chiếu từng tuyên bố hoàn thành với log chạy lệnh mới nhất. | ✓ |
| `visual-regression-sentinel` | So sánh screenshot giao diện với baseline và che đồng hồ thay đổi liên tục. | Không chọn |
| `db-state-verifier-and-seeder` | Tạo dữ liệu PostgreSQL rồi kiểm tra trạng thái bản ghi và rollback sau test. | `synthetic-test-data-generator` |
| `file-and-report-validator` | Kiểm tra dữ liệu thực và tiêu đề cột trong tệp Excel tải về. | `synthetic-test-data-generator` |
| `synthetic-test-data-generator` | Sinh bộ dữ liệu giả có mã riêng cho mỗi lượt chạy và giá trị sát biên. | ✓ |
| `code-refactoring-refactor-clean` | Refactor hàm dài có nhiều nhánh nhưng giữ nguyên hành vi cho caller. | ✓ |
| `graphify-impact-analyzer` | Phân tích call graph để chọn test cần chạy sau khi sửa module. | Không chọn |
| `lean-code-ladder` | Đánh giá khả năng tái sử dụng thư viện chuẩn trước khi viết helper mới. | Không chọn |
| `lean-impact-scoreboard` | Lập bảng so sánh token và độ phức tạp trước sau thay đổi. | Không chọn |
| `repo-quality-audit` | Đánh giá chất lượng toàn repository và xếp hạng phát hiện theo mức ảnh hưởng. | Không chọn |
| `senior-code-review` | Đọc diff và tìm lỗi logic, hồi quy, thiếu test trước khi merge. | Không chọn |
| `surgical-coding-principles` | Thu hẹp patch vào đúng yêu cầu và kiểm tra từng dòng trong diff. | `review` |
| `technical-debt-harvester` | Quét chú thích shortcut trong code để lập sổ nợ kỹ thuật. | ✓ |
| `github-actions-templates` | Viết workflow GitHub Actions chia shard Playwright và lưu artifact. | ✓ |
| `gitlab-ci-templates` | Viết pipeline GitLab CI chạy song song và đăng báo cáo JUnit. | ✓ |
| `jenkins-pipeline-templates` | Viết Jenkinsfile chạy Katalon rồi dọn workspace sau build. | `katalon-cli-runner` |
| `actor-qa-swarm` | Phân shard qua actor mailbox và thu phản hồi của các worker. | Không chọn |
| `agent-orchestration-multi-agent-optimize` | Đo throughput và chi phí token của nhiều agent rồi cân bằng lại workload. | ✓ |
| `event-stream-qa-orchestrator` | Ghi nhật ký sự kiện JSONL nối bằng SHA-256 và kiểm tra checkpoint. | Không chọn |
| `persistent-planning-files` | Ghi tiến độ và phát hiện ra các file Markdown để tiếp tục công việc sau khi mất context. | ✓ |
| `qa-memory-os` | Lưu ký ức QA theo tầng core, recall và archival rồi truy vấn lại. | Không chọn |
| `meta-prompt-crafter` | Viết lại yêu cầu thô của QA thành prompt có ràng buộc và mẫu đầu ra. | ✓ |
| `mipro-prompt-compiler` | Tối ưu prompt few-shot bằng MIPRO rồi so sánh điểm các ứng viên. | ✓ |
| `qa-aci-interface` | Mở cửa sổ mã nguồn nhỏ và chỉnh đúng một đoạn bằng surgical-edit. | Không chọn |
| `token-and-context-optimizer` | Rút gọn log terminal dài để tiết kiệm token mà vẫn giữ traceback. | Không chọn |
| `debug` | Tái hiện lỗi từ stack trace, sửa tối thiểu rồi bàn giao bản vá cho review. | `senior-code-review` |
| `manual` | Chạy quy trình QA thủ công từ BRD tới bộ test, kiểm tra RTM và đột biến đặc tả. | `manual-qa-and-rtm-bridge` |
| `review` | Đối soát receipt Red Green của bản vá với kế hoạch và đưa verdict. | Không chọn |
| `ship` | Đóng công việc sau phê duyệt, lưu ADR rồi thu dọn worktree đã merge. | Không chọn |
| `solo` | Thực thi tuần tự các milestone trong kế hoạch và xuất receipt Red Green Mutation. | `super-plan` |
| `super-plan` | Lập kế hoạch thay đổi nhiều module, chia milestone và đánh giá blast radius. | ✓ |
| `teamwork` | Tôi muốn nhiều agent triển khai song song các milestone trên worktree tách biệt. | `agent-orchestration-multi-agent-optimize` |
