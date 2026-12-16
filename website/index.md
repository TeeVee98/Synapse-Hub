---
layout: home

hero:
  name: "Synapse Hub"
  text: "Turn requirements into evidence-backed tests"
  tagline: "v{version} · {skills_count} QA Skills · {gates_count} DoD Quality Gates · 7 AI Workflows · Standalone Local CLI"
  image:
    src: /hero-emblem.svg
    alt: Synapse Hub — {skills_count} Skills, {gates_count} DoD Quality Gates, {cli_count} Core CLI & SARIF v2.1.0
  actions:
    - theme: brand
      text: Quick Lookup
      link: /#interactive-playground
    - theme: alt
      text: Quick Start
      link: /guide/quickstart
    - theme: alt
      text: "Browse {skills_count} Skills"
      link: /skills/
    - theme: alt
      text: "{cli_count} Core CLI"
      link: /cli/

features:
  - icon: 🎯
    title: "{gates_count} Honest DoD Quality Gates"
    details: Catch fake-pass tests (0 assertions), static sleeps, Clean POM violations, leaked secrets, and weak assertions. Explicitly distinguishes PASS, SKIPPED, and PARTIAL_VERIFICATION.
    link: /guide/quality-gates
    linkText: Read {gates_count} Quality Gates
  - icon: 🧠
    title: "{skills_count} QA Skills & 7 End-to-End Workflows"
    details: Covers Playwright Clean POM, API, Mobile, Security DAST, WCAG 2.2, Load Testing, and Manual QA Excel (ISO 29119-3) across 7 structured workflows from /manual and /super-plan to /ship.
    link: /skills/
    linkText: Explore {skills_count} Skills
  - icon: 🤖
    title: 6 AI Assistants & MCP Server
    details: Project-scoped setup for OpenAI Codex, Claude Code, Cursor, Windsurf, GitHub Copilot, and Antigravity plus a stdio MCP server exposing tools directly to your assistant.
    link: /guide/mcp-setup
    linkText: Read AI & MCP Setup
  - icon: 🛡️
    title: Standalone CLI, VS Code & CI/CD
    details: Run locally via npx, npm, Python CLI (agent-qa), or drop in TeeVee98/Synapse-Hub GitHub Action for PR feedback and SARIF output — zero API keys or AI subscription required.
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
    <div class="synapse-guide-card-title">⚡ QA Quickstart</div>
    <p class="synapse-guide-card-desc">3 focused tracks for Test Automation &amp; CI, AI Assistant Setup, and Manual QA Excel.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/architecture">
    <div class="synapse-guide-card-title">🏗️ Architecture Overview</div>
    <p class="synapse-guide-card-desc">Core design of Synapse Hub, the /solo verification loop, and deterministic harness sensors.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/quality-gates">
    <div class="synapse-guide-card-title">🛡️ {{ siteStats.quality_gates_count }} DoD Quality Gates</div>
    <p class="synapse-guide-card-desc">Rules catching fake passes, static sleeps, Clean POM breaks, UTF-8 BOM, and leaked secrets.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/cli-reference">
    <div class="synapse-guide-card-title">💻 CLI Reference</div>
    <p class="synapse-guide-card-desc">{{ siteStats.core_cli_count }} core commands, {{ siteStats.namespaces_count }} extension namespaces, and real execution examples.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/ci-cd-integration">
    <div class="synapse-guide-card-title">🚀 CI/CD &amp; SARIF Integration</div>
    <p class="synapse-guide-card-desc">Ready-to-use workflows for GitHub Actions, GitLab CI, Jenkins, PR feedback, and SARIF export.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/mcp-setup">
    <div class="synapse-guide-card-title">🔌 6 AI IDEs &amp; MCP Server</div>
    <p class="synapse-guide-card-desc">Connect OpenAI Codex, Claude Code, Cursor, Windsurf, GitHub Copilot, and Antigravity via MCP.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/guide/contributing">
    <div class="synapse-guide-card-title">🤝 Contributing &amp; Feedback</div>
    <p class="synapse-guide-card-desc">Report bugs, share ideas without writing code, ask questions on Discussions, or submit a PR.</p>
  </a>
  <a class="synapse-guide-card" href="/Synapse-Hub/skills/">
    <div class="synapse-guide-card-title">📚 {{ siteStats.skills_count }} QA Skills &amp; {{ siteStats.adr_count }} ADRs</div>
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
