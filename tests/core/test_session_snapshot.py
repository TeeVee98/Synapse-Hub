# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario TDD suite for M2: Fail-Open SessionStart Workspace Snapshot & 24KB Rule-Cap Sentinel."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools.core.session_snapshot import (
    ANTIGRAVITY_RULE_FILE_MAX_BYTES,
    MAX_SNAPSHOT_BYTES,
    OversizedRuleFileDTO,
    WorkspaceSnapshotDTO,
    build_workspace_snapshot,
    detect_oversized_rule_files,
    format_rule_limit_notice,
)


def _init_git_repo(repo_dir: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "config", "user.email", "qa@synapse.local"], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "config", "user.name", "Synapse QA"], cwd=str(repo_dir), check=True)
    (repo_dir / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (repo_dir / "src").mkdir(exist_ok=True)
    (repo_dir / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (repo_dir / "package.json").write_text(
        json.dumps({"name": "demo", "scripts": {"test": "pytest", "lint": "ruff check ."}}),
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "commit", "-q", "-m", "feat: initial snapshot fixture"], cwd=str(repo_dir), check=True)
    (repo_dir / "src" / "app.py").write_text("print('dirty')\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. POSITIVE (Happy Path)
# ---------------------------------------------------------------------------


def test_m2_positive_builds_compact_git_and_layout_snapshot(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    snap = build_workspace_snapshot(str(tmp_path))
    assert isinstance(snap, WorkspaceSnapshotDTO)
    assert snap.byte_length == len(snap.snapshot_text.encode("utf-8"))
    assert snap.byte_length <= MAX_SNAPSHOT_BYTES
    assert "Git: branch" in snap.snapshot_text
    assert "Modified" in snap.snapshot_text
    assert "feat: initial snapshot fixture" in snap.snapshot_text
    assert "src/" in snap.snapshot_text
    assert "Scripts:" in snap.snapshot_text and "test" in snap.snapshot_text


def test_m2_positive_detects_oversized_rule_files_and_formats_notice(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("x" * 24_500, encoding="utf-8")
    rules_dir = tmp_path / ".agent" / "rules"
    rules_dir.mkdir(parents=True)
    (rules_dir / "large.md").write_text("y" * 26_000, encoding="utf-8")

    found = detect_oversized_rule_files(str(tmp_path))
    assert len(found) == 2
    assert isinstance(found[0], OversizedRuleFileDTO)
    assert found[0].rel_path == ".agent/rules/large.md"
    assert found[0].truncated_bytes == 2_000
    notice = format_rule_limit_notice(found)
    assert notice is not None
    assert "[synapse rule-limit]" in notice
    assert "(+1 more)" in notice


# ---------------------------------------------------------------------------
# 2. NEGATIVE (Non-existent / Malformed / Fail-Open)
# ---------------------------------------------------------------------------


def test_m2_negative_nonexistent_workspace_returns_none(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist"
    assert build_workspace_snapshot(str(missing)) is None
    assert detect_oversized_rule_files(str(missing)) == []


def test_m2_negative_session_start_hook_fails_open_on_bad_stdin() -> None:
    proc = subprocess.run(
        [sys.executable, "ai-agents/hooks/session_start.py", "--host", "antigravity"],
        input="{not-valid-json",
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert isinstance(payload, dict)


# ---------------------------------------------------------------------------
# 3. BOUNDARY (Exact 24,000 B vs 24,001 B, $HOME Guard, Timeout, Empty Dir)
# ---------------------------------------------------------------------------


def test_m2_boundary_rule_cap_exact_24000_vs_24001(tmp_path: Path) -> None:
    agents = tmp_path / "AGENTS.md"
    agents.write_text("a" * ANTIGRAVITY_RULE_FILE_MAX_BYTES, encoding="utf-8")
    assert detect_oversized_rule_files(str(tmp_path)) == []
    assert format_rule_limit_notice([]) is None

    agents.write_text("a" * (ANTIGRAVITY_RULE_FILE_MAX_BYTES + 1), encoding="utf-8")
    oversized = detect_oversized_rule_files(str(tmp_path))
    assert len(oversized) == 1
    assert oversized[0].truncated_bytes == 1


def test_m2_boundary_home_dir_skips_depth2_and_empty_dir_is_safe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    snap = build_workspace_snapshot(str(empty_dir))
    assert snap is not None
    assert snap.byte_length <= MAX_SNAPSHOT_BYTES

    fake_home = tmp_path / "fake_home"
    (fake_home / "Desktop" / "secret").mkdir(parents=True)
    (fake_home / "projects" / "nested").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(fake_home))
    home_snap = build_workspace_snapshot(str(fake_home))
    assert home_snap is not None
    assert "Desktop" not in home_snap.snapshot_text
    assert "Layout (1 level):" in home_snap.snapshot_text


def test_m2_boundary_expired_scan_preserves_only_real_context(tmp_path, monkeypatch):
    from tools.core import session_snapshot

    monkeypatch.setattr(session_snapshot, "_build_git_summary", lambda *_: "")
    snap = build_workspace_snapshot(str(tmp_path), scan_timeout_ms=0)
    assert snap is not None and snap.timed_out
    assert snap.snapshot_text == "" and snap.byte_length == 0
    (tmp_path / "pyproject.toml").touch()
    snap = build_workspace_snapshot(str(tmp_path), scan_timeout_ms=0)
    assert snap is not None and snap.timed_out
    assert "Scripts: pytest" in snap.snapshot_text
    assert "Layout:" not in snap.snapshot_text


def test_m2_boundary_scan_timeout_fails_open(tmp_path: Path) -> None:
    for idx in range(15):
        (tmp_path / f"dir_{idx}").mkdir()
    snap = build_workspace_snapshot(str(tmp_path), scan_timeout_ms=0, git_timeout_ms=10)
    assert snap is not None
    assert snap.byte_length <= MAX_SNAPSHOT_BYTES


# ---------------------------------------------------------------------------
# 4. RESILIENCE / CLI CONTRACT (Antigravity & Claude SessionStart Hook)
# ---------------------------------------------------------------------------


def test_m2_cli_contract_session_start_injects_snapshot_and_rule_notice(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    (tmp_path / "AGENTS.md").write_text("x" * 24_512, encoding="utf-8")

    # Antigravity host payload
    proc_agy = subprocess.run(
        [sys.executable, "ai-agents/hooks/session_start.py", "--host", "antigravity"],
        input=json.dumps({"cwd": str(tmp_path)}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_agy.returncode == 0, proc_agy.stderr
    agy_data = json.loads(proc_agy.stdout)
    steps = agy_data.get("injectSteps", [])
    assert len(steps) == 1
    msg = steps[0]["systemMessage"]["systemMessage"]
    assert len(msg.encode("utf-8")) <= MAX_SNAPSHOT_BYTES
    assert "Git: branch" in msg
    assert "[synapse rule-limit]" in msg

    # Claude host payload
    proc_claude = subprocess.run(
        [sys.executable, "ai-agents/hooks/session_start.py", "--host", "claude"],
        input=json.dumps({"cwd": str(tmp_path)}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_claude.returncode == 0, proc_claude.stderr
    claude_data = json.loads(proc_claude.stdout)
    ctx = claude_data["hookSpecificOutput"]["additionalContext"]
    assert len(ctx.encode("utf-8")) <= MAX_SNAPSHOT_BYTES
    assert "Git: branch" in ctx
