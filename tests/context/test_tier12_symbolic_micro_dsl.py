#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/context/test_tier12_symbolic_micro_dsl.py — Test Suite for Tier 12 Symbolic Micro-DSL Compiler
--------------------------------------------------------------------------------------------
Enforces 4-Scenario Testing: Positive, Negative, Boundary, and CLI invocation.
"""

import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import unittest
from tools.context.symbolic_micro_dsl import MicroDSLCompiler, run_benchmark


class TestTier12SymbolicMicroDSL(unittest.TestCase):
    """Test Suite for Tier 12 Symbolic Micro-DSL Compiler."""

    # 1. Positive Scenario
    def test_positive_round_trip(self) -> None:
        natural = (
            "Please inspect the implementation in tests/auth/login.spec.ts around lines 1 to 30. "
            "Ensure that it strictly follows the Clean POM architecture and uses dynamic waiting "
            "without any static sleep or hardcoded timeouts. Run the verification test suite."
        )
        encoded = MicroDSLCompiler.encode(natural, target_files=["tests/auth/login.spec.ts:L1-30"])
        self.assertIn("CTX[tests/auth/login.spec.ts:L1-30]", encoded)
        self.assertIn("INV[CleanPOM,!sleep]", encoded)
        self.assertIn("ACT[TEST]", encoded)

        # Validation
        valid, errors = MicroDSLCompiler.validate(encoded)
        self.assertTrue(valid)
        self.assertEqual(errors, [])

        # Decoding
        decoded = MicroDSLCompiler.decode(encoded)
        self.assertTrue(decoded.valid)
        self.assertIn("tests/auth/login.spec.ts:L1-30", decoded.contexts)
        self.assertIn("CleanPOM", decoded.invariants)
        self.assertIn("!sleep", decoded.invariants)

        # Compression Metrics (unified BPE estimator provenance)
        from tools.core.token_estimator import count_tokens, get_estimator_info

        est = get_estimator_info()
        metrics = MicroDSLCompiler.calculate_compression(natural, encoded)
        self.assertEqual(metrics.est_natural_tokens, count_tokens(natural))
        self.assertEqual(metrics.est_dsl_tokens, count_tokens(encoded))
        self.assertEqual(metrics.estimator_engine, est["engine"])
        self.assertEqual(metrics.is_exact, est["is_exact"])
        self.assertEqual(metrics.measurement_kind, "offline_estimate")
        self.assertNotIn("BUDGET[", encoded)
        expected_pct = round(((metrics.est_natural_tokens - metrics.est_dsl_tokens) / metrics.est_natural_tokens) * 100, 1)
        self.assertEqual(metrics.token_reduction_pct, expected_pct)
        self.assertGreaterEqual(metrics.token_reduction_pct, 40.0)
        self.assertTrue(MicroDSLCompiler.should_compress_to_dsl(natural, encoded))

        # Direct dataclass default provenance check
        from tools.context.symbolic_micro_dsl import CompressionMetrics
        default_metrics = CompressionMetrics(10, 5, 50.0, 3, 2, 33.3, 1.0, 1.0)
        self.assertIs(default_metrics.is_exact, True)
        self.assertEqual(default_metrics.estimator_engine, "cl100k_base")
        self.assertEqual(default_metrics.measurement_kind, "offline_estimate")

        # Non-default budget or explicit include_budget=True emits BUDGET[...]
        with_budget = MicroDSLCompiler.encode(natural, max_tokens=512)
        self.assertIn("BUDGET[max=512,think=0]", with_budget)
        forced_budget = MicroDSLCompiler.encode(natural, include_budget=True)
        self.assertIn("BUDGET[max=1024,think=0]", forced_budget)

    def test_negative_short_prompt_blocked_by_breakeven_guard(self) -> None:
        short_prompt = "Lint tools/core/cli.py"
        dsl = MicroDSLCompiler.encode(short_prompt)
        self.assertFalse(MicroDSLCompiler.should_compress_to_dsl(short_prompt, dsl))
        self.assertFalse(MicroDSLCompiler.should_compress_to_dsl("", dsl))
        self.assertFalse(MicroDSLCompiler.should_compress_to_dsl("   ", dsl))
        self.assertFalse(MicroDSLCompiler.should_compress_to_dsl(short_prompt, ""))
        self.assertFalse(MicroDSLCompiler.should_compress_to_dsl(short_prompt, "   "))
        empty_metrics = MicroDSLCompiler.calculate_compression("", "")
        self.assertEqual(empty_metrics.token_reduction_pct, 0.0)

    def test_balanced_brackets_and_bare_directives(self) -> None:
        # Exact syntax from specification: nested types, pipe in actions, bare assignments
        dsl = "CTX[auth.ts:L12-45] | INV[!mutate(user_id), ret:Result<T,E>] | ACT[PATCH|TEST] | MAX_STEP=2"
        decoded = MicroDSLCompiler.decode(dsl)
        self.assertTrue(decoded.valid)
        self.assertEqual(decoded.contexts, ["auth.ts:L12-45"])
        self.assertEqual(decoded.invariants, ["!mutate(user_id)", "ret:Result<T,E>"])
        self.assertEqual(decoded.actions, ["PATCH", "TEST"])
        self.assertEqual(decoded.budget.get("max_steps"), 2)

    # 2. Negative Scenario
    def test_negative_invalid_dsl(self) -> None:
        invalid_dsl = "INVALID_SYNTAX_WITHOUT_BLOCKS"
        valid, errors = MicroDSLCompiler.validate(invalid_dsl)
        self.assertFalse(valid)
        self.assertGreater(len(errors), 0)

        # Malformed integer in budget
        malformed_budget = "CTX[a.py] | INV[CleanPOM] | BUDGET[max=invalid,think=zero]"
        decoded = MicroDSLCompiler.decode(malformed_budget)
        self.assertFalse(decoded.valid)
        self.assertTrue(any("Invalid integer" in err for err in decoded.errors))

    # 3. Boundary Scenario
    def test_boundary_empty_and_minimal(self) -> None:
        # Empty string
        decoded = MicroDSLCompiler.decode("")
        self.assertFalse(decoded.valid)
        self.assertIn("empty", decoded.errors[0].lower())

        # Whitespace
        decoded_ws = MicroDSLCompiler.decode("   \n\t  ")
        self.assertFalse(decoded_ws.valid)

        # Minimal encoding
        minimal_encoded = MicroDSLCompiler.encode("")
        self.assertIn("INV[CleanPOM]", minimal_encoded)
        self.assertIn("ACT[VERIFY]", minimal_encoded)

        # Entropy computation on empty
        entropy = MicroDSLCompiler._compute_entropy("")
        self.assertEqual(entropy, 0.0)

    # 4. CLI & Gate Scenario
    def test_cli_and_gate_execution(self) -> None:
        bench = run_benchmark()
        self.assertEqual(bench["status"], "PASS")

        # Subprocess CLI run
        proc = run_cli_inprocess(
            [sys.executable, "tools/context/symbolic_micro_dsl.py", "--benchmark", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["status"], "PASS")

        # Subprocess Gate run
        gate_proc = run_cli_inprocess(
            [sys.executable, "tools/context/symbolic_micro_dsl.py", "--gate"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("[PASS]", gate_proc.stdout)


if __name__ == "__main__":
    unittest.main()
