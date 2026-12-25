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


def test_m2_positive_correlated_transport_trace_sample_and_dto() -> None:
    """Positive: SessionTelemetryDTO keeps backward defaults and TraceSample correlates transport events."""
    contracts = importlib.import_module("tools.computer_use.contracts")
    bench = _load_bench()

    # Existing positional/keyword constructor remains backward compatible
    legacy = contracts.SessionTelemetryDTO(
        observe_ms=1.0,
        ttfa_ms=2.0,
        plan_ms=3.0,
        act_ms=4.0,
        verify_ms=5.0,
        total_ms=15.0,
        turns=1,
        ai_calls=1,
        tokens_in=10,
        tokens_out=5,
        self_healed_count=0,
        execution_mode="true_provider",
    )
    assert legacy.provider_invoked is False
    assert legacy.outcome == "PASS"
    assert legacy.first_effect_ns is None
    assert legacy.verified_ns is None
    assert legacy.stage_timestamps_ns == ()

    sample = bench.validate_trace_sample(
        attempt_id="att-001",
        execution_mode="true_provider",
        requested_outcome="PASS",
        transport_event={
            "attempt_id": "att-001",
            "kind": "provider_response",
            "sent_ns": 1_000_000,
            "received_ns": 5_000_000,
        },
        stage_timestamps_ns=(
            ("start_ns", 1_000_000),
            ("provider_response_ns", 5_000_000),
            ("first_effect_ns", 6_500_000),
            ("verified_ns", 8_000_000),
        ),
        final_evidence_digest="a" * 64,
        ack_received=True,
    )
    assert isinstance(sample, bench.TraceSample)
    assert sample.attempt_id == "att-001"
    assert sample.provider_invoked is True
    assert sample.outcome == "PASS"
    assert sample.first_effect_ns == 6_500_000
    assert sample.verified_ns == 8_000_000
    from dataclasses import FrozenInstanceError
    with pytest.raises(FrozenInstanceError):
        sample.outcome = "FAIL"  # type: ignore[misc]
    # Wrong kind, bool timestamps, non-int timestamps, and negative/regressed timestamps must not correlate
    for bad_ev in (
        {"attempt_id": "att-001", "kind": "other", "sent_ns": 1, "received_ns": 2},
        {"attempt_id": "att-001", "kind": "provider_response", "sent_ns": True, "received_ns": 2},
        {"attempt_id": "att-001", "kind": "provider_response", "sent_ns": 1, "received_ns": False},
        {"attempt_id": "att-001", "kind": "provider_response", "sent_ns": "1", "received_ns": 2},
        {"attempt_id": "att-001", "kind": "provider_response", "sent_ns": 1, "received_ns": 2.5},
        {"attempt_id": "att-001", "kind": "provider_response", "sent_ns": 10, "received_ns": 5},
    ):
        assert bench._is_correlated_provider_event("att-001", bad_ev) is False
    for bad_ts in (True, "100", -1):
        with pytest.raises(ValueError, match="non-negative integer"):
            bench.validate_trace_sample(
                attempt_id="att-badts",
                execution_mode="local_shortcut",
                requested_outcome="PASS",
                stage_timestamps_ns=(("start_ns", bad_ts),),  # type: ignore[arg-type]
                final_evidence_digest="a" * 64,
                ack_received=True,
            )


def test_m2_negative_missing_host_response_dry_run_and_lost_ack() -> None:
    """Negative: missing host response yields BLOCKED (never invoked), rejects dry-run live claims and lost ack."""
    bench = _load_bench()

    # Missing host response in true_provider mode -> BLOCKED, provider_invoked=False
    blocked = bench.validate_trace_sample(
        attempt_id="att-blocked",
        execution_mode="true_provider",
        requested_outcome="PASS",
        transport_event=None,
        stage_timestamps_ns=(("start_ns", 100),),
        final_evidence_digest="a" * 64,
        ack_received=True,
    )
    assert blocked.provider_invoked is False
    assert blocked.outcome == "BLOCKED"
    assert blocked.first_effect_ns is None
    assert blocked.verified_ns is None

    # Mismatched transport correlation ID -> still BLOCKED, never invoked
    mismatch = bench.validate_trace_sample(
        attempt_id="att-1",
        execution_mode="true_provider",
        requested_outcome="PASS",
        transport_event={
            "attempt_id": "att-other",
            "kind": "provider_response",
            "sent_ns": 100,
            "received_ns": 200,
        },
        final_evidence_digest="a" * 64,
        ack_received=True,
    )
    assert mismatch.provider_invoked is False
    assert mismatch.outcome == "BLOCKED"

    # Dry run or simulator cannot claim provider_invoked=True
    with pytest.raises(ValueError, match="dry|simulator"):
        bench.validate_trace_sample(
            attempt_id="att-sim",
            execution_mode="simulator",
            requested_outcome="PASS",
            transport_event={
                "attempt_id": "att-sim",
                "kind": "provider_response",
                "sent_ns": 100,
                "received_ns": 200,
            },
            dry_run=True,
            final_evidence_digest="a" * 64,
            ack_received=True,
        )

    # Lost acknowledgement cannot produce PASS
    with pytest.raises(ValueError, match="ack"):
        bench.validate_trace_sample(
            attempt_id="att-noack",
            execution_mode="local_shortcut",
            requested_outcome="PASS",
            final_evidence_digest="a" * 64,
            ack_received=False,
        )

    # Non-monotonic stage timestamps rejected
    with pytest.raises(ValueError, match="monotonic"):
        bench.validate_trace_sample(
            attempt_id="att-clock",
            execution_mode="local_shortcut",
            requested_outcome="PASS",
            stage_timestamps_ns=(
                ("start_ns", 500),
                ("first_effect_ns", 400),
            ),
            final_evidence_digest="a" * 64,
            ack_received=True,
        )

    # Duplicate task_id in cohort rejected
    zero_stages = {k: 1.0 for k in bench.STAGE_KEYS}
    r1 = bench.record_timing_trace(
        task_id="DUP-1",
        execution_mode="local_shortcut",
        status="PASS",
        stages_ms=zero_stages,
        final_evidence_digest="e" * 64,
    )
    r2 = bench.record_timing_trace(
        task_id="DUP-1",
        execution_mode="local_shortcut",
        status="PASS",
        stages_ms=zero_stages,
        final_evidence_digest="e" * 64,
    )
    with pytest.raises(ValueError, match="duplicate"):
        bench.summarize_task_cohort([r1, r2])


def test_m2_boundary_empty_cohort_and_live_mode_no_host_response() -> None:
    """Boundary: empty cohort yields zero denominators; --live without host response is BLOCKED not invoked."""
    bench = _load_bench()
    empty = bench.summarize_task_cohort([])
    assert empty["total_tasks"] == 0
    assert empty["attempted_count"] == 0
    assert empty["attempted_success_rate"] is None
    assert empty["provider_invoked_count"] == 0
    assert empty["completed_latency_ms"]["sample_count"] == 0

    live_rep = bench.run_cu_benchmark(runs=1, simulator=False)
    assert live_rep["cohort_summary"]["provider_invoked_count"] == 0
    assert live_rep["cohort_summary"]["blocked_count"] == 1
    assert live_rep["cohort_summary"]["completed_latency_ms"]["sample_count"] == 0
    assert live_rep["cohort_summary"]["passed_count"] == 0


def test_m2_cli_resilience_live_flag_reports_blocked_honestly() -> None:
    """CLI Resilience: --live --runs 1 --json never fabricates a provider invocation without host response."""
    proc = subprocess.run(  # nosec B603
        [sys.executable, str(BENCH_PATH), "--live", "--runs", "1", "--json"],
        capture_output=True,
        text=True,
        timeout=30,
        shell=False,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["execution_mode"] == "true_provider"
    assert payload["cohort_summary"]["provider_invoked_count"] == 0
    assert payload["cohort_summary"]["blocked_count"] == 1
    assert payload["cohort_summary"]["completed_latency_ms"]["sample_count"] == 0


def test_m20_positive_hit_point_live_norm999_endpoints_crop_padding_and_retina() -> None:
    """Positive: preserves norm1000, maps Live 0..999 on 3840x2160 to 3839x2159, inverts scale/crop/padding/origin."""
    from dataclasses import FrozenInstanceError

    cmap = _load_map()
    assert hasattr(cmap, "HitPoint")
    assert hasattr(cmap, "map_live_point_to_global")

    # 3840x2160 Live endpoint (999, 999) MUST resolve to exact (3839.0, 2159.0)
    end_pt = cmap.map_live_point_to_global(
        999,
        999,
        coord_space="live_norm999",
        display_id="DISP-4K",
        display_bounds=(0, 0, 3840, 2160),
        frame_size=(3840, 2160),
        scale=1.0,
        expected_geometry_hash="g1",
        actual_geometry_hash="g1",
    )
    assert isinstance(end_pt, cmap.HitPoint)
    assert end_pt.display_id == "DISP-4K"
    assert end_pt.logical_x == 3839.0
    assert end_pt.logical_y == 2159.0
    assert len(end_pt.transform_hash) == 16
    with pytest.raises(FrozenInstanceError):
        end_pt.logical_x = 0.0  # type: ignore[misc]

    # Four corners on fractional Retina scale 1.5x with negative secondary display origin
    corners = [
        (0, 0, -1920.0, -1080.0),
        (999, 0, -1920.0 + (1200 - 1) / 1.5, -1080.0),
        (0, 999, -1920.0, -1080.0 + (900 - 1) / 1.5),
        (999, 999, -1920.0 + (1200 - 1) / 1.5, -1080.0 + (900 - 1) / 1.5),
    ]
    for lx, ly, exp_x, exp_y in corners:
        pt = cmap.map_live_point_to_global(
            lx,
            ly,
            coord_space="live_norm999",
            display_id="DISP-NEG",
            display_bounds=(-1920, -1080, 1920, 1080),
            frame_size=(1200, 900),
            scale=1.5,
            window_origin=(0.0, 0.0),
        )
        assert pt.logical_x == pytest.approx(exp_x, abs=0.01)
        assert pt.logical_y == pytest.approx(exp_y, abs=0.01)

    # Crop + padding inversion on moved window
    cropped_pt = cmap.map_live_point_to_global(
        500,
        500,
        coord_space="pixels",
        display_id="DISP-MAIN",
        display_bounds=(0, 0, 1920, 1080),
        frame_size=(1000, 1000),
        scale=2.0,
        crop_box=(200.0, 100.0, 800.0, 800.0),
        padding=(100.0, 100.0, 100.0, 100.0),
        window_origin=(50.0, 40.0),
    )
    # unpadded = (400, 400) inside content (800, 800) -> crop (600, 500) -> /2 = (300, 250) -> + origin = (350, 290)
    assert cropped_pt.logical_x == pytest.approx(350.0, abs=0.5)
    assert cropped_pt.logical_y == pytest.approx(290.0, abs=0.5)

    # Existing norm1000 helper remains intact
    gx, gy = cmap.map_screenshot_to_global(
        500, 500, screenshot_size=(1000, 1000), display_bounds=(0, 0, 1000, 1000), coord_space="norm1000"
    )
    assert (gx, gy) == (500, 500)


def test_m20_negative_rejects_nan_inf_out_of_frame_and_obsolete_geometry() -> None:
    """Negative: rejects NaN, Inf, bool, out-of-frame coords, letterbox hits, and stale geometry before clamping."""
    cmap = _load_map()

    for bad_xy in ((float("nan"), 10), (10, float("inf")), (float("-inf"), 10), (True, 10), (-1, 10), (1000, 10), (10, 1000)):
        with pytest.raises(ValueError):
            cmap.map_live_point_to_global(
                bad_xy[0],  # type: ignore[arg-type]
                bad_xy[1],
                coord_space="live_norm999",
                display_id="D1",
                display_bounds=(0, 0, 1920, 1080),
                frame_size=(1920, 1080),
            )

    # Obsolete geometry hash rejected
    with pytest.raises(ValueError, match="geometry|obsolete|stale"):
        cmap.map_live_point_to_global(
            100,
            100,
            coord_space="live_norm999",
            display_id="D1",
            display_bounds=(0, 0, 1920, 1080),
            frame_size=(1920, 1080),
            expected_geometry_hash="old-geom",
            actual_geometry_hash="new-geom",
        )

    # Pixel click inside padding rejected (never clamped into window!)
    with pytest.raises(ValueError, match="padding|frame"):
        cmap.map_live_point_to_global(
            5,
            500,
            coord_space="pixels",
            display_id="D1",
            display_bounds=(0, 0, 1920, 1080),
            frame_size=(1000, 1000),
            padding=(20.0, 20.0, 20.0, 20.0),
        )

    # Moved window pushing point outside display bounds rejected
    with pytest.raises(ValueError, match="display|bounds"):
        cmap.map_live_point_to_global(
            999,
            999,
            coord_space="live_norm999",
            display_id="D1",
            display_bounds=(0, 0, 1000, 1000),
            frame_size=(800, 800),
            window_origin=(500.0, 500.0),
        )


def test_m20_boundary_invalid_scale_padding_display_id_and_norm1000_bounds() -> None:
    """Boundary: rejects non-positive scale, excessive padding, empty display_id, and out-of-range pixels/norm1000."""
    cmap = _load_map()

    with pytest.raises(ValueError, match="scale"):
        cmap.map_live_point_to_global(
            0, 0, display_id="D1", display_bounds=(0, 0, 800, 600), frame_size=(800, 600), scale=0.0
        )
    with pytest.raises(ValueError, match="display_id"):
        cmap.map_live_point_to_global(
            0, 0, display_id="  ", display_bounds=(0, 0, 800, 600), frame_size=(800, 600)
        )
    with pytest.raises(ValueError, match="padding"):
        cmap.map_live_point_to_global(
            0, 0, coord_space="pixels", display_id="D1", display_bounds=(0, 0, 800, 600), frame_size=(100, 100), padding=(60.0, 0.0, 60.0, 0.0)
        )
    with pytest.raises(ValueError, match="out-of-frame|bounds"):
        cmap.map_live_point_to_global(
            1001, 0, coord_space="norm1000", display_id="D1", display_bounds=(0, 0, 800, 600), frame_size=(800, 600)
        )
    with pytest.raises(ValueError, match="out-of-frame|bounds"):
        cmap.map_live_point_to_global(
            800, 0, coord_space="pixels", display_id="D1", display_bounds=(0, 0, 800, 600), frame_size=(800, 600)
        )
    with pytest.raises(ValueError, match="coord_space"):
        cmap.map_live_point_to_global(
            0, 0, coord_space="bad", display_id="D1", display_bounds=(0, 0, 800, 600), frame_size=(800, 600)  # type: ignore[arg-type]
        )


def test_m20_resilience_swift_live_norm999_helper_matches_python() -> None:
    """Resilience: WindowCapture.swift declares matching Live 0..999 endpoint math for 3840x2160."""
    win_src = REPO_ROOT / "desktop" / "mac" / "WindowCapture.swift"
    text = win_src.read_text(encoding="utf-8")
    assert "mapLiveNorm999ToPixel" in text
    assert "999.0" in text
    cmap = _load_map()
    pt = cmap.map_live_point_to_global(
        0, 0, coord_space="live_norm999", display_id="D1", display_bounds=(0, 0, 3840, 2160), frame_size=(3840, 2160)
    )
    assert (pt.logical_x, pt.logical_y) == (0.0, 0.0)
    # Different window origin produces distinct transform_hash
    pt_moved = cmap.map_live_point_to_global(
        0, 0, coord_space="live_norm999", display_id="D1", display_bounds=(0, 0, 3840, 2160), frame_size=(3840, 2160), window_origin=(10.0, 20.0)
    )
    assert pt.transform_hash != pt_moved.transform_hash
