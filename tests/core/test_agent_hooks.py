#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario TDD Suite for M1: Native Agent Lifecycle Hooks (PreToolUse / PostToolUse)."""

from dataclasses import FrozenInstanceError
import json
import os
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
import unittest

import pytest
from unittest.mock import patch

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.core.agent_hooks import (
    AgentHookVerdictDTO,
    build_claude_hooks_settings,
    run_post_edit_hook,
    run_pre_bash_from_payload,
    sync_claude_hooks,
)
import tools.core.agent_hooks as ah
import tools.core.sync_agent_rules as sar


class TestAgentHooks(unittest.TestCase):
    def test_agent_hooks_positive(self):
        """Positive: clean Python/text files pass PostToolUse hook, DTO is frozen, and sync writes .claude/settings.json."""
        with tempfile.TemporaryDirectory() as tmpdir:
            sample = os.path.join(tmpdir, "clean_helper.py")
            with open(sample, "w", encoding="utf-8") as fh:
                fh.write("def add_numbers(a: int, b: int) -> int:\n    return a + b\n")

            verdict = run_post_edit_hook(sample, repo_root=tmpdir)
            self.assertIsInstance(verdict, AgentHookVerdictDTO)
            self.assertEqual(verdict.hook_event, "PostToolUse")
            self.assertTrue(verdict.passed)
            self.assertEqual(verdict.violations_count, 0)
            self.assertEqual(verdict.remediation_hints, [])
            self.assertEqual(verdict.warnings_count, 0)
            self.assertEqual(verdict.warnings, [])
            with self.assertRaises(FrozenInstanceError):
                verdict.passed = False  # type: ignore[misc]

            # Relative path with default repo_root="" resolves against REPO_ROOT even from another cwd
            prev_cwd = os.getcwd()
            try:
                os.chdir(tmpdir)
                rel_verdict = run_post_edit_hook("tools/core/agent_hooks.py")
            finally:
                os.chdir(prev_cwd)
            self.assertTrue(rel_verdict.passed)

            # Default check_only=False writes .claude/settings.json
            drift = sync_claude_hooks(repo_root=tmpdir)
            self.assertFalse(drift)
            settings_path = os.path.join(tmpdir, ".claude", "settings.json")
            self.assertTrue(os.path.isfile(settings_path))
            with open(settings_path, "r", encoding="utf-8") as fh:
                cfg = json.load(fh)
            self.assertIn("hooks", cfg)
            self.assertIn("PreToolUse", cfg["hooks"])
            self.assertIn("PostToolUse", cfg["hooks"])
            self.assertFalse(sync_claude_hooks(repo_root=tmpdir, check_only=True))

            # PreToolUse allow verdict
            allow_res = run_pre_bash_from_payload({"tool_input": {"command": "pytest tests/core/test_agent_hooks.py"}})
            self.assertEqual(allow_res["permissionDecision"], "allow")

    def test_agent_hooks_negative(self):
        """Negative: UTF-8 BOM, SyntaxError, swallowed exceptions, and unsafe PreToolUse commands are rejected."""
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_file = os.path.join(tmpdir, "broken_test.py")
            with open(bad_file, "wb") as fh:
                fh.write(
                    b"\xef\xbb\xbfdef test_bad():\n    try:\n        x = 1\n    except Exception:\n        pass\n"
                )

            verdict = run_post_edit_hook(bad_file, repo_root=tmpdir)
            self.assertFalse(verdict.passed)
            self.assertGreaterEqual(verdict.violations_count, 2)
            joined = " | ".join(verdict.remediation_hints).lower()
            self.assertIn("bom", joined)
            self.assertIn("swallowed", joined)

            syntax_file = os.path.join(tmpdir, "syntax_err.py")
            with open(syntax_file, "w", encoding="utf-8") as fh:
                fh.write("def broken(:\n    pass\n")
            syn_verdict = run_post_edit_hook(syntax_file, repo_root=tmpdir)
            self.assertFalse(syn_verdict.passed)
            self.assertTrue(any("syntax" in h.lower() for h in syn_verdict.remediation_hints))

            # Check drift detection when .claude/settings.json is missing
            self.assertTrue(sync_claude_hooks(repo_root=tmpdir, check_only=True))

        # PreToolUse deny via tool_input and top-level command
        deny_nested = run_pre_bash_from_payload({"tool_input": {"command": "rm -rf /"}})
        self.assertEqual(deny_nested["permissionDecision"], "deny")
        deny_flat = run_pre_bash_from_payload({"command": "rm -rf /"})
        self.assertEqual(deny_flat["permissionDecision"], "deny")
        non_dict = run_pre_bash_from_payload(["invalid"])  # type: ignore[arg-type]
        self.assertEqual(non_dict["permissionDecision"], "allow")

    def test_agent_hooks_boundary(self):
        """Boundary: empty path raises ValueError; missing target & non-Python files behave cleanly."""
        with self.assertRaises(ValueError):
            run_post_edit_hook("")

        with tempfile.TemporaryDirectory() as tmpdir:
            missing = os.path.join(tmpdir, "does_not_exist.py")
            verdict = run_post_edit_hook(missing, repo_root=tmpdir)
            self.assertFalse(verdict.passed)
            self.assertEqual(verdict.violations_count, 1)
            self.assertIn("not found", verdict.remediation_hints[0].lower())

            # Non-Python file with invalid Python syntax is not parsed as Python
            txt_file = os.path.join(tmpdir, "notes.txt")
            with open(txt_file, "w", encoding="utf-8") as fh:
                fh.write("def broken(:\n")
            txt_verdict = run_post_edit_hook(txt_file, repo_root=tmpdir)
            self.assertTrue(txt_verdict.passed)

            payload = build_claude_hooks_settings()
            self.assertEqual(payload["hooks"]["PreToolUse"][0]["matcher"], "Bash")
            self.assertEqual(payload["hooks"]["PostToolUse"][0]["matcher"], "Edit|Write|MultiEdit")

    def test_agent_hooks_cli_and_resilience(self):
        """CLI & Resilience: --post-edit, --post-edit-stdin, and --pre-bash-stdin JSON interfaces."""
        hook_script = os.path.join(REPO_ROOT, "tools", "core", "agent_hooks.py")
        with tempfile.TemporaryDirectory() as tmpdir:
            target = os.path.join(tmpdir, "ok.py")
            with open(target, "w", encoding="utf-8") as fh:
                fh.write("VALUE = 42\n")
            proc = run_cli_inprocess(
                [sys.executable, hook_script, "--post-edit", target, "--repo-root", tmpdir, "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["hook_event"], "PostToolUse")
            self.assertTrue(data["passed"])
            self.assertEqual(data["violations_count"], 0)

            stdin_post = run_cli_inprocess(
                [sys.executable, hook_script, "--post-edit-stdin", "--repo-root", tmpdir, "--json"],
                input=json.dumps({"tool_input": {"file_path": target}}),
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(stdin_post.returncode, 0, stdin_post.stderr)
            self.assertTrue(json.loads(stdin_post.stdout)["passed"])

            stdin_pre = run_cli_inprocess(
                [sys.executable, hook_script, "--pre-bash-stdin", "--repo-root", tmpdir, "--json"],
                input=json.dumps({"tool_input": {"command": "rm -rf /"}}),
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(stdin_pre.returncode, 2)
            self.assertEqual(json.loads(stdin_pre.stdout)["permissionDecision"], "deny")
            self.assertTrue(callable(sar.sync_all))

    def test_multi_ide_hooks_and_warning_surfacing(self):
        """M1: portable interpreter, multi-IDE hook manifests, and non-blocking WARNING capture."""
        resolved = ah.resolve_python_command()
        self.assertIn(resolved, ("python", "python3", os.path.basename(sys.executable)))
        self.assertEqual(ah.resolve_python_command("  py  "), "py")

        with patch("shutil.which", return_value=None):
            self.assertEqual(ah.resolve_python_command(), os.path.basename(sys.executable) or "python")

        bundle = ah.build_multi_ide_hooks(python_cmd="python")
        self.assertIsInstance(bundle, ah.MultiIdeHookBundleDTO)
        with self.assertRaises(FrozenInstanceError):
            bundle.python_executable = "mutated"  # type: ignore[misc]
        self.assertEqual(bundle.python_executable, "python")
        self.assertIn(".claude/settings.json", bundle.manifests)
        self.assertEqual(bundle.manifests[".codex/hooks.json"]["hooks"]["SessionStart"][0]["matcher"], "compact")
        self.assertEqual(bundle.manifests[".cursor/hooks.json"]["version"], 1)
        self.assertTrue(bundle.manifests["ai-agents/hooks/hooks.json"]["synapse-lifecycle-guard"]["enabled"])
        self.assertIn("python tools/core/agent_hooks.py", json.dumps(bundle.manifests))
        self.assertIn("manifests", bundle.to_dict())

        with tempfile.TemporaryDirectory() as tmpdir:
            # Merging ai-agents/hooks/hooks.json preserves pre-existing custom keys
            ag_hooks = os.path.join(tmpdir, "ai-agents", "hooks", "hooks.json")
            os.makedirs(os.path.dirname(ag_hooks), exist_ok=True)
            with open(ag_hooks, "w", encoding="utf-8") as fh:
                json.dump({"custom-user-hook": {"enabled": True}}, fh)
            self.assertFalse(ah.sync_multi_ide_hooks(repo_root=tmpdir, hosts=["antigravity"], python_cmd="python"))
            merged_ag = json.load(open(ag_hooks, encoding="utf-8"))
            self.assertIn("custom-user-hook", merged_ag)
            self.assertIn("synapse-lifecycle-guard", merged_ag)
            # Explicit python_cmd overrides default; subsequent overwrite reuses existing directory
            self.assertFalse(ah.sync_multi_ide_hooks(repo_root=tmpdir, hosts=["claude"], python_cmd="py"))
            claude_file = os.path.join(tmpdir, ".claude", "settings.json")
            self.assertIn("py tools/core/agent_hooks.py", open(claude_file, encoding="utf-8").read())
            self.assertTrue(ah.sync_multi_ide_hooks(repo_root=tmpdir, hosts=["claude"], check_only=True))
            self.assertFalse(ah.sync_multi_ide_hooks(repo_root=tmpdir, hosts=["claude"]))
            self.assertIn("python3 tools/core/agent_hooks.py", open(claude_file, encoding="utf-8").read())

            drift = ah.sync_multi_ide_hooks(repo_root=tmpdir, hosts=["claude", "cursor"], python_cmd="python")
            self.assertFalse(drift)
            cursor_file = os.path.join(tmpdir, ".cursor", "hooks.json")
            self.assertTrue(os.path.isfile(cursor_file))
            self.assertIn("python tools/core/agent_hooks.py", open(cursor_file, encoding="utf-8").read())
            self.assertFalse(
                ah.sync_multi_ide_hooks(
                    repo_root=tmpdir, hosts=["claude", "cursor"], python_cmd="python", check_only=True
                )
            )
            with self.assertRaises(ValueError):
                ah.sync_multi_ide_hooks(repo_root=tmpdir, hosts=["unknown_ide"])
            with self.assertRaises(ValueError):
                ah.sync_multi_ide_hooks(repo_root=tmpdir, hosts=[])

            warn_file = os.path.join(tmpdir, "test_warn_sample.py")
            with open(warn_file, "w", encoding="utf-8") as fh:
                fh.write("def test_no_assert():\n    x = 1 + 1\n")
            verdict = run_post_edit_hook(warn_file, repo_root=tmpdir)
            self.assertTrue(verdict.passed)
            self.assertGreaterEqual(verdict.warnings_count, 1)
            self.assertEqual(len(verdict.warnings), verdict.warnings_count)
            self.assertIn("NO_ASSERTION_IN_TEST", " | ".join(verdict.warnings))


if __name__ == "__main__":
    unittest.main()


@pytest.mark.parametrize("delay", ["time.sleep", "asyncio.sleep"])
def test_post_edit_policy_scope_and_config_errors(tmp_path, delay):
    helpers = tmp_path / "helpers"
    helpers.mkdir()
    file = helpers / "latency.py"
    file.write_text(f"{delay}(4)")
    cfg = tmp_path / "synapse.config.json"
    assert run_post_edit_hook(str(file), str(tmp_path)).warnings_count == 1
    cfg.write_text('{"infer_linter":{"ignore_rules":{"helpers":["EXCESSIVE_HARD_DELAY"]}}}')
    assert run_post_edit_hook(str(file), str(tmp_path)).warnings_count == 0
    cfg.write_text("null")
    result = run_post_edit_hook(str(file), str(tmp_path))
    assert not result.passed and "INVALID_LINT_CONFIG" in result.remediation_hints[0]


def test_post_edit_implicit_root(tmp_path):
    suite = tmp_path / "helpers"
    suite.mkdir()
    target = suite / "service.ts"
    target.write_text("await page.waitForTimeout(3000);")
    config = tmp_path / "synapse.config.json"
    config.write_text('{"infer_linter":{"ignore_rules":{"helpers":["EXCESSIVE_HARD_DELAY"]}}}')
    assert run_post_edit_hook(str(target)).warnings_count == 0
    config.write_text("null")
    assert "INVALID_LINT_CONFIG L1" in run_post_edit_hook(str(target)).remediation_hints[0]
