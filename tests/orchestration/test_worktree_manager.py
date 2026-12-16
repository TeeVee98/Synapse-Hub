#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/orchestration/test_worktree_manager.py — Unit tests for WorktreeManager
--------------------------------------------------------------
Verifies git worktree listing, creation, and cleanup.
"""

import os
import tempfile
import unittest
from unittest.mock import patch
from tools.orchestration.worktree_manager import WorktreeManager, _remove_readonly, _AUTO_CLEANUP_PATHS


class TestWorktreeManager(unittest.TestCase):

    def setUp(self):
        self.mgr = WorktreeManager()

    def test_list_worktrees_contains_root(self):
        worktrees = self.mgr.list_worktrees()
        self.assertGreaterEqual(len(worktrees), 1)
        # Main worktree must be present
        paths = [w.get("path", "").replace("\\", "/").lower() for w in worktrees]
        repo_norm = self.mgr.repo_root.replace("\\", "/").lower()
        self.assertTrue(any(repo_norm in p for p in paths))

    def test_create_worktree_target_dir_exists(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ok, msg = self.mgr.create_worktree("test-branch", target_dir=temp_dir)
            self.assertFalse(ok)
            self.assertIn("already exists", msg)

    @patch("tools.orchestration.worktree_manager.run_git")
    def test_list_worktrees_parsing(self, mock_run_git):
        mock_output = (
            "worktree /repo/main\n"
            "HEAD 1234567890abcdef\n"
            "branch refs/heads/main\n"
            "\n"
            "worktree /repo/subagent_1\n"
            "HEAD fedcba0987654321\n"
            "branch refs/heads/subagent-branch\n"
        )
        mock_run_git.return_value = (0, mock_output, "")
        wt = self.mgr.list_worktrees()
        self.assertEqual(len(wt), 2)
        self.assertEqual(wt[0]["path"], "/repo/main")
        self.assertEqual(wt[1]["branch"], "refs/heads/subagent-branch")

    @patch("tools.orchestration.worktree_manager.run_git")
    def test_create_and_cleanup_worktree_lifecycle(self, mock_run_git):
        test_path = os.path.join(tempfile.gettempdir(), "test_wt_nonexistent_dir_123")

        def git_response(args, cwd=None):
            if args[:2] == ["worktree", "list"]:
                return 0, f"worktree {test_path}\nHEAD fixture-commit\n", ""
            return 0, "", ""

        mock_run_git.side_effect = git_response
        if os.path.exists(test_path):
            os.rmdir(test_path)

        try:
            ok, res_path = self.mgr.create_worktree("feat-agent", target_dir=test_path, auto_cleanup=True)
            self.assertTrue(ok)
            self.assertIn(test_path, _AUTO_CLEANUP_PATHS)

            # Cleanup
            ok_clean, clean_msg = self.mgr.cleanup_worktree(test_path, force=True)
            self.assertTrue(ok_clean)
            self.assertNotIn(test_path, _AUTO_CLEANUP_PATHS)
        finally:
            _AUTO_CLEANUP_PATHS.discard(test_path)

    def test_remove_readonly_handler(self):
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            tf.write(b"dummy")
            tf_path = tf.name

        try:
            # Should handle unlink cleanly
            _remove_readonly(os.unlink, tf_path)
            self.assertFalse(os.path.exists(tf_path))
        except Exception:
            if os.path.exists(tf_path):
                os.unlink(tf_path)


if __name__ == "__main__":
    unittest.main()


def test_m11_positive_negative_boundary_and_cli_git_refusal_preserves_worktree_and_local_files(tmp_path, monkeypatch):
    import subprocess

    from tools.orchestration import worktree_manager as manager

    repo = tmp_path / "main"
    repo.mkdir()

    def git(root, *args):
        return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    git(repo, "init", "-q")
    git(repo, "-c", "user.email=qa@example.test", "-c", "user.name=QA",
        "commit", "--allow-empty", "-qm", "base")
    checkout = tmp_path / "feature checkout"
    git(repo, "worktree", "add", "-qb", "fixture", str(checkout))
    mgr = manager.WorktreeManager(str(repo))
    owned = checkout / "draft.txt"
    owned.write_text("draft", encoding="utf-8")
    ok, _ = mgr.cleanup_worktree(str(checkout))
    assert not ok and owned.read_text(encoding="utf-8") == "draft"
    assert "uncommitted changes" in mgr.cleanup_worktree(str(checkout))[1]
    assert not mgr.cleanup_worktree(str(repo))[0]
    unregistered = tmp_path / "unregistered"
    unregistered.mkdir()
    assert not mgr.cleanup_worktree(str(unregistered))[0]
    own_commit = checkout / "change.txt"
    own_commit.write_text("unmerged", encoding="utf-8")
    git(checkout, "add", "draft.txt", "change.txt")
    git(checkout, "-c", "user.email=qa@example.test", "-c", "user.name=QA", "commit", "-qm", "feature")
    assert not mgr.cleanup_worktree(str(checkout))[0]
    assert owned.exists()
    git(repo, "merge", "--ff-only", "fixture")

    real_run = manager.run_git

    def refusing_git(args, cwd=None):
        if args[:2] == ["worktree", "remove"]:
            return 1, "", "fixture refuses removal"
        return real_run(args, cwd=cwd)

    with monkeypatch.context() as patcher:
        patcher.setattr(manager, "run_git", refusing_git)
        ok, reason = mgr.cleanup_worktree(str(checkout))
        assert not ok and "fixture refuses removal" in reason
        assert owned.exists()
    assert mgr.cleanup_worktree(str(checkout))[0]
    assert not checkout.exists()
