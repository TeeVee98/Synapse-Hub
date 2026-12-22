# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""First-attempt stability, Wilson 95% intervals and per-case duration metrics."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

MIN_SUPPORT = 10
MIN_FLAKY_FAILURES = 2
MIN_FLAKY_FLIPS = 2
WILSON_Z_95 = 1.959963984540054
_COMPARABLE_OUTCOMES = frozenset({"passed", "failed"})


@dataclass(frozen=True)
class Stability:
    """Compact stability projection shared with planning and risk baseline."""

    case_id: str
    support: int
    flips: int
    state: str


@dataclass(frozen=True)
class StabilityMetrics:
    """Detailed cohort stability statistics. Never triggers quarantine or suppression."""

    case_id: str
    env: str
    revision: str
    support: int
    failures: int
    flips: int
    failure_rate: float
    wilson_low: float
    wilson_high: float
    p50_ms: int | None
    p95_ms: int | None
    timing_samples: int
    retry_conflicts: int
    state: str
    quarantined: bool = False

    def to_stability(self) -> Stability:
        return Stability(case_id=self.case_id, support=self.support, flips=self.flips, state=self.state)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def wilson_interval(failures: int, n: int, z: float = WILSON_Z_95) -> tuple[float, float]:
    """Compute the two-sided Wilson score confidence interval for failure rate."""
    if n <= 0:
        return (0.0, 0.0)
    p = failures / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    spread = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n) / denom
    low = max(0.0, min(1.0, center - spread))
    high = max(0.0, min(1.0, center + spread))
    return (round(low, 6), round(high, 6))


def percentile_ms(values: Sequence[int], pct: float) -> int | None:
    """Return exact median for p50 and conservative nearest-rank for upper percentiles."""
    ordered = sorted(int(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0)
    if not ordered:
        return None
    n = len(ordered)
    if pct == 50:
        mid = n // 2
        if n % 2 == 1:
            return ordered[mid]
        return round((ordered[mid - 1] + ordered[mid]) / 2.0)
    rank = max(0, min(n - 1, math.ceil((pct / 100.0) * n) - 1))
    return ordered[rank]


def _classify_state(support: int, failures: int, flips: int, outcomes: list[str]) -> str:
    if support < MIN_SUPPORT:
        return "insufficient"
    if failures == support:
        return "persistent_failure"
    if failures == 0:
        return "stable"
    if failures >= MIN_FLAKY_FAILURES and flips >= MIN_FLAKY_FLIPS:
        return "suspected_flaky"
    if flips == 1 and outcomes[0] == "passed" and outcomes[-1] == "failed":
        return "deterministic_regression"
    if flips == 1 and outcomes[0] == "failed" and outcomes[-1] == "passed":
        return "recovered"
    return "intermittent"


def evaluate_case_stability(
    case_id: str,
    observations: Sequence[dict[str, Any]],
    *,
    env: str = "",
    revision: str = "",
) -> StabilityMetrics:
    """Evaluate stability strictly from deduplicated comparable first attempts."""
    first_by_run: dict[str, dict[str, Any]] = {}
    retries_by_run: dict[str, list[str]] = {}
    for row in observations:
        if row.get("exclude_from_product_stats"):
            continue
        run_id = str(row.get("run_id") or "")
        outcome = str(row.get("outcome") or "")
        attempt = int(row.get("attempt") or 1)
        if not run_id or outcome not in _COMPARABLE_OUTCOMES:
            continue
        if attempt == 1:
            first_by_run.setdefault(run_id, row)
        else:
            retries_by_run.setdefault(run_id, []).append(outcome)

    ordered_first = sorted(
        first_by_run.values(),
        key=lambda r: (int(r.get("started_ns") or 0), str(r.get("run_id") or "")),
    )
    outcomes = [str(r["outcome"]) for r in ordered_first]
    support = len(outcomes)
    failures = sum(1 for o in outcomes if o == "failed")
    flips = sum(1 for a, b in zip(outcomes, outcomes[1:]) if a != b)
    retry_conflicts = sum(
        1
        for run_id, first in first_by_run.items()
        if any(r_out != str(first["outcome"]) for r_out in retries_by_run.get(run_id, ()))
    )
    timings = [r["duration_ms"] for r in ordered_first if isinstance(r.get("duration_ms"), int) and not isinstance(r.get("duration_ms"), bool)]
    low, high = wilson_interval(failures, support)
    failure_rate = round(failures / support, 6) if support > 0 else 0.0
    state = _classify_state(support, failures, flips, outcomes)
    return StabilityMetrics(
        case_id=case_id,
        env=env,
        revision=revision,
        support=support,
        failures=failures,
        flips=flips,
        failure_rate=failure_rate,
        wilson_low=low,
        wilson_high=high,
        p50_ms=percentile_ms(timings, 50),
        p95_ms=percentile_ms(timings, 95),
        timing_samples=len(timings),
        retry_conflicts=retry_conflicts,
        state=state,
        quarantined=False,
    )


def summarize_stability(
    observations: Sequence[dict[str, Any]],
) -> dict[tuple[str, str, str, str], StabilityMetrics]:
    """Group stability strictly by (case_id, env, revision, trust) cohort."""
    buckets: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    for row in observations:
        if row.get("exclude_from_product_stats"):
            continue
        key = (
            str(row.get("case_id") or ""),
            str(row.get("env") or ""),
            str(row.get("revision") or ""),
            str(row.get("trust") or "local"),
        )
        buckets.setdefault(key, []).append(row)
    return {
        key: evaluate_case_stability(key[0], rows, env=key[1], revision=key[2])
        for key, rows in sorted(buckets.items())
    }
