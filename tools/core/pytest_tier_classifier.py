#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/core/pytest_tier_classifier.py — Deterministic Fast/Slow Test Tier Classifier & Sharder
---------------------------------------------------------------------------------------------
Classifies pytest modules into 'fast' (pure unit tests targeting <30s execution) vs 'slow'
(subprocess-heavy, packaging, wheel/venv, or end-to-end integration suites) using read-only
AST analysis, and provides zero-dependency deterministic file-grouped shard partitioning.
"""

from __future__ import annotations

import ast
import hashlib
import json
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Literal, Mapping, Optional, Sequence, Tuple

TestTier = Literal["fast", "slow"]

SUBPROCESS_CALL_NAMES: Tuple[str, ...] = (
    "run",
    "Popen",
    "check_output",
    "check_call",
    "call",
)

PACKAGING_SIGNAL_TOKENS: Tuple[Tuple[str, str], ...] = (
    ("npm pack", "npm_pack"),
    ("pip install", "pip_install"),
    ("--wheel", "wheel_build"),
    ("--sdist", "sdist_build"),
    ("build_standalone_binary", "binary_build"),
    ("FileLock", "wheel_file_lock"),
    ('"-m", "build"', "python_build"),
    ("'-m', 'build'", "python_build"),
    ('"-m", "venv"', "isolated_venv"),
    ("'-m', 'venv'", "isolated_venv"),
)

HEAVY_INTEGRATION_TOKENS: Tuple[Tuple[str, str], ...] = (
    ("run_verification(", "verify_all_runner"),
    ("run_all_gates(", "verify_all_runner"),
    ("gate_7_infer_linter(", "gate_7_runner"),
    ("validate_host_interop", "host_interop_cli"),
    ("certify_green(", "solo_certificate"),
    ("certify_purple(", "solo_certificate"),
    ("solo_runner", "solo_runner"),
)

DEFAULT_SUBPROCESS_SLOW_THRESHOLD = 1


@dataclass(frozen=True)
class TestTierClassificationDTO:
    file_path: str
    tier: TestTier
    subprocess_calls: int
    packaging_signals: Tuple[str, ...]
    explicit_slow_marker: bool


@dataclass(frozen=True)
class ShardSelectionDTO:
    shard_index: int
    shard_total: int
    total_items: int
    selected_count: int


def _is_subprocess_call(node: ast.AST) -> bool:
    """Returns True when AST node is a direct subprocess.<call>(...) invocation."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr in SUBPROCESS_CALL_NAMES
        and isinstance(func.value, ast.Name)
        and func.value.id == "subprocess"
    )


def _is_slow_mark_attribute(node: ast.AST) -> bool:
    """Returns True when AST node references pytest.mark.slow or mark.slow."""
    if not isinstance(node, ast.Attribute) or node.attr != "slow":
        return False
    val = node.value
    if isinstance(val, ast.Attribute) and val.attr == "mark":
        return True
    return isinstance(val, ast.Name) and val.id == "mark"


def _count_subprocess_calls_and_slow_marker(source: str) -> Tuple[int, bool]:
    """Counts subprocess invocations and detects explicit pytest.mark.slow declarations via AST."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return 0, False

    subprocess_calls = 0
    explicit_slow = False
    for node in ast.walk(tree):
        if _is_subprocess_call(node):
            subprocess_calls += 1
        elif _is_slow_mark_attribute(node):
            explicit_slow = True
    return subprocess_calls, explicit_slow


def _detect_packaging_signals(source: str) -> Tuple[str, ...]:
    """Detects heavy packaging/venv/build command tokens present in test source."""
    found: List[str] = []
    seen: set[str] = set()
    for needle, label in PACKAGING_SIGNAL_TOKENS:
        if needle in source and label not in seen:
            seen.add(label)
            found.append(label)
    return tuple(sorted(found))


def _has_heavy_integration_signal(path: Path, source: str) -> bool:
    """Returns True when a test module invokes repo-wide E2E/gate/certificate harnesses."""
    if path.name.startswith("test_e2e_"):
        return True
    return any(needle in source for needle, _ in HEAVY_INTEGRATION_TOKENS)


@lru_cache(maxsize=1024)
def _classify_cached(resolved_path: str, mtime_ns: int) -> TestTierClassificationDTO:
    del mtime_ns
    path = Path(resolved_path)
    source = path.read_text(encoding="utf-8", errors="replace")
    subprocess_calls, explicit_slow = _count_subprocess_calls_and_slow_marker(source)
    packaging_signals = _detect_packaging_signals(source)

    is_slow = (
        explicit_slow
        or subprocess_calls >= DEFAULT_SUBPROCESS_SLOW_THRESHOLD
        or _has_heavy_integration_signal(path, source)
        or (len(packaging_signals) > 0 and subprocess_calls >= 1)
    )
    tier: TestTier = "slow" if is_slow else "fast"
    return TestTierClassificationDTO(
        file_path=path.as_posix(),
        tier=tier,
        subprocess_calls=subprocess_calls,
        packaging_signals=packaging_signals,
        explicit_slow_marker=explicit_slow,
    )


def classify_test_file(test_path: Path) -> TestTierClassificationDTO:
    """Classifies a pytest module into 'fast' or 'slow' via static AST inspection."""
    resolved = test_path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Test file not found: {test_path}")
    stat = resolved.stat()
    return _classify_cached(str(resolved), stat.st_mtime_ns)


def classify_tests_directory(
    tests_dir: Path,
    exclude_dirs: Sequence[str] = ("aut_api", "__pycache__"),
) -> Dict[str, object]:
    """Classifies all test_*.py files under tests_dir into a complete disjoint partition."""
    resolved_dir = tests_dir.resolve()
    if not resolved_dir.is_dir():
        raise FileNotFoundError(f"Tests directory not found: {tests_dir}")

    excluded = set(exclude_dirs)
    fast_files: List[str] = []
    slow_files: List[str] = []

    for candidate in sorted(resolved_dir.rglob("test_*.py")):
        rel_parts = candidate.relative_to(resolved_dir).parts
        if any(part in excluded for part in rel_parts):
            continue
        result = classify_test_file(candidate)
        rel_posix = candidate.relative_to(resolved_dir).as_posix()
        if result.tier == "slow":
            slow_files.append(rel_posix)
        else:
            fast_files.append(rel_posix)

    fast_files.sort()
    slow_files.sort()
    total_files = len(fast_files) + len(slow_files)
    partition_valid = len(set(fast_files) & set(slow_files)) == 0 and total_files > 0

    return {
        "tests_dir": resolved_dir.as_posix(),
        "total_files": total_files,
        "fast_count": len(fast_files),
        "slow_count": len(slow_files),
        "partition_valid": partition_valid,
        "fast_files": fast_files,
        "slow_files": slow_files,
    }


def parse_shard_spec(spec: str) -> Tuple[int, int]:
    """Parses a 'index/total' 1-based shard specification, failing closed on malformed values."""
    cleaned = spec.strip()
    if "/" not in cleaned:
        raise ValueError(f"Invalid shard spec '{spec}': expected 'index/total'.")
    parts = cleaned.split("/")
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        raise ValueError(f"Invalid shard spec '{spec}': non-numeric shard bounds.")
    shard_index = int(parts[0])
    shard_total = int(parts[1])
    if shard_total < 1 or shard_index < 1 or shard_index > shard_total:
        raise ValueError(
            f"Invalid shard bounds '{spec}': require 1 <= shard_index <= shard_total."
        )
    return shard_index, shard_total


def compute_file_shard_weight(test_path: Path, item_count: int) -> int:
    """Computes a deterministic static execution weight for LPT shard balancing."""
    base = max(1, item_count)
    info = classify_test_file(test_path)
    return base + (info.subprocess_calls * 6) + (len(info.packaging_signals) * 15)


def partition_shard_indices(
    item_keys: Sequence[str],
    shard_index: int,
    shard_total: int,
    file_weights: Optional[Mapping[str, int]] = None,
) -> Tuple[List[int], ShardSelectionDTO]:
    """Deterministically partitions collected test keys across 1-based shards grouped by file."""
    if shard_total < 1:
        raise ValueError(f"shard_total must be >= 1, got {shard_total}")
    if shard_index < 1 or shard_index > shard_total:
        raise ValueError(
            f"shard_index must satisfy 1 <= shard_index <= shard_total ({shard_total}), got {shard_index}"
        )

    if not item_keys:
        return [], ShardSelectionDTO(
            shard_index=shard_index,
            shard_total=shard_total,
            total_items=0,
            selected_count=0,
        )

    # Group indices by test file path so module/class fixtures stay co-located on one shard.
    file_groups: Dict[str, List[int]] = {}
    for idx, key in enumerate(item_keys):
        file_key = key.split("::", 1)[0]
        file_groups.setdefault(file_key, []).append(idx)

    def _group_weight(file_key: str, indices: List[int]) -> int:
        if file_weights is not None and file_key in file_weights:
            return max(1, int(file_weights[file_key]))
        return len(indices)

    # Deterministic LPT greedy bin packing by execution weight + stable SHA-256 tie-breaker.
    ordered_groups = sorted(
        file_groups.items(),
        key=lambda kv: (-_group_weight(kv[0], kv[1]), hashlib.sha256(kv[0].encode("utf-8")).hexdigest()),
    )
    shard_loads = [0] * shard_total
    shard_buckets: List[List[int]] = [[] for _ in range(shard_total)]

    for file_key, indices in ordered_groups:
        target_bucket = min(range(shard_total), key=lambda b: (shard_loads[b], b))
        shard_buckets[target_bucket].extend(indices)
        shard_loads[target_bucket] += _group_weight(file_key, indices)

    selected = sorted(shard_buckets[shard_index - 1])
    return selected, ShardSelectionDTO(
        shard_index=shard_index,
        shard_total=shard_total,
        total_items=len(item_keys),
        selected_count=len(selected),
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Lightweight stdlib CLI entrypoint supporting --check, --json, and --tests-dir."""
    args = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in args
    check_mode = "--check" in args

    repo_root = Path(__file__).resolve().parents[2]
    tests_dir = repo_root / "tests"
    if "--tests-dir" in args:
        idx = args.index("--tests-dir")
        if idx + 1 >= len(args):
            print("Error: --tests-dir requires a directory argument.", file=sys.stderr)
            return 2
        tests_dir = Path(args[idx + 1])

    summary = classify_tests_directory(tests_dir)
    if as_json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print(
            f"[PYTEST TIERS] total={summary['total_files']} "
            f"fast={summary['fast_count']} slow={summary['slow_count']} "
            f"valid={summary['partition_valid']}"
        )

    if check_mode and not bool(summary["partition_valid"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
