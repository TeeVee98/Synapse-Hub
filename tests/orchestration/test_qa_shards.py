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


def _shadow_args(distributed: str = "sh-1", *, lease_ttl=None, heal: str = "off",
                 heal_authority: str = "none", workers: int = 2):
    from types import SimpleNamespace
    return SimpleNamespace(
        project="demo", distributed=distributed, workers=workers,
        heal=heal, heal_authority=heal_authority, lease_ttl=lease_ttl,
    )


def _shadow_items():
    return [{"path": "tests/test_a.py", "sha256": TREE, "priority": 1,
             "engine": "pytest", "previous_run": None}]


def test_w3_01_positive_shadow_lease_ttl_decoupled_and_workflows_doc(tmp_path, monkeypatch):
    import json
    import time
    from pathlib import Path
    from tools.orchestration import qa_routes, qa_shards, qa_workers

    scope = dict(project="demo", revision=REV, source_digest=TREE, key=KEY)
    fixed_now = 1800000000.0
    monkeypatch.setattr(qa_routes, "_shadow_scope", lambda root, proj: scope)
    monkeypatch.setattr(time, "time", lambda: fixed_now)

    res, code = qa_routes.start_shadow(_shadow_args(), tmp_path, _shadow_items(), lambda *_: {"results": []})
    assert code == 0
    assert res["shadow"] is True
    assert res["lease_ttl"] == 300
    assert res["lease_ttl"] < 3600
    assert qa_shards.timestamp(res["expires_at"]) == fixed_now + 3600

    state_file = tmp_path / ".synapse/runtime/distributed/sh-1/state.json"
    envelope = json.loads(state_file.read_text(encoding="utf-8"))
    assert envelope["state"]["ttl"] == 300

    # After 301s, worker-1's lease expires while manifest remains live so worker-2 pulls generation 2
    restored = qa_workers.Coordinator.restore(envelope, now=fixed_now + 301, **scope)
    job2 = restored.pull("worker-2", profile=(qa_routes._host(), "pytest", "default"),
                         now=fixed_now + 301, **scope)
    assert job2 is not None
    assert job2.worker == "worker-2"
    assert job2.generation == 2

    workflows_md = Path(".github/WORKFLOWS.md").read_text(encoding="utf-8")
    assert "qa_distributed_acceptance.yml" in workflows_md
    assert "ci_quality_gates.yml" in workflows_md
    assert "distributed_proof=true" in workflows_md


@pytest.mark.parametrize("bad_ttl", [0, -5, 3600, 7200, True, "300"])
def test_w3_01_negative_invalid_lease_ttl_and_heal_rejected(tmp_path, monkeypatch, bad_ttl):
    from tools.orchestration import qa_routes

    scope = dict(project="demo", revision=REV, source_digest=TREE, key=KEY)
    monkeypatch.setattr(qa_routes, "_shadow_scope", lambda root, proj: scope)
    with pytest.raises(ValueError, match="lease_ttl"):
        qa_routes.start_shadow(_shadow_args(lease_ttl=bad_ttl), tmp_path, _shadow_items(), lambda *_: {"results": []})
    with pytest.raises(ValueError, match="heal"):
        qa_routes.start_shadow(_shadow_args(heal="auto"), tmp_path, _shadow_items(), lambda *_: {"results": []})


def test_w3_01_boundary_custom_lease_ttl_and_manifest_expiry(tmp_path, monkeypatch):
    import json
    import time
    from tools.orchestration import qa_routes, qa_workers

    scope = dict(project="demo", revision=REV, source_digest=TREE, key=KEY)
    fixed_now = 1800000000.0
    monkeypatch.setattr(qa_routes, "_shadow_scope", lambda root, proj: scope)
    monkeypatch.setattr(time, "time", lambda: fixed_now)

    res_min, _ = qa_routes.start_shadow(
        _shadow_args(distributed="sh-min", lease_ttl=60), tmp_path, _shadow_items(), lambda *_: {"results": []}
    )
    assert res_min["lease_ttl"] == 60
    res_max, _ = qa_routes.start_shadow(
        _shadow_args(distributed="sh-max", lease_ttl=3599), tmp_path, _shadow_items(), lambda *_: {"results": []}
    )
    assert res_max["lease_ttl"] == 3599

    envelope = json.loads((tmp_path / ".synapse/runtime/distributed/sh-max/state.json").read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="expired"):
        qa_workers.Coordinator.restore(envelope, now=fixed_now + 3601, **scope)


def test_w3_01_resilience_snapshot_restore_preserves_ttl_for_handoff(tmp_path, monkeypatch):
    import json
    import time
    from tools.orchestration import qa_routes, qa_workers

    scope = dict(project="demo", revision=REV, source_digest=TREE, key=KEY)
    fixed_now = 1800000000.0
    monkeypatch.setattr(qa_routes, "_shadow_scope", lambda root, proj: scope)
    monkeypatch.setattr(time, "time", lambda: fixed_now)

    qa_routes.start_shadow(
        _shadow_args(distributed="sh-res", lease_ttl=120), tmp_path, _shadow_items(), lambda *_: {"results": []}
    )
    state_file = tmp_path / ".synapse/runtime/distributed/sh-res/state.json"
    env1 = json.loads(state_file.read_text(encoding="utf-8"))
    c1 = qa_workers.Coordinator.restore(env1, now=fixed_now + 10, **scope)
    assert c1.ttl == 120
    env2 = json.loads(json.dumps(c1.snapshot()))
    c2 = qa_workers.Coordinator.restore(env2, now=fixed_now + 121, **scope)
    assert c2.ttl == 120
    replaced = c2.pull("worker-backup", profile=(qa_routes._host(), "pytest", "default"),
                       now=fixed_now + 121, **scope)
    assert replaced is not None and replaced.generation == 2
