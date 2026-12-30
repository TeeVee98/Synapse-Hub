#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Unit tests for tools/humanize_linter.py
"""

import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
import unittest
from pathlib import Path
import tools
from tools.lint.humanize_linter import HumanizeLinter


class TestHumanizeLinter(unittest.TestCase):
    def setUp(self):
        self.linter = HumanizeLinter(check_pileup=True)

    def test_clean_text_produces_no_issues(self):
        text = "This test verifies that the login button redirects to the dashboard."
        issues = self.linter.lint_text(text)
        self.assertEqual(len(issues), 0)

    def test_buzzwords_detected(self):
        text = "We leverage the helper to optimize execution."
        issues = self.linter.lint_text(text)
        self.assertTrue(any(i.matched_text.lower() == "leverage" for i in issues))
        self.assertTrue(any(i.matched_text.lower() == "optimize" for i in issues))

    def test_cliche_phrases_detected(self):
        text = "In conclusion, this is a testament to the fast-paced world."
        issues = self.linter.lint_text(text)
        issue_texts = [i.matched_text.lower() for i in issues]
        self.assertIn("in conclusion", issue_texts)
        self.assertIn("a testament to", issue_texts)
        self.assertIn("fast-paced world", issue_texts)

    def test_em_dash_detected(self):
        text = "Fast execution—without flakiness—is required."
        issues = self.linter.lint_text(text)
        self.assertTrue(any(i.issue_type == "punctuation" for i in issues))

    def test_pileup_detection(self):
        text = "It is crucial to verify. This crucial step is essential. Another crucial check."
        issues = self.linter.lint_text(text)
        self.assertTrue(any(i.issue_type == "pileup" and i.matched_text == "crucial" for i in issues))

    def test_fenced_code_blocks_are_masked(self):
        # Code fence contains words like 'optimize', 'leverage', 'enhance'
        text = (
            "Here is the configuration:\n"
            "```json\n"
            "{\n"
            '  "optimize": true,\n'
            '  "leverage_cache": "always"\n'
            "}\n"
            "```\n"
            "The configuration is now set up."
        )
        issues = self.linter.lint_text(text)
        self.assertEqual(len(issues), 0, "Keywords inside fenced code blocks must be masked and ignored")

    def test_inline_backticks_are_masked(self):
        text = "Call `optimize()` or `utilize()` helper to run tests."
        issues = self.linter.lint_text(text)
        self.assertEqual(len(issues), 0, "Keywords inside inline backtick spans must be masked and ignored")

    def test_inflected_verb_forms_detected(self):
        text = "We are leveraging this class and streamlining the tests after optimizing the flow."
        issues = self.linter.lint_text(text)
        matched = [i.matched_text.lower() for i in issues]
        self.assertIn("leveraging", matched)
        self.assertIn("streamlining", matched)
        self.assertIn("optimizing", matched)

    def test_semicolons_in_prose_detected(self):
        text = "The suite completed successfully; all assertions passed."
        issues = self.linter.lint_text(text)
        self.assertTrue(any(i.issue_type == "punctuation" and i.matched_text == ";" for i in issues))

    def test_semicolons_inside_code_fence_not_flagged(self):
        text = (
            "Below is a Groovy snippet:\n"
            "```groovy\n"
            "int x = 10;\n"
            'String s = "hello";\n'
            "```\n"
            "All done."
        )
        issues = self.linter.lint_text(text)
        self.assertEqual(len(issues), 0, "Semicolons inside code fences must not trigger punctuation warnings")

    def test_new_buzzwords_and_cliches(self):
        text = "This stands as a robust solution that plays a pivotal role in today's ever-evolving landscape."
        issues = self.linter.lint_text(text)
        matched = [i.matched_text.lower() for i in issues]
        self.assertTrue(any("robust" in m for m in matched))
        self.assertTrue(any("pivotal" in m for m in matched))
        self.assertTrue(any("stands as" in m for m in matched))
        self.assertTrue(any("ever-evolving" in m for m in matched))

    def test_lint_file_execution(self):
        with tempfile.NamedTemporaryFile("w+", delete=False, suffix=".md", encoding="utf-8") as tmp:
            tmp.write("# Audit Guide\nWe delve into the intricate interplay of components.\n")
            tmp_path = Path(tmp.name)
        try:
            issues = self.linter.lint_file(tmp_path)
            self.assertGreaterEqual(len(issues), 2)
            matched = [i.matched_text.lower() for i in issues]
            self.assertIn("delve", matched)
            self.assertIn("intricate", matched)
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_cli_strict_and_json_modes(self):
        script_path = tools.resolve_tool_path("humanize_linter.py")

        # 1. Text with AI slop -> exit code 1 with --strict
        res_fail = run_cli_inprocess(
            [sys.executable, str(script_path), "--text", "We leverage AI to optimize everything.", "--strict", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(res_fail.returncode, 1)
        data_fail = json.loads(res_fail.stdout)
        self.assertFalse(data_fail["clean"])
        self.assertGreater(data_fail["issue_count"], 0)

        # 2. Clean text -> exit code 0 with --strict
        res_pass = run_cli_inprocess(
            [sys.executable, str(script_path), "--text", "We use standard tools to improve speed.", "--strict", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(res_pass.returncode, 0)
        data_pass = json.loads(res_pass.stdout)
        self.assertTrue(data_pass["clean"])
        self.assertEqual(data_pass["issue_count"], 0)

    def test_sycophancy_and_filler_detected(self):
        text = "You're absolutely right! I apologize for the confusion. Great question!"
        issues = self.linter.lint_text(text)
        issue_texts = [i.matched_text.lower() for i in issues]
        self.assertIn("you're absolutely right", issue_texts)
        self.assertIn("i apologize for the confusion", issue_texts)
        self.assertIn("great question", issue_texts)

    def test_markdown_links_filenames_and_kebab_slugs_not_flagged(self):
        """Positive, Negative, Boundary & CLI: mask Markdown link targets, filenames, URLs, and multi-segment slugs without hiding real slop."""
        clean_md = (
            "See [skill-ecosystem-comprehensive-audit-2026-11-29.vi.md]"
            "(../../docs/reports/skill-ecosystem-comprehensive-audit-2026-11-29.vi.md), "
            "[agent-orchestration-multi-agent-optimize]"
            "(../../skills/10-agent-orchestration/agent-orchestration-multi-agent-optimize/SKILL.md), "
            "and https://example.com/comprehensive-optimize."
        )
        self.assertEqual(self.linter.lint_text(clean_md), [])
        self.assertEqual(self.linter.lint_text(""), [])
        self.assertEqual(len(self.linter.lint_text("We use game-changing optimize text.")), 2)

        mixed_issues = self.linter.lint_text("See https://example.com/comprehensive then leverage this.")
        self.assertEqual([i.matched_text.lower() for i in mixed_issues], ["leverage"])

        script_path = tools.resolve_tool_path("humanize_linter.py")
        res = run_cli_inprocess(
            [sys.executable, str(script_path), "--text", clean_md, "--strict", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(res.returncode, 0)
        self.assertTrue(json.loads(res.stdout)["clean"])

    def test_m1_no_duplicate_or_colliding_reports(self):
        """Inflected words and overlapping cliches must emit exactly one non-contradictory issue per span."""
        text = "This enhanced system is revolutionizing workflows."
        issues = self.linter.lint_text(text)
        matched = [i.matched_text.lower() for i in issues]
        self.assertEqual(matched.count("enhanced"), 1)
        self.assertEqual(matched.count("revolutionizing"), 1)

        overlap = self.linter.lint_text("This vibrant tapestry is a testament to our work.")
        overlap_texts = [i.matched_text.lower() for i in overlap]
        self.assertIn("vibrant tapestry", overlap_texts)
        self.assertNotIn("vibrant", overlap_texts)
        self.assertNotIn("tapestry", overlap_texts)
        self.assertIn("a testament to", overlap_texts)
        self.assertNotIn("testament", overlap_texts)

    def test_m1_pos_inflections_and_severity_tiers(self):
        """Verbs inflect cleanly, adjectives do not get verb suffixes, and severities classify accurately."""
        verb_issues = self.linter.lint_text("It encompasses checks, established baselines, and underlying rules.")
        matched = [i.matched_text.lower() for i in verb_issues]
        self.assertIn("encompasses", matched)
        self.assertIn("established", matched)
        self.assertIn("underlying", matched)

        # Nonsensical adjective inflection should NOT match
        self.assertEqual(self.linter.lint_text("The team prosed and flexibled yesterday."), [])

        # Technical term 'optimize' is info; 'leverage' is warning; sycophancy is error
        mixed = self.linter.lint_text("Great question! We leverage caching to optimize speed.")
        by_word = {i.matched_text.lower(): i.severity for i in mixed}
        self.assertEqual(by_word["great question"], "error")
        self.assertEqual(by_word["leverage"], "warning")
        self.assertEqual(by_word["optimize"], "info")

    def test_m1_table_semicolons_ignored_and_em_dash_density(self):
        """Semicolons in Markdown tables are skipped; single em-dash is info, dense em-dashes are warning."""
        table = "| Col | Formats |\n| --- | --- |\n| Data | CSV; JSON; YAML |\n"
        self.assertEqual(self.linter.lint_text(table), [])

        single_em = self.linter.lint_text("One pause—only one—here."[:15] + " here.")
        em_issues = [i for i in single_em if i.matched_text == "—"]
        self.assertEqual(len(em_issues), 1)
        self.assertEqual(em_issues[0].severity, "info")

        dense_em = self.linter.lint_text("Fast—reliable—clean.")
        dense_issues = [i for i in dense_em if i.matched_text == "—"]
        self.assertEqual(len(dense_issues), 1)
        self.assertEqual(dense_issues[0].severity, "warning")

    def test_m1_cli_empty_text_and_json_missing_file(self):
        """CLI --text '' must not read stdin; missing --file with --json must output structured JSON error."""
        script_path = tools.resolve_tool_path("humanize_linter.py")
        res_empty = run_cli_inprocess(
            [sys.executable, str(script_path), "--text", "", "--strict", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(res_empty.returncode, 0)
        empty_data = json.loads(res_empty.stdout)
        self.assertEqual(empty_data["source"], "string_input")
        self.assertTrue(empty_data["clean"])

        res_missing = run_cli_inprocess(
            [sys.executable, str(script_path), "--file", "does_not_exist_999.md", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(res_missing.returncode, 2)
        missing_data = json.loads(res_missing.stdout)
        self.assertFalse(missing_data["clean"])
        self.assertIn("error", missing_data)

    def test_m2_structural_and_qa_slop_detected(self):
        """Detect structural AI patterns, dense bold-lead bullet runs, and vague Enterprise QA descriptions."""
        structural_text = (
            "This framework is not just a test runner, it is a quality engine.\n"
            "Let's break this down. Here's why this matters. At its core, it helps.\n"
            "Certainly! Feel free to reach out. Let me know if you'd like changes.\n"
        )
        s_issues = self.linter.lint_text(structural_text)
        s_types = [i for i in s_issues if i.issue_type == "structural"]
        self.assertGreaterEqual(len(s_types), 6)

        bullet_slop = "\n".join(
            f"- **Feature {n}:** Description line {n}." for n in range(1, 6)
        )
        b_issues = self.linter.lint_text(bullet_slop)
        self.assertTrue(any(i.issue_type == "structural" and "bullet" in i.rule_id for i in b_issues))

        # 4 bold-lead bullets should NOT trigger (threshold is >= 5)
        short_bullets = "\n".join(f"- **Item {n}:** Short." for n in range(1, 5))
        self.assertFalse(any(i.issue_type == "structural" for i in self.linter.lint_text(short_bullets)))

        # 3+ rule-of-three triads inside Markdown reference tables must NOT trigger,
        # while 3+ triads in normal prose MUST still trigger.
        table_triads = "\n".join([
            "| Tool | Description |",
            "| :--- | :--- |",
            "| `a.py` | Checks speed, accuracy, and coverage. |",
            "| `b.py` | Audits login, billing, and search. |",
            "| `c.py` | Supports Chrome, Firefox, and Safari. |",
        ])
        self.assertFalse(
            any(i.rule_id.endswith("rule_of_three") for i in self.linter.lint_text(table_triads))
        )
        prose_triads = (
            "The runner checks speed, accuracy, and coverage.\n"
            "The suite audits login, billing, and search.\n"
            "CI runs on Chrome, Firefox, and Safari.\n"
        )
        self.assertTrue(
            any(i.rule_id.endswith("rule_of_three") for i in self.linter.lint_text(prose_triads))
        )

        qa_text = (
            "Verify that the system works properly and handles all edge cases.\n"
            "Ensure appropriate error handling for a seamless user experience across various scenarios.\n"
            "Confirm checkout functions as expected.\n"
        )
        qa_issues = [i for i in self.linter.lint_text(qa_text) if i.issue_type == "qa_slop"]
        self.assertGreaterEqual(len(qa_issues), 5)

    def test_m2_modern_ai_buzzwords_detected(self):
        """All 22 newly added modern AI buzzwords should be detected with clean inflections."""
        modern_words = [
            "seamless", "unparalleled", "groundbreaking", "holistic", "synergy",
            "empower", "elevate", "navigate", "unlock", "harness",
            "tailored", "bespoke", "nuanced", "multifaceted", "resonate",
            "actionable", "paramount", "indispensable", "cornerstone",
            "spearhead", "catalyst", "endeavor",
        ]
        for word in modern_words:
            issues = self.linter.lint_text(f"We built a {word} workflow.")
            self.assertTrue(
                any(i.issue_type == "buzzword" for i in issues),
                f"Expected modern buzzword '{word}' to be detected",
            )

    def test_m2_extract_code_prose_ast_and_self_lint(self):
        """Code files lint extracted docstrings/JSDoc with exact lines; self-lint yields 0 issues."""
        from tools.lint.humanize_linter import extract_code_prose

        py_src = (
            "def optimize_query(items):\n"
            "    \"\"\"Leverage cache to handle requests.\"\"\"\n"
            "    x = 1; return x\n"
        )
        blocks = extract_code_prose(Path("sample.py"), py_src)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0][0], 2)
        py_issues = self.linter.lint_file(Path(__file__))
        self.assertIsInstance(py_issues, list)

        with tempfile.NamedTemporaryFile("w+", delete=False, suffix=".py", encoding="utf-8") as tmp:
            tmp.write(py_src)
            tmp_path = Path(tmp.name)
        try:
            issues = self.linter.lint_file(tmp_path)
            matched = [i.matched_text.lower() for i in issues]
            self.assertIn("leverage", matched)
            self.assertNotIn("optimize", matched)
            self.assertNotIn(";", matched)
            self.assertEqual(issues[0].line_number, 2)
        finally:
            tmp_path.unlink(missing_ok=True)

        ts_src = (
            "const a = 1; // leverage ignored inline code comment\n"
            "/**\n"
            " * Leverage this helper for checks.\n"
            " */\n"
            "export function optimize() { return 1; }\n"
        )
        with tempfile.NamedTemporaryFile("w+", delete=False, suffix=".ts", encoding="utf-8") as tmp_ts:
            tmp_ts.write(ts_src)
            tmp_ts_path = Path(tmp_ts.name)
        try:
            ts_issues = self.linter.lint_file(tmp_ts_path)
            self.assertEqual([i.matched_text.lower() for i in ts_issues], ["leverage"])
            self.assertEqual(ts_issues[0].line_number, 3)
        finally:
            tmp_ts_path.unlink(missing_ok=True)

        self_path = tools.resolve_tool_path("humanize_linter.py")
        self.assertEqual(self.linter.lint_file(self_path), [])

    def test_m2_vietnamese_locale_pack_loading(self):
        """Vietnamese AI-slop pack loads from external JSON via lang='vi' and auto-detection."""
        vi_sample = (
            "Trong b\u1ed1i c\u1ea3nh c\u00f4ng ngh\u1ec7 kh\u00f4ng ng\u1eebng ph\u00e1t tri\u1ec3n, "
            "gi\u1ea3i ph\u00e1p n\u00e0y \u0111\u00f3ng vai tr\u00f2 then ch\u1ed1t "
            "m\u1ed9t c\u00e1ch to\u00e0n di\u1ec7n v\u00e0 li\u1ec1n m\u1ea1ch. "
            "T\u00f3m l\u1ea1i, \u0111\u00e2y l\u00e0 minh ch\u1ee9ng r\u00f5 n\u00e9t."
        )
        vi_linter = HumanizeLinter(lang="vi")
        vi_issues = vi_linter.lint_text(vi_sample)
        self.assertGreaterEqual(len(vi_issues), 3)

        auto_linter = HumanizeLinter(lang="auto")
        self.assertGreaterEqual(len(auto_linter.lint_text(vi_sample)), 3)

        en_linter = HumanizeLinter(lang="en")
        self.assertEqual(en_linter.lint_text(vi_sample), [])

    def test_m3_inline_and_block_suppression(self):
        """Line-scoped ignore and disable/enable block comments suppress matching lines accurately."""
        text = (
            "We leverage this tool. <!-- humanize-ignore -->\n"
            "<!-- humanize-disable -->\n"
            "Vibrant tapestry and delve everywhere.\n"
            "<!-- humanize-enable -->\n"
            "We leverage after re-enable.\n"
        )
        issues = self.linter.lint_text(text)
        self.assertEqual([(i.line_number, i.matched_text.lower()) for i in issues], [(5, "leverage")])

    def test_m3_config_loader_and_allowlist(self):
        """load_humanize_config falls back safely and applies synapse.config.json::humanize allowlist."""
        from tools.lint.humanize_linter import HumanizeConfigDTO, load_humanize_config

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            default_cfg = load_humanize_config(root)
            self.assertIsInstance(default_cfg, HumanizeConfigDTO)
            self.assertEqual(default_cfg.profile, "balanced")

            (root / "synapse.config.json").write_text(
                json.dumps(
                    {
                        "version": "10.5.0",
                        "humanize": {
                            "profile": "high_confidence",
                            "allowlist_words": ["leverage"],
                            "exclude_paths": ["ignored_dir"],
                            "max_em_dashes_per_doc": 6,
                        },
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_humanize_config(root)
            self.assertEqual(cfg.profile, "high_confidence")
            self.assertEqual(cfg.allowlist_words, ("leverage",))
            self.assertEqual(cfg.max_em_dashes_per_doc, 6)

            allow_linter = HumanizeLinter(
                config=HumanizeConfigDTO(allowlist_words=("leverage",), max_em_dashes_per_doc=6)
            )
            self.assertEqual(allow_linter.lint_text("We leverage standard tools."), [])

    def test_m3_directory_scan_and_cli_flags(self):
        """lint_directory and CLI flags (--dir, --min-severity, --lang, --profile) work end to end."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "clean.md").write_text("Simple clear checks.\n", encoding="utf-8")
            (root / "slop.md").write_text("Great question! We optimize queries.\n", encoding="utf-8")
            ignored = root / "ignored_dir"
            ignored.mkdir()
            (ignored / "skip.md").write_text("As an AI language model.\n", encoding="utf-8")

            from tools.lint.humanize_linter import HumanizeConfigDTO

            linter = HumanizeLinter(
                profile="high_confidence",
                config=HumanizeConfigDTO(profile="high_confidence", exclude_paths=("ignored_dir",)),
            )
            report = linter.lint_directory(root)
            self.assertEqual(report.scanned_files, 2)
            self.assertEqual(report.files_with_issues, 1)
            self.assertFalse(report.clean)
            self.assertEqual(report.total_issues, 1)

            script_path = tools.resolve_tool_path("humanize_linter.py")
            res = run_cli_inprocess(
                [
                    sys.executable,
                    str(script_path),
                    "--dir",
                    str(root),
                    "--profile",
                    "high_confidence",
                    "--min-severity",
                    "error",
                    "--lang",
                    "en",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(res.returncode, 0)
            payload = json.loads(res.stdout)
            self.assertEqual(payload["scanned_files"], 3)
            self.assertFalse(payload["clean"])

    def test_m3_high_confidence_zero_false_positives_on_hub_docs(self):
        """high_confidence profile must emit 0 false positives across Hub README, AGENTS, skills, and ADRs."""
        repo_root = Path(__file__).resolve().parent.parent.parent
        linter = HumanizeLinter(profile="high_confidence", lang="en")
        targets = [
            repo_root / "README.en.md",
            repo_root / "AGENTS.md",
            *sorted((repo_root / "skills").rglob("SKILL.md")),
            *sorted((repo_root / "docs" / "adr").glob("*.md")),
        ]
        hits = []
        for target in targets:
            for issue in linter.lint_file(target):
                hits.append((str(target.relative_to(repo_root)), issue.line_number, issue.matched_text))
        self.assertEqual(hits, [], f"Unexpected high_confidence hits on Hub docs: {hits[:10]}")

    def test_m3_backtick_close_and_fence_boundary_guards(self):
        """Cover _find_exact_backtick_close no-match return, mismatched fence marker, and indented closing fence."""
        from tools.lint.humanize_linter import _find_exact_backtick_close

        self.assertEqual(_find_exact_backtick_close("no ticks here", 0, 1, 13), -1)
        self.assertEqual(_find_exact_backtick_close("`", 0, 1, 1), 0)

        mismatched_fence = (
            "```python\n"
            "~~~\n"
            "leverage()\n"
            "   ```\n"
            "We leverage after close.\n"
        )
        issues = self.linter.lint_text(mismatched_fence)
        self.assertEqual([(i.line_number, i.matched_text.lower()) for i in issues], [(5, "leverage")])

    def test_office_docx_xlsx_and_auto_audit_deliverable(self):
        """Extract and lint .docx/.xlsx deliverables (incl. QA slop, Vietnamese, corrupt files, and CLI)."""
        import zipfile
        from tools.lint.humanize_linter import auto_audit_deliverable

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docx_slop = root / "spec.docx"
            with zipfile.ZipFile(docx_slop, "w") as zf:
                zf.writestr(
                    "word/document.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    "<w:body>"
                    "<w:p><w:r><w:t>Verify checkout works properly across various scenarios.</w:t></w:r></w:p>"
                    "<w:p><w:r><w:t>Trong b\u1ed1i c\u1ea3nh c\u00f4ng ngh\u1ec7 kh\u00f4ng ng\u1eebng ph\u00e1t tri\u1ec3n.</w:t></w:r></w:p>"
                    "</w:body></w:document>",
                )
            docx_res = auto_audit_deliverable(docx_slop, min_severity="warning", lang="auto")
            self.assertFalse(docx_res["clean"])
            self.assertGreaterEqual(docx_res["issue_count"], 3)

            docx_clean = root / "clean.docx"
            with zipfile.ZipFile(docx_clean, "w") as zf:
                zf.writestr(
                    "word/document.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    "<w:body><w:p><w:r><w:t>Login redirects to /dashboard with HTTP 200.</w:t></w:r></w:p></w:body></w:document>",
                )
            self.assertTrue(auto_audit_deliverable(docx_clean)["clean"])

            corrupt = root / "broken.docx"
            corrupt.write_bytes(b"not-a-zip")
            self.assertTrue(auto_audit_deliverable(corrupt)["clean"])

            import openpyxl
            xlsx_slop = root / "tcs.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Checkout"
            ws.append(["TC ID", "Title", "Expected Result"])
            ws.append(["TC-01", "Submit order", "System works properly and handles all edge cases."])
            wb.save(xlsx_slop)
            wb.close()

            xlsx_res = auto_audit_deliverable(xlsx_slop, min_severity="warning", lang="auto")
            self.assertFalse(xlsx_res["clean"])
            self.assertGreaterEqual(xlsx_res["issue_count"], 2)

            script_path = tools.resolve_tool_path("humanize_linter.py")
            cli = run_cli_inprocess(
                [sys.executable, str(script_path), "--file", str(xlsx_slop), "--strict", "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(cli.returncode, 1)
            self.assertFalse(json.loads(cli.stdout)["clean"])

    def test_vietnamese_deep_support_nfc_qa_structural_pileup_dedup_and_cli(self):
        """Comprehensive VI support: NFD->NFC, QA slop, structural, bullets, pileup, dedup, Vietlish, CLI."""
        import unicodedata

        vi_nfc = (
            "Trong b\u1ed1i c\u1ea3nh c\u00f4ng ngh\u1ec7 kh\u00f4ng ng\u1eebng ph\u00e1t tri\u1ec3n, "
            "gi\u1ea3i ph\u00e1p n\u00e0y kh\u00f4ng ch\u1ec9 nhanh, m\u00e0 c\u00f2n b\u1ec1n v\u1eefng.\n"
            "H\u1ec7 th\u1ed1ng ho\u1ea1t \u0111\u1ed9ng \u0111\u00fang nh\u01b0 mong \u0111\u1ee3i v\u00e0 "
            "hi\u1ec3n th\u1ecb th\u00f4ng b\u00e1o l\u1ed7i ph\u00f9 h\u1ee3p, t\u00f9y backend.\n"
            "Giao di\u1ec7n \u0111\u1eb9p v\u00e0 t\u1ed1c \u0111\u1ed9 nhanh.\n"
            "H\u01a1n n\u1eefa, n\u00f3 \u1ed5n. H\u01a1n n\u1eefa, n\u00f3 g\u1ecdn. H\u01a1n n\u1eefa, n\u00f3 r\u00f5.\n"
        )
        vi_nfd = unicodedata.normalize("NFD", vi_nfc)
        vi_linter = HumanizeLinter(lang="vi", check_pileup=True)
        issues = vi_linter.lint_text(vi_nfd, min_severity="warning")
        types = {i.issue_type for i in issues}
        self.assertIn("cliche", types)
        self.assertIn("structural", types)
        self.assertIn("qa_slop", types)
        self.assertIn("pileup", types)
        self.assertGreaterEqual(len([i for i in issues if i.issue_type == "qa_slop"]), 4)

        # Span deduplication: 'mot cach toan dien va lien mach' must emit 1 issue, not 3
        dedup_sample = "H\u1ec7 th\u1ed1ng ki\u1ec3m tra m\u1ed9t c\u00e1ch to\u00e0n di\u1ec7n v\u00e0 li\u1ec1n m\u1ea1ch."
        dedup_issues = vi_linter.lint_text(dedup_sample)
        self.assertEqual(len(dedup_issues), 1)
        self.assertEqual(dedup_issues[0].issue_type, "cliche")

        # Pure VI bold-lead bullet run >= 5
        vi_bullets = "\n".join(f"- **T\u00ednh n\u0103ng {n}:** M\u00f4 t\u1ea3 ng\u1eafn." for n in range(1, 6))
        bullet_issues = vi_linter.lint_text(vi_bullets, min_severity="warning")
        self.assertTrue(any(i.rule_id == "vi.structural.bold_bullet_run" for i in bullet_issues))

        # Mixed Vietlish (EN + VI) under lang='auto'
        vietlish = "Great question! Ch\u00fang ta h\u00e3y c\u00f9ng kh\u00e1m ph\u00e1 v\u00e0 leverage c\u00f4ng c\u1ee5."
        auto_issues = HumanizeLinter(lang="auto").lint_text(vietlish)
        rule_ids = {i.rule_id for i in auto_issues}
        self.assertTrue(any(r.startswith("vi.") for r in rule_ids))
        self.assertTrue(any(r.startswith("buzzword.") or r.startswith("cliche.") for r in rule_ids))

        # Localized Vietnamese CLI output
        script_path = tools.resolve_tool_path("humanize_linter.py")
        cli_vi = run_cli_inprocess(
            [sys.executable, str(script_path), "--text", dedup_sample, "--lang", "vi"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(cli_vi.returncode, 0)
        self.assertIn("Ph\u00e1t hi\u1ec7n", cli_vi.stdout)

        # High-confidence zero false positives across all repo Vietnamese docs
        repo_root = Path(__file__).resolve().parent.parent.parent
        hc_linter = HumanizeLinter(profile="high_confidence", lang="auto")
        vi_docs = [
            repo_root / "README.md",
            repo_root / "docs" / "CLI_REFERENCE.md",
            *sorted((repo_root / "docs").rglob("*.vi.md")),
            *sorted((repo_root / "website" / "i18n").rglob("*.md")),
        ]
        fp_hits = []
        for doc in vi_docs:
            if not doc.is_file():
                continue
            for iss in hc_linter.lint_file(doc):
                fp_hits.append((str(doc.relative_to(repo_root)), iss.line_number, iss.matched_text, iss.rule_id))
        self.assertEqual(fp_hits, [], f"Unexpected high_confidence VI hits: {fp_hits[:10]}")

    def test_10_of_10_normalization_emphasis_triads_fixes_score_and_formats(self):
        """Cover smart quotes, NBSP, bold/italic splitting, triads, prev-line ignore, CSV/feature, score, and --fix."""
        from tools.lint.humanize_linter import apply_safe_fixes, compute_humanize_score

        # Smart quotes + NBSP + emphasis splitting (EN & VI)
        evasion = (
            "You\u2019re absolutely right! Let\u2019s break this down.\n"
            "This\u00a0is\u00a0a\u00a0**vibrant**\u00a0_tapestry_.\n"
            "Verify **works** *properly* and no errors occur.\n"
            "H\u1ec7\u00a0th\u1ed1ng **ho\u1ea1t \u0111\u1ed9ng \u0111\u00fang** nh\u01b0 mong \u0111\u1ee3i. "
            "Kh\u00f4ng th\u1ec3 kh\u00f4ng k\u1ec3 \u0111\u1ebfn t\u1ea7m quan tr\u1ecdng c\u1ee7a vi\u1ec7c n\u00e0y.\n"
        )
        ev_issues = self.linter.lint_text(evasion, min_severity="warning")
        ev_rules = {i.rule_id for i in ev_issues}
        self.assertTrue(any(r.startswith("cliche.") for r in ev_rules))
        self.assertIn("structural.chatbot_framing", ev_rules)
        self.assertIn("qa_slop.works_properly", ev_rules)
        self.assertIn("qa_slop.no_errors_occur", ev_rules)
        self.assertIn("vi.qa.he_thong_hoat_dong_dung", ev_rules)
        self.assertIn("vi.cliche.khong_the_khong_ke_den", ev_rules)

        # Rule-of-three triads (EN)
        triads = (
            "It improves speed, security, and clarity.\n"
            "It enables testing, tracking, and reporting.\n"
            "It supports teams, releases, and pipelines.\n"
        )
        t_issues = self.linter.lint_text(triads, min_severity="warning")
        self.assertTrue(any(i.rule_id == "structural.rule_of_three" for i in t_issues))

        # Previous-line standalone ignore & ignore-next-line
        ignored = (
            "<!-- humanize-ignore -->\n"
            "We leverage this tool.\n"
            "<!-- humanize-ignore-next-line -->\n"
            "Vibrant tapestry here.\n"
            "Clean line.\n"
        )
        self.assertEqual(self.linter.lint_text(ignored), [])

        # Markdown table em-dash placeholder ignored; doc-level overuse reports ONE summary issue
        self.assertEqual(self.linter.lint_text("| Col | Val |\n| --- | --- |\n| A | \u2014 |\n"), [])
        em_doc = "\n".join(f"Line {n}\u2014note." for n in range(1, 10))
        em_warns = self.linter.lint_text(em_doc, min_severity="warning")
        self.assertEqual([i.rule_id for i in em_warns], ["punctuation.em_dash_overuse"])

        # Score and grade calculation
        self.assertEqual(compute_humanize_score([]), (100.0, "A"))
        score, grade = compute_humanize_score(ev_issues)
        self.assertLess(score, 80.0)
        self.assertIn(grade, ("C", "D", "F"))

        # Safe --fix preserves code fences, backticks, and ignored lines, and fixes capitalization
        raw_md = (
            "Leverage this helper and t\u1eadn d\u1ee5ng t\u1ed1i \u0111a cache.\n"
            "```python\nleverage()\n```\n"
            "Keep `utilize()` literal.\n"
            "<!-- humanize-ignore -->\n"
            "We leverage here.\n"
        )
        fixed, count = apply_safe_fixes(raw_md, lang="auto")
        self.assertEqual(count, 2)
        self.assertIn("Use this helper", fixed)
        self.assertIn("d\u00f9ng cache", fixed)
        self.assertIn("```python\nleverage()\n```", fixed)
        self.assertIn("`utilize()`", fixed)
        self.assertIn("We leverage here.", fixed)

        # CSV, .feature, and Office doc-wide pileup + CLI --dry-run / --fix
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            csv_path = root / "cases.csv"
            csv_path.write_text(
                "TC ID,Expected\n"
                "TC-01,It is crucial. Crucial step. Crucial check.\n"
                "TC-02,Everything is correct and user-friendly.\n",
                encoding="utf-8",
            )
            csv_issues = self.linter.lint_file(csv_path, min_severity="warning")
            csv_rules = {i.rule_id for i in csv_issues}
            self.assertIn("pileup.crucial", csv_rules)
            self.assertIn("qa_slop.everything_correct", csv_rules)
            self.assertIn("qa_slop.user_friendly", csv_rules)

            feat_path = root / "login.feature"
            feat_path.write_text(
                "Feature: Login\n  Scenario: Check UI looks good and works as intended\n",
                encoding="utf-8",
            )
            feat_rules = {i.rule_id for i in self.linter.lint_file(feat_path, min_severity="warning")}
            self.assertIn("qa_slop.looks_good", feat_rules)
            self.assertIn("qa_slop.works_as_intended", feat_rules)

            md_path = root / "note.md"
            md_path.write_text("We leverage tools.\n", encoding="utf-8")
            script_path = tools.resolve_tool_path("humanize_linter.py")
            dry = run_cli_inprocess(
                [sys.executable, str(script_path), "--file", str(md_path), "--dry-run", "--json"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(dry.returncode, 0)
            self.assertEqual(json.loads(dry.stdout)["replacements"], 1)
            self.assertEqual(md_path.read_text(encoding="utf-8"), "We leverage tools.\n")

            apply_res = run_cli_inprocess(
                [sys.executable, str(script_path), "--file", str(md_path), "--fix", "--json"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(apply_res.returncode, 0)
            self.assertEqual(json.loads(apply_res.stdout)["replacements"], 1)
            self.assertEqual(md_path.read_text(encoding="utf-8"), "We use tools.\n")

    def test_chat_reply_anti_ai_slop_en_and_vi(self):
        """Chat-reply sycophancy, openers, and closers are caught at error severity in both EN and VI."""
        en_chat = (
            "Great point! Good catch! Thanks for clarifying. That makes total sense. "
            "I'd be happy to help. Happy to help! Hope this clarifies. Please let me know if you need edits."
        )
        en_errors = [i for i in self.linter.lint_text(en_chat, min_severity="error") if i.severity == "error"]
        self.assertGreaterEqual(len(en_errors), 7)

        vi_chat = (
            "Tuy\u1ec7t v\u1eddi! T\u00f4i hi\u1ec3u y\u00eau c\u1ea7u c\u1ee7a b\u1ea1n. "
            "C\u1ea3m \u01a1n b\u1ea1n \u0111\u00e3 chia s\u1ebb. "
            "R\u1ea5t vui \u0111\u01b0\u1ee3c h\u1ed7 tr\u1ee3 b\u1ea1n. "
            "T\u00f4i r\u1ea5t s\u1eb5n l\u00f2ng gi\u00fap b\u1ea1n. "
            "N\u1ebfu c\u1ea7n th\u00eam b\u1ea5t k\u1ef3 h\u1ed7 tr\u1ee3 n\u00e0o. "
            "Hy v\u1ecdng b\u1ea1n h\u00e0i l\u00f2ng. Ch\u00fac b\u1ea1n th\u00e0nh c\u00f4ng!"
        )
        vi_errors = [i for i in self.linter.lint_text(vi_chat, min_severity="error") if i.severity == "error"]
        self.assertGreaterEqual(len(vi_errors), 7)

    def test_vietnamese_tone_placement_invariance_and_fix_preservation(self):
        """Old- and new-style Vietnamese tone placement (oa/oe/uy, incl. ALL-CAPS) match identically."""
        pairs = [
            ("Tùy backend xử lý.", "Tuỳ backend xử lý.", "vi.qa.tuy_backend"),
            ("TUỲ BACKEND xử lý.", "TÙY BACKEND xử lý.", "vi.qa.tuy_backend"),
            ("Tối ưu hóa vượt trội.", "Tối ưu hoá vượt trội.", "vi.buzzword.toi_uu_vuot_troi"),
            ("Đây là chìa khóa thành công.", "Đây là chìa khoá thành công.", "vi.cliche.chia_khoa_thanh_cong"),
        ]
        for old_text, new_text, expected_rule in pairs:
            old_rules = {i.rule_id for i in self.linter.lint_text(old_text)}
            new_rules = {i.rule_id for i in self.linter.lint_text(new_text)}
            self.assertIn(expected_rule, old_rules)
            self.assertIn(expected_rule, new_rules)

        # Matched text preserves user's exact original spelling while --fix leaves untouched tone styles intact
        from tools.lint.humanize_linter import apply_safe_fixes
        old_hit = [i for i in self.linter.lint_text("Tuỳ backend xử lý.") if i.rule_id == "vi.qa.tuy_backend"]
        self.assertEqual(old_hit[0].matched_text, "Tuỳ backend")
        fixed, count = apply_safe_fixes("Hòa giải ổn định. Tận dụng tối đa cache.", lang="vi")
        self.assertEqual(count, 1)
        self.assertIn("Hòa giải ổn định.", fixed)
        self.assertIn("Dùng cache.", fixed)

    def test_reader_docs_profile_and_surface_report_four_scenarios(self):
        """M1 4-scenario test: reader-docs catches EN hype, VI calques, heading emojis, and fails closed."""
        from tools.lint.humanize_linter import (
            ReaderAuditOptionsDTO,
            ReaderSurfaceReportDTO,
            lint_reader_surface,
        )

        opts = ReaderAuditOptionsDTO(
            profile="reader-docs",
            include_vi_calques=True,
            flag_heading_emojis=True,
            max_semicolons_per_doc=0,
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1. Positive: plain reader-facing doc passes cleanly
            clean_doc = root / "clean.md"
            clean_doc.write_text("# Setup Guide\n\nRun pytest to check the API contract.\n", encoding="utf-8")
            clean_res = lint_reader_surface(str(clean_doc), opts)
            self.assertIsInstance(clean_res, ReaderSurfaceReportDTO)
            self.assertTrue(clean_res.passed)
            self.assertEqual(clean_res.issue_count, 0)

            # 2. Negative: EN hype, VI calques, heading emoji
            slop_doc = root / "slop.md"
            slop_doc.write_text(
                "## \U0001f680 Overview\n\n"
                "An enterprise-grade sentinel for autonomous QA.\n"
                "C\u01a1 ch\u1ebf th\u1ea5t b\u1ea1i \u0111\u00f3ng v\u00e0 ngu\u1ed3n ch\u00e2n l\u00fd duy nh\u1ea5t.\n",
                encoding="utf-8",
            )
            slop_res = lint_reader_surface(str(slop_doc), opts)
            self.assertFalse(slop_res.passed)
            self.assertGreaterEqual(slop_res.issues_by_category.get("hype", 0), 3)
            self.assertGreaterEqual(slop_res.issues_by_category.get("calque", 0), 2)
            self.assertGreaterEqual(slop_res.issues_by_category.get("punctuation", 0), 1)

            # Missing file & directory fail closed
            with self.assertRaises(FileNotFoundError):
                lint_reader_surface(str(root / "missing.md"), opts)
            with self.assertRaises(FileNotFoundError):
                lint_reader_surface(str(root), opts)

            # 3. Boundary: masked code, URLs, slugs, and --profile enterprise CLI literal pass
            boundary_doc = root / "boundary.md"
            boundary_doc.write_text(
                "# CLI Flags\n\n"
                "Pass --profile enterprise for strict checks.\n"
                "Use `enterprise-sentinel-mode` or https://example.com/autonomous.\n"
                "```bash\nagent-qa --profile enterprise\n```\n",
                encoding="utf-8",
            )
            boundary_res = lint_reader_surface(str(boundary_doc), opts)
            self.assertTrue(boundary_res.passed, f"Unexpected issues: {boundary_res}")

            # 4. CLI contract: --profile reader-docs --strict --json
            script_path = tools.resolve_tool_path("humanize_linter.py")
            cli_slop = run_cli_inprocess(
                [sys.executable, str(script_path), "--file", str(slop_doc), "--profile", "reader-docs", "--strict", "--json"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(cli_slop.returncode, 1)
            self.assertFalse(json.loads(cli_slop.stdout)["clean"])
            cli_clean = run_cli_inprocess(
                [sys.executable, str(script_path), "--file", str(clean_doc), "--profile", "reader-docs", "--strict", "--json"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(cli_clean.returncode, 0)
            self.assertTrue(json.loads(cli_clean.stdout)["clean"])

    def test_vietnamese_v21_modern_slop_span_fix_precision_and_cli_four_scenarios(self):
        """4-scenario battery for VI v2.1: modern AI slop, adjacent spans, safe --fix punctuation, precision, CLI."""
        from tools.lint.humanize_linter import apply_safe_fixes, format_cli_report

        # 1. Positive: modern 2025-2026 VI chatbot, translationese calques, subtle QA slop, nominalization, repetitive openers
        modern_chat = (
            "R\u1ea5t hay! M\u00ecnh hi\u1ec3u \u00fd b\u1ea1n r\u1ed3i. "
            "Nh\u1eadn x\u00e9t c\u1ee7a b\u1ea1n r\u1ea5t s\u1eafc s\u1ea3o v\u00e0 \u0111\u00fang tr\u1ecdng t\u00e2m. "
            "D\u01b0\u1edbi \u0111\u00e2y l\u00e0 b\u1ea3n t\u1ed5ng h\u1ee3p chi ti\u1ebft \u0111\u1ec3 b\u1ea1n d\u1ec5 theo d\u00f5i. "
            "N\u1ebfu b\u1ea1n mu\u1ed1n m\u00ecnh ch\u1ec9nh th\u00eam ph\u1ea7n n\u00e0o th\u00ec c\u1ee9 b\u00e1o nh\u00e9!"
        )
        chat_issues = self.linter.lint_text(modern_chat, min_severity="error")
        self.assertGreaterEqual(len(chat_issues), 4)

        translationese = (
            "Gi\u1ea3i ph\u00e1p n\u00e0y trao quy\u1ec1n cho \u0111\u1ed9i ng\u0169 QA \u0111i\u1ec1u h\u01b0\u1edbng s\u1ef1 ph\u1ee9c t\u1ea1p, "
            "m\u1edf kh\u00f3a ti\u1ec1m n\u0103ng t\u1ef1 \u0111\u1ed9ng h\u00f3a, v\u00e0 c\u1ee7ng c\u1ed1 n\u1ec1n t\u1ea3ng m\u1ed9t c\u00e1ch b\u1ec1n v\u1eefng. "
            "Kh\u00f4ng ch\u1ec9 gi\u00fap ti\u1ebft ki\u1ec7m th\u1eddi gian, n\u00f3 c\u00f2n n\u00e2ng cao ch\u1ea5t l\u01b0\u1ee3ng."
        )
        tr_issues = self.linter.lint_text(translationese, min_severity="warning")
        self.assertGreaterEqual(len(tr_issues), 5)

        subtle_qa = (
            "M\u00e0n h\u00ecnh hi\u1ec3n th\u1ecb \u0111\u1ea7y \u0111\u1ee7 th\u00f4ng tin ch\u00ednh x\u00e1c, "
            "c\u00e1c n\u00fat b\u1ea5m ho\u1ea1t \u0111\u1ed9ng t\u1ed1t v\u00e0 d\u1eef li\u1ec7u \u0111\u01b0\u1ee3c l\u01b0u \u0111\u00fang v\u00e0o database. "
            "Th\u1ef1c hi\u1ec7n vi\u1ec7c ti\u1ebfn h\u00e0nh ki\u1ec3m tra lu\u1ed3ng."
        )
        qa_issues = self.linter.lint_text(subtle_qa, min_severity="warning")
        self.assertGreaterEqual(len(qa_issues), 4)

        repetitive_vi = (
            "H\u1ec7 th\u1ed1ng ki\u1ec3m tra m\u00e3 token.\n"
            "H\u1ec7 th\u1ed1ng ghi log s\u1ef1 ki\u1ec7n.\n"
            "H\u1ec7 th\u1ed1ng g\u1eedi c\u1ea3nh b\u00e1o qua webhook.\n"
            "H\u1ec7 th\u1ed1ng tr\u1ea3 m\u00e3 HTTP 200.\n"
        )
        rep_rules = {i.rule_id for i in self.linter.lint_text(repetitive_vi, min_severity="warning")}
        self.assertIn("vi.structural.repetitive_openers", rep_rules)

        unaccented = "Chac chan roi! Ban hoan toan dung. He thong hoat dong binh thuong va khong xay ra loi nao."
        self.assertGreaterEqual(len(self.linter.lint_text(unaccented, min_severity="warning")), 3)

        # 2. Boundary: adjacent sentence-boundary errors must NOT swallow each other or include leading '! '
        adjacent = "Ch\u1eafc ch\u1eafn r\u1ed3i! \u0110\u00e2y l\u00e0 m\u1ed9t c\u00e2u h\u1ecfi r\u1ea5t hay."
        adj_issues = self.linter.lint_text(adjacent, min_severity="error")
        adj_rules = [i.rule_id for i in adj_issues]
        self.assertIn("vi.chatbot.chac_chan_roi", adj_rules)
        self.assertIn("vi.chatbot.cau_hoi_hay", adj_rules)
        for iss in adj_issues:
            self.assertFalse(iss.matched_text.startswith("!"), f"Leading punctuation leaked: {iss.matched_text!r}")

        # 3. Boundary: safe --fix with empty deletion must remove orphan punctuation and re-capitalize
        fixed_comma, c1 = apply_safe_fixes("Kh\u00f4ng \u0111\u1ec3 b\u1ea1n ch\u1edd l\u00e2u, ch\u00fang ta b\u1eaft \u0111\u1ea7u ngay.", lang="auto")
        self.assertEqual(c1, 1)
        self.assertEqual(fixed_comma, "Ch\u00fang ta b\u1eaft \u0111\u1ea7u ngay.")

        fixed_bang, c2 = apply_safe_fixes("Kh\u00f4ng \u0111\u1ec3 b\u1ea1n ch\u1edd l\u00e2u! H\u00e3y xem b\u1ea3ng b\u00ean d\u01b0\u1edbi.", lang="auto")
        self.assertEqual(c2, 1)
        self.assertEqual(fixed_bang, "H\u00e3y xem b\u1ea3ng b\u00ean d\u01b0\u1edbi.")

        fixed_second, c3 = apply_safe_fixes("Xong r\u1ed3i. Kh\u00f4ng \u0111\u1ec3 b\u1ea1n ch\u1edd l\u00e2u, ch\u00fang ta ch\u1ea1y.", lang="auto")
        self.assertEqual(c3, 1)
        self.assertEqual(fixed_second, "Xong r\u1ed3i. Ch\u00fang ta ch\u1ea1y.")

        fixed_mid, c4 = apply_safe_fixes("N\u00e0o kh\u00f4ng \u0111\u1ec3 b\u1ea1n ch\u1edd l\u00e2u ch\u00fang ta ch\u1ea1y.", lang="auto")
        self.assertEqual(c4, 1)
        self.assertEqual(fixed_mid, "N\u00e0o ch\u00fang ta ch\u1ea1y.")

        fixed_tail, c5 = apply_safe_fixes("Ch\u1ea1y ngay kh\u00f4ng \u0111\u1ec3 b\u1ea1n ch\u1edd l\u00e2u", lang="auto")
        self.assertEqual(c5, 1)
        self.assertEqual(fixed_tail, "Ch\u1ea1y ngay")

        # 4. Negative (Precision): natural technical Vietnamese with concrete metrics/env vars stays clean
        natural_vi = (
            "B\u1ea3n v\u00e1 n\u00e0y kh\u00f4ng ch\u1ec9 s\u1eeda l\u1ed7i tr\u00e0n b\u1ed9 nh\u1edb \u1edf worker, "
            "m\u00e0 c\u00f2n r\u00fat ng\u1eafn th\u1eddi gian ch\u1ea1y test t\u1eeb 42 gi\u00e2y xu\u1ed1ng 18 gi\u00e2y.\n"
            "Timeout m\u1eb7c \u0111\u1ecbnh l\u00e0 30 gi\u00e2y, t\u00f9y thu\u1ed9c v\u00e0o c\u1ea5u h\u00ecnh bi\u1ebfn m\u00f4i tr\u01b0\u1eddng SYNAPSE_TIMEOUT.\n"
        )
        self.assertEqual(self.linter.lint_text(natural_vi, min_severity="warning"), [])

        # 5. CLI & Localization contract: pure VI doc under lang='auto' emits accented VI messages & exact L1 excerpt
        vi_bullets_triads = (
            "- **B\u01b0\u1edbc 1:** Ki\u1ec3m tra m\u00e3 l\u1ed7i, d\u1eef li\u1ec7u v\u00e0 tr\u1ea1ng th\u00e1i.\n"
            "- **B\u01b0\u1edbc 2:** X\u00e1c minh nh\u1eadt k\u00fd, c\u1ea3nh b\u00e1o v\u00e0 ph\u1ea3n h\u1ed3i.\n"
            "- **B\u01b0\u1edbc 3:** \u0110\u1ed1i chi\u1ebfu b\u1ea3ng gi\u00e1, thu\u1ebf ph\u00ed v\u00e0 t\u1ed5ng ti\u1ec1n.\n"
            "- **B\u01b0\u1edbc 4:** X\u00e1c nh\u1eadn k\u1ebft qu\u1ea3.\n"
            "- **B\u01b0\u1edbc 5:** L\u01b0u b\u00e1o c\u00e1o.\n"
        )
        vi_auto_issues = self.linter.lint_text(vi_bullets_triads, min_severity="warning")
        bullet_issue = next(i for i in vi_auto_issues if "bold_bullet_run" in i.rule_id)
        self.assertEqual(bullet_issue.line_number, 1)
        self.assertIn("B\u01b0\u1edbc 1", bullet_issue.context)
        triad_issue = next(i for i in vi_auto_issues if "rule_of_three" in i.rule_id)
        self.assertIn("thay \u0111\u1ed5i", triad_issue.suggestion.lower())
        report_str = format_cli_report(vi_auto_issues, "sample.vi.md", lang="auto")
        self.assertIn("Ph\u00e1t hi\u1ec7n", report_str)

    def test_vietnamese_v22_blind_spots_four_scenarios(self):
        """4-scenario v2.2 battery: colon-outside bold bullets, inline paragraph openers, comma chatbot, hedging, calques, wrapped lines."""
        # 1. Positive: colon outside bold (**Label**:) and em-dash (**Label** —) bullet runs
        bullets_colon_outside = "\n".join([
            "- **T\u1ed1c \u0111\u1ed9**: Ch\u1ea1y 120ms.",
            "- **B\u1ea3o m\u1eadt**: Kh\u00f3a XSS.",
            "- **\u1ed4n \u0111\u1ecbnh**: Kh\u00f4ng r\u00f2 r\u1ec9 RAM.",
            "- **M\u1edf r\u1ed9ng**: H\u1ed7 tr\u1ee3 4 worker.",
            "- **Chi ph\u00ed**: Gi\u1ea3m 20% CPU.",
        ])
        b_rules = {i.rule_id for i in self.linter.lint_text(bullets_colon_outside, min_severity="warning")}
        self.assertIn("vi.structural.bold_bullet_run", b_rules)

        # 2. Positive: same-paragraph repetitive sentence openers (no newlines)
        same_para = (
            "H\u1ec7 th\u1ed1ng ki\u1ec3m tra token. "
            "H\u1ec7 th\u1ed1ng ghi nh\u1eadt k\u00fd. "
            "H\u1ec7 th\u1ed1ng g\u1eedi c\u1ea3nh b\u00e1o. "
            "H\u1ec7 th\u1ed1ng tr\u1ea3 m\u00e3 200."
        )
        p_rules = {i.rule_id for i in self.linter.lint_text(same_para, min_severity="warning")}
        self.assertIn("vi.structural.repetitive_openers", p_rules)

        # 3. Positive: soft comma chatbot, hedging cluster (>=3 in one sentence), promoted calques in balanced, wrapped line phrase
        soft_chat = (
            "Tuy\u1ec7t v\u1eddi, m\u00ecnh \u0111\u00e3 c\u1eadp nh\u1eadt xong cho b\u1ea1n. "
            "Hy v\u1ecdng n\u00f3 \u0111\u00e1p \u1ee9ng \u0111\u00fang \u00fd b\u1ea1n nh\u00e9."
        )
        self.assertGreaterEqual(len(self.linter.lint_text(soft_chat, min_severity="error")), 2)

        hedging = (
            "C\u00f3 v\u1ebb nh\u01b0 l\u1ed7i c\u00f3 th\u1ec3 xu\u1ea5t ph\u00e1t t\u1eeb cache, "
            "c\u00f3 kh\u1ea3 n\u0103ng li\u00ean quan \u0111\u1ebfn Redis, "
            "d\u01b0\u1eddng nh\u01b0 x\u1ea3y ra khi t\u1ea3i cao."
        )
        h_rules = {i.rule_id for i in self.linter.lint_text(hedging, min_severity="warning")}
        self.assertIn("vi.structural.hedging_cluster", h_rules)

        balanced_calque = "C\u01a1 ch\u1ebf th\u1ea5t b\u1ea1i \u0111\u00f3ng l\u00e0 ngu\u1ed3n ch\u00e2n l\u00fd duy nh\u1ea5t cho b\u01b0\u1edbc ti\u1ebfn h\u00f3a kh\u00f4."
        self.assertEqual(len(self.linter.lint_text(balanced_calque, min_severity="warning")), 3)

        wrapped_para = "Gi\u1ea3i ph\u00e1p n\u00e0y trao quy\u1ec1n\ncho \u0111\u1ed9i ng\u0169 QA ki\u1ec3m tra API."
        w_issues = self.linter.lint_text(wrapped_para, min_severity="warning")
        self.assertTrue(any(i.rule_id == "vi.calque.trao_quyen" and i.line_number == 1 for i in w_issues))

        # 4. Negative & Boundary: single hedging word, bold without colon/dash, short paragraph stay clean
        clean_vi = (
            "L\u1ed7i c\u00f3 th\u1ec3 x\u1ea3y ra khi Redis h\u1ebft b\u1ed9 nh\u1edb.\n"
            "- **M\u1ee5c 1** kh\u00f4ng c\u00f3 d\u1ea5u hai ch\u1ea5m.\n"
            "- **M\u1ee5c 2** kh\u00f4ng c\u00f3 d\u1ea5u hai ch\u1ea5m.\n"
            "- **M\u1ee5c 3** kh\u00f4ng c\u00f3 d\u1ea5u hai ch\u1ea5m.\n"
            "- **M\u1ee5c 4** kh\u00f4ng c\u00f3 d\u1ea5u hai ch\u1ea5m.\n"
            "- **M\u1ee5c 5** kh\u00f4ng c\u00f3 d\u1ea5u hai ch\u1ea5m.\n"
        )
        self.assertEqual(self.linter.lint_text(clean_vi, min_severity="warning"), [])


if __name__ == "__main__":
    unittest.main()
