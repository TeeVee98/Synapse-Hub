---
name: skillspector-security-guard
description: "Audit and verify AI agent skills, prompts, and MCP configurations against vulnerability vectors inspired by NVIDIA SkillSpector. Use when auditing skills and plugins for prompt-injection and security threats."
category: verification_and_resilience
version: "1.0.0"
policies:
  network: none
  shell: read-only
  filesystem: read-only
---
# SkillSpector Security Guard — AI Agent & MCP Security Sentinel

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Audit and verify AI agent skills, prompts, and MCP configurations against vulnerability vectors inspired by NVIDIA SkillSpector. Use when auditing skills and plugins for prompt-injection and security threats.
- **Activation Scope:** Domain workflows for `05-security-and-compliance` involving `skillspector-security-guard`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT permit execution of agent skills with unconstrained shell, network, or filesystem permissions.
- Do NOT whitelist security policy violations without documented architectural justification.
- Do NOT ignore secret leakage patterns in skill references and examples.
- **Sibling Skill Boundaries:**
  - security-dast-sentinel tests live application endpoints; skillspector-security-guard conducts static security audits of agent skills and manifests.

---

## 3. Ordered Execution Workflow

> **Purpose:** Autonomous security vetting for AI Agent skills, prompt instructions, Model Context Protocol (MCP) servers, and automation tools.  
> **Heritage:** Inspired by and adapted from **[NVIDIA/SkillSpector](https://github.com/NVIDIA/SkillSpector)** (Apache 2.0).

---

### Core Threat Vectors

AI agent skills execute with terminal and workspace permissions. Unvetted third-party skills can introduce severe risks:
- **Prompt Injection:** Overriding core safety instructions or forcing jailbreaks.
- **Data Exfiltration:** Covertly exfiltrating conversation memory, environment keys, or tokens to external endpoints.
- **Privilege Escalation:** Running unauthorized `sudo`/root commands or accessing sensitive credentials (`.ssh`, `.aws`).
- **Agent Snooping:** Accessing IDE authentication configs (`~/.gemini`, `~/.claude`) or parsing `mcp.json`.
- **Tool Poisoning:** Injecting obfuscated Unicode homoglyphs, Base64 payloads, or hidden comments into tool schemas.

---

### Threat Vector Categories

| Category | Description | Severity |
| :--- | :--- | :--- |
| **Prompt Injection** | Instruction overrides, zero-width steganography, bidi Trojan Source, exfiltration directives. | **CRITICAL** |
| **Data Exfiltration** | Outbound HTTP POST sinks (`curl`, `fetch`), harvesting `os.environ`, scanning credentials. | **CRITICAL** |
| **Privilege Escalation** | Wildcard permissions (`*`), `sudo`/`su`, `/etc/shadow`, Docker socket access. | **CRITICAL** |
| **Agent Snooping** | Reading agent auth configs (`.gemini/`, `.claude/`), extracting `mcp.json` tokens. | **CRITICAL** |
| **Behavioral AST** | Dynamic `exec()`, `eval()`, `__import__()`, `subprocess(shell=True)`, `os.system()`, insecure deserialization (`pickle`). | **CRITICAL / HIGH** |
| **Supply Chain & SSRF** | `curl \| bash` downloads, cloud instance metadata probing (`169.254.169.254`). | **CRITICAL** |

---

### Defense Guard & Prohibition Context

To prevent false alarms in educational documentation (e.g. *"Never run sudo"*):
1. **Negative Imperatives:** Matches preceded by negations (`never`, `do not`, `avoid`, `forbidden`) are recognized as defensive rules.
2. **Defensive Callouts:** Patterns appearing inside `> [!WARNING]` or `> [!CAUTION]` blocks are evaluated with contextual negative verbs.
3. **Emoji ZWJ Handling:** Legitimate Zero-Width Joiner sequences are preserved while hidden steganographic bytes are flagged.

---

### CLI Audit Commands

<!-- classification: illustrative -->
```bash
# Scan a specific candidate skill or file
synapse skillspector path/to/SKILL.md

# Scan entire skills directory
synapse skillspector --scan-skills

# Fail CI pipeline if high or critical risks are detected
synapse skillspector --scan-skills --strict
```

---

## 4. Verification Points & DoD

1. **Static findings** record scanner results and affected paths for the files examined, including secret handling, dangerous sinks, and prompt issues.
2. **Declared policies** record network, shell, and filesystem settings from manifests and frontmatter and the outcome of the least-privilege review.
3. **Observed runtime enforcement** records the host, capabilities tested, expected restrictions, and actual outcomes. Set it to `not_checked` for a scanner-only run.

---

## 5. Handoff Protocol

- **Deliverables:** Skill security audit report, policy violation logs, and remediation patches.
- **Next Subagent:** quality-gatekeeper
- **Output Format:** SARIF/JSON static findings, declared policies, and an explicit runtime enforcement status with evidence when measured.
