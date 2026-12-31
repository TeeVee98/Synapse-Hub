<!-- AUTO-GENERATED FROM tools/core/cli_specs.json via cli_schema_sentinel.py --sync-cli-docs -->
# Cẩm Nang Tra Cứu Lệnh CLI & Cookbook Synapse Hub

[🇻🇳 Tiếng Việt](CLI_REFERENCE.md) | [🇬🇧 English Edition](CLI_REFERENCE.en.md)

Tài liệu được sinh tự động từ file gốc `tools/core/cli_specs.json`. Cài đặt qua `npm install -g @teevee98/synapse-hub` hoặc `pip install synapse-hub`.

---

## 1. Tổng Quan Bề Mặt CLI

### Danh Mục Lệnh (184 Lệnh Chuẩn, 261 Tên Khả Dụng (Gồm Bí Danh) xem qua `synapse-hub --help --all`)

- **Core CLI**: `15` lệnh (`lint, fix, verify, qa, mutate, distill, analyze, export-excel, scaffold-tc, mcp-serve, lsp, doctor, new, init, roi`)
- **Nhóm lệnh**: `hub` (`21`), `admin` (`28`), `eval` (`15`), `lab` (`98`)

---

## 2. Lệnh Cốt Lõi (Core CLI — Dùng Hằng Ngày)

| Lệnh | Engine | Mô Tả | Ví Dụ |
| :--- | :--- | :--- | :--- |
| `lint` | `native-js` | Quét AST phát hiện test pass ảo (0 assert, try-catch rỗng, sleep cứng) | `synapse-hub lint ./tests` |
| `fix` | `native-js` | Tự động sửa lỗi kiểm thử phổ biến (sleep cứng, thiếu await, try-catch rỗng) | `synapse-hub fix ./tests --dry-run` |
| `verify` | `python` | Kiểm tra toàn diện 11 Cổng Chất Lượng DoD (Definition of Done) | `synapse-hub verify` |
| `qa` | `python` | Lập kế hoạch kiểm thử, chạy pytest hoặc Playwright, xem bằng chứng, ghi nhận phản hồi và quản lý mạng lưới tri thức (mặc định Private) | `synapse-hub qa plan tests --changed src/cart.py` |
| `mutate` | `python` | Kiểm thử đột biến (AST Mutation) — đo độ nhạy câu lệnh assert (Min Score >= 80%) | `synapse-hub mutate ./tests --min-score 80` |
| `distill` | `python` | Cô đọng và tinh lọc log dài dòng giảm nhiễu | `synapse-hub distill --file build.log` |
| `analyze` | `python` | Phân tích tổng thể sức khỏe dự án và xây dựng bản đồ tri thức AST | `synapse-hub analyze .` |
| `export-excel` | `python` | Xuất test cases Markdown sang file Excel (.xlsx) chuẩn doanh nghiệp | `synapse-hub export-excel` |
| `scaffold-tc` | `python` | Chuyển đổi test case thủ công (Markdown) thành mã Clean POM Playwright tự động | `synapse-hub scaffold-tc docs/TEST_CASES.md --out tests/e2e/` |
| `mcp-serve` | `python` | Khởi chạy máy chủ giao thức Model Context Protocol (MCP) chuẩn JSON-RPC 2.0 | `synapse-hub mcp-serve` |
| `lsp` | `python` | Khởi động Universal QA Language Server (LSP 3.17 stdio cho JetBrains, Neovim, VS Code) | `synapse-hub lsp --check-health --json` |
| `doctor` | `native-js` | Kiểm tra chẩn đoán môi trường (Node.js, Python, Git, trình duyệt) | `synapse-hub doctor --json` |
| `new` | `python` | Khởi tạo nhanh dự án kiểm thử chuẩn hóa trong 5 giây | `synapse-hub new my-qa-suite --template playwright --profile starter` |
| `init` | `python` | Wizard khởi tạo tương tác: tự nhận diện Playwright/Pytest/Cypress/Katalon, gợi ý profile & tạo sẵn workflow CI | `synapse-hub init` |
| `roi` | `python` | Tạo Executive ROI Dashboard 100% cục bộ từ lịch sử commit git (fake pass, sleep cứng, secret leak) | `synapse-hub roi . --json` |
| `help` | `native-js` | Hiển thị hướng dẫn tra cứu lệnh CLI của Synapse Hub | `synapse-hub help --search flaky` |
| `set-lang` | `python` | Thiết lập và ghi nhớ ngôn ngữ giao diện CLI (en: Tiếng Anh, vi: Tiếng Việt) | `synapse-hub set-lang en` |
| `version` | `native-js` | Hiển thị phiên bản Hub và danh mục kỹ năng (metadata) | `synapse-hub version` |

---

## 3. Nhóm Lệnh Theo Miền (`hub`, `admin`, `eval`, `lab`)

### 3.1 `synapse-hub hub <cmd>` — Quản Trị Nội Bộ Hub & Catalog

| Lệnh | Lĩnh Vực | Engine | Mô Tả | Ví Dụ |
| :--- | :--- | :--- | :--- | :--- |
| `hub` | `hub` | `python` | Nhóm lệnh nội bộ Hub: đồng bộ quy tắc/catalog, kiểm định skill & phát hành | `synapse-hub hub --list` |
| `brain-index` | `hub` | `python` | Đánh chỉ mục kho tri thức Markdown brain và kiểm tra liên kết [[wikilinks]] | `synapse-hub hub brain-index --dir docs --dry-run --json` |
| `catalog` | `hub` | `python` | Tạo danh mục công cụ máy đọc được tools/TOOL_CATALOG.json và index | `synapse-hub hub catalog` |
| `check-version` | `hub` | `python` | Kiểm tra tính đồng nhất của phiên bản trên toàn bộ tệp dự án | `synapse-hub hub check-version` |
| `decision-log` | `hub` | `python` | Ghi hoặc kiểm tra nhật ký quyết định append-only decisions.tsv theo phiên | `synapse-hub hub decision-log --audit --json` |
| `distill-skill` | `hub` | `python` | Chưng cất kỹ năng nén ngắn hướng dẫn dài tiết kiệm token | `synapse-hub hub distill-skill skills/e2e-testing-patterns/SKILL.md` |
| `drift-check` | `hub` | `python` | Giám sát độ lệch giữa đặc tả và mã kiểm thử thực tế (Deficit & Scope Drift) | `synapse-hub hub drift-check --spec docs/SPEC.md --code tests/ --json` |
| `harvest` | `hub` | `python` | Thu hoạch telemetry và đề xuất quy tắc thích ứng Level 4 | `synapse-hub hub harvest --suggest --json` |
| `harvest-plan` | `hub` | `python` | Hiệu chuẩn kế hoạch triển khai và trích xuất quyết định kiến trúc | `synapse-hub hub harvest-plan --status --json` |
| `host-interop` | `hub` | `python` | Xác thực tính tương thích chéo giữa các môi trường IDE AI | `synapse-hub hub host-interop --json` |
| `lint-docs` | `hub` | `python` | Kiểm tra quy ước cấu trúc, vệ sinh prompt và no-BOM trong tài liệu | `synapse-hub hub lint-docs .` |
| `package-release` | `hub` | `python` | Đóng gói bản phát hành và xác minh SHA256SUMS chống symlink/giả mạo | `synapse-hub hub package-release --output-dir dist --verify-checksums dist/SHA256SUMS` |
| `project-state` | `hub` | `python` | Đánh giá mức độ hoàn thiện và sức khỏe chất lượng dự án qua 5 giai đoạn | `synapse-hub hub project-state` |
| `publish` | `hub` | `python` | Quy trình phát hành trọn gói: đẩy nhánh main, tạo tag git, phát hành GitHub Release & NPM | `synapse-hub hub publish --dry-run` |
| `release` | `hub` | `python` | Phát hành gọn: nâng số phiên bản, kiểm tra 11 Cổng DoD, gắn tag git và xuất bản NPM | `synapse-hub hub release patch --no-push` |
| `repo-map` | `hub` | `python` | Sinh bản đồ tri thức AST cô đọng về phụ thuộc trong repository | `synapse-hub hub repo-map . --print` |
| `rules-router` | `hub` | `python` | Định tuyến quy tắc thông minh & tối ưu ngân sách token | `synapse-hub hub rules-router . --summary --json` |
| `skills` | `hub` | `python` | Liệt kê, lọc và kiểm tra các kỹ năng AI Agent và 4 gói năng lực cốt lõi | `synapse-hub hub skills --list-profiles` |
| `sync-rules` | `hub` | `python` | Đồng bộ tệp quy tắc AGENTS.md sang tất cả cấu hình cầu nối AI IDE | `synapse-hub hub sync-rules --check --json` |
| `sync-schemas` | `hub` | `python` | Đồng bộ hóa JSON schema sang models Python và TypeScript (chống schema drift) | `synapse-hub hub sync-schemas --check` |
| `validate-skills` | `hub` | `python` | Xác thực cú pháp frontmatter, ràng buộc schema và trigger của SKILL.md | `synapse-hub hub validate-skills --skills-dir skills --json` |
| `verify-author` | `hub` | `python` | Xác minh tác quyền tác giả, nguồn gốc và tính toàn vẹn chống chỉnh sửa | `synapse-hub hub verify-author` |

### 3.2 `synapse-hub admin <cmd>` — Vòng Đời Workspace, Hooks & Bộ Nhớ

| Lệnh | Lĩnh Vực | Engine | Mô Tả | Ví Dụ |
| :--- | :--- | :--- | :--- | :--- |
| `admin` | `admin` | `python` | Nhóm lệnh quản trị: cài đặt dự án, git hooks, worktree, bộ nhớ & bảo mật | `synapse-hub admin --list` |
| `ast-cache` | `admin` | `python` | Quản lý và kiểm tra cache luồng dữ liệu AST cho phân tích tĩnh | `synapse-hub admin ast-cache --stats` |
| `cache-proxy` | `admin` | `python` | Đóng gói prompt tối ưu KV-cache cho các nhà cung cấp AI | `synapse-hub admin cache-proxy --verify-prefix --json` |
| `capabilities` | `admin` | `python` | Liệt kê mô-đun lệnh và mẫu dự án đã cài | `synapse-hub capabilities --json` |
| `clean` | `admin` | `python` | Dọn dẹp tệp build thừa, __pycache__ và bytecode rác | `synapse-hub admin clean` |
| `completion` | `admin` | `python` | Sinh script tự động hoàn thành lệnh shell (bash, zsh, fish, powershell) | `synapse-hub admin completion bash` |
| `daemon` | `admin` | `python` | Quản lý daemon CLI cục bộ hoặc chạy lô lệnh CI trong 1 tiến trình ấm | `synapse-hub admin daemon start` |
| `db-sandbox` | `admin` | `python` | Quản lý sandbox cơ sở dữ liệu tạm thời cho kiểm thử | `synapse-hub admin db-sandbox audit --db-path test.db --json` |
| `decouple-config` | `admin` | `python` | Tách biệt URL, tài khoản và bí mật cứng vào các cấu hình môi trường chuẩn | `synapse-hub admin decouple-config ./tests --json` |
| `examples` | `admin` | `python` | Tìm và sao chép dự án mẫu đi kèm | `synapse-hub examples --search k6` |
| `grid` | `admin` | `python` | Kiểm tra và cấu hình trình chạy phân tán Synapse Grid | `synapse-hub admin grid --workers 4 --json` |
| `knowledge-lake` | `admin` | `python` | Truy vấn và kiểm tra kho tri thức liên kết đa dự án | `synapse-hub admin knowledge-lake --query login --json` |
| `memory-os` | `admin` | `python` | Quản lý hệ điều hành bộ nhớ lưu trữ phân tầng cho kiểm thử QA | `synapse-hub admin memory-os` |
| `onboard` | `admin` | `python` | Trình hướng dẫn thiết lập & chọn vai trò onboarding tương tác | `synapse-hub admin onboard --role sdet --non-interactive --json` |
| `pre-commit` | `admin` | `python` | Kiểm soát tiền commit bảo vệ chuẩn mã nguồn, chống lộ secret và BOM | `synapse-hub admin pre-commit` |
| `pre-push` | `admin` | `python` | Thẩm định đa phiên chat và kiểm soát cổng chất lượng tiền push | `synapse-hub admin pre-push --sessions 3 --strict` |
| `sandbox` | `admin` | `python` | Chạy sandbox thực thi có thể đảo ngược với checkpoint và rollback tự động | `synapse-hub admin sandbox --status` |
| `schedule` | `admin` | `python` | Kiểm tra danh sách tác vụ QA định kỳ không chạy vòng lặp nền | `synapse-hub admin schedule --json` |
| `security-ledger` | `admin` | `python` | Quản lý sổ cái kiểm toán an ninh CSO và theo dõi độ phủ DAST/SAST | `synapse-hub admin security-ledger summary --file docs/security_ledger.json` |
| `setup` | `admin` | `python` | Thiết lập nhanh cho dự án mục tiêu (AI rules, Git hook, AST map) | `synapse-hub admin setup --target . --dry-run` |
| `skill-vault` | `admin` | `python` | Quản lý kho lưu trữ kỹ năng và năng lực agent cục bộ | `synapse-hub admin skill-vault --list` |
| `sync-hosts` | `admin` | `python` | Tự động nhận diện và đồng bộ rules, skills và MCP toàn cục cho các AI IDE đã cài | `synapse-hub sync-hosts` |
| `task-memory` | `admin` | `python` | Lưu trữ và khôi phục ngữ cảnh tác vụ đa phiên | `synapse-hub admin task-memory verify --dir .` |
| `ui` | `admin` | `python` | Khởi chạy Web UI tương tác thời gian thực (Live Dashboard) | `synapse-hub admin ui --port 8765 --no-browser` |
| `uninstall` | `admin` | `python` | Gỡ bỏ các file cấu hình và hook do lệnh setup cài đặt | `synapse-hub admin uninstall --target . --dry-run` |
| `update` | `admin` | `native-js` | Cập nhật Synapse Hub lên phiên bản mới nhất từ GitHub/NPM | `synapse-hub admin update --check --json` |
| `upgrade` | `admin` | `python` | Xem trước thay đổi trên các IDE cho phiên bản đã cài | `synapse-hub upgrade --preview` |
| `welcome` | `admin` | `python` | Khởi chạy Landing Page trực quan giới thiệu các trụ cột của Synapse Hub | `synapse-hub admin welcome --no-browser` |
| `worktree` | `admin` | `python` | Quản lý worktree Git cô lập cho các tiến trình chạy song song | `synapse-hub admin worktree list --json` |

### 3.3 `synapse-hub eval <cmd>` — Benchmark, FPR & Đánh Giá LLM/RAG

| Lệnh | Lĩnh Vực | Engine | Mô Tả | Ví Dụ |
| :--- | :--- | :--- | :--- | :--- |
| `eval` | `eval` | `python` | Nhóm lệnh đánh giá: benchmark, FPR, đánh giá LLM/RAG, AUT harness & chấm điểm | `synapse-hub eval --list` |
| `ai-eval` | `eval` | `python` | Đánh giá ảo giác, độ phù hợp và an toàn của LLM/RAG theo NIST AI RMF (offline heuristic) | `synapse-hub eval ai-eval --benchmark --json` |
| `assertion-optimizer` | `eval` | `python` | Tối ưu hóa và tinh chỉnh assertion kiểm thử qua AST Mutation & Typed Signatures (offline heuristic) | `synapse-hub eval assertion-optimizer signatures --json` |
| `aut-harness` | `eval` | `python` | Chạy bộ kiểm thử hồi quy xác định cho AI Agent (quỹ đạo công cụ, chống injection, ngân sách) | `synapse-hub eval aut-harness --cassette tests/aut_cassette.json --json` |
| `benchmark-runner` | `eval` | `python` | Chạy bộ benchmark hiệu năng headless theo ngưỡng SLA độ trễ | `synapse-hub eval benchmark-runner --iterations 10 --json` |
| `benchmark-swarm` | `eval` | `python` | Đo lường mức tiêu thụ token, suy giảm context và độ trễ trên swarm đa agent | `synapse-hub eval benchmark-swarm --no-write --json` |
| `canary` | `eval` | `python` | Chạy đánh giá chuẩn độ bền vững canary tự động | `synapse-hub eval canary --list` |
| `cove` | `eval` | `python` | Chạy kiểm chứng thực tế Chain-of-Verification (CoVe) trên bản nháp Markdown (offline heuristic) | `synapse-hub eval cove --draft-file docs/SPEC.md --json` |
| `coverage` | `eval` | `python` | Tổng hợp độ phủ kiểm thử và kiểm soát ngưỡng tối thiểu line/branch | `synapse-hub eval coverage --check --json` |
| `discover` | `eval` | `python` | Phân tích transcript và phát hiện lệnh bỏ lỡ nén ngoại tuyến | `synapse-hub eval discover --discover --files events.jsonl --json` |
| `fpr-bench` | `eval` | `python` | Chạy benchmark tỷ lệ cảnh báo giả (FPR <= 5.0%) và độ trễ thực tế | `synapse-hub eval fpr-bench --json` |
| `gym-eval` | `eval` | `python` | Đánh giá tỷ lệ thành công tương tác DOM của web agent | `synapse-hub eval gym-eval run-suite --headless` |
| `qa-bench` | `eval` | `python` | Đánh giá độ chính xác gọi tool và tuân thủ tham số của agent | `synapse-hub eval qa-bench --json` |
| `tmmi` | `eval` | `python` | Đánh giá mức độ trưởng thành quy trình kiểm thử theo khung TMMi từ Level 1 đến 5 | `synapse-hub eval tmmi --root . --json` |
| `tokens` | `eval` | `python` | Kiểm toán lượng token tiêu thụ và chi phí ước tính trên Antigravity, Cursor, Claude Code | `synapse-hub eval tokens --current` |
| `trend` | `eval` | `python` | Phân tích xu hướng chất lượng và độ ổn định kiểm thử theo thời gian | `synapse-hub eval trend --summary` |

### 3.4 `synapse-hub lab <cmd>` — Công Cụ QA Chuyên Sâu Theo Lĩnh Vực

| Lệnh | Lĩnh Vực | Engine | Mô Tả | Ví Dụ |
| :--- | :--- | :--- | :--- | :--- |
| `lab` | `lab` | `python` | Nhóm lệnh QA chuyên sâu theo lĩnh vực (`lab --list --group <domain>`) | `synapse-hub lab --list --group security` |
| `aci` | `agent` | `python` | Mở giao diện Agent-Computer với cửa sổ mã nguồn hẹp và sửa đổi AST an toàn | `synapse-hub lab aci view-window --file tools/core/cli.py --start-line 1 --window-size 40 --json` |
| `agentless-patch` | `agent` | `python` | Tạo bản vá lỗi kiểm thử tự động 3 giai đoạn xác định | `synapse-hub lab agentless-patch localize-error --error-log err.log` |
| `break-ui` | `agent` | `python` | Tạo bài kiểm thử giao diện đối kháng kiểm tra biên và xung đột | `synapse-hub lab break-ui --category boundary --limit 5 --json` |
| `dag-heal` | `agent` | `python` | Phân tích và thực thi đồ thị DAG kế hoạch tự phục hồi | `synapse-hub lab dag-heal --simulate-failure --json` |
| `debug` | `agent` | `python` | Chạy quy trình truy vết nguyên nhân gốc /debug (pinpoint_failure, cache_resolver, flaky_detector, auto_heal) | `synapse-hub lab debug --target-dir ./tests --json` |
| `event-stream` | `agent` | `python` | Ghi và phát lại dòng sự kiện hành động/quan sát với chuỗi băm SHA-256 | `synapse-hub lab event-stream verify-stream --stream .synapse/runtime/events.jsonl` |
| `flow` | `agent` | `python` | Biên dịch và chạy thử đồ thị trạng thái Synapse Flow | `synapse-hub lab flow --json` |
| `fsm` | `agent` | `python` | Giám sát và kiểm soát máy trạng thái FSM cho hệ đa tác tử (swarm) | `synapse-hub lab fsm status` |
| `humanize` | `agent` | `python` | Kiểm tra phong cách hội thoại tự nhiên và giảm thuật ngữ dư thừa | `synapse-hub lab humanize --file README.md --json` |
| `lint-plan` | `agent` | `python` | Kiểm tra kế hoạch triển khai Markdown theo chuẩn Spec-Driven Planning & AST anchors | `synapse-hub lab lint-plan --file .synapse/plans/sample.md --json` |
| `mcp` | `agent` | `python` | Khởi chạy máy chủ giao thức Model Context Protocol (MCP) chuẩn JSON-RPC 2.0 | `synapse-hub lab mcp` |
| `mcp-docx` | `agent` | `python` | Khởi chạy máy chủ MCP Word (.docx) chuyên dụng qua luồng stdio | `synapse-hub lab mcp-docx --index docs/` |
| `mcp-excel` | `agent` | `python` | Khởi chạy máy chủ MCP Excel chuyên dụng qua luồng stdio | `synapse-hub lab mcp-excel` |
| `meta-mcp` | `agent` | `python` | Khởi chạy máy chủ Tier-2 Meta-Tool MCP (hỗ trợ --read-only-default) | `synapse-hub lab meta-mcp --read-only-default` |
| `observer` | `agent` | `python` | Ghi nhận phân tích đánh đổi kỹ thuật và bài học kinh nghiệm | `synapse-hub lab observer --diff --staged` |
| `plan-mutate` | `agent` | `python` | Chạy kiểm thử đột biến kế hoạch 12-mutant (Cảm biến Red-Teaming Giai đoạn 4) | `synapse-hub lab plan-mutate --self-test --json` |
| `probe-flow` | `agent` | `python` | Dò quét luồng trải nghiệm người dùng và phát hiện nhánh DOM không tới được | `synapse-hub lab probe-flow --mode fast` |
| `reflexion` | `agent` | `python` | Chạy công cụ phản tư tự sửa lỗi nhiều vòng cho các ca kiểm thử phức tạp | `synapse-hub lab reflexion --test tests/login.spec.ts --max-trials 3` |
| `review` | `agent` | `python` | Đánh giá chất lượng code chuẩn Senior Dev (lỗi, bảo mật, tải, test, code thừa) | `synapse-hub lab review . --staged --json` |
| `ship` | `agent` | `python` | Chạy quy trình đóng gói /ship (xác minh DoD sau review, thu hoạch nợ kỹ thuật & dọn dẹp an toàn) | `synapse-hub lab ship --dry-run` |
| `solo` | `agent` | `python` | Chạy xác minh đơn tác tử /solo 4 trụ cột (--red, --green, --mutation, --purple, --from-plan) | `synapse-hub lab solo --status` |
| `som` | `agent` | `python` | Gắn nhãn thị giác (Set-of-Marks) — đánh số trực quan trên Canvas/GIS để click chính xác | `synapse-hub lab som --image screen.png --detect-only --json` |
| `super-plan` | `agent` | `python` | Chạy pipeline lập kế hoạch Spec-Driven Super-Plan (route, ambiguity-check, scaffold, validate, mutate, calibrate) | `synapse-hub lab super-plan route --task "Harden login flow" --json` |
| `swarm-broker` | `agent` | `python` | Điều phối thông điệp mô hình Actor và phân tải cho hệ đa tác tử (swarm) | `synapse-hub lab swarm-broker check-health` |
| `teamwork` | `agent` | `python` | Chạy quy trình đa tác tử /teamwork (kiểm tra DAG độc lập, worktree & sức khỏe ActorQaBroker) | `synapse-hub lab teamwork --check-health` |
| `analyze-newman` | `api` | `python` | Phân tích kết quả Newman/Postman, sàng lọc assert lỗi và chốt cổng kiểm soát CI/CD | `synapse-hub lab analyze-newman --sample --json` |
| `api-matrix` | `api` | `python` | Tạo ma trận kiểm thử Positive, Boundary và Negative từ tài liệu OpenAPI/Swagger | `synapse-hub lab api-matrix --sample --format json` |
| `contract-check` | `api` | `python` | Kiểm tra hợp đồng dữ liệu và schema truyền nhận giữa các agent | `synapse-hub lab contract-check contracts/swarm.json` |
| `contract-drift` | `api` | `python` | Phát hiện sai lệch và vi phạm tương thích ngược trong OpenAPI/Swagger | `synapse-hub lab contract-drift --old v1.yaml --new v2.yaml --json` |
| `export-postman` | `api` | `python` | Xuất OpenAPI / Swagger / HAR sang Postman Collection v2.1.0 kèm assert tự động | `synapse-hub lab export-postman --sample --output collection.json` |
| `fuzz-api` | `api` | `python` | API Chaos Fuzzing — bắn payload đột biến bắt lỗi 500 và rò rỉ dữ liệu | `synapse-hub lab fuzz-api --spec openapi.yaml --dry-run --json` |
| `fuzz-payloads` | `api` | `python` | Sinh dữ liệu fuzzing biên cho kiểm thử API và UI | `synapse-hub lab fuzz-payloads --category sqli --json` |
| `mock-shield` | `api` | `python` | Tự động sinh mã giả lập route mạng (mock/stub) cho Playwright từ đặc tả OpenAPI | `synapse-hub lab mock-shield --list-presets` |
| `payment-sim` | `api` | `python` | Giả lập cổng thanh toán Stripe/PayPal/VNPay với thử thách xác thực 3DS | `synapse-hub lab payment-sim --sample` |
| `traffic-convert` | `api` | `python` | Chuyển đổi bản ghi mạng HAR thành kịch bản tải k6 tái lập được | `synapse-hub lab traffic-convert list` |
| `vcr` | `api` | `python` | Ghi và phát lại lưu lượng HTTP cho kiểm thử không cần mạng | `synapse-hub lab vcr list` |
| `cu` | `contrib` | `python` | Kiểm tra, định tuyến hoặc chạy các lệnh Computer Use tùy chọn (doctor, observe, run) | `agent-qa cu doctor --json` |
| `voice` | `contrib` | `python` | Kiểm tra các thư viện phụ thuộc giọng nói tiếng Việt STT/VAD tùy chọn | `agent-qa voice listen --language vi --json` |
| `ci-hook` | `integrations` | `python` | Hook tự động phục hồi trong CI/CD & tự động tạo PR sửa lỗi | `synapse-hub lab ci-hook --file tests/login.spec.ts --confidence 0.92` |
| `cldr` | `integrations` | `python` | Xác thực định dạng Unicode CLDR và tạo chuỗi giả lập ngôn ngữ pseudo-localization | `synapse-hub lab cldr --pseudo "Save changes" --json` |
| `etl` | `integrations` | `python` | Kiểm toán chất lượng dữ liệu ISO 25012 và đối soát di chuyển dữ liệu ETL theo DAMA-DMBOK | `synapse-hub lab etl --quality-audit --source data.csv --json` |
| `sync-jira` | `integrations` | `python` | Đồng bộ 2 chiều với Jira / Xray / Zephyr (pull story, push tests, tạo bug tự động) | `synapse-hub lab sync-jira test-conn --dry-run` |
| `tms-sync` | `integrations` | `python` | Cầu nối đồng bộ 2 chiều với hệ thống quản lý kiểm thử TMS | `synapse-hub lab tms-sync export --plan-key QA-101 --json` |
| `analyze-jtl` | `perf` | `python` | Phân tích kết quả JMeter .jtl, đánh giá SLA P90/P95/P99 và chốt cổng CI/CD | `synapse-hub lab analyze-jtl --sample --json` |
| `chaos-probe` | `perf` | `python` | Bơm lỗi hỗn loạn kiểm tra độ bền UI/API trước nghẽn mạng và trễ DOM | `synapse-hub lab chaos-probe --sample` |
| `correlate-telemetry` | `perf` | `python` | Đối chiếu độ trễ client JMeter với chỉ số CPU/RAM/DB máy chủ (APM Telemetry) | `synapse-hub lab correlate-telemetry --sample --json` |
| `generate-jmx` | `perf` | `python` | Tạo kịch bản Apache JMeter 5.x (.jmx) chuyên sâu với đầy đủ tính năng tải doanh nghiệp | `synapse-hub lab generate-jmx --spec openapi.yaml --vus 20 --duration 60 --output load.jmx` |
| `heap-leak` | `perf` | `python` | Phát hiện rò rỉ bộ nhớ JS Heap và node DOM bị tách rời | `synapse-hub lab heap-leak --t0 snap0.heapsnapshot --t1 snap1.heapsnapshot --json` |
| `observability` | `perf` | `python` | Kiểm thử khẳng định trace phân tán và đo lường OpenTelemetry cho API | `synapse-hub lab observability --sample` |
| `slow-tests` | `perf` | `python` | Phân tích thời gian chạy test và phát hiện nghẽn hiệu năng từ JUnit XML | `synapse-hub lab slow-tests --report reports/junit.xml --top 10 --json` |
| `checklist` | `qa` | `python` | Truy vấn checklist 25 loại trường và các bất biến phi chức năng | `synapse-hub lab checklist --list` |
| `generate-tc` | `qa` | `python` | Biên dịch tài liệu yêu cầu / user story tự nhiên thành kịch bản Clean POM chuẩn hóa | `synapse-hub lab generate-tc --story docs/STORY.md --out tests/` |
| `gherkin` | `qa` | `python` | Biên dịch file Gherkin .feature thành ma trận kiểm thử, Universal IR và báo cáo thiếu phủ (0-token) | `synapse-hub lab gherkin ./features --json` |
| `interview-story` | `qa` | `python` | Phỏng vấn xoáy sâu phát hiện mơ hồ trong user story và tiêu chí chấp nhận | `synapse-hub lab interview-story --story "As a user, I want fast login" --json` |
| `lookup-tc` | `qa` | `python` | Tra cứu ca kiểm thử theo mã ID, nhãn tag, độ ưu tiên hoặc luồng nghiệp vụ | `synapse-hub lab lookup-tc login` |
| `lookup-xpath` | `qa` | `python` | Tra cứu bộ định vị phần tử XPath và AOM bền vững đã ghi nhớ | `synapse-hub lab lookup-xpath submit` |
| `manual` | `qa` | `python` | Chạy quy trình Manual QA /manual (kiểm tra BRD, checklist 25 trường, RTM & đột biến đặc tả) | `synapse-hub lab manual --fields email` |
| `pairwise` | `qa` | `python` | Sinh ma trận tổ hợp pairwise và ma trận tương thích đa trình duyệt, đa thiết bị, đa nền tảng theo tính năng và sprint kèm xuất cấu hình và báo cáo nhẹ | `synapse-hub lab pairwise --params '{"browser":["chrome","firefox"],"os":["win","mac"]}' --json` |
| `review-spec` | `qa` | `python` | Đánh giá chất lượng tài liệu đặc tả & user story theo mô hình Elephant-Goldfish | `synapse-hub lab review-spec docs/SPEC.md --json` |
| `tot-test` | `qa` | `python` | Sinh giả thuyết và kế hoạch kiểm thử khám phá Tree-of-Thoughts (offline heuristic) | `synapse-hub lab tot-test expand-story --story-file docs/STORY.md` |
| `verify-manual` | `qa` | `python` | Chạy bộ linter Triple-Filter kiểm tra test case thủ công (ISO 29119-3 & Tỷ lệ vàng) | `synapse-hub lab verify-manual --audit-all` |
| `allure` | `report` | `python` | Tạo báo cáo thực thi kiểm thử Allure HTML tổng hợp | `synapse-hub lab allure --results-dir allure-results --report-dir allure-report` |
| `dashboard` | `report` | `python` | Tạo dashboard HTML báo cáo sức khỏe và tiến độ kiểm thử dự án | `synapse-hub lab dashboard . --output reports/DASHBOARD.html` |
| `debt` | `report` | `python` | Thu hoạch các chú thích shortcut: vào sổ cái nợ kỹ thuật cần xử lý | `synapse-hub lab debt . --json` |
| `diagram` | `report` | `python` | Tạo sơ đồ kiến trúc kiểm thử và quy trình Mermaid/SVG | `synapse-hub lab diagram --type architecture --output docs/arch.mmd` |
| `harvest-journey` | `report` | `python` | Gom cụm telemetry thành bộ kịch bản Clean POM | `synapse-hub lab harvest-journey --events-file events.json --json` |
| `report-bug` | `report` | `python` | Tự động tạo phiếu báo lỗi Jira/Markdown chuyên nghiệp kèm phân tích nguyên nhân gốc | `synapse-hub lab report-bug --test-id TC-001 --title "Login timeout" --format markdown` |
| `report-summary` | `report` | `python` | Tổng hợp kết quả chạy kiểm thử đa bộ thành báo cáo tóm tắt điều hành | `synapse-hub lab report-summary reports/junit.xml --project-name Synapse` |
| `slides` | `report` | `python` | Xuất slide báo cáo điều hành và trình chiếu HTML | `synapse-hub lab slides --input reports/summary.md --output reports/deck.html` |
| `asvs` | `security` | `python` | Thẩm tra bảo mật theo bộ tiêu chuẩn và checklist OWASP ASVS 4.0.3 | `synapse-hub lab asvs --level 2 --json` |
| `compliance` | `security` | `python` | Kiểm toán tuân thủ GDPR, rò rỉ thẻ PCI-DSS và thời hạn hồ sơ ISO 15489 | `synapse-hub lab compliance --scan-file ./tests/fixtures.ts --json` |
| `cvss` | `security` | `python` | Tính điểm và xếp hạng mức độ nghiêm trọng lỗ hổng bảo mật theo CVSS v3.1/v4.0 | `synapse-hub lab cvss "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H" --json` |
| `pentest-guard` | `security` | `python` | Kiểm soát phạm vi an ninh và tường lửa thực thi kiểm thử | `synapse-hub lab pentest-guard --validate-url https://staging.example.com --json` |
| `safety-check` | `security` | `python` | Kiểm tra tường lửa an toàn thao tác & khoanh vùng bán kính ảnh hưởng | `synapse-hub lab safety-check --history` |
| `sbom` | `security` | `python` | Tạo tài liệu danh mục linh kiện phần mềm SBOM (CycloneDX / SPDX) | `synapse-hub lab sbom --repo-root . --output reports/sbom.json` |
| `security-scan` | `security` | `python` | Quét lỗ hổng bảo mật phụ thuộc và rò rỉ mã bí mật | `synapse-hub lab security-scan --json` |
| `skill-guard` | `security` | `python` | Phát hiện xung đột ngữ nghĩa và định tuyến kỹ năng tầng 2 | `synapse-hub lab skill-guard --dir skills --json` |
| `skillspector` | `security` | `python` | Rà soát bảo mật AI Agent Skill & MCP chống prompt injection (71 vector chuẩn NVIDIA SkillSpector) | `synapse-hub lab skillspector --scan-skills --format json` |
| `vpat` | `security` | `python` | Tạo báo cáo tuân thủ khả năng tiếp cận chuẩn VPAT Section 508 & EN 301 549 | `synapse-hub lab vpat --input audit.html --format md` |
| `wcag-audit` | `security` | `python` | Kiểm toán độ tương phản và tuân thủ tiêu chuẩn tiếp cận WCAG 2.2 | `synapse-hub lab wcag-audit ./dist` |
| `auto-heal` | `test` | `python` | Tự sửa test hỏng (Reflexion K=3) — AI tự soi chiếu vết lỗi và đề xuất bản vá | `synapse-hub lab auto-heal ./tests --aom` |
| `canvas-diff` | `test` | `python` | So sánh khác biệt giao diện đồ họa Canvas HTML5 & kiểm tra lỗi canvas trống | `synapse-hub lab canvas-diff check-blank current.png` |
| `flaky` | `test` | `python` | Phát hiện kiểm thử chập chờn (flaky) và quản lý vòng đời cách ly | `synapse-hub lab flaky --reports reports/junit.xml --json` |
| `heal` | `test` | `python` | Tra cứu, học hoặc ghi nhận lỗi kiểm thử vào bộ nhớ ngữ nghĩa | `synapse-hub lab heal stats` |
| `heal-pr` | `test` | `python` | Tính điểm tin cậy tự phục hồi và tạo bản nháp Git PR tự động | `synapse-hub lab heal-pr --json` |
| `impact` | `test` | `python` | Phân tích phạm vi ảnh hưởng thay đổi mã nguồn qua đồ thị tri thức AST | `synapse-hub lab impact --git-diff --json` |
| `migrate` | `test` | `python` | Chuyển đổi toàn diện bộ test cũ (Katalon/Cypress) sang Playwright hiện đại | `synapse-hub lab migrate --src ./cypress --dest ./playwright-tests --target playwright-ts` |
| `mobile-guard` | `test` | `python` | Kiểm tra QA di động về bảo mật OWASP MASVS v2.1, hiệu năng Android Vitals/iOS MetricKit và vùng chạm | `synapse-hub lab mobile-guard --sample --json` |
| `omni-scan` | `test` | `python` | Quét toàn bộ dự án và thống kê danh mục kiểm thử đa ngôn ngữ (0-token) | `synapse-hub lab omni-scan . --json` |
| `pinpoint-failure` | `test` | `python` | Phân tích JUnit XML và định vị chính xác dòng lỗi trong 0.1s | `synapse-hub lab pinpoint-failure reports/junit.xml` |
| `shard` | `test` | `python` | Phân bổ tải kiểm thử CI/CD song song cân bằng theo thời lượng | `synapse-hub lab shard ./tests --shards 4 --json` |
| `slice` | `test` | `python` | Cắt gọt micro-context theo AST (<100 tokens) cho tệp hoặc git diff | `synapse-hub lab slice tools/core/cli.py --skeleton-only` |
| `trace-data-flow` | `test` | `python` | Theo dõi vòng đời dữ liệu test để phát hiện rò rỉ DB và thiếu sót teardown | `synapse-hub lab trace-data-flow ./tests` |
| `trace2pom` | `test` | `python` | Chuyển đổi Playwright trace (.zip) hoặc DevTools Recorder JSON thành bộ Clean POM đã làm sạch PII | `synapse-hub lab trace2pom --input trace.zip --target playwright-ts --json` |
| `transpile` | `test` | `python` | Chuyển đổi ngôn ngữ test giữa Playwright, Cypress, Selenium, Katalon | `synapse-hub lab transpile tests/login.cy.js --to playwright-ts --out pages/` |
| `validate-groovy` | `test` | `python` | Kiểm tra trước cú pháp đóng mở ngoặc và tính hợp lệ kịch bản Groovy | `synapse-hub lab validate-groovy ./Scripts` |
| `visual-mask` | `test` | `python` | Tạo mặt nạ thị giác thông minh & chặn hoạt ảnh chống chập chờn giao diện | `synapse-hub lab visual-mask --playwright-snippet` |
| `watch` | `test` | `python` | Chế độ giám sát thay đổi thời gian thực & giao diện HUD (< 100ms) | `synapse-hub lab watch ./tests --once` |

---

## 4. Công Thức Thực Chiến Nhanh (Cookbook)

- **Quét lỗi tĩnh tìm test pass ảo và sleep cứng**: `synapse-hub lint ./tests`
- **Khởi tạo dự án tự nhận diện framework và tạo sẵn CI workflow**: `synapse-hub init --ci github`
- **Xem báo cáo Executive ROI từ lịch sử git commit (100% cục bộ)**: `synapse-hub roi . --out reports/ROI_DASHBOARD.html`
- **Tìm lệnh chuyên sâu theo từ khóa hoặc lĩnh vực**: `synapse-hub help --search flaky`

---

## 5. Chỉ Mục Bí Danh Tương Thích (Ánh Xạ 1:1)

| Bí Danh (Alias) | Lệnh Chuẩn | Namespace | Chính Sách Alias |
| :--- | :--- | :--- | :--- |
| `swe-aci` | `aci` | `lab` | `legacy_compat` |
| `agentless` | `agentless-patch` | `lab` | `legacy_compat` |
| `generate-allure` | `allure` | `lab` | `legacy_compat` |
| `assert-opt` | `assertion-optimizer` | `eval` | `legacy_compat` |
| `cache-ast` | `ast-cache` | `admin` | `legacy_compat` |
| `agent-aut` | `aut-harness` | `eval` | `legacy_compat` |
| `perf-runner` | `benchmark-runner` | `eval` | `legacy_compat` |
| `swarm-bench` | `benchmark-swarm` | `eval` | `legacy_compat` |
| `ui-chaos` | `break-ui` | `lab` | `legacy_compat` |
| `gen-catalog` | `catalog` | `hub` | `legacy_compat` |
| `tool-catalog` | `catalog` | `hub` | `legacy_compat` |
| `chaos` | `chaos-probe` | `lab` | `legacy_compat` |
| `swarm-contract` | `contract-check` | `lab` | `legacy_compat` |
| `cov-report` | `coverage` | `eval` | `legacy_compat` |
| `sandbox-db` | `db-sandbox` | `admin` | `legacy_compat` |
| `harvest-debt` | `debt` | `lab` | `legacy_compat` |
| `architecture-diagram` | `diagram` | `lab` | `legacy_compat` |
| `skill-distill` | `distill-skill` | `hub` | `legacy_compat` |
| `qa-events` | `event-stream` | `lab` | `legacy_compat` |
| `fsm-guard` | `fsm` | `lab` | `legacy_compat` |
| `payloads` | `fuzz-payloads` | `lab` | `legacy_compat` |
| `browsergym` | `gym-eval` | `eval` | `legacy_compat` |
| `adaptive-rules` | `harvest` | `hub` | `legacy_compat` |
| `rule-harvester` | `harvest` | `hub` | `legacy_compat` |
| `leak-check` | `heap-leak` | `lab` | `legacy_compat` |
| `memory-leak` | `heap-leak` | `lab` | `legacy_compat` |
| `check-host` | `host-interop` | `hub` | `legacy_compat` |
| `humanize-lint` | `humanize` | `lab` | `legacy_compat` |
| `init-config` | `init` | `core` | `convenience` |
| `interview` | `interview-story` | `lab` | `legacy_compat` |
| `doc-lint` | `lint-docs` | `hub` | `legacy_compat` |
| `qa-memory` | `memory-os` | `admin` | `legacy_compat` |
| `mobile-sentinel` | `mobile-guard` | `lab` | `legacy_compat` |
| `otel-tester` | `observability` | `lab` | `legacy_compat` |
| `synapse-observer` | `observer` | `lab` | `legacy_compat` |
| `all-pairs` | `pairwise` | `lab` | `legacy_compat` |
| `payment-simulator` | `payment-sim` | `lab` | `legacy_compat` |
| `pentest` | `pentest-guard` | `lab` | `legacy_compat` |
| `scope-guard` | `pentest-guard` | `lab` | `legacy_compat` |
| `commit-guard` | `pre-commit` | `admin` | `legacy_compat` |
| `guard-push` | `pre-push` | `admin` | `legacy_compat` |
| `flow-probe` | `probe-flow` | `lab` | `legacy_compat` |
| `pstate` | `project-state` | `hub` | `legacy_compat` |
| `hub-push` | `publish` | `hub` | `legacy_compat` |
| `push-hub` | `publish` | `hub` | `legacy_compat` |
| `bench-tool` | `qa-bench` | `eval` | `legacy_compat` |
| `auto-reflexion` | `reflexion` | `lab` | `legacy_compat` |
| `ast-map` | `repo-map` | `hub` | `legacy_compat` |
| `test-summary` | `report-summary` | `lab` | `legacy_compat` |
| `code-review` | `review` | `lab` | `legacy_compat` |
| `route-rules` | `rules-router` | `hub` | `legacy_compat` |
| `rev-sandbox` | `sandbox` | `admin` | `legacy_compat` |
| `cyclonedx` | `sbom` | `lab` | `legacy_compat` |
| `cso-ledger` | `security-ledger` | `admin` | `legacy_compat` |
| `sec-scan` | `security-scan` | `lab` | `legacy_compat` |
| `lang` | `set-lang` | `core` | `convenience` |
| `collision-guard` | `skill-guard` | `lab` | `legacy_compat` |
| `vault` | `skill-vault` | `admin` | `legacy_compat` |
| `list-skills` | `skills` | `hub` | `legacy_compat` |
| `profiles` | `skills` | `hub` | `legacy_compat` |
| `context-slice` | `slice` | `lab` | `legacy_compat` |
| `export-slides` | `slides` | `lab` | `legacy_compat` |
| `slow-profiler` | `slow-tests` | `lab` | `legacy_compat` |
| `slowest-tests` | `slow-tests` | `lab` | `legacy_compat` |
| `qa-broker` | `swarm-broker` | `lab` | `legacy_compat` |
| `jira` | `sync-jira` | `lab` | `legacy_compat` |
| `jira-sync` | `sync-jira` | `lab` | `legacy_compat` |
| `task-mem` | `task-memory` | `admin` | `legacy_compat` |
| `tms-bridge` | `tms-sync` | `lab` | `legacy_compat` |
| `tot-exploratory` | `tot-test` | `lab` | `legacy_compat` |
| `trace-to-pom` | `trace2pom` | `lab` | `legacy_compat` |
| `har-to-k6` | `traffic-convert` | `lab` | `legacy_compat` |
| `history` | `trend` | `eval` | `legacy_compat` |
| `trends` | `trend` | `eval` | `legacy_compat` |
| `check-skills` | `validate-skills` | `hub` | `legacy_compat` |
| `traffic-converter` | `vcr` | `lab` | `legacy_compat` |
| `git-worktree` | `worktree` | `admin` | `legacy_compat` |

---

## 6. Bảng Mã Thoát Chuẩn (Exit Codes)

| Mã Thoát | Ý Nghĩa | Tình Huống Điển Hình |
| :--- | :--- | :--- |
| `0` | Thành công | Lệnh chạy hoàn tất; toàn bộ cổng chất lượng hoặc kiểm tra đều đạt. |
| `1` | Không đạt chất lượng / Lỗi thực thi | Phát hiện lỗi nghiêm trọng từ linter/gate, điểm mutation dưới ngưỡng hoặc quá trình chạy thất bại. |
| `2` | Lỗi cú pháp / Cấu hình | Sai tên lệnh hoặc cờ tham số, không tìm thấy tệp mục tiêu (`NO_ELIGIBLE_FILES`), cấu hình không hợp lệ hoặc thiếu gói Python mở rộng. |

---

## 7. Biến Môi Trường (Environment Variables)

| Biến | Giá Trị | Hành Vi |
| :--- | :--- | :--- |
| `SYNAPSE_LANG` | `en` \| `vi` | Ghi đè ngôn ngữ giao diện CLI cho phiên chạy hiện tại. |
| `SYNAPSE_OFFLINE` / `AGENT_QA_OFFLINE` | `1` \| `true` | Bật chế độ 100% offline air-gapped (tắt kiểm tra cập nhật mạng và gọi LLM ngoài). |
| `SYNAPSE_QUIET` | `1` | Ẩn banner không thiết yếu và gợi ý chuyển đổi bí danh. |
| `SYNAPSE_NON_INTERACTIVE` | `1` | Tắt toàn bộ hộp thoại/wizard tương tác (khuyên dùng trong CI). |
| `SYNAPSE_NO_ALIAS_HINT` | `1` | Tắt thông báo gợi ý trên stderr khi chạy bí danh `legacy_compat`. |
| `SYNAPSE_CONFIG_PATH` | `<path>` | Chỉ định đường dẫn tệp cấu hình lưu ngôn ngữ CLI. |
| `NO_COLOR` | bất kỳ | Tắt mã màu ANSI trên cả stdout và stderr (theo chuẩn no-color.org). |
| `FORCE_COLOR` | `1` \| `true` | Ép xuất mã màu ANSI ngay cả khi không chạy trên TTY. |
| `NO_UPDATE_NOTIFIER` | `1` \| `true` | Tắt kiểm tra cập nhật nền và thông báo phiên bản mới. |
