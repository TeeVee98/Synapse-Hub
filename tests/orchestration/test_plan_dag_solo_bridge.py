#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tests/orchestration/test_plan_dag_solo_bridge.py
----------------------------------
4-Scenario test battery for M3, M4, and M5:
  - M3: Milestone-scoped HMAC receipts, recertification lineage, AST-grounded debate,
        P0 bold-Markdown DAG parsing, and live Scope Guard in SelfHealingDAGExecutor.
  - M4/M5: compile_plan_to_solo_specs, execute_plan_via_solo, solo_runner --from-plan,
           --milestone, --require-four-scenarios, --recertify-red, auto-target --purple,
           and decisions.tsv strict audit trail.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.design.dag_self_healer import DAGNode, SelfHealingDAGExecutor, parse_plan_to_dag
from tools.orchestration.solo_contracts import (
    ScopedRedReceiptDTO,
    _verify_red_receipt_hmac,
    compute_red_receipt_hmac,
    recertify_red_receipt_payload,
    resolve_red_receipt_path,
    resolve_red_receipt_ttl,
)
from tools.reasoning.prover_verifier_games import ProverVerifierGame


BOLD_SUPER_PLAN = """# Spec-Driven Implementation Plan: Bold Key Parsing

## 3. Atomic Milestones (Execution DAG)

### Milestone 1: Scoped Receipts
- **Node ID:** `M1` | **depends_on:** `[]`
- **Compute Tier:** `[Model: Pro / Reasoning | Thinking: High | Best-of-3]`
- **Write Set:** `['alpha.py', 'beta.py']`
- **Rollback Hook:** `git checkout -- alpha.py beta.py`
- **Pass Gate:** `python3 -m pytest tests/test_alpha.py -q`

### Milestone 2: Integration
- **Node ID:** `M2` | **depends_on:** `[M1]`
- **Compute Tier:** `[Model: Flash | Thinking: Off | Temp: 0.1]`
- **Write Set:** `['gamma.py']`
- **Rollback Hook:** `git checkout -- gamma.py`
- **Pass Gate:** `python3 -m pytest tests/test_gamma.py -q`
"""


class TestM3ReceiptsDebateAndDagHealer(unittest.TestCase):
    """4-Scenario verification for M3 contracts."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    # 1. Positive
    def test_m3_positive_scoped_receipt_path_hmac_and_recertification(self) -> None:
        key = b"unit-test-hmac-secret-key"
        scoped_path = resolve_red_receipt_path(self.temp_dir, milestone_id="M3")
        self.assertTrue(scoped_path.endswith(os.path.join("reports", "solo_receipts", "M3_red.json")))
        legacy_path = resolve_red_receipt_path(self.temp_dir)
        self.assertTrue(legacy_path.endswith(os.path.join("reports", "tdd_red_receipt.json")))
        self.assertEqual(resolve_red_receipt_ttl(ttl_seconds=1800), 1800)

        base_payload = {
            "milestone_id": "M3",
            "status": "CERTIFIED_RED",
            "certified_at": "2026-11-26T12:00:00+00:00",
            "commit_hash": "abc123",
            "normalized_cmd": "python -m pytest tests/test_a.py",
            "executed_tests": ["tests/test_a.py"],
            "test_tree_hash": "tree_hash_1",
            "failure_sha256": "fail_hash_1",
            "ttl_seconds": 1800,
        }
        base_payload["receipt_hmac"] = compute_red_receipt_hmac(base_payload, key=key)
        self.assertTrue(_verify_red_receipt_hmac(base_payload, key=key))

        # Recertification binds previous HMAC cryptographically
        next_payload = dict(base_payload, test_tree_hash="tree_hash_2", failure_sha256="fail_hash_2")
        next_payload.pop("receipt_hmac", None)
        recertified = recertify_red_receipt_payload(base_payload, next_payload, key=key)
        self.assertEqual(recertified["recertified_from_hmac"], base_payload["receipt_hmac"])
        self.assertTrue(_verify_red_receipt_hmac(recertified, key=key))

        dto = ScopedRedReceiptDTO(
            milestone_id="M3",
            status=recertified["status"],
            certified_at=recertified["certified_at"],
            commit_hash=recertified["commit_hash"],
            normalized_cmd=recertified["normalized_cmd"],
            test_tree_hash=recertified["test_tree_hash"],
            failure_sha256=recertified["failure_sha256"],
            ttl_seconds=recertified["ttl_seconds"],
            recertified_from_hmac=recertified["recertified_from_hmac"],
            receipt_hmac=recertified["receipt_hmac"],
        )
        self.assertEqual(dto.milestone_id, "M3")

    def test_m3_positive_parse_plan_to_dag_bold_markdown_keys(self) -> None:
        executor = parse_plan_to_dag(BOLD_SUPER_PLAN)
        self.assertIn("M1", executor.nodes)
        self.assertIn("M2", executor.nodes)
        m1 = executor.nodes["M1"]
        self.assertEqual(m1.depends_on, [])
        self.assertEqual(m1.write_set, ["alpha.py", "beta.py"])
        self.assertEqual(m1.pass_gate, "python3 -m pytest tests/test_alpha.py -q")
        self.assertEqual(m1.rollback_hook, "git checkout -- alpha.py beta.py")
        self.assertIn("Pro / Reasoning", m1.compute_tier)
        self.assertEqual(executor.nodes["M2"].depends_on, ["M1"])

    def test_m3_positive_ast_grounded_offline_python_debate(self) -> None:
        py_module = (
            "import json\n"
            "import os\n\n"
            "def compute_checksum(payload: str, salt: str) -> str:\n"
            "    return payload + salt\n"
        )
        game = ProverVerifierGame()
        res = game.run_debate(
            proposal="Harden compute_checksum to validate encoding deterministically.",
            context=py_module,
            rounds=2,
        )
        self.assertEqual(res["provenance_tag"], "[AST-Heuristic]")
        self.assertIn("compute_checksum", res["ast_grounded_symbols"])
        all_counters = " ".join(
            " ".join(r["verifier_counter"]["counter_examples"]) for r in res["transcript"]
        )
        self.assertIn("compute_checksum", all_counters)
        self.assertNotIn("HTTP 503", all_counters)
        self.assertNotIn("double-click", all_counters)

    # 2. Negative
    def test_m3_negative_tampered_milestone_or_lineage_fails_hmac_and_live_scope_guard_halts(self) -> None:
        key = b"unit-test-hmac-secret-key"
        payload = {
            "milestone_id": "M1",
            "status": "CERTIFIED_RED",
            "certified_at": "2026-11-26T12:00:00+00:00",
            "commit_hash": "abc123",
            "normalized_cmd": "python -m pytest tests/test_a.py",
            "executed_tests": ["tests/test_a.py"],
            "test_tree_hash": "tree_hash_1",
            "failure_sha256": "fail_hash_1",
            "ttl_seconds": 900,
        }
        payload["receipt_hmac"] = compute_red_receipt_hmac(payload, key=key)
        tampered = dict(payload, milestone_id="M2")
        self.assertFalse(_verify_red_receipt_hmac(tampered, key=key))

        # Live Scope Guard inside run_dag_live halts on unauthorized modified file
        repo_dir = tempfile.mkdtemp(dir=self.temp_dir)
        subprocess.run(["git", "init"], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo_dir, capture_output=True, check=True)
        with open(os.path.join(repo_dir, "a.py"), "w", encoding="utf-8") as fh:
            fh.write("A = 1\n")
        with open(os.path.join(repo_dir, "b.py"), "w", encoding="utf-8") as fh:
            fh.write("B = 1\n")
        subprocess.run(["git", "add", "."], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo_dir, capture_output=True, check=True)

        # Unauthorized edit to b.py while M1 write_set only allows a.py
        with open(os.path.join(repo_dir, "b.py"), "w", encoding="utf-8") as fh:
            fh.write("B = 999\n")

        executor = SelfHealingDAGExecutor(repo_root=repo_dir)
        executor.add_node(
            DAGNode(
                node_id="M1",
                depends_on=[],
                write_set=["a.py"],
                pass_gate=f"{sys.executable} -c 'print(1)'",
            )
        )
        res = executor.run_dag_live(dry_run=False)
        self.assertFalse(res["all_success"])
        self.assertTrue(len(res.get("scope_guard_violations", [])) >= 1)
        self.assertEqual(res["final_status"]["M1"], "FAILED")

    # 3. Boundary
    def test_m3_boundary_empty_milestone_and_invalid_ttl_fallback(self) -> None:
        self.assertEqual(resolve_red_receipt_ttl(ttl_seconds=0, default_ttl=900), 900)
        self.assertEqual(resolve_red_receipt_ttl(ttl_seconds=-5, default_ttl=600), 600)
        empty_exec = parse_plan_to_dag("")
        self.assertEqual(len(empty_exec.nodes), 0)

    # 4. CLI / Provenance flag resilience
    def test_m3_cli_prover_verifier_json_includes_provenance_tag(self) -> None:
        import json

        proc = subprocess.run(
            [
                sys.executable,
                "tools/reasoning/prover_verifier_games.py",
                "--proposal",
                "Validate JSON schema deterministically",
                "--rounds",
                "1",
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"CLI failed: {proc.stderr}")
        data = json.loads(proc.stdout)
        self.assertIn("provenance_tag", data)
        self.assertEqual(data["provenance_tag"], "[AST-Heuristic]")


class TestPlanDagSoloBridge(unittest.TestCase):
    """M5 4-Scenario Verification Suite for tools/orchestration/plan_dag_bridge.py & solo_runner.py."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _init_git_repo(self) -> str:
        repo_dir = tempfile.mkdtemp(dir=self.temp_dir)
        subprocess.run(["git", "init"], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "tester@example.com"], cwd=repo_dir, capture_output=True, check=True)
        return repo_dir

    def _create_two_milestone_repo(self) -> tuple[str, str]:
        repo_dir = self._init_git_repo()
        os.makedirs(os.path.join(repo_dir, "tests"), exist_ok=True)
        with open(os.path.join(repo_dir, "mod_a.py"), "w", encoding="utf-8") as fh:
            fh.write(
                "def add_positive(x: int, y: int) -> int:\n"
                "    if x < 0 or y < 0:\n"
                "        raise ValueError('negative')\n"
                "    return x + y\n"
            )
        with open(os.path.join(repo_dir, "tests", "test_mod_a.py"), "w", encoding="utf-8") as fh:
            fh.write(
                "import pytest\n"
                "from mod_a import add_positive\n\n"
                "def test_positive_add():\n"
                "    assert add_positive(2, 3) == 5\n\n"
                "def test_negative_raises():\n"
                "    with pytest.raises(ValueError):\n"
                "        add_positive(-1, 2)\n"
                "    with pytest.raises(ValueError):\n"
                "        add_positive(2, -1)\n\n"
                "def test_boundary_zero():\n"
                "    assert add_positive(0, 0) == 0\n\n"
                "def test_resilience_idempotent():\n"
                "    assert add_positive(4, 6) == 10\n"
            )
        with open(os.path.join(repo_dir, "mod_b.py"), "w", encoding="utf-8") as fh:
            fh.write(
                "from mod_a import add_positive\n\n"
                "def double_sum(x: int, y: int) -> int:\n"
                "    return add_positive(x, y) * 2\n"
            )
        with open(os.path.join(repo_dir, "tests", "test_mod_b.py"), "w", encoding="utf-8") as fh:
            fh.write(
                "from mod_b import double_sum\n\n"
                "def test_positive_double_sum():\n"
                "    assert double_sum(2, 3) == 10\n\n"
                "def test_negative_invalid():\n"
                "    try:\n"
                "        double_sum(-1, 1)\n"
                "        assert False\n"
                "    except ValueError:\n"
                "        assert True\n\n"
                "def test_boundary_zero():\n"
                "    assert double_sum(0, 0) == 0\n\n"
                "def test_resilience_repeat():\n"
                "    assert double_sum(1, 2) == 6\n"
            )
        plan_path = os.path.join(repo_dir, "plan_closed_loop.md")
        with open(plan_path, "w", encoding="utf-8") as fh:
            fh.write(
                "# Spec-Driven Implementation Plan: Two-Milestone Math Bridge\n\n"
                "## 3. Atomic Milestones (Execution DAG)\n\n"
                "### Milestone 1: Core Math Module\n"
                "- **Node ID:** `M1` | **depends_on:** `[]`\n"
                "- **Compute Tier:** `[Model: Pro / Reasoning | Thinking: High]`\n"
                "- **Write Set:** `['mod_a.py', 'tests/test_mod_a.py']`\n"
                "- **Rollback Hook:** `git checkout -- mod_a.py tests/test_mod_a.py`\n"
                f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_mod_a.py -q`\n\n"
                "### Milestone 2: Wrapper Integration\n"
                "- **Node ID:** `M2` | **depends_on:** `[M1]`\n"
                "- **Compute Tier:** `[Model: Flash | Thinking: Off]`\n"
                "- **Write Set:** `['mod_b.py', 'tests/test_mod_b.py']`\n"
                "- **Rollback Hook:** `git checkout -- mod_b.py tests/test_mod_b.py`\n"
                f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_mod_b.py -q`\n"
            )
        subprocess.run(["git", "add", "."], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "baseline"], cwd=repo_dir, capture_output=True, check=True)
        return repo_dir, plan_path

    # 1. POSITIVE SCENARIO (TC-01)
    def test_positive_closed_loop_from_plan(self) -> None:
        """TC-01: Compiles M1 -> M2, executes Red/Green/Mutation/Purple per node, writes 2 strict rows to decisions.tsv."""
        from dataclasses import FrozenInstanceError
        from tools.core.decision_log import audit_decision_log
        from tools.orchestration.plan_dag_bridge import (
            PlanExecutionSummaryDTO,
            compile_plan_to_solo_specs,
            execute_plan_via_solo,
        )

        repo_dir, plan_path = self._create_two_milestone_repo()
        specs = compile_plan_to_solo_specs(plan_path, repo_root=repo_dir)
        self.assertEqual([s.node_id for s in specs], ["M1", "M2"])
        self.assertEqual(specs[0].target_source_files, ("mod_a.py",))
        self.assertEqual(specs[1].depends_on, ("M1",))
        self.assertTrue(specs[0].require_four_scenarios)
        self.assertIsInstance(specs[0].to_dict(), dict)
        with self.assertRaises(FrozenInstanceError):
            specs[0].node_id = "MUTATED"  # type: ignore[misc]

        log_path = os.path.join(repo_dir, "decisions.tsv")
        summary = execute_plan_via_solo(
            plan_path=plan_path,
            repo_root=repo_dir,
            decision_log_path=log_path,
            sandbox_mode="host",
        )
        self.assertIsInstance(summary, PlanExecutionSummaryDTO)
        self.assertTrue(summary.passed, f"Summary failed: {summary.to_dict()}")
        self.assertEqual(summary.milestones_total, 2)
        self.assertEqual(summary.milestones_passed, 2)
        self.assertIsNone(summary.halted_at_node)
        self.assertGreaterEqual(len(summary.receipt_paths), 2)
        with self.assertRaises(FrozenInstanceError):
            summary.passed = False  # type: ignore[misc]

        audit = audit_decision_log(log_path, strict=True)
        self.assertTrue(audit["valid"], f"Decision log audit failed: {audit}")
        self.assertEqual(audit["row_count"], 2)

        # Single-milestone filter check
        filtered = execute_plan_via_solo(
            plan_path=plan_path,
            repo_root=repo_dir,
            milestone_filter="M1",
            decision_log_path=os.path.join(repo_dir, "m1_only.tsv"),
            sandbox_mode="host",
        )
        self.assertTrue(filtered.passed)
        self.assertEqual(filtered.milestones_total, 1)

    # 2. NEGATIVE SCENARIO (TC-03)
    def test_negative_scope_guard_halts_and_rolls_back(self) -> None:
        """TC-03: Modifying b.py outside M1 write_set halts execution, rolls back to clean git status, logs failure."""
        from tools.core.decision_log import audit_decision_log
        from tools.orchestration.plan_dag_bridge import execute_plan_via_solo

        repo_dir, plan_path = self._create_two_milestone_repo()

        # Unauthorized modification to mod_b.py while running M1 (write_set=['mod_a.py', 'tests/test_mod_a.py'])
        mod_b_path = os.path.join(repo_dir, "mod_b.py")
        with open(mod_b_path, "r", encoding="utf-8") as fh:
            original_mod_b = fh.read()
        with open(mod_b_path, "w", encoding="utf-8") as fh:
            fh.write("# unauthorized edit outside M1\n")

        log_path = os.path.join(repo_dir, "scope_decisions.tsv")
        summary = execute_plan_via_solo(
            plan_path=plan_path,
            repo_root=repo_dir,
            decision_log_path=log_path,
            sandbox_mode="host",
        )
        self.assertFalse(summary.passed)
        self.assertEqual(summary.halted_at_node, "M1")
        self.assertEqual(summary.milestones_passed, 0)

        # Verify path-scoped rollback restored mod_b.py and git status is clean (ignoring decision log)
        with open(mod_b_path, "r", encoding="utf-8") as fh:
            self.assertEqual(fh.read(), original_mod_b)
        st = subprocess.run(
            ["git", "status", "--porcelain", "--", "mod_a.py", "mod_b.py"],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(st.stdout.strip(), "")
        audit = audit_decision_log(log_path, strict=True)
        self.assertTrue(audit["valid"])
        self.assertEqual(audit["row_count"], 1)

    # 3. BOUNDARY SCENARIOS (TC-04)
    def test_boundary_empty_corrupt_and_cyclic_plan_rejection(self) -> None:
        """Boundary: Empty plan, missing plan, zero milestones, cyclic DAG, and unknown milestone raise cleanly."""
        from tools.orchestration.plan_dag_bridge import compile_plan_to_solo_specs, execute_plan_via_solo

        with self.assertRaises(ValueError):
            compile_plan_to_solo_specs("   ", repo_root=self.temp_dir)

        with self.assertRaises(FileNotFoundError):
            compile_plan_to_solo_specs(os.path.join(self.temp_dir, "missing.md"), repo_root=self.temp_dir)

        empty_plan = os.path.join(self.temp_dir, "empty.md")
        with open(empty_plan, "w", encoding="utf-8") as fh:
            fh.write("   \n")
        with self.assertRaises(ValueError):
            compile_plan_to_solo_specs(empty_plan, repo_root=self.temp_dir)

        no_nodes_plan = os.path.join(self.temp_dir, "no_nodes.md")
        with open(no_nodes_plan, "w", encoding="utf-8") as fh:
            fh.write("# Plan Without Milestones\nJust prose.\n")
        with self.assertRaises(ValueError):
            compile_plan_to_solo_specs(no_nodes_plan, repo_root=self.temp_dir)

        cyclic_plan = os.path.join(self.temp_dir, "cyclic.md")
        with open(cyclic_plan, "w", encoding="utf-8") as fh:
            fh.write(
                "### Milestone 1: A\n- **Node ID:** `M1` | **depends_on:** `[M2]`\n- **Write Set:** `['a.py']`\n"
                "### Milestone 2: B\n- **Node ID:** `M2` | **depends_on:** `[M1]`\n- **Write Set:** `['b.py']`\n"
            )
        with self.assertRaises(ValueError):
            compile_plan_to_solo_specs(cyclic_plan, repo_root=self.temp_dir)

        # Tier-0 plan sets require_four_scenarios=False and synthesizes pytest cmd from test write_set
        tier0_plan = os.path.join(self.temp_dir, "tier0.md")
        with open(tier0_plan, "w", encoding="utf-8") as fh:
            fh.write(
                "# Fast-Track Micro-Plan: Quick Fix\n"
                "### Milestone 1: Quick\n- **Node ID:** `M1` | **depends_on:** `[]`\n"
                "- **Write Set:** `['helper.py', 'tests/test_helper.py']`\n"
            )
        # Relative plan path resolution (kills isabs/isfile mutation) + synthesized pass_gate + title
        tier0_specs = compile_plan_to_solo_specs("tier0.md", repo_root=self.temp_dir)
        six_plan = os.path.join(self.temp_dir, "six_milestones.md")
        with open(six_plan, "w", encoding="utf-8") as fh:
            fh.write(
                "# Tier-2 Super-Plan: Six Milestones\n"
                + "".join(
                    f"### Milestone {i}: Step {i}\n"
                    f"- **Node ID:** `M{i}` | **depends_on:** `[{'' if i == 1 else f'M{i-1}'}]`\n"
                    f"- **Write Set:** `['mod_{i}.py', 'tests/test_mod_{i}.py']`\n"
                    for i in range(1, 7)
                )
            )
        self.assertEqual(len(compile_plan_to_solo_specs("six_milestones.md", repo_root=self.temp_dir)), 6)
        self.assertFalse(tier0_specs[0].require_four_scenarios)
        self.assertIn("pytest", tier0_specs[0].test_cmd)
        self.assertEqual(tier0_specs[0].pass_gate, tier0_specs[0].test_cmd)
        self.assertEqual(tier0_specs[0].title, "Milestone 1: Quick")

        # Default DTO flag + _is_test_path classification across all test path patterns + rollback guard
        from tools.orchestration.plan_dag_bridge import (
            MilestoneExecutionSpecDTO,
            _is_test_path,
            _rollback_unauthorized_files,
        )

        default_spec = MilestoneExecutionSpecDTO(
            node_id="M0",
            title="Default",
            depends_on=(),
            write_set=(),
            target_source_files=(),
            test_cmd="",
            pass_gate="",
            rollback_hook="",
        )
        self.assertTrue(default_spec.require_four_scenarios)
        self.assertTrue(_is_test_path("pkg/tests/helper.py"))
        self.assertTrue(_is_test_path("src/test_unit.py"))
        self.assertTrue(_is_test_path("src/unit_test.py"))
        self.assertTrue(_is_test_path("e2e/login.spec.ts"))
        self.assertTrue(_is_test_path("e2e/login.test.js"))
        self.assertFalse(_is_test_path("tools/core/helper.py"))

        rb_noop = _rollback_unauthorized_files(["", "SCOPE_GUARD_UNVERIFIABLE: err"], self.temp_dir)
        self.assertTrue(rb_noop["success"])
        self.assertEqual(rb_noop["reverted_files"], [])

        # Unknown milestone filter raises ValueError
        with self.assertRaises(ValueError):
            execute_plan_via_solo(tier0_plan, repo_root=self.temp_dir, milestone_filter="M999")

    # 4. CLI & SOLO RUNNER WIRING SCENARIOS (TC-05)
    def test_cli_solo_runner_flags_milestone_recertify_four_scenarios_and_commit_progression(self) -> None:
        """TC-05: Verifies --milestone, --require-four-scenarios, --recertify-red, commit progression, and CLI --from-plan."""
        import json
        from tools.orchestration.solo_runner import certify_green_phase, certify_red_phase

        repo_dir = self._init_git_repo()
        os.makedirs(os.path.join(repo_dir, "tests"), exist_ok=True)
        src_p = os.path.join(repo_dir, "calc.py")
        test_p = os.path.join(repo_dir, "tests", "test_calc.py")
        with open(src_p, "w", encoding="utf-8") as fh:
            fh.write("def triple(x: int) -> int:\n    return x\n")
        with open(test_p, "w", encoding="utf-8") as fh:
            fh.write("from calc import triple\ndef test_only_one():\n    assert triple(3) == 9\n")
        subprocess.run(["git", "add", "."], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "initial"], cwd=repo_dir, capture_output=True, check=True)

        test_cmd = f"{sys.executable} -m pytest tests/test_calc.py -q"

        # 1. require_four_scenarios=True rejects 1-test file
        red_reject = certify_red_phase(
            test_cmd=test_cmd,
            cwd=repo_dir,
            require_four_scenarios=True,
            milestone_id="M1",
        )
        self.assertFalse(red_reject["passed"])
        self.assertEqual(red_reject["status"], "MISSING_SCENARIO_COVERAGE_REJECTED")

        # 2. Expand to 4 scenarios -> CERTIFIED_RED in milestone-scoped receipt
        with open(test_p, "w", encoding="utf-8") as fh:
            fh.write(
                "from calc import triple\n"
                "def test_positive_triple(): assert triple(3) == 9\n"
                "def test_negative_invalid(): assert triple(-2) == -6\n"
                "def test_boundary_zero(): assert triple(0) == 0\n"
                "def test_resilience_idempotent(): assert triple(1) == 3\n"
            )
        red_ok = certify_red_phase(
            test_cmd=test_cmd,
            cwd=repo_dir,
            require_four_scenarios=True,
            milestone_id="M1",
            ttl_seconds=1200,
        )
        self.assertTrue(red_ok["passed"], f"Red failed: {red_ok}")
        self.assertTrue(red_ok["receipt_file"].endswith(os.path.join("reports", "solo_receipts", "M1_red.json")))
        first_hmac = red_ok["receipt_hmac"]

        # 3. Audited --recertify-red chains recertified_from_hmac
        recert = certify_red_phase(
            test_cmd=test_cmd,
            cwd=repo_dir,
            require_four_scenarios=True,
            milestone_id="M1",
            recertify_red=True,
        )
        self.assertTrue(recert["passed"])
        self.assertEqual(recert["recertified_from_hmac"], first_hmac)

        # 4. Commit the Red test AND implement fix in next commit -> commit progression allowed when test_tree_hash intact
        subprocess.run(["git", "add", "tests/test_calc.py"], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "commit red tests"], cwd=repo_dir, capture_output=True, check=True)
        with open(src_p, "w", encoding="utf-8") as fh:
            fh.write("def triple(x: int) -> int:\n    return x * 3\n")
        green_ok = certify_green_phase(
            test_cmd=test_cmd,
            cwd=repo_dir,
            milestone_id="M1",
            sandbox_mode="host",
        )
        self.assertTrue(green_ok["passed"], f"Green failed after commit progression: {green_ok}")
        self.assertTrue(green_ok["commit_progressed"])

        # 5. CLI --from-plan error handling returns exit code 1 cleanly with JSON
        cli_err = subprocess.run(
            [
                sys.executable,
                "tools/orchestration/solo_runner.py",
                "--from-plan",
                os.path.join(self.temp_dir, "does_not_exist.md"),
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(cli_err.returncode, 1)
        err_payload = json.loads(cli_err.stdout)
        self.assertFalse(err_payload["plan_execution"]["passed"])

    def test_strict_red_rejects_missing_red_receipt_and_diff_only_mutation_default(self) -> None:
        """Positive + Negative: --strict-red blocks replay without Red receipt; diff_only_mutation=True scopes by diff."""
        from tools.orchestration.plan_dag_bridge import execute_plan_via_solo
        from tools.orchestration.solo_runner import certify_red_phase

        repo_dir, plan_path = self._create_two_milestone_repo()

        # 1. Negative: strict_red=True rejects when M1_red.json is missing even though tests pass
        strict_fail = execute_plan_via_solo(
            plan_path=plan_path,
            repo_root=repo_dir,
            milestone_filter="M1",
            decision_log_path=os.path.join(self.temp_dir, "strict_fail.tsv"),
            sandbox_mode="host",
            strict_red=True,
        )
        self.assertFalse(strict_fail.passed)
        self.assertEqual(strict_fail.halted_at_node, "M1")
        green_phase = strict_fail.milestone_results[0]["phases"]["green"]
        self.assertEqual(green_phase["status"], "MISSING_RED_RECEIPT")

        # 2. Positive: after certifying Red for M1 (break -> certify red -> restore), strict_red=True succeeds
        mod_a_path = os.path.join(repo_dir, "mod_a.py")
        with open(mod_a_path, "r", encoding="utf-8") as fh:
            good_mod_a = fh.read()
        with open(mod_a_path, "w", encoding="utf-8") as fh:
            fh.write("def add_positive(x: int, y: int) -> int:\n    return 0\n")
        red_res = certify_red_phase(
            test_cmd=f"{sys.executable} -m pytest tests/test_mod_a.py -q",
            cwd=repo_dir,
            milestone_id="M1",
            require_four_scenarios=True,
        )
        self.assertTrue(red_res["passed"])
        with open(mod_a_path, "w", encoding="utf-8") as fh:
            fh.write(good_mod_a)

        strict_pass = execute_plan_via_solo(
            plan_path=plan_path,
            repo_root=repo_dir,
            milestone_filter="M1",
            decision_log_path=os.path.join(self.temp_dir, "strict_pass.tsv"),
            sandbox_mode="host",
            strict_red=True,
        )
        self.assertTrue(strict_pass.passed, f"Strict red pass failed: {strict_pass.to_dict()}")
        mut_details = strict_pass.milestone_results[0]["phases"]["mutation"]["targets"]["mod_a.py"]
        self.assertEqual(mut_details["scope_requested"], "diff_only")

    def test_purple_and_bridge_audit_all_target_source_files(self) -> None:
        """Negative + Positive: Multi-file milestone Purple audit catches cycle in 2nd target file, not just index 0."""
        from tools.orchestration.plan_dag_bridge import execute_plan_via_solo
        from tools.orchestration.solo_runner import certify_purple_phase

        repo_dir = self._init_git_repo()
        os.makedirs(os.path.join(repo_dir, "tests"), exist_ok=True)
        with open(os.path.join(repo_dir, "clean_mod.py"), "w", encoding="utf-8") as fh:
            fh.write("def ok(x: int) -> int:\n    return x + 1\n")
        with open(os.path.join(repo_dir, "cycle_b.py"), "w", encoding="utf-8") as fh:
            fh.write("import cycle_c\ndef fb() -> int:\n    return 1\n")
        with open(os.path.join(repo_dir, "cycle_c.py"), "w", encoding="utf-8") as fh:
            fh.write("import cycle_b\ndef fc() -> int:\n    return 2\n")
        with open(os.path.join(repo_dir, "tests", "test_multi.py"), "w", encoding="utf-8") as fh:
            fh.write(
                "from clean_mod import ok\n"
                "def test_positive_ok(): assert ok(1) == 2\n"
                "def test_negative_ok(): assert ok(-1) == 0\n"
                "def test_boundary_ok(): assert ok(0) == 1\n"
                "def test_resilience_ok(): assert ok(2) == 3\n"
            )
        plan_path = os.path.join(repo_dir, "multi_target_plan.md")
        with open(plan_path, "w", encoding="utf-8") as fh:
            fh.write(
                "# Spec-Driven Implementation Plan: Multi-Target Purple\n\n"
                "## 3. Atomic Milestones (Execution DAG)\n\n"
                "### Milestone 1: Multi-File Node\n"
                "- **Node ID:** `M1` | **depends_on:** `[]`\n"
                "- **Compute Tier:** `[Model: Pro | Thinking: High]`\n"
                "- **Write Set:** `['clean_mod.py', 'cycle_b.py', 'tests/test_multi.py']`\n"
                "- **Rollback Hook:** `git checkout -- clean_mod.py cycle_b.py tests/test_multi.py`\n"
                f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_multi.py -q`\n"
            )
        subprocess.run(["git", "add", "."], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "baseline"], cwd=repo_dir, capture_output=True, check=True)

        purple_res = certify_purple_phase(
            target="uncommitted",
            target_files=["clean_mod.py", "cycle_b.py"],
            receipt_path=os.path.join(repo_dir, "purple.json"),
            repo_root=repo_dir,
        )
        self.assertFalse(purple_res["passed"])
        self.assertEqual(purple_res["targets_audited"], ["clean_mod.py", "cycle_b.py"])
        self.assertIn("cycle_b.py", purple_res["neuro_symbolic_reviews"])
        self.assertFalse(purple_res["neuro_symbolic_reviews"]["cycle_b.py"]["passed"])

        bridge_res = execute_plan_via_solo(
            plan_path=plan_path,
            repo_root=repo_dir,
            decision_log_path=os.path.join(repo_dir, "multi.tsv"),
            sandbox_mode="host",
            run_mutation=False,
            run_purple=True,
        )
        self.assertFalse(bridge_res.passed)
        self.assertEqual(bridge_res.halted_at_node, "M1")

    def test_auto_review_runs_automatically_after_from_plan_and_blocks_on_drift(self) -> None:
        """Positive + Negative + Opt-out: execute_plan_via_solo auto-runs /review, emits signed receipt, and blocks on Must-fix drift."""
        import json
        from tools.orchestration.plan_dag_bridge import execute_plan_via_solo
        from tools.orchestration.plan_review_auditor import verify_review_receipt_hmac
        from tools.orchestration.solo_contracts import _get_receipt_hmac_key

        repo_dir, plan_path = self._create_two_milestone_repo()

        # 1. Positive: auto_review=True (default) populates review_result and signs code_review_receipt.json
        res_ok = execute_plan_via_solo(
            plan_path=plan_path,
            repo_root=repo_dir,
            decision_log_path=os.path.join(repo_dir, "decisions.tsv"),
            sandbox_mode="host",
        )
        self.assertTrue(res_ok.passed, f"Expected pass: {res_ok.to_dict()}")
        self.assertIsNotNone(res_ok.review_result)
        assert res_ok.review_result is not None
        self.assertEqual(res_ok.review_result["verdict"], "APPROVED")
        self.assertTrue(res_ok.review_result["passed"])
        receipt_p = os.path.join(repo_dir, "reports", "code_review_receipt.json")
        self.assertTrue(os.path.isfile(receipt_p))
        self.assertIn(receipt_p, res_ok.receipt_paths)
        loaded_rcpt = json.loads(open(receipt_p, encoding="utf-8").read())
        self.assertTrue(verify_review_receipt_hmac(loaded_rcpt, key=_get_receipt_hmac_key(repo_dir)))

        # 2. Boundary / Opt-out: auto_review=False skips automatic /review
        res_skip = execute_plan_via_solo(
            plan_path=plan_path,
            repo_root=repo_dir,
            decision_log_path=os.path.join(self.temp_dir, "auto_skip.tsv"),
            sandbox_mode="host",
            auto_review=False,
        )
        self.assertTrue(res_skip.passed)
        self.assertIsNone(res_skip.review_result)

        # 3. Negative: Plan declares Section 1 [CREATE] missing_artifact.py -> milestones pass but auto /review blocks!
        drift_plan = os.path.join(self.temp_dir, "plan_with_drift.md")
        with open(drift_plan, "w", encoding="utf-8") as fh:
            fh.write(
                "# Spec-Driven Implementation Plan: Auto-Review Drift Gate\n\n"
                "## 1. Affected Files & Blast Radius\n\n"
                "| Action | File Path & Structural Anchor | Scope & Responsibility |\n"
                "|---|---|---|\n"
                "| `[CREATE]` | `mod_a.py` (New) | Core math |\n"
                "| `[CREATE]` | `missing_artifact.py` (New) | Planned but never created |\n\n"
                "## 3. Atomic Milestones (Execution DAG)\n\n"
                "### Milestone 1: Core Math Module\n"
                "- **Node ID:** `M1` | **depends_on:** `[]`\n"
                "- **Write Set:** `['mod_a.py', 'tests/test_mod_a.py']`\n"
                f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_mod_a.py -q`\n"
            )
        res_blocked = execute_plan_via_solo(
            plan_path=drift_plan,
            repo_root=repo_dir,
            decision_log_path=os.path.join(self.temp_dir, "auto_block.tsv"),
            sandbox_mode="host",
            auto_review=True,
        )
        self.assertFalse(res_blocked.passed)
        self.assertEqual(res_blocked.halted_at_node, "REVIEW")
        self.assertIsNotNone(res_blocked.review_result)
        assert res_blocked.review_result is not None
        self.assertFalse(res_blocked.review_result["passed"])
        self.assertEqual(res_blocked.review_result["verdict"], "CHANGES_REQUESTED")

        # 4. CLI --from-plan --no-review --json runs strictly in isolated repo_dir and emits single valid JSON
        repo_root_real = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        solo_script = os.path.join(repo_root_real, "tools", "orchestration", "solo_runner.py")
        cli_proc = subprocess.run(
            [
                sys.executable,
                solo_script,
                "--from-plan",
                os.path.join(self.temp_dir, "does_not_exist.md"),
                "--no-review",
                "--json",
            ],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(cli_proc.returncode, 2, f"Unexpected argparse error: {cli_proc.stderr}")
        cli_payload = json.loads(cli_proc.stdout)
        self.assertFalse(cli_payload["plan_execution"]["passed"])

        # 5. Bulk dirty-tree safety guard aborts rollback instead of wiping >10 unrelated files
        from tools.orchestration.plan_dag_bridge import _rollback_unauthorized_files

        many_files = [f"unrelated_{i}.py" for i in range(12)]
        rb_bulk = _rollback_unauthorized_files(many_files, repo_dir)
        self.assertFalse(rb_bulk["success"])
        self.assertTrue(rb_bulk["aborted_bulk_rollback"])

    def test_v21_multifile_milestone_mutation_aggregation_and_hmac(self) -> None:
        """TC-07: Multi-file milestone aggregates all target mutation scores/details into one HMAC-signed M*_mutation.json."""
        import json
        from dataclasses import FrozenInstanceError
        from tools.orchestration.plan_dag_bridge import (
            AggregatedMutationReceiptDTO,
            SoloPhaseCallbacks,
            execute_plan_via_solo,
        )
        from tools.orchestration.solo_contracts import verify_mutation_receipt_hmac

        repo_dir = self._init_git_repo()
        os.makedirs(os.path.join(repo_dir, "tests"), exist_ok=True)
        for mod_name in ("mod_x.py", "mod_y.py"):
            with open(os.path.join(repo_dir, mod_name), "w", encoding="utf-8") as fh:
                fh.write("def fn(v: int) -> int:\n    return v + 1\n")
        with open(os.path.join(repo_dir, "tests", "test_xy.py"), "w", encoding="utf-8") as fh:
            fh.write("from mod_x import fn\ndef test_ok():\n    assert fn(1) == 2\n")
        plan_p = os.path.join(repo_dir, "multi_mut.md")
        with open(plan_p, "w", encoding="utf-8") as fh:
            fh.write(
                "# Spec-Driven Implementation Plan: Multi-Target Mutation\n\n"
                "## 1. Affected Files & Blast Radius\n\n"
                "| Action | File Path & Structural Anchor | Scope & Responsibility |\n"
                "|---|---|---|\n"
                "| `[CREATE]` | `mod_x.py` (New) | X |\n"
                "| `[CREATE]` | `mod_y.py` (New) | Y |\n"
                "| `[CREATE]` | `tests/test_xy.py` (New) | XY tests |\n\n"
                "## 3. Atomic Milestones (Execution DAG)\n\n"
                "### Milestone 1: Both Targets\n"
                "- **Node ID:** `M1` | **depends_on:** `[]`\n"
                "- **Write Set:** `['mod_x.py', 'mod_y.py', 'tests/test_xy.py']`\n"
                f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_xy.py -q`\n"
            )
        subprocess.run(["git", "add", "."], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "baseline"], cwd=repo_dir, capture_output=True, check=True)

        class _StubAdapter:
            def execute(self, *_a, **_kw):
                return 0, "1 passed"

        def _fake_mut(target_file: str, **_kw):
            if target_file == "mod_x.py":
                return {
                    "status": "CERTIFIED_MUTATION",
                    "passed": True,
                    "mutation_score": 80.0,
                    "total_generated": 5,
                    "killed": 4,
                    "survived": 1,
                    "targets_evaluated": ["mod_x.py"],
                    "target_details": {"mod_x.py": {"killed": 4, "survived": 1}},
                }
            return {
                "status": "CERTIFIED_MUTATION",
                "passed": True,
                "mutation_score": 100.0,
                "total_generated": 4,
                "killed": 4,
                "survived": 0,
                "target_details": {"mod_y.py": {"killed": 4, "survived": 0}},
            }

        cb = SoloPhaseCallbacks(
            certify_red_phase=lambda **_kw: {"passed": True},
            certify_green_phase=lambda **_kw: {"status": "CERTIFIED_GREEN", "passed": True},
            certify_mutation_phase=_fake_mut,
            certify_purple_phase=lambda **_kw: {"status": "CERTIFIED_PURPLE", "passed": True, "findings": []},
            resolve_test_adapter=lambda *_a, **_kw: _StubAdapter(),
        )
        summary = execute_plan_via_solo(
            plan_path=plan_p,
            repo_root=repo_dir,
            decision_log_path=os.path.join(repo_dir, "decisions.tsv"),
            sandbox_mode="host",
            auto_review=False,
            phase_callbacks=cb,
        )
        self.assertTrue(summary.passed)
        mut_phase = summary.milestone_results[0]["phases"]["mutation"]
        agg = mut_phase["aggregated_receipt"]
        self.assertEqual(agg["targets_evaluated"], ("mod_x.py", "mod_y.py"))
        self.assertEqual(agg["total_generated"], 9)
        self.assertEqual(agg["killed"], 8)
        self.assertEqual(agg["survived"], 1)
        self.assertEqual(agg["mutation_score"], 88.9)

        rcpt_data = json.loads(open(mut_phase["receipt_file"], encoding="utf-8").read())
        self.assertTrue(verify_mutation_receipt_hmac(rcpt_data, repo_root=repo_dir))
        self.assertEqual(set(rcpt_data["target_details"].keys()), {"mod_x.py", "mod_y.py"})

        dto = AggregatedMutationReceiptDTO(**{k: tuple(v) if k == "targets_evaluated" else v for k, v in agg.items()})
        with self.assertRaises(FrozenInstanceError):
            dto.passed = False  # type: ignore[misc]

        # Zero-mutant AST waiver branch + empty targets fallback
        from tools.orchestration.plan_dag_bridge import _aggregate_milestone_mutation_results

        waiver_payload, waiver_dto = _aggregate_milestone_mutation_results(
            "M2",
            {"mod_z.py": {"total_generated": 0, "killed": 0, "survived": 0, "mutation_score": 100.0}},
            80.0,
            True,
            repo_dir,
        )
        self.assertEqual(waiver_dto.status, "AST_CONTRACT_VERIFIED")
        self.assertEqual(waiver_dto.mutation_score, 100.0)
        self.assertEqual(waiver_dto.killed, 0)
        self.assertEqual(waiver_dto.survived, 0)
        self.assertTrue(verify_mutation_receipt_hmac(waiver_payload, repo_root=repo_dir))

    def test_config_default_repair_rounds_and_cli_repair_cmd_hook(self):
        """M8: execute_plan_via_solo reads default_max_repair_rounds from synapse.config.json and runs repair_cmd."""
        import json
        from tools.orchestration.plan_dag_bridge import (
            _resolve_plan_repair_defaults,
            execute_plan_via_solo,
        )

        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(_resolve_plan_repair_defaults(td), (0, ""))
            with open(os.path.join(td, "synapse.config.json"), "w", encoding="utf-8") as cf:
                json.dump({"workflow_automation": {"default_max_repair_rounds": -3}}, cf)
            self.assertEqual(_resolve_plan_repair_defaults(td), (0, ""))
            with open(os.path.join(td, "synapse.config.json"), "w", encoding="utf-8") as cf:
                json.dump({"workflow_automation": {}}, cf)
            self.assertEqual(_resolve_plan_repair_defaults(td), (0, ""))

            subprocess.run(["git", "init", "-q"], cwd=td, check=True)
            subprocess.run(["git", "config", "user.email", "qa@synapse.local"], cwd=td, check=True)
            subprocess.run(["git", "config", "user.name", "Synapse QA"], cwd=td, check=True)
            os.makedirs(os.path.join(td, "src"), exist_ok=True)
            os.makedirs(os.path.join(td, "tests"), exist_ok=True)
            with open(os.path.join(td, "src", "app.py"), "w", encoding="utf-8") as af:
                af.write("def val() -> int:\n    return 1\n")
            with open(os.path.join(td, "tests", "test_app.py"), "w", encoding="utf-8") as tf:
                tf.write("from src.app import val\n\ndef test_val():\n    assert val() == 1\n")
            with open(os.path.join(td, "fix_hook.py"), "w", encoding="utf-8") as hf:
                hf.write(
                    "import os, pathlib\n"
                    "assert os.environ.get('SYNAPSE_REPAIR_ROUND') == '1'\n"
                    "pathlib.Path('src/app.py').write_text('def val() -> int:\\n    return 1\\n', encoding='utf-8')\n"
                )
            with open(os.path.join(td, "synapse.config.json"), "w", encoding="utf-8") as cf:
                json.dump(
                    {
                        "workflow_automation": {
                            "default_max_repair_rounds": 1,
                            "repair_runner_cmd": f"{sys.executable} fix_hook.py",
                        }
                    },
                    cf,
                )
            subprocess.run(["git", "add", "."], cwd=td, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=td, check=True)

            # Dirty Must-fix swallowed error so initial /review returns CHANGES_REQUESTED
            with open(os.path.join(td, "src", "app.py"), "w", encoding="utf-8") as af:
                af.write("def val() -> int:\n    try:\n        return 1\n    except Exception:\n        pass\n    return 1\n")

            plan_file = os.path.join(td, "plan.md")
            with open(plan_file, "w", encoding="utf-8") as pf:
                pf.write(
                    "# Fast-Track Micro-Plan: Repair Hook Check\n\n"
                    "## 1. Affected Files & Blast Radius\n"
                    "| Action | File Path & Structural Anchor | Scope & Responsibility |\n"
                    "|---|---|---|\n"
                    "| `[MODIFY]` | `src/app.py` (L1-L2) | Core |\n\n"
                    "## 2. Data Flow & Interface Signatures\n"
                    "```python\ndef val() -> int:\n    ...\n```\n\n"
                    "## 3. Atomic Milestones (Execution DAG)\n"
                    "### Milestone 1: Core\n"
                    "- **Node ID:** `M1` | **depends_on:** `[]`\n"
                    "- **Write Set:** `['src/app.py', 'tests/test_app.py']`\n"
                    "- **Rollback Hook:** `git checkout -- src/app.py`\n"
                    f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_app.py -q`\n\n"
                    "## 4. Verification Matrix\n"
                    "| ID | Test Scenario | Input | Expected | Verification Command |\n"
                    "|---|---|---|---|---|\n"
                    f"| **TC-01** | Pos | valid | 1 | `{sys.executable} -m pytest tests/test_app.py -q` |\n"
                )

            cfg_rounds, cfg_cmd = _resolve_plan_repair_defaults(td)
            self.assertEqual(cfg_rounds, 1)
            self.assertIn("fix_hook.py", cfg_cmd)

            summary = execute_plan_via_solo(
                plan_path=plan_file,
                repo_root=td,
                sandbox_mode="host",
                enforce_scope_guard=False,
                run_mutation=False,
                run_purple=False,
                strict_red=False,
                auto_review=True,
                max_repair_rounds=None,
                repair_cmd=None,
            )
            self.assertTrue(summary.passed)
            self.assertIsNotNone(summary.repair_receipt)
            self.assertTrue(summary.repair_receipt["passed"])
            self.assertEqual(summary.repair_receipt["rounds_executed"], 1)


class TestM1WorkspaceBaselineOwnershipAndRollback(unittest.TestCase):
    """M1 4-Scenario Verification: WorkspaceBaseline ownership, pre-existing dirty preservation & conflict abort."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    @staticmethod
    def _sha256(path: str) -> str:
        import hashlib

        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()

    def _create_dirty_fixture_repo(self) -> tuple[str, str, dict[str, str]]:
        repo_dir = tempfile.mkdtemp(dir=self.temp_dir)
        subprocess.run(["git", "init"], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "tester@example.com"], cwd=repo_dir, capture_output=True, check=True)
        os.makedirs(os.path.join(repo_dir, "tests"), exist_ok=True)

        # Committed files for M1, M2, and pre-existing dirty user work
        with open(os.path.join(repo_dir, "mod_a.py"), "w", encoding="utf-8") as fh:
            fh.write("def add_one(x: int) -> int:\n    return x + 1\n")
        with open(os.path.join(repo_dir, "tests", "test_mod_a.py"), "w", encoding="utf-8") as fh:
            fh.write(
                "from mod_a import add_one\n"
                "def test_pos(): assert add_one(1) == 2\n"
                "def test_neg(): assert add_one(-1) == 0\n"
                "def test_bnd(): assert add_one(0) == 1\n"
                "def test_res(): assert add_one(2) == 3\n"
            )
        with open(os.path.join(repo_dir, "mod_b.py"), "w", encoding="utf-8") as fh:
            fh.write("from mod_a import add_one\ndef add_two(x: int) -> int:\n    return add_one(x) + 1\n")
        with open(os.path.join(repo_dir, "tests", "test_mod_b.py"), "w", encoding="utf-8") as fh:
            fh.write(
                "from mod_b import add_two\n"
                "def test_pos(): assert add_two(1) == 3\n"
                "def test_neg(): assert add_two(-1) == 1\n"
                "def test_bnd(): assert add_two(0) == 2\n"
                "def test_res(): assert add_two(2) == 4\n"
            )
        with open(os.path.join(repo_dir, "user_staged.py"), "w", encoding="utf-8") as fh:
            fh.write("STAGED = 'v0'\n")
        with open(os.path.join(repo_dir, "user_tracked.py"), "w", encoding="utf-8") as fh:
            fh.write("TRACKED = 'v0'\n")
        with open(os.path.join(repo_dir, "other_unauth.py"), "w", encoding="utf-8") as fh:
            fh.write("AUTH = True\n")

        plan_path = os.path.join(repo_dir, "plan_m1.md")
        with open(plan_path, "w", encoding="utf-8") as fh:
            fh.write(
                "# Plan: M1 Ownership\n\n"
                "## 3. Atomic Milestones\n\n"
                "### Milestone 1: Mod A\n"
                "- **Node ID:** `M1` | **depends_on:** `[]`\n"
                "- **Compute Tier:** `[Model: Reasoning | Thinking: High]`\n"
                "- **Write Set:** `['mod_a.py', 'tests/test_mod_a.py']`\n"
                "- **Rollback Hook:** `git diff -- mod_a.py tests/test_mod_a.py`\n"
                f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_mod_a.py -q`\n\n"
                "### Milestone 2: Mod B\n"
                "- **Node ID:** `M2` | **depends_on:** `[M1]`\n"
                "- **Compute Tier:** `[Model: Reasoning | Thinking: High]`\n"
                "- **Write Set:** `['mod_b.py', 'tests/test_mod_b.py']`\n"
                "- **Rollback Hook:** `git diff -- mod_b.py tests/test_mod_b.py`\n"
                f"- **Pass Gate:** `{sys.executable} -m pytest tests/test_mod_b.py -q`\n"
            )
        subprocess.run(["git", "add", "."], cwd=repo_dir, capture_output=True, check=True)
        subprocess.run(["git", "commit", "-m", "baseline"], cwd=repo_dir, capture_output=True, check=True)

        # Pre-existing user dirty files: 1 staged, 1 tracked-modified, 1 untracked
        staged_p = os.path.join(repo_dir, "user_staged.py")
        tracked_p = os.path.join(repo_dir, "user_tracked.py")
        untracked_p = os.path.join(repo_dir, "user_untracked.py")
        with open(staged_p, "w", encoding="utf-8") as fh:
            fh.write("STAGED = 'user_wip_staged'\n")
        subprocess.run(["git", "add", "user_staged.py"], cwd=repo_dir, capture_output=True, check=True)
        with open(tracked_p, "w", encoding="utf-8") as fh:
            fh.write("TRACKED = 'user_wip_unstaged'\n")
        with open(untracked_p, "w", encoding="utf-8") as fh:
            fh.write("UNTRACKED = 'user_wip_new'\n")

        hashes = {
            "user_staged.py": self._sha256(staged_p),
            "user_tracked.py": self._sha256(tracked_p),
            "user_untracked.py": self._sha256(untracked_p),
        }
        return repo_dir, plan_path, hashes

    def test_m1_positive_dirty_workspace_preserves_user_files_and_runs_m1_m2(self) -> None:
        """Positive: Pre-existing staged, tracked-modified, and untracked files survive M1->M2 untouched."""
        from tools.design.dag_self_healer import capture_workspace_baseline
        from tools.orchestration.plan_dag_bridge import SoloPhaseCallbacks, execute_plan_via_solo

        repo_dir, plan_path, hashes = self._create_dirty_fixture_repo()
        baseline = capture_workspace_baseline(repo_dir)
        self.assertIn("user_staged.py", baseline.entries)
        self.assertIn("user_tracked.py", baseline.entries)
        self.assertIn("user_untracked.py", baseline.entries)

        class _StubAdapter:
            def execute(self, cmd, cwd=None):
                if "test_mod_a" in str(cmd):
                    with open(os.path.join(repo_dir, "mod_a.py"), "w", encoding="utf-8") as fh:
                        fh.write("def add_one(x: int) -> int:\n    return x + 1  # m1 edit\n")
                return 0, "ok"

        def _mut_m1_edit(**_kw):
            return {"status": "CERTIFIED_MUTATION", "passed": True, "total_generated": 1, "killed": 1, "survived": 0, "mutation_score": 100.0}

        cb = SoloPhaseCallbacks(
            certify_red_phase=lambda **_kw: {"passed": True},
            certify_green_phase=lambda **_kw: {"status": "CERTIFIED_GREEN", "passed": True},
            certify_mutation_phase=_mut_m1_edit,
            certify_purple_phase=lambda **_kw: {"status": "CERTIFIED_PURPLE", "passed": True, "findings": []},
            resolve_test_adapter=lambda *_a, **_kw: _StubAdapter(),
        )
        summary = execute_plan_via_solo(
            plan_path=plan_path,
            repo_root=repo_dir,
            sandbox_mode="host",
            auto_review=False,
            phase_callbacks=cb,
            workspace_baseline=baseline,
        )
        self.assertTrue(summary.passed, f"Expected M1->M2 pass on dirty workspace: {summary.to_dict()}")
        self.assertEqual(summary.milestones_passed, 2)
        self.assertIn("# m1 edit", open(os.path.join(repo_dir, "mod_a.py"), encoding="utf-8").read())
        for rel, expected_sha in hashes.items():
            full_p = os.path.join(repo_dir, rel)
            self.assertTrue(os.path.isfile(full_p))
            self.assertEqual(self._sha256(full_p), expected_sha)
        st = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=repo_dir, capture_output=True, text=True, check=True)
        self.assertIn("M  user_staged.py", st.stdout)
        self.assertIn(" M user_tracked.py", st.stdout)
        self.assertIn("?? user_untracked.py", st.stdout)

    def test_m1_negative_forced_scope_violation_preserves_preexisting_files_and_index(self) -> None:
        """Negative: Forced post-baseline scope violation halts and preserves all 3 pre-existing dirty files."""
        from tools.design.dag_self_healer import capture_workspace_baseline
        from tools.orchestration.plan_dag_bridge import SoloPhaseCallbacks, execute_plan_via_solo

        repo_dir, plan_path, hashes = self._create_dirty_fixture_repo()
        baseline = capture_workspace_baseline(repo_dir)
        # Simulate unauthorized post-baseline edit outside M1 write_set
        with open(os.path.join(repo_dir, "other_unauth.py"), "w", encoding="utf-8") as fh:
            fh.write("AUTH = False\n")

        cb = SoloPhaseCallbacks(
            certify_red_phase=lambda **_kw: {"passed": True},
            certify_green_phase=lambda **_kw: {"status": "CERTIFIED_GREEN", "passed": True},
            certify_mutation_phase=lambda **_kw: {"passed": True, "total_generated": 0, "killed": 0, "survived": 0, "mutation_score": 100.0},
            certify_purple_phase=lambda **_kw: {"status": "CERTIFIED_PURPLE", "passed": True, "findings": []},
            resolve_test_adapter=lambda *_a, **_kw: None,
        )
        summary = execute_plan_via_solo(
            plan_path=plan_path,
            repo_root=repo_dir,
            sandbox_mode="host",
            auto_review=False,
            phase_callbacks=cb,
            workspace_baseline=baseline,
            session_owned_paths=["other_unauth.py"],
        )
        self.assertFalse(summary.passed)
        self.assertEqual(summary.halted_at_node, "M1")
        # Unauthorized session-owned file is rolled back, pre-existing 3 files stay byte-identical
        self.assertEqual(open(os.path.join(repo_dir, "other_unauth.py"), encoding="utf-8").read(), "AUTH = True\n")
        for rel, expected_sha in hashes.items():
            full_p = os.path.join(repo_dir, rel)
            self.assertTrue(os.path.isfile(full_p))
            self.assertEqual(self._sha256(full_p), expected_sha)
        st = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=repo_dir, capture_output=True, text=True, check=True)
        self.assertIn("M  user_staged.py", st.stdout)
        self.assertIn(" M user_tracked.py", st.stdout)
        self.assertIn("?? user_untracked.py", st.stdout)

    def test_m1_boundary_missing_ownership_or_concurrent_edit_aborts_before_write(self) -> None:
        """Boundary/Concurrency: Missing ownership or concurrent intervening edit halts rollback before any disk write."""
        from tools.design.dag_self_healer import DAGNode, SelfHealingDAGExecutor, capture_workspace_baseline

        repo_dir, _, hashes = self._create_dirty_fixture_repo()
        baseline = capture_workspace_baseline(repo_dir)
        node = DAGNode(node_id="M1", write_set=["user_tracked.py"])

        # 1. Missing ownership proof when workspace_baseline is active
        executor_no_owner = SelfHealingDAGExecutor(repo_root=repo_dir, workspace_baseline=baseline)
        res_missing = executor_no_owner.safe_rollback(node, run_compensating_tx=False)
        self.assertFalse(res_missing["verified_clean"])
        self.assertTrue(res_missing.get("aborted_before_write"))
        self.assertEqual(self._sha256(os.path.join(repo_dir, "user_tracked.py")), hashes["user_tracked.py"])

        # 2. Concurrent intervening modification after baseline even if path was marked owned
        tracked_p = os.path.join(repo_dir, "user_tracked.py")
        with open(tracked_p, "w", encoding="utf-8") as fh:
            fh.write("TRACKED = 'external_concurrent_edit'\n")
        concurrent_sha = self._sha256(tracked_p)
        executor_conflict = SelfHealingDAGExecutor(
            repo_root=repo_dir,
            workspace_baseline=baseline,
            session_owned_paths=["user_tracked.py"],
            expected_owned_hashes={"user_tracked.py": hashes["user_tracked.py"]},
        )
        res_conflict = executor_conflict.safe_rollback(node, run_compensating_tx=False)
        self.assertFalse(res_conflict["verified_clean"])
        self.assertTrue(res_conflict.get("aborted_before_write"))
        self.assertEqual(self._sha256(tracked_p), concurrent_sha)

    def test_m1_resilience_clean_baseline_and_nested_untracked_dir(self) -> None:
        """CLI/Resilience: Baseline detects nested untracked files via -uall and handles clean repos."""
        from tools.design.dag_self_healer import capture_workspace_baseline

        repo_dir, _, _ = self._create_dirty_fixture_repo()
        nested_dir = os.path.join(repo_dir, "nested_wip")
        os.makedirs(nested_dir, exist_ok=True)
        nested_file = os.path.join(nested_dir, "draft.txt")
        with open(nested_file, "w", encoding="utf-8") as fh:
            fh.write("draft\n")
        baseline = capture_workspace_baseline(repo_dir)
        self.assertIn("nested_wip/draft.txt", baseline.entries)
        self.assertEqual(baseline.entries["nested_wip/draft.txt"].worktree_sha256, self._sha256(nested_file))


if __name__ == "__main__":
    unittest.main()


def test_solo_negative_unknown_dependency_is_rejected_at_public_cli(tmp_path):
    import json
    import subprocess
    import sys
    from pathlib import Path

    from tools.orchestration.plan_dag_bridge import compile_plan_to_solo_specs

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    plan = tmp_path / "plan.md"
    header = "### Milestone 1\n- **Node ID:** `M1` | **depends_on:** `[{dependency}]`\n- **Write Set:** `['a.py']`\n"
    root = Path(__file__).resolve().parents[2]
    plan.write_text(header.format(dependency="M404"), encoding="utf-8")
    run = subprocess.run(
        [sys.executable, str(root / "tools/orchestration/solo_runner.py"), "--from-plan", str(plan), "--json"],
        cwd=tmp_path, capture_output=True, text=True, check=False,
    )
    assert run.returncode == 1
    assert "M404" in json.loads(run.stdout)["plan_execution"]["error"]
    assert not (tmp_path / "reports/solo_receipts").exists()

    plan.write_text(header.format(dependency="M2") + (
        "### Milestone 2\n- **Node ID:** `M2` | **depends_on:** `[]`\n- **Write Set:** `['b.py']`\n"
    ), encoding="utf-8")
    assert [item.node_id for item in compile_plan_to_solo_specs(str(plan), str(tmp_path))] == ["M2", "M1"]


def test_m3_resume_rejects_stale_prerequisites_and_reuses_verified_work(tmp_path):
    from pathlib import Path

    import pytest

    from tools.orchestration.plan_dag_bridge import execute_plan_via_solo
    from tools.orchestration.solo_runner import certify_red_phase

    fixture = TestPlanDagSoloBridge()
    fixture.temp_dir = str(tmp_path)
    repo, plan = fixture._create_two_milestone_repo()
    options = dict(repo_root=repo, sandbox_mode="host", strict_red=True,
                   run_purple=False, run_mutation=False, auto_review=False)

    with pytest.raises(ValueError, match="prerequisite.*M1"):
        execute_plan_via_solo(plan, milestone_filter="M2", **options)

    source = Path(repo) / "mod_a.py"
    correct = source.read_bytes()
    source.write_text("def add_positive(x, y):\n    return 0\n", encoding="utf-8")
    red = certify_red_phase(
        f"{sys.executable} -m pytest tests/test_mod_a.py -q",
        cwd=repo, milestone_id="M1", require_four_scenarios=True,
    )
    assert red["status"] == "CERTIFIED_RED"
    source.write_bytes(correct)
    first = execute_plan_via_solo(plan, milestone_filter="M1", **options)
    assert first.passed
    decisions = (Path(repo) / "decisions.tsv").read_bytes()
    resumed = execute_plan_via_solo(plan, milestone_filter="M1", **options)
    assert resumed.passed
    assert resumed.milestone_results[0]["phases"]["resume"]["status"] == "RESUMED_VERIFIED"
    assert (Path(repo) / "decisions.tsv").read_bytes() == decisions

    source.write_bytes(correct + b"\n# Changed after verification\n")
    with pytest.raises(ValueError, match="prerequisite.*M1"):
        execute_plan_via_solo(plan, milestone_filter="M2", **options)


def test_m3_resume_rejects_invalid_receipt_signature_and_checks_transitive_dependencies(tmp_path):
    import json
    from dataclasses import FrozenInstanceError, replace
    from pathlib import Path

    import pytest

    from tools.orchestration import plan_dag_bridge as bridge

    fixture = TestPlanDagSoloBridge()
    fixture.temp_dir = str(tmp_path)
    repo, plan = fixture._create_two_milestone_repo()
    root = Path(repo).resolve()
    first, second = bridge.compile_plan_to_solo_specs(plan, repo)
    third = replace(second, node_id="M3", depends_on=("M2",))
    assert [node.node_id for node in bridge._ancestor_specs("M3", {
        node.node_id: node for node in (first, second, third)
    })] == ["M1", "M2"]

    receipt = root / "phase.json"
    receipt.write_text('{"status":"CERTIFIED_GREEN"}', encoding="utf-8")
    evidence = bridge._resume_evidence(root, "plan", first, [str(receipt)])
    with pytest.raises(FrozenInstanceError):
        evidence.node_id = "changed"
    assert bridge._resume_evidence(root, "plan", first) == evidence
    saved = bridge._resume_path(root, "plan", first.node_id)
    doc = json.loads(saved.read_text(encoding="utf-8"))
    doc["hmac"] = "0" * 64
    saved.write_text(json.dumps(doc), encoding="utf-8")
    assert bridge._resume_evidence(root, "plan", first) is None

    bridge._resume_evidence(root, "plan", first, [str(receipt)])
    receipt.write_text('{"status":"CHANGED"}', encoding="utf-8")
    assert bridge._resume_evidence(root, "plan", first) is None

def test_strict_archive_positive_two_milestones_public_resume_and_partial(tmp_path):
    import hashlib
    import json
    import subprocess
    import sys
    from pathlib import Path
    from test_certificate_red import make_candidate
    from tools.orchestration import solo_runner,plan_review_auditor

    root, manifest, _ = make_candidate(tmp_path)
    plan=root/".synapse"/"plans"/"candidate.md"
    plan.parent.mkdir()
    nodes=[]
    for milestone,parents in [("M1","[]"),("M2","[M1]")]:
        nodes.append(f"### Milestone {milestone[1:]}: Verify amount\n"
            f"- **Node ID:** `{milestone}` | **depends_on:** `{parents}`\n"
            "- **Write Set:** `['calc.py', 'test_calc.py']`\n"
            "- **Rollback Hook:** `git checkout -- calc.py test_calc.py`\n"
            "- **Pass Gate:** `python -m pytest test_calc.py -q`\n")
    plan.write_text("# Spec-Driven Implementation Plan: Amount\n\n## 3. Atomic Milestones (Execution DAG)\n\n"+
                    "\n".join(nodes),encoding="utf8")
    digest=hashlib.sha256(plan.read_bytes()).hexdigest()
    policy=json.loads(manifest.read_bytes())
    policy.update(plan_digest=digest,critical_faults={"calc.py":[]},purple_required=["topology","behavior"])
    def cli(*args):
        p=subprocess.run([sys.executable,str(Path(solo_runner.__file__)),*args,"--json"],cwd=root,
            capture_output=True,encoding="utf8",timeout=180)
        data=json.loads(p.stdout)
        return p.returncode,data
    for mid in ("M1","M2"):
        manifest.with_name(mid+".json").write_text(json.dumps(policy),encoding="utf8")
        rc, data=cli("--red","--milestone",mid,"--plan-slug","candidate","--target","calc.py",
            "--test-cmd","python -m pytest test_calc.py -q","--require-four-scenarios")
        assert rc==0 and data["red_phase"]["passed"], data
    (root/"calc.py").write_text("def amount():\n    return 2 if 1 < 2 else 0\n",encoding="utf8")
    def run(*args):
        return cli("--from-plan",str(plan),"--sandbox","host","--full-file",*args)
    rc,first=run()
    assert rc==0 and first["plan_execution"]["closure_status"]=="CERTIFIED",first
    nodes=first["plan_execution"]["milestone_results"]
    assert [n["node_id"] for n in nodes]==["M1","M2"]
    assert all(n["phases"]["review"]["verdict"]=="APPROVED" for n in nodes)
    rc,second=run()
    assert rc==0 and all(n["phases"]["resume"]["status"]=="RESUMED_VERIFIED" for n in second["plan_execution"]["milestone_results"])
    decision=root/"reports"/"code_review_receipt.json"
    previous=decision.read_bytes()
    rc,partial=run("--no-review")
    assert partial["plan_execution"]["closure_status"]=="PARTIAL" and decision.read_bytes()==previous
    rc,replay=run("--allow-replay")
    assert replay["plan_execution"]["closure_status"]=="PARTIAL" and decision.read_bytes()==previous
    source=plan_review_auditor.certificate_archive_dir(root,"M1",policy)/"mutation.json"
    source.write_bytes(b"{}")
    rc,stale=run("--milestone","M2")
    assert rc!=0 and "prerequisite" in str(stale).lower(),stale


def test_strict_archive_negative_parallel_same_name_and_boundary_conflict(tmp_path):
    import concurrent.futures
    import json
    import pytest
    from tools.orchestration import solo_runner

    path=tmp_path/"archive"/"red.json"
    def publish(value):
        return solo_runner._store_immutable_certificate(path,{"value":value})
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        assert list(pool.map(publish,["first"]*3))==[None]*3
    assert json.loads(path.read_bytes())=={"value":"first"}
    with pytest.raises(ValueError,match="conflict"):
        publish("second")
    assert json.loads(path.read_bytes())=={"value":"first"}


def test_strict_archive_resilience_parallel_runs_with_same_milestone(tmp_path):
    from tools.orchestration import solo_runner

    base={"plan_digest":"a"*64,"run_id":"alpha","attempt":1}
    paths=[solo_runner._strict_archive_paths(tmp_path,"M1",p,"mutation") for p in (
        base,dict(base,run_id="beta"),dict(base,attempt=2),dict(base,plan_digest="b"*64))]
    assert len({p[0] for p in paths})==4
    assert paths[0][1]==paths[2][1]
    assert paths[0][1]!=paths[1][1] and paths[0][1]!=paths[3][1]


def test_strict_archive_policy_and_publication_contracts(tmp_path,monkeypatch):
    import json
    import pytest
    from types import SimpleNamespace
    from tools.orchestration import solo_runner,plan_dag_bridge as bridge
    from test_certificate_red import make_candidate

    root,manifest,_=make_candidate(tmp_path)
    declared=json.loads(manifest.read_bytes())
    digest="c"*64
    declared["plan_digest"]=digest
    manifest.write_text(json.dumps(declared),encoding="utf8")
    spec=SimpleNamespace(node_id="M1",target_source_files=["calc.py"])
    assert bridge._strict_plan_policy(root,spec,digest)==declared
    assert bridge._strict_plan_policy(root,SimpleNamespace(node_id="M2"),digest) is None
    with pytest.raises(ValueError):
        bridge._strict_plan_policy(root,spec,"d"*64)
    with pytest.raises(ValueError):
        bridge._strict_plan_policy(root,SimpleNamespace(node_id="M1",target_source_files=["other.py"]),digest)
    alias=root/"reports"/"red-alias.json"
    actual, journal=solo_runner._strict_archive_paths(root,"M1",declared,"red")
    status={"status":"FAIL"}
    calls=[]
    def record(*args,**kwargs):
        calls.append(kwargs["certificate_path"])
        return dict(status)
    monkeypatch.setattr(solo_runner,"record_solo_swarm_event",record)
    sealed={"body":"sample"}
    src,ack=solo_runner._persist_witnessed_certificate(str(root),"M1","red",declared,str(alias),sealed)
    assert ack["status"]=="FAIL" and not alias.exists()
    assert src==str(actual) and calls==[str(actual)]
    assert json.loads(actual.read_bytes())==sealed
    status["status"]="PASS"
    _,ack=solo_runner._persist_witnessed_certificate(str(root),"M1","red",declared,str(alias),sealed)
    assert ack["status"]=="PASS" and json.loads(alias.read_bytes())==sealed
    assert actual.parent.parent.parent==journal.parent
    alternate=actual.parent/"redundant-alias.json"
    solo_runner._persist_witnessed_certificate(str(root),"M1","red",declared,str(alternate),sealed)
    assert not alternate.exists()
    legacy=root/"reports"/"legacy.json"
    src,_=solo_runner._persist_witnessed_certificate(str(root),"M1","red",{},str(legacy),sealed)
    assert src==str(legacy) and json.loads(legacy.read_bytes())==sealed


def test_strict_archive_invalid_artifact_cannot_resume(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from tools.orchestration import plan_dag_bridge as bridge
    from tools.orchestration import plan_review_auditor as audit
    import json

    spec=SimpleNamespace(node_id="M1")
    marker=object()
    policy={"M1":{"plan_digest":"a"*64,"run_id":"r","attempt":1}}
    monkeypatch.setattr(bridge,"_resume_evidence",lambda *a:None)
    assert bridge._can_resume_certificate(tmp_path,"d",spec,policy,"slug") is None
    monkeypatch.setattr(bridge,"_resume_evidence",lambda *a:marker)
    assert bridge._can_resume_certificate(tmp_path,"d",spec,{},"slug") is marker
    assert bridge._can_resume_certificate(tmp_path,"d",spec,policy,"slug") is None
    path=audit.certificate_archive_dir(tmp_path,"M1",policy["M1"])/"review.json"
    path.parent.mkdir(parents=True)
    chain={"passed":True,"checkpoint":"witness"}
    path.write_text(json.dumps({"solo_provenance":{"certificate_chain":chain}}),encoding="utf8")
    monkeypatch.setattr(audit,"validate_ship_review_receipt_payload",lambda *a,**k:(True,{}))
    monkeypatch.setattr(audit,"reconcile_certificate_chain",lambda *a:chain)
    assert bridge._can_resume_certificate(tmp_path,"d",spec,policy,"slug") is marker
    monkeypatch.setattr(audit,"reconcile_certificate_chain",lambda *a:dict(chain,passed=False))
    assert bridge._can_resume_certificate(tmp_path,"d",spec,policy,"slug") is None


def test_strict_archive_windows_spelling_and_replay_paths(tmp_path):
    from tools.orchestration import plan_dag_bridge as bridge
    local = r"C:\fixture\amount.py"
    share = r"\\server\share\amount.py"
    for original, extended in [(local, "\\\\?\\" + local), (share, r"\\?\UNC\server\share\amount.py")]:
        assert bridge._windows_extended_path(original) == extended
        assert bridge._windows_extended_path(extended) == extended
        assert bridge._portable_spelling(extended) == original
        assert bridge._portable_spelling(original) == original
    root=tmp_path/("a"*42)/("b"*42)
    root.mkdir(parents=True)
    p=bridge._resume_path(root,"d","M1")
    from tools.orchestration.solo_contracts import _write_json_atomic
    _write_json_atomic(str(p),{"result":"observed"})
    assert p.read_text(encoding="utf8").find("observed") >= 0
    assert bridge._portable_evidence_path(tmp_path/"missing") == (tmp_path/"missing").resolve()


def test_strict_archive_negative_green_policy_and_journal_source(tmp_path,monkeypatch):
    from tools.orchestration import solo_runner
    from test_certificate_red import make_candidate

    root,manifest,_=make_candidate(tmp_path)
    manifest.write_text("null",encoding="utf8")
    result=solo_runner.certify_green_phase("pytest test_calc.py",cwd=str(root),milestone_id="M1")
    assert result["passed"] is False and result["status"]=="INVALID_CERTIFICATE_POLICY"


def test_strict_archive_replay_missing_red_has_explicit_outcome(tmp_path):
    from tools.orchestration import plan_dag_bridge as bridge
    from types import SimpleNamespace
    spec=SimpleNamespace(node_id="M1",test_cmd="pytest")
    policy={"run_id":"fixture","plan_digest":"a"*64,"attempt":1}
    for code in (0,4):
        callbacks=SimpleNamespace(resolve_test_adapter=lambda _:SimpleNamespace(execute=lambda *a,**kw:(code,"")))
        result={"phases":{}}
        bridge._certify_plan_node(str(tmp_path),"plan","slug",spec,policy,callbacks,"host",True,False,True,True,False,"log",result,[])
        assert result["passed"] == (code==0)
        assert result["phases"]["replay"] == {"exit_code":code,"status":"VERIFIED_REPLAY" if code==0 else "FAILED_REPLAY"}


def test_strict_archive_direct_red_green_and_mutation_read_namespaced_parents(tmp_path):
    import json
    from pathlib import Path
    from test_certificate_red import make_candidate,certify
    from tools.orchestration import solo_runner,solo_contracts

    root,manifest,_=make_candidate(tmp_path)
    policy=json.loads(manifest.read_bytes())
    policy.update(plan_digest="a"*64,critical_faults={"calc.py":[]})
    manifest.write_text(json.dumps(policy),encoding="utf8")
    red=certify(root)
    archive,journal=solo_runner._strict_archive_paths(root,"M1",policy,"red")
    assert red["passed"] and Path(red["receipt_file"])==archive and journal.is_file()
    alias=solo_runner._phase_path(str(root),"M1",None,"red")
    alias.write_text("{}",encoding="utf8")
    (root/"calc.py").write_text("def amount():\n    return 2 if 1 < 2 else 0\n",encoding="utf8")
    cmd="python -m pytest test_calc.py -q"
    green=solo_runner.certify_green_phase(cmd,milestone_id="M1",cwd=str(root),sandbox_mode="host")
    assert green["passed"], green
    solo_runner._phase_path(str(root),"M1",None,"green").write_text("{}",encoding="utf8")
    measured=solo_runner.certify_mutation_phase(target_files=["calc.py"],milestone_id="M1",repo_root=str(root),
        sandbox_mode="host",test_cmd=cmd,diff_only=False)
    assert measured["passed"] and measured["sample"]["killed"]==1,measured
    assert solo_contracts.verify_phase_receipt(json.loads(Path(measured["receipt_file"]).read_bytes()),repo_root=str(root))




def _rag_plan(tmp_path):
    from pathlib import Path

    fixture = TestPlanDagSoloBridge()
    fixture.temp_dir = str(tmp_path)
    repo, filename = fixture._create_two_milestone_repo()
    plan = Path(filename)
    plan.write_text(plan.read_text(encoding="utf-8").replace("Core Math Module", "Audit citations"), encoding="utf-8")
    cases = Path(repo) / "tests/eval/cases.json"
    cases.parent.mkdir(parents=True, exist_ok=True)
    cases.write_text('[{"query":"How long?","context":"30 days","answer":"30 days [9]",'
                     '"citation_policy":{"registered_source_ids":[9]}}]', encoding="utf-8")
    return repo, plan, cases


def test_solo_rag_positive_plan_and_signed_resume(tmp_path):
    from pathlib import Path
    import pytest
    from tools.orchestration.plan_dag_bridge import execute_plan_via_solo
    from tools.orchestration.solo_runner import certify_red_phase

    repo, plan, cases = _rag_plan(tmp_path)
    source = Path(repo) / "mod_a.py"
    saved = source.read_bytes()
    source.write_text("def add_positive(x, y):\n    return 0\n", encoding="utf-8")
    red = certify_red_phase(f"{sys.executable} -m pytest tests/test_mod_a.py -q", cwd=repo,
                            milestone_id="M1", require_four_scenarios=True)
    assert red["status"] == "CERTIFIED_RED"
    source.write_bytes(saved)
    options = dict(repo_root=repo, sandbox_mode="host", strict_red=True, enforce_scope_guard=False,
                   run_mutation=False, auto_review=False)
    first = execute_plan_via_solo(str(plan), milestone_filter="M1", **options)
    assert first.passed
    result = first.milestone_results[0]["phases"]["purple"]["domain_tool_evidence"]
    assert result["executed_count"] == 1 and result["rag"]["passed"]
    next_run = execute_plan_via_solo(str(plan), milestone_filter="M1", **options)
    assert next_run.milestone_results[0]["phases"]["resume"]["status"] == "RESUMED_VERIFIED"
    cases.write_text(cases.read_text(encoding="utf-8").replace(":[9]", ":[3]"), encoding="utf-8")
    with pytest.raises(ValueError, match="prerequisite.*M1"):
        execute_plan_via_solo(str(plan), milestone_filter="M2", **options)
    failed = execute_plan_via_solo(str(plan), milestone_filter="M1", **options)
    assert not failed.passed and failed.halted_at_node == "M1"
    assert not failed.milestone_results[0]["phases"]["purple"]["domain_tool_evidence"]["rag"]["passed"]


def test_solo_rag_negative_blocked_even_without_findings(tmp_path):
    from tools.orchestration.plan_dag_bridge import execute_plan_via_solo

    repo, plan, cases = _rag_plan(tmp_path)
    cases.rename(cases.with_suffix(".saved"))
    result = execute_plan_via_solo(str(plan), repo_root=repo, milestone_filter="M1", sandbox_mode="host",
                                   run_mutation=False, run_purple=False, auto_review=False, enforce_scope_guard=False)
    assert not result.passed and result.halted_at_node == "M1"
    assert "cases.json" in str(result.milestone_results[0]["phases"]["rag"])
    assert "resume" not in result.milestone_results[0]["phases"]


def test_solo_rag_boundary_direct_missing_input(tmp_path):
    import inspect
    import json
    from tools.orchestration.solo_purple_engine import certify_purple_phase

    assert "task_context" in inspect.signature(certify_purple_phase).parameters
    repo, _, cases = _rag_plan(tmp_path)
    cases.write_text('[{"query":"private","context":"sample","answer":"text"}]', encoding="utf-8")
    receipt = tmp_path / "purple.json"
    result = certify_purple_phase(repo_root=repo, target_file="mod_a.py", receipt_path=str(receipt),
                                  task_context="audit citations", check_neuro_symbolic=False)
    assert not result["passed"]
    assert any(row["severity"] == "Must fix" for row in result["findings"])
    stored = json.loads(receipt.read_bytes())
    assert stored["domain_tool_evidence"]["rag"]["status"] == "needs_input"
    assert "private" not in receipt.read_text(encoding="utf-8")


def test_solo_rag_cli_strict_publication(tmp_path, monkeypatch):
    from tools.orchestration import solo_purple_engine as engine, solo_contracts

    parent = {"target_paths": [], "identity": {"parent_digests": ["green"], "snapshot_digest": "sha"},
              "policy": {"purple_required": ["behavior"]}}
    green = {"payload_digest": "green", "outcomes": {"test": {}}}
    monkeypatch.setattr(engine, "_current_parent", lambda *args: green if args[-1] == "green" else parent)
    monkeypatch.setattr(engine, "_publish_child", lambda *args: {"signed_body": args[-1]})
    monkeypatch.setattr(solo_contracts, "purple_check_manifest", lambda *a, **kw: {"passed": True})
    rag = {"passed": True, "status": "passed", "digest": "abc"}
    raw = {"targets_audited": [], "passed": True, "oracle_review": None, "domain_tool_evidence": {"rag": rag}}
    result = engine._publish_purple_checks(str(tmp_path), "M1", "plan", parent, raw)
    assert result["signed_body"]["rag"] == rag
    rag["passed"] = False
    blocked = engine._publish_purple_checks(str(tmp_path), "M1", "plan", parent, raw)
    assert not blocked["passed"] and "signed_body" not in blocked


def test_solo_rag_boundary_nodes_and_context(tmp_path):
    import inspect
    from pathlib import Path
    from tools.orchestration import plan_dag_bridge as bridge

    assert "task_context" in inspect.signature(bridge.execute_plan_via_solo).parameters
    repo, plan, cases = _rag_plan(tmp_path)
    text = plan.read_text(encoding="utf-8")
    specs = bridge.compile_plan_to_solo_specs(str(plan), repo_root=repo)
    args = (repo, text, specs)
    contexts, digests = bridge._rag_bindings(*args, "root", "", ())
    assert set(contexts) == {"M1"}
    assert contexts["M1"]["rag_inputs"] == ("tests/eval/cases.json",)
    assert digests["M1"] != digests["M2"] and "root" not in digests.values()
    cases.rename(cases.with_suffix(".old"))
    changed, invalidated = bridge._rag_bindings(*args, "root", "", ())
    assert changed["M1"]["rag_inputs"] == ()
    assert all(invalidated[key] != digests[key] for key in digests)
    plain = text.replace("Audit citations", "Core Math")
    Path(plan).write_text(plain, encoding="utf-8")
    neutral = bridge.compile_plan_to_solo_specs(str(plan), repo_root=repo)
    assert bridge._rag_bindings(repo, plain, neutral, "root", "", ()) == ({}, {"M1": "root", "M2": "root"})
    goal = plain.replace("### Milestone 2: Wrapper Integration",
                         "### Milestone 2: Wrapper Integration\n- **Goal:** Check embeddings")
    scoped, fingerprints = bridge._rag_bindings(repo, goal, neutral, "root", "", ())
    assert set(scoped) == {"M2"} and fingerprints["M1"] == "root"
    direct, _ = bridge._rag_bindings(repo, plain, neutral[:1], "root", "audit citations", ("absent.json",))
    assert direct["M1"]["rag_inputs"] == ("absent.json",)


def test_solo_rag_negative_api_only_findings(tmp_path, monkeypatch):
    from tools.orchestration import solo_purple_engine as engine

    repo, _, _ = _rag_plan(tmp_path)
    api = {"passed": False, "executed_adapters": [{"passed": False, "tool": "api", "exit_code": 1}]}
    monkeypatch.setattr(engine, "run_domain_verification_adapters", lambda *a, **kw: api)
    result = engine.certify_purple_phase(repo_root=repo, receipt_path=str(tmp_path / "audit.json"),
                                         target_file="mod_a.py", check_neuro_symbolic=False)
    assert not result["passed"]
    assert len([f for f in result["findings"] if "Domain validator" in f.get("message", "")]) == 1
    assert "Offline RAG" not in str(result["findings"])


def test_solo_rag_cli_legacy_replay_and_unrelated_node(tmp_path):
    from tools.orchestration.plan_dag_bridge import execute_plan_via_solo

    repo, plan, _ = _rag_plan(tmp_path)
    options = dict(repo_root=repo, sandbox_mode="host", strict_red=False, run_mutation=False,
                   auto_review=False, enforce_scope_guard=False)
    m2 = execute_plan_via_solo(str(plan), milestone_filter="M2", **options)
    assert m2.passed
    assert "rag" not in m2.milestone_results[0]["phases"]["purple"]["domain_tool_evidence"]
    assert "resume" not in m2.milestone_results[0]["phases"]
    disabled = execute_plan_via_solo(str(plan), run_purple=False, **options)
    assert not disabled.passed and disabled.halted_at_node == "M1"
    assert disabled.milestone_results[0]["phases"]["rag"]["passed"] is False


def test_solo_rag_boundary_disabled_log_and_goal_identity(tmp_path):
    from pathlib import Path
    import inspect
    from tools.orchestration import plan_dag_bridge as bridge

    assert "task_context" in inspect.signature(bridge.execute_plan_via_solo).parameters
    repo, plan, cases = _rag_plan(tmp_path)
    text = plan.read_text(encoding="utf-8").replace("Audit citations", "Core math\n- **Goal:** Verify chatbot answers")
    plan.write_text(text, encoding="utf-8")
    specs = bridge.compile_plan_to_solo_specs(str(plan), repo_root=repo)
    contexts, _ = bridge._rag_bindings(repo, text, specs, "seed", "", ())
    assert "Verify chatbot answers" in contexts["M1"]["task_context"]
    assert "**Goal:**" not in contexts["M1"]["task_context"]
    cases.rename(cases.with_suffix(".unused"))
    result = bridge.execute_plan_via_solo(str(plan), repo_root=repo, run_purple=False, run_mutation=False,
                                          auto_review=False, enforce_scope_guard=False)
    assert not result.passed and result.milestones_passed == 0
    assert result.milestone_results[0]["passed"] is False
    assert "Blocked required RAG verification" in (Path(repo) / "decisions.tsv").read_text(encoding="utf-8")


def test_solo_rag_negative_replay_never_reuses_strict_pass(tmp_path, monkeypatch):
    from tools.orchestration import plan_dag_bridge as bridge

    repo, plan, _ = _rag_plan(tmp_path)
    def unexpected_resume(*args):
        raise AssertionError("Replay must not consume a strict resume certificate")

    monkeypatch.setattr(bridge, "_can_resume_certificate", unexpected_resume)
    result = bridge.execute_plan_via_solo(str(plan), repo_root=repo, milestone_filter="M1", run_purple=False,
                                          run_mutation=False, strict_red=False, auto_review=False,
                                          enforce_scope_guard=False)
    assert not result.passed


def test_positive_lifecycle_slice_function_boundaries():
    import ast
    from pathlib import Path

    source = Path(__file__).resolve().parents[2] / "tools/orchestration/plan_dag_bridge.py"
    tree = ast.parse(source.read_text("utf8"))
    spans = {n.name: n.end_lineno - n.lineno + 1 for n in tree.body if isinstance(n, ast.FunctionDef)}
    for name in ["execute_plan_via_solo"]:
        assert spans[name] <= 100, (name, spans[name])


def test_lifecycle_slice_positive_negative_boundary_cli_resilience(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import pytest
    from tools.orchestration import plan_dag_bridge as bridge

    plan = tmp_path / "plan.md"
    plan.write_text("# Example", encoding="utf8")
    specs = [
        bridge.MilestoneExecutionSpecDTO(name, name, deps, (), (), "pytest", "", "")
        for name, deps in [("M1", ()), ("M2", ("M1",)), ("M3", ("M2",))]
    ]
    monkeypatch.setattr(bridge, "compile_plan_to_solo_specs", lambda *args, **kwargs: specs)
    done = set()
    trace = []

    def resume(root, digest, spec, policies, slug):
        return SimpleNamespace(receipt_references=()) if spec.node_id in done else None

    def execute(spec, node_result, **kwargs):
        trace.append(spec.node_id)
        node_result["passed"] = trace != ["M1", "M2"]

    monkeypatch.setattr(bridge, "_can_resume_certificate", resume)
    monkeypatch.setattr(bridge, "_resume_evidence", lambda root, digest, spec, paths: done.add(spec.node_id))
    monkeypatch.setattr(bridge, "_execute_milestone_test_phase", execute)
    monkeypatch.setattr(bridge, "_rag_bindings", lambda root, text, nodes, digest, *a: (
        {}, {n.node_id: digest for n in nodes},
    ))

    def run(**kwargs):
        return bridge.execute_plan_via_solo(
            str(plan), repo_root=str(tmp_path), strict_red=True, auto_review=False,
            run_purple=False, run_mutation=False, **kwargs,
        )

    with pytest.raises(ValueError, match="not found"):
        run(milestone_filter="M4")
    with pytest.raises(ValueError, match="prerequisite M1"):
        run(milestone_filter="M2")
    first = run()
    assert first.halted_at_node == "M2" and not first.passed
    assert first.milestones_passed == 1 and done == {"M1"}
    assert trace == ["M1", "M2"]
    latest = run()
    assert latest.passed and latest.milestones_passed == 3
    assert latest.milestone_results[0]["phases"]["resume"]["status"] == "RESUMED_VERIFIED"
    assert trace == ["M1", "M2", "M2", "M3"]
    assert latest.closure_status == "PARTIAL"
    assert latest.decision_log_path == str(tmp_path / "decisions.tsv")
    assert run(milestone_filter=" M2 ").milestones_total == 1
    assert trace == ["M1", "M2", "M2", "M3"]


def test_lifecycle_slice_resume_contract(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    import pytest
    from tools.orchestration import plan_dag_bridge as bridge

    plan = tmp_path / "scope.md"
    plan.write_text("# Scope", encoding="utf8")
    specs = [bridge.MilestoneExecutionSpecDTO(name, name, deps, (name + ".py",), (), "", "", "")
             for name, deps in [("M1", ()), ("M2", ("M1",))]]
    monkeypatch.setattr(bridge, "compile_plan_to_solo_specs", lambda *a, **kw: specs)
    policies = {"M1": {"run_id": "sample", "attempt": 1}}
    monkeypatch.setattr(bridge, "_strict_plan_policy", lambda root, node, digest: policies.get(node.node_id))
    manual = Mock(return_value="spec.md")
    monkeypatch.setattr(bridge, "_extract_manual_spec_from_plan", manual)
    rag = Mock(return_value=({}, {"M1": "first", "M2": "second"}))
    monkeypatch.setattr(bridge, "_rag_bindings", rag)
    resume = Mock(return_value=SimpleNamespace(receipt_references=("proof.json",)))
    monkeypatch.setattr(bridge, "_can_resume_certificate", resume)

    def scope(self, spec, node_result):
        assert self.owned_paths == {"owned.py"}
        assert self.completed_write_set == {"M1.py"}
        assert self.complete_profile is False
        assert node_result["passed"] is True
        return True

    monkeypatch.setattr(bridge._PlanExecution, "check_scope", scope)

    def run():
        return bridge.execute_plan_via_solo(str(plan), repo_root=str(tmp_path), strict_red=True,
                                           session_owned_paths=["owned.py", ""], auto_review=False,
                                           milestone_filter="M2")

    with pytest.raises(ValueError, match="Incomplete set"):
        run()
    policies["M2"] = dict(policies["M1"])
    result = run()
    assert result.passed and result.milestones_passed == 1
    assert result.receipt_paths == (str(tmp_path / "proof.json"),)
    assert result.milestone_results[0]["passed"] is True
    assert [call.args[1] for call in resume.call_args_list] == ["first", "second"]
    assert rag.call_count == 1 and manual.call_count == 0


def _criterion_proof(**changes):
    from tools.orchestration.plan_dag_bridge import PlanExecutionSummaryDTO
    row = {"node_id": "M1", "passed": True, "test_cmd": "pytest tests/test_one.py",
           "verified_receipts": ["M1_green.json"],
           "phases": {"green": {"status": "CERTIFIED_GREEN", "passed": True, "exit_code": 0},
                      "purple": {"passed": True}, "scope_guard": {"passed": True, "unauthorized": []}}}
    row.update(changes.pop("row", {}))
    options = dict(plan_path="plan.md", passed=True, milestones_total=1, milestones_passed=1, halted_at_node=None,
                   decision_log_path="decisions.tsv", receipt_paths=("M1_green.json",),
                   milestone_results=(row,), review_result={"passed": True}, closure_status="CERTIFIED")
    options.update(changes)
    obj = PlanExecutionSummaryDTO(**options)
    summary = obj.to_dict()
    assert summary["passed"] == obj.passed and summary["closure_status"] == obj.closure_status
    assert "criterion_proofs" in summary
    return summary["criterion_proofs"][0]


def test_criterion_proof_positive_and_legacy():
    proof = _criterion_proof()
    assert proof["verdict"] == "met" and proof["criterion"] == "M1"
    assert proof["command"] == "pytest tests/test_one.py"
    assert proof["evidence"] == ["M1_green.json"] and proof["reason"] == "CERTIFIED"
    assert _criterion_proof(closure_status="LEGACY_VERIFIED")["reason"] == "LEGACY_VERIFIED"
    assert _criterion_proof(row={"phases": {"resume": {"status": "RESUMED_VERIFIED"}}})["verdict"] == "met"


def test_criterion_proof_negative_and_drift():
    for row in ({"passed": False}, {"phases": {"scope_guard": {"unauthorized": ["other"]}}},
                {"phases": {"green": {"passed": False}}}, {"phases": {"purple": {"passed": False}}}):
        assert _criterion_proof(row=row)["verdict"] == "unmet"
    assert _criterion_proof(review_result={"passed": False})["verdict"] == "unmet"
    assert _criterion_proof(closure_status="FAILED", passed=False)["verdict"] != "met"


def test_criterion_proof_boundary_missing_and_stale():
    for row in ({"phases": None}, {"phases": {}}, {"phases": {"resume": {"status": "STALE"}}},
                {"phases": {"green": {"status": "SKIPPED"}}}, {"verified_receipts": None},
                {"verified_receipts": ["/private/secret"]}, {"test_cmd": ""}, {"node_id": None}):
        assert _criterion_proof(row=row)["verdict"] == "unverified"
    assert _criterion_proof(receipt_paths=())["verdict"] == "unverified"
    assert _criterion_proof(milestone_results=(None,))["verdict"] == "unverified"


def test_criterion_proof_cli_partial_and_no_logs():
    proof = _criterion_proof(closure_status="PARTIAL", row={"output": "sensitive input"})
    assert proof["verdict"] == "unverified"
    assert "sensitive" not in str(proof)
    assert _criterion_proof(row={"verified_receipts": ["foreign"]})["evidence"] == []


def test_criterion_proof_immutable_dto_and_incomplete_phases():
    from dataclasses import FrozenInstanceError
    import pytest
    from tools.orchestration import plan_dag_bridge as bridge
    assert hasattr(bridge, "CriterionProof")
    proof = bridge.CriterionProof("M1", "met", ("proof.json",), "CERTIFIED", "pytest")
    assert proof.to_dict()["evidence"] == ["proof.json"]
    with pytest.raises(FrozenInstanceError):
        proof.reason = "altered"
    for green in ({"status": "CERTIFIED_GREEN"}, {"passed": True}, {"passed": True, "status": "CERTIFIED_GREEN", "exit_code": 1}):
        phases = {"green": green, "purple": {"passed": True}}
        assert _criterion_proof(row={"phases": phases})["verdict"] == "unverified"
    assert _criterion_proof(row={"phases": {"resume": None}})["verdict"] == "unverified"
    assert _criterion_proof(review_result=None)["verdict"] == "unverified"
    assert _criterion_proof(row={"node_id": " "})["verdict"] == "unverified"
    assert _criterion_proof(milestones_passed=0)["verdict"] == "unverified"
    assert _criterion_proof(row={"phases": {"resume": {"status": "RESUMED_VERIFIED"},
                                            "purple": {"status": "SKIPPED"}}})["verdict"] == "unverified"
    assert _criterion_proof(row={"phases": {"resume": {"status": []}}})["verdict"] == "unverified"
    assert _criterion_proof(row={"verified_receipts": [""]}, receipt_paths=("",))["verdict"] == "unverified"
    assert _criterion_proof(row={"verified_receipts": ["M1_green.json", "foreign"]})["verdict"] == "unverified"
    assert _criterion_proof(row={"test_cmd": 42})["verdict"] == "unverified"
    assert _criterion_proof(review_result={})["verdict"] == "unverified"
    assert _criterion_proof(passed=False)["verdict"] == "unverified"
    assert _criterion_proof(row={"passed": None})["verdict"] == "unverified"
    assert _criterion_proof(row={"phases": {"green": {"passed": True, "status": "CERTIFIED_GREEN"},
                                            "purple": {"passed": None}}})["verdict"] == "unverified"
