# Chính sách bảo mật & Mô hình đe dọa / Security Policy & Threat Model

[Tiếng Việt](#tiếng-việt) · [English](#english)

---

## Tiếng Việt

> **Dự án:** Synapse Hub — Nền tảng QA Agentic, kỹ năng kiểm thử và cổng kiểm định chất lượng  
> **Tác giả & Chủ sở hữu bản quyền:** Thế Vị (@TeeVee98)  
> **Giấy phép:** MIT License

### 1. Các phiên bản được hỗ trợ bảo mật

Chúng tôi theo dõi và phát hành bản vá bảo mật cho các nhánh phiên bản sau:

| Phiên bản | Hỗ trợ | Tình trạng bảo trì |
| :--- | :---: | :--- |
| `5.6.x` | ✅ | Bản ổn định hiện tại (bảo trì chủ động & vá lỗ hổng Zero-day) |
| `< 5.5.0` | ❌ | Ngừng hỗ trợ (vui lòng nâng cấp lên `5.5.x`) |

### 2. Mô hình đe dọa & kiến trúc phòng vệ

Synapse Hub chạy giữa máy lập trình viên, CI/CD pipeline và môi trường thực thi của AI Agent (Antigravity, Cursor, Claude Code, GitHub Copilot, Windsurf). Hệ thống áp dụng các lớp phòng vệ nhiều tầng:

```mermaid
flowchart TD
    Attacker([Tác nhân tấn công]) -->|Vector 1: Prompt độc hại| LLM[Ngữ cảnh LLM]
    Attacker -->|Vector 2: API / DOM bị đầu độc| LiveExplorer[Trình duyệt & Live Explorer]
    Attacker -->|Vector 3: Tiêm lệnh CLI| CLI[Công cụ CLI & Scripts]
    Attacker -->|Vector 4: Rò rỉ dữ liệu thật| TargetDB[(Hệ thống đích / Database)]

    LLM -->|Quét bởi| SkillSpector["skillspector.py<br/>71 mẫu lỗ hổng & tiêm lệnh"]
    LiveExplorer -->|Chặn bởi| SafetyFirewall["safety_firewall.py<br/>Chặn thao tác bất khả hồi"]
    CLI -->|Kiểm soát bởi| ParameterizedExecution["Không dùng shell=True<br/>Mảng tham số phân tách"]
    TargetDB -->|Bảo vệ bởi| EnvironmentAllowlist["Allowlist môi trường<br/>Chặn domain production"]
```

#### Các vector tấn công & cơ chế phòng vệ

| Vector tấn công | Nguy cơ tiềm ẩn | Lớp phòng vệ tích hợp |
| :--- | :--- | :--- |
| **Tiêm lệnh ngầm (Prompt Injection)** | AI bị chiếm quyền điều khiển qua trang web độc hại hoặc tài liệu giả mạo. | **`tools/core/skillspector.py` & `skillspector-security-guard`:** Quét 71 mẫu lỗ hổng theo chuẩn NVIDIA SkillSpector để phát hiện tiêm lệnh, jailbreak và thao túng ngữ cảnh. |
| **Lệnh trình duyệt & CLI phá hoại** | AI vô tình chạy thao tác không thể hoàn tác (`rm -rf`, `DROP TABLE`, xóa hàng loạt). | **`tools/security/safety_firewall.py`:** Chặn lệnh xóa thiếu `WHERE` và các lệnh OS phá hoại trước khi thực thi. |
| **Ghi đè dữ liệu production** | Fuzzing API hoặc tạo dữ liệu test nhắm nhầm vào server production. | **Allowlist môi trường:** Tích hợp trong `tools/api/api_fuzzer.py` và `tools/context/trace_data_flow.py`; chặn mọi domain ngoài localhost/staging trừ khi có cờ tường minh `SYNAPSE_ALLOW_PROD_FUZZ=1`. |
| **Rò rỉ credential & secret** | Vô tình commit token, private key hoặc mật khẩu dạng plaintext lên Git. | **Gate 6 (`tools/core/verify_all.py`):** Quét regex phát hiện JWT, khóa AWS, SSH key và mật khẩu plaintext ở pre-commit và CI. |
| **OS Command Injection qua shell** | Thực thi mã trái phép do ghép chuỗi tham số shell. | **Chính sách không dùng `shell=True`:** Mọi tiến trình subprocess truyền mảng tham số (`shlex.split()`); không có `shell=True` trong `tools/**/*.py`. |
| **Tấn công chuỗi cung ứng (Supply Chain)** | Gói phụ thuộc bị tráo mã độc hoặc chứa CVE đã biết. | **Hermetic Lockfile & SAST:** 100% gói trong `requirements.lock` được pin SHA-256 đa nền tảng (`--require-hashes`), `Dockerfile` pin phiên bản `apt-get`, và CI chạy `pip-audit` + `Bandit` bắt buộc. |
| **Hỏng mã nguồn khi chạy AST mutator** | Quá trình đột biến bị ngắt giữa chừng làm hỏng file test gốc. | **Atomic Rollback:** `tools/lint/micro_mutator.py` bọc thao tác trong `try/finally` kèm kiểm tra băm để khôi phục 100% file gốc. |
| **Xóa bản quyền & phát hành bản dựng giả mạo** | Kẻ xấu gỡ thông báo bản quyền để phát tán bản dựng cài mã độc. | **Pre-flight Integrity Guard (`tools/core/author_integrity.py`):** Kiểm tra toàn vẹn bản quyền tác giả **Thế Vị (@TeeVee98)** và giấy phép MIT trước khi chạy các cổng DoD. |

### 3. Quy trình báo cáo lỗ hổng bảo mật

Chúng tôi trân trọng mọi báo cáo từ cộng đồng nghiên cứu bảo mật và xử lý theo mức ưu tiên cao nhất.

#### Kênh tiếp nhận
- **Báo cáo riêng tư trên GitHub:** [GitHub Private Vulnerability Reporting](https://github.com/TeeVee98/Synapse-Hub/security/advisories/new).
- **Email trực tiếp:** `vpham295998@gmail.com` với tiêu đề `[SECURITY VULNERABILITY] Synapse-Hub`.

#### Cam kết thời gian phản hồi (SLA)
- **Xác nhận tiếp nhận:** Trong vòng **24 giờ**.
- **Đánh giá & phân loại mức độ:** Trong vòng **48 giờ**.
- **Phát hành bản vá & công bố phối hợp:** Trong vòng **14 ngày làm việc** (lỗ hổng Zero-day nghiêm trọng xử lý trong vòng 72 giờ).

### 4. Minh bạch kết nối mạng & chính sách Air-Gapped

Lõi phân tích tĩnh, AST linter và 11 cổng DoD vận hành theo nguyên lý **Offline-First Core / Zero Unsolicited Telemetry**: không thu thập telemetry ngầm, không gửi mã nguồn ra ngoài khi không có lệnh tường minh từ người dùng. Danh mục các module có thể gọi mạng trong `tools/`:

| Nhóm kết nối | Module liên quan | Mục đích | Cơ chế cách ly & kiểm soát |
| :--- | :--- | :--- | :--- |
| **Kiểm tra phiên bản (Opt-Out)** | `tools/lint/update_sentinel.py` | Kiểm tra phiên bản mới từ NPM Registry / GitHub Raw. | Cache cục bộ 24h; **tự động tắt** trên CI (`CI=true` / `GITHUB_ACTIONS=true`); tắt thủ công qua `--offline`, `AGENT_QA_OFFLINE=1` hoặc `SYNAPSE_OFFLINE=1`. |
| **Tích hợp ALM, Jira, TMS & cảnh báo (Opt-In)** | `tools/contrib/jira_sync.py`, `tools/contrib/tms_sync_bridge.py`, `tools/alm/alm_bridge.py`, `tools/core/telegram_bot.py`, `tools/core/observability_query.py` | Đồng bộ defect/test case lên Jira, TestRail/Xray/ALM, truy vấn telemetry hoặc gửi thông báo Telegram. | Chỉ chạy khi người dùng chủ động gọi lệnh và cung cấp endpoint + token qua biến môi trường. |
| **Phát hành & đồng bộ model (Opt-In)** | `tools/core/hub_publisher.py`, `tools/core/model_registry.py`, `tools/orchestration/multi_model_gateway.py`, `tools/orchestration/qa_task_scheduler.py` | Phát hành gói, đồng bộ danh mục model hoặc gọi LLM/Ollama theo cấu hình người dùng. | Không chạy trong luồng lint/verify mặc định; cần cờ tường minh và khóa API do người dùng cung cấp. |
| **Kiểm thử AUT, bảo mật & WCAG (Opt-In)** | `tools/core/check_env.py`, `tools/core/db_sandbox.py`, `tools/core/skillspector.py`, `tools/security/asvs_auditor.py`, `tools/security/pentest_scope_guard.py`, `tools/security/ssrf_connection_guard.py`, `tools/contrib/wcag_audit.py`, `tools/contrib/vpat_exporter.py` | Kiểm tra `BASE_URL`, kiểm toán ASVS/WCAG/VPAT hoặc kiểm tra scope SSRF/pentest trên URL staging. | Chặn mặc định domain production (`Environment Allowlist Guard` & `SSRFConnectionGuard`); hỗ trợ `SYNAPSE_API_OFFLINE=1`. |
| **Giao thức cục bộ (Loopback / Stdio)** | `tools/mcp/mcp_server.py`, `tools/mcp/qa_lsp_server.py` | Máy chủ MCP/LSP cục bộ giao tiếp với IDE trên cùng máy. | Chỉ giao tiếp qua `stdio` / loopback nội bộ, không phát sinh egress ra Internet. |

---

## English

> **Project:** Synapse Hub — Agentic QA Engineering Hub, Skills & Quality Gates  
> **Author & Copyright Holder:** Thế Vị (@TeeVee98)  
> **License:** MIT License

### 1. Supported versions

We actively maintain and release security fixes for the following release line:

| Version | Supported | Security maintenance status |
| :--- | :---: | :--- |
| `5.6.x` | ✅ | Current stable release (active maintenance & zero-day patching) |
| `< 5.5.0` | ❌ | End of life (please upgrade to `5.5.x`) |

### 2. Threat model & defense-in-depth architecture

Synapse Hub operates across developer workstations, CI/CD runners, and AI agent environments (Antigravity, Cursor, Claude Code, GitHub Copilot, Windsurf). Primary attack vectors and built-in mitigations:

```mermaid
flowchart TD
    Attacker([Threat Actor]) -->|Vector 1: Malicious Prompt| LLM[LLM Context Window]
    Attacker -->|Vector 2: Poisoned API / DOM| LiveExplorer[Browser & Live Explorer]
    Attacker -->|Vector 3: Destructive CLI Injection| CLI[CLI Tools & Scripts]
    Attacker -->|Vector 4: Production Data Leak| TargetDB[(Target System / Database)]

    LLM -->|Scanned by| SkillSpector["skillspector.py<br/>71 CVE & Prompt Injection Rules"]
    LiveExplorer -->|Enforced by| SafetyFirewall["safety_firewall.py<br/>Irreversible Action Firewall"]
    CLI -->|Filtered by| ParameterizedExecution["No shell=True<br/>Strict Argument Lists & shlex"]
    TargetDB -->|Guarded by| EnvironmentAllowlist["Environment Allowlist Guard<br/>Blocks non-staging endpoints"]
```

#### Attack vectors & mitigations

| Threat vector | Potential impact | Built-in defensive layer |
| :--- | :--- | :--- |
| **Prompt Injection & Indirect Jailbreaks** | LLM hijacking via poisoned web pages or untrusted specs. | **`tools/core/skillspector.py` + `skillspector-security-guard`:** 71 detection rules modeled after NVIDIA SkillSpector for prompt injection, jailbreaks, and instruction manipulation. |
| **Destructive Browser & CLI Commands** | Agent executing irreversible operations (`rm -rf`, `DROP TABLE`, bulk deletes). | **`tools/security/safety_firewall.py`:** Intercepts browser actions and CLI calls; blocks destructive OS commands and `DELETE`/`DROP` queries without `WHERE`. |
| **Accidental Production Mutation** | Fuzzing or test seeding targeting live production systems. | **Environment Allowlist Guard:** Built into `tools/api/api_fuzzer.py` and `tools/context/trace_data_flow.py`; blocks non-localhost/non-staging domains unless explicitly enabled via `SYNAPSE_ALLOW_PROD_FUZZ=1`. |
| **Credential & Secret Leakage** | Committing bearer tokens, private keys, or plaintext passwords. | **DoD Gate 6 (`tools/core/verify_all.py`):** Pre-commit and CI regex scans catch JWTs, AWS keys, SSH private keys, and plaintext passwords. |
| **OS Command Injection** | Arbitrary shell execution via unescaped string interpolation. | **Zero `shell=True` policy:** All subprocess calls use explicit argument lists or `shlex.split()`. Zero `shell=True` calls exist in `tools/**/*.py`. |
| **Supply-Chain & Dependency Tampering** | Compromised packages or known CVEs entering builds. | **Hermetic Lockfile & SAST:** All packages in `requirements.lock` are pinned with multi-platform SHA-256 digests (`--require-hashes`), `Dockerfile` pins `apt-get` versions, and CI runs `pip-audit` + `Bandit`. |
| **Source File Corruption During Mutation** | Aborted mutation runs leaving broken test files on disk. | **Atomic Backup & Rollback:** `tools/lint/micro_mutator.py` wraps file edits in `try/finally` with hash verification to restore originals cleanly. |
| **Author Attribution Tampering** | Stripping license notices to distribute backdoored forks. | **Pre-flight Integrity Guard (`tools/core/author_integrity.py`):** Verifies MIT license attribution for Thế Vị (@TeeVee98) before running DoD Quality Gates. |

### 3. Reporting a vulnerability

#### 3.1 Reporting channels
- **Private Vulnerability Reporting:** [GitHub Private Vulnerability Reporting](https://github.com/TeeVee98/Synapse-Hub/security/advisories/new).
- **Direct Security Contact:** `vpham295998@gmail.com` with subject `[SECURITY VULNERABILITY] Synapse-Hub`.

#### 3.2 What to include
1. Description of the vulnerability and its potential impact.
2. Reproduction steps or Proof of Concept (PoC).
3. Affected components, tools, or skills.
4. Any suggested remediation.

#### 3.3 SLA commitments
- **Initial acknowledgment:** Within **24 hours**.
- **Triage & severity assessment:** Within **48 hours**.
- **Remediation & coordinated disclosure:** Within **14 business days** (critical zero-days within 72 hours).

### 4. Outbound network transparency & air-gapped policy

Synapse Hub's core static analysis, AST linters, and 11 Quality Gates follow an **Offline-First Core / Zero Unsolicited Telemetry** design: no background telemetry is collected, and source code never leaves the host without an explicit user-invoked command. All outbound-capable modules in `tools/` (last audited: `2026-12-12`):

| Outbound category | Modules | Purpose | Air-gapped isolation & controls |
| :--- | :--- | :--- | :--- |
| **Periodic Version Check (Opt-Out)** | `tools/lint/update_sentinel.py` | Non-intrusive release version check against NPM Registry / GitHub Raw. | 24-hour local cache; **automatically bypassed** in CI (`CI=true` / `GITHUB_ACTIONS=true`); manually disabled via `--offline`, `AGENT_QA_OFFLINE=1`, or `SYNAPSE_OFFLINE=1`. |
| **ALM, Issue Tracker & Alert Bridges (Opt-In)** | `tools/contrib/jira_sync.py`, `tools/contrib/tms_sync_bridge.py`, `tools/alm/alm_bridge.py`, `tools/core/telegram_bot.py`, `tools/core/observability_query.py` | Sync defects/test suites to Jira/TMS/ALM, query observability backends, or dispatch Telegram alerts. | Invoked only on explicit user subcommands with operator-supplied endpoints and environment credentials. |
| **Release Publishing & LLM Gateway (Opt-In)** | `tools/core/hub_publisher.py`, `tools/core/model_registry.py`, `tools/orchestration/multi_model_gateway.py`, `tools/orchestration/qa_task_scheduler.py` | Package release publishing, live model-catalog sync, or operator-configured LLM / local Ollama requests. | Never invoked by default lint/verify runs; requires explicit CLI invocation and operator credentials or `SYNAPSE_LOCAL_LLM_URL`. |
| **AUT Probing, Security & Accessibility Audits (Opt-In)** | `tools/core/check_env.py`, `tools/core/db_sandbox.py`, `tools/core/skillspector.py`, `tools/security/asvs_auditor.py`, `tools/security/pentest_scope_guard.py`, `tools/security/ssrf_connection_guard.py`, `tools/contrib/wcag_audit.py`, `tools/contrib/vpat_exporter.py` | Probe user-configured `BASE_URL`, run ASVS/WCAG/VPAT checks, or validate pentest/SSRF scope against staging URLs. | Enforced fail-closed by `PentestScopeGuard` & `SSRFConnectionGuard`; respects `SYNAPSE_API_OFFLINE=1`. |
| **Local IDE Protocol Servers (Loopback / Stdio Only)** | `tools/mcp/mcp_server.py`, `tools/mcp/qa_lsp_server.py` | Local MCP JSON-RPC 2.0 and LSP bridges for host IDEs. | Local `stdio`/loopback IPC only; zero external internet egress. |
