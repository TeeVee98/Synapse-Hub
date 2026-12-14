---
layout: home

hero:
  name: "Synapse Hub"
  text: "Enterprise AI QA Intelligence Hub"
  tagline: "v{version} · {skills_count} Modular Skills · {gates_count} DoD Quality Gates · {cli_count} Core CLI · GitHub PR Annotations & SARIF Code Scanning"
  image:
    src: /hero-emblem.svg
    alt: Synapse Hub — {skills_count} Skills, {gates_count} DoD Quality Gates, {cli_count} Core CLI & SARIF v2.1.0
  actions:
    - theme: brand
      text: Interactive Playground
      link: /#interactive-playground
    - theme: alt
      text: Browse {skills_count} Skills
      link: /skills/
    - theme: alt
      text: "{cli_count} Core CLI"
      link: /cli/
    - theme: alt
      text: CI/CD & SARIF Guide
      link: /guide/ci-cd-integration

features:
  - icon: 🛡️
    title: PR Inline Annotations & SARIF v2.1.0
    details: Drop in TeeVee98/Synapse-Hub GitHub Action for SonarQube/CodeQL-grade inline PR annotations and GitHub Security Code Scanning alerts.
    link: /guide/ci-cd-integration
    linkText: CI/CD & SARIF Guide
  - icon: 🧠
    title: "{skills_count} Enterprise QA Skills"
    details: Progressive-disclosure skills covering Playwright Clean POM, Mobile (Appium/Maestro, OWASP MASVS v2.1, Android Vitals/MetricKit), API Contracts, Security DAST, WCAG 2.2, k6/JMeter Load, Manual ISO 29119-3, and MCP QA.
    link: /skills/
    linkText: Explore {skills_count} Skills
  - icon: ⚡
    title: "{cli_count} Core CLI + Homebrew Tap"
    details: Install standalone SLSA-attested binaries via Homebrew (brew install teevee98/tap/synapse-hub), PyPI, Docker GHCR, or zero-install npx.
    link: /cli/
    linkText: View {cli_count} Core CLI
  - icon: 🎯
    title: "{gates_count} DoD Quality Gates"
    details: Zero fake-passes, zero swallowed exceptions, zero static sleeps, dynamic mutation testing (>= 80%), and strict credential isolation.
    link: /guide/quality-gates
    linkText: Read {gates_count} Quality Gates
---

<script setup>
import siteStats from './generated/site-stats.json'
</script>

## 22-Second Walkthrough

See Synapse Hub block an AI-generated fake-pass PR with inline annotations, fix it in VS Code with 1-click Quick Fix, and re-run all 11 DoD Quality Gates + SARIF:

<p align="center">
  <img src="/synapse-demo.webp" alt="Synapse Hub 22-second demo: GitHub PR blocks AI fake-pass test, 1-click Quick Fix in VS Code, and 11/11 DoD Quality Gates pass" style="border-radius: 12px; border: 1px solid var(--vp-c-divider); box-shadow: 0 12px 32px rgba(0, 0, 0, 0.25); max-width: 100%;" />
</p>

## Quick Install (v{{ siteStats.version }})

::: code-group

```bash [Homebrew (macOS / Linux)]
brew install teevee98/tap/synapse-hub
synapse verify --sarif-out reports/synapse_quality.sarif
```

```bash [Zero-Install NPX]
npx @teevee98/synapse-hub verify --fast
```

```yaml [GitHub Action (PR Annotations + SARIF)]
- name: Synapse Hub Quality Sentinel
  uses: TeeVee98/Synapse-Hub@v5
  with:
    mode: target
    pr-annotations: both
    upload-sarif: "true"
```

:::

## Interactive Playground {#interactive-playground}

Explore all **{{ siteStats.skills_count }} Skills**, build commands for the **{{ siteStats.core_cli_count }} Core CLI**, or test **live PR Inline Annotations & SARIF v2.1.0** directly in your browser (100% client-side, zero backend).

<InteractivePlayground />
