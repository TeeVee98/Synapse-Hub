#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import pytest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import List
from unittest.mock import patch

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TOOLS_DIR = os.path.join(os.path.dirname(os.path.dirname(SCRIPT_DIR)), "tools")
sys.path.insert(0, TOOLS_DIR)

import senior_code_review
from senior_code_review import parse_diff, analyze_diff, format_report, run_review
from tools.lint.output_diff_sentinel import OutputDiffSentinel
from tools.ai.cove_verifier import ChainOfVerificationEngine


class TestSeniorCodeReview(unittest.TestCase):

    def setUp(self):
        repo = tempfile.TemporaryDirectory(prefix="synapse_review_")
        self.addCleanup(repo.cleanup)
        self.repo_dir = repo.name
        subprocess.run(["git", "init", "-q", self.repo_dir], capture_output=True, check=True)
        subprocess.run(
            ["git", "-C", self.repo_dir, "-c", "user.name=QA", "-c", "user.email=qa@example.test",
             "commit", "--allow-empty", "-qm", "review fixture"],
            capture_output=True, check=True,
        )

    def test_parse_diff_added_lines(self):
        sample_diff = """diff --git a/src/app.py b/src/app.py
--- a/src/app.py
+++ b/src/app.py
@@ -10,2 +10,4 @@
 def handle():
+    token = "secret_12345678"
+    Thread.sleep(5000)
     return True
"""
        files = parse_diff(sample_diff)
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0]["path"], "src/app.py")
        self.assertEqual(len(files[0]["added_lines"]), 2)

    def test_analyze_diff_catches_secret_and_sleep(self):
        sample_diff = """diff --git a/src/auth.py b/src/auth.py
--- a/src/auth.py
+++ b/src/auth.py
@@ -1,1 +1,4 @@
+api_key = "my_secret_token_abcdef123"
+time.sleep(5000)
+try:
+    pass
+except Exception: pass
"""
        files = parse_diff(sample_diff)
        findings, cuttable = analyze_diff(files, ".")
        severities = [f.severity for f in findings]
        self.assertIn("Must fix", severities)
        self.assertIn("Should fix", severities)

    def test_analyze_diff_catches_raw_settimeout_in_tests(self):
        sample_diff = """diff --git a/tests/test_flow.spec.ts b/tests/test_flow.spec.ts
--- a/tests/test_flow.spec.ts
+++ b/tests/test_flow.spec.ts
@@ -1,1 +1,3 @@
+test("flaky test", async () => {
+  setTimeout(() => {}, 2000);
+});
"""
        files = parse_diff(sample_diff)
        findings, _ = analyze_diff(files, ".")
        titles = [f.title for f in findings]
        self.assertTrue(any("setTimeout" in t for t in titles))

    def test_format_report_clean(self):
        report = format_report([], [], 0)
        self.assertIn("No changes found", report)

    def test_output_md_export(self):
        import tempfile
        from pathlib import Path
        from senior_code_review import run_review

        with tempfile.TemporaryDirectory() as tmp_dir:
            out_file = Path(tmp_dir) / "test_report.md"
            exit_code = run_review(self.repo_dir, target="uncommitted", as_json=False, output_md=str(out_file))
            self.assertIn(exit_code, [0, 1])
            self.assertTrue(out_file.exists())
            content = out_file.read_text(encoding="utf-8")
            self.assertIn("Senior Developer Quality & Lean Code Review", content)

    def test_git_diff_failure_returns_error_exit_code(self):
        # Non-existent branch/ref should fail git diff and return 2
        exit_code = run_review(self.repo_dir, target="non_existent_branch_deadbeef_xyz", as_json=True)
        self.assertEqual(exit_code, 2)

    def test_run_review_json_surfaces_diff_bloat_without_breaking_json_or_exit_code(self):
        sample_diff = """diff --git a/src/clean.py b/src/clean.py
--- a/src/clean.py
+++ b/src/clean.py
@@ -1,1 +1,2 @@
+def ok():
+    return 1
"""
        violations = [{
            "file": "src/clean.py",
            "total_lines": 120,
            "added": 100,
            "deleted": 100,
            "issue": "MONOLITHIC_FULL_REWRITE: Entire file deleted and rewritten instead of targeted Search/Replace!"
        }]
        buf = io.StringIO()
        with patch.object(senior_code_review, "get_git_diff", return_value=sample_diff), \
             patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(False, violations)) as mock_audit, \
             redirect_stdout(buf):
            exit_code = run_review(self.repo_dir, target="uncommitted", as_json=True)

        mock_audit.assert_called_once()
        self.assertEqual(exit_code, 0)
        parsed = json.loads(buf.getvalue())
        self.assertFalse(parsed["diff_bloat_passed"])
        self.assertEqual(parsed["diff_bloat_warnings"], 1)
        self.assertEqual(len(parsed["diff_bloat_violations"]), 1)
        self.assertEqual(parsed["diff_bloat_violations"][0]["file"], "src/clean.py")

    def test_run_review_must_fix_exit_code_preserved_with_clean_diff_audit(self):
        sample_diff = """diff --git a/src/auth.py b/src/auth.py
--- a/src/auth.py
+++ b/src/auth.py
@@ -1,1 +1,2 @@
+api_key = "my_secret_token_abcdef123"
"""
        buf = io.StringIO()
        with patch.object(senior_code_review, "get_git_diff", return_value=sample_diff), \
             patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])), \
             redirect_stdout(buf):
            exit_code = run_review(self.repo_dir, target="uncommitted", as_json=True)

        self.assertEqual(exit_code, 1)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["diff_bloat_passed"])
        self.assertEqual(parsed["diff_bloat_warnings"], 0)

    def test_run_review_verify_report_markdown_runs_cove_and_surfaces_confidence(self):
        sample_diff = """diff --git a/src/helper.py b/src/helper.py
--- a/src/helper.py
+++ b/src/helper.py
@@ -1,1 +1,2 @@
+def add(a, b):
+    return a + b
"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_file = Path(tmp_dir) / "review.md"
            buf = io.StringIO()
            with patch.object(senior_code_review, "get_git_diff", return_value=sample_diff), \
                 patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])), \
                 patch.object(ChainOfVerificationEngine, "verify", return_value={
                     "status": "PASS",
                     "factual_confidence_pct": 100.0,
                     "total_questions_verified": 1,
                     "passed_verifications": 1,
                     "discrepancies_count": 0,
                 }) as mock_verify, \
                 redirect_stdout(buf):
                exit_code = run_review(
                    self.repo_dir,
                    target="uncommitted",
                    as_json=False,
                    output_md=str(out_file),
                    verify_report=True,
                )

            self.assertEqual(exit_code, 0)
            self.assertTrue(out_file.exists())
            mock_verify.assert_called_once_with(str(out_file))
            stdout_text = buf.getvalue()
            self.assertIn("100.0%", stdout_text)
            self.assertIn("CoVe", stdout_text)

    def test_run_review_json_with_output_md_and_verify_report_stays_valid_json(self):
        sample_diff = """diff --git a/src/helper.py b/src/helper.py
--- a/src/helper.py
+++ b/src/helper.py
@@ -1,1 +1,2 @@
+def sub(a, b):
+    return a - b
"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_file = Path(tmp_dir) / "review_json.md"
            buf = io.StringIO()
            with patch.object(senior_code_review, "get_git_diff", return_value=sample_diff), \
                 patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])), \
                 redirect_stdout(buf):
                exit_code = run_review(
                    self.repo_dir,
                    target="uncommitted",
                    as_json=True,
                    output_md=str(out_file),
                    verify_report=True,
                )

            self.assertEqual(exit_code, 0)
            self.assertTrue(out_file.exists())
            parsed = json.loads(buf.getvalue())
            self.assertIn("cove_confidence_pct", parsed)
            self.assertEqual(parsed["cove_confidence_pct"], 100.0)
            self.assertEqual(parsed["cove_verification"]["status"], "PASS")

    def test_run_review_boundary_verify_report_without_output_md_does_not_crash(self):
        buf = io.StringIO()
        with patch.object(senior_code_review, "get_git_diff", return_value=""), \
             patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])), \
             redirect_stdout(buf):
            exit_code = run_review(
                self.repo_dir,
                target="uncommitted",
                as_json=True,
                output_md=None,
                verify_report=True,
            )

        self.assertEqual(exit_code, 0)
        parsed = json.loads(buf.getvalue())
        self.assertIsNone(parsed["cove_confidence_pct"])
        self.assertEqual(parsed["cove_verification"]["status"], "SKIPPED")

    def test_run_review_boundary_empty_markdown_report_does_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_file = Path(tmp_dir) / "empty_review.md"
            buf = io.StringIO()
            with patch.object(senior_code_review, "get_git_diff", return_value=""), \
                 patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])), \
                 patch.object(senior_code_review, "format_report", return_value=""), \
                 redirect_stdout(buf):
                exit_code = run_review(
                    self.repo_dir,
                    target="uncommitted",
                    as_json=True,
                    output_md=str(out_file),
                    verify_report=True,
                )

            self.assertEqual(exit_code, 0)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["cove_verification"]["status"], "EMPTY_REPORT")
            self.assertEqual(parsed["cove_confidence_pct"], 0.0)

    def test_run_review_negative_sentinel_and_cove_errors_do_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_file = Path(tmp_dir) / "err_review.md"
            buf = io.StringIO()
            err_buf = io.StringIO()
            with patch.object(senior_code_review, "get_git_diff", return_value=""), \
                 patch.object(OutputDiffSentinel, "audit_git_diff", side_effect=RuntimeError("sentinel fail")), \
                 patch.object(ChainOfVerificationEngine, "verify", side_effect=RuntimeError("cove fail")), \
                 redirect_stdout(buf), \
                 redirect_stderr(err_buf):
                exit_code = run_review(
                    self.repo_dir,
                    target="uncommitted",
                    as_json=True,
                    output_md=str(out_file),
                    verify_report=True,
                )

            self.assertEqual(exit_code, 0)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["diff_bloat_warnings"], 0)
            self.assertFalse(parsed["diff_bloat_passed"])
            self.assertIn("sentinel fail", parsed["diff_audit_error"])
            self.assertEqual(parsed["cove_verification"]["status"], "ERROR")
            self.assertIn("cove fail", parsed["cove_verification"]["error"])
            self.assertIsNone(parsed["cove_confidence_pct"])
            stderr_text = err_buf.getvalue()
            self.assertIn("OutputDiffSentinel audit failed", stderr_text)
            self.assertIn("CoVe report verification failed", stderr_text)

    def test_run_review_sentinel_git_error_entry_sets_audit_error_not_bloat_warning(self):
        buf = io.StringIO()
        with patch.object(senior_code_review, "get_git_diff", return_value=""), \
             patch.object(
                 OutputDiffSentinel,
                 "audit_git_diff",
                 return_value=(False, [{"file": "git", "issue": "Git diff execution failed: not a repo"}]),
             ), \
             redirect_stdout(buf):
            exit_code = run_review(self.repo_dir, target="uncommitted", as_json=True)

        self.assertEqual(exit_code, 0)
        parsed = json.loads(buf.getvalue())
        self.assertFalse(parsed["diff_bloat_passed"])
        self.assertEqual(parsed["diff_bloat_warnings"], 0)
        self.assertEqual(parsed["diff_bloat_violations"], [])
        self.assertIn("Git diff execution failed", parsed["diff_audit_error"])

    def test_run_review_sentinel_false_with_empty_violations_marks_bloat_not_passed(self):
        buf = io.StringIO()
        with patch.object(senior_code_review, "get_git_diff", return_value=""), \
             patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(False, [])), \
             redirect_stdout(buf):
            exit_code = run_review(self.repo_dir, target="uncommitted", as_json=True)

        self.assertEqual(exit_code, 0)
        parsed = json.loads(buf.getvalue())
        self.assertFalse(parsed["diff_bloat_passed"])
        self.assertEqual(parsed["diff_bloat_warnings"], 0)

    def test_format_report_with_findings_renders_numbered_sections(self):
        sample_diff = """diff --git a/src/auth.py b/src/auth.py
--- a/src/auth.py
+++ b/src/auth.py
@@ -1,1 +1,2 @@
+api_key = "my_secret_token_abcdef123"
"""
        files = parse_diff(sample_diff)
        findings, cuttable = analyze_diff(files, ".")
        report = format_report(findings, files, cuttable)
        self.assertIn("### 🚨 Must Fix (Blockers)\n\n#### 1. **", report)

    def test_analyze_diff_ignores_sleep_in_markdown_docs(self):
        sample_diff = (
            "diff --git a/docs/guide.md b/docs/guide.md\n"
            "--- a/docs/guide.md\n"
            "+++ b/docs/guide.md\n"
            "@@ -1,1 +1,2 @@\n"
            "+Avoid calling time." + "sleep(5000) in tests.\n"
        )
        files = parse_diff(sample_diff)
        findings, _ = analyze_diff(files, ".")
        self.assertEqual(findings, [])

    def test_cli_verify_cove_flag_passes_verify_report_true(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_file = Path(tmp_dir) / "cli_review.md"
            with patch.object(senior_code_review, "run_review", return_value=0) as mock_run, \
                 patch.object(sys, "argv", ["senior_code_review.py", ".", "--json", "-o", str(out_file), "--verify-cove"]):
                with self.assertRaises(SystemExit) as ctx:
                    senior_code_review.main()
                self.assertEqual(ctx.exception.code, 0)
            mock_run.assert_called_once_with(".", "uncommitted", True, output_md=str(out_file), verify_report=True)

    def test_markdown_report_surfaces_diff_bloat_warnings(self):
        violations = [{
            "file": "src/monolith.py",
            "total_lines": 200,
            "added": 180,
            "deleted": 180,
            "issue": "MONOLITHIC_FULL_REWRITE: Entire file deleted and rewritten instead of targeted Search/Replace!"
        }]
        buf = io.StringIO()
        with patch.object(senior_code_review, "get_git_diff", return_value=""), \
             patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(False, violations)), \
             redirect_stdout(buf):
            exit_code = run_review(self.repo_dir, target="uncommitted", as_json=False)

        self.assertEqual(exit_code, 0)
        out = buf.getvalue()
        self.assertIn("Diff Bloat", out)
        self.assertIn("src/monolith.py", out)

    def test_m2_positive_plan_and_signed_receipt_integration(self):
        plan_md = """# Spec-Driven Implementation Plan: Widget

## 1. Affected Files & Blast Radius

| Action | File Path & Structural Anchor | Scope & Responsibility |
|---|---|---|
| `[CREATE]` | `src/widget.py` (New) | Widget module |
| `[CREATE]` | `tests/test_widget.py` (New) | Widget tests |

## 2. Data Flow & Interface Signatures

```python
def build_widget(name: str) -> str:
    ...
```

## 3. Atomic Milestones (Execution DAG)

### Milestone 1: Widget
- **Node ID:** `M1` | **depends_on:** `[]`
- **Write Set:** `['src/widget.py', 'tests/test_widget.py']`

## 4. Verification Matrix

| ID | Test Scenario | Input / Precondition | Expected Output / Assertion | Verification Command |
|---|---|---|---|---|
| **TC-01** | Positive | Name | Formatted | `python3 -m pytest tests/test_widget.py -k "test_build_widget"` |
"""
        sample_diff = """diff --git a/src/widget.py b/src/widget.py
--- /dev/null
+++ b/src/widget.py
@@ -0,0 +1,2 @@
+def build_widget(name: str) -> str:
+    return name.strip()
diff --git a/tests/test_widget.py b/tests/test_widget.py
--- /dev/null
+++ b/tests/test_widget.py
@@ -0,0 +1,4 @@
+from src.widget import build_widget
+
+def test_build_widget():
+    assert build_widget(" ok ") == "ok"
"""
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / "plan.md").write_text(plan_md, encoding="utf-8")
            (root / "src").mkdir()
            (root / "tests").mkdir()
            (root / "src" / "widget.py").write_text(
                "def build_widget(name: str) -> str:\n    return name.strip()\n",
                encoding="utf-8",
            )
            (root / "tests" / "test_widget.py").write_text(
                'from src.widget import build_widget\n\ndef test_build_widget():\n    assert build_widget(" ok ") == "ok"\n',
                encoding="utf-8",
            )
            receipt_file = root / "reports" / "code_review_receipt.json"
            out_md = root / "review.md"
            buf = io.StringIO()
            with patch.object(senior_code_review, "get_git_diff", return_value=sample_diff), \
                 patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])), \
                 redirect_stdout(buf):
                exit_code = run_review(
                    str(root),
                    target="uncommitted",
                    as_json=True,
                    output_md=str(out_md),
                    plan_path="plan.md",
                    receipt_out=str(receipt_file),
                )

            self.assertEqual(exit_code, 0)
            self.assertTrue(receipt_file.is_file())
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["verdict"], "APPROVED")
            self.assertTrue(parsed["passed"])
            self.assertEqual(parsed["plan_reconciliation"]["alignment_score_pct"], 100.0)
            self.assertEqual(len(parsed["receipt_hmac"]), 64)
            md_content = out_md.read_text(encoding="utf-8")
            self.assertIn("Plan Reconciliation", md_content)

    def test_m2_negative_ast_multiline_swallowed_mutable_default_shell_clock_and_nesting(self):
        sample_diff = """diff --git a/src/risky.py b/src/risky.py
--- a/src/risky.py
+++ b/src/risky.py
@@ -1,1 +1,24 @@
+import subprocess
+import time
+
+def bad_handler(items=[]):
+    start = time.time()
+    try:
+        subprocess.run("echo hi", shell=True)
+    except Exception:
+        pass
+    if time.time() - start > 5:
+        for x in items:
+            if x > 0:
+                while x > 1:
+                    if x == 2:
+                        if x < 10:
+                            break
+                    x -= 1
+    return items
diff --git a/tests/test_risky.py b/tests/test_risky.py
--- a/tests/test_risky.py
+++ b/tests/test_risky.py
@@ -1,1 +1,3 @@
+def test_fake():
+    assert False
"""
        files = parse_diff(sample_diff)
        findings, _ = analyze_diff(files, ".")
        titles = [f.title.lower() for f in findings]
        severities = {f.title.lower(): f.severity for f in findings}
        self.assertTrue(any("swallowed exception" in t for t in titles), titles)
        self.assertTrue(any("mutable default" in t for t in titles), titles)
        self.assertTrue(any("shell=true" in t or "eval" in t for t in titles), titles)
        self.assertTrue(any("monotonic" in t or "time.time" in t for t in titles), titles)
        self.assertTrue(any("tautological" in t for t in titles), titles)
        self.assertTrue(any("nesting" in t for t in titles), titles)
        for title, sev in severities.items():
            if "mutable default" in title or "shell=true" in title or "tautological" in title:
                self.assertEqual(sev, "Must fix")

        # Direct boundary checks on AST helpers to ensure zero blind spots
        import ast as _ast
        self.assertFalse(senior_code_review._is_swallowed_handler_body([]))
        self.assertTrue(senior_code_review._is_swallowed_handler_body(_ast.parse("...").body))
        self.assertFalse(senior_code_review._is_swallowed_handler_body(_ast.parse("'ok'").body))
        self.assertTrue(senior_code_review._is_swallowed_handler_body(_ast.parse("_ = e").body))
        self.assertFalse(senior_code_review._is_swallowed_handler_body(_ast.parse("a = b = e").body))
        self.assertFalse(senior_code_review._is_swallowed_handler_body(_ast.parse("err = e").body))
        self.assertFalse(senior_code_review._is_swallowed_handler_body(_ast.parse("raise").body))

        self.assertFalse(senior_code_review._is_mutable_default(None))
        self.assertTrue(senior_code_review._is_mutable_default(_ast.parse("set()").body[0].value))
        self.assertFalse(senior_code_review._is_mutable_default(_ast.parse("tuple()").body[0].value))
        self.assertFalse(senior_code_review._is_mutable_default(_ast.parse("42").body[0].value))

    def test_m2_boundary_strict_escalates_should_fix(self):
        sample_diff = """diff --git a/src/slow.py b/src/slow.py
--- a/src/slow.py
+++ b/src/slow.py
@@ -1,1 +1,3 @@
+import time
+def wait_briefly():
+    time.sleep(1)
"""
        buf_norm = io.StringIO()
        buf_strict = io.StringIO()
        with patch.object(senior_code_review, "get_git_diff", return_value=sample_diff), \
             patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])):
            with redirect_stdout(buf_norm):
                rc_norm = run_review(self.repo_dir, target="uncommitted", as_json=True, strict=False)
            with redirect_stdout(buf_strict):
                rc_strict = run_review(self.repo_dir, target="uncommitted", as_json=True, strict=True)

        self.assertEqual(rc_norm, 0)
        self.assertEqual(json.loads(buf_norm.getvalue())["verdict"], "APPROVED_WITH_NOTES")
        self.assertEqual(rc_strict, 1)
        self.assertEqual(json.loads(buf_strict.getvalue())["verdict"], "CHANGES_REQUESTED")

    def test_m2_cli_plan_and_strict_flags_forwarded(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            receipt_file = Path(tmp_dir) / "rcpt.json"
            with patch.object(senior_code_review, "run_review", return_value=0) as mock_run, \
                 patch.object(
                     sys,
                     "argv",
                     [
                         "senior_code_review.py",
                         ".",
                         "--plan",
                         "review_super_plan.md",
                         "--milestone",
                         "M2",
                         "--strict",
                         "--strict-solo",
                         "--receipt-out",
                         str(receipt_file),
                         "--json",
                     ],
                 ):
                with self.assertRaises(SystemExit) as ctx:
                    senior_code_review.main()
                self.assertEqual(ctx.exception.code, 0)
            mock_run.assert_called_once_with(
                ".",
                "uncommitted",
                True,
                output_md=None,
                verify_report=False,
                plan_path="review_super_plan.md",
                milestone_id="M2",
                strict=True,
                strict_solo=True,
                receipt_out=str(receipt_file),
            )

    def test_v21_untracked_create_files_and_true_tautology(self):
        import subprocess
        from senior_code_review import evaluate_review

        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            subprocess.run(["git", "init"], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=root, capture_output=True, check=True)
            (root / "README.md").write_text("# init\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=root, capture_output=True, check=True)

            # Untracked [CREATE] files (not staged with git add)
            (root / "src").mkdir()
            (root / "tests").mkdir()
            (root / "src" / "leak.py").write_text('api_key = "hardcoded_secret_123456"\n', encoding="utf-8")
            (root / "tests" / "test_fake_pass.py").write_text(
                "def test_fake():\n    assert True\n", encoding="utf-8"
            )
            (root / "tests" / "test_except_ok.py").write_text(
                "def test_ok():\n    try:\n        int('x')\n        assert False\n    except ValueError:\n        assert True\n",
                encoding="utf-8",
            )

            exit_code, payload, _, _ = evaluate_review(str(root), target="uncommitted")
            self.assertEqual(exit_code, 1)
            self.assertEqual(payload["verdict"], "CHANGES_REQUESTED")
            self.assertEqual(payload["files_count"], 3)
            titles = [f["title"].lower() for f in payload["findings"]]
            self.assertTrue(any("secret" in t for t in titles), titles)
            taut_findings = [f for f in payload["findings"] if "tautological" in f["title"].lower()]
            self.assertTrue(any(f["file"].endswith("test_fake_pass.py") for f in taut_findings), taut_findings)
            # except ValueError: assert True must not be flagged as a true tautology
            self.assertFalse(
                any(f["file"].endswith("test_except_ok.py") and f["line"] == 6 for f in taut_findings),
                taut_findings,
            )

    def test_v21_edited_body_nesting_and_no_newline_line_accuracy(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / "src").mkdir()
            target_py = root / "src" / "nested.py"
            target_py.write_text(
                "def existing_fn(items):\n"
                "    for x in items:\n"
                "        if x > 0:\n"
                "            while x > 1:\n"
                "                if x == 2:\n"
                "                    if x < 10:\n"
                "                        return x\n"
                "    return 0\n",
                encoding="utf-8",
            )
            # Note: def line (line 1) is context, only inner body line 6 was added!
            sample_diff = (
                "diff --git a/src/nested.py b/src/nested.py\n"
                "--- a/src/nested.py\n"
                "+++ b/src/nested.py\n"
                "@@ -1,6 +1,8 @@\n"
                " def existing_fn(items):\n"
                "     for x in items:\n"
                "         if x > 0:\n"
                "             while x > 1:\n"
                "                 if x == 2:\n"
                "+                    if x < 10:\n"
                "+                        return x\n"
                "diff --git a/src/nl.py b/src/nl.py\n"
                "--- a/src/nl.py\n"
                "+++ b/src/nl.py\n"
                "@@ -1,2 +1,3 @@\n"
                " import time\n"
                "-x = 1\n"
                "\\ No newline at end of file\n"
                "+x = 1\n"
                "+time.sleep(2)\n"
            )
            files = parse_diff(sample_diff)
            findings, _ = analyze_diff(files, str(root))
            titles = [f.title.lower() for f in findings]
            self.assertTrue(any("nesting" in t for t in titles), titles)
            sleep_findings = [f for f in findings if "static sleep" in f.title.lower()]
            self.assertEqual(len(sleep_findings), 1)
            self.assertEqual(sleep_findings[0].line_no, 3, "Line offset shifted by '\\ No newline at end of file'")

    def test_v21_unused_import_simplify_and_md_dead_code_guard(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / "src").mkdir()
            (root / "docs").mkdir()
            (root / "src" / "clean.py").write_text(
                "import json\nimport os\n\ndef get_cwd() -> str:\n    return os.getcwd()\n",
                encoding="utf-8",
            )
            sample_diff = (
                "diff --git a/src/clean.py b/src/clean.py\n"
                "--- a/src/clean.py\n"
                "+++ b/src/clean.py\n"
                "@@ -1,5 +1,6 @@\n"
                "+import json\n"
                " import os\n"
                "+# return False\n"
                " def get_cwd() -> str:\n"
                "     return os.getcwd()\n"
                "diff --git a/docs/notes.md b/docs/notes.md\n"
                "--- a/docs/notes.md\n"
                "+++ b/docs/notes.md\n"
                "@@ -1,0 +1,1 @@\n"
                "+# return value semantics and design notes\n"
            )
            files = parse_diff(sample_diff)
            findings, _ = analyze_diff(files, str(root))
            self.assertTrue(
                any("unused import" in f.title.lower() and "json" in f.title.lower() for f in findings),
                [f.title for f in findings],
            )
            self.assertTrue(
                any(f.file_path == "src/clean.py" and "dead code" in f.title.lower() for f in findings),
                [f.title for f in findings],
            )
            self.assertFalse(
                any(f.file_path == "docs/notes.md" and "dead code" in f.title.lower() for f in findings),
                [f.title for f in findings],
            )

    def test_v21_staged_bloat_factual_cove_and_readonly_hmac_key(self):
        from tools.orchestration.solo_contracts import get_receipt_hmac_key_readonly

        sample_diff = (
            "diff --git a/src/slow.py b/src/slow.py\n"
            "--- a/src/slow.py\n"
            "+++ b/src/slow.py\n"
            "@@ -1,1 +1,3 @@\n"
            "+import time\n"
            "+def wait_briefly():\n"
            "+    time.sl" + "eep(1)\n"
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / ".git").mkdir()
            (root / "src").mkdir()
            (root / "src" / "slow.py").write_text(
                "import time\ndef wait_briefly():\n    time.sl" + "eep(1)\n",
                encoding="utf-8",
            )
            out_md = root / "review.md"
            buf = io.StringIO()
            with patch.object(senior_code_review, "get_git_diff", return_value=sample_diff), \
                 patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])) as mock_audit, \
                 redirect_stdout(buf):
                rc = run_review(
                    str(root),
                    target="staged",
                    as_json=True,
                    output_md=str(out_md),
                    verify_report=True,
                )

            self.assertEqual(rc, 0)
            mock_audit.assert_called_once_with(str(root), target="staged")
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["cove_verification"]["status"], "PASS")
            self.assertEqual(parsed["cove_confidence_pct"], 100.0)

            # Tampered report citing a non-existent file must fail factual claim check
            tampered_md = root / "tampered_review.md"
            tampered_md.write_text(
                out_md.read_text(encoding="utf-8") + "\n#### 9. **Ghost** (`src/ghost_missing.py:99`)\n",
                encoding="utf-8",
            )
            cove_bad = senior_code_review.verify_markdown_report(str(tampered_md), repo_dir=str(root))
            self.assertEqual(cove_bad["status"], "DISCREPANCY_DETECTED")
            self.assertLess(cove_bad["factual_confidence_pct"], 100.0)

            # Read-only HMAC lookup never creates .git/synapse_receipt_hmac.key
            with patch.dict(os.environ, {"SYNAPSE_RECEIPT_HMAC_KEY": ""}, clear=False):
                os.environ.pop("SYNAPSE_RECEIPT_HMAC_KEY", None)
                key_path = root / ".git" / "synapse_receipt_hmac.key"
                self.assertFalse(key_path.exists())
                _ = get_receipt_hmac_key_readonly(str(root))
                self.assertFalse(key_path.exists())

    def test_v21_untracked_diff_boundaries_quoted_paths_and_frozen_dtos(self):
        import subprocess
        from dataclasses import FrozenInstanceError
        from senior_code_review import (
            ReportClaimVerificationDTO,
            UntrackedFileDiffDTO,
            build_untracked_file_diff,
            get_git_diff,
        )

        # 1. Verify frozen immutability of new DTOs
        u_dto = UntrackedFileDiffDTO(rel_path="a.py", line_count=1, is_binary=False, truncated=False)
        r_dto = ReportClaimVerificationDTO(
            status="PASS", factual_confidence_pct=100.0, total_claims_checked=1, verified_claims=1, discrepancies=()
        )
        with self.assertRaises(FrozenInstanceError):
            u_dto.line_count = 2  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            r_dto.status = "FAIL"  # type: ignore[misc]

        # 2. Quoted git diff path with spaces
        quoted_diff = (
            'diff --git "a/dir name/my file.py" "b/dir name/my file.py"\n'
            '--- "a/dir name/my file.py"\n'
            '+++ "b/dir name/my file.py"\n'
            "@@ -1,0 +1,1 @@\n"
            "+x = 1\n"
        )
        q_files = parse_diff(quoted_diff)
        self.assertEqual(len(q_files), 1)
        self.assertEqual(q_files[0]["path"], "dir name/my file.py")
        self.assertEqual(senior_code_review._unquote_git_path('"b/a b.py"'), "a b.py")
        self.assertEqual(senior_code_review._unquote_git_path("x"), "x")

        # 3. Git repo boundaries: clean untracked, .cache skip, binary skip, max_bytes truncation, tracked without trailing NL
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            subprocess.run(["git", "init"], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=root, capture_output=True, check=True)
            (root / "tracked.txt").write_bytes(b"line1")
            subprocess.run(["git", "add", "."], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=root, capture_output=True, check=True)

            # Empty untracked
            self.assertEqual(build_untracked_file_diff(str(root)), "")

            # Non-zero git ls-files exit with non-empty stdout must return ""
            fake_err = type("P", (), {"returncode": 1, "stdout": "stale.py\n"})()
            with patch("senior_code_review.subprocess.run", return_value=fake_err):
                self.assertEqual(build_untracked_file_diff(str(root)), "")

            # Ignored prefix (.cache), binary file, and oversized text file
            (root / ".cache").mkdir()
            (root / ".cache" / "skip.py").write_text("x = 1\n", encoding="utf-8")
            (root / "bin.dat").write_bytes(b"ELF\x00\x01\x02")
            (root / "big.py").write_text("a = 1\n" * 20, encoding="utf-8")
            (root / "tracked.txt").write_bytes(b"line1\nline2_no_nl")

            trunc_diff = build_untracked_file_diff(str(root), max_bytes=12)
            self.assertIn("+++ b/big.py", trunc_diff)
            self.assertIn("+a = 1\n+a = 1", trunc_diff)
            self.assertNotIn(".cache/skip.py", trunc_diff)
            self.assertNotIn("bin.dat", trunc_diff)
            self.assertLessEqual(len(trunc_diff.splitlines()), 10)

            full_untracked = get_git_diff(str(root), target="uncommitted")
            self.assertIn("diff --git a/big.py b/big.py", full_untracked)
            self.assertIn("+line2_no_nl\n\\ No newline at end of file\ndiff --git", full_untracked)

    def test_m10_offline_skip_gateway_findings_block_and_unparseable_status(self):
        import json as _json
        from tools.core.model_registry import ProviderFamily
        from tools.orchestration.multi_model_gateway import (
            StdlibGatewayRequestDTO,
            StdlibGatewayResponseDTO,
            execute_stdlib_gateway_call,
        )
        from senior_code_review import evaluate_review, run_cross_llm_semantic_audit

        clean_diff = (
            "diff --git a/src/auth_helper.py b/src/auth_helper.py\n"
            "--- a/src/auth_helper.py\n"
            "+++ b/src/auth_helper.py\n"
            "@@ -1,0 +1,2 @@\n"
            "+def verify_claim(val: str) -> bool:\n"
            "+    return bool(val)\n"
        )
        bloat_diff = (
            "diff --git a/src/auth_helper.py b/src/auth_helper.py\n"
            "--- a/src/auth_helper.py\n"
            "+++ b/src/auth_helper.py\n"
            "@@ -1,0 +1,3 @@\n"
            '+api_key = "hardcoded_secret_123456"\n'
            "+def verify_claim(val: str) -> bool:\n"
            "+    return bool(val)\n"
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / ".git").mkdir()
            (root / "src").mkdir()
            (root / "src" / "auth_helper.py").write_text(
                "def verify_claim(val: str) -> bool:\n    return bool(val)\n",
                encoding="utf-8",
            )
            (root / "synapse.config.json").write_text(
                _json.dumps({"workflow_automation": {"auto_cross_llm_on_critical_path": True}}),
                encoding="utf-8",
            )

            cli_calls: List[str] = []
            gw_calls: List[str] = []

            def _spy_cli(preferred_order=()):
                cli_calls.append("cli")
                return {ProviderFamily.ANTHROPIC: "/usr/local/bin/claude"}

            def _spy_gw(req, available_providers=None):
                gw_calls.append("gw")
                return StdlibGatewayResponseDTO(
                    success=True,
                    provider="openai",
                    model_id="gpt-6.2-astra",
                    content=_json.dumps({"summary": "ok", "findings": []}),
                    http_status=200,
                    failover_attempts=0,
                    error_code=None,
                )

            # 1. Offline mode (AGENT_QA_OFFLINE=1 & explicit --offline): 0 CLI + 0 gateway calls
            with patch.dict(os.environ, {"AGENT_QA_OFFLINE": "1"}, clear=False), \
                 patch.object(senior_code_review, "discover_local_cli_adapters", side_effect=_spy_cli), \
                 patch.object(senior_code_review, "execute_stdlib_gateway_call", side_effect=_spy_gw), \
                 patch.object(senior_code_review, "get_git_diff", return_value=clean_diff), \
                 patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])):
                # Explicit cross_llm=True + AGENT_QA_OFFLINE=1
                ec_exp, p_exp, _, _ = evaluate_review(str(root), target="uncommitted", write_receipt=False, cross_llm=True)
                self.assertEqual(ec_exp, 0)
                self.assertEqual(p_exp["cross_llm_audit"]["error_code"], "CROSS_LLM_OFFLINE_SKIPPED")
                self.assertEqual(p_exp["cross_llm_audit"]["status"], "OFFLINE_SKIPPED")
                self.assertFalse(p_exp["cross_llm_audit"]["verified"])

                # Policy auto-trigger + AGENT_QA_OFFLINE=1
                ec_pol, p_pol, _, _ = evaluate_review(str(root), target="uncommitted", write_receipt=False, cross_llm=False)
                self.assertEqual(ec_pol, 0)
                self.assertEqual(p_pol["cross_llm_audit"]["status"], "OFFLINE_SKIPPED")

                # Direct gateway enforcement in offline env
                direct_gw = execute_stdlib_gateway_call(
                    StdlibGatewayRequestDTO(model_id="gpt-6.2-astra", system_prefix="s", user_prompt="u", network_opt_in=True)
                )
                self.assertFalse(direct_gw.success)
                self.assertEqual(direct_gw.error_code, "OFFLINE_MODE_ACTIVE")

            # Explicit offline=True without env var
            env_clean = {k: v for k, v in os.environ.items() if k not in ("AGENT_QA_OFFLINE", "SYNAPSE_OFFLINE")}
            with patch.dict(os.environ, env_clean, clear=True), \
                 patch.object(senior_code_review, "discover_local_cli_adapters", side_effect=_spy_cli), \
                 patch.object(senior_code_review, "execute_stdlib_gateway_call", side_effect=_spy_gw), \
                 patch.object(senior_code_review, "get_git_diff", return_value=clean_diff), \
                 patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])):
                off_res = run_cross_llm_semantic_audit(clean_diff, repo_root=str(root), cross_llm=True, offline=True)
                self.assertFalse(off_res.success)
                self.assertEqual(off_res.error_code, "CROSS_LLM_OFFLINE_SKIPPED")

            self.assertEqual(cli_calls, [])
            self.assertEqual(gw_calls, [])

            # 2. Online gateway returning 1 Must fix blocks verdict
            must_fix_json = _json.dumps({
                "summary": "Found critical auth bypass",
                "findings": [
                    {
                        "severity": "Must fix",
                        "category": "security",
                        "title": "Unchecked auth bypass",
                        "file_path": "src/auth_helper.py",
                        "line_no": 2,
                        "rationale": "Reject empty signatures explicitly.",
                    }
                ],
            })
            with patch.dict(os.environ, env_clean, clear=True), \
                 patch.object(senior_code_review, "discover_local_cli_adapters", return_value={}), \
                 patch.object(
                     senior_code_review,
                     "execute_stdlib_gateway_call",
                     return_value=StdlibGatewayResponseDTO(
                         success=True,
                         provider="openai",
                         model_id="gpt-6.2-astra",
                         content=must_fix_json,
                         http_status=200,
                         failover_attempts=0,
                         error_code=None,
                     ),
                 ), \
                 patch.object(senior_code_review, "get_git_diff", return_value=clean_diff), \
                 patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])):
                ec_blk, p_blk, _, _ = evaluate_review(str(root), target="uncommitted", write_receipt=False, cross_llm=True)
                self.assertEqual(ec_blk, 1)
                self.assertEqual(p_blk["verdict"], "CHANGES_REQUESTED")
                self.assertEqual(p_blk["cross_llm_audit"]["status"], "COMPLETED")
                self.assertTrue(p_blk["cross_llm_audit"]["verified"])
                self.assertTrue(any(f.get("title") == "Unchecked auth bypass" for f in p_blk["findings"]))

            # 3. Unparseable gateway response marks audit unverified while keeping local findings intact
            (root / "src" / "auth_helper.py").write_text(
                'api_key = "hardcoded_secret_123456"\ndef verify_claim(val: str) -> bool:\n    return bool(val)\n',
                encoding="utf-8",
            )
            with patch.dict(os.environ, env_clean, clear=True), \
                 patch.object(senior_code_review, "discover_local_cli_adapters", return_value={}), \
                 patch.object(
                     senior_code_review,
                     "execute_stdlib_gateway_call",
                     return_value=StdlibGatewayResponseDTO(
                         success=True,
                         provider="openai",
                         model_id="gpt-6.2-astra",
                         content="{not-valid-json",
                         http_status=200,
                         failover_attempts=0,
                         error_code=None,
                     ),
                 ), \
                 patch.object(senior_code_review, "get_git_diff", return_value=bloat_diff), \
                 patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])):
                ec_unp, p_unp, _, _ = evaluate_review(str(root), target="uncommitted", write_receipt=False, cross_llm=True)
                self.assertEqual(ec_unp, 1)
                self.assertEqual(p_unp["cross_llm_audit"]["status"], "UNPARSEABLE")
                self.assertFalse(p_unp["cross_llm_audit"]["verified"])
                self.assertFalse(p_unp["critical_path_cross_review"]["cross_llm_verified"])
                self.assertTrue(any("secret" in f.get("title", "").lower() for f in p_unp["findings"]))

            # 4. Disabled cross-llm records NOT_RUN without cross_llm_audit key
            with patch.dict(os.environ, {"SYNAPSE_CROSS_LLM_AUDIT": "0"}, clear=False), \
                 patch.object(senior_code_review, "get_git_diff", return_value="diff --git a/readme.md b/readme.md\n+hi\n"), \
                 patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])):
                (root / "synapse.config.json").write_text(
                    _json.dumps({"workflow_automation": {"auto_cross_llm_on_critical_path": False}}),
                    encoding="utf-8",
                )
                _, p_off, _, _ = evaluate_review(str(root), target="uncommitted", write_receipt=False, cross_llm=False)
                self.assertNotIn("cross_llm_audit", p_off)
                self.assertEqual(p_off["critical_path_cross_review"]["cross_llm_status"], "NOT_RUN")

    def test_m13_critical_paths_config_boundary_fan_in_and_provenance_depth(self):
        import json as _json
        from tools.orchestration.plan_review_auditor import CallerCompatibilityDTO
        from senior_code_review import evaluate_review

        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            (root / ".git").mkdir()
            (root / "src").mkdir()
            (root / "docs").mkdir()
            (root / "tests" / "e2e").mkdir(parents=True)
            (root / "synapse.config.json").write_text(
                _json.dumps({
                    "planning": {"critical_paths": ["auth", "database", "base_page"]},
                    "workflow_automation": {"auto_cross_llm_on_critical_path": False},
                }),
                encoding="utf-8",
            )
            (root / "src" / "database.py").write_text("def connect():\n    return True\n", encoding="utf-8")
            (root / "src" / "base_page.py").write_text("class BasePage:\n    pass\n", encoding="utf-8")
            (root / "docs" / "author.md").write_text("# Author guide\n", encoding="utf-8")
            (root / "src" / "auth_helper.py").write_text("def check_role(r: str) -> bool:\n    return bool(r)\n", encoding="utf-8")
            (root / "tests" / "e2e" / "login.spec.ts").write_text("export const x = 1;\n", encoding="utf-8")

            # 1. src/database.py and src/base_page.py match critical_paths; docs/author.md does NOT false-match auth
            db_diff = "diff --git a/src/database.py b/src/database.py\n--- a/src/database.py\n+++ b/src/database.py\n@@ -1,0 +1,2 @@\n+def connect():\n+    return True\n"
            bp_diff = "diff --git a/src/base_page.py b/src/base_page.py\n--- a/src/base_page.py\n+++ b/src/base_page.py\n@@ -1,0 +1,2 @@\n+class BasePage:\n+    pass\n"
            author_diff = "diff --git a/docs/author.md b/docs/author.md\n--- a/docs/author.md\n+++ b/docs/author.md\n@@ -1,0 +1,1 @@\n+# Author guide\n"

            with patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])):
                with patch.object(senior_code_review, "get_git_diff", return_value=db_diff):
                    _, p_db, _, _ = evaluate_review(str(root), target="uncommitted", write_receipt=False)
                self.assertTrue(p_db["critical_path_cross_review"]["recommended"], p_db["critical_path_cross_review"])

                with patch.object(senior_code_review, "get_git_diff", return_value=bp_diff):
                    _, p_bp, _, _ = evaluate_review(str(root), target="uncommitted", write_receipt=False)
                self.assertTrue(p_bp["critical_path_cross_review"]["recommended"], p_bp["critical_path_cross_review"])

                with patch.object(senior_code_review, "get_git_diff", return_value=author_diff):
                    _, p_auth, _, _ = evaluate_review(str(root), target="uncommitted", write_receipt=False)
                self.assertFalse(p_auth["critical_path_cross_review"]["recommended"], p_auth["critical_path_cross_review"])

            # Fan-in signal remains independent of path keyword matches
            fanin_dto = CallerCompatibilityDTO(
                modified_symbols=("helper",),
                broken_call_sites=(),
                import_cycles=(),
                high_fan_in_targets=(("docs/author.md", 12),),
                passed=True,
            )
            fan_reasons = senior_code_review._collect_critical_path_reasons(
                [{"path": "docs/author.md"}], fanin_dto, repo_dir=str(root)
            )
            self.assertTrue(any("high fan-in" in r for r in fan_reasons), fan_reasons)
            self.assertFalse(any("critical-path files" in r for r in fan_reasons), fan_reasons)

            # 2. Multi-domain clean diff (0 static findings) still emits security guidance & separates recommended/executed/verified
            clean_multi_diff = (
                "diff --git a/tests/e2e/login.spec.ts b/tests/e2e/login.spec.ts\n"
                "--- a/tests/e2e/login.spec.ts\n"
                "+++ b/tests/e2e/login.spec.ts\n"
                "@@ -1,0 +1,1 @@\n"
                "+export const x = 1;\n"
                "diff --git a/src/auth_helper.py b/src/auth_helper.py\n"
                "--- a/src/auth_helper.py\n"
                "+++ b/src/auth_helper.py\n"
                "@@ -1,0 +1,2 @@\n"
                "+def check_role(r: str) -> bool:\n"
                "+    return bool(r)\n"
            )
            with patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])), \
                 patch.object(senior_code_review, "get_git_diff", return_value=clean_multi_diff):
                ec_m, p_m, _, _ = evaluate_review(str(root), target="uncommitted", write_receipt=False, strict=True)
            self.assertEqual(ec_m, 0)
            self.assertEqual(p_m["findings_count"], 0)
            self.assertIn("05-security-and-compliance", p_m["context_routing"]["matched_domains"])
            self.assertIn("01-web-automation", p_m["context_routing"]["matched_domains"])
            self.assertTrue(any("tools/security/" in t["file"] for t in p_m["tool_execution_summary"]["recommended_tools"]))
            self.assertIn("diff_static_analyzer", p_m["tool_execution_summary"]["executed_tools"])
            self.assertFalse(p_m["provenance_depth"]["solo_provenance_checked"])
            self.assertTrue(p_m["provenance_depth"]["strict_should_fix_enforced"])
            self.assertFalse(p_m["provenance_depth"]["strict_solo_enforced"])

            # 3. --strict-solo reports solo_provenance_checked & strict_solo_enforced accurately
            with patch.object(OutputDiffSentinel, "audit_git_diff", return_value=(True, [])), \
                 patch.object(senior_code_review, "get_git_diff", return_value=clean_multi_diff):
                ec_ss, p_ss, _, _ = evaluate_review(str(root), target="uncommitted", write_receipt=False, strict_solo=True)
            self.assertEqual(ec_ss, 1)
            self.assertTrue(p_ss["provenance_depth"]["strict_solo_enforced"])
            self.assertTrue(p_ss["provenance_depth"]["solo_provenance_checked"])
            self.assertFalse(p_ss["provenance_depth"]["hmac_provenance_verified"])


if __name__ == "__main__":
    unittest.main()


def test_review_untracked_coverage_at_byte_boundary(tmp_path):
    import subprocess
    from dataclasses import FrozenInstanceError

    import pytest

    from tools.orchestration.senior_code_review import build_untracked_file_diff, evaluate_review

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "-c", "user.email=qa@example.test", "-c", "user.name=QA",
         "commit", "--allow-empty", "-qm", "fixture"],
        check=True,
    )
    path = tmp_path / "fixture caf\u00e9.txt"
    for size in (262143, 262144, 262145):
        path.write_bytes(b"#" * size)
        rc, payload, markdown, _ = evaluate_review(str(tmp_path), write_receipt=False, offline=True)
        item, = payload["untracked_diff_coverage"]
        coverage = []
        diff = build_untracked_file_diff(str(tmp_path), coverage=coverage)
        assert 'diff --git "a/fixture caf\u00e9.txt" "b/fixture caf\u00e9.txt"' in diff
        entry, = coverage
        with pytest.raises(FrozenInstanceError):
            entry.truncated = False
        assert item["path"] == "fixture caf\u00e9.txt"
        assert payload["files_count"] == 1
        assert item["total_bytes"] == size
        assert item["reviewed_bytes"] == min(size, 262144)
        assert item["truncated"] is (size > 262144)
        disposition, = payload["diff_coverage"]
        assert disposition["status"] == ("PARTIAL" if size > 262144 else "REVIEWED")
        if size > 262144:
            assert rc == 1
            assert payload["verdict"] == "CHANGES_REQUESTED"
            finding, = payload["findings"]
            assert finding["line"] == 1
            assert "Untracked diff truncated" in markdown
        else:
            assert rc == 0

    path.write_bytes(b"\x00\xff")
    rc, payload, _, _ = evaluate_review(str(tmp_path), write_receipt=False, offline=True)
    assert rc == 1
    assert payload["untracked_diff_coverage"] == []


def test_m4_reports_unreadable_untracked_and_tracked_binary(tmp_path, monkeypatch):
    import subprocess
    import builtins

    from tools.orchestration import senior_code_review as review

    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], capture_output=True, check=True)

    git("init", "-q")
    git("-c", "user.email=qa@example.test", "-c", "user.name=QA", "commit", "--allow-empty", "-qm", "base")
    (tmp_path / "locked.txt").write_text("unreadable fixture", encoding="utf-8")
    (tmp_path / "asset.bin").write_bytes(b"\x00\x01")
    git("add", "asset.bin")
    real_open = builtins.open

    def open_fixture(path, *args, **kwargs):
        if os.fspath(path) == str(tmp_path / "locked.txt"):
            raise PermissionError("fixture denied access")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(review, "open", open_fixture, raising=False)
    rc, result, _, _ = review.evaluate_review(str(tmp_path), write_receipt=False, offline=True)
    assert rc == 1
    coverage = {item["path"]: item for item in result["diff_coverage"]}
    assert {path: item["status"] for path, item in coverage.items()} == {
        "asset.bin": "BINARY", "locked.txt": "UNREADABLE",
    }
    oid = subprocess.check_output(
        ["git", "rev-parse", ":asset.bin"], cwd=tmp_path, text=True,
    ).strip()
    assert coverage["asset.bin"]["blob_oid"] == oid
    assert any(oid in finding["what_is"] for finding in result["findings"])



def test_m4_staged_rename_keeps_both_paths(tmp_path):
    import subprocess

    from tools.orchestration.senior_code_review import get_git_diff

    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], capture_output=True, check=True)

    git("init", "-q")
    (tmp_path / "first.txt").write_text("rename fixture", encoding="utf-8")
    git("add", "first.txt")
    git("-c", "user.email=qa@example.test", "-c", "user.name=QA", "commit", "-qm", "base")
    git("mv", "first.txt", "second.txt")
    coverage = []
    get_git_diff(str(tmp_path), "staged", dispositions=coverage)
    entry, = coverage
    assert entry.status == "RENAMED"
    assert (entry.previous_path, entry.path) == ("first.txt", "second.txt")


def test_review_bounded_cache_exclusion_does_not_hide_binary_sources(tmp_path):
    import subprocess

    from tools.orchestration.senior_code_review import evaluate_review

    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], capture_output=True, check=True)

    git("init", "-q")
    git("-c", "user.email=qa@example.test", "-c", "user.name=QA", "commit", "--allow-empty", "-qm", "base")
    cache = tmp_path / "tests/__pycache__"
    cache.mkdir(parents=True)
    (cache / "fixture.pyc").write_bytes(b"test\x00cache")
    (tmp_path / "asset.bin").write_bytes(b"test\x00asset")
    rc, result, _, _ = evaluate_review(str(tmp_path), offline=True, write_receipt=False)
    assert rc == 1
    assert {item["path"]: item["status"] for item in result["diff_coverage"]} == {
        "asset.bin": "BINARY", "tests/__pycache__/fixture.pyc": "EXCLUDED_BY_SCOPE",
    }



def test_m4_tracked_spaced_path_is_analyzed_under_its_own_name(tmp_path):
    import subprocess

    from tools.orchestration.senior_code_review import get_git_diff, parse_diff

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, capture_output=True, check=True)

    git("init", "-q")
    path = tmp_path / "has spaces.py"
    path.write_text("VALUE = 1\n", encoding="utf-8")
    git("add", path.name)
    git("-c", "user.email=qa@example.test", "-c", "user.name=QA", "commit", "-qm", "base")
    path.write_text("VALUE = 2\n", encoding="utf-8")
    coverage = []
    patch = get_git_diff(str(tmp_path), dispositions=coverage)
    entry, = coverage
    file_diff, = parse_diff(patch)
    assert entry.path == file_diff["path"] == path.name
    assert file_diff["added_lines"] == [(1, "VALUE = 2")]


@pytest.mark.parametrize("method_name", [
    "test_run_review_json_surfaces_diff_bloat_without_breaking_json_or_exit_code",
    "test_run_review_verify_report_markdown_runs_cove_and_surfaces_confidence",
    "test_run_review_boundary_verify_report_without_output_md_does_not_crash",
])
def test_review_contracts_ignore_parallel_workspace_changes(tmp_path, monkeypatch, method_name):
    """Review fixtures stay stable while unrelated workers change the ambient checkout."""
    monkeypatch.chdir(tmp_path)
    real_snapshot = senior_code_review.compute_review_snapshot_digest
    snapshots = []
    noise = tmp_path / "parallel-worker.txt"

    def snapshot_with_parallel_write(*args, **kwargs):
        snapshot = real_snapshot(*args, **kwargs)
        snapshots.append(snapshot)
        noise.write_text(f"revision {len(snapshots)}\n", encoding="utf-8")
        return snapshot

    monkeypatch.setattr(senior_code_review, "compute_review_snapshot_digest", snapshot_with_parallel_write)
    outcome = unittest.TestResult()
    TestSeniorCodeReview(method_name).run(outcome)

    assert outcome.wasSuccessful(), outcome.failures + outcome.errors
    assert len(snapshots) == 2
    assert snapshots[0] == snapshots[1]
    assert noise.read_text(encoding="utf-8") == "revision 2\n"


# ---------------------------------------------------------------------------
# M9: Facade-Preserving Extraction of tools.orchestration.review_ast_analyzer
# ---------------------------------------------------------------------------


def test_positive_review_ast_analyzer_facade_parity():
    """Verify review_ast_analyzer symbols are re-exported identically on senior_code_review."""
    from tools.orchestration import review_ast_analyzer, senior_code_review as scr

    for sym in (
        "Finding",
        "UntrackedFileDiffDTO",
        "ReportClaimVerificationDTO",
        "DiffCoverageEntry",
        "build_untracked_file_diff",
        "get_git_diff",
        "_unquote_git_path",
        "parse_diff",
        "_is_swallowed_handler_body",
        "_is_mutable_default",
        "_is_time_time_call",
        "_max_control_nesting",
        "_check_ast_except_handler",
        "_check_ast_function_def",
        "_check_ast_call_and_clock",
        "_analyze_python_ast_added",
    ):
        assert getattr(scr, sym) is getattr(review_ast_analyzer, sym), f"Facade mismatch for {sym}"


def test_negative_review_ast_analyzer_detects_swallowed_except_and_mutable_default(tmp_path):
    """Verify _analyze_python_ast_added flags swallowed exception and mutable default directly."""
    from tools.orchestration.review_ast_analyzer import _analyze_python_ast_added

    code = [
        "def bad(items=[]):",
        "    try:",
        "        return items.pop()",
        "    except Exception:",
        "        pass",
    ]
    sample = tmp_path / "sample.py"
    sample.write_text("\n".join(code) + "\n", encoding="utf-8")
    added = [(i + 1, ln) for i, ln in enumerate(code)]
    findings = _analyze_python_ast_added("sample.py", added, str(tmp_path), set())
    titles = [f.title.lower() for f in findings]
    assert any("mutable" in t or "swallow" in t or "exception" in t for t in titles)


def test_boundary_review_ast_analyzer_empty_diff_and_unquote():
    """Verify parse_diff and _unquote_git_path handle empty and quoted paths cleanly."""
    from tools.orchestration.review_ast_analyzer import _unquote_git_path, parse_diff

    assert parse_diff("") == []
    assert _unquote_git_path('"path with spaces.py"') == "path with spaces.py"


def test_cli_contract_review_ast_analyzer_finding_to_dict():
    """Verify Finding.to_dict returns canonical JSON-serializable review schema."""
    from tools.orchestration.review_ast_analyzer import Finding

    f = Finding("Must fix", "Title", "a.py", 10, "what", "prob", "fix", "skip")
    d = f.to_dict()
    assert d["severity"] == "Must fix"
    assert d["file"] == "a.py"
    assert d["line"] == 10


def test_positive_verdict_slice_function_boundaries():
    import ast
    from pathlib import Path

    source = Path(__file__).resolve().parents[2] / "tools/orchestration/senior_code_review.py"
    tree = ast.parse(source.read_text("utf8"))
    spans = {n.name: n.end_lineno - n.lineno + 1 for n in tree.body if isinstance(n, ast.FunctionDef)}
    for name in ["evaluate_review"]:
        assert spans[name] <= 100, (name, spans[name])


def test_verdict_slice_positive_negative_boundary_cli_resilience(tmp_path, monkeypatch):
    from tools.orchestration import senior_code_review as review

    def diff(root, target, *, untracked_coverage, dispositions):
        if target == "binary":
            dispositions.append(review.DiffCoverageEntry("archive", "BINARY", blob_oid="ab"))
            untracked_coverage.append(review._UntrackedDiffCoverage("large", True, 9, 10))
        return ""

    monkeypatch.setattr(review, "get_git_diff", diff)
    monkeypatch.setattr(review, "compute_review_snapshot_digest", lambda *a, **kw: ("digest", "head", "base"))
    monkeypatch.setattr(review, "audit_diff_bloat", lambda *a, **kw: {
        "diff_bloat_passed": True, "diff_bloat_warnings": [], "diff_bloat_violations": [],
    })
    monkeypatch.setattr(review, "_is_cross_llm_enabled", lambda enabled: False)
    for target, status, verdict in (("empty", 0, "APPROVED"), ("binary", 1, "CHANGES_REQUESTED")):
        code, payload, report, cove = review.evaluate_review(str(tmp_path), target=target, offline=True)
        assert (code, payload["verdict"], payload["passed"]) == (status, verdict, status == 0)
        assert payload["findings_count"] == status * 2
        assert payload["critical_path_cross_review"]["cross_llm_status"] == "NOT_RUN"
        assert cove is None
        if status:
            assert [f["severity"] for f in payload["findings"]] == ["Must fix", "Must fix"]
            assert "9/10 bytes" in report
            assert all(f["line"] == 1 for f in payload["findings"])
            assert "ab" in payload["findings"][1]["what_is"]


def test_verdict_slice_receipt_threshold(tmp_path):
    from tools.orchestration.plan_review_provenance import _audit_solo_provenance

    def issues():
        findings = []
        _audit_solo_provenance(str(tmp_path), None, True, findings)
        return {f["code"]: f["severity"] for f in findings}

    assert issues()["MISSING_SOLO_RECEIPTS"] == "Must fix"
    path = tmp_path / "reports" / "tdd_mutation_receipt.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text("{", encoding="utf8")
    assert issues()["CORRUPT_SOLO_RECEIPT"] == "Must fix"
    for score in (79, 80):
        path.write_text(json.dumps({"mutation_score": score, "required_threshold": 80, "passed": True,
                                    "total_generated": 100}), encoding="utf8")
        assert issues().get("MUTATION_THRESHOLD_FAILED") == ("Must fix" if score == 79 else None)


def test_verdict_slice_provenance_routing(tmp_path, monkeypatch):
    from tools.orchestration import senior_code_review as review

    caller = review.CallerCompatibilityDTO((), (), (), (), False)
    broken = {"code": sorted(review._CALLER_AUDIT_CODES)[0], "title": "broken", "severity": "Must fix"}
    missing = {"code": "MISSING_SOLO_RECEIPTS", "title": "missing", "severity": "Must fix"}

    def diff(root, target):
        return ""

    def callers(**kwargs):
        kwargs["findings"].append(broken)
        return caller

    monkeypatch.setattr(review, "get_git_diff", diff)
    monkeypatch.setattr(review, "parse_diff", lambda text: [{"path": "a.py"}])
    monkeypatch.setattr(review, "analyze_diff", lambda *a: ([], 0))
    monkeypatch.setattr(review, "_audit_callers_and_cycles", callers)
    monkeypatch.setattr(review, "audit_plan_and_solo_execution", lambda **kw: (None, None, caller, [broken, missing]))
    monkeypatch.setattr(review, "compute_review_snapshot_digest", lambda *a, **kw: ("snapshot", "a", "b"))
    monkeypatch.setattr(review, "audit_diff_bloat", lambda *a, **kw: {
        "diff_bloat_passed": True, "diff_bloat_warnings": [], "diff_bloat_violations": [],
    })
    for milestone in (None, "M13"):
        session = review._ReviewSession(
            repo_dir=str(tmp_path), target="uncommitted", output_md=None, verify_report=False,
            plan_path=None, milestone_id=milestone, strict=True, strict_solo=False, receipt_out=None,
            require_mutation_receipt=True, decision_log_path=None, baseline_files=None,
            write_receipt=False, profile="auto", cross_llm=False, peer_reviews=None, offline=True,
        )
        session.load_profile()
        session.inspect_diff()
        session.audit_provenance()
        session.decide()
        assert [f.title for f in session.caller_lens_findings] == ["broken"]
        assert [f.title for f in session.plan_solo_lens_findings] == (["missing"] if milestone else [])
        assert session.must_count == (2 if milestone else 1)
        assert session.verdict == "CHANGES_REQUESTED"


def test_review_ast_analyzer_optional_import_guard_positive_negative_and_boundary(tmp_path):
    """Verify AST optional-import guard allows pure import guards and flags real swallowed exceptions."""
    from tools.orchestration.review_ast_analyzer import _analyze_python_ast_added

    benign_lines = [
        "try:",
        "    import optional_pkg",
        "except ImportError:",
        "    pass",
        "",
        "try:",
        "    from optional_pkg import helper",
        "except (ImportError, ModuleNotFoundError) as exc:",
        "    pass",
    ]
    benign_file = tmp_path / "benign.py"
    benign_file.write_text("\n".join(benign_lines) + "\n", encoding="utf-8")
    benign_findings = _analyze_python_ast_added(
        "benign.py",
        [(i + 1, ln) for i, ln in enumerate(benign_lines)],
        str(tmp_path),
        set(),
    )
    assert [f for f in benign_findings if "swallow" in f.title.lower() or "exception" in f.title.lower()] == []

    bad_samples = [
        ["try:", "    import optional_pkg", "except Exception:", "    pass"],
        ["try:", "    import optional_pkg", "except:", "    pass"],
        ["try:", "    import optional_pkg", "    do_work()", "except ImportError:", "    pass"],
        ["try:", "    import optional_pkg; do_work()", "except ImportError:", "    pass"],
        ["try:", "    import optional_pkg", "except (ImportError, ValueError):", "    pass"],
    ]
    for idx, lines in enumerate(bad_samples):
        sample = tmp_path / f"bad_{idx}.py"
        sample.write_text("\n".join(lines) + "\n", encoding="utf-8")
        findings = _analyze_python_ast_added(
            f"bad_{idx}.py",
            [(i + 1, ln) for i, ln in enumerate(lines)],
            str(tmp_path),
            set(),
        )
        swallowed = [f for f in findings if f.severity == "Must fix" and ("swallow" in f.title.lower() or "exception" in f.title.lower())]
        assert len(swallowed) == 1, f"Case {idx} must flag swallowed exception: {lines}"


def test_senior_code_review_humanize_full_context_and_severities(tmp_path):
    """Lines added inside an existing fenced code block must not trigger slop warnings,
    while added error/warning structural and QA slop map to Should fix / Nice to have."""
    md_fence = tmp_path / "guide.md"
    md_fence.write_text(
        "# Guide\n"
        "```python\n"
        "const res = leverage(data)\n"
        "return delve(res)\n"
        "```\n",
        encoding="utf-8",
    )
    fence_files = [
        {
            "path": "guide.md",
            "added_lines": [(3, "const res = leverage(data)"), (4, "return delve(res)")],
        }
    ]
    fence_findings, _ = analyze_diff(fence_files, str(tmp_path))
    assert [f for f in fence_findings if "AI writing slop" in f.title] == []

    md_slop = tmp_path / "notes.md"
    md_slop.write_text(
        "# Notes\n"
        "Great question! Let's break this down.\n"
        "Verify checkout works properly across various scenarios.\n",
        encoding="utf-8",
    )
    slop_files = [
        {
            "path": "notes.md",
            "added_lines": [
                (2, "Great question! Let's break this down."),
                (3, "Verify checkout works properly across various scenarios."),
            ],
        }
    ]
    slop_findings, _ = analyze_diff(slop_files, str(tmp_path))
    ai_findings = [f for f in slop_findings if "AI writing slop" in f.title]
    assert len(ai_findings) >= 3
    assert any(f.severity == "Should fix" for f in ai_findings)
    assert any(f.severity == "Nice to have" for f in ai_findings)
    assert len(ai_findings) <= 5

