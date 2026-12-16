<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# Upstream Security Knowledge Advisories (`security-dast-sentinel` L2 Reference)

### OWASP WSTG v4.2 & OWASP MASTG v2.0.0 (2026 Baseline)
- **Verified Date:** `2026-12-16`
- **Citations:**
  - [OWASP WSTG v4.2](https://owasp.org/www-project-web-security-testing-guide/v42/)
  - [OWASP MASTG v2.0.0](https://github.com/OWASP/owasp-mastg/releases/tag/v2.0.0)
- **Key Additions:**
  - **GraphQL API Testing (WSTG v4.2):** Include explicit introspection-exposure, batching/alias DoS, nested-depth exhaustion, and field-level authorization (BOLA/BOPLA) test scenarios during DAST runs.
  - **Mobile Security Baseline (MASTG v2.0.0):** Align hybrid/mobile API security checks with the completed 2026 MASTG v2 modular verification catalog.
