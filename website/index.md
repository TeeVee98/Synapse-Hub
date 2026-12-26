---
layout: home

hero:
  name: "Synapse Hub"
  text: "From requirements to verified tests"
  tagline: "Design cases, run checks locally and inspect the evidence behind each failure."
  image:
    src: /hero-emblem.svg
    alt: Synapse Hub — {skills_count} Skills, {gates_count} DoD Quality Gates, {cli_count} Core CLI & SARIF v2.1.0
  actions:
    - theme: brand
      text: Quick Start
      link: /guide/quickstart
    - theme: alt
      text: Quick Lookup
      link: /#interactive-playground

features:
  - icon: '<svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg>'
    title: "Quality gates"
    details: "Catch false passes, hidden failures and exposed credentials."
    link: /guide/quality-gates
    linkText: Read {gates_count} Quality Gates
  - icon: '<svg data-hub-icon="skills" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z M19 2v6m-3-3h6"/></svg>'
    title: "QA skills"
    details: "Choose workflows for web, API, mobile and manual testing."
    link: /skills/
    linkText: Explore {skills_count} Skills
  - icon: '<svg data-hub-icon="agent" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 3v4M6 7h12q2 0 2 2v9q0 2-2 2H6q-2 0-2-2V9q0-2 2-2M2 12v3m20-3v3M9 12v1m6-1v1m-5 4h4"/></svg>'
    title: "AI assistants and MCP"
    details: "Connect an IDE assistant to project testing tools."
    link: /guide/mcp-setup
    linkText: Read AI & MCP Setup
  - icon: '<svg data-hub-icon="terminal" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5h18v14H3zM7 9l3 3-3 3m6 0h4"/></svg>'
    title: "CLI and CI/CD"
    details: "Check your project locally or on each pull request."
    link: /guide/ci-cd-integration
    linkText: Read CI/CD & SARIF Guide
---

<script setup>
import siteStats from './generated/site-stats.json'
</script>

## 22-Second Walkthrough

See an illustrated scenario of Synapse Hub flagging an AI-generated fake-pass PR with inline annotations, refactoring in VS Code with 1-click Quick Fix to Clean POM, and re-running the DoD Quality Gates:

<p align="center">
  <img src="/synapse-demo.webp" alt="Synapse Hub 22-second walkthrough: PR blocks fake-pass test, 1-click Quick Fix in VS Code to Clean POM, and DoD Quality Gates re-verified" style="border-radius: 12px; border: 1px solid var(--vp-c-divider); box-shadow: 0 12px 32px rgba(0, 0, 0, 0.25); max-width: 100%;" />
</p>

## Documentation Guides

Architecture references, CLI handbook, {{ siteStats.quality_gates_count }} quality gates, and practical integration guides for QA and engineering teams:

<div class="synapse-guide-grid">
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/quickstart">
    <div class="synapse-guide-card-title"><svg data-hub-icon="bolt" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M14 2 4 14h7l-1 8 10-13h-7z"/></svg> QA Quickstart</div>
    <p class="synapse-guide-card-desc">3 focused tracks for Test Automation &amp; CI, AI Assistant Setup, and Manual QA Excel.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/architecture">
    <div class="synapse-guide-card-title"><svg data-hub-icon="network" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4m-6 4v-4h12v4"/></svg> Architecture Overview</div>
    <p class="synapse-guide-card-desc">Core design of Synapse Hub, the /solo verification loop, and deterministic harness sensors.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/quality-gates">
    <div class="synapse-guide-card-title"><svg data-hub-icon="shield" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 11l3 3 5-5"/></svg> {{ siteStats.quality_gates_count }} DoD Quality Gates</div>
    <p class="synapse-guide-card-desc">Rules catching fake passes, static sleeps, Clean POM breaks, UTF-8 BOM, and leaked secrets.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/cli-reference">
    <div class="synapse-guide-card-title"><svg data-hub-icon="terminal" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3 5h18v14H3zM7 9l3 3-3 3m6 0h4"/></svg> CLI Reference</div>
    <p class="synapse-guide-card-desc">{{ siteStats.core_cli_count }} core commands, {{ siteStats.namespaces_count }} extension namespaces, and real execution examples.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/ci-cd-integration">
    <div class="synapse-guide-card-title"><svg data-hub-icon="runs" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 4l14 8-14 8z"/></svg> CI/CD &amp; SARIF Integration</div>
    <p class="synapse-guide-card-desc">Ready-to-use workflows for GitHub Actions, GitLab CI, Jenkins, PR feedback, and SARIF export.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/mcp-setup">
    <div class="synapse-guide-card-title"><svg data-hub-icon="plug" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M9 3v5m6-5v5M5 8h14M7 8v4a5 5 0 0 0 10 0V8m-5 9v4"/></svg> 6 AI IDEs &amp; MCP Server</div>
    <p class="synapse-guide-card-desc">Connect OpenAI Codex, Claude Code, Cursor, Windsurf, GitHub Copilot, and Antigravity via MCP.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/contributing">
    <div class="synapse-guide-card-title"><svg data-hub-icon="team" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 21v-2q0-4 7-4t7 4v2M17 5q5 3 0 6M18 15q4 1 4 5"/></svg> Contributing &amp; Feedback</div>
    <p class="synapse-guide-card-desc">Report bugs, share ideas without writing code, ask questions on Discussions, or submit a PR.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/skills/">
    <div class="synapse-guide-card-title"><svg data-hub-icon="book" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14"/></svg> {{ siteStats.skills_count }} QA Skills &amp; {{ siteStats.adr_count }} ADRs</div>
    <p class="synapse-guide-card-desc">Browse all {{ siteStats.skills_count }} skills across {{ siteStats.domains_count }} QA domains plus {{ siteStats.adr_count }} Architecture Decision Records.</p>
  </a>
</div>

## Quick Start (v{{ siteStats.version }})

::: code-group

```bash [NPX · Lint & Verify]
npx @teevee98/synapse-hub lint ./tests
npx @teevee98/synapse-hub init --profile standard --ci none --yes
npx @teevee98/synapse-hub verify . --config .synapse.json
```

```bash [Connect AI Assistant]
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

## Quick Lookup {#interactive-playground}

Explore all **{{ siteStats.skills_count }} QA Skills**, build commands for the **{{ siteStats.core_cli_count }} Core CLI**, or paste test code to run **Live QA Linter & SARIF v2.1.0** directly in your browser (100% client-side, zero backend).

<InteractivePlayground />
