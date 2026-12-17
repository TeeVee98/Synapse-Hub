#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_lint_ai_docs.py — Unit Tests for AI Documentation & Relative Link Sentinel
"""

import os
import re
import sys
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import get_type_hints

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools", "lint"))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

import lint_ai_docs


class TestLintAiDocsRelativeLinks(unittest.TestCase):
    """Tests relative Markdown link checking, metric consistency, and boundary resilience."""

    def test_catalog_reader_contract_for_manifest_and_index_paths(self):
        reader = lint_ai_docs._read_json_dict
        accepted = get_type_hints(reader)["path"]
        with tempfile.TemporaryDirectory() as tmpdir:
            index = Path(tmpdir) / "skills_index.json"
            index.write_text('{"skills": [{"id": "demo"}]}', encoding="utf-8")
            for path in (str(index), index):
                with self.subTest(path_type=type(path)):
                    self.assertIsInstance(path, accepted)
                    self.assertEqual(reader(path), {"skills": [{"id": "demo"}]})
            index.write_text("null", encoding="utf-8")
            self.assertEqual(reader(index), {})
            self.assertEqual(reader(index.with_name("missing.json")), {})

    def test_valid_relative_external_and_anchor_links(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "docs").mkdir()
            (root / "assets").mkdir()
            (root / "notes.txt").write_text("[BrokenInTxt](missing.md)\n", encoding="utf-8")
            (root / "CHANGELOG.md").write_text("[IgnoredChangelog](missing.md)\n", encoding="utf-8")
            (root / "docs" / "subdir.md").mkdir()
            (root / "docs" / "guide.md").write_text("# Guide\n\n[Home](../README.md)\n", encoding="utf-8")
            (root / "assets" / "logo.png").write_bytes(b"PNG")
            (root / "README.en.md").write_text("# Title\n\n[Guide](docs/guide.md)\n", encoding="utf-8")
            (root / "README.md").write_text(
                "# Title\n\n"
                "[Guide](docs/guide.md)\n"
                "[GuideAnchor](docs/guide.md#intro)\n"
                "[Guide Section](<docs/guide.md?v=1#intro> \"Guide Title\")\n"
                "![Logo](assets/logo.png)\n"
                "[Repo](HTTPS://github.com/TeeVee98/Synapse-Hub)\n"
                "[HTTP](http://example.com)\n"
                "[Mail](mailto:qa@example.com)\n"
                "[Anchor](#title)\n",
                encoding="utf-8",
            )

            checker = getattr(lint_ai_docs, "check_markdown_relative_links", None)
            self.assertIsNotNone(checker, "check_markdown_relative_links must exist in lint_ai_docs")

            errors = checker(tmpdir)
            self.assertEqual(errors, [])

            link_dto_cls = getattr(lint_ai_docs, "BrokenMarkdownLinkDTO", None)
            self.assertIsNotNone(link_dto_cls, "BrokenMarkdownLinkDTO must exist in lint_ai_docs")
            link_dto = link_dto_cls(source_doc="README.md", line_number=1, link_label="G", target_path="docs/guide.md")
            with self.assertRaises(FrozenInstanceError):
                link_dto.line_number = 2  # type: ignore[misc]

            dto_cls = getattr(lint_ai_docs, "EntryDocAuditResultDTO", None)
            self.assertIsNotNone(dto_cls, "EntryDocAuditResultDTO must exist in lint_ai_docs")
            audit_dto = dto_cls(checked_docs=["README.md", "docs/guide.md"])
            self.assertEqual(audit_dto.broken_links, [])
            with self.assertRaises(FrozenInstanceError):
                audit_dto.checked_docs = []  # type: ignore[misc]

            lint_errors, _ = lint_ai_docs.lint_docs(tmpdir)
            self.assertEqual(lint_errors, [])

    def test_invariant_guide_moved_link(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            guide = Path(tmpdir, "docs", "INVARIANTS.md")
            guide.parent.mkdir()
            guide.write_text("[`Guide`](../moved.md)\n~~~\n[Sample](example.md)\n~~~\n", encoding="utf-8")
            errors = lint_ai_docs.check_markdown_relative_links(tmpdir, lint_ai_docs.ENTRY_DOC_PATHS)
            self.assertEqual(len(errors), 1)
            self.assertIn("../moved.md", errors[0])
            Path(tmpdir, "moved.md").write_text("# Guide", encoding="utf-8")
            self.assertEqual(lint_ai_docs.check_markdown_relative_links(tmpdir, lint_ai_docs.ENTRY_DOC_PATHS), [])

    def test_broken_relative_links_detected_with_line_and_target(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "docs").mkdir()
            (root / "README.en.md").write_text("# Title\n", encoding="utf-8")
            (root / "README.md").write_text(
                "# Title\n\n"
                "Download [VSIX](editors/vscode/dist/missing.vsix) now.\n"
                "```bash\n"
                "[InsideFence](ignored.md)\n"
                "```\n"
                "After fence: [BrokenAfterFence](still_missing.md).\n",
                encoding="utf-8",
            )
            (root / "docs" / "guide.md").write_text(
                "# Guide\n"
                "See [Missing](../nonexistent.md#sec).\n",
                encoding="utf-8",
            )

            checker = getattr(lint_ai_docs, "check_markdown_relative_links", None)
            self.assertIsNotNone(checker, "check_markdown_relative_links must exist in lint_ai_docs")

            errors = checker(tmpdir)
            self.assertEqual(len(errors), 3)
            self.assertTrue(
                any(
                    "README.md:3" in e and "'[VSIX](editors/vscode/dist/missing.vsix)'" in e
                    for e in errors
                ),
                f"Expected README.md:3 exact broken VSIX link error, got: {errors}",
            )
            self.assertTrue(
                any("README.md:7" in e and "still_missing.md" in e for e in errors),
                f"Expected README.md:7 broken link after fence, got: {errors}",
            )
            self.assertTrue(
                any("docs/guide.md:2" in e and "../nonexistent.md" in e for e in errors),
                f"Expected docs/guide.md:2 broken link error, got: {errors}",
            )

            lint_errors, _ = lint_ai_docs.lint_docs(tmpdir)
            self.assertTrue(
                any("editors/vscode/dist/missing.vsix" in e for e in lint_errors),
                f"Expected lint_docs() to propagate broken relative link, got: {lint_errors}",
            )

    def test_broken_obsolete_metrics_detected_with_skills_and_recursive_tools(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            skill_dir = root / "skills" / "01-web" / "clean-pom"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text("---\nname: clean-pom\n---\n", encoding="utf-8")
            # Non-skill directory (no SKILL.md) and file should not increment count
            (root / "skills" / "readme.txt").write_text("info", encoding="utf-8")
            (root / "skills" / "01-web" / "empty-dir").mkdir()

            nested_tool_dir = root / "tools" / "core"
            nested_tool_dir.mkdir(parents=True)
            (nested_tool_dir / "__init__.py").write_text("", encoding="utf-8")
            (nested_tool_dir / "verify_all.py").write_text("# tool\n", encoding="utf-8")
            (nested_tool_dir / "cli.py").write_text("# tool\n", encoding="utf-8")
            pycache = root / "tools" / "__pycache__"
            pycache.mkdir()
            (pycache / "cached.py").write_text("# ignored\n", encoding="utf-8")

            (root / "README.md").write_text(
                "# Repo\nWe have 50 skills and 60 tools.\n",
                encoding="utf-8",
            )

            errors = lint_ai_docs.check_doc_metrics_consistency(tmpdir)
            self.assertEqual(len(errors), 2)
            self.assertTrue(any("real count: 1" in e for e in errors), f"Expected real skill count 1: {errors}")
            self.assertTrue(any("real count: 2" in e for e in errors), f"Expected real recursive tool count 2: {errors}")

        # Fallback to .agents/skills when skills/ is absent
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            fallback_skill = root / ".agents" / "skills" / "solo" / "solo-runner"
            fallback_skill.mkdir(parents=True)
            (fallback_skill / "SKILL.md").write_text("---\nname: solo-runner\n---\n", encoding="utf-8")
            (root / "README.en.md").write_text("# Repo\n50 skills.\n", encoding="utf-8")

            errors = lint_ai_docs.check_doc_metrics_consistency(tmpdir)
            self.assertEqual(len(errors), 1)
            self.assertIn("real count: 1", errors[0])

        # Tools-only repo (missing skills/) reports real skill count: 0
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "tools").mkdir()
            (root / "tools" / "helper.py").write_text("# tool\n", encoding="utf-8")
            (root / "README.md").write_text("# Repo\n50 skills.\n", encoding="utf-8")

            errors = lint_ai_docs.check_doc_metrics_consistency(tmpdir)
            self.assertEqual(len(errors), 1)
            self.assertIn("real count: 0", errors[0])

        # Obsolete gate count (9 or 10) rejected while 11 gates accepted
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "tools").mkdir()
            (root / "tools" / "helper.py").write_text("# tool\n", encoding="utf-8")
            (root / "README.md").write_text("# Repo\n10 Cổng Chất Lượng.\n11 Cổng Chất Lượng.\n", encoding="utf-8")
            (root / "README.en.md").write_text("# Repo\n10 Quality Gates.\n11 Quality Gates.\n", encoding="utf-8")

            errors = lint_ai_docs.check_doc_metrics_consistency(tmpdir)
            self.assertEqual(len(errors), 2)
            self.assertTrue(any("11 Cổng Chất Lượng DoD (Gate 1–11)" in e for e in errors), f"Got: {errors}")
            self.assertTrue(any("11 Quality Gates DoD (Gate 1–11)" in e for e in errors), f"Got: {errors}")

    def test_boundary_empty_docs_missing_skills_and_fenced_code_ignored(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "docs").mkdir()
            (root / "README.md").write_text(
                "# Boundary\n\n"
                "```markdown\n"
                "[FencedBroken](missing_in_fence.md)\n"
                "```\n\n"
                "~~~\n"
                "[TildeBroken](missing_in_tilde.md)\n"
                "~~~\n\n"
                "Inline `[InlineBroken](missing_inline.md)` example.\n"
                "[EmptyTarget]()\n"
                "[WhitespaceTarget](   )\n"
                "[FragmentOnly](#local-anchor)\n",
                encoding="utf-8",
            )

            checker = getattr(lint_ai_docs, "check_markdown_relative_links", None)
            self.assertIsNotNone(checker, "check_markdown_relative_links must exist in lint_ai_docs")

            errors = checker(tmpdir)
            self.assertEqual(errors, [])

            # Missing optional doc_paths should not crash
            self.assertEqual(checker(tmpdir, doc_paths=["missing_doc.md"]), [])

            # Missing skills/ and tools/ should not crash metrics checker
            metric_errors = lint_ai_docs.check_doc_metrics_consistency(tmpdir)
            self.assertEqual(metric_errors, [])

    def test_client_mode_skips_hub_bilingual_doc_requirement(self):
        """P0-1: Client/Target projects with README.md only must not fail bilingual Hub doc gate."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "tests").mkdir()
            (root / "playwright.config.ts").write_text("export default {};\n", encoding="utf-8")
            (root / "README.md").write_text("# Client Project\n\nSingle-language client README.\n", encoding="utf-8")

            lint_errors, _ = lint_ai_docs.lint_docs(tmpdir)
            self.assertEqual(lint_errors, [], f"Client mode must not require README.en.md: {lint_errors}")

    def test_hub_mode_still_enforces_bilingual_doc_requirement(self):
        """P0-1 Negative: Hub repository enforces bidirectional README.md <-> README.en.md parity."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "tools" / "core").mkdir(parents=True)
            (root / "tools" / "core" / "verify_all.py").write_text("# hub marker\n", encoding="utf-8")
            (root / "skills_manifest.json").write_text('{"version": "4.8.3", "skills": []}\n', encoding="utf-8")

            # Neither file present -> no spurious bilingual error
            empty_errors, _ = lint_ai_docs.lint_docs(tmpdir)
            self.assertEqual(empty_errors, [])

            # Missing English counterpart
            (root / "README.md").write_text("# Hub Repo\n", encoding="utf-8")
            lint_errors, _ = lint_ai_docs.lint_docs(tmpdir)
            self.assertTrue(
                any("Missing English bilingual documentation counterpart for README.md" in e for e in lint_errors),
                f"Hub mode must enforce README.en.md parity: {lint_errors}",
            )

            # Missing Vietnamese counterpart
            (root / "README.md").unlink()
            (root / "README.en.md").write_text("# Hub Repo EN\n", encoding="utf-8")
            en_only_errors, _ = lint_ai_docs.lint_docs(tmpdir)
            self.assertTrue(
                any("Missing Vietnamese bilingual documentation counterpart for README.en.md" in e for e in en_only_errors),
                f"Hub mode must enforce README.md parity: {en_only_errors}",
            )

    def test_lint_docs_scans_skills_markdown_for_broken_tool_refs(self):
        """P1-3: lint_ai_docs scans skills/**/*.md and catches non-existent tool script references."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            skill_md = root / "skills" / "01-web-automation" / "demo" / "SKILL.md"
            skill_md.parent.mkdir(parents=True)
            skill_md.write_text("# Demo Skill\n\nRun `python tools/definitely_missing_automation_tool.py`.\n", encoding="utf-8")

            docs = lint_ai_docs.find_doc_files(tmpdir)
            self.assertIn("skills/01-web-automation/demo/SKILL.md", docs)
            lint_errors, _ = lint_ai_docs.lint_docs(tmpdir)
            self.assertTrue(
                any("definitely_missing_automation_tool.py" in e for e in lint_errors),
                f"Expected missing tool error in skills/: {lint_errors}",
            )

    @staticmethod
    def _scan_live_automation_file(repo_root: Path, file_path: Path, ref_pat: re.Pattern, wait_pat: re.Pattern):
        """Scans a single automation skill file for missing path refs and prescriptive static waits."""
        rel = file_path.relative_to(repo_root).as_posix()
        missing_refs, bad_waits = [], []
        exempt_kws = ("prohibit", "avoid", "ban", "never", "anti-pattern", "do not", "instead of", "replaced with", "0 static")
        for line_no, line in enumerate(file_path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for m in ref_pat.finditer(line):
                ref = m.group(0).rstrip(".,:;`)'\"")
                if "<" not in ref and "*" not in ref and "example" not in ref and not ref.endswith("/") and not (repo_root / ref).exists():
                    missing_refs.append(f"{rel}:{line_no} -> {ref}")
            if wait_pat.search(line) and not any(kw in line.lower() for kw in exempt_kws):
                bad_waits.append(f"{rel}:{line_no} -> {line.strip()}")
        return missing_refs, bad_waits

    def test_live_automation_skills_have_zero_broken_refs_and_valid_waits(self):
        """P1-3: Automation SKILL.md files have zero broken refs and no prescriptive networkidle/wait_for_timeout."""
        repo_root = Path(__file__).resolve().parent.parent.parent
        domains = (
            "01-web-automation",
            "03-api-and-contracts",
            "06-healing-and-resilience",
            "07-data-and-state",
            "09-ci-and-devops",
        )
        ref_pat = re.compile(
            r"(?<![a-zA-Z0-9_/-])(?:tools/[a-zA-Z0-9_./-]+|automation/[a-zA-Z0-9_./-]+|testing/[a-zA-Z0-9_./-]+|\.agents/skills/[a-zA-Z0-9_./-]+|skills/[0-9]+-[a-zA-Z0-9_./-]+)"
        )
        wait_pat = re.compile(r"networkidle|wait_for_timeout|waitForTimeout")
        missing_refs, bad_waits = [], []
        for domain in domains:
            for file_path in (repo_root / "skills" / domain).rglob("*"):
                if file_path.suffix not in (".md", ".sh", ".py", ".ts", ".js", ".groovy"):
                    continue
                if file_path.parent.name == "references" and file_path.name in ("recipes.md", "advanced_superpowers.md"):
                    continue
                m_refs, b_waits = self._scan_live_automation_file(repo_root, file_path, ref_pat, wait_pat)
                missing_refs.extend(m_refs)
                bad_waits.extend(b_waits)

        self.assertEqual(missing_refs, [], f"Broken path references remain: {missing_refs}")
        self.assertEqual(bad_waits, [], f"Prescriptive wait anti-patterns remain: {bad_waits}")

        webapp_skill = (repo_root / "skills" / "01-web-automation" / "e2e-testing-patterns" / "SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("page.getByRole('heading', { name: 'Dashboard' })", webapp_skill)


class TestRuleCapAndSessionStartHook(unittest.TestCase):
    """4-scenario TDD suite for M3: 24,000 B rule-file cap ratchet & SessionStart snapshot hook."""

    def test_m3_positive_rule_cap_passes_under_24kb_and_fresh_session_emits_snapshot(self):
        from tools.core.agent_hooks import evaluate_context_guard_hook

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "AGENTS.md").write_text("# Agents\n" * 100, encoding="utf-8")
            (root / "src").mkdir()
            (root / "src" / "main.py").write_text("x = 1\n", encoding="utf-8")

            cap_errors = lint_ai_docs.check_rule_file_byte_caps(tmpdir)
            self.assertEqual(cap_errors, [])
            lint_errors, _ = lint_ai_docs.lint_docs(tmpdir)
            self.assertEqual(lint_errors, [])

            verdict = evaluate_context_guard_hook("SessionStart", {"source": "startup"}, repo_root=tmpdir)
            self.assertEqual(verdict.decision, "hint")
            self.assertIn("Synapse Workspace Snapshot", verdict.output_text)
            self.assertIn("src/", verdict.output_text)

    def test_m3_negative_oversized_rule_file_fails_lint_docs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "AGENTS.md").write_text("r" * 24_500, encoding="utf-8")
            rules_dir = root / ".agent" / "rules"
            rules_dir.mkdir(parents=True)
            (rules_dir / "oversized.md").write_text("z" * 25_000, encoding="utf-8")

            cap_errors = lint_ai_docs.check_rule_file_byte_caps(tmpdir)
            self.assertEqual(len(cap_errors), 2)
            lint_errors, _ = lint_ai_docs.lint_docs(tmpdir)
            self.assertTrue(
                any("24000" in err and "AGENTS.md" in err for err in lint_errors),
                f"Expected 24000B cap error in lint_docs: {lint_errors}",
            )

    def test_m3_boundary_exact_24000_vs_24001_and_empty_workspace_session_start(self):
        from tools.core.agent_hooks import evaluate_context_guard_hook

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            agents = root / "AGENTS.md"
            agents.write_text("b" * 24_000, encoding="utf-8")
            self.assertEqual(lint_ai_docs.check_rule_file_byte_caps(tmpdir), [])

            agents.write_text("b" * 24_001, encoding="utf-8")
            errs = lint_ai_docs.check_rule_file_byte_caps(tmpdir)
            self.assertEqual(len(errs), 1)
            self.assertIn("AGENTS.md", errs[0])

        with tempfile.TemporaryDirectory() as empty_dir:
            verdict = evaluate_context_guard_hook("SessionStart", {"source": "startup"}, repo_root=empty_dir)
            self.assertEqual(verdict.decision, "allow")
            self.assertEqual(verdict.output_text, "")

    def test_m3_cli_resilience_session_start_compact_preserved_and_lint_cli_clean(self):
        from tools.core.agent_hooks import evaluate_context_guard_hook

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "src").mkdir()
            (root / "src" / "a.py").write_text("a = 1\n", encoding="utf-8")
            compact_verdict = evaluate_context_guard_hook(
                "SessionStart",
                {"source": "compact", "session_id": "s1", "mem_db_path": str(root / "mem.db")},
                repo_root=tmpdir,
            )
            self.assertEqual(compact_verdict.decision, "hint")
            self.assertNotIn("Synapse Workspace Snapshot", compact_verdict.output_text)

            self.assertEqual(lint_ai_docs.check_rule_file_byte_caps(REPO_ROOT), [])


class TestAgentManifestIntegrity(unittest.TestCase):
    """4-scenario TDD suite for M1: Closed-world 15-agent & 51-skill referential integrity sentinel."""

    def _build_valid_fixture(self, root: Path) -> None:
        import json

        (root / "ai-agents" / "personas").mkdir(parents=True)
        (root / "ai-agents" / "specialists").mkdir(parents=True)
        (root / "skills_index.json").write_text(
            json.dumps(
                {
                    "skills": [
                        {"id": "clean-pom-crafter", "domain": "01-web-automation", "path": "skills/01-web-automation/clean-pom-crafter/SKILL.md"},
                        {"id": "security-dast-sentinel", "domain": "05-security-and-compliance", "path": "skills/05-security-and-compliance/security-dast-sentinel/SKILL.md"},
                    ]
                }
            ),
            encoding="utf-8",
        )
        (root / "agents_manifest.json").write_text(
            json.dumps(
                {
                    "version": "5.6.0",
                    "fsm_stages": {
                        "DISCOVERY": {
                            "actors": ["orchestrator"],
                            "specialist_hooks": ["silent-failure-hunter"],
                        }
                    },
                    "personas": [
                        {
                            "id": "orchestrator",
                            "file": "ai-agents/personas/orchestrator.md",
                            "capability_tier": "deep_architect",
                            "requires_orthogonal_auditor": False,
                        }
                    ],
                    "specialists": [
                        {
                            "id": "silent-failure-hunter",
                            "file": "ai-agents/specialists/silent-failure-hunter.md",
                            "capability_tier": "adversarial_auditor",
                            "requires_orthogonal_auditor": True,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        (root / "ai-agents" / "personas" / "orchestrator.md").write_text(
            "---\nname: orchestrator\nskills:\n  - clean-pom-crafter\n---\n"
            "# Orchestrator\n\n## Prompt Defense Baseline\n- Guard.\n"
            "Delegate to silent-failure-hunter.\n"
            "## Mode Differentiation (Hub-Internal vs Client-Project)\n- Client-Project Mode.\n",
            encoding="utf-8",
        )
        (root / "ai-agents" / "specialists" / "silent-failure-hunter.md").write_text(
            "---\nname: silent-failure-hunter\nskills:\n  - security-dast-sentinel\n---\n"
            "# Silent Failure Hunter\n\n## Prompt Defense Baseline\n- Guard.\n"
            "## Mode Differentiation (Hub-Internal vs Client-Project)\n- Client-Project Mode.\n",
            encoding="utf-8",
        )

    def test_agent_manifest_integrity_positive(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._build_valid_fixture(root)

            report = lint_ai_docs.validate_agent_manifest_integrity(root)
            self.assertTrue(report.passed, f"Expected valid fixture to pass, got: {report.findings}")
            self.assertEqual(report.total_agents, 2)
            self.assertEqual(report.total_skills, 2)
            self.assertEqual(report.broken_skill_refs, ())
            self.assertEqual(report.orphaned_skills, ())
            self.assertEqual(report.unwired_specialists, ())
            self.assertEqual(report.findings, ())

            lint_errors, _ = lint_ai_docs.lint_docs(tmpdir)
            self.assertEqual(lint_errors, [])

    def test_agent_manifest_integrity_negative_catches_broken_refs_orphans_and_ghosts(self):
        import json

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._build_valid_fixture(root)

            # Inject broken skill ref, remove specialist from FSM hooks, drop prompt defense & mode diff
            manifest = json.loads((root / "agents_manifest.json").read_text(encoding="utf-8"))
            manifest["fsm_stages"]["DISCOVERY"]["specialist_hooks"] = []
            (root / "agents_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

            (root / "ai-agents" / "personas" / "orchestrator.md").write_text(
                "---\nname: orchestrator\nskills:\n  - deleted-ghost-skill\n---\n# Orchestrator\n",
                encoding="utf-8",
            )
            (root / "ai-agents" / "specialists" / "silent-failure-hunter.md").write_text(
                "---\nname: silent-failure-hunter\n---\n# Specialist without skills or mode\n",
                encoding="utf-8",
            )

            report = lint_ai_docs.validate_agent_manifest_integrity(root)
            self.assertFalse(report.passed)
            self.assertIn("orchestrator:deleted-ghost-skill", report.broken_skill_refs)
            self.assertIn("clean-pom-crafter", report.orphaned_skills)
            self.assertIn("security-dast-sentinel", report.orphaned_skills)
            self.assertIn("silent-failure-hunter", report.unwired_specialists)
            codes = {f.code for f in report.findings}
            self.assertTrue(
                {
                    "BROKEN_SKILL_REF",
                    "ORPHANED_SKILL",
                    "MISSING_PROMPT_DEFENSE",
                    "MISSING_MODE_DIFF",
                    "UNWIRED_SPECIALIST",
                    "ZERO_SKILLS_DECLARED",
                }.issubset(codes),
                f"Expected all 6 defect codes, got: {codes}",
            )

            lint_errors, _ = lint_ai_docs.lint_docs(tmpdir)
            self.assertTrue(any("BROKEN_SKILL_REF" in e for e in lint_errors))

    def test_agent_manifest_integrity_boundary_empty_client_repo(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            report = lint_ai_docs.validate_agent_manifest_integrity(root)
            self.assertTrue(report.passed)
            self.assertEqual(report.total_agents, 0)
            self.assertEqual(report.total_skills, 0)
            self.assertEqual(report.findings, ())

    def test_agent_manifest_integrity_resilience_idempotent_and_frozen(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._build_valid_fixture(root)
            r1 = lint_ai_docs.validate_agent_manifest_integrity(root)
            r2 = lint_ai_docs.validate_agent_manifest_integrity(root)
            self.assertEqual(r1, r2)
            with self.assertRaises(FrozenInstanceError):
                r1.passed = False  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
