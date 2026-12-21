# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Compare labeled QA runs and replay provider receipts without network calls."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Sequence

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.context.paired_provider_benchmark import load_verified_receipt
from tools.core.provider_usage_adapter import ProviderUsageRecord, compare_paired_provider_runs
from tools.core.qa_memory_os import TestMemoryOS, scrub_secrets

Row = dict[str, Any]
Cases = dict[str, Row]
Finding = tuple[str, str]


def _identifier(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", value):
        raise ValueError("Expected a nonempty identifier")
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected nonempty scenario text")
    return value


def _tokens(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("Token counts must be nonnegative integers")
    return value


def _index(doc: Row) -> Cases:
    if not isinstance(doc, dict) or not isinstance(doc.get("cases"), list) or not doc["cases"]:
        raise ValueError("A nonempty case list is required")
    _identifier(doc["version"])
    _identifier(doc["suite"])
    result: Cases = {}
    for case in doc["cases"]:
        if not isinstance(case, dict):
            raise ValueError("Invalid case")
        key = _identifier(case["id"])
        if key in result:
            raise ValueError("Duplicate case ID")
        steps, expected, found = case["steps"], case["expected"], case["found"]
        if not isinstance(steps, list) or not steps or not isinstance(expected, dict) or not isinstance(found, list):
            raise ValueError("Expected steps, a defect map and a findings list")
        for step in steps:
            _text(step)
        for defect, oracle in expected.items():
            _identifier(defect)
            _text(oracle)
        if len({_identifier(item) for item in found}) != len(found):
            raise ValueError("Duplicate finding")
        if "estimated_tokens" in case:
            _tokens(case["estimated_tokens"])
        result[key] = case
    return result


def _score(cases: Cases) -> tuple[Row, set[Finding], set[Finding]]:
    expected = {(k, d) for k, row in cases.items() for d in row["expected"]}
    found = {(k, d) for k, row in cases.items() for d in row["found"]}
    controls = [row for row in cases.values() if not row["expected"]]
    hits = len(expected & found)
    misses, alarms = expected - found, found - expected
    return (
        {
            "detected": hits,
            "missed": len(misses),
            "false_alarms": len(alarms),
            "recall": hits / len(expected) if expected else None,
            "miss_rate": len(misses) / len(expected) if expected else None,
            "precision": hits / len(found) if found else None,
            "controls": len(controls),
            "false_positive_rate": sum(bool(c["found"]) for c in controls) / len(controls) if controls else None,
        },
        misses,
        alarms,
    )


def _receipt(folder: Path, version: str, case: Row) -> ProviderUsageRecord:
    name = _identifier(case.get("receipt", case["id"]))
    payload = load_verified_receipt(str(folder / f"{name}.json"))
    if payload.get("provider_observed", True) is not True or payload.get("measurement_kind") not in (
        None,
        "provider_observed",
        "paired_provider_observed",
    ):
        raise ValueError("Expected provider-observed evidence")
    record = ProviderUsageRecord(**payload["optimized"])
    if record.version != version or record.workload_id != case["id"]:
        raise ValueError("Receipt version or workload mismatch")
    for field in (record.model, record.provider, record.decoding_config_hash, record.tool_schema_hash):
        _text(field)
    for metric in (record.cost_usd, record.latency_ms):
        if metric is not None and (type(metric) not in (float, int) or not math.isfinite(metric) or metric < 0):
            raise ValueError("Invalid cost or latency")
    if record.quality_passed is not None and not isinstance(record.quality_passed, bool):
        raise ValueError("Invalid quality verdict")
    if record.quality_score is not None and (
        type(record.quality_score) not in (int, float) or not 0 <= record.quality_score <= 1
    ):
        raise ValueError("Invalid quality score")
    raw = record.raw_usage
    if not isinstance(raw, dict):
        raise ValueError("Missing raw usage")
    for input_key, output_key in (
        ("prompt_tokens", "completion_tokens"),
        ("input_tokens", "output_tokens"),
        ("prompt_token_count", "candidates_token_count"),
        ("promptTokenCount", "candidatesTokenCount"),
    ):
        if input_key in raw:
            inputs, outputs = _tokens(raw[input_key]), _tokens(raw[output_key])
            break
    else:
        raise ValueError("Missing raw token counters")
    if (inputs, outputs) != (
        _tokens(record.provider_reported_input_tokens),
        _tokens(record.provider_reported_output_tokens),
    ):
        raise ValueError("Raw usage disagrees with reported counters")
    total = _tokens(record.total_provider_tokens)
    if not total or total != inputs + outputs + _tokens(raw.get("cache_read_tokens", 0)):
        raise ValueError("Inconsistent token total")
    for key in ("total_tokens", "totalTokenCount", "total_token_count"):
        if key in raw and _tokens(raw[key]) != total:
            raise ValueError("Raw total disagrees with reported total")
    for cache in (record.provider_cached_tokens, record.cache_creation_input_tokens):
        if cache is not None:
            _tokens(cache)
    return record


def _usage(
    before: Cases, after: Cases, versions: tuple[str, str], args: argparse.Namespace, blockers: list[str]
) -> Row:
    estimate = None
    if all("estimated_tokens" in c for cases in (before, after) for c in cases.values()):
        estimate = sum(before[k]["estimated_tokens"] - after[k]["estimated_tokens"] for k in before)
    usage: Row = {
        "estimated_saved": estimate,
        "observed_saved": None,
        "estimate_error": None,
        "mean_latency_delta_ms": None,
        "cost_delta_usd": None,
        "pairs": 0,
    }
    if not args.baseline_receipts and not args.candidate_receipts:
        blockers.append("no_provider_receipts")
        return usage
    if not args.baseline_receipts or not args.candidate_receipts:
        raise ValueError("Provide both receipt directories")
    totals = [0, 0]
    costs: list[float] = []
    times: list[float] = []
    for key in sorted(before):
        base = _receipt(args.baseline_receipts, versions[0], before[key])
        candidate = _receipt(args.candidate_receipts, versions[1], after[key])
        result = compare_paired_provider_runs(base, candidate)
        if not result["accepted"] or candidate.quality_passed is False:
            blockers.append(f"provider_quality/{key}")
        totals[0] += base.total_provider_tokens
        totals[1] += candidate.total_provider_tokens
        if base.cost_usd is not None and candidate.cost_usd is not None:
            costs.append(candidate.cost_usd - base.cost_usd)
        if base.latency_ms is not None and candidate.latency_ms is not None:
            times.append(candidate.latency_ms - base.latency_ms)
    saved = totals[0] - totals[1]
    usage.update(
        pairs=len(before),
        baseline_tokens=totals[0],
        candidate_tokens=totals[1],
        observed_saved=saved,
        estimate_error=estimate - saved if estimate is not None else None,
    )
    if saved < 0:
        blockers.append("token_increase")
    for field, samples, divisor in (("cost_delta_usd", costs, 1), ("mean_latency_delta_ms", times, len(before))):
        if len(samples) != len(before):
            blockers.append("missing_" + field)
        else:
            delta = round(math.fsum(samples) / divisor, 9)
            usage[field] = delta
            if delta > 0:
                blockers.append("increased_" + field)
    return usage


def _regressions(suite: str, cases: Cases, missed: set[Finding], db: Path | None) -> list[Row]:
    """Keep one reusable scenario per suite/case/defect, even after recovery."""
    prefix = f"ai-regression:{suite}:"
    deck: Cases = {}
    memory = TestMemoryOS(str(db)) if db else None
    if memory:
        deck = {r["block_key"]: r["data"] for r in memory.list_core() if r["block_key"].startswith(prefix)}
    for case, defect in sorted(missed):
        key = f"{prefix}{case}:{defect}"
        if key not in deck:
            row = cases[case]
            deck[key] = {
                "case": case,
                "defect": defect,
                "steps": [scrub_secrets(s) for s in row["steps"]],
                "expected": scrub_secrets(row["expected"][defect]),
            }
            if memory:
                memory.update_core(key, deck[key])
    scenarios = []
    for key, item in sorted(deck.items()):
        current = cases.get(item["case"])
        defect = item["defect"]
        status = "uncovered"
        if (
            current
            and defect in current["expected"]
            and scrub_secrets(current["expected"][defect]) == item["expected"]
            and [scrub_secrets(s) for s in current["steps"]] == item["steps"]
        ):
            status = "detected" if defect in current["found"] else "missed"
        scenarios.append({**item, "status": status})
    return scenarios


def compare(baseline: Row, candidate: Row, args: argparse.Namespace) -> Row:
    before, after = _index(baseline), _index(candidate)
    versions = baseline["version"], candidate["version"]
    if versions[0] == versions[1] or baseline["suite"] != candidate["suite"] or before.keys() != after.keys():
        raise ValueError("Expected distinct versions and identical suite and case IDs")
    if any(before[k][field] != after[k][field] for k in before for field in ("expected", "steps")):
        raise ValueError("Oracle or reproduction steps changed")
    old, missed, alarms = _score(before)
    new, now_missed, now_alarms = _score(after)
    blockers: list[str] = []
    if not new["controls"] or new["recall"] is None:
        blockers.append("missing_controls_or_defects")
    if not new["detected"]:
        blockers.append("no_detections")
    if now_missed - missed:
        blockers.append("new_misses")
    if now_alarms - alarms:
        blockers.append("new_false_alarms")
    usage = _usage(before, after, versions, args, blockers)
    deck = _regressions(baseline["suite"], after, missed | now_missed, args.memory_db)
    if any(row["status"] == "uncovered" for row in deck):
        blockers.append("uncovered_regression")
    return {
        "suite": baseline["suite"],
        "cases": len(before),
        "baseline": dict(old, version=versions[0]),
        "candidate": dict(new, version=versions[1]),
        "usage": usage,
        "regressions": deck,
        "new_misses": sorted(now_missed - missed),
        "new_false_alarms": sorted(now_alarms - alarms),
        "recovered": sorted(missed - now_missed),
        "blockers": blockers,
        "gate_passed": not blockers,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--baseline-receipts", type=Path)
    parser.add_argument("--candidate-receipts", type=Path)
    parser.add_argument("--memory-db", type=Path, help="Persist and replay missed scenarios in local QA memory")
    parser.add_argument("--gate", action="store_true", help="Exit 1 for missing evidence or a regression")
    args = parser.parse_args(argv)
    try:
        report = compare(
            json.loads(args.baseline.read_text(encoding="utf-8")),
            json.loads(args.candidate.read_text(encoding="utf-8")),
            args,
        )
        print(json.dumps(report, indent=2, allow_nan=False))
    except (ValueError, OSError, TypeError, KeyError, OverflowError, sqlite3.Error) as error:
        print(json.dumps({"error": str(error), "gate_passed": False}))
        return 2
    return int(args.gate and not report["gate_passed"])


if __name__ == "__main__":
    raise SystemExit(main())
