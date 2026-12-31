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


# ---------------------------------------------------------------------------
# M8: Transcript discover & learn CLI Correction Miner
# ---------------------------------------------------------------------------


def test_m8_positive_discover_buckets_and_learn_correction_pairs() -> None:
    """Positive: discover buckets missed >4K outputs; learn mines deduplicated fail->succeed pairs."""
    import tools.context.transcript_benchmark as tb
    import tools.core.cache_resolver as cr

    for sym in ("DiscoveryLearningDTO", "discover_missed_compressions"):
        assert hasattr(tb, sym), f"{sym} missing in transcript_benchmark"
    for sym in ("is_user_rejection_output", "classify_cli_error", "mine_cli_correction_pairs"):
        assert hasattr(cr, sym), f"{sym} missing in cache_resolver"

    dto = tb.DiscoveryLearningDTO(
        missed_command_count=2,
        recoverable_bytes=20000,
        bucket_counts=(("4-16K", 1), ("16-64K", 1)),
        correction_rules_count=1,
        rules=(("unknown_flag:pytest -z", "pytest -q"),),
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        dto.missed_command_count = 0  # type: ignore[misc]

    events = [
        {"command": "echo hi", "output_bytes": 512},
        {"command": "ls", "output_bytes": 1024},
        {"command": "git status", "output_bytes": 2048},
        {"command": "git status", "output_bytes": 4096},
        {"command": "pytest -q", "output_bytes": 8000},
        {"command": "npm test", "output_bytes": 20000},
        {"command": "cat big.log", "output": "x" * 70000},
    ]
    disc = tb.discover_missed_compressions(events, threshold_bytes=4096)
    assert disc["missed_command_count"] == 3
    assert disc["recoverable_bytes"] == 98000
    assert disc["bucket_counts"] == {
        "<=1K": 2,
        "1-4K": 2,
        "4-16K": 1,
        "16-64K": 1,
        ">64K": 1,
    }
    assert disc["top_commands"][0] == ("cat big.log", 70000)

    cli_events = [
        {"command": "pytest --bad-flag", "exit_code": 2, "output": "unrecognized arguments: --bad-flag"},
        {"command": "pytest -q", "exit_code": 0, "output": "1 passed"},
        # Duplicate pair should be deduplicated
        {"command": "pytest --bad-flag", "exit_code": 2, "output": "unrecognized arguments: --bad-flag"},
        {"command": "pytest -q", "exit_code": 0, "output": "1 passed"},
        # Different base command pair
        {"command": "cat missing.txt", "exit_code": 1, "output": "No such file or directory"},
        {"command": "cat real.txt", "exit_code": 0, "output": "ok"},
    ]
    learned = cr.mine_cli_correction_pairs(cli_events)
    assert isinstance(learned, tb.DiscoveryLearningDTO)
    assert learned.correction_rules_count == 2
    assert learned.rules == (
        ("unknown_flag:pytest --bad-flag", "pytest -q"),
        ("wrong_path:cat missing.txt", "cat real.txt"),
    )


def test_m8_negative_filters_user_rejections_and_classifies_all_errors() -> None:
    """Negative: user rejections never count as CLI failures; all error categories classify accurately."""
    import tools.core.cache_resolver as cr

    for sym in ("is_user_rejection_output", "classify_cli_error", "mine_cli_correction_pairs"):
        assert hasattr(cr, sym), f"{sym} missing"

    assert cr.is_user_rejection_output("The user doesn't want to proceed with this tool use.") is True
    assert cr.is_user_rejection_output("Operation cancelled by user") is True
    assert cr.is_user_rejection_output("Permission denied by user") is True
    assert cr.is_user_rejection_output("rejected by user") is True
    assert cr.is_user_rejection_output("aborted by user") is True
    assert cr.is_user_rejection_output("declined by user") is True
    assert cr.is_user_rejection_output("unknown option: --foo") is False

    assert cr.classify_cli_error("error: unknown option --foo") == "unknown_flag"
    assert cr.classify_cli_error("bash: foobar: command not found") == "command_not_found"
    assert cr.classify_cli_error("error: missing required argument") == "missing_arg"
    assert cr.classify_cli_error("EACCES: permission denied") == "permission_denied"
    assert cr.classify_cli_error("ENOENT: no such file or directory") == "wrong_path"
    assert cr.classify_cli_error("assertion failed 1 != 2") == "other"

    rejected_events = [
        {"command": "rm -rf build", "exit_code": 1, "output": "Operation cancelled by user"},
        {"command": "rm -rf dist", "exit_code": 0, "output": "ok"},
    ]
    res = cr.mine_cli_correction_pairs(rejected_events)
    assert res.correction_rules_count == 0
    assert res.rules == ()


def test_m8_boundary_empty_small_exact_threshold_and_same_command() -> None:
    """Boundary: empty inputs, output_bytes == threshold excluded, exact >16K/>64K boundaries, identical cmd skipped."""
    import tools.context.transcript_benchmark as tb
    import tools.core.cache_resolver as cr

    assert hasattr(tb, "discover_missed_compressions"), "discover_missed_compressions missing"
    assert hasattr(cr, "mine_cli_correction_pairs"), "mine_cli_correction_pairs missing"

    empty_disc = tb.discover_missed_compressions([])
    assert empty_disc["missed_command_count"] == 0
    assert empty_disc["recoverable_bytes"] == 0
    assert empty_disc["top_commands"] == []
    assert empty_disc["bucket_counts"] == {"<=1K": 0, "1-4K": 0, "4-16K": 0, "16-64K": 0, ">64K": 0}

    boundary_disc = tb.discover_missed_compressions([
        {"command": "b1", "output_bytes": 16384},
        {"command": "b2", "output_bytes": 65536},
        {"command": "b3", "output_bytes": 65537},
        {"command": "", "output_bytes": 0},
    ])
    assert boundary_disc["bucket_counts"] == {"<=1K": 1, "1-4K": 0, "4-16K": 1, "16-64K": 1, ">64K": 1}
    assert boundary_disc["missed_command_count"] == 3

    same_cmd = cr.mine_cli_correction_pairs([
        {"command": "", "exit_code": 1, "output": "fail"},
        {"command": "pytest -q", "exit_code": 1, "output": "flaky fail"},
        {"command": "pytest -q", "exit_code": 0, "output": "pass"},
        {"command": "ls", "exit_code": 0, "output": "ok"},
    ])
    assert same_cmd.correction_rules_count == 0
    assert cr.mine_cli_correction_pairs([]).rules == ()


def test_m8_resilience_custom_threshold_and_offline_isolation() -> None:
    """CLI/Resilience: custom threshold_bytes works offline and output fallback counts UTF-8 bytes accurately."""
    import tools.context.transcript_benchmark as tb
    import tools.core.cache_resolver as cr

    assert hasattr(tb, "discover_missed_compressions"), "discover_missed_compressions missing"
    assert hasattr(cr, "mine_cli_correction_pairs"), "mine_cli_correction_pairs missing"

    disc = tb.discover_missed_compressions(
        [{"command": "echo utf8", "output": "é" * 600}],
        threshold_bytes=1000,
    )
    assert disc["missed_command_count"] == 1
    assert disc["recoverable_bytes"] == 1200
    assert disc["bucket_counts"]["1-4K"] == 1

    # Mixed failure without trailing success produces no rule
    unpaired = cr.mine_cli_correction_pairs([
        {"command": "git push", "exit_code": 1, "output": "Permission denied"},
    ])
    assert unpaired.correction_rules_count == 0
    assert unpaired.missed_command_count == 0
    assert unpaired.recoverable_bytes == 0
    assert unpaired.bucket_counts == ()


def test_p2w1_positive_cli_discover_and_mine_corrections_plus_ab_savings(tmp_path: Path) -> None:
    """Positive: --discover and mine-corrections CLIs emit valid JSON/text; offline A/B saves >30% bytes."""
    import tools.context.high_density_encoder as hde
    import tools.context.transcript_benchmark as tb
    import tools.core.cache_resolver as cr
    import tools.core.distill_log as dl
    from unittest.mock import patch

    events_file = _write_jsonl(
        tmp_path / "cmd_events.jsonl",
        [
            {"command": "pytest --nope", "exit_code": 2, "output": "unrecognized arguments: --nope"},
            {"command": "pytest -q", "exit_code": 0, "output": "ok\n" * 600},
            {"command": "git log", "exit_code": 0, "output": "line\n" * 500},
        ],
    )
    disc_json = run_cli_inprocess(
        [sys.executable, "tools/context/transcript_benchmark.py", "--discover", "--files", events_file, "--threshold-bytes", "1000", "--json"],
        capture_output=True, text=True, check=False,
    )
    assert disc_json.returncode == 0, disc_json.stderr
    d_payload = json.loads(disc_json.stdout)
    assert d_payload["missed_command_count"] == 2
    assert d_payload["recoverable_bytes"] > 3000

    disc_txt = run_cli_inprocess(
        [sys.executable, "tools/context/transcript_benchmark.py", "--discover", "--files", events_file, "--threshold-bytes", "1000"],
        capture_output=True, text=True, check=False,
    )
    assert disc_txt.returncode == 0
    assert "Missed=2" in disc_txt.stdout

    # mine-corrections JSON + --persist into isolated temp DB
    temp_db = str(tmp_path / "mem.db")
    with patch.object(cr, "DB_FILE", temp_db), patch.object(cr, "resolve_db_path", return_value=temp_db):
        mine_json = run_cli_inprocess(
            [sys.executable, "tools/core/cache_resolver.py", "mine-corrections", "--events", events_file, "--persist", "--json"],
            capture_output=True, text=True, check=False,
        )
    assert mine_json.returncode == 0, mine_json.stderr
    m_payload = json.loads(mine_json.stdout)
    assert m_payload["correction_rules_count"] == 1
    assert m_payload["persisted_count"] == 1
    assert m_payload["rules"][0] == ["unknown_flag:pytest --nope", "pytest -q"]

    # End-to-end offline A/B reduction > 30% combining distill() + TOON legend encoding
    raw_log = "\n".join(["[INFO] noisy worker progress line"] * 60 + ["ERROR: auth assertion failed at line 42"])
    raw_records = [{"file": f"tests/auth/checkout/spec_{i}.py", "status": "ok"} for i in range(20)]
    raw_total_bytes = len(raw_log.encode("utf-8")) + len(json.dumps(raw_records, separators=(",", ":")).encode("utf-8"))
    compact_log = dl.distill(raw_log, exit_code=1, command="pytest -q")
    compact_rec = hde.encode_toon_with_legend(raw_records)
    compact_total_bytes = len(compact_log.encode("utf-8")) + len(compact_rec.encoded.encode("utf-8"))
    assert compact_rec.used_compact is True
    assert (1.0 - (compact_total_bytes / raw_total_bytes)) > 0.30
    disc_ab = tb.discover_missed_compressions([{"command": "pytest -q", "output": raw_log}], threshold_bytes=512)
    assert disc_ab["missed_command_count"] == 1


def test_p2w1_negative_and_boundary_cli_missing_events_and_empty(tmp_path: Path) -> None:
    """Negative & Boundary: mine-corrections missing file exits 1; --discover on empty file returns 0."""
    missing = run_cli_inprocess(
        [sys.executable, "tools/core/cache_resolver.py", "mine-corrections", "--events", str(tmp_path / "missing.jsonl"), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert missing.returncode == 1

    empty_file = tmp_path / "empty_ev.jsonl"
    empty_file.write_text("{corrupt\n", encoding="utf-8")
    disc_empty = run_cli_inprocess(
        [sys.executable, "tools/context/transcript_benchmark.py", "--discover", "--files", str(empty_file), "--json"],
        capture_output=True, text=True, check=False,
    )
    assert disc_empty.returncode == 0
    assert json.loads(disc_empty.stdout)["missed_command_count"] == 0

    mine_txt = run_cli_inprocess(
        [sys.executable, "tools/core/cache_resolver.py", "mine-corrections", "--events", str(empty_file)],
        capture_output=True, text=True, check=False,
    )
    assert mine_txt.returncode == 0
    assert "0" in mine_txt.stdout


def test_p3_discover_default_threshold_and_20_session_ab_benchmark(tmp_path: Path) -> None:
    """P3: --discover reads context_runtime.discover_threshold_bytes; 20-session offline A/B saves >40% bytes."""
    import tools.context.high_density_encoder as hde
    import tools.context.transcript_benchmark as tb
    import tools.core.declarative_filters as df
    import tools.core.distill_log as dl

    assert hasattr(tb, "_load_default_discover_threshold"), "_load_default_discover_threshold missing"
    assert tb._load_default_discover_threshold(str(tmp_path)) == 4096
    (tmp_path / "synapse.config.json").write_text(
        json.dumps({"context_runtime": {"discover_threshold_bytes": 512}}),
        encoding="utf-8",
    )
    assert tb._load_default_discover_threshold(str(tmp_path)) == 512
    (tmp_path / "synapse.config.json").write_text(
        json.dumps({"context_runtime": {"discover_threshold_bytes": 10}}),
        encoding="utf-8",
    )
    assert tb._load_default_discover_threshold(str(tmp_path)) == 4096

    # 20-session realistic offline A/B benchmark across QA runners + tabular JSON
    specs = {s.name: s for s in df.load_builtin_filters_with_tests()[0]}
    sessions_raw = [
        ("playwright test", "Running 12 tests using 4 workers\n" + "[INFO] progress tick\n" * 40 + "1 failed auth.spec.ts\n"),
        ("pytest -q", "platform darwin -- Python 3.12\nrootdir: /repo\n" + "plugins: anyio\n" * 30 + "FAILED test_a.py::test_x\n"),
        ("vitest run", " RUN  v2.0.0\n" + " ✓ spec_ok.test.ts\n" * 40 + " FAIL cart.test.ts\n"),
        ("git status", "On branch main\nYour branch is up to date\n" + '  (use "git add" to update)\n' * 20 + "modified: app.py\n"),
        ("docker build .", "#1 [internal] load build\n" + "#2 DONE 0.1s\n" * 35 + "ERROR: build failed\n"),
    ]
    raw_bytes = 0
    compact_bytes = 0
    before_files, after_files = [], []
    for idx in range(20):
        cmd, out = sessions_raw[idx % len(sessions_raw)]
        tbl = [{"file": f"tests/module_{idx}/suite_{j}.py", "status": "ok"} for j in range(15)]
        raw_tbl = json.dumps(tbl, separators=(",", ":"))
        raw_bytes += len(out.encode("utf-8")) + len(raw_tbl.encode("utf-8"))
        spec_key = ("playwright-noise", "pytest-summary", "vitest-noise", "git-compact", "docker-build")[idx % 5]
        filtered = df.apply_declarative_filter(cmd, out, specs[spec_key])
        distilled = dl.distill(filtered, exit_code=1, command=cmd)
        toon = hde.encode_toon_with_legend(tbl)
        compact_bytes += len(distilled.encode("utf-8")) + len(toon.encoded.encode("utf-8"))
        before_files.append(_write_jsonl(tmp_path / f"b_{idx}.jsonl", [
            {"type": "turn", "timestamp_s": 10.0, "ttft_ms": 6000.0, "input_tokens": 20000, "cache_read_tokens": 0, "logical_actions": 1},
            {"type": "turn", "timestamp_s": 25.0, "ttft_ms": 6000.0, "input_tokens": 22000, "cache_read_tokens": 17000, "logical_actions": 1},
        ]))
        after_files.append(_write_jsonl(tmp_path / f"a_{idx}.jsonl", [
            {"type": "turn", "timestamp_s": 10.0, "ttft_ms": 4000.0, "input_tokens": 12000, "cache_read_tokens": 0, "logical_actions": 4},
            {"type": "turn", "timestamp_s": 25.0, "ttft_ms": 4000.0, "input_tokens": 13000, "cache_read_tokens": 11500, "logical_actions": 4},
        ]))

    reduction = 1.0 - (compact_bytes / raw_bytes)
    assert reduction > 0.40, f"Expected >40% A/B savings across 20 sessions, got {reduction:.2%}"
    cmp_res = compare_transcripts(before_files, after_files)
    assert cmp_res["before"]["sessions_analyzed"] == 20
    assert cmp_res["after"]["sessions_analyzed"] == 20
    assert cmp_res["delta"]["turns_per_10_actions_pct"] < 0
    assert cmp_res["delta"]["prefix_alignment_pp"] > 0
