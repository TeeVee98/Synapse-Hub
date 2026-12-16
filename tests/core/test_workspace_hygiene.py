#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario TDD suite for tools/core/workspace_hygiene.py (M1)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tools.core.workspace_hygiene import (
    HygienePruneRequestDTO,
    HygienePruneResultDTO,
    main,
    prune_workspace_clutter,
    resolve_runtime_artifact_path,
)


def _init_git_repo(root: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=str(root), check=True)
    subprocess.run(["git", "config", "user.email", "qa@synapse.local"], cwd=str(root), check=True)
    subprocess.run(["git", "config", "user.name", "Synapse QA"], cwd=str(root), check=True)


def test_workspace_hygiene_positive_dry_run_and_apply_prunes_allowlisted_clutter(tmp_path: Path) -> None:
    """TC-01 Positive: dry-run estimates bytes without deleting; apply removes only allowlisted clutter."""
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "old.whl").write_bytes(b"x" * 256)
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "lib.py").write_text("# build", encoding="utf-8")
    (tmp_path / "synapse_hub-5.3.0").mkdir()
    (tmp_path / "synapse_hub-5.3.0" / "PKG-INFO").write_text("info", encoding="utf-8")
    (tmp_path / "reports" / "mutation").mkdir(parents=True)
    (tmp_path / "reports" / "mutation" / "m1.json").write_text("{}", encoding="utf-8")
    (tmp_path / "reports" / "DEBT_LEDGER.md").write_text("# Keep me\n", encoding="utf-8")
    (tmp_path / "jmeter.log").write_text("log", encoding="utf-8")
    (tmp_path / "decisions.tsv.lock").write_text("", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "test_cache_tmp.abc123.json").write_text("{}", encoding="utf-8")
    (tmp_path / "reference_repos").mkdir()
    (tmp_path / "reference_repos" / "keep.txt").write_text("do not delete", encoding="utf-8")

    dry = prune_workspace_clutter(HygienePruneRequestDTO(repo_root=str(tmp_path), dry_run=True))
    assert isinstance(dry, HygienePruneResultDTO)
    assert dry.success is True
    assert dry.dry_run is True
    assert dry.error_code is None
    assert dry.reclaimed_bytes >= 256
    assert "dist" in dry.removed_paths
    assert "reports/mutation" in dry.removed_paths
    assert "jmeter.log" in dry.removed_paths
    assert "decisions.tsv.lock" in dry.removed_paths
    assert "tools/test_cache_tmp.abc123.json" in dry.removed_paths
    assert "reference_repos" not in dry.removed_paths
    assert (tmp_path / "dist" / "old.whl").exists()

    applied = prune_workspace_clutter(HygienePruneRequestDTO(repo_root=str(tmp_path), dry_run=False))
    assert applied.success is True
    assert applied.dry_run is False
    assert applied.reclaimed_bytes == dry.reclaimed_bytes
    assert applied.skipped_tracked_paths == ()
    assert not (tmp_path / "dist").exists()
    assert not (tmp_path / "build").exists()
    assert not (tmp_path / "synapse_hub-5.3.0").exists()
    assert not (tmp_path / "reports" / "mutation").exists()
    assert not (tmp_path / "jmeter.log").exists()
    assert not (tmp_path / "decisions.tsv.lock").exists()
    assert not (tmp_path / "tools" / "test_cache_tmp.abc123.json").exists()
    assert (tmp_path / "reports" / "DEBT_LEDGER.md").read_text(encoding="utf-8") == "# Keep me\n"
    assert (tmp_path / "reference_repos" / "keep.txt").exists()


def test_workspace_hygiene_positive_category_flags_scope_pruning(tmp_path: Path) -> None:
    """Category flags independently toggle dist, reports, and runtime locks."""
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "a.whl").write_bytes(b"1234")
    (tmp_path / "jmeter.log").write_text("log", encoding="utf-8")
    (tmp_path / "decisions.tsv.lock").write_text("lk", encoding="utf-8")

    res = prune_workspace_clutter(
        HygienePruneRequestDTO(
            repo_root=str(tmp_path),
            prune_dist=False,
            prune_reports=True,
            prune_runtime_locks=False,
            dry_run=False,
        )
    )
    assert res.success is True
    assert res.removed_paths == ("jmeter.log",)
    assert (tmp_path / "dist" / "a.whl").exists()
    assert not (tmp_path / "jmeter.log").exists()
    assert (tmp_path / "decisions.tsv.lock").exists()


def test_workspace_hygiene_negative_refuses_tracked_files_and_path_traversal(tmp_path: Path) -> None:
    """TC-02 Negative: tracked files are never deleted; invalid paths and traversal raise ValueError."""
    _init_git_repo(tmp_path)
    tracked_lock = tmp_path / "decisions.tsv"
    tracked_lock.write_text("ts\tphase\n", encoding="utf-8")
    subprocess.run(["git", "add", "decisions.tsv"], cwd=str(tmp_path), check=True)
    subprocess.run(["git", "commit", "-q", "-m", "track decisions"], cwd=str(tmp_path), check=True)

    untracked_log = tmp_path / "jmeter.log"
    untracked_log.write_text("junk", encoding="utf-8")

    res = prune_workspace_clutter(HygienePruneRequestDTO(repo_root=str(tmp_path), dry_run=False))
    assert res.success is True
    assert "decisions.tsv" in res.skipped_tracked_paths
    assert "decisions.tsv" not in res.removed_paths
    assert tracked_lock.exists()
    assert "jmeter.log" in res.removed_paths
    assert not untracked_log.exists()

    with pytest.raises(ValueError, match="repo_root"):
        prune_workspace_clutter(HygienePruneRequestDTO(repo_root=str(tmp_path / "missing_dir")))

    with pytest.raises(ValueError, match="artifact_name"):
        resolve_runtime_artifact_path(str(tmp_path), "")

    with pytest.raises(ValueError, match="traversal"):
        resolve_runtime_artifact_path(str(tmp_path), "../escape.json")

    with pytest.raises(ValueError, match="traversal"):
        resolve_runtime_artifact_path(
            str(tmp_path), "decisions.tsv", legacy_relpath="../outside.tsv", for_read=True
        )

    # Whitespace-only and absolute path rejection (kills boolean/short-circuit mutants)
    with pytest.raises(ValueError, match="repo_root"):
        resolve_runtime_artifact_path("   ", "decisions.tsv")
    with pytest.raises(ValueError, match="artifact_name"):
        resolve_runtime_artifact_path(str(tmp_path), "   ")
    with pytest.raises(ValueError, match="traversal"):
        resolve_runtime_artifact_path(str(tmp_path), str((tmp_path / "abs.json").resolve()))
    with pytest.raises(ValueError, match="traversal"):
        resolve_runtime_artifact_path(
            str(tmp_path), "decisions.tsv", legacy_relpath=str((tmp_path / "abs.tsv").resolve()), for_read=True
        )

    # Corrupt .git dir causes non-zero git ls-files exit; prune must not crash (check=False)
    corrupt = tmp_path / "corrupt_repo"
    corrupt.mkdir()
    (corrupt / ".git").write_text("not a valid gitdir", encoding="utf-8")
    (corrupt / "jmeter.log").write_text("junk", encoding="utf-8")
    corrupt_res = prune_workspace_clutter(HygienePruneRequestDTO(repo_root=str(corrupt)))
    assert corrupt_res.dry_run is True
    assert corrupt_res.removed_paths == ("jmeter.log",)

    # Verify frozen dataclass immutability and default dry_run=True
    default_req = HygienePruneRequestDTO(repo_root=str(tmp_path))
    assert default_req.dry_run is True
    with pytest.raises(Exception):
        default_req.dry_run = False  # type: ignore[misc]
    with pytest.raises(Exception):
        corrupt_res.success = False  # type: ignore[misc]


def test_workspace_hygiene_boundary_empty_workspace_and_runtime_read_fallback(tmp_path: Path) -> None:
    """TC-03 Boundary: empty workspace reclaims 0 bytes; runtime resolver falls back to legacy read only when present."""
    empty_res = prune_workspace_clutter(HygienePruneRequestDTO(repo_root=str(tmp_path), dry_run=False))
    assert empty_res.success is True
    assert empty_res.reclaimed_bytes == 0
    assert empty_res.removed_paths == ()
    assert empty_res.skipped_tracked_paths == ()

    canonical = resolve_runtime_artifact_path(str(tmp_path), "repo_map.json")
    assert canonical == (tmp_path / ".synapse" / "runtime" / "repo_map.json").resolve()
    assert not (tmp_path / ".synapse").exists()

    legacy = tmp_path / "decisions.tsv"
    legacy.write_text("legacy", encoding="utf-8")
    # Default for_read=False must still return canonical runtime path even when legacy exists
    write_default = resolve_runtime_artifact_path(str(tmp_path), "decisions.tsv", legacy_relpath="decisions.tsv")
    assert write_default == (tmp_path / ".synapse" / "runtime" / "decisions.tsv").resolve()
    read_legacy = resolve_runtime_artifact_path(
        str(tmp_path), "decisions.tsv", legacy_relpath="decisions.tsv", for_read=True
    )
    assert read_legacy == legacy.resolve()

    canonical_dec = tmp_path / ".synapse" / "runtime" / "decisions.tsv"
    canonical_dec.parent.mkdir(parents=True, exist_ok=True)
    canonical_dec.write_text("canonical", encoding="utf-8")
    read_canonical = resolve_runtime_artifact_path(
        str(tmp_path), "decisions.tsv", legacy_relpath="decisions.tsv", for_read=True
    )
    assert read_canonical == canonical_dec.resolve()


def test_workspace_hygiene_cli_dry_run_json_and_error_exit(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """TC-04 CLI Contract: --dry-run --json emits structured payload and exits 0; missing repo exits 2."""
    (tmp_path / "jmeter.log").write_text("12345", encoding="utf-8")

    rc = main(["--repo-root", str(tmp_path), "--dry-run", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["success"] is True
    assert payload["dry_run"] is True
    assert payload["reclaimed_bytes"] == 5
    assert payload["removed_paths"] == ["jmeter.log"]
    assert (tmp_path / "jmeter.log").exists()

    rc_bad = main(["--repo-root", str(tmp_path / "nope"), "--json"])
    assert rc_bad == 2
    err_payload = json.loads(capsys.readouterr().out)
    assert err_payload["success"] is False
    assert err_payload["error_code"] == "INVALID_REPO_ROOT"
