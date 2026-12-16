---
layout: home

hero:
  name: "Synapse Hub"
  text: "Biến yêu cầu thành bộ kiểm thử có bằng chứng thực thi"
  tagline: "v{version} · {skills_count} kỹ năng QA · {gates_count} cổng kiểm định DoD · 7 quy trình AI · Chạy độc lập không cần AI"
  image:
    src: /hero-emblem.vi.svg
    alt: Synapse Hub — {skills_count} kỹ năng QA, {gates_count} cổng DoD, {cli_count} lệnh CLI & SARIF v2.1.0
  actions:
    - theme: brand
      text: Tra cứu nhanh
      link: /vi/#interactive-playground
    - theme: alt
      text: Bắt đầu nhanh
      link: /vi/guide/quickstart
    - theme: alt
      text: "{skills_count} kỹ năng QA"
      link: /vi/skills/
    - theme: alt
      text: "{cli_count} lệnh CLI"
      link: /vi/cli/

features:
  - icon: 🎯
    title: "{gates_count} cổng kiểm định DoD trung thực"
    details: Bắt lỗi test xanh giả (0 assert), sleep cứng, vi phạm Clean POM, lộ bí mật và đột biến mã nguồn. Phân biệt rõ PASS, SKIPPED và PARTIAL_VERIFICATION.
    link: /vi/guide/quality-gates
    linkText: Xem chi tiết {gates_count} cổng DoD
  - icon: 🧠
    title: "{skills_count} kỹ năng QA & 7 quy trình đầu–cuối"
    details: Bao phủ Playwright Clean POM, API, Mobile, Security DAST, WCAG 2.2, Load Test, Manual QA Excel (ISO 29119-3) cùng 7 quy trình từ /manual, /super-plan đến /ship.
    link: /vi/skills/
    linkText: Xem danh mục {skills_count} kỹ năng
  - icon: 🤖
    title: Tích hợp 6 Trợ lý AI & MCP Server
    details: Triển khai cấu hình cục bộ cho OpenAI Codex, Claude Code, Cursor, Windsurf, GitHub Copilot và Antigravity kèm MCP Server (stdio) hỗ trợ gọi công cụ trực tiếp.
    link: /vi/guide/mcp-setup
    linkText: Xem hướng dẫn AI & MCP
  - icon: 🛡️
    title: Chạy độc lập trên Terminal, VS Code & CI/CD
    details: Dùng ngay qua npx, npm, CLI Python (agent-qa) hoặc GitHub Action TeeVee98/Synapse-Hub để cảnh báo trên PR và xuất SARIF — không cần API key hay tài khoản AI.
    link: /vi/guide/ci-cd-integration
    linkText: Xem hướng dẫn CI/CD & SARIF
---

<script setup>
import siteStats from '../generated/site-stats.json'
</script>

## Demo thực tế (22 giây)

Xem kịch bản minh họa cách Synapse Hub chặn PR chứa test xanh giả do AI sinh bằng cảnh báo trực tiếp trên dòng code, sửa nhanh 1 chạm trên VS Code sang Clean POM và kiểm định lại qua các cổng DoD:

<p align="center">
  <img src="/synapse-demo.vi.webp" alt="Minh họa 22 giây Synapse Hub: PR chặn test xanh giả, sửa nhanh 1 chạm trên VS Code sang Clean POM và chạy lại các cổng kiểm định DoD" style="border-radius: 12px; border: 1px solid var(--vp-c-divider); box-shadow: 0 12px 32px rgba(0, 0, 0, 0.25); max-width: 100%;" />
</p>

## Tài liệu hướng dẫn Tiếng Việt

Toàn bộ tài liệu kiến trúc, hướng dẫn dùng CLI, {{ siteStats.quality_gates_count }} cổng kiểm định và cách tích hợp thực tế cho đội QA:

<div class="synapse-guide-grid">
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/quickstart">
    <div class="synapse-guide-card-title">⚡ Bắt đầu nhanh cho đội QC</div>
    <p class="synapse-guide-card-desc">3 lộ trình trọng tâm cho Automation CI, Trợ lý AI và Manual QA Excel — dùng được ngay.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/architecture">
    <div class="synapse-guide-card-title">🏗️ Tổng quan kiến trúc</div>
    <p class="synapse-guide-card-desc">Kiến trúc lõi của Synapse Hub, luồng điều phối /solo và cách thiết kế các chốt chặn kiểm định.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/quality-gates">
    <div class="synapse-guide-card-title">🛡️ {{ siteStats.quality_gates_count }} cổng kiểm định DoD</div>
    <p class="synapse-guide-card-desc">Tiêu chuẩn chặn test xanh giả, sleep cứng, vi phạm Clean POM, lỗi UTF-8 BOM và lộ secret.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/cli-reference">
    <div class="synapse-guide-card-title">💻 Cẩm nang lệnh CLI</div>
    <p class="synapse-guide-card-desc">Chi tiết {{ siteStats.core_cli_count }} lệnh cốt lõi, {{ siteStats.namespaces_count }} nhóm lệnh mở rộng (namespace) và các ví dụ chạy thực tế.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/ci-cd-integration">
    <div class="synapse-guide-card-title">🚀 Tích hợp CI/CD &amp; SARIF</div>
    <p class="synapse-guide-card-desc">Cấu hình mẫu cho GitHub Actions, GitLab CI, Jenkins, gắn cảnh báo PR và xuất báo cáo SARIF.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/mcp-setup">
    <div class="synapse-guide-card-title">🔌 Kết nối 6 AI IDE &amp; MCP Server</div>
    <p class="synapse-guide-card-desc">Cấu hình cho OpenAI Codex, Claude Code, Cursor, Windsurf, GitHub Copilot và Antigravity qua MCP.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/contributing">
    <div class="synapse-guide-card-title">🤝 Hướng dẫn đóng góp &amp; Góp ý</div>
    <p class="synapse-guide-card-desc">Báo bug, góp ý tưởng không cần viết code, hỏi đáp trên Discussions hoặc gửi Pull Request vào dự án.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/skills/">
    <div class="synapse-guide-card-title">📚 {{ siteStats.skills_count }} kỹ năng QA &amp; {{ siteStats.adr_count }} ADRs</div>
    <p class="synapse-guide-card-desc">Tra cứu toàn bộ {{ siteStats.skills_count }} kỹ năng chia theo {{ siteStats.domains_count }} nhóm QA cùng {{ siteStats.adr_count }} bản ghi quyết định kiến trúc.</p>
  </a>
</div>

## Bắt đầu nhanh (v{{ siteStats.version }})

::: code-group

```bash [NPX · Quét & Kiểm định]
npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub init --profile standard --ci none --yes
npx @teevee98/synapse-hub verify . --config .synapse.json
```

```bash [Kết nối Trợ lý AI]
npx @teevee98/synapse-hub setup --target . --dry-run
npx @teevee98/synapse-hub setup --target . --local-only --no-git-hook
```

```bash [Manual QA & Python CLI]
npx @teevee98/synapse-hub export-excel -o cases.xlsx
python -m pip install git+https://github.com/TeeVee98/Synapse-Hub.git
agent-qa doctor
```

```yaml [GitHub Action]
- name: Synapse Hub Quality Sentinel
  uses: TeeVee98/Synapse-Hub@v5
  with:
    mode: target
    config: .synapse.json
    pr-comment: 'false'
    upload-sarif: 'false'
```

:::

## Tra cứu nhanh {#interactive-playground}

Tìm nhanh **{{ siteStats.skills_count }} kỹ năng QA**, ghép câu lệnh cho **{{ siteStats.core_cli_count }} lệnh CLI cốt lõi**, hoặc dán đoạn code test để quét thử **QA Linter & SARIF v2.1.0** ngay trên trình duyệt (xử lý phía client, không gửi code ra ngoài).

<InteractivePlayground />
