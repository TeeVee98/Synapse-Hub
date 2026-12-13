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


def run_benchmark(
    repo_root: Path,
    runs: int = 10,
    cold_p50_budget_sec: float = 3.0,
    warm_p50_budget_sec: float = 1.5,
) -> NpxBenchmarkReport:
    """Packs tarball once and benchmarks cold-cache install, warm-cache install, and CLI startup."""
    if runs <= 0:
        raise ValueError("runs must be positive")
    npm_bin = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm_bin:
        raise RuntimeError("npm executable not found on PATH")

    base_env = dict(os.environ)
    base_env.pop("PYTHONPATH", None)
    base_env["AGENT_QA_OFFLINE"] = "1"

    with tempfile.TemporaryDirectory(prefix="synapse_npx_bench_") as td:
        tdp = Path(td)
        pack_dir = tdp / "pack"
        pack_dir.mkdir(parents=True)

        pack_proc = subprocess.run(
            [npm_bin, "pack", "--pack-destination", str(pack_dir), "--json"],
            cwd=str(repo_root),
            env=base_env,
            capture_output=True,
            text=True,
            timeout=60.0,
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

        warm_cache = tdp / "warm_cache"
        warm_cache.mkdir()
        warm_seed_prefix = tdp / "warm_seed"
        warm_seed_prefix.mkdir()
        _timed_run(
            [npm_bin, "install", "--prefix", str(warm_seed_prefix), "--cache", str(warm_cache), "--offline", "--no-audit", "--no-fund", str(tarball_path)],
            cwd=tdp,
            env=base_env,
        )

        bin_name = "agent-qa.cmd" if sys.platform == "win32" else "agent-qa"
        installed_bin = warm_seed_prefix / "node_modules" / ".bin" / bin_name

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
                )
            )

            warm_prefix = tdp / f"warm_prefix_{idx}"
            warm_prefix.mkdir()
            warm_samples.append(
                _timed_run(
                    [npm_bin, "install", "--prefix", str(warm_prefix), "--cache", str(warm_cache), "--offline", "--no-audit", "--no-fund", str(tarball_path)],
                    cwd=tdp,
                    env=base_env,
                )
            )

            native_samples.append(
                _timed_run([str(installed_bin), "doctor", "--engine", "native-js"], cwd=tdp, env=base_env)
            )
            python_samples.append(
                _timed_run([str(installed_bin), "--version"], cwd=tdp, env=base_env)
            )

    return evaluate_slo(
        package_name=pkg_name,
        tarball_bytes=tarball_bytes,
        cold_samples=cold_samples,
        warm_samples=warm_samples,
        native_samples=native_samples,
        python_samples=python_samples,
        cold_p50_budget_sec=cold_p50_budget_sec,
        warm_p50_budget_sec=warm_p50_budget_sec,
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

    return {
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


def format_markdown_summary(report: NpxBenchmarkReport) -> str:
    """Formats a concise Markdown summary table for GitHub Actions PR summaries."""
    verdict = "PASS" if report.slo_passed else "FAIL"
    return "\n".join(
        [
            f"### NPM Footprint & Latency Benchmark (`{report.package_name}` — {verdict})",
            f"- Tarball: **{report.tarball_bytes:,} B ({report.tarball_bytes / 1_000_000:.3f} MB)** | Runs: **{report.runs}**",
            "",
            "| Phase | p50 (s) | p90 (s) | min (s) | max (s) | SLO |",
            "|---|---:|---:|---:|---:|---|",
            f"| Cold install (empty npm cache) | {report.cold_install.p50_sec:.3f} | {report.cold_install.p90_sec:.3f} | {report.cold_install.min_sec:.3f} | {report.cold_install.max_sec:.3f} | <= {report.cold_p50_budget_sec:.1f}s |",
            f"| Warm install (warm npm cache) | {report.warm_install.p50_sec:.3f} | {report.warm_install.p90_sec:.3f} | {report.warm_install.min_sec:.3f} | {report.warm_install.max_sec:.3f} | <= {report.warm_p50_budget_sec:.1f}s |",
            f"| Launcher native-js (`doctor`) | {report.launcher_native.p50_sec:.3f} | {report.launcher_native.p90_sec:.3f} | {report.launcher_native.min_sec:.3f} | {report.launcher_native.max_sec:.3f} | info |",
            f"| Launcher Python (`--version`) | {report.launcher_python.p50_sec:.3f} | {report.launcher_python.p90_sec:.3f} | {report.launcher_python.min_sec:.3f} | {report.launcher_python.max_sec:.3f} | info |",
        ]
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Cold/Warm NPM install & launcher latency benchmark.")
    parser.add_argument("--repo-root", default=str(REPO_ROOT), help="Repository root containing package.json")
    parser.add_argument("--runs", type=int, default=10, help="Number of benchmark iterations (default: 10)")
    parser.add_argument("--cold-p50-slo", type=float, default=3.0, help="Cold install p50 SLO in seconds (default: 3.0)")
    parser.add_argument("--warm-p50-slo", type=float, default=1.5, help="Warm install p50 SLO in seconds (default: 1.5)")
    parser.add_argument("--check-slo", action="store_true", help="Exit 1 if SLO thresholds are exceeded")
    parser.add_argument("--markdown", action="store_true", help="Print Markdown summary table")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit structured JSON output")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        report = run_benchmark(
            repo_root=Path(args.repo_root).resolve(),
            runs=args.runs,
            cold_p50_budget_sec=args.cold_p50_slo,
            warm_p50_budget_sec=args.warm_p50_slo,
        )
    except (RuntimeError, ValueError) as exc:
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
