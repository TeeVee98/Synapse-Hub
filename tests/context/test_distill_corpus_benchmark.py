#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
4-Scenario Verification Suite for tools/context/distill_corpus_benchmark.py & distill_log truncation disclosure.
"""

from __future__ import annotations

import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def test_m7_positive_multi_framework_corpus_recall_precision_and_percentiles() -> None:
    """Positive: Versioned multi-framework corpus reports p50/p95 reduction, high recall/precision, and recoverability."""
    from tools.context.distill_corpus_benchmark import (
        CORPUS_VERSION,
        DistillCorpusMetricsDTO,
        evaluate_distill_corpus,
    )

    metrics = evaluate_distill_corpus(token_budget=800)
    assert isinstance(metrics, DistillCorpusMetricsDTO)
    assert metrics.corpus_version == CORPUS_VERSION
    assert metrics.sample_count >= 25
    for fw in ("pytest", "playwright", "jest", "gradle_katalon", "cypress", "generic_runner"):
        assert fw in metrics.frameworks_covered
    assert metrics.byte_reduction_p50_pct > 40.0
    assert metrics.byte_reduction_p95_pct >= metrics.byte_reduction_p50_pct
    assert metrics.token_reduction_p50_pct > 40.0
    assert metrics.failure_signal_recall >= 0.85
    assert metrics.failure_signal_precision >= 0.80
    assert metrics.artifact_recoverability_rate == 1.0
    assert metrics.truth_anchor_pass_rate == 1.0
    assert metrics.estimator_exactness_label in ("exact_bpe", "heuristic_fallback")


def test_m7_negative_missing_or_malformed_corpus_raises_value_error(tmp_path: Path) -> None:
    """Negative: Non-existent corpus path or empty samples list fails closed with ValueError."""
    from tools.context.distill_corpus_benchmark import evaluate_distill_corpus

    with pytest.raises(ValueError):
        evaluate_distill_corpus(corpus_path=str(tmp_path / "does_not_exist.json"))

    empty_corpus = tmp_path / "empty.json"
    empty_corpus.write_text(json.dumps({"corpus_version": "0.1", "samples": []}), encoding="utf-8")
    with pytest.raises(ValueError):
        evaluate_distill_corpus(corpus_path=str(empty_corpus))


def test_m7_boundary_more_than_five_failure_blocks_discloses_omitted_count_and_pointer(tmp_path: Path) -> None:
    """Boundary: When >5 failure blocks occur, distill() discloses omitted_failure_blocks and raw artifact path."""
    from tools.core.distill_log import distill

    blocks = []
    for i in range(8):
        blocks.append(f"FAILED tests/test_mod_{i}.py::test_case_{i} - AssertionError: mismatch {i}\n" + "\n".join(f"  info line {j}" for j in range(18)))
    raw_log = "\n".join(blocks)
    raw_file = tmp_path / "eight_failures.log"
    raw_file.write_text(raw_log, encoding="utf-8")

    out = distill(raw_log, max_lines=120, exit_code=1, raw_log_path=str(raw_file), token_budget=1200)
    assert "Truncated: True" in out
    assert "Omitted Failure Blocks: 3" in out
    assert "[RAW LOG ARTIFACT]" in out
    assert "eight_failures.log" in out


def test_m7_cli_resilience_json_output_and_custom_corpus(tmp_path: Path) -> None:
    """CLI/Resilience: Running distill_corpus_benchmark.py --json returns valid deterministic JSON."""
    script = REPO_ROOT / "tools" / "context" / "distill_corpus_benchmark.py"
    proc = run_cli_inprocess(
        [sys.executable, str(script), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["corpus_version"] == "2.0.0"
    assert data["provider_observed"] is False
    assert data["metrics"]["sample_count"] >= 25
    assert "by_framework" in data
    assert "per_sample" in data


def test_versioned_corpus_preserves_all_logs_and_labels():
    """Pin all v2.0.0 fixtures, including ordering, noise, exit codes and signal labels."""
    import hashlib
    from tools.context.distill_corpus_benchmark import _build_default_log_corpus

    samples = _build_default_log_corpus()
    assert len({sample["id"] for sample in samples}) == 25
    payload = json.dumps(samples, sort_keys=True).encode("utf-8")
    assert hashlib.sha256(payload).hexdigest() == "58b38645f97542d8720fbb49ceadb16db3fb163ecc230ee07a9a2569718ad8c9"
