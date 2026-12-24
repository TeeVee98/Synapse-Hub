#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/report/generate_docs_site.py — Deterministic VitePress Docs & Catalog Compiler
-------------------------------------------------------------------------------------
Compiles Single-Source-of-Truth repository artifacts into VitePress Markdown routes,
navigation sidebars, and JSON catalogs for the Interactive Playground:
  - 52 Skills from `skills_index.json` + `skills/**/SKILL.md`
  - 15 Core CLI commands + 4 Namespace Gateways from `tools/core/cli_specs.json` & `cli.py`
  - Bilingual guides from `docs/*.md` & `docs/*.en.md`
  - Architecture Decision Records from `docs/adr/ADR-*.md`

Usage:
  python3 tools/report/generate_docs_site.py --output website --json
  python3 tools/report/generate_docs_site.py --output website --check --json
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CORE_CLI_COMMANDS: Tuple[str, ...] = (
    "lint",
    "fix",
    "verify",
    "qa",
    "mutate",
    "distill",
    "analyze",
    "export-excel",
    "scaffold-tc",
    "mcp-serve",
    "lsp",
    "doctor",
    "new",
    "init",
    "roi",
)

NAMESPACE_GATEWAYS: Tuple[Tuple[str, str], ...] = (
    ("hub", "Hub-internal governance, rules/catalog sync, skill validation & release"),
    ("admin", "Workspace setup, git hooks, worktrees, caches, memory & security ops"),
    ("eval", "Empirical benchmarks, FPR, LLM/RAG evaluation & AUT harness"),
    ("lab", "Domain-grouped QA specialist commands across automation, API, security & perf"),
)

CURATED_DOCS: Tuple[Tuple[str, str, str, str], ...] = (
    ("quickstart", "QC Quickstart", "docs/guides/QC_QUICKSTART.en.md", "docs/guides/QC_QUICKSTART.md"),
    ("architecture", "Architecture Overview", "docs/ARCHITECTURE.en.md", "docs/ARCHITECTURE.md"),
    ("quality-gates", "11 DoD Quality Gates", "docs/reference/QUALITY_GATES.en.md", "docs/reference/QUALITY_GATES.md"),
    ("ci-cd-integration", "CI/CD & SARIF", "docs/guides/CI_CD_INTEGRATION.en.md", "docs/guides/CI_CD_INTEGRATION.md"),
    ("cli-reference", "CLI Reference", "docs/CLI_REFERENCE.en.md", "docs/CLI_REFERENCE.md"),
    ("qa-workflow", "QA Workflow", "docs/guides/QA_WORKFLOW.en.md", "docs/guides/QA_WORKFLOW.vi.md"),
    ("harness-evolution", "Harness Evolution", "docs/guides/HARNESS_EVOLUTION.en.md", "docs/guides/HARNESS_EVOLUTION.vi.md"),
    ("knowledge-network", "Global Knowledge Network", "docs/guides/GLOBAL_KNOWLEDGE_NETWORK.en.md", "docs/guides/GLOBAL_KNOWLEDGE_NETWORK.vi.md"),
    ("mcp-setup", "MCP Server Setup", "docs/guides/MCP_SETUP.en.md", "docs/guides/MCP_SETUP.md"),
    ("contributing", "Contributing", "docs/CONTRIBUTING.en.md", "docs/CONTRIBUTING.md"),
    ("invariants", "Universal Invariants", "docs/INVARIANTS.md", "website/i18n/guides-vi/invariants.md"),
    ("client-matrix", "Client Support Matrix", "docs/CLIENT_SUPPORT_MATRIX.md", "website/i18n/guides-vi/client-matrix.md"),
    ("agent-roles", "Agent Roles", "docs/reference/AGENT_ROLES.md", "website/i18n/guides-vi/agent-roles.md"),
)

SAFE_HTML_TAGS = frozenset({
    "a", "b", "br", "code", "details", "div", "em", "h1", "h2", "h3", "h4", "hr",
    "i", "img", "kbd", "li", "ol", "p", "pre", "span", "strong", "sub", "summary",
    "sup", "table", "tbody", "td", "th", "thead", "tr", "ul",
})

TAG_TOKEN_RE = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9._:-]*)([^>]*)>")
AUTOLINK_RE = re.compile(r"<(https?://[^>\s]+)>")
MD_LINK_RE = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
SEMVER_MAJOR_RE = re.compile(r"^(\d+)\.\d+\.\d+")
NUMBERED_GATE_RE = re.compile(r'\(\s*"gate_([1-9]\d*)_[a-z0-9_]+"')
DEFAULT_QUALITY_GATES_COUNT = 11


@dataclass(frozen=True)
class DocsBuildManifestDTO:
    """Deterministic manifest emitted by compile_docs_site."""

    skills_count: int
    core_cli_count: int
    namespaces_count: int
    docs_pages_count: int
    adr_count: int
    broken_links: Tuple[str, ...]
    output_dir: str
    version: str = "0.0.0"
    domains_count: int = 0
    quality_gates_count: int = DEFAULT_QUALITY_GATES_COUNT


def _extract_hub_version(repo_root: Path) -> Tuple[str, str]:
    """Reads canonical Hub semantic version and major version from package.json."""
    pkg_path = repo_root / "package.json"
    if not pkg_path.is_file():
        return "0.0.0", "0"
    try:
        data = json.loads(pkg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "0.0.0", "0"
    if not isinstance(data, dict):
        return "0.0.0", "0"
    raw_ver = str(data.get("version") or "").strip()
    match = SEMVER_MAJOR_RE.match(raw_ver)
    if not match:
        return "0.0.0", "0"
    return raw_ver, match.group(1)


def _count_quality_gates(repo_root: Path) -> int:
    """Dynamically counts numbered DoD Quality Gates (gate_1..gate_N) in verify_all.py and tools/core/gates/."""
    verify_path = repo_root / "tools" / "core" / "verify_all.py"
    if not verify_path.is_file():
        return DEFAULT_QUALITY_GATES_COUNT
    try:
        source = verify_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return DEFAULT_QUALITY_GATES_COUNT
    gate_ids = set(NUMBERED_GATE_RE.findall(source))
    if len(gate_ids) <= 1:
        gates_dir = repo_root / "tools" / "core" / "gates"
        if gates_dir.is_dir():
            gate_key_re = re.compile(r'key\s*=\s*["\']gate_([1-9]\d*)_[a-z0-9_]+["\']')
            for gfile in sorted(gates_dir.glob("gate_*.py")):
                try:
                    gate_ids.update(gate_key_re.findall(gfile.read_text(encoding="utf-8", errors="replace")))
                except OSError:
                    continue
    return len(gate_ids) if gate_ids else DEFAULT_QUALITY_GATES_COUNT


def _format_i18n_template(template: str, **values: Any) -> str:
    """Safely formats i18n count templates without raising on missing or malformed braces."""
    try:
        return template.format(**values)
    except (KeyError, ValueError, IndexError):
        return template


def _sanitize_markdown_for_vitepress(raw_md: str) -> str:
    """Escapes bare Vue mustache tokens and non-HTML angle-bracket placeholders outside code fences."""
    out_lines: List[str] = []
    in_fence = False
    fence_marker = ""

    def _replace_non_html_tag(match: re.Match[str]) -> str:
        slash, tag_name, attrs = match.group(1), match.group(2), match.group(3)
        if tag_name.lower() in SAFE_HTML_TAGS:
            return match.group(0)
        return f"&lt;{slash}{tag_name}{attrs}&gt;"

    for line in raw_md.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif stripped.startswith(fence_marker):
                in_fence = False
                fence_marker = ""
            out_lines.append(line)
            continue

        if in_fence:
            out_lines.append(line)
            continue

        # Preserve inline code spans while wrapping mustache tokens in <code v-pre>
        parts = line.split("`")
        for idx in range(0, len(parts), 2):
            seg = parts[idx]
            seg = seg.replace("{{", "&#123;&#123;").replace("}}", "&#125;&#125;")
            seg = AUTOLINK_RE.sub(r"[\1](\1)", seg)
            seg = TAG_TOKEN_RE.sub(_replace_non_html_tag, seg)
            parts[idx] = seg
        rebuilt: List[str] = []
        for idx, part in enumerate(parts):
            if idx % 2 == 0:
                rebuilt.append(part)
            elif "{{" in part or "}}" in part:
                escaped_code = part.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                rebuilt.append(f"<code v-pre>{escaped_code}</code>")
            else:
                rebuilt.append(f"`{part}`")
        out_lines.append("".join(rebuilt))

    return "\n".join(out_lines) + "\n"


def _strip_frontmatter(md_text: str) -> Tuple[Dict[str, str], str]:
    """Extracts simple YAML frontmatter key/value pairs and returns (meta, body)."""
    lines = md_text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, md_text
    meta: Dict[str, str] = {}
    end_idx = -1
    for i in range(1, min(len(lines), 60)):
        if lines[i].strip() == "---":
            end_idx = i
            break
        if ":" in lines[i] and not lines[i].startswith((" ", "\t", "-")):
            k, v = lines[i].split(":", 1)
            meta[k.strip()] = v.strip().strip("\"'")
    if end_idx == -1:
        return {}, md_text
    return meta, "\n".join(lines[end_idx + 1 :]).lstrip("\n")


def _extract_spec_flags(spec: Dict[str, Any]) -> List[str]:
    """Extracts sorted unique CLI flags from a command specification dictionary."""
    flags: List[str] = []
    raw_args = spec.get("args", spec.get("arguments", []))
    if not isinstance(raw_args, list):
        return []
    for arg in raw_args:
        if not isinstance(arg, dict):
            continue
        names = arg.get("flags", arg.get("names", []))
        if isinstance(names, list):
            flags.extend([str(f) for f in names if str(f).startswith("-")])
    return sorted(set(flags))[:10]


def _extract_cli_catalog(repo_root: Path) -> List[Dict[str, Any]]:
    """Loads 15 Core CLI specs from tools/core/cli_specs.json with deterministic metadata."""
    specs_path = repo_root / "tools" / "core" / "cli_specs.json"
    if not specs_path.is_file():
        raise ValueError(f"Missing CLI specification file: {specs_path}")
    specs = json.loads(specs_path.read_text(encoding="utf-8"))
    commands_list = specs.get("commands", [])
    by_name: Dict[str, Dict[str, Any]] = {}
    if isinstance(commands_list, list):
        for entry in commands_list:
            if isinstance(entry, dict) and entry.get("name"):
                by_name[str(entry["name"])] = entry

    default_descriptions: Dict[str, str] = {
        "lint": "Run Meta Infer-style AST static defect & fake-pass linter",
        "fix": "Auto-fix common test anti-patterns and encoding issues",
        "qa": "Plan tests, run selected files and review local QA evidence",
        "verify": "Execute all 11 Definition-of-Done Quality Gates (with SARIF/JUnit/JSON)",
        "mutate": "Run live dynamic AST mutation testing sentinel (>= 80% threshold)",
        "distill": "Compress verbose CI/test logs preserving head/tail failure tracebacks",
        "analyze": "Analyze project stack, test maturity, and recommended QA skills",
        "export-excel": "Export ISO/IEC/IEEE 29119-3 Markdown test suites to 12-column Excel",
        "scaffold-tc": "Scaffold Clean POM page classes or manual test suites",
        "mcp-serve": "Start Synapse Hub MCP 2025-2026 stdio / streamable HTTP server",
        "lsp": "Start Universal QA Language Server (LSP 3.17 stdio for VS Code/JetBrains/Neovim)",
        "doctor": "Diagnose workspace environment, runtimes, and quality gate readiness",
        "new": "Create a new QA skill or automation suite from enterprise templates",
        "init": "Run interactive Synapse Hub project onboarding & synapse.config.json wizard",
        "roi": "Render QA ROI & token-efficiency analytics dashboard",
    }

    default_flags: Dict[str, List[str]] = {
        "lint": ["--dir", "--format", "--baseline", "--out", "--repo"],
        "fix": ["--dir", "--repo", "--format"],
        "qa": ["--changed", "--timeout", "--json", "--test", "--label", "--case", "--env", "--limit", "--rebuild", "--mode", "--min-samples", "--min-positives", "--promote", "--rollback", "--cluster", "--reviewer", "--supersedes", "--heal", "--heal-authority"],
        "verify": ["--mode", "--config", "--tier", "--sarif-out", "--format"],
        "mutate": ["--test-cmd", "--min-score", "--dry-run", "--timeout"],
        "distill": ["--file", "--max-lines", "--token-budget", "--save-raw"],
        "analyze": ["--repo", "--path"],
        "mcp-serve": ["--transport", "--host", "--port", "--tools"],
    }

    core_names: List[str] = []
    raw_core = specs.get("core_commands")
    if isinstance(raw_core, list):
        for item in raw_core:
            if isinstance(item, (list, tuple)) and item and isinstance(item[0], str) and item[0].strip():
                core_names.append(item[0].strip())
            elif isinstance(item, str) and item.strip():
                core_names.append(item.strip())
    selected_core = tuple(core_names) if core_names else CORE_CLI_COMMANDS

    catalog: List[Dict[str, Any]] = []
    for cmd_name in selected_core:
        spec = by_name.get(cmd_name, {})
        raw_help = spec.get("help", spec.get("description", ""))
        desc = str(raw_help.get("$en", "")).strip() if isinstance(raw_help, dict) else str(raw_help).strip()
        extracted_flags = _extract_spec_flags(spec)
        catalog.append({
            "name": cmd_name,
            "tier": "core",
            "command": f"synapse-hub {cmd_name}",
            "npx_command": f"npx @teevee98/synapse-hub {cmd_name}",
            "description": desc or default_descriptions.get(cmd_name, ""),
            "flags": extracted_flags or list(default_flags.get(cmd_name, [])),
        })
    return catalog


def _extract_skills_catalog(repo_root: Path) -> List[Dict[str, Any]]:
    """Loads all skills from skills_index.json and enriches from SKILL.md frontmatter."""
    index_path = repo_root / "skills_index.json"
    if not index_path.is_file():
        raise ValueError(f"Missing skills index file: {index_path}")
    data = json.loads(index_path.read_text(encoding="utf-8"))
    raw_skills = data.get("skills", [])
    if not isinstance(raw_skills, list) or not raw_skills:
        raise ValueError("skills_index.json contains zero skills")

    skills_out: List[Dict[str, Any]] = []
    for item in raw_skills:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        skill_id = str(item["id"])
        rel_path = str(item.get("path", ""))
        domain = str(item.get("domain", "general"))
        triggers = [str(t) for t in item.get("stack_triggers", [])]
        summary = str(item.get("summary", ""))
        version = "1.0.0"
        body = ""
        skill_file = repo_root / rel_path if rel_path else None
        if skill_file and skill_file.is_file():
            meta, body = _strip_frontmatter(skill_file.read_text(encoding="utf-8", errors="replace"))
            version = meta.get("version", version)
            if not summary and meta.get("description"):
                summary = meta["description"]
        skills_out.append({
            "id": skill_id,
            "domain": domain,
            "version": version,
            "path": rel_path,
            "stack_triggers": triggers,
            "summary": summary,
            "route": f"/skills/{skill_id}",
            "body": body,
        })
    return skills_out


def _load_vi_i18n(repo_root: Path) -> Dict[str, Any]:
    """Loads optional Vietnamese localization catalog from website/i18n/vi.json with safe fallback."""
    i18n_path = repo_root / "website" / "i18n" / "vi.json"
    if not i18n_path.is_file():
        return {}
    try:
        loaded = json.loads(i18n_path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _i18n_section(vi_i18n: Dict[str, Any], key: str) -> Dict[str, Any]:
    """Returns a nested dictionary section from vi_i18n or an empty dict."""
    val = vi_i18n.get(key)
    return val if isinstance(val, dict) else {}


def _rewrite_internal_doc_links(md_text: str, is_vi: bool) -> str:
    """Rewrites relative cross-doc links to generated VitePress routes preserving EN/VI targets."""
    prefix = "/vi/guide/" if is_vi else "/guide/"
    doc_map = {
        "ARCHITECTURE.en.md": "/guide/architecture",
        "ARCHITECTURE.md": "/vi/guide/architecture",
        "QUALITY_GATES.en.md": "/guide/quality-gates",
        "QUALITY_GATES.md": "/vi/guide/quality-gates",
        "CI_CD_INTEGRATION.en.md": "/guide/ci-cd-integration",
        "CI_CD_INTEGRATION.md": "/vi/guide/ci-cd-integration",
        "CLI_REFERENCE.en.md": "/guide/cli-reference",
        "CLI_REFERENCE.md": "/vi/guide/cli-reference",
        "../guides/QA_WORKFLOW.en.md": "/guide/qa-workflow",
        "../guides/QA_WORKFLOW.vi.md": "/vi/guide/qa-workflow",
        "MCP_SETUP.en.md": "/guide/mcp-setup",
        "MCP_SETUP.md": "/vi/guide/mcp-setup",
        "QC_QUICKSTART.en.md": "/guide/quickstart",
        "QC_QUICKSTART.md": "/vi/guide/quickstart",
        "CONTRIBUTING.en.md": "/guide/contributing",
        "CONTRIBUTING.md": "/vi/guide/contributing",
        "INVARIANTS.md": f"{prefix}invariants",
        "CLIENT_SUPPORT_MATRIX.md": f"{prefix}client-matrix",
        "AGENT_ROLES.md": f"{prefix}agent-roles",
        "adr/README.md": "/vi/adr/" if is_vi else "/adr/",
    }
    rewritten = md_text
    for fname, route in doc_map.items():
        rewritten = rewritten.replace(f"]({fname})", f"]({route})")
        rewritten = rewritten.replace(f"](docs/{fname})", f"]({route})")
        rewritten = rewritten.replace(f"](./{fname})", f"]({route})")
    # Route root README links inside VitePress back to localized docs home
    rewritten = rewritten.replace("](../README.md)", "](/vi/)" if is_vi else "](/)")
    rewritten = rewritten.replace("](../README.en.md)", "](/)")
    # Convert unresolved relative repo links (`../...` or `standards/...`) to GitHub blob URLs
    rewritten = re.sub(
        r"\]\(\.\./([^)\s]+)\)",
        r"](https://github.com/TeeVee98/Synapse-Hub/blob/main/\1)",
        rewritten,
    )
    return rewritten


def _to_fs_path(path: Path) -> Path:
    """Applies Windows extended-length path prefix when resolved path approaches MAX_PATH."""
    resolved = path.resolve()
    if os.name == "nt":
        raw = str(resolved)
        if len(raw) >= 240 and not raw.startswith("\\\\?\\"):
            return Path("\\\\?\\" + raw)
    return resolved


def _write_text(path: Path, content: str) -> None:
    target = _to_fs_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _validate_generated_links(generated_root: Path, valid_routes: set[str]) -> Tuple[str, ...]:
    """Checks internal root-relative links in generated EN and VI catalog pages against known routes."""
    broken: List[str] = []
    index_pages = (
        "skills/index.md",
        "cli/index.md",
        "adr/index.md",
        "vi/skills/index.md",
        "vi/cli/index.md",
        "vi/adr/index.md",
    )
    for rel_check in index_pages:
        p = generated_root / rel_check
        if not p.is_file():
            continue
        for match in MD_LINK_RE.finditer(p.read_text(encoding="utf-8")):
            target = match.group(1)
            if target.startswith("/") and target.rstrip("/") not in valid_routes:
                broken.append(f"{rel_check} -> {target}")
    return tuple(sorted(set(broken)))


def _build_vi_skills_index(
    skills: List[Dict[str, Any]],
    domains: Dict[str, List[Dict[str, Any]]],
    vi_i18n: Dict[str, Any],
    available_vi_guides: Optional[set[str]] = None,
) -> str:
    """Renders the localized Vietnamese skills catalog index page."""
    catalogs = _i18n_section(vi_i18n, "catalogs")
    domain_labels = _i18n_section(vi_i18n, "domains")
    skill_summaries = _i18n_section(vi_i18n, "skill_summaries")
    title_tpl = str(catalogs.get("skills_title") or "{skills_count} Enterprise QA Skills Catalog")
    title = _format_i18n_template(title_tpl, skills_count=len(skills), domains_count=len(domains))
    intro_tpl = str(
        catalogs.get("skills_intro")
        or "Synapse Hub ships **{skills_count} modular AI QA skills** across **{domains_count} domains**."
    )
    intro = _format_i18n_template(intro_tpl, skills_count=len(skills), domains_count=len(domains))
    col_id = str(catalogs.get("skills_col_id") or "Skill ID")
    col_trig = str(catalogs.get("skills_col_triggers") or "Triggers")
    col_sum = str(catalogs.get("skills_col_summary") or "Summary")

    guides = available_vi_guides or set()
    tip_title = str(catalogs.get("skills_tip_title") or "Instant Search & 7 End-to-End Workflows")
    tip_lookup = str(catalogs.get("skills_tip_lookup") or "Filter & search instantly in Quick Lookup")
    tip_roles = str(catalogs.get("skills_tip_roles") or "15 AI Agent Roles")
    tip_mcp = str(catalogs.get("skills_tip_mcp") or "6 AI IDEs & MCP Setup")
    tip_wf = str(
        catalogs.get("skills_tip_workflows")
        or "Skills pair with **7 structured workflows**: `/manual`, `/super-plan`, `/solo`, `/debug`, `/review`, `/teamwork`, `/ship`."
    )
    tip_links = [f"[{tip_lookup}](/vi/#interactive-playground)"]
    if "agent-roles" in guides:
        tip_links.append(f"[{tip_roles}](/vi/guide/agent-roles)")
    if "mcp-setup" in guides:
        tip_links.append(f"[{tip_mcp}](/vi/guide/mcp-setup)")

    lines = [
        f"# {title}",
        "",
        intro,
        "",
        f"::: tip {tip_title}",
        " · ".join(tip_links),
        "",
        tip_wf,
        ":::",
        "",
    ]
    for dom in sorted(domains.keys()):
        dom_heading = str(domain_labels.get(dom) or dom)
        lines.extend([
            f"## {dom_heading}",
            "",
            f"| {col_id} | {col_trig} | {col_sum} |",
            "| :--- | :--- | :--- |",
        ])
        for sk in domains[dom]:
            trig = ", ".join(f"`{t}`" for t in sk["stack_triggers"])
            vi_sum = str(skill_summaries.get(sk["id"]) or sk["summary"])
            lines.append(f"| [`{sk['id']}`](/vi/skills/{sk['id']}) | {trig} | {vi_sum} |")
        lines.append("")
    return "\n".join(lines)


def _load_vi_skill_body(repo_root: Path, skill_id: str) -> Optional[str]:
    """Loads an optional full Vietnamese skill body from website/i18n/skills-vi/<skill_id>.md."""
    vi_skill_path = repo_root / "website" / "i18n" / "skills-vi" / f"{skill_id}.md"
    if not vi_skill_path.is_file():
        return None
    try:
        text = vi_skill_path.read_text(encoding="utf-8", errors="replace").strip()
        return text if text else None
    except OSError:
        return None


def _build_vi_skill_detail(
    sk: Dict[str, Any],
    vi_i18n: Dict[str, Any],
    repo_root: Path,
    skills_count: int = 0,
) -> str:
    """Renders a localized Vietnamese skill detail page using full translation when available."""
    detail = _i18n_section(vi_i18n, "skill_detail")
    domain_labels = _i18n_section(vi_i18n, "domains")
    skill_summaries = _i18n_section(vi_i18n, "skill_summaries")

    dom_label = str(detail.get("domain_label") or "Domain")
    ver_label = str(detail.get("version_label") or "Version")
    trig_label = str(detail.get("triggers_label") or "Triggers")
    src_label = str(detail.get("source_label") or "Source")
    back_tpl = str(detail.get("back_to_catalog") or "Back to {skills_count} Skills")
    back_label = _format_i18n_template(back_tpl, skills_count=skills_count)
    view_en_label = str(detail.get("view_en") or "English Edition")
    spec_note = str(
        detail.get("spec_note")
        or "Note: The technical SKILL.md specification below stays in canonical English for AI agent execution fidelity."
    )
    dom_display = str(domain_labels.get(sk["domain"]) or sk["domain"])
    vi_summary = str(skill_summaries.get(sk["id"]) or sk["summary"])
    triggers_md = ", ".join(f"`{t}`" for t in sk["stack_triggers"])

    translated_body = _load_vi_skill_body(repo_root, str(sk["id"]))
    body_source = translated_body if translated_body is not None else str(sk["body"])
    fallback_notice = "" if translated_body is not None else f"::: info\n{spec_note}\n:::\n\n"

    return (
        f"# {sk['id']}\n\n"
        f"[{back_label}](/vi/skills/) · [{view_en_label}](/skills/{sk['id']})\n\n"
        f"- **{dom_label}:** `{dom_display}`\n"
        f"- **{ver_label}:** `{sk['version']}`\n"
        f"- **{trig_label}:** {triggers_md}\n"
        f"- **{src_label}:** `{sk['path']}`\n\n"
        f"> {vi_summary}\n\n"
        f"{fallback_notice}"
        "---\n\n"
        + _sanitize_markdown_for_vitepress(body_source)
    )


def _build_vi_cli_index(
    cli_catalog: List[Dict[str, Any]],
    vi_i18n: Dict[str, Any],
    gates_count: int = DEFAULT_QUALITY_GATES_COUNT,
    include_cli_guide_link: bool = True,
) -> str:
    """Renders the localized Vietnamese Core CLI and Namespace Gateways index page."""
    catalogs = _i18n_section(vi_i18n, "catalogs")
    cli_descs = catalogs.get("cli_descriptions")
    ns_descs = catalogs.get("namespace_descriptions")
    cli_map = cli_descs if isinstance(cli_descs, dict) else {}
    ns_map = ns_descs if isinstance(ns_descs, dict) else {}
    fmt_vals = {
        "cli_count": len(cli_catalog),
        "namespaces_count": len(NAMESPACE_GATEWAYS),
        "gates_count": gates_count,
    }

    title = _format_i18n_template(
        str(catalogs.get("cli_title") or "{cli_count} Core CLI Commands & {namespaces_count} Namespace Gateways"),
        **fmt_vals,
    )
    intro = _format_i18n_template(
        str(
            catalogs.get("cli_intro")
            or "Run zero-install via `npx @teevee98/synapse-hub`, install locally with `npm install -D @teevee98/synapse-hub`, or install pure Python via `pip install git+https://github.com/TeeVee98/Synapse-Hub.git`."
        ),
        **fmt_vals,
    )
    if not include_cli_guide_link:
        intro = re.sub(r"\[([^\]]+)\]\(/vi/guide/cli-reference\)", r"\1", intro)
    core_heading = _format_i18n_template(
        str(catalogs.get("cli_core_heading") or "Core CLI ({cli_count} Essential Commands)"),
        **fmt_vals,
    )
    col_cmd = str(catalogs.get("cli_col_cmd") or "Command")
    col_desc = str(catalogs.get("cli_col_desc") or "Description")
    col_flags = str(catalogs.get("cli_col_flags") or "Key Flags")
    ns_heading = _format_i18n_template(
        str(catalogs.get("cli_ns_heading") or "{namespaces_count} Namespace Gateways"),
        **fmt_vals,
    )
    col_ns = str(catalogs.get("cli_col_ns") or "Namespace")
    col_scope = str(catalogs.get("cli_col_scope") or "Scope")

    cli_tip_title = str(catalogs.get("cli_tip_title") or "Visual Command Builder & AI IDE Setup")
    cli_tip_builder = str(
        catalogs.get("cli_tip_builder")
        or "Use the [Interactive Core CLI Builder in Quick Lookup](/vi/#interactive-playground) to compose flags and copy in 1 click."
    )
    cli_tip_setup = str(
        catalogs.get("cli_tip_setup")
        or "To wire 6 AI assistants (Codex, Claude Code, Cursor, Windsurf, Copilot, Antigravity), run `npx @teevee98/synapse-hub setup --target . --dry-run` (under `synapse admin`)."
    )

    lines = [
        f"# {title}",
        "",
        intro,
        "",
        f"::: tip {cli_tip_title}",
        f"- {cli_tip_builder}",
        f"- {cli_tip_setup}",
        ":::",
        "",
        f"## {core_heading}",
        "",
        f"| {col_cmd} | {col_desc} | {col_flags} |",
        "| :--- | :--- | :--- |",
    ]
    for c in cli_catalog:
        desc = _format_i18n_template(str(cli_map.get(c["name"]) or c["description"]), **fmt_vals)
        flags_str = ", ".join(f"`{f}`" for f in c["flags"][:5]) or "`--help`"
        lines.append(f"| `{c['command']}` | {desc} | {flags_str} |")
    lines.extend([
        "",
        f"## {ns_heading}",
        "",
        f"| {col_ns} | {col_scope} |",
        "| :--- | :--- |",
    ])
    for ns_name, ns_desc in NAMESPACE_GATEWAYS:
        lines.append(f"| `synapse-hub {ns_name} --list` | {str(ns_map.get(ns_name) or ns_desc)} |")
    return "\n".join(lines) + "\n"


def _extract_markdown_h1(raw_md: str, fallback: str) -> str:
    """Extracts the first real Markdown H1 heading outside HTML comment blocks."""
    in_comment = False
    for line in raw_md.splitlines():
        stripped = line.strip()
        if "<!--" in stripped:
            if "-->" not in stripped:
                in_comment = True
            continue
        if in_comment:
            if "-->" in stripped:
                in_comment = False
            continue
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return fallback


def _load_vi_adr_body(repo_root: Path, stem: str) -> Optional[str]:
    """Loads a localized Vietnamese ADR detail Markdown file when present."""
    candidate = repo_root / "website" / "i18n" / "adrs-vi" / f"{stem}.md"
    if not candidate.is_file():
        return None
    text = candidate.read_text(encoding="utf-8", errors="replace").strip()
    return text if text else None


def _build_vi_adr_index(
    adr_rows: List[Tuple[str, str]],
    vi_i18n: Dict[str, Any],
    available_vi_guides: Optional[set[str]] = None,
    gates_count: int = DEFAULT_QUALITY_GATES_COUNT,
) -> str:
    """Renders the localized Vietnamese ADR catalog index page."""
    catalogs = _i18n_section(vi_i18n, "catalogs")
    adr_titles = _i18n_section(vi_i18n, "adr_titles")
    title = str(catalogs.get("adr_title") or "Architecture Decision Records (ADRs)")
    intro_tpl = str(
        catalogs.get("adr_intro")
        or "Browse all **{adr_count} recorded ADRs** governing Synapse Hub architecture and quality gates."
    )
    note_text = str(catalogs.get("adr_note") or "").strip()
    col_id = str(catalogs.get("adr_col_id") or "ADR")
    col_title = str(catalogs.get("adr_col_title") or "Title")

    lines = [
        f"# {title}",
        "",
        intro_tpl.format(adr_count=len(adr_rows)),
        "",
    ]
    if note_text:
        lines.extend([
            "::: info",
            note_text,
            ":::",
            "",
        ])
    lines.extend([
        f"| {col_id} | {col_title} |",
        "| :--- | :--- |",
    ])
    for stem, heading in adr_rows:
        localized_heading = str(adr_titles.get(stem) or heading)
        lines.append(f"| [`{stem[:8]}`](/vi/adr/{stem}) | {localized_heading} |")
    guides = available_vi_guides or set()
    rel_links: List[str] = []
    if "architecture" in guides:
        rel_links.append(f"[{catalogs.get('adr_related_arch') or 'Architecture Overview'}](/vi/guide/architecture)")
    if "quality-gates" in guides:
        gates_lbl = _format_i18n_template(str(catalogs.get("adr_related_gates") or "{gates_count} DoD Quality Gates"), gates_count=gates_count)
        rel_links.append(f"[{gates_lbl}](/vi/guide/quality-gates)")
    if "invariants" in guides:
        rel_links.append(f"[{catalogs.get('adr_related_inv') or 'Universal Invariants'}](/vi/guide/invariants)")
    if rel_links:
        rel_label = str(catalogs.get("adr_related_label") or "Related architecture docs")
        lines.extend(["", "---", "", f"> **{rel_label}:** {' · '.join(rel_links)}"])
    return "\n".join(lines) + "\n"


def _build_adr_sidebar_groups(
    adr_rows: List[Tuple[str, str]],
    prefix: str,
    adr_titles: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Groups ADRs by numeric milestone band for clean VitePress sidebar & Prev/Next navigation."""
    bands: List[Tuple[str, int, int]] = [
        ("ADR-0060+", 60, 9999),
        ("ADR-0045 – 0059", 45, 59),
        ("ADR-0030 – 0044", 30, 44),
        ("ADR-0001 – 0029", 0, 29),
    ]
    grouped: Dict[str, List[Dict[str, str]]] = {label: [] for label, _, _ in bands}
    for stem, heading in adr_rows:
        m = re.match(r"ADR-(\d+)", stem)
        num = int(m.group(1)) if m else 0
        raw_title = str((adr_titles or {}).get(stem) or heading)
        short = raw_title if len(raw_title) <= 52 else raw_title[:49].rstrip() + "..."
        item = {"text": short, "link": f"{prefix}/adr/{stem}"}
        for label, lo, hi in bands:
            if lo <= num <= hi:
                grouped[label].append(item)
                break
    out: List[Dict[str, Any]] = []
    for idx, (label, _, _) in enumerate(bands):
        items = grouped[label]
        if items:
            out.append({"text": f"{label} ({len(items)})", "collapsed": idx > 0, "items": items})
    return out


def _prepend_adr_nav_header(raw_md: str, nav_line: str) -> str:
    """Inserts a compact back/language navigation bar immediately below the ADR H1 heading."""
    lines = raw_md.splitlines()
    in_comment = False
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if "<!--" in stripped:
            if "-->" not in stripped:
                in_comment = True
            continue
        if in_comment:
            if "-->" in stripped:
                in_comment = False
            continue
        if stripped.startswith("# "):
            return "\n".join(lines[: idx + 1] + ["", nav_line] + lines[idx + 1 :]) + "\n"
    return f"{nav_line}\n\n{raw_md}"


def compile_docs_site(
    repo_root: str,
    output_dir: str,
    check_only: bool = False,
) -> DocsBuildManifestDTO:
    """Compiles 52 skills, 15 Core CLI specs, bilingual docs, and ADRs into VitePress sources + JSON catalogs."""
    root = Path(repo_root).resolve()
    if not root.is_dir():
        raise ValueError(f"Repository root does not exist: {repo_root}")

    skills = _extract_skills_catalog(root)
    cli_catalog = _extract_cli_catalog(root)
    version, major_version = _extract_hub_version(root)
    quality_gates_count = _count_quality_gates(root)
    vi_i18n = _load_vi_i18n(root)
    vi_guides_i18n = _i18n_section(vi_i18n, "guides")
    vi_sidebar_i18n = _i18n_section(vi_i18n, "sidebar")
    vi_domains_i18n = _i18n_section(vi_i18n, "domains")

    tmp_ctx: Optional[tempfile.TemporaryDirectory[str]] = None
    if check_only:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="synapse_docs_check_")
        gen_root = Path(tmp_ctx.name) / "generated"
    else:
        gen_root = Path(output_dir).resolve() / "generated"

    try:
        gen_root.mkdir(parents=True, exist_ok=True)
        valid_routes: set[str] = {
            "",
            "/skills",
            "/cli",
            "/adr",
            "/guide",
            "/vi",
            "/vi/guide",
            "/vi/skills",
            "/vi/cli",
            "/vi/adr",
        }

        # 1. Curated bilingual guides (EN + VI) + local SVG diagrams (compiled first so catalog cross-links know valid guides)
        diagrams_src = root / "docs" / "diagrams"
        if diagrams_src.is_dir():
            for rel_target in (gen_root / "guide" / "diagrams", gen_root / "vi" / "guide" / "diagrams"):
                shutil.copytree(diagrams_src, rel_target, dirs_exist_ok=True)

        docs_pages_count = 0
        en_guide_sidebar: List[Dict[str, str]] = []
        vi_guide_sidebar: List[Dict[str, str]] = []
        available_en_guides: set[str] = set()
        available_vi_guides: set[str] = set()
        for slug, title, en_rel, vi_rel in CURATED_DOCS:
            resolved_en_title = f"{quality_gates_count} DoD Quality Gates" if slug == "quality-gates" else title
            en_src = root / en_rel
            if en_src.is_file():
                body = _rewrite_internal_doc_links(en_src.read_text(encoding="utf-8", errors="replace"), is_vi=False)
                _write_text(gen_root / "guide" / f"{slug}.md", _sanitize_markdown_for_vitepress(body))
                valid_routes.add(f"/guide/{slug}")
                available_en_guides.add(slug)
                en_guide_sidebar.append({"text": resolved_en_title, "link": f"/guide/{slug}"})
                docs_pages_count += 1
            vi_src = root / vi_rel
            if not vi_src.is_file():
                vi_src = en_src
            if vi_src.is_file():
                body_vi = _rewrite_internal_doc_links(vi_src.read_text(encoding="utf-8", errors="replace"), is_vi=True)
                _write_text(gen_root / "vi" / "guide" / f"{slug}.md", _sanitize_markdown_for_vitepress(body_vi))
                valid_routes.add(f"/vi/guide/{slug}")
                available_vi_guides.add(slug)
                vi_title = _format_i18n_template(
                    str(vi_guides_i18n.get(slug) or resolved_en_title),
                    gates_count=quality_gates_count,
                )
                vi_guide_sidebar.append({"text": vi_title, "link": f"/vi/guide/{slug}"})
                docs_pages_count += 1

        # 2. Skills JSON catalog + Overview + 52 detail pages
        skills_public = [{k: v for k, v in s.items() if k != "body"} for s in skills]
        _write_text(gen_root / "skills-catalog.json", json.dumps(skills_public, indent=2, ensure_ascii=False) + "\n")

        domains: Dict[str, List[Dict[str, Any]]] = {}
        for sk in skills:
            domains.setdefault(sk["domain"], []).append(sk)

        en_skill_tip_links = ["[🔎 Filter & search instantly in Quick Lookup](/#interactive-playground)"]
        if "agent-roles" in available_en_guides:
            en_skill_tip_links.append("[🤖 15 AI Agent Roles](/guide/agent-roles)")
        if "mcp-setup" in available_en_guides:
            en_skill_tip_links.append("[🔌 6 AI IDEs & MCP Setup](/guide/mcp-setup)")

        skills_index_lines = [
            f"# {len(skills)} Enterprise QA Skills Catalog",
            "",
            f"Synapse Hub ships **{len(skills)} modular AI QA skills** across **{len(domains)} domains**, auto-compiled from `skills_index.json`.",
            "",
            "::: tip Instant Search & 7 End-to-End Workflows",
            " · ".join(en_skill_tip_links),
            "",
            "Skills pair with **7 structured workflows**: `/manual`, `/super-plan`, `/solo`, `/debug`, `/review`, `/teamwork`, `/ship`.",
            ":::",
            "",
        ]
        vi_catalogs_i18n = _i18n_section(vi_i18n, "catalogs")
        view_vi_label = str(vi_catalogs_i18n.get("adr_view_vi") or "Vietnamese Edition")
        view_en_adr_label = str(vi_catalogs_i18n.get("adr_view_en") or "English Edition")

        for dom in sorted(domains.keys()):
            skills_index_lines.extend([
                f"## {dom}",
                "",
                "| Skill ID | Triggers | Summary |",
                "| :--- | :--- | :--- |",
            ])
            for sk in domains[dom]:
                trig = ", ".join(f"`{t}`" for t in sk["stack_triggers"])
                skills_index_lines.append(f"| [`{sk['id']}`](/skills/{sk['id']}) | {trig} | {sk['summary']} |")
                valid_routes.add(f"/skills/{sk['id']}")
                valid_routes.add(f"/vi/skills/{sk['id']}")
                skill_md = (
                    f"# {sk['id']}\n\n"
                    f"[Back to {len(skills)} Skills](/skills/) · [{view_vi_label}](/vi/skills/{sk['id']})\n\n"
                    f"- **Domain:** `{sk['domain']}`\n"
                    f"- **Version:** `{sk['version']}`\n"
                    f"- **Triggers:** {', '.join(f'`{t}`' for t in sk['stack_triggers'])}\n"
                    f"- **Source:** `{sk['path']}`\n\n"
                    f"> {sk['summary']}\n\n"
                    "---\n\n"
                    + _sanitize_markdown_for_vitepress(sk["body"])
                )
                _write_text(gen_root / "skills" / f"{sk['id']}.md", skill_md)
                _write_text(
                    gen_root / "vi" / "skills" / f"{sk['id']}.md",
                    _build_vi_skill_detail(sk, vi_i18n, root, skills_count=len(skills)),
                )
            skills_index_lines.append("")
        _write_text(gen_root / "skills" / "index.md", "\n".join(skills_index_lines))
        _write_text(
            gen_root / "vi" / "skills" / "index.md",
            _build_vi_skills_index(skills, domains, vi_i18n, available_vi_guides=available_vi_guides),
        )

        # 3. Core CLI + Namespace Gateways catalog + page
        cli_bundle = {
            "core_commands": cli_catalog,
            "namespaces": [{"name": n, "description": d} for n, d in NAMESPACE_GATEWAYS],
        }
        _write_text(gen_root / "cli-catalog.json", json.dumps(cli_bundle, indent=2, ensure_ascii=False) + "\n")

        en_cli_ref_suffix = " See the [full CLI Reference](/guide/cli-reference)." if "cli-reference" in available_en_guides else ""
        cli_lines = [
            f"# {len(cli_catalog)} Core CLI Commands & {len(NAMESPACE_GATEWAYS)} Namespace Gateways",
            "",
            f"Run zero-install via `npx @teevee98/synapse-hub`, install locally with `npm install -D @teevee98/synapse-hub`, or install pure Python via `python -m pip install git+https://github.com/TeeVee98/Synapse-Hub.git`.{en_cli_ref_suffix}",
            "",
            "::: tip Visual Command Builder & AI IDE Setup",
            "- Use the [🔎 Interactive Core CLI Builder in Quick Lookup](/#interactive-playground) to compose flags and copy in 1 click.",
            "- To wire 6 AI assistants (Codex, Claude Code, Cursor, Windsurf, Copilot, Antigravity), run `npx @teevee98/synapse-hub setup --target . --dry-run` (under `synapse admin`).",
            ":::",
            "",
            f"## Core CLI ({len(cli_catalog)} Essential Commands)",
            "",
            "| Command | Description | Key Flags |",
            "| :--- | :--- | :--- |",
        ]
        for c in cli_catalog:
            flags_str = ", ".join(f"`{f}`" for f in c["flags"][:5]) or "`--help`"
            cli_lines.append(f"| `{c['command']}` | {c['description']} | {flags_str} |")
        cli_lines.extend([
            "",
            f"## {len(NAMESPACE_GATEWAYS)} Namespace Gateways",
            "",
            "| Namespace | Scope |",
            "| :--- | :--- |",
        ])
        for ns_name, ns_desc in NAMESPACE_GATEWAYS:
            cli_lines.append(f"| `synapse-hub {ns_name} --list` | {ns_desc} |")
        has_vi_cli_guide = "cli-reference" in available_vi_guides
        _write_text(gen_root / "cli" / "index.md", "\n".join(cli_lines) + "\n")
        _write_text(
            gen_root / "vi" / "cli" / "index.md",
            _build_vi_cli_index(
                cli_catalog,
                vi_i18n,
                gates_count=quality_gates_count,
                include_cli_guide_link=has_vi_cli_guide,
            ),
        )

        # 4. Architecture Decision Records (ADRs)
        adr_dir = root / "docs" / "adr"
        adr_files = sorted(adr_dir.glob("ADR-*.md")) if adr_dir.is_dir() else []
        adr_rows: List[Tuple[str, str]] = []
        adr_lines = [
            "# Architecture Decision Records (ADRs)",
            "",
            f"Browse all **{len(adr_files)} recorded ADRs** governing Synapse Hub architecture, security, and quality gates.",
            "",
            "| ADR | Title |",
            "| :--- | :--- |",
        ]
        for adr_path in reversed(adr_files):
            stem = adr_path.stem
            raw_adr = adr_path.read_text(encoding="utf-8", errors="replace")
            heading = _extract_markdown_h1(raw_adr, stem)
            valid_routes.add(f"/adr/{stem}")
            valid_routes.add(f"/vi/adr/{stem}")
            adr_rows.append((stem, heading))
            adr_lines.append(f"| [`{stem[:8]}`](/adr/{stem}) | {heading} |")
            en_adr_nav = f"[Back to {len(adr_files)} ADRs](/adr/) · [{view_vi_label}](/vi/adr/{stem})"
            vi_adr_back = _format_i18n_template(
                str(vi_catalogs_i18n.get("adr_back_catalog") or "Back to {adr_count} ADRs"),
                adr_count=len(adr_files),
            )
            vi_adr_nav = f"[{vi_adr_back}](/vi/adr/) · [{view_en_adr_label}](/adr/{stem})"
            _write_text(
                gen_root / "adr" / f"{stem}.md",
                _sanitize_markdown_for_vitepress(_prepend_adr_nav_header(raw_adr, en_adr_nav)),
            )
            vi_adr_body = _load_vi_adr_body(root, stem)
            vi_adr_raw = vi_adr_body if vi_adr_body is not None else raw_adr
            _write_text(
                gen_root / "vi" / "adr" / f"{stem}.md",
                _sanitize_markdown_for_vitepress(_prepend_adr_nav_header(vi_adr_raw, vi_adr_nav)),
            )
        en_adr_related: List[str] = []
        if "architecture" in available_en_guides:
            en_adr_related.append("[Architecture Overview](/guide/architecture)")
        if "quality-gates" in available_en_guides:
            en_adr_related.append(f"[{quality_gates_count} DoD Quality Gates](/guide/quality-gates)")
        if "invariants" in available_en_guides:
            en_adr_related.append("[Universal Invariants](/guide/invariants)")
        if en_adr_related:
            adr_lines.extend(["", "---", "", f"> 📚 **Related architecture docs:** {' · '.join(en_adr_related)}"])
        _write_text(gen_root / "adr" / "index.md", "\n".join(adr_lines) + "\n")
        _write_text(
            gen_root / "vi" / "adr" / "index.md",
            _build_vi_adr_index(
                adr_rows,
                vi_i18n,
                available_vi_guides=available_vi_guides,
                gates_count=quality_gates_count,
            ),
        )

        # 5. VitePress Sidebar manifest (EN + VI parity) + live site-stats.json SSOT
        vi_guides_heading = str(vi_sidebar_i18n.get("guides") or "Vietnamese Guides")
        vi_skills_heading = str(vi_sidebar_i18n.get("skills_overview") or "Skills Overview")
        vi_all_skills_tpl = str(vi_sidebar_i18n.get("all_skills") or "All {count} Skills")
        vi_cli_heading = str(vi_sidebar_i18n.get("cli_reference") or "CLI Reference")
        vi_cli_gateways = _format_i18n_template(
            str(vi_sidebar_i18n.get("cli_gateways") or "{cli_count} Core CLI & Gateways"),
            cli_count=len(cli_catalog),
            namespaces_count=len(NAMESPACE_GATEWAYS),
        )
        vi_decisions_heading = str(vi_sidebar_i18n.get("decisions") or "Decisions")
        vi_all_adrs_tpl = str(vi_sidebar_i18n.get("all_adrs") or "All {count} ADRs")
        vi_adr_titles = _i18n_section(vi_i18n, "adr_titles")

        en_cli_items: List[Dict[str, str]] = [{"text": f"{len(cli_catalog)} Core CLI & Gateways", "link": "/cli/"}]
        if "cli-reference" in available_en_guides:
            en_cli_items.append({"text": "Full CLI Reference", "link": "/guide/cli-reference"})
        if "quickstart" in available_en_guides:
            en_cli_items.append({"text": "QC Quickstart", "link": "/guide/quickstart"})
        en_cli_items.append({"text": "Interactive CLI Builder", "link": "/#interactive-playground"})

        vi_cli_items: List[Dict[str, str]] = [{"text": vi_cli_gateways, "link": "/vi/cli/"}]
        if has_vi_cli_guide:
            vi_cli_items.append({"text": str(vi_guides_i18n.get("cli-reference") or "CLI Reference"), "link": "/vi/guide/cli-reference"})
        if "quickstart" in available_vi_guides:
            vi_cli_items.append({"text": str(vi_guides_i18n.get("quickstart") or "QC Quickstart"), "link": "/vi/guide/quickstart"})
        vi_cli_items.append({
            "text": str(vi_sidebar_i18n.get("cli_builder") or "Interactive CLI Builder"),
            "link": "/vi/#interactive-playground",
        })

        sidebar = {
            "/guide/": [{"text": "Guides", "items": en_guide_sidebar}],
            "/vi/guide/": [{"text": vi_guides_heading, "items": vi_guide_sidebar}],
            "/skills/": [
                {"text": "Skills Overview", "items": [{"text": f"All {len(skills)} Skills", "link": "/skills/"}]},
                *[
                    {
                        "text": dom,
                        "collapsed": True,
                        "items": [{"text": sk["id"], "link": f"/skills/{sk['id']}"} for sk in domains[dom]],
                    }
                    for dom in sorted(domains.keys())
                ],
            ],
            "/vi/skills/": [
                {
                    "text": vi_skills_heading,
                    "items": [{"text": _format_i18n_template(vi_all_skills_tpl, count=len(skills)), "link": "/vi/skills/"}],
                },
                *[
                    {
                        "text": str(vi_domains_i18n.get(dom) or dom),
                        "collapsed": True,
                        "items": [{"text": sk["id"], "link": f"/vi/skills/{sk['id']}"} for sk in domains[dom]],
                    }
                    for dom in sorted(domains.keys())
                ],
            ],
            "/cli/": [{"text": "CLI Reference", "items": en_cli_items}],
            "/vi/cli/": [{"text": vi_cli_heading, "items": vi_cli_items}],
            "/adr/": [
                {"text": "Decisions", "items": [{"text": f"All {len(adr_files)} ADRs", "link": "/adr/"}]},
                *_build_adr_sidebar_groups(adr_rows, ""),
            ],
            "/vi/adr/": [
                {
                    "text": vi_decisions_heading,
                    "items": [{"text": _format_i18n_template(vi_all_adrs_tpl, count=len(adr_files)), "link": "/vi/adr/"}],
                },
                *_build_adr_sidebar_groups(adr_rows, "/vi", adr_titles=vi_adr_titles),
            ],
        }
        _write_text(gen_root / "sidebar.json", json.dumps(sidebar, indent=2, ensure_ascii=False) + "\n")

        site_stats = {
            "version": version,
            "major_version": major_version,
            "skills_count": len(skills),
            "domains_count": len(domains),
            "core_cli_count": len(cli_catalog),
            "namespaces_count": len(NAMESPACE_GATEWAYS),
            "quality_gates_count": quality_gates_count,
            "adr_count": len(adr_files),
            "docs_pages_count": docs_pages_count,
        }
        _write_text(gen_root / "site-stats.json", json.dumps(site_stats, indent=2, ensure_ascii=False) + "\n")

        broken_links = _validate_generated_links(gen_root, valid_routes)
        return DocsBuildManifestDTO(
            skills_count=len(skills),
            core_cli_count=len(cli_catalog),
            namespaces_count=len(NAMESPACE_GATEWAYS),
            docs_pages_count=docs_pages_count,
            adr_count=len(adr_files),
            broken_links=broken_links,
            output_dir=str(gen_root if not check_only else Path(output_dir).resolve() / "generated"),
            version=version,
            domains_count=len(domains),
            quality_gates_count=quality_gates_count,
        )
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Compile Synapse Hub Docs, 52 Skills & 15 Core CLI for VitePress")
    parser.add_argument("--repo-root", default=_REPO_ROOT, help="Repository root directory")
    parser.add_argument("--output", default=os.path.join(_REPO_ROOT, "website"), help="Target VitePress directory")
    parser.add_argument("--check", action="store_true", help="Validate compilation and link integrity without writing")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON manifest to stdout")
    args = parser.parse_args(argv)

    manifest = compile_docs_site(args.repo_root, args.output, check_only=args.check)
    if args.as_json:
        print(json.dumps(asdict(manifest), indent=2))
    else:
        print(
            f"[DOCS SITE] Compiled {manifest.skills_count} skills, {manifest.core_cli_count} Core CLI, "
            f"{manifest.docs_pages_count} bilingual guides, {manifest.adr_count} ADRs "
            f"(broken_links={len(manifest.broken_links)}) -> {manifest.output_dir}"
        )
    return 1 if manifest.broken_links else 0


if __name__ == "__main__":
    raise SystemExit(main())
