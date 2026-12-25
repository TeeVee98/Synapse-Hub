# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario tests for regularized logistic ranking, promotion gates, and rollback (M10)."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path

import pytest

from tools.orchestration.qa_case import canonical_project_id
from tools.orchestration import qa_dataset as ds


def _require_m10():
    from tools.orchestration import qa_rank as rk

    assert hasattr(rk, "ModelCard"), "qa_rank.ModelCard missing"
    assert hasattr(rk, "ModelArtifact"), "qa_rank.ModelArtifact missing"
    assert hasattr(rk, "train_and_evaluate"), "qa_rank.train_and_evaluate missing"
    assert hasattr(rk, "save_model_artifact"), "qa_rank.save_model_artifact missing"
    assert hasattr(rk, "load_model_artifact"), "qa_rank.load_model_artifact missing"
    assert hasattr(rk, "rollback_model"), "qa_rank.rollback_model missing"
    return rk


def _build_synth_case_spec(c: int, mode: str) -> tuple[dict[str, float], int, float, int]:
    if mode == "rules_win":
        is_pos = c < 5
        return {k: 0.0 for k in ds.FEATURE_NAMES}, 100, (150.0 if is_pos else 0.0), int(is_pos)
    if mode == "all_negative":
        return {k: 0.0 for k in ds.FEATURE_NAMES}, 100, 0.0, 0
    if mode != "model_wins":
        raise ValueError(f"Unknown mode: {mode}")
    if c < 5:
        feats = {
            "impacted": 0.0, "prior_fail_rate": 0.85, "prior_flake_rate": 0.05,
            "recency_decay": 0.92, "prior_duration_log": 2.0,
            "prior_defect_rate": 0.80, "prior_support_log": 2.4,
        }
        return feats, 50, 40.0, 1
    if c < 12:
        feats = {
            "impacted": 1.0, "prior_fail_rate": 0.05, "prior_flake_rate": 0.80,
            "recency_decay": 0.15, "prior_duration_log": 5.5,
            "prior_defect_rate": 0.0, "prior_support_log": 2.0,
        }
        return feats, 200, 150.0, 0
    feats = {
        "impacted": 0.0, "prior_fail_rate": 0.02, "prior_flake_rate": 0.02,
        "recency_decay": 0.10, "prior_duration_log": 3.5,
        "prior_defect_rate": 0.0, "prior_support_log": 1.8,
    }
    return feats, 100, 0.0, 0


def _make_snapshot(
    root: Path,
    *,
    num_builds: int = 20,
    cases_per_build: int = 30,
    mode: str = "model_wins",
) -> ds.DatasetSnapshot:
    proj = canonical_project_id(root)
    base_ns = 1767225600_000_000_000
    day_ns = 86400 * 1_000_000_000
    samples: list[ds.DatasetSample] = []
    builds: list[str] = []
    positives = 0

    for b in range(num_builds):
        ts_ns = base_ns + b * day_ns
        run_id = f"{ts_ns}-{b:020x}"
        rev = f"rev{b}"
        builds.append(f"{run_id}:{rev}")
        for c in range(cases_per_build):
            feats, dur_ms, rules_score, label = _build_synth_case_spec(c, mode)
            positives += label
            samples.append(
                ds.DatasetSample(
                    project=proj,
                    run_id=run_id,
                    revision=rev,
                    env="linux",
                    case_id=f"case_{c:02d}",
                    file_path=f"tests/test_{c:02d}.py",
                    started_ns=ts_ns,
                    started_utc=f"2026-01-{b + 1:02d}T00:00:00Z",
                    trust="local",
                    features=feats,
                    label=label,
                    label_source="confirmed_defect" if label else "verified_pass",
                    adjudicated_at_ns=ts_ns + 1000 if label else None,
                    duration_ms=dur_ms,
                    rules_score=rules_score,
                )
            )
    window = ds.TrainingWindow(
        cutoff="2026-02-01T00:00:00Z",
        samples=len(samples),
        positives=positives,
        digest="d" * 64,
    )
    return ds.DatasetSnapshot(
        window=window,
        project=proj,
        feature_schema=ds.FEATURE_SCHEMA_VERSION,
        labeled=tuple(samples),
        unlabeled=(),
        rejected_untrusted=0,
        excluded_future_labels=0,
        builds=tuple(builds),
    )


def test_positive_train_beats_rules_deterministic_and_persists(tmp_path: Path) -> None:
    rk = _require_m10()
    snap = _make_snapshot(tmp_path, num_builds=20, cases_per_build=30, mode="model_wins")
    assert snap.window.samples == 600 and snap.window.positives == 100

    art1, card1 = rk.train_and_evaluate(tmp_path, snap, mode="active")
    art2, card2 = rk.train_and_evaluate(tmp_path, snap, mode="active")

    assert art1.model_id == art2.model_id
    assert art1.weights == art2.weights
    assert art1.bias == pytest.approx(art2.bias)
    assert art1.artifact_digest == art2.artifact_digest
    assert card1.eligible is True
    assert card1.lift >= 0.05
    assert card1.brier <= art1.metrics["mean_rules_brier"]
    assert art1.mode == "active"
    assert art1.metrics["valid_windows"] >= 3
    assert art1.metrics["degraded_windows"] == 0

    path = rk.save_model_artifact(tmp_path, art1)
    assert path.is_file()
    loaded = rk.load_model_artifact(tmp_path, art1.model_id)
    assert loaded is not None and loaded.artifact_digest == art1.artifact_digest
    assert loaded.weights == art1.weights

    prob_pos, contrib_pos = rk.predict_probability(loaded, snap.labeled[0].features)
    prob_neg, _ = rk.predict_probability(loaded, snap.labeled[15].features)
    assert 0.0 <= prob_neg < prob_pos <= 1.0
    assert set(contrib_pos.keys()) == set(ds.FEATURE_NAMES)
    assert rk.load_model_registry(tmp_path)["mode"] == "active"

    with pytest.raises(FrozenInstanceError):
        card1.eligible = False  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        art1.mode = "shadow"  # type: ignore[misc]


def test_negative_rules_win_corrupt_artifact_foreign_project_and_drift_rollback(tmp_path: Path) -> None:
    rk = _require_m10()
    # 1. When rules win, model is ineligible and forced to shadow even if active requested
    rules_snap = _make_snapshot(tmp_path, num_builds=20, cases_per_build=30, mode="rules_win")
    r_art, r_card = rk.train_and_evaluate(tmp_path, rules_snap, mode="active")
    assert r_card.eligible is False
    assert r_art.mode == "shadow"
    assert r_art.metrics["ineligible_reasons"]

    # 2. Save eligible v1 model, then corrupt file on disk -> load returns None
    win_snap = _make_snapshot(tmp_path, num_builds=20, cases_per_build=30, mode="model_wins")
    art1, _ = rk.train_and_evaluate(tmp_path, win_snap, mode="active")
    art_path = rk.save_model_artifact(tmp_path, art1)
    tampered = json.loads(art_path.read_text(encoding="utf-8"))
    tampered["weights"]["prior_defect_rate"] = 999.0
    art_path.write_text(json.dumps(tampered), encoding="utf-8")
    assert rk.load_model_artifact(tmp_path, art1.model_id) is None

    # 3. Non-finite weight or foreign project rejected
    art_path.write_text("{not-json", encoding="utf-8")
    assert rk.load_model_artifact(tmp_path, art1.model_id) is None
    bad_proj_dir = tmp_path / "other"
    bad_proj_dir.mkdir()
    other_path = rk.save_model_artifact(tmp_path, art1)
    foreign_data = json.loads(other_path.read_text(encoding="utf-8"))
    foreign_data["project"] = "foreign-project"
    other_path.write_text(json.dumps(foreign_data), encoding="utf-8")
    assert rk.load_model_artifact(tmp_path, art1.model_id) is None

    # 4. Drift (>= 2 degraded windows) triggers automatic rollback
    art_good, _ = rk.train_and_evaluate(tmp_path, win_snap, mode="active")
    rk.save_model_artifact(tmp_path, art_good)
    drift_res = rk.evaluate_drift_and_rollback(tmp_path, art_good, window_lifts=[-0.02, -0.05], window_brier_deltas=[0.04, 0.06])
    assert drift_res["drifted"] is True
    assert drift_res["rolled_back"] is True
    assert rk.load_model_registry(tmp_path)["mode"] == "disabled"


def test_boundary_cold_start_imbalance_empty_denom_and_invalid_args(tmp_path: Path) -> None:
    rk = _require_m10()
    # Read-only registry load on empty dir creates no files
    reg = rk.load_model_registry(tmp_path)
    assert reg["mode"] == "disabled"
    assert reg["active_model_id"] is None
    assert rk.load_model_artifact(tmp_path) is None
    assert not (tmp_path / ".synapse").exists()

    # Empty denominator returns None
    assert rk.recall_at_time_budget([(0.9, 0, 10, "c1"), (0.1, 0, 10, "c2")], budget_fraction=0.20) is None
    assert rk.recall_at_time_budget([], budget_fraction=0.20) is None
    assert rk.brier_score([], []) == 0.0
    assert rk.brier_score([0.2, 0.8], [0, 1]) == pytest.approx(0.04)

    # Cold start / class imbalance remain ineligible and stay shadow
    empty_snap = ds.build_chronological_dataset(tmp_path)
    e_art, e_card = rk.train_and_evaluate(tmp_path, empty_snap, mode="active")
    assert e_card.eligible is False and e_art.mode == "shadow"

    neg_snap = _make_snapshot(tmp_path, num_builds=10, cases_per_build=10, mode="all_negative")
    n_art, n_card = rk.train_and_evaluate(tmp_path, neg_snap, mode="active")
    assert n_card.eligible is False and n_art.mode == "shadow"

    # Invalid arguments & helper edge cases (kills _sigmoid, _is_finite_num, canonical JSON mutants)
    assert rk._sigmoid(40.0) < 1.0 and rk._sigmoid(40.0) > 0.999999
    assert rk._sigmoid(-40.0) == pytest.approx(1e-15)
    assert rk._sigmoid(0.0) == pytest.approx(0.5)
    assert rk._is_finite_num(True) is False
    assert rk._is_finite_num(float("inf")) is False
    assert rk._is_finite_num(float("nan")) is False
    assert rk._is_finite_num("1.5") is False
    assert rk._is_finite_num(1.5) is True

    # Canonical digest and atomic JSON writes preserve sorted keys and ASCII escaping
    assert rk._compute_artifact_digest({"b": "caf\u00e9", "a": 1}) == rk._compute_artifact_digest({"a": 1, "b": "caf\u00e9"})
    import hashlib
    expected_dig = hashlib.sha256(b'{"a":1,"b":"caf\\u00e9"}').hexdigest()
    assert rk._compute_artifact_digest({"b": "caf\u00e9", "a": 1}) == expected_dig
    json_target = tmp_path / "canonical.json"
    rk._atomic_write_json(json_target, {"z": "caf\u00e9", "a": 1})
    raw_written = json_target.read_text(encoding="utf-8")
    assert raw_written.index('"a"') < raw_written.index('"z"')
    assert "\\u00e9" in raw_written

    with pytest.raises(ValueError):
        rk.train_and_evaluate(tmp_path, empty_snap, mode="bogus")
    with pytest.raises(ValueError):
        rk.train_and_evaluate(tmp_path, empty_snap, l2_penalty=0.0)
    with pytest.raises(ValueError):
        rk.fit_logistic_regression([], l2_penalty=-1.0)
    with pytest.raises(ValueError):
        rk.recall_at_time_budget([(0.5, 1, 10, "c1")], budget_fraction=0.0)

    from dataclasses import FrozenInstanceError
    br_def = rk.BudgetRecall(revision="r", order_digest="d", accepted=True)
    assert br_def.recall is None and br_def.total_time_ms == 0 and br_def.budget_ms == 0.0
    with pytest.raises(FrozenInstanceError):
        br_def.accepted = False  # type: ignore[misc]
    with pytest.raises(ValueError):
        rk.file_dispatch_recall_at_budget([], [], budget_fraction=0.0)
    with pytest.raises(ValueError):
        rk.file_dispatch_recall_at_budget([], [], budget_fraction=1.5)
    with pytest.raises(ValueError):
        rk.file_dispatch_recall_at_budget([], [], budget_fraction=float("nan"))
    empty_br = rk.file_dispatch_recall_at_budget([], [])
    assert empty_br.accepted is False and empty_br.reason == "empty_denominator"
    from tools.orchestration.qa_dataset import DatasetSample
    s_non_ascii = DatasetSample(
        project="p", run_id="r1", revision="rev1", env="linux", case_id="c1",
        file_path="tests/test_caf\u00e9.py", started_ns=1, started_utc="2026-01-01T00:00:00Z",
        trust="local", features={}, label=1, label_source="confirmed_defect",
        adjudicated_at_ns=2, duration_ms=10, rules_score=1.0,
    )
    br_ascii = rk.file_dispatch_recall_at_budget([s_non_ascii], [1.0], budget_fraction=1.0, revision="rev1")
    assert br_ascii.accepted is True
    assert br_ascii.order_digest == hashlib.sha256(b'["tests/test_caf\\u00e9.py"]').hexdigest()[:24]


def test_resilience_rollback_restores_previous_valid_model_or_disabled(tmp_path: Path) -> None:
    rk = _require_m10()
    snap_a = _make_snapshot(tmp_path, num_builds=18, cases_per_build=30, mode="model_wins")
    art_a, card_a = rk.train_and_evaluate(tmp_path, snap_a, mode="active")
    assert card_a.eligible is True
    rk.save_model_artifact(tmp_path, art_a)

    snap_b = _make_snapshot(tmp_path, num_builds=20, cases_per_build=30, mode="model_wins")
    art_b, card_b = rk.train_and_evaluate(tmp_path, snap_b, mode="active", rollback_model_id=art_a.model_id)
    assert card_b.eligible is True and art_b.model_id != art_a.model_id
    rk.save_model_artifact(tmp_path, art_b)
    assert rk.load_model_registry(tmp_path)["active_model_id"] == art_b.model_id

    rb1 = rk.rollback_model(tmp_path)
    assert rb1["rolled_back"] is True
    assert rb1["active_model_id"] == art_a.model_id
    assert rb1["mode"] == "active"

    rb2 = rk.rollback_model(tmp_path)
    assert rb2["active_model_id"] is None
    assert rb2["mode"] == "disabled"
    # Verify corrupt registry falls back cleanly to disabled
    (tmp_path / ".synapse/runtime/qa/models/registry.json").write_text("broken{", encoding="utf-8")
    assert rk.load_model_registry(tmp_path)["mode"] == "disabled"


# ---------------------------------------------------------------------------
# M11: Predictive ordering alongside rules (`qa learn` + `qa plan` RiskOrder)
# ---------------------------------------------------------------------------


def _require_m11():
    from tools.orchestration import qa_platform, qa_routes

    assert hasattr(qa_platform, "RiskOrder"), "qa_platform.RiskOrder missing"
    assert hasattr(qa_platform, "learn"), "qa_platform.learn missing"
    assert hasattr(qa_routes, "registered_routes"), "qa_routes.registered_routes missing"
    return qa_platform, qa_routes


def _seed_m11_history(root: Path, monkeypatch: pytest.MonkeyPatch, *, num_builds: int = 20) -> list[str]:
    from tools.orchestration import qa_history

    proj = canonical_project_id(root)
    tests_dir = root / "tests"
    tests_dir.mkdir(exist_ok=True)
    # Create 2 real test files matching our synthetic history
    f_high = tests_dir / "test_high_risk.py"
    f_low = tests_dir / "test_low_risk.py"
    f_high.write_text("def test_high() -> None: assert True\n", encoding="utf-8")
    f_low.write_text("def test_low() -> None: assert True\n", encoding="utf-8")
    # Save a valid active/shadow model trained on a snapshot where prior_defect_rate drives probability
    snap = _make_snapshot(root, num_builds=num_builds, cases_per_build=30, mode="model_wins")
    rk = _require_m10()
    art, card = rk.train_and_evaluate(root, snap, mode="active")
    assert card.eligible is True
    rk.save_model_artifact(root, art)

    base_ns = 1767225600_000_000_000
    day_ns = 86400 * 1_000_000_000
    for b in range(6):
        ts_ns = base_ns + b * day_ns
        # f_high failed in older runs with confirmed defect (so strong prior_defect_rate)
        # f_low passed all runs
        attempts_high = [{
            "case_id": "case_high", "name": "test_high", "suite": "T", "param_token": "hmac:h1",
            "attempt": 1, "outcome": "failed" if b < 5 else "passed", "duration_ms": 50, "ordinal": 1, "error_kind": "AssertionError" if b < 5 else "",
        }]
        attempts_low = [{
            "case_id": "case_low", "name": "test_low", "suite": "T", "param_token": "hmac:l1",
            "attempt": 1, "outcome": "passed", "duration_ms": 100, "ordinal": 1, "error_kind": "",
        }]
        report = {
            "schema": 2, "project": proj, "started_ns": ts_ns,
            "started_utc": f"2026-01-{b + 1:02d}T00:00:00Z", "env": "linux", "revision": f"r{b}",
            "producer": "local", "trust": "local", "phase": "run", "purpose": "verification",
            "receipt_ref": "", "binding_digest": "", "exclude_from_product_stats": False,
            "status": "failed" if b < 5 else "passed",
            "counts": {"passed": 1 if b < 5 else 2, "failed": 1 if b < 5 else 0, "skipped": 0},
            "results": [
                {"path": "tests/test_high_risk.py", "engine": "pytest", "sha256": "a" * 64,
                 "status": "failed" if b < 5 else "passed", "exit_code": 1 if b < 5 else 0, "trend": "first_run",
                 "cases": [{"name": "test_high", "status": "failed" if b < 5 else "passed"}], "attempts": attempts_high},
                {"path": "tests/test_low_risk.py", "engine": "pytest", "sha256": "b" * 64,
                 "status": "passed", "exit_code": 0, "trend": "first_run",
                 "cases": [{"name": "test_low", "status": "passed"}], "attempts": attempts_low},
            ],
        }
        import hashlib
        raw = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
        sha = hashlib.sha256(raw).hexdigest()
        rid = f"{ts_ns}-{sha[:20]}"
        store = root / ".synapse/runtime/qa"
        store.mkdir(parents=True, exist_ok=True)
        (store / f"{rid}.json").write_bytes(raw)
        qa_history.record_run(root, report, rid, sha)
        if b < 5:
            qa_history.record_feedback(root, rid, "case", "case_high", "defect")
    return [art.model_id, "tests/test_high_risk.py", "tests/test_low_risk.py"]


def test_m11_shadow_active_fallback_and_learn_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    qp, qr = _require_m11()
    rk = _require_m10()
    model_id, f_high, f_low = _seed_m11_history(tmp_path, monkeypatch)

    assert "learn" in qr.registered_routes()

    # 1. Active mode reorders by probability while preserving full selection & prior_rules_rank
    # Mark f_low as changed so rules baseline gives f_low score 50 > f_high score 0 (f_high passed last run)
    active_plan = qp.plan(tmp_path, [f_high, f_low], changed=[f_low], env="linux")
    assert len(active_plan) == 2
    assert active_plan[0]["path"] == f_high
    assert active_plan[0]["ranking_mode"] == "active"
    assert active_plan[0]["prior_rules_rank"] == 2
    assert active_plan[0]["risk_order"]["model_id"] == model_id
    assert active_plan[0]["risk_order"]["probability"] > active_plan[1]["risk_order"]["probability"]
    assert isinstance(active_plan[0]["cases"][0]["contributions"], dict)
    ro = qp.RiskOrder(case_id="case_high", probability=0.9, model_id=model_id, reason="active_model")
    with pytest.raises(FrozenInstanceError):
        ro.probability = 0.1  # type: ignore[misc]

    # 2. Shadow mode preserves exact rules ordering while exposing shadow risk explanations
    art = rk.load_model_artifact(tmp_path, model_id)
    assert art is not None
    rk.save_model_artifact(tmp_path, art, persist_mode="shadow")
    shadow_plan = qp.plan(tmp_path, [f_high, f_low], changed=[f_low], env="linux")
    assert shadow_plan[0]["path"] == f_low
    assert shadow_plan[0]["ranking_mode"] == "shadow"
    assert shadow_plan[1]["path"] == f_high
    assert shadow_plan[1]["risk_order"]["probability"] is not None
    assert shadow_plan[1]["shadow_rank"] == 1

    # Verify _load_active_or_shadow_model downgrades ineligible active registry to shadow
    reg_file = tmp_path / ".synapse/runtime/qa/models/registry.json"
    inelig_art = rk.load_model_artifact(tmp_path, model_id)
    assert inelig_art is not None
    bad_art_dict = json.loads((tmp_path / f".synapse/runtime/qa/models/{model_id}.json").read_text(encoding="utf-8"))
    bad_art_dict["metrics"]["eligible"] = False
    bad_art_dict["artifact_digest"] = rk._compute_artifact_digest(bad_art_dict)
    (tmp_path / f".synapse/runtime/qa/models/{model_id}.json").write_text(json.dumps(bad_art_dict), encoding="utf-8")
    reg_data = json.loads(reg_file.read_text(encoding="utf-8"))
    reg_data["mode"] = "active"
    reg_file.write_text(json.dumps(reg_data), encoding="utf-8")
    downgraded_mode, downgraded_art = qp._load_active_or_shadow_model(tmp_path)
    assert downgraded_mode == "shadow" and downgraded_art is not None
    # Restore eligible artifact for remaining checks
    bad_art_dict["metrics"]["eligible"] = True
    bad_art_dict["artifact_digest"] = rk._compute_artifact_digest(bad_art_dict)
    (tmp_path / f".synapse/runtime/qa/models/{model_id}.json").write_text(json.dumps(bad_art_dict), encoding="utf-8")

    # Verify _latest_feature_map excludes retries, skips, and excluded runs, and picks case/file feedback
    fmap = qp._latest_feature_map(tmp_path, env="linux")
    assert fmap["case_high"]["prior_defect_rate"] > 0.5
    assert fmap["case_high"]["prior_fail_rate"] > 0.5
    assert fmap["case_low"]["prior_fail_rate"] == 0.0
    assert fmap["case_high"]["prior_support_log"] > 1.5
    # Verify retry/skip/excluded rows do not distort _latest_feature_map
    import hashlib
    from tools.orchestration import qa_history
    extra_ns = 1767225600_000_000_000 + 20 * 86400 * 1_000_000_000
    extra_rep = {
        "schema": 2, "project": canonical_project_id(tmp_path), "started_ns": extra_ns,
        "started_utc": "2026-01-21T00:00:00Z", "env": "linux", "revision": "rextra",
        "producer": "local", "trust": "local", "phase": "red", "purpose": "verification",
        "receipt_ref": "", "binding_digest": "", "exclude_from_product_stats": True,
        "status": "failed", "counts": {"passed": 0, "failed": 1, "skipped": 0},
        "results": [{"path": f_low, "engine": "pytest", "sha256": "c" * 64, "status": "failed", "exit_code": 1, "trend": "regression",
                     "cases": [{"name": "test_low", "status": "failed"}],
                     "attempts": [{"case_id": "case_low", "name": "test_low", "suite": "T", "param_token": "hmac:l1", "attempt": 1, "outcome": "failed", "duration_ms": 10, "ordinal": 1, "error_kind": "AssertionError"}]}],
    }
    raw_ex = json.dumps(extra_rep).encode("utf-8")
    sha_ex = hashlib.sha256(raw_ex).hexdigest()
    qa_history.record_run(tmp_path, extra_rep, f"{extra_ns}-{sha_ex[:20]}", sha_ex)
    fmap_after_excl = qp._latest_feature_map(tmp_path, env="linux")
    assert fmap_after_excl["case_low"]["prior_fail_rate"] == 0.0
    # Add normal run with a passing attempt=1 + failing retry attempt=2 + skipped case -> attempt=1 passed stays 0 fail rate
    retry_ns = extra_ns + 86400 * 1_000_000_000
    retry_rep = {
        "schema": 2, "project": canonical_project_id(tmp_path), "started_ns": retry_ns,
        "started_utc": "2026-01-22T00:00:00Z", "env": "linux", "revision": "rretry",
        "producer": "local", "trust": "local", "phase": "run", "purpose": "verification",
        "receipt_ref": "", "binding_digest": "", "exclude_from_product_stats": False,
        "status": "failed", "counts": {"passed": 1, "failed": 1, "skipped": 1},
        "results": [{"path": f_low, "engine": "pytest", "sha256": "d" * 64, "status": "failed", "exit_code": 1, "trend": "regression",
                     "cases": [{"name": "test_low", "status": "passed"}, {"name": "test_low_r", "status": "failed"}, {"name": "test_skip", "status": "skipped"}],
                     "attempts": [
                         {"case_id": "case_low", "name": "test_low", "suite": "T", "param_token": "hmac:l1", "attempt": 1, "outcome": "passed", "duration_ms": 90, "ordinal": 1, "error_kind": ""},
                         {"case_id": "case_low", "name": "test_low", "suite": "T", "param_token": "hmac:l1", "attempt": 2, "outcome": "failed", "duration_ms": 90, "ordinal": 2, "error_kind": "AssertionError"},
                         {"case_id": "case_skip_only", "name": "test_skip", "suite": "T", "param_token": "hmac:s1", "attempt": 1, "outcome": "skipped", "duration_ms": 5, "ordinal": 3, "error_kind": ""},
                     ]}],
    }
    raw_rt = json.dumps(retry_rep).encode("utf-8")
    sha_rt = hashlib.sha256(raw_rt).hexdigest()
    qa_history.record_run(tmp_path, retry_rep, f"{retry_ns}-{sha_rt[:20]}", sha_rt)
    fmap_after_rt = qp._latest_feature_map(tmp_path, env="linux")
    assert fmap_after_rt["case_low"]["prior_fail_rate"] == 0.0
    assert "case_skip_only" not in fmap_after_rt

    # Verify ordering of _latest_feature_map uses latest sample even when unlabeled
    monkeypatch.setattr(qp.qa_dataset, "build_chronological_dataset", lambda root, env=None: ds.DatasetSnapshot(
        window=ds.TrainingWindow(cutoff="2026-01-01T00:00:00Z", samples=0, positives=0, digest="0" * 64),
        project=canonical_project_id(root), feature_schema="v1",
        labeled=(
            ds.DatasetSample(project=canonical_project_id(root), run_id="r2", revision="v2", env="linux", case_id="c_ord", file_path=f_low, started_ns=200, started_utc="2026-01-02T00:00:00Z", trust="local", features={**{k: 0.0 for k in ds.FEATURE_NAMES}, "prior_fail_rate": 0.9}, label=0, label_source="verified_pass", adjudicated_at_ns=None, duration_ms=10, rules_score=0.0),
            ds.DatasetSample(project=canonical_project_id(root), run_id="r1", revision="v1", env="linux", case_id="c_ord", file_path=f_low, started_ns=100, started_utc="2026-01-01T00:00:00Z", trust="local", features={**{k: 0.0 for k in ds.FEATURE_NAMES}, "prior_fail_rate": 0.1}, label=0, label_source="verified_pass", adjudicated_at_ns=None, duration_ms=10, rules_score=0.0),
        ),
        unlabeled=(), rejected_untrusted=0, excluded_future_labels=0, builds=(),
    ))
    monkeypatch.setattr(qp.qa_history, "query_stability_observations", lambda *a, **kw: [])
    assert qp._latest_feature_map(tmp_path, env="linux")["c_ord"]["prior_fail_rate"] == pytest.approx(0.9)
    monkeypatch.undo()

    # 3. Corrupt model artifact falls back cleanly to rules baseline with zero writes
    (tmp_path / f".synapse/runtime/qa/models/{model_id}.json").write_text("{corrupt", encoding="utf-8")
    fallback_plan = qp.plan(tmp_path, [f_high, f_low], changed=[f_low], env="linux")
    assert fallback_plan[0]["path"] == f_low
    assert fallback_plan[0]["ranking_mode"] == "rules"
    assert fallback_plan[0]["risk_order"]["model_id"] == "rules_baseline"
    assert fallback_plan[0]["risk_order"]["probability"] is None

    # 4. `qa learn` CLI: promote blocked on insufficient data, rollback works, invalid args exit 2
    monkeypatch.chdir(tmp_path)
    assert qp.main(["learn", "--env", "linux", "--promote", "--json"]) == 0
    learn_out = json.loads(capsys.readouterr().out)
    assert learn_out["promoted"] is False
    assert learn_out["mode"] == "shadow"
    assert learn_out["model_card"]["eligible"] is False
    assert learn_out["metrics"]["ineligible_reasons"]

    assert qp.main(["learn", "--rollback", "--json"]) == 0
    rb_out = json.loads(capsys.readouterr().out)
    assert rb_out["rolled_back"] is True
    assert rb_out["mode"] == "disabled"

    # Non-JSON rendering & invalid flags
    assert qp.main(["learn", "--env", "linux"]) == 0
    txt_out = capsys.readouterr().out
    assert "QA learn" in txt_out
    assert qp.main(["learn", "--min-samples", "0", "--json"]) == 2
    assert qp.main(["learn", "--min-positives", "0", "--json"]) == 2
    capsys.readouterr()

    # Empty project plan remains strictly read-only
    empty_dir = tmp_path / "empty_proj"
    empty_dir.mkdir()
    (empty_dir / "test_only.py").write_text("def test_x() -> None: assert True\n", encoding="utf-8")
    ep = qp.plan(empty_dir, ["test_only.py"], [])
    assert len(ep) == 1 and ep[0]["ranking_mode"] == "rules"
    assert not (empty_dir / ".synapse").exists()


def test_tc21_m23e_budget_recall_strict_completion_boundaries() -> None:
    """TC-21 (M23E): Only defects finishing at <= 20% time earn credit; 90ms/100ms=0.0, 20ms=1.0, 21ms=0.0."""
    rk = _require_m10()
    assert rk.recall_at_time_budget([(0.95, 1, 90, "c_fail"), (0.05, 0, 10, "c_pass")], budget_fraction=0.20) == 0.0
    assert rk.recall_at_time_budget([(0.95, 1, 20, "c_fail"), (0.05, 0, 80, "c_pass")], budget_fraction=0.20) == 1.0
    assert rk.recall_at_time_budget([(0.95, 1, 21, "c_fail"), (0.05, 0, 79, "c_pass")], budget_fraction=0.20) == 0.0

    def _s(fp: str, cid: str, dur: int | None, label: int) -> ds.DatasetSample:
        return ds.DatasetSample(
            project="p", run_id="r", revision="rev", env="linux", case_id=cid, file_path=fp,
            started_ns=1, started_utc="2026-01-01T00:00:00Z", trust="local",
            features={k: 0.0 for k in ds.FEATURE_NAMES}, label=label,
            label_source="confirmed_defect" if label else "verified_pass",
            adjudicated_at_ns=None, duration_ms=dur, rules_score=0.0,
        )

    # Achievable file dispatch order: file A runs first because max score is 0.9; failing case finishes at 21ms -> 0.0
    samples_21 = [_s("tests/test_a.py", "c1", 21, 1), _s("tests/test_b.py", "c2", 79, 0)]
    res_21 = rk.file_dispatch_recall_at_budget(samples_21, [0.9, 0.1], budget_fraction=0.20, revision="rev")
    assert isinstance(res_21, rk.BudgetRecall) and res_21.accepted is True and res_21.recall == 0.0

    samples_20 = [_s("tests/test_a.py", "c1", 20, 1), _s("tests/test_b.py", "c2", 80, 0)]
    res_20 = rk.file_dispatch_recall_at_budget(samples_20, [0.9, 0.1], budget_fraction=0.20, revision="rev")
    assert res_20.accepted is True and res_20.recall == 1.0 and res_20.order_digest == res_21.order_digest

    # File with two cases: fast pass (10ms) + slow fail (15ms) in same file finishes fail at 25ms > 20ms -> 0.0
    same_file = [_s("tests/test_a.py", "a_fast", 10, 0), _s("tests/test_a.py", "b_fail", 15, 1), _s("tests/test_b.py", "c_ok", 75, 0)]
    assert rk.file_dispatch_recall_at_budget(same_file, [0.1, 0.99, 0.2], budget_fraction=0.20).recall == 0.0

    # Missing timing or empty denominator holds
    res_miss = rk.file_dispatch_recall_at_budget([_s("tests/test_a.py", "c1", None, 1)], [0.9])
    assert res_miss.accepted is False and res_miss.recall is None and res_miss.reason == "missing_timing"
    res_empty = rk.file_dispatch_recall_at_budget([_s("tests/test_a.py", "c1", 10, 0)], [0.9])
    assert res_empty.accepted is False and res_empty.recall is None and res_empty.reason == "empty_denominator"


def test_w2_02_missing_timing_rejected_and_shadow_env_registry_slots(tmp_path: Path) -> None:
    """W2-02 (RC-008, RC-009): positive, negative, boundary, resilience checks for missing timing and registry slots."""
    rk = _require_m10()
    qp, _ = _require_m11()

    # Negative: recall_at_time_budget rejects None, 0, negative, bool, and NaN durations
    assert rk.recall_at_time_budget([(0.9, 1, None, "c1"), (0.1, 0, 10, "c2")], budget_fraction=0.20) is None
    assert rk.recall_at_time_budget([(0.9, 1, 0, "c1"), (0.1, 0, 10, "c2")], budget_fraction=0.20) is None
    assert rk.recall_at_time_budget([(0.9, 1, -5, "c1"), (0.1, 0, 10, "c2")], budget_fraction=0.20) is None
    assert rk.recall_at_time_budget([(0.9, 1, True, "c1"), (0.1, 0, 10, "c2")], budget_fraction=0.20) is None  # type: ignore[list-item]
    assert rk.recall_at_time_budget([(0.9, 1, float("nan"), "c1"), (0.1, 0, 10, "c2")], budget_fraction=0.20) is None  # type: ignore[list-item]
    # Boundary: duration_ms=1 is valid positive timing
    assert rk.recall_at_time_budget([(0.9, 1, 1, "c1"), (0.1, 0, 9, "c2")], budget_fraction=0.20) == 1.0

    # Negative: train_and_evaluate with missing duration_ms stays shadow and reports missing_timing
    snap = _make_snapshot(tmp_path, num_builds=20, cases_per_build=30, mode="model_wins")
    no_dur_samples = tuple(
        ds.DatasetSample(**{**s.__dict__, "duration_ms": None}) for s in snap.labeled
    )
    snap_nodur = ds.DatasetSnapshot(**{**snap.__dict__, "labeled": no_dur_samples})
    art_nd, card_nd = rk.train_and_evaluate(tmp_path, snap_nodur, mode="active")
    assert card_nd.eligible is False
    assert art_nd.mode == "shadow"
    assert any(r.startswith("missing_timing:") for r in art_nd.metrics["ineligible_reasons"])

    # Positive: saving an active model then saving a separate ineligible shadow model preserves active slot
    art_ok, card_ok = rk.train_and_evaluate(tmp_path, snap, mode="active")
    assert card_ok.eligible is True and art_ok.mode == "active"
    assert art_ok.metrics["missing_timing_windows"] == 0
    assert art_ok.metrics["empty_denominators"] == 0
    assert not any(r.startswith("missing_timing:") for r in art_ok.metrics["ineligible_reasons"])
    # Boundary: duration_ms=1 in forward windows is accepted (not flagged missing_timing)
    one_ms_samples = tuple(ds.DatasetSample(**{**s.__dict__, "duration_ms": 1}) for s in snap.labeled)
    snap_one_ms = ds.DatasetSnapshot(**{**snap.__dict__, "labeled": one_ms_samples})
    ev_one_ms = rk._evaluate_forward_windows(snap_one_ms, l2_penalty=1.0, required_windows=3, min_window_positives=1)
    assert ev_one_ms["missing_timing_windows"] == 0
    assert all(w["reason"] == "verified_file_dispatch_recall" for w in ev_one_ms["windows"])
    # Boundary: all-negative validation window reports empty_denominator (distinct from missing_timing)
    zero_pos_samples = tuple(ds.DatasetSample(**{**s.__dict__, "label": 0}) for s in snap.labeled)
    snap_zero_pos = ds.DatasetSnapshot(**{**snap.__dict__, "labeled": zero_pos_samples})
    ev_zero_pos = rk._evaluate_forward_windows(snap_zero_pos, l2_penalty=1.0, required_windows=3, min_window_positives=1)
    assert ev_zero_pos["missing_timing_windows"] == 0
    assert ev_zero_pos["empty_denominators"] == len(ev_zero_pos["windows"])
    assert all(w["reason"] == "empty_denominator" for w in ev_zero_pos["windows"])
    assert rk._normalize_slot({"mode": "invalid_mode"})["mode"] == "disabled"
    rk.save_model_artifact(tmp_path, art_ok)
    rk.save_model_artifact(tmp_path, art_nd)
    reg_after = rk.load_model_registry(tmp_path)
    assert reg_after["mode"] == "active"
    assert reg_after["active_model_id"] == art_ok.model_id
    assert reg_after["shadow_model_id"] == art_nd.model_id

    # Positive & Boundary: per-env staging shadow slot does not clobber active linux slot
    rk.save_model_artifact(tmp_path, art_ok, env="linux")
    rk.save_model_artifact(tmp_path, art_nd, env="staging")
    assert rk.load_model_registry(tmp_path, env="linux")["mode"] == "active"
    assert rk.load_model_registry(tmp_path, env="linux")["active_model_id"] == art_ok.model_id
    assert rk.load_model_registry(tmp_path, env="staging")["mode"] == "shadow"
    assert rk.load_model_registry(tmp_path, env="staging")["shadow_model_id"] == art_nd.model_id
    assert rk.load_model_registry(tmp_path, env="unregistered")["active_model_id"] == art_ok.model_id

    # Positive: explicit persist_mode="shadow" on the SAME active model still demotes it
    rk.save_model_artifact(tmp_path, art_ok, persist_mode="shadow")
    assert rk.load_model_registry(tmp_path)["mode"] == "shadow"

    # Boundary: rollback on staging slot leaves linux slot active
    rk.rollback_model(tmp_path, env="staging")
    assert rk.load_model_registry(tmp_path, env="linux")["mode"] == "active"
    assert rk.load_model_registry(tmp_path, env="staging")["mode"] == "disabled"

    # Positive: qa_platform.learn(env="staging", promote=True) with empty staging history persists staging shadow and preserves linux active
    res_stg = qp.learn(tmp_path, env="staging", promote=True)
    assert res_stg["mode"] == "shadow" and res_stg["promoted"] is False
    stg_reg = rk.load_model_registry(tmp_path, env="staging")
    assert stg_reg["mode"] == "shadow" and stg_reg["shadow_model_id"] == res_stg["model_card"]["model_id"]
    assert rk.load_model_registry(tmp_path, env="linux")["mode"] == "active"
    assert rk.load_model_registry(tmp_path, env="linux")["active_model_id"] == art_ok.model_id

    # Resilience: corrupt envs field in registry.json falls back cleanly to top-level default slot (shadow)
    reg_file = tmp_path / ".synapse/runtime/qa/models/registry.json"
    reg_corrupt = json.loads(reg_file.read_text(encoding="utf-8"))
    reg_corrupt["envs"] = "not-a-dict"
    reg_file.write_text(json.dumps(reg_corrupt), encoding="utf-8")
    assert rk.load_model_registry(tmp_path, env="linux")["envs"] == {}
    reg_corrupt["envs"] = {"linux": "bad-slot"}
    reg_file.write_text(json.dumps(reg_corrupt), encoding="utf-8")
    assert rk.load_model_registry(tmp_path, env="linux")["mode"] == "shadow"


def test_w2_05_file_dispatch_recall_and_stale_label_digest_downgrade(tmp_path: Path) -> None:
    """W2-05 (RC-017, RC-019): positive, negative, boundary, resilience checks for file-dispatch recall and stale models."""
    rk = _require_m10()
    qp, _ = _require_m11()

    # Positive & Negative: _evaluate_forward_windows uses file-dispatch recall (not optimistic case-level recall)
    def _mk_sample(rev: str, ts: int, fp: str, cid: str, dur: int | None, label: int, pfr: float) -> ds.DatasetSample:
        feats = {k: 0.0 for k in ds.FEATURE_NAMES}
        feats["prior_fail_rate"] = pfr
        return ds.DatasetSample(
            project=canonical_project_id(tmp_path), run_id=f"{ts}-{rev}", revision=rev, env="linux",
            case_id=cid, file_path=fp, started_ns=ts, started_utc="2026-01-01T00:00:00Z", trust="local",
            features=feats, label=label, label_source="confirmed_defect" if label else "verified_pass",
            adjudicated_at_ns=None, duration_ms=dur, rules_score=0.0,
        )

    base = 1767225600_000_000_000
    day = 86400 * 1_000_000_000
    samples = []
    # Train: high prior_fail_rate => defect
    for idx in range(2):
        ts = base + idx * day
        samples.append(_mk_sample(f"tr{idx}", ts, "tests/test_hi.py", "c_hi", 50, 1, 0.9))
        samples.append(_mk_sample(f"tr{idx}", ts, "tests/test_lo.py", "c_lo", 50, 0, 0.1))
    # Val: single file tests/test_mix.py has fast pass (85ms, pfr=0.0) + high-score defect (15ms, pfr=0.95)
    # Case-level recall@20% would put c_fail first (15ms <= 20ms -> 1.0),
    # while achievable file-dispatch runs c_aaa_pass (85ms) before c_zzz_fail (15ms) -> total 100ms > 20ms -> 0.0!
    val_ts = base + 3 * day
    samples.append(_mk_sample("val1", val_ts, "tests/test_mix.py", "c_aaa_pass", 85, 0, 0.0))
    samples.append(_mk_sample("val1", val_ts, "tests/test_mix.py", "c_zzz_fail", 15, 1, 0.95))
    snap_fd = ds.DatasetSnapshot(
        window=ds.TrainingWindow(cutoff="2026-02-01T00:00:00Z", samples=len(samples), positives=3, digest="f" * 64),
        project=canonical_project_id(tmp_path), feature_schema=ds.FEATURE_SCHEMA_VERSION,
        labeled=tuple(samples), unlabeled=(), rejected_untrusted=0, excluded_future_labels=0, builds=(),
    )
    ev_fd = rk._evaluate_forward_windows(snap_fd, l2_penalty=1.0, required_windows=1, min_window_positives=1)
    assert ev_fd["windows"][0]["model_recall_20"] == 0.0
    assert len(ev_fd["windows"][0]["model_order_digest"]) == 24
    assert ev_fd["windows"][0]["reason"] == "verified_file_dispatch_recall"

    # Boundary: missing duration_ms reports missing_timing (not empty_denominator=0 with fake recall)
    snap_fd_miss = ds.DatasetSnapshot(**{
        **snap_fd.__dict__,
        "labeled": tuple(ds.DatasetSample(**{**s.__dict__, "duration_ms": None}) for s in samples),
    })
    ev_miss = rk._evaluate_forward_windows(snap_fd_miss, l2_penalty=1.0, required_windows=1, min_window_positives=1)
    assert ev_miss["missing_timing_windows"] == 1
    assert ev_miss["windows"][0]["model_recall_20"] is None
    assert ev_miss["windows"][0]["reason"] == "missing_timing"
    reasons_one_miss = rk._check_promotion_eligibility(
        snap_fd,
        {"missing_timing_windows": 1, "empty_denominators": 0, "valid_windows": 3, "mean_lift": 0.1, "mean_model_brier": 0.1, "mean_rules_brier": 0.2, "degraded_windows": 0},
        min_samples=1, min_positives=1, required_windows=1, min_lift_pp=0.05,
    )
    assert "missing_timing:1" in reasons_one_miss
    reasons_no_key = rk._check_promotion_eligibility(
        snap_fd,
        {"empty_denominators": 0, "valid_windows": 3, "mean_lift": 0.1, "mean_model_brier": 0.1, "mean_rules_brier": 0.2, "degraded_windows": 0},
        min_samples=1, min_positives=1, required_windows=1, min_lift_pp=0.05,
    )
    assert not any(r.startswith("missing_timing:") for r in reasons_no_key)

    # Positive & Negative: active model bound to source_digest stays active when labels match, downgrades to shadow on change
    snap_ok = _make_snapshot(tmp_path, num_builds=20, cases_per_build=30, mode="model_wins")
    cur_src_digest = ds.reconcile_effective_labels(tmp_path).source_digest
    art_bound, card_bound = rk.train_and_evaluate(tmp_path, snap_ok, mode="active", source_digest=cur_src_digest)
    assert card_bound.eligible is True and art_bound.training_window["source_digest"] == cur_src_digest
    rk.save_model_artifact(tmp_path, art_bound)
    assert qp._load_active_or_shadow_model(tmp_path)[0] == "active"

    # Mutate triage ledger -> source_digest changes -> active model MUST downgrade to shadow
    ledger_path = tmp_path / ".synapse/runtime/qa/triage_ledger.jsonl"
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.write_text(json.dumps({
        "triage_id": "tri-1", "project": canonical_project_id(tmp_path), "run_id": "r-1",
        "target_type": "case", "target_id": "c-1", "label": "environment",
        "reviewer": "qa", "trusted": True, "recorded_at": "2026-01-10T00:00:00Z",
    }) + "\n", encoding="utf-8")
    assert qp._load_active_or_shadow_model(tmp_path)[0] == "shadow"

    # Boundary: active model missing training_window.digest also downgrades to shadow
    art_empty_win = rk.ModelArtifact(**{**art_bound.__dict__, "training_window": {"cutoff": "2026-02-01T00:00:00Z", "samples": 600, "positives": 100, "digest": ""}})
    assert rk.is_model_stale_for_labels(tmp_path, art_empty_win) is True

    # Resilience: corrupt triage ledger does not crash is_model_stale_for_labels
    ledger_path.write_text("{not-json\n", encoding="utf-8")
    assert rk.is_model_stale_for_labels(tmp_path, art_bound) is True


def test_m23_positive_shadow_ranking_equal_budget_and_binding(tmp_path: Path) -> None:
    from dataclasses import FrozenInstanceError
    rk = _require_m10()

    def _s(rev: str, ts: int, fp: str, cid: str, dur: int, label: int, pfr: float, rules: float, env: str = "linux", adj: int | None = None) -> ds.DatasetSample:
        feats = {k: 0.0 for k in ds.FEATURE_NAMES}
        feats["prior_fail_rate"] = pfr
        return ds.DatasetSample(
            project=canonical_project_id(tmp_path), run_id=f"{ts}-{rev}", revision=rev, env=env,
            case_id=cid, file_path=fp, started_ns=ts, started_utc="2026-01-01T00:00:00Z", trust="local",
            features=feats, label=label, label_source="confirmed_defect" if label else "verified_pass",
            adjudicated_at_ns=adj, duration_ms=dur, rules_score=rules,
        )

    base = 1767225600_000_000_000
    day = 86400 * 1_000_000_000
    train = (
        _s("r1", base, "tests/test_hi.py", "c1", 50, 1, 0.9, 10.0, adj=base + 10),
        _s("r1", base + 1, "tests/test_lo.py", "c2", 50, 0, 0.1, 90.0, adj=base + 11),
        _s("r2", base + day, "tests/test_hi.py", "c3", 50, 1, 0.85, 15.0, adj=base + day + 10),
        _s("r2", base + day + 1, "tests/test_lo.py", "c4", 50, 0, 0.15, 85.0, adj=base + day + 11),
    )
    snap = ds.DatasetSnapshot(
        window=ds.TrainingWindow(cutoff="2026-01-05T00:00:00Z", samples=len(train), positives=2, digest="a" * 64),
        project=canonical_project_id(tmp_path), feature_schema=ds.FEATURE_SCHEMA_VERSION,
        labeled=train, unlabeled=(), rejected_untrusted=0, excluded_future_labels=0, builds=("r1", "r2"),
    )
    # Train artifact with matching source_digest so it is NOT stale
    src_dig = ds.reconcile_effective_labels(tmp_path).source_digest
    art, _ = rk.train_and_evaluate(tmp_path, snap, mode="shadow", min_samples=2, min_positives=1, required_windows=1, source_digest=src_dig)

    eval_rows = (
        _s("eval1", base + 10 * day, "tests/test_slow_low.py", "ev_lo", 100, 0, 0.05, 95.0),
        _s("eval1", base + 10 * day + 1, "tests/test_fast_bug.py", "ev_hi", 100, 1, 0.95, 5.0),
    )
    cmp_res = rk.evaluate_shadow_ranking(
        tmp_path,
        snapshot=snap,
        eval_samples=eval_rows,
        candidate_sha="cand-m23",
        env="linux",
        budget_ms=100,
        model_artifact=art,
        min_samples=2,
        min_positives=1,
    )
    assert cmp_res.candidate_sha == "cand-m23"
    assert cmp_res.status == "shadow_scored"
    assert cmp_res.mode == "shadow"
    assert cmp_res.fallback_to_deterministic is False
    assert cmp_res.model_version == art.model_id
    assert cmp_res.env == "linux"
    assert cmp_res.training_cutoff == "2026-01-05T00:00:00Z"
    assert cmp_res.budget_ms == 100.0
    assert cmp_res.recall == 1.0
    assert cmp_res.baseline_recall == 0.0
    assert cmp_res.recall_lift == 1.0
    assert cmp_res.shadow_order[0] == "tests/test_fast_bug.py"
    assert cmp_res.baseline_order[0] == "tests/test_slow_low.py"
    assert len(cmp_res.evidence_digest) == 64
    with pytest.raises(FrozenInstanceError):
        cmp_res.status = "mut"  # type: ignore[misc]


def test_m23_negative_future_label_and_rerun_excluded_from_training(tmp_path: Path) -> None:
    rk = _require_m10()
    base = 1767225600_000_000_000
    cutoff = base + 1000

    def _row(rev: str, ts: int, cid: str, adj: int | None, env: str = "linux", label: int = 1) -> ds.DatasetSample:
        return ds.DatasetSample(
            project=canonical_project_id(tmp_path), run_id=f"{ts}-{rev}", revision=rev, env=env,
            case_id=cid, file_path="tests/test_x.py", started_ns=ts, started_utc="2026-01-01T00:00:00Z",
            trust="local", features={k: 0.0 for k in ds.FEATURE_NAMES},
            label=label, label_source="confirmed_defect", adjudicated_at_ns=adj, duration_ms=50, rules_score=10.0,
        )

    samples = (
        _row("revA", base, "c_keep", cutoff),                       # exact boundary kept
        _row("revA", base + 50, "c_keep", cutoff),                  # rerun of same (revA, c_keep) excluded
        _row("revB", base + 10, "c_future_lbl", cutoff + 1),        # future label excluded
        _row("revC", cutoff + 1, "c_future_start", cutoff + 2),     # future sample excluded
        _row("revD", base + 20, "c_wrong_env", base + 30, env="win"),  # wrong env excluded
        _row("revE", base + 30, "c_eval_dup", base + 40),           # same failure as eval excluded
    )
    kept, excl = ds.filter_leakage_free_training(
        samples,
        cutoff_ns=cutoff,
        env="linux",
        excluded_failure_keys={("revE", "c_eval_dup")},
    )
    assert [s.case_id for s in kept] == ["c_keep"]
    assert excl["future_sample"] == 1
    assert excl["future_label"] == 1
    assert excl["duplicate_failure_rerun"] == 2
    assert excl["env_mismatch"] == 1

    # Inject future label and eval rerun into evaluate_shadow_ranking -> neither leaks into training
    win_cutoff_utc = "2026-01-02T00:00:00Z"
    win_cutoff_ns = ds.parse_utc_ns(win_cutoff_utc)
    snap_samples = (
        _row("revA", base, "c_keep", win_cutoff_ns),
        _row("revA", base + 50, "c_keep", win_cutoff_ns),
        _row("revB", base + 10, "c_future_lbl", win_cutoff_ns + 1),
        _row("revE", base + 30, "c_eval_dup", base + 40),
    )
    snap = ds.DatasetSnapshot(
        window=ds.TrainingWindow(cutoff=win_cutoff_utc, samples=len(snap_samples), positives=4, digest="b" * 64),
        project=canonical_project_id(tmp_path), feature_schema=ds.FEATURE_SCHEMA_VERSION,
        labeled=snap_samples, unlabeled=(), rejected_untrusted=0, excluded_future_labels=0, builds=("revA", "revE"),
    )
    eval_dup = (_row("revE", base + 500, "c_eval_dup", base + 500),)
    res = rk.evaluate_shadow_ranking(
        tmp_path, snapshot=snap, eval_samples=eval_dup, candidate_sha="leak-chk", env="linux", min_samples=2, min_positives=1,
    )
    assert res.exclusions["future_label"] == 1
    assert res.exclusions["duplicate_failure_rerun"] >= 1
    assert res.fallback_to_deterministic is True
    assert res.fallback_reason == "sparse_labels"


def test_m23_boundary_stale_sparse_empty_eval_and_zero_budget(tmp_path: Path) -> None:
    rk = _require_m10()
    base = 1767225600_000_000_000
    snap = ds.DatasetSnapshot(
        window=ds.TrainingWindow(cutoff="2026-01-05T00:00:00Z", samples=0, positives=0, digest="c" * 64),
        project=canonical_project_id(tmp_path), feature_schema=ds.FEATURE_SCHEMA_VERSION,
        labeled=(), unlabeled=(), rejected_untrusted=0, excluded_future_labels=0, builds=(),
    )
    # Sparse labels -> deterministic fallback
    res_sparse = rk.evaluate_shadow_ranking(tmp_path, snapshot=snap, eval_samples=(), candidate_sha="s1", env="linux")
    assert res_sparse.mode == "deterministic_fallback"
    assert res_sparse.fallback_to_deterministic is True
    assert res_sparse.fallback_reason == "sparse_labels"
    assert res_sparse.recall is None

    # Stale artifact -> deterministic fallback with reason stale_labels
    good = tuple(
        ds.DatasetSample(
            project=canonical_project_id(tmp_path), run_id=f"{base+i}-r{i}", revision=f"r{i}", env="linux",
            case_id=f"c{i}", file_path=f"tests/test_{i}.py", started_ns=base + i, started_utc="2026-01-01T00:00:00Z",
            trust="local", features={k: 0.5 if i % 2 else 0.1 for k in ds.FEATURE_NAMES},
            label=i % 2, label_source="confirmed_defect" if i % 2 else "verified_pass",
            adjudicated_at_ns=base + i, duration_ms=50, rules_score=50.0,
        )
        for i in range(4)
    )
    snap_ok = ds.DatasetSnapshot(
        window=ds.TrainingWindow(cutoff="2026-01-05T00:00:00Z", samples=4, positives=2, digest="d" * 64),
        project=canonical_project_id(tmp_path), feature_schema=ds.FEATURE_SCHEMA_VERSION,
        labeled=good, unlabeled=(), rejected_untrusted=0, excluded_future_labels=0, builds=("r0", "r1", "r2", "r3"),
    )
    stale_art, _ = rk.train_and_evaluate(tmp_path, snap_ok, mode="shadow", min_samples=2, min_positives=1, required_windows=1, source_digest="stale" * 16)
    res_stale = rk.evaluate_shadow_ranking(
        tmp_path, snapshot=snap_ok, eval_samples=good[:2], candidate_sha="st1", env="linux",
        model_artifact=stale_art, min_samples=2, min_positives=1,
    )
    assert res_stale.fallback_to_deterministic is True
    assert res_stale.fallback_reason == "stale_labels"

    # Zero budget -> insufficient_eval without crash
    fresh_src = ds.reconcile_effective_labels(tmp_path).source_digest
    fresh_art, _ = rk.train_and_evaluate(tmp_path, snap_ok, mode="shadow", min_samples=2, min_positives=1, required_windows=1, source_digest=fresh_src)
    res_zero = rk.evaluate_shadow_ranking(
        tmp_path, snapshot=snap_ok, eval_samples=good[:2], candidate_sha="z1", env="linux",
        budget_ms=0, model_artifact=fresh_art, min_samples=2, min_positives=1,
    )
    assert res_zero.status == "insufficient_eval"
    assert res_zero.recall is None

    # All-negative eval_samples -> recall is None, insufficient_eval
    neg_only = (
        ds.DatasetSample(**{**good[0].__dict__, "revision": "ev_neg1", "label": 0, "duration_ms": 50}),
        ds.DatasetSample(**{**good[2].__dict__, "revision": "ev_neg2", "label": 0, "duration_ms": 50}),
    )
    res_neg = rk.evaluate_shadow_ranking(
        tmp_path, snapshot=snap_ok, eval_samples=neg_only, candidate_sha="neg1", env="linux",
        budget_ms=100, model_artifact=fresh_art, min_samples=2, min_positives=1,
    )
    assert res_neg.recall is None
    assert res_neg.baseline_recall is None
    assert res_neg.status == "insufficient_eval"

    # Missing timing (duration_ms=None) -> insufficient_eval
    no_dur = (
        ds.DatasetSample(**{**good[1].__dict__, "revision": "ev_nd", "label": 1, "duration_ms": None}),
    )
    res_nd = rk.evaluate_shadow_ranking(
        tmp_path, snapshot=snap_ok, eval_samples=no_dur, candidate_sha="nd1", env="linux",
        budget_ms=100, model_artifact=fresh_art, min_samples=2, min_positives=1,
    )
    assert res_nd.recall is None
    assert res_nd.status == "insufficient_eval"

    # Exact duration_ms=1 positive row with budget_ms=1 -> shadow_scored, recall=1.0
    one_ms = (
        ds.DatasetSample(**{**good[1].__dict__, "revision": "ev_1ms", "label": 1, "duration_ms": 1}),
    )
    res_1ms = rk.evaluate_shadow_ranking(
        tmp_path, snapshot=snap_ok, eval_samples=one_ms, candidate_sha="ms1", env="linux",
        budget_ms=1, model_artifact=fresh_art, min_samples=2, min_positives=1,
    )
    assert res_1ms.status == "shadow_scored"
    assert res_1ms.recall == 1.0


def test_m23_resilience_digest_sensitivity_and_env_mismatch_fallback(tmp_path: Path) -> None:
    rk = _require_m10()
    base = 1767225600_000_000_000
    rows = tuple(
        ds.DatasetSample(
            project=canonical_project_id(tmp_path), run_id=f"{base+i}-r{i}", revision=f"r{i}", env="linux",
            case_id=f"c{i}", file_path=f"tests/test_{i}.py", started_ns=base + i, started_utc="2026-01-01T00:00:00Z",
            trust="local", features={k: 0.9 if i % 2 else 0.1 for k in ds.FEATURE_NAMES},
            label=i % 2, label_source="confirmed_defect" if i % 2 else "verified_pass",
            adjudicated_at_ns=base + i, duration_ms=50, rules_score=10.0 if i % 2 else 90.0,
        )
        for i in range(4)
    )
    snap = ds.DatasetSnapshot(
        window=ds.TrainingWindow(cutoff="2026-01-05T00:00:00Z", samples=4, positives=2, digest="e" * 64),
        project=canonical_project_id(tmp_path), feature_schema=ds.FEATURE_SCHEMA_VERSION,
        labeled=rows, unlabeled=(), rejected_untrusted=0, excluded_future_labels=0, builds=("r0", "r1", "r2", "r3"),
    )
    r1 = rk.evaluate_shadow_ranking(tmp_path, snapshot=snap, eval_samples=rows[:2], candidate_sha="a", env="linux", budget_ms=50, min_samples=2, min_positives=1)
    r2 = rk.evaluate_shadow_ranking(tmp_path, snapshot=snap, eval_samples=rows[:2], candidate_sha="b", env="linux", budget_ms=50, min_samples=2, min_positives=1)
    r3 = rk.evaluate_shadow_ranking(tmp_path, snapshot=snap, eval_samples=rows[:2], candidate_sha="a", env="win", budget_ms=50, min_samples=2, min_positives=1)
    assert len({r1.evidence_digest, r2.evidence_digest, r3.evidence_digest}) == 3
    assert r3.fallback_to_deterministic is True
    assert r3.fallback_reason == "sparse_labels"
    assert r3.exclusions["env_mismatch"] == 4



