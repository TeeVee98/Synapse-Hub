#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Golden Unit Tests for tools/sync_agent_rules.py (AI Bridge Rule Synchronizer)
----------------------------------------------------------------------------
Validates:
  1. Bridge generators for Claude, Cursor, Windsurf, Copilot
  2. Mandatory Author Attribution & MIT License guard preservation
  3. Single source of truth invariants (Clean POM, Zero Hard Sleeps, Truth Anchor)
  4. Non-drift check mode (sync_all --check)
  5. Completeness of TARGET_GENERATORS registry (10 bridge paths)
  6. Template scope cleanliness: zero occurrences of tools/verify_all.py in templates/ai_bridges/*
  7. Conformance to 3-tier policy structure (ALWAYS, RECOMMENDED, SYNAPSE-HUB-ONLY)
"""

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.xdist_group("repo_root_verify")

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")
CORE_DIR = os.path.join(TOOLS_DIR, "core")
for p in (REPO_ROOT, TOOLS_DIR, CORE_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    import tools.core.sync_agent_rules as sar
except ImportError:
    import sync_agent_rules as sar

from tools.core.cache_prefix_enforcer import CachePrefixEnforcer
from tools.lint.lint_cache_prefix import run_prefix_lint


class TestSyncAgentRules(unittest.TestCase):

    def test_target_generators_registry(self):
        """Verifies TARGET_GENERATORS contains all 13 canonical bridge paths."""
        self.assertEqual(len(sar.TARGET_GENERATORS), 13)
        paths = [rel_path for rel_path, _ in sar.TARGET_GENERATORS]
        self.assertIn("CLAUDE.md", paths)
        self.assertIn(".cursorrules", paths)
        self.assertIn(".windsurfrules", paths)
        self.assertIn(".cursor/rules/synapse-qa.mdc", paths)
        self.assertIn(".github/copilot-instructions.md", paths)
        self.assertIn(".github/instructions/clean-pom.instructions.md", paths)
        self.assertIn(".codex/config.toml", paths)
        self.assertIn("templates/ai_bridges/CLAUDE.md", paths)
        self.assertIn("templates/ai_bridges/cursor_synapse_qa.mdc", paths)
        self.assertIn("templates/ai_bridges/windsurfrules", paths)
        self.assertIn("templates/ai_bridges/copilot-instructions.md", paths)
        self.assertIn("templates/ai_bridges/AGENTS.md", paths)
        self.assertIn("templates/ai_bridges/codex_config.toml", paths)

    def test_generate_claude_md(self):
        content = sar.generate_claude_md(is_template=False)
        self.assertIn("Thế Vị (@TeeVee98)", content)
        self.assertIn("MIT License", content)
        self.assertIn("Clean Page Object Model (POM)", content)
        self.assertIn("Truth Anchor", content)
        self.assertIn("Dynamic Smart Waits Only", content)
        self.assertIn("ALWAYS", content)
        self.assertIn("RECOMMENDED", content)
        self.assertIn("SYNAPSE-HUB-ONLY", content)

    def test_generate_cursorrules(self):
        content = sar.generate_cursorrules()
        self.assertIn("Thế Vị (@TeeVee98)", content)
        self.assertIn("Clean POM Flat Architecture", content)
        self.assertIn("ALWAYS", content)
        self.assertIn("RECOMMENDED", content)

    def test_generate_windsurfrules(self):
        content = sar.generate_windsurfrules(is_template=False)
        self.assertIn("Thế Vị (@TeeVee98)", content)
        self.assertIn("Clean Page Object Model (POM)", content)
        self.assertIn("ALWAYS", content)
        self.assertIn("RECOMMENDED", content)

    def test_generate_cursor_mdc(self):
        content = sar.generate_cursor_mdc(is_template=False)
        self.assertTrue(content.startswith("---"))
        self.assertIn("Thế Vị (@TeeVee98)", content)
        self.assertIn("description:", content)
        self.assertIn("ALWAYS", content)
        self.assertIn("RECOMMENDED", content)

    def test_generate_copilot_instructions(self):
        content = sar.generate_copilot_instructions(is_template=False)
        self.assertIn("Thế Vị (@TeeVee98)", content)
        self.assertIn("GitHub Copilot", content)
        self.assertIn("ALWAYS", content)
        self.assertIn("RECOMMENDED", content)

    def test_generate_clean_pom_instructions(self):
        content = sar.generate_clean_pom_instructions()
        self.assertTrue(content.startswith("---"))
        self.assertIn("Clean Page Object Model (POM)", content)
        self.assertIn("ALWAYS", content)
        self.assertIn("RECOMMENDED", content)

    def test_template_bridges_cleanliness_contract(self):
        """Contract: templates/ai_bridges/* must NEVER leak Hub tools/, skills_index.json, or Hub-only mandates."""
        template_paths = [
            os.path.join(REPO_ROOT, "templates", "ai_bridges", "CLAUDE.md"),
            os.path.join(REPO_ROOT, "templates", "ai_bridges", "cursor_synapse_qa.mdc"),
            os.path.join(REPO_ROOT, "templates", "ai_bridges", "windsurfrules"),
            os.path.join(REPO_ROOT, "templates", "ai_bridges", "copilot-instructions.md"),
            os.path.join(REPO_ROOT, "templates", "ai_bridges", "AGENTS.md"),
            os.path.join(REPO_ROOT, "templates", "ai_bridges", "codex_config.toml"),
        ]
        forbidden_hub_leaks = [
            "tools/core/",
            "tools/lint/",
            "tools/orchestration/",
            "tools/design/",
            "skills_index.json",
            "SYNAPSE-HUB-ONLY",
            "across all codebase files",
        ]
        for t_path in template_paths:
            self.assertTrue(os.path.isfile(t_path), f"Template bridge file missing: {t_path}")
            with open(t_path, "r", encoding="utf-8") as f:
                content = f.read()
            for leak in forbidden_hub_leaks:
                self.assertNotIn(
                    leak,
                    content,
                    f"Template {t_path} leaked Hub-only token '{leak}' into client project scope!",
                )
            self.assertIn("MIT License", content, f"Template {t_path} missing mandatory MIT license attribution")

    def test_client_bridge_bundle_dto(self):
        """Verifies client templates use CLIENT_INVARIANTS_MD with zero Hub path leaks."""
        bundle = sar.build_client_bridge_bundle(mode="client")
        self.assertEqual(bundle.mode, "client")
        self.assertEqual(bundle.hub_paths_leaked, 0)
        self.assertEqual(bundle.config_file, "synapse.config.json")
        self.assertNotIn("tools/", bundle.content)

    def test_sync_all_check_clean(self):
        exit_code = sar.sync_all(check_only=True)
        self.assertEqual(exit_code, 0)

    def test_stack_specific_rules_protected(self):
        """Verifies PROTECTED_STACK_RULES exist on disk and are strictly excluded from TARGET_GENERATORS."""
        self.assertTrue(hasattr(sar, "PROTECTED_STACK_RULES"), "sar missing PROTECTED_STACK_RULES constant")
        self.assertGreaterEqual(len(sar.PROTECTED_STACK_RULES), 5)
        for rule_path in sar.PROTECTED_STACK_RULES:
            full_path = os.path.join(REPO_ROOT, rule_path)
            self.assertTrue(os.path.isfile(full_path), f"Protected stack rule missing on disk: {rule_path}")

        target_paths = [rel_path for rel_path, _ in sar.TARGET_GENERATORS]
        for rule_path in sar.PROTECTED_STACK_RULES:
            self.assertNotIn(rule_path, target_paths, f"Protected rule {rule_path} found in TARGET_GENERATORS!")

    def test_sync_all_check_validates_agents_md_prefix_and_budget(self):
        """sync_all(check_only=True) must fail when AGENTS.md exceeds MAX_RULE_TOKENS or violates prefix lint."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            for rel_prot in sar.PROTECTED_STACK_RULES:
                prot_path = os.path.join(tmp_dir, rel_prot)
                os.makedirs(os.path.dirname(prot_path), exist_ok=True)
                with open(prot_path, "w", encoding="utf-8") as f:
                    f.write("# protected\n")

            for rel_path, gen_fn in sar.TARGET_GENERATORS:
                out_path = os.path.join(tmp_dir, rel_path)
                os.makedirs(os.path.dirname(out_path), exist_ok=True)
                with open(out_path, "w", encoding="utf-8") as f:
                    f.write(gen_fn().strip() + "\n")

            agents_path = os.path.join(tmp_dir, "AGENTS.md")
            valid_prefix = (
                "# AGENTS.md\n"
                "### 0.2 PROMPT CACHING & IMMUTABLE PREFIX ARCHITECTURE\n"
                + ("Immutable rule anchor line for prompt cache stability.\n" * 140)
                + "## 1.1 PRE-FLIGHT REASONING CHECKLIST\n---\n"
            )

            # 1. Negative: Exceeds MAX_RULE_TOKENS
            bloated_suffix = "Verbose suffix line.\n" * 1200
            with open(agents_path, "w", encoding="utf-8") as f:
                f.write(valid_prefix + bloated_suffix)
            with patch.object(sar, "REPO_ROOT", tmp_dir):
                self.assertEqual(sar.sync_all(check_only=True), 1)

            # 2. Negative: Violates prefix lint (missing Section 0.2 / below MIN_CACHE_TOKENS)
            with open(agents_path, "w", encoding="utf-8") as f:
                f.write("# AGENTS.md\nShort invalid content.\n")
            with patch.object(sar, "REPO_ROOT", tmp_dir):
                self.assertEqual(sar.sync_all(check_only=True), 1)

            # 3. Positive: Valid prefix and within budget
            with open(agents_path, "w", encoding="utf-8") as f:
                f.write(valid_prefix + "## 2. RECOMMENDED\n- Keep concise.\n")
            with patch.object(sar, "REPO_ROOT", tmp_dir):
                self.assertEqual(sar.sync_all(check_only=True), 0)

    def test_generated_claude_md_passes_prefix_lint(self):
        """Generated CLAUDE.md includes Section 0.2 architecture header and passes run_prefix_lint."""
        content = sar.generate_claude_md(is_template=False)
        self.assertIn("0.2 PROMPT CACHING & IMMUTABLE PREFIX ARCHITECTURE", content)
        with tempfile.TemporaryDirectory() as tmp_dir:
            claude_path = os.path.join(tmp_dir, "CLAUDE.md")
            with open(claude_path, "w", encoding="utf-8") as f:
                f.write(content)
            passed, issues = run_prefix_lint(claude_path)
            self.assertTrue(passed, f"Generated CLAUDE.md failed run_prefix_lint: {issues}")

    def test_agents_md_on_disk_meets_token_budget_and_prefix_floor(self):
        """AGENTS.md on disk satisfies total_est < 3500 and prefix_tokens >= 1024 with 0 volatiles."""
        agents_path = os.path.join(REPO_ROOT, "AGENTS.md")
        with open(agents_path, "r", encoding="utf-8") as f:
            content = f.read()
        partition = CachePrefixEnforcer.partition_prompt(content, auto_isolate_volatile=False)
        total_est = CachePrefixEnforcer.estimate_tokens(content)
        self.assertGreaterEqual(partition["prefix_tokens"], CachePrefixEnforcer.MIN_CACHE_TOKENS)
        self.assertLess(total_est, 3500)
        self.assertEqual(CachePrefixEnforcer.detect_volatile_elements(partition["prefix"]), [])

    def test_sync_minified_schema_positive_and_main_integration(self):
        """sync_minified_schema() generates tools_schema.min.json in tmp_dir and main() invokes it."""
        import tools.report.generate_tool_catalog as gtc
        from tools.runtime.meta_tool_engine import MetaToolEngine

        with tempfile.TemporaryDirectory() as tmp_dir:
            tools_dir = os.path.join(tmp_dir, "tools")
            os.makedirs(tools_dir, exist_ok=True)
            sample_schema = {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "version": "1.0.0",
                "description": "Sample verbose schema for minification test",
                "tools": {
                    "sample_linter": {
                        "path": "tools/sample_linter.py",
                        "command": "python3 tools/sample_linter.py",
                        "summary": "A very verbose summary describing every detail of sample_linter.",
                        "description": "Long description that should be pruned during minification.",
                        "examples": ["python3 tools/sample_linter.py --strict"],
                        "args": {
                            "--strict": {
                                "type": "boolean",
                                "default": False,
                                "required": False,
                                "help": "Verbose help text that must be stripped in minified output.",
                            },
                            "--format": {
                                "type": "string",
                                "choices": ["text", "json"],
                                "default": "text",
                                "required": True,
                                "help": "Output format choice.",
                            },
                        },
                    }
                },
            }
            schema_path = os.path.join(tools_dir, "tools_schema.json")
            with open(schema_path, "w", encoding="utf-8") as f:
                json.dump(sample_schema, f, indent=2)

            res = gtc.sync_minified_schema(repo_root=tmp_dir)
            min_path = os.path.join(tools_dir, "tools_schema.min.json")
            self.assertTrue(res.get("synced"), f"Expected synced=True, got {res}")
            self.assertTrue(os.path.isfile(min_path))
            self.assertLess(res["minified_size"], res["original_size"])
            self.assertGreater(res["savings_pct"], 0.0)
            self.assertEqual(res["tools_count"], 1)

            with open(min_path, "r", encoding="utf-8") as f:
                min_data = json.load(f)
            self.assertIn("tools", min_data)
            self.assertIn("sample_linter", min_data["tools"])
            self.assertEqual(min_data["tools"]["sample_linter"]["cmd"], "python3 tools/sample_linter.py")

            engine = MetaToolEngine(tmp_dir)
            self.assertEqual(engine.schema_source, "tools_schema.min.json")
            self.assertIn("sample_linter", engine._tools_catalog)

            # Verify main() refreshes tools_schema.min.json automatically in isolated tmp_dir
            os.remove(min_path)
            with patch.object(gtc, "REPO_ROOT", tmp_dir), patch.object(gtc, "TOOLS_DIR", tools_dir):
                exit_code = gtc.main()
            self.assertEqual(exit_code, 0)
            self.assertTrue(os.path.isfile(min_path))

    def test_sync_minified_schema_missing_and_malformed_boundaries(self):
        """sync_minified_schema() handles missing or malformed tools_schema.json without crashing."""
        import tools.report.generate_tool_catalog as gtc

        with tempfile.TemporaryDirectory() as tmp_dir:
            # Boundary: missing tools/tools_schema.json
            missing_res = gtc.sync_minified_schema(repo_root=tmp_dir)
            self.assertFalse(missing_res.get("synced"))
            self.assertFalse(os.path.exists(os.path.join(tmp_dir, "tools", "tools_schema.min.json")))

            # Negative: malformed JSON in tools/tools_schema.json
            tools_dir = os.path.join(tmp_dir, "tools")
            os.makedirs(tools_dir, exist_ok=True)
            with open(os.path.join(tools_dir, "tools_schema.json"), "w", encoding="utf-8") as f:
                f.write("{corrupt json")
            malformed_res = gtc.sync_minified_schema(repo_root=tmp_dir)
            self.assertFalse(malformed_res.get("synced"))
            self.assertFalse(os.path.exists(os.path.join(tools_dir, "tools_schema.min.json")))

    def test_sync_project_state_records_kv_cache_telemetry_and_boundaries(self):
        """sync_project_state() evaluates KV cache baseline and records kv_cache_min_pct safely."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            agents_path = os.path.join(tmp_dir, "AGENTS.md")
            state_path = os.path.join(tmp_dir, "project_state.json")
            config_path = os.path.join(tmp_dir, "synapse.config.json")

            valid_agents = (
                "# AGENTS.md\n"
                "### 0.2 PROMPT CACHING & IMMUTABLE PREFIX ARCHITECTURE\n"
                + ("Immutable rule anchor line for prompt cache stability.\n" * 140)
                + "## 1.1 PRE-FLIGHT REASONING CHECKLIST\n---\n"
                + "## 2. RECOMMENDED\n- Keep concise.\n"
            )
            with open(agents_path, "w", encoding="utf-8") as f:
                f.write(valid_agents)
            with open(state_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "schema_version": "1.1.0",
                        "quality_verification": {"ten_quality_gates": "11/11 PASS"},
                    },
                    f,
                )
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump({"telemetry": {"min_kv_cache_hit_rate_pct": 88.5}}, f)

            sar.sync_project_state(repo_root=tmp_dir)
            with open(state_path, "r", encoding="utf-8") as f:
                synced_state = json.load(f)

            qv = synced_state["quality_verification"]
            self.assertEqual(qv["ten_quality_gates"], "11/11 PASS")
            self.assertEqual(qv["kv_cache_min_pct"], 88.5)
            self.assertGreaterEqual(qv["kv_cache_baseline_pct"], 88.5)
            self.assertTrue(qv["kv_cache_baseline_passed"])
            self.assertGreaterEqual(qv["rule_prefix_tokens"], CachePrefixEnforcer.MIN_CACHE_TOKENS)

            # Negative: short non-eligible AGENTS.md triggers baseline failure flag without crashing
            with open(agents_path, "w", encoding="utf-8") as f:
                f.write("# AGENTS.md\nShort rule.\n")
            sar.sync_project_state(repo_root=tmp_dir)
            with open(state_path, "r", encoding="utf-8") as f:
                short_state = json.load(f)
            self.assertEqual(short_state["quality_verification"]["kv_cache_baseline_pct"], 0.0)
            self.assertFalse(short_state["quality_verification"]["kv_cache_baseline_passed"])

            # Boundary: missing synapse.config.json falls back to default 85.0%
            os.remove(config_path)
            with open(agents_path, "w", encoding="utf-8") as f:
                f.write(valid_agents)
            sar.sync_project_state(repo_root=tmp_dir)
            with open(state_path, "r", encoding="utf-8") as f:
                default_state = json.load(f)
            self.assertEqual(default_state["quality_verification"]["kv_cache_min_pct"], 85.0)
            self.assertTrue(default_state["quality_verification"]["kv_cache_baseline_passed"])

    def test_assemble_cached_rule_payload_prefix_stability_and_boundaries(self):
        """assemble_cached_rule_payload() keeps prefix_sha256 invariant across dynamic suffixes."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            agents_path = os.path.join(tmp_dir, "AGENTS.md")
            valid_agents = (
                "# AGENTS.md\n"
                "### 0.2 PROMPT CACHING & IMMUTABLE PREFIX ARCHITECTURE\n"
                + ("Immutable rule anchor line for prompt cache stability.\n" * 140)
                + "## 1.1 PRE-FLIGHT REASONING CHECKLIST\n---\n"
                + "## 2. RECOMMENDED\n- Keep concise.\n"
            )
            with open(agents_path, "w", encoding="utf-8") as f:
                f.write(valid_agents)

            res_a = sar.assemble_cached_rule_payload(repo_root=tmp_dir, dynamic_suffix="Execute task alpha")
            res_b = sar.assemble_cached_rule_payload(
                repo_root=tmp_dir,
                dynamic_suffix="Execute task beta at 2026-11-24T12:00:00Z",
            )
            self.assertEqual(res_a["prefix_sha256"], res_b["prefix_sha256"])
            self.assertTrue(res_a["is_cache_eligible"])
            self.assertGreaterEqual(res_a["prefix_tokens"], CachePrefixEnforcer.MIN_CACHE_TOKENS)
            self.assertGreater(res_b["suffix_tokens"], 0)
            self.assertIn("payload", res_a)
            self.assertIn("cached_content", res_a["payload"])

            # Boundary: empty directory without AGENTS.md or CLAUDE.md does not crash
            empty_dir = os.path.join(tmp_dir, "empty")
            os.makedirs(empty_dir, exist_ok=True)
            res_empty = sar.assemble_cached_rule_payload(repo_root=empty_dir, dynamic_suffix="Fallback task")
            self.assertFalse(res_empty["is_cache_eligible"])
            self.assertEqual(res_empty["prefix_tokens"], 0)
            self.assertIn("payload", res_empty)

    def test_single_agent_solo_boundary_across_rules_and_bridges(self):
        """AGENTS.md, skills, workflows, and generated AI bridges enforce /solo single-agent boundary."""
        agents_path = os.path.join(REPO_ROOT, "AGENTS.md")
        solo_skill_path = os.path.join(REPO_ROOT, ".agent", "skills", "solo", "SKILL.md")
        legacy_solo_skill_path = os.path.join(REPO_ROOT, ".agent", "skills", "solo-swarm", "SKILL.md")
        solo_workflow_path = os.path.join(REPO_ROOT, "ai-agents", "workflows", "solo.md")
        legacy_solo_workflow_path = os.path.join(REPO_ROOT, "ai-agents", "workflows", "solo-swarm.md")
        plan_skill_path = os.path.join(REPO_ROOT, ".agent", "skills", "super-plan", "SKILL.md")

        self.assertTrue(os.path.isfile(solo_skill_path), "Missing .agent/skills/solo/SKILL.md")
        self.assertFalse(os.path.exists(legacy_solo_skill_path), "Legacy .agent/skills/solo-swarm/SKILL.md should be removed")
        self.assertTrue(os.path.isfile(solo_workflow_path), "Missing ai-agents/workflows/solo.md")
        self.assertFalse(os.path.exists(legacy_solo_workflow_path), "Legacy ai-agents/workflows/solo-swarm.md should be removed")

        with open(agents_path, "r", encoding="utf-8") as f:
            agents_text = f.read()
        self.assertIn("/solo", agents_text)
        self.assertNotIn("/solo-swarm", agents_text)
        self.assertIn("/teamwork", agents_text)
        self.assertRegex(agents_text.lower(), r"forbid.*spawn.*swarm|strictly forbidden to spawn")
        self.assertIn("Thế Vị (@TeeVee98)", agents_text)
        self.assertIn("MIT License", agents_text)
        self.assertIn("17. **Mandatory Adversarial Self-Audit", agents_text)

        with open(solo_skill_path, "r", encoding="utf-8") as f:
            solo_skill_text = f.read()
        self.assertIn("name: solo", solo_skill_text)
        self.assertNotIn("/solo-swarm", solo_skill_text)
        self.assertRegex(solo_skill_text.lower(), r"forbid.*swarm|never spawn.*swarm|do not spawn")
        self.assertIn("/teamwork", solo_skill_text)

        with open(solo_workflow_path, "r", encoding="utf-8") as f:
            solo_wf_text = f.read()
        self.assertIn("trigger: /solo", solo_wf_text)
        self.assertNotIn("/solo-swarm", solo_wf_text)

        with open(plan_skill_path, "r", encoding="utf-8") as f:
            plan_skill_text = f.read()
        self.assertIn("/solo", plan_skill_text)
        self.assertNotIn("/solo-swarm", plan_skill_text)
        self.assertIn("/teamwork", plan_skill_text)
        self.assertRegex(plan_skill_text.lower(), r"one session|single-agent")

        for gen_text in (
            sar.generate_claude_md(is_template=False),
            sar.generate_claude_md(is_template=True),
            sar.generate_cursorrules(),
            sar.generate_windsurfrules(is_template=False),
            sar.generate_cursor_mdc(is_template=False),
            sar.generate_copilot_instructions(is_template=False),
            sar.generate_codex_agents_md(is_template=True),
        ):
            self.assertIn("/solo", gen_text)
            self.assertNotIn("/solo-swarm", gen_text)
            self.assertIn("/teamwork", gen_text)
            self.assertRegex(gen_text.lower(), r"forbid.*swarm|no `swarm` workers|without spawning `swarm`")

    def test_generate_codex_agents_md_and_config_toml(self):
        """Verifies Codex Client AGENTS.md and Hub/Client .codex/config.toml generators."""
        agents_client = sar.generate_codex_agents_md(is_template=True)
        self.assertIn("Thế Vị (@TeeVee98)", agents_client)
        self.assertIn("MIT License", agents_client)
        self.assertIn("Clean Page Object Model (POM)", agents_client)
        self.assertIn("Truth Anchor", agents_client)
        self.assertIn(".agents/skills/", agents_client)
        self.assertIn("synapse_verify", agents_client)
        self.assertIn("synapse_lint", agents_client)
        self.assertIn("npx @teevee98/synapse-hub verify", agents_client)
        self.assertNotIn("tools/core/", agents_client)

        toml_client = sar.generate_codex_config_toml(is_template=True)
        self.assertIn("[mcp_servers.synapse-hub]", toml_client)
        self.assertIn('command = "npx"', toml_client)
        self.assertIn("@teevee98/synapse-hub", toml_client)
        self.assertIn("PYTHONIOENCODING", toml_client)
        self.assertIn("MIT License", toml_client)

        toml_hub = sar.generate_codex_config_toml(is_template=False)
        self.assertIn("[mcp_servers.synapse-hub]", toml_hub)
        self.assertIn("tools/mcp/mcp_server.py", toml_hub)
        self.assertNotIn("D:/", toml_hub)
        self.assertIn("MIT License", toml_hub)

    def test_solo_skill_and_slash_workflows_enforce_strict_solo_auto_review(self):
        """Solo SKILL.md and synced slash commands require --strict-solo (with --milestone and --no-review notes)."""
        import re

        targets = [
            os.path.join(REPO_ROOT, ".agent", "skills", "solo", "SKILL.md"),
            os.path.join(REPO_ROOT, ".claude", "commands", "solo.md"),
            os.path.join(REPO_ROOT, ".windsurf", "workflows", "solo.md"),
        ]
        for path in targets:
            self.assertTrue(os.path.isfile(path), f"Missing synced solo doc: {path}")
            with open(path, "r", encoding="utf-8") as fh:
                content = fh.read()
            self.assertIn("--strict-solo", content, f"Missing --strict-solo in {path}")
            self.assertIn("--milestone", content, f"Missing --milestone guidance in {path}")
            self.assertIn("--no-review", content, f"Missing --no-review opt-out guidance in {path}")
            self.assertIsNone(
                re.search(r"agent-qa review --staged(?!\s+--strict-solo)", content),
                f"Found bare 'agent-qa review --staged' without --strict-solo in {path}",
            )

    def test_m15_agents_md_headroom_and_prefix_sha_invariance(self):
        """M15: AGENTS.md maintains >=150 tokens headroom under 3500 with immutable Section 0-1.1 prefix SHA-256 and zero sync drift."""
        import hashlib

        agents_path = os.path.join(REPO_ROOT, "AGENTS.md")
        with open(agents_path, "r", encoding="utf-8") as f:
            content = f.read()

        partition = CachePrefixEnforcer.partition_prompt(content, auto_isolate_volatile=False)
        total_est = CachePrefixEnforcer.estimate_tokens(content)
        prefix_sha = hashlib.sha256(partition["prefix"].encode("utf-8")).hexdigest()

        self.assertGreaterEqual(partition["prefix_tokens"], 1024)
        self.assertEqual(
            prefix_sha,
            # The 51-skill consolidation intentionally updated the prefix catalog count.
            "e34aad61f15a5188911f9c61e13e5a42d03d8249938117f81d3d4e03ef44c4b3",
            "Immutable Section 0-1.1 prefix bytes must remain identical.",
        )
        self.assertEqual(CachePrefixEnforcer.detect_volatile_elements(partition["prefix"]), [])
        self.assertLessEqual(total_est, 3350, f"Expected safe headroom <=3350 tokens, got {total_est}")
        self.assertEqual(sar.sync_all(check_only=True), 0)
        for required_tok in ("BasePage", "/solo", "/teamwork", "super_plan_engine.py", "verify_all.py"):
            self.assertIn(required_tok, content)

    def test_m7_playbook_paths_dual_mode_and_bridge_resolution(self):
        """M7 Phase 3A (Positive/Negative/Boundary): dual-mode playbook_paths resolves consolidated & legacy layouts safely."""
        from pathlib import Path
        from tools.hub.playbook_paths import PlaybookResolutionDTO, resolve_playbook_path, resolve_playbook_relpath

        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            # Legacy fallback when consolidated playbooks/ does not exist yet
            legacy_doc = root / "standards" / "qa-process" / "plan-protocol.md"
            legacy_doc.parent.mkdir(parents=True)
            legacy_doc.write_text("# Legacy\n", encoding="utf-8")

            leg = resolve_playbook_path(str(root), "standards", "qa-process/plan-protocol.md")
            self.assertIsInstance(leg, PlaybookResolutionDTO)
            self.assertEqual(leg.source_layout, "legacy")
            self.assertTrue(leg.exists)
            self.assertEqual(
                resolve_playbook_relpath(str(root), "standards", "qa-process/plan-protocol.md"),
                "standards/qa-process/plan-protocol.md",
            )

            # Consolidated layout takes precedence when present
            cons_doc = root / "playbooks" / "standards" / "qa-process" / "plan-protocol.md"
            cons_doc.parent.mkdir(parents=True)
            cons_doc.write_text("# Consolidated\n", encoding="utf-8")

            cons = resolve_playbook_path(str(root), "standards", "qa-process/plan-protocol.md")
            self.assertEqual(cons.source_layout, "consolidated")
            self.assertTrue(cons.exists)
            self.assertEqual(
                resolve_playbook_relpath(str(root), "standards", "qa-process/plan-protocol.md"),
                "playbooks/standards/qa-process/plan-protocol.md",
            )

            # Schemas & integrations consolidated targets
            (root / "docs" / "schemas").mkdir(parents=True)
            (root / "docs" / "schemas" / "universal_ir.schema.json").write_text("{}", encoding="utf-8")
            sch = resolve_playbook_path(str(root), "schemas", "universal_ir.schema.json")
            self.assertEqual(sch.source_layout, "consolidated")
            self.assertTrue(sch.exists)

            (root / "templates" / "ci").mkdir(parents=True)
            (root / "templates" / "ci" / "github-actions-synapse.yml").write_text("name: ci\n", encoding="utf-8")
            ci = resolve_playbook_path(str(root), "integrations", "github-actions-synapse.yml")
            self.assertEqual(ci.source_layout, "consolidated")
            self.assertTrue(ci.exists)

            # Bridge helper wired into sync_agent_rules
            self.assertTrue(hasattr(sar, "resolve_bridge_playbook_ref"))
            self.assertEqual(
                sar.resolve_bridge_playbook_ref("standards", "qa-process/plan-protocol.md", repo_root=str(root)),
                "playbooks/standards/qa-process/plan-protocol.md",
            )

            # Boundary: empty & whitespace subpath resolves directory root; missing file returns exists=False; frozen DTO
            dir_res = resolve_playbook_path(str(root), "standards")
            self.assertEqual(dir_res.source_layout, "consolidated")
            ws_res = resolve_playbook_path(str(root), "standards", "   ")
            self.assertEqual(ws_res.resolved_path, dir_res.resolved_path)
            missing_res = resolve_playbook_path(str(root), "standards", "does_not_exist.md")
            self.assertFalse(missing_res.exists)
            with self.assertRaises(Exception):
                dir_res.exists = False  # type: ignore[misc]

            # Negative: unknown key raises KeyError; traversal, absolute subpath, and empty/whitespace repo_root raise ValueError
            with self.assertRaises(KeyError):
                resolve_playbook_path(str(root), "unknown_domain_key")
            with self.assertRaises(ValueError):
                resolve_playbook_path(str(root), "standards", "../secret.txt")
            with self.assertRaises(ValueError):
                resolve_playbook_path(str(root), "standards", str((root / "abs.md").resolve()))
            with self.assertRaises(ValueError):
                resolve_playbook_path("", "standards")
            with self.assertRaises(ValueError):
                resolve_playbook_path("   ", "standards")


class TestSyncAgentRulesHubOnlyFailClosed(unittest.TestCase):
    """W5-05 (RC-086): CLI fails closed with exit 2 as Hub-only when tools/hub or protected rules are absent."""

    def test_positive_cli_check_in_hub_checkout_succeeds(self):
        with patch.object(sys, "argv", ["sync_agent_rules.py", "--check"]):
            self.assertEqual(sar.main(), 0)

    def test_negative_cli_without_tools_hub_fails_closed_exit_2(self):
        import io
        from contextlib import redirect_stderr

        with tempfile.TemporaryDirectory() as tmp_dir:
            for rel_prot in sar.PROTECTED_STACK_RULES:
                prot_path = os.path.join(tmp_dir, rel_prot)
                os.makedirs(os.path.dirname(prot_path), exist_ok=True)
                with open(prot_path, "w", encoding="utf-8") as fh:
                    fh.write("# protected\n")
            stderr = io.StringIO()
            with patch.object(sar, "REPO_ROOT", tmp_dir), \
                 patch.object(sys, "argv", ["sync_agent_rules.py", "--check"]), \
                 redirect_stderr(stderr):
                rc = sar.main()
            self.assertEqual(rc, 2)
            self.assertIn("Hub-only", stderr.getvalue())
            self.assertNotIn("FileNotFoundError", stderr.getvalue())

    def test_boundary_profile_starter_runs_without_tools_hub(self):
        import io
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmp_dir:
            stdout = io.StringIO()
            with patch.object(sar, "REPO_ROOT", tmp_dir), \
                 patch.object(sys, "argv", ["sync_agent_rules.py", "--profile", "starter", "--json"]), \
                 redirect_stdout(stdout):
                rc = sar.main()
            self.assertEqual(rc, 0)
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["profile"], "starter")

    def test_resilience_missing_protected_rule_exits_2_without_traceback(self):
        import io
        from contextlib import redirect_stderr

        with tempfile.TemporaryDirectory() as tmp_dir:
            os.makedirs(os.path.join(tmp_dir, "tools", "hub"), exist_ok=True)
            stderr = io.StringIO()
            with patch.object(sar, "REPO_ROOT", tmp_dir), \
                 patch.object(sys, "argv", ["sync_agent_rules.py", "--check"]), \
                 redirect_stderr(stderr):
                rc = sar.main()
            self.assertEqual(rc, 2)
            self.assertIn("Hub-only", stderr.getvalue())
            self.assertNotIn("FileNotFoundError", stderr.getvalue())


class TestSyncAgentRulesMutationHardening(unittest.TestCase):
    """C13 hardening tests targeting DTO immutability, Codex global rendering, bridge profiles, and AST extraction."""

    def test_dto_dataclasses_are_frozen(self):
        from dataclasses import FrozenInstanceError

        client_dto = sar.ClientBridgeRuleBundleDTO("client", "ok", 0, "synapse.config.json")
        codex_dto = sar.CodexBridgeBundleDTO("client", "ok", "cfg", 0)
        profile_dto = sar.ZeroCeremonyProfileDTO("starter", 10, 0, False, True, "ok")
        ast_dto = sar.RuleAstBundleDTO("inv", "- inv", "chk", 1)

        with self.assertRaises(FrozenInstanceError):
            client_dto.mode = "mutated"  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            codex_dto.hub_paths_leaked = 1  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            profile_dto.passed = False  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            ast_dto.invariant_count = 99  # type: ignore[misc]

    def test_render_codex_global_modes_and_invalid(self):
        self.assertEqual(sar.render_codex_global("compact"), sar.COMPACT_CODEX_GLOBAL)
        full_text = sar.render_codex_global("full")
        self.assertEqual(full_text, sar.generate_codex_agents_md(is_template=True))
        self.assertNotIn("tools/core/", full_text)
        with self.assertRaises(ValueError):
            sar.render_codex_global("invalid")  # type: ignore[arg-type]

    def test_generate_client_bridge_markdown_profiles_and_boundaries(self):
        starter = sar.generate_client_bridge_markdown("starter")
        self.assertEqual(starter.profile, "starter")
        self.assertFalse(starter.mutation_required)
        self.assertLess(starter.bridge_line_count, 35)
        self.assertEqual(starter.hub_paths_leaked, 0)
        self.assertTrue(starter.passed)
        self.assertTrue(starter.content.endswith("\n"))

        standard = sar.generate_client_bridge_markdown("standard")
        self.assertEqual(standard.profile, "standard")
        self.assertFalse(standard.mutation_required)
        self.assertEqual(standard.hub_paths_leaked, 0)
        self.assertTrue(standard.passed)
        self.assertIn("Standard Profile", standard.content)

        enterprise = sar.generate_client_bridge_markdown("enterprise")
        self.assertEqual(enterprise.profile, "enterprise")
        self.assertTrue(enterprise.mutation_required)
        self.assertEqual(enterprise.hub_paths_leaked, 0)
        self.assertTrue(enterprise.passed)
        self.assertEqual(enterprise.content, sar.generate_claude_md(is_template=True).strip() + "\n")

        for bad_profile in ("unknown", "", "   "):
            with self.assertRaises(ValueError):
                sar.generate_client_bridge_markdown(bad_profile)

        # Boundary: starter with 35 lines fails `< 35` cap
        with patch.object(sar, "STARTER_CLIENT_BRIDGE_MD", "\n".join(f"line {i}" for i in range(35))):
            over_cap = sar.generate_client_bridge_markdown("starter")
            self.assertEqual(over_cap.bridge_line_count, 35)
            self.assertFalse(over_cap.passed)

        # Negative: leaked Hub path fails closed
        with patch.object(sar, "STARTER_CLIENT_BRIDGE_MD", "Run tools/core/foo.py"):
            leaked = sar.generate_client_bridge_markdown("starter")
            self.assertEqual(leaked.hub_paths_leaked, 1)
            self.assertFalse(leaked.passed)

        # Boundary: empty standard content still appends trailing newline (`line_count == 1`)
        with patch.object(sar, "STANDARD_CLIENT_BRIDGE_MD", ""):
            empty_std = sar.generate_client_bridge_markdown("standard")
            self.assertEqual(empty_std.content, "\n")
            self.assertEqual(empty_std.bridge_line_count, 1)
            self.assertTrue(empty_std.passed)

    def test_extract_agents_md_sections_fallback_and_unnumbered(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            missing_path = os.path.join(tmp_dir, "MISSING_AGENTS.md")
            fallback = sar.extract_agents_md_sections(missing_path)
            self.assertEqual(fallback.invariants_markdown, sar.CANONICAL_INVARIANTS_MD)
            self.assertEqual(fallback.checklist_markdown, sar.CANONICAL_CHECKLIST_MD)
            self.assertEqual(fallback.invariant_count, 17)

            custom_path = os.path.join(tmp_dir, "AGENTS.md")
            with open(custom_path, "w", encoding="utf-8") as fh:
                fh.write(
                    "## 1. ALWAYS — Universal Invariants\n"
                    "- First rule\n"
                    "- Second rule\n"
                    "\n---\n"
                    "## 1.1 PRE-FLIGHT REASONING CHECKLIST\n"
                    "Custom checklist body\n"
                    "\n---\n"
                )
            parsed = sar.extract_agents_md_sections(custom_path)
            self.assertEqual(parsed.invariant_count, 2)
            self.assertIn("- First rule", parsed.invariants_markdown)
            self.assertEqual(parsed.checklist_markdown, "Custom checklist body")

    def test_build_client_bridge_bundle_hub_vs_client(self):
        hub_bundle = sar.build_client_bridge_bundle(mode="hub")
        self.assertEqual(hub_bundle.mode, "hub")
        self.assertGreater(hub_bundle.hub_paths_leaked, 0)
        client_bundle = sar.build_client_bridge_bundle(mode="client")
        self.assertEqual(client_bundle.mode, "client")
        self.assertEqual(client_bundle.hub_paths_leaked, 0)


if __name__ == "__main__":
    unittest.main()
