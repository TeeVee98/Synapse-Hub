#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario Verification Battery for M5: Spec-Kit Go/Kill Gate, Converge, Complexity & PlanHarvester Memory Archive."""

import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path

import pytest


def test_assess_idea_converge_and_memory_archive_positive(tmp_path: Path) -> None:
    """Positive: strong criteria -> go, converge detects unbuilt files, harvester archives memory snapshot."""
    from tools.core.task_graph_memory import TaskGraphMemory
    from tools.design.plan_harvester import archive_completed_plan_memory
    from tools.design.super_plan_engine import (
        assess_idea_gate,
        converge_plan_delta,
        score_milestone_complexity,
    )

    # 1. Idea assessment: GO
    verdict = assess_idea_gate(
        slug="graph-memory",
        criteria={
            "problem_validity": "strong",
            "evidence_strength": "strong",
            "value_vs_inaction": "adequate",
            "feasibility_fit": "strong",
            "strategic_fit": "strong",
            "risk_posture": "adequate",
        },
        concept_shaped=True,
    )
    assert verdict.verdict == "go"
    assert verdict.downgraded_from_go is False
    assert verdict.slug == "graph-memory"

    # 2. Converge spec-to-code delta
    existing_file = tmp_path / "tools" / "existing.py"
    existing_file.parent.mkdir(parents=True, exist_ok=True)
    existing_file.write_text("def ok():\n    return 1\n", encoding="utf-8")

    plan_md = """### Milestone 1: Existing
- **Node ID:** `M1` | **depends_on:** `[]`
- **Write Set:** `['tools/existing.py']`

### Milestone 2: Unbuilt
- **Node ID:** `M2` | **depends_on:** `[M1]`
- **Write Set:** `['tools/unbuilt_new.py']`
"""
    delta = converge_plan_delta(plan_md, repo_root=str(tmp_path))
    assert delta["completed_milestones"] == ["M1"]
    assert delta["remaining_milestones"] == ["M2"]
    assert "tools/unbuilt_new.py" in delta["missing_files"]

    # 3. Complexity scorer (task-master pattern)
    high_c = score_milestone_complexity(
        files=["a.py", "b.py", "c.py"],
        has_state_mutation=True,
        cross_boundary=True,
        fan_in=40,
    )
    assert high_c["complexity_score"] >= 7
    assert high_c["expand_recommended"] is True

    # 4. PlanHarvester memory archival (shrimp pattern)
    snap_id = archive_completed_plan_memory(
        plan_slug="graph-memory",
        title="Task Graph Memory Upgrade",
        calibration={"accuracy_score": 1.0, "planned_files": ["tools/existing.py"]},
        repo_root=str(tmp_path),
    )
    assert snap_id >= 1
    with TaskGraphMemory(tmp_path / ".synapse" / "task_graph.db") as mem:
        snaps = mem.list_archived_snapshots()
        assert len(snaps) == 1
        assert snaps[0]["plan_slug"] == "graph-memory"


def test_assess_idea_and_symlink_guard_negative(tmp_path: Path, linked_path) -> None:
    """Negative: weak evidence downgrades go->needs-clarification; weak problem -> kill; symlink escape blocked."""
    from tools.design.super_plan_engine import assess_idea_gate, resolve_safe_plan_path

    # Weak evidence forces downgrade from go -> needs-clarification
    v_clarify = assess_idea_gate(
        slug="unproven-cache",
        criteria={
            "problem_validity": "strong",
            "evidence_strength": "unknown",
            "value_vs_inaction": "strong",
            "feasibility_fit": "adequate",
            "strategic_fit": "adequate",
            "risk_posture": "adequate",
        },
        concept_shaped=True,
    )
    assert v_clarify.verdict == "needs-clarification"
    assert v_clarify.downgraded_from_go is True
    assert len(v_clarify.required_clarifications) >= 1

    # Weak problem validity -> kill
    v_kill = assess_idea_gate(
        slug="vanity-rewrite",
        criteria={
            "problem_validity": "weak",
            "evidence_strength": "strong",
            "value_vs_inaction": "weak",
            "feasibility_fit": "adequate",
            "strategic_fit": "weak",
            "risk_posture": "weak",
        },
        concept_shaped=True,
    )
    assert v_kill.verdict == "kill"

    # Symlink traversal attack blocked
    outside = tmp_path.parent / "outside_escape_target"
    outside.mkdir(exist_ok=True)
    synapse_dir = tmp_path / ".synapse"
    synapse_dir.mkdir(parents=True, exist_ok=True)
    evil_link = synapse_dir / "plans"
    linked_path(outside, evil_link)

    with pytest.raises(ValueError, match="symlink|escape|traversal"):
        resolve_safe_plan_path("my-plan", repo_root=str(tmp_path))


def test_super_plan_reasoning_boundaries(tmp_path: Path) -> None:
    """Boundary: unshaped concept downgrades go, invalid slug rejected, low complexity does not expand."""
    from tools.design.super_plan_engine import (
        assess_idea_gate,
        resolve_safe_plan_path,
        score_milestone_complexity,
    )

    v_unshaped = assess_idea_gate(
        slug="raw-idea",
        criteria={
            "problem_validity": "strong",
            "evidence_strength": "adequate",
            "value_vs_inaction": "adequate",
            "feasibility_fit": "adequate",
            "strategic_fit": "adequate",
            "risk_posture": "adequate",
        },
        concept_shaped=False,
    )
    assert v_unshaped.verdict == "needs-clarification"
    assert v_unshaped.downgraded_from_go is True

    with pytest.raises(ValueError, match="slug"):
        resolve_safe_plan_path("///...", repo_root=str(tmp_path))

    low_c = score_milestone_complexity(files=["one.py"], has_state_mutation=False, cross_boundary=False, fan_in=0)
    assert 1 <= low_c["complexity_score"] <= 4
    assert low_c["expand_recommended"] is False


def test_super_plan_new_cli_subcommands_json(tmp_path: Path) -> None:
    """CLI Contract: assess-idea and converge subcommands emit valid JSON with exit 0."""
    script = Path(__file__).resolve().parents[2] / "tools" / "design" / "super_plan_engine.py"

    r1 = run_cli_inprocess(
        [
            sys.executable,
            str(script),
            "assess-idea",
            "--slug",
            "mcp-reasoning",
            "--criteria",
            "problem_validity=strong,evidence_strength=adequate,value_vs_inaction=strong,feasibility_fit=strong,strategic_fit=strong,risk_posture=adequate",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r1.returncode == 0, r1.stderr
    p1 = json.loads(r1.stdout)
    assert p1["verdict"] == "go"

    plan_file = tmp_path / "plan.md"
    plan_file.write_text("### Milestone 1: Test\n- **Node ID:** `M1` | **depends_on:** `[]`\n- **Write Set:** `['missing_file.py']`\n", encoding="utf-8")
    r2 = run_cli_inprocess(
        [sys.executable, str(script), "converge", "--file", str(plan_file), "--repo-root", str(tmp_path), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r2.returncode == 0, r2.stderr
    p2 = json.loads(r2.stdout)
    assert p2["remaining_milestones"] == ["M1"]


def test_positive_governed_pre_plan_research_model_cap_and_block_format(tmp_path: Path) -> None:
    """Positive: thinking model caps broad research at <=3 tracks and formats governance + unresolved metadata."""
    from tools.design.super_plan_engine import (
        _format_pre_plan_research_block,
        evaluate_external_research_cue,
        run_pre_plan_research,
    )

    broad_task = "Compare PostgreSQL vs SQLite WAL architecture, benchmarks, and replication tradeoffs"
    cue_thinking = evaluate_external_research_cue(broad_task, 0, model_id="gemini-4-neon", step_budget=10)
    assert cue_thinking.complexity_tier == "broad"
    assert cue_thinking.model_capped is True
    assert 2 <= cue_thinking.recommended_tracks <= 3
    assert cue_thinking.step_budget_per_track == 10
    assert len(cue_thinking.sub_questions) == cue_thinking.recommended_tracks

    cue_fast = evaluate_external_research_cue(broad_task, 0, model_id="gemini-3.8-flash", step_budget=10)
    assert cue_fast.complexity_tier == "broad"
    assert cue_fast.model_capped is False
    assert 3 <= cue_fast.recommended_tracks <= 5

    doc = tmp_path / "README.md"
    doc.write_text(
        "# WAL Notes\nPostgreSQL and SQLite WAL architecture supports 1000 page checkpoints and concurrent readers.\n",
        encoding="utf-8",
    )
    brief = run_pre_plan_research(
        broad_task,
        target_files=["README.md"],
        repo_root=str(tmp_path),
        adr_dir=str(tmp_path / "docs" / "adr"),
        model_id="gemini-4-neon",
        step_budget=9,
    )
    deep = brief["deep_research"]
    storm = brief["storm_synthesis"]
    assert deep["model_capped"] is True
    assert 2 <= len(deep["track_outcomes"]) <= 3
    assert deep["followup_passes_used"] <= 1
    assert "conflicts" in storm
    assert "top_line_summary" in storm

    block = _format_pre_plan_research_block(brief)
    assert "## Pre-Plan Research & Novelty Grounding" in block
    assert "model_capped=`True`" in block
    assert "Unresolved" in block


def test_negative_governed_pre_plan_research_rejects_out_of_range_step_budget(tmp_path: Path) -> None:
    """Negative: invalid step_budget (<8 or >12) raises ValueError deterministically."""
    from tools.design.super_plan_engine import evaluate_external_research_cue, run_pre_plan_research

    with pytest.raises(ValueError, match="8 and 12"):
        evaluate_external_research_cue("SQLite WAL", 0, step_budget=6)
    with pytest.raises(ValueError, match="8 and 12"):
        run_pre_plan_research("SQLite WAL", repo_root=str(tmp_path), step_budget=15)


def test_boundary_narrow_cue_and_unknown_model_fallback() -> None:
    """Boundary: narrow lookup uses <=2 tracks, unknown non-thinking model does not cap."""
    from tools.design.super_plan_engine import evaluate_external_research_cue

    narrow_cue = evaluate_external_research_cue("SQLite WAL", 1, model_id="gemini-4-neon", step_budget=8)
    assert narrow_cue.complexity_tier == "narrow"
    assert narrow_cue.recommended_tracks <= 2
    assert narrow_cue.model_capped is False
    assert narrow_cue.step_budget_per_track == 8
    assert narrow_cue.external_research_recommended is False

    unknown_cue = evaluate_external_research_cue(
        "Compare distributed consensus protocols, architecture, and tradeoffs",
        0,
        model_id="custom-fast-local-v1",
        step_budget=12,
    )
    assert unknown_cue.model_capped is False
    assert unknown_cue.step_budget_per_track == 12
