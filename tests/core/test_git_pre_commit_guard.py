#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
tests/core/test_git_pre_commit_guard.py — Tests for Git Pre-Commit Guard (SEC-04 / Feature 23)
Validates secret scanning (Gate 6 patterns, allowlists, diff parsing) and author integrity pre-flight.
"""

import os
import sys
import tempfile
import unittest

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "tools"))

import git_pre_commit_guard


class TestGitPreCommitGuard(unittest.TestCase):
    """Test suite for pre-commit secret scanning and author checks."""

    def test_check_secrets_detects_github_pat_in_diff(self):
        dummy_pat = "gh" + "p_" + ("1234567890" * 3) + "123456"
        diff_text = f"""diff --git a/src/app.py b/src/app.py
--- a/src/app.py
+++ b/src/app.py
@@ -1,3 +1,4 @@
 import os
+GH_TOKEN = "{dummy_pat}"
 def run(): pass
"""
        violations = git_pre_commit_guard.check_secrets(diff_text=diff_text)
        self.assertGreaterEqual(len(violations), 1)
        self.assertEqual(violations[0][0], "src/app.py")
        self.assertIn("GitHub Personal Access Token", violations[0][2])

    def test_check_secrets_detects_aws_key_in_diff(self):
        dummy_aws = "AK" + "IA" + "IOSFODNN7EXAMPLE"
        diff_text = f"""diff --git a/config.py b/config.py
--- a/config.py
+++ b/config.py
@@ -1,2 +1,3 @@
+AWS_KEY = "{dummy_aws}"
"""
        violations = git_pre_commit_guard.check_secrets(diff_text=diff_text)
        self.assertGreaterEqual(len(violations), 1)
        self.assertIn("AWS Access Key ID", violations[0][2])

    def test_check_secrets_detects_stripe_key_in_diff(self):
        dummy_stripe = "sk_" + "live_" + "1234567890abcdef1234567890"
        diff_text = f"""diff --git a/billing.py b/billing.py
--- a/billing.py
+++ b/billing.py
@@ -1,2 +1,3 @@
+STRIPE_KEY = "{dummy_stripe}"
"""
        violations = git_pre_commit_guard.check_secrets(diff_text=diff_text)
        self.assertGreaterEqual(len(violations), 1)
        self.assertIn("Stripe Secret Key", violations[0][2])

    def test_check_secrets_detects_private_key_in_diff(self):
        diff_text = """diff --git a/certs/key.pem b/certs/key.pem
--- a/certs/key.pem
+++ b/certs/key.pem
@@ -0,0 +1,3 @@
+-----BEGIN RSA PRIVATE KEY-----
+MIIEowIBAAKCAQEA0...
+-----END RSA PRIVATE KEY-----
"""
        violations = git_pre_commit_guard.check_secrets(diff_text=diff_text)
        self.assertGreaterEqual(len(violations), 1)
        self.assertIn("Private Key Header", violations[0][2])

    def test_check_secrets_honors_gate6_allowlist_in_diff(self):
        dummy_pat = "gh" + "p_" + ("1234567890" * 3) + "123456"
        diff_text = f"""diff --git a/tests/fixture.py b/tests/fixture.py
--- a/tests/fixture.py
+++ b/tests/fixture.py
@@ -1,2 +1,3 @@
+DUMMY_TOKEN = "{dummy_pat}"  # gate6-allowlist: synthetic test fixture
"""
        violations = git_pre_commit_guard.check_secrets(diff_text=diff_text)
        self.assertEqual(len(violations), 0)

    def test_check_secrets_on_files_detects_secret_and_allows_gate6(self):
        dummy_pat = "gh" + "p_" + ("1234567890" * 3) + "123456"
        with tempfile.TemporaryDirectory() as td:
            bad_file = os.path.join(td, "bad.py")
            with open(bad_file, "w", encoding="utf-8") as f:
                f.write(f'API_KEY = "{dummy_pat}"\\n')

            good_file = os.path.join(td, "good.py")
            with open(good_file, "w", encoding="utf-8") as f:
                f.write(f'API_KEY = "{dummy_pat}"  # gate6-allowlist: test\\n')

            clean_file = os.path.join(td, "clean.py")
            with open(clean_file, "w", encoding="utf-8") as f:
                f.write('def get_key(): return os.environ.get("API_KEY")\n')

            # bad_file has violation
            v_bad = git_pre_commit_guard.check_secrets(files=[bad_file])
            self.assertEqual(len(v_bad), 1)
            self.assertEqual(v_bad[0][0], bad_file)

            # good_file with allowlist has 0 violations
            v_good = git_pre_commit_guard.check_secrets(files=[good_file])
            self.assertEqual(len(v_good), 0)

            # clean_file has 0 violations
            v_clean = git_pre_commit_guard.check_secrets(files=[clean_file])
            self.assertEqual(len(v_clean), 0)

    def test_check_secrets_detects_jwt_in_diff(self):
        dummy_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
        diff_text = f"""diff --git a/auth.py b/auth.py
--- a/auth.py
+++ b/auth.py
@@ -1,2 +1,3 @@
+TOKEN = "{dummy_jwt}"
"""
        violations = git_pre_commit_guard.check_secrets(diff_text=diff_text)
        self.assertGreaterEqual(len(violations), 1)
        self.assertIn("JSON Web Token (JWT)", violations[0][2])

    def test_check_secrets_detects_telegram_bot_token_and_gate6_parity(self):
        from tools.core.gates.gate_06_credentials import gate_6_credential_security

        dummy_tg = "1234567890" + ":" + "AA" + ("A1b2C3d4E5f" * 3)
        diff_text = f"""diff --git a/bot.py b/bot.py
--- a/bot.py
+++ b/bot.py
@@ -1,2 +1,3 @@
+BOT_TOKEN = "{dummy_tg}"
"""
        violations = git_pre_commit_guard.check_secrets(diff_text=diff_text)
        self.assertGreaterEqual(len(violations), 1)
        self.assertIn("Telegram Bot Token", violations[0][2])

        # Boundary: short colon strings & env lookups must not false-positive
        clean_diff = """diff --git a/bot.py b/bot.py
+++ b/bot.py
@@ -1,2 +1,3 @@
+BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
+NOT_A_TOKEN = "12345678:short_value"
"""
        self.assertEqual(len(git_pre_commit_guard.check_secrets(diff_text=clean_diff)), 0)

        # Gate 6 directory scan parity (blocks leaked token, allows # gate6-allowlist)
        with tempfile.TemporaryDirectory() as td:
            leaked = os.path.join(td, "leaked.py")
            with open(leaked, "w", encoding="utf-8") as f:
                f.write(f'TG = "{dummy_tg}"\n')
            self.assertFalse(gate_6_credential_security(td, mode="TARGET"))

            with open(leaked, "w", encoding="utf-8") as f:
                f.write(f'TG = "{dummy_tg}"  # gate6-allowlist: synthetic test\n')
            self.assertTrue(gate_6_credential_security(td, mode="TARGET"))

    def test_check_author_integrity_detects_missing_headers(self):
        with tempfile.TemporaryDirectory() as td:
            missing_header_file = os.path.join(td, "script.py")
            with open(missing_header_file, "w", encoding="utf-8") as f:
                f.write('print("hello world")\n')

            valid_header_file = os.path.join(td, "valid.py")
            with open(valid_header_file, "w", encoding="utf-8") as f:
                f.write('# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>\n# SPDX-License-Identifier: MIT\nprint("hello")\n')

            v_missing = git_pre_commit_guard.check_author_integrity([missing_header_file])
            self.assertEqual(len(v_missing), 1)
            self.assertIn("Missing mandatory SPDX author header", v_missing[0])

            v_valid = git_pre_commit_guard.check_author_integrity([valid_header_file])
            self.assertEqual(len(v_valid), 0)

    def test_check_no_verify_attempt(self):
        self.assertFalse(git_pre_commit_guard.check_no_verify_attempt(["--no-verify"]))
        self.assertFalse(git_pre_commit_guard.check_no_verify_attempt(["-n"]))
        self.assertTrue(git_pre_commit_guard.check_no_verify_attempt(["-m", "feat: my commit"]))

    def test_check_project_state_invariants_valid_and_corrupt(self):
        with tempfile.TemporaryDirectory() as td:
            # 1. No state file -> empty violations
            self.assertEqual(git_pre_commit_guard.check_project_state_invariants(td), [])

            # 2. Corrupt json file -> violation caught
            json_file = os.path.join(td, "project_state.json")
            with open(json_file, "w", encoding="utf-8") as f:
                f.write("not valid json {")
            v_corrupt = git_pre_commit_guard.check_project_state_invariants(td)
            self.assertGreaterEqual(len(v_corrupt), 1)
            self.assertIn("corrupted or invalid JSON", v_corrupt[0])

            # 3. Valid json conforming to schema
            with open(json_file, "w", encoding="utf-8") as f:
                f.write('{"schema_version": "1.1.0", "project": "demo", "tasks": []}')
            v_valid = git_pre_commit_guard.check_project_state_invariants(td)
            self.assertEqual(len(v_valid), 0)

            # 4. Ephemeral worktree project name rejected
            with open(json_file, "w", encoding="utf-8") as f:
                f.write('{"schema_version": "1.1.0", "project": "implement-foo-1797856935", "tasks": []}')
            v_wt = git_pre_commit_guard.check_project_state_invariants(td)
            self.assertTrue(any("ephemeral worktree project name" in msg for msg in v_wt))

            # 5. Drift outside merge still fails with actionable hint
            md_file = os.path.join(td, "PROJECT_STATE.md")
            with open(json_file, "w", encoding="utf-8") as f:
                f.write('{"schema_version": "1.1.0", "project": "Synapse Hub", "tasks": []}')
            with open(md_file, "w", encoding="utf-8") as f:
                f.write("# Project Execution State\n\n- **Project:** `OtherName`\n")
            v_drift = git_pre_commit_guard.check_project_state_invariants(td)
            self.assertTrue(any("Desynchronization drift" in msg and "project_state.py" in msg for msg in v_drift))

            # 6. During merge with gitignored PROJECT_STATE.md and valid SOT, auto-syncs MD and passes
            os.makedirs(os.path.join(td, ".git"), exist_ok=True)
            with open(os.path.join(td, ".gitignore"), "w", encoding="utf-8") as f:
                f.write("PROJECT_STATE.md\n")
            with open(os.path.join(td, ".git", "MERGE_HEAD"), "w", encoding="utf-8") as f:
                f.write("0" * 40 + "\n")
            from unittest.mock import patch as _patch
            with _patch.object(git_pre_commit_guard, "_is_path_gitignored", return_value=True):
                v_merge = git_pre_commit_guard.check_project_state_invariants(td)
            self.assertEqual(v_merge, [])
            with open(md_file, "r", encoding="utf-8") as f:
                self.assertIn("- **Project:** `Synapse Hub`", f.read())

            # 7. During merge with NON-gitignored PROJECT_STATE.md, drift is NOT auto-overwritten
            with open(md_file, "w", encoding="utf-8") as f:
                f.write("# Project Execution State\n\n- **Project:** `StaleTracked`\n")
            with _patch.object(git_pre_commit_guard, "_is_path_gitignored", return_value=False):
                v_not_ignored = git_pre_commit_guard.check_project_state_invariants(td)
            self.assertTrue(any("Desynchronization drift" in msg for msg in v_not_ignored))

            # 8. Helper boundary: unreadable/directory gitdir and non-git check-ignore return False
            self.assertFalse(git_pre_commit_guard._is_path_gitignored(os.path.join(td, "no_such_dir"), "PROJECT_STATE.md"))
            bad_wt = os.path.join(td, "bad_wt")
            os.makedirs(bad_wt, exist_ok=True)
            os.makedirs(os.path.join(bad_wt, ".git"), exist_ok=True)
            self.assertFalse(git_pre_commit_guard._is_git_merge_in_progress(bad_wt))
            from unittest.mock import patch
            with patch("builtins.open", side_effect=OSError("unreadable")):
                wt_file_dir = os.path.join(td, "wt_err")
                os.makedirs(wt_file_dir, exist_ok=True)
                self.assertFalse(git_pre_commit_guard._is_git_merge_in_progress(wt_file_dir))
            wt_file_dir2 = os.path.join(td, "wt_err2")
            os.makedirs(wt_file_dir2, exist_ok=True)
            with open(os.path.join(wt_file_dir2, ".git"), "w", encoding="utf-8") as f:
                f.write("gitdir: .git/worktrees/x\n")
            orig_open = open
            def _fail_git_file(path, *a, **kw):
                if str(path).endswith(os.path.join("wt_err2", ".git")):
                    raise OSError("boom")
                return orig_open(path, *a, **kw)
            with patch("builtins.open", side_effect=_fail_git_file):
                self.assertFalse(git_pre_commit_guard._is_git_merge_in_progress(wt_file_dir2))
            with patch("subprocess.run", side_effect=OSError("no git")):
                self.assertFalse(git_pre_commit_guard._is_path_gitignored(td, "PROJECT_STATE.md"))

    def test_check_forbidden_paths_detects_in_diff(self):
        dummy_user = "/U" + "sers/dev/workspace"
        diff_text = f"""diff --git a/config.py b/config.py
--- a/config.py
+++ b/config.py
@@ -1,2 +1,3 @@
+LOCAL_PATH = "{dummy_user}"
"""
        violations = git_pre_commit_guard.check_forbidden_paths(diff_text=diff_text)
        self.assertEqual(len(violations), 1)
        self.assertEqual(violations[0][0], "config.py")
        self.assertEqual(violations[0][2], "/U" + "sers/")

    def test_check_forbidden_paths_ignores_unmodified_context(self):
        dummy_old = "/U" + "sers/old/path"
        dummy_ctx = "/U" + "sers/existing/context/line"
        diff_text = f"""diff --git a/config.py b/config.py
--- a/config.py
+++ b/config.py
@@ -1,3 +1,3 @@
-{dummy_old}
+/valid/relative/path
 {dummy_ctx}
"""
        violations = git_pre_commit_guard.check_forbidden_paths(diff_text=diff_text)
        # Should not flag unmodified context line or deleted line
        self.assertEqual(len(violations), 0)

    def test_check_forbidden_paths_full_file_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            bad_file = os.path.join(td, "bad.py")
            dummy_home = "/h" + "ome/runner/code"
            with open(bad_file, "w", encoding="utf-8") as f:
                f.write(f'PATH = "{dummy_home}"\n')

            violations = git_pre_commit_guard.check_forbidden_paths(files=[bad_file])
            self.assertEqual(len(violations), 1)
            self.assertEqual(violations[0][2], "/h" + "ome/")

    def test_hub_pollution_guard_allows_hub_tools_and_blocks_target_tests(self):
        # Positive: Hub internal CLI tools (tools/core/test_*.py), Hub tests/, and examples/ are allowed
        allowed = [
            "tools/hub/test_memory_os.py",
            "tools/core/test_impact.py",
            "tests/core/test_wave3_skill_integrity.py",
            "examples/playwright-crm-suite/tests/login.spec.ts",
            "scratch/test_probe.py",
        ]
        self.assertEqual(git_pre_commit_guard.find_hub_polluting_files(allowed), [])

        # Negative: target-project business test files remain blocked
        polluting = [
            "e2e/checkout.spec.ts",
            "Scripts/TC-01.groovy",
            "test_checkout.py",
            "cypress/e2e/app.cy.ts",
        ]
        self.assertEqual(git_pre_commit_guard.find_hub_polluting_files(polluting), polluting)

        # Boundary: empty list
        self.assertEqual(git_pre_commit_guard.find_hub_polluting_files([]), [])

def test_vscode_unit_positive_and_cli_pom_resilience(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "skills_manifest.json").write_text("{}")
    (tmp_path / ".agents").mkdir()
    unit = "editors/vscode/tests/linter.test.js"
    path = tmp_path / unit
    path.parent.mkdir(parents=True)
    fixture = (
        "const test = require('node:test');\n"
        "const lint = require('../src/linter');\n"
        "const sample = \"page.getByTestId('fixture')\";\n"
    )
    path.write_text(fixture)
    assert git_pre_commit_guard.is_test_script(unit)
    assert git_pre_commit_guard.find_hub_polluting_files([unit, unit.replace("/", "\\")]) == []
    assert git_pre_commit_guard.check_scripts_clean_pom([unit]) == []
    path.write_text(fixture + "page.getByLabel('real');\n")
    errors = git_pre_commit_guard.check_scripts_clean_pom([unit])
    assert len(errors) == 1 and errors[0][:2] == (unit, 4)
    (tmp_path / "skills_manifest.json").rename(tmp_path / "other.json")
    assert len(git_pre_commit_guard.check_scripts_clean_pom([unit])) == 2


def test_vscode_unit_negative_external_tests_and_boundary_empty(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = "editors/vscode/tests/"
    blocked = [root + suffix for suffix in ("login.spec.js", "login.cy.js", "e2e/login.test.js",
               "node_modules/module.test.js", "empty.test.js", "missing.test.js",
               "checkout.test.js", "standalone.test.js", "pages.test.ts")]
    blocked.append("client/editors/vscode/tests/linter.test.js")
    for name in blocked:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if name.endswith("missing.test.js"):
            continue
        code = "const test = require('node:test');\nconst lint = require('../src/linter');"
        if name.endswith("empty.test.js"):
            code = ""
        elif name.endswith("checkout.test.js"):
            code = "const test = require('@playwright/test');\nconst lint = require('../src/linter');"
        elif name.endswith("standalone.test.js"):
            code = "const test = require('node:test');"
        path.write_text(code)
    assert git_pre_commit_guard.find_hub_polluting_files(blocked) == blocked
    assert git_pre_commit_guard.find_hub_polluting_files([]) == []


def test_vscode_unit_preserves_other_pom_checks(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "skills_manifest.json").write_text("{}")
    (tmp_path / ".agents").mkdir()
    unit = "editors/vscode/tests/rules.test.js"
    path = tmp_path / unit
    path.parent.mkdir(parents=True)
    path.write_text(
        "const test = require('node:test');\n"
        "const lint = require('../src/linter');\n"
        "// page.getByRole('button'); xpath=//button\n"
        "const url = 'https://example.org'; // reference endpoint\n"
        "findTestObject('login');\n"
        "const selector = 'xpath=//button';\n"
        "const sample = \"page.getByText('fixture')\"; frame.getByTitle('live');\n"
    )
    findings = git_pre_commit_guard.check_scripts_clean_pom([unit, 'README.md', 'missing.test.js'])
    assert [row[1] for row in findings] == [5, 6, 6, 7]
    assert "Raw XPath" in findings[2][2] and "semantic locator" in findings[3][2]


def test_vscode_unit_rejects_linked_or_invalid_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    unit = "editors/vscode/tests/guard.test.js"
    path = tmp_path / unit
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\xff")
    assert git_pre_commit_guard.find_hub_polluting_files([unit]) == [unit]
    path.write_text("const test = require('node:test');\nconst lint = require('../src/linter');")
    assert git_pre_commit_guard.find_hub_polluting_files([unit]) == []
    with monkeypatch.context() as linked:
        linked.setattr(os.path, "islink", lambda name: name == unit)
        assert git_pre_commit_guard.find_hub_polluting_files([unit]) == [unit]


def test_check_high_confidence_slop_blocks_error_only_and_exempts_fixtures():
    """High-confidence slop guard blocks severity=='error' on added .md lines and skips warnings/exemptions."""
    diff_error = (
        "diff --git a/docs/guide.md b/docs/guide.md\n"
        "--- a/docs/guide.md\n"
        "+++ b/docs/guide.md\n"
        "@@ -1,1 +1,3 @@\n"
        " # Guide\n"
        "+Great question! As an AI language model, I can help.\n"
        "+We leverage tools to optimize queries.\n"
    )
    violations = git_pre_commit_guard.check_high_confidence_slop(["docs/guide.md"], diff_text=diff_error)
    assert len(violations) >= 1
    assert all(v[0] == "docs/guide.md" and v[1] == 2 for v in violations)

    # Warning-only and info-only prose must NOT block commits
    diff_warn = (
        "diff --git a/docs/warn.md b/docs/warn.md\n"
        "--- a/docs/warn.md\n"
        "+++ b/docs/warn.md\n"
        "@@ -1,0 +1,1 @@\n"
        "+We leverage tools to optimize queries.\n"
    )
    assert git_pre_commit_guard.check_high_confidence_slop(["docs/warn.md"], diff_text=diff_warn) == []

    # Exempt files and non-markdown files must NOT block
    assert (
        git_pre_commit_guard.check_high_confidence_slop(
            [".synapse/plans/draft.md", "tests/lint/test_humanize_linter.py", "src/app.py"],
            diff_text=diff_error.replace("docs/guide.md", ".synapse/plans/draft.md"),
        )
        == []
    )


if __name__ == "__main__":
    unittest.main()
