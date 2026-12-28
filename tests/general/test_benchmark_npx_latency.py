#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-Scenario Deterministic Unit Tests for scripts/benchmark_npx_latency.py."""

import dataclasses
import json
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.slow

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import scripts.benchmark_npx_latency as bench
from tools.lint.npm_package_budget_sentinel import BUDGET_PROFILES
from scripts.benchmark_npx_latency import (
    LatencyStats,
    compute_percentile,
    evaluate_slo,
    format_markdown_summary,
    format_report_dict,
    main,
    summarize_samples,
)


class TestNpxLatencyBenchmark:
    def test_benchmark_positive_percentiles_frozen_dtos_and_slo_pass(self):
        samples = [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.2]
        assert compute_percentile(samples, 50.0) == 0.6
        assert compute_percentile(samples, 90.0) == 1.0
        assert compute_percentile(samples, 100.0) == 1.2
        stats = summarize_samples(samples)
        assert stats.runs == 10
        assert stats.min_sec == 0.2
        assert stats.p50_sec == 0.6
        assert stats.p90_sec == 1.0
        assert stats.max_sec == 1.2

        report = evaluate_slo(
            package_name="@teevee98/synapse-hub",
            tarball_bytes=1_800_000,
            cold_samples=[1.2, 1.4, 3.0],
            warm_samples=[0.4, 1.5, 1.5],
            native_samples=[0.08, 0.09, 0.10],
            python_samples=[0.18, 0.20, 0.22],
            cold_p50_budget_sec=3.0,
            warm_p50_budget_sec=1.5,
        )
        assert report.slo_passed is True
        assert report.violations == ()
        assert report.cold_install.p50_sec == 1.4
        assert report.warm_install.p50_sec == 1.5
        md = format_markdown_summary(report)
        assert "PASS" in md
        assert "@teevee98/synapse-hub" in md
        as_dict = format_report_dict(report)
        assert as_dict["slo_passed"] is True
        assert as_dict["tarball_bytes"] == 1_800_000

        with pytest.raises(dataclasses.FrozenInstanceError):
            stats.runs = 99  # type: ignore[misc]
        with pytest.raises(dataclasses.FrozenInstanceError):
            report.slo_passed = False  # type: ignore[misc]

    def test_benchmark_negative_slo_violation_recorded(self):
        report = evaluate_slo(
            package_name="@teevee98/synapse-hub",
            tarball_bytes=1_800_000,
            cold_samples=[3.5, 4.0, 4.2],
            warm_samples=[1.8, 2.0, 2.1],
            native_samples=[0.1, 0.1, 0.1],
            python_samples=[0.2, 0.2, 0.2],
            cold_p50_budget_sec=3.0,
            warm_p50_budget_sec=1.5,
        )
        assert report.slo_passed is False
        assert len(report.violations) == 2
        assert any("cold_install" in v for v in report.violations)
        assert any("warm_install" in v for v in report.violations)
        assert "FAIL" in format_markdown_summary(report)

    def test_benchmark_boundary_empty_and_invalid_args(self):
        with pytest.raises(ValueError):
            compute_percentile([], 50.0)
        with pytest.raises(ValueError):
            compute_percentile([1.0], 0.0)
        with pytest.raises(ValueError):
            compute_percentile([1.0], -5.0)
        with pytest.raises(ValueError):
            compute_percentile([1.0], 101.0)
        with pytest.raises(ValueError):
            summarize_samples([])
        with pytest.raises(ValueError):
            evaluate_slo("@teevee98/synapse-hub", 1000, [1.0], [0.5], [0.1], [0.2], cold_p50_budget_sec=0.0)
        with pytest.raises(ValueError):
            evaluate_slo("@teevee98/synapse-hub", 1000, [1.0], [0.5], [0.1], [0.2], warm_p50_budget_sec=-1.0)

    def test_benchmark_cli_resilience_deterministic_slo_and_live_json(self, capsys, tmp_path, monkeypatch):
        # 1. Live single-run benchmark verifies the P2 tarball limit and valid telemetry JSON
        rc = main(["--repo-root", str(REPO_ROOT), "--runs", "1", "--json"])
        payload = json.loads(capsys.readouterr().out)
        assert rc == 0, f"Single-run benchmark failed: {payload}"
        assert payload["tarball_bytes"] <= BUDGET_PROFILES["p2"].max_tarball_bytes
        assert payload["runs"] == 1
        assert payload["cold_install"]["p50_sec"] > 0.0
        assert payload["warm_install"]["p50_sec"] > 0.0
        assert payload["launcher_native"]["p50_sec"] > 0.0
        assert payload["launcher_python"]["p50_sec"] > 0.0

        # 2. Deterministic --check-slo pass & fail behavior via mocked report
        ok_rep = evaluate_slo("@teevee98/synapse-hub", 1_800_000, [1.0], [0.5], [0.05], [0.15])
        fail_rep = evaluate_slo("@teevee98/synapse-hub", 1_800_000, [4.0], [2.0], [0.05], [0.15])
        monkeypatch.setattr(bench, "run_benchmark", lambda **kw: ok_rep)
        assert main(["--check-slo", "--markdown"]) == 0
        assert "PASS" in capsys.readouterr().out

        monkeypatch.setattr(bench, "run_benchmark", lambda **kw: fail_rep)
        assert main(["--check-slo", "--json"]) == 1
        assert json.loads(capsys.readouterr().out)["slo_passed"] is False

        # 3. Negative CLI arg error handling
        monkeypatch.undo()
        rc_bad = main(["--repo-root", str(tmp_path), "--runs", "0", "--json"])
        err = json.loads(capsys.readouterr().out)
        assert rc_bad == 1
        assert err["slo_passed"] is False
        assert isinstance(LatencyStats(1, 0.1, 0.1, 0.1, 0.1), LatencyStats)

    def test_timed_run_contracts_and_error_detail(self, tmp_path, monkeypatch):
        import subprocess
        from types import SimpleNamespace

        seen_kwargs: dict[str, object] = {}
        ticks = iter([10.0, 10.25])
        monkeypatch.setattr(bench.time, "perf_counter", lambda: next(ticks))

        def _ok_run(cmd, **kwargs):
            seen_kwargs.update(kwargs)
            return SimpleNamespace(returncode=0, stdout="ok", stderr="")

        monkeypatch.setattr(subprocess, "run", _ok_run)
        elapsed = bench._timed_run(["echo", "hi"], cwd=tmp_path, env={})
        assert seen_kwargs["capture_output"] is True
        assert seen_kwargs["text"] is True
        assert seen_kwargs["check"] is False
        assert elapsed == pytest.approx(0.25)

        ticks_err = iter([20.0, 20.1])
        monkeypatch.setattr(bench.time, "perf_counter", lambda: next(ticks_err))
        monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1, stdout="", stderr="bench_err_msg"))
        with pytest.raises(RuntimeError, match="bench_err_msg"):
            bench._timed_run(["false"], cwd=tmp_path, env={})
