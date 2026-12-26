---
layout: home

hero:
  name: "Synapse Hub"
  text: "Từ yêu cầu đến kết quả kiểm thử"
  tagline: "Thiết kế ca kiểm thử, chạy trên máy và xem bằng chứng cho từng lỗi."
  image:
    src: /hero-emblem.vi.svg
    alt: Synapse Hub — {skills_count} kỹ năng QA, {gates_count} cổng DoD, {cli_count} lệnh CLI & SARIF v2.1.0
  actions:
    - theme: brand
      text: Bắt đầu nhanh
      link: /vi/guide/quickstart
    - theme: alt
      text: Tra cứu nhanh
      link: /vi/#interactive-playground

features:
  - icon: '<svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg>'
    title: "Cổng chất lượng"
    details: "Phát hiện test xanh giả, lỗi bị bỏ qua và thông tin nhạy cảm."
    link: /vi/guide/quality-gates
    linkText: Xem chi tiết {gates_count} cổng DoD
  - icon: '<svg data-hub-icon="skills" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z M19 2v6m-3-3h6"/></svg>'
    title: "Kỹ năng QA"
    details: "Chọn quy trình cho web, API, di động và kiểm thử thủ công."
    link: /vi/skills/
    linkText: Xem danh mục {skills_count} kỹ năng
  - icon: '<svg data-hub-icon="agent" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 3v4M6 7h12q2 0 2 2v9q0 2-2 2H6q-2 0-2-2V9q0-2 2-2M2 12v3m20-3v3M9 12v1m6-1v1m-5 4h4"/></svg>'
    title: "Trợ lý AI và MCP"
    details: "Kết nối trợ lý trong IDE với các công cụ kiểm thử."
    link: /vi/guide/mcp-setup
    linkText: Xem hướng dẫn AI & MCP
  - icon: '<svg data-hub-icon="terminal" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5h18v14H3zM7 9l3 3-3 3m6 0h4"/></svg>'
    title: "CLI và CI/CD"
    details: "Kiểm tra dự án tại máy hoặc ngay trong pull request."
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
    <div class="synapse-guide-card-title"><svg data-hub-icon="bolt" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 2 4 14h7l-1 8 10-13h-7z"/></svg> Bắt đầu nhanh cho đội QC</div>
    <p class="synapse-guide-card-desc">3 lộ trình trọng tâm cho Automation CI, Trợ lý AI và Manual QA Excel — dùng được ngay.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/architecture">
    <div class="synapse-guide-card-title"><svg data-hub-icon="network" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4m-6 4v-4h12v4"/></svg> Tổng quan kiến trúc</div>
    <p class="synapse-guide-card-desc">Kiến trúc lõi của Synapse Hub, luồng điều phối /solo và cách thiết kế các chốt chặn kiểm định.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/quality-gates">
    <div class="synapse-guide-card-title"><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg> {{ siteStats.quality_gates_count }} cổng kiểm định DoD</div>
    <p class="synapse-guide-card-desc">Tiêu chuẩn chặn test xanh giả, sleep cứng, vi phạm Clean POM, lỗi UTF-8 BOM và lộ secret.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/cli-reference">
    <div class="synapse-guide-card-title"><svg data-hub-icon="terminal" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5h18v14H3zM7 9l3 3-3 3m6 0h4"/></svg> Cẩm nang lệnh CLI</div>
    <p class="synapse-guide-card-desc">Chi tiết {{ siteStats.core_cli_count }} lệnh cốt lõi, {{ siteStats.namespaces_count }} nhóm lệnh mở rộng (namespace) và các ví dụ chạy thực tế.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/ci-cd-integration">
    <div class="synapse-guide-card-title"><svg data-hub-icon="runs" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 4l14 8-14 8z"/></svg> Tích hợp CI/CD &amp; SARIF</div>
    <p class="synapse-guide-card-desc">Cấu hình mẫu cho GitHub Actions, GitLab CI, Jenkins, gắn cảnh báo PR và xuất báo cáo SARIF.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/mcp-setup">
    <div class="synapse-guide-card-title"><svg data-hub-icon="plug" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M9 3v5m6-5v5M5 8h14M7 8v4a5 5 0 0 0 10 0V8m-5 9v4"/></svg> Kết nối 6 AI IDE &amp; MCP Server</div>
    <p class="synapse-guide-card-desc">Cấu hình cho OpenAI Codex, Claude Code, Cursor, Windsurf, GitHub Copilot và Antigravity qua MCP.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/contributing">
    <div class="synapse-guide-card-title"><svg data-hub-icon="team" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 21v-2q0-4 7-4t7 4v2M17 5q5 3 0 6M18 15q4 1 4 5"/></svg> Hướng dẫn đóng góp &amp; Góp ý</div>
    <p class="synapse-guide-card-desc">Báo bug, góp ý tưởng không cần viết code, hỏi đáp trên Discussions hoặc gửi Pull Request vào dự án.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/skills/">
    <div class="synapse-guide-card-title"><svg data-hub-icon="book" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14"/></svg> {{ siteStats.skills_count }} kỹ năng QA &amp; {{ siteStats.adr_count }} ADRs</div>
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
