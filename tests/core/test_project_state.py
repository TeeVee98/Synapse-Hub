#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario Battery for project_state.json Single Source of Truth & Deterministic Markdown View."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.core import project_state


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_project_state_sot_positive_json_first_and_extra_keys_preserved(tmp_path: Path) -> None:
    """Positive: project_state.json is canonical SOT, preserves extra keys, renders deterministic MD < 50 lines."""
    nested_dir = tmp_path / "nested_new" / "proj"
    state_md = Path(project_state.init_state(str(nested_dir), goal="Wave 2 SOT Goal"))
    state_json = Path(project_state.resolve_state_json(str(nested_dir)))

    assert state_json.is_file()
    assert state_md.is_file()

    data = project_state.read_state_json(str(nested_dir))
    assert data is not None
    assert data["tasks"][0]["id"] == "task-1"
    assert data["overall_status"] == project_state.ProjectOverallStatus.READY.value
    assert data["shift_change_metadata"]["source_of_truth"] == "project_state.json"
    assert data["state_envelope"]["machine"] == "project_state"
    assert data["state_envelope"]["current_state"] == "READY"
    assert "IN_PROGRESS" in data["state_envelope"]["allowed_next"]

    # Inject external key (e.g. super_plan_engine coupling_memory) into JSON SOT
    data["coupling_memory"] = {"tools/core/project_state.py": 0.85}
    state_json.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    # Mutate via update_state and verify extra key survives and Markdown matches deterministic render
    project_state.update_state(
        str(nested_dir),
        goal="Wave 2 Active Goal",
        completed_task="Completed M1",
        pending_task="Verify M2 SOT",
        watchpoint="tools/core/project_state.py",
        gate_status="11/11 PASS",
        sync_memory_os=False,
    )
    updated = project_state.read_state_json(str(nested_dir))
    assert updated is not None
    assert updated["coupling_memory"] == {"tools/core/project_state.py": 0.85}
    assert updated["overall_status"] == project_state.ProjectOverallStatus.IN_PROGRESS.value
    assert updated["active_goal"] == "Wave 2 Active Goal"
    assert updated["state_envelope"]["current_state"] == "IN_PROGRESS"
    assert "READY" in updated["state_envelope"]["allowed_next"]
    assert updated["watchpoints"] == ["Focus: tools/core/project_state.py"]

    rendered = project_state.render_project_state_markdown(updated)
    assert state_md.read_text(encoding="utf-8") == rendered
    assert len(rendered.splitlines()) < 50

    consistency = project_state.verify_state_consistency(str(nested_dir))
    assert consistency["consistent"] is True
    assert consistency["drift_reasons"] == []
    assert consistency["state_envelope"]["current_state"] == "IN_PROGRESS"

    # Complete task by ID directly against JSON SOT
    completed_ok = project_state.complete_task_by_id_or_title(str(nested_dir), "Verify M2 SOT")
    assert completed_ok is True
    after_complete = project_state.read_state_json(str(nested_dir))
    assert after_complete is not None
    assert after_complete["coupling_memory"] == {"tools/core/project_state.py": 0.85}
    matching = [t for t in after_complete["tasks"] if t["title"] == "Verify M2 SOT"]
    assert len(matching) == 1 and matching[0]["completed"] is True and matching[0]["status"] == "COMPLETED"

    # DoD sync preserves coupling_memory and transitions back to READY
    project_state.sync_project_state_dod(str(nested_dir), gate_status="11/11 PASS (100% DoD)", test_passed=420)
    after_dod = project_state.read_state_json(str(nested_dir))
    assert after_dod is not None
    assert after_dod["overall_status"] == project_state.ProjectOverallStatus.READY.value
    assert after_dod["coupling_memory"] == {"tools/core/project_state.py": 0.85}
    assert after_dod["state_envelope"]["current_state"] == "READY"
    assert project_state.verify_state_consistency(str(nested_dir))["consistent"] is True


def test_project_state_sot_negative_write_error_not_swallowed_and_drift_detected(tmp_path: Path, caplog) -> None:
    """Negative: Unwritable project_state.json raises OSError visibly; MD drift & corrupt JSON are flagged."""
    blocked_dir = tmp_path / "blocked_json"
    blocked_dir.mkdir()
    # Create a directory at project_state.json path so writing JSON fails with OSError
    (blocked_dir / "project_state.json").mkdir()

    with caplog.at_level("WARNING"):
        with pytest.raises(OSError):
            project_state.init_state(str(blocked_dir), goal="Should fail visibly")
    assert "Failed to persist project state file" in caplog.text

    # Drift detection when PROJECT_STATE.md is manually tampered
    drift_dir = tmp_path / "drift_case"
    drift_dir.mkdir()
    project_state.init_state(str(drift_dir), goal="Clean SOT")
    md_path = Path(project_state.resolve_state_file(str(drift_dir)))
    md_path.write_text("# Tampered Markdown\n- manual drift\n", encoding="utf-8")

    report = project_state.verify_state_consistency(str(drift_dir))
    assert report["consistent"] is False
    assert any("drift" in r.lower() or "mismatch" in r.lower() for r in report["drift_reasons"])

    # Missing JSON or corrupted JSON flagged cleanly
    corrupt_dir = tmp_path / "corrupt_json"
    corrupt_dir.mkdir()
    (corrupt_dir / "project_state.json").write_text("{not-valid-json", encoding="utf-8")
    corrupt_report = project_state.verify_state_consistency(str(corrupt_dir))
    assert corrupt_report["consistent"] is False
    assert len(corrupt_report["drift_reasons"]) >= 1

    # Non-existent task completion returns False
    assert project_state.complete_task_by_id_or_title(str(drift_dir), "does-not-exist-999") is False


def test_project_state_sot_boundary_rolling_window_and_legacy_md_migration(tmp_path: Path) -> None:
    """Boundary: Rolling window caps tasks at 8, MD stays < 50 lines, and legacy MD-only repo migrates to JSON."""
    cap_dir = tmp_path / "cap_case"
    cap_dir.mkdir()
    project_state.init_state(str(cap_dir), goal="Rolling Cap Test")
    # With 5 completed tasks (<= 8 total), none should be pruned
    for idx in range(4):
        project_state.update_state(str(cap_dir), completed_task=f"Early {idx}", sync_memory_os=False)
    under_cap = project_state.read_state_json(str(cap_dir))
    assert under_cap is not None
    assert len(under_cap["tasks"]) == 6

    for idx in range(8):
        project_state.update_state(str(cap_dir), completed_task=f"Done {idx}", sync_memory_os=False)

    cap_data = project_state.read_state_json(str(cap_dir))
    assert cap_data is not None
    assert len(cap_data["tasks"]) <= 8
    md_lines = Path(project_state.resolve_state_file(str(cap_dir))).read_text(encoding="utf-8").splitlines()
    assert len(md_lines) < 50

    # Empty tasks + placeholder watchpoints filtered + >3 watchpoints boundary
    empty_md = project_state.render_project_state_markdown(
        {
            "project": "BoundaryProj",
            "last_sync": "2026-12-11 00:00:00",
            "overall_status": "READY",
            "active_goal": "Empty Tasks",
            "tasks": [],
            "watchpoints": [
                "",
                "Target Suite / Script: `[None]`",
                "Failing Locator / Line: `[None]`",
                "W1",
                "W2",
                "W3",
                "W4",
            ],
            "quality_verification": {"ten_quality_gates": "READY"},
        }
    )
    assert "- [ ] Standby for instructions" in empty_md
    assert "Target Suite / Script: `[None]`" not in empty_md
    assert "Failing Locator / Line: `[None]`" not in empty_md
    assert "W3" in empty_md and "W4" not in empty_md
    assert len(empty_md.splitlines()) < 50

    # Legacy Markdown-only directory migrates cleanly to JSON SOT preserving IN_PROGRESS status
    legacy_dir = tmp_path / "legacy_md_only"
    legacy_dir.mkdir()
    (legacy_dir / "PROJECT_STATE.md").write_text(
        "# Project Execution State (`PROJECT_STATE.md`)\n\n"
        "- **Project:** `legacy_md_only`\n"
        "- **Last Sync:** `2026-12-11 00:00:00`\n"
        "- **Overall Status:** `IN_PROGRESS`\n\n"
        "## 1. Active Goal\n"
        "- Legacy Migrated Goal\n\n"
        "## 2. Task Checklist (Rolling Window - Max 8 active items)\n"
        "- [x] Legacy Done Task\n"
        "- [ ] Legacy Open Task\n\n"
        "## 3. Active Watchpoints & Healing (Max 3 items)\n"
        "- Focus: legacy_file.py\n\n"
        "## 4. Quality Verification\n"
        "- 11 Quality Gates: `READY`\n"
        "- Clean POM Integrity: `VERIFIED`\n",
        encoding="utf-8",
    )
    migrated = project_state.read_state_json(str(legacy_dir))
    assert migrated is not None
    assert migrated["overall_status"] == "IN_PROGRESS"
    assert migrated["active_goal"] == "Legacy Migrated Goal"
    assert [t["title"] for t in migrated["tasks"]] == ["Legacy Done Task", "Legacy Open Task"]
    assert migrated["watchpoints"] == ["Focus: legacy_file.py"]
    assert Path(project_state.resolve_state_json(str(legacy_dir))).is_file()


def test_project_state_sot_cli_status_json_and_stateless_block(tmp_path: Path, capsys) -> None:
    """CLI/Resilience: CLI status --json emits state_envelope and stateless-block renders cleanly."""
    rc = project_state.main(["status", str(tmp_path), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["state_envelope"]["machine"] == "project_state"
    assert payload["state_envelope"]["current_state"] == "READY"
    assert payload["shift_change_metadata"]["source_of_truth"] == "project_state.json"

    rc_block = project_state.main(["stateless-block", str(tmp_path)])
    assert rc_block == 0
    assert "Compact Rolling State" in capsys.readouterr().out


def test_project_state_runtime_containment_and_legacy_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M3 Phase 1C: SYNAPSE_RUNTIME_STATE=1 routes PROJECT_STATE.md into .synapse/runtime/ with legacy read fallback."""
    monkeypatch.setenv("SYNAPSE_RUNTIME_STATE", "1")
    state_md = Path(project_state.init_state(str(tmp_path), goal="Contained Runtime Snapshot"))
    assert state_md.resolve() == (tmp_path / ".synapse" / "runtime" / "PROJECT_STATE.md").resolve()
    assert state_md.is_file()
    assert not (tmp_path / "PROJECT_STATE.md").exists()
    assert Path(project_state.resolve_state_json(str(tmp_path))).is_file()
    assert project_state.verify_state_consistency(str(tmp_path))["consistent"] is True

    # Legacy root PROJECT_STATE.md fallback when canonical runtime snapshot does not exist yet
    legacy_dir = tmp_path / "legacy_contained"
    legacy_dir.mkdir()
    (legacy_dir / "PROJECT_STATE.md").write_text(
        "# Project Execution State (`PROJECT_STATE.md`)\n\n"
        "- **Project:** `legacy_contained`\n"
        "- **Last Sync:** `2026-12-16 00:00:00`\n"
        "- **Overall Status:** `IN_PROGRESS`\n\n"
        "## 1. Active Goal\n- Legacy Root Snapshot\n\n"
        "## 2. Task Checklist (Rolling Window - Max 8 active items)\n- [ ] Migrate cleanly\n",
        encoding="utf-8",
    )
    migrated = project_state.read_state_json(str(legacy_dir))
    assert migrated is not None
    assert migrated["active_goal"] == "Legacy Root Snapshot"
    assert (legacy_dir / ".synapse" / "runtime" / "PROJECT_STATE.md").is_file()

