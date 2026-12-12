# Chính Sách Bảo Mật & Mô Hình Đe Dọa / Security Policy & Threat Model

[🇻🇳 Phiên Bản Tiếng Việt](#-phiên-bản-tiếng-việt) | [🇬🇧 English Edition](#-english-edition)

---

## 🇻🇳 Phiên Bản Tiếng Việt

> **Dự án:** Synapse Hub — Nền tảng Kỹ năng & Trí tuệ Kiểm thử Phần mềm Chuyên sâu cho AI Agent  
> **Tác giả & Chủ sở hữu bản quyền:** Thế Vị (@TeeVee98)  
> **Giấy phép:** Giấy phép mã nguồn mở MIT  

### 1. Các Phiên Bản Được Hỗ Trợ Bảo Mật

Chúng tôi tích cực theo dõi và phát hành các bản vá bảo mật cho các phiên bản sau:

| Phiên Bản | Tình Trạng Hỗ Trợ | Mức Độ Bảo Trì |
| :--- | :---: | :--- |
| `5.4.x` | ✅ | Bản phát hành ổn định hiện tại (Bảo trì chủ động & vá lỗi Zero-day) |
| `2.6.x` | ⚠️ | Chỉ hỗ trợ vá lỗi bảo mật nghiêm trọng |
| `< 2.6.0` | ❌ | Hết vòng đời hỗ trợ (Deprecated) |

### 2. Mô Hình Đe Dọa & Kiến Trúc Phòng Vệ

Synapse Hub hoạt động như một lớp hạ tầng trí tuệ dùng chung giữa máy lập trình viên, CI/CD pipeline và môi trường thực thi của các AI Agent (Google Antigravity, Cursor, Claude Code, GitHub Copilot, Windsurf). Hệ thống được trang bị các lớp phòng vệ nhiều tầng:

```mermaid
flowchart TD
    Attacker([Tác Nhân Đe Dọa / Tấn Công]) -->|Vector 1: Lệnh Độc Hại| LLM[Ngữ Cảnh LLM]
    Attacker -->|Vector 2: API / Web DOM Bị Đầu Độc| LiveExplorer[Trình Duyệt & Bộ Khám Phá Live]
    Attacker -->|Vector 3: Tiêm Lệnh CLI Phá Hoại| CLI[Công Cụ CLI & Scripts]
    Attacker -->|Vector 4: Rò Rỉ Dữ Liệu Thật| TargetDB[(Hệ Thống Đích / Database)]

    LLM -->|Quét bởi| SkillSpector["<b>skillspector.py</b><br/><i>71 Mẫu Lỗ Hổng & Tiêm Lệnh</i>"]
    LiveExplorer -->|Chặn bởi| SafetyFirewall["<b>safety_firewall.py</b><br/><i>Tường Lửa Chặn Thao Tác Bất Khả Hồi</i>"]
    CLI -->|Kiểm soát bởi| ParameterizedExecution["<b>Tuyệt đối không dùng shell=True</b><br/><i>Mảng tham số phân tách an toàn</i>"]
    TargetDB -->|Bảo vệ bởi| EnvironmentAllowlist["<b>Bộ Lọc Môi Trường Cho Phép</b><br/><i>Chặn đứng domain sản xuất</i>"]
```

#### Các Vector Tấn Công & Cơ Chế Phòng Ngự Tương Ứng

| Vector Tấn Công | Nguy Cơ Tiềm Ẩn | Lớp Phòng Ngự & Giải Pháp Tích Hợp |
| :--- | :--- | :--- |
| **Tiêm Lệnh Ngầm (Prompt Injection)** | AI bị chiếm quyền điều khiển qua nội dung trang web độc hại hoặc kịch bản giả mạo. | **`tools/core/skillspector.py` & Kỹ năng `skillspector-security-guard`:** Quét 71 mẫu vector lỗ hổng theo chuẩn NVIDIA SkillSpector để phát hiện tiêm lệnh, jailbreak và thao túng ngữ cảnh. |
| **Lệnh Trình Duyệt & CLI Phá Hoại** | AI vô tình thực thi các thao tác không thể đảo ngược (`rm -rf`, `DROP TABLE`, xóa dữ liệu hàng loạt). | **`tools/security/safety_firewall.py`:** Tường lửa chặn bắt hành động; tự động ngăn chặn các truy vấn xóa thiếu mệnh đề `WHERE` và các lệnh OS nguy hiểm. |
| **Ghi Đè Dữ Liệu Sản Xuất (Production Leak)** | Quá trình bắn payload hoặc fuzzing API vô tình nhắm vào server thật của khách hàng. | **Bộ Lọc Môi Trường Cho Phép (Allowlist Guard):** Tích hợp trong `tools/api/api_fuzzer.py` và `tools/context/trace_data_flow.py`. Chặn đứng mọi lệnh chạy nhắm vào domain không phải localhost/staging trừ khi có cờ xác nhận `SYNAPSE_ALLOW_PROD_FUZZ=1`. |
| **Lộ Lọt Thông Tin Bảo Mật (Credentials)** | Vô tình commit token, private key hoặc mật khẩu lên Git. | **Cổng DoD Gate 6 (`tools/core/verify_all.py`):** Tự động quét regex phát hiện token JWT, khóa AWS, SSH key và mật khẩu dạng văn bản thô trên toàn bộ mã nguồn trước khi push. |
| **Thực Thi Mã Trái Phép Qua Shell** | Lỗ hổng OS Command Injection do ghép chuỗi tham số không an toàn. | **Chính Sách Tuyệt Đối Không Dùng `shell=True`:** Mọi tiến trình subprocess đều sử dụng mảng tham số phân tách (`shlex.split()`). Không tồn tại bất kỳ lệnh `shell=True` nào trong các công cụ `tools/**/*.py`. |
| **Mất Mát Mã Nguồn Khi Đột Biến AST** | Quá trình tiêm mutant bị ngắt quãng làm hỏng file test gốc. | **Cơ Chế Sao Lưu & Phục Hồi Nguyên Tử (Atomic Rollback):** `tools/lint/micro_mutator.py` bọc toàn bộ thao tác trong khối `try/finally` kèm băm md5 để bảo đảm khôi phục 100% file gốc sau khi test xong. |
| **Mạo Danh Tác Giả & Phát Hành Biến Thể Độc Hại** | Kẻ xấu xóa thông báo bản quyền để phát hành bản dựng có cài mã độc. | **Tiền Kiểm Tra Toàn Vẹn Tác Quyền (`tools/core/author_integrity.py`):** Kiểm tra chữ ký số băm SHA-256 chạy ngầm (Pre-flight Integrity Guard) bảo vệ bản quyền tác giả **Thế Vị (@TeeVee98)** theo chuẩn giấy phép MIT trước khi thực thi các Cổng DoD. |

### 3. Quy Trình Báo Cáo Lỗ Hổng Bảo Mật

Chúng tôi trân trọng các đóng góp từ cộng đồng nghiên cứu bảo mật và xử lý mọi báo cáo với mức độ ưu tiên cao nhất.

#### Kênh Tiếp Nhận
- **Kênh Báo Cáo Riêng Tư:** Gửi trực tiếp qua [GitHub Private Vulnerability Reporting](https://github.com/TeeVee98/Synapse-Hub/security/advisories/new).
- **Email Trực Tiếp:** Liên hệ tác giả dự án qua địa chỉ `vpham295998@gmail.com` với tiêu đề `[SECURITY VULNERABILITY] Synapse-Hub`.

#### Cam Kết Thời Gian Phản Hồi (SLA)
- **Xác Nhận Tiếp Nhận:** Trong vòng **24 giờ**.
- **Đánh Giá & Phân Cấp Mức Độ:** Trong vòng **48 giờ**.
- **Phát Hành Bản Vá & Công Bố:** Trong vòng **14 ngày làm việc** (với các lỗ hổng Zero-day đặc biệt nghiêm trọng sẽ xử lý trong vòng 72 giờ).

### 4. Minh Bạch Kết Nối Ngoại Vi & Cách Ly Môi Trường (Air-Gapped Policy)

Lõi phân tích tĩnh, AST linter và 11 Quality Gates của Synapse Hub vận hành theo nguyên lý **Offline-First Core / Zero Unsolicited Telemetry**: không thu thập dữ liệu ngầm, không gửi mã nguồn lên máy chủ bên thứ ba khi không có lệnh tường minh của người dùng. Toàn bộ các điểm có khả năng gọi mạng trong `tools/` được phân loại minh bạch như sau:

| Nhóm Điểm Gọi Mạng | Module Liên Quan | Mục Đích | Cơ Chế Cách Ly & Kiểm Soát |
| :--- | :--- | :--- | :--- |
| **Kiểm tra phiên bản định kỳ (Opt-Out)** | `tools/lint/update_sentinel.py` | Kiểm tra phiên bản mới từ NPM Registry / GitHub Raw. | Cache cục bộ 24h; **tự động tắt hoàn toàn** trên CI (`CI=true` / `GITHUB_ACTIONS=true`); tắt tức thì qua `--offline` hoặc `AGENT_QA_OFFLINE=1` / `SYNAPSE_OFFLINE=1`. |
| **Tích hợp ALM, Jira, TMS & Cảnh báo (Opt-In)** | `tools/contrib/jira_sync.py`, `tools/contrib/tms_sync_bridge.py`, `tools/alm/alm_bridge.py`, `tools/core/telegram_bot.py`, `tools/core/observability_query.py` | Đồng bộ defect/test case lên Jira, TestRail/Xray/ALM, truy vấn telemetry hoặc gửi thông báo Telegram. | Chỉ chạy khi người dùng chủ động gọi lệnh tương ứng và cung cấp endpoint + token qua biến môi trường. |
| **Phát hành & Đồng bộ Danh mục Model (Opt-In)** | `tools/core/hub_publisher.py`, `tools/core/model_registry.py`, `tools/orchestration/multi_model_gateway.py`, `tools/orchestration/qa_task_scheduler.py` | Phát hành gói, đồng bộ danh mục model hoặc gọi API LLM/local Ollama theo cấu hình người dùng. | Không tự kích hoạt trong luồng lint/verify chuẩn; yêu cầu cờ thực thi tường minh hoặc khóa API do người dùng cấp. |
| **Kiểm thử AUT, Bảo mật & Khả năng truy cập (Opt-In)** | `tools/core/check_env.py`, `tools/core/db_sandbox.py`, `tools/core/skillspector.py`, `tools/security/asvs_auditor.py`, `tools/security/pentest_scope_guard.py`, `tools/security/ssrf_connection_guard.py`, `tools/contrib/wcag_audit.py`, `tools/contrib/vpat_exporter.py` | Kiểm tra `BASE_URL`, kiểm toán ASVS/WCAG/VPAT hoặc kiểm tra scope SSRF/pentest trên URL staging do người dùng chỉ định. | Bị chặn mặc định với domain production (`Environment Allowlist Guard` & `SSRFConnectionGuard`); hỗ trợ `SYNAPSE_API_OFFLINE=1`. |
| **Giao thức Cục bộ (Local Loopback / Stdio)** | `tools/mcp/mcp_server.py`, `tools/mcp/qa_lsp_server.py` | Máy chủ MCP/LSP cục bộ giao tiếp với IDE trên cùng máy. | Chỉ giao tiếp qua `stdio` / loopback nội bộ, không phát sinh egress ra Internet. |

---

## 🇬🇧 English Edition

> **Project:** Synapse Hub — Decoupled Enterprise AI Agent QA & Automation Hub  
> **Author & Copyright Holder:** Thế Vị (@TeeVee98)  
> **License:** MIT License  

### 1. Supported Versions

We actively support and release security patches for the following versions:

| Version | Supported | Security Maintenance Status |
| :--- | :---: | :--- |
| `5.4.x` | ✅ | Current Stable Release (Active Maintenance & Zero-Day Patching) |
| `2.6.x` | ⚠️ | Critical Security Fixes Only |
| `< 2.6.0` | ❌ | End of Life (Deprecated) |

### 2. Threat Model & Security Architecture

Synapse Hub operates as a decoupled shared intelligence core across host systems, CI/CD runners, and AI agent sandboxes (Google Antigravity, Cursor, Claude Code, GitHub Copilot, Windsurf). The following threat matrix outlines our primary attack vectors, impact boundaries, and built-in defenses.

```mermaid
flowchart TD
    Attacker([Adversarial Threat Actor]) -->|Vector 1: Malicious Prompt| LLM[LLM Context Window]
    Attacker -->|Vector 2: Poisoned API / Web DOM| LiveExplorer[Live Explorer & Browser Runner]
    Attacker -->|Vector 3: Destructive Command Injection| CLI[CLI Tools & Runner Scripts]
    Attacker -->|Vector 4: Production Data Leak| TargetDB[(Target System / Database)]

    LLM -->|Scanned by| SkillSpector["<b>skillspector.py</b><br/><i>71 CVE & Prompt Injection Vectors</i>"]
    LiveExplorer -->|Enforced by| SafetyFirewall["<b>safety_firewall.py</b><br/><i>Irreversible Action Firewall</i>"]
    CLI -->|Filtered by| ParameterizedExecution["<b>No shell=True</b><br/><i>Strict Parameter List & shlex</i>"]
    TargetDB -->|Guarded by| EnvironmentAllowlist["<b>Environment Allowlist Guard</b><br/><i>Blocks non-staging endpoints</i>"]
```

#### Attack Vectors & Mitigations

| Threat Vector | Potential Impact | Defensive Layer & Built-in Mitigation |
| :--- | :--- | :--- |
| **Prompt Injection & Indirect Jailbreaks** | LLM hijacking via poisoned web pages or untrusted user stories. | **`tools/core/skillspector.py` + `skillspector-security-guard`:** 71 detection rules modeled after NVIDIA SkillSpector, scanning for prompt injection, jailbreaks, and cross-session instruction manipulation. |
| **Destructive Browser & CLI Commands** | Agent executing irreversible operations (`rm -rf`, `DROP TABLE`, destructive API calls). | **`tools/security/safety_firewall.py`:** Intercepts browser actions and CLI calls; blocks drop/truncate/delete queries without `WHERE` clauses and destructive OS commands. |
| **Accidental Production Data Mutation** | Fuzzing or test data injection corrupting live production databases. | **Environment Allowlist Guard:** Embedded in `tools/api/api_fuzzer.py` and `tools/context/trace_data_flow.py`. Prohibits execution against non-staging/non-localhost domains unless explicitly confirmed via `SYNAPSE_ALLOW_PROD_FUZZ=1`. |
| **Credential & Secret Leakage** | Committing bearer tokens, private keys, or passwords to git repositories. | **DoD Gate 6 (`tools/core/verify_all.py`):** Pre-commit and pre-push regex scans detect JWTs, AWS keys, private SSH keys, and plaintext passwords across the entire codebase. |
| **Arbitrary Code Execution via CLI Shells** | OS command injection via unescaped string concatenation. | **Zero `shell=True` Policy:** All subprocess invocations use structured parameter lists or `shlex.split()`. Zero instances of raw `shell=True` exist in `tools/**/*.py`. |
| **Source File Corruption via AST Mutators** | Incomplete micro-mutation runs leaving mutated test scripts in place. | **Atomic Backup & Rollback (`.synapse_mutator_bak`):** `tools/lint/micro_mutator.py` wraps file modifications in `try/finally` blocks with cryptographic md5 verification and atomic restoration. |
| **Author Attribution Tampering & Anti-Piracy** | Stripping license notices or falsifying authorship to distribute backdoored variants. | **Pre-flight Engine Integrity Guard (`tools/core/author_integrity.py`):** Cryptographic SHA-256 integrity check and mandatory MIT license provenance verification for Thế Vị (@TeeVee98) executed silently before running DoD Quality Gates. |

### 3. Reporting a Vulnerability

We appreciate the responsible security research community and treat all vulnerability reports with the highest priority.

#### 3.1 Reporting Channel
- **Private Vulnerability Reporting:** Submit details via [GitHub Private Vulnerability Reporting](https://github.com/TeeVee98/Synapse-Hub/security/advisories/new).
- **Direct Security Contact:** Reach out directly to the primary maintainer at `vpham295998@gmail.com` with the subject tag `[SECURITY VULNERABILITY] Synapse-Hub`.

#### 3.2 Submission Guidelines
Please include:
1. Description of the vulnerability and its potential impact.
2. Step-by-step reproduction steps or Proof of Concept (PoC).
3. Affected components, tools, or skills.
4. Any proposed remediations.

#### 3.3 SLA Commitments
- **Initial Acknowledgment:** Within **24 hours**.
- **Triage & Severity Assessment:** Within **48 hours**.
- **Remediation & Coordinated Disclosure:** Within **14 business days** (critical zero-days remediated within 72 hours).

### 4. Outbound Network Transparency & Air-Gapped Policy

Synapse Hub's core static analysis, AST linters, and 11 Quality Gates follow an **Offline-First Core / Zero Unsolicited Telemetry** architecture: no background usage telemetry is collected, and source code never leaves the local machine without an explicit user-invoked command. All outbound-capable modules in `tools/` are inventoried below (last audited: `2026-12-12`):

| Outbound Category | Modules | Purpose | Air-Gapped Isolation & Bypass Controls |
| :--- | :--- | :--- | :--- |
| **Periodic Version Check (Opt-Out)** | `tools/lint/update_sentinel.py` | Non-intrusive release version check against NPM Registry / GitHub Raw. | 24-hour local cache; **automatically bypassed** in CI (`CI=true` / `GITHUB_ACTIONS=true`); manually disabled via `--offline`, `AGENT_QA_OFFLINE=1`, or `SYNAPSE_OFFLINE=1`. |
| **ALM, Issue Tracker & Alert Bridges (Opt-In)** | `tools/contrib/jira_sync.py`, `tools/contrib/tms_sync_bridge.py`, `tools/alm/alm_bridge.py`, `tools/core/telegram_bot.py`, `tools/core/observability_query.py` | Sync defects/test suites to Jira/TMS/ALM, query observability backends, or dispatch Telegram alerts. | Invoked only on explicit user subcommands with operator-supplied endpoints and environment credentials. |
| **Release Publishing & LLM Gateway (Opt-In)** | `tools/core/hub_publisher.py`, `tools/core/model_registry.py`, `tools/orchestration/multi_model_gateway.py`, `tools/orchestration/qa_task_scheduler.py` | Package release publishing, live model-catalog sync, or operator-configured LLM / local Ollama requests. | Never invoked by default lint/verify runs; requires explicit CLI invocation and operator API credentials or `SYNAPSE_LOCAL_LLM_URL`. |
| **AUT Probing, Security & Accessibility Audits (Opt-In)** | `tools/core/check_env.py`, `tools/core/db_sandbox.py`, `tools/core/skillspector.py`, `tools/security/asvs_auditor.py`, `tools/security/pentest_scope_guard.py`, `tools/security/ssrf_connection_guard.py`, `tools/contrib/wcag_audit.py`, `tools/contrib/vpat_exporter.py` | Probe user-configured `BASE_URL`, run ASVS/WCAG/VPAT checks, or validate pentest/SSRF scope against staging URLs. | Enforced fail-closed by `PentestScopeGuard` & `SSRFConnectionGuard`; respects `SYNAPSE_API_OFFLINE=1`. |
| **Local IDE Protocol Servers (Loopback / Stdio Only)** | `tools/mcp/mcp_server.py`, `tools/mcp/qa_lsp_server.py` | Local MCP JSON-RPC 2.0 and LSP bridges for host IDEs. | Local `stdio`/loopback IPC only; zero external internet egress. |
