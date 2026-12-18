#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
scripts/benchmark_npx_latency.py — Cold/Warm NPM Install & Launcher Latency Benchmark
--------------------------------------------------------------------------------------
Measures repeatable cold-cache vs warm-cache tarball extraction/install and CLI launcher
startup latency across N runs (default: 10), computing p50/p90 metrics and enforcing
the P3 performance SLO (cold p50 <= 3.0s, warm p50 <= 1.5s).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class LatencyStats:
    runs: int
    min_sec: float
    p50_sec: float
    p90_sec: float
    max_sec: float


@dataclass(frozen=True)
class StartupLatencyBudgets:
    local_native_p50_ms: float = 100.0
    local_native_p90_ms: float = 150.0
    python_version_p50_ms: float = 350.0
    warm_npx_native_p50_ms: float = 450.0
    warm_npx_native_p90_ms: float = 600.0
    cold_install_p50_sec: float = 2.5
    cold_install_p90_sec: float = 3.0
    max_p90_regression_pct: float = 15.0


@dataclass(frozen=True)
class StartupLaneSummary:
    lane: str
    runs: int
    min_ms: float
    p50_ms: float
    p90_ms: float
    max_ms: float
    output_verified: bool
    baseline_p90_delta_pct: Optional[float] = None


@dataclass(frozen=True)
class StartupSloEvaluationResult:
    package_name: str
    tarball_bytes: int
    runtime_versions: Dict[str, str]
    lanes: Dict[str, StartupLaneSummary]
    budgets: StartupLatencyBudgets
    slo_passed: bool
    violations: tuple[str, ...]


@dataclass(frozen=True)
class NpxBenchmarkReport:
    package_name: str
    tarball_bytes: int
    runs: int
    cold_install: LatencyStats
    warm_install: LatencyStats
    launcher_native: LatencyStats
    launcher_python: LatencyStats
    cold_p50_budget_sec: float
    warm_p50_budget_sec: float
    slo_passed: bool
    violations: tuple[str, ...]
    startup_evaluation: Optional[StartupSloEvaluationResult] = None


def evaluate_startup_slo(
    package_name: str,
    tarball_bytes: int,
    runtime_versions: Dict[str, str],
    lane_samples_ms: Dict[str, Sequence[float]],
    lane_output_verified: Dict[str, bool],
    budgets: StartupLatencyBudgets,
    baseline_p90_ms: Optional[Dict[str, float]] = None,
) -> StartupSloEvaluationResult:
    """Evaluates measured latency lanes against p50/p90 budgets and optional >15% p90 regression cap."""
    budget_fields = (
        ("local_native_p50_ms", budgets.local_native_p50_ms),
        ("local_native_p90_ms", budgets.local_native_p90_ms),
        ("python_version_p50_ms", budgets.python_version_p50_ms),
        ("warm_npx_native_p50_ms", budgets.warm_npx_native_p50_ms),
        ("warm_npx_native_p90_ms", budgets.warm_npx_native_p90_ms),
        ("cold_install_p50_sec", budgets.cold_install_p50_sec),
        ("cold_install_p90_sec", budgets.cold_install_p90_sec),
        ("max_p90_regression_pct", budgets.max_p90_regression_pct),
    )
    for field_name, val in budget_fields:
        if val <= 0.0:
            raise ValueError(f"Startup SLO budget '{field_name}' must be positive, got {val}")
    if not lane_samples_ms:
        raise ValueError("lane_samples_ms must be non-empty")

    lanes: Dict[str, StartupLaneSummary] = {}
    violations: List[str] = []
    baselines = baseline_p90_ms or {}

    lane_limits_ms: Dict[str, tuple[Optional[float], Optional[float]]] = {
        "local_version": (budgets.local_native_p50_ms, budgets.local_native_p90_ms),
        "local_help": (budgets.local_native_p50_ms, budgets.local_native_p90_ms),
        "local_js_lint": (budgets.local_native_p50_ms, budgets.local_native_p90_ms),
        "python_version": (budgets.python_version_p50_ms, None),
        "warm_npx_native": (budgets.warm_npx_native_p50_ms, budgets.warm_npx_native_p90_ms),
        "cold_install": (budgets.cold_install_p50_sec * 1000.0, budgets.cold_install_p90_sec * 1000.0),
    }

    for lane_name, samples in lane_samples_ms.items():
        if not samples:
            raise ValueError(f"samples for lane '{lane_name}' must be non-empty")
        ordered = sorted(float(s) for s in samples)
        p50 = compute_percentile(ordered, 50.0)
        p90 = compute_percentile(ordered, 90.0)
        verified = bool(lane_output_verified.get(lane_name, False))

        delta_pct: Optional[float] = None
        base_p90 = baselines.get(lane_name)
        if base_p90 is not None and base_p90 > 0.0:
            delta_pct = round(((p90 - base_p90) / base_p90) * 100.0, 2)
            if delta_pct > budgets.max_p90_regression_pct:
                violations.append(
                    f"{lane_name} p90 regression +{delta_pct:.2f}% exceeds {budgets.max_p90_regression_pct:.1f}% cap "
                    f"({p90:.1f}ms vs baseline {base_p90:.1f}ms)"
                )

        if not verified:
            violations.append(f"{lane_name} failed output_verified check")

        p50_cap, p90_cap = lane_limits_ms.get(lane_name, (None, None))
        if p50_cap is not None and p50 > p50_cap:
            violations.append(f"{lane_name} p50 {p50:.1f}ms exceeds SLO {p50_cap:.1f}ms")
        if p90_cap is not None and p90 > p90_cap:
            violations.append(f"{lane_name} p90 {p90:.1f}ms exceeds SLO {p90_cap:.1f}ms")

        lanes[lane_name] = StartupLaneSummary(
            lane=lane_name,
            runs=len(ordered),
            min_ms=round(ordered[0], 2),
            p50_ms=round(p50, 2),
            p90_ms=round(p90, 2),
            max_ms=round(ordered[-1], 2),
            output_verified=verified,
            baseline_p90_delta_pct=delta_pct,
        )

    return StartupSloEvaluationResult(
        package_name=package_name,
        tarball_bytes=tarball_bytes,
        runtime_versions=dict(runtime_versions),
        lanes=lanes,
        budgets=budgets,
        slo_passed=(len(violations) == 0),
        violations=tuple(violations),
    )


def compute_percentile(samples: Sequence[float], pct: float) -> float:
    """Computes nearest-rank percentile for a non-empty sequence of non-negative timings."""
    if not samples:
        raise ValueError("samples must be non-empty")
    if pct <= 0.0 or pct > 100.0:
        raise ValueError("pct must be in (0, 100]")
    ordered = sorted(float(s) for s in samples)
    rank = max(1, math.ceil((pct / 100.0) * len(ordered)))
    return round(ordered[rank - 1], 4)


def summarize_samples(samples: Sequence[float]) -> LatencyStats:
    """Builds min/p50/p90/max summary from timing samples."""
    if not samples:
        raise ValueError("samples must be non-empty")
    ordered = sorted(float(s) for s in samples)
    return LatencyStats(
        runs=len(ordered),
        min_sec=round(ordered[0], 4),
        p50_sec=compute_percentile(ordered, 50.0),
        p90_sec=compute_percentile(ordered, 90.0),
        max_sec=round(ordered[-1], 4),
    )


def evaluate_slo(
    package_name: str,
    tarball_bytes: int,
    cold_samples: Sequence[float],
    warm_samples: Sequence[float],
    native_samples: Sequence[float],
    python_samples: Sequence[float],
    cold_p50_budget_sec: float = 3.0,
    warm_p50_budget_sec: float = 1.5,
) -> NpxBenchmarkReport:
    """Evaluates measured latency distributions against P3 cold/warm p50 SLO budgets."""
    if cold_p50_budget_sec <= 0.0 or warm_p50_budget_sec <= 0.0:
        raise ValueError("SLO budgets must be positive")
    cold = summarize_samples(cold_samples)
    warm = summarize_samples(warm_samples)
    native = summarize_samples(native_samples)
    py_boot = summarize_samples(python_samples)

    violations: List[str] = []
    if cold.p50_sec > cold_p50_budget_sec:
        violations.append(f"cold_install p50 {cold.p50_sec:.3f}s exceeds SLO {cold_p50_budget_sec:.3f}s")
    if warm.p50_sec > warm_p50_budget_sec:
        violations.append(f"warm_install p50 {warm.p50_sec:.3f}s exceeds SLO {warm_p50_budget_sec:.3f}s")

    return NpxBenchmarkReport(
        package_name=package_name,
        tarball_bytes=tarball_bytes,
        runs=cold.runs,
        cold_install=cold,
        warm_install=warm,
        launcher_native=native,
        launcher_python=py_boot,
        cold_p50_budget_sec=cold_p50_budget_sec,
        warm_p50_budget_sec=warm_p50_budget_sec,
        slo_passed=(len(violations) == 0),
        violations=tuple(violations),
    )


def _timed_run(cmd: Sequence[str], cwd: Path, env: Dict[str, str], timeout: float = 60.0) -> float:
    start = time.perf_counter()
    proc = subprocess.run(
        list(cmd),
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    elapsed = time.perf_counter() - start
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"Benchmark command failed ({proc.returncode}): {' '.join(cmd)} -> {detail}")
    return elapsed


def _timed_run_verified(
    cmd: Sequence[str],
    cwd: Path,
    env: Dict[str, str],
    expected_substrings: Sequence[str] = (),
    timeout: float = 60.0,
) -> tuple[float, bool]:
    start = time.perf_counter()
    proc = subprocess.run(
        list(cmd),
        cwd=str(cwd),
        env=dict(env, PYTHONIOENCODING="utf-8"),
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    elapsed = time.perf_counter() - start
    stdout = proc.stdout.decode("utf-8")
    stderr = proc.stderr.decode("utf-8")
    if proc.returncode != 0:
        detail = (stderr or stdout).strip()
        raise RuntimeError(f"Benchmark command failed ({proc.returncode}): {' '.join(cmd)} -> {detail}")
    combined = stdout + stderr
    verified = all(marker in combined for marker in expected_substrings)
    return elapsed, verified


def _collect_runtime_versions(npm_bin: str) -> Dict[str, str]:
    versions: Dict[str, str] = {
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
    }
    node_bin = shutil.which("node")
    if node_bin:
        try:
            proc = subprocess.run([node_bin, "--version"], capture_output=True, text=True, timeout=5.0, check=False)
            if proc.returncode == 0:
                versions["node"] = proc.stdout.strip()
        except OSError as exc:
            versions["node"] = f"unavailable ({type(exc).__name__})"
    try:
        proc = subprocess.run([npm_bin, "--version"], capture_output=True, text=True, timeout=5.0, check=False)
        if proc.returncode == 0:
            versions["npm"] = proc.stdout.strip()
    except OSError as exc:
        versions["npm"] = f"unavailable ({type(exc).__name__})"
    return versions


def run_benchmark(
    repo_root: Path,
    runs: int = 10,
    cold_p50_budget_sec: float = 3.0,
    warm_p50_budget_sec: float = 1.5,
    startup_budgets: Optional[StartupLatencyBudgets] = None,
    baseline_p90_ms: Optional[Dict[str, float]] = None,
) -> NpxBenchmarkReport:
    """Packs tarball once and benchmarks cold-cache install, warm-cache install, and CLI startup lanes."""
    if runs <= 0:
        raise ValueError("runs must be positive")
    npm_bin = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm_bin:
        raise RuntimeError("npm executable not found on PATH")

    base_env = dict(os.environ)
    base_env.pop("PYTHONPATH", None)
    base_env.pop("SYNAPSE_LANG", None)
    base_env["AGENT_QA_OFFLINE"] = "1"
    base_env["NO_COLOR"] = "1"
    runtime_versions = _collect_runtime_versions(npm_bin)
    budgets = startup_budgets or StartupLatencyBudgets(
        cold_install_p50_sec=cold_p50_budget_sec,
        cold_install_p90_sec=max(3.0, cold_p50_budget_sec),
    )

    with tempfile.TemporaryDirectory(prefix="synapse_npx_bench_") as td:
        tdp = Path(td)
        pack_dir = tdp / "pack"
        pack_dir.mkdir(parents=True)

        pack_timeout = 120.0 if os.name == "nt" else 60.0
        pack_proc = subprocess.run(
            [npm_bin, "pack", "--pack-destination", str(pack_dir), "--json"],
            cwd=str(repo_root),
            env=base_env,
            capture_output=True,
            text=True,
            timeout=pack_timeout,
            check=False,
        )
        if pack_proc.returncode != 0:
            raise RuntimeError(f"npm pack failed: {(pack_proc.stderr or pack_proc.stdout).strip()}")
        pack_info = json.loads(pack_proc.stdout)[0]
        pkg_name = str(pack_info.get("name") or "@teevee98/synapse-hub")
        tarball_path = pack_dir / str(pack_info["filename"])
        tarball_bytes = tarball_path.stat().st_size

        cold_samples: List[float] = []
        warm_samples: List[float] = []
        native_samples: List[float] = []
        python_samples: List[float] = []

        local_version_ms: List[float] = []
        local_help_ms: List[float] = []
        local_js_lint_ms: List[float] = []
        python_version_ms: List[float] = []
        warm_npx_native_ms: List[float] = []

        lane_verified: Dict[str, bool] = {
            "local_version": True,
            "local_help": True,
            "local_js_lint": True,
            "python_version": True,
            "warm_npx_native": True,
            "cold_install": True,
        }

        warm_cache = tdp / "warm_cache"
        warm_cache.mkdir()
        warm_seed_prefix = tdp / "warm_seed"
        warm_seed_prefix.mkdir()
        _timed_run(
            [npm_bin, "install", "--prefix", str(warm_seed_prefix), "--cache", str(warm_cache), "--offline", "--no-audit", "--no-fund", str(tarball_path)],
            cwd=tdp,
            env=base_env,
            timeout=pack_timeout,
        )

        bin_name = "agent-qa.cmd" if sys.platform == "win32" else "agent-qa"
        installed_bin = warm_seed_prefix / "node_modules" / ".bin" / bin_name
        installed_cli_py = warm_seed_prefix / "node_modules" / "@teevee98" / "synapse-hub" / "tools" / "core" / "cli.py"

        js_fixture_dir = tdp / "js_fixture" / "tests"
        js_fixture_dir.mkdir(parents=True)
        (js_fixture_dir / "smoke.spec.ts").write_text(
            "import { test, expect } from '@playwright/test';\n"
            "test('smoke', async ({ page }) => {\n"
            "  await expect(page.getByTestId('ready')).toBeVisible();\n"
            "});\n",
            encoding="utf-8",
        )

        for idx in range(runs):
            cold_cache = tdp / f"cold_cache_{idx}"
            cold_prefix = tdp / f"cold_prefix_{idx}"
            cold_cache.mkdir()
            cold_prefix.mkdir()
            cold_samples.append(
                _timed_run(
                    [npm_bin, "install", "--prefix", str(cold_prefix), "--cache", str(cold_cache), "--offline", "--no-audit", "--no-fund", str(tarball_path)],
                    cwd=tdp,
                    env=base_env,
                    timeout=pack_timeout,
                )
            )

            warm_prefix = tdp / f"warm_prefix_{idx}"
            warm_prefix.mkdir()
            warm_samples.append(
                _timed_run(
                    [npm_bin, "install", "--prefix", str(warm_prefix), "--cache", str(warm_cache), "--offline", "--no-audit", "--no-fund", str(tarball_path)],
                    cwd=tdp,
                    env=base_env,
                    timeout=pack_timeout,
                )
            )

            t_ver, ok_ver = _timed_run_verified(
                [str(installed_bin), "version"],
                cwd=tdp,
                env=base_env,
                expected_substrings=("Synapse Hub CLI v", "Thế Vị (@TeeVee98)"),
            )
            native_samples.append(t_ver)
            local_version_ms.append(t_ver * 1000.0)
            lane_verified["local_version"] = lane_verified["local_version"] and ok_ver

            t_help, ok_help = _timed_run_verified(
                [str(installed_bin), "--help"],
                cwd=tdp,
                env=base_env,
                expected_substrings=("synapse-hub", "lint"),
            )
            local_help_ms.append(t_help * 1000.0)
            lane_verified["local_help"] = lane_verified["local_help"] and ok_help

            t_lint, ok_lint = _timed_run_verified(
                [str(installed_bin), "lint", str(js_fixture_dir), "--json"],
                cwd=tdp,
                env=base_env,
                expected_substrings=('"engine": "native-js"', '"critical_defects": 0'),
            )
            local_js_lint_ms.append(t_lint * 1000.0)
            lane_verified["local_js_lint"] = lane_verified["local_js_lint"] and ok_lint

            t_py, ok_py = _timed_run_verified(
                [sys.executable, str(installed_cli_py), "--version"],
                cwd=tdp,
                env=base_env,
                expected_substrings=("Synapse Hub CLI v",),
            )
            python_samples.append(t_py)
            python_version_ms.append(t_py * 1000.0)
            lane_verified["python_version"] = lane_verified["python_version"] and ok_py

            t_npx, ok_npx = _timed_run_verified(
                [npm_bin, "exec", "--yes", "--offline", "--prefix", str(warm_seed_prefix), "--", "agent-qa", "version"],
                cwd=warm_seed_prefix,
                env=base_env,
                expected_substrings=("Synapse Hub CLI v",),
            )
            warm_npx_native_ms.append(t_npx * 1000.0)
            lane_verified["warm_npx_native"] = lane_verified["warm_npx_native"] and ok_npx

    base_report = evaluate_slo(
        package_name=pkg_name,
        tarball_bytes=tarball_bytes,
        cold_samples=cold_samples,
        warm_samples=warm_samples,
        native_samples=native_samples,
        python_samples=python_samples,
        cold_p50_budget_sec=cold_p50_budget_sec,
        warm_p50_budget_sec=warm_p50_budget_sec,
    )
    startup_eval = evaluate_startup_slo(
        package_name=pkg_name,
        tarball_bytes=tarball_bytes,
        runtime_versions=runtime_versions,
        lane_samples_ms={
            "local_version": local_version_ms,
            "local_help": local_help_ms,
            "local_js_lint": local_js_lint_ms,
            "python_version": python_version_ms,
            "warm_npx_native": warm_npx_native_ms,
            "cold_install": [s * 1000.0 for s in cold_samples],
        },
        lane_output_verified=lane_verified,
        budgets=budgets,
        baseline_p90_ms=baseline_p90_ms,
    )
    merged_violations = list(base_report.violations)
    for v in startup_eval.violations:
        if v not in merged_violations:
            merged_violations.append(v)

    return NpxBenchmarkReport(
        package_name=base_report.package_name,
        tarball_bytes=base_report.tarball_bytes,
        runs=base_report.runs,
        cold_install=base_report.cold_install,
        warm_install=base_report.warm_install,
        launcher_native=base_report.launcher_native,
        launcher_python=base_report.launcher_python,
        cold_p50_budget_sec=base_report.cold_p50_budget_sec,
        warm_p50_budget_sec=base_report.warm_p50_budget_sec,
        slo_passed=(len(merged_violations) == 0),
        violations=tuple(merged_violations),
        startup_evaluation=startup_eval,
    )


def format_report_dict(report: NpxBenchmarkReport) -> Dict[str, object]:
    """Serializes benchmark report to JSON-ready dict."""
    def _stats(s: LatencyStats) -> Dict[str, object]:
        return {
            "runs": s.runs,
            "min_sec": s.min_sec,
            "p50_sec": s.p50_sec,
            "p90_sec": s.p90_sec,
            "max_sec": s.max_sec,
        }

    payload: Dict[str, object] = {
        "package_name": report.package_name,
        "tarball_bytes": report.tarball_bytes,
        "runs": report.runs,
        "cold_install": _stats(report.cold_install),
        "warm_install": _stats(report.warm_install),
        "launcher_native": _stats(report.launcher_native),
        "launcher_python": _stats(report.launcher_python),
        "cold_p50_budget_sec": report.cold_p50_budget_sec,
        "warm_p50_budget_sec": report.warm_p50_budget_sec,
        "slo_passed": report.slo_passed,
        "violations": list(report.violations),
    }
    if report.startup_evaluation is not None:
        se = report.startup_evaluation
        payload["runtime_versions"] = dict(se.runtime_versions)
        payload["startup_lanes"] = {
            name: {
                "runs": lane.runs,
                "min_ms": lane.min_ms,
                "p50_ms": lane.p50_ms,
                "p90_ms": lane.p90_ms,
                "max_ms": lane.max_ms,
                "output_verified": lane.output_verified,
                "baseline_p90_delta_pct": lane.baseline_p90_delta_pct,
            }
            for name, lane in se.lanes.items()
        }
        payload["startup_budgets"] = {
            "local_native_p50_ms": se.budgets.local_native_p50_ms,
            "local_native_p90_ms": se.budgets.local_native_p90_ms,
            "python_version_p50_ms": se.budgets.python_version_p50_ms,
            "warm_npx_native_p50_ms": se.budgets.warm_npx_native_p50_ms,
            "warm_npx_native_p90_ms": se.budgets.warm_npx_native_p90_ms,
            "cold_install_p50_sec": se.budgets.cold_install_p50_sec,
            "cold_install_p90_sec": se.budgets.cold_install_p90_sec,
            "max_p90_regression_pct": se.budgets.max_p90_regression_pct,
        }
    return payload


def format_markdown_summary(report: NpxBenchmarkReport) -> str:
    """Formats a concise Markdown summary table for GitHub Actions PR summaries."""
    verdict = "PASS" if report.slo_passed else "FAIL"
    lines = [
        f"### NPM Footprint & CLI Startup Latency Benchmark (`{report.package_name}` — {verdict})",
        f"- Tarball: **{report.tarball_bytes:,} B ({report.tarball_bytes / 1_000_000:.3f} MB)** | Runs: **{report.runs}**",
        "",
        "| Phase | p50 (s) | p90 (s) | min (s) | max (s) | SLO |",
        "|---|---:|---:|---:|---:|---|",
        f"| Cold install (empty npm cache) | {report.cold_install.p50_sec:.3f} | {report.cold_install.p90_sec:.3f} | {report.cold_install.min_sec:.3f} | {report.cold_install.max_sec:.3f} | <= {report.cold_p50_budget_sec:.1f}s |",
        f"| Warm install (warm npm cache) | {report.warm_install.p50_sec:.3f} | {report.warm_install.p90_sec:.3f} | {report.warm_install.min_sec:.3f} | {report.warm_install.max_sec:.3f} | <= {report.warm_p50_budget_sec:.1f}s |",
        f"| Launcher native fast-path (`version`) | {report.launcher_native.p50_sec:.3f} | {report.launcher_native.p90_sec:.3f} | {report.launcher_native.min_sec:.3f} | {report.launcher_native.max_sec:.3f} | <= 0.100s |",
        f"| Python CLI lazy (`--version`) | {report.launcher_python.p50_sec:.3f} | {report.launcher_python.p90_sec:.3f} | {report.launcher_python.min_sec:.3f} | {report.launcher_python.max_sec:.3f} | <= 0.350s |",
    ]
    if report.startup_evaluation is not None:
        se = report.startup_evaluation
        rt = " · ".join(f"{k}={v}" for k, v in sorted(se.runtime_versions.items()))
        lines.append("")
        lines.append(f"**CLI Startup Lanes (Verified Output)** ({rt})")
        lines.append("")
        lines.append("| Lane | p50 (ms) | p90 (ms) | min (ms) | max (ms) | Verified |")
        lines.append("|---|---:|---:|---:|---:|---|")
        for lane_name, lane in se.lanes.items():
            lines.append(
                f"| `{lane_name}` | {lane.p50_ms:.1f} | {lane.p90_ms:.1f} | {lane.min_ms:.1f} | {lane.max_ms:.1f} | {'YES' if lane.output_verified else 'NO'} |"
            )
    if report.violations:
        lines.append("")
        lines.append("**SLO Violations:**")
        for v in report.violations:
            lines.append(f"- {v}")
    return "\n".join(lines)


def _load_baseline_p90(path_str: Optional[str]) -> Optional[Dict[str, float]]:
    if not path_str:
        return None
    raw = json.loads(Path(path_str).read_text(encoding="utf-8"))
    lanes = raw.get("startup_lanes", {}) if isinstance(raw, dict) else {}
    return {
        k: float(v["p90_ms"])
        for k, v in lanes.items()
        if isinstance(v, dict) and isinstance(v.get("p90_ms"), (int, float))
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Cold/Warm NPM install & CLI startup latency benchmark.")
    parser.add_argument("--repo-root", default=str(REPO_ROOT), help="Repository root containing package.json")
    parser.add_argument("--runs", type=int, default=10, help="Number of benchmark iterations (default: 10)")
    parser.add_argument("--cold-p50-slo", type=float, default=2.5, help="Cold install p50 SLO in seconds (default: 2.5)")
    parser.add_argument("--cold-p90-slo", type=float, default=3.0, help="Cold install p90 SLO in seconds (default: 3.0)")
    parser.add_argument("--warm-p50-slo", type=float, default=1.5, help="Warm install p50 SLO in seconds (default: 1.5)")
    parser.add_argument("--local-p50-ms", type=float, default=100.0, help="Local native fast-path p50 SLO in ms (default: 100.0)")
    parser.add_argument("--local-p90-ms", type=float, default=150.0, help="Local native fast-path p90 SLO in ms (default: 150.0)")
    parser.add_argument("--python-p50-ms", type=float, default=350.0, help="Python CLI --version p50 SLO in ms (default: 350.0)")
    parser.add_argument("--warm-npx-p50-ms", type=float, default=450.0, help="Warm npm exec native p50 SLO in ms (default: 450.0)")
    parser.add_argument("--warm-npx-p90-ms", type=float, default=600.0, help="Warm npm exec native p90 SLO in ms (default: 600.0)")
    parser.add_argument("--max-p90-regression-pct", type=float, default=15.0, help="Max allowed p90 regression percentage vs baseline")
    parser.add_argument("--baseline", default=None, help="Optional JSON baseline file for p90 regression comparison")
    parser.add_argument("--check-slo", action="store_true", help="Exit 1 if SLO thresholds are exceeded")
    parser.add_argument("--markdown", action="store_true", help="Print Markdown summary table")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit structured JSON output")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        budgets = StartupLatencyBudgets(
            local_native_p50_ms=args.local_p50_ms,
            local_native_p90_ms=args.local_p90_ms,
            python_version_p50_ms=args.python_p50_ms,
            warm_npx_native_p50_ms=args.warm_npx_p50_ms,
            warm_npx_native_p90_ms=args.warm_npx_p90_ms,
            cold_install_p50_sec=args.cold_p50_slo,
            cold_install_p90_sec=args.cold_p90_slo,
            max_p90_regression_pct=args.max_p90_regression_pct,
        )
        baseline_map = _load_baseline_p90(args.baseline)
        report = run_benchmark(
            repo_root=Path(args.repo_root).resolve(),
            runs=args.runs,
            cold_p50_budget_sec=args.cold_p50_slo,
            warm_p50_budget_sec=args.warm_p50_slo,
            startup_budgets=budgets,
            baseline_p90_ms=baseline_map,
        )
    except (RuntimeError, ValueError, OSError) as exc:
        if args.as_json:
            print(json.dumps({"slo_passed": False, "error": str(exc)}, indent=2))
        else:
            print(f"[FAIL] Benchmark error: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(format_report_dict(report), indent=2))
    elif args.markdown:
        print(format_markdown_summary(report))
    else:
        print(format_markdown_summary(report))

    if args.check_slo and not report.slo_passed:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
