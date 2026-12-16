## Kiểm thử MCP Server & cầu nối đọc tài liệu (DOCX / XLSX)

> **Bản quyền & giấy phép MIT:** Synapse Hub là phần mềm mã nguồn mở do **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) xây dựng theo giấy phép MIT.

### 1. Khi nào kích hoạt

- **Điều kiện dùng:** Kiểm thử MCP server chạy qua stdio JSON-RPC 2.0, kiểm tra các công cụ đọc/kiểm toán DOCX/XLSX, validate JSON Schema tham số công cụ và kiểm chứng các chốt chặn fail-closed (path traversal, zip bomb, khung JSON lỗi, treo timeout).
- **Phạm vi:** Nhóm `10-agent-orchestration` bảo đảm độ sạch giao thức stdio và an toàn bảo mật của MCP server / OpenXML bridge.

### 2. Ranh giới & điều cần tránh

- **Không được làm:**
  - Không dùng kỹ năng này để test web REST API (`api-network-mocking-interception` và `security-dast-sentinel` lo mảng đó).
  - Không chỉ mock hàm Python nội bộ mà bỏ qua việc chạy subprocess thật qua pipe `stdin`/`stdout`/`stderr` và kiểm tra đóng EOF.
  - **Tuyệt đối không dùng `print()` in log debug ra `stdout` trong MCP stdio server** (sẽ làm hỏng ngay khung JSON-RPC; mọi log bắt buộc đẩy ra `stderr`).
- **Phân tách với kỹ năng lân cận:** `skillspector-security-guard` quét tĩnh config; `file-and-report-validator` kiểm tra dữ liệu báo cáo nghiệp vụ; kỹ năng này kiểm thử bản thân MCP server và cầu nối OpenXML.

### 3. Quy trình thực thi

#### 6 ranh giới bảo mật & giao thức bắt buộc fail-closed

| Lớp kiểm tra | Kịch bản hợp lệ | Kịch bản tấn công / lỗi | Kết quả fail-closed bắt buộc |
|---|---|---|---|
| **1. Khung JSON-RPC 2.0 trên stdio** | `initialize → tools/list → tools/call` khớp `id` và `jsonrpc: "2.0"` | JSON cắt cụt, thiếu `id`, method lạ `foo/bar`, rác trên stdout | Trả đúng mã lỗi chuẩn (`-32700`, `-32601`, `-32602`); 0 rác stdout |
| **2. Khóa đường dẫn trong workspace** | Đường dẫn tương đối hợp lệ qua `Path.resolve()` | Leo thư mục `../`, thoát symlink, đường dẫn tuyệt đối hệ thống | Từ chối trước khi mở file; kiểm tra bằng `Path.resolve().is_relative_to(root.resolve())` (không dùng `startswith`) |
| **3. Bảo vệ file nén OpenXML** | File `.docx`/`.xlsx` sạch đọc bình thường | File ZIP hỏng, zip bomb tỷ lệ nén cao, thực thể XML độc (XXE) | Chặn qua `openxml_guard.py` / `safe_xml.py`, không phình RAM |
| **4. Validate JSON Schema tham số** | Đúng kiểu `string`/`integer` và đủ trường required | Tham số `null`, sai kiểu, ký tự shell injection trong path | Trả `-32602` (`Invalid params`); tuyệt đối không `shell=True` |
| **5. Giới hạn thời gian (Timeout)** | Lệnh hoàn tất trong SLA | Tiến trình con bị treo hoặc vòng lặp vô hạn | Ngắt tiến trình sạch, trả lỗi timeout có cấu trúc, 0 zombie process |
| **6. Đóng sạch khi EOF** | Đóng `stdin` client thì server thoát gọn (`exit_code == 0`) | Gửi batch nhanh rồi đóng đột ngột EOF | Đóng sạch file handle và file tạm trong `<= 5s` |

#### Mẫu kiểm thử stdio subprocess bằng Pytest & CLI

```python
import json
import subprocess
import sys

def call_mcp_stdio(server_cmd: list[str], requests: list[dict]) -> list[dict]:
    payload = "\n".join(json.dumps(r) for r in requests) + "\n"
    proc = subprocess.run(server_cmd, input=payload, capture_output=True, text=True, timeout=10, check=False)
    assert proc.returncode == 0, f"Server crashed: {proc.stderr}"
    responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert len(responses) == len(requests), "Framing mismatch"
    return responses

def test_mcp_unknown_method_fails_closed():
    res = call_mcp_stdio(
        [sys.executable, "tools/mcp/mcp_server.py"],
        [{"jsonrpc": "2.0", "id": 99, "method": "nonexistent/method", "params": {}}],
    )
    assert res[0]["id"] == 99
    assert res[0]["error"]["code"] == -32601
```

```bash
# Chế độ Client:
pytest tests/ -k "mcp or openxml" -q
agent-qa verify --json

# Chế độ Hub:
python3 tools/mcp/mcp_server.py --help
python3 tools/mcp/mcp_docx_server.py inspect fixtures/sample.docx
python3 tools/contrib/openxml_guard.py --help
```

#### Kiểm chứng MCP 2026 Stateless Core & Streamable HTTP
- **Định tuyến header không trạng thái & danh sách có thể cache:** Xác minh server Streamable HTTP xử lý tốt định tuyến dựa trên header không trạng thái mà không phụ thuộc sticky session dễ vỡ, đồng thời tuân thủ cache header trên `tools/list` và `resources/list`.
- **Gia cố phân quyền & phần mở rộng:** Kiểm chứng thực thi allowlist URI tường minh (`synapse://`), từ chối header origin/host không được phép và đảm bảo các protocol extension khai báo đều suy giảm fail-closed khi không được hỗ trợ.

### 4. Tiêu chí nghiệm thu (DoD)

1. Mọi dòng `stdout` từ MCP server đều là JSON-RPC 2.0 hợp lệ, khớp `id`, 0 log lạc vào `stdout`.
2. Path traversal, symlink escape, JSON hỏng, method lạ và file OpenXML lỗi đều bị chặn fail-closed với mã lỗi chuẩn.
3. Subprocess thoát sạch trong `<= 5s` khi đóng `stdin`, không sót tiến trình con hay file tạm.

### 5. Bàn giao

- **Đầu ra:** Kết quả kiểm thử tuân thủ JSON-RPC 2.0, báo cáo biên bảo mật DOCX/XLSX và bằng chứng Pytest.
- **Bước tiếp theo:** `quality-gatekeeper`.
