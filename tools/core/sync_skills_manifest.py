#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/sync_skills_manifest.py — Synchronize Skill Policies & Frontmatter into Manifest
Synchronizes SKILL.md frontmatter policies, category, version, and description
into skills_manifest.json to maintain absolute parity.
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


import sys
import json
import argparse
from pathlib import Path
from typing import Dict, Any, List, Tuple

from tools.core.frontmatter_parser import parse_yaml_frontmatter  # noqa: E402


def sync_manifest(skills_dir: Path, manifest_path: Path, write: bool = False) -> Tuple[bool, List[str]]:
    """
    Reads all SKILL.md files and compares/syncs them with manifest_path.
    Returns (in_sync: bool, diffs: List[str]).
    """
    if not manifest_path.exists():
        return False, [f"Manifest not found: {manifest_path}"]

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest_data = json.load(f)

    manifest_skills = manifest_data.get("skills", [])
    skill_map = {s["id"]: s for s in manifest_skills}

    diffs: List[str] = []
    skill_files = sorted(skills_dir.glob("*/*/SKILL.md"))
    if not skill_files:
        return False, [f"No SKILL.md files found under {skills_dir} (refusing vacuous sync)"]

    for sf in skill_files:
        skill_id = sf.parent.name
        content = sf.read_text(encoding="utf-8")
        fm, _, errs = parse_yaml_frontmatter(content)
        if not fm or errs:
            diffs.append(f"{skill_id}: frontmatter parse error: {errs}")
            continue

        if skill_id not in skill_map:
            diffs.append(f"{skill_id}: missing in manifest")
            continue

        entry = skill_map[skill_id]

        # Check / sync category
        fm_cat = fm.get("category")
        if fm_cat and entry.get("category") != fm_cat:
            diffs.append(f"{skill_id}: category '{entry.get('category')}' != frontmatter '{fm_cat}'")
            entry["category"] = fm_cat

        # Check / sync version
        fm_ver = fm.get("version")
        if fm_ver and entry.get("version") != fm_ver:
            diffs.append(f"{skill_id}: version '{entry.get('version')}' != frontmatter '{fm_ver}'")
            entry["version"] = fm_ver

        # Check / sync description
        fm_desc = fm.get("description")
        if fm_desc:
            norm_fm_desc = " ".join(fm_desc.strip("\"'").split())
            norm_entry_desc = " ".join(entry.get("description", "").strip("\"'").split())
            if norm_entry_desc != norm_fm_desc:
                diffs.append(f"{skill_id}: description updated in manifest")
                entry["description"] = norm_fm_desc

        # Check / sync policies
        fm_pol = fm.get("policies")
        if fm_pol:
            if entry.get("policies") != fm_pol:
                diffs.append(f"{skill_id}: policies mismatch or missing in manifest")
                entry["policies"] = fm_pol

    # Update totalSkills count
    if manifest_data.get("totalSkills") != len(manifest_skills):
        diffs.append(f"totalSkills {manifest_data.get('totalSkills')} != {len(manifest_skills)}")
        manifest_data["totalSkills"] = len(manifest_skills)

    if write:
        if diffs:
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest_data, f, indent=2, ensure_ascii=False)
                f.write("\n")
        generate_skills_index(manifest_data, manifest_path.parent / "skills_index.json")

    in_sync = len(diffs) == 0
    return in_sync, diffs


def generate_skills_index(manifest_data: Dict[str, Any], output_path: Path) -> None:
    """Generates Tier-1 lightweight skills index sorted by (domain, id) without '..' truncation."""
    existing_by_id: Dict[str, Dict[str, Any]] = {}
    if output_path.is_file():
        try:
            existing_data = json.loads(output_path.read_text(encoding="utf-8"))
            for item in existing_data.get("skills", []):
                if isinstance(item, dict) and item.get("id"):
                    existing_by_id[item["id"]] = item
        except (OSError, json.JSONDecodeError):
            existing_by_id = {}

    skill_list = []
    for s in manifest_data.get("skills", []):
        sid = s["id"]
        dom = s.get("domain", "")
        spath = s.get("path", f"skills/{dom}/{sid}/SKILL.md")
        prev = existing_by_id.get(sid, {})
        raw_sum = (prev.get("summary") or s.get("summary") or s.get("description") or "").strip().rstrip(".")
        sum_text = " ".join(raw_sum.split())
        if len(sum_text) > 130:
            sum_text = sum_text[:130].rsplit(" ", 1)[0].rstrip(",;:")

        if isinstance(prev.get("stack_triggers"), list) and prev["stack_triggers"]:
            triggers = list(prev["stack_triggers"])
        else:
            triggers = []
            searchable = f"{sid} {dom} {sum_text.lower()}"
            for kw in ["playwright", "typescript", "pytest", "python", "katalon", "groovy", "jmeter", "k6", "docker", "security", "wcag", "bdd", "mock", "pom", "ast", "flaky", "perf", "mobile", "api", "contract", "swarm"]:
                if kw in searchable:
                    triggers.append(kw)
            if dom == "09-ci-and-devops" and "ci" not in triggers:
                triggers.append("ci")
            if not triggers:
                triggers.append(dom.split("-")[-1] if "-" in dom else dom)

        skill_list.append({
            "id": sid,
            "domain": dom,
            "path": spath,
            "stack_triggers": triggers[:4],
            "summary": sum_text,
        })

    skill_list.sort(key=lambda item: (item["domain"], item["id"]))
    lines = ['{', '  "skills": [']
    for i, item in enumerate(skill_list):
        comma = ',' if i < len(skill_list) - 1 else ''
        lines.append('    ' + json.dumps(item, ensure_ascii=False) + comma)
    lines.extend(['  ]', '}'])
    output_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def sync_client_mode_portability(skills_dir: Path, write: bool = False) -> Tuple[int, List[str]]:
    """Appends tailored Client-Mode dual-CLI parity notes to skills referencing raw python tools/ without fallback."""
    import re

    raw_py_re = re.compile(r"\bpython3?\s+(tools/[a-zA-Z0-9_./-]+\.py)\b")
    client_re = re.compile(
        r"(?:client[- ]project\s+mode|client[- ]mode|SYNAPSE_MODE|npx\s+@teevee98|\bagent-qa\s+[a-z0-9-]+)",
        re.IGNORECASE,
    )
    remediated: List[str] = []
    for sf in sorted(skills_dir.glob("*/*/SKILL.md")):
        content = sf.read_text(encoding="utf-8", errors="ignore")
        raw_refs = sorted(set(raw_py_re.findall(content)))
        if not raw_refs or client_re.search(content):
            continue
        skill_id = sf.parent.name
        domain_name = sf.parent.parent.name
        sample_tool = raw_refs[0]
        block = (
            f"\n### Client-Mode Execution Parity (`{skill_id}`)\n"
            f"- **Client-Project Mode (`SYNAPSE_MODE=client`):** Target client repositories in `{domain_name}` do not bundle `./tools/`; "
            f"run native project test runners or `npx @teevee98/synapse-hub` / `agent-qa verify` instead of `{sample_tool}`.\n"
        )
        if write:
            marker = "## 4. Verification Points & DoD"
            if marker in content:
                updated = content.replace(marker, f"{block}\n{marker}", 1)
            else:
                updated = content.rstrip() + "\n" + block
            sf.write_text(updated, encoding="utf-8")
        remediated.append(skill_id)
    return len(remediated), remediated


def main() -> int:
    parser = argparse.ArgumentParser(description="Synchronize skills frontmatter policies into skills_manifest.json")
    parser.add_argument("--skills-dir", default="skills", help="Path to unified skills directory (default: skills)")
    parser.add_argument("--manifest", default="skills_manifest.json", help="Path to skills_manifest.json")
    parser.add_argument("--check", action="store_true", help="Dry-run check; exits 1 if out of sync")
    parser.add_argument("--write", action="store_true", default=True, help="Write updates to manifest (default)")
    parser.add_argument("--fix-client-mode", action="store_true", help="Inject tailored Client-Mode dual-CLI parity notes into Hub-only skills")

    args = parser.parse_args()
    skills_dir = Path(args.skills_dir).resolve()
    manifest_path = Path(args.manifest).resolve()

    if args.fix_client_mode:
        count, fixed_ids = sync_client_mode_portability(skills_dir, write=not args.check)
        print(f"Client-Mode portability sync: {count} skill(s) {'detected' if args.check else 'remediated'}: {fixed_ids}")
        if args.check and count > 0:
            return 1

    write_mode = not args.check and args.write
    in_sync, diffs = sync_manifest(skills_dir, manifest_path, write=write_mode)

    if in_sync:
        print("✅ skills_manifest.json is 100% in sync with SKILL.md frontmatters and policies.")
        return 0

    if args.check:
        print(f"❌ Drift detected ({len(diffs)} differences):")
        for d in diffs:
            print(f"  • {d}")
        return 1

    print(f"🔄 Synchronized {len(diffs)} items in {manifest_path}:")
    for d in diffs:
        print(f"  • {d}")
    print("✅ skills_manifest.json updated successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
