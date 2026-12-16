#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
"""4-scenario test suite for benchmarks/real_world_fpr_runner.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


# ---------------------------------------------------------------------------
# 1. POSITIVE SCENARIOS
# ---------------------------------------------------------------------------


def _is_coverage_instrumented() -> bool:
    """Return True when coverage.py / pytest-cov tracing adds in-process CPU overhead."""
    if sys.gettrace() is not None:
        return True
    if os.environ.get("COV_CORE_SOURCE") or os.environ.get("COVERAGE_RUN"):
        return True
    monitoring = getattr(sys, "monitoring", None)
    if monitoring is not None and hasattr(monitoring, "get_tool"):
        try:
            return monitoring.get_tool(monitoring.COVERAGE_ID) is not None
        except (AttributeError, ValueError):
            return False
    return False


def test_positive_real_world_repo_benchmark_passes_fpr_recall_and_latency() -> None:
    """Running FPR benchmark across Synapse Hub's 8 examples/ suites + Clean POM corpus meets all SLAs."""
    from benchmarks.real_world_fpr_runner import (
        RealWorldBenchmarkReceiptDTO,
        run_fpr_benchmark,
    )

    # Strict 50ms p95 budget under normal execution (also enforced uninstrumented by CLI test below);
    # allow tracing overhead only when coverage.py instruments Python frames in-process.
    p95_budget_ms = 120.0 if _is_coverage_instrumented() else 50.0
    receipt = run_fpr_benchmark(str(REPO_ROOT), max_fpr_pct=5.0, max_p95_ms=p95_budget_ms)
    assert isinstance(receipt, RealWorldBenchmarkReceiptDTO)
    assert receipt.total_cases >= 10
    assert receipt.true_positives >= 5
    assert receipt.false_positive_rate_pct <= 5.0
    assert receipt.recall_pct >= 95.0
    assert receipt.p95_scan_ms <= p95_budget_ms
    assert receipt.passed is True

    with pytest.raises(FrozenInstanceError):
        receipt.passed = False  # type: ignore[misc]


# ---------------------------------------------------------------------------
# 2. NEGATIVE SCENARIOS
# ---------------------------------------------------------------------------


def test_negative_corrupted_fixture_and_impossible_threshold_handled_safely(tmp_path: Path) -> None:
    """Corrupted binary/syntax fixtures do not crash runner; strict impossible threshold fails cleanly."""
    from benchmarks.real_world_fpr_runner import run_fpr_benchmark

    ex_dir = tmp_path / "examples" / "broken-suite" / "tests"
    ex_dir.mkdir(parents=True)
    # Write a clean file plus a syntax-corrupted file
    (ex_dir / "valid.spec.ts").write_text(
        "test('ok', async ({ page }) => { await expect(page.locator('#x')).toBeVisible(); });\n",
        encoding="utf-8",
    )
    (ex_dir / "corrupt.py").write_bytes(b"\xff\xfe\x00def broken(:\n    assert True\n")

    receipt = run_fpr_benchmark(str(tmp_path), max_fpr_pct=0.0, max_p95_ms=50.0, include_adversarial_corpus=False)
    assert receipt.total_cases >= 1
    assert receipt.false_positives >= 1
    assert receipt.passed is False


# ---------------------------------------------------------------------------
# 3. BOUNDARY SCENARIOS
# ---------------------------------------------------------------------------


def test_boundary_empty_corpus_and_missing_root(tmp_path: Path) -> None:
    """Empty workspace and non-existent root with adversarial corpus disabled return 0 cases safely."""
    from benchmarks.real_world_fpr_runner import run_fpr_benchmark

    empty_receipt = run_fpr_benchmark(str(tmp_path), include_adversarial_corpus=False)
    assert empty_receipt.total_cases == 0
    assert empty_receipt.false_positives == 0
    assert empty_receipt.false_positive_rate_pct == 0.0
    assert empty_receipt.passed is True

    missing_receipt = run_fpr_benchmark(str(tmp_path / "nonexistent"), include_adversarial_corpus=False)
    assert missing_receipt.total_cases == 0
    assert missing_receipt.passed is True


# ---------------------------------------------------------------------------
# 4. CLI FLAGS & JSON/MARKDOWN RECEIPT SCENARIOS
# ---------------------------------------------------------------------------


def test_cli_flags_json_max_fpr_and_markdown_export(tmp_path: Path) -> None:
    """CLI supports --root, --max-fpr, --max-p95-ms, --json, and --out receipt export."""
    script = REPO_ROOT / "benchmarks" / "real_world_fpr_runner.py"
    md_out = tmp_path / "fpr_report.md"
    proc = subprocess.run(
        [
            sys.executable,
            str(script),
            "--root",
            str(REPO_ROOT),
            "--max-fpr",
            "5.0",
            "--max-p95-ms",
            "50.0",
            "--out",
            str(md_out),
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"stderr: {proc.stderr}\nstdout: {proc.stdout}"
    data = json.loads(proc.stdout)
    assert data["passed"] is True
    assert data["false_positive_rate_pct"] <= 5.0
    assert data["recall_pct"] >= 95.0
    assert md_out.is_file()
    assert "False-Positive Rate" in md_out.read_text(encoding="utf-8")

def test_cli_invalid_labeled_corpus(tmp_path: Path, capsys):
    from benchmarks.real_world_fpr_runner import main

    manifest = tmp_path / "manifest.json"
    labels = tmp_path / "labels.jsonl"
    manifest.write_text('{"projects":[]}')
    labels.write_text("")
    args = ["--manifest", str(manifest), "--labels", str(labels), "--corpus-root", str(tmp_path), "--json"]
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["verdict"] == "invalid"
    assert main(args + ["--max-fpr", "5"]) == 2
    assert "threshold" in json.loads(capsys.readouterr().out)["error"]


def test_positive_cli_replay_and_negative_timeout(tmp_path: Path, monkeypatch):
    from benchmarks import lint_corpus as corpus
    suite = tmp_path / "tests"
    suite.mkdir()
    test = suite / "test_order.py"
    test.write_text("def test_order():\n    client.post('/order')\n")
    found = corpus.replay(REPO_ROOT, tmp_path, "tests/test_order.py")
    assert ("FAKE_PASS_NO_ASSERTION", 1) in found
    test.write_text("def test_order():\n    assert total == 42\n")
    assert corpus.replay(REPO_ROOT, tmp_path, "tests/test_order.py") == []

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("lint", 120)
    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(ValueError, match="timeout"):
        corpus.replay(REPO_ROOT, tmp_path, "tests/test_order.py")


def test_cli_replay_isolates_windows_home(tmp_path, monkeypatch):
    import ntpath
    import os
    from unittest.mock import patch
    from benchmarks import lint_corpus as corpus

    source = tmp_path / "test_order.py"
    source.write_text("def test_order():\n    assert total == 42\n")
    monkeypatch.setenv("USERPROFILE", str(tmp_path.parent))
    run = subprocess.run

    def check_home(command, **kwargs):
        with patch.dict(os.environ, kwargs["env"], clear=True):
            assert ntpath.expanduser("~") == str(tmp_path.resolve())
        return run(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", check_home)
    assert corpus.replay(REPO_ROOT, tmp_path, source.name) == []


@pytest.mark.parametrize("exit_code", [0, 1])
def test_boundary_cli_replay_rejects_empty_output(tmp_path, monkeypatch, exit_code):
    from benchmarks import lint_corpus as corpus

    source = tmp_path / "test_order.py"
    source.touch()

    def empty_output(command, **kwargs):
        return subprocess.CompletedProcess(command, exit_code)

    monkeypatch.setattr(subprocess, "run", empty_output)
    with pytest.raises(ValueError, match=f"empty report.*exit {exit_code}") as error:
        corpus.replay(REPO_ROOT, tmp_path, source.name)
    assert not isinstance(error.value, json.JSONDecodeError)


def test_fpr_cli_labeled_switch_without_other_options(tmp_path):
    script = REPO_ROOT / "benchmarks/real_world_fpr_runner.py"
    proc = subprocess.run([sys.executable, str(script), "--manifest=" + str(tmp_path / "manifest.json")],
                          text=True, capture_output=True, timeout=15)
    assert proc.returncode == 2
    assert json.loads(proc.stdout) == {"passed": False, "verdict": "invalid",
                                       "error": "Require manifest, labels and corpus root"}


def test_fpr_process_argv_selects_labeled_mode(monkeypatch, capsys):
    from benchmarks.real_world_fpr_runner import main

    monkeypatch.setattr(sys, "argv", ["runner", "--labels=labels.jsonl"])
    assert main() == 2
    assert json.loads(capsys.readouterr().out)["error"] == "Require manifest, labels and corpus root"
