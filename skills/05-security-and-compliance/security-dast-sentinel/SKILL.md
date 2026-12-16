---
name: security-dast-sentinel
description: "Run dynamic security audits: OWASP Top 10, security headers, BOLA/IDOR, and token leakage. Use when running or planning DAST and security scans against a target app."
category: verification_and_resilience
version: "1.0.0"
policies:
  network: sandbox-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "OWASP Top 10:2025 & OWASP ASVS 5.0"
last_verified: "2026-12-16"
freshness_ttl_days: 90
upstream_refs:
  - "https://owasp.org/www-project-top-ten/"
  - "https://owasp.org/www-project-web-security-testing-guide/latest/"
---
# Security DAST Sentinel & Enterprise Security Audit Harness

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Run dynamic security audits: OWASP Top 10, security headers, BOLA/IDOR, and token leakage. Use when running or planning DAST and security scans against a target app.
- **Activation Scope:** Domain workflows for `05-security-and-compliance` involving `security-dast-sentinel`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT perform destructive DAST fuzzing or injection against unapproved production endpoints.
- Do NOT bypass the 5-layer authorization and consent guardrails.
- Do NOT report false-positive vulnerability warnings without verifying reproducible evidence.
- **Sibling Skill Boundaries:**
  - skillspector-security-guard audits skill and script security; security-dast-sentinel conducts dynamic application security testing (OWASP Top 10).

---

## 3. Ordered Execution Workflow

> **Purpose:** Automated Dynamic Application Security Testing (DAST), defensive runtime verification, and mathematical security audit orchestration across enterprise web applications, APIs, and AI agent swarms. Bridges functional automated testing with OWASP Top 10 compliance gates and Cloudflare 6-Phase audit rigor.
>
> [!IMPORTANT] Authorization & Scope of Engagement
> Dynamic security testing and fuzzing must **ONLY** be conducted against environments, domains, and applications for which explicit written authorization and testing agreements are established. Never direct automated security payloads or fuzzers against third-party production infrastructure.

---

### 6-Phase Security Audit FSM (Cloudflare Enterprise Pattern)

<!-- classification: illustrative -->
```text
Phase 1: Reconnaissance ──► Phase 2: Hunting Waves ──► Phase 3: Candidate Validation
         │                            │                               │
         ▼                            ▼                               ▼
  Coverage Ledger               Attack Classes                 Local Proof / POC
 (tools/security_coverage_ledger) (ATTACK-CLASSES.md)          (Zero Fake Passes)
         │                            │                               │
         ▼                            ▼                               ▼
Phase 6: Reporting      ◄── Phase 5: Verification  ◄── Phase 4: Structured Findings
```

1. **Phase 1: Reconnaissance & Attack Surface Mapping**:
   Enumerate attack surface boundaries, components, and subsystems:
   `Coverage Unit = Surface × Boundary × Subsystem × Attack Class [× Lifecycle]`
   Initialize and track mathematical coverage via `tools/security/security_coverage_ledger.py`:
<!-- classification: illustrative -->
```bash
   python tools/security/security_coverage_ledger.py init -f coverage-ledger.json
   python tools/security/security_coverage_ledger.py add -f coverage-ledger.json -s "web_api" -b "auth" --subsystem "billing" -a "idor"
```
2. **Phase 2: Coverage-Led Hunting Waves**:
   Organize hunting into structured waves (Wave 1: core boundaries, Wave 2: integrations, Wave 3: edge cases). Refer to [**Attack Classes Taxonomy (`references/ATTACK-CLASSES.md`)**](references/ATTACK-CLASSES.md).
3. **Phase 3: Candidate Validation**:
   Validate candidates through bounded local checks and source AST analysis. Never report a candidate without proving the broken code boundary and observable unauthorized consequence.
4. **Phase 4: Structured Findings Output**:
   Record findings in structured formats: `confirmed` (complete local proof), `needs_validation` (unobservable deployment/cloud configuration), or `rejected`.
5. **Phase 5: Record Verification**:
   Verify coverage state invariants: ensure every covered unit has assigned agent ownership, reviewed file paths, and local assertions.
<!-- classification: illustrative -->
```bash
   python tools/security/security_coverage_ledger.py validate coverage-ledger.json
```
6. **Phase 6: Target-Neutral Reporting**:
   Generate mathematical metrics and final risk summaries:
<!-- classification: illustrative -->
```bash
   python tools/security/security_coverage_ledger.py summary coverage-ledger.json
```

---

### Core Defensive Scope & OWASP Top 10

| OWASP Category | Threat Vector | Automated Defensive Check | Assertion Target |
| :--- | :--- | :--- | :--- |
| **A01: Broken Access Control** | BOLA / IDOR | Swapping User A token into User B resource URI | HTTP `403` or `404` (Never `200`) |
| **A01: Broken Access Control** | CORS Misconfiguration | Sending untrusted `Origin` with `Credentials: include` | Must NOT reflect origin with `Credentials: true` |
| **A02: Cryptographic Failures** | Missing HSTS | Inspecting headers on HTTPS endpoints | `Strict-Transport-Security: max-age=...` |
| **A05: Security Misconfiguration** | Missing Security Headers | Passive audit on page navigations & API responses | CSP, X-Frame-Options, nosniff |
| **A05: Security Misconfiguration** | Verbose Error Disclosure | Fuzzing invalid inputs to trigger errors | Response must NOT contain `SQLException` or stacktrace |
| **A09: Logging & Secrets Leak** | Sensitive Data Leakage | Regex scan on responses and local storage | Zero plaintext passwords, API keys, or private keys |

---

### Automated Security Headers Audit

Automated DAST verification enforces mandatory HTTP security headers (`Strict-Transport-Security`, `Content-Security-Policy`, `X-Frame-Options`, `X-Content-Type-Options`) to prevent clickjacking, MIME sniffing, and insecure transport.

👉 **Executable Recipes:** Full Playwright TypeScript test cases are maintained in [**DAST Recipes (`references/dast_recipes.ts`)**](references/dast_recipes.ts).

---

### BOLA / IDOR Defense Check

Automated cross-tenant authorization checks verify that Tenant B cannot access Tenant A resources (returning `403` or `404`, never `200`).

👉 **Executable Recipes:** Full Playwright TypeScript test cases are maintained in [**DAST Recipes (`references/dast_recipes.ts`)**](references/dast_recipes.ts).

---

### Environment Allowlist Guard

- Automated security checks, fuzzing (`tools/api/api_fuzzer.py`), and DB sandboxing (`tools/hub/db_sandbox.py`) enforce default-deny allowlists loaded from `synapse.config.json::security.allowed_pentest_hosts` via `PentestScopeGuard`.
- Production domains (`prod.*`, `live.*`) and cloud metadata endpoints (`AWS IMDS / link-local 169.254.0.0/16`) are unconditionally blocked; active scans additionally require a single-use cryptographic `ConsentGrant` (`--confirm-pentest-scope`).

---

### Passive vs Active Scan Taxonomy & Severity Levels

> *Adapted from the OWASP ZAP scanning model (Apache-2.0, zaproxy/zaproxy).*

Structure every DAST engagement in two phases, and severity-tag every finding
so CI can gate on risk instead of raw counts:

| Phase | Traffic | Purpose | Hub Tooling |
| :--- | :--- | :--- | :--- |
| **Passive** | Zero traffic | Audit the OpenAPI/Swagger contract pre-flight: mutating endpoints without declared auth, unprotected admin paths, unbounded string props | `agent-qa fuzz-api --mode passive` |
| **Active** | Controlled attacks | Dispatch fuzz vectors against staging and evaluate the defect oracle | `agent-qa fuzz-api` (allowlist-guarded) |

Severity ladder: `CRITICAL` (stacktrace/DB leak, auth bypass) →
`HIGH` (server crash 5xx, unprotected sensitive path) → `MEDIUM` (connection
errors, unverified targets) → `LOW` (SLA breaches, unbounded input) → `INFO`.

Rules:
1. **Never skip passive** — a contract that leaks an admin route costs zero requests to find; active scan only after passive findings are triaged.
2. **Gate on CRITICAL alone** — a run with any CRITICAL alarm fails CI regardless of total counts.
3. **An untested endpoint must never PASS** — connection failures are `CONNECTION_ERROR` findings, not green results (Truth Anchor).
4. **OpenAPI-driven breadth** — ingest the spec (JSON) so every path/method is enumerated; combine with authentication scripts from `auth-session-and-cookie-manager` before active scanning.

---

### AI, LLM & Agentic Security Hardening (Cloudflare Defense Pattern)

For systems with integrated LLMs, tool-calling agents, or MCP servers, inspect:
- [**Attack Classes Taxonomy (`references/ATTACK-CLASSES.md`)**](references/ATTACK-CLASSES.md): Core vulnerability categories across Injection, Access Control, File Handling, Cryptography, Business Logic, and Feature Abuse.
- [**AI & Agent Security Hunting Guide (`references/AI-AND-LLM.md`)**](references/AI-AND-LLM.md): Auditing indirect injection, persistent memory poisoning, tool-argument downstream sink execution, confused-deputy authorization, tool-schema disagreement, unbounded action loops, and MCP identity confusion.

---

### OWASP ASVS 4.0.3, CVSS v3.1/v4.0 & Regulatory Compliance
- Execute automated Level 1 ASVS probes and checklist generation via `tools/security/asvs_auditor.py` (`agent-qa asvs --probe <url> --level 1`).
- Compute quantitative CVSS Base/Temporal vectors and qualitative severity ratings via `tools/security/cvss_calculator.py` (`agent-qa cvss "<vector>"`).
- Audit regulatory privacy and payment requirements via `tools/security/regulatory_compliance.py` (`agent-qa compliance`):
  - **GDPR / PDPA:** Right to be Forgotten (Article 17) and Consent logs (Article 7).
  - **PCI-DSS v4.0:** Requirement 3.4 (PAN Masking with Luhn validation) and Requirement 3.2 (CVV exclusion).
  - **ISO 15489:** Electronic Records Management retention period verification.

---

### Passive-only report

Use this format when the requested scope is document review or when active authorization is unavailable. Review supplied contracts and captured artifacts offline.

| Field | Example |
|---|---|
| Mode and scope | Passive-only review of the supplied API contract and redacted header captures for the specified endpoints and build. |
| Evidence reviewed | Contract revision, operation IDs, capture timestamps, and source artifact links. |
| Findings | Documented inconsistencies with evidence references and proposed remediations. |
| Untested checks | Runtime access controls, redirect behavior, and other checks requiring interaction. Mark them untested and record the scope or authorization reason. |
| Verdict | Passive review complete for the listed artifacts. Record missing evidence as a coverage gap. |

### 2026 Baseline Alignment (OWASP Top 10:2025, ASVS 5.0 & WSTG v4.2)
- Map DAST findings to **OWASP Top 10:2025**, **ASVS 5.0**, and **WSTG v4.2** (`WSTG-APIT-01` GraphQL). Deep matrix: [upstream_updates.md](references/upstream_updates.md) | probe: [wstg_v42_graphql_dast_probe.py](examples/wstg_v42_graphql_dast_probe.py).

## 4. Verification Points & DoD

1. Passive-only reviews record the evidence scope, findings, and untested checks using the format above.
2. Any authorized runtime assessment records its separate scope, consent, and checks actually executed. Validate the target against the configured allowlist (`tools/security/pentest_scope_guard.py --validate-url <url> --json`) and consent grant before any active activity.
3. Record sensitive-data exposure findings for the evidence examined, scan Python/NPM dependencies (`tools/security/security_scanner.py --strict --json`), and redact identifiers in the report.
4. Document finding severity and remediation with evidence appropriate to the review mode.
5. Generate an SPDX 2.3 Software Bill of Materials (`tools/report/generate_sbom.py`) for dependency supply-chain traceability when releasing or auditing third-party packages.

---

## 5. Handoff Protocol

- **Deliverables:** Passive review or authorized runtime assessment report with a coverage statement, evidence references, and remediation guidance.
- **Next Subagent:** quality-gatekeeper
- **Output Format:** Passive scope and findings in Markdown or structured JSON. Use sanitized SARIF/JSON for observed runtime findings.
