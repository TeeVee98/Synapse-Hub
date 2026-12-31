#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/context/transcript_benchmark.py — Offline Antigravity Transcript Benchmark & KV-Cache Prefix Alignment Auditor.

100% offline local analyzer for Antigravity transcript.jsonl / transcript_full.jsonl sessions:
  - Normalizes turns per 10 logical actions (batch-aware apples-to-apples metric).
  - Computes P50 / P90 Time-to-First-Token (TTFT) in milliseconds.
  - Computes Prompt Cache Prefix Alignment = sum(cache_read_tokens) / sum(prev_total_ctx) across continuous turns (gap <= 60s).
  - Tracks >60s inter-turn TTL cache-miss rate and Antigravity output.txt disk-spill counts.
  - Supports Before/After A/B comparison and --gate enforcement wired to synapse.config.json::telemetry.min_kv_cache_hit_rate_pct.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import os
import io
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        sys.stderr.write("")
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        sys.stderr.write("")

_SPILL_MARKERS = (
    "the output was large and was saved to:",
    "output was truncated due to being too long",
)


@dataclass(frozen=True)
class TranscriptMetricsDTO:
    sessions_analyzed: int
    total_turns: int
    total_logical_actions: int
    turns_per_10_actions: float
    ttft_p50_ms: float
    ttft_p90_ms: float
    prefix_alignment_pct: float
    cache_hit_rate_pct: float
    long_gap_miss_rate_pct: float
    disk_spill_count: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _percentile(sorted_vals: Sequence[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(float(sorted_vals[0]), 2)
    clamped = max(0.0, min(1.0, p))
    pos = (len(sorted_vals) - 1) * clamped
    lo = int(pos)
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - lo
    val = float(sorted_vals[lo]) + (float(sorted_vals[hi]) - float(sorted_vals[lo])) * frac
    return round(val, 2)


def _load_default_min_kv_hit_pct(repo_root: str = _REPO_ROOT) -> float:
    cfg_path = os.path.join(repo_root, "synapse.config.json")
    try:
        with open(cfg_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        val = data.get("telemetry", {}).get("min_kv_cache_hit_rate_pct")
        if isinstance(val, (int, float)) and val >= 0:
            return float(val)
    except (OSError, json.JSONDecodeError, AttributeError):
        return 85.0
    return 85.0


def _contains_disk_spill(record: Dict[str, Any]) -> bool:
    for key in ("tool_output", "output", "text", "content"):
        val = record.get(key)
        if isinstance(val, str):
            low = val.lower()
            if any(marker in low for marker in _SPILL_MARKERS):
                return True
    return False


def _load_session_turns(raw_path: str) -> tuple[List[Dict[str, Any]], int]:
    if not raw_path or not os.path.isfile(raw_path):
        return [], 0
    try:
        with open(raw_path, "r", encoding="utf-8", errors="replace") as fh:
            raw_lines = fh.readlines()
    except OSError:
        return [], 0

    turns: List[Dict[str, Any]] = []
    spills = 0
    for raw_line in raw_lines:
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            rec = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if not isinstance(rec, dict):
            continue
        if _contains_disk_spill(rec):
            spills += 1
        if rec.get("type") == "turn" or "input_tokens" in rec or "ttft_ms" in rec:
            turns.append(rec)
    return turns, spills


def analyze_transcripts(
    paths: Sequence[str],
    min_prefix_align_pct: float = 85.0,
) -> TranscriptMetricsDTO:
    """Parses local transcript.jsonl files offline and aggregates latency, batching, cache, and spill metrics."""
    _ = min_prefix_align_pct
    sessions_analyzed = 0
    total_turns = 0
    total_actions = 0
    ttft_samples: List[float] = []
    cont_cache_read = 0
    cont_prev_ctx = 0
    all_cache_read = 0
    all_input_tokens = 0
    long_gap_transitions = 0
    long_gap_misses = 0
    disk_spills = 0

    for raw_path in paths:
        session_turns, session_spills = _load_session_turns(raw_path)
        disk_spills += session_spills
        if not session_turns:
            continue
        sessions_analyzed += 1

        prev_ts: Optional[float] = None
        prev_ctx: Optional[int] = None
        for turn in session_turns:
            total_turns += 1
            actions = turn.get("logical_actions")
            total_actions += int(actions) if isinstance(actions, (int, float)) and actions > 0 else 1

            ttft = turn.get("ttft_ms")
            if isinstance(ttft, (int, float)) and ttft >= 0:
                ttft_samples.append(float(ttft))

            in_toks = int(turn.get("input_tokens") or 0)
            cache_read = int(turn.get("cache_read_tokens") or 0)
            ts = turn.get("timestamp_s")
            ts_val = float(ts) if isinstance(ts, (int, float)) else None

            if in_toks > 0:
                all_input_tokens += in_toks
                all_cache_read += max(0, min(cache_read, in_toks))

            if prev_ctx and prev_ts is not None and ts_val is not None:
                gap = ts_val - prev_ts
                if gap <= 60.0:
                    cont_cache_read += max(0, min(cache_read, prev_ctx))
                    cont_prev_ctx += prev_ctx
                else:
                    long_gap_transitions += 1
                    long_gap_misses += 1 if (cache_read / float(prev_ctx)) < 0.5 else 0

            prev_ts = ts_val
            prev_ctx = in_toks if in_toks > 0 else prev_ctx

    ttft_sorted = sorted(ttft_samples)
    turns_per_10 = round((total_turns / float(total_actions)) * 10.0, 2) if total_actions > 0 else 0.0
    prefix_align = round((cont_cache_read / float(cont_prev_ctx)) * 100.0, 2) if cont_prev_ctx > 0 else 0.0
    cache_hit = round((all_cache_read / float(all_input_tokens)) * 100.0, 2) if all_input_tokens > 0 else 0.0
    long_gap_miss = (
        round((long_gap_misses / float(long_gap_transitions)) * 100.0, 2)
        if long_gap_transitions > 0
        else 0.0
    )

    return TranscriptMetricsDTO(
        sessions_analyzed=sessions_analyzed,
        total_turns=total_turns,
        total_logical_actions=total_actions,
        turns_per_10_actions=turns_per_10,
        ttft_p50_ms=_percentile(ttft_sorted, 0.50),
        ttft_p90_ms=_percentile(ttft_sorted, 0.90),
        prefix_alignment_pct=prefix_align,
        cache_hit_rate_pct=cache_hit,
        long_gap_miss_rate_pct=long_gap_miss,
        disk_spill_count=disk_spills,
    )


def compare_transcripts(
    before_paths: Sequence[str],
    after_paths: Sequence[str],
) -> Dict[str, Any]:
    """Compares before vs after transcript sets and returns normalized reduction deltas."""
    before = analyze_transcripts(before_paths)
    after = analyze_transcripts(after_paths)
    turns_delta_pct = (
        round(((after.turns_per_10_actions - before.turns_per_10_actions) / before.turns_per_10_actions) * 100.0, 2)
        if before.turns_per_10_actions > 0
        else 0.0
    )
    prefix_delta_pp = round(after.prefix_alignment_pct - before.prefix_alignment_pct, 2)
    spill_delta = after.disk_spill_count - before.disk_spill_count
    return {
        "before": before.to_dict(),
        "after": after.to_dict(),
        "delta": {
            "turns_per_10_actions_pct": turns_delta_pct,
            "prefix_alignment_pp": prefix_delta_pp,
            "disk_spill_delta": spill_delta,
        },
    }


@dataclass(frozen=True)
class DiscoveryLearningDTO:
    """Offline discovery and CLI correction-pair learning receipt."""

    missed_command_count: int
    recoverable_bytes: int
    bucket_counts: Tuple[Tuple[str, int], ...]
    correction_rules_count: int
    rules: Tuple[Tuple[str, str], ...]


def _size_bucket(nbytes: int) -> str:
    if nbytes <= 1024:
        return "<=1K"
    if nbytes <= 4096:
        return "1-4K"
    if nbytes <= 16384:
        return "4-16K"
    if nbytes <= 65536:
        return "16-64K"
    return ">64K"


def discover_missed_compressions(
    command_events: Sequence[Dict[str, object]],
    threshold_bytes: int = 4096,
) -> Dict[str, object]:
    """Buckets command output sizes and summarizes missed compression opportunities above threshold."""
    bucket_counts: Dict[str, int] = {"<=1K": 0, "1-4K": 0, "4-16K": 0, "16-64K": 0, ">64K": 0}
    missed_count = 0
    recoverable_bytes = 0
    per_cmd: Dict[str, int] = {}

    for ev in command_events:
        cmd = str(ev.get("command") or "").strip()
        raw_bytes = ev.get("output_bytes")
        if isinstance(raw_bytes, int) and not isinstance(raw_bytes, bool):
            nbytes = max(0, raw_bytes)
        else:
            nbytes = len(str(ev.get("output") or "").encode("utf-8"))
        bucket_counts[_size_bucket(nbytes)] += 1
        if nbytes > threshold_bytes:
            missed_count += 1
            recoverable_bytes += nbytes
            key = cmd or "<empty>"
            per_cmd[key] = per_cmd.get(key, 0) + nbytes

    top_commands = sorted(per_cmd.items(), key=lambda item: (-item[1], item[0]))
    return {
        "missed_command_count": missed_count,
        "recoverable_bytes": recoverable_bytes,
        "bucket_counts": bucket_counts,
        "top_commands": top_commands,
    }


def _read_jsonl_dicts(path: str) -> List[Dict[str, object]]:
    if not os.path.isfile(path):
        return []
    found: List[Dict[str, object]] = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict):
                    found.append(obj)
    except OSError:
        return []
    return found


def _load_command_events(paths: Sequence[str]) -> List[Dict[str, object]]:
    events: List[Dict[str, object]] = []
    for path in paths:
        events.extend(_read_jsonl_dicts(path))
    return events


def _load_default_discover_threshold(repo_root: str = _REPO_ROOT) -> int:
    from tools.core.agent_hooks import load_context_runtime_config

    return int(load_context_runtime_config(repo_root)["discover_threshold_bytes"])


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Offline Transcript Benchmark & KV-Cache Prefix Alignment Auditor")
    parser.add_argument("--files", nargs="+", default=[], help="Transcript JSONL file paths to analyze")
    parser.add_argument("--before", nargs="+", default=[], help="Baseline transcript JSONL paths for A/B compare")
    parser.add_argument("--after", nargs="+", default=[], help="Upgraded transcript JSONL paths for A/B compare")
    parser.add_argument("--discover", action="store_true", help="Bucket command output sizes and report missed compressions")
    parser.add_argument("--threshold-bytes", type=int, default=None, help="Minimum byte threshold for --discover (default from synapse.config.json or 4096)")
    parser.add_argument("--min-prefix-align", type=float, default=None, help="Minimum continuous prefix alignment pct")
    parser.add_argument("--gate", action="store_true", help="Exit 1 when prefix alignment falls below threshold")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    if args.discover:
        threshold_bytes = args.threshold_bytes if args.threshold_bytes is not None else _load_default_discover_threshold()
        discover_report = discover_missed_compressions(_load_command_events(args.files), threshold_bytes=threshold_bytes)
        if args.json:
            print(json.dumps(discover_report, indent=2, ensure_ascii=False))
        else:
            print(
                f"Missed={discover_report['missed_command_count']} "
                f"RecoverableBytes={discover_report['recoverable_bytes']} "
                f"Buckets={discover_report['bucket_counts']}"
            )
        return 0

    threshold = args.min_prefix_align if args.min_prefix_align is not None else _load_default_min_kv_hit_pct()

    if args.before and args.after:
        report = compare_transcripts(args.before, args.after)
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(
                f"Delta turns/10 actions: {report['delta']['turns_per_10_actions_pct']}% | "
                f"Prefix align: {report['delta']['prefix_alignment_pp']:+.2f} pp"
            )
        return 0

    metrics = analyze_transcripts(args.files, min_prefix_align_pct=threshold)
    gate_passed = (metrics.total_turns == 0) or (metrics.prefix_alignment_pct >= threshold)
    payload = {
        "threshold_pct": threshold,
        "gate_passed": gate_passed,
        "metrics": metrics.to_dict(),
    }
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(
            f"Sessions={metrics.sessions_analyzed} Turns={metrics.total_turns} "
            f"Turns/10Actions={metrics.turns_per_10_actions} "
            f"PrefixAlign={metrics.prefix_alignment_pct}% (gate>={threshold}%: {'PASS' if gate_passed else 'FAIL'})"
        )
    if args.gate and not gate_passed:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
