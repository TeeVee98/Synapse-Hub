#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/orchestration/worktree_manager.py — Multi-Agent Git Worktree Orchestration Harness
---------------------------------------------------------------------------------------
Inspired by ecc2 Rust Worktree Orchestrator (affaan-m/ecc).
Provides isolated git worktree environments for concurrent AI subagents
(e.g. pom-crafter and failure-analyst) running in parallel without git index
lock collisions or dirty working tree interference.

Cross-platform: Windows, macOS, Linux. Handles Windows read-only file lock
cleanup gracefully.

Usage:
  python3 tools/orchestration/worktree_manager.py create --branch subagent-fix-1
  python3 tools/orchestration/worktree_manager.py list
  python3 tools/orchestration/worktree_manager.py cleanup --path <worktree_dir>
"""

import os
import sys
import io
import json
import re
import shutil
import stat
import subprocess
import argparse
import logging
import atexit
import time
from typing import Dict, List, Optional, Set, Tuple, Any

logger = logging.getLogger("worktree_manager")

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, io.UnsupportedOperation) as exc:
        logger.debug("Failed to reconfigure stdout/stderr encoding: %s", exc)
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, io.UnsupportedOperation) as exc:
        logger.debug("Failed to reconfigure stdout/stderr encoding: %s", exc)

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

_AUTO_CLEANUP_PATHS: Set[str] = set()


def _atexit_cleanup_handler() -> None:
    """Emergency atexit handler to ensure no active agent worktrees are orphaned."""
    mgr = WorktreeManager()
    for path in list(_AUTO_CLEANUP_PATHS):
        try:
            mgr.cleanup_worktree(path)
        except Exception as exc:
            logger.debug("Atexit cleanup error for %s: %s", path, exc)


atexit.register(_atexit_cleanup_handler)


def _remove_readonly(func: Any, path: Any, exc_info: Any=None) -> None:
    """Windows-safe error handler for shutil.rmtree to unlink read-only git files."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception as exc:
        logger.debug("Failed to remove readonly attribute on %s: %s", path, exc)


def run_git(args: List[str], cwd: Optional[str] = None) -> Tuple[int, str, str]:
    """Executes a git command with UTF-8 encoding."""
    cmd = ["git"] + args
    res = subprocess.run(
        cmd,
        cwd=cwd or REPO_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return res.returncode, res.stdout.strip(), res.stderr.strip()


def create_directory_link(src: str, dst: str) -> Tuple[bool, str]:
    """
    Creates a directory symlink or NTFS junction without requiring Administrator privileges.
    Returns (success: bool, link_type: str).
    """
    # 1. Standard symlink
    try:
        os.symlink(src, dst, target_is_directory=True)
        return True, "symlink"
    except (OSError, NotImplementedError):  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

    # 2. On Windows: NTFS Directory Junction via built-in _winapi (0 admin, 0 developer mode required)
    if sys.platform == "win32":
        try:
            import _winapi  # type: ignore[import-not-found]
            _winapi.CreateJunction(os.path.abspath(src), os.path.abspath(dst))
            return True, "junction"
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass

        # 3. On Windows: Fallback to cmd.exe mklink /J
        try:
            res = subprocess.run(
                ["cmd", "/c", "mklink", "/J", os.path.abspath(dst), os.path.abspath(src)],
                capture_output=True,
                text=True,
                timeout=5.0,
            )
            if res.returncode == 0:
                return True, "junction"
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass

    return False, "none"


def link_shared_dependencies(source_repo: str, worktree_path: str) -> Dict[str, Any]:
    """
    Symlinks read-only dependency directories (node_modules, .venv) from source_repo to worktree_path.
    Uses NTFS Junctions on Windows to guarantee sub-millisecond zero-admin linking.
    Eliminates disk duplication and package installation delays during multi-agent tournament branching.
    """
    shared_dirs = ["node_modules", ".venv"]
    linked = []
    link_types: Dict[str, str] = {}
    errors = []

    for d in shared_dirs:
        src = os.path.join(source_repo, d)
        dst = os.path.join(worktree_path, d)
        if os.path.exists(src) and not os.path.exists(dst):
            success, l_type = create_directory_link(src, dst)
            if success:
                linked.append(d)
                link_types[d] = l_type
            else:
                errors.append(f"{d}: failed to create symlink or NTFS junction")

    has_source_deps = any(os.path.exists(os.path.join(source_repo, d)) for d in shared_dirs)
    return {
        "source_dir": source_repo,
        "target_dir": worktree_path,
        "shared_dirs": shared_dirs,
        "linked": linked,
        "link_types": link_types,
        "errors": errors,
        "symlink_success": (len(linked) > 0 or not has_source_deps),
    }


class WorktreeManager:
    def __init__(self, repo_root: str = REPO_ROOT, base_dir: Optional[str] = None):
        self.repo_root = repo_root
        self._subagent_mode = base_dir is not None
        self.base_dir = base_dir or os.path.join(os.getcwd(), ".synapse", "worktrees")

    def list_worktrees(self) -> List[Dict[str, str]]:
        """Returns a list of all active git worktrees."""
        code, out, err = run_git(["worktree", "list", "--porcelain"], cwd=self.repo_root)
        if code != 0:
            return []

        worktrees = []
        current: Dict[str, str] = {}
        for line in out.splitlines():
            line = line.strip()
            if not line:
                if current:
                    worktrees.append(current)
                    current = {}
                continue
            if line.startswith("worktree "):
                current["path"] = line.split("worktree ", 1)[1].strip()
            elif line.startswith("HEAD "):
                current["head"] = line.split("HEAD ", 1)[1].strip()
            elif line.startswith("branch "):
                current["branch"] = line.split("branch ", 1)[1].strip()
            elif line == "bare":
                current["bare"] = "true"

        if current:
            worktrees.append(current)
        return worktrees

    def _create_subagent_worktree(
        self,
        agent_id: str,
        branch_name: Optional[str] = None,
        plan_path: Optional[str] = None,
        share_dependencies: bool = True,
    ) -> Dict[str, Any]:
        """Creates an isolated subagent worktree under self.base_dir and copies optional plan artifact."""
        os.makedirs(self.base_dir, exist_ok=True)
        timestamp = int(time.time())
        clean_agent_id = re.sub(r"[^a-zA-Z0-9_.-]", "-", agent_id)
        branch = branch_name or f"subagent/{clean_agent_id}-{timestamp}"
        target_path = os.path.abspath(os.path.join(self.base_dir, f"{clean_agent_id}-{timestamp}"))

        abs_base = os.path.abspath(self.base_dir)
        source_root = (
            os.path.dirname(os.path.dirname(abs_base))
            if os.path.basename(os.path.dirname(abs_base)) == ".synapse"
            else os.getcwd()
        )

        code, _, err = run_git(["worktree", "add", "-b", branch, target_path, "HEAD"], cwd=self.repo_root)
        if code != 0:
            code, _, err = run_git(["worktree", "add", target_path, "HEAD"], cwd=self.repo_root)
            if code != 0:
                return {
                    "success": False,
                    "error": err.strip() or "Failed to create worktree",
                    "path": target_path,
                }

        linked_deps: Dict[str, Any] = {}
        if share_dependencies:
            linked_deps = link_shared_dependencies(source_root, target_path)

        copied_plan_path: Optional[str] = None
        if plan_path and str(plan_path).strip():
            raw_plan = str(plan_path).strip()
            src_plan = raw_plan if os.path.isabs(raw_plan) else os.path.join(source_root, raw_plan)
            if os.path.isfile(src_plan):
                rel_dest = os.path.join(".synapse", "plans", os.path.basename(src_plan))
                dest_plan = os.path.join(target_path, rel_dest)
                os.makedirs(os.path.dirname(dest_plan), exist_ok=True)
                shutil.copy2(src_plan, dest_plan)
                copied_plan_path = rel_dest.replace("\\", "/")

        return {
            "success": True,
            "agent_id": agent_id,
            "worktree_path": target_path,
            "branch": branch,
            "created_at": timestamp,
            "linked_dependencies": linked_deps,
            "copied_plan_path": copied_plan_path,
        }

    def create_worktree(
        self,
        branch: str,
        target_dir: Optional[str] = None,
        base: str = "HEAD",
        auto_cleanup: bool = False,
        share_dependencies: bool = True,
        branch_name: Optional[str] = None,
        plan_path: Optional[str] = None,
    ) -> Any:
        """Creates a new isolated git worktree (orchestration tuple API or subagent dict API)."""
        if self._subagent_mode or plan_path is not None or branch_name is not None:
            return self._create_subagent_worktree(
                agent_id=branch,
                branch_name=branch_name,
                plan_path=plan_path,
                share_dependencies=share_dependencies,
            )

        if not target_dir:
            # Default to a sibling scratch directory outside git index
            base_name = f"worktree_{branch.replace('/', '_')}"
            target_dir = os.path.abspath(os.path.join(self.repo_root, "..", base_name))

        # Check if worktree directory already exists
        if os.path.exists(target_dir):
            return False, f"Target directory already exists: {target_dir}"

        # Run git worktree add
        code, out, err = run_git(
            ["worktree", "add", "-b", branch, target_dir, base],
            cwd=self.repo_root,
        )
        if code != 0:
            # If branch already exists, try adding without -b
            code2, out2, err2 = run_git(
                ["worktree", "add", target_dir, branch],
                cwd=self.repo_root,
            )
            if code2 != 0:
                return False, f"Failed to create worktree: {err or err2}"

        if share_dependencies:
            link_shared_dependencies(self.repo_root, target_dir)

        if auto_cleanup:
            _AUTO_CLEANUP_PATHS.add(target_dir)

        return True, target_dir

    def _find_branch_for_worktree(self, worktree_path: str) -> Optional[str]:
        """Resolves short branch name checked out inside worktree_path."""
        target = os.path.abspath(worktree_path)
        for wt in self.list_worktrees():
            if os.path.abspath(wt.get("path", "")) != target:
                continue
            branch_ref = wt.get("branch", "")
            return branch_ref[len("refs/heads/"):] if branch_ref.startswith("refs/heads/") else (branch_ref or None)
        return None

    def remove_worktree(self, worktree_path: str, delete_branch: bool = True) -> Dict[str, Any]:
        """Removes an ephemeral subagent worktree, prunes metadata, and deletes subagent branches."""
        branch_to_delete = self._find_branch_for_worktree(worktree_path) if delete_branch else None

        code, _, err = run_git(["worktree", "remove", "--force", worktree_path], cwd=self.repo_root)
        success = code == 0
        run_git(["worktree", "prune"], cwd=self.repo_root)

        if success and delete_branch and branch_to_delete and branch_to_delete.startswith("subagent/"):
            run_git(["branch", "-D", branch_to_delete], cwd=self.repo_root)

        return {
            "success": success,
            "path": worktree_path,
            "deleted_branch": branch_to_delete if (success and delete_branch) else None,
            "error": err.strip() if not success else None,
        }

    def prune_stale(self) -> Dict[str, Any]:
        """Prunes stale git worktree administrative metadata."""
        code, out, _ = run_git(["worktree", "prune", "-v"], cwd=self.repo_root)
        return {
            "success": code == 0,
            "output": out.strip(),
        }

    def cleanup_worktree(self, target_dir: str, force: bool = False) -> Tuple[bool, str]:
        """Safely removes an agent worktree and prunes git worktree metadata."""
        requested = os.path.abspath(target_dir)
        target_dir = os.path.realpath(requested)
        if target_dir == os.path.realpath(self.repo_root):
            return False, "Cannot remove the active repository worktree."
        worktree = next((entry for entry in self.list_worktrees()
                         if os.path.realpath(entry.get("path", "")) == target_dir), None)
        if worktree is None:
            return False, f"Not a registered Git worktree: {target_dir}"
        if not force:
            head = worktree.get("head")
            if not head or run_git(["merge-base", "--is-ancestor", head, "HEAD"], cwd=self.repo_root)[0] != 0:
                return False, "Worktree commit is not merged into the active branch."
            code, dirty, error = run_git(["status", "--porcelain=v1"], cwd=target_dir)
            if code != 0 or dirty:
                return False, error or "Worktree has uncommitted changes."

        remove_args = ["worktree", "remove"]
        if force:
            remove_args.append("--force")
        code, _, err = run_git([*remove_args, target_dir], cwd=self.repo_root)
        if code != 0:
            return False, err or f"Git refused worktree removal: {target_dir}"
        _AUTO_CLEANUP_PATHS.discard(requested)
        _AUTO_CLEANUP_PATHS.discard(target_dir)
        return True, f"Cleaned up worktree at: {target_dir}"


def _emit_worktree_result(res: Dict[str, Any], as_json: bool, success_msg: str, fail_prefix: str) -> None:
    """Formats worktree CLI action result and exits non-zero on failure."""
    if as_json:
        print(json.dumps(res, indent=2))
        return
    if res.get("success"):
        print(success_msg)
        return
    print(f"[ERROR] {fail_prefix}: {res.get('error')}", file=sys.stderr)
    sys.exit(1)


def _cli_list(mgr: WorktreeManager, as_json: bool) -> None:
    wt_list = mgr.list_worktrees()
    if as_json:
        print(json.dumps(wt_list, indent=2))
        return
    print(f"[WORKTREE HARNESS] Active Git Worktrees: {len(wt_list)}")
    for idx, wt in enumerate(wt_list, 1):
        br = wt.get("branch", "detached")
        print(f"  {idx}. [{br}] {wt.get('path')} (Commit: {wt.get('head', '')[:8]})")


def _cli_create(mgr: WorktreeManager, args: argparse.Namespace) -> None:
    share_deps = not getattr(args, "no_share_deps", False)
    if getattr(args, "agent_id", None):
        res = mgr.create_worktree(args.agent_id, plan_path=getattr(args, "plan", None), share_dependencies=share_deps)
        msg = f"[WORKTREE CREATED] Path: {res.get('worktree_path')} (Branch: {res.get('branch')})"
        _emit_worktree_result(res, getattr(args, "json", False), msg, "Failed to create worktree")
        return
    if not getattr(args, "branch", None):
        print("Error: --branch or --agent-id is required for create.", file=sys.stderr)
        sys.exit(1)
    ok, res = mgr.create_worktree(args.branch, target_dir=args.dir, base=args.base, share_dependencies=share_deps)
    if not ok:
        print(f"[FAIL] {res}")
        sys.exit(1)
    print(f"[WORKTREE CREATED] Path: {res}")


def _dispatch_cli_command(mgr: WorktreeManager, args: argparse.Namespace) -> None:
    """Dispatches parsed worktree CLI subcommand with shallow control flow."""
    as_json = getattr(args, "json", False)
    cmd = args.command or "list"
    if cmd == "list":
        _cli_list(mgr, as_json)
        return
    if cmd == "create":
        _cli_create(mgr, args)
        return
    if cmd == "remove":
        res = mgr.remove_worktree(args.path)
        _emit_worktree_result(res, as_json, f"[WORKTREE REMOVED] {res.get('path')} - Deleted branch: {res.get('deleted_branch')}", "Failed to remove worktree")
        return
    if cmd == "prune":
        res = mgr.prune_stale()
        print(json.dumps(res, indent=2) if as_json else f"[WORKTREE PRUNED] Output: {res['output'] or 'Zero stale worktrees.'}")
        return
    ok, msg = mgr.cleanup_worktree(args.path, force=args.force)
    if not ok:
        print(f"[FAIL] {msg}")
        sys.exit(1)
    print(f"[WORKTREE CLEANUP] {msg}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Multi-Agent Git Worktree Orchestration Harness")
    subparsers = parser.add_subparsers(dest="command")

    p_list = subparsers.add_parser("list", help="List all active git worktrees")
    p_list.add_argument("--json", action="store_true", help="Output JSON format.")

    p_create = subparsers.add_parser("create", help="Create an isolated worktree for subagent")
    p_create.add_argument("--branch", help="Branch name for the worktree")
    p_create.add_argument("--agent-id", help="Subagent identifier for creation under .synapse/worktrees")
    p_create.add_argument("--plan", help="Optional plan file to copy into the isolated worktree")
    p_create.add_argument("--dir", help="Target directory (optional, defaults to sibling dir)")
    p_create.add_argument("--base", default="HEAD", help="Base commit/branch (default: HEAD)")
    p_create.add_argument("--no-share-deps", action="store_true", help="Disable symlinking shared dependencies (node_modules/.venv)")
    p_create.add_argument("--json", action="store_true", help="Output JSON format.")

    p_remove = subparsers.add_parser("remove", help="Force-remove an ephemeral subagent worktree")
    p_remove.add_argument("--path", required=True, help="Worktree path for removal")
    p_remove.add_argument("--json", action="store_true", help="Output JSON format.")

    p_prune = subparsers.add_parser("prune", help="Prune stale git worktrees")
    p_prune.add_argument("--json", action="store_true", help="Output JSON format.")

    p_clean = subparsers.add_parser("cleanup", help="Safely remove an agent worktree")
    p_clean.add_argument("--path", required=True, help="Path to worktree directory")
    p_clean.add_argument("--force", action="store_true", help="Force remove worktree")

    args = parser.parse_args()
    is_subagent_cli = getattr(args, "agent_id", None) is not None or args.command in ("remove", "prune")
    mgr = WorktreeManager(base_dir=os.path.join(os.getcwd(), ".synapse", "worktrees") if is_subagent_cli else None)
    _dispatch_cli_command(mgr, args)


if __name__ == "__main__":
    main()
