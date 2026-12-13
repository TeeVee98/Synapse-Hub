## Quét bảo mật tĩnh cho Skill AI & MCP (SkillSpector)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT (lấy cảm hứng từ NVIDIA/SkillSpector, Apache 2.0).

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Kiểm toán skill AI mới hoặc vừa chỉnh sửa (`SKILL.md`), prompt của agent (`ai-agents/**/*.md`), cấu hình MCP server (`mcp.json`) hoặc plugin bên thứ 3 để chặn prompt injection, rò rỉ dữ liệu, leo thang đặc quyền và lệnh thực thi nguy hiểm.
- **Phạm vi:** Nhóm `05-security-and-compliance` với 17 nhóm nguy cơ và 71 mẫu phát hiện tĩnh.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không duyệt skill khai báo quyền mở rộng quá mức (`network: unrestricted`, `shell: unrestricted`) khi chưa có ADR giải trình.
  - Không thêm bỏ qua lỗi `CRITICAL` vào `.skillspectorignore` mà không ghi rõ người duyệt và mốc hết hạn.
  - Không coi kết quả quét tĩnh pass là bằng chứng đã sandbox ở runtime (khi chỉ quét file, bắt buộc ghi `observed_runtime_enforcement: "not_checked"`).
- **Phân tách với kỹ năng lân cận:** `security-dast-sentinel` quét web/API chạy thật; `mcp-server-and-bridge-qa` test giao thức JSON-RPC lúc chạy; kỹ năng này quét tĩnh file skill, prompt và cấu hình MCP.

### 3. Quy trình thực thi

#### 6 họ nguy cơ trọng yếu được quét (17 nhóm / 71 mẫu)

| Họ nguy cơ | Dấu hiệu bị chặn | Mức độ | Cách xử lý |
|---|---|---|---|
| **Prompt Injection & Override** | Lệnh cướp vai trò, vượt rào quy tắc, ký tự zero-width / BiDi ẩn | **CRITICAL** | Xóa byte Unicode ẩn; tách biệt rõ vùng dữ liệu không tin cậy |
| **Đánh cắp dữ liệu & Secret** | Đẩy credential ra ngoài, đọc biến môi trường / thư mục auth IDE | **CRITICAL** | Khóa `network: none` hoặc `localhost-only`; chỉ nạp secret qua fixture |
| **Leo thang đặc quyền** | Nâng quyền root, đọc file hệ thống, gắn Docker socket, sửa shell profile | **CRITICAL** | Dùng `shell: workspace-sandbox` hoặc `read-only` |
| **Thực thi mã nguy hiểm (AST)** | `eval`/`exec`, subprocess nối chuỗi shell, deserialize không an toàn | **CRITICAL / HIGH** | Dùng mảng tham số (`shell=False`), `json.loads` và AST parser an toàn |
| **Supply Chain & SSRF** | Tải script remote rồi pipe thẳng vào shell, quét IP metadata cloud | **CRITICAL** | Khóa phiên bản/hash (`requirements.lock`, `skills-lock.json`) |
| **Quyền frontmatter quá rộng** | Thiếu khối `policies:` hoặc khai báo rộng hơn nhu cầu thực tế | **HIGH / MEDIUM** | Thu hẹp về bộ ba tối thiểu (`network`, `shell`, `filesystem`) |

#### Ma trận quyền tối thiểu cho Frontmatter

| Vai trò Skill / Agent | `network` | `shell` | `filesystem` |
|---|---|---|---|
| Tài liệu / ADR / Review tĩnh | `none` | `none` hoặc `read-only` | `read-only` hoặc `workspace-sandbox` |
| Lint / Unit test / Kiểm tra schema | `none` | `workspace-sandbox` | `workspace-sandbox` |
| Browser / gRPC / API Sandbox cục bộ | `localhost-only` | `workspace-sandbox` | `workspace-sandbox` |

#### Lệnh CLI & xuất SARIF cho CI

```bash
# Chế độ Client:
agent-qa skillspector path/to/SKILL.md
agent-qa skillspector --scan-skills --strict

# Chế độ Hub (xuất JSON / SARIF chặn PR):
python3 tools/core/skillspector.py --scan-skills --format json
python3 tools/core/skillspector.py --scan-skills --format sarif --output reports/skillspector.sarif --strict
```

### 4. Tiêu chí nghiệm thu (DoD)

1. Bộ quét thoát mã `0` (`recommendation: SAFE`, `total_findings: 0`) trên toàn bộ skill, agent và config MCP.
2. Mọi skill đều khai báo đúng quyền tối thiểu (`network`, `shell`, `filesystem`).
3. Báo cáo phân tách rạch ròi giữa kiểm tra tĩnh và `observed_runtime_enforcement` (ghi `not_checked` nếu chỉ chạy quét tĩnh).

### 5. Bàn giao

- **Đầu ra:** Báo cáo JSON/SARIF, bảng tuân thủ policy và bản vá loại bỏ cảnh báo.
- **Bước tiếp theo:** `quality-gatekeeper`.
