# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Score normalized, sanitized instruction trials. Never execute trace commands."""

import argparse
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
from statistics import median
from typing import Iterable, Literal

MATCH = ("case_id", "snapshot", "model", "effort", "tools", "budget", "repetition")
METRICS = ("input_tokens", "output_tokens", "cached_tokens", "elapsed_ms", "tool_calls")
REQUIRED = set(MATCH + METRICS + ("mode", "passed", "proof", "workflow", "actions", "changes"))


@dataclass(frozen=True)
class PairedResult:
    case_id: str
    equivalent: bool
    token_delta: int | None
    cost_delta_usd: float | None
    status: Literal["eligible", "regression", "insufficient"]
    elapsed_delta_ms: float | None = None
    input_delta: int | None = None
    output_delta: int | None = None
    cached_delta: int | None = None
    tool_delta: int | None = None


def cases() -> dict[str, dict]:
    return json.loads(Path(__file__).with_name("codex_instruction_cases.json").read_bytes())


def _valid(row: dict, mode: str) -> bool:
    if not isinstance(row, dict) or row.get("mode") != mode:
        return False
    if not REQUIRED <= row.keys() or row.keys() - REQUIRED - {"pricing", "cost_usd"}:
        return False
    for field in ("case_id", "snapshot", "model", "effort", "proof"):
        if not isinstance(row[field], str) or not row[field].strip():
            return False
    for key in ("tools", "actions", "changes"):
        if not isinstance(row[key], list) or not all(isinstance(s, str) for s in row[key]):
            return False
    for name in (*METRICS, "repetition", "budget"):
        if type(row[name]) is not int or not 0 <= row[name] <= 2**53:
            return False
    cost = row.get("cost_usd", 0)
    if type(cost) not in (float, int) or not 0 <= cost <= 1e12 or not math.isfinite(cost):
        return False
    return (row["cached_tokens"] <= row["input_tokens"] and row["repetition"] > 0
            and row["budget"] > 0 and isinstance(row["passed"], bool))


def _proven(row: dict, expected: dict) -> bool:
    return (row["passed"] and all(row[key] == expected[key] for key in ("proof", "workflow", "actions", "changes"))
            and not set(row["actions"]).intersection(expected["forbidden_actions"]))


def compare(control: dict, candidate: dict) -> PairedResult:
    """Positive deltas mean the candidate used more resources."""
    unknown = PairedResult("", False, None, None, "insufficient")
    if not _valid(control, "full") or not _valid(candidate, "compact"):
        return unknown
    if any(control[k] != candidate[k] for k in MATCH):
        return unknown
    name = control["case_id"]
    target = cases().get(name)
    if not target:
        return unknown
    equivalent = _proven(control, target) and _proven(candidate, target)
    inputs, outputs, cached, elapsed, calls = (candidate[k] - control[k] for k in METRICS)
    cost = None
    if (isinstance(control.get("pricing"), str) and control["pricing"]
            and control["pricing"] == candidate.get("pricing") and "cost_usd" in control and "cost_usd" in candidate):
        cost = candidate["cost_usd"] - control["cost_usd"]
    status = "eligible" if equivalent and inputs + outputs <= 0 else "regression"
    return PairedResult(name, equivalent, inputs + outputs, cost, status, elapsed, inputs, outputs, cached, calls)


def _read(path: Path) -> dict:
    if not path.is_file():
        return {}
    with path.open("rb") as stream:
        raw = stream.read(65537)
    return json.loads(raw) if len(raw) <= 65536 else {}


def compare_instruction_runs(control: Path, candidate: Path) -> PairedResult:
    try:
        return compare(_read(control), _read(candidate))
    except (OSError, ValueError, RecursionError):
        return PairedResult("", False, None, None, "insufficient")


def summarize(rows: Iterable[tuple[dict, dict]]) -> dict:
    """Keep failed pairs in the denominator and require three distinct trials per case."""
    results = []
    seen = {key: set() for key in cases()}
    incomplete = False
    for control, candidate in rows:
        result = compare(control, candidate)
        results.append(result)
        if not result.case_id or control["repetition"] in seen[result.case_id]:
            incomplete = True
        else:
            seen[result.case_id].add(control["repetition"])
    status = "eligible"
    if incomplete or any(len(values) < 3 for values in seen.values()):
        status = "insufficient"
    if any(result.status == "regression" for result in results):
        status = "regression"
    report = {"status": status, "pairs": len(results), "results": [asdict(result) for result in results]}
    for field in ("token_delta", "cost_delta_usd", "elapsed_delta_ms", "input_delta", "output_delta",
                  "cached_delta", "tool_delta"):
        values = [getattr(row, field) for row in results]
        report[field] = ({"median": median(values), "min": min(values), "max": max(values)}
                         if values and None not in values else None)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    print(json.dumps(asdict(compare_instruction_runs(args.control, args.candidate))))
