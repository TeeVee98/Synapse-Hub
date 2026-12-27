#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/core/test_gate_11_all_15_tiers.py — Verification of Gate 11 across all 15 Tiers
--------------------------------------------------------------------------------
Validates that Gate 11 verifies all 15 token reduction and intelligence tiers:
  - Tiers 1-10: Baseline Token Reduction Architecture
  - Tier 11: Repo Speculative Decoding & Prompt Lookup
  - Tier 12: Kolmogorov-Minimal Symbolic Micro-DSL
  - Tier 13: Logprob-Triggered Prefix Branching
  - Tier 14: Boundary Counterfactual Few-Shot Distiller
  - Tier 15: Neuro-Symbolic Constraint Offloading
"""

import json
import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tools.context.high_density_encoder import HighDensityEncoder
from tools.core.file_lock import FileLock
from tools.core.gates.base import LAST_GATE_METRICS
from tools.core.gates.gate_11_token_reduction import Gate11TokenReduction, gate_11_token_reduction
from tools.core.token_estimator import count_tokens, get_estimator_info
from tools.mcp.synapse_meta_mcp import SynapseMetaMCPServer


class TestGate11All15Tiers(unittest.TestCase):
    """Test Suite verifying Gate 11 checks all 15 Tiers with Core-6 behavioral assertions."""

    def setUp(self) -> None:
        self.repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    def test_gate_11_verifies_all_15_tiers(self) -> None:
        t0 = time.perf_counter()
        with patch.object(
            HighDensityEncoder,
            "encode_records_to_toon",
            wraps=HighDensityEncoder.encode_records_to_toon,
        ) as encode_spy:
            passed = gate_11_token_reduction(self.repo_root)
        elapsed = time.perf_counter() - t0
        self.assertTrue(passed, "Gate 11 must pass for all 15 tiers in Hub repo")
        latency_budget = 2.5 if os.name == "nt" else 1.0
        self.assertLess(
            elapsed,
            latency_budget,
            f"Gate 11 must execute in < {latency_budget:.1f}s, took {elapsed:.3f}s",
        )
        encode_spy.assert_any_call(
            [{"id": 1, "name": "alpha", "ok": True}, {"id": 2, "name": "beta", "ok": False}]
        )

        metrics = LAST_GATE_METRICS.get("gate_11_token_reduction", {})
        self.assertIs(metrics.get("passed"), True)
        self.assertEqual(metrics.get("status"), "PASS")
        self.assertEqual(metrics.get("score"), "15/15")
        self.assertEqual(metrics.get("checks_passed"), 15)
        self.assertEqual(metrics.get("total_checks"), 15)
        self.assertEqual(len(metrics.get("details", [])), 15)

        # Core-6 Production verification metadata
        self.assertIs(metrics.get("core_production_verified"), True)
        self.assertEqual(metrics.get("core_production_passed"), 6)
        self.assertEqual(metrics.get("core_production_total"), 6)
        self.assertEqual(
            metrics.get("tier_classification", {}).get("core_production"),
            [1, 2, 3, 4, 10, 15],
        )

        # Production-active vs Research-simulation separation metadata (ADR-0075 Tier 9 + ADR-0076 Tiers 8/13/14)
        self.assertEqual(metrics.get("gate_count"), 11)
        self.assertEqual(metrics.get("production_active_passed"), 13)
        self.assertEqual(metrics.get("production_active_total"), 13)
        self.assertEqual(
            metrics.get("tier_classification", {}).get("production_active"),
            [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 14, 15],
        )
        self.assertEqual(
            metrics.get("tier_classification", {}).get("supporting_production"),
            [5, 6, 7, 8, 9, 13, 14],
        )
        self.assertEqual(metrics.get("research_tiers_inventoried"), 2)
        self.assertEqual(metrics.get("research_simulation_inventoried"), 2)
        self.assertEqual(metrics.get("research_simulation_tiers"), [11, 12])
        self.assertEqual(LAST_GATE_METRICS.get("gate_11"), metrics)

        # Additive per-tier empirical telemetry (ADR-0075 / ADR-0076)
        telemetry = metrics.get("tier_telemetry", {})
        self.assertEqual(set(telemetry.keys()), {str(i) for i in range(1, 16)})
        for tid in ("8", "9", "13", "14"):
            self.assertIs(telemetry[tid]["wired_in_production"], True)
            self.assertEqual(telemetry[tid]["classification"], "supporting_production")
            self.assertIs(telemetry[tid]["probe_passed"], True)
        self.assertGreater(telemetry["8"]["net_savings_pct"], 0.0)
        self.assertGreater(telemetry["13"]["net_savings_pct"], 0.0)
        self.assertGreater(telemetry["14"]["before_tokens"], 0)
        self.assertEqual(telemetry["11"]["savings_bucket"], "latency_only_zero_token_savings")
        self.assertIs(telemetry["11"]["wired_in_production"], False)
        self.assertIs(telemetry["12"]["wired_in_production"], False)
        self.assertGreater(telemetry["3"]["net_savings_pct"], 50.0)
        self.assertGreater(telemetry["5"]["net_savings_pct"], 0.0)
        self.assertGreater(telemetry["7"]["net_savings_pct"], 50.0)

        # Unified estimator telemetry & direct disk schema compression measurement
        est_info = get_estimator_info()
        self.assertEqual(metrics.get("estimator_engine"), est_info["engine"])
        self.assertEqual(metrics.get("is_exact"), est_info["is_exact"])
        self.assertIs(metrics.get("provider_observed"), False)
        self.assertIs(metrics.get("estimator_info", {}).get("provider_observed"), False)
        self.assertGreater(metrics.get("schema_compression_pct", 0.0), 0.0)
        self.assertLess(metrics.get("schema_compression_pct", 999.0), 100.0)
        measured = metrics.get("schema_compression_measured", {})
        self.assertGreater(measured.get("full_tokens", 0), measured.get("min_tokens", 0))
        self.assertGreater(measured.get("min_tokens", 0), 0)
        self.assertGreater(measured.get("full_bytes", 0), measured.get("min_bytes", 0))
        expected_pct = round((1.0 - (measured["min_tokens"] / measured["full_tokens"])) * 100.0, 2)
        self.assertEqual(metrics.get("schema_compression_pct"), expected_pct)
        self.assertEqual(measured.get("compression_pct"), expected_pct)

        expected_tok = count_tokens(json.dumps(SynapseMetaMCPServer.TOOLS))
        details_text = " ".join(metrics.get("details", []))
        self.assertIn(f"({expected_tok} tok, disk compression {metrics.get('schema_compression_pct')}%)", details_text)

        # Check that Tiers 11 to 15 are explicitly reported in details
        self.assertIn("Tier 11: Repo Speculative Decoding", details_text)
        self.assertIn("Tier 12: Kolmogorov-Minimal Symbolic Micro-DSL", details_text)
        self.assertIn("Tier 13: Logprob-Triggered Prefix Branching", details_text)
        self.assertIn("Tier 14: Boundary Counterfactual Few-Shot Distiller", details_text)
        self.assertIn("Tier 15: Neuro-Symbolic Constraint Offloading", details_text)

    def test_gate_11_initializes_meta_tool_engine_once(self) -> None:
        from tools.runtime.meta_tool_engine import MetaToolEngine

        init_calls = 0
        orig_init = MetaToolEngine.__init__

        def _counting_init(self_obj, *args, **kwargs):
            nonlocal init_calls
            init_calls += 1
            return orig_init(self_obj, *args, **kwargs)

        with patch.object(MetaToolEngine, "__init__", _counting_init):
            passed = gate_11_token_reduction(self.repo_root)
        self.assertTrue(passed)
        self.assertEqual(init_calls, 1, "Gate 11 should construct MetaToolEngine only once via SynapseMetaMCPServer")

    def test_gate_11_class_interface(self) -> None:
        gate_obj = Gate11TokenReduction()
        self.assertEqual(gate_obj.gate_id, 11)
        res = gate_obj.run(self.repo_root)
        self.assertTrue(res)

    def test_gate_11_fails_when_tier_1_prefix_lint_fails(self) -> None:
        with patch("tools.lint.lint_cache_prefix.run_prefix_lint", return_value=(False, ["prefix broken"])):
            passed = gate_11_token_reduction(self.repo_root)
        self.assertFalse(passed)
        metrics = LAST_GATE_METRICS["gate_11_token_reduction"]
        self.assertEqual(metrics.get("status"), "FAIL")
        self.assertIs(metrics.get("core_production_verified"), False)
        self.assertEqual(len(metrics.get("details", [])), 15)
        self.assertEqual(metrics.get("core_production_passed"), 5)

    def test_gate_11_fails_when_tier_2_meta_tool_fails(self) -> None:
        with patch("tools.runtime.meta_tool_engine.MetaToolEngine._load_catalogs", lambda self_obj: setattr(self_obj, "schema_source", "tools_schema.json")):
            passed = gate_11_token_reduction(self.repo_root)
        self.assertFalse(passed)
        metrics = LAST_GATE_METRICS["gate_11_token_reduction"]
        self.assertEqual(metrics.get("status"), "FAIL")
        self.assertIs(metrics.get("core_production_verified"), False)
        self.assertEqual(len(metrics.get("details", [])), 15)
        expected_tok = count_tokens(json.dumps(SynapseMetaMCPServer.TOOLS))
        self.assertIn(f"tokens={expected_tok}", " ".join(metrics.get("details", [])))

        with patch("tools.runtime.meta_tool_engine.MetaToolEngine.search_tools", return_value="not-toon"):
            passed_toon = gate_11_token_reduction(self.repo_root)
        self.assertFalse(passed_toon)
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("status"), "FAIL")
        self.assertIs(LAST_GATE_METRICS["gate_11_token_reduction"].get("core_production_verified"), False)

        oversized_tools = [{"name": "x", "description": "d" * 2000}]
        with patch("tools.mcp.synapse_meta_mcp.SynapseMetaMCPServer.TOOLS", oversized_tools):
            passed_mcp = gate_11_token_reduction(self.repo_root)
        self.assertFalse(passed_mcp)
        self.assertIs(LAST_GATE_METRICS["gate_11_token_reduction"].get("core_production_verified"), False)

    def test_gate_11_fails_when_tier_3_ast_slicer_or_toon_fails(self) -> None:
        low_compression_stub = "class CachePrefixEnforcer:\n" + ("# pad\n" * 1500)
        with patch("tools.context.context_slicer.ASTSkeletonExtractor.extract_skeleton", return_value=low_compression_stub):
            passed = gate_11_token_reduction(self.repo_root)
        self.assertFalse(passed)
        metrics = LAST_GATE_METRICS["gate_11_token_reduction"]
        self.assertEqual(metrics.get("status"), "FAIL")
        self.assertIs(metrics.get("core_production_verified"), False)
        self.assertEqual(len(metrics.get("details", [])), 15)

        with patch("tools.context.high_density_encoder.HighDensityEncoder.decode_toon_to_records", return_value=[]):
            passed_toon = gate_11_token_reduction(self.repo_root)
        self.assertFalse(passed_toon)
        self.assertIs(LAST_GATE_METRICS["gate_11_token_reduction"].get("core_production_verified"), False)

    def test_gate_11_fails_when_tier_4_state_or_masking_fails(self) -> None:
        with patch("tools.core.project_state.export_stateless_working_block", return_value="x" * 1000):
            passed = gate_11_token_reduction(self.repo_root)
        self.assertFalse(passed)
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("status"), "FAIL")
        self.assertIs(LAST_GATE_METRICS["gate_11_token_reduction"].get("core_production_verified"), False)

        with patch(
            "tools.runtime.trajectory_compressor.TrajectoryCompressor.mask_tool_observation",
            return_value={"masked": False, "saved_tokens": 0, "log_file": None},
        ):
            passed_mask = gate_11_token_reduction(self.repo_root)
        self.assertFalse(passed_mask)
        self.assertIs(LAST_GATE_METRICS["gate_11_token_reduction"].get("core_production_verified"), False)

    def test_gate_11_fails_when_tier_10_macro_cache_fails(self) -> None:
        with patch(
            "tools.hub.macro_cache.MacroCacheEngine.execute_zero_token_repair",
            return_value={"repaired": False, "tokens_consumed": 5},
        ):
            passed = gate_11_token_reduction(self.repo_root)
        self.assertFalse(passed)
        metrics = LAST_GATE_METRICS["gate_11_token_reduction"]
        self.assertEqual(metrics.get("status"), "FAIL")
        self.assertIs(metrics.get("core_production_verified"), False)
        self.assertEqual(len(metrics.get("details", [])), 15)

    def test_gate_11_fails_when_tier_15_cycle_solver_fails(self) -> None:
        with patch(
            "tools.reasoning.neuro_symbolic_solver.DependencyCycleSolver.solve",
            return_value=SimpleNamespace(has_cycle=False),
        ):
            passed = gate_11_token_reduction(self.repo_root)
        self.assertFalse(passed)
        metrics = LAST_GATE_METRICS["gate_11_token_reduction"]
        self.assertEqual(metrics.get("status"), "FAIL")
        self.assertIs(metrics.get("core_production_verified"), False)
        self.assertEqual(len(metrics.get("details", [])), 15)
        self.assertEqual(metrics.get("core_production_passed"), 5)

        with patch(
            "tools.reasoning.neuro_symbolic_solver.DependencyCycleSolver.solve",
            return_value=SimpleNamespace(has_cycle=True),
        ):
            passed_acyclic = gate_11_token_reduction(self.repo_root)
        self.assertFalse(passed_acyclic)
        self.assertIs(LAST_GATE_METRICS["gate_11_token_reduction"].get("core_production_verified"), False)

    def test_gate_11_target_mode_boundary(self) -> None:
        passed = gate_11_token_reduction(self.repo_root, mode="TARGET")
        self.assertTrue(passed)
        metrics = LAST_GATE_METRICS.get("gate_11_token_reduction", {})
        self.assertIs(metrics.get("passed"), False)
        self.assertEqual(metrics.get("status"), "SKIPPED")
        self.assertEqual(metrics.get("checks_passed"), 0)
        self.assertEqual(metrics.get("total_checks"), 15)
        self.assertGreaterEqual(metrics.get("duration", -1), 0.0)
        self.assertLess(metrics.get("duration", 999.0), 1.0)

        with tempfile.TemporaryDirectory() as tmpdir:
            auto_passed = gate_11_token_reduction(tmpdir, mode="AUTO")
            self.assertTrue(auto_passed)
            self.assertEqual(LAST_GATE_METRICS.get("gate_11_token_reduction", {}).get("status"), "SKIPPED")

            from tools.core.gates.gate_09_collisions import gate_9_skill_collision

            self.assertTrue(gate_9_skill_collision(tmpdir, mode="TARGET"))
            self.assertEqual(LAST_GATE_METRICS["gate_9_skill_collision"]["status"], "SKIPPED")
            self.assertIs(LAST_GATE_METRICS["gate_9_skill_collision"]["passed"], False)

    def test_gate_11_schema_compression_missing_or_empty_boundary(self) -> None:
        orig_isfile = os.path.isfile

        def _hide_min_schema(p: str) -> bool:
            if p.endswith("tools_schema.min.json"):
                return False
            return orig_isfile(p)

        with patch("os.path.isfile", side_effect=_hide_min_schema):
            passed = gate_11_token_reduction(self.repo_root)
        self.assertTrue(passed)
        metrics = LAST_GATE_METRICS["gate_11_token_reduction"]
        self.assertEqual(metrics.get("schema_compression_pct"), 0.0)
        self.assertEqual(
            metrics.get("schema_compression_measured"),
            {
                "full_tokens": 0,
                "min_tokens": 0,
                "full_bytes": 0,
                "min_bytes": 0,
                "compression_pct": 0.0,
            },
        )

        import importlib
        g11_mod = importlib.import_module("tools.core.gates.gate_11_token_reduction")
        orig_count_tokens = g11_mod.count_tokens
        call_idx = 0

        def _zero_schema_count(text: str, *args, **kwargs) -> int:
            nonlocal call_idx
            call_idx += 1
            if call_idx == 1:
                return 247
            if call_idx in (2, 3):
                return 0
            return orig_count_tokens(text, *args, **kwargs)

        with patch.object(g11_mod, "count_tokens", side_effect=_zero_schema_count):
            passed_zero = gate_11_token_reduction(self.repo_root)
        self.assertTrue(passed_zero)
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("schema_compression_pct"), 0.0)

    def test_gate_11_fails_when_tier_5_6_7_or_9_probe_degrades(self) -> None:
        # Tier 5 zero telegraphic savings must FAIL
        with patch(
            "tools.reasoning.telegraphic_enforcer.TelegraphicEnforcer.purify_to_telegraphic",
            side_effect=lambda txt: (txt, 0),
        ):
            self.assertFalse(gate_11_token_reduction(self.repo_root))
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("status"), "FAIL")

        # Tier 6 zero round-trips saved must FAIL
        with patch(
            "tools.runtime.action_bundler.ActionBundler.execute_batch",
            return_value={"batch_size": 0, "completed": 0, "round_trips_saved": 0, "results": {}},
        ):
            self.assertFalse(gate_11_token_reduction(self.repo_root))
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("status"), "FAIL")

        # Tier 7 failed sandbox exit_code must FAIL
        with patch(
            "tools.runtime.codeact_engine.CodeActEngine.filter_in_memory",
            return_value={"stdout": "", "stderr": "boom", "exit_code": 1, "timed_out": False, "duration_ms": 1.0, "security_violation": False},
        ):
            self.assertFalse(gate_11_token_reduction(self.repo_root))
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("status"), "FAIL")

        # Tier 7 disabled firewall must FAIL
        with patch(
            "tools.runtime.codeact_engine.CodeActEngine.validate_code_safety",
            return_value=[],
        ):
            self.assertFalse(gate_11_token_reduction(self.repo_root))
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("status"), "FAIL")

        # Tier 9 broken mechanical thinking budget must FAIL
        with patch(
            "tools.reasoning.dynamic_budget_engine.DynamicBudgetEngine.resolve_budget",
            return_value={"task_type": "mechanical", "thinking_budget": 1024, "max_tokens": 256},
        ):
            self.assertFalse(gate_11_token_reduction(self.repo_root))
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("status"), "FAIL")

        # Tier 9 broken stream truncation must FAIL
        with patch(
            "tools.reasoning.dynamic_budget_engine.DynamicBudgetEngine.truncate_stream",
            return_value=("unchanged", False, 0),
        ):
            self.assertFalse(gate_11_token_reduction(self.repo_root))
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("status"), "FAIL")

    def test_gate_11_fails_when_tier_8_13_or_14_probe_degrades(self) -> None:
        # Tier 8 inactive / zero-savings comment compaction must FAIL
        with patch(
            "tools.context.ast_symbol_minifier.ASTSymbolMinifier.compact_comments_only",
            return_value={
                "activated": False,
                "compacted_code": "",
                "original_tokens": 100,
                "compacted_tokens": 100,
                "net_saved_tokens": 0,
                "saved_tokens": 0,
                "identifiers_preserved": False,
            },
        ):
            self.assertFalse(gate_11_token_reduction(self.repo_root))
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("status"), "FAIL")

        # Tier 13 failed escalation policy must FAIL
        from tools.reasoning.logprob_branching_engine import EscalationDecisionDTO

        bad_dec = EscalationDecisionDTO(
            resolved_model_id="fast-m",
            escalated=False,
            attempts=1,
            verifier_passed=False,
            total_tokens=100,
            estimated_cost_usd=0.01,
            baseline_flagship_cost_usd=0.01,
            cost_savings_pct=0.0,
            reason="broken",
        )
        with patch(
            "tools.reasoning.logprob_branching_engine.TestDrivenEscalationPolicy.execute_with_escalation",
            return_value=bad_dec,
        ):
            self.assertFalse(gate_11_token_reduction(self.repo_root))
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("status"), "FAIL")

        # Tier 14 returning empty on relevant failure or non-empty on unrelated error must FAIL
        with patch(
            "tools.context.counterfactual_distiller.CounterfactualDistiller.distill_for_failure",
            return_value=[],
        ):
            self.assertFalse(gate_11_token_reduction(self.repo_root))
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("status"), "FAIL")

        from tools.context.counterfactual_distiller import CURATED_PAIRS

        with patch(
            "tools.context.counterfactual_distiller.CounterfactualDistiller.distill_for_failure",
            return_value=[CURATED_PAIRS[0]],
        ):
            self.assertFalse(gate_11_token_reduction(self.repo_root))
        self.assertEqual(LAST_GATE_METRICS["gate_11_token_reduction"].get("status"), "FAIL")


if __name__ == "__main__":
    unittest.main()


def test_positive_tier_slice_function_boundaries():
    import ast
    from pathlib import Path

    source = Path(__file__).resolve().parents[2] / "tools/core/gates/gate_11_token_reduction.py"
    tree = ast.parse(source.read_text("utf8"))
    spans = {n.name: n.end_lineno - n.lineno + 1 for n in tree.body if isinstance(n, ast.FunctionDef)}
    for name in ["gate_11_token_reduction"]:
        assert spans[name] <= 100, (name, spans[name])


def test_tier_slice_positive_negative_boundary_cli_resilience(tmp_path):
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    samples = []
    # npm pack temporarily rewrites the live schema. Compare both modes on one disk snapshot.
    lock = root / ".synapse" / "runtime" / "cu_pack_stage.lock"
    with FileLock(str(lock), timeout=30.0, shared=True):
        for fast in (True, False):
            assert gate_11_token_reduction(str(root), mode="HUB", fast=fast) is True
            metrics = LAST_GATE_METRICS["gate_11"]
            assert metrics["score"] == "15/15"
            assert metrics["core_production_passed"] == 6
            assert metrics["production_active_passed"] == 13
            assert metrics["research_tiers_inventoried"] == 2
            assert metrics["provider_observed"] is False
            assert metrics["estimator_info"]["provider_observed"] is False
            assert metrics["schema_compression_pct"] > 0
            samples.append(metrics["details"])
    assert samples[0] == samples[1]
    for name, mode in [(root, "TARGET"), (tmp_path, "AUTO")]:
        assert gate_11_token_reduction(str(name), mode=mode) is True
        metric = LAST_GATE_METRICS["gate_11_token_reduction"]
        assert metric["status"] == "SKIPPED" and metric["passed"] is False
        assert (metric["checks_passed"], metric["total_checks"]) == (0, 15)
    (tmp_path / "tools").mkdir()
    assert gate_11_token_reduction(str(tmp_path)) is False
    failed = LAST_GATE_METRICS["gate_11"]
    assert failed["status"] == "FAIL"
    assert failed["schema_compression_pct"] == 0
    assert set(failed["schema_compression_measured"].values()) == {0}


def test_each_tier_failure_is_isolated():
    import builtins
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    modules = (
        "lint.lint_cache_prefix", "mcp.synapse_meta_mcp", "context.context_slicer",
        "core.project_state", "lint.output_diff_sentinel", "runtime.action_bundler",
        "runtime.codeact_engine", "context.ast_symbol_minifier", "reasoning.dynamic_budget_engine",
        "hub.macro_cache", "runtime.suffix_speculative_decoder", "context.symbolic_micro_dsl",
        "reasoning.logprob_branching_engine", "context.counterfactual_distiller", "reasoning.neuro_symbolic_solver",
    )
    real_import = builtins.__import__
    for tier, module in enumerate(modules, start=1):
        def reject(name, *args, **kwargs):
            if name == "tools." + module:
                raise ImportError("isolated tier failure")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", reject):
            passed = gate_11_token_reduction(str(root))
        metrics = LAST_GATE_METRICS["gate_11"]
        assert passed is (tier in (11, 12)), tier
        assert metrics["checks_passed"] == 14, metrics["details"]
        assert "isolated tier failure" in metrics["details"][tier - 1]


def test_tier_slice_prefix_diagnostics():
    from tools.core.gates.gate_11_token_reduction import _TokenReductionChecks

    checks = _TokenReductionChecks(".")
    with patch("tools.lint.lint_cache_prefix.run_prefix_lint", return_value=(False, ["changed"])):
        checks.check_prefix()
    with patch("tools.lint.lint_cache_prefix.run_prefix_lint", side_effect=OSError("broken")):
        checks.check_prefix()
    with patch("tools.lint.lint_cache_prefix.run_prefix_lint", return_value=(True, [])):
        checks.check_prefix()
    assert checks.details == [
        "Tier 1: Prefix violation: ['changed']",
        "Tier 1: Check failed with exception: broken",
        "Tier 1: KV-Cache Prefix Immutability VERIFIED",
    ]
    assert checks.checks_passed == checks.core_production_passed == checks.production_active_passed == 1
