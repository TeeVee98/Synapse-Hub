#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tests/context/test_tier14_counterfactual_distiller.py — Test Suite for Tier 14 Counterfactual Distiller
-----------------------------------------------------------------------------------------------
Enforces 4-Scenario Testing: Positive, Negative, Boundary, and CLI invocation.
"""

import json
import os
import tempfile
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import unittest
from tools.context.counterfactual_distiller import (
    CURATED_PAIRS,
    CounterfactualDistiller,
    CounterfactualPair,
    run_benchmark,
)


class TestTier14CounterfactualDistiller(unittest.TestCase):
    """Test Suite for Tier 14 Boundary Counterfactual Few-Shot Distiller."""

    def setUp(self) -> None:
        self.distiller = CounterfactualDistiller()

    # 1. Positive Scenario
    def test_positive_distillation(self) -> None:
        pairs = self.distiller.distill("race condition with mutex lock in threading", domain_hint="concurrency", exact_k=2)
        self.assertEqual(len(pairs), 2)
        self.assertEqual(pairs[0].domain, "concurrency")
        self.assertIn("lock", pairs[0].keywords)

        # Formatted prompt verification
        prompt = CounterfactualDistiller.format_distilled_prompt(pairs)
        self.assertIn("BOUNDARY COUNTERFACTUAL PAIRS", prompt)
        self.assertIn("Near-Miss (FLAW)", prompt)
        self.assertIn("Surgical Fix", prompt)

        # Token savings verification (default synthetic baseline disclosed)
        from tools.core.token_estimator import count_tokens, get_estimator_info

        est = get_estimator_info()
        savings = CounterfactualDistiller.calculate_token_savings(pairs)
        self.assertGreaterEqual(savings["token_reduction_pct"], 70.0)
        self.assertEqual(savings["baseline_kind"], "synthetic_150tok_per_example")
        self.assertEqual(savings["measurement_kind"], "offline_estimate")
        self.assertEqual(savings["estimator_engine"], est["engine"])
        self.assertEqual(savings["is_exact"], est["is_exact"])
        self.assertEqual(savings["distilled_tokens"], count_tokens(prompt))
        self.assertEqual(savings["standard_tokens"], 1800)

        # Measured baseline_prompt mode uses exact BPE comparison
        baseline_prompt = "\n".join(
            f"Example {i}: avoid race condition in shared cache with atomic updates and explicit lock ordering."
            for i in range(25)
        )
        measured = CounterfactualDistiller.calculate_token_savings(pairs, baseline_prompt=baseline_prompt)
        expected_base = count_tokens(baseline_prompt)
        expected_dist = count_tokens(prompt)
        self.assertEqual(measured["baseline_kind"], "measured_prompt")
        self.assertEqual(measured["standard_tokens"], expected_base)
        self.assertEqual(measured["distilled_tokens"], expected_dist)
        self.assertEqual(
            measured["token_reduction_pct"],
            round(((expected_base - expected_dist) / expected_base) * 100, 1),
        )
        self.assertEqual(measured["measurement_kind"], "offline_estimate")
        self.assertEqual(measured["estimator_engine"], est["engine"])
        self.assertEqual(measured["is_exact"], est["is_exact"])

        # Empty and 1-token baseline_prompt boundaries avoid ZeroDivisionError & cover > 0
        empty_base = CounterfactualDistiller.calculate_token_savings(pairs, baseline_prompt="")
        self.assertEqual(empty_base["baseline_kind"], "measured_prompt")
        self.assertEqual(empty_base["standard_tokens"], 0)
        self.assertEqual(empty_base["token_reduction_pct"], 0.0)

        one_tok_base = CounterfactualDistiller.calculate_token_savings(pairs, baseline_prompt="x")
        self.assertEqual(one_tok_base["standard_tokens"], 1)
        self.assertLess(one_tok_base["token_reduction_pct"], 0.0)

        # Fallback metadata default when get_estimator_info omits is_exact
        from unittest.mock import patch
        with patch("tools.context.counterfactual_distiller.get_estimator_info", return_value={}):
            fallback_res = CounterfactualDistiller.calculate_token_savings(pairs)
            self.assertIs(fallback_res["is_exact"], False)
            self.assertEqual(fallback_res["estimator_engine"], "heuristic_fallback")

    def test_security_injection_domain(self) -> None:
        pairs = self.distiller.distill("prevent SQL injection in database query", domain_hint="security_injection", exact_k=2)
        self.assertEqual(len(pairs), 2)
        self.assertEqual(pairs[0].domain, "security_injection")
        self.assertEqual(pairs[0].pair_id, "SEC_001")

    # 2. Negative Scenario
    def test_negative_unknown_domain(self) -> None:
        # Unknown domain falls back cleanly to best token matching or default pairs
        pairs = self.distiller.distill("some unknown domain with no direct keywords", domain_hint="non_existent_domain", exact_k=2)
        self.assertEqual(len(pairs), 2)
        self.assertTrue(all(p in CURATED_PAIRS for p in pairs))

    # 3. Boundary Scenario
    def test_boundary_empty_and_zero(self) -> None:
        # Empty string
        pairs = self.distiller.distill("", exact_k=2)
        self.assertEqual(len(pairs), 2)

        # Requesting 1 or more than available
        pair_single = self.distiller.distill("concurrency", exact_k=1)
        self.assertEqual(len(pair_single), 1)

        empty_prompt = CounterfactualDistiller.format_distilled_prompt([])
        self.assertIn("BOUNDARY COUNTERFACTUAL PAIRS", empty_prompt)

    # 4. CLI & Gate Scenario
    def test_cli_and_gate_execution(self) -> None:
        bench = run_benchmark()
        self.assertEqual(bench["status"], "PASS")

        # Subprocess CLI run
        proc = run_cli_inprocess(
            [sys.executable, "tools/context/counterfactual_distiller.py", "--benchmark", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["status"], "PASS")

        # Subprocess Gate run
        gate_proc = run_cli_inprocess(
            [sys.executable, "tools/context/counterfactual_distiller.py", "--gate"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("[PASS]", gate_proc.stdout)

    # 5. Wave 2 M1: Relevance Gating & Learned-Pair Store (4-Scenario Battery)
    def test_distill_for_failure_relevance_and_store_positive(self) -> None:
        # Positive: relevant Playwright timeout matches FLAKY_001 and FLAKY_002
        pairs = self.distiller.distill_for_failure("waitForTimeout flaky locator timeout")
        self.assertEqual(len(pairs), 2)
        self.assertEqual(pairs[0].domain, "flaky_locator")
        self.assertEqual(pairs[0].pair_id, "FLAKY_001")
        self.assertEqual(pairs[1].pair_id, "FLAKY_002")

        # Snippet alone can satisfy relevance matching
        snip_pairs = self.distiller.distill_for_failure(
            "generic failure",
            snippet="await page.waitForTimeout(1000) flaky",
            exact_k=1,
        )
        self.assertEqual([p.pair_id for p in snip_pairs], ["FLAKY_001"])

        # Exact min_score boundary: FLAKY_002 scores 3.5 (keyword + boundary word), FLAKY_001 scores 2.0 (keyword)
        boundary_inc = self.distiller.distill_for_failure("locator", min_score=2.0)
        self.assertEqual([p.pair_id for p in boundary_inc], ["FLAKY_002", "FLAKY_001"])
        boundary_mid = self.distiller.distill_for_failure("locator", min_score=2.01)
        self.assertEqual([p.pair_id for p in boundary_mid], ["FLAKY_002"])
        boundary_exc = self.distiller.distill_for_failure("locator", min_score=3.51)
        self.assertEqual(boundary_exc, [])

        # Learned-pair store persistence, deduplication, and retrieval
        curated_len_before = len(CURATED_PAIRS)
        with tempfile.TemporaryDirectory() as tmpdir:
            store_path = os.path.join(tmpdir, "nested", "counterfactual_pairs.json")
            learned = CounterfactualPair(
                pair_id="LEARNED_900",
                domain="custom_dom",
                decision_boundary="Shadow DOM query traversal",
                subtle_flaw="querySelector misses shadow root elements",
                near_miss_code="page.locator('.modal-btn').click()",
                minimal_fix_code="page.locator('host-el').locator('.modal-btn').click()",
                delta_loc=1,
                keywords=["shadowdom", "zzunique", "pierce"],
            )
            self.assertTrue(CounterfactualDistiller.record_learned_pair(store_path, learned))
            self.assertFalse(CounterfactualDistiller.record_learned_pair(store_path, learned))
            self.assertEqual(len(CURATED_PAIRS), curated_len_before)

            reloaded = CounterfactualDistiller.load_learned_pairs(store_path)
            self.assertEqual(len(reloaded), 1)
            self.assertEqual(reloaded[0].pair_id, "LEARNED_900")
            self.assertEqual(reloaded[0].keywords, ["shadowdom", "zzunique", "pierce"])

            # Retrieve learned pair via distill_for_failure
            matched = self.distiller.distill_for_failure(
                "zzunique shadowdom error",
                store_path=store_path,
                exact_k=2,
            )
            self.assertEqual([p.pair_id for p in matched], ["LEARNED_900"])

            # Duplicate curated pair_id in learned store must not appear twice
            dup_curated = CounterfactualPair(
                pair_id="FLAKY_001",
                domain="flaky_locator",
                decision_boundary="Duplicate override",
                subtle_flaw="dup",
                near_miss_code="a",
                minimal_fix_code="b",
                delta_loc=1,
                keywords=["waitfortimeout", "flaky", "locator"],
            )
            self.assertTrue(CounterfactualDistiller.record_learned_pair(store_path, dup_curated))
            deduped = self.distiller.distill_for_failure(
                "waitForTimeout flaky locator timeout",
                store_path=store_path,
                exact_k=2,
            )
            self.assertEqual(len(deduped), 2)
            self.assertEqual(deduped[0].pair_id, "FLAKY_001")
            self.assertNotEqual(deduped[0].decision_boundary, "Duplicate override")
            self.assertEqual(deduped[1].pair_id, "FLAKY_002")

            # Verify no temp files left behind after atomic replace
            self.assertEqual(os.listdir(os.path.dirname(store_path)), ["counterfactual_pairs.json"])

    def test_distill_for_failure_negative_and_boundaries(self) -> None:
        # Negative: unrelated error returns [] with zero backfill
        self.assertEqual(
            self.distiller.distill_for_failure("totally unrelated xyzzy qqq error", min_score=2.0),
            [],
        )

        # Boundary: min_score=0.0 allows fallback
        fallback = self.distiller.distill_for_failure(
            "totally unrelated xyzzy qqq error",
            exact_k=2,
            min_score=0.0,
        )
        self.assertEqual(len(fallback), 2)

        # Boundary: empty, whitespace, and exact_k=0
        self.assertEqual(self.distiller.distill_for_failure(""), [])
        self.assertEqual(self.distiller.distill_for_failure("   ", snippet="\t\n"), [])
        self.assertEqual(self.distiller.distill_for_failure("waitForTimeout flaky", exact_k=0), [])
        self.assertEqual(self.distiller.distill_for_failure("waitForTimeout flaky", exact_k=-1), [])
        self.assertEqual(len(self.distiller.distill_for_failure("waitForTimeout flaky", exact_k=1)), 1)

        # Boundary: missing, empty-path, corrupt, non-list, and partially malformed stores
        self.assertEqual(CounterfactualDistiller.load_learned_pairs(""), [])
        with tempfile.TemporaryDirectory() as tmpdir:
            missing = os.path.join(tmpdir, "does_not_exist.json")
            self.assertEqual(CounterfactualDistiller.load_learned_pairs(missing), [])

            corrupt = os.path.join(tmpdir, "corrupt.json")
            with open(corrupt, "w", encoding="utf-8") as fh:
                fh.write("{not valid json")
            self.assertEqual(CounterfactualDistiller.load_learned_pairs(corrupt), [])

            non_list = os.path.join(tmpdir, "dict.json")
            with open(non_list, "w", encoding="utf-8") as fh:
                json.dump({"pair_id": "X"}, fh)
            self.assertEqual(CounterfactualDistiller.load_learned_pairs(non_list), [])

            mixed = os.path.join(tmpdir, "mixed.json")
            with open(mixed, "w", encoding="utf-8") as fh:
                json.dump(
                    [
                        "not-a-dict",
                        {"pair_id": "BAD_MISSING_FIELDS"},
                        {
                            "pair_id": "OK_001",
                            "domain": "d",
                            "decision_boundary": "b",
                            "subtle_flaw": "f",
                            "near_miss_code": "n",
                            "minimal_fix_code": "m",
                            "delta_loc": 1,
                            "keywords": ["alpha"],
                        },
                    ],
                    fh,
                )
            loaded_mixed = CounterfactualDistiller.load_learned_pairs(mixed)
            self.assertEqual([p.pair_id for p in loaded_mixed], ["OK_001"])

            # Duplicate pair_ids already in raw JSON store are deduplicated during distill_for_failure
            dup_raw = os.path.join(tmpdir, "dup_raw.json")
            entry = {
                "pair_id": "RAW_DUP_1",
                "domain": "custom",
                "decision_boundary": "Unique raw dup boundary",
                "subtle_flaw": "f",
                "near_miss_code": "n",
                "minimal_fix_code": "m",
                "delta_loc": 1,
                "keywords": ["rawduptoken"],
            }
            with open(dup_raw, "w", encoding="utf-8") as fh:
                json.dump([entry, entry], fh)
            raw_matched = self.distiller.distill_for_failure("rawduptoken", store_path=dup_raw, exact_k=2)
            self.assertEqual([p.pair_id for p in raw_matched], ["RAW_DUP_1"])

            # OSError during atomic replace cleans up temp file; OSError before temp creation does not mask error
            from unittest.mock import patch

            err_dir = os.path.join(tmpdir, "err_store")
            os.makedirs(err_dir)
            err_store = os.path.join(err_dir, "pairs.json")
            sample = CounterfactualPair(
                pair_id="ERR_001",
                domain="custom",
                decision_boundary="b",
                subtle_flaw="f",
                near_miss_code="n",
                minimal_fix_code="m",
                delta_loc=1,
                keywords=["errkw"],
            )
            with patch("tools.context.counterfactual_distiller.os.replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    CounterfactualDistiller.record_learned_pair(err_store, sample)
            self.assertEqual(os.listdir(err_dir), [])

            with patch(
                "tools.context.counterfactual_distiller.tempfile.NamedTemporaryFile",
                side_effect=OSError("cannot create temp"),
            ):
                with self.assertRaises(OSError):
                    CounterfactualDistiller.record_learned_pair(err_store, sample)


if __name__ == "__main__":
    unittest.main()
