# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-35 (M23S): 4-scenario tests for read-only deterministic v7.5.0 readiness gate."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import pytest

from tools.report import qa_diagnosis_pilot as qdp
from tools.report import qa_healing_pilot as qhp
from tools.report import qa_learning_pilot as qlp
from tools.report import qa_readiness as qr

_NOW = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)
_EXP = "2027-01-31T00:00:00Z"
_REV = "1" * 40
_ANC_REV = "2" * 40


def _learning_ok(rev: str = _REV) -> dict:
    return {
        "revision": rev,
        "data_origin": "real_project",
        "synthetic": False,
        "consented": True,
        "deidentified": True,
        "cohorts_validated": True,
        "splits_disjoint": True,
        "rules_comparator_digest": "b" * 64,
        "train_builds": ["b1"],
        "val_builds": ["b2"],
        "train_revisions": ["r1"],
        "val_revisions": ["r2"],
        "training_labels": 500,
        "training_positives": 50,
        "windows": [
            {
                "window_id": f"w{i}",
                "verifiable": True,
                "denominator": 100,
                "positives": 10,
                "dropped_tests": 0,
                "model_recall_at_20": 0.55,
                "rules_recall_at_20": 0.45,
                "model_brier": 0.14,
                "rules_brier": 0.15,
            }
            for i in range(3)
        ],
    }


def _diagnosis_ok(rev: str = _REV) -> dict:
    incidents = []
    for grp in ("product", "automation"):
        for i in range(100):
            incidents.append({
                "incident_id": f"{grp}-{i}",
                "true_label": grp,
                "pred_label": grp,
                "abstained": False,
                "overturned": False,
                "true_cluster": f"{grp}-c-{i // 5}",
                "pred_cluster": f"{grp}-c-{i // 5}",
            })
    return {
        "revision": rev,
        "data_origin": "real_project",
        "synthetic": False,
        "consented": True,
        "deidentified": True,
        "reviewers": ["rev-a", "rev-b"],
        "adjudicated_consensus": True,
        "predictions_frozen_before_reveal": True,
        "temporal_and_group_holdout": True,
        "incidents": incidents,
    }


def _healing_ok(rev: str = _REV) -> dict:
    cats = ("product_defect", "ambiguous_element", "stale_source", "wrong_negative_cause")
    runners = {}
    for r in ("playwright", "pytest-playwright"):
        runners[r] = {
            "real_browser": True,
            "simulated": False,
            "skipped": False,
            "browser_version": "chromium-130.0",
            "recoverable": [
                {
                    "case_id": f"{r}-rec-{i}",
                    "verified": i < 16,
                    "original_failed_preserved": True,
                    "rerun_digest": f"rr-{i}",
                    "neighbor_digest": f"nb-{i}",
                    "negative_control_digest": f"ng-{i}",
                    "source_digest": f"sr-{i}",
                }
                for i in range(20)
            ],
            "negatives": [
                {"case_id": f"{r}-neg-{i}", "category": cats[i % 4], "approved": False, "draft_created": False}
                for i in range(20)
            ],
        }
    return {
        "revision": rev,
        "pooled": False,
        "outbound_writes": 0,
        "draft_sink": "local_draft_sink",
        "original_failed_verdicts_preserved": True,
        "runners": runners,
    }


def _complete_manifest() -> dict:
    learning = _learning_ok()
    diagnosis = _diagnosis_ok()
    healing = _healing_ok()
    data = {
        "candidate_revision": _REV,
        "checkout": {"head_sha": _REV, "clean": True},
        "v741_ancestor_receipt": {
            "revision": _ANC_REV,
            "is_ancestor": True,
            "accepted": True,
            "digest": "a" * 64,
            "expires_at": _EXP,
        },
        "closures": [
            {"id": cid, "revision": _REV, "status": "passed", "accepted": True, "digest": f"{i:064x}", "expires_at": _EXP}
            for i, cid in enumerate(qr.REQUIRED_CLOSURES, start=1)
        ],
        "ci": {
            "bandit_medium_high": 0,
            "maintainability_violations": 0,
            "jobs": {
                os_name: {"status": "success", "revision": _REV, "skipped_count": 0, "open_findings": 0, "digest": "c" * 64, "expires_at": _EXP}
                for os_name in qr.REQUIRED_CI_OS
            },
        },
        "pilots": {"learning": learning, "diagnosis": diagnosis, "healing": healing},
    }
    pilot_digests = {
        "learning": qlp.evaluate_learning_pilot(learning).evidence_digest,
        "diagnosis": qdp.evaluate_diagnosis_pilot(diagnosis).evidence_digest,
        "healing": qhp.evaluate_healing_pilot(healing).evidence_digest,
    }
    bundle_digest = qr.compute_evidence_bundle_digest(data, pilot_digests)
    data["approvals"] = [
        {"role": "qa_lead", "approver": "alice", "approved": True, "evidence_digest": bundle_digest, "expires_at": _EXP},
        {"role": "service_owner", "approver": "bob", "approved": True, "evidence_digest": bundle_digest, "expires_at": _EXP},
    ]
    return data


def test_positive_complete_manifest_returns_deterministic_ready(tmp_path: Path) -> None:
    manifest = _complete_manifest()
    ev_file = tmp_path / "manifest.json"
    ev_file.write_text(json.dumps(manifest), encoding="utf-8")
    before = ev_file.read_bytes()
    r1 = qr.evaluate_readiness(ev_file, now_utc=_NOW)
    r2 = qr.evaluate_readiness(ev_file, now_utc=_NOW)
    assert ev_file.read_bytes() == before
    assert isinstance(r1, qr.ReadyForDistribution)
    assert r1.decision == "READY" and r1.accepted is True and r1.reasons == ()
    assert r1.evidence_digest == r2.evidence_digest
    assert r1.revision == _REV
    with pytest.raises(FrozenInstanceError):
        r1.accepted = False  # type: ignore[misc]
    as_dict = r1.to_dict()
    assert as_dict["checks"]["checkout"]["clean"] is True

    import hashlib

    assert qr._canonical_digest({"b": 1, "a": 2}) == qr._canonical_digest({"a": 2, "b": 1})
    assert qr._canonical_digest({"k": "\u00e9"}) == hashlib.sha256(b'{"k":"\\u00e9"}').hexdigest()
    assert qr._parse_utc(123) is None
    assert qr._parse_utc("   ") is None
    naive_dt = qr._parse_utc("2026-12-22T00:00:00")
    assert naive_dt is not None and naive_dt.tzinfo == timezone.utc
    offset_dt = qr._parse_utc("2026-12-22T00:00:00+02:00")
    assert offset_dt is not None and offset_dt.utcoffset() is not None
    assert offset_dt.utcoffset().total_seconds() == 7200

    base_pd = {"learning": "l", "diagnosis": "d", "healing": "h"}
    base_digest = qr.compute_evidence_bundle_digest(manifest, base_pd)
    for key, mutated_val in (
        ("candidate_revision", "9" * 40),
        ("v741_ancestor_receipt", {"revision": "8" * 40}),
        ("closures", []),
        ("ci", {"bandit_medium_high": 9}),
    ):
        alt = dict(manifest)
        alt[key] = mutated_val
        assert qr.compute_evidence_bundle_digest(alt, base_pd) != base_digest

    valid_rel = tmp_path / "pilot_ok.json"
    valid_rel.write_text("{}", encoding="utf-8")
    assert qr._resolve_pilot_input("pilot_ok.json", tmp_path) == str(valid_rel.resolve())
    assert qr._resolve_pilot_input("missing.json", tmp_path) is None
    assert qr._resolve_pilot_input(123, tmp_path) is None
    assert qr._resolve_pilot_input("   ", tmp_path) is None
    assert qr._resolve_pilot_input("pilot_ok.json", None) is None
    assert qr._resolve_pilot_input("../escape.json", tmp_path) is None


def test_negative_adverse_inputs_hold_or_deny() -> None:
    # 1. Missing, duplicate, expired, contradictory, wrong-revision receipts
    m1 = _complete_manifest()
    m1["closures"] = m1["closures"][:-1]
    m1["closures"].append(dict(m1["closures"][0]))
    m1["closures"][1]["expires_at"] = "2020-01-01T00:00:00Z"
    m1["closures"][2]["status"] = "passed"
    m1["closures"][2]["accepted"] = False
    m1["closures"][3]["revision"] = "9" * 40
    res1 = qr.evaluate_readiness(m1, now_utc=_NOW)
    assert res1.accepted is False and res1.decision == "DENY"
    for expected in (
        "missing_closure_receipt:TC-35",
        "duplicate_closure_receipt:TC-17",
        "expired_closure_receipt:TC-18",
        "contradictory_receipt:TC-19",
        "wrong_revision_receipt:TC-20",
    ):
        assert expected in res1.reasons

    # 2. Skipped job, open findings, Bandit & maintainability violations
    m2 = _complete_manifest()
    m2["ci"]["jobs"]["macos"]["status"] = "skipped"
    m2["ci"]["jobs"]["ubuntu"]["open_findings"] = 1
    m2["ci"]["bandit_medium_high"] = 3
    m2["ci"]["maintainability_violations"] = 2
    res2 = qr.evaluate_readiness(m2, now_utc=_NOW)
    assert res2.accepted is False and res2.decision == "DENY"
    for expected in (
        "ci_job_skipped:macos",
        "open_blocking_findings:ubuntu",
        "bandit_not_clean",
        "maintainability_not_clean",
    ):
        assert expected in res2.reasons

    # 3. Dirty checkout, synthetic pilot, missing/duplicate/same-person approvals -> HOLD
    m3 = _complete_manifest()
    m3["checkout"]["clean"] = False
    m3["pilots"]["learning"]["synthetic"] = True
    m3["approvals"][1]["approver"] = "alice"
    res3 = qr.evaluate_readiness(m3, now_utc=_NOW)
    assert res3.accepted is False and res3.decision == "HOLD"
    for expected in ("dirty_checkout", "pilot_not_accepted:learning", "same_person_approval"):
        assert expected in res3.reasons


def test_boundary_path_traversal_wrong_ancestor_and_digest_tamper(tmp_path: Path) -> None:
    m = _complete_manifest()
    m["v741_ancestor_receipt"]["is_ancestor"] = False
    m["pilots"]["diagnosis"] = "../escape.json"
    m["approvals"][0]["evidence_digest"] = "0" * 64
    ev_file = tmp_path / "manifest.json"
    ev_file.write_text(json.dumps(m), encoding="utf-8")
    res = qr.evaluate_readiness(ev_file, now_utc=_NOW)
    assert res.accepted is False
    assert "invalid_v741_ancestor" in res.reasons
    assert "missing_pilot:diagnosis" in res.reasons
    assert "approval_digest_mismatch:qa_lead" in res.reasons


def test_cli_exit_codes_for_ready_hold_deny_and_invalid(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ready_file = tmp_path / "ready.json"
    ready_file.write_text(json.dumps(_complete_manifest()), encoding="utf-8")
    assert qr.main(["--evidence", str(ready_file), "--require-ready", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "READY"

    hold_m = _complete_manifest()
    hold_m["checkout"]["clean"] = False
    hold_file = tmp_path / "hold.json"
    hold_file.write_text(json.dumps(hold_m), encoding="utf-8")
    assert qr.main(["--evidence", str(hold_file), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "HOLD"
    assert qr.main(["--evidence", str(hold_file), "--require-ready"]) == 1
    assert "HOLD" in capsys.readouterr().out

    deny_m = _complete_manifest()
    deny_m["ci"]["bandit_medium_high"] = 1
    deny_file = tmp_path / "deny.json"
    deny_file.write_text(json.dumps(deny_m), encoding="utf-8")
    assert qr.main(["--evidence", str(deny_file), "--require-ready"]) == 3
    assert "DENY" in capsys.readouterr().out

    missing = tmp_path / "missing.json"
    assert qr.main(["--evidence", str(missing), "--json"]) == 2
    assert any(r.startswith("invalid_manifest:") for r in json.loads(capsys.readouterr().out)["reasons"])


def test_w0_05_blocks_false_ready_on_failures_and_fake_git_ancestor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Negative & Boundary: qa_view never returns READY when failed/blocked > 0; qa_readiness checks real git ancestry."""
    import subprocess
    from tools.orchestration import qa_view as qv

    # 1. qa_view._finalize_readiness with failed=1 and empty triage must NOT return READY
    r_fail = qv._finalize_readiness(
        {},
        {"passed": 1, "failed": 1, "skipped": 0, "blocked": 0},
        {"category_unknown": 0, "timing_missing": 0},
        0,
        False,
    )
    assert r_fail["state"] == "HOLD"
    assert r_fail["failed"] == 1

    r_blocked = qv._finalize_readiness(
        {},
        {"passed": 1, "failed": 0, "skipped": 0, "blocked": 1},
        {"category_unknown": 0, "timing_missing": 0},
        0,
        False,
    )
    assert r_blocked["state"] == "HOLD"
    assert r_blocked["blocked"] == 1

    r_incomplete = qv._finalize_readiness(
        {},
        {"passed": 1, "failed": 0, "skipped": 0, "blocked": 0},
        {"category_unknown": 0, "timing_missing": 0},
        1,
        False,
    )
    assert r_incomplete["state"] == "HOLD"

    r_unknown = qv._finalize_readiness(
        {},
        {"passed": 1, "failed": 0, "skipped": 0, "blocked": 0},
        {"category_unknown": 1, "timing_missing": 0},
        0,
        False,
    )
    assert r_unknown["state"] == "HOLD"

    r_clean = qv._finalize_readiness(
        {},
        {"passed": 2, "failed": 0, "skipped": 0, "blocked": 0},
        {"category_unknown": 0, "timing_missing": 0},
        0,
        False,
    )
    assert r_clean["state"] == "READY"

    # 2. qa_readiness verifies v741 ancestor via real git merge-base --is-ancestor when repo_root is provided
    repo = tmp_path / "git_repo"
    repo.mkdir()
    git_env = {
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }
    import os
    env = {**os.environ, **git_env}
    subprocess.run(["git", "init"], cwd=str(repo), check=True, capture_output=True)
    (repo / "f.txt").write_text("one\n", encoding="utf-8")
    subprocess.run(["git", "add", "f.txt"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "c1"], cwd=str(repo), check=True, capture_output=True, env=env)
    anc_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(repo), text=True).strip()

    (repo / "f.txt").write_text("two\n", encoding="utf-8")
    subprocess.run(["git", "add", "f.txt"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "c2"], cwd=str(repo), check=True, capture_output=True, env=env)
    cand_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(repo), text=True).strip()

    def _build_git_manifest(candidate: str, ancestor: str) -> dict[str, Any]:
        m = _complete_manifest()
        m["candidate_revision"] = candidate
        m["checkout"] = {"head_sha": candidate, "clean": True}
        m["v741_ancestor_receipt"]["revision"] = ancestor
        for c in m["closures"]:
            c["revision"] = candidate
        for job in m["ci"]["jobs"].values():
            job["revision"] = candidate
        for p in m["pilots"].values():
            p["revision"] = candidate
        pilot_digests = {
            "learning": qlp.evaluate_learning_pilot(m["pilots"]["learning"]).evidence_digest,
            "diagnosis": qdp.evaluate_diagnosis_pilot(m["pilots"]["diagnosis"]).evidence_digest,
            "healing": qhp.evaluate_healing_pilot(m["pilots"]["healing"]).evidence_digest,
        }
        digest = qr.compute_evidence_bundle_digest(m, pilot_digests)
        for appr in m["approvals"]:
            appr["evidence_digest"] = digest
        return m

    fake_res = qr.evaluate_readiness(_build_git_manifest(cand_sha, "f" * 40), repo_root=repo, now_utc=_NOW)
    assert fake_res.accepted is False
    assert fake_res.decision == "DENY"
    assert fake_res.checks is not None and fake_res.checks["checkout"]["v741_ancestor_ok"] is False
    assert "v741_ancestor_not_verified_in_git" in fake_res.reasons

    real_res = qr.evaluate_readiness(_build_git_manifest(cand_sha, anc_sha), repo_root=repo, now_utc=_NOW)
    assert real_res.accepted is True
    assert real_res.decision == "READY"
    assert real_res.checks is not None and real_res.checks["checkout"]["v741_ancestor_ok"] is True

    # Reversed ancestry (cand_sha is not an ancestor of anc_sha) must be DENIED
    rev_res = qr.evaluate_readiness(_build_git_manifest(anc_sha, cand_sha), repo_root=repo, now_utc=_NOW)
    assert rev_res.accepted is False
    assert "v741_ancestor_not_verified_in_git" in rev_res.reasons

    # Git invocation OSError must fail closed with DENY
    def _boom(*args: Any, **kwargs: Any) -> Any:
        raise OSError("git unavailable")

    monkeypatch.setattr(qr.subprocess, "run", _boom)
    os_err_res = qr.evaluate_readiness(_build_git_manifest(cand_sha, anc_sha), repo_root=repo, now_utc=_NOW)
    assert os_err_res.accepted is False
    assert os_err_res.decision == "DENY"
    assert os_err_res.checks is not None and os_err_res.checks["checkout"]["v741_ancestor_ok"] is False
    assert "v741_ancestor_not_verified_in_git" in os_err_res.reasons


def test_standalone_script_bootstraps_repo_root_and_prints_help(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import importlib
    import runpy
    import sys

    script_path = Path(__file__).resolve().parents[2] / "tools" / "report" / "qa_readiness.py"
    repo_root = str(script_path.parents[2])
    cleaned_path = [p for p in sys.path if p != repo_root]

    # Reload via import system (compatible with shadow-loader mutation testing).
    monkeypatch.setattr(sys, "path", list(cleaned_path))
    importlib.reload(qr)
    assert sys.path[0] == repo_root

    # Reloading when repo_root is already present must not insert a duplicate.
    monkeypatch.setattr(sys, "path", ["sentinel", repo_root])
    importlib.reload(qr)
    assert sys.path == ["sentinel", repo_root]

    # Executing directly as __main__ without repo_root on sys.path prints --help cleanly.
    monkeypatch.setattr(sys, "path", list(cleaned_path))
    monkeypatch.setattr(sys, "argv", [str(script_path), "--help"])
    with pytest.raises(SystemExit) as exc_info:
        runpy.run_path(str(script_path), run_name="__main__")
    assert exc_info.value.code == 0
    assert sys.path[0] == repo_root
    assert "--evidence" in capsys.readouterr().out


def _passing_scorecard() -> dict[str, Any]:
    return {
        "projects": 3,
        "users": 5,
        "paired_tasks": 30,
        "median_savings_pct": 28.5,
        "independent_completion_pct": 93.0,
        "first_verified_10m_users": 4,
        "voluntary_repeat_pct": 65.0,
        "safety_violations": 0,
        "quality_regression": False,
        "owners_assigned": True,
        "platforms_verified": True,
        "unexplained_attrition": 0,
        "complete_pilots": 1,
        "route_comparison": {
            "core_only": {"median_min": 20.0},
            "studio_offline": {"median_min": 14.3},
            "optional_assisted": {"median_min": 12.0},
        },
    }


def test_m55_positive_adoption_decision_and_supplement_preserve_base_keys(tmp_path: Path) -> None:
    """M55 positive: passing R99 scorecard continues Studio; supplement attaches without mutating closures."""
    from dataclasses import FrozenInstanceError
    from tools.report import qa_readiness_finalize as qrf

    dflt = qr.AdoptionDecision("c", "e", "hold", False)
    assert dflt.recommendation == "HOLD"
    assert dflt.supplement_version == 1
    assert dflt.median_savings_pct is None
    assert dflt.independent_completion_pct == 0.0
    assert dflt.voluntary_repeat_pct == 0.0

    dec = qr.evaluate_adoption_decision(
        _passing_scorecard(), candidate_sha="sha-55", evidence_digest="e" * 64
    )
    assert isinstance(dec, qr.AdoptionDecision)
    with pytest.raises(FrozenInstanceError):
        dec.continue_studio = False  # type: ignore[misc]
    assert dec.status == "continue"
    assert dec.continue_studio is True
    assert dec.recommendation == "CONTINUE_STUDIO"
    assert dec.supplement_version == 1
    assert dec.median_savings_pct == 28.5
    assert dec.independent_completion_pct == 93.0
    assert dec.voluntary_repeat_pct == 65.0
    assert dec.hold_reasons == ()
    assert set(dec.route_comparison.keys()) == {"core_only", "studio_offline", "optional_assisted"}

    base = _complete_manifest()
    mpath = tmp_path / "readiness_m55.json"
    mpath.write_text(json.dumps(base), encoding="utf-8")
    before_closures = base["closures"]

    rc_dry, dry_out = qrf.attach_adoption_supplement(
        mpath, scorecard=_passing_scorecard(), candidate_sha="sha-55", evidence_digest="e" * 64, dry_run=True
    )
    assert rc_dry == 0 and dry_out["updated"] is False
    assert "adoption_supplement" not in json.loads(mpath.read_text(encoding="utf-8"))

    rc_ok, out = qrf.attach_adoption_supplement(
        mpath, scorecard=_passing_scorecard(), candidate_sha="sha-55", evidence_digest="e" * 64
    )
    assert rc_ok == 0 and out["updated"] is True
    saved = json.loads(mpath.read_text(encoding="utf-8"))
    assert saved["closures"] == before_closures
    assert saved["adoption_supplement"]["version"] == 1
    assert saved["adoption_supplement"]["recommendation"] == "CONTINUE_STUDIO"


def test_m55_negative_safety_violation_narrow_and_freeze_recommendations() -> None:
    """M55 negative: safety violation suspends; 10-25% narrows/reruns; <10% x2 freezes Studio & keeps CLI."""
    sc_safe = _passing_scorecard()
    sc_safe["safety_violations"] = 1
    r_safe = qr.evaluate_adoption_decision(sc_safe, candidate_sha="s", evidence_digest="f" * 64)
    assert r_safe.continue_studio is False
    assert r_safe.status == "suspend"
    assert r_safe.recommendation == "SUSPEND_CAPABILITY"
    assert "safety_violation_detected" in r_safe.hold_reasons

    sc_narrow = _passing_scorecard()
    sc_narrow["median_savings_pct"] = 18.0
    r_narrow = qr.evaluate_adoption_decision(sc_narrow, candidate_sha="s", evidence_digest="f" * 64)
    assert r_narrow.continue_studio is False
    assert r_narrow.status == "hold"
    assert r_narrow.recommendation == "NARROW_AND_RERUN_PILOT"
    assert "savings_below_threshold" in r_narrow.hold_reasons

    sc_freeze = _passing_scorecard()
    sc_freeze["median_savings_pct"] = 6.0
    sc_freeze["complete_pilots"] = 2
    r_freeze = qr.evaluate_adoption_decision(sc_freeze, candidate_sha="s", evidence_digest="f" * 64)
    assert r_freeze.continue_studio is False
    assert r_freeze.status == "hold"
    assert r_freeze.recommendation == "FREEZE_STUDIO_KEEP_CLI"

    # Unverified base readiness blocks continue_studio
    not_ready = qr.ReadyForDistribution("r", "d", False, "HOLD", ("missing_ci_job:macos",))
    r_base = qr.evaluate_adoption_decision(
        _passing_scorecard(), candidate_sha="s", evidence_digest="f" * 64, base_readiness=not_ready
    )
    assert r_base.continue_studio is False
    assert r_base.recommendation == "HOLD"
    assert "base_readiness_not_ready" in r_base.hold_reasons


def test_m55_boundary_missing_owners_attrition_platforms_and_empty_scorecard() -> None:
    """M55 boundary: empty scorecard, missing owners, attrition, and unverified platforms hold."""
    empty = qr.evaluate_adoption_decision({}, candidate_sha="s", evidence_digest="0" * 64)
    assert empty.continue_studio is False
    assert empty.status == "hold"
    assert empty.recommendation == "HOLD"
    assert empty.median_savings_pct is None
    for code in (
        "insufficient_projects",
        "insufficient_users",
        "insufficient_paired_tasks",
        "missing_owners",
        "unverified_platforms",
    ):
        assert code in empty.hold_reasons

    sc_attr = _passing_scorecard()
    sc_attr["unexplained_attrition"] = 1
    sc_attr["quality_regression"] = True
    sc_attr["first_verified_10m_users"] = 3
    sc_attr["voluntary_repeat_pct"] = 50.0
    sc_attr["independent_completion_pct"] = 85.0
    rep = qr.evaluate_adoption_decision(sc_attr, candidate_sha="s", evidence_digest="1" * 64)
    assert rep.continue_studio is False
    for code in (
        "unexplained_attrition",
        "quality_regression_detected",
        "onboarding_below_threshold",
        "repeat_use_below_threshold",
        "completion_below_threshold",
    ):
        assert code in rep.hold_reasons


def test_m55_resilience_attach_supplement_rejects_missing_or_corrupt_manifest(tmp_path: Path) -> None:
    """M55 resilience: missing or malformed manifest returns exit code 2 without crashing."""
    from tools.report import qa_readiness_finalize as qrf

    rc_miss, pay_miss = qrf.attach_adoption_supplement(
        tmp_path / "missing.json", scorecard={}, candidate_sha="s", evidence_digest="0" * 64
    )
    assert rc_miss == 2 and pay_miss["decision"] == "INVALID"

    bad_file = tmp_path / "bad.json"
    bad_file.write_text("[]", encoding="utf-8")
    rc_bad, pay_bad = qrf.attach_adoption_supplement(
        bad_file, scorecard={}, candidate_sha="s", evidence_digest="0" * 64
    )
    assert rc_bad == 2 and pay_bad["decision"] == "INVALID"
