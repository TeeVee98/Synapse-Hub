---
layout: home

hero:
  name: "Synapse Hub"
  text: "Enterprise AI QA Intelligence Hub"
  tagline: "51 Modular Skills · 11 DoD Quality Gates · 14 Core CLI · GitHub PR Annotations & SARIF Code Scanning"
  image:
    src: /hero-emblem.svg
    alt: Synapse Hub — 51 Skills, 11 DoD Quality Gates, 14 Core CLI & SARIF v2.1.0
  actions:
    - theme: brand
      text: Interactive Playground
      link: /#interactive-playground
    - theme: alt
      text: Browse 51 Skills
      link: /skills/
    - theme: alt
      text: 14 Core CLI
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
    title: 51 Enterprise QA Skills
    details: Progressive-disclosure skills covering Playwright Clean POM, Mobile (Appium/Maestro, OWASP MASVS v2.1, Android Vitals/MetricKit), API Contracts, Security DAST, WCAG 2.2, k6/JMeter Load, Manual ISO 29119-3, and MCP QA.
    link: /skills/
    linkText: Explore 51 Skills
  - icon: ⚡
    title: 14 Core CLI + Homebrew Tap
    details: Install standalone SLSA-attested binaries via Homebrew (brew install teevee98/tap/synapse-hub), PyPI, Docker GHCR, or zero-install npx.
    link: /cli/
    linkText: View 14 Core CLI
  - icon: 🎯
    title: 11 DoD Quality Gates
    details: Zero fake-passes, zero swallowed exceptions, zero static sleeps, dynamic mutation testing (>= 80%), and strict credential isolation.
    link: /guide/quality-gates
    linkText: Read 11 Quality Gates
---

## Quick Install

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

Explore all **51 Skills**, build commands for the **14 Core CLI**, or test **live PR Inline Annotations & SARIF v2.1.0** directly in your browser (100% client-side, zero backend).

<InteractivePlayground />
