---
layout: home

hero:
  name: "Synapse Hub"
  text: "Nền tảng kiểm thử QA & điều phối AI Agent"
  tagline: "v{version} · {skills_count} kỹ năng QA chuyên môn · {gates_count} cổng kiểm định DoD · {cli_count} lệnh CLI cốt lõi · Cảnh báo lỗi trên PR & SARIF"
  image:
    src: /hero-emblem.vi.svg
    alt: Synapse Hub — {skills_count} kỹ năng QA, {gates_count} cổng DoD, {cli_count} lệnh CLI & SARIF v2.1.0
  actions:
    - theme: brand
      text: Thử ngay trên web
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
  - icon: 🛡️
    title: Cảnh báo lỗi trên PR & SARIF v2.1.0
    details: Gắn GitHub Action TeeVee98/Synapse-Hub để hiện cảnh báo ngay từng dòng code trên PR và đẩy kết quả lên tab GitHub Security Code Scanning.
    link: /vi/guide/ci-cd-integration
    linkText: Xem hướng dẫn CI/CD & SARIF
  - icon: 🧠
    title: "{skills_count} kỹ năng QA chuyên môn"
    details: Bao phủ Playwright Clean POM, Mobile (Appium/Maestro, OWASP MASVS v2.1, Android Vitals/MetricKit), API & Contract Testing, Security DAST, WCAG 2.2, Load Test k6/JMeter, Manual ISO 29119-3 và MCP QA.
    link: /vi/skills/
    linkText: Xem danh mục {skills_count} kỹ năng
  - icon: ⚡
    title: "{cli_count} lệnh CLI cốt lõi & Homebrew Tap"
    details: Cài binary độc lập qua Homebrew, PyPI, Docker GHCR hoặc chạy thẳng bằng npx mà không cần cài vào máy.
    link: /vi/cli/
    linkText: Tra cứu {cli_count} lệnh CLI
  - icon: 🎯
    title: "{gates_count} cổng kiểm định chất lượng (DoD)"
    details: Chặn test pass ảo (0 assert), try-catch nuốt lỗi, sleep cứng, kiểm tra mutation testing (>= 80%) và quét mật khẩu rò rỉ trước khi merge.
    link: /vi/guide/quality-gates
    linkText: Xem chi tiết {gates_count} cổng DoD
---

<script setup>
import siteStats from '../generated/site-stats.json'
</script>

## Demo thực tế (22 giây)

Xem cách Synapse Hub chặn PR chứa test pass ảo do AI sinh bằng cảnh báo trực tiếp trên dòng code, sửa 1 chạm bằng Quick Fix trên VS Code và xanh trọn bộ 11 cổng DoD:

<p align="center">
  <img src="/synapse-demo.vi.webp" alt="Demo 22 giây Synapse Hub: PR chặn test pass ảo do AI sinh, sửa 1 chạm bằng Quick Fix trên VS Code và đạt 11/11 cổng DoD" style="border-radius: 12px; border: 1px solid var(--vp-c-divider); box-shadow: 0 12px 32px rgba(0, 0, 0, 0.25); max-width: 100%;" />
</p>

## Tài liệu hướng dẫn Tiếng Việt

Toàn bộ tài liệu kiến trúc, hướng dẫn dùng CLI, {{ siteStats.quality_gates_count }} cổng kiểm định và cách tích hợp thực tế cho đội QA:

<div class="synapse-guide-grid">
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/quickstart">
    <div class="synapse-guide-card-title">⚡ Bắt đầu nhanh cho đội QC</div>
    <p class="synapse-guide-card-desc">3 lệnh hàng ngày cho Manual QC và 4 lệnh chốt chặn cho Automation QC, dùng được ngay.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/architecture">
    <div class="synapse-guide-card-title">🏗️ Tổng quan kiến trúc</div>
    <p class="synapse-guide-card-desc">Kiến trúc lõi của Synapse Hub, luồng điều phối /solo và cách thiết kế các chốt chặn kiểm định.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/quality-gates">
    <div class="synapse-guide-card-title">🛡️ {{ siteStats.quality_gates_count }} cổng kiểm định DoD</div>
    <p class="synapse-guide-card-desc">Tiêu chuẩn chặn test pass ảo, sleep cứng, vi phạm Clean POM, lỗi UTF-8 BOM và lộ secret.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/cli-reference">
    <div class="synapse-guide-card-title">💻 Cẩm nang lệnh CLI</div>
    <p class="synapse-guide-card-desc">Chi tiết {{ siteStats.core_cli_count }} lệnh cốt lõi, {{ siteStats.namespaces_count }} nhóm lệnh mở rộng (namespace) và các ví dụ chạy thực tế.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/ci-cd-integration">
    <div class="synapse-guide-card-title">🚀 Tích hợp CI/CD, SARIF &amp; Homebrew</div>
    <p class="synapse-guide-card-desc">Cấu hình mẫu cho GitHub Actions, GitLab CI, Jenkins, gắn cảnh báo PR và xuất file SARIF.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/mcp-setup">
    <div class="synapse-guide-card-title">🔌 Kết nối MCP Server</div>
    <p class="synapse-guide-card-desc">Hướng dẫn kết nối Synapse Hub vào Cursor, Claude Code, Antigravity và Windsurf qua MCP.</p>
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

## Cài đặt nhanh (v{{ siteStats.version }})

::: code-group

```bash [Homebrew (macOS / Linux)]
brew install teevee98/tap/synapse-hub
synapse verify --sarif-out reports/synapse_quality.sarif
```

```bash [Chạy ngay bằng NPX (không cần cài)]
npx @teevee98/synapse-hub verify --fast
```

```yaml [GitHub Action (Cảnh báo PR + SARIF)]
- name: Synapse Hub Quality Sentinel
  uses: TeeVee98/Synapse-Hub@v5
  with:
    mode: target
    pr-annotations: both
    upload-sarif: "true"
```

:::

## Tra cứu nhanh {#interactive-playground}

Tìm nhanh **{{ siteStats.skills_count }} kỹ năng QA**, ghép câu lệnh cho **{{ siteStats.core_cli_count }} lệnh CLI cốt lõi**, hoặc dán đoạn code test để quét thử **QA Linter & SARIF v2.1.0** ngay trên trình duyệt (xử lý phía client, không gửi code ra ngoài).

<InteractivePlayground />
