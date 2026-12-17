# Hướng dẫn đóng góp vào Synapse Hub

[Tiếng Việt](CONTRIBUTING.md) · [English](CONTRIBUTING.en.md)

Chúng tôi hoan nghênh mọi đóng góp cho **Synapse Hub** — dù bạn chỉ góp ý bằng chữ, báo lỗi, đề xuất ý tưởng hay gửi Pull Request viết code. Mọi PR code cần tuân thủ 2 nguyên tắc cốt lõi: **Truth Anchor** (không viết test pass ảo, không nới lỏng assertion để tạo pass) và **giữ gọn ngữ cảnh token**.

---

## Đóng góp không cần viết code (Báo lỗi · Ý tưởng · Hỏi đáp)

Bạn có thể viết bằng **tiếng Việt hoặc tiếng Anh** qua các kênh sau:

- **Báo bug / lỗi chạy thực tế:** Mở [Bug Report](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=bug_report.yml) (kèm phiên bản, hệ điều hành và log hoặc kết quả `npx @teevee98/synapse-hub doctor`).
- **Đề xuất tính năng / skill QA mới:** Mở [Feature or Skill Idea](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=feature_request.yml).
- **Góp ý tài liệu / lỗi chính tả / trải nghiệm dùng thử:** Mở [Documentation & General Feedback](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=docs_and_feedback.yml).
- **Hỏi đáp & trao đổi ý tưởng mở:** Tạo chủ đề mới tại [GitHub Discussions](https://github.com/TeeVee98/Synapse-Hub/discussions).
- **Báo lỗ hổng bảo mật (riêng tư):** Không mở issue công khai; gửi qua [Private Security Advisory](https://github.com/TeeVee98/Synapse-Hub/security/advisories/new) hoặc xem [Chính sách bảo mật](../SECURITY.md).

---

## 1. Quy chuẩn viết kỹ năng mới (`skills/`)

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

---

## 2. Kiểm tra bắt buộc trước khi mở Pull Request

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
python3 tools/hub/check_version_sync.py
```

*Nếu có thay đổi gói phụ thuộc Python, cập nhật `requirements.lock` kèm đầy đủ `--hash=sha256:` đa nền tảng và kiểm tra bằng `python3 tools/lint/lockfile_hash_auditor.py --check --dockerfile Dockerfile`.*

*Khi phát hành phiên bản mới, đồng bộ [GitHub Wiki](https://github.com/TeeVee98/Synapse-Hub/wiki): cập nhật tag Action trong `CI.md`, giữ toàn bộ liên kết nội bộ dạng tương đối, kiểm tra link sống và đảm bảo UTF-8 không BOM (LF).*

---

## 3. Quy ước phát triển công cụ trong `tools/`

1. **Ưu tiên thư viện chuẩn Python (stdlib):** Hạn chế thêm dependency ngoài để lõi chạy nhẹ trên máy sạch và CI.
2. **Giữ tốc độ quét nhanh:** Các bộ quét AST/regex nên hoàn tất dưới 500ms trên tệp thông thường.
3. **Không tạo file rác trong repo:** Unit test bắt buộc dùng `tmp_path` hoặc `tempfile.TemporaryDirectory()`.
4. **Thông báo lỗi rõ ràng:** Trả về nguyên nhân và gợi ý khắc phục cụ thể thay vì ném stacktrace thô.
5. **Tuân thủ strict typing & đa nền tảng:** Đảm bảo pass `mypy --platform win32 tools`, `linux` và `darwin`; tránh gọi `os.path.relpath` khác ổ đĩa trên Windows mà không bắt `ValueError`.

---

## 4. Quy tắc ứng xử & bảo mật

- **Quy tắc ứng xử:** Tuân thủ [Quy tắc ứng xử cộng đồng](../.github/CODE_OF_CONDUCT.md).
- **Chính sách bảo mật:** Báo cáo lỗ hổng riêng tư theo quy trình tại [Chính sách bảo mật](../SECURITY.md).
