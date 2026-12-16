# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario TDD suite for M5: Atomic Multi-Hunk Batch Editor & Water-Fill ActionBundler."""

from __future__ import annotations

import json
import os
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path

import pytest

from tools.runtime.action_bundler import ActionBundler
from tools.runtime.batch_editor import (
    BatchEditResultDTO,
    EditHunkDTO,
    FileEditRequestDTO,
    apply_batch_edits,
    validate_readonly_git_args,
)


# ---------------------------------------------------------------------------
# 1. POSITIVE (Happy Path)
# ---------------------------------------------------------------------------


def test_m5_positive_atomic_multi_file_edit_with_crlf_diff_and_verify(tmp_path: Path) -> None:
    file_a = tmp_path / "a.py"
    file_b = tmp_path / "b.txt"
    file_a.write_text("alpha = 1\nbeta = 2\n", encoding="utf-8")
    file_b.write_bytes(b"line1\r\nold_val\r\nline3\r\n")

    res = apply_batch_edits(
        str(tmp_path),
        [
            FileEditRequestDTO(
                path="a.py",
                hunks=(
                    EditHunkDTO(target="alpha = 1", replacement="alpha = 10"),
                    EditHunkDTO(target="beta = 2", replacement="beta = 20"),
                ),
            ),
            FileEditRequestDTO(
                path="b.txt",
                hunks=(EditHunkDTO(target="old_val", replacement="new_val"),),
            ),
            FileEditRequestDTO(path="new_dir/c.py", create="created = True\n"),
        ],
        diff=True,
        verify_cmd=f'"{sys.executable}" -c "print(\'VERIFY_OK\')"',
    )
    from tools.runtime.batch_editor import _split_verify_command
    win_parts = _split_verify_command(
        r'C:\hostedtoolcache\windows\Python\3.11.9\x64\python.exe -c "print(\'OK\')"',
        posix=False,
    )
    assert win_parts[0] == r"C:\hostedtoolcache\windows\Python\3.11.9\x64\python.exe"
    assert win_parts[1] == "-c"
    assert isinstance(res, BatchEditResultDTO)
    assert res.success is True
    assert set(res.modified_files) == {"a.py", "b.txt", "new_dir/c.py"}
    assert res.failed_files == ()
    assert file_a.read_text(encoding="utf-8") == "alpha = 10\nbeta = 20\n"
    assert file_b.read_bytes() == b"line1\r\nnew_val\r\nline3\r\n"  # CRLF preserved
    assert (tmp_path / "new_dir" / "c.py").read_text(encoding="utf-8") == "created = True\n"
    assert "-alpha = 1" in res.diff_text and "+alpha = 10" in res.diff_text
    assert res.verify_exit_code == 0
    assert "VERIFY_OK" in res.verify_output


def test_m5_positive_best_effort_commits_valid_and_reports_whitespace_hint(tmp_path: Path) -> None:
    good = tmp_path / "good.py"
    bad = tmp_path / "tabs.py"
    good.write_text("x = 1\n", encoding="utf-8")
    bad.write_text("def f():\n\treturn 42\n", encoding="utf-8")

    res = apply_batch_edits(
        str(tmp_path),
        [
            FileEditRequestDTO(path="good.py", hunks=(EditHunkDTO(target="x = 1", replacement="x = 2"),)),
            FileEditRequestDTO(path="tabs.py", hunks=(EditHunkDTO(target="    return 42", replacement="    return 99"),)),
        ],
        best_effort=True,
    )
    assert res.success is False
    assert res.modified_files == ("good.py",)
    assert res.failed_files == ("tabs.py",)
    assert good.read_text(encoding="utf-8") == "x = 2\n"
    assert bad.read_text(encoding="utf-8") == "def f():\n\treturn 42\n"
    joined_diag = "\n".join(res.diagnostics).lower()
    assert "tab" in joined_diag


def test_m5_positive_readonly_git_validation_and_action_bundler_head_tail(tmp_path: Path) -> None:
    args = validate_readonly_git_args("status --short")
    assert args == ["--no-pager", "status", "--short"]
    assert validate_readonly_git_args("git log -n 5 --oneline") == ["--no-pager", "log", "-n", "5", "--oneline"]

    # Verify ActionBundler preserves BOTH head and tail of large failure logs instead of cutting at [:1500]
    script = "print('HEAD_ERR_START'); print('noise\\n' * 300); print('TAIL_ROOT_CAUSE_999'); import sys; sys.exit(1)"
    bundle = ActionBundler.execute_batch(
        [{"id": "big_fail", "action": "run_cmd", "cmd": [sys.executable, "-c", script]}],
        repo_root=str(tmp_path),
    )
    r = bundle["results"]["big_fail"]
    assert r["status"] == "FAILED"
    assert "HEAD_ERR_START" in r["stdout"]
    assert "TAIL_ROOT_CAUSE_999" in r["stdout"]


# ---------------------------------------------------------------------------
# 2. NEGATIVE (Security Boundary: ../ Escape, .git Guard, Symlink Escape, Atomic Rollback, Git Injection)
# ---------------------------------------------------------------------------


def test_m5_negative_blocks_outside_cwd_git_dir_and_symlink_escape(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("keep", encoding="utf-8")
    (ws / ".git").mkdir()
    (ws / ".git" / "config").write_text("[core]\n", encoding="utf-8")
    (ws / "safe.txt").write_text("safe\n", encoding="utf-8")

    # 1) Traversal escape in atomic mode -> 0 files modified (even safe.txt untouched!)
    res_escape = apply_batch_edits(
        str(ws),
        [
            FileEditRequestDTO(path="safe.txt", hunks=(EditHunkDTO(target="safe", replacement="changed"),)),
            FileEditRequestDTO(path="../secret.txt", hunks=(EditHunkDTO(target="keep", replacement="pwned"),)),
        ],
    )
    assert res_escape.success is False
    assert res_escape.modified_files == ()
    assert (ws / "safe.txt").read_text(encoding="utf-8") == "safe\n"
    assert outside.read_text(encoding="utf-8") == "keep"

    # 2) .git internal metadata blocked
    res_git = apply_batch_edits(
        str(ws),
        [FileEditRequestDTO(path=".git/config", hunks=(EditHunkDTO(target="[core]", replacement="[hacked]"),))],
    )
    assert res_git.success is False
    assert (ws / ".git" / "config").read_text(encoding="utf-8") == "[core]\n"

    # 3) Symlink escape blocked on POSIX
    if os.name != "nt":
        link = ws / "escape_link.txt"
        link.symlink_to(outside)
        res_sym = apply_batch_edits(
            str(ws),
            [FileEditRequestDTO(path="escape_link.txt", hunks=(EditHunkDTO(target="keep", replacement="hacked"),))],
        )
        assert res_sym.success is False
        assert outside.read_text(encoding="utf-8") == "keep"


def test_m5_negative_readonly_git_rejects_mutating_and_flag_injection() -> None:
    for bad_query in (
        "push origin main",
        "commit -m evil",
        "diff -c core.pager=evil",
        "status --git-dir=/etc",
        "log --ext-diff",
        "status && rm -rf /",
        "branch evil-new-branch",
        "tag v9.9.9",
        "remote add evil https://evil.example",
    ):
        with pytest.raises(ValueError):
            validate_readonly_git_args(bad_query)


# ---------------------------------------------------------------------------
# 3. BOUNDARY (Drift <= 50 vs > 50 lines, Dry-Run, > 50 files cap, Overlapping hunks)
# ---------------------------------------------------------------------------


def test_m5_boundary_unique_drift_50_recovers_vs_51_fails_with_closest_snippet(tmp_path: Path) -> None:
    # Target sits at line 60
    lines = [f"line_{i} = {i}" for i in range(1, 80)]
    lines[59] = "UNIQUE_TARGET_TOKEN = 123"
    target_file = tmp_path / "drifted.py"
    target_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Passed window [1, 10] -> drift is 60 - 10 = 50 lines -> MUST auto-recover!
    res_50 = apply_batch_edits(
        str(tmp_path),
        [
            FileEditRequestDTO(
                path="drifted.py",
                hunks=(EditHunkDTO(target="UNIQUE_TARGET_TOKEN = 123", replacement="UNIQUE_TARGET_TOKEN = 456", start_line=1, end_line=10),),
            )
        ],
    )
    assert res_50.success is True
    assert "UNIQUE_TARGET_TOKEN = 456" in target_file.read_text(encoding="utf-8")

    # Now drift is 60 - 9 = 51 lines -> MUST fail and provide closest match snippet
    res_51 = apply_batch_edits(
        str(tmp_path),
        [
            FileEditRequestDTO(
                path="drifted.py",
                hunks=(EditHunkDTO(target="UNIQUE_TARGET_TOKEN = 456", replacement="UNIQUE_TARGET_TOKEN = 789", start_line=1, end_line=9),),
            )
        ],
    )
    assert res_51.success is False
    assert any("line 60" in d.lower() or "l60" in d.lower() for d in res_51.diagnostics)


def test_m5_boundary_dry_run_and_max_50_files_cap(tmp_path: Path) -> None:
    f = tmp_path / "dry.py"
    f.write_text("v = 1\n", encoding="utf-8")
    res_dry = apply_batch_edits(
        str(tmp_path),
        [FileEditRequestDTO(path="dry.py", hunks=(EditHunkDTO(target="v = 1", replacement="v = 2"),))],
        dry_run=True,
    )
    assert res_dry.success is True
    assert f.read_text(encoding="utf-8") == "v = 1\n"

    too_many = [FileEditRequestDTO(path=f"f{i}.txt", create="x") for i in range(51)]
    res_cap = apply_batch_edits(str(tmp_path), too_many)
    assert res_cap.success is False
    assert any("50" in d for d in res_cap.diagnostics)


# ---------------------------------------------------------------------------
# 4. RESILIENCE / CLI CONTRACT (ActionBundler batch_edit & git_query + CLI --json)
# ---------------------------------------------------------------------------


def test_m5_cli_contract_action_bundler_batch_edit_and_cli_json(tmp_path: Path) -> None:
    f = tmp_path / "target.py"
    f.write_text("status = 'old'\n", encoding="utf-8")

    bundle = ActionBundler.execute_batch(
        [
            {
                "id": "edit_1",
                "action": "batch_edit",
                "edits": [{"path": "target.py", "hunks": [{"target": "status = 'old'", "replacement": "status = 'new'"}]}],
            }
        ],
        repo_root=str(tmp_path),
    )
    assert bundle["results"]["edit_1"]["status"] == "SUCCESS"
    assert f.read_text(encoding="utf-8") == "status = 'new'\n"

    payload = json.dumps({"cwd": str(tmp_path), "edits": [{"path": "target.py", "hunks": [{"target": "status = 'new'", "replacement": "status = 'cli'"}]}]})
    proc = run_cli_inprocess(
        [sys.executable, "tools/runtime/batch_editor.py", "--stdin", "--json"],
        input=payload,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["success"] is True
    assert f.read_text(encoding="utf-8") == "status = 'cli'\n"
