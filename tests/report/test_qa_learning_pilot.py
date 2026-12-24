# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-32 (M23P): 4-scenario tests for real-history adaptive learning pilot validator."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path

import pytest

from tools.report import qa_learning_pilot as qlp


def _valid_manifest() -> dict:
    return {
        "revision": "a" * 40,
        "data_origin": "real_project",
        "synthetic": False,
        "consented": True,
        "deidentified": True,
        "cohorts_validated": True,
        "splits_disjoint": True,
        "rules_comparator_digest": "b" * 64,
        "train_builds": ["b1", "b2"],
        "val_builds": ["b3", "b4", "b5"],
        "train_revisions": ["r1", "r2"],
        "val_revisions": ["r3", "r4", "r5"],
        "training_labels": 520,
        "training_positives": 55,
        "exclusions": {"retries": 14, "missing_identity": 2},
        "windows": [
            {
                "window_id": "w1",
                "verifiable": True,
                "denominator": 120,
                "positives": 12,
                "dropped_tests": 0,
                "model_recall_at_20": 0.55,
                "rules_recall_at_20": 0.48,
                "model_brier": 0.14,
                "rules_brier": 0.16,
            },
            {
                "window_id": "w2",
                "verifiable": True,
                "denominator": 110,
                "positives": 10,
                "dropped_tests": 0,
                "model_recall_at_20": 0.50,
                "rules_recall_at_20": 0.45,
                "model_brier": 0.15,
                "rules_brier": 0.15,
            },
            {
                "window_id": "w3",
                "verifiable": True,
                "denominator": 130,
                "positives": 15,
                "dropped_tests": 0,
                "model_recall_at_20": 0.62,
                "rules_recall_at_20": 0.50,
                "model_brier": 0.12,
                "rules_brier": 0.14,
            },
        ],
    }


def test_positive_valid_real_history_pilot_accepts_and_is_frozen(tmp_path: Path) -> None:
    manifest = _valid_manifest()
    res = qlp.evaluate_learning_pilot(manifest)
    assert isinstance(res, qlp.LearningPilot)
    assert res.accepted is True
    assert res.mode == "active_eligible"
    assert res.decision == "ALLOW"
    assert res.reasons == ()
    assert len(res.evidence_digest) == 64
    assert len(res.window_summaries) == 3
    assert res.window_summaries[0]["recall_lift_at_20"] == 0.07
    assert res.exclusions == {"retries": 14, "missing_identity": 2}
    res2 = qlp.evaluate_learning_pilot(manifest)
    assert res.evidence_digest == res2.evidence_digest
    with pytest.raises(FrozenInstanceError):
        res.accepted = False  # type: ignore[misc]
    assert res.to_dict()["decision"] == "ALLOW"


def test_negative_rejects_synthetic_overlap_low_lift_worse_brier_and_drops() -> None:
    syn = _valid_manifest()
    syn["synthetic"] = True
    syn_res = qlp.evaluate_learning_pilot(syn)
    assert syn_res.accepted is False and syn_res.mode == "shadow" and syn_res.decision == "HOLD"
    assert "synthetic_or_unverified_origin" in syn_res.reasons

    unconsented = _valid_manifest()
    unconsented["data_origin"] = "synthetic"
    unconsented["consented"] = False
    unconsented["deidentified"] = False
    unconsented["cohorts_validated"] = False
    unconsented["splits_disjoint"] = False
    unconsented["rules_comparator_digest"] = ""
    u_res = qlp.evaluate_learning_pilot(unconsented)
    for expected in (
        "synthetic_or_unverified_origin",
        "consent_missing",
        "deidentification_missing",
        "cohorts_not_validated",
        "splits_not_validated",
        "missing_rules_comparator_digest",
    ):
        assert expected in u_res.reasons

    overlap = _valid_manifest()
    overlap["val_builds"] = ["b2", "b3"]
    assert "split_overlap_detected" in qlp.evaluate_learning_pilot(overlap).reasons

    rev_ov = _valid_manifest()
    rev_ov["val_revisions"] = ["r1", "r4"]
    assert "split_overlap_detected" in qlp.evaluate_learning_pilot(rev_ov).reasons

    bad_win = _valid_manifest()
    bad_win["windows"][0]["model_recall_at_20"] = 0.52
    bad_win["windows"][0]["rules_recall_at_20"] = 0.48
    bad_win["windows"][1]["model_brier"] = 0.17
    bad_win["windows"][2]["dropped_tests"] = 1
    bw_res = qlp.evaluate_learning_pilot(bad_win)
    assert bw_res.accepted is False and bw_res.mode == "shadow"
    assert "recall_lift_below_target:w1" in bw_res.reasons
    assert "brier_worse_than_rules:w2" in bw_res.reasons
    assert "dropped_tests:w3" in bw_res.reasons


def test_boundary_thresholds_empty_denominator_and_unverifiable_window() -> None:
    insuff = _valid_manifest()
    insuff["revision"] = ""
    insuff["training_labels"] = 499
    insuff["training_positives"] = 49
    insuff["windows"] = insuff["windows"][:2]
    i_res = qlp.evaluate_learning_pilot(insuff)
    for expected in (
        "missing_revision",
        "insufficient_training_labels",
        "insufficient_training_positives",
        "insufficient_future_windows",
    ):
        assert expected in i_res.reasons

    edge = _valid_manifest()
    edge["windows"][0]["denominator"] = 0
    edge["windows"][0]["positives"] = 0
    edge["windows"][1]["verifiable"] = False
    edge["windows"][1]["positives"] = 9
    edge["windows"][2]["model_recall_at_20"] = None
    edge["windows"][2]["model_brier"] = 1.5
    edge["windows"].append("bad-entry")
    e_res = qlp.evaluate_learning_pilot(edge)
    assert "empty_denominator:w1" in e_res.reasons
    assert "insufficient_window_positives:w1" in e_res.reasons
    assert "unverifiable_window:w2" in e_res.reasons
    assert "insufficient_window_positives:w2" in e_res.reasons
    assert "missing_recall_metrics:w3" in e_res.reasons
    assert "missing_brier_metrics:w3" in e_res.reasons
    assert "invalid_window_entry:3" in e_res.reasons


def test_cli_flags_and_invalid_manifest(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good_file = tmp_path / "learning.json"
    good_file.write_text(json.dumps(_valid_manifest()), encoding="utf-8")
    assert qlp.main(["--manifest", str(good_file), "--json", "--require-accepted"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["accepted"] is True and payload["decision"] == "ALLOW"

    hold_data = _valid_manifest()
    hold_data["synthetic"] = True
    hold_file = tmp_path / "hold.json"
    hold_file.write_text(json.dumps(hold_data), encoding="utf-8")
    assert qlp.main(["--manifest", str(hold_file), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "HOLD"
    assert qlp.main(["--manifest", str(hold_file), "--require-accepted"]) == 1
    assert "HOLD" in capsys.readouterr().out

    missing = tmp_path / "missing.json"
    assert qlp.main(["--manifest", str(missing), "--json"]) == 2
    err_payload = json.loads(capsys.readouterr().out)
    assert err_payload["accepted"] is False
    assert any(r.startswith("invalid_manifest:") for r in err_payload["reasons"])


def test_w2_07b_empty_splits_and_negative_or_invalid_exclusions() -> None:
    """W2-07b (RC-027 learning): positive, negative, boundary, resilience checks for empty splits and exclusions."""
    # Positive: valid manifest with non-empty splits and non-negative exclusions stays ALLOW
    ok_res = qlp.evaluate_learning_pilot(_valid_manifest())
    assert ok_res.accepted is True and ok_res.mode == "active_eligible"

    # Negative: empty train/val builds or revisions with splits_disjoint=True fail closed
    for field in ("train_builds", "val_builds", "train_revisions", "val_revisions"):
        empty_sp = _valid_manifest()
        empty_sp[field] = []
        res_sp = qlp.evaluate_learning_pilot(empty_sp)
        assert res_sp.accepted is False and res_sp.decision == "HOLD"
        assert "empty_split_provenance" in res_sp.reasons

    # Negative: negative exclusion count fails closed
    neg_excl = _valid_manifest()
    neg_excl["exclusions"] = {"negative_hack": -5}
    res_neg = qlp.evaluate_learning_pilot(neg_excl)
    assert res_neg.accepted is False and res_neg.decision == "HOLD"
    assert "invalid_exclusion_count:negative_hack" in res_neg.reasons

    # Boundary: zero exclusion allowed; bool, non-dict, NaN/Inf fail closed
    zero_excl = _valid_manifest()
    zero_excl["exclusions"] = {"retries": 0}
    assert qlp.evaluate_learning_pilot(zero_excl).accepted is True

    bool_excl = _valid_manifest()
    bool_excl["exclusions"] = {"bad_bool": True}
    assert "invalid_exclusion_count:bad_bool" in qlp.evaluate_learning_pilot(bool_excl).reasons

    bad_type = _valid_manifest()
    bad_type["exclusions"] = "not-a-dict"
    assert "invalid_exclusions" in qlp.evaluate_learning_pilot(bad_type).reasons

    nan_win = _valid_manifest()
    nan_win["windows"][0]["model_recall_at_20"] = float("nan")
    assert "missing_recall_metrics:w1" in qlp.evaluate_learning_pilot(nan_win).reasons
    nan_excl = _valid_manifest()
    nan_excl["exclusions"] = {"nan_val": float("nan")}
    assert "invalid_exclusion_count:nan_val" in qlp.evaluate_learning_pilot(nan_excl).reasons

    # Resilience: omitted exclusions (None) defaults cleanly to empty dict
    no_excl = _valid_manifest()
    no_excl.pop("exclusions", None)
    res_none = qlp.evaluate_learning_pilot(no_excl)
    assert res_none.accepted is True and res_none.exclusions == {}

