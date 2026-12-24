# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Acceptance contract for comparable first-attempt stability and duration statistics."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import importlib
from pathlib import Path
from typing import Any

import pytest

_MODULE_PATH = Path(__file__).resolve().parents[2] / "tools" / "orchestration" / "qa_stability.py"


def _qa_stability() -> Any:
    assert _MODULE_PATH.is_file(), "tools/orchestration/qa_stability.py is not implemented yet"
    return importlib.import_module("tools.orchestration.qa_stability")


def _obs(
    case_id: str,
    outcomes: list[str],
    *,
    env: str = "linux",
    revision: str = "rev1",
    trust: str = "local",
    durations: list[int | None] | None = None,
    base_ns: int = 1700000000000000000,
    exclude: bool = False,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for idx, outcome in enumerate(outcomes):
        dur = durations[idx] if durations is not None else (idx + 1) * 10
        rows.append({
            "case_id": case_id,
            "env": env,
            "revision": revision,
            "trust": trust,
            "run_id": f"{base_ns + idx}-{'a' * 20}",
            "started_ns": base_ns + idx,
            "started_utc": f"2026-12-22T04:{idx:02d}:00Z",
            "attempt": 1,
            "ordinal": 1,
            "outcome": outcome,
            "duration_ms": dur,
            "exclude_from_product_stats": exclude,
        })
    return rows


def test_positive_suspected_flaky_persistent_stable_regression_and_retries() -> None:
    qs = _qa_stability()

    # 10 comparable first runs, 2 failures, >= 2 flips -> suspected_flaky with Wilson 95% CI
    flaky_seq = ["passed", "failed", "passed", "passed", "failed", "passed", "passed", "passed", "passed", "passed"]
    flaky_rows = _obs("c_flaky", flaky_seq, durations=[10, 20, 30, 40, 50, 60, 70, 80, 90, 100])
    # Add conflicting retry (attempt 2 passed after attempt 1 failed) — must NOT increment support
    flaky_rows.append({
        **flaky_rows[1],
        "attempt": 2,
        "ordinal": 2,
        "outcome": "passed",
        "duration_ms": 999,
    })
    res = qs.evaluate_case_stability("c_flaky", flaky_rows, env="linux", revision="rev1")
    assert res.state == "suspected_flaky"
    assert res.support == 10
    assert res.failures == 2
    assert res.flips == 4
    assert res.failure_rate == pytest.approx(0.2)
    assert res.wilson_low == pytest.approx(0.056682, abs=1e-4)
    assert res.wilson_high == pytest.approx(0.509838, abs=1e-4)
    assert res.retry_conflicts == 1
    assert res.p50_ms == 55
    assert res.p95_ms == 100
    assert res.timing_samples == 10
    assert res.quarantined is False
    with pytest.raises(FrozenInstanceError):
        res.state = "stable"  # type: ignore[misc]
    default_metrics = qs.StabilityMetrics(
        case_id="c", env="linux", revision="r", support=0, failures=0, flips=0,
        failure_rate=0.0, wilson_low=0.0, wilson_high=0.0,
        p50_ms=None, p95_ms=None, timing_samples=0, retry_conflicts=0, state="insufficient",
    )
    assert default_metrics.quarantined is False
    stab = res.to_stability()
    assert isinstance(stab, qs.Stability)
    assert (stab.case_id, stab.support, stab.flips, stab.state) == ("c_flaky", 10, 4, "suspected_flaky")
    assert res.to_dict()["quarantined"] is False
    with pytest.raises(FrozenInstanceError):
        stab.state = "stable"  # type: ignore[misc]

    # 10 consecutive failures -> persistent_failure
    fail_res = qs.evaluate_case_stability("c_fail", _obs("c_fail", ["failed"] * 10), env="linux", revision="rev1")
    assert fail_res.state == "persistent_failure"
    assert fail_res.flips == 0
    assert fail_res.failures == 10

    # 10 consecutive passes -> stable
    ok_res = qs.evaluate_case_stability("c_ok", _obs("c_ok", ["passed"] * 10), env="linux", revision="rev1")
    assert ok_res.state == "stable"
    assert ok_res.failures == 0
    assert ok_res.flips == 0

    # Single pass -> fail transition -> deterministic_regression (NOT flaky)
    reg_res = qs.evaluate_case_stability("c_reg", _obs("c_reg", ["passed"] * 5 + ["failed"] * 5), env="linux", revision="rev1")
    assert reg_res.state == "deterministic_regression"
    assert reg_res.flips == 1

    # Single fail -> pass transition -> recovered (NOT flaky)
    rec_res = qs.evaluate_case_stability("c_rec", _obs("c_rec", ["failed"] * 3 + ["passed"] * 7), env="linux", revision="rev1")
    assert rec_res.state == "recovered"
    assert rec_res.flips == 1


def test_negative_isolates_env_revision_trust_duplicates_and_excluded() -> None:
    qs = _qa_stability()
    mixed = (
        _obs("c1", ["passed"] * 5, env="linux", revision="rev1", trust="local")
        + _obs("c1", ["failed"] * 5, env="windows", revision="rev1", trust="local")
        + _obs("c1", ["failed"] * 5, env="linux", revision="rev2", trust="local")
        + _obs("c1", ["failed"] * 5, env="linux", revision="rev1", trust="trusted_ci")
        + _obs("c1", ["failed"] * 5, env="linux", revision="rev1", trust="local", exclude=True)
    )
    grouped = qs.summarize_stability(mixed)
    assert len(grouped) == 4
    for key, metric in grouped.items():
        assert metric.support == 5
        assert metric.flips == 0
        assert metric.state == "insufficient"
        assert key[0] == "c1"

    # Duplicate imports with same run_id do not inflate support
    dup_rows = _obs("c_dup", ["passed", "failed", "passed", "passed", "failed"])
    res_dup = qs.evaluate_case_stability("c_dup", dup_rows + dup_rows, env="linux", revision="rev1")
    assert res_dup.support == 5


def test_boundary_9_vs_10_empty_skipped_and_missing_timings() -> None:
    qs = _qa_stability()
    # 9 comparable runs with 2 failures and >= 2 flips -> insufficient
    seq_9 = ["passed", "failed", "passed", "failed", "passed", "passed", "passed", "passed", "passed"]
    res_9 = qs.evaluate_case_stability("c9", _obs("c9", seq_9, durations=[None] * 9), env="linux", revision="rev1")
    assert res_9.support == 9
    assert res_9.state == "insufficient"
    assert res_9.p50_ms is None
    assert res_9.p95_ms is None
    assert res_9.timing_samples == 0

    # Empty history
    empty = qs.evaluate_case_stability("c_empty", [], env="linux", revision="rev1")
    assert empty.support == 0
    assert empty.state == "insufficient"
    assert empty.wilson_low == 0.0 and empty.wilson_high == 0.0
    assert empty.p50_ms is None and empty.p95_ms is None
    assert qs.wilson_interval(0, 0) == (0.0, 0.0)
    assert qs.percentile_ms([], 50) is None
    assert qs.percentile_ms([42], 95) == 42
    assert qs.percentile_ms([True, -5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100], 95) == 100
    assert qs.percentile_ms([10, 20, 30, 40, 50], 50) == 30
    assert qs.percentile_ms([10, 20, 30, 40, 50], 90) == 50
    assert qs.percentile_ms([10, 20, 30, 40, 50], 80) == 40
    assert qs.percentile_ms([10, 20], 200) == 20

    # Skipped and blocked runs excluded from support
    with_skips = _obs("c_sk", ["passed"] * 8 + ["skipped", "blocked"])
    res_sk = qs.evaluate_case_stability("c_sk", with_skips, env="linux", revision="rev1")
    assert res_sk.support == 8
    assert res_sk.state == "insufficient"


def test_resilience_reordered_wall_clocks_and_history_query_integration(tmp_path: Path) -> None:
    from tools.orchestration import qa_history

    qs = _qa_stability()
    # Wall-clock strings intentionally reversed vs monotonic started_ns
    rows = _obs("c_clk", ["passed", "failed", "passed", "failed", "passed", "passed", "passed", "passed", "passed", "passed"])
    for idx, row in enumerate(rows):
        row["started_utc"] = f"2026-12-22T05:{59 - idx:02d}:00Z"
    shuffled = list(reversed(rows))
    res = qs.evaluate_case_stability("c_clk", shuffled, env="linux", revision="rev1")
    assert res.flips == 4
    assert res.state == "suspected_flaky"
    assert res.quarantined is False

    # query_stability_observations on empty project creates zero files
    assert qa_history.query_stability_observations(tmp_path) == []
    assert not (tmp_path / ".synapse").exists()


def test_w2_05_untracked_revision_and_mixed_cohort_parity(tmp_path: Path) -> None:
    """W2-05 (RC-022): positive, negative, boundary, resilience checks for untracked revision and plan/history parity."""
    import hashlib
    import json
    from tools.orchestration import qa_history, qa_platform as qp
    from tools.orchestration.qa_case import canonical_project_id

    qs = _qa_stability()
    # Negative & Boundary: untracked (and uppercase UNTRACKED) revisions are rejected
    for rev in ("untracked", "UNTRACKED"):
        coh = qs.select_comparable_cohort(
            _obs("c_u", ["passed"] * 10, env="ci", revision=rev),
            case_id="c_u",
            env="ci",
        )
        assert coh.accepted is False and coh.reason == "unbound_or_dirty_revision"
        summ = qs.summarize_stability(_obs("c_u", ["passed"] * 10, env="ci", revision=rev))
        assert all(m.state == "insufficient" for m in summ.values())

    # Positive & Negative: mixed cohorts (10 ci/rev2 + 1 dev/rev1) stay insufficient in BOTH default plan() and default history()
    proj = canonical_project_id(tmp_path)
    (tmp_path / "tests").mkdir(exist_ok=True)
    (tmp_path / "tests" / "test_mix.py").write_text("def test_mix() -> None: assert True\n", encoding="utf-8")
    base_ns = 1767225600_000_000_000

    def _seed(idx: int, env: str, rev: str, outcome: str) -> None:
        ts = base_ns + idx * 1000
        rep = {
            "schema": 2, "project": proj, "started_ns": ts, "started_utc": "2026-01-01T00:00:00Z",
            "env": env, "revision": rev, "producer": "local", "trust": "local", "phase": "run",
            "purpose": "verification", "receipt_ref": "", "binding_digest": "",
            "exclude_from_product_stats": False,
            "status": "failed" if outcome == "failed" else "passed",
            "counts": {"passed": int(outcome == "passed"), "failed": int(outcome == "failed"), "skipped": 0},
            "results": [{
                "path": "tests/test_mix.py", "engine": "pytest", "sha256": "a" * 64,
                "status": "failed" if outcome == "failed" else "passed",
                "exit_code": 1 if outcome == "failed" else 0, "trend": "first_run",
                "cases": [{"name": "test_mix", "status": outcome}],
                "attempts": [{
                    "case_id": "case_mix_1", "name": "test_mix", "suite": "S", "param_token": "",
                    "attempt": 1, "outcome": outcome, "duration_ms": 50, "ordinal": 1,
                    "error_kind": "AssertionError" if outcome == "failed" else "",
                }],
            }],
        }
        raw = json.dumps(rep).encode("utf-8")
        rid = f"{ts}-{hashlib.sha256(raw).hexdigest()[:20]}"
        store = tmp_path / ".synapse/runtime/qa"
        store.mkdir(parents=True, exist_ok=True)
        (store / f"{rid}.json").write_bytes(raw)
        qa_history.record_run(tmp_path, rep, rid, hashlib.sha256(raw).hexdigest())

    seq = ["passed", "failed", "passed", "failed", "passed", "passed", "passed", "passed", "passed", "passed"]
    for i, out in enumerate(seq):
        _seed(i, "ci", "rev2", out)
    _seed(50, "dev", "rev1", "passed")

    default_plan = qp.plan(tmp_path, ["tests/test_mix.py"], [])
    default_hist = qp.history(tmp_path)
    assert default_plan[0]["cases"][0]["stability"] == "insufficient"
    assert all(c["state"] == "insufficient" for c in default_hist["cases"])

    # Positive: scoped single cohort env='ci' reports suspected_flaky in both plan() and history()
    ci_plan = qp.plan(tmp_path, ["tests/test_mix.py"], [], env="ci")
    ci_hist = qp.history(tmp_path, env="ci")
    assert ci_plan[0]["cases"][0]["stability"] == "suspected_flaky"
    assert ci_hist["cases"][0]["state"] == "suspected_flaky"

    # Resilience: summarize_platform_history on empty observations returns empty dict, and single-cohort env=None stays suspected_flaky
    assert qs.summarize_platform_history([], project=proj, env=None) == {}
    single_obs = _obs("c_single", seq, env="ci", revision="rev2")
    for row in single_obs:
        row["project"] = proj
    single_hist = qs.summarize_platform_history(single_obs, project=proj, env=None)
    assert len(single_hist) == 1 and next(iter(single_hist.values())).state == "suspected_flaky"


def test_w5_01_comparable_cohort_filters_dirty_revisions_and_frozen_trials() -> None:
    """W5-01 (RC-023): Kill qa_stability surviving mutants on frozen ComparableTrials, dirty suffixes, and cohort filters."""
    qs = _qa_stability()
    obs = _obs("c_f", ["passed", "passed"], env="ci", revision="revA", trust="trusted_ci")
    for row in obs:
        row["project"] = "proj-alpha"
    other = _obs("c_f", ["failed"], env="dev", revision="revB", trust="local")
    for row in other:
        row["project"] = "proj-beta"

    coh = qs.select_comparable_cohort(
        obs + other,
        case_id="c_f",
        project="proj-alpha",
        env="ci",
        revision="revA",
        trust="trusted_ci",
    )
    assert coh.accepted is True
    assert coh.cohort_id == "proj-alpha|c_f|ci|revA|trusted_ci"
    assert len(coh.observations) == 2
    with pytest.raises(FrozenInstanceError):
        coh.accepted = False  # type: ignore[misc]

    # Wrong project/env/revision returns no_comparable_observations
    assert qs.select_comparable_cohort(obs, case_id="c_f", project="proj-beta").accepted is False
    assert qs.select_comparable_cohort(obs, case_id="c_f", env="dev").accepted is False
    assert qs.select_comparable_cohort(obs, case_id="c_f", revision="revB").accepted is False
    # Missing trust defaults to 'local'
    no_trust_obs = _obs("c_nt", ["passed"], env="ci", revision="rev1")
    del no_trust_obs[0]["trust"]
    no_trust_obs[0]["project"] = "proj-alpha"
    coh_nt = qs.select_comparable_cohort(no_trust_obs, case_id="c_nt", trust="local")
    assert coh_nt.accepted is True and coh_nt.cohort_id.endswith("|local")

    # Dirty suffixes rejected individually
    for dirty_rev in ("abc123-dirty", "abc123+dirty"):
        assert qs._is_comparable_revision(dirty_rev) is False
        d_coh = qs.select_comparable_cohort(_obs("c_d", ["passed"], env="ci", revision=dirty_rev), case_id="c_d", env="ci")
        assert d_coh.accepted is False and d_coh.reason == "unbound_or_dirty_revision"
    assert qs._is_comparable_revision("abc123") is True

