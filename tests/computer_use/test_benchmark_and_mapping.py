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
