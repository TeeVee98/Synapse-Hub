# Hướng dẫn đóng góp / Contributing to Synapse-Hub

[Tiếng Việt](#tiếng-việt) · [English](#english)

---

## Tiếng Việt

Chúng tôi hoan nghênh mọi đóng góp cho **Synapse Hub** — dù bạn chỉ góp ý bằng chữ, báo lỗi, đề xuất ý tưởng hay gửi Pull Request viết code. Mọi PR code cần tuân thủ 2 nguyên tắc cốt lõi: **Truth Anchor** (không viết test pass ảo, không nới lỏng assertion để tạo pass) và **giữ gọn ngữ cảnh token**.

### Đóng góp không cần viết code (Báo lỗi · Ý tưởng · Hỏi đáp)

Bạn có thể viết bằng **tiếng Việt hoặc tiếng Anh** qua các kênh sau:

- **Báo bug / lỗi chạy thực tế:** Mở [Bug Report](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=bug_report.yml) (kèm phiên bản, hệ điều hành và log hoặc kết quả `npx @teevee98/synapse-hub doctor`).
- **Đề xuất tính năng / skill QA mới:** Mở [Feature or Skill Idea](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=feature_request.yml).
- **Góp ý tài liệu / lỗi chính tả / trải nghiệm dùng thử:** Mở [Documentation & General Feedback](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=docs_and_feedback.yml).
- **Hỏi đáp & trao đổi ý tưởng mở:** Tạo chủ đề mới tại [GitHub Discussions](https://github.com/TeeVee98/Synapse-Hub/discussions).
- **Báo lỗ hổng bảo mật (riêng tư):** Không mở issue công khai; gửi qua [Private Security Advisory](https://github.com/TeeVee98/Synapse-Hub/security/advisories/new) hoặc xem [SECURITY.md](../SECURITY.md).

### 1. Quy chuẩn viết kỹ năng mới (`skills/`)

Mỗi kỹ năng nằm tại `skills/<domain>/<skill-id>/SKILL.md` (trong 11 nhóm từ `01-web-automation` đến `11-ai-and-prompting`, đăng ký đồng bộ trong `skills_manifest.json` và `skills_index.json`):

1. **Cấu trúc `SKILL.md`:**
   - Bắt buộc có YAML frontmatter gồm `name` và `description`.
   - `name` trùng khớp với tên thư mục (dạng `kebab-case`).
   - `description` nêu rõ điều kiện kích hoạt, tránh trùng lặp trigger với kỹ năng lân cận (Gate 9 yêu cầu độ tương đồng `< 0.75`).
2. **Ngắn gọn & tối ưu token:**
   - Viết hướng dẫn kỹ thuật bằng tiếng Anh ngắn gọn để tiết kiệm context LLM.
   - Áp dụng Progressive Disclosure: giữ `SKILL.md` khoảng 40–150 dòng; ví dụ dài chuyển vào `examples/` hoặc `references/`.
3. **Không gắn cứng vào dự án riêng:**
   - Không hardcode tên dự án nội bộ, domain thật, mật khẩu hay token.
   - Dùng định danh mẫu như `https://staging.example.com`, `auto_user_123`.

### 2. Kiểm tra bắt buộc trước khi mở Pull Request

```bash
# 1. Chạy bộ kiểm thử tự động
pytest tests -q

# 2. Kiểm tra kiểu tĩnh strict (0 waiver trên toàn bộ tools/) và lint code
mypy tools
ruff check tools tests

# 3. Chạy 11 cổng kiểm định DoD (Gate 1-11)
python3 tools/core/verify_all.py --mode hub

# 4. Kiểm tra đồng bộ tài liệu, liên kết và phiên bản
python3 tools/lint/lint_ai_docs.py
python3 tools/core/check_version_sync.py
```

*Nếu có thay đổi gói phụ thuộc Python, cập nhật `requirements.lock` kèm đầy đủ `--hash=sha256:` đa nền tảng và kiểm tra bằng `python3 tools/lint/lockfile_hash_auditor.py --check --dockerfile Dockerfile`.*

### 3. Quy ước phát triển công cụ trong `tools/`

1. **Ưu tiên thư viện chuẩn Python (stdlib):** Hạn chế thêm dependency ngoài để lõi chạy nhẹ trên máy sạch và CI.
2. **Giữ tốc độ quét nhanh:** Các bộ quét AST/regex nên hoàn tất dưới 500ms trên tệp thông thường.
3. **Không tạo file rác trong repo:** Unit test bắt buộc dùng `tmp_path` hoặc `tempfile.TemporaryDirectory()`.
4. **Thông báo lỗi rõ ràng:** Trả về nguyên nhân và gợi ý khắc phục cụ thể thay vì ném stacktrace thô.
5. **Tuân thủ strict typing & đa nền tảng:** Đảm bảo pass `mypy --platform win32 tools`, `linux` và `darwin`; tránh gọi `os.path.relpath` khác ổ đĩa trên Windows mà không bắt `ValueError`.

### 4. Quy tắc ứng xử & bảo mật

- **Quy tắc ứng xử:** Tuân thủ [Code of Conduct](CODE_OF_CONDUCT.md) trong mọi thảo luận và PR.
- **Bảo mật:** Không mở issue công khai cho lỗ hổng bảo mật; xem quy trình báo cáo riêng tư tại [SECURITY.md](../SECURITY.md).

---

## English

We welcome all contributions to **Synapse Hub** — whether you share written feedback, report a bug, propose an idea, or open a code Pull Request. Every code PR must follow **Truth Anchor** (no fake passes, never weaken assertions to force a green run) and **token-efficient design**.

### Contributing without code (Bugs · Ideas · Q&A)

You can write in **English or Vietnamese** through any of the channels below:

- **Report a bug:** Open a [Bug Report](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=bug_report.yml) (include your version, OS, and logs or `npx @teevee98/synapse-hub doctor` output).
- **Propose a feature or new QA skill:** Open a [Feature or Skill Idea](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=feature_request.yml).
- **Documentation or UX feedback:** Open [Documentation & General Feedback](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=docs_and_feedback.yml).
- **Ask questions or discuss open ideas:** Start a thread in [GitHub Discussions](https://github.com/TeeVee98/Synapse-Hub/discussions).
- **Report a security vulnerability (private):** Do not open a public issue; submit a [Private Security Advisory](https://github.com/TeeVee98/Synapse-Hub/security/advisories/new) or see [SECURITY.md](../SECURITY.md).

### 1. Skill authoring standards (`skills/`)

Each skill lives at `skills/<domain>/<skill-id>/SKILL.md` (across 11 domains `01-web-automation` through `11-ai-and-prompting`, indexed in `skills_manifest.json` and `skills_index.json`):

1. **`SKILL.md` structure:**
   - Include valid YAML frontmatter with `name` and `description`.
   - `name` must match the directory name in `kebab-case`.
   - `description` must clearly define triggering scope without overlapping adjacent skills (Gate 9 enforces trigger similarity `< 0.75`).
2. **Conciseness & token budget:**
   - Write instructions in concise technical English.
   - Use progressive disclosure: keep `SKILL.md` around 40–150 lines and move long examples into `examples/` or `references/`.
3. **Zero project coupling:**
   - Never hardcode private project names, real domains, credentials, or internal endpoints.
   - Use placeholders such as `https://app.example.com` and `APP_PASSWORD`.

### 2. Required checks before opening a Pull Request

```bash
# 1. Run the automated test suite
pytest tests -q

# 2. Verify strict typing (zero waivers across tools/) and code linting
mypy tools
ruff check tools tests

# 3. Run all 11 DoD quality gates (Gate 1-11)
python3 tools/core/verify_all.py --mode hub

# 4. Verify docs, links, and version sync
python3 tools/lint/lint_ai_docs.py
python3 tools/core/check_version_sync.py
```

*If Python dependencies change, update `requirements.lock` with full multi-platform `--hash=sha256:` digests and verify with `python3 tools/lint/lockfile_hash_auditor.py --check --dockerfile Dockerfile`.*

### 3. Tool development guidelines (`tools/`)

1. **Prefer Python stdlib:** Keep external dependencies minimal so the core engine runs cleanly on fresh hosts and CI.
2. **Fast & non-blocking:** AST scans and regex checks should stay under 500ms on typical files.
3. **Zero workspace pollution:** Tests must use `tmp_path` or `tempfile.TemporaryDirectory()`.
4. **Actionable errors:** Return clear remediation hints rather than dumping raw tracebacks.
5. **Cross-platform strict typing:** Keep `mypy` clean on `linux`, `darwin`, and `win32`; guard Windows cross-drive `os.path.relpath` calls against `ValueError`.

### 4. Governance & security

- **Code of Conduct:** Follow the [Code of Conduct](CODE_OF_CONDUCT.md) in all discussions and PRs.
- **Security Policy:** Do not open public issues for security vulnerabilities; follow responsible disclosure in [SECURITY.md](../SECURITY.md).
