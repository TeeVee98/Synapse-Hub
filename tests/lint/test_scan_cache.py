#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-Scenario Red-First Verification Suite for Content-Hashed Scan Caching (Gate 7 & Gate 8)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from tests.helpers.cli_harness import run_cli_inprocess

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _write_sample_test(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. POSITIVE: Exact Parity, Compact Static Output, and True Cache Hits
# ---------------------------------------------------------------------------


def test_positive_scan_cache_roundtrip_and_gate7_gate8_parity(tmp_path: Path) -> None:
    """Positive: ScanCache, micro_mutator, and infer_linter produce identical results on cache hit without rescanning."""
    from tools.lint import infer_linter as il
    from tools.lint import micro_mutator as mm
    from tools.lint.scan_cache import (
        ScanCache,
        compute_bytes_sha256,
        compute_context_fingerprint,
        compute_tree_fingerprint,
        is_cache_disabled,
    )

    # is_cache_disabled explicit & default semantics
    assert is_cache_disabled() is False
    assert is_cache_disabled(False) is False
    assert is_cache_disabled(True) is True

    # Length-prefixed domain separation in compute_context_fingerprint
    fp_ab_c = compute_context_fingerprint("ab", "c")
    fp_a_bc = compute_context_fingerprint("a", "bc")
    assert fp_ab_c != fp_a_bc
    assert fp_ab_c == compute_bytes_sha256(b"2:ab\n1:c\n")

    # Unit roundtrip of ScanCache & dirty flag lifecycle
    cache_path = tmp_path / ".synapse" / "runtime" / "cache" / "unit_cache.json"
    c1 = ScanCache.load(cache_path, schema_version="1", context_fingerprint="ctx-a")
    assert c1.dirty is False
    sha_a = compute_bytes_sha256(b"hello world")
    assert c1.get("a.py", sha_a) is None
    c1.put("a.py", sha_a, {"ok": True, "count": 3})
    assert c1.dirty is True
    assert c1.save() is True
    assert c1.dirty is False
    assert cache_path.is_file()

    c2 = ScanCache.load(cache_path, schema_version="1", context_fingerprint="ctx-a")
    assert c2.dirty is False
    assert c2.get("a.py", sha_a) == {"ok": True, "count": 3}

    # Build a small self-contained test directory
    tests_dir = tmp_path / "tests"
    f1 = tests_dir / "test_alpha.py"
    f2 = tests_dir / "test_beta.py"
    _write_sample_test(
        f1,
        "def test_sum_positive():\n"
        "    total = 2 + 3\n"
        "    assert total == 5\n"
        "    assert total > 0\n",
    )
    _write_sample_test(
        f2,
        "def test_flag_check():\n"
        "    ready = True\n"
        "    assert ready is True\n",
    )
    fp1 = compute_tree_fingerprint([str(f1), str(f2)], base_dir=str(tests_dir))
    fp1_no_base = compute_tree_fingerprint([str(f1), str(f2)], base_dir=None)
    assert len(fp1) == 64
    assert fp1 != fp1_no_base
    expected_fp1 = compute_bytes_sha256(
        f"test_alpha.py\0{compute_bytes_sha256(f1.read_bytes())}\n"
        f"test_beta.py\0{compute_bytes_sha256(f2.read_bytes())}\n".encode("utf-8")
    )
    assert fp1 == expected_fp1
    # Modifying a file changes tree fingerprint
    orig_f2 = f2.read_bytes()
    f2.write_text("def test_flag_check():\n    assert False is False\n", encoding="utf-8")
    assert compute_tree_fingerprint([str(f1), str(f2)], base_dir=str(tests_dir)) != fp1
    f2.write_bytes(orig_f2)

    # Gate 8: micro_mutator cold vs warm static directory scan
    cold_rep = mm.evaluate_target(str(tests_dir), min_score=80.0, use_cache=True)
    assert cold_rep["mode"] == "STATIC"
    assert cold_rep["total_mutants"] > 0
    assert cold_rep["passed"] is True
    # Static mode must strip huge full-file mutated_code blobs
    assert all("mutated_code" not in m for m in cold_rep["mutants"])

    with patch.object(mm, "generate_mutants_for_code", side_effect=AssertionError("Should hit cache")) as mock_gen:
        warm_rep = mm.evaluate_target(str(tests_dir), min_score=80.0, use_cache=True)
        assert mock_gen.call_count == 0

    for key in ("total_mutants", "killed", "survived", "mutation_score", "passed", "file_scores", "mutants"):
        assert warm_rep[key] == cold_rep[key], f"Mismatch on {key}"

    # Gate 7: infer_linter cold vs warm scan
    out_cold = tmp_path / "cold_infer.json"
    out_warm = tmp_path / "warm_infer.json"
    rc_cold = il.run_infer_linter(
        target_dir=str(tests_dir),
        output_path=str(out_cold),
        strict=True,
        output_format="json",
        repo_root=str(tmp_path),
        use_cache=True,
    )
    assert rc_cold == 0

    with patch.object(il, "analyze_script", side_effect=AssertionError("Should hit cache")) as mock_analyze:
        rc_warm = il.run_infer_linter(
            target_dir=str(tests_dir),
            output_path=str(out_warm),
            strict=True,
            output_format="json",
            repo_root=str(tmp_path),
            use_cache=True,
        )
        assert mock_analyze.call_count == 0
    assert rc_warm == rc_cold

    cold_json = json.loads(out_cold.read_text(encoding="utf-8"))
    warm_json = json.loads(out_warm.read_text(encoding="utf-8"))
    for key in ("total_scripts", "clean_scripts", "critical_defects", "warnings", "all_defects"):
        assert warm_json[key] == cold_json[key]


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Frozen-Mtime Invalidation, Context Drift, Corrupt & Read-Only Cache
# ---------------------------------------------------------------------------


def test_negative_invalidation_on_frozen_mtime_corrupt_cache_and_context_change(tmp_path: Path) -> None:
    """Negative: frozen-mtime edit invalidates cache; corrupt JSON and context drift fail safely."""
    from tools.lint import infer_linter as il
    from tools.lint import micro_mutator as mm
    from tools.lint.scan_cache import ScanCache, compute_bytes_sha256

    cache_path = tmp_path / ".synapse" / "runtime" / "cache" / "corrupt.json"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text("{broken json!!!", encoding="utf-8")
    recovered = ScanCache.load(cache_path, schema_version="1", context_fingerprint="ctx-1")
    assert recovered.get("x.py", compute_bytes_sha256(b"x")) is None

    # Context fingerprint change invalidates prior entries
    recovered.put("x.py", compute_bytes_sha256(b"x"), {"v": 1})
    assert recovered.save() is True
    changed_ctx = ScanCache.load(cache_path, schema_version="1", context_fingerprint="ctx-2")
    assert changed_ctx.get("x.py", compute_bytes_sha256(b"x")) is None

    # Frozen-mtime content mutation must invalidate both infer_linter and micro_mutator caches
    tests_dir = tmp_path / "tests"
    target = tests_dir / "test_invalidation.py"
    _write_sample_test(
        target,
        "def test_clean_logic():\n"
        "    val = 10\n"
        "    assert val == 10\n",
    )
    orig_stat = target.stat()

    assert il.run_infer_linter(target_dir=str(tests_dir), strict=True, output_format="json", repo_root=str(tmp_path), use_cache=True) == 0
    rep_before = mm.evaluate_target(str(tests_dir), min_score=80.0, use_cache=True)
    assert rep_before["passed"] is True

    # Introduce a swallowed exception & fake pass while freezing mtime to exact original value
    _write_sample_test(
        target,
        "def test_broken_swallowed():\n"
        "    try:\n"
        "        x = 1 + 2\n"
        "    except Exception:\n"
        "        pass\n",
    )
    os.utime(target, ns=(orig_stat.st_atime_ns, orig_stat.st_mtime_ns))

    rc_after = il.run_infer_linter(target_dir=str(tests_dir), strict=True, output_format="json", repo_root=str(tmp_path), use_cache=True)
    assert rc_after != 0, "infer_linter cache failed to invalidate on frozen-mtime defect injection"

    rep_after = mm.evaluate_target(str(tests_dir), min_score=80.0, use_cache=True)
    assert rep_after["passed"] is False, "micro_mutator cache failed to invalidate on frozen-mtime fake-pass"


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Empty Directory, Deleted Files, Env Opt-Out, Read-Only Fallback
# ---------------------------------------------------------------------------


def test_boundary_empty_dir_deleted_file_and_env_opt_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Boundary: handles empty dirs, deleted files, SYNAPSE_NO_LINT_CACHE=1, and unwritable cache paths."""
    from tools.lint import micro_mutator as mm
    from tools.lint.scan_cache import ScanCache, compute_tree_fingerprint

    assert compute_tree_fingerprint([], base_dir=str(tmp_path)) == compute_tree_fingerprint([], base_dir=str(tmp_path))

    # Unwritable cache path (file blocking directory) fails open cleanly
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("file", encoding="utf-8")
    unwritable = ScanCache.load(blocker / "cache.json", schema_version="1", context_fingerprint="ctx")
    unwritable.put("a.py", "abc", {"x": 1})
    assert unwritable.save() is False

    # Deleted file between runs does not linger in results
    tests_dir = tmp_path / "tests"
    f1 = tests_dir / "test_keep.py"
    f2 = tests_dir / "test_remove.py"
    _write_sample_test(f1, "def test_keep():\n    assert 1 == 1\n")
    _write_sample_test(f2, "def test_remove():\n    assert 2 == 2\n")
    r1 = mm.evaluate_target(str(tests_dir), min_score=80.0, use_cache=True)
    assert "test_remove.py" in r1["file_scores"]
    f2.unlink()
    r2 = mm.evaluate_target(str(tests_dir), min_score=80.0, use_cache=True)
    assert "test_remove.py" not in r2["file_scores"]
    assert "test_keep.py" in r2["file_scores"]

    # SYNAPSE_NO_LINT_CACHE=1 forces uncached recomputation
    monkeypatch.setenv("SYNAPSE_NO_LINT_CACHE", "1")
    called = {"n": 0}
    orig_gen = mm.generate_mutants_for_code

    def _spy(*args, **kwargs):
        called["n"] += 1
        return orig_gen(*args, **kwargs)

    with patch.object(mm, "generate_mutants_for_code", side_effect=_spy):
        mm.evaluate_target(str(tests_dir), min_score=80.0, use_cache=True)
    assert called["n"] >= 1


# ---------------------------------------------------------------------------
# 4. CLI & RESILIENCE: --no-cache Flags & Clean Atomic Cache Persistence
# ---------------------------------------------------------------------------


def test_cli_no_cache_flags_and_atomic_cache_hygiene(tmp_path: Path) -> None:
    """CLI/Resilience: --no-cache works on both tools and leaves zero stray temp files."""
    tests_dir = tmp_path / "tests"
    _write_sample_test(
        tests_dir / "test_cli_case.py",
        "def test_cli_verified():\n"
        "    score = 100\n"
        "    assert score >= 80\n",
    )

    mm_script = REPO_ROOT / "tools" / "lint" / "micro_mutator.py"
    il_script = REPO_ROOT / "tools" / "lint" / "infer_linter.py"

    p_mm_cached = run_cli_inprocess([sys.executable, str(mm_script), str(tests_dir), "--min-score", "80", "--json"], text=True)
    p_mm_nocache = run_cli_inprocess([sys.executable, str(mm_script), str(tests_dir), "--min-score", "80", "--no-cache", "--json"], text=True)
    assert p_mm_cached.returncode == 0, p_mm_cached.stderr
    assert p_mm_nocache.returncode == 0, p_mm_nocache.stderr
    d_cached = json.loads(p_mm_cached.stdout)
    d_nocache = json.loads(p_mm_nocache.stdout)
    assert d_cached["killed"] == d_nocache["killed"]
    assert d_cached["total_mutants"] == d_nocache["total_mutants"]

    p_il_cached = run_cli_inprocess([sys.executable, str(il_script), "--strict", "--format", "json", "--dir", str(tests_dir)], text=True)
    p_il_nocache = run_cli_inprocess([sys.executable, str(il_script), "--strict", "--no-cache", "--format", "json", "--dir", str(tests_dir)], text=True)
    assert p_il_cached.returncode == 0, p_il_cached.stderr
    assert p_il_nocache.returncode == 0, p_il_nocache.stderr
    assert json.loads(p_il_cached.stdout)["total_scripts"] == json.loads(p_il_nocache.stdout)["total_scripts"]

    # Ensure zero leftover temp files in .synapse/runtime/cache
    cache_dir = tmp_path / ".synapse" / "runtime" / "cache"
    if cache_dir.is_dir():
        assert [p.name for p in cache_dir.iterdir() if p.name.endswith(".tmp")] == []
