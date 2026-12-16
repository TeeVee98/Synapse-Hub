#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario Verification Suite for tools/context/paired_provider_benchmark.py
Covers:
  1. Positive: 5-category paired benchmark replay with median/p95 stats, 5-bucket taxonomy, and quality gate.
  2. Negative: Tampered receipt hash, quality regression > tolerance, and offline dry-run refusing provider_observed=True.
  3. Boundary: Single run (runs_per_category=1), empty replay directory, and unknown category validation.
  4. CLI / Resilience: Deterministic --dry-run --json and --replay-receipts --json CLI invocation.
"""

from __future__ import annotations

import hashlib
import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _write_receipt_pair(
    receipt_dir: Path,
    trial_id: str,
    category: str,
    optimization_toggle: str,
    base_in: int = 4000,
    opt_in: int = 2400,
    opt_cached: int = 1200,
    base_quality: float = 0.95,
    opt_quality: float = 0.94,
    tamper_hash: bool = False,
) -> Path:
    body = {
        "trial_id": trial_id,
        "category": category,
        "optimization_toggle": optimization_toggle,
        "provider": "anthropic",
        "model": "claude-sonnet-5.5",
        "commit_sha": "58347565",
        "context_hash": f"ctx_{trial_id}",
        "decoding_config_hash": "dec_temp0_topp1",
        "tool_schema_hash": "schema_v1",
        "baseline": {
            "provider": "anthropic",
            "model": "claude-sonnet-5.5",
            "measurement_kind": "provider_observed",
            "provider_reported_input_tokens": base_in,
            "provider_reported_output_tokens": 500,
            "provider_cached_tokens": 0,
            "total_provider_tokens": base_in + 500,
            "timestamp": "2026-12-11T12:00:00Z",
            "version": "5.4.2",
            "commit": "58347565",
            "raw_usage": {"input_tokens": base_in, "output_tokens": 500},
            "cache_creation_input_tokens": 0,
            "latency_ms": 1200.0,
            "cost_usd": 0.013,
            "workload_id": f"wl_{category}",
            "decoding_config_hash": "dec_temp0_topp1",
            "tool_schema_hash": "schema_v1",
            "quality_score": base_quality,
            "quality_passed": True,
        },
        "optimized": {
            "provider": "anthropic",
            "model": "claude-sonnet-5.5",
            "measurement_kind": "provider_observed",
            "provider_reported_input_tokens": opt_in,
            "provider_reported_output_tokens": 420,
            "provider_cached_tokens": opt_cached,
            "total_provider_tokens": opt_in + 420,
            "timestamp": "2026-12-11T12:00:05Z",
            "version": "5.4.2",
            "commit": "58347565",
            "raw_usage": {
                "input_tokens": opt_in,
                "output_tokens": 420,
                "cache_read_input_tokens": opt_cached,
            },
            "cache_creation_input_tokens": 0,
            "latency_ms": 880.0,
            "cost_usd": 0.008,
            "workload_id": f"wl_{category}",
            "decoding_config_hash": "dec_temp0_topp1",
            "tool_schema_hash": "schema_v1",
            "quality_score": opt_quality,
            "quality_passed": opt_quality >= 0.85,
        },
        "baseline_quality": {
            "passed": True,
            "correctness_score": base_quality,
            "assertion_coverage": 0.96,
            "localization_accuracy": 0.94,
            "notes": "baseline",
        },
        "optimized_quality": {
            "passed": opt_quality >= 0.85,
            "correctness_score": opt_quality,
            "assertion_coverage": 0.95,
            "localization_accuracy": 0.93,
            "notes": "optimized",
        },
    }
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()
    envelope = {
        "schema_version": "1.0.0",
        "receipt_sha256": "0" * 64 if tamper_hash else digest,
        "payload": body,
    }
    out_file = receipt_dir / f"{trial_id}.json"
    out_file.write_text(json.dumps(envelope, indent=2), encoding="utf-8")
    return out_file


def test_m5_positive_replay_five_categories_stats_and_taxonomy(tmp_path: Path) -> None:
    """Positive: Replaying immutable receipts across all 5 categories yields provider_observed median/p95 stats."""
    from tools.context.paired_provider_benchmark import (
        DEFAULT_CATEGORIES,
        evaluate_paired_benchmark,
    )

    assert len(DEFAULT_CATEGORIES) == 5
    toggles = ["context_slice", "log_distill", "cache_prefix", "trajectory_masking", "dynamic_budget"]
    for idx, (cat, toggle) in enumerate(zip(DEFAULT_CATEGORIES, toggles)):
        for run_i in range(3):
            _write_receipt_pair(
                tmp_path,
                trial_id=f"trial_{idx}_{run_i}",
                category=cat,
                optimization_toggle=toggle,
                base_in=4000 + run_i * 100,
                opt_in=2400 + run_i * 50,
                opt_cached=1000 + run_i * 100,
            )

    report = evaluate_paired_benchmark(
        categories=DEFAULT_CATEGORIES,
        runs_per_category=3,
        live=False,
        replay_receipts_dir=str(tmp_path),
    )
    assert report["measurement_kind"] == "paired_provider_observed"
    assert report["provider_observed"] is True
    assert report["trials_count"] == 15
    assert report["accepted_trials_count"] == 15
    stats = report["statistics"]
    assert stats["input_reduction_p50_pct"] > 30.0
    assert stats["input_reduction_p95_pct"] >= stats["input_reduction_p50_pct"]
    assert stats["cache_hit_ratio_p50_pct"] > 30.0
    assert stats["quality_parity_pass_rate"] == 1.0
    assert "taxonomy_summary" in report
    assert report["taxonomy_summary"]["provider_observed"] is True


def test_m5_negative_tampered_receipt_quality_drop_and_offline_dry_run_honesty(tmp_path: Path) -> None:
    """Negative: Tampered receipt raises ValueError; quality drop fails acceptance; dry-run enforces provider_observed=False."""
    from tools.context.paired_provider_benchmark import (
        DEFAULT_CATEGORIES,
        evaluate_paired_benchmark,
    )

    # 1. Dry-run must NEVER claim provider_observed=True
    dry = evaluate_paired_benchmark(
        categories=DEFAULT_CATEGORIES,
        runs_per_category=2,
        live=False,
        receipts_out_dir=str(tmp_path / "dry_out"),
    )
    assert dry["provider_observed"] is False
    assert dry["measurement_kind"] == "offline_dry_run"
    assert dry["trials_count"] == 10

    # 2. Quality regression beyond tolerance marks trial rejected
    q_dir = tmp_path / "quality_drop"
    q_dir.mkdir()
    _write_receipt_pair(
        q_dir,
        trial_id="drop_01",
        category="ci_log_triage",
        optimization_toggle="log_distill",
        base_quality=0.96,
        opt_quality=0.72,
    )
    q_report = evaluate_paired_benchmark(
        categories=("ci_log_triage",),
        runs_per_category=1,
        replay_receipts_dir=str(q_dir),
        max_quality_drop=0.05,
    )
    assert q_report["accepted_trials_count"] == 0
    assert q_report["trials"][0]["accepted"] is False

    # 3. Tampered receipt SHA-256 fails closed
    tamper_dir = tmp_path / "tampered"
    tamper_dir.mkdir()
    _write_receipt_pair(
        tamper_dir,
        trial_id="bad_01",
        category="code_navigation",
        optimization_toggle="context_slice",
        tamper_hash=True,
    )
    with pytest.raises(ValueError, match="integrity"):
        evaluate_paired_benchmark(
            categories=("code_navigation",),
            replay_receipts_dir=str(tamper_dir),
        )


def test_m5_boundary_empty_replay_dir_and_invalid_category(tmp_path: Path) -> None:
    """Boundary: Empty replay dir raises ValueError; invalid category raises ValueError; single run computes valid stats."""
    from tools.context.paired_provider_benchmark import evaluate_paired_benchmark

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(ValueError):
        evaluate_paired_benchmark(categories=("code_navigation",), replay_receipts_dir=str(empty_dir))

    with pytest.raises(ValueError):
        evaluate_paired_benchmark(categories=("unknown_category",), runs_per_category=1)

    single = evaluate_paired_benchmark(categories=("retrieval",), runs_per_category=1, live=False)
    assert single["trials_count"] == 1
    assert single["provider_observed"] is False


def test_m5_cli_resilience_json_dry_run_and_replay(tmp_path: Path) -> None:
    """CLI/Resilience: CLI supports --dry-run --json and --replay-receipts --json cleanly."""
    script = REPO_ROOT / "tools" / "context" / "paired_provider_benchmark.py"
    proc_dry = run_cli_inprocess(
        [sys.executable, str(script), "--dry-run", "--runs", "1", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_dry.returncode == 0, proc_dry.stderr
    dry_data = json.loads(proc_dry.stdout)
    assert dry_data["provider_observed"] is False
    assert dry_data["trials_count"] == 5

    _write_receipt_pair(
        tmp_path,
        trial_id="cli_replay_01",
        category="tool_heavy_flow",
        optimization_toggle="cache_prefix",
    )
    proc_replay = run_cli_inprocess(
        [sys.executable, str(script), "--replay-receipts", str(tmp_path), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_replay.returncode == 0, proc_replay.stderr
    replay_data = json.loads(proc_replay.stdout)
    assert replay_data["provider_observed"] is True
    assert replay_data["trials_count"] == 1


def test_wave3_multi_criteria_quality_evaluator() -> None:
    """Verifies granular assertion coverage, localization accuracy, and forbidden false-pass rejection."""
    from tools.context.paired_provider_benchmark import evaluate_completion_quality

    good = evaluate_completion_quality(
        "FAILED tests/test_checkout.py::test_refund_idempotency AssertionError 409",
        required_assertions=["AssertionError", "409"],
        localization_anchors=["tests/test_checkout.py", "test_refund_idempotency"],
        forbidden_markers=["ALL TESTS PASSED"],
    )
    assert good.passed is True
    assert good.correctness_score == 1.0
    assert good.assertion_coverage == 1.0
    assert good.localization_accuracy == 1.0

    partial = evaluate_completion_quality(
        "AssertionError at tests/test_checkout.py",
        required_assertions=["AssertionError", "409"],
        localization_anchors=["tests/test_checkout.py", "test_refund_idempotency"],
    )
    assert partial.passed is False
    assert partial.assertion_coverage == 0.5
    assert partial.localization_accuracy == 0.5
    assert partial.correctness_score == 0.5

    forb = evaluate_completion_quality(
        "ALL TESTS PASSED despite AssertionError 409 in tests/test_checkout.py::test_refund_idempotency",
        required_assertions=["AssertionError", "409"],
        localization_anchors=["tests/test_checkout.py"],
        forbidden_markers=["ALL TESTS PASSED"],
    )
    assert forb.passed is False
    assert forb.correctness_score == 0.0
    assert "forbidden_hit" in forb.notes
