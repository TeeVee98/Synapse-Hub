## Quét bảo mật động DAST (OWASP Top 10, BOLA/IDOR & Headers)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Chạy kiểm thử bảo mật động (DAST) hoặc rà soát bảo mật ứng dụng web/API: OWASP Top 10, security headers, lỗ hổng phân quyền BOLA/IDOR và rò rỉ token/secret.
- **Phạm vi:** Nhóm `05-security-and-compliance` cho các môi trường staging/sandbox đã được cấp phép bằng văn bản.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không bao giờ chạy fuzzing hoặc tiêm payload tấn công vào production hay tên miền bên thứ 3 chưa được cho phép.
  - Không vượt qua hàng rào allowlist (`PentestScopeGuard`) và xác nhận phạm vi (`--confirm-pentest-scope`).
  - Không báo cáo lỗ hổng giả mà không có bằng chứng tái hiện rõ ràng.
- **Phân tách với kỹ năng lân cận:** `skillspector-security-guard` quét tĩnh skill/prompt/MCP; kỹ năng này thực hiện kiểm thử bảo mật động trên ứng dụng web/API.

### 3. Quy trình thực thi

#### Quy trình kiểm toán bảo mật 6 pha

1. **Pha 1 — Lập bản đồ bề mặt tấn công:** Khởi tạo sổ độ phủ bằng `tools/security/security_coverage_ledger.py` (`Surface × Boundary × Subsystem × Attack Class`).
2. **Pha 2 — Quét theo đợt (Wave 1→3):** Từ biên cốt lõi (auth/billing) tới tích hợp và edge case.
3. **Pha 3 — Xác minh ứng viên:** Chỉ xác nhận lỗ hổng khi chứng minh được ranh giới code bị phá vỡ và hậu quả truy cập trái phép.
4. **Pha 4 — Xuất phát hiện có cấu trúc:** Phân loại `confirmed`, `needs_validation` hoặc `rejected`.
5. **Pha 5–6 — Kiểm chứng sổ phủ & tổng hợp báo cáo** (`validate` và `summary`).

#### Các hạng mục phòng thủ OWASP Top 10 cốt lõi

| Nhóm OWASP | Nguy cơ | Cách kiểm tra tự động | Kỳ vọng bắt buộc |
| :--- | :--- | :--- | :--- |
| **A01: Broken Access Control** | BOLA / IDOR | Đổi token của User A vào URI tài nguyên của User B | Trả `403` hoặc `404` (tuyệt đối không `200`) |
| **A01: Broken Access Control** | Lỗi cấu hình CORS | Gửi `Origin` lạ kèm `Credentials: include` | Không phản chiếu origin lạ với `Credentials: true` |
| **A02: Cryptographic Failures** | Thiếu HSTS | Soi header trên endpoint HTTPS | Có `Strict-Transport-Security: max-age=...` |
| **A05: Security Misconfiguration** | Thiếu Security Headers | Quét thụ động mọi trang & API | Có `CSP`, `X-Frame-Options`, `X-Content-Type-Options: nosniff` |
| **A05: Security Misconfiguration** | Lộ stack trace | Fuzz input sai để kích hoạt lỗi | Không lộ `SQLException` hay raw stack trace |
| **A09: Logging & Secrets** | Rò rỉ dữ liệu nhạy cảm | Quét regex trên response và `localStorage` | 0 mật khẩu plaintext, API key hay private key |

#### Tách bạch Quét thụ động (Passive) & Quét chủ động (Active)
- **Passive (0 traffic):** Rà soát OpenAPI/Swagger để tìm endpoint ghi dữ liệu thiếu auth, đường dẫn admin hở, trường chuỗi không giới hạn (`agent-qa fuzz-api --mode passive`). Luôn chạy trước.
- **Active (có allowlist):** Chỉ chạy sau khi đã xử lý xong passive findings, khóa mục tiêu qua `synapse.config.json::security.allowed_pentest_hosts` (chặn cứng `prod.*`, `live.*`, `169.254.0.0/16`).
- **Thang mức độ:** `CRITICAL` (chặn CI ngay) → `HIGH` → `MEDIUM` → `LOW` → `INFO`. Endpoint lỗi kết nối ghi nhận `CONNECTION_ERROR`, tuyệt đối không đánh pass.

#### Lệnh CLI hỗ trợ ASVS, CVSS, Tuân thủ & SBOM
```bash
# Kiểm tra target allowlist trước khi quét active
python3 tools/security/pentest_scope_guard.py --validate-url https://staging-api.synapse.local --json

# Quét OWASP ASVS 4.0.3, tính điểm CVSS & kiểm tra tuân thủ (GDPR/PDPA/PCI-DSS)
agent-qa asvs --probe https://staging-api.synapse.local --level 1
agent-qa cvss "CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N"
agent-qa compliance

# Quét lỗ hổng dependency Python/NPM & xuất SBOM SPDX 2.3
python3 tools/security/security_scanner.py --strict --json
python3 tools/report/generate_sbom.py
```

#### Chuẩn hóa 2026 (OWASP Top 10:2025 & ASVS 5.0)
- Ánh xạ các phát hiện DAST theo **OWASP Top 10:2025** (Broken Access Control tiếp tục đứng #1 cùng các kiểm soát chuỗi cung ứng và sai cấu hình cloud-native hiện đại) và hệ thống yêu cầu kiểm định kỹ thuật đã đánh số lại của **OWASP ASVS 5.0**.

### 4. Tiêu chí nghiệm thu (DoD)

1. Báo cáo passive-only ghi rõ phạm vi tài liệu đã soát, phát hiện và các hạng mục runtime chưa kiểm thử (kèm lý do).
2. Mọi đợt quét active đều có xác thực allowlist và phạm vi cấp phép rõ ràng.
3. Rà soát dependency (`security_scanner.py --strict`) và che toàn bộ định danh nhạy cảm trong báo cáo.
4. Xuất kèm SPDX 2.3 SBOM khi phát hành hoặc kiểm toán gói bên thứ ba.

### 5. Bàn giao

- **Đầu ra:** Báo cáo kiểm toán DAST (Markdown/JSON/SARIF đã ẩn thông tin nhạy cảm) và hướng dẫn khắc phục.
- **Bước tiếp theo:** `quality-gatekeeper`.
