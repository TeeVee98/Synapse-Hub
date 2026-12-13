#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/report/generate_docs_site.py — Deterministic VitePress Docs & Catalog Compiler
-------------------------------------------------------------------------------------
Compiles Single-Source-of-Truth repository artifacts into VitePress Markdown routes,
navigation sidebars, and JSON catalogs for the Interactive Playground:
  - 51 Skills from `skills_index.json` + `skills/**/SKILL.md`
  - 14 Core CLI commands + 4 Namespace Gateways from `tools/core/cli_specs.json` & `cli.py`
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
    ("architecture", "Architecture Overview", "docs/ARCHITECTURE.en.md", "docs/ARCHITECTURE.md"),
    ("quality-gates", "11 DoD Quality Gates", "docs/QUALITY_GATES.en.md", "docs/QUALITY_GATES.md"),
    ("ci-cd-integration", "CI/CD, SARIF & Homebrew", "docs/CI_CD_INTEGRATION.en.md", "docs/CI_CD_INTEGRATION.md"),
    ("cli-reference", "CLI Reference", "docs/CLI_REFERENCE.en.md", "docs/CLI_REFERENCE.md"),
    ("mcp-setup", "MCP Server Setup", "docs/MCP_SETUP.en.md", "docs/MCP_SETUP.md"),
    ("quickstart", "QC Quickstart", "docs/QC_QUICKSTART.en.md", "docs/QC_QUICKSTART.md"),
    ("contributing", "Contributing", "docs/CONTRIBUTING.en.md", "docs/CONTRIBUTING.md"),
    ("invariants", "Universal Invariants", "docs/INVARIANTS.md", "docs/INVARIANTS.md"),
    ("client-matrix", "Client Support Matrix", "docs/CLIENT_SUPPORT_MATRIX.md", "docs/CLIENT_SUPPORT_MATRIX.md"),
    ("agent-roles", "Agent Roles", "docs/AGENT_ROLES.md", "docs/AGENT_ROLES.md"),
)

SAFE_HTML_TAGS = frozenset({
    "a", "b", "br", "code", "details", "div", "em", "h1", "h2", "h3", "h4", "hr",
    "i", "img", "kbd", "li", "ol", "p", "pre", "span", "strong", "sub", "summary",
    "sup", "table", "tbody", "td", "th", "thead", "tr", "ul",
})

TAG_TOKEN_RE = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9._:-]*)([^>]*)>")
MD_LINK_RE = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")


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
    """Loads 14 Core CLI specs from tools/core/cli_specs.json with deterministic metadata."""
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

    catalog: List[Dict[str, Any]] = []
    for cmd_name in CORE_CLI_COMMANDS:
        spec = by_name.get(cmd_name, {})
        raw_help = spec.get("help", spec.get("description", ""))
        desc = str(raw_help.get("$en", "")).strip() if isinstance(raw_help, dict) else str(raw_help).strip()
        catalog.append({
            "name": cmd_name,
            "tier": "core",
            "command": f"synapse {cmd_name}",
            "npx_command": f"npx @teevee98/synapse-hub {cmd_name}",
            "description": desc or default_descriptions.get(cmd_name, ""),
            "flags": _extract_spec_flags(spec),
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


def _rewrite_internal_doc_links(md_text: str, is_vi: bool) -> str:
    """Rewrites relative cross-doc links to generated VitePress routes to eliminate dead links."""
    prefix = "/vi/guide/" if is_vi else "/guide/"
    doc_map = {
        "ARCHITECTURE.en.md": f"{prefix}architecture",
        "ARCHITECTURE.md": f"{prefix}architecture",
        "QUALITY_GATES.en.md": f"{prefix}quality-gates",
        "QUALITY_GATES.md": f"{prefix}quality-gates",
        "CI_CD_INTEGRATION.en.md": f"{prefix}ci-cd-integration",
        "CI_CD_INTEGRATION.md": f"{prefix}ci-cd-integration",
        "CLI_REFERENCE.en.md": f"{prefix}cli-reference",
        "CLI_REFERENCE.md": f"{prefix}cli-reference",
        "MCP_SETUP.en.md": f"{prefix}mcp-setup",
        "MCP_SETUP.md": f"{prefix}mcp-setup",
        "QC_QUICKSTART.en.md": f"{prefix}quickstart",
        "QC_QUICKSTART.md": f"{prefix}quickstart",
        "CONTRIBUTING.en.md": f"{prefix}contributing",
        "CONTRIBUTING.md": f"{prefix}contributing",
        "INVARIANTS.md": f"{prefix}invariants",
        "CLIENT_SUPPORT_MATRIX.md": f"{prefix}client-matrix",
        "AGENT_ROLES.md": f"{prefix}agent-roles",
    }
    rewritten = md_text
    for fname, route in doc_map.items():
        rewritten = rewritten.replace(f"]({fname})", f"]({route})")
        rewritten = rewritten.replace(f"](docs/{fname})", f"]({route})")
        rewritten = rewritten.replace(f"](./{fname})", f"]({route})")
    # Convert unresolved relative repo links (`../...` or `standards/...`) to GitHub blob URLs
    rewritten = re.sub(
        r"\]\(\.\./([^)\s]+)\)",
        r"](https://github.com/TeeVee98/Synapse-Hub/blob/main/\1)",
        rewritten,
    )
    return rewritten


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _validate_generated_links(generated_root: Path, valid_routes: set[str]) -> Tuple[str, ...]:
    """Checks internal root-relative links in generated index/catalog pages against known routes."""
    broken: List[str] = []
    for rel_check in ("skills/index.md", "cli/index.md", "adr/index.md"):
        p = generated_root / rel_check
        if not p.is_file():
            continue
        for match in MD_LINK_RE.finditer(p.read_text(encoding="utf-8")):
            target = match.group(1)
            if target.startswith("/") and target.rstrip("/") not in valid_routes:
                broken.append(f"{rel_check} -> {target}")
    return tuple(sorted(set(broken)))


def compile_docs_site(
    repo_root: str,
    output_dir: str,
    check_only: bool = False,
) -> DocsBuildManifestDTO:
    """Compiles 51 skills, 14 Core CLI specs, bilingual docs, and ADRs into VitePress sources + JSON catalogs."""
    root = Path(repo_root).resolve()
    if not root.is_dir():
        raise ValueError(f"Repository root does not exist: {repo_root}")

    skills = _extract_skills_catalog(root)
    cli_catalog = _extract_cli_catalog(root)

    tmp_ctx: Optional[tempfile.TemporaryDirectory[str]] = None
    if check_only:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="synapse_docs_check_")
        gen_root = Path(tmp_ctx.name) / "generated"
    else:
        gen_root = Path(output_dir).resolve() / "generated"

    try:
        gen_root.mkdir(parents=True, exist_ok=True)
        valid_routes: set[str] = {"", "/skills", "/cli", "/adr", "/guide", "/vi/guide"}

        # 1. Skills JSON catalog + Overview + 51 detail pages
        skills_public = [{k: v for k, v in s.items() if k != "body"} for s in skills]
        _write_text(gen_root / "skills-catalog.json", json.dumps(skills_public, indent=2, ensure_ascii=False) + "\n")

        domains: Dict[str, List[Dict[str, Any]]] = {}
        for sk in skills:
            domains.setdefault(sk["domain"], []).append(sk)

        skills_index_lines = [
            "# 51 Enterprise QA Skills Catalog",
            "",
            f"Synapse Hub ships **{len(skills)} modular AI QA skills** across **{len(domains)} domains**, auto-compiled from `skills_index.json`.",
            "",
        ]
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
                skill_md = (
                    f"# {sk['id']}\n\n"
                    f"- **Domain:** `{sk['domain']}`\n"
                    f"- **Version:** `{sk['version']}`\n"
                    f"- **Triggers:** {', '.join(f'`{t}`' for t in sk['stack_triggers'])}\n"
                    f"- **Source:** `{sk['path']}`\n\n"
                    f"> {sk['summary']}\n\n"
                    "---\n\n"
                    + _sanitize_markdown_for_vitepress(sk["body"])
                )
                _write_text(gen_root / "skills" / f"{sk['id']}.md", skill_md)
            skills_index_lines.append("")
        _write_text(gen_root / "skills" / "index.md", "\n".join(skills_index_lines))

        # 2. 14 Core CLI + 4 Namespace Gateways catalog + page
        cli_bundle = {
            "core_commands": cli_catalog,
            "namespaces": [{"name": n, "description": d} for n, d in NAMESPACE_GATEWAYS],
        }
        _write_text(gen_root / "cli-catalog.json", json.dumps(cli_bundle, indent=2, ensure_ascii=False) + "\n")

        cli_lines = [
            "# 14 Core CLI Commands & 4 Namespace Gateways",
            "",
            "Install once via `brew install teevee98/tap/synapse-hub`, `pip install synapse-hub`, or zero-install `npx @teevee98/synapse-hub`.",
            "",
            "## Core CLI (14 Essential Commands)",
            "",
            "| Command | Description | Key Flags |",
            "| :--- | :--- | :--- |",
        ]
        for c in cli_catalog:
            flags_str = ", ".join(f"`{f}`" for f in c["flags"][:5]) or "`--help`"
            cli_lines.append(f"| `{c['command']}` | {c['description']} | {flags_str} |")
        cli_lines.extend([
            "",
            "## 4 Namespace Gateways",
            "",
            "| Namespace | Scope |",
            "| :--- | :--- |",
        ])
        for ns_name, ns_desc in NAMESPACE_GATEWAYS:
            cli_lines.append(f"| `synapse {ns_name} --list` | {ns_desc} |")
        _write_text(gen_root / "cli" / "index.md", "\n".join(cli_lines) + "\n")

        # 3. Curated bilingual guides (EN + VI) + local SVG diagrams
        diagrams_src = root / "docs" / "diagrams"
        if diagrams_src.is_dir():
            for rel_target in (gen_root / "guide" / "diagrams", gen_root / "vi" / "guide" / "diagrams"):
                shutil.copytree(diagrams_src, rel_target, dirs_exist_ok=True)

        docs_pages_count = 0
        en_guide_sidebar: List[Dict[str, str]] = []
        vi_guide_sidebar: List[Dict[str, str]] = []
        for slug, title, en_rel, vi_rel in CURATED_DOCS:
            en_src = root / en_rel
            if en_src.is_file():
                body = _rewrite_internal_doc_links(en_src.read_text(encoding="utf-8", errors="replace"), is_vi=False)
                _write_text(gen_root / "guide" / f"{slug}.md", _sanitize_markdown_for_vitepress(body))
                valid_routes.add(f"/guide/{slug}")
                en_guide_sidebar.append({"text": title, "link": f"/guide/{slug}"})
                docs_pages_count += 1
            vi_src = root / vi_rel
            if vi_src.is_file():
                body_vi = _rewrite_internal_doc_links(vi_src.read_text(encoding="utf-8", errors="replace"), is_vi=True)
                _write_text(gen_root / "vi" / "guide" / f"{slug}.md", _sanitize_markdown_for_vitepress(body_vi))
                valid_routes.add(f"/vi/guide/{slug}")
                vi_guide_sidebar.append({"text": title, "link": f"/vi/guide/{slug}"})
                docs_pages_count += 1

        # 4. Architecture Decision Records (ADRs)
        adr_dir = root / "docs" / "adr"
        adr_files = sorted(adr_dir.glob("ADR-*.md")) if adr_dir.is_dir() else []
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
            heading = stem
            for ln in raw_adr.splitlines():
                if ln.startswith("# "):
                    heading = ln[2:].strip()
                    break
            valid_routes.add(f"/adr/{stem}")
            adr_lines.append(f"| [`{stem[:8]}`](/adr/{stem}) | {heading} |")
            _write_text(gen_root / "adr" / f"{stem}.md", _sanitize_markdown_for_vitepress(raw_adr))
        _write_text(gen_root / "adr" / "index.md", "\n".join(adr_lines) + "\n")

        # 5. VitePress Sidebar manifest
        sidebar = {
            "/guide/": [{"text": "Guides", "items": en_guide_sidebar}],
            "/vi/guide/": [{"text": "Hướng dẫn (Tiếng Việt)", "items": vi_guide_sidebar}],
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
            "/cli/": [{"text": "CLI Reference", "items": [{"text": "14 Core CLI & Gateways", "link": "/cli/"}]}],
            "/adr/": [{"text": "Decisions", "items": [{"text": f"All {len(adr_files)} ADRs", "link": "/adr/"}]}],
        }
        _write_text(gen_root / "sidebar.json", json.dumps(sidebar, indent=2, ensure_ascii=False) + "\n")

        broken_links = _validate_generated_links(gen_root, valid_routes)
        return DocsBuildManifestDTO(
            skills_count=len(skills),
            core_cli_count=len(cli_catalog),
            namespaces_count=len(NAMESPACE_GATEWAYS),
            docs_pages_count=docs_pages_count,
            adr_count=len(adr_files),
            broken_links=broken_links,
            output_dir=str(gen_root if not check_only else Path(output_dir).resolve() / "generated"),
        )
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Compile Synapse Hub Docs, 51 Skills & 14 Core CLI for VitePress")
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
