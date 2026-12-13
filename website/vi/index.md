---
layout: home

hero:
  name: "Synapse Hub"
  text: "Trung Tâm Trí Tuệ QA AI Doanh Nghiệp"
  tagline: "51 Kỹ Năng Mô-đun · 11 Cổng Chất Lượng DoD · 14 Lệnh CLI Cốt Lõi · Chú Thích PR & Quét Mã SARIF"
  image:
    src: /hero-emblem.svg
    alt: Synapse Hub — 51 Kỹ Năng QA, 11 Cổng DoD, 14 Lệnh CLI & SARIF v2.1.0
  actions:
    - theme: brand
      text: Dùng Thử Playground
      link: /vi/#interactive-playground
    - theme: alt
      text: Hướng Dẫn Nhanh (3 Phút)
      link: /vi/guide/quickstart
    - theme: alt
      text: 51 Kỹ Năng QA
      link: /vi/skills/
    - theme: alt
      text: 14 Lệnh CLI
      link: /vi/cli/

features:
  - icon: 🛡️
    title: Chú Thích PR Nội Tuyến & SARIF v2.1.0
    details: Tích hợp GitHub Action TeeVee98/Synapse-Hub để gắn cảnh báo ngay trên dòng code PR và đồng bộ GitHub Security Code Scanning.
    link: /vi/guide/ci-cd-integration
    linkText: Xem hướng dẫn CI/CD & SARIF
  - icon: 🧠
    title: 51 Kỹ Năng QA Doanh Nghiệp
    details: Bao phủ Playwright Clean POM, Hợp đồng API, Bảo mật DAST, WCAG 2.2, Kiểm thử tải k6/JMeter, Manual ISO 29119-3 và MCP QA.
    link: /vi/skills/
    linkText: Khám phá 51 kỹ năng
  - icon: ⚡
    title: 14 Lệnh CLI Cốt Lõi & Homebrew Tap
    details: Cài đặt binary độc lập có chứng thực SLSA qua Homebrew, PyPI, Docker GHCR hoặc chạy tức thì bằng npx không cần cài đặt.
    link: /vi/cli/
    linkText: Tra cứu 14 lệnh CLI
  - icon: 🎯
    title: 11 Cổng Chất Lượng DoD
    details: Chặn tuyệt đối test pass ảo (0-assert), nuốt ngoại lệ, sleep cứng, kiểm thử đột biến trực tiếp (>= 80%) và chống lộ secret.
    link: /vi/guide/quality-gates
    linkText: Xem chi tiết 11 cổng DoD
---

## Thư Viện Tài Liệu Tiếng Việt

Toàn bộ tài liệu kiến trúc, cẩm nang CLI, cổng chất lượng và hướng dẫn triển khai cho đội ngũ QA Việt Nam:

<div class="synapse-guide-grid">
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/quickstart">
    <div class="synapse-guide-card-title">⚡ Hướng Dẫn Nhanh QC (3 Phút)</div>
    <p class="synapse-guide-card-desc">Lộ trình thực chiến 3 lệnh cho Manual QC và 4 lệnh hàng ngày cho Automation QC.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/architecture">
    <div class="synapse-guide-card-title">🏗️ Tổng Quan Kiến Trúc</div>
    <p class="synapse-guide-card-desc">Kiến trúc 6 lớp, bộ điều phối /solo, cơ chế khóa biên và triết lý Harness Engineering.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/quality-gates">
    <div class="synapse-guide-card-title">🛡️ 11 Cổng Chất Lượng DoD</div>
    <p class="synapse-guide-card-desc">Bộ tiêu chuẩn bắt buộc chặn test pass ảo, sleep tĩnh, vi phạm Clean POM và lộ mật khẩu.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/cli-reference">
    <div class="synapse-guide-card-title">💻 Cẩm Nang Lệnh CLI</div>
    <p class="synapse-guide-card-desc">Hướng dẫn chi tiết 14 lệnh cốt lõi, 4 namespace gateway và ví dụ cookbook thực tế.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/ci-cd-integration">
    <div class="synapse-guide-card-title">🚀 Tích Hợp CI/CD, SARIF &amp; Homebrew</div>
    <p class="synapse-guide-card-desc">Mẫu workflow GitHub Actions, GitLab CI, Jenkins, chú thích PR nội tuyến và tải SARIF.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/mcp-setup">
    <div class="synapse-guide-card-title">🔌 Cài Đặt MCP Server</div>
    <p class="synapse-guide-card-desc">Kết nối Synapse Hub với Cursor, Claude Code, Antigravity, Windsurf qua giao thức MCP.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/contributing">
    <div class="synapse-guide-card-title">🤝 Hướng Dẫn Đóng Góp</div>
    <p class="synapse-guide-card-desc">Quy trình tạo kỹ năng mới, tiêu chuẩn kiểm thử 4 kịch bản và gửi Pull Request.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/skills/">
    <div class="synapse-guide-card-title">📚 Danh Mục 51 Kỹ Năng &amp; 59 ADRs</div>
    <p class="synapse-guide-card-desc">Tra cứu toàn bộ 51 kỹ năng theo 11 lĩnh vực QA và hồ sơ quyết định kiến trúc.</p>
  </a>
</div>

## Cài Đặt Nhanh

::: code-group

```bash [Homebrew (macOS / Linux)]
brew install teevee98/tap/synapse-hub
synapse verify --sarif-out reports/synapse_quality.sarif
```

```bash [Chạy Ngay Không Cần Cài (NPX)]
npx @teevee98/synapse-hub verify --fast
```

```yaml [GitHub Action (Chú Thích PR + SARIF)]
- name: Synapse Hub Quality Sentinel
  uses: TeeVee98/Synapse-Hub@v5
  with:
    mode: target
    pr-annotations: both
    upload-sarif: "true"
```

:::

## Playground Tương Tác {#interactive-playground}

Khám phá **51 Kỹ Năng QA**, lắp ghép nhanh **14 Lệnh CLI Cốt Lõi**, hoặc chạy thử **Bộ Quét QA Linter & SARIF v2.1.0** ngay trên trình duyệt (100% phía client, không cần backend).

<InteractivePlayground />
