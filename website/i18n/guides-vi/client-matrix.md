# Ma trận hỗ trợ IDE, Client & Runtime

> **Synapse Hub — Nền tảng kiểm thử QA & điều phối AI Agent**  
> **Tác giả:** Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>  
> **Giấy phép:** MIT License  
> **Cập nhật gần nhất:** 2026-11-28

Mọi tuyên bố hỗ trợ IDE hoặc runtime trong bảng dưới đây đều bám chặt bằng chứng kiểm chứng tái lập được theo từng phiên bản. Những nền tảng mới kiểm tra ở mức sinh file cấu hình (chưa có phiên chạy thực tế được giám sát) đều được ghi rõ trạng thái `Chỉ cấu hình` hoặc `Đang chờ` thay vì gán nhầm là `Đã xác minh`.

---

## 1. Bảng trạng thái hỗ trợ theo bằng chứng thực tế

| IDE / Client / Runtime | Trạng thái | Phiên bản | Ngày kiểm tra | Nguồn bằng chứng | Phạm vi đã xác minh & lưu ý |
| :--- | :---: | :--- | :---: | :--- | :--- |
| **Node.js / NPX CLI (`@teevee98/synapse-hub`)** | **Đã xác minh** | `5.8.0` (Node >= 18) | `2026-11-28` | `tests/test_packaging_parity.py`, `tests/test_model_registry.py`, `tests/test_support_claims.py` | Đóng gói npm tarball sạch, khớp danh mục 18 model, chạy CLI `setup` và giữ nguyên toàn vẹn byte khi nâng cấp skill |
| **Python CLI (`synapse-hub`)** | **Đã xác minh** | `5.8.0` (Python >= 3.10) | `2026-11-28` | `tests/test_packaging_parity.py`, `tests/test_model_registry.py`, `tests/test_support_claims.py` | Đóng gói Python wheel đầy đủ bộ kỹ năng, luồng `solo`/`review`/`super-plan` và đọc chuẩn danh mục 18 model |
| **Google Antigravity** | **Chỉ cấu hình** | `5.8.0` | `2026-11-28` | `tools/core/sync_agent_rules.py`, `docs/CLIENT_SUPPORT_MATRIX.md` | Đã có cầu nối cấu hình tĩnh (`skills/`, `.agent/skills/`, `plugin.json`, `agentskills.json`); chờ biên lai phiên IDE thực tế |
| **OpenAI Codex** | **Chỉ cấu hình** | `5.8.0` | `2026-11-28` | `tests/test_codex_discovery_evidence.py`, `tests/test_support_claims.py` | Đã kiểm chứng triển khai file (`AGENTS.md`, `.codex/config.toml`, `.agents/skills/`); cần bản ghi phiên chạy Codex thật để nâng lên `Đã xác minh` |
| **Claude Code** | **Chỉ cấu hình** | `5.8.0` | `2026-11-28` | `tools/core/sync_agent_rules.py` | Đã sinh chuẩn `CLAUDE.md` và `.claude/commands/*`; chờ bản ghi phiên chạy thực tế |
| **Cursor IDE** | **Chỉ cấu hình** | `5.8.0` | `2026-11-28` | `tools/core/sync_agent_rules.py` | Đã sinh `.cursorrules` và `.cursor/rules/synapse-qa.mdc`; chờ xác nhận phiên Composer thực tế |
| **GitHub Copilot** | **Chỉ cấu hình** | `5.8.0` | `2026-11-28` | `tools/core/sync_agent_rules.py` | Đã sinh `.github/copilot-instructions.md` và `.github/instructions/*.instructions.md`; chờ kiểm thử trực tiếp trên IDE |
| **Windsurf** | **Chỉ cấu hình** | `5.8.0` | `2026-11-28` | `tools/core/sync_agent_rules.py` | Đã sinh `.windsurfrules`; chờ kiểm thử phiên Cascade thực tế |
| **Trình đọc màn hình (Accessibility / Screen Reader)** | **Đang chờ** | `5.8.0` | `2026-11-28` | `docs/audits/accessibility-pilot.md`, `examples/playwright-crm-suite/tests/accessibility.spec.ts` | Luồng điều hướng bàn phím tự động trên Chromium đã pass; chờ biên lai kiểm tra thực tế bằng VoiceOver / NVDA |
| **OpenCode / Goose / Devin / Cline** | **Thử nghiệm** | `N/A` | `2026-11-27` | `N/A` | Chạy dự phòng qua cơ chế đọc `AGENTS.md` chung của workspace; chưa kiểm thử chuyên sâu |

---

## 2. Các lệnh kiểm tra nhanh tái lập được (Smoke Commands)

Trước khi xác nhận hỗ trợ trên một môi trường mới, hãy chạy các lệnh kiểm tra nhanh sau từ một workspace sạch:

```bash
node bin/agent-qa.js --help
node bin/agent-qa.js setup --ide codex
python3 tools/core/cli.py --help
```

- Nguồn chân lý duy nhất cho toàn bộ quy tắc AI Agent là `AGENTS.md` (đồng bộ sang các IDE bằng lệnh `python tools/core/sync_agent_rules.py`).
- Các file cầu nối (`templates/ai_bridges/*`) khi cài sang dự án khách hàng sẽ tự động loại bỏ các lệnh nội bộ chỉ dành cho Hub và điều hướng thẳng về test runner sẵn có của dự án (`npm test`, `pytest`).
