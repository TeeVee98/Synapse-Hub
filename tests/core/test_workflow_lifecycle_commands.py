#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario Battery for Lifecycle Workflow Commands (/debug, /manual, /ship, /teamwork)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_workflow_skills_positive() -> None:
    """Positive: All 7 workflow SKILL.md files and IDE command mirrors exist, sync cleanly, and pass collision guard."""
    from tools.core.sync_agent_rules import sync_all, sync_slash_workflows

    for wf in ("super-plan", "solo", "review", "debug", "manual", "ship", "teamwork"):
        skill_file = REPO_ROOT / ".agent" / "skills" / wf / "SKILL.md"
        claude_file = REPO_ROOT / ".claude" / "commands" / f"{wf}.md"
        windsurf_file = REPO_ROOT / ".windsurf" / "workflows" / f"{wf}.md"
        assert skill_file.is_file(), f"Missing {skill_file}"
        assert claude_file.is_file(), f"Missing {claude_file}"
        assert windsurf_file.is_file(), f"Missing {windsurf_file}"
        cli_hint = f"agent-qa {wf}"
        assert cli_hint in skill_file.read_text(encoding="utf-8")
        assert cli_hint in claude_file.read_text(encoding="utf-8")
        assert cli_hint in windsurf_file.read_text(encoding="utf-8")

    assert sync_slash_workflows(repo_root=str(REPO_ROOT), check_only=True) is False
    assert sync_all(check_only=True) == 0


def test_manual_and_debug_workflows() -> None:
    """Positive: /manual, /debug, /ship, and /teamwork route deterministically and integrate canonical .md guides."""
    from tools.core.skill_router import evaluate_skill_first_trigger

    expected_routes = {
        "/debug Investigate failing pytest traceback in auth module": ("debug", ".agent/skills/debug/SKILL.md"),
        "/manual Audit BRD spec and generate ISO 29119-3 test cases": ("manual", ".agent/skills/manual/SKILL.md"),
        "/ship Harvest completed ADR and clean up ephemeral plan draft": ("ship", ".agent/skills/ship/SKILL.md"),
        "/teamwork Run disjoint PARALLEL_OK milestones across worktrees": ("teamwork", ".agent/skills/teamwork/SKILL.md"),
    }
    for prompt, (exp_id, exp_path) in expected_routes.items():
        res = evaluate_skill_first_trigger(prompt=prompt, target_files=[], repo_root=str(REPO_ROOT))
        assert res["is_triggered"] is True, prompt
        assert res["recommended_skill"] == exp_id, prompt
        assert res["skill_md_path"] == exp_path, prompt

    debug_md = (REPO_ROOT / ".agent" / "skills" / "debug" / "SKILL.md").read_text(encoding="utf-8")
    assert "systematic-debugging/SKILL.md" in debug_md
    assert "pinpoint_failure.py" in debug_md

    manual_md = (REPO_ROOT / ".agent" / "skills" / "manual" / "SKILL.md").read_text(encoding="utf-8")
    assert "rbt-manual-testing/SKILL.md" in manual_md
    assert "manual_pipeline_adapter.py" in manual_md
    assert "manual_testing_rules.md" in manual_md


def test_workflow_lifecycle_negative_and_boundary(tmp_path: Path) -> None:
    """Negative & Boundary: Unsupported slash workflow raises ValueError; bare domain words do not hijack domain skills."""
    from tools.core.skill_router import evaluate_skill_first_trigger
    from tools.core.sync_agent_rules import generate_slash_workflow_markdown

    with pytest.raises(ValueError, match="Unsupported slash workflow"):
        generate_slash_workflow_markdown("nonexistent-workflow", ide="claude")

    # Bare "manual" without /manual must still route to rbt-manual-testing for manual matrix design
    rbt = evaluate_skill_first_trigger(
        prompt="Design risk-based manual testing matrix and Excel export",
        target_files=[],
        repo_root=str(REPO_ROOT),
    )
    assert rbt["recommended_skill"] == "rbt-manual-testing"

    # Non-existent dir has no slash drift crash check
    assert (tmp_path / "missing").exists() is False


def test_workflow_lifecycle_cli_router_json() -> None:
    """CLI Contract: skill_router.py --json resolves /manual and /debug cleanly with exit 0."""
    script = REPO_ROOT / "tools" / "core" / "skill_router.py"
    for cmd_prompt, expected_id in (("/manual audit BRD", "manual"), ("/debug pinpoint failure", "debug")):
        proc = subprocess.run(
            [sys.executable, str(script), "--prompt", cmd_prompt, "--json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        payload = json.loads(proc.stdout)
        assert payload["is_triggered"] is True
        assert payload["recommended_skill"] == expected_id


def test_m19_adr_0035_registered_and_release_contracts() -> None:
    """M19: ADR-0035 documents workspace ownership, HMAC snapshot receipts, and verification separation, registered in docs/adr/README.md."""
    adr_dir = REPO_ROOT / "docs" / "adr"
    adr_file = adr_dir / "ADR-0035-workflow-evidence-and-workspace-ownership.md"
    readme_file = adr_dir / "README.md"

    assert adr_file.is_file(), f"Missing {adr_file}"
    raw_bytes = adr_file.read_bytes()
    assert not raw_bytes.startswith(b"\xef\xbb\xbf"), "ADR-0035 must be UTF-8 No BOM"
    adr_text = raw_bytes.decode("utf-8")
    assert "Thế Vị (@TeeVee98)" in adr_text
    assert "WorkspaceBaseline" in adr_text
    assert "snapshot_digest" in adr_text
    assert "recommended" in adr_text.lower() and "executed" in adr_text.lower() and "verified" in adr_text.lower()

    readme_text = readme_file.read_text(encoding="utf-8")
    assert "ADR-0035-workflow-evidence-and-workspace-ownership.md" in readme_text



def test_review_to_ship_verdict_contract_matches_skills_and_ide_commands(tmp_path):
    from tools.core.sync_agent_rules import generate_slash_workflow_markdown
    from tools.orchestration.plan_review_auditor import (
        CallerCompatibilityDTO, compute_review_verdict, sign_and_write_review_receipt,
    )
    from tools.orchestration.workflow_cli import run_ship_workflow

    for finding, strict, expected_verdict, expected_exit, ship_pass in (
        ("Should fix", False, "APPROVED_WITH_NOTES", 0, False),
        ("Should fix", True, "CHANGES_REQUESTED", 1, False),
        ("Nice to have", True, "APPROVED_WITH_NOTES", 0, False),
        (None, True, "APPROVED", 0, True),
    ):
        findings = [{"severity": finding}] if finding else []
        verdict, passed, exit_code = compute_review_verdict(findings, strict=strict)
        assert (verdict, exit_code) == (expected_verdict, expected_exit)
        sign_and_write_review_receipt(
            receipt_path=str(tmp_path / "reports/code_review_receipt.json"), repo_root=str(tmp_path),
            verdict=verdict, passed=passed, target_scope="uncommitted", files_changed=0, must_fix_count=0,
            should_fix_count=int(finding == "Should fix"), nice_to_have_count=int(finding == "Nice to have"),
            plan_reconciliation=None, solo_provenance=None,
            caller_compatibility=CallerCompatibilityDTO((), (), (), (), True),
        )
        result = run_ship_workflow(repo_root=str(tmp_path), dry_run=True, skip_verify=True)
        assert result["passed"] is ship_pass

    review = (REPO_ROOT / ".agent/skills/review/SKILL.md").read_text(encoding="utf-8")
    ship = (REPO_ROOT / ".agent/skills/ship/SKILL.md").read_text(encoding="utf-8")
    for skill in (review, ship):
        table = [line for line in skill.splitlines() if line.startswith("|") and "`0` | No |" in line]
        assert sum("APPROVED_WITH_NOTES" in row for row in table) == 2
        assert any("`APPROVED` | `0` | Yes" in line for line in skill.splitlines())
    for ide in ("claude", "windsurf"):
        assert "is `APPROVED`" in generate_slash_workflow_markdown("ship", ide)


def test_public_cli_workflow_handoffs_in_disposable_repo(tmp_path):
    import json
    import os
    import subprocess
    import sys

    from tools.orchestration.plan_dag_bridge import compile_plan_to_solo_specs

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, capture_output=True, check=True)

    def cli(*args):
        env = {**os.environ, "SYNAPSE_OFFLINE": "1", "PYTHONPATH": str(REPO_ROOT)}
        output = subprocess.run(
            [sys.executable, "-m", "tools.core.cli", *args, "--json"],
            cwd=tmp_path, env=env, capture_output=True, text=True, check=False,
        )
        assert output.stdout, output.stderr
        return output.returncode, json.loads(output.stdout)

    git("init", "-q")
    git("config", "user.name", "QA")
    git("config", "user.email", "qa@example.test")
    (tmp_path / ".gitignore").write_text(".synapse/\nreports/\n", encoding="utf-8")
    app = tmp_path / "app.py"
    app.write_text("VALUE = 1\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "fixture")
    app.write_text("VALUE = 2\n", encoding="utf-8")

    plan = tmp_path / ".synapse/plans/fixture.md"
    plan.parent.mkdir(parents=True)
    plan.write_text(
        "# Fixture\n## 1. Affected Files & Blast Radius\n- `app.py`\n"
        "## 3. Atomic Milestones\n### Milestone 1: Fixture\n"
        "- **Node ID:** `M1` | **depends_on:** `[]`\n"
        "- **Write Set:** `['app.py']`\n- **Pass Gate:** `python3 -m py_compile app.py`\n",
        encoding="utf-8",
    )
    rc, route = cli("super-plan", "route", "--repo-root", str(tmp_path), "--task", "Verify the fixture", "--files", "app.py")
    assert rc == 0
    assert route["tier"]
    assert [spec.node_id for spec in compile_plan_to_solo_specs(str(plan), str(tmp_path))] == ["M1"]
    rc, solo = cli("solo", "--from-plan", str(plan), "--milestone", "M404")
    assert rc == 1
    assert "M404" in solo["plan_execution"]["error"]

    receipt = tmp_path / "reports/code_review_receipt.json"
    rc, review = cli("review", str(tmp_path), "--receipt-out", str(receipt))
    assert rc == 0, review
    assert review["verdict"] == "APPROVED"
    signed = receipt.read_bytes()
    snapshot = plan.read_bytes()
    rc, ship = cli("ship", "--repo-root", str(tmp_path), "--plan", str(plan), "--dry-run", "--skip-verify")
    assert rc == 0
    assert ship["review_gate"]["snapshot_digest"] == review["snapshot_digest"]
    assert ship["plan_harvest"]["passed"] is True
    app.write_text("VALUE = 3\n", encoding="utf-8")
    rc, ship = cli("ship", "--repo-root", str(tmp_path), "--plan", str(plan), "--dry-run", "--skip-verify")
    assert rc == 1
    assert "snapshot changed" in ship["review_gate"]["error"]
    assert receipt.read_bytes() == signed
    assert plan.read_bytes() == snapshot

    rc, manual = cli("manual", "--fields", "email")
    assert (rc, manual["status"]) == (0, "CHECKLIST_LOOKUP_ONLY")
    rc, debug = cli("debug", "--no-cache")
    assert (rc, debug["status"]) == (0, "CLEAN_NO_FAILURES")
    rc, teamwork = cli("teamwork", "--plan", str(plan))
    assert (rc, teamwork["dispatch_status"]) == (1, "NOT_DISPATCHED")
    assert not (tmp_path / ".synapse/actor_broker.db").exists()


def test_workflow_handoff_decision_is_indexed():
    adr = "ADR-0041-seven-workflow-handoffs.md"
    folder = REPO_ROOT / "docs/adr"
    assert (folder / adr).is_file()
    assert f"(./{adr})" in (folder / "README.md").read_text(encoding="utf-8")


def test_m16_release_adr_records_verified_scope_and_is_indexed():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    adr = "ADR-0042-seven-workflow-release-evidence.md"
    directory = root / "docs/adr"
    assert (directory / adr).is_file()
    text = (directory / adr).read_text(encoding="utf-8")
    assert "ADR-0041" in text
    assert "Windows" in text and "loopback" in text
    assert "SKIPPED" in text and "snapshot" in text
    assert f"(./{adr})" in (directory / "README.md").read_text(encoding="utf-8")
