# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Closed selection, deterministic scheduling and authenticated scope."""
from dataclasses import replace
from importlib.util import find_spec
import secrets

import pytest

KEY = secrets.token_bytes(32)
REV = "1" * 40
TREE = "b" * 64
END = "2030-01-01T00:00:00+00:00"


@pytest.fixture
def api():
    assert find_spec("tools.orchestration.qa_shards"), "Missing signed shard planner"
    from tools.orchestration import qa_shards
    return qa_shards


def build(api, files, **changes):
    options = dict(project="demo", revision=REV, source_digest=TREE, run_id="run-1",
                   expires_at=END, budget=2, key=KEY)
    return api.plan_shards(files, **{**options, **changes})


def verify(api, plan, **changes):
    expected = dict(project="demo", revision=REV, source_digest=TREE, key=KEY, now=1800000000)
    api.verify_plan(plan, **{**expected, **changes})


def test_positive_lpt_affinity_risk_and_stable_ties(api):
    files = [api.Work("test_" + name + ".py", TREE, ms, risk, affinity=group)
             for name, ms, risk, group in [
                 ("a", 7, 0, ""), ("b", 7, 2, ""), ("c", 4, 0, "db"),
                 ("d", 6, 1, "db"), ("e", 2, 0, ""), ("f", 2, 0, "")]]
    plan = build(api, files)
    assert plan == build(api, files[::-1])
    assert plan.units == tuple(f"test_{c}.py" for c in "abcdef")
    assert plan.lanes == (("test_c.py", "test_d.py", "test_e.py", "test_f.py"),
                          ("test_b.py", "test_a.py"))
    verify(api, plan)
    assert plan.plan_id != build(api, files, run_id="new").plan_id


def test_boundary_empty_duplicate_and_excess_capacity(api):
    unit = api.Work("test_a.py", TREE, 0, 0)
    for bad in ([], [unit, unit], [unit, replace(unit, path="test_A.py")], [None]):
        with pytest.raises(ValueError):
            build(api, bad)
    assert build(api, [unit], budget=9).lanes == (("test_a.py",),)


def test_negative_incompatible_affinity_or_capacity(api):
    a = api.Work("test_a.py", TREE, 5, 1, affinity="x")
    for delta in (dict(os="windows"), dict(fixture="other"),
                  dict(engine="playwright", path="a.spec.ts")):
        b = replace(a, **{"path": "test_b.py", **delta})
        with pytest.raises(ValueError, match="affinity"):
            build(api, [a, b])
        b = replace(b, affinity="")
        with pytest.raises(ValueError, match="capacity"):
            build(api, [a, b], budget=1)
        assert len(build(api, [a, b]).lanes) == 2


@pytest.mark.parametrize("delta", [
    dict(duration_ms=-1), dict(duration_ms=True), dict(risk=-1), dict(sha256="b"),
    dict(engine="shell"), dict(os="unknown"), dict(fixture="../tmp"), dict(path="-test_x.py"),
    dict(path="a/../test_x.py"), dict(path="C:/test_x.py"), dict(path="test_x.py\n"),
])
def test_reject_hostile_input(api, delta):
    with pytest.raises(ValueError):
        build(api, [replace(api.Work("test_a.py", TREE, 1, 0), **delta)])


def test_resilience_signed_budget_expiry_and_stale_base(api):
    files = [api.Work("test_a.py", TREE, 1, 0)]
    for bad in (dict(budget=0), dict(budget=True), dict(project=""), dict(key=b""),
                dict(source_digest=""), dict(revision="main"), dict(expires_at="2030")):
        with pytest.raises(ValueError):
            build(api, files, **bad)
    plan = build(api, files)
    for delta in (dict(units=()), dict(lanes=()), dict(budget=3), dict(work=()),
                  dict(run_id="new"), dict(expires_at="2040-01-01T00:00:00+00:00")):
        with pytest.raises(ValueError, match="signature"):
            verify(api, replace(plan, **delta))
    with pytest.raises(ValueError, match="signature"):
        verify(api, plan, key=secrets.token_bytes(32))
    with pytest.raises(ValueError, match="project"):
        verify(api, plan, project="other")
    for delta in (dict(source_digest="0" * 64), dict(revision="f" * 40)):
        with pytest.raises(ValueError, match="stale_base"):
            verify(api, plan, **delta)
    verify(api, plan, now=1893455999)
    with pytest.raises(ValueError, match="expired"):
        verify(api, plan, now=1893456000)


def test_immutable_plan_and_canonical_finite_payload(api):
    unit = api.Work("test_a.py", TREE, 1, 0)
    plan = build(api, [unit])
    with pytest.raises(AttributeError):
        unit.risk = 20
    with pytest.raises(AttributeError):
        plan.units = ()
    assert api.sign(KEY, "a", {"z": 1, "a": 2}) == api.sign(KEY, "a", {"a": 2, "z": 1})
    with pytest.raises(ValueError):
        api.sign(KEY, "a", {"z": float("nan")})


@pytest.mark.parametrize("path", ["./test_a.py", "@other/test_a.py", "a:b/test_a.py",
                                  "aux/test_a.py", "hidden. /test_a.py"])
def test_reject_ambiguous_cross_platform_paths(api, path):
    with pytest.raises(ValueError):
        build(api, [api.Work(path, TREE, 1, 0)])
