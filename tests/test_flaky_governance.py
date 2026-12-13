# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
from itertools import product
from collections import Counter
from dataclasses import replace
from test_flaky_events import parse, xml


def series(base, values):
    return tuple(
        replace(
            base,
            run_id=f"{i:03}",
            pr=i % 2 + 1,
            outcome="PASS" if v == "P" else "FAIL",
            failure_hash=None if v == "P" else "abc",
        )
        for i, v in enumerate(values)
    )


def test_positive_exhaustive(tmp_path):
    from tools.lint import flaky_governance as g

    e = parse(tmp_path, xml())[0]
    counts = Counter()
    for seq in product("PF", repeat=5):
        verdict = g.classify_ci(series(e, seq))
        counts[verdict.reason] += 1
        flips = sum(a != b for a, b in zip(seq, seq[1:]))
        assert verdict.flips == flips
        assert (verdict.state == "CANDIDATE") == (1 <= seq.count("P") <= 3 and flips >= 2)
    assert counts == {
        "HEALTHY": 1,
        "DEAD": 1,
        "MILD_FLAKE": 5,
        "REGRESSION_OR_FLAKY_INVESTIGATE": 6,
        "SEVERE_FLAKE": 19,
    }


def test_negative_confirmation(tmp_path):
    from tools.lint import flaky_governance as g

    events = series(parse(tmp_path, xml())[0], "PFPFP")
    for key, value in [("critical", True), ("freeze", True), ("pr", 1), ("trusted", False), ("retried", True)]:
        assert g.classify_ci(tuple(replace(e, **{key: value}) for e in events)).state != "CANDIDATE"
    assert g.classify_ci(tuple(replace(e, sha=str(i) * 40) for i, e in enumerate(events))).state != "CANDIDATE"


def test_boundary_retries(tmp_path):
    from tools.lint import flaky_governance as g

    e = parse(tmp_path, xml())[0]
    for n in range(5):
        batch = series(e, "PFPF"[:n])
        assert g.classify_ci(batch + tuple(replace(x, attempt=2) for x in batch)).reason == "INSUFFICIENT_DATA"


def test_resilience_recovery(tmp_path):
    from tools.lint import flaky_governance as g

    e = parse(tmp_path, xml(), lane="lab")[0]
    previous = g.Verdict("QUARANTINED", 5, 4, 0, "SEVERE_FLAKE", "episode")
    for n, expected in [(2, "QUARANTINED"), (3, "PROBATION"), (9, "PROBATION"), (10, "RECOVERED")]:
        result = g.classify_ci(series(e, "P" * n), previous)
        assert result.state == expected and result.streak == n
    probation = replace(previous, state="PROBATION")
    assert g.classify_ci(series(e, "PPPF"), probation).state == "QUARANTINED"
    assert g.classify_ci(series(e, "FFFFF"), probation).state == "BLOCKED"


def test_recovery_shared_between_local_and_ci():
    from tools.lint import flaky_governance as g

    assert hasattr(g, "recovery_state")
    assert g.recovery_state("PROBATION", 0, 3, 10) == "QUARANTINED"
    assert g.recovery_state("QUARANTINED", 5, 3, 5) == "RECOVERED"
    assert g.recovery_state("QUARANTINED", 5, 3, 10) == "PROBATION"


def test_streak_interruption_and_scope(tmp_path):
    import pytest
    from dataclasses import FrozenInstanceError
    from tools.lint import flaky_governance as g

    events = series(parse(tmp_path, xml(), lane="lab")[0], "PPP")
    probation = g.Verdict("PROBATION", 5, 3, 3, "SEVERE_FLAKE", "abc")
    with pytest.raises(FrozenInstanceError):
        probation.streak = 1
    for attr in [{"attempt": 2}, {"lane": "main"}, {"outcome": "SKIP"}, {"retried": True}, {"headless": False}]:
        assert g.classify_ci(events[:-1] + (replace(events[-1], **attr),), probation).streak == 0
    assert g.classify_ci(events + (replace(events[-1], attempt=2),), probation).streak == 0
    with pytest.raises(ValueError, match="Mixed"):
        g.classify_ci(events + (replace(events[-1], workflow="other"),))
    assert g.classify_ci(events[:1], probation).state == "QUARANTINED"
