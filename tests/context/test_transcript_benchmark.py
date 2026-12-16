# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-scenario TDD suite for M6: Offline Transcript Benchmark & KV-Cache Prefix Alignment Auditor."""

from __future__ import annotations

import dataclasses
import json
from tests.helpers.cli_harness import run_cli_inprocess
import sys
from pathlib import Path

import pytest

from tools.context.transcript_benchmark import (
    TranscriptMetricsDTO,
    _load_default_min_kv_hit_pct,
    _percentile,
    analyze_transcripts,
    compare_transcripts,
)


def _write_jsonl(path: Path, records: list[dict[str, object]]) -> str:
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return str(path)


# ---------------------------------------------------------------------------
# 1. POSITIVE (Happy Path — Single Session & Before/After A/B Comparison)
# ---------------------------------------------------------------------------


def test_m6_positive_analyzes_turns_actions_ttft_prefix_alignment_and_spills(tmp_path: Path) -> None:
    session_file = _write_jsonl(
        tmp_path / "transcript.jsonl",
        [
            {
                "type": "turn",
                "timestamp_s": 1000.0,
                "ttft_ms": 4000.0,
                "input_tokens": 20_000,
                "cache_read_tokens": 0,
                "logical_actions": 4,
                "tool_output": "normal inline output",
            },
            {
                "type": "turn",
                "timestamp_s": 1020.0,
                "ttft_ms": 6000.0,
                "input_tokens": 22_000,
                "cache_read_tokens": 19_600,
                "logical_actions": 5,
                "tool_output": "The output was large and was saved to: /tmp/output.txt",
            },
            {
                "type": "turn",
                "timestamp_s": 1045.0,
                "ttft_ms": 8000.0,
                "input_tokens": 25_000,
                "cache_read_tokens": 21_560,
                "logical_actions": 6,
                "tool_output": "inline ok",
            },
            {
                "type": "turn",
                "timestamp_s": 1150.0,  # > 60s gap -> cache miss
                "ttft_ms": 11000.0,
                "input_tokens": 26_000,
                "cache_read_tokens": 5_000,
                "logical_actions": 5,
                "tool_output": "inline ok",
            },
        ],
    )

    metrics = analyze_transcripts([session_file])
    assert isinstance(metrics, TranscriptMetricsDTO)
    assert metrics.sessions_analyzed == 1
    assert metrics.total_turns == 4
    assert metrics.total_logical_actions == 20
    assert metrics.turns_per_10_actions == 2.0
    assert metrics.ttft_p50_ms == 6000.0 or metrics.ttft_p50_ms == 7000.0
    assert metrics.ttft_p90_ms >= 8000.0
    # Continuous turns (gap <= 60s): (19600 + 21560) / (20000 + 22000) = 41160 / 42000 = 98.0%
    assert abs(metrics.prefix_alignment_pct - 98.0) < 0.2
    assert metrics.long_gap_miss_rate_pct == 100.0
    assert metrics.disk_spill_count == 1


def test_m6_positive_ab_compare_computes_reduction_deltas(tmp_path: Path) -> None:
    before = _write_jsonl(
        tmp_path / "before.jsonl",
        [
            {"type": "turn", "timestamp_s": 10.0, "ttft_ms": 7000.0, "input_tokens": 20_000, "cache_read_tokens": 0, "logical_actions": 1},
            {"type": "turn", "timestamp_s": 25.0, "ttft_ms": 7000.0, "input_tokens": 22_000, "cache_read_tokens": 18_000, "logical_actions": 1},
            {"type": "turn", "timestamp_s": 40.0, "ttft_ms": 7000.0, "input_tokens": 24_000, "cache_read_tokens": 19_800, "logical_actions": 2},
            {"type": "turn", "timestamp_s": 55.0, "ttft_ms": 7000.0, "input_tokens": 26_000, "cache_read_tokens": 21_600, "logical_actions": 1},
        ],
    )
    after = _write_jsonl(
        tmp_path / "after.jsonl",
        [
            {"type": "turn", "timestamp_s": 10.0, "ttft_ms": 6000.0, "input_tokens": 20_000, "cache_read_tokens": 0, "logical_actions": 5},
            {"type": "turn", "timestamp_s": 25.0, "ttft_ms": 6000.0, "input_tokens": 22_000, "cache_read_tokens": 19_800, "logical_actions": 5},
        ],
    )
    cmp = compare_transcripts([before], [after])
    assert cmp["delta"]["turns_per_10_actions_pct"] < 0  # Fewer turns per 10 actions
    assert cmp["delta"]["prefix_alignment_pp"] > 0  # Higher alignment


# ---------------------------------------------------------------------------
# 2. NEGATIVE (Malformed JSONL Lines & Missing Files)
# ---------------------------------------------------------------------------


def test_m6_negative_skips_malformed_jsonl_and_missing_paths(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.jsonl"
    corrupt.write_text(
        "{broken json\n"
        + json.dumps({"type": "turn", "timestamp_s": 100.0, "ttft_ms": 5000.0, "input_tokens": 15_000, "cache_read_tokens": 0, "logical_actions": 2})
        + "\nnot-a-dict\n",
        encoding="utf-8",
    )
    metrics = analyze_transcripts([str(corrupt), str(tmp_path / "missing.jsonl")])
    assert metrics.sessions_analyzed == 1
    assert metrics.total_turns == 1
    assert metrics.total_logical_actions == 2


# ---------------------------------------------------------------------------
# 3. BOUNDARY (Empty List / Empty File / Zero Actions)
# ---------------------------------------------------------------------------


def test_m6_boundary_empty_inputs_return_zeroed_metrics(tmp_path: Path) -> None:
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    m1 = analyze_transcripts([])
    m2 = analyze_transcripts([str(empty)])
    for m in (m1, m2):
        assert m.total_turns == 0
        assert m.turns_per_10_actions == 0.0
        assert m.ttft_p50_ms == 0.0
        assert m.ttft_p90_ms == 0.0
        assert m.prefix_alignment_pct == 0.0
        assert m.disk_spill_count == 0

    with pytest.raises(dataclasses.FrozenInstanceError):
        m1.total_turns = 99  # type: ignore[misc]

    assert _percentile([], 0.5) == 0.0
    assert _percentile([10.0, 20.0], 1.0) == 20.0

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    (cfg_dir / "synapse.config.json").write_text(
        json.dumps({"telemetry": {"min_kv_cache_hit_rate_pct": 92.5}}),
        encoding="utf-8",
    )
    assert _load_default_min_kv_hit_pct(str(cfg_dir)) == 92.5
    (cfg_dir / "synapse.config.json").write_text(
        json.dumps({"telemetry": {"min_kv_cache_hit_rate_pct": -5.0}}),
        encoding="utf-8",
    )
    assert _load_default_min_kv_hit_pct(str(cfg_dir)) == 85.0

    mixed_types = _write_jsonl(
        tmp_path / "mixed.jsonl",
        [
            {"type": "meta", "event": "session_start"},
            {"type": "turn"},
            {"input_tokens": 500},
        ],
    )
    m_mixed = analyze_transcripts([mixed_types])
    assert m_mixed.total_turns == 2


# ---------------------------------------------------------------------------
# 4. RESILIENCE / CLI CONTRACT (--json & --gate Threshold Exit Codes)
# ---------------------------------------------------------------------------


def test_m6_cli_contract_json_and_gate_pass_fail(tmp_path: Path) -> None:
    good = _write_jsonl(
        tmp_path / "good.jsonl",
        [
            {"type": "turn", "timestamp_s": 10.0, "ttft_ms": 5000.0, "input_tokens": 20_000, "cache_read_tokens": 0, "logical_actions": 4},
            {"type": "turn", "timestamp_s": 20.0, "ttft_ms": 5000.0, "input_tokens": 21_000, "cache_read_tokens": 19_000, "logical_actions": 4},
        ],
    )
    bad = _write_jsonl(
        tmp_path / "bad.jsonl",
        [
            {"type": "turn", "timestamp_s": 10.0, "ttft_ms": 5000.0, "input_tokens": 20_000, "cache_read_tokens": 0, "logical_actions": 1},
            {"type": "turn", "timestamp_s": 20.0, "ttft_ms": 5000.0, "input_tokens": 21_000, "cache_read_tokens": 4_000, "logical_actions": 1},
        ],
    )

    p_pass = run_cli_inprocess(
        [sys.executable, "tools/context/transcript_benchmark.py", "--files", good, "--gate", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_pass.returncode == 0, p_pass.stderr
    data_pass = json.loads(p_pass.stdout)
    assert data_pass["gate_passed"] is True
    assert data_pass["metrics"]["prefix_alignment_pct"] >= 85.0

    p_fail = run_cli_inprocess(
        [sys.executable, "tools/context/transcript_benchmark.py", "--files", bad, "--gate", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_fail.returncode == 1
    data_fail = json.loads(p_fail.stdout)
    assert data_fail["gate_passed"] is False
