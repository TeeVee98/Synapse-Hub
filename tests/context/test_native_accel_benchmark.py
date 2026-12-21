#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario battery for benchmarks/perf/native_accel_benchmark.py and consolidated CI job."""

from __future__ import annotations

import json
import re
import sys
import types
from pathlib import Path

import pytest
import yaml
from tests.helpers.cli_harness import run_cli_inprocess

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_native_accel_benchmark_positive(tmp_path: Path) -> None:
    """Positive: benchmark runs cleanly on fixture files with zero parity mismatches."""
    from benchmarks.perf.native_accel_benchmark import (
        NativeAccelBenchmarkDTO,
        run_native_accel_benchmark,
    )

    sample_dir = tmp_path / "src"
    sample_dir.mkdir()
    (sample_dir / "a.py").write_text('x = "hi"  # note\ny = 1\n', encoding="utf-8")
    (sample_dir / "b.js").write_text("const a = 1; // c\n/* m */\n", encoding="utf-8")

    dto = run_native_accel_benchmark(sample_dir, max_files=10, iterations=2)
    assert isinstance(dto, NativeAccelBenchmarkDTO)
    from dataclasses import FrozenInstanceError
    with pytest.raises(FrozenInstanceError):
        dto.files_scanned = 99  # type: ignore[misc]
    assert dto.files_scanned == 2
    assert dto.iterations == 2
    assert dto.parity_mismatches == 0
    assert dto.python_ms >= 0.0
    assert dto.active_ms >= 0.0
    assert dto.speedup_ratio > 0.0
    assert dto.backend in ("python_stdlib", "rust_pyo3")
    assert dto.to_dict()["parity_mismatches"] == 0

    # Verify __pycache__ and non-code files are skipped cleanly
    cache_dir = sample_dir / "__pycache__"
    cache_dir.mkdir()
    (cache_dir / "ignored.py").write_text("x = 1\n", encoding="utf-8")
    (sample_dir / "notes.md").write_text("# readme\n", encoding="utf-8")
    dto2 = run_native_accel_benchmark(sample_dir, max_files=10, iterations=1)
    assert dto2.files_scanned == 2

    # Ensure force_python toggle actually reaches strip_comments_and_strings_fast & sha256_file_digest_fast
    from unittest.mock import patch
    from benchmarks.perf import native_accel_benchmark as nab
    strip_flags = []
    sha_flags = []
    orig_strip = nab.strip_comments_and_strings_fast
    orig_sha = nab.sha256_file_digest_fast
    def _spy_strip(s, lang, *, force_python=False):
        strip_flags.append(force_python)
        return orig_strip(s, lang, force_python=force_python)
    def _spy_sha(p, *, force_python=False):
        sha_flags.append(force_python)
        return orig_sha(p, force_python=force_python)
    with patch.object(nab, "strip_comments_and_strings_fast", side_effect=_spy_strip), \
         patch.object(nab, "sha256_file_digest_fast", side_effect=_spy_sha):
        spy_dto = run_native_accel_benchmark(sample_dir, max_files=1, iterations=1)
    assert strip_flags == [True, False]
    assert sha_flags == [True, False]
    assert spy_dto.parity_mismatches == 0
    assert spy_dto.python_ms >= 0.0 and spy_dto.active_ms >= 0.0

    # Verify CLI exits 1 on parity mismatch and 0 on clean run
    assert nab.main(["--target-dir", str(sample_dir), "--max-files", "2", "--iterations", "1", "--json"]) == 0
    fake_bad = types.SimpleNamespace(
        backend="rust_pyo3", files_scanned=1, iterations=1,
        python_ms=1.0, active_ms=0.5, speedup_ratio=2.0, parity_mismatches=1,
        to_dict=lambda: {"parity_mismatches": 1},
    )
    with patch.object(nab, "run_native_accel_benchmark", return_value=fake_bad):
        assert nab.main(["--target-dir", str(sample_dir), "--json"]) == 1


def test_native_accel_benchmark_negative(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Negative: mismatched native output is flagged; invalid paths/args raise."""
    from benchmarks.perf.native_accel_benchmark import run_native_accel_benchmark
    from tools.context import native_accel

    sample_dir = tmp_path / "src"
    sample_dir.mkdir()
    (sample_dir / "a.py").write_text("x = 1 # comment\n", encoding="utf-8")

    fake_mod = types.ModuleType("_synapse_native")
    fake_mod.strip_comments_and_strings_fast = lambda src, lang: "CORRUPTED"  # type: ignore[attr-defined]
    fake_mod.sha256_file_digest_fast = lambda p: "0" * 64  # type: ignore[attr-defined]
    monkeypatch.setattr(native_accel, "_load_native_module", lambda: fake_mod)

    dto = run_native_accel_benchmark(sample_dir, max_files=5, iterations=1)
    assert dto.parity_mismatches >= 1
    assert dto.backend == "rust_pyo3"

    with pytest.raises(FileNotFoundError):
        run_native_accel_benchmark(tmp_path / "does_not_exist")

    with pytest.raises(ValueError):
        run_native_accel_benchmark(sample_dir, iterations=0)

    with pytest.raises(ValueError):
        run_native_accel_benchmark(sample_dir, max_files=0)


def test_native_accel_benchmark_boundary(tmp_path: Path) -> None:
    """Boundary: empty directory completes cleanly with zero files scanned."""
    from benchmarks.perf.native_accel_benchmark import run_native_accel_benchmark

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    dto = run_native_accel_benchmark(empty_dir, max_files=5, iterations=1)
    assert dto.files_scanned == 0
    assert dto.parity_mismatches == 0
    assert dto.speedup_ratio == 1.0


def test_native_accel_benchmark_cli_and_workflow_contract(tmp_path: Path) -> None:
    """CLI/Resilience: --json/--out work cleanly and native-accel-benchmark stays consolidated in ci_quality_gates.yml."""
    out_file = tmp_path / "out" / "bench.json"
    proc = run_cli_inprocess(
        [
            sys.executable,
            "benchmarks/perf/native_accel_benchmark.py",
            "--target-dir",
            "tools/context",
            "--max-files",
            "5",
            "--iterations",
            "1",
            "--json",
            "--out",
            str(out_file),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr: {proc.stderr}"
    payload = json.loads(proc.stdout)
    assert payload["parity_mismatches"] == 0
    assert out_file.is_file()
    assert json.loads(out_file.read_text(encoding="utf-8")) == payload

    assert not (REPO_ROOT / ".github" / "workflows" / "native_accel_ci.yml").exists()
    wf_path = REPO_ROOT / ".github" / "workflows" / "ci_quality_gates.yml"
    assert wf_path.is_file()
    wf = yaml.load(wf_path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert wf["on"]["workflow_dispatch"]["inputs"]["native_accel"]["default"] == "false"
    assert "native_accel" in wf["jobs"]["scope"]["outputs"]
    job = wf["jobs"]["native-accel-benchmark"]
    commands = "\n".join(step.get("run", "") for step in job["steps"])
    assert "pip install --require-hashes -r requirements.lock" in commands
    assert "maturin build --release --locked" in commands
    lock = (REPO_ROOT / "native/synapse_native/Cargo.lock").read_text(encoding="utf-8")
    versions = re.findall(r'^name = "pyo3"\nversion = "([^"]+)"$', lock, re.MULTILINE)
    assert len(versions) == 1
    assert tuple(map(int, versions[0].split("."))) >= (0, 29, 0)
    assert "pip install --no-deps" in commands
    assert "import _synapse_native" in commands
    assert commands.index("import _synapse_native") < commands.index("python -m pytest")
    assert int(job["timeout-minutes"]) > 0
    for step in job.get("steps", []):
        uses = step.get("uses", "")
        if uses and not uses.startswith("./"):
            assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", uses), uses
        if uses.startswith("actions/upload-artifact@"):
            assert 1 <= int(step["with"]["retention-days"]) <= 14
