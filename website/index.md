---
layout: home

hero:
  name: "Synapse Hub"
  text: "From requirements to test results"
  tagline: "Design test cases, run them locally and inspect the evidence behind each failure."
  actions:
    - theme: brand
      text: Get started
      link: /guide/quickstart
    - theme: alt
      text: Quick lookup
      link: /#interactive-playground

---

<script setup>
import HubShowcase from './.vitepress/theme/components/HubShowcase.vue'
import siteStats from './generated/site-stats.json'
</script>

<HubShowcase :version="siteStats.version">
<img loading="lazy" src="/synapse-demo.webp" alt="Flag a false pass, fix it in VS Code and run the checks again." />
</HubShowcase>

<div class="start-panel">
<div class="start-intro">
  <h2 id="quick-start">Run locally</h2>
  <p>Open a terminal in your project. Choose a task and copy the commands. Requires Node.js 18+ and Python 3.10+.</p>
  <a href="/Synapse-Hub/guide/quickstart">Installation guide →</a>
</div>
<div class="start-commands">

::: code-group

```bash [Automation]
npx @teevee98/synapse-hub doctor
npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub verify --tier fast
```

```bash [AI setup]
# Preview changes
npx @teevee98/synapse-hub setup --target . --dry-run
# Apply to this project
npx @teevee98/synapse-hub setup --target . --local-only --no-git-hook
```

```bash [Manual QA]
# Excel export requires openpyxl
npx @teevee98/synapse-hub export-excel -o cases.xlsx
```

```yaml [GitHub Actions]
- uses: TeeVee98/Synapse-Hub@v10.3.1
  with:
    mode: target
    tier: fast
    pr-comment: 'false'
    upload-sarif: 'false'
```

:::

</div>
</div>

## Task guides {#guides}

<div class="synapse-guide-grid">
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/quality-gates">
    <div class="synapse-guide-card-title"><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg>Quality gates</div>
    <p>Catch tests without assertions, swallowed errors and secrets in code.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/mcp-setup">
    <div class="synapse-guide-card-title"><svg data-hub-icon="agent" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 3v4M6 7h12q2 0 2 2v9q0 2-2 2H6q-2 0-2-2V9q0-2 2-2M2 12v3m20-3v3M9 12v1m6-1v1m-5 4h4"/></svg>Connect an AI assistant</div>
    <p>Set up MCP for Codex, Antigravity, Claude Code and other editors.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/ci-cd-integration">
    <div class="synapse-guide-card-title"><svg data-hub-icon="runs" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 4l14 8-14 8z"/></svg>Set up CI/CD</div>
    <p>Check pull requests and review findings in SARIF reports.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/cli-reference">
    <div class="synapse-guide-card-title"><svg data-hub-icon="terminal" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5h18v14H3zM7 9l3 3-3 3m6 0h4"/></svg>CLI reference</div>
    <p>Find commands, flags and report formats for your project.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/architecture">
    <div class="synapse-guide-card-title"><svg data-hub-icon="network" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4m-6 4v-4h12v4"/></svg>Explore the architecture</div>
    <p>Follow the checks and handoffs in a /solo run.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/contributing">
    <div class="synapse-guide-card-title"><svg data-hub-icon="team" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 21v-2q0-4 7-4t7 4v2M17 5q5 3 0 6M18 15q4 1 4 5"/></svg>Contribute to Hub</div>
    <p>Report a bug with evidence, suggest a feature or submit a pull request.</p>
  </a>
</div>

## Quick lookup {#interactive-playground}

<InteractivePlayground />
