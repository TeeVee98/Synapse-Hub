#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Enterprise AI Documentation & Artifact Linter (Anti-Drift Guard v2.0)
---------------------------------------------------------------
Automatically cross-references AI skills, agent instructions, and markdown
documents against the actual repository files, classes, methods, and test cases.

Checks:
  1. Page Class references: Matches against Keywords/pages/*.groovy.
  2. Test Suite references: Matches against Test Suites/*.ts.
  3. Tool script references: Matches against tools/*.
  4. Test Case references: Matches against Test Cases/*.tc (and validates TC-1..259 range).
  5. Method call references: Matches EnterpriseHelper.xxx() and BasePage.xxx() against real AST/regex methods.

Prevents AI agents from hallucinating nonexistent PageClasses, suites, tools, methods, or test cases.
Supports both Target Test Project mode and Hub Repository mode.
"""
import os
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass


import io
import json
import os
import sys
import glob
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple, Set

ENTRY_DOC_PATHS = [
    "docs/INVARIANTS.md",
    "README.md",
    "README.en.md",
    "SECURITY.md",
    ".github/CONTRIBUTING.md",
    "docs/ARCHITECTURE.md",
    "docs/ARCHITECTURE.en.md",
    "docs/reference/QUALITY_GATES.md",
    "docs/reference/QUALITY_GATES.en.md",
    "docs/CLI_REFERENCE.md",
    "docs/CLI_REFERENCE.en.md",
    "docs/guides/CI_CD_INTEGRATION.md",
    "docs/guides/CI_CD_INTEGRATION.en.md",
    "docs/CONTRIBUTING.md",
    "docs/CONTRIBUTING.en.md",
    "docs/guides/MCP_SETUP.md",
    "docs/guides/MCP_SETUP.en.md",
    "docs/CLIENT_SUPPORT_MATRIX.md",
]

_IGNORED_LINK_AUDIT_DOCS = {
    "AUDIT_REPORT.md",
    "AUDIT_REMEDIATION_PLAN.md",
    "PERFORMANCE_AUDIT_REPORT.md",
    "CHANGELOG.md",
    "implementation_plan.md",
}

_EXTERNAL_OR_ANCHOR_PREFIXES = (
    "http://",
    "https://",
    "mailto:",
    "tel:",
    "data:",
    "javascript:",
    "#",
)


@dataclass(frozen=True)
class BrokenMarkdownLinkDTO:
    """Represents a broken relative Markdown link found in documentation."""

    source_doc: str
    line_number: int
    link_label: str
    target_path: str


@dataclass(frozen=True)
class EntryDocAuditResultDTO:
    """Aggregated audit result for entry-point documentation checks."""

    checked_docs: List[str]
    broken_links: List[BrokenMarkdownLinkDTO] = field(default_factory=list)
    metric_errors: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class DocCodeFenceAuditDTO:
    """Audit result from scanning canonical skill code blocks for banned anti-patterns."""

    scanned_blocks: int
    violations: List[str] = field(default_factory=list)

# Enforce UTF-8 stdout encoding for Windows console compatibility
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

GENERIC_PAGES = {
    "WebPage", "CurrentPage", "LandingPage", "GitHubPage", "SamplePage",
    "BasePage", "Page", "SinglePage", "MultiPage"
}

def extract_groovy_methods(file_path: Any) -> Any:
    """Extracts standard public/static methods from a Groovy class file."""
    methods: Set[Any] = set()
    if not os.path.exists(file_path):
        return methods
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as fp:
            lines = fp.readlines()
        method_pattern = re.compile(
            r'^\s*(?:@\w+\s+)*(?:public|protected|private)?\s*(?:static\s+)?(?:final\s+)?'
            r'(?:void|def|String|int|boolean|List[^\s]*|TestObject|WebDriver|[A-Za-z0-9_<>\[\]]+)\s+([a-z][a-zA-Z0-9_]*)\s*\('
        )
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("*"):
                continue
            m = method_pattern.search(line)
            if m:
                mname = m.group(1)
                if mname not in {"if", "for", "while", "switch", "catch"}:
                    methods.add(mname)
    except (OSError, UnicodeDecodeError) as err:
        sys.stderr.write(f"Notice: Parse methods skipped for {file_path}: {err}\n")
    return methods

def get_actual_entities(repo_root: Any) -> Any:
    pages_dir = os.path.join(repo_root, "Keywords", "pages")
    helpers_dir = os.path.join(repo_root, "Keywords", "helpers")
    suites_dir = os.path.join(repo_root, "Test Suites")
    cases_dir = os.path.join(repo_root, "Test Cases")
    tools_dir = os.path.join(repo_root, "tools")

    actual_pages = set()
    class_methods = {}

    if os.path.isdir(pages_dir):
        for f in os.listdir(pages_dir):
            if f.endswith(".groovy"):
                pname = f[:-7]
                actual_pages.add(pname)
                class_methods[pname] = extract_groovy_methods(os.path.join(pages_dir, f))

    if os.path.isdir(helpers_dir):
        for f in os.listdir(helpers_dir):
            if f.endswith(".groovy"):
                hname = f[:-7]
                class_methods[hname] = extract_groovy_methods(os.path.join(helpers_dir, f))

    actual_suites = set()
    if os.path.isdir(suites_dir):
        for f in os.listdir(suites_dir):
            if f.endswith(".ts"):
                actual_suites.add(f[:-3])

    actual_cases = set()
    actual_tc_ids = set()
    if os.path.isdir(cases_dir):
        for f in os.listdir(cases_dir):
            if f.endswith(".tc"):
                base_name = f[:-3]
                actual_cases.add(base_name)
                m = re.match(r'(TC-\d+)', base_name)
                if m:
                    actual_tc_ids.add(m.group(1))

    actual_tools = set()
    if os.path.isdir(tools_dir):
        for _root, _, _files in os.walk(tools_dir):
            actual_tools.update(_files)
    # Always include Hub tools directory in decoupled architecture
    hub_tools = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    if os.path.isdir(hub_tools):
        for _root, _, _files in os.walk(hub_tools):
            actual_tools.update(_files)

    return actual_pages, actual_suites, actual_cases, actual_tc_ids, actual_tools, class_methods

def find_doc_files(repo_root: Any) -> Any:
    md_patterns = [
        os.path.join(repo_root, ".agents", "**", "*.md"),
        os.path.join(repo_root, "ai-agents", "**", "*.md"),
        os.path.join(repo_root, "docs", "**", "*.md"),
        os.path.join(repo_root, "playbooks", "**", "*.md"),
        os.path.join(repo_root, "standards", "**", "*.md"),
        os.path.join(repo_root, "templates", "**", "*.md"),
        os.path.join(repo_root, "skills", "**", "*.md"),
        os.path.join(repo_root, "testing", "**", "*.md"),
        os.path.join(repo_root, "requirement", "**", "*.md"),
        os.path.join(repo_root, ".cursor", "rules", "*.mdc"),
        os.path.join(repo_root, ".github", "**", "*.md"),
        os.path.join(repo_root, "CLAUDE.md"),
        os.path.join(repo_root, "AGENTS.md"),
        os.path.join(repo_root, "*.md"),
    ]
    doc_files = []
    for pattern in md_patterns:
        for f in glob.glob(pattern, recursive=True):
            if not os.path.isfile(f):
                continue
            rel = os.path.relpath(f, repo_root).replace("\\", "/")
            if any(ignored in rel for ignored in ("node_modules", ".git", "allure-results", "teamwork", "external_repos", "AUDIT_REPORT", "FINAL_REPORT", "AUDIT_REMEDIATION_PLAN", "docs/reports", "docs/research")):
                continue
            doc_files.append(rel)
    return sorted(list(set(doc_files)))

def _validate_skills_manifest_sync(
    repo_root: str,
    manifest_path: str,
    skills_dir: str,
    rules_dir: str,
    workflows_dir: str,
) -> List[str]:
    if not (os.path.exists(manifest_path) and os.path.isdir(skills_dir)):
        return []

    errors: List[str] = []
    try:
        with open(manifest_path, "r", encoding="utf-8") as mf:
            manifest_data = json.load(mf)
        manifest_skill_ids = {s.get("id") for s in manifest_data.get("skills", [])}
        actual_skill_dirs = {
            s.get("id", "")
            for s in manifest_data.get("skills", [])
            if s.get("path", "") and os.path.isfile(os.path.join(repo_root, s.get("path", "")))
        }
        for domain_entry in os.listdir(skills_dir):
            domain_path = os.path.join(skills_dir, domain_entry)
            if not os.path.isdir(domain_path):
                continue
            for skill_entry in os.listdir(domain_path):
                if os.path.isdir(os.path.join(domain_path, skill_entry)):
                    actual_skill_dirs.add(skill_entry)

        unregistered = actual_skill_dirs - manifest_skill_ids
        if unregistered:
            errors.append(f"[skills_manifest.json] Skills on disk not in manifest: {sorted(unregistered)}")
        ghost_manifest = manifest_skill_ids - actual_skill_dirs
        if ghost_manifest:
            errors.append(f"[skills_manifest.json] Skills in manifest missing on disk: {sorted(ghost_manifest)}")
        total_declared = manifest_data.get("totalSkills", len(manifest_skill_ids))
        if total_declared != len(actual_skill_dirs):
            errors.append(
                f"[skills_manifest.json] totalSkills ({total_declared}) does not match actual count ({len(actual_skill_dirs)})"
            )

        actual_rules_count = len([f for f in os.listdir(rules_dir) if f.endswith(".md")]) if os.path.isdir(rules_dir) else 0
        actual_workflows_count = len([f for f in os.listdir(workflows_dir) if f.endswith(".md")]) if os.path.isdir(workflows_dir) else 0

        readme_path = os.path.join(repo_root, "README.md")
        if os.path.exists(readme_path):
            with open(readme_path, "r", encoding="utf-8", errors="ignore") as rf:
                readme_text = rf.read()
            m_rules = re.search(r"\((\d+)\s+Core Rules\)", readme_text)
            if m_rules and int(m_rules.group(1)) != actual_rules_count:
                errors.append(
                    f"[README.md] Documented Core Rules count ({m_rules.group(1)}) differs from actual rules on disk ({actual_rules_count})"
                )
            m_wf = re.search(r"\((\d+)\s+Workflows\)", readme_text)
            if m_wf and int(m_wf.group(1)) != actual_workflows_count:
                errors.append(
                    f"[README.md] Documented Workflows count ({m_wf.group(1)}) differs from actual workflows on disk ({actual_workflows_count})"
                )
            for sid in re.findall(r"\|\s*\d+\s*\|\s*`([a-z0-9\-]+)`\s*\|", readme_text):
                if sid not in actual_skill_dirs:
                    errors.append(f"[README.md] Non-existent skill referenced in skills table: '{sid}'")

        arch_path = os.path.join(repo_root, "docs", "ARCHITECTURE.md")
        if os.path.exists(arch_path):
            with open(arch_path, "r", encoding="utf-8", errors="ignore") as af:
                arch_text = af.read()
            m_arch_skills = re.search(r'Catalog\["(\d+)\s+Standardized Skills', arch_text)
            if m_arch_skills and int(m_arch_skills.group(1)) != len(actual_skill_dirs):
                errors.append(
                    f"[ARCHITECTURE.md] Documented skills count ({m_arch_skills.group(1)}) differs from actual skills on disk ({len(actual_skill_dirs)})"
                )
    except Exception as e:
        errors.append(f"Failed to validate skills_manifest.json: {e}")
    return errors


def _read_json_dict(path: str | Path) -> dict[str, Any]:
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fp:
            data = json.load(fp)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _load_registered_catalog_tools(hub_root: str) -> frozenset[str]:
    """Loads officially registered tools/*.py paths from bundled Hub manifests for lean-npm client mode."""
    registered: set[str] = set()
    cat_data = _read_json_dict(os.path.join(hub_root, "tools", "TOOL_CATALOG.json"))
    for row in cat_data.get("tools", []):
        if isinstance(row, dict) and isinstance(row.get("file"), str):
            registered.add(row["file"].replace("\\", "/"))

    sch_data = _read_json_dict(os.path.join(hub_root, "tools", "tools_schema.json"))
    for info in (sch_data.get("tools") or {}).values():
        if isinstance(info, dict) and isinstance(info.get("path"), str):
            registered.add(info["path"].replace("\\", "/"))

    cli_data = _read_json_dict(os.path.join(hub_root, "tools", "core", "cli_specs.json"))
    for spec in (cli_data.get("registry") or {}).values():
        if isinstance(spec, list) and spec and isinstance(spec[0], str):
            registered.add(spec[0].replace(".", "/") + ".py")
    return frozenset(registered)


def _lint_doc_line(
    repo_root: str,
    doc: str,
    line_no: int,
    line: str,
    is_historical: bool,
    is_managed_skill_doc: bool,
    actual_pages: set[Any],
    actual_suites: set[Any],
    actual_cases: set[Any],
    class_methods: dict[str, Any],
    patterns: dict[str, Any],
    ignored_tool_refs: set[Any],
    catalog_tool_paths: frozenset[str] = frozenset(),
) -> List[str]:
    errors: List[str] = []
    if actual_pages and not (is_historical or is_managed_skill_doc):
        for m in patterns["page"].finditer(line):
            pname = m.group(1)
            if pname not in actual_pages and pname not in GENERIC_PAGES:
                errors.append(
                    f"[{doc}:{line_no}] Non-existent Page Class referenced: '{pname}' (Must be one of {sorted(actual_pages)})"
                )
    if actual_suites and not (is_historical or is_managed_skill_doc):
        for m in patterns["suite"].finditer(line):
            sname = m.group(1)
            if "xxx" not in sname.lower() and "example" not in sname.lower() and sname not in actual_suites:
                errors.append(f"[{doc}:{line_no}] Non-existent Test Suite referenced: '{sname}'")
    if not is_historical:
        for m in patterns["tool"].finditer(line):
            tool_path = m.group(1)
            if os.path.basename(tool_path) in ignored_tool_refs or tool_path in ignored_tool_refs:
                continue
            if not os.path.isfile(os.path.join(repo_root, tool_path)) and not os.path.isfile(os.path.join(_REPO_ROOT, tool_path)):
                if is_managed_skill_doc and tool_path in catalog_tool_paths:
                    continue
                errors.append(f"[{doc}:{line_no}] Non-existent tool script referenced: '{tool_path}'")
    if actual_cases and not (is_historical or is_managed_skill_doc):
        for m in patterns["tc_id"].finditer(line):
            tcid = m.group(1)
            num = int(tcid[3:])
            if num < 1 or num > 259:
                errors.append(
                    f"[{doc}:{line_no}] Out-of-range Test Case ID referenced: '{tcid}' (Valid range: TC-1 to TC-259)"
                )
        for m in patterns["tc_path"].finditer(line):
            tcname = m.group(1).strip()
            if "xxx" in tcname.lower() or "*" in tcname or "example" in tcname.lower():
                continue
            tcname = tcname[:-3] if tcname.endswith(".tc") else tcname
            if tcname not in actual_cases and not any(c.startswith(tcname) for c in actual_cases):
                errors.append(f"[{doc}:{line_no}] Non-existent Test Case path referenced: 'Test Cases/{tcname}'")
    for m in patterns["method"].finditer(line):
        cname, mname = m.group(1), m.group(2)
        if "xxx" in mname.lower() or "example" in mname.lower() or cname not in class_methods:
            continue
        valid_methods = class_methods[cname]
        if cname != "BasePage" and "BasePage" in class_methods:
            valid_methods = valid_methods.union(class_methods["BasePage"])
        if mname not in valid_methods:
            errors.append(
                f"[{doc}:{line_no}] Non-existent method referenced: '{cname}.{mname}()' (Class '{cname}' does not define this method)"
            )
    return errors


def _validate_hub_mode_parity(repo_root: str, tool_pattern: re.Pattern[str], ignored_tool_refs: set[Any]) -> List[str]:
    from tools.core.gates.base import detect_repo_mode

    if detect_repo_mode(repo_root) != "HUB":
        return []
    errors: List[str] = []
    bilingual_pairs = [
        ("README.md", "README.en.md"),
        (os.path.join("docs", "ARCHITECTURE.md"), os.path.join("docs", "ARCHITECTURE.en.md")),
    ]
    for vi_rel, en_rel in bilingual_pairs:
        vi_exists = os.path.exists(os.path.join(repo_root, vi_rel))
        en_exists = os.path.exists(os.path.join(repo_root, en_rel))
        if vi_exists and not en_exists:
            errors.append(f"Missing English bilingual documentation counterpart for {vi_rel}: expected {en_rel}")
        elif not vi_exists and en_exists:
            errors.append(f"Missing Vietnamese bilingual documentation counterpart for {en_rel}: expected {vi_rel}")

    if os.path.abspath(repo_root) == os.path.abspath(_REPO_ROOT):
        import io as _io
        from tools.core import sync_agent_rules

        _old_out = sys.stdout
        sys.stdout = _io.StringIO()
        try:
            sync_rc = sync_agent_rules.sync_all(check_only=True)
        finally:
            sys.stdout = _old_out
        if sync_rc != 0:
            errors.append(
                "[sync_agent_rules] IDE bridge files (CLAUDE.md, .cursorrules, .windsurfrules, copilot-instructions.md) "
                "drifted from canonical AGENTS.md. Run 'python tools/core/sync_agent_rules.py'."
            )

    ex_files = [
        ex_file
        for ex_ext in ("*.bats", "*.json", "*.sh")
        for ex_file in glob.glob(os.path.join(repo_root, "skills", "**", "examples", ex_ext), recursive=True)
    ]
    for ex_file in ex_files:
        try:
            with open(ex_file, "r", encoding="utf-8", errors="ignore") as ef:
                ex_text = ef.read()
        except OSError:
            continue
        for m_tool in tool_pattern.finditer(ex_text):
            t_rel = m_tool.group(1)
            if os.path.basename(t_rel) in ignored_tool_refs or t_rel in ignored_tool_refs:
                continue
            if not os.path.isfile(os.path.join(repo_root, t_rel)):
                rel_ex = os.path.relpath(ex_file, repo_root).replace("\\", "/")
                errors.append(f"[{rel_ex}] Non-existent tool script referenced in skill example: '{t_rel}'")
    return errors


def lint_docs(repo_root: Any) -> Any:
    actual_pages, actual_suites, actual_cases, actual_tc_ids, actual_tools, class_methods = get_actual_entities(repo_root)
    doc_files = find_doc_files(repo_root)

    patterns = {
        "page": re.compile(r"\b([A-Z][A-Za-z0-9]+Page)\b"),
        "suite": re.compile(r'(?:Test Suites/|-Suite\s+["\'](?:Test Suites/)?|--testSuitePath=["\'](?:Test Suites/)?)([A-Za-z0-9_]+)'),
        "tool": re.compile(r"\b(tools/[a-zA-Z0-9_\-/]+\.(?:py|sh|ps1|bat|js))\b"),
        "tc_id": re.compile(r"\b(TC-\d+)\b"),
        "tc_path": re.compile(r'Test Cases/([A-Za-z0-9_ \-\.\(\)]+?)(?:\.tc)?["\s\)]'),
        "method": re.compile(r"\b(EnterpriseHelper|BasePage|[A-Z][a-zA-Z0-9]+Page)\.([a-z][a-zA-Z0-9_]+)\s*\("),
    }

    errors: List[str] = []
    warnings: List[str] = []
    ignored_tool_refs = {"api_matrix.json", "output.json", "report.json", "output.txt", "summary.json", "custom_security_headers.py"}

    manifest_path = os.path.join(repo_root, "skills_manifest.json")
    skills_dir = os.path.join(repo_root, "skills")
    if not os.path.isdir(skills_dir):
        skills_dir = os.path.join(repo_root, ".agents", "skills")
    rules_dir = os.path.join(repo_root, ".agents", "rules")
    workflows_dir = os.path.join(repo_root, "ai-agents", "workflows")
    if not os.path.isdir(workflows_dir):
        workflows_dir = os.path.join(repo_root, ".agents", "workflows")

    errors.extend(_validate_skills_manifest_sync(repo_root, manifest_path, skills_dir, rules_dir, workflows_dir))

    is_hub_repo = os.path.isfile(manifest_path)
    catalog_tool_paths = frozenset() if is_hub_repo else _load_registered_catalog_tools(_REPO_ROOT)

    for doc in doc_files:
        full_path = os.path.join(repo_root, doc)
        try:
            with open(full_path, "r", encoding="utf-8", errors="ignore") as fp:
                lines = fp.readlines()
        except Exception as e:
            errors.append(f"Cannot read {doc}: {e}")
            continue

        doc_normalized = doc.replace("\\", "/")
        is_managed_skill_doc = (
            doc_normalized.startswith(".agents/skills/")
            and os.path.isfile(os.path.join(repo_root, ".agents", "skills", ".synapse-managed.json"))
        )
        is_historical = any(
            token in doc_normalized
            for token in ("FINAL_REPORT.md", "POM_REFACTORING_PLAN.md", "CHANGELOG.md", "AUDIT_REMEDIATION_PLAN.md", "docs/reports", "docs/research")
        )
        for line_no, line in enumerate(lines, 1):
            errors.extend(
                _lint_doc_line(
                    repo_root, doc, line_no, line, is_historical, is_managed_skill_doc,
                    actual_pages, actual_suites, actual_cases, class_methods, patterns, ignored_tool_refs,
                    catalog_tool_paths=catalog_tool_paths,
                )
            )

    errors.extend(check_doc_metrics_consistency(repo_root))
    errors.extend(check_markdown_relative_links(repo_root, doc_paths=ENTRY_DOC_PATHS))
    errors.extend(check_skill_code_fences(repo_root).violations)
    errors.extend(_validate_hub_mode_parity(repo_root, patterns["tool"], ignored_tool_refs))
    errors.extend(check_rule_file_byte_caps(repo_root))
    agent_integrity = validate_agent_manifest_integrity(Path(repo_root))
    if not agent_integrity.passed:
        for finding in agent_integrity.findings:
            errors.append(f"[{finding.code}] {finding.agent_id}: {finding.detail}")
    return errors, warnings


@dataclass(frozen=True)
class AgentManifestIntegrityFindingDTO:
    agent_id: str
    code: Literal[
        "BROKEN_SKILL_REF",
        "ORPHANED_SKILL",
        "MISSING_PROMPT_DEFENSE",
        "MISSING_MODE_DIFF",
        "UNWIRED_SPECIALIST",
        "ZERO_SKILLS_DECLARED",
    ]
    severity: Literal["CRITICAL", "HIGH", "MEDIUM"]
    detail: str


@dataclass(frozen=True)
class AgentManifestIntegrityReportDTO:
    passed: bool
    total_agents: int
    total_skills: int
    broken_skill_refs: Tuple[str, ...]
    orphaned_skills: Tuple[str, ...]
    unwired_specialists: Tuple[str, ...]
    findings: Tuple[AgentManifestIntegrityFindingDTO, ...]


def _parse_agent_frontmatter_skills(text: str) -> List[str]:
    """Extracts YAML frontmatter skills list from an agent markdown file (nesting <= 2)."""
    fm_match = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
    if not fm_match:
        return []
    skills: List[str] = []
    in_skills = False
    for line in fm_match.group(1).splitlines():
        if re.match(r"^skills\s*:", line):
            inline = line.split(":", 1)[1].strip()
            if inline.startswith("[") and inline.endswith("]"):
                skills.extend(
                    cleaned
                    for cleaned in (item.strip().strip('"').strip("'") for item in inline[1:-1].split(","))
                    if cleaned
                )
                in_skills = False
            else:
                in_skills = True
            continue
        if not in_skills:
            continue
        if re.match(r"^\s*-\s+", line):
            val = re.sub(r"^\s*-\s+", "", line).strip().strip('"').strip("'")
            if val:
                skills.append(val)
        elif line.strip() and not line.startswith(" "):
            in_skills = False
    return skills


def validate_agent_manifest_integrity(repo_root: Path | str) -> AgentManifestIntegrityReportDTO:
    """Validates closed-world parity across skills_index.json, agents_manifest.json, and ai-agents/**/*.md."""
    root = Path(repo_root)
    agents_manifest_path = root / "agents_manifest.json"
    skills_index_path = root / "skills_index.json"
    if not (agents_manifest_path.is_file() and skills_index_path.is_file()):
        return AgentManifestIntegrityReportDTO(
            passed=True,
            total_agents=0,
            total_skills=0,
            broken_skill_refs=(),
            orphaned_skills=(),
            unwired_specialists=(),
            findings=(),
        )

    skills_data = _read_json_dict(skills_index_path)
    manifest_data = _read_json_dict(agents_manifest_path)
    skill_ids: Set[str] = {
        str(item.get("id", "")).strip()
        for item in skills_data.get("skills", [])
        if isinstance(item, dict) and str(item.get("id", "")).strip()
    }
    personas = [p for p in manifest_data.get("personas", []) if isinstance(p, dict)]
    specialists = [s for s in manifest_data.get("specialists", []) if isinstance(s, dict)]
    all_agents = personas + specialists

    fsm_stages = manifest_data.get("fsm_stages", {})
    fsm_specialist_hooks: Set[str] = set()
    if isinstance(fsm_stages, dict):
        for stage_cfg in fsm_stages.values():
            if not isinstance(stage_cfg, dict):
                continue
            for hook_id in stage_cfg.get("specialist_hooks", []):
                if isinstance(hook_id, str) and hook_id.strip():
                    fsm_specialist_hooks.add(hook_id.strip())
            for actor_id in stage_cfg.get("actors", []):
                if isinstance(actor_id, str) and actor_id.strip():
                    fsm_specialist_hooks.add(actor_id.strip())

    orchestrator_text = ""
    for persona in personas:
        if persona.get("id") == "orchestrator":
            orch_path = root / str(persona.get("file", ""))
            if orch_path.is_file():
                orchestrator_text = orch_path.read_text(encoding="utf-8", errors="ignore")
            break

    findings: List[AgentManifestIntegrityFindingDTO] = []
    broken_skill_refs: List[str] = []
    unwired_specialists: List[str] = []
    owned_skills: Set[str] = set()

    specialist_ids = {str(s.get("id", "")).strip() for s in specialists}

    for agent in all_agents:
        agent_id = str(agent.get("id", "")).strip()
        rel_file = str(agent.get("file", "")).strip()
        agent_path = root / rel_file
        if not agent_id or not agent_path.is_file():
            findings.append(
                AgentManifestIntegrityFindingDTO(
                    agent_id=agent_id or rel_file or "unknown",
                    code="UNWIRED_SPECIALIST",
                    severity="CRITICAL",
                    detail=f"Agent definition file missing on disk: {rel_file}",
                )
            )
            continue

        content = agent_path.read_text(encoding="utf-8", errors="ignore")
        declared_skills = _parse_agent_frontmatter_skills(content)
        if not declared_skills:
            findings.append(
                AgentManifestIntegrityFindingDTO(
                    agent_id=agent_id,
                    code="ZERO_SKILLS_DECLARED",
                    severity="HIGH",
                    detail=f"Agent '{agent_id}' ({rel_file}) declares zero frontmatter skills.",
                )
            )
        for sid in declared_skills:
            if sid not in skill_ids:
                ref = f"{agent_id}:{sid}"
                broken_skill_refs.append(ref)
                findings.append(
                    AgentManifestIntegrityFindingDTO(
                        agent_id=agent_id,
                        code="BROKEN_SKILL_REF",
                        severity="CRITICAL",
                        detail=f"Skill '{sid}' in {rel_file} does not exist in skills_index.json.",
                    )
                )
            else:
                owned_skills.add(sid)

        if "Prompt Defense" not in content:
            findings.append(
                AgentManifestIntegrityFindingDTO(
                    agent_id=agent_id,
                    code="MISSING_PROMPT_DEFENSE",
                    severity="HIGH",
                    detail=f"Agent '{agent_id}' ({rel_file}) is missing a Prompt Defense Baseline section.",
                )
            )

        if not any(tok in content for tok in ("Client-Project Mode", "Hub-Internal Mode", "SYNAPSE_MODE")):
            findings.append(
                AgentManifestIntegrityFindingDTO(
                    agent_id=agent_id,
                    code="MISSING_MODE_DIFF",
                    severity="MEDIUM",
                    detail=f"Agent '{agent_id}' ({rel_file}) is missing Client-Project vs Hub-Internal Mode Differentiation.",
                )
            )

        if agent_id in specialist_ids:
            in_fsm = agent_id in fsm_specialist_hooks
            in_orch = (not orchestrator_text) or (agent_id in orchestrator_text)
            if not (in_fsm and in_orch):
                unwired_specialists.append(agent_id)
                findings.append(
                    AgentManifestIntegrityFindingDTO(
                        agent_id=agent_id,
                        code="UNWIRED_SPECIALIST",
                        severity="CRITICAL",
                        detail=(
                            f"Specialist '{agent_id}' is not fully wired "
                            f"(fsm_hook={in_fsm}, orchestrator_dispatch={in_orch})."
                        ),
                    )
                )

    orphaned_skills = sorted(skill_ids - owned_skills)
    for orphan in orphaned_skills:
        findings.append(
            AgentManifestIntegrityFindingDTO(
                agent_id="manifest",
                code="ORPHANED_SKILL",
                severity="HIGH",
                detail=f"Active skill '{orphan}' in skills_index.json has zero owning agents.",
            )
        )

    return AgentManifestIntegrityReportDTO(
        passed=len(findings) == 0,
        total_agents=len(all_agents),
        total_skills=len(skill_ids),
        broken_skill_refs=tuple(sorted(broken_skill_refs)),
        orphaned_skills=tuple(orphaned_skills),
        unwired_specialists=tuple(sorted(unwired_specialists)),
        findings=tuple(findings),
    )


def check_rule_file_byte_caps(repo_root: str, limit_bytes: int = 24_000) -> List[str]:
    """Verifies workspace rule files do not exceed Antigravity's 24,000 B silent truncation cap."""
    from tools.core.session_snapshot import detect_oversized_rule_files

    oversized = detect_oversized_rule_files(repo_root, limit_bytes=limit_bytes)
    return [
        (
            f"[{item.rel_path}] Workspace rule file is {item.size_bytes} bytes "
            f"(exceeds {limit_bytes}B host truncation cap by {item.truncated_bytes} bytes; split rule file)"
        )
        for item in oversized
    ]


def check_skill_code_fences(repo_root: str) -> DocCodeFenceAuditDTO:
    """Scans fenced code blocks in skills/**/SKILL.md and references/*.md for banned wait anti-patterns."""
    skills_root = os.path.join(repo_root, "skills")
    if not os.path.isdir(skills_root):
        return DocCodeFenceAuditDTO(scanned_blocks=0, violations=[])

    banned_wait_re = re.compile(r"\bwaitForTimeout\s*\(")
    banned_netidle_re = re.compile(
        r"waitForLoadState\(\s*['\"]networkidle['\"]\s*\)|waitUntil\s*:\s*['\"]networkidle['\"]"
    )
    antipattern_comment_re = re.compile(
        r"(?:classification:\s*anti-pattern|anti-pattern|❌|\bavoid\b|\bnever\b|\bforbid|\bprohibit|\bban\b)",
        re.IGNORECASE,
    )

    scanned_blocks = 0
    violations: List[str] = []

    skill_docs = sorted(
        set(glob.glob(os.path.join(skills_root, "*", "*", "SKILL.md")))
        | set(glob.glob(os.path.join(skills_root, "*", "*", "references", "*.md")))
    )
    for skill_md in skill_docs:
        rel_doc = os.path.relpath(skill_md, repo_root).replace("\\", "/")
        try:
            with open(skill_md, "r", encoding="utf-8", errors="ignore") as fh:
                lines = fh.readlines()
        except OSError:
            continue

        in_fence = block_is_antipattern = False
        recent_lines: List[str] = []

        for line_no, raw_line in enumerate(lines, 1):
            stripped = raw_line.strip()
            if stripped.startswith("```") or stripped.startswith("~~~"):
                if not in_fence:
                    in_fence = True
                    scanned_blocks += 1
                    context_header = " ".join(recent_lines[-2:])
                    block_is_antipattern = bool(
                        re.search(r"classification:\s*anti-pattern", context_header, re.IGNORECASE)
                    )
                else:
                    in_fence = False
                recent_lines.append(stripped)
                continue

            if not in_fence:
                recent_lines.append(stripped)
                continue

            if block_is_antipattern or antipattern_comment_re.search(stripped):
                continue

            if banned_wait_re.search(stripped):
                violations.append(
                    f"[{rel_doc}:{line_no}] Canonical skill code block contains prohibited static sleep 'waitForTimeout()'"
                )
            if banned_netidle_re.search(stripped):
                violations.append(
                    f"[{rel_doc}:{line_no}] Canonical skill code block contains flaky unconditional 'waitForLoadState(networkidle)'"
                )

    return DocCodeFenceAuditDTO(scanned_blocks=scanned_blocks, violations=violations)


def _discover_entry_doc_paths(repo_root: str) -> List[str]:
    """Discovers root, .github/, and docs/ Markdown files when explicit paths are omitted."""
    candidates: List[str] = []
    search_dirs = [
        repo_root,
        os.path.join(repo_root, ".github"),
        os.path.join(repo_root, "docs"),
    ]
    for directory in search_dirs:
        if not os.path.isdir(directory):
            continue
        for entry in sorted(os.listdir(directory)):
            if not entry.endswith(".md") or entry in _IGNORED_LINK_AUDIT_DOCS:
                continue
            full = os.path.join(directory, entry)
            if os.path.isfile(full):
                candidates.append(os.path.relpath(full, repo_root).replace("\\", "/"))
    return candidates


def check_markdown_relative_links(repo_root: str, doc_paths: Optional[List[str]] = None) -> List[str]:
    """Detects broken relative Markdown links in root and docs/ entry files."""
    target_docs = doc_paths if doc_paths is not None else _discover_entry_doc_paths(repo_root)
    link_pattern = re.compile(r'\[([^\]]+)\]\(([^)]*)\)')
    inline_code_pattern = re.compile(r'`[^`]*`')
    errors: List[str] = []

    for rel_doc in target_docs:
        norm_doc = rel_doc.replace("\\", "/")
        abs_doc = os.path.join(repo_root, rel_doc)
        if not os.path.isfile(abs_doc):
            continue

        with open(abs_doc, "r", encoding="utf-8", errors="ignore") as fp:
            lines = fp.readlines()

        in_fence = False
        doc_dir = os.path.dirname(abs_doc)
        for line_no, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("```") or stripped.startswith("~~~"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue

            # Preserve code-formatted labels but ignore inline examples containing entire links.
            cleaned = inline_code_pattern.sub(lambda m: "" if "](" in m[0] else m[0], line)
            for match in link_pattern.finditer(cleaned):
                label = match.group(1).strip()
                raw_target = match.group(2).strip()
                if not raw_target:
                    continue
                target_token = raw_target.split()[0].strip("<>")
                if not target_token or target_token.lower().startswith(_EXTERNAL_OR_ANCHOR_PREFIXES):
                    continue
                target_file = target_token.split("#", 1)[0].split("?", 1)[0]
                if not target_file:
                    continue

                resolved = os.path.normpath(os.path.join(doc_dir, target_file))
                if not os.path.exists(resolved):
                    finding = BrokenMarkdownLinkDTO(
                        source_doc=norm_doc,
                        line_number=line_no,
                        link_label=label,
                        target_path=target_file,
                    )
                    errors.append(
                        f"[{finding.source_doc}:{finding.line_number}] Broken relative Markdown link "
                        f"'[{finding.link_label}]({finding.target_path})' -> target does not exist"
                    )

    return errors


def check_doc_metrics_consistency(repo_root: str) -> List[str]:
    """Verifies that documented counts (skills, tools, DoD gates) accurately match disk."""
    errors: List[str] = []
    skills_dir = os.path.join(repo_root, "skills")
    if not os.path.isdir(skills_dir):
        skills_dir = os.path.join(repo_root, ".agents", "skills")
    tools_dir = os.path.join(repo_root, "tools")

    has_skills = os.path.isdir(skills_dir)
    has_tools = os.path.isdir(tools_dir)
    if not has_skills and not has_tools:
        return errors

    skills_count = 0
    if has_skills:
        # v4.0+: skills are 2 levels deep (domain/skill-id/SKILL.md)
        skills_count = sum(
            1
            for domain_entry in os.listdir(skills_dir)
            if os.path.isdir(os.path.join(skills_dir, domain_entry))
            for skill_entry in os.listdir(os.path.join(skills_dir, domain_entry))
            if os.path.isdir(os.path.join(skills_dir, domain_entry, skill_entry))
            and os.path.exists(os.path.join(skills_dir, domain_entry, skill_entry, "SKILL.md"))
        )

    tools_count = 0
    if has_tools:
        for walk_root, dir_names, file_names in os.walk(tools_dir):
            dir_names[:] = [d for d in dir_names if d != "__pycache__"]
            tools_count += sum(
                1 for fname in file_names if fname.endswith(".py") and fname != "__init__.py"
            )

    obsolete_patterns = [
        (re.compile(r'\b(42|50)\s+(kỹ năng|skills?)\b', re.IGNORECASE), f"Obsolete skill count detected (real count: {skills_count})"),
        (re.compile(r'\b(60|68)\s+(công cụ|tools?)\b', re.IGNORECASE), f"Obsolete tool count detected (real count: {tools_count})"),
        (re.compile(r'\b(9|10)\s+Cổng\s+Chất\s+Lượng\b', re.IGNORECASE), "Obsolete gate count detected: must refer to 11 Cổng Chất Lượng DoD (Gate 1–11)"),
        (re.compile(r'\b(9|10)\s+(?:DoD\s+|Definition-of-Done\s*\(DoD\)\s*)?Quality\s+Gates\b', re.IGNORECASE), "Obsolete gate count detected: must refer to 11 Quality Gates DoD (Gate 1–11)"),
    ]

    docs_to_check = [
        os.path.join(repo_root, "README.md"),
        os.path.join(repo_root, "README.en.md"),
        os.path.join(repo_root, "action.yml"),
        os.path.join(repo_root, ".github", "CONTRIBUTING.md"),
        os.path.join(repo_root, ".github", "workflows", "validate_skills.yml"),
        os.path.join(repo_root, ".github", "workflows", "docker.yml"),
        os.path.join(repo_root, "docs", "ARCHITECTURE.md"),
        os.path.join(repo_root, "docs", "ARCHITECTURE.en.md"),
        os.path.join(repo_root, "docs", "CONTRIBUTING.md"),
        os.path.join(repo_root, "docs", "CONTRIBUTING.en.md"),
        os.path.join(repo_root, "docs", "guides", "MCP_SETUP.md"),
        os.path.join(repo_root, "docs", "guides", "MCP_SETUP.en.md"),
        os.path.join(repo_root, "docs", "reference", "QUALITY_GATES.md"),
        os.path.join(repo_root, "docs", "reference", "QUALITY_GATES.en.md"),
    ]

    for doc_path in docs_to_check:
        if not os.path.exists(doc_path):
            continue
        rel_doc = os.path.relpath(doc_path, repo_root)
        with open(doc_path, "r", encoding="utf-8", errors="ignore") as f:
            for line_no, line in enumerate(f, 1):
                for pattern, msg in obsolete_patterns:
                    if pattern.search(line):
                        errors.append(f"[{rel_doc}:{line_no}] {msg}: '{line.strip()}'")

    drift_report = audit_quality_gate_and_manifest_drift(Path(repo_root))
    for finding in drift_report.findings:
        if finding.code != "GATE_COUNT_DRIFT":
            errors.append(
                f"[{finding.file_path}] {finding.code}: expected {finding.expected_value}, got {finding.actual_value}"
            )

    return errors


@dataclass(frozen=True)
class GovernanceDriftFindingDTO:
    code: str
    file_path: str
    expected_value: str
    actual_value: str
    severity: str


@dataclass(frozen=True)
class MaintainabilityDriftReportDTO:
    status: str
    canonical_gate_count: int
    lockfile_synced: bool
    npm_zero_dep_verified: bool
    findings: Tuple[GovernanceDriftFindingDTO, ...]


def _normalize_pep503_name(raw_name: str) -> str:
    return re.sub(r"[-_.]+", "-", raw_name.strip().lower())


def _parse_version_tuple(raw_ver: str) -> Tuple[int, ...]:
    nums = [int(tok) for tok in re.findall(r"\d+", raw_ver)]
    return tuple(nums) if nums else (0,)


def _audit_lockfile_sync(repo_root: Path) -> Tuple[bool, List[GovernanceDriftFindingDTO]]:
    dev_path = repo_root / "requirements-dev.txt"
    lock_path = repo_root / "requirements.lock"
    if not (dev_path.is_file() and lock_path.is_file()):
        return True, []

    locked: Dict[str, List[Tuple[int, ...]]] = {}
    for raw_line in lock_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.split("#", 1)[0].strip().rstrip("\\").strip()
        if not line or line.startswith("-"):
            continue
        req_part = line.split(";", 1)[0].strip().rstrip("\\").strip()
        if "==" not in req_part:
            continue
        pkg, ver = req_part.split("==", 1)
        locked.setdefault(_normalize_pep503_name(pkg), []).append(_parse_version_tuple(ver))

    findings: List[GovernanceDriftFindingDTO] = []
    for raw_line in dev_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        req_part = line.split(";", 1)[0].strip()
        m = re.match(r"^([A-Za-z0-9._-]+)\s*(>=|==)\s*([A-Za-z0-9._+-]+)$", req_part)
        if not m:
            continue
        pkg_raw, op, req_ver = m.group(1), m.group(2), m.group(3)
        norm_pkg = _normalize_pep503_name(pkg_raw)
        pinned_versions = locked.get(norm_pkg, [])
        if not pinned_versions:
            findings.append(
                GovernanceDriftFindingDTO(
                    code="LOCKFILE_PACKAGE_MISSING",
                    file_path="requirements.lock",
                    expected_value=f"{pkg_raw}{op}{req_ver}",
                    actual_value="missing",
                    severity="ERROR",
                )
            )
            continue
        req_tuple = _parse_version_tuple(req_ver)
        if not all(pv >= req_tuple for pv in pinned_versions):
            findings.append(
                GovernanceDriftFindingDTO(
                    code="LOCKFILE_VERSION_MISMATCH",
                    file_path="requirements.lock",
                    expected_value=f"{pkg_raw}>={req_ver}",
                    actual_value=f"{pkg_raw}=={min(pinned_versions)}",
                    severity="ERROR",
                )
            )
    return (len(findings) == 0), findings


def audit_quality_gate_and_manifest_drift(
    repo_root: Path,
    canonical_gate_count: int = 11,
) -> MaintainabilityDriftReportDTO:
    """Validates single-source parity across quality gate docs, action.yml, manifests, lockfile, and root package.json."""
    root = Path(repo_root)
    if canonical_gate_count < 1:
        raise ValueError(f"canonical_gate_count must be >= 1, got {canonical_gate_count}")
    if not root.exists() or not root.is_dir():
        raise ValueError(f"repo_root does not exist or is not a directory: {repo_root}")

    findings: List[GovernanceDriftFindingDTO] = []
    obsolete_gate_re = re.compile(
        r"\b(9|10)\s+(?:DoD\s+|Definition-of-Done\s*\(DoD\)\s*)?Quality\s+Gates\b|\b(9|10)\s+Cổng\s+Chất\s+Lượng\b",
        re.IGNORECASE,
    )
    gate_targets = [
        "README.md",
        "README.en.md",
        "action.yml",
        "docs/guides/MCP_SETUP.md",
        "docs/guides/MCP_SETUP.en.md",
        "docs/reference/QUALITY_GATES.md",
        "docs/reference/QUALITY_GATES.en.md",
        ".github/workflows/validate_skills.yml",
        ".github/workflows/docker.yml",
    ]
    for rel in gate_targets:
        candidate = root / rel
        if not candidate.is_file():
            continue
        for line_no, line in enumerate(candidate.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if obsolete_gate_re.search(line):
                findings.append(
                    GovernanceDriftFindingDTO(
                        code="GATE_COUNT_DRIFT",
                        file_path=f"{rel}:{line_no}",
                        expected_value=f"{canonical_gate_count} Quality Gates",
                        actual_value=line.strip(),
                        severity="ERROR",
                    )
                )

    lockfile_synced, lock_findings = _audit_lockfile_sync(root)
    findings.extend(lock_findings)

    npm_zero_dep_verified = True
    pkg_json_path = root / "package.json"
    pkg_version: Optional[str] = None
    pkg_is_hub = False
    if pkg_json_path.is_file():
        try:
            pkg_data = json.loads(pkg_json_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            npm_zero_dep_verified = False
            findings.append(
                GovernanceDriftFindingDTO(
                    code="PACKAGE_JSON_INVALID",
                    file_path="package.json",
                    expected_value="valid JSON object",
                    actual_value=str(exc),
                    severity="ERROR",
                )
            )
            pkg_data = {}
        if isinstance(pkg_data, dict):
            pkg_version = pkg_data.get("version")
            pkg_name = str(pkg_data.get("name", "")).lower()
            pkg_is_hub = (
                "synapse-hub" in pkg_name
                or (root / "skills_manifest.json").is_file()
                or (root / "models_manifest.json").is_file()
            )
            has_npm_deps = bool(pkg_data.get("dependencies")) or bool(pkg_data.get("devDependencies"))
            if pkg_is_hub and has_npm_deps and not (root / "package-lock.json").is_file():
                npm_zero_dep_verified = False
                findings.append(
                    GovernanceDriftFindingDTO(
                        code="NPM_LOCKFILE_MISSING",
                        file_path="package.json",
                        expected_value="zero root npm dependencies or committed package-lock.json",
                        actual_value="non-empty dependencies without package-lock.json",
                        severity="ERROR",
                    )
                )

    if pkg_version and pkg_is_hub:
        versioned_manifests = [
            ("skills_manifest.json", "version"),
            ("agents_manifest.json", "version"),
            ("models_manifest.json", "hub_version"),
            ("agentskills.json", "version"),
            ("plugin.json", "version"),
            (".claude-plugin/plugin.json", "version"),
            (".cursor-plugin/plugin.json", "version"),
            (".codex-plugin/plugin.json", "version"),
            (".release-please-manifest.json", "."),
            ("synapse.config.json", "version"),
        ]
        for rel_manifest, ver_key in versioned_manifests:
            m_path = root / rel_manifest
            if not m_path.is_file():
                continue
            try:
                m_data = json.loads(m_path.read_text(encoding="utf-8"))
                found_ver = m_data.get(ver_key) if isinstance(m_data, dict) else None
                if found_ver is not None and str(found_ver) != str(pkg_version):
                    findings.append(
                        GovernanceDriftFindingDTO(
                            code="MANIFEST_VERSION_DRIFT",
                            file_path=rel_manifest,
                            expected_value=str(pkg_version),
                            actual_value=str(found_ver),
                            severity="ERROR",
                        )
                    )
            except (OSError, json.JSONDecodeError) as exc:
                findings.append(
                    GovernanceDriftFindingDTO(
                        code="MANIFEST_JSON_INVALID",
                        file_path=rel_manifest,
                        expected_value="valid JSON object",
                        actual_value=str(exc),
                        severity="ERROR",
                    )
                )

    skills_idx_path = root / "skills_index.json"
    skills_man_path = root / "skills_manifest.json"
    if skills_idx_path.is_file() and skills_man_path.is_file():
        try:
            idx_data = json.loads(skills_idx_path.read_text(encoding="utf-8"))
            man_data = json.loads(skills_man_path.read_text(encoding="utf-8"))
            idx_count = len(idx_data.get("skills", [])) if isinstance(idx_data, dict) else -1
            man_count = len(man_data.get("skills", [])) if isinstance(man_data, dict) else -1
            if idx_count >= 0 and man_count >= 0 and idx_count != man_count:
                findings.append(
                    GovernanceDriftFindingDTO(
                        code="SKILL_CATALOG_COUNT_DRIFT",
                        file_path="skills_index.json",
                        expected_value=f"{man_count} skills (matching skills_manifest.json)",
                        actual_value=f"{idx_count} skills",
                        severity="ERROR",
                    )
                )
        except (OSError, json.JSONDecodeError) as exc:
            findings.append(
                GovernanceDriftFindingDTO(
                    code="SKILL_CATALOG_JSON_INVALID",
                    file_path="skills_index.json",
                    expected_value="valid JSON objects in skills_index.json and skills_manifest.json",
                    actual_value=str(exc),
                    severity="ERROR",
                )
            )

    status = "PASS" if not findings else "FAIL"
    return MaintainabilityDriftReportDTO(
        status=status,
        canonical_gate_count=canonical_gate_count,
        lockfile_synced=lockfile_synced,
        npm_zero_dep_verified=npm_zero_dep_verified,
        findings=tuple(findings),
    )

def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Enterprise AI Documentation & Artifact Linter")
    parser.add_argument("target", nargs="?", default=None, help="Path to repository root to lint")
    parser.add_argument("--repo", default=None, help="Path to repository root to lint")
    args = parser.parse_args()

    from tools.core.gates.base import resolve_target_repo
    try:
        repo_root = resolve_target_repo(args.target, args.repo)
    except FileNotFoundError as exc:
        parser.exit(1, f"{exc}\n")

    print(f"[AI-DOCS-LINT] Running Documentation & Artifact Linter on: {repo_root}")
    errors, warnings = lint_docs(repo_root)

    if warnings:
        print(f"\n[WARN] {len(warnings)} Warnings:")
        for w in warnings:
            print(f"   - {w}")

    if errors:
        print(f"\n[FAIL] {len(errors)} Lint Errors Found (Documentation Drift / Hallucination):")
        for e in errors:
            print(f"   - {e}")
        print("\n[BLOCKED] Verification failed: Please align documentation with real disk entities.")
        return 1
    else:
        print("[PASS] All documented tools, PageClasses, Suites, and Method calls verified on disk.")
        return 0

if __name__ == "__main__":
    sys.exit(main())
