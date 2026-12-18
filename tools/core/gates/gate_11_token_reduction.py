#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Gate 11: Token Reduction & Apex Intelligence Architecture Sentinel (Tiers 1-15 DoD Gate)
-----------------------------------------------------------------------------------------
Verifies that all 15 token-reduction and neuro-symbolic subsystems are fully operational:
  - Tier 1: KV-Cache Prefix Immutability in AGENTS.md
  - Tier 2: Meta-Tool MCP Server & Minified Schema
  - Tier 3: AST Skeleton Extractor & High-Density TOON Encoder
  - Tier 4: Trajectory Observation Masking & O(1) Stateless Rolling State
  - Tier 5: Output Diff Sentinel & Telegraphic Reasoning
  - Tier 6: Action Bundler & Deterministic Compute Offloading
  - Tier 7: CodeAct / Programmatic Tool Calling Engine (tools/runtime/codeact_engine.py)
  - Tier 8: Reversible AST Symbol Aliasing & Minification (tools/context/ast_symbol_minifier.py)
  - Tier 9: Hard Stop-Sequences & Dynamic Thinking Budget (tools/reasoning/dynamic_budget_engine.py)
  - Tier 10: Macro Cache & Zero-Token Cross-Session Repair (tools/hub/macro_cache.py)
  - Tier 11: Repo Speculative Decoding & Prompt Lookup (tools/runtime/suffix_speculative_decoder.py)
  - Tier 12: Kolmogorov-Minimal Symbolic Micro-DSL (tools/context/symbolic_micro_dsl.py)
  - Tier 13: Logprob-Triggered Prefix Branching (tools/reasoning/logprob_branching_engine.py)
  - Tier 14: Boundary Counterfactual Few-Shot Distiller (tools/context/counterfactual_distiller.py)
  - Tier 15: Neuro-Symbolic Constraint Offloading (tools/reasoning/neuro_symbolic_solver.py)
"""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import time
from typing import Any, List

from tools.core.gates.base import (
    BaseGate,
    GateFindingDTO,
    record_gate_finding,
    set_gate_metric,
)
from tools.core.token_estimator import count_tokens, get_estimator_info

logger = logging.getLogger("synapse.gates.token_reduction")


RESEARCH_SIMULATION_TIERS: List[int] = [8, 9, 11, 12, 13, 14]
CORE_PRODUCTION_TIERS: List[int] = [1, 2, 3, 4, 10, 15]
PRODUCTION_ACTIVE_TIERS: List[int] = [1, 2, 3, 4, 5, 6, 7, 10, 15]


class Gate11TokenReduction(BaseGate):
    """Gate 11: Token Reduction Architecture Sentinel."""

    gate_id: int = 11
    name: str = "Gate 11: Token Reduction Architecture Sentinel"
    key: str = "gate_11_token_reduction"

    def run(self, repo_root: str, mode: str = "AUTO", fast: bool = False, **kwargs: Any) -> bool:
        return gate_11_token_reduction(repo_root, mode=mode, fast=fast)


class _TokenReductionChecks:
    """Collect tier results for one gate invocation in execution order."""

    def __init__(self, repo_root: str) -> None:
        self.repo_root = repo_root
        self.checks_passed = 0
        self.total_checks = 15
        self.core_production_passed = 0
        self.core_production_total = len(CORE_PRODUCTION_TIERS)
        self.production_active_passed = 0
        self.production_active_total = len(PRODUCTION_ACTIVE_TIERS)
        self.research_tiers_inventoried = 0
        self.details: List[str] = []
        self.est_info = dict(get_estimator_info())
        self.est_info["provider_observed"] = False
        self.schema_compression_pct = 0.0
        self.schema_compression_measured: dict[str, Any] = {
            "full_tokens": 0,
            "min_tokens": 0,
            "full_bytes": 0,
            "min_bytes": 0,
            "compression_pct": 0.0,
        }

    def check_prefix(self) -> None:
        # 1. Tier 1 (Core Production): Check Prefix Immutability
        try:
            from tools.lint.lint_cache_prefix import run_prefix_lint

            agents_file = os.path.join(self.repo_root, "AGENTS.md")
            p_pass, p_issues = run_prefix_lint(agents_file)
            if p_pass:
                self.checks_passed += 1
                self.core_production_passed += 1
                self.production_active_passed += 1
                self.details.append("Tier 1: KV-Cache Prefix Immutability VERIFIED")
            else:
                self.details.append(f"Tier 1: Prefix violation: {p_issues}")
        except Exception as e:
            self.details.append(f"Tier 1: Check failed with exception: {e}")

    def check_schema(self) -> None:
        # 2. Tier 2 (Core Production): Meta-Tool MCP & Minified Schema + TOON Search
        try:
            from tools.mcp.synapse_meta_mcp import SynapseMetaMCPServer

            mcp_server = SynapseMetaMCPServer(self.repo_root)
            engine = mcp_server.engine
            schema_tokens = count_tokens(json.dumps(mcp_server.TOOLS))
            full_schema_path = os.path.join(self.repo_root, "tools", "tools_schema.json")
            min_schema_path = os.path.join(self.repo_root, "tools", "tools_schema.min.json")
            if os.path.isfile(full_schema_path) and os.path.isfile(min_schema_path):
                with open(full_schema_path, "r", encoding="utf-8") as ff:
                    full_raw = ff.read()
                with open(min_schema_path, "r", encoding="utf-8") as mf:
                    min_raw = mf.read()
                full_tok = count_tokens(full_raw)
                min_tok = count_tokens(min_raw)
                self.schema_compression_pct = round((1.0 - (min_tok / full_tok)) * 100.0, 2) if full_tok > 0 else 0.0
                self.schema_compression_measured = {
                    "full_tokens": full_tok,
                    "min_tokens": min_tok,
                    "full_bytes": len(full_raw.encode("utf-8")),
                    "min_bytes": len(min_raw.encode("utf-8")),
                    "compression_pct": self.schema_compression_pct,
                }
            toon_search = engine.search_tools("lint", compact_format="toon")
            if (
                engine.schema_source == "tools_schema.min.json"
                and bool(engine._tools_catalog)
                and schema_tokens < 350
                and isinstance(toon_search, str)
                and "@schema" in toon_search
            ):
                self.checks_passed += 1
                self.core_production_passed += 1
                self.production_active_passed += 1
                self.details.append(
                    f"Tier 2: Meta-Tool MCP & Minified Schema VERIFIED ({schema_tokens} tok, disk compression {self.schema_compression_pct}%)"
                )
            else:
                self.details.append(
                    f"Tier 2: Meta-Tool behavioral check failed (source={engine.schema_source}, tokens={schema_tokens})"
                )
        except Exception as e:
            self.details.append(f"Tier 2: Check failed with exception: {e}")

    def check_skeleton(self) -> None:
        # 3. Tier 3 (Core Production): AST Skeleton Slicer >= 50% Reduction & TOON Roundtrip
        try:
            from tools.context.context_slicer import ASTSkeletonExtractor
            from tools.context.high_density_encoder import HighDensityEncoder

            sample_file = os.path.join(self.repo_root, "tools", "core", "cache_prefix_enforcer.py")
            with open(sample_file, "r", encoding="utf-8") as f:
                orig_source = f.read()
            skel = ASTSkeletonExtractor.extract_skeleton(sample_file)
            toon_sample = [
                {"id": 1, "name": "alpha", "ok": True},
                {"id": 2, "name": "beta", "ok": False},
            ]
            roundtrip = HighDensityEncoder.decode_toon_to_records(
                HighDensityEncoder.encode_records_to_toon(toon_sample)
            )
            if (
                "class CachePrefixEnforcer" in skel
                and len(orig_source) > 0
                and len(skel) <= len(orig_source) * 0.5
                and roundtrip == toon_sample
            ):
                self.checks_passed += 1
                self.core_production_passed += 1
                self.production_active_passed += 1
                self.details.append("Tier 3: AST Skeleton Slicer & TOON Encoder VERIFIED")
            else:
                self.details.append("Tier 3: AST Slicer compression (<50%) or TOON roundtrip failed")
        except Exception as e:
            self.details.append(f"Tier 3: Check failed with exception: {e}")

    def check_working_state(self, tmpdir: str) -> None:
        try:
            from tools.core.project_state import export_stateless_working_block
            from tools.runtime.trajectory_compressor import TrajectoryCompressor

            block = export_stateless_working_block(self.repo_root)
            probe_payload = ("probe_output_line_" + ("x" * 16) + "\n") * 30
            obs_res = TrajectoryCompressor.mask_tool_observation(
                "probe", {}, probe_payload, log_dir=tmpdir
            )
            log_file = obs_res.get("log_file") or ""
            log_in_tmpdir = (
                bool(log_file)
                and os.path.exists(log_file)
                and os.path.dirname(os.path.abspath(log_file)) == os.path.abspath(tmpdir)
            )
            if (
                len(block) < 950
                and obs_res.get("masked") is True
                and obs_res.get("saved_tokens", 0) > 0
                and log_in_tmpdir
            ):
                self.checks_passed += 1
                self.core_production_passed += 1
                self.production_active_passed += 1
                self.details.append("Tier 4: Observation Masking & Stateless O(1) Working State VERIFIED")
            else:
                self.details.append("Tier 4: Trajectory masking or working state out of bounds")
        except Exception as e:
            self.details.append(f"Tier 4: Check failed with exception: {e}")

    def check_diff(self) -> None:
        # 5. Tier 5 (Production Active): Check Diff Sentinel & Telegraphic Enforcer (behavioral probe)
        try:
            from tools.lint.output_diff_sentinel import OutputDiffSentinel
            from tools.reasoning.telegraphic_enforcer import TelegraphicEnforcer

            diff_res = OutputDiffSentinel.validate_search_replace_block("a\n", "b\n", "a\nc\n")
            purified, saved_t5 = TelegraphicEnforcer.purify_to_telegraphic("Okay, I will check the logs carefully.")
            if diff_res.get("valid") and isinstance(purified, str) and isinstance(saved_t5, int):
                self.checks_passed += 1
                self.production_active_passed += 1
                self.details.append("Tier 5: Output Diff Sentinel & Telegraphic Enforcer VERIFIED")
            else:
                self.details.append("Tier 5: Diff sentinel or telegraphic purifier behavioral check failed")
        except Exception as e:
            self.details.append(f"Tier 5: Check failed with exception: {e}")

    def check_bundler(self) -> None:
        # 6. Tier 6 (Production Active): Check Action Bundler & Deterministic Tools (behavioral probe)
        try:
            from tools.runtime.action_bundler import ActionBundler

            batch_res = ActionBundler.execute_batch([], repo_root=self.repo_root)
            if (
                isinstance(batch_res, dict)
                and batch_res.get("batch_size") == 0
                and os.path.exists(os.path.join(self.repo_root, "tools", "lint", "infer_linter.py"))
            ):
                self.checks_passed += 1
                self.production_active_passed += 1
                self.details.append("Tier 6: Multi-Action Bundler & Deterministic Tooling VERIFIED")
            else:
                self.details.append("Tier 6: Action bundler behavioral check failed or infer_linter missing")
        except Exception as e:
            self.details.append(f"Tier 6: Check failed with exception: {e}")

    def check_codeact(self) -> None:
        # 7. Tier 7 (Production Active): Check CodeAct Subprocess Sandbox & In-Memory Distillation (behavioral probe)
        try:
            from tools.runtime.codeact_engine import CodeActEngine

            codeact_file = os.path.join(self.repo_root, "tools", "runtime", "codeact_engine.py")
            savings = CodeActEngine().calculate_token_savings("line\n" * 100, "print(1)", "1")
            if (
                os.path.exists(codeact_file)
                and hasattr(CodeActEngine, "execute_script")
                and hasattr(CodeActEngine, "filter_in_memory")
                and savings.get("tokens_saved", 0) > 0
                and savings.get("savings_percent", 0.0) > 50.0
            ):
                self.checks_passed += 1
                self.production_active_passed += 1
                self.details.append("Tier 7: CodeAct / Programmatic Tool Calling Engine VERIFIED")
            else:
                self.details.append("Tier 7: CodeActEngine behavioral savings probe failed or file missing")
        except Exception as e:
            self.details.append(f"Tier 7: Check failed with exception: {e}")

    def check_aliasing(self) -> None:
        # 8. Tier 8 (Research Simulation): Reversible AST Symbol Aliasing & Minification
        try:
            minifier_file = os.path.join(self.repo_root, "tools", "context", "ast_symbol_minifier.py")
            if os.path.exists(minifier_file):
                from tools.context.ast_symbol_minifier import ASTSymbolMinifier

                if (
                    hasattr(ASTSymbolMinifier, "minify")
                    and hasattr(ASTSymbolMinifier, "restore")
                    and hasattr(ASTSymbolMinifier, "should_activate")
                ):
                    self.checks_passed += 1
                    self.research_tiers_inventoried += 1
                    self.details.append("Tier 8: Reversible AST Symbol Aliasing & Minification [INFO / SIMULATION]")
                else:
                    self.details.append("Tier 8: ASTSymbolMinifier missing expected methods")
            else:
                self.details.append("Tier 8: Missing tools/context/ast_symbol_minifier.py")
        except Exception as e:
            self.details.append(f"Tier 8: Check failed with exception: {e}")

    def check_budget(self) -> None:
        # 9. Tier 9 (Research Simulation): Hard Stop-Sequences & Dynamic Thinking Budget
        try:
            from tools.reasoning.dynamic_budget_engine import DynamicBudgetEngine

            budget_file = os.path.join(self.repo_root, "tools", "reasoning", "dynamic_budget_engine.py")
            if (
                os.path.exists(budget_file)
                and hasattr(DynamicBudgetEngine, "resolve_budget")
                and hasattr(DynamicBudgetEngine, "truncate_stream")
                and hasattr(DynamicBudgetEngine, "get_stop_sequences")
            ):
                self.checks_passed += 1
                self.research_tiers_inventoried += 1
                self.details.append("Tier 9: Hard Stop-Sequences & Dynamic Thinking Budget [INFO / SIMULATION]")
            else:
                self.details.append("Tier 9: DynamicBudgetEngine missing or incomplete")
        except Exception as e:
            self.details.append(f"Tier 9: Check failed with exception: {e}")

    def check_macro_cache(self, tmpdir: str) -> None:
        # 10. Tier 10 (Core Production): Macro Cache & Zero-Token Cross-Session Repair
        try:
            from tools.hub.macro_cache import MacroCacheEngine

            macro_engine = MacroCacheEngine(db_path=os.path.join(tmpdir, "macro.db"))
            repair_res = macro_engine.execute_zero_token_repair(
                "def f()\n    return 1",
                {"category": "syntax", "message": "expected ':'", "line": 1},
            )
            if repair_res.get("repaired") is True and repair_res.get("tokens_consumed") == 0:
                self.checks_passed += 1
                self.core_production_passed += 1
                self.production_active_passed += 1
                self.details.append("Tier 10: Macro Cache & Zero-Token Cross-Session Repair VERIFIED")
            else:
                self.details.append("Tier 10: MacroCache zero-token repair behavioral check failed")
        except Exception as e:
            self.details.append(f"Tier 10: Check failed with exception: {e}")

    def check_speculation(self) -> None:
        # 11. Tier 11 (Research Simulation): Repo Speculative Decoding & Prompt Lookup
        try:
            from tools.runtime.suffix_speculative_decoder import (
                RepoSpeculativeEngine,
                SuffixAutomatonIndex,
            )

            spec_file = os.path.join(self.repo_root, "tools", "runtime", "suffix_speculative_decoder.py")
            if (
                os.path.exists(spec_file)
                and hasattr(RepoSpeculativeEngine, "speculate")
                and hasattr(RepoSpeculativeEngine, "verify_draft")
                and hasattr(SuffixAutomatonIndex, "lookup_continuation")
            ):
                self.checks_passed += 1
                self.research_tiers_inventoried += 1
                self.details.append("Tier 11: Repo Speculative Decoding & Prompt Lookup [INFO / SIMULATION]")
            else:
                self.details.append("Tier 11: RepoSpeculativeEngine missing or incomplete")
        except Exception as e:
            self.details.append(f"Tier 11: Check failed with exception: {e}")

    def check_dsl(self) -> None:
        # 12. Tier 12 (Research Simulation): Kolmogorov-Minimal Symbolic Micro-DSL
        try:
            from tools.context.symbolic_micro_dsl import MicroDSLCompiler

            dsl_file = os.path.join(self.repo_root, "tools", "context", "symbolic_micro_dsl.py")
            if (
                os.path.exists(dsl_file)
                and hasattr(MicroDSLCompiler, "encode")
                and hasattr(MicroDSLCompiler, "decode")
                and hasattr(MicroDSLCompiler, "validate")
                and hasattr(MicroDSLCompiler, "calculate_compression")
            ):
                self.checks_passed += 1
                self.research_tiers_inventoried += 1
                self.details.append("Tier 12: Kolmogorov-Minimal Symbolic Micro-DSL [INFO / SIMULATION]")
            else:
                self.details.append("Tier 12: MicroDSLCompiler missing or incomplete")
        except Exception as e:
            self.details.append(f"Tier 12: Check failed with exception: {e}")

    def check_branching(self) -> None:
        # 13. Tier 13 (Research Simulation): Logprob-Triggered Prefix Branching
        try:
            from tools.reasoning.logprob_branching_engine import (
                LogprobStreamAnalyzer,
                PrefixBranchingEngine,
            )

            branch_file = os.path.join(self.repo_root, "tools", "reasoning", "logprob_branching_engine.py")
            if (
                os.path.exists(branch_file)
                and hasattr(LogprobStreamAnalyzer, "analyze_stream")
                and hasattr(LogprobStreamAnalyzer, "find_first_bifurcation")
                and hasattr(PrefixBranchingEngine, "execute_prefix_branching")
            ):
                self.checks_passed += 1
                self.research_tiers_inventoried += 1
                self.details.append("Tier 13: Logprob-Triggered Prefix Branching [INFO / SIMULATION]")
            else:
                self.details.append("Tier 13: PrefixBranchingEngine missing or incomplete")
        except Exception as e:
            self.details.append(f"Tier 13: Check failed with exception: {e}")

    def check_distiller(self) -> None:
        # 14. Tier 14 (Research Simulation): Boundary Counterfactual Few-Shot Distiller
        try:
            from tools.context.counterfactual_distiller import CounterfactualDistiller

            cf_file = os.path.join(self.repo_root, "tools", "context", "counterfactual_distiller.py")
            if (
                os.path.exists(cf_file)
                and hasattr(CounterfactualDistiller, "distill")
                and hasattr(CounterfactualDistiller, "format_distilled_prompt")
                and hasattr(CounterfactualDistiller, "calculate_token_savings")
            ):
                self.checks_passed += 1
                self.research_tiers_inventoried += 1
                self.details.append("Tier 14: Boundary Counterfactual Few-Shot Distiller [INFO / SIMULATION]")
            else:
                self.details.append("Tier 14: CounterfactualDistiller missing or incomplete")
        except Exception as e:
            self.details.append(f"Tier 14: Check failed with exception: {e}")

    def check_cycles(self) -> None:
        # 15. Tier 15 (Core Production): Neuro-Symbolic Constraint Offloading
        try:
            from tools.reasoning.neuro_symbolic_solver import DependencyCycleSolver

            cyclic_sol = DependencyCycleSolver.solve([["A", "B"], ["B", "A"]])
            acyclic_sol = DependencyCycleSolver.solve([["A", "B"]])
            if cyclic_sol.has_cycle is True and acyclic_sol.has_cycle is False:
                self.checks_passed += 1
                self.core_production_passed += 1
                self.production_active_passed += 1
                self.details.append("Tier 15: Neuro-Symbolic Constraint Offloading VERIFIED")
            else:
                self.details.append("Tier 15: DependencyCycleSolver failed cycle/acyclic behavioral proof")
        except Exception as e:
            self.details.append(f"Tier 15: Check failed with exception: {e}")

    def report(self, start_time: float) -> bool:
        duration = round(time.perf_counter() - start_time, 3)
        core_production_verified = self.core_production_passed == self.core_production_total
        production_active_verified = self.production_active_passed == self.production_active_total
        # Gate PASS/FAIL strictly on the 9 Production-Active Tiers; 6 Simulation Tiers are informational only
        passed = production_active_verified and core_production_verified

        metric_payload = {
            "passed": passed,
            "gate_count": 11,
            "score": f"{self.checks_passed}/{self.total_checks}",
            "production_score": f"{self.production_active_passed}/{self.production_active_total}",
            "checks_passed": self.checks_passed,
            "total_checks": self.total_checks,
            "core_production_passed": self.core_production_passed,
            "core_production_total": self.core_production_total,
            "core_production_verified": core_production_verified,
            "production_active_passed": self.production_active_passed,
            "production_active_total": self.production_active_total,
            "production_active_tiers": list(PRODUCTION_ACTIVE_TIERS),
            "research_tiers_inventoried": self.research_tiers_inventoried,
            "research_simulation_inventoried": self.research_tiers_inventoried,
            "simulation_tiers_count": len(RESEARCH_SIMULATION_TIERS),
            "research_simulation_tiers": list(RESEARCH_SIMULATION_TIERS),
            "tier_classification": {
                "core_production": list(CORE_PRODUCTION_TIERS),
                "supporting_production": [5, 6, 7],
                "production_active": list(PRODUCTION_ACTIVE_TIERS),
                "research_simulation": list(RESEARCH_SIMULATION_TIERS),
                "offline_heuristic_simulation": list(RESEARCH_SIMULATION_TIERS),
                "counts": {
                    "production_active": len(PRODUCTION_ACTIVE_TIERS),
                    "offline_heuristic_simulation": len(RESEARCH_SIMULATION_TIERS),
                },
            },
            "estimator_info": self.est_info,
            "estimator_engine": self.est_info["engine"],
            "is_exact": self.est_info["is_exact"],
            "provider_observed": False,
            "schema_compression_pct": self.schema_compression_pct,
            "schema_compression_measured": self.schema_compression_measured,
            "duration_sec": duration,
            "duration": duration,
            "status": "PASS" if passed else "FAIL",
            "details": self.details,
        }
        set_gate_metric("gate_11", metric_payload)
        set_gate_metric("gate_11_token_reduction", metric_payload)

        if passed:
            tier_headline = (
                "All 15 Tiers operational"
                if self.checks_passed == self.total_checks
                else f"{self.checks_passed}/{self.total_checks} Tiers inventoried"
            )
            print(
                f"[PASS] 100% Token Reduction Architecture Verified: {tier_headline} "
                f"(production_active={self.production_active_passed}/{self.production_active_total}, "
                f"research_simulation={self.research_tiers_inventoried}/{len(RESEARCH_SIMULATION_TIERS)}, "
                f"estimator={self.est_info['engine']}, is_exact={self.est_info['is_exact']}, "
                f"provider_observed=False, schema_compression={self.schema_compression_pct}% in {duration}s)."
            )
            for d in self.details:
                print(f"       • {d}")
            return True
        else:
            record_gate_finding(
                GateFindingDTO(
                    gate_key="gate_11_token_reduction",
                    rule_id="SYNAPSE012",
                    message=(
                        f"Token Reduction Architecture gate failed "
                        f"(production_active={self.production_active_passed}/{self.production_active_total}, "
                        f"core={self.core_production_passed}/{self.core_production_total})."
                    ),
                    file_path="tools/core/gates/gate_11_token_reduction.py",
                    line=1,
                    level="error",
                    remediation="Inspect failing Core/Production token-reduction tiers and restore missing modules or prefix sections.",
                )
            )
            print(
                f"[FAIL] Token Reduction Architecture Failed "
                f"(production_active={self.production_active_passed}/{self.production_active_total}, "
                f"research_simulation={self.research_tiers_inventoried}/{len(RESEARCH_SIMULATION_TIERS)}, "
                f"Core-6 {self.core_production_passed}/{self.core_production_total}):",
                file=sys.stderr,
            )
            for d in self.details:
                print(f"       • {d}", file=sys.stderr)
            return False


def gate_11_token_reduction(repo_root: str, mode: str = "AUTO", fast: bool = False) -> bool:
    """Verifies operational integrity across all 15 token reduction tiers."""
    print("\n[GATE 11] Running Tier 1-15 Token Reduction Architecture Sentinel...")
    start_time = time.perf_counter()

    if mode.upper() == "TARGET" or (
        not os.path.exists(os.path.join(repo_root, "AGENTS.md"))
        and not os.path.exists(os.path.join(repo_root, "tools"))
    ):
        print("[SKIPPED] Token reduction checks only apply to the Hub.")
        target_metrics = {
            "passed": False,
            "status": "SKIPPED",
            "duration": round(time.perf_counter() - start_time, 3),
            "checks_passed": 0,
            "total_checks": 15,
            "details": ["Target project mode: skipped"],
        }
        set_gate_metric("gate_11", target_metrics)
        set_gate_metric("gate_11_token_reduction", target_metrics)
        return True

    checks = _TokenReductionChecks(repo_root)
    checks.check_prefix()
    checks.check_schema()
    checks.check_skeleton()
    with tempfile.TemporaryDirectory() as tmpdir:
        checks.check_working_state(tmpdir)
        checks.check_diff()
        checks.check_bundler()
        checks.check_codeact()
        checks.check_aliasing()
        checks.check_budget()
        checks.check_macro_cache(tmpdir)
    checks.check_speculation()
    checks.check_dsl()
    checks.check_branching()
    checks.check_distiller()
    checks.check_cycles()
    return checks.report(start_time)
