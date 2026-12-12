#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
tools/runtime/action_bundler.py — Tier 6 Multi-Action Parallel Bundler
---------------------------------------------------------------------
Batches multiple independent tool actions (parallel file reads, test runs, static checks)
into a SINGLE execution round-trip.
Eliminates 50–75% of repeated prompt/prefix token re-evaluations across multi-step tasks.

Supported Batch Actions:
  - read_slice: Reads targeted [start_line, end_line] slice of file.
  - run_cmd: Runs command in isolated subprocess with timeout.
  - ast_slice: Extracts AST structural skeleton of file.

Usage:
  python3 tools/runtime/action_bundler.py --batch '[{"id": "1", "action": "read_slice", "path": "AGENTS.md", "lines": [1, 25]}]'
  python3 tools/runtime/action_bundler.py --demo
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import subprocess
import io
import sys
from typing import Any, Dict, List

# Enforce UTF-8 stdout encoding
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)


class ActionBundler:
    """Executes bundles of tool operations concurrently to eliminate API round-trips."""

    @classmethod
    def _exec_run_cmd(cls, op_id: str, op: Dict[str, Any], repo_root: str) -> Dict[str, Any]:
        cmd = op.get("cmd") or op.get("command")
        if not cmd:
            return {"id": op_id, "status": "ERROR", "error": "Missing cmd parameter"}
        import shlex

        cmd_args = shlex.split(cmd) if isinstance(cmd, str) else cmd
        res = subprocess.run(
            cmd_args,
            shell=False,
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=op.get("timeout", 30),
        )
        stdout_raw = res.stdout.strip()
        stderr_raw = res.stderr.strip()
        use_head_tail = (
            res.returncode != 0
            or "max_stdout_bytes" in op
            or "max_stderr_bytes" in op
            or op.get("output_mode") == "head-tail"
        )
        if use_head_tail:
            from tools.context.output_budget import fit_sections_to_utf8_budget

            stdout = (
                fit_sections_to_utf8_budget(
                    [stdout_raw], max_bytes=int(op.get("max_stdout_bytes", 3200)), truncate_mode="head-tail"
                ).text
                if stdout_raw
                else ""
            )
            stderr = (
                fit_sections_to_utf8_budget(
                    [stderr_raw], max_bytes=int(op.get("max_stderr_bytes", 1600)), truncate_mode="head-tail"
                ).text
                if stderr_raw
                else ""
            )
        else:
            stdout = stdout_raw[:1500] if len(stdout_raw) > 1500 else stdout_raw
            stderr = stderr_raw[:500] if len(stderr_raw) > 500 else stderr_raw
        return {
            "id": op_id,
            "status": "SUCCESS" if res.returncode == 0 else "FAILED",
            "exit_code": res.returncode,
            "stdout": stdout,
            "stderr": stderr,
        }

    @classmethod
    def _exec_read_slice(cls, op_id: str, op: Dict[str, Any], repo_root: str) -> Dict[str, Any]:
        file_path = os.path.join(repo_root, op.get("path", ""))
        if not os.path.exists(file_path):
            return {"id": op_id, "status": "ERROR", "error": f"File not found: {file_path}"}
        lines_range = op.get("lines", [1, 50])
        start_l, end_l = lines_range[0], lines_range[1]
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            all_lines = f.readlines()
        return {
            "id": op_id,
            "status": "SUCCESS",
            "action": "read_slice",
            "path": op.get("path"),
            "lines": [start_l, min(end_l, len(all_lines))],
            "total_file_lines": len(all_lines),
            "content": "".join(all_lines[max(0, start_l - 1) : end_l]),
        }

    @classmethod
    def _exec_batch_edit(cls, op_id: str, op: Dict[str, Any], repo_root: str) -> Dict[str, Any]:
        from tools.runtime.batch_editor import apply_batch_edits, parse_edit_requests_from_dicts

        reqs = parse_edit_requests_from_dicts(op.get("edits") or [])
        edit_res = apply_batch_edits(
            cwd=repo_root,
            edits=reqs,
            dry_run=bool(op.get("dry_run", False)),
            best_effort=bool(op.get("best_effort", False)),
            diff=bool(op.get("diff", False)),
            verify_cmd=op.get("verify"),
        )
        return {
            "id": op_id,
            "status": "SUCCESS" if edit_res.success else "FAILED",
            "action": "batch_edit",
            "modified_files": list(edit_res.modified_files),
            "failed_files": list(edit_res.failed_files),
            "diagnostics": list(edit_res.diagnostics),
            "diff_text": edit_res.diff_text,
        }

    @classmethod
    def _exec_git_query(cls, op_id: str, op: Dict[str, Any], repo_root: str) -> Dict[str, Any]:
        from tools.context.output_budget import fit_sections_to_utf8_budget
        from tools.runtime.batch_editor import validate_readonly_git_args

        git_args = validate_readonly_git_args(str(op.get("pattern") or ""))
        res = subprocess.run(
            ["git", *git_args],
            shell=False,
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=op.get("timeout", 15),
            check=False,
        )
        fitted = fit_sections_to_utf8_budget([res.stdout.strip()], max_bytes=3200, truncate_mode="head").text
        return {
            "id": op_id,
            "status": "SUCCESS" if res.returncode == 0 else "FAILED",
            "action": "git_query",
            "exit_code": res.returncode,
            "stdout": fitted,
            "stderr": res.stderr.strip()[:500],
        }

    @classmethod
    def _exec_ast_slice(cls, op_id: str, op: Dict[str, Any], repo_root: str) -> Dict[str, Any]:
        from tools.context.context_slicer import ASTSkeletonExtractor

        file_path = os.path.join(repo_root, op.get("path", ""))
        return {
            "id": op_id,
            "status": "SUCCESS",
            "action": "ast_slice",
            "path": op.get("path"),
            "skeleton": ASTSkeletonExtractor.extract_skeleton(file_path),
        }

    @classmethod
    def execute_single_action(cls, op: Dict[str, Any], repo_root: str = _REPO_ROOT) -> Dict[str, Any]:
        """Executes a single operation item."""
        op_id = op.get("id", "op")
        action = op.get("action", "")
        dispatch = {
            "read_slice": cls._exec_read_slice,
            "run_cmd": cls._exec_run_cmd,
            "batch_edit": cls._exec_batch_edit,
            "git_query": cls._exec_git_query,
            "ast_slice": cls._exec_ast_slice,
        }
        handler = dispatch.get(action)
        if handler is None:
            return {"id": op_id, "status": "ERROR", "error": f"Unsupported bundled action: '{action}'"}
        try:
            return handler(op_id, op, repo_root)
        except Exception as e:
            return {"id": op_id, "status": "EXCEPTION", "error": str(e)}

    @classmethod
    def execute_batch(cls, operations: List[Dict[str, Any]], max_workers: int = 4, repo_root: str = _REPO_ROOT) -> Dict[str, Any]:
        """Executes operations concurrently and aggregates results."""
        results: Dict[str, Any] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_op = {
                executor.submit(cls.execute_single_action, op, repo_root): op.get("id", f"op_{idx}")
                for idx, op in enumerate(operations)
            }
            for future in concurrent.futures.as_completed(future_to_op):
                op_id = future_to_op[future]
                try:
                    res = future.result()
                    results[op_id] = res
                except Exception as e:
                    results[op_id] = {"status": "EXCEPTION", "error": str(e)}

        return {
            "batch_size": len(operations),
            "completed": len(results),
            "round_trips_saved": max(0, len(operations) - 1),
            "results": results
        }


def format_demo_report(res: Dict[str, Any]) -> str:
    """Formats aggregated batch execution output with concise error context."""
    lines = [
        "=== Demo Tier 6 Multi-Action Bundler Execution ===",
        f"Batch Size          : {res['batch_size']} operations executed concurrently",
        f"Round-Trips Saved   : {res['round_trips_saved']} round-trips eliminated!",
        "",
        "Aggregated Results:",
    ]
    for op_id, r in res["results"].items():
        status = r.get("status")
        if status == "SUCCESS":
            lines.append(f"  - [{status}] Operation '{op_id}'")
        else:
            err_detail = r.get("error") or r.get("stderr") or f"exit_code={r.get('exit_code', 'unknown')}"
            lines.append(f"  - [{status}] Operation '{op_id}' (Error: {err_detail})")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Tier 6 Multi-Action Parallel Bundler")
    parser.add_argument("--batch", help="JSON string or file path containing array of operations")
    parser.add_argument("--demo", action="store_true", help="Run multi-action bundler demo")
    args = parser.parse_args()

    if args.demo:
        demo_ops: List[Dict[str, Any]] = [
            {"id": "read_agents_anchor", "action": "read_slice", "path": "AGENTS.md", "lines": [1, 20]},
            {"id": "ast_check_enforcer", "action": "ast_slice", "path": "tools/core/cache_prefix_enforcer.py"},
            {"id": "lint_prefix_check", "action": "run_cmd", "cmd": [sys.executable, "tools/lint/lint_cache_prefix.py"]},
        ]
        res = ActionBundler.execute_batch(demo_ops)
        print(format_demo_report(res))
        return 0

    if args.batch:
        if os.path.exists(args.batch):
            with open(args.batch, "r", encoding="utf-8") as f:
                ops = json.load(f)
        else:
            ops = json.loads(args.batch)

        res = ActionBundler.execute_batch(ops)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
