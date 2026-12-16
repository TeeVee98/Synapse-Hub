#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for DoD Quality Gates Base Architecture and Models."""

import unittest
from tools.core.gates.base import BaseGate, GateResult
from tools.core.gates import ALL_GATES


class DummyPassingGate(BaseGate):
    gate_id = 99
    name = "Gate 99: Dummy Pass"
    key = "gate_99_dummy_pass"

    def run(self, repo_root: str, mode: str = "AUTO", **kwargs) -> bool:
        return True


class DummyFailingGate(BaseGate):
    gate_id = 98
    name = "Gate 98: Dummy Fail"
    key = "gate_98_dummy_fail"

    def run(self, repo_root: str, mode: str = "AUTO", **kwargs) -> bool:
        return False


class DummyCrashingGate(BaseGate):
    gate_id = 97
    name = "Gate 97: Dummy Crash"
    key = "gate_97_dummy_crash"

    def run(self, repo_root: str, mode: str = "AUTO", **kwargs) -> bool:
        raise RuntimeError("Gate execution exploded intentionally")


class TestGatesArchitecture(unittest.TestCase):
    """Verifies BaseGate abstractions and GateResult contract."""

    def test_gate_result_dataclass(self):
        res = GateResult(gate_id=1, name="Test Gate", passed=True)
        self.assertEqual(res.gate_id, 1)
        self.assertEqual(res.name, "Test Gate")
        self.assertTrue(res.passed)
        self.assertEqual(res.status, "PASS")
        self.assertEqual(res.errors, [])
        self.assertGreaterEqual(res.duration_sec, 0.0)

    def test_base_gate_execute_pass(self):
        gate = DummyPassingGate()
        res = gate.execute("/mock/repo", mode="HUB")
        self.assertIsInstance(res, GateResult)
        self.assertEqual(res.gate_id, 99)
        self.assertTrue(res.passed)
        self.assertEqual(res.status, "PASS")
        self.assertEqual(res.errors, [])

    def test_base_gate_execute_fail(self):
        gate = DummyFailingGate()
        res = gate.execute("/mock/repo", mode="HUB")
        self.assertIsInstance(res, GateResult)
        self.assertEqual(res.gate_id, 98)
        self.assertFalse(res.passed)
        self.assertEqual(res.status, "FAIL")
        self.assertTrue(len(res.errors) > 0)

    def test_base_gate_execute_crash_handled(self):
        gate = DummyCrashingGate()
        res = gate.execute("/mock/repo", mode="HUB")
        self.assertIsInstance(res, GateResult)
        self.assertEqual(res.gate_id, 97)
        self.assertFalse(res.passed)
        self.assertEqual(res.status, "FAIL")
        self.assertIn("Gate execution exploded intentionally", res.errors[0])

    def test_all_gates_registry(self):
        self.assertEqual(len(ALL_GATES), 11)
        gate_ids = [g.gate_id for g in ALL_GATES]
        self.assertEqual(gate_ids, list(range(1, 12)))
        keys = [g.key for g in ALL_GATES]
        self.assertEqual(len(set(keys)), 11)

    def test_gate_execution_context_and_verify_all_exports(self):
        from tools.core import verify_all
        from tools.core.gates.base import GateExecutionContext, PARALLEL_STATIC_GATE_KEYS

        ctx = GateExecutionContext(repo_root="/tmp/demo", mode="HUB", fast=True)
        self.assertEqual(ctx.repo_root, "/tmp/demo")
        self.assertEqual(ctx.mode, "HUB")
        self.assertTrue(ctx.fast)
        self.assertIn("Gate11TokenReduction", verify_all.__all__)
        self.assertTrue(hasattr(verify_all, "Gate11TokenReduction"))
        self.assertIn("gate_3_clean_pom", PARALLEL_STATIC_GATE_KEYS)
        self.assertNotIn("gate_7_infer_linter", PARALLEL_STATIC_GATE_KEYS)

    def test_get_scoped_git_files_includes_untracked_files(self):
        import os
        import subprocess
        import tempfile
        from tools.core.gates.base import get_scoped_git_files

        with tempfile.TemporaryDirectory() as tmpdir:
            subprocess.run(["git", "init"], cwd=tmpdir, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "qa@example.com"], cwd=tmpdir, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "QA"], cwd=tmpdir, check=True, capture_output=True)
            tracked = os.path.join(tmpdir, "tracked.py")
            with open(tracked, "w", encoding="utf-8") as fh:
                fh.write("x = 1\n")
            subprocess.run(["git", "add", "tracked.py"], cwd=tmpdir, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=tmpdir, check=True, capture_output=True)

            untracked = os.path.join(tmpdir, "brand_new.py")
            with open(untracked, "w", encoding="utf-8") as fh:
                fh.write("y = 2\n")

            scoped = get_scoped_git_files(tmpdir, staged_only=True, include_untracked=True)
            self.assertIsNotNone(scoped)
            self.assertIn("brand_new.py", scoped)

            scoped_without = get_scoped_git_files(tmpdir, staged_only=True, include_untracked=False)
            self.assertEqual(scoped_without, [])

    def test_run_all_gates_detailed_restores_tier_env_and_sets_non_blocking(self):
        import os
        import tempfile
        from unittest.mock import patch
        from tools.core import verify_all

        prev = os.environ.get("SYNAPSE_VERIFY_TIER")
        os.environ.pop("SYNAPSE_VERIFY_TIER", None)
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                def fake_eval(g_key, name, gate_fn, repo_root, effective_mode, gate_toggles, parallel, parallel_outputs, quiet):
                    if g_key == "gate_8_micro_mutator":
                        return True, "HEURISTIC_PASS"
                    return True, "PASS"

                with patch.object(verify_all, "verify_engine_preflight", return_value=True), \
                     patch.object(verify_all, "_run_hub_invariant_preflight", return_value=None), \
                     patch.object(verify_all, "run_tool_overlap_gate", return_value=(True, "")), \
                     patch.object(verify_all, "_evaluate_single_gate", side_effect=fake_eval):
                    rc, doc = verify_all.run_all_gates_detailed(
                        tmpdir, mode="HUB", tier="impact", output_format="json",
                        report_path=os.path.join(tmpdir, "report.json"),
                    )
                self.assertEqual(rc, 0)
                self.assertIsNone(os.environ.get("SYNAPSE_VERIFY_TIER"))
                g8 = next(g for g in doc["gates"] if "Gate 8" in g["name"])
                self.assertEqual(g8["status"], "HEURISTIC_PASS")
                self.assertFalse(g8["passed"])
                self.assertTrue(g8["non_blocking"])
        finally:
            if prev is not None:
                os.environ["SYNAPSE_VERIFY_TIER"] = prev
            else:
                os.environ.pop("SYNAPSE_VERIFY_TIER", None)


if __name__ == "__main__":
    unittest.main()
