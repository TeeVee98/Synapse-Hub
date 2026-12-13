# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""CI-only severity, quarantine eligibility and graduation rules."""

from __future__ import annotations
from dataclasses import dataclass
from .flaky_events import RunEvent


@dataclass(frozen=True)
class Verdict:
    state: str
    samples: int
    flips: int
    streak: int
    reason: str
    episode: str | None


def _severity(samples: int, passed: int, flips: int) -> str:
    if samples < 5:
        return "INSUFFICIENT_DATA"
    if passed == 5:
        return "HEALTHY"
    if passed == 0:
        return "DEAD"
    if passed == 4:
        return "MILD_FLAKE"
    return "SEVERE_FLAKE" if flips >= 2 else "REGRESSION_OR_FLAKY_INVESTIGATE"


def classify_ci(events: tuple[RunEvent, ...], previous: Verdict | None = None) -> Verdict:
    ordered = sorted((e for e in events if e.trusted), key=lambda e: (e.started_utc, e.workflow, e.run_id, e.attempt))
    if len({(e.repo_id, e.test_key, e.env_key, e.workflow) for e in ordered}) > 1:
        raise ValueError("Mixed histories")
    runs: dict[tuple[str, str], list[RunEvent]] = {}
    for event in ordered:
        runs.setdefault((event.workflow, event.run_id), []).append(event)
    first = [group[0] for group in runs.values() if group[0].attempt == 1]
    window = [e for e in first if e.outcome in ("PASS", "FAIL") and not e.retried][-5:]
    n = len(window)
    flips = sum(a.outcome != b.outcome for a, b in zip(window, window[1:]))
    reason = _severity(n, sum(e.outcome == "PASS" for e in window), flips)
    episode = previous.episode if previous else None
    if reason == "DEAD":
        return Verdict("BLOCKED", n, flips, 0, reason, episode)
    if previous and previous.state in ("QUARANTINED", "PROBATION"):
        streak = 0
        for group in reversed(list(runs.values())):
            e = group[0]
            if (
                len(group) != 1
                or e.attempt != 1
                or e.outcome != "PASS"
                or e.lane != "lab"
                or e.retried
                or not e.headless
            ):
                break
            streak += 1
        next_state = recovery_state("QUARANTINED", streak, 3, 10) if ordered else previous.state
        return Verdict(next_state, n, flips, streak, reason, episode)
    state = "STABLE" if reason == "HEALTHY" else "OBSERVE"
    if reason == "SEVERE_FLAKE":
        failures = [e for e in window if e.outcome == "FAIL"]
        signatures = {e.failure_hash for e in failures}
        prs = {e.pr for e in window if e.pr is not None}
        witnesses = [
            r
            for e in window
            for r in runs[e.workflow, e.run_id]
            if r.outcome == "PASS" and r.sha == e.sha and r.definition == e.definition
        ]
        if (
            len(prs) >= 2
            and len(signatures) == 1
            and None not in signatures
            and len({e.definition for e in window}) == 1
            and not any(e.critical or e.freeze or e.lane != "main" for e in window)
            and any(f.sha == p.sha for f in failures for p in witnesses)
            and ordered[-1] in window
        ):
            state = "CANDIDATE"
    return Verdict(state, n, flips, 0, reason, None)


def recovery_state(current: str, streak: int, probation: int, recovery: int) -> str:
    """Advance an active episode from the trailing clean streak."""
    if streak >= recovery:
        return "RECOVERED"
    if current == "PROBATION" and not streak:
        return "QUARANTINED"
    return "PROBATION" if streak >= probation else current
