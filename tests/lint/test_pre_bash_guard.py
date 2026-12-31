#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/lint/test_pre_bash_guard.py — Unit Tests for Active Pre-Tool Shell Guard
"""

import os
import sys
import unittest
from unittest.mock import patch

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

from pre_bash_guard import validate_shell_command, main


class TestPreBashGuard(unittest.TestCase):
    """Verifies security and scope invariants of pre_bash_guard."""

    def test_benign_commands_approved(self):
        """Verifies harmless development commands are allowed."""
        cmds = [
            "git status",
            "git diff",
            "python tools/verify_all.py --mode hub",
            "ruff check .",
            "pytest tests/contrib/test_tools.py -q",
        ]
        for c in cmds:
            ok, reason = validate_shell_command(c, cwd=REPO_ROOT)
            self.assertTrue(ok, f"Command should be approved: {c} ({reason})")

    def test_destructive_rm_rf_blocked(self):
        """Verifies destructive rm -rf commands are blocked."""
        bad_cmds = [
            "rm -rf /",
            "rm -rf ~",
            "rm -rf *",
            "rm -fr /",
            "Remove-Item -Recurse -Force C:\\",
            "rmdir /s /q C:\\",
        ]
        for c in bad_cmds:
            ok, reason = validate_shell_command(c)
            self.assertFalse(ok, f"Destructive command must be blocked: {c}")
            self.assertIn("SECURITY_VIOLATION", reason)

    def test_force_push_protected_branches_blocked(self):
        """Verifies git force push to main/master/develop is blocked."""
        bad_pushes = [
            "git push -f origin main",
            "git push --force origin master",
            "git push -f origin develop",
            "git push --force-with-lease origin main",
        ]
        for c in bad_pushes:
            ok, reason = validate_shell_command(c)
            self.assertFalse(ok, f"Force push must be blocked: {c}")
            self.assertIn("SAFETY_VIOLATION", reason)

    def test_hub_scope_isolation_blocked(self):
        """Lesson Learned #7 & #8: Target test runners executed in Hub root must be blocked."""
        hub_bad_cmds = [
            "playwright test",
            "npx playwright test",
            "cypress run",
            "npx cypress open",
            "mvn test",
            "gradle test",
        ]
        for c in hub_bad_cmds:
            ok, reason = validate_shell_command(c, cwd=REPO_ROOT)
            self.assertFalse(ok, f"Target runner in Hub root must be blocked: {c}")
            self.assertIn("SCOPE_VIOLATION", reason)

        # Same command in external target project must be allowed
        target_dir = os.path.join(REPO_ROOT, "..", "external_target_project")
        ok_ext, _ = validate_shell_command("playwright test", cwd=target_dir)
        self.assertTrue(ok_ext, "Target runner in client project workspace should be allowed")

    def test_ask_first_human_confirmation_enforced(self):
        """Verifies Rule 9 (Ask First) blocks unconfirmed test deletions and dependency mutations."""
        unconfirmed_cmds = [
            "rm -rf tests/",
            "rm -rf fixtures/",
            "npm install lodash",
            "rm BasePage.ts",
        ]
        for c in unconfirmed_cmds:
            ok, reason = validate_shell_command(c, cwd=REPO_ROOT)
            self.assertFalse(ok, f"Command must require confirmation: {c}")
            self.assertIn("HUMAN_CONFIRMATION_REQUIRED", reason)

        # When confirmed by user (SYNAPSE_USER_CONFIRMED=1), it is approved
        with patch.dict(os.environ, {"SYNAPSE_USER_CONFIRMED": "1"}):
            ok_conf, _ = validate_shell_command("npm install lodash", cwd=REPO_ROOT)
            self.assertTrue(ok_conf, "Confirmed package installation should pass pre-bash guard")

    def test_cli_execution_text_and_json(self):
        """Verifies CLI return codes and formats."""
        with patch.object(sys, "argv", ["pre_bash_guard.py", "git status"]):
            code = main()
            self.assertEqual(code, 0)

        with patch.object(sys, "argv", ["pre_bash_guard.py", "rm -rf /"]):
            code = main()
            self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()


def test_m3_positive_lexer_env_wrapper_and_precedence():
    """Positive: conservative lexer splits operators, peels env/timeout wrappers, and enforces 5-state precedence."""
    from dataclasses import FrozenInstanceError
    import pytest
    import tools.lint.pre_bash_guard as pbg

    assert hasattr(pbg, "LexedShellSegmentDTO"), "LexedShellSegmentDTO missing"
    assert hasattr(pbg, "lex_shell_for_permissions"), "lex_shell_for_permissions missing"
    assert hasattr(pbg, "contains_unattestable_construct"), "contains_unattestable_construct missing"
    assert hasattr(pbg, "evaluate_permission_precedence"), "evaluate_permission_precedence missing"

    segs = pbg.lex_shell_for_permissions('FOO="a b" timeout 30 pytest -q && git status |& cat')
    assert len(segs) == 3
    assert segs[0].env_prefixes == ('FOO="a b"',)
    assert segs[0].executable == "pytest"
    assert segs[0].args == ("-q",)
    assert segs[0].verdict == "default"
    assert segs[0].unattestable_reason is None
    assert segs[1].executable == "git"
    assert segs[2].executable == "cat"
    with pytest.raises(FrozenInstanceError):
        segs[0].executable = "tampered"  # type: ignore[misc]

    # Single-level shell wrapper unwrap (sh -c)
    wrapped = pbg.lex_shell_for_permissions('bash -c "git status && echo ok"')
    assert len(wrapped) == 2
    assert wrapped[0].executable == "git"
    assert wrapped[1].executable == "echo"

    # Precedence: deny > defer > ask > allow > default
    assert pbg.evaluate_permission_precedence(["allow", "default"]) == "allow"
    assert pbg.evaluate_permission_precedence(["allow", "ask", "default"]) == "ask"
    assert pbg.evaluate_permission_precedence(["allow", "ask", "defer"]) == "defer"
    assert pbg.evaluate_permission_precedence(["defer", "deny", "allow"]) == "deny"
    assert pbg.evaluate_permission_precedence([]) == "default"


def test_m3_negative_unattestable_heredoc_and_substitutions():
    """Negative: heredoc, command/process substitutions, ANSI-C quoting, and fish (cmd) are flagged."""
    import tools.lint.pre_bash_guard as pbg

    assert hasattr(pbg, "contains_unattestable_construct")
    assert pbg.contains_unattestable_construct("cat <<EOF\nhello\nEOF") == "heredoc"
    assert pbg.contains_unattestable_construct("cat <<< 'hi'") == "heredoc"
    assert pbg.contains_unattestable_construct("echo $(whoami)") == "command_substitution"
    assert pbg.contains_unattestable_construct("echo `date`") == "command_substitution"
    assert pbg.contains_unattestable_construct("diff <(ls a) <(ls b)") == "process_substitution"
    assert pbg.contains_unattestable_construct("echo $'hi\\nthere'") == "ansi_c_quote"
    assert pbg.contains_unattestable_construct("echo (whoami)", dialect="fish") == "fish_substitution"
    assert pbg.contains_unattestable_construct("echo (whoami)", dialect="posix") is None
    assert pbg.contains_unattestable_construct("echo '$(literal)'") is None

    segs = pbg.lex_shell_for_permissions("echo $(whoami)")
    assert segs[0].unattestable_reason == "command_substitution"
    assert segs[0].verdict == "defer"


def test_m3_boundary_empty_stdbuf_sudo_and_nested_cap():
    """Boundary: empty cmd, stdbuf/sudo not peeled as safe wrappers, and wrapper recursion capped at 1."""
    import tools.lint.pre_bash_guard as pbg

    assert hasattr(pbg, "lex_shell_for_permissions")
    assert pbg.lex_shell_for_permissions("") == ()
    assert pbg.lex_shell_for_permissions("   ") == ()
    # stdbuf and sudo must NOT be peeled
    stdbuf_segs = pbg.lex_shell_for_permissions("stdbuf -o0 pytest -q")
    assert stdbuf_segs[0].executable == "stdbuf"
    sudo_segs = pbg.lex_shell_for_permissions("sudo ls /tmp")
    assert sudo_segs[0].executable == "sudo"
    # Nested bash -c inside sh -c stops unwrapping at depth 1
    deep = pbg.lex_shell_for_permissions("sh -c 'bash -c \"echo hi\"'")
    assert deep[0].executable == "bash"


def test_m3_resilience_guard_preserves_deny_rules_with_lexer():
    """CLI/Resilience: normalize_and_inspect_shell handles fish/newline/quoted pipes and blocks rm -rf /."""
    import tools.lint.pre_bash_guard as pbg

    ok_v = pbg.normalize_and_inspect_shell('echo "a && b"; git status')
    assert ok_v.allowed is True
    assert ok_v.inspected_segments == 2

    deny_v = pbg.normalize_and_inspect_shell("FOO=1 timeout 10 rm -rf /")
    assert deny_v.allowed is False
    assert deny_v.violation_code == "SECURITY_VIOLATION"

    # Unquoted newline separates segments cleanly
    nl_segs = pbg.lex_shell_for_permissions("echo one\necho two")
    assert len(nl_segs) == 2
    assert nl_segs[0].executable == "echo"
    assert nl_segs[1].args == ("two",)
