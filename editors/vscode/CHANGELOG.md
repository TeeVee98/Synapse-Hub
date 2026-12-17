<!--
SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
SPDX-License-Identifier: MIT
Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Changelog — Synapse Hub for VS Code & Cursor

All notable changes to the **Synapse Hub - Enterprise AI QA Sentinel** extension are documented here.
See the [full repository CHANGELOG](https://github.com/TeeVee98/Synapse-Hub/blob/main/CHANGELOG.md) for CLI, Skills, and Quality Gate updates.

---

## [5.9.5] - 2026-12-17

### Added
- **Native Get Started Walkthrough (`contributes.walkthroughs`):** Added a 3-step interactive onboarding walkthrough inside VS Code covering Environment Doctor, Fake-Pass Quick Fixes, and Suite Health / CI setup.
- **Marketplace Changelog & Branding:** Added dedicated `editors/vscode/CHANGELOG.md`, dark brand `galleryBanner` (`#0F172A`), and `qna` link pointing to GitHub Discussions.

### Fixed
- **Command Palette Titles:** Removed redundant `"Synapse Hub: "` prefixes from 14 commands that already declare `"category": "Synapse Hub"`, eliminating duplicate `Synapse Hub: Synapse Hub:` labels.
- **Marketplace Metadata Optimization:** Curated top 5 search `keywords` (`playwright`, `qa`, `testing`, `linter`, `clean-pom`) and removed the redundant `"Other"` category.

---

## [5.9.4] - 2026-12-17

### Changed
- **Marketplace README Overhaul:** Updated `editors/vscode/README.md` with Marketplace install instructions (`ext install teevee98.synapse-hub-vscode`), animated walkthrough demo, 3-group QA Sentinel Toolkit table, default keyboard shortcuts, full 7-setting reference, truthful LSP/Workspace Trust bounds, and corrected pytest paths.

---

## [5.9.3] - 2026-12-16

### Improved
- **Incremental Scan Acceleration:** Bundled content-hashed SHA-256 caching in the underlying linter and mutation engines for faster local scans.

---

## [5.8.1] - 2026-12-14

### Changed
- **Extension Icons & Demo Assets:** Updated `media/icon.png` (256x256) and `media/shield.svg` (24x24 Activity Bar vector) to match the Synapse neural S-logo across Marketplace and GitHub.

---

## [5.5.2] - 2026-12-13

### Changed
- **Automated OIDC Marketplace Publishing:** Wired VS Code Marketplace publishing directly into the unified single-verification release pipeline (`release.yml`).

---

## [5.3.0] - 2026-12-09

### Added
- **VS Code Extension 2.0:** Added inline CodeLens badges (`Run Impact`, `Mutate`, RTM IDs), bidirectional `REQ`/`AC`/`YC` Go-to-Definition, strict Workspace Trust isolation, and opt-in `synapse.enableLspBridge` stdio JSON-RPC bridge.
