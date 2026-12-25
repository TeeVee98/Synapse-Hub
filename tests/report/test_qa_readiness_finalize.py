# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario tests for M23P/M23Q pilot templates and readiness finalization helper."""
from __future__ import annotations

from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import runpy
import sys

import pytest

from tools.report import qa_diagnosis_pilot as qdp
from tools.report import qa_learning_pilot as qlp
from tools.report import qa_readiness as qr
from tools.report import qa_readiness_finalize as qrf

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
    for runner in ("playwright", "pytest-playwright"):
        runners[runner] = {
            "real_browser": True,
            "simulated": False,
            "skipped": False,
            "browser_version": "chromium-159.0",
            "recoverable": [
                {
                    "case_id": f"{runner}-rec-{i}",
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
                {"case_id": f"{runner}-neg-{i}", "category": cats[i % 4], "approved": False, "draft_created": False}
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


def _write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return path


def _seed_hold_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "readiness"
    _write_json(ws / "healing.json", _healing_ok())
    manifest = {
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
                os_name: {
                    "status": "success",
                    "revision": _REV,
                    "skipped_count": 0,
                    "open_findings": 0,
                    "digest": "c" * 64,
                    "expires_at": _EXP,
                }
                for os_name in qr.REQUIRED_CI_OS
            },
        },
        "pilots": {
            "learning": {"revision": _REV, "data_origin": "pending_real_project_history", "synthetic": False, "windows": []},
            "diagnosis": {"revision": _REV, "data_origin": "pending_real_project_incidents", "synthetic": False, "incidents": []},
            "healing": "healing.json",
        },
        "approvals": [],
    }
    return _write_json(ws / "manifest.json", manifest)


def test_positive_init_templates_and_finalize_hold_to_ready(tmp_path: Path) -> None:
    manifest_path = _seed_hold_workspace(tmp_path)
    ws = manifest_path.parent

    # Init templates must stay strictly unaccepted and stamped with candidate revision.
    rc_init, out_init = qrf.finalize_readiness_manifest(manifest_path, init_templates=True, now_utc=_NOW)
    assert rc_init == 0
    assert out_init["decision"] == "HOLD"
    assert out_init["manifest_updated"] is False
    assert len(out_init["templates_written"]) == 2
    learn_tpl = json.loads((ws / "learning.template.json").read_text(encoding="utf-8"))
    diag_tpl = json.loads((ws / "diagnosis.template.json").read_text(encoding="utf-8"))
    assert learn_tpl["revision"] == _REV
    assert diag_tpl["revision"] == _REV
    assert learn_tpl["consented"] is False
    assert diag_tpl["consented"] is False
    assert qlp.evaluate_learning_pilot(learn_tpl).accepted is False
    assert qdp.evaluate_diagnosis_pilot(diag_tpl).accepted is False

    # Stage accepted pilots from outside manifest dir and stamp 2 distinct approvers.
    ext = tmp_path / "external"
    learn_src = _write_json(ext / "real_learning.json", _learning_ok())
    diag_src = _write_json(ext / "real_diagnosis.json", _diagnosis_ok())
    rc, out = qrf.finalize_readiness_manifest(
        manifest_path,
        learning_path=str(learn_src),
        diagnosis_path=str(diag_src),
        qa_lead="Alice QA",
        service_owner="Bob Owner",
        ttl_days=30,
        now_utc=_NOW,
    )
    assert rc == 0
    assert out["decision"] == "READY"
    assert out["accepted"] is True
    assert out["reasons"] == []
    assert out["manifest_updated"] is True
    assert (ws / "learning.json").is_file()
    assert (ws / "diagnosis.json").is_file()

    # Check UTF-8 No BOM LF encoding and exact agreement with read-only evaluator.
    raw = manifest_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" not in raw
    saved = json.loads(raw.decode("utf-8"))
    assert saved["pilots"]["learning"] == "learning.json"
    assert saved["pilots"]["diagnosis"] == "diagnosis.json"
    assert saved["approvals"][0]["role"] == "qa_lead"
    assert saved["approvals"][0]["expires_at"] == "2027-01-21T12:00:00Z"
    assert saved["approvals"][1]["role"] == "service_owner"
    verified = qr.evaluate_readiness(manifest_path, now_utc=_NOW)
    assert verified.accepted is True
    assert verified.decision == "READY"
    assert verified.evidence_digest == out["evidence_digest"]


def test_negative_rejects_unaccepted_pilots_same_person_and_corrupt_files(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    manifest_path = _seed_hold_workspace(tmp_path)
    original_bytes = manifest_path.read_bytes()

    # Same approver for both roles fails closed without mutating manifest.
    assert qrf.main(["--manifest", str(manifest_path), "--qa-lead", "Alice", "--service-owner", " alice ", "--json"]) == 2
    err_same = json.loads(capsys.readouterr().out)
    assert err_same["error"] == "invalid_input:same_person_approval"
    assert manifest_path.read_bytes() == original_bytes

    # Empty approver identities fail closed.
    assert qrf.main(["--manifest", str(manifest_path), "--qa-lead", "   ", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "invalid_input:qa_lead"
    assert qrf.main(["--manifest", str(manifest_path), "--service-owner", "", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "invalid_input:service_owner"

    # Synthetic pilot stays HOLD -> exit 1 under --require-ready.
    syn_learn = _learning_ok()
    syn_learn["synthetic"] = True
    syn_file = _write_json(tmp_path / "syn_learning.json", syn_learn)
    assert qrf.main(["--manifest", str(manifest_path), "--learning", str(syn_file), "--require-ready", "--json"]) == 1
    syn_out = json.loads(capsys.readouterr().out)
    assert syn_out["decision"] == "HOLD"
    assert "pilot_not_accepted:learning" in syn_out["reasons"]

    # Missing/corrupt manifest and non-object pilot JSON return exit 2.
    assert qrf.main(["--manifest", str(tmp_path / "missing.json"), "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"].startswith("invalid_manifest:")
    bad_pilot = tmp_path / "bad_pilot.json"
    bad_pilot.write_text("[]\n", encoding="utf-8")
    assert qrf.main(["--manifest", str(manifest_path), "--diagnosis", str(bad_pilot), "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"].startswith("invalid_pilot:")

    # DENY manifest exits 3 under --require-ready.
    deny_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    deny_data["ci"]["bandit_medium_high"] = 2
    deny_path = _write_json(tmp_path / "deny" / "manifest.json", deny_data)
    assert qrf.main(["--manifest", str(deny_path), "--require-ready"]) == 3
    assert "DENY" in capsys.readouterr().out


def test_boundary_dry_run_ttl_preserve_files_and_partial_approval_merge(tmp_path: Path) -> None:
    manifest_path = _seed_hold_workspace(tmp_path)
    ws = manifest_path.parent
    original_bytes = manifest_path.read_bytes()

    # Invalid TTL bounds fail closed.
    rc_low, err_low = qrf.finalize_readiness_manifest(manifest_path, ttl_days=0)
    rc_high, err_high = qrf.finalize_readiness_manifest(manifest_path, ttl_days=91)
    assert rc_low == 2 and err_low["error"] == "invalid_input:ttl_days"
    assert rc_high == 2 and err_high["error"] == "invalid_input:ttl_days"

    # Existing real learning.json / diagnosis.json must never be overwritten by --init-templates.
    learn_file = _write_json(ws / "learning.json", _learning_ok())
    diag_file = _write_json(ws / "diagnosis.json", _diagnosis_ok())
    learn_before = learn_file.read_bytes()
    diag_before = diag_file.read_bytes()

    # --dry-run must not write templates or mutate manifest.
    ext_learn = _write_json(tmp_path / "ext_l.json", _learning_ok())
    ext_diag = _write_json(tmp_path / "ext_d.json", _diagnosis_ok())
    rc_dry, out_dry = qrf.finalize_readiness_manifest(
        manifest_path,
        init_templates=True,
        learning_path=str(ext_learn),
        diagnosis_path=str(ext_diag),
        qa_lead="Alice",
        service_owner="Bob",
        dry_run=True,
        now_utc=_NOW,
    )
    assert rc_dry == 0
    assert out_dry["decision"] == "READY"
    assert out_dry["dry_run"] is True
    assert out_dry["manifest_updated"] is False
    assert manifest_path.read_bytes() == original_bytes
    assert not (ws / "learning.template.json").exists()
    assert not (ws / "diagnosis.template.json").exists()
    assert learn_file.read_bytes() == learn_before
    assert diag_file.read_bytes() == diag_before

    # Real template init leaves learning.json and diagnosis.json untouched.
    qrf.finalize_readiness_manifest(manifest_path, init_templates=True, now_utc=_NOW)
    assert learn_file.read_bytes() == learn_before
    assert diag_file.read_bytes() == diag_before

    # Stage pilots + one approval role, then add the second role; first role must be preserved.
    rc1, out1 = qrf.finalize_readiness_manifest(
        manifest_path,
        learning_path=str(learn_file),
        diagnosis_path=str(diag_file),
        qa_lead="Alice",
        now_utc=_NOW,
    )
    assert rc1 == 0 and out1["decision"] == "HOLD"
    assert out1["reasons"] == ["missing_approval:service_owner"]

    # Adding same person as qa_lead via second role fails closed.
    rc_dup, err_dup = qrf.finalize_readiness_manifest(manifest_path, service_owner="alice", now_utc=_NOW)
    assert rc_dup == 2 and err_dup["error"] == "invalid_input:same_person_approval"

    rc2, out2 = qrf.finalize_readiness_manifest(manifest_path, service_owner="Bob", now_utc=_NOW)
    assert rc2 == 0 and out2["decision"] == "READY"
    assert out2["evidence_digest"] == out_dry["evidence_digest"]
    saved = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert [a["approver"] for a in saved["approvals"]] == ["Alice", "Bob"]


def test_standalone_script_bootstraps_repo_root_and_prints_help(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script_path = Path(__file__).resolve().parents[2] / "tools" / "report" / "qa_readiness_finalize.py"
    repo_root = str(script_path.parents[2])
    cleaned_path = [p for p in sys.path if p != repo_root]

    monkeypatch.setattr(sys, "path", list(cleaned_path))
    importlib.reload(qrf)
    assert sys.path[0] == repo_root

    monkeypatch.setattr(sys, "path", ["sentinel", repo_root])
    importlib.reload(qrf)
    assert sys.path == ["sentinel", repo_root]

    monkeypatch.setattr(sys, "path", list(cleaned_path))
    monkeypatch.setattr(sys, "argv", [str(script_path), "--help"])
    with pytest.raises(SystemExit) as exc_info:
        runpy.run_path(str(script_path), run_name="__main__")
    assert exc_info.value.code == 0
    assert sys.path[0] == repo_root
    assert "--init-templates" in capsys.readouterr().out


def test_m59_rollback_drill_and_manifest_supplement(tmp_path: Path) -> None:
    from dataclasses import FrozenInstanceError
    from tools.orchestration.qa_policy import evaluate_rollback_drill

    sha = "e" * 40
    ok_drill = {
        "candidate_sha": sha,
        "recovery_minutes": 18,
        "kill_switches_verified": ["ai", "external_connectors", "knowledge_sharing", "new_ranking"],
        "manual_qa_isolated": True,
        "data_mismatches": 0,
        "evidence_hashes_intact": True,
        "incident_owner": "oncall-qa",
        "support_route": "#synapse-ops",
        "observation_window_hours": 48,
    }
    res = evaluate_rollback_drill(ok_drill, candidate_sha=sha)
    assert res.status == "passed"
    assert res.recovery_minutes == 18
    assert res.hold_reasons == ()
    with pytest.raises(FrozenInstanceError):
        res.status = "hold"  # type: ignore[misc]

    # Negative: recovery > 30, missing kill-switch, blocked manual QA, data mismatch, missing owner/window
    bad = evaluate_rollback_drill(
        {
            "candidate_sha": "f" * 40,
            "recovery_minutes": 45,
            "kill_switches_verified": ["ai"],
            "manual_qa_isolated": False,
            "data_mismatches": 2,
            "evidence_hashes_intact": False,
            "incident_owner": "",
            "support_route": "",
            "observation_window_hours": 12,
        },
        candidate_sha=sha,
    )
    assert bad.status == "hold"
    for r in (
        "candidate_sha_mismatch",
        "missing_kill_switch:external_connectors",
        "manual_qa_not_isolated",
        "recovery_exceeded_limit",
        "data_mismatch_detected",
        "evidence_hashes_unverified",
        "missing_incident_owner",
        "missing_support_route",
        "observation_window_too_short",
    ):
        assert r in bad.hold_reasons

    # Manifest attach preserves existing closure keys and supports dry_run
    manifest = tmp_path / "readiness.json"
    manifest.write_text(json.dumps({"existing_key": "keep_me"}), encoding="utf-8")
    rc_dry, p_dry = qrf.attach_rollback_drill_supplement(manifest, drill=ok_drill, candidate_sha=sha, dry_run=True)
    assert rc_dry == 0 and p_dry["updated"] is False
    assert "rollback_drill_supplement" not in json.loads(manifest.read_text(encoding="utf-8"))

    rc_ok, p_ok = qrf.attach_rollback_drill_supplement(manifest, drill=ok_drill, candidate_sha=sha, dry_run=False)
    assert rc_ok == 0 and p_ok["updated"] is True
    saved = json.loads(manifest.read_text(encoding="utf-8"))
    assert saved["existing_key"] == "keep_me"
    assert saved["rollback_drill_supplement"]["status"] == "passed"

    rc_bad, p_bad = qrf.attach_rollback_drill_supplement(tmp_path / "missing.json", drill=ok_drill, candidate_sha=sha)
    assert rc_bad == 2 and "invalid_manifest" in p_bad["error"]
