# Contributing to Synapse Hub

[Tiếng Việt](CONTRIBUTING.md) · [English](CONTRIBUTING.en.md)

We welcome all contributions to **Synapse Hub** — whether you share written feedback, report a bug, propose an idea, or open a code Pull Request. Every code PR must follow **Truth Anchor** (no fake passes, never weaken assertions to force a green run) and **token-efficient design**.

---

## Contributing without code (Bugs · Ideas · Q&A)

You can write in **English or Vietnamese** through any of the channels below:

- **Report a bug:** Open a [Bug Report](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=bug_report.yml) (include your version, OS, and logs or `npx @teevee98/synapse-hub doctor` output).
- **Propose a feature or new QA skill:** Open a [Feature or Skill Idea](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=feature_request.yml).
- **Documentation or UX feedback:** Open [Documentation & General Feedback](https://github.com/TeeVee98/Synapse-Hub/issues/new?template=docs_and_feedback.yml).
- **Ask questions or discuss open ideas:** Start a thread in [GitHub Discussions](https://github.com/TeeVee98/Synapse-Hub/discussions).
- **Report a security vulnerability (private):** Do not open a public issue; submit a [Private Security Advisory](https://github.com/TeeVee98/Synapse-Hub/security/advisories/new) or see [Security Policy](../SECURITY.md).

---

## 1. Skill authoring standards (`skills/`)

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

---

## 2. Required checks before opening a Pull Request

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
python3 tools/hub/check_version_sync.py
```

*If Python dependencies change, update `requirements.lock` with full multi-platform `--hash=sha256:` digests and verify with `python3 tools/lint/lockfile_hash_auditor.py --check --dockerfile Dockerfile`.*

*On new releases, keep the [GitHub Wiki](https://github.com/TeeVee98/Synapse-Hub/wiki/Home-EN) in sync: update the pinned Action tag in `CI.md`, keep internal Wiki links relative, verify external links, and enforce UTF-8 No BOM with LF endings.*

---

## 3. Tool development guidelines (`tools/`)

1. **Prefer Python stdlib:** Keep external dependencies minimal so the core engine runs cleanly on fresh hosts and CI.
2. **Fast & non-blocking:** AST scans and regex checks should stay under 500ms on typical files.
3. **Zero workspace pollution:** Tests must use `tmp_path` or `tempfile.TemporaryDirectory()`.
4. **Actionable errors:** Return clear remediation hints rather than dumping raw tracebacks.
5. **Cross-platform strict typing:** Keep `mypy` clean on `linux`, `darwin`, and `win32`; guard Windows cross-drive `os.path.relpath` calls against `ValueError`.

---

## 4. Governance & security

- **Code of Conduct:** Follow the [Code of Conduct](../.github/CODE_OF_CONDUCT.md) in all discussions and PRs.
- **Security Policy:** Do not disclose security vulnerabilities in public issues; follow responsible disclosure in [SECURITY.md](../SECURITY.md).
