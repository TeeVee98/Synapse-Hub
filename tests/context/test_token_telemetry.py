#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

import os
import sys
import unittest
import tempfile
import shutil
from tests.helpers.cli_harness import run_cli_inprocess

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "tools")))
from token_telemetry import TokenTelemetryStore


class TestTokenTelemetry(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test_telemetry.db")
        self.store = TokenTelemetryStore(self.db_path)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_record_and_compute_summary(self):
        self.store.record_fix("BUG-1", "playwright", 500, 100, 20.0, 0)
        self.store.record_fix("BUG-2", "playwright", 800, 200, 40.0, 1)

        summary = self.store.compute_summary("playwright")
        self.assertEqual(summary["count"], 2)
        self.assertGreater(summary["median_mttr_s"], 0)
        self.assertEqual(summary["avg_retries"], 0.5)

    def test_empty_summary(self):
        summary = self.store.compute_summary("non_existent")
        self.assertEqual(summary["count"], 0)
        self.assertEqual(summary["median_mttr_s"], 0.0)

    def test_m6_positive_paired_receipt_persistence_and_benchmark_taxonomy(self):
        """Positive: TokenTelemetryStore records paired receipts with 5-bucket separation; benchmark emits taxonomy."""
        from tools.context.benchmark_swarm_context import format_markdown_report, run_benchmark

        trial = {
            "trial_id": "t_pos_1",
            "category": "ci_log_triage",
            "optimization_toggle": "log_distill",
            "provider": "anthropic",
            "model": "claude-sonnet-5.5",
            "commit_sha": "58347565",
            "receipt_path": "/tmp/t_pos_1.json",
            "input_reduction_pct": 35.0,
            "output_reduction_pct": 12.0,
            "cache_hit_ratio_pct": 68.0,
            "latency_delta_ms": -210.0,
            "cost_delta_usd": -0.005,
            "quality_parity_passed": True,
            "accepted": True,
            "taxonomy": {
                "measurement_kind": "paired_provider_observed",
                "provider_observed": True,
                "input_tokens_avoided": 1400,
                "cache_economics": {
                    "prefix_tokens": 2000,
                    "provider_cached_tokens": 1800,
                    "cache_creation_tokens": 200,
                    "cache_hit_ratio_pct": 68.0,
                },
                "output_thinking_tokens_avoided": 120,
                "avoided_disk_io_bytes": 4096,
                "offline_estimated_tokens_saved": 0,
            },
        }
        self.store.record_paired_receipt(trial)
        summary = self.store.get_paired_receipt_summary()
        self.assertEqual(summary["paired_runs_count"], 1)
        self.assertEqual(summary["provider_observed_runs"], 1)
        self.assertEqual(summary["total_input_tokens_avoided"], 1400)
        self.assertEqual(summary["total_provider_cached_tokens"], 1800)
        self.assertEqual(summary["total_output_tokens_avoided"], 120)
        self.assertEqual(summary["total_avoided_disk_io_bytes"], 4096)
        self.assertAlmostEqual(summary["cache_hit_ratio_p50_pct"], 68.0, places=2)
        self.assertAlmostEqual(summary["input_reduction_p50_pct"], 35.0, places=2)
        self.assertEqual(summary["quality_parity_pass_rate"], 1.0)

        bench = run_benchmark()
        self.assertIn("taxonomy", bench)
        self.assertFalse(bench["taxonomy"]["provider_observed"])
        self.assertIn("exactness_label", bench)
        self.assertIn("cross_mode_comparison_warning", bench)
        md = format_markdown_report(bench)
        self.assertIn("5-Bucket", md)

    def test_m6_negative_offline_receipt_not_counted_as_provider_observed(self):
        """Negative: Offline dry-run receipts stay separated from provider_observed_runs."""
        dry_trial = {
            "trial_id": "t_dry_1",
            "category": "code_navigation",
            "optimization_toggle": "context_slice",
            "provider": "offline_dry_run",
            "model": "gemini-4-neon",
            "commit_sha": "58347565",
            "input_reduction_pct": 50.0,
            "output_reduction_pct": 0.0,
            "cache_hit_ratio_pct": 0.0,
            "latency_delta_ms": 0.0,
            "cost_delta_usd": None,
            "quality_parity_passed": True,
            "accepted": True,
            "taxonomy": {
                "measurement_kind": "offline_dry_run",
                "provider_observed": False,
                "input_tokens_avoided": 0,
                "cache_economics": None,
                "output_thinking_tokens_avoided": 0,
                "avoided_disk_io_bytes": 0,
                "offline_estimated_tokens_saved": 900,
            },
        }
        self.store.record_paired_receipt(dry_trial)
        summary = self.store.get_paired_receipt_summary()
        self.assertEqual(summary["paired_runs_count"], 1)
        self.assertEqual(summary["provider_observed_runs"], 0)
        self.assertEqual(summary["total_offline_estimated_tokens_saved"], 900)
        self.assertEqual(summary["total_input_tokens_avoided"], 0)

    def test_m6_boundary_empty_paired_receipts_and_fallback_warning(self):
        """Boundary: Empty paired_provider_receipts returns zeroed summary; heuristic fallback emits explicit warning."""
        from unittest.mock import patch
        import tools.core.token_estimator as te
        from tools.context.benchmark_swarm_context import run_benchmark

        empty = self.store.get_paired_receipt_summary()
        self.assertEqual(empty["paired_runs_count"], 0)
        self.assertEqual(empty["cache_hit_ratio_p50_pct"], 0.0)
        self.assertEqual(empty["quality_parity_pass_rate"], 0.0)

        with patch.object(te, "_TIKTOKEN_ENCODER", None):
            bench = run_benchmark()
            self.assertEqual(bench["exactness_label"], "heuristic_fallback")
            self.assertIsNotNone(bench["cross_mode_comparison_warning"])

    def test_m6_resilience_idempotent_store_reinit_and_cli_paired_summary(self):
        """Resilience: Re-initializing TokenTelemetryStore on same DB preserves paired receipts and CLI outputs JSON."""
        import json

        self.store.record_paired_receipt(
            {
                "trial_id": "t_reinit_1",
                "category": "retrieval",
                "optimization_toggle": "dynamic_budget",
                "provider": "gemini",
                "model": "gemini-4-neon",
                "commit_sha": "58347565",
                "input_reduction_pct": 20.0,
                "output_reduction_pct": 40.0,
                "cache_hit_ratio_pct": 0.0,
                "latency_delta_ms": -50.0,
                "cost_delta_usd": -0.001,
                "quality_parity_passed": True,
                "accepted": True,
                "taxonomy": {
                    "measurement_kind": "paired_provider_observed",
                    "provider_observed": True,
                    "input_tokens_avoided": 200,
                    "cache_economics": None,
                    "output_thinking_tokens_avoided": 300,
                    "avoided_disk_io_bytes": 0,
                    "offline_estimated_tokens_saved": 0,
                },
            }
        )
        reopened = TokenTelemetryStore(self.db_path)
        self.assertEqual(reopened.get_paired_receipt_summary()["paired_runs_count"], 1)

        script = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "tools", "context", "token_telemetry.py"))
        proc = run_cli_inprocess(
            [sys.executable, script, "--db-path", self.db_path, "--paired-summary", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["paired_runs_count"], 1)

    def test_m10_positive_honest_savings_basis_and_offline_zero_network(self):
        """Positive: HonestSavingsReceiptDTO preserves observed_bpe/modeled_baseline/mixed offline without network."""
        import dataclasses
        import socket
        from unittest.mock import patch
        import tools.context.token_telemetry as tt

        self.assertTrue(hasattr(tt, "HonestSavingsReceiptDTO"))
        self.assertTrue(hasattr(tt, "estimate_honest_savings"))
        self.assertTrue(hasattr(tt, "BYTES_PER_TOKEN_BY_LANGUAGE"))
        self.assertIn("python", tt.BYTES_PER_TOKEN_BY_LANGUAGE)
        self.assertIn("json", tt.BYTES_PER_TOKEN_BY_LANGUAGE)

        with patch.object(socket, "create_connection", side_effect=AssertionError("network call forbidden")):
            obs = tt.estimate_honest_savings(
                "distill", "hello world " * 20, "hello world",
                language="python", savings_basis="observed_bpe", provider_observed=True,
            )
            mod = tt.estimate_honest_savings(
                "slice", "hello world " * 20, "hello world",
                language="markdown", savings_basis="modeled_baseline", provider_observed=False,
            )
            mix = tt.estimate_honest_savings(
                "hybrid", "hello world " * 20, "hello world",
                language="json", savings_basis="mixed", provider_observed=True,
            )
            heur = tt.estimate_honest_savings(
                "fallback", "a" * 40, "a" * 8,
                language="generic", savings_basis="heuristic_bytes_per_4", provider_observed=False,
            )
        self.assertEqual(obs.savings_basis, "observed_bpe")
        self.assertTrue(obs.provider_observed)
        self.assertEqual(mod.savings_basis, "modeled_baseline")
        self.assertFalse(mod.provider_observed)
        self.assertEqual(mix.savings_basis, "mixed")
        self.assertEqual(heur.raw_tokens, 10)
        self.assertEqual(heur.served_tokens, 2)
        self.assertEqual(heur.saved_tokens, 8)
        self.assertGreater(mod.raw_tokens, mod.served_tokens)
        self.assertEqual(mod.saved_tokens, mod.raw_tokens - mod.served_tokens)
        self.assertEqual(mod.to_dict()["tool_name"], "slice")
        with self.assertRaises(dataclasses.FrozenInstanceError):
            mod.saved_tokens = 0  # type: ignore[misc]

    def test_m10_negative_and_boundary_honest_savings_empty_and_expansion(self):
        """Negative & Boundary: empty raw text yields 0 tokens; expanded output clamps saved_tokens to 0."""
        import tools.context.token_telemetry as tt

        empty = tt.estimate_honest_savings("noop", "", "", language="python")
        self.assertEqual(empty.raw_tokens, 0)
        self.assertEqual(empty.served_tokens, 0)
        self.assertEqual(empty.saved_tokens, 0)
        self.assertEqual(empty.savings_basis, "modeled_baseline")
        self.assertFalse(empty.provider_observed)

        expanded = tt.estimate_honest_savings("expand", "a", "a" * 200, language="unknown_lang")
        self.assertEqual(expanded.saved_tokens, 0)
        self.assertGreater(expanded.served_tokens, expanded.raw_tokens)


if __name__ == "__main__":
    unittest.main()
