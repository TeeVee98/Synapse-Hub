#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/runtime/test_tool_catalog.py — Unit Tests for Enterprise Tooling Catalog Integrity
"""

import os
import sys
import json
from pathlib import Path
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")
sys.path.insert(0, TOOLS_DIR)

import generate_tool_catalog


class TestToolCatalog(unittest.TestCase):
    """Verifies that all tools are cataloged with owner, status, risk, and input/output contracts."""

    def test_priority_workflows_match_live_cli_and_integrations(self):
        root = Path(TOOLS_DIR)
        profile = json.loads((root / "TOOL_CORE_PROFILE.json").read_text(encoding="utf-8"))
        specs = json.loads((root / "core/cli_specs.json").read_text(encoding="utf-8"))
        commands = {c["name"]: c["handler"] for c in specs["commands"]}
        expected = {
            "python " + specs["registry"][commands[name]][0].replace(".", "/") + ".py"
            for name in ("lint", "verify", "distill", "init", "export-excel", "solo")
        }
        self.assertEqual(set(profile["categories"]["cli"]), expected)
        self.assertEqual(set(profile["categories"]["integrations"]), {"VS Code Extension", "GitHub Action SARIF"})
        self.assertEqual(profile["total_core_tools"], 8)
        catalog = generate_tool_catalog.build_catalog()
        index = generate_tool_catalog.generate_tool_index(catalog)
        self.assertEqual(index["core-profile"]["count"], 8)
        self.assertEqual(index, json.loads((root / "TOOL_INDEX.json").read_text(encoding="utf-8")))
        # /solo is an orchestration workflow outside the script inventory.
        primary = {t["command"] for t in catalog["tools"] if t["surface_tier"] == "core_front_door"}
        self.assertEqual(primary, expected - {"python tools/orchestration/solo_runner.py"})
        self.assertNotIn("python tools/contrib/md_to_xlsx.py", index["orchestrator"])

    def test_consolidated_helpers_are_not_standalone_scripts(self):
        files = {entry["file"] for entry in generate_tool_catalog.build_catalog()["tools"]}
        for name in ("codemod_tool_imports", "synapse_doctor", "output_formatter"):
            self.assertEqual(list(Path(TOOLS_DIR).rglob(name + ".py")), [])
        for name in ("ci_summary_generator", "github_pr_annotator", "sarif_exporter"):
            self.assertIn(f"tools/report/{name}.py", files)

    def test_category_shards_cover_each_tool_once(self):
        root = Path(TOOLS_DIR)
        tools = json.loads((root / "TOOL_CATALOG.json").read_text(encoding="utf-8"))["tools"]
        entries = []
        for path in (root / "catalogs").glob("*.json"):
            shard = json.loads(path.read_text(encoding="utf-8"))
            if "tools" in shard:
                self.assertEqual(shard["total_tools"], len(shard["tools"]))
                entries.extend(shard["tools"])
        self.assertEqual(len({tool["command"] for tool in tools}), len(tools))
        self.assertEqual(sorted(entries, key=lambda entry: (entry["file"], entry["command"])),
                         sorted(tools, key=lambda entry: (entry["file"], entry["command"])))

    def test_catalog_builds_and_all_files_exist(self):
        catalog = generate_tool_catalog.build_catalog()
        self.assertGreaterEqual(catalog["total_tools"], 50)
        self.assertGreaterEqual(catalog["stable_count"], 15)

        for tool in catalog["tools"]:
            self.assertIn("file", tool)
            self.assertIn("command", tool)
            self.assertIn("category", tool)
            self.assertIn("owner_role", tool)
            self.assertIn("status", tool)
            self.assertIn("risk_level", tool)
            self.assertIn(tool["status"], ["stable", "experimental"])
            self.assertIn(tool["risk_level"], ["read_only", "modifying", "network", "destructive"])

            # Verify file exists on disk
            full_path = os.path.join(REPO_ROOT, tool["file"])
            self.assertTrue(os.path.isfile(full_path), f"Cataloged tool file not found: {tool['file']}")

    def test_tool_catalog_json_file_is_valid(self):
        json_path = os.path.join(TOOLS_DIR, "TOOL_CATALOG.json")
        self.assertTrue(os.path.isfile(json_path), "TOOL_CATALOG.json must exist")
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn("tools", data)
        self.assertGreaterEqual(len(data["tools"]), 50)

    def test_tool_catalog_md_file_is_valid(self):
        md_path = os.path.join(REPO_ROOT, "docs", "TOOL_CATALOG.md")
        self.assertTrue(os.path.isfile(md_path), "TOOL_CATALOG.md must exist")
        with open(md_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("# Synapse Hub — Tooling Ecosystem Catalog & Runbook", content)
        self.assertIn("verify_all.py", content)
        self.assertIn("fsm_enforcer.py", content)

    def test_tiered_tool_and_skills_index_contracts(self):
        """Verifies Tier-1 indexes: TOOL_INDEX.json (< 12 KB) and skills_index.json (< 20 KB combined)."""
        tool_idx_path = os.path.join(TOOLS_DIR, "TOOL_INDEX.json")
        self.assertTrue(os.path.isfile(tool_idx_path), "TOOL_INDEX.json must exist")
        tool_sz = os.path.getsize(tool_idx_path)
        self.assertLess(tool_sz, 12 * 1024, f"TOOL_INDEX.json must be < 12 KB, got {tool_sz} bytes")

        with open(tool_idx_path, "r", encoding="utf-8") as f:
            tool_idx = json.load(f)
        self.assertIn("orchestrator", tool_idx)
        self.assertIn("quality-gatekeeper", tool_idx)

        # Check sharded catalogs
        catalogs_dir = os.path.join(TOOLS_DIR, "catalogs")
        self.assertTrue(os.path.isdir(catalogs_dir), "tools/catalogs must exist")
        cat_files = [f for f in os.listdir(catalogs_dir) if f.endswith(".json")]
        self.assertGreaterEqual(len(cat_files), 10, "Expected at least 10 category shards")

        # Check skills_index.json
        skills_idx_path = os.path.join(REPO_ROOT, "skills_index.json")
        self.assertTrue(os.path.isfile(skills_idx_path), "skills_index.json must exist")
        skills_sz = os.path.getsize(skills_idx_path)

        with open(skills_idx_path, "r", encoding="utf-8") as f:
            skills_idx = json.load(f)
        skills_list = skills_idx.get("skills", [])
        repo = Path(REPO_ROOT)
        skill_paths = [path.relative_to(repo).as_posix() for path in (repo / "skills").glob("*/*/SKILL.md")]
        self.assertTrue(skill_paths)
        self.assertCountEqual([skill["path"] for skill in skills_list], skill_paths)

        combined_sz = tool_sz + skills_sz
        # skills_index.json now embeds direct physical path + 100-char summaries to eliminate the 58.6 KB skills_manifest.json hop
        self.assertLess(combined_sz, 32 * 1024, f"TOOL_INDEX + skills_index combined must be < 32 KB, got {combined_sz} bytes")

    def test_catalog_install_profiles_and_counts_match_adr_0070(self):
        """Verifies core/optional/experimental profile classification replaces the size heuristic."""
        catalog = generate_tool_catalog.build_catalog()
        counts = catalog.get("profile_counts")
        self.assertIsInstance(counts, dict)
        self.assertEqual(set(counts.keys()), {"core", "optional", "experimental"})
        self.assertEqual(sum(counts.values()), catalog["total_tools"])
        self.assertGreater(catalog["experimental_count"], 0)
        self.assertEqual(catalog["experimental_count"], counts["experimental"])

        by_file = {t["file"]: t for t in catalog["tools"]}
        for tool in catalog["tools"]:
            self.assertIn(tool.get("install_profile"), ("core", "optional", "experimental"))

        self.assertEqual(by_file["tools/core/verify_all.py"]["install_profile"], "core")
        self.assertEqual(by_file["tools/core/verify_all.py"]["status"], "stable")
        self.assertEqual(by_file["tools/orchestration/browsergym_eval.py"]["install_profile"], "experimental")
        self.assertEqual(by_file["tools/orchestration/browsergym_eval.py"]["status"], "experimental")
        self.assertEqual(by_file["tools/context/benchmark_swarm_context.py"]["install_profile"], "experimental")
        self.assertEqual(by_file["tools/context/benchmark_swarm_context.py"]["status"], "experimental")

        disk_catalog = json.loads((Path(TOOLS_DIR) / "TOOL_CATALOG.json").read_text(encoding="utf-8"))
        self.assertEqual(set(disk_catalog.get("profile_counts", {}).keys()), {"core", "optional", "experimental"})
        for tool in disk_catalog["tools"]:
            self.assertIn(tool.get("install_profile"), ("core", "optional", "experimental"))

        md_text = (Path(REPO_ROOT) / "docs" / "TOOL_CATALOG.md").read_text(encoding="utf-8")
        self.assertIn("Profiles:", md_text)
        self.assertIn("| Profile |", md_text)


if __name__ == "__main__":
    unittest.main()


def test_module_commands_keep_distinct_catalog_identities(tmp_path):
    from tools.runtime.meta_tool_engine import MetaToolEngine

    root = tmp_path / "tools"
    root.mkdir()
    catalog = generate_tool_catalog.build_catalog()
    (root / "TOOL_CATALOG.json").write_text(json.dumps(catalog), encoding="utf-8")
    engine = MetaToolEngine(str(tmp_path))
    for alias, host in (
        ("core.session_vault", "traffic_session_converter"),
        ("core.fsm_middleware", "fsm_enforcer"),
        ("design.auto_sanity_engine", "testcase_transpiler"),
    ):
        name = alias.rsplit(".", 1)[-1]
        entry = engine._tools_catalog[name]
        assert entry["command"] == "python -m tools." + alias
        assert entry["path"].endswith("/" + host + ".py")
        if host != "testcase_transpiler":
            assert engine._tools_catalog[host]["command"] == "python " + entry["path"]
