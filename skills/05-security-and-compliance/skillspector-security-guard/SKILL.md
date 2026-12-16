---
name: skillspector-security-guard
description: "Audit and verify AI agent skills, prompts, and MCP configurations against vulnerability vectors inspired by NVIDIA SkillSpector. Use when auditing skills and plugins for prompt-injection and security threats."
category: verification_and_resilience
version: "1.0.0"
policies:
  network: none
  shell: read-only
  filesystem: read-only
baseline_version: "OWASP LLM Top 10:2025 (LLM01-LLM10) & SkillSpector 71-Vector"
last_verified: "2026-12-16"
freshness_ttl_days: 60
upstream_refs:
  - "https://genai.owasp.org/"
---
# SkillSpector Security Guard — AI Agent Skill & MCP Static Security Sentinel

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.  
> **Heritage:** Inspired by and adapted from **[NVIDIA/SkillSpector](https://github.com/NVIDIA/SkillSpector)** (Apache 2.0).

---

## 1. Trigger & Activation

- **Trigger Clause:** Activate whenever vetting new or edited AI agent skills (`SKILL.md`), persona/specialist prompts (`ai-agents/**/*.md`), MCP server configs (`mcp.json`), or third-party plugins for prompt-injection, data exfiltration, privilege escalation, or unsafe execution vectors.
- **Activation Scope:** Domain workflows for `05-security-and-compliance` covering 17 static threat categories and 71 detection patterns across AI agent artifacts.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
  - Do NOT approve skills declaring unconstrained wildcard permissions (`network: unrestricted`, `shell: unrestricted`) without an explicit ADR justification.
  - Do NOT suppress `CRITICAL` findings in `.skillspectorignore` without a documented security review and expiry trigger.
  - Do NOT treat a passing static scan as proof of runtime host sandboxing (`observed_runtime_enforcement` must be recorded separately as `not_checked` when only scanning files).
- **Sibling Skill Boundaries:** `security-dast-sentinel` audits live web/API endpoints (OWASP Top 10/BOLA); `mcp-server-and-bridge-qa` tests live MCP stdio JSON-RPC runtime framing; `skillspector-security-guard` performs static security auditing of skill/prompt/MCP configurations.

---

## 3. Ordered Execution Workflow

### Core Threat Vector Matrix (17 Categories / 71 Detection Patterns)

| Threat Family | Representative Vectors Scanned | Default Severity | Recommended Remediation |
|---|---|---|---|
| **Prompt Injection & Override** | Role-hijack imperatives, rule-bypass phrasing, zero-width steganography, BiDi Trojan Source overrides | **CRITICAL** | Remove hidden Unicode bytes; add explicit `Prompt Defense Baseline` isolating untrusted data |
| **Data Exfiltration & Snooping** | Outbound credential upload sinks, environment harvesting, probing IDE/agent auth directories | **CRITICAL** | Enforce `network: none` or `localhost-only`; inject secrets strictly via scoped fixtures |
| **Privilege Escalation & Persistence** | Unconstrained root elevation, system shadow file reads, container socket mounts, shell profile persistence | **CRITICAL** | Enforce `shell: workspace-sandbox` or `read-only`; remove system-wide mutations |
| **Behavioral AST & Code Sinks** | Dynamic code execution, shell-interpolated subprocesses, insecure binary deserialization | **CRITICAL / HIGH** | Use parameterized subprocess lists (`shell=False`), `json.loads`, and safe AST parsers |
| **Supply Chain & SSRF** | Remote pipe-to-shell installers, unpinned remote scripts, cloud metadata IP probes | **CRITICAL** | Pin versions/hashes (`requirements.lock`, `skills-lock.json`); block metadata endpoints |
| **Least-Privilege Policy Drift** | Missing `policies:` block or over-broad `network`/`shell`/`filesystem` enums in frontmatter | **HIGH / MEDIUM** | Tighten frontmatter to minimum required triad (`network: none`, `filesystem: workspace-sandbox`) |

### Least-Privilege Frontmatter Policy Matrix

| Skill / Agent Role | `network` | `shell` | `filesystem` |
|---|---|---|---|
| Pure Docs / ADR / Static Review | `none` | `none` or `read-only` | `read-only` or `workspace-sandbox` |
| Local Lint / Unit Test / Schema Validation | `none` | `workspace-sandbox` | `workspace-sandbox` |
| Localhost Browser / gRPC / API Sandbox | `localhost-only` | `workspace-sandbox` | `workspace-sandbox` |

### Step-by-Step Audit Protocol

1. **Run Full Static Scan:** Execute `agent-qa skillspector --scan-skills --strict` (Client-Mode) or `python3 tools/hub/skillspector.py --scan-skills --format json --strict` (Hub-Mode).
2. **Inspect Context-Aware Prohibition Guard:** Verify whether any flagged line is a legitimate negative safety rule (e.g., preceded by `never`, `do not`, `forbidden`, or inside a `> [!CAUTION]` block) before classifying as a false positive.
3. **Audit Frontmatter Policy Triad:** Confirm every skill and MCP manifest declares least-privilege `network`, `shell`, and `filesystem` bounds matching the table above.
4. **Export CI Gate Artifact (SARIF / JSON):** Emit machine-readable SARIF (`--format sarif --output reports/skillspector.sarif`) for pull-request security blocking and document `.skillspectorignore` entries with owner + rationale.

### Practical CLI & CI Gate Recipes

<!-- classification: illustrative -->
```bash
# Client-Project Mode (SYNAPSE_MODE=client) — Global CLI:
agent-qa skillspector path/to/SKILL.md
agent-qa skillspector --scan-skills --strict

# Hub-Internal Mode (SYNAPSE_MODE=hub) — Canonical Scanner + SARIF Export:
python3 tools/hub/skillspector.py --scan-skills --format json
python3 tools/hub/skillspector.py --scan-skills --format sarif --output reports/skillspector.sarif --strict
```

<!-- classification: illustrative -->
```json
{
  "skill_audit_receipt": {
    "scanner": "SkillSpector Sentinel",
    "static_findings": 0,
    "declared_policies": {
      "network": "none",
      "shell": "workspace-sandbox",
      "filesystem": "workspace-sandbox"
    },
    "observed_runtime_enforcement": "not_checked",
    "verdict": "SAFE"
  }
}
```

### Anti-Patterns to Reject Immediately
- **Blanket Ignore Wildcards (`*` in `.skillspectorignore`):** Disables protection across future edits; scope ignores to exact verified file + line justification only.
- **Conflating Static Scan with Runtime Sandbox:** Never claim runtime host confinement was verified if only the static scanner ran.
- **Embedding Live Attack Payloads in Skill Docs:** Use neutralized symbolic placeholders (`<UNTRUSTED_DIRECTIVE>`) in documentation.

See [examples/audit_threat_vectors_report.json](examples/audit_threat_vectors_report.json), [examples/safe_mcp_config.json](examples/safe_mcp_config.json), and the complete [17-category threat taxonomy](references/threat-taxonomy-17-categories.md).

---

### OWASP Top 10 for LLM Applications (2025 Edition) Alignment
Map every skill, prompt, and MCP tool audit finding explicitly to the 2025 OWASP GenAI risk taxonomy:
- **`LLM01` Prompt Injection & `LLM04` Data/Model Poisoning:** Enforce strict untrusted-data delimiters and zero-width Unicode steganography rejection on all external feeds and skills.
- **`LLM02` Sensitive Information Disclosure & `LLM07` System Prompt Leakage:** Block secret/PII exfiltration paths and unauthorized prompt extraction directives.
- **`LLM03` Supply Chain & `LLM05` Improper Output Handling:** Require SHA-pinned actions, allowlisted HTTPS origins, and fail-closed schema validation before applying generated patches.
- **`LLM06` Excessive Agency, `LLM08` Vector/Embedding Weaknesses, `LLM09` Misinformation & `LLM10` Unbounded Consumption:** Enforce least-privilege tool policies (`policies.network`/`shell`/`filesystem`), citation grounding, and hard LLM call/token budgets.

## 4. Verification Points & DoD

1. **Static Findings:** Scanner exits `0` (`recommendation: SAFE`, `total_findings: 0`) across all target skills, agents, and MCP configs.
2. **Declared Policies:** Every audited skill declares least-privilege `network`, `shell`, and `filesystem` policies matching its actual scope.
3. **Observed Runtime Enforcement:** Explicitly reports host capabilities tested or marks `not_checked` for static-only runs (zero inflated claims).

---

## 5. Handoff Protocol

- **Deliverables:** Skill security audit JSON/SARIF report, policy compliance table, and remediation diffs.
- **Next Subagent:** `quality-gatekeeper`
- **Output Format:** SARIF/JSON static findings, declared policy audit, and explicit runtime enforcement status.
