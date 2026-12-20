#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/reasoning/test_tier13_logprob_branching.py — Test Suite for Tier 13 Logprob Prefix Branching
----------------------------------------------------------------------------------------
Enforces 4-Scenario Testing: Positive, Negative, Boundary, and CLI invocation.
"""

import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import unittest
from tools.reasoning.logprob_branching_engine import (
    LogprobStreamAnalyzer,
    PrefixBranchingEngine,
    run_benchmark,
)


class TestTier13LogprobBranching(unittest.TestCase):
    """Test Suite for Tier 13 Logprob-Triggered Prefix Branching Engine."""

    def setUp(self) -> None:
        self.engine = PrefixBranchingEngine(threshold=0.60, default_branches=3)

    # 1. Positive Scenario
    def test_positive_bifurcation_and_branching(self) -> None:
        prefix_stream = [
            ("def ", -0.01),
            ("login", -0.02),
            ("(", -0.01),
            ("username", -0.01),
            ("):\n", -0.01),
            ("    if not username:\n", -0.02),
            ("        return False\n", -0.01),
            ("    # critical auth\n", -0.05),
            ("    return ", -0.80),  # Logprob -0.80 -> conf ~0.449 < 0.60
        ]
        branches = [
            [("validate_credentials(username)\n", -0.10)],
            [("check_db_direct(username)\n", -0.30)],
            [("True\n", -0.50)],
        ]
        decision = self.engine.execute_prefix_branching(prefix_stream, branches)
        self.assertEqual(decision.bifurcation_token_index, 8)
        self.assertEqual(decision.bifurcation_token, "    return ")
        self.assertLess(decision.bifurcation_confidence, 0.60)
        self.assertGreater(decision.token_savings_pct, 30.0)
        self.assertEqual(decision.selected_branch_id, 0)
        self.assertIn("validate_credentials", decision.winning_text)

    def test_top_k_distribution_shannon_entropy(self) -> None:
        analyzer = LogprobStreamAnalyzer(uncertainty_threshold=0.60, entropy_threshold=1.0)
        # Token with high distribution spread across 3 options (high entropy)
        token_with_distribution = [
            ("branch", -0.70, {"branch_a": -0.70, "branch_b": -0.80, "branch_c": -1.20})
        ]
        analyzed = analyzer.analyze_stream(token_with_distribution)
        self.assertEqual(len(analyzed), 1)
        self.assertGreater(analyzed[0].entropy, 1.0)
        self.assertTrue(analyzed[0].is_uncertain)

    # 2. Negative Scenario
    def test_negative_all_high_confidence(self) -> None:
        # All tokens are above threshold: zero branching needed
        high_conf_stream = [
            ("print", -0.01),
            ("('hello')", -0.01),
        ]
        decision = self.engine.execute_prefix_branching(high_conf_stream, [])
        self.assertEqual(decision.bifurcation_token_index, -1)
        self.assertEqual(decision.branches_forked, 1)
        self.assertEqual(decision.token_savings_pct, 0.0)
        self.assertEqual(decision.winning_text, "print('hello')")

    # 3. Boundary Scenario
    def test_boundary_empty_and_extreme(self) -> None:
        # Empty stream
        analyzer = LogprobStreamAnalyzer(uncertainty_threshold=0.60)
        self.assertEqual(analyzer.analyze_stream([]), [])
        self.assertIsNone(analyzer.find_first_bifurcation([]))

        # Extreme logprobs (e.g. -99.0 or 0.0)
        extreme_stream = [("a", 0.0), ("b", -99.0)]
        analyzed = analyzer.analyze_stream(extreme_stream)
        self.assertAlmostEqual(analyzed[0].confidence, 1.0, places=3)
        self.assertAlmostEqual(analyzed[1].confidence, 0.0, places=3)
        self.assertTrue(analyzed[1].is_uncertain)

    # 4. CLI & Gate Scenario
    def test_cli_and_gate_execution(self) -> None:
        bench = run_benchmark()
        self.assertEqual(bench["status"], "PASS")

        # Subprocess CLI run
        proc = run_cli_inprocess(
            [sys.executable, "tools/reasoning/logprob_branching_engine.py", "--benchmark", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["status"], "PASS")

        # Subprocess Gate run
        gate_proc = run_cli_inprocess(
            [sys.executable, "tools/reasoning/logprob_branching_engine.py", "--gate"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("[PASS]", gate_proc.stdout)

    # 5. Wave 2 M4: TestDrivenEscalationPolicy (4-Scenario Battery)
    def test_escalation_policy_fast_pass_and_escalate_on_fail(self) -> None:
        from tools.reasoning import logprob_branching_engine as lbe

        self.assertTrue(hasattr(lbe, "EscalationTierDTO"))
        self.assertTrue(hasattr(lbe, "EscalationDecisionDTO"))
        self.assertTrue(hasattr(lbe, "TestDrivenEscalationPolicy"))
        EscalationTierDTO = lbe.EscalationTierDTO
        EscalationDecisionDTO = lbe.EscalationDecisionDTO
        TestDrivenEscalationPolicy = lbe.TestDrivenEscalationPolicy

        chain = [
            EscalationTierDTO("fast_explorer", "fast-m", input_per_m=0.10, output_per_m=0.40),
            EscalationTierDTO("deep_architect", "flagship-m", input_per_m=3.00, output_per_m=15.00),
        ]

        # Positive: fast tier passes verifier -> 1 attempt, no escalation, > 50% cost savings
        calls = []

        def invoker_pass(model_id: str):
            calls.append(model_id)
            return ("ok-patch", 1000, 500)

        d_pass = TestDrivenEscalationPolicy.execute_with_escalation(
            invoker=invoker_pass,
            verifier=lambda text: text == "ok-patch",
            chain=chain,
        )
        self.assertIsInstance(d_pass, EscalationDecisionDTO)
        self.assertEqual(calls, ["fast-m"])
        self.assertEqual(d_pass.resolved_model_id, "fast-m")
        self.assertFalse(d_pass.escalated)
        self.assertEqual(d_pass.attempts, 1)
        self.assertTrue(d_pass.verifier_passed)
        self.assertEqual(d_pass.total_tokens, 1500)
        self.assertAlmostEqual(d_pass.estimated_cost_usd, 0.0003, places=6)
        self.assertAlmostEqual(d_pass.baseline_flagship_cost_usd, 0.0105, places=6)
        self.assertAlmostEqual(d_pass.cost_savings_pct, 97.14, places=2)
        self.assertGreater(d_pass.cost_savings_pct, 50.0)
        self.assertLess(d_pass.estimated_cost_usd, d_pass.baseline_flagship_cost_usd)
        self.assertEqual(d_pass.reason, "resolved_on_initial_tier")

        # DTO immutability (frozen=True)
        from dataclasses import FrozenInstanceError

        with self.assertRaises(FrozenInstanceError):
            chain[0].model_id = "mutated"  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            d_pass.attempts = 99  # type: ignore[misc]

        # Positive: fast tier fails -> escalates once to flagship, honest negative savings reported
        calls2 = []

        def invoker_escalate(model_id: str):
            calls2.append(model_id)
            return ("good-patch" if model_id == "flagship-m" else "bad-patch", 1000, 500)

        d_esc = TestDrivenEscalationPolicy.execute_with_escalation(
            invoker=invoker_escalate,
            verifier=lambda text: text == "good-patch",
            chain=chain,
        )
        self.assertEqual(calls2, ["fast-m", "flagship-m"])
        self.assertEqual(d_esc.resolved_model_id, "flagship-m")
        self.assertTrue(d_esc.escalated)
        self.assertEqual(d_esc.attempts, 2)
        self.assertTrue(d_esc.verifier_passed)
        self.assertEqual(d_esc.total_tokens, 3000)
        self.assertLess(d_esc.cost_savings_pct, 0.0)
        self.assertEqual(d_esc.reason, "escalated_after_verifier_failure")

        # Registry resolution returns ordered [fast/workhorse, flagship] for gemini
        gem_chain = TestDrivenEscalationPolicy.resolve_escalation_chain(preferred_provider="gemini")
        self.assertGreaterEqual(len(gem_chain), 2)
        self.assertLessEqual(
            gem_chain[0].input_per_m + gem_chain[0].output_per_m,
            gem_chain[-1].input_per_m + gem_chain[-1].output_per_m,
        )
        self.assertNotEqual(gem_chain[0].model_id, gem_chain[-1].model_id)

        # Default resolution without preferred_provider also works
        default_chain = TestDrivenEscalationPolicy.resolve_escalation_chain()
        self.assertGreaterEqual(len(default_chain), 2)

        # Fallback, price ranking, and dedup via controlled ModelRegistry stub
        from types import SimpleNamespace
        from unittest.mock import patch

        class _StubRegistry:
            def list_models(self, provider=None, tier=None):
                from tools.core.model_registry import CapabilityTier

                if provider is not None:
                    return []
                if tier == CapabilityTier.FAST_EXPLORER:
                    return [
                        SimpleNamespace(model_id="cheap", capability_tier=tier, input_per_m=0.5, output_per_m=0.5, rank=2),
                        SimpleNamespace(model_id="pricey_out", capability_tier=tier, input_per_m=0.1, output_per_m=5.0, rank=1),
                    ]
                if tier == CapabilityTier.DEEP_ARCHITECT:
                    return [
                        SimpleNamespace(model_id="cheap", capability_tier=tier, input_per_m=0.5, output_per_m=0.5, rank=2),
                        SimpleNamespace(model_id="flagship_hi", capability_tier=tier, input_per_m=1.0, output_per_m=10.0, rank=1),
                    ]
                return []

        with patch("tools.core.model_registry.ModelRegistry", _StubRegistry):
            stub_chain = TestDrivenEscalationPolicy.resolve_escalation_chain(preferred_provider="gemini")
        self.assertEqual([t.model_id for t in stub_chain], ["cheap", "flagship_hi"])

        # Same-id dedup when flagship list contains only the cheapest model
        class _DupRegistry:
            def list_models(self, provider=None, tier=None):
                from tools.core.model_registry import CapabilityTier

                spec = SimpleNamespace(model_id="only", capability_tier=tier, input_per_m=1.0, output_per_m=2.0, rank=1)
                if tier in (CapabilityTier.FAST_EXPLORER, CapabilityTier.DEEP_ARCHITECT):
                    return [spec]
                return []

        with patch("tools.core.model_registry.ModelRegistry", _DupRegistry):
            dedup_chain = TestDrivenEscalationPolicy.resolve_escalation_chain()
        self.assertEqual([t.model_id for t in dedup_chain], ["only"])

    def test_escalation_policy_negative_and_boundaries(self) -> None:
        from tools.reasoning import logprob_branching_engine as lbe

        self.assertTrue(hasattr(lbe, "EscalationTierDTO"))
        self.assertTrue(hasattr(lbe, "TestDrivenEscalationPolicy"))
        EscalationTierDTO = lbe.EscalationTierDTO
        TestDrivenEscalationPolicy = lbe.TestDrivenEscalationPolicy

        chain = [
            EscalationTierDTO("fast_explorer", "fast-m", input_per_m=0.10, output_per_m=0.40),
            EscalationTierDTO("deep_architect", "flagship-m", input_per_m=3.00, output_per_m=15.00),
        ]

        # Negative: both fail -> verifier_passed=False, attempts=2
        d_both_fail = TestDrivenEscalationPolicy.execute_with_escalation(
            invoker=lambda _m: ("broken", 200, 100),
            verifier=lambda _t: False,
            chain=chain,
            max_escalations=1,
        )
        self.assertFalse(d_both_fail.verifier_passed)
        self.assertTrue(d_both_fail.escalated)
        self.assertEqual(d_both_fail.attempts, 2)
        self.assertEqual(d_both_fail.resolved_model_id, "flagship-m")
        self.assertEqual(d_both_fail.reason, "exhausted_escalation_chain")

        # Negative: max_escalations=0 stops after 1 attempt
        d_no_esc = TestDrivenEscalationPolicy.execute_with_escalation(
            invoker=lambda _m: ("broken", 200, 100),
            verifier=lambda _t: False,
            chain=chain,
            max_escalations=0,
        )
        self.assertFalse(d_no_esc.verifier_passed)
        self.assertFalse(d_no_esc.escalated)
        self.assertEqual(d_no_esc.attempts, 1)
        self.assertEqual(d_no_esc.resolved_model_id, "fast-m")
        self.assertEqual(d_no_esc.reason, "verifier_failed_no_escalation")

        # Boundary: empty chain raises ValueError
        with self.assertRaises(ValueError):
            TestDrivenEscalationPolicy.execute_with_escalation(
                invoker=lambda _m: ("x", 10, 10),
                verifier=lambda _t: True,
                chain=[],
            )

        # Boundary: max_escalations exceeding chain length clamps cleanly to len(chain) - 1
        d_clamped = TestDrivenEscalationPolicy.execute_with_escalation(
            invoker=lambda _m: ("broken", 200, 100),
            verifier=lambda _t: False,
            chain=chain,
            max_escalations=5,
        )
        self.assertEqual(d_clamped.attempts, 2)
        self.assertTrue(d_clamped.escalated)
        self.assertFalse(d_clamped.verifier_passed)

        # Boundary: single-element chain and zero tokens -> cost_savings_pct == 0.0
        single = [EscalationTierDTO("deep_architect", "only-m", input_per_m=2.0, output_per_m=8.0)]
        d_zero = TestDrivenEscalationPolicy.execute_with_escalation(
            invoker=lambda _m: ("ok", 0, 0),
            verifier=lambda _t: True,
            chain=single,
            max_escalations=3,
        )
        self.assertEqual(d_zero.attempts, 1)
        self.assertEqual(d_zero.total_tokens, 0)
        self.assertEqual(d_zero.cost_savings_pct, 0.0)
        self.assertEqual(d_zero.estimated_cost_usd, 0.0)
        self.assertEqual(d_zero.baseline_flagship_cost_usd, 0.0)

        # Boundary: negative tokens clamped to 0
        self.assertEqual(TestDrivenEscalationPolicy._estimate_cost(single[0], -50, -10), 0.0)


if __name__ == "__main__":
    unittest.main()
