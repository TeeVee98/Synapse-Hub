#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-Scenario Verification Suite for Content-Hashed Scan Caching (Gate 7 & Gate 8)."""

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
    """Positive: micro_mutator and infer_linter produce identical results on cache hit without rescanning."""
    from tools.lint import infer_linter as il
    from tools.lint import micro_mutator as mm

    assert mm._mm_cache_disabled(True) is False
    assert mm._mm_cache_disabled(False) is True
    assert il._il_cache_disabled(True) is False
    assert il._il_cache_disabled(False) is True

    pages_dir = tmp_path / "pages"
    _write_sample_test(pages_dir / "login_page.py", "class LoginPage:\n    def verify_logged_in(self):\n        assert True\n")
    tests_dir = tmp_path / "tests"
    f1 = tests_dir / "test_alpha.py"
    f2 = tests_dir / "test_beta.py"
    f3 = tests_dir / "test_nomutant.py"
    _write_sample_test(f1, "from pages.login_page import LoginPage\n\ndef test_sum_positive():\n    LoginPage().verify_logged_in()\n    total = 2 + 3\n    assert total == 5\n    assert total > 0\n")
    _write_sample_test(f2, "def test_flag_check():\n    ready = True\n    assert ready is True\n")
    _write_sample_test(f3, 'def test_nomutant():\n    assert len("ok")\n')

    # Gate 8: micro_mutator cold vs warm static directory scan
    cold_rep = mm.evaluate_target(str(tests_dir), min_score=80.0, use_cache=True)
    assert cold_rep["mode"] == "STATIC"
    assert cold_rep["total_mutants"] > 0
    assert cold_rep["passed"] is True
    assert all("mutated_code" not in m for m in cold_rep["mutants"])

    with patch.object(mm, "generate_mutants_for_code", side_effect=AssertionError("Should hit cache")) as mock_gen, patch.object(
        mm, "_mm_save_cache", side_effect=AssertionError("Warm hit must not rewrite clean cache")
    ) as mock_save:
        warm_rep = mm.evaluate_target(str(tests_dir), min_score=80.0, use_cache=True)
        assert mock_gen.call_count == 0
        assert mock_save.call_count == 0

    for key in ("total_mutants", "killed", "survived", "mutation_score", "passed", "file_scores", "mutants"):
        assert warm_rep[key] == cold_rep[key], f"Mismatch on {key}"

    # Gate 7: infer_linter cold vs warm scan
    out_cold = tmp_path / "cold_infer.json"
    out_warm = tmp_path / "warm_infer.json"
    rc_cold = il.run_infer_linter(
        target_dir=str(tests_dir), output_path=str(out_cold), strict=True, output_format="json", repo_root=str(tmp_path), use_cache=True,
    )
    assert rc_cold == 0

    with patch.object(il, "analyze_script", side_effect=AssertionError("Should hit cache")) as mock_analyze, patch.object(
        il, "build_pom_assertion_index", side_effect=AssertionError("Assertion map should hit cache")
    ) as mock_amap:
        rc_warm = il.run_infer_linter(
            target_dir=str(tests_dir), output_path=str(out_warm), strict=True, output_format="json", repo_root=str(tmp_path), use_cache=True,
        )
        assert mock_analyze.call_count == 0
        assert mock_amap.call_count == 0
    assert rc_warm == rc_cold

    cold_json = json.loads(out_cold.read_text(encoding="utf-8"))
    warm_json = json.loads(out_warm.read_text(encoding="utf-8"))
    for key in ("total_scripts", "clean_scripts", "critical_defects", "warnings", "all_defects"):
        assert warm_json[key] == cold_json[key]


# ---------------------------------------------------------------------------
# 2. NEGATIVE: Frozen-Mtime Invalidation, Corrupt Cache & Context Drift
# ---------------------------------------------------------------------------


def test_negative_invalidation_on_frozen_mtime_corrupt_cache_and_context_change(tmp_path: Path) -> None:
    """Negative: frozen-mtime edit invalidates cache; corrupt JSON and context drift fail safely."""
    from tools.lint import infer_linter as il
    from tools.lint import micro_mutator as mm

    corrupt_path = tmp_path / ".synapse" / "runtime" / "cache" / "corrupt.json"
    corrupt_path.parent.mkdir(parents=True, exist_ok=True)
    corrupt_path.write_text("{broken json!!!", encoding="utf-8")
    assert mm._mm_load_cache(corrupt_path, "ctx-1") == {}
    assert il._il_load_cache(corrupt_path, "ctx-1") == {}

    # Context mismatch invalidates entries; non-dict entry values are filtered out
    assert mm._mm_save_cache(corrupt_path, "ctx-1", {"a.py": {"s": "1", "m": [], "sc": 0.0}}) is True
    assert mm._mm_load_cache(corrupt_path, "ctx-2") == {}
    corrupt_path.write_text(json.dumps({"v": "1", "ctx": "ctx-1", "e": {"good": {"s": "1"}, "bad": "not-dict"}}), encoding="utf-8")
    assert il._il_load_cache(corrupt_path, "ctx-1") == {"good": {"s": "1"}}

    # Failed atomic replace cleans up temp file and returns False
    replace_target = tmp_path / ".synapse" / "runtime" / "cache" / "replace_fail.json"
    with patch.object(il.os, "replace", side_effect=OSError("disk full")):
        assert il._il_save_cache(replace_target, "ctx-1", {"a": {"s": "1"}}) is False
    assert [p.name for p in replace_target.parent.iterdir() if p.name.endswith(".tmp")] == []

    tests_dir = tmp_path / "tests"
    target = tests_dir / "test_invalidation.py"
    _write_sample_test(target, "def test_clean_logic():\n    val = 10\n    assert val == 10\n")
    orig_stat = target.stat()

    assert il.run_infer_linter(target_dir=str(tests_dir), strict=True, output_format="json", repo_root=str(tmp_path), use_cache=True) == 0
    assert mm.evaluate_target(str(tests_dir), min_score=80.0, use_cache=True)["passed"] is True

    _write_sample_test(target, "def test_broken_swallowed():\n    try:\n        x = 1 + 2\n    except Exception:\n        pass\n")
    os.utime(target, ns=(orig_stat.st_atime_ns, orig_stat.st_mtime_ns))

    assert il.run_infer_linter(target_dir=str(tests_dir), strict=True, output_format="json", repo_root=str(tmp_path), use_cache=True) != 0
    assert mm.evaluate_target(str(tests_dir), min_score=80.0, use_cache=True)["passed"] is False


# ---------------------------------------------------------------------------
# 3. BOUNDARY: Unwritable Cache, Deleted Files, and Env Opt-Out
# ---------------------------------------------------------------------------


def test_boundary_empty_dir_deleted_file_and_env_opt_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Boundary: handles unwritable cache paths, deleted files, and SYNAPSE_NO_LINT_CACHE=1."""
    from tools.lint import infer_linter as il
    from tools.lint import micro_mutator as mm

    blocker = tmp_path / "not_a_dir"
    blocker.write_text("file", encoding="utf-8")
    assert mm._mm_save_cache(blocker / "cache.json", "ctx", {}) is False
    assert il._il_save_cache(blocker / "cache.json", "ctx", {}) is False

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
    mm_caches = list((tmp_path / ".synapse" / "runtime" / "cache").glob("micro_mutator_static_*.json"))
    assert mm_caches
    persisted_entries = json.loads(mm_caches[0].read_text(encoding="utf-8"))["e"]
    assert "test_remove.py" not in persisted_entries
    assert "test_keep.py" in persisted_entries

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
    _write_sample_test(tests_dir / "test_cli_case.py", "def test_cli_verified():\n    score = 100\n    assert score >= 80\n")

    mm_script = REPO_ROOT / "tools" / "lint" / "micro_mutator.py"
    il_script = REPO_ROOT / "tools" / "lint" / "infer_linter.py"

    p_mm_cached = run_cli_inprocess([sys.executable, str(mm_script), str(tests_dir), "--min-score", "80", "--json"], text=True)
    p_mm_nocache = run_cli_inprocess([sys.executable, str(mm_script), str(tests_dir), "--min-score", "80", "--no-cache", "--json"], text=True)
    assert p_mm_cached.returncode == 0, p_mm_cached.stderr
    assert p_mm_nocache.returncode == 0, p_mm_nocache.stderr
    assert json.loads(p_mm_cached.stdout)["killed"] == json.loads(p_mm_nocache.stdout)["killed"]

    p_il_cached = run_cli_inprocess([sys.executable, str(il_script), "--strict", "--format", "json", "--dir", str(tests_dir)], text=True)
    p_il_nocache = run_cli_inprocess([sys.executable, str(il_script), "--strict", "--no-cache", "--format", "json", "--dir", str(tests_dir)], text=True)
    assert p_il_cached.returncode == 0, p_il_cached.stderr
    assert p_il_nocache.returncode == 0, p_il_nocache.stderr
    assert json.loads(p_il_cached.stdout)["total_scripts"] == json.loads(p_il_nocache.stdout)["total_scripts"]

    cache_dir = tmp_path / ".synapse" / "runtime" / "cache"
    if cache_dir.is_dir():
        assert [p.name for p in cache_dir.iterdir() if p.name.endswith(".tmp")] == []
