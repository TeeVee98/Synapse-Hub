# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario tests for /super-plan read-only QA case-history risk integration (M11A)."""
from __future__ import annotations

import argparse
from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path

import pytest

from tools.orchestration.qa_case import canonical_project_id
from tools.orchestration import qa_dataset as ds, qa_history, qa_rank, qa_workflow_bridge as bridge


def _require_m11a():
    from tools.design import super_plan_engine as spe
    from tools.design import super_plan_routing as spr

    assert hasattr(spr, "PlanningRisk"), "super_plan_routing.PlanningRisk missing"
    assert hasattr(spr, "consult_qa_planning_risk"), "super_plan_routing.consult_qa_planning_risk missing"
    assert hasattr(spe, "PlanningRisk"), "super_plan_engine.PlanningRisk facade re-export missing"
    assert hasattr(spe, "consult_qa_planning_risk"), "super_plan_engine.consult_qa_planning_risk facade re-export missing"
    return spr, spe


def _seed_failure_history(root: Path, *, with_active_model: bool = True, started_ns: int = 1767225600_000_000_000) -> str:
    proj = canonical_project_id(root)
    target_src = root / "tools" / "payments" / "checkout.py"
    target_src.parent.mkdir(parents=True, exist_ok=True)
    target_src.write_text("def charge() -> bool:\n    return True\n", encoding="utf-8")
    test_file = root / "tests" / "test_checkout.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_charge() -> None: assert True\n", encoding="utf-8")

    day_ns = 86400 * 1_000_000_000
    for b in range(5):
        ts_ns = started_ns + b * day_ns
        failed = b in (1, 3, 4)
        report = {
            "schema": 2,
            "project": proj,
            "started_ns": ts_ns,
            "started_utc": f"2026-01-{b + 1:02d}T00:00:00Z",
            "env": "linux",
            "revision": f"rev{b}",
            "producer": "local",
            "trust": "local",
            "phase": "run",
            "purpose": "verification",
            "receipt_ref": "",
            "binding_digest": "",
            "exclude_from_product_stats": False,
            "status": "failed" if failed else "passed",
            "counts": {"passed": 0 if failed else 1, "failed": 1 if failed else 0, "skipped": 0},
            "results": [
                {
                    "path": "tests/test_checkout.py",
                    "engine": "pytest",
                    "sha256": "a" * 64,
                    "status": "failed" if failed else "passed",
                    "exit_code": 1 if failed else 0,
                    "trend": "first_run",
                    "cases": [{"name": "test_charge", "status": "failed" if failed else "passed"}],
                    "attempts": [
                        {
                            "case_id": "case_charge_v1",
                            "name": "test_charge",
                            "suite": "TestCheckout",
                            "param_token": "hmac:p1",
                            "attempt": 1,
                            "outcome": "failed" if failed else "passed",
                            "duration_ms": 50,
                            "ordinal": 1,
                            "error_kind": "AssertionError" if failed else "",
                        }
                    ],
                }
            ],
        }
        raw = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
        sha = hashlib.sha256(raw).hexdigest()
        rid = f"{ts_ns}-{sha[:20]}"
        store = root / ".synapse/runtime/qa"
        store.mkdir(parents=True, exist_ok=True)
        (store / f"{rid}.json").write_bytes(raw)
        qa_history.record_run(root, report, rid, sha)
        if failed:
            qa_history.record_feedback(root, rid, "case", "case_charge_v1", "defect")

    if not with_active_model:
        return "rules_baseline"

    samples: list[ds.DatasetSample] = []
    builds: list[str] = []
    for b in range(20):
        ts_ns = started_ns + b * day_ns
        run_id = f"{ts_ns}-{b:020x}"
        builds.append(f"{run_id}:m{b}")
        for c in range(30):
            is_pos = c < 5
            feats = {
                "impacted": 0.0 if is_pos else (1.0 if c < 12 else 0.0),
                "prior_fail_rate": 0.85 if is_pos else (0.05 if c < 12 else 0.02),
                "prior_flake_rate": 0.05 if is_pos else (0.80 if c < 12 else 0.02),
                "recency_decay": 0.92 if is_pos else 0.12,
                "prior_duration_log": 2.0 if is_pos else (5.5 if c < 12 else 3.5),
                "prior_defect_rate": 0.80 if is_pos else 0.0,
                "prior_support_log": 2.4 if is_pos else 1.8,
            }
            samples.append(
                ds.DatasetSample(
                    project=proj, run_id=run_id, revision=f"m{b}", env="linux",
                    case_id=f"c_{c:02d}", file_path=f"tests/test_{c:02d}.py",
                    started_ns=ts_ns, started_utc=f"2026-01-{b + 1:02d}T00:00:00Z",
                    trust="local", features=feats, label=1 if is_pos else 0,
                    label_source="confirmed_defect" if is_pos else "verified_pass",
                    adjudicated_at_ns=ts_ns + 100 if is_pos else None,
                    duration_ms=50 if is_pos else 200,
                    rules_score=40.0 if is_pos else (150.0 if c < 12 else 0.0),
                )
            )
    snap = ds.DatasetSnapshot(
        window=ds.TrainingWindow(cutoff="2026-01-20T00:00:00Z", samples=600, positives=100, digest="e" * 64),
        project=proj, feature_schema=ds.FEATURE_SCHEMA_VERSION,
        labeled=tuple(samples), unlabeled=(), rejected_untrusted=0, excluded_future_labels=0,
        builds=tuple(builds),
    )
    art, card = qa_rank.train_and_evaluate(root, snap, mode="active")
    assert card.eligible is True
    qa_rank.save_model_artifact(root, art)
    return art.model_id


def test_positive_active_model_elevates_cases_and_preserves_risk_floor(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    spr, spe = _require_m11a()
    model_id = _seed_failure_history(tmp_path, with_active_model=True)
    db_file = qa_history.index_path(tmp_path)
    before_bytes = db_file.read_bytes()
    now_ns = 1767225600_000_000_000 + 21 * 86400 * 1_000_000_000

    res = spr.consult_qa_planning_risk(
        ["tools/payments/checkout.py"],
        repo_root=str(tmp_path),
        max_model_age_sec=30 * 86400,
        now_ns=now_ns,
    )
    assert res["source"] == "active_model"
    assert res["model_id"] == model_id
    assert res["fallback_used"] is False
    assert res["support"] == 5
    assert res["evidence_age_sec"] is not None and res["evidence_age_sec"] > 0
    assert res["runner_invocations"] == 0
    assert bridge.get_runner_invocations() == 0
    assert res["elevated_cases"]
    assert res["elevated_cases"][0]["case_id"] == "case_charge_v1"
    assert res["suggested_scenarios"]
    assert isinstance(res["planning_risk"], dict)
    assert res["planning_risk"]["model_id"] == model_id
    assert db_file.read_bytes() == before_bytes

    # Architecture risk floor (hard_critical payment path >= 0.70) is preserved
    tier, metric = spr.calculate_risk_routing(
        "Update payment checkout logic",
        ["tools/payments/checkout.py"],
        repo_root=str(tmp_path),
    )
    assert metric.hard_critical is True
    assert metric.risk_score >= 0.70
    assert tier == spr.PlanningTier.TIER_2_DEEP
    assert metric.qa_planning_risk is not None
    assert metric.qa_planning_risk["runner_invocations"] == 0

    # _cli_handle_route JSON & text include qa_planning_risk without changing CLI flags
    ns = argparse.Namespace(
        task="Update payment checkout logic",
        files=["tools/payments/checkout.py"],
        profile="code",
        host="auto",
        repo_root=str(tmp_path),
        json=True,
    )
    assert spe._cli_handle_route(ns) == 0
    payload = json.loads(capsys.readouterr().out)
    assert "qa_planning_risk" in payload
    assert payload["qa_planning_risk"]["runner_invocations"] == 0

    ns.json = False
    assert spe._cli_handle_route(ns) == 0
    txt_out = capsys.readouterr().out
    assert "QA Case Risk:" in txt_out
    assert f"source={payload['qa_planning_risk']['source']}" in txt_out
    assert f"model={payload['qa_planning_risk']['model_id']}" in txt_out
    assert f"elevated={len(payload['qa_planning_risk']['elevated_cases'])}" in txt_out
    assert "elevated=1" in txt_out

    pr = spr.PlanningRisk(snapshot_id="snap1", model_id=model_id, source="active_model", reasons=("prior_failures",))
    with pytest.raises(FrozenInstanceError):
        pr.model_id = "other"  # type: ignore[misc]


def test_negative_fresh_stale_and_inaccessible_history_fallbacks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spr, _ = _require_m11a()

    # 1. Fresh project: zero files created, rules baseline fallback
    fresh_dir = tmp_path / "fresh"
    fresh_dir.mkdir()
    fresh_res = spr.consult_qa_planning_risk(["tools/payments/checkout.py"], repo_root=str(fresh_dir))
    assert fresh_res["source"] == "fresh_project"
    assert fresh_res["model_id"] == "rules_baseline"
    assert fresh_res["fallback_used"] is True
    assert fresh_res["support"] == 0
    assert fresh_res["evidence_age_sec"] is None
    assert fresh_res["runner_invocations"] == 0
    assert not (fresh_dir / ".synapse").exists()

    # 2. Stale active model falls back predictably to rules_baseline
    stale_dir = tmp_path / "stale"
    stale_dir.mkdir()
    _seed_failure_history(stale_dir, with_active_model=True)
    far_future_ns = 1767225600_000_000_000 + 200 * 86400 * 1_000_000_000
    stale_res = spr.consult_qa_planning_risk(
        ["tools/payments/checkout.py"],
        repo_root=str(stale_dir),
        max_model_age_sec=14 * 86400,
        now_ns=far_future_ns,
    )
    assert stale_res["source"] == "stale_model_fallback"
    assert stale_res["model_id"] == "rules_baseline"
    assert stale_res["fallback_used"] is True
    assert any("stale" in r for r in stale_res["reasons"])
    assert stale_res["elevated_cases"]  # Still surfaces known failures from history!

    # 3. History exists with no active model -> rules_baseline with fallback_used=True
    nomodel_dir = tmp_path / "nomodel"
    nomodel_dir.mkdir()
    _seed_failure_history(nomodel_dir, with_active_model=False)
    nm_res = spr.consult_qa_planning_risk(["tools/payments/checkout.py"], repo_root=str(nomodel_dir))
    assert nm_res["source"] == "rules_baseline"
    assert nm_res["model_id"] == "rules_baseline"
    assert nm_res["fallback_used"] is True
    assert nm_res["support"] == 5

    # 4. Inaccessible history degrades cleanly to history_inaccessible without crashing
    def _boom(*args, **kwargs):
        raise OSError("permission denied")

    monkeypatch.setattr(qa_history, "list_runs", _boom)
    inacc_res = spr.consult_qa_planning_risk(["tools/payments/checkout.py"], repo_root=str(stale_dir))
    assert inacc_res["source"] == "history_inaccessible"
    assert inacc_res["model_id"] == "rules_baseline"
    assert inacc_res["fallback_used"] is True
    assert inacc_res["runner_invocations"] == 0


def test_boundary_identical_diff_keeps_mandatory_scope_and_risk_floor(tmp_path: Path) -> None:
    spr, _ = _require_m11a()
    fresh = tmp_path / "fresh_b"
    fresh.mkdir()
    with_hist = tmp_path / "hist_b"
    with_hist.mkdir()
    _seed_failure_history(with_hist, with_active_model=True)

    # Identical non-critical diff: mandatory risk floor never lowered by QA history
    tier_fresh, m_fresh = spr.calculate_risk_routing("Update helper", ["tools/demo.py"], repo_root=str(fresh))
    tier_hist, m_hist = spr.calculate_risk_routing("Update helper", ["tools/demo.py"], repo_root=str(with_hist))
    assert m_hist.risk_score >= m_fresh.risk_score
    assert m_hist.hard_critical == m_fresh.hard_critical
    assert m_hist.critical_path == m_fresh.critical_path
    assert tier_fresh in (spr.PlanningTier.TIER_0_FAST, spr.PlanningTier.TIER_1_STANDARD, spr.PlanningTier.TIER_2_DEEP)
    assert tier_hist in (spr.PlanningTier.TIER_0_FAST, spr.PlanningTier.TIER_1_STANDARD, spr.PlanningTier.TIER_2_DEEP)
    assert spr.consult_qa_planning_risk([], repo_root=str(with_hist))["support"] == 0
    assert spr.consult_qa_planning_risk(None, repo_root=str(fresh))["source"] == "fresh_project"
    assert spr.DEFAULT_MAX_MODEL_AGE_SEC == 14 * 86400

    # Verify _match_affected_qa_attempts excludes retries, matches exact path and stem-in-dir path
    sample_attempts = [
        {"attempt": 1, "file_path": "tests/test_exact.py", "case_id": "c_exact"},
        {"attempt": 2, "file_path": "tests/test_exact.py", "case_id": "c_retry"},
        {"attempt": 1, "file_path": "tests/payments/test_flow.py", "case_id": "c_dir"},
        {"attempt": 1, "file_path": "tests/test_unrelated.py", "case_id": "c_unrel"},
    ]
    matched_exact = spr._match_affected_qa_attempts(sample_attempts, ["tests/test_exact.py"])
    assert [m["case_id"] for m in matched_exact] == ["c_exact"]
    matched_dir = spr._match_affected_qa_attempts(sample_attempts, ["tools/payments.py"])
    assert [m["case_id"] for m in matched_dir] == ["c_dir"]

    # Verify _resolve_planning_model fallback flags for corrupt and ineligible active models
    reg_file = with_hist / ".synapse/runtime/qa/models/registry.json"
    reg = json.loads(reg_file.read_text(encoding="utf-8"))
    mid = reg["active_model_id"]
    art_file = with_hist / f".synapse/runtime/qa/models/{mid}.json"
    orig_art = json.loads(art_file.read_text(encoding="utf-8"))
    inelig = dict(orig_art)
    inelig["metrics"] = dict(orig_art["metrics"], eligible=False)
    inelig["artifact_digest"] = qa_rank._compute_artifact_digest(inelig)
    art_file.write_text(json.dumps(inelig), encoding="utf-8")
    src_i, mid_i, obj_i, fb_i, rsn_i = spr._resolve_planning_model(with_hist, 1767225600_000_000_000, 14 * 86400)
    assert src_i == "stale_model_fallback" and mid_i == "rules_baseline" and obj_i is None and fb_i is True
    assert "model_ineligible" in rsn_i

    art_file.write_text("{broken", encoding="utf-8")
    src_c, mid_c, obj_c, fb_c, rsn_c = spr._resolve_planning_model(with_hist, 1767225600_000_000_000, 14 * 86400)
    assert src_c == "stale_model_fallback" and mid_c == "rules_baseline" and obj_c is None and fb_c is True
    assert "model_corrupt_or_missing" in rsn_c

    bad_ts = dict(orig_art, created_utc="bad-date")
    bad_ts["artifact_digest"] = qa_rank._compute_artifact_digest(bad_ts)
    art_file.write_text(json.dumps(bad_ts), encoding="utf-8")
    src_t, _, _, fb_t, rsn_t = spr._resolve_planning_model(with_hist, 1767225600_000_000_000, 14 * 86400)
    assert src_t == "stale_model_fallback" and fb_t is True and "stale_model_invalid_timestamp" in rsn_t


def test_tc29_m23m_calculate_risk_routing_simplified_parity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """TC-29 (M23M): calculate_risk_routing stays <= 100 lines with unchanged tier boundaries and read-only behavior."""
    import inspect

    spr, _ = _require_m11a()
    lines, _ = inspect.getsourcelines(spr.calculate_risk_routing)
    assert len(lines) <= 100, f"calculate_risk_routing is {len(lines)} lines (> 100)"

    fresh = tmp_path / "fresh_tc29"
    fresh.mkdir()
    tier_small, m_small = spr.calculate_risk_routing("Typo fix in README", ["README.md"], repo_root=str(fresh))
    assert tier_small == spr.PlanningTier.TIER_0_FAST
    assert m_small.hard_critical is False
    assert m_small.qa_planning_risk is not None and m_small.qa_planning_risk["source"] == "fresh_project"
    assert not (fresh / ".synapse").exists()

    tier_crit, m_crit = spr.calculate_risk_routing("Change payment flow", ["tools/payments/checkout.py"], repo_root=str(fresh))
    assert tier_crit == spr.PlanningTier.TIER_2_DEEP
    assert m_crit.hard_critical is True and m_crit.risk_score >= 0.70
    assert not (fresh / ".synapse").exists()

    def _boom(*args, **kwargs):
        raise OSError("history unavailable")

    monkeypatch.setattr(qa_history, "list_runs", _boom)
    tier_fb, m_fb = spr.calculate_risk_routing("Change payment flow", ["tools/payments/checkout.py"], repo_root=str(fresh))
    assert tier_fb == spr.PlanningTier.TIER_2_DEEP
    assert m_fb.qa_planning_risk is not None
    assert m_fb.qa_planning_risk["source"] == "history_inaccessible"
    assert m_fb.qa_planning_risk["fallback_used"] is True
    assert not (fresh / ".synapse").exists()
