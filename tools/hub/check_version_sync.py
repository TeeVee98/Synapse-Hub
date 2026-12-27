#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

# -*- coding: utf-8 -*-
"""
tools/check_version_sync.py — Version Synchronization Sentinel for Synapse Hub

Verifies that the release version is strictly consistent across all manifest,
package, protocol, and CLI definitions in the repository:
  1. package.json (NPM manifest)
  2. pyproject.toml (PEP 621 Python package metadata)
  3. plugin.json (Antigravity plugin manifest)
  4. skills_manifest.json (Skill Catalog index)
  5. synapse.config.json (Hub runtime configuration)
  6. agentskills.json (Agent Skills specification)
  7. tools/mcp_server.py (MCP server protocol version)
  8. tools/cli.py (Agent-QA CLI hub version)
  9. tools/__init__.py (Python package version)
  10. tools/ui_server.py (Web UI dashboard version)

Usage:
  python3 tools/check_version_sync.py
  python3 tools/check_version_sync.py --expected-version 2.3.0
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
except ImportError:
    pass


import os
import sys
import re
import json
import argparse
import ast
from pathlib import Path
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class ReleaseAcceptanceReadinessDTO:
    version: str
    verified_cli_rows_synced: bool
    adr_path: str


@dataclass(frozen=True)
class PluginManifestSyncResultDTO:
    expected_version: str
    manifest_versions: Dict[str, str]
    in_sync: bool
    mismatched_files: Tuple[str, ...] = ()


MULTI_IDE_MANIFEST_TARGETS: Tuple[str, ...] = (
    ".agents/plugins/marketplace.json",
    ".codex-plugin/plugin.json",
    ".cursor-plugin/plugin.json",
)


def _extract_marketplace_version(manifest_path: str) -> str:
    with open(manifest_path, "r", encoding="utf-8") as f:
        mkt_data = json.load(f)
    for plugin in mkt_data.get("plugins", []):
        if plugin.get("name") == "synapse-hub":
            return str(plugin.get("version", ""))
    return ""


def check_multi_ide_plugin_manifests(repo_root: str, expected_version: str) -> PluginManifestSyncResultDTO:
    """Checks version synchronization across Antigravity, Codex, and Cursor plugin manifests."""
    extracted = extract_versions(repo_root)
    manifest_versions: Dict[str, str] = {}
    mismatched: List[str] = []
    for rel_path in MULTI_IDE_MANIFEST_TARGETS:
        found_ver = extracted.get(rel_path, "")
        manifest_versions[rel_path] = found_ver
        if found_ver != expected_version:
            mismatched.append(rel_path)
    return PluginManifestSyncResultDTO(
        expected_version=expected_version,
        manifest_versions=manifest_versions,
        in_sync=len(mismatched) == 0,
        mismatched_files=tuple(mismatched),
    )

def _find_repo_root() -> str:
    curr = os.path.dirname(os.path.abspath(__file__))
    while curr and curr != os.path.dirname(curr):
        if os.path.isfile(os.path.join(curr, "package.json")) or os.path.isfile(os.path.join(curr, "pyproject.toml")):
            return curr
        curr = os.path.dirname(curr)
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


REPO_ROOT = _find_repo_root()


def _collect_json_root_versions(repo_root: str, rel_paths: Tuple[str, ...]) -> Dict[str, str]:
    """Reads top-level 'version' strings from existing JSON manifests."""
    found: Dict[str, str] = {}
    for rel_path in rel_paths:
        abs_path = os.path.join(repo_root, *rel_path.split("/"))
        if os.path.exists(abs_path):
            with open(abs_path, "r", encoding="utf-8") as f:
                found[rel_path] = json.load(f).get("version", "")
    return found


def _ui_version(source: str, package_version: Optional[str]) -> Optional[str]:
    """Resolve literal or package-bound JSON version fields without importing the server."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    dynamic = None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values):
            if not isinstance(key, ast.Constant) or key.value != "version":
                continue
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                return value.value
            if isinstance(value, ast.Attribute) and ast.unparse(value) == "tools.__version__":
                dynamic = package_version
    return dynamic


def extract_versions(repo_root: str) -> Dict[str, str]:
    """Extracts declared versions across all source and manifest targets."""
    versions: Dict[str, str] = {}

    # 1. package.json
    pkg_path = os.path.join(repo_root, "package.json")
    if os.path.exists(pkg_path):
        with open(pkg_path, "r", encoding="utf-8") as f:
            versions["package.json"] = json.load(f).get("version", "")

    # 1b. editors/vscode/package.json
    for candidate in (
        os.path.join(repo_root, "integrations", "editors", "editors", "vscode", "package.json"),
        os.path.join(repo_root, "integrations", "editors", "package.json"),
        os.path.join(repo_root, "editors", "vscode", "package.json"),
    ):
        if os.path.exists(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                versions["editors/vscode/package.json"] = json.load(f).get("version", "")
            break

    # 2. pyproject.toml
    pyproject_path = os.path.join(repo_root, "pyproject.toml")
    if os.path.exists(pyproject_path):
        with open(pyproject_path, "r", encoding="utf-8") as f:
            content = f.read()
            m = re.search(r'(?m)^version\s*=\s*["\']([^"\']+)["\']', content)
            if m:
                versions["pyproject.toml"] = m.group(1)

    # 3. plugin.json
    for candidate in (
        os.path.join(repo_root, "tools", "schemas", "plugin.json"),
        os.path.join(repo_root, "plugin.json"),
    ):
        if os.path.exists(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                versions["plugin.json"] = json.load(f).get("version", "")
            break

    # 3b. .claude-plugin/plugin.json
    cp_plugin = os.path.join(repo_root, ".claude-plugin", "plugin.json")
    if os.path.exists(cp_plugin):
        with open(cp_plugin, "r", encoding="utf-8") as f:
            versions[".claude-plugin/plugin.json"] = json.load(f).get("version", "")

    # 3c. .claude-plugin/marketplace.json
    cp_mkt = os.path.join(repo_root, ".claude-plugin", "marketplace.json")
    if os.path.exists(cp_mkt):
        mkt_ver = _extract_marketplace_version(cp_mkt)
        if mkt_ver:
            versions[".claude-plugin/marketplace.json"] = mkt_ver

    # 3d. .agents/plugins/marketplace.json (Antigravity / Agent Marketplace)
    ag_mkt = os.path.join(repo_root, ".agents", "plugins", "marketplace.json")
    if os.path.exists(ag_mkt):
        ag_ver = _extract_marketplace_version(ag_mkt)
        if ag_ver:
            versions[".agents/plugins/marketplace.json"] = ag_ver

    # 3e, 4, 5, 5c, 5d. JSON manifests declaring root "version"
    versions.update(
        _collect_json_root_versions(
            repo_root,
            (
                ".codex-plugin/plugin.json",
                ".cursor-plugin/plugin.json",
                "skills_manifest.json",
                "synapse.config.json",
                "agents_manifest.json",
                "tools/TOOL_CORE_PROFILE.json",
            ),
        )
    )

    # 5b. agentskills.json
    for candidate in (
        os.path.join(repo_root, "tools", "schemas", "agentskills.json"),
        os.path.join(repo_root, "agentskills.json"),
    ):
        if os.path.exists(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                versions["agentskills.json"] = json.load(f).get("version", "")
            break

    # 6. tools/mcp/mcp_server.py
    for candidate in (
        os.path.join(repo_root, "tools", "mcp", "mcp_server.py"),
        os.path.join(repo_root, "tools", "cli", "tools", "mcp_server.py"),
        os.path.join(repo_root, "tools", "mcp_server.py"),
    ):
        if os.path.exists(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                content = f.read()
                m = re.search(r'SERVER_VERSION\s*=\s*["\']([^"\']+)["\']', content)
                if m:
                    versions["tools/mcp/mcp_server.py"] = m.group(1)
            break

    # 7. tools/core/cli.py
    for candidate in (
        os.path.join(repo_root, "tools", "core", "cli.py"),
        os.path.join(repo_root, "tools", "cli", "tools", "cli.py"),
        os.path.join(repo_root, "tools", "cli.py"),
    ):
        if os.path.exists(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                content = f.read()
                m = re.search(r'version\s*=\s*["\']([^"\']+)["\']', content)
                if m:
                    versions["tools/core/cli.py"] = m.group(1)
            break

    # 8. tools/__init__.py
    for candidate in (
        os.path.join(repo_root, "tools", "cli", "tools", "__init__.py"),
        os.path.join(repo_root, "tools", "__init__.py"),
    ):
        if os.path.exists(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                content = f.read()
                m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', content)
                if m:
                    versions["tools/__init__.py"] = m.group(1)
            break

    # 8b. synapse/__init__.py
    synapse_init = os.path.join(repo_root, "synapse", "__init__.py")
    if os.path.exists(synapse_init):
        with open(synapse_init, "r", encoding="utf-8") as f:
            content = f.read()
            m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', content)
            if m:
                versions["synapse/__init__.py"] = m.group(1)

    # 9. tools/mcp/mcp_excel_server.py & tools/mcp/mcp_docx_server.py
    for candidate in (
        os.path.join(repo_root, "tools", "mcp", "mcp_excel_server.py"),
        os.path.join(repo_root, "tools", "cli", "tools", "mcp_excel_server.py"),
        os.path.join(repo_root, "tools", "mcp_excel_server.py"),
    ):
        if os.path.exists(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                content = f.read()
                m = re.search(r'SERVER_VERSION\s*=\s*["\']([^"\']+)["\']', content)
                if m:
                    versions["tools/mcp/mcp_excel_server.py"] = m.group(1)
            break

    for candidate in (
        os.path.join(repo_root, "tools", "mcp", "mcp_docx_server.py"),
        os.path.join(repo_root, "tools", "cli", "tools", "mcp_docx_server.py"),
        os.path.join(repo_root, "tools", "mcp_docx_server.py"),
    ):
        if os.path.exists(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                content = f.read()
                m = re.search(r'SERVER_VERSION\s*=\s*["\']([^"\']+)["\']', content)
                if m:
                    versions["tools/mcp/mcp_docx_server.py"] = m.group(1)
            break

    # 9c. tools/report/sarif_exporter.py
    for candidate in (
        os.path.join(repo_root, "tools", "report", "sarif_exporter.py"),
        os.path.join(repo_root, "tools", "sarif_exporter.py"),
    ):
        if os.path.exists(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                content = f.read()
                m = re.search(r'TOOL_VERSION\s*=\s*["\']([^"\']+)["\']', content)
                if m:
                    versions["tools/report/sarif_exporter.py"] = m.group(1)
            break

    # 9d. tools/dashboard/serve_dashboard.py (forbid hardcoded stale version; confirm dynamic manifest parity)
    dash_path = os.path.join(repo_root, "tools", "dashboard", "serve_dashboard.py")
    if os.path.exists(dash_path):
        with open(dash_path, "r", encoding="utf-8") as f:
            dash_content = f.read()
        hardcoded = re.search(r'"version"\s*:\s*"(\d+\.\d+\.\d+[^"]*)"', dash_content)
        if hardcoded:
            versions["tools/dashboard/serve_dashboard.py"] = hardcoded.group(1)
        elif "def resolve_hub_version" in dash_content and "package.json" in dash_content:
            versions["tools/dashboard/serve_dashboard.py"] = versions.get("package.json", "")

    # 10. docs/ARCHITECTURE.md & docs/ARCHITECTURE.en.md
    for candidate in (
        os.path.join(repo_root, "docs", "guides", "ARCHITECTURE.md"),
        os.path.join(repo_root, "docs", "ARCHITECTURE.md"),
    ):
        if os.path.exists(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                content = f.read()
                m = re.search(r'>\s*\*\*Version:\*\*\s*`([^`]+)`', content)
                if m:
                    versions["docs/ARCHITECTURE.md"] = m.group(1)
            break

    for candidate in (
        os.path.join(repo_root, "docs", "guides", "ARCHITECTURE.en.md"),
        os.path.join(repo_root, "docs", "ARCHITECTURE.en.md"),
    ):
        if os.path.exists(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                content = f.read()
                m = re.search(r'>\s*\*\*Version:\*\*\s*`([^`]+)`', content)
                if m:
                    versions["docs/ARCHITECTURE.en.md"] = m.group(1)
            break

    # 11-12. README version headings, pre-commit revisions and GitHub Action pins
    headings = {
        "README.md": r"Phiên bản(?: Hub)?",
        "README.en.md": r"(?:Hub )?Version",
    }
    for name, heading in headings.items():
        path = Path(repo_root) / name
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        badge = re.search(rf"{heading}:\*\*\s*`v([0-9]+\.[0-9]+\.[0-9]+)", content)
        hook = re.search(r"rev:\s*v([0-9]+\.[0-9]+\.[0-9]+)", content)
        action = re.search(r"uses:\s*TeeVee98/Synapse-Hub@v([0-9]+\.[0-9]+\.[0-9]+)\b", content)
        matched_ver = badge or hook
        if matched_ver:
            versions[name] = matched_ver[1]
        if badge and hook:
            versions[f"{name} (rev)"] = hook[1]
        if action:
            versions[f"{name} (GitHub Action pin)"] = action[1]

    # 13. SECURITY.md
    sec_path = os.path.join(repo_root, "SECURITY.md")
    if os.path.exists(sec_path):
        with open(sec_path, "r", encoding="utf-8") as f:
            content = f.read()
            m = re.search(r'\|\s*`([0-9]+\.[0-9]+\.x)`\s*\|\s*✅', content)
            if m:
                versions["SECURITY.md"] = m.group(1)

    # 14. tools/contrib/ui_server.py
    for candidate in (
        os.path.join(repo_root, "tools", "contrib", "ui_server.py"),
        os.path.join(repo_root, "tools", "ui_server.py"),
    ):
        if os.path.exists(candidate):
            with open(candidate, "r", encoding="utf-8") as f:
                resolved = _ui_version(f.read(), versions.get("tools/__init__.py"))
                if resolved:
                    versions["tools/contrib/ui_server.py"] = resolved
            break

    # 15. docs/CLIENT_SUPPORT_MATRIX.md (Verified CLI package rows)
    matrix_path = os.path.join(repo_root, "docs", "CLIENT_SUPPORT_MATRIX.md")
    if os.path.exists(matrix_path):
        with open(matrix_path, "r", encoding="utf-8") as f:
            for line in f:
                m = re.match(
                    r"^\|\s*\*\*([^*]+)\*\*\s*\|\s*\*\*Verified\*\*\s*\|\s*`([0-9]+\.[0-9]+\.[0-9]+)`",
                    line.strip(),
                )
                if m:
                    versions[f"docs/CLIENT_SUPPORT_MATRIX.md ({m.group(1).strip()})"] = m.group(2)

    return versions


from tools.hub.skill_canonical_digest import (
    TOTAL_REGISTERED_SKILLS,
    validate_lockfile_integrity,
    update_skills_lockfile,
)


def check_docs_as_code(repo_root: str) -> Tuple[bool, List[str]]:
    """Compare published inventory and example syntax against the shipped registries."""
    root = Path(repo_root)
    hub = Path(REPO_ROOT)
    violations = []

    def read_inventory(name: Any, *fields: Any) -> Any:
        path = root / name
        if not path.exists():
            path = hub / name
        try:
            inventory = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(inventory, dict):
                raise ValueError("expected a JSON object")
            for field in fields:
                if not isinstance(inventory.get(field), list):
                    raise ValueError(f"{field} must be an array")
            return inventory
        except (OSError, ValueError) as exc:
            violations.append(f"Error reading {name}: {exc}")
            return {}

    skill_counts = {}
    for name in ("skills_manifest.json", "skills_index.json"):
        inventory = read_inventory(name, "skills")
        count = len(inventory.get("skills", []))
        skill_counts[name] = count
        if inventory and count != TOTAL_REGISTERED_SKILLS:
            violations.append(f"{name} declared {count} skills (expected {TOTAL_REGISTERED_SKILLS})")

    catalog = read_inventory("tools/TOOL_CATALOG.json", "tools")
    tools = len(catalog.get("tools", []))
    if catalog and catalog.get("total_tools") != tools:
        violations.append(f"Tool catalog declares {catalog.get('total_tools')} tools but contains {tools}")
    roles = read_inventory("agents_manifest.json", "personas", "specialists")
    personas = len(roles.get("personas", []))
    specialists = len(roles.get("specialists", []))
    workflows = root / ".agent/skills"
    if not workflows.is_dir():
        workflows = hub / ".agent/skills"
    workflow_count = len(list(workflows.glob("*/SKILL.md")))

    cli = read_inventory("tools/core/cli_specs.json", "commands")
    commands = cli.get("commands", [])
    cli_count = len(commands)
    cli_names = {name for command in commands for name in [command["name"], *command.get("aliases", [])]}
    aliases_count = len(cli_names)
    allowlist = root / "bin/agent-qa.js"
    if allowlist.is_file():
        launcher = allowlist.read_text(encoding="utf-8")
        entries = re.search(r"ALLOWLIST_SUBCOMMANDS\s*=\s*new Set\(\[(.*?)\]\);", launcher, re.S)
        if entries:
            node_cmds = set(re.findall(r"'([^']+)'", entries[1]))
        elif "cli_specs.json" in launcher and "loadAllowlistSubcommands" in launcher:
            node_cmds = set(cli.get("allowed_subcommands", []))
        else:
            node_cmds = set()
        if node_cmds != cli_names:
            violations.append("Node command allowlist differs from the CLI parser")

    readme_claims = {
        r"Standardized QA Skills|Kỹ năng QA": skill_counts["skills_index.json"],
        r"AI Agent Roles|Vai trò AI Agent": personas + specialists,
        r"Personas": personas,
        r"Specialists": specialists,
        r"CLI Commands|Lệnh CLI": cli_count,
        r"names including aliases|tên gồm bí danh": aliases_count,
        r"Catalog Tools|Công cụ trong danh mục": tools,
        r"Agent Workflows|Quy trình agent": workflow_count,
    }
    reference_claims = {
        r"Canonical Commands|Lệnh Chính|Lệnh Chuẩn": cli_count,
        r"Names Including Aliases|Tên Tính Cả Bí Danh|Tên Khả Dụng": aliases_count,
    }
    for name in ("README.md", "README.en.md", "docs/CLI_REFERENCE.md", "docs/CLI_REFERENCE.en.md"):
        path = root / name
        if not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, ValueError) as exc:
            violations.append(f"Error reading {name}: {exc}")
            continue
        is_readme = name.startswith("README")
        claims = readme_claims if is_readme else reference_claims
        anchor = r"^> .*?\*\*(?:Scale|Quy mô):\*\* (.*)$" if is_readme else r"^### .*?\((.*synapse-hub --help --all.*)\)"
        line = re.search(anchor, content, re.M)
        for label, value in claims.items():
            pattern = rf"\b{value}\s+(?:{label})\b"
            if not line or not re.search(pattern, line[1], re.I):
                violations.append(f"{name} expected {value} ({label}) in its inventory declaration")
        examples = re.findall(r"synapse-hub distill(?![\w-])([^`\n]*)", content)
        if not examples or any(not re.match(r"\s+--file(?:\s+|=)\S", example) for example in examples):
            violations.append(f"{name} must use distill --file <path> in its CLI example")
    return not violations, violations


def check_sync(repo_root: str, expected_version: Optional[str] = None) -> Tuple[bool, Dict[str, str], str]:
    """
    Checks if all version definitions match across manifests and verifies canonical skill lockfile integrity.
    Returns (is_synced, versions_dict, canonical_version_or_error_msg).
    """
    versions = extract_versions(repo_root)
    if not versions:
        return False, {}, "No version files found in repository."

    target_ver = expected_version or versions.get("package.json")
    if not target_ver:
        target_ver = next(iter(versions.values()))

    target_prefix = ".".join(target_ver.split(".")[:2]) + ".x"
    mismatches = {}
    for path, ver in versions.items():
        if path == "SECURITY.md":
            if ver != target_prefix:
                mismatches[path] = ver
        elif ver != target_ver:
            mismatches[path] = ver

    if mismatches:
        return False, versions, target_ver

    # Enforce canonical skills lockfile integrity (live content hash validation)
    lock_ok, lock_msg = validate_lockfile_integrity(repo_root, enforce_content_hash=True)
    if not lock_ok:
        return False, versions, f"Lockfile integrity verification failed: {lock_msg}"

    # Enforce Docs-as-Code inventory parity for skills and tools
    docs_ok, docs_viols = check_docs_as_code(repo_root)
    if not docs_ok:
        return False, versions, f"Docs-as-code parity failed: {'; '.join(docs_viols)}"

    return True, versions, target_ver


def build_readiness_receipt(repo_root: str) -> ReleaseAcceptanceReadinessDTO:
    """Returns a typed readiness snapshot verifying CLI rows and ADR-0032 presence."""
    versions = extract_versions(repo_root)
    canonical = versions.get("package.json", "")
    matrix_rows = [v for k, v in versions.items() if k.startswith("docs/CLIENT_SUPPORT_MATRIX.md")]
    adr_rel = "docs/adr/ADR-0032-v411-release-acceptance-hardening.md"
    return ReleaseAcceptanceReadinessDTO(
        version=canonical,
        verified_cli_rows_synced=bool(matrix_rows) and all(v == canonical for v in matrix_rows),
        adr_path=adr_rel if os.path.isfile(os.path.join(repo_root, adr_rel)) else "",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify universal version sync across Synapse Hub files")
    parser.add_argument("--expected-version", "-e", help="Expected version string (e.g. from git tag)", default=None)
    parser.add_argument("--repo-root", default=REPO_ROOT, help="Root directory of the repository")
    parser.add_argument("--update-hashes", action="store_true", help="Recalculate and update canonical skill folder hashes in lockfiles")
    args = parser.parse_args()

    if args.update_hashes:
        ok, msg = update_skills_lockfile(args.repo_root)
        print(f"[{'SUCCESS' if ok else 'FAIL'}] {msg}")
        return 0 if ok else 1

    expected = args.expected_version
    if expected and expected.startswith("v"):
        expected = expected[1:]

    is_synced, versions, canonical = check_sync(args.repo_root, expected)

    print("======================================================================")
    print("      SYNAPSE HUB - UNIVERSAL VERSION SYNCHRONIZATION AUDIT          ")
    print("======================================================================")
    print(f"Target Version: v{canonical}")
    print("----------------------------------------------------------------------")

    target_prefix = ".".join(canonical.split(".")[:2]) + ".x"
    all_matched = True
    for file_path, ver in sorted(versions.items()):
        is_match = (ver == target_prefix) if file_path == "SECURITY.md" else (ver == canonical)
        status = "[MATCH]" if is_match else "[MISMATCH]"
        if not is_match:
            all_matched = False
        print(f"  {status:<11} {file_path:<26} -> {ver}")

    lock_ok, lock_msg = validate_lockfile_integrity(args.repo_root)
    lock_status = "[MATCH]" if lock_ok else "[MISMATCH]"
    print(f"  {lock_status:<11} {'skills-lock.json (SHA-256)':<26} -> {lock_msg}")
    if not lock_ok:
        all_matched = False

    docs_ok, docs_viols = check_docs_as_code(args.repo_root)
    docs_status = "[MATCH]" if docs_ok else "[MISMATCH]"
    docs_msg = "Release inventory and CLI examples agree with their registries" if docs_ok else "; ".join(docs_viols)
    print(f"  {docs_status:<11} {'Docs-as-Code Parity':<26} -> {docs_msg}")
    if not docs_ok:
        all_matched = False

    print("======================================================================")
    if is_synced and all_matched:
        print(f"[PASS] 100% Version synchronization verified across all {len(versions)} targets.")
        return 0
    else:
        print(f"[FAIL] Version mismatch detected! All components must match v{canonical}.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
