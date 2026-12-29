---
layout: home

hero:
  name: "Synapse Hub"
  text: "Từ yêu cầu đến kết quả kiểm thử"
  tagline: "Viết test case, chạy kiểm thử trên máy và xem bằng chứng khi có lỗi."
  actions:
    - theme: brand
      text: Bắt đầu nhanh
      link: /vi/guide/quickstart
    - theme: alt
      text: Tra cứu nhanh
      link: /vi/#interactive-playground

---

<script setup>
import HubShowcase from '../.vitepress/theme/components/HubShowcase.vue'
import siteStats from '../generated/site-stats.json'
</script>

<HubShowcase :version="siteStats.version">
<img loading="lazy" src="/synapse-demo.vi.webp" alt="Phát hiện test báo đạt sai, sửa trong VS Code và chạy lại kiểm tra." />
</HubShowcase>

<div class="start-panel">
<div class="start-intro">
  <h2 id="quick-start">Chạy thử trên máy</h2>
  <p>Mở terminal tại thư mục dự án. Chọn tác vụ rồi sao chép lệnh để chạy với Node.js 18+ và Python 3.10+.</p>
  <a href="/Synapse-Hub/vi/guide/quickstart">Hướng dẫn cài đặt →</a>
</div>
<div class="start-commands">

::: code-group

```bash [Kiểm thử]
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub verify --tier fast
```

```bash [Trợ lý AI]
# Xem trước thay đổi
npx @teevee98/synapse-hub setup --target . --dry-run
# Áp dụng cho dự án này
npx @teevee98/synapse-hub setup --target . --local-only --no-git-hook
```

```bash [Thủ công]
# Cần có openpyxl để xuất Excel
npx @teevee98/synapse-hub export-excel -o cases.xlsx
```

```yaml [GitHub Actions]
- uses: TeeVee98/Synapse-Hub@v10.5.0
  with:
    mode: target
    tier: fast
    pr-comment: 'false'
    upload-sarif: 'false'
```

:::

</div>
</div>

## Hướng dẫn theo tác vụ {#guides}

<div class="synapse-guide-grid">
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/quality-gates">
    <div class="synapse-guide-card-title"><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg>Kiểm tra chất lượng</div>
    <p>Tìm test thiếu bước xác minh, ngoại lệ bị bỏ qua và dữ liệu nhạy cảm trong mã.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/mcp-setup">
    <div class="synapse-guide-card-title"><svg data-hub-icon="agent" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 3v4M6 7h12q2 0 2 2v9q0 2-2 2H6q-2 0-2-2V9q0-2 2-2M2 12v3m20-3v3M9 12v1m6-1v1m-5 4h4"/></svg>Kết nối trợ lý AI</div>
    <p>Cấu hình MCP cho Codex, Antigravity, Claude Code và các IDE khác.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/ci-cd-integration">
    <div class="synapse-guide-card-title"><svg data-hub-icon="runs" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 4l14 8-14 8z"/></svg>Tích hợp CI/CD</div>
    <p>Chạy kiểm tra trên pull request và đọc cảnh báo từ báo cáo SARIF.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/cli-reference">
    <div class="synapse-guide-card-title"><svg data-hub-icon="terminal" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5h18v14H3zM7 9l3 3-3 3m6 0h4"/></svg>Tra cứu lệnh CLI</div>
    <p>Chọn lệnh, tham số và định dạng báo cáo phù hợp với dự án.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/architecture">
    <div class="synapse-guide-card-title"><svg data-hub-icon="network" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4m-6 4v-4h12v4"/></svg>Tìm hiểu kiến trúc</div>
    <p>Xem cách Hub điều phối các bước kiểm thử trong quy trình /solo.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/vi/guide/contributing">
    <div class="synapse-guide-card-title"><svg data-hub-icon="team" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 21v-2q0-4 7-4t7 4v2M17 5q5 3 0 6M18 15q4 1 4 5"/></svg>Đóng góp cho Hub</div>
    <p>Báo lỗi kèm bằng chứng, đề xuất tính năng hoặc gửi pull request.</p>
  </a>
</div>

## Tra cứu nhanh {#interactive-playground}

<InteractivePlayground />
