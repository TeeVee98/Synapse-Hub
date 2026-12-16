<!--
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
-->

# OWASP WSTG v4.2, ASVS 5.0 & MASTG v2.0.0 Security Audit Reference

> **Sources:** [OWASP WSTG v4.2](https://owasp.org/www-project-web-security-testing-guide/v42/) | [OWASP ASVS 5.0](https://owasp.org/www-project-application-security-verification-standard/) | [OWASP MASTG v2.0.0](https://github.com/OWASP/owasp-mastg/releases/tag/v2.0.0)

## 1. WSTG-APIT-01: GraphQL API Security Test Matrix
| Check ID | Attack Vector | Probe Payload / Technique | Pass Criterion (Fail-Closed) |
| :--- | :--- | :--- | :--- |
| **GQL-01** | Introspection Disclosure | `{"query": "{ __schema { types { name } } }"}` | Disabled in production (`400`/`403` or `errors` without schema leakage) |
| **GQL-02** | Query Depth / Circular DoS | 10+ nested cyclic object edges (`user { friends { friends { ... } } }`) | Rejected by server depth limit (`<= 6`–`8`) before resolver fan-out |
| **GQL-03** | Alias / Batching Amplification | Array of 50+ aliased login/OTP mutations in one HTTP POST | Blocked by complexity/cost analyzer & batch size cap (`429`/`400`) |
| **GQL-04** | Field-Level BOLA / BOPLA | Request admin/other-tenant fields (`email`, `role`, `payoutAccount`) as standard user | Resolver enforces per-field RBAC; returns `null` + `FORBIDDEN` error |
| **GQL-05** | Field Suggestion Leakage | Query misspelled field `{ usre { id } }` | Suggestions (`Did you mean "user"?`) disabled in production |

## 2. Additional WSTG v4.2 & ASVS 5.0 High-Value Checks
- **`WSTG-CONF-06` (HTTP Method Overriding):** Send `POST` with `X-HTTP-Method-Override: DELETE` or `X-Method-Override: PUT` against read-only routes; verify gateways do not bypass RBAC rules.
- **`WSTG-SESS-09` (Session Hijacking) & `WSTG-ATHZ-02` (Authorization Bypass):** Verify session rotation on privilege escalation, `HttpOnly`/`Secure`/`SameSite` flags, and direct API enforcement.
- **`WSTG-INPV-11.1` (Local File Inclusion) & SSRF:** Probe encoded path-traversal sequences (`..%2f..%2f` to OS config targets) and cloud instance metadata endpoints (IMDSv2 link-local address) against allowlisted localhost/staging targets only.

## 3. OWASP MASTG v2.0.0 Modular Structure (Mobile QA)
MASTG v2.0.0 (completed 2026) organizes mobile verification into machine-readable cross-linked artifacts:
- **`MASVS`** (Verification Standard categories: `MASVS-STORAGE`, `MASVS-CRYPTO`, `MASVS-AUTH`, `MASVS-NETWORK`, `MASVS-PLATFORM`) -> **`MASWE`** (Weaknesses) -> **`MASTG-TEST`** (Atomic test cases & demos).
- **Mandatory E2E Mobile Checks:** Verify sensitive tokens are never written to plain `SharedPreferences`/`UserDefaults`, validate TLS certificate pinning, and fuzz exported Android intents / iOS universal links.

See runnable GraphQL security probe: [wstg_v42_graphql_dast_probe.py](../examples/wstg_v42_graphql_dast_probe.py).
