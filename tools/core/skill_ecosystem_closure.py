#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Verify the catalog contracts of the skill ecosystem remediation."""
import ast
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Tuple

from tools.core.skill_canonical_digest import validate_lockfile_integrity
from tools.core.skillspector import scan_skills_catalog
from tools.lint.validate_skills_schema import _validate_domain_skill_links, _validate_workflow_links


@dataclass(frozen=True)
class SkillRemediationSyncDTO:
    indexed_skill_count: int
    registered_route_count: int
    deleted_skill_ids: Tuple[str, ...]
    created_skill_ids: Tuple[str, ...]
    lockfile_verified: bool
    broken_links_count: int
    sk_risk_score: int
    catalog_deltas: Dict[str, str]


_RETIRED = {"surgical-coding-principles", "antigravity-test-sentinel", "lean-impact-scoreboard"}
_ADDED = {"observability-and-chaos-qa", "ai-rag-and-llm-eval", "graphql-and-grpc-testing", "localization-and-i18n-qa"}


def _catalog_paths(rows: list) -> dict:
    paths = {row["id"]: row["path"] for row in rows}
    if len(paths) != len(rows):
        raise ValueError("Duplicate skill ID")
    return paths


def _registered_routes(root: Path) -> list:
    source = (root / "tools/core/skill_utterances_registry.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    return [
        ast.literal_eval(keyword.value)
        for call in ast.walk(tree)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "SkillRouteSpec"
        for keyword in call.keywords if keyword.arg == "skill_id"
    ]


def verify_skill_ecosystem_closure(repo_root: str, expected_domains: Tuple[str, ...]) -> SkillRemediationSyncDTO:
    """Read catalog, routing, content hash, link and scanner evidence from one checkout."""
    root = Path(repo_root).resolve()
    index = root / "skills_index.json"
    if not index.is_file():
        raise ValueError("Missing skills_index.json")
    rows = json.loads(index.read_text(encoding="utf-8"))["skills"]
    manifest = json.loads((root / "skills_manifest.json").read_text(encoding="utf-8"))
    domains = {row["domain"] for row in rows}
    if domains != set(expected_domains) or domains != set(manifest["domains"]):
        raise ValueError("Catalog domain mismatch")

    paths = _catalog_paths(rows)
    skills = sorted((root / "skills").glob("*/*/SKILL.md"))
    on_disk = {p.parent.name: p.relative_to(root).as_posix() for p in skills}
    if paths != on_disk or paths != _catalog_paths(manifest["skills"]) or len(skills) != manifest["totalSkills"]:
        raise ValueError("Index, manifest and skill packages disagree")
    workflows = sorted((root / ".agent/skills").glob("*/SKILL.md"))
    routes = _registered_routes(root)
    if set(routes) != set(paths).union(p.parent.name for p in workflows) or len(routes) != len(set(routes)):
        raise ValueError("Registered routes disagree with installed skills and workflows")

    errors = sum(len(_validate_domain_skill_links(p.parent, root, p.read_text(encoding="utf-8"))) for p in skills)
    errors += sum(len(_validate_workflow_links(p, p.parent, root, p.read_text(encoding="utf-8"))) for p in workflows)
    locked, _ = validate_lockfile_integrity(str(root), enforce_content_hash=True)
    removed = tuple(sorted(_RETIRED.difference(paths)))
    added = tuple(sorted(_ADDED.intersection(paths)))
    deltas = dict.fromkeys(removed, "deleted")
    deltas.update(dict.fromkeys(added, "created"))
    return SkillRemediationSyncDTO(
        indexed_skill_count=len(paths), registered_route_count=len(routes),
        deleted_skill_ids=removed, created_skill_ids=added, lockfile_verified=locked,
        broken_links_count=errors, sk_risk_score=scan_skills_catalog(root).risk_score,
        catalog_deltas=deltas,
    )
