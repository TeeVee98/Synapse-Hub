#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario Verification Battery for Closed-Loop /review -> /solo Repair, TrajectoryChooser,
External Research Cue, and Critical-Path Cross-Review Escalation.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Dict

import pytest


def _init_git_repo(repo_dir: Path, files: Dict[str, str]) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "config", "user.email", "qa@synapse.local"], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "config", "user.name", "Synapse QA"], cwd=str(repo_dir), check=True)
    for rel, content in files.items():
        target = repo_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(repo_dir), check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(repo_dir), check=True)


def _write_minimal_plan(repo_dir: Path) -> Path:
    plan_file = repo_dir / "plan.md"
    plan_file.write_text(
        "# Fast-Track Micro-Plan: Closed Loop Repair Check\n\n"
        "## 1. Affected Files & Blast Radius\n"
        "| Action | File Path & Structural Anchor | Scope & Responsibility |\n"
        "|---|---|---|\n"
        "| `[MODIFY]` | `src/app.py` (L1-L3) | Core |\n\n"
        "## 2. Data Flow & Interface Signatures\n"
        "```python\ndef run() -> int:\n    ...\n```\n\n"
        "## 3. Atomic Milestones (Execution DAG)\n"
        "### Milestone 1: Core\n"
        "- **Node ID:** `M1` | **depends_on:** `[]`\n"
        "- **Write Set:** `['src/app.py', 'tests/test_app.py']`\n"
        "- **Rollback Hook:** `git checkout -- src/app.py`\n"
        f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_app.py -q`\n\n"
        "## 4. Verification Matrix\n"
        "| ID | Test Scenario | Input | Expected | Verification Command |\n"
        "|---|---|---|---|---|\n"
        f"| **TC-01** | Pos | valid | 1 | `{sys.executable} -m pytest tests/test_app.py -q` |\n",
        encoding="utf-8",
    )
    return plan_file


# ==============================================================================
# 1. POSITIVE SCENARIOS
# ==============================================================================


def test_closed_loop_repair_and_trajectory_chooser_positive(tmp_path: Path) -> None:
    """Positive: TrajectoryChooser selects highest-verified repair round and execute_plan_via_solo recovers from CHANGES_REQUESTED."""
    from tools.orchestration.plan_dag_bridge import execute_plan_via_solo
    from tools.orchestration.solo_runner import (
        ClosedLoopRepairReceiptDTO,
        WorkflowRepairAttemptDTO,
        select_best_repair_trajectory,
    )

    attempts = (
        WorkflowRepairAttemptDTO(
            round_index=0,
            screening_score=0.5,
            verification_score=0.4,
            review_verdict="CHANGES_REQUESTED",
            findings_count=2,
        ),
        WorkflowRepairAttemptDTO(
            round_index=1,
            screening_score=0.9,
            verification_score=0.6,
            review_verdict="CHANGES_REQUESTED",
            findings_count=1,
        ),
        WorkflowRepairAttemptDTO(
            round_index=2,
            screening_score=0.85,
            verification_score=1.0,
            review_verdict="APPROVED",
            findings_count=0,
        ),
    )
    receipt = select_best_repair_trajectory(attempts, top_k=3)
    assert isinstance(receipt, ClosedLoopRepairReceiptDTO)
    assert receipt.chosen_round_index == 2
    assert receipt.final_verdict == "APPROVED"
    assert receipt.passed is True
    assert receipt.rounds_executed == 3

    # End-to-end bounded repair on execute_plan_via_solo: initial diff has unused import ('Should/Nice') or eval ('Must fix'), repair fixes it
    repo = tmp_path / "repair_repo"
    _init_git_repo(
        repo,
        {
            "src/app.py": "def run() -> int:\n    return 1\n",
            "tests/test_app.py": "from src.app import run\n\ndef test_run():\n    assert run() == 1\n",
        },
    )
    # Introduce a Must-fix swallowed exception so initial /review returns CHANGES_REQUESTED
    (repo / "src" / "app.py").write_text(
        "def run() -> int:\n    try:\n        return 1\n    except Exception:\n        pass\n    return 1\n",
        encoding="utf-8",
    )
    plan_file = _write_minimal_plan(repo)

    def _repair_hook(round_idx: int, review_payload: dict) -> bool:
        assert review_payload["verdict"] == "CHANGES_REQUESTED"
        assert round_idx == 1
        (repo / "src" / "app.py").write_text("def run() -> int:\n    return 1\n", encoding="utf-8")
        return True

    summary = execute_plan_via_solo(
        plan_path=str(plan_file),
        repo_root=str(repo),
        sandbox_mode="host",
        enforce_scope_guard=False,
        run_mutation=False,
        run_purple=False,
        strict_red=False,
        auto_review=True,
        max_repair_rounds=2,
        repair_callback=_repair_hook,
    )
    assert summary.passed is True
    assert summary.halted_at_node is None
    assert summary.review_result is not None
    assert summary.review_result["verdict"] == "APPROVED"
    assert summary.repair_receipt is not None
    assert summary.repair_receipt["passed"] is True
    assert summary.repair_receipt["rounds_executed"] == 1


def test_external_research_cue_and_critical_review_escalation_positive(tmp_path: Path) -> None:
    """Positive: /super-plan flags external research cue when local docs lack API info; /review flags critical-path cross-review."""
    from tools.design.super_plan_engine import (
        WorkflowResearchCueDTO,
        evaluate_external_research_cue,
        run_pre_plan_research,
        scaffold_super_plan,
    )
    from tools.orchestration.senior_code_review import evaluate_review

    cue = evaluate_external_research_cue(
        task="Integrate Stripe OAuth2 webhook SDK with OpenAPI v3 signature verification",
        local_learnings_count=0,
    )
    assert isinstance(cue, WorkflowResearchCueDTO)
    assert cue.external_research_recommended is True
    assert len(cue.suggested_queries) >= 1

    empty_repo = tmp_path / "ext_repo"
    empty_repo.mkdir()
    brief = run_pre_plan_research(
        task="Integrate Stripe OAuth2 webhook SDK with OpenAPI v3 signature verification",
        repo_root=str(empty_repo),
    )
    assert brief["research_cue"]["external_research_recommended"] is True
    plan_md = scaffold_super_plan(
        task="Integrate Stripe OAuth2 webhook SDK with OpenAPI v3 signature verification",
        target_files=["src/webhook.py"],
        repo_root=str(empty_repo),
    )
    assert "External Research Cue" in plan_md

    # Critical path file in /review surfaces critical_path_cross_review recommendation
    rev_repo = tmp_path / "crit_review"
    _init_git_repo(
        rev_repo,
        {
            "src/auth/jwt_guard.py": "def verify_jwt(token: str) -> bool:\n    return bool(token)\n",
        },
    )
    (rev_repo / "src" / "auth" / "jwt_guard.py").write_text(
        "def verify_jwt(token: str) -> bool:\n    return len(token) > 10\n",
        encoding="utf-8",
    )
    ec, payload, _, _ = evaluate_review(repo_dir=str(rev_repo), target="uncommitted", write_receipt=False)
    assert ec == 0
    assert "critical_path_cross_review" in payload
    assert payload["critical_path_cross_review"]["recommended"] is True
    assert len(payload["critical_path_cross_review"]["reasons"]) >= 1


# ==============================================================================
# 2. NEGATIVE & BOUNDARY SCENARIOS
# ==============================================================================


def test_negative_and_boundary_repair_cap_and_empty_inputs(tmp_path: Path) -> None:
    """Negative & Boundary: Persistent blocker halts fail-closed after max_repair_rounds; empty attempts raise ValueError."""
    from tools.design.super_plan_engine import evaluate_external_research_cue
    from tools.orchestration.plan_dag_bridge import execute_plan_via_solo
    from tools.orchestration.solo_runner import select_best_repair_trajectory

    with pytest.raises(ValueError):
        select_best_repair_trajectory(())

    # Local learnings present -> external research not required for internal refactor
    cue_ok = evaluate_external_research_cue("Refactor internal helper", local_learnings_count=3)
    assert cue_ok.external_research_recommended is False

    # Persistently broken diff stays blocked after max_repair_rounds=2
    repo = tmp_path / "stuck_repo"
    _init_git_repo(
        repo,
        {
            "src/app.py": "def run() -> int:\n    return 1\n",
            "tests/test_app.py": "from src.app import run\n\ndef test_run():\n    assert run() == 1\n",
        },
    )
    (repo / "src" / "app.py").write_text(
        "def run() -> int:\n    try:\n        return 1\n    except Exception:\n        pass\n    return 1\n",
        encoding="utf-8",
    )
    plan_file = _write_minimal_plan(repo)
    calls = []

    def _noop_repair(round_idx: int, _payload: dict) -> bool:
        calls.append(round_idx)
        return True

    summary = execute_plan_via_solo(
        plan_path=str(plan_file),
        repo_root=str(repo),
        sandbox_mode="host",
        enforce_scope_guard=False,
        run_mutation=False,
        run_purple=False,
        strict_red=False,
        auto_review=True,
        max_repair_rounds=2,
        repair_callback=_noop_repair,
    )
    assert summary.passed is False
    assert summary.halted_at_node == "REVIEW"
    assert calls == [1, 2]
    assert summary.repair_receipt is not None
    assert summary.repair_receipt["passed"] is False
    assert summary.repair_receipt["rounds_executed"] == 2
    assert summary.review_result["repair_handoff_recommended"] is True


# ==============================================================================
# 3. CLI CONTRACT SCENARIO
# ==============================================================================


def test_cli_solo_runner_accepts_max_repair_rounds_flag() -> None:
    """CLI Contract: solo_runner.py parser exposes --max-repair-rounds and --status --json works."""
    repo_root = Path(__file__).resolve().parents[1]
    proc = subprocess.run(
        [sys.executable, str(repo_root / "tools" / "orchestration" / "solo_runner.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "--max-repair-rounds" in proc.stdout

    stat_proc = subprocess.run(
        [sys.executable, str(repo_root / "tools" / "orchestration" / "solo_runner.py"), "--status", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert stat_proc.returncode == 0
    data = json.loads(stat_proc.stdout)
    assert "red_receipt_exists" in data


def test_review_policy_cross_llm_and_context_routing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M6: evaluate_review triggers offline-safe cross-LLM from config on critical paths and attaches context_routing."""
    from tools.orchestration.senior_code_review import evaluate_review

    monkeypatch.setenv("AGENT_QA_OFFLINE", "1")
    policy_repo = tmp_path / "policy_review"
    _init_git_repo(
        policy_repo,
        {
            "synapse.config.json": json.dumps(
                {"workflow_automation": {"auto_cross_llm_on_critical_path": True}}
            ),
            "src/auth/jwt_guard.py": "def verify_jwt(token: str) -> bool:\n    return bool(token)\n",
        },
    )
    (policy_repo / "src" / "auth" / "jwt_guard.py").write_text(
        "def verify_jwt(token: str) -> bool:\n    return len(token) > 12\n",
        encoding="utf-8",
    )
    ec, payload, _, _ = evaluate_review(repo_dir=str(policy_repo), target="uncommitted", write_receipt=False)
    assert ec == 0
    assert payload["passed"] is True
    crit = payload["critical_path_cross_review"]
    assert crit["recommended"] is True
    assert crit["auto_triggered_by_policy"] is True
    assert payload["cross_llm_audit"]["error_code"] == "CROSS_LLM_OFFLINE_SKIPPED"
    assert "05-security-and-compliance" in payload["context_routing"]["matched_domains"]

    plain_repo = tmp_path / "plain_review"
    _init_git_repo(plain_repo, {"src/math_util.py": "def inc(x: int) -> int:\n    return x + 1\n"})
    (plain_repo / "src" / "math_util.py").write_text("def inc(x: int) -> int:\n    return x + 2\n", encoding="utf-8")
    ec2, plain_payload, _, _ = evaluate_review(repo_dir=str(plain_repo), target="uncommitted", write_receipt=False)
    assert ec2 == 0
    assert plain_payload["critical_path_cross_review"]["auto_triggered_by_policy"] is False
    assert "cross_llm_audit" not in plain_payload
    assert plain_payload["context_routing"]["matched_domains"] == []


def test_m9_repair_accounting_missing_runner_timeout_cap_and_test_reverify(tmp_path: Path) -> None:
    """M9 Red/Green: Caps 100->2, reports disabled when runner missing, counts failed round 1, blocks on timeout or Red test."""
    from tools.orchestration.plan_dag_bridge import execute_plan_via_solo

    def _setup_broken_review_repo(name: str):
        repo = tmp_path / name
        _init_git_repo(
            repo,
            {
                "src/app.py": "def run() -> int:\n    return 1\n",
                "tests/test_app.py": "from src.app import run\n\ndef test_run():\n    assert run() == 1\n",
            },
        )
        # Must-fix swallowed exception triggers CHANGES_REQUESTED
        (repo / "src" / "app.py").write_text(
            "def run() -> int:\n    try:\n        return 1\n    except Exception:\n        pass\n    return 1\n",
            encoding="utf-8",
        )
        return repo, _write_minimal_plan(repo)

    # 1. Missing runner reports enabled=False and status=REPAIR_RUNNER_MISSING
    r_none, p_none = _setup_broken_review_repo("missing_runner")
    s_none = execute_plan_via_solo(
        plan_path=str(p_none),
        repo_root=str(r_none),
        sandbox_mode="host",
        enforce_scope_guard=False,
        run_mutation=False,
        run_purple=False,
        strict_red=False,
        auto_review=True,
        max_repair_rounds=2,
        repair_callback=None,
    )
    assert s_none.passed is False
    assert s_none.repair_receipt is not None
    assert s_none.repair_receipt["enabled"] is False
    assert s_none.repair_receipt["status"] == "REPAIR_RUNNER_MISSING"
    assert s_none.repair_receipt["hook_invocations"] == 0

    # 2. Requesting 100 rounds executes at most 2; runner returning False on round 1 records hook_invocations == 1
    r_cap, p_cap = _setup_broken_review_repo("cap_100")
    invocations = []

    def _always_true(round_idx: int, _payload: dict) -> bool:
        invocations.append(round_idx)
        return True

    s_cap = execute_plan_via_solo(
        plan_path=str(p_cap),
        repo_root=str(r_cap),
        sandbox_mode="host",
        enforce_scope_guard=False,
        run_mutation=False,
        run_purple=False,
        strict_red=False,
        auto_review=True,
        max_repair_rounds=100,
        repair_callback=_always_true,
    )
    assert len(invocations) == 2
    assert s_cap.repair_receipt["hook_invocations"] == 2
    assert s_cap.repair_receipt["max_rounds"] == 2

    r_false, p_false = _setup_broken_review_repo("false_r1")
    s_false = execute_plan_via_solo(
        plan_path=str(p_false),
        repo_root=str(r_false),
        sandbox_mode="host",
        enforce_scope_guard=False,
        run_mutation=False,
        run_purple=False,
        strict_red=False,
        auto_review=True,
        max_repair_rounds=2,
        repair_callback=lambda _r, _p: False,
    )
    assert s_false.passed is False
    assert s_false.repair_receipt["hook_invocations"] == 1
    assert s_false.repair_receipt["re_reviews_completed"] == 0
    assert s_false.repair_receipt["status"] == "REPAIR_COMMAND_FAILED"

    # 3. Runner timeout blocks handoff and records REPAIR_TIMEOUT
    r_to, p_to = _setup_broken_review_repo("timeout_r")

    def _timeout_cb(_r: int, _p: dict) -> bool:
        raise subprocess.TimeoutExpired(cmd="repair", timeout=1)

    s_to_direct = execute_plan_via_solo(
        plan_path=str(p_to),
        repo_root=str(r_to),
        sandbox_mode="host",
        enforce_scope_guard=False,
        run_mutation=False,
        run_purple=False,
        strict_red=False,
        auto_review=True,
        max_repair_rounds=2,
        repair_callback=_timeout_cb,
    )
    assert s_to_direct.passed is False
    assert s_to_direct.repair_receipt["status"] == "REPAIR_TIMEOUT"
    assert s_to_direct.repair_receipt["hook_invocations"] == 1

    # 4. Runner fixes static issue (clean review) BUT breaks unit test -> must block handoff!
    r_red, p_red = _setup_broken_review_repo("breaks_test")

    def _break_test_cb(_r: int, _p: dict) -> bool:
        (r_red / "src" / "app.py").write_text("def run() -> int:\n    return 999\n", encoding="utf-8")
        return True

    s_red = execute_plan_via_solo(
        plan_path=str(p_red),
        repo_root=str(r_red),
        sandbox_mode="host",
        enforce_scope_guard=False,
        run_mutation=False,
        run_purple=False,
        strict_red=False,
        auto_review=True,
        max_repair_rounds=2,
        repair_callback=_break_test_cb,
    )
    assert s_red.passed is False
    assert s_red.halted_at_node == "REVIEW"
    assert s_red.repair_receipt["passed"] is False
    assert s_red.repair_receipt["status"] == "REPAIR_TEST_REVERIFY_FAILED"

