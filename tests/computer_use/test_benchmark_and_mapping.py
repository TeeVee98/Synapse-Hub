# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Unit tests for M11 HiDPI/Retina coordinate mapping and reproducible CU benchmark harness."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
MAP_PATH = REPO_ROOT / "tools" / "computer_use" / "coordinate_mapping.py"
BENCH_PATH = REPO_ROOT / "benchmarks" / "computer_use" / "bench_cu.py"


def _load_map() -> ModuleType:
    assert MAP_PATH.is_file(), f"Missing module: {MAP_PATH}"
    return importlib.import_module("tools.computer_use.coordinate_mapping")


def _load_bench() -> ModuleType:
    assert BENCH_PATH.is_file(), f"Missing module: {BENCH_PATH}"
    return importlib.import_module("benchmarks.computer_use.bench_cu")


def test_benchmark_and_mapping_positive_retina_norm1000_and_percentiles() -> None:
    """Positive: maps Retina pixels and norm1000 accurately across multi-monitor origins."""
    cmap = _load_map()
    bench = _load_bench()

    # Primary Retina 2x display (origin 0,0, logical 1440x900, screenshot 2880x1800)
    gx, gy = cmap.map_screenshot_to_global(
        1440,
        900,
        screenshot_size=(2880, 1800),
        display_bounds=(0, 0, 1440, 900),
        coord_space="pixels",
    )
    assert gx == 720
    assert gy == 450

    # Secondary monitor shifted right (+1440, -100), norm1000 center (500, 500)
    gx2, gy2 = cmap.map_screenshot_to_global(
        500,
        500,
        screenshot_size=(1920, 1080),
        display_bounds=(1440, -100, 1920, 1080),
        coord_space="norm1000",
    )
    assert gx2 == 1440 + 960
    assert gy2 == -100 + 540

    # Benchmark reports P50/P95/P99 and separates TTFA vs T_total_done
    report = bench.run_cu_benchmark(runs=5, simulator=True)
    assert report["kind"] == "simulator"
    assert report["runs"] == 5
    for metric in ("ttfa_ms", "t_stt_tail_ms", "t_first_action_ms", "t_total_done_ms"):
        stats = report["metrics"][metric]
        assert "p50" in stats and "p95" in stats and "p99" in stats
        assert stats["p50"] <= stats["p95"] <= stats["p99"]
    assert "wrong_action_rate" in report
    assert "false_pass_rate" in report


def test_benchmark_and_mapping_negative_rejects_invalid_bounds_and_space() -> None:
    """Negative: rejects zero screenshot dimensions, unknown coord_space, or runs < 1."""
    cmap = _load_map()
    bench = _load_bench()

    with pytest.raises(ValueError):
        cmap.map_screenshot_to_global(
            100,
            100,
            screenshot_size=(0, 1080),
            display_bounds=(0, 0, 1920, 1080),
        )

    with pytest.raises(ValueError):
        cmap.map_screenshot_to_global(
            100,
            100,
            screenshot_size=(1920, 1080),
            display_bounds=(0, 0, 1920, 1080),
            coord_space="invalid",
        )

    with pytest.raises(ValueError):
        bench.run_cu_benchmark(runs=0, simulator=True)


def test_benchmark_and_mapping_boundary_clamps_out_of_bounds_coords() -> None:
    """Boundary: clamps negative and oversized coordinates safely inside display bounds."""
    cmap = _load_map()

    gx_min, gy_min = cmap.map_screenshot_to_global(
        -50,
        -20,
        screenshot_size=(1000, 1000),
        display_bounds=(100, 200, 800, 600),
        coord_space="pixels",
    )
    assert gx_min == 100
    assert gy_min == 200

    gx_max, gy_max = cmap.map_screenshot_to_global(
        2000,
        2000,
        screenshot_size=(1000, 1000),
        display_bounds=(100, 200, 800, 600),
        coord_space="norm1000",
    )
    assert gx_max == 899
    assert gy_max == 799


def test_benchmark_and_mapping_cli_resilience_json_output() -> None:
    """Resilience & Contract: CLI --simulator --runs 10 --json emits valid labeled schema."""
    assert BENCH_PATH.is_file(), f"Missing benchmark script: {BENCH_PATH}"
    proc = subprocess.run(  # nosec B603
        [sys.executable, str(BENCH_PATH), "--simulator", "--runs", "10", "--json"],
        capture_output=True,
        text=True,
        timeout=30,
        shell=False,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["kind"] == "simulator"
    assert payload["runs"] == 10
    assert payload["metrics"]["ttfa_ms"]["p95"] >= 0.0


def test_m8_positive_timing_trace_modes_and_cohort_summary() -> None:
    """Positive: correlates monotonic stage timings across modes and separates blocked from completed latency."""
    bench = _load_bench()
    assert set(("simulator", "local_shortcut", "true_provider", "file_generation")) == set(bench.VALID_EXECUTION_MODES)

    rec_pass_short = bench.record_timing_trace(
        task_id="T-01",
        execution_mode="local_shortcut",
        status="PASS",
        stages_ms={
            "ui_ack_ms": 12.0,
            "ipc_ms": 5.0,
            "provider_ms": 0.0,
            "observe_ms": 40.0,
            "action_ms": 20.0,
            "verify_ms": 15.0,
            "total_ms": 92.0,
        },
        final_evidence_digest="a" * 64,
        provider_invoked=False,
    )
    rec_pass_ai = bench.record_timing_trace(
        task_id="T-02",
        execution_mode="true_provider",
        status="PASS",
        stages_ms={
            "ui_ack_ms": 10.0,
            "ipc_ms": 6.0,
            "provider_ms": 1200.0,
            "observe_ms": 50.0,
            "action_ms": 30.0,
            "verify_ms": 25.0,
            "total_ms": 1321.0,
        },
        final_evidence_digest="b" * 64,
        provider_invoked=True,
    )
    rec_fail = bench.record_timing_trace(
        task_id="T-03",
        execution_mode="true_provider",
        status="FAIL",
        stages_ms={
            "ui_ack_ms": 15.0,
            "ipc_ms": 4.0,
            "provider_ms": 900.0,
            "observe_ms": 45.0,
            "action_ms": 25.0,
            "verify_ms": 11.0,
            "total_ms": 1000.0,
        },
        final_evidence_digest="c" * 64,
        provider_invoked=True,
    )
    rec_blocked = bench.record_timing_trace(
        task_id="T-04",
        execution_mode="file_generation",
        status="BLOCKED",
        stages_ms={
            "ui_ack_ms": 20.0,
            "ipc_ms": 0.0,
            "provider_ms": 0.0,
            "observe_ms": 0.0,
            "action_ms": 0.0,
            "verify_ms": 0.0,
            "total_ms": 99999.0,
        },
        final_evidence_digest="",
        provider_invoked=False,
    )
    assert rec_pass_short["execution_mode"] == "local_shortcut"
    assert rec_pass_ai["provider_invoked"] is True
    assert rec_blocked["status"] == "BLOCKED"

    summary = bench.summarize_task_cohort([rec_pass_short, rec_pass_ai, rec_fail, rec_blocked])
    assert summary["total_tasks"] == 4
    assert summary["passed_count"] == 2
    assert summary["failed_count"] == 1
    assert summary["blocked_count"] == 1
    assert summary["attempted_count"] == 3
    assert summary["attempted_success_rate"] == pytest.approx(2 / 3, abs=1e-4)
    assert summary["mode_counts"]["local_shortcut"] == 1
    assert summary["mode_counts"]["true_provider"] == 2
    assert summary["mode_counts"]["file_generation"] == 1
    # Blocked 99999ms task MUST NOT pollute completed_latency_ms percentiles
    lat = summary["completed_latency_ms"]
    assert lat["sample_count"] == 2
    assert lat["p50"] < 1500.0
    assert lat["p95"] < 1500.0

    report = bench.run_cu_benchmark(runs=2, simulator=True)
    assert report["execution_mode"] == "simulator"
    assert "stage_breakdown_ms" in report
    assert "cohort_summary" in report
    assert report["cohort_summary"]["passed_count"] == 2


def test_m8_negative_rejects_negative_nan_missing_evidence_and_bad_mode() -> None:
    """Negative: rejects negative/NaN/inf durations, PASS without evidence digest, bad mode or status."""
    bench = _load_bench()
    good_stages = {k: 1.0 for k in bench.STAGE_KEYS}

    with pytest.raises(ValueError, match="negative|non-negative"):
        bench.record_timing_trace(
            task_id="T-neg",
            execution_mode="simulator",
            status="PASS",
            stages_ms={**good_stages, "action_ms": -0.5},
            final_evidence_digest="d" * 64,
        )
    for bad_val in (float("nan"), float("inf"), float("-inf"), True):
        with pytest.raises(ValueError):
            bench.record_timing_trace(
                task_id="T-badnum",
                execution_mode="simulator",
                status="PASS",
                stages_ms={**good_stages, "ipc_ms": bad_val},  # type: ignore[dict-item]
                final_evidence_digest="d" * 64,
            )
    with pytest.raises(ValueError, match="evidence"):
        bench.record_timing_trace(
            task_id="T-noev",
            execution_mode="true_provider",
            status="PASS",
            stages_ms=good_stages,
            final_evidence_digest="   ",
        )
    with pytest.raises(ValueError, match="mode"):
        bench.record_timing_trace(
            task_id="T-mode",
            execution_mode="fake_mode",
            status="FAIL",
            stages_ms=good_stages,
            final_evidence_digest="",
        )
    with pytest.raises(ValueError, match="status"):
        bench.record_timing_trace(
            task_id="T-stat",
            execution_mode="simulator",
            status="MAYBE",
            stages_ms=good_stages,
            final_evidence_digest="",
        )
    with pytest.raises(ValueError, match="task_id"):
        bench.record_timing_trace(
            task_id="  ",
            execution_mode="simulator",
            status="FAIL",
            stages_ms=good_stages,
            final_evidence_digest="",
        )
    with pytest.raises(ValueError, match="stage"):
        bench.record_timing_trace(
            task_id="T-miss",
            execution_mode="simulator",
            status="FAIL",
            stages_ms={"ui_ack_ms": 1.0},
            final_evidence_digest="",
        )


def test_m8_boundary_blocked_only_cohort_and_zero_duration() -> None:
    """Boundary: blocked-only cohort keeps coverage count while completed latency has 0 samples."""
    bench = _load_bench()
    zero_stages = {k: 0.0 for k in bench.STAGE_KEYS}
    b1 = bench.record_timing_trace(
        task_id="B-1",
        execution_mode="true_provider",
        status="BLOCKED",
        stages_ms=zero_stages,
        final_evidence_digest="",
    )
    b2 = bench.record_timing_trace(
        task_id="B-2",
        execution_mode="local_shortcut",
        status="NOT_RUN",
        stages_ms=zero_stages,
        final_evidence_digest="",
    )
    summary = bench.summarize_task_cohort([b1, b2])
    assert summary["total_tasks"] == 2
    assert summary["blocked_count"] == 1
    assert summary["not_run_count"] == 1
    assert summary["attempted_count"] == 0
    assert summary["attempted_success_rate"] is None
    assert summary["completed_latency_ms"]["sample_count"] == 0
    assert summary["completed_latency_ms"]["p50"] == 0.0


def test_m8_cli_resilience_emits_execution_mode_and_cohort() -> None:
    """CLI Resilience: --simulator --runs 2 --json includes execution_mode and cohort_summary."""
    proc = subprocess.run(  # nosec B603
        [sys.executable, str(BENCH_PATH), "--simulator", "--runs", "2", "--json"],
        capture_output=True,
        text=True,
        timeout=30,
        shell=False,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["execution_mode"] == "simulator"
    assert payload["cohort_summary"]["total_tasks"] == 2
    assert set(bench_keys := payload["stage_breakdown_ms"].keys()) >= {"ui_ack_ms", "observe_ms", "action_ms", "verify_ms", "total_ms"}
    assert len(bench_keys) >= 5
