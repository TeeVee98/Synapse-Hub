# Hướng Dẫn Cấu Hình Model Context Protocol (MCP) Server — Synapse Hub

> **Tác giả & Bản quyền MIT:** Synapse Hub là phần mềm mã nguồn mở được phát triển bởi **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) theo giấy phép MIT.

---

## 1. Giới Thiệu

Synapse Hub cung cấp máy chủ **Model Context Protocol (MCP 2025/2026)** tiêu chuẩn hỗ trợ đầy đủ **MCP Tools**, **MCP Resources** (`synapse://...`), **MCP Prompts** (`/solo`, `/super-plan`, `/manual`, `/review`, `/debug`, `/ship`, `/teamwork`), cùng hai phương thức truyền tải **stdio** và **Streamable HTTP (`--transport http`)**. Máy chủ tự động thương lượng phiên bản giao thức (`2025-06-18`, `2025-03-26`, tương thích ngược `2024-11-05`) với Cursor, Claude Desktop, Claude Code, Windsurf, Google Antigravity, OpenAI Codex, Docker và GitHub Codespaces.

### 5 Công Cụ MCP Cốt Lõi (Tier-S Standard):

| Tên Công Cụ | Mô Tả Chức Năng | Đầu Vào (Parameters) |
|---|---|---|
| `synapse_lint` | Chạy bộ linter tĩnh & AST analyzer phát hiện fake pass, static sleep, catch rỗng. | `target_path`: đường dẫn tệp hoặc thư mục. |
| `synapse_verify` | Chạy 11 Cổng Chất Lượng Definition-of-Done (DoD) với kiểm tra trước pre-flight. | `repo_path`: đường dẫn repo (mặc định CWD). |
| `synapse_mutate` | Kiểm thử đột biến AST (micro-mutation) đo độ nhạy của các câu lệnh assert. | `test_file`: tệp test, `sample_rate`: tỷ lệ lấy mẫu (0.0-1.0). |
| `synapse_distill_logs` | Tinh gọn log kiểm thử cồng kềnh (>500 dòng) thành bản tóm tắt nguyên nhân lỗi. | `log_path`: đường dẫn tệp log. |
| `synapse_security_scan` | Quét lỗ hổng bảo mật phụ thuộc (Python/NPM) và rò rỉ secret ở chế độ fail-closed. | `repo_path`: thư mục repo, `strict`: boolean (default: true). |

---

## 2. Hướng Dẫn Cấu Hình Nhanh (1 Phút)

### 2.0 Tự Động Hóa 1 Lệnh Cho Mọi AI App (Khuyên Dùng)

Thay vì chỉnh sửa từng file cấu hình thủ công cho Codex, Antigravity, Claude Code, Cursor hay Windsurf, hãy chạy một lệnh duy nhất để tự nhận diện các AI app đã cài và đồng bộ không phá hủy (Rules + Skills + MCP Server):

```bash
# Kiểm tra trạng thái đồng bộ hiện tại (read-only)
npx @teevee98/synapse-hub sync-hosts --check

# Xem trước thay đổi mà chưa ghi ra đĩa
npx @teevee98/synapse-hub sync-hosts --dry-run

# Đồng bộ tự động toàn bộ AI app đang cài trên máy
npx @teevee98/synapse-hub sync-hosts

# Gỡ sạch phần do Synapse Hub quản lý (giữ nguyên cấu hình cá nhân)
npx @teevee98/synapse-hub sync-hosts --uninstall
```

Sau khi đồng bộ, Synapse Hub cũng tự động làm mới ở chế độ nền khi bạn chạy `git pull` trong Hub, `agent-qa update`, hoặc khi MCP Server khởi động phát hiện phiên bản mới (tắt tự động bằng biến môi trường `SYNAPSE_AUTO_SYNC_HOSTS=0`).

### 2.1 Cấu Hình Cho Cursor (`.cursor/mcp.json`)

Tạo hoặc chỉnh sửa tệp `.cursor/mcp.json` trong thư mục dự án hoặc cấu hình toàn cục:

```json
{
  "mcpServers": {
    "synapse-hub": {
      "command": "node",
      "args": ["bin/agent-qa.js", "mcp"],
      "env": {
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

*Hoặc nếu sử dụng Python trực tiếp:*

```json
{
  "mcpServers": {
    "synapse-hub": {
      "command": "python",
      "args": ["tools/mcp/mcp_server.py"],
      "env": {
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

---

### 2.2 Cấu Hình Cho Claude Desktop (`claude_desktop_config.json`)

- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "synapse-hub": {
      "command": "python",
      "args": ["D:/Synapse Hub/tools/mcp/mcp_server.py"],
      "env": {
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

---

### 2.3 Cấu Hình Cho Windsurf (`~/.codeium/windsurf/mcp_config.json`)

```json
{
  "mcpServers": {
    "synapse-hub": {
      "command": "npx",
      "args": ["@teevee98/synapse-hub", "mcp"]
    }
  }
}
```

---

### 2.4 Cấu Hình Cho Google Antigravity

Trong tệp cấu hình plugin hoặc IDE settings (`antigravity.config.json`):

```json
{
  "mcpServers": {
    "synapse-hub": {
      "command": "python",
      "args": ["tools/mcp/mcp_server.py"]
    }
  }
}
```

---

### 2.5 Cấu Hình Cho OpenAI Codex (`.codex/config.toml` / `~/.codex/config.toml`)

**Cách 1 — Cài đặt 1-click cho dự án bất kỳ (khuyên dùng):**
Chạy lệnh sau tại dự án mục tiêu để tự động tạo `AGENTS.md`, `.codex/config.toml` (MCP) và xuất bộ kỹ năng vào `.agents/skills/`:

```bash
npx @teevee98/synapse-hub setup --target . --ide codex
```

**Cách 2 — Cấu hình thủ công trong `~/.codex/config.toml` (Client Mode qua `npx`):**

```toml
[mcp_servers.synapse-hub]
command = "npx"
args = ["-y", "@teevee98/synapse-hub", "mcp"]
# Lưu ý trên Windows: nếu Codex không tìm thấy `npx` trên PATH, đổi command = "npx.cmd"

[mcp_servers.synapse-hub.env]
PYTHONIOENCODING = "utf-8"
SYNAPSE_MODE = "client"
```

*Hoặc thêm nhanh bằng Codex CLI / chạy trực tiếp từ repo Hub local:*

```bash
codex mcp add synapse-hub -- npx -y @teevee98/synapse-hub mcp
```

```toml
# Dành cho repo Synapse Hub local (.codex/config.toml):
[mcp_servers.synapse-hub]
command = "python"
args = ["tools/mcp/mcp_server.py"]

[mcp_servers.synapse-hub.env]
PYTHONIOENCODING = "utf-8"
SYNAPSE_MODE = "hub"
```

---

## 3. Tính Năng Chuẩn MCP 2025/2026: Resources, Prompts & Streamable HTTP

### 3.1 MCP Resources (`resources/list`, `resources/templates/list`, `resources/read`)

IDE và AI Agent có thể đọc trực tiếp tri thức Synapse Hub và báo cáo dự án qua chuẩn URI `synapse://` có kiểm soát đường dẫn:

| URI / Template | MIME Type | Nội dung cung cấp |
|---|---|---|
| `synapse://skills/index` | `application/json` | Danh mục kỹ năng QA và từ khóa kích hoạt (`skills_index.json`). |
| `synapse://skills/{skill_id}` | `text/markdown` | Nội dung đầy đủ `SKILL.md` của từng kỹ năng (VD: `synapse://skills/mcp-server-and-bridge-qa`). |
| `synapse://personas/index` | `application/json` | Danh mục 15 persona/specialist và các chặng FSM (`agents_manifest.json`). |
| `synapse://personas/{persona_id}` | `text/markdown` | Hướng dẫn giao thức của từng persona/specialist (VD: `synapse://personas/orchestrator`). |
| `synapse://reports/health` | `text/markdown` | Báo cáo sức khỏe dự án `PROJECT_HEALTH_REPORT.md` tại workspace hiện tại. |
| `synapse://telemetry/roi` | `application/json` | Chỉ số Executive ROI cục bộ (git history) và thống kê skill telemetry (0 gọi mạng). |

### 3.2 MCP Prompts (`prompts/list`, `prompts/get`)

Gọi thẳng 7 workflow gốc của Synapse Hub từ Claude Desktop, Cursor, Windsurf hoặc Antigravity qua giao thức chuẩn không cần copy-paste tệp cầu nối:

- `solo` (`task` bắt buộc, `plan_path`, `files`)
- `super-plan` (`task` bắt buộc, `files`, `profile`: `code|manual`)
- `manual` (`spec_path` bắt buộc, `scope`)
- `review` (`target`, `plan_path`)
- `debug` (`symptom` bắt buộc, `trace_path`)
- `ship` (`plan_path`, `scope`)
- `teamwork` (`plan_path` bắt buộc, `max_workers`: `1..8`)

### 3.3 Streamable HTTP Transport (`--transport http` — Docker, Codespaces & Remote Agent)

Khởi chạy máy chủ Streamable HTTP thuần Python stdlib (`POST /mcp`, `DELETE /mcp`, `GET /healthz`, không thêm dependency ngoài):

```bash
# Chạy cục bộ trên loopback (127.0.0.1:8765)
python tools/mcp/mcp_server.py --transport http --port 8765

# Hoặc qua CLI thống nhất
agent-qa mcp --transport http --port 8765

# Chạy trong Docker / GitHub Codespaces / Remote Agent (fail-closed: bắt buộc Bearer token >= 16 ký tự khi bind non-loopback)
export SYNAPSE_MCP_AUTH_TOKEN="$(openssl rand -hex 24)"
python tools/mcp/mcp_server.py --transport http --host 0.0.0.0 --port 8765 \
  --allowed-origins "https://your-codespace.app.github.dev"
```

Các chốt bảo mật & tính năng mở rộng của `tools/mcp/mcp_http_transport.py`:
- **Fail-closed khi bind ngoài loopback:** Từ chối khởi động ngoài `127.0.0.1`/`localhost`/`::1` nếu thiếu `--auth-token` / `SYNAPSE_MCP_AUTH_TOKEN` (`>= 16` ký tự).
- **Chống DNS Rebinding & hỗ trợ CORS:** Kiểm duyệt cả header `Origin` và `Host` loopback (`403 Forbidden`), hỗ trợ `OPTIONS /mcp` CORS preflight (`204`), và kiểm duyệt `MCP-Protocol-Version` đầu vào (`400` nếu phiên bản không hỗ trợ).
- **Phiên, Tool Annotations & Autocomplete:** Cấp phát `Mcp-Session-Id` có TTL, giới hạn body `1 MiB` (`413`), đóng khung SSE (`Accept: text/event-stream`), gắn `annotations` (`readOnlyHint`/`destructiveHint`) cho mọi tool, hỗ trợ `completion/complete` gợi ý skill/persona/prompt, mở sẵn `EXPOSE 8765` trong `Dockerfile` và đồng bộ cả `mcp_server.py` lẫn `synapse_meta_mcp.py`.

---

## 4. Kiểm Tra Kết Nối

Chạy lệnh CLI sau để xác nhận server MCP phản hồi tốt:

```bash
# Kiểm tra khởi động thông qua Node CLI Launcher
node bin/agent-qa.js mcp --help

# Kiểm tra trực tiếp qua Python Engine (cờ stdio & Streamable HTTP)
python tools/mcp/mcp_server.py --help
```
