#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
benchmarks/perf/native_accel_benchmark.py — Differential Parity & Speed Benchmark
---------------------------------------------------------------------------------
Compares the active `tools.context.native_accel` backend (Rust/PyO3 when compiled,
or pure-Python stdlib otherwise) against the forced pure-Python reference path across
repository source files, reporting timings, speedup ratio, and parity mismatches.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import time
from typing import Dict, List, Optional, Sequence, Tuple, Union

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.context.native_accel import (
    get_accelerator_capabilities,
    sha256_file_digest_fast,
    strip_comments_and_strings_fast,
)

_EXT_LANG: Dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".java": "java",
    ".groovy": "groovy",
}


@dataclass(frozen=True)
class NativeAccelBenchmarkDTO:
    """Immutable benchmark and differential parity summary."""

    backend: str
    files_scanned: int
    iterations: int
    python_ms: float
    active_ms: float
    speedup_ratio: float
    parity_mismatches: int

    def to_dict(self) -> Dict[str, object]:
        return {
            "backend": self.backend,
            "files_scanned": self.files_scanned,
            "iterations": self.iterations,
            "python_ms": self.python_ms,
            "active_ms": self.active_ms,
            "speedup_ratio": self.speedup_ratio,
            "parity_mismatches": self.parity_mismatches,
        }


def _collect_sources(target_dir: Path, max_files: int) -> List[Tuple[Path, str, str]]:
    items: List[Tuple[Path, str, str]] = []
    for path in sorted(target_dir.rglob("*")):
        if len(items) >= max_files:
            break
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        lang = _EXT_LANG.get(path.suffix.lower())
        if lang is None:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        items.append((path, text, lang))
    return items


def run_native_accel_benchmark(
    target_dir: Union[Path, str],
    *,
    max_files: int = 50,
    iterations: int = 1,
) -> NativeAccelBenchmarkDTO:
    """Benchmarks active vs pure-Python fallback backends and checks differential parity."""
    root = Path(target_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"Benchmark target directory not found: {root}")
    if max_files < 1:
        raise ValueError("max_files must be >= 1.")
    if iterations < 1:
        raise ValueError("iterations must be >= 1.")

    caps = get_accelerator_capabilities()
    sources = _collect_sources(root, max_files)
    if not sources:
        return NativeAccelBenchmarkDTO(
            backend=caps.backend,
            files_scanned=0,
            iterations=iterations,
            python_ms=0.0,
            active_ms=0.0,
            speedup_ratio=1.0,
            parity_mismatches=0,
        )

    py_outputs: List[Tuple[str, str]] = []
    t0 = time.perf_counter()
    for _ in range(iterations):
        py_outputs = [
            (
                strip_comments_and_strings_fast(src, lang, force_python=True),
                sha256_file_digest_fast(path, force_python=True),
            )
            for path, src, lang in sources
        ]
    py_ms = (time.perf_counter() - t0) * 1000.0

    act_outputs: List[Tuple[str, str]] = []
    t1 = time.perf_counter()
    for _ in range(iterations):
        act_outputs = [
            (
                strip_comments_and_strings_fast(src, lang, force_python=False),
                sha256_file_digest_fast(path, force_python=False),
            )
            for path, src, lang in sources
        ]
    act_ms = (time.perf_counter() - t1) * 1000.0

    mismatches = sum(1 for ref, act in zip(py_outputs, act_outputs) if ref != act)
    speedup = round(py_ms / act_ms, 3) if act_ms > 0.0 else 1.0
    return NativeAccelBenchmarkDTO(
        backend=caps.backend,
        files_scanned=len(sources),
        iterations=iterations,
        python_ms=round(py_ms, 3),
        active_ms=round(act_ms, 3),
        speedup_ratio=speedup,
        parity_mismatches=mismatches,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Synapse Hub native_accel vs Python stdlib")
    parser.add_argument("--target-dir", default="tools/context", help="Directory containing source files")
    parser.add_argument("--max-files", type=int, default=50, help="Maximum source files to scan")
    parser.add_argument("--iterations", type=int, default=1, help="Number of timed iterations")
    parser.add_argument("--out", default=None, help="Optional JSON output file path")
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout")
    args = parser.parse_args(argv)

    try:
        dto = run_native_accel_benchmark(
            args.target_dir,
            max_files=args.max_files,
            iterations=args.iterations,
        )
    except (FileNotFoundError, ValueError) as err:
        print(json.dumps({"error": str(err)}), file=sys.stderr)
        return 2

    payload = dto.to_dict()
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"[NATIVE-BENCH] backend={dto.backend} files={dto.files_scanned} "
            f"python_ms={dto.python_ms} active_ms={dto.active_ms} "
            f"speedup={dto.speedup_ratio}x parity_mismatches={dto.parity_mismatches}"
        )
    return 0 if dto.parity_mismatches == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
