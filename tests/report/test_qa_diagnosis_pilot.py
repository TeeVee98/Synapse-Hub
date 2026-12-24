# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-33 (M23Q): 4-scenario tests for independent failure analysis pilot validator."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path

import pytest

from tools.report import qa_diagnosis_pilot as qdp


def _make_incidents(
    *,
    product_count: int = 100,
    automation_count: int = 100,
    abstain_every: int = 10,
    product_fp: int = 2,
    automation_fp: int = 2,
    overturned: int = 3,
) -> list[dict]:
    items: list[dict] = []
    for i in range(product_count):
        abstained = abstain_every > 0 and (i % abstain_every == 0)
        pred = "unknown" if abstained else ("automation" if i < product_fp else "product")
        cluster = f"p-c-{i // 5}"
        items.append({
            "incident_id": f"inc-p-{i}",
            "true_label": "product",
            "pred_label": pred,
            "abstained": abstained,
            "overturned": i < overturned,
            "true_cluster": cluster,
            "pred_cluster": cluster,
        })
    for i in range(automation_count):
        abstained = abstain_every > 0 and (i % abstain_every == 0)
        pred = "unknown" if abstained else ("product" if i < automation_fp else "automation")
        cluster = f"a-c-{i // 5}"
        items.append({
            "incident_id": f"inc-a-{i}",
            "true_label": "automation",
            "pred_label": pred,
            "abstained": abstained,
            "overturned": False,
            "true_cluster": cluster,
            "pred_cluster": cluster,
        })
    return items


def _valid_manifest(**inc_kw) -> dict:
    return {
        "revision": "c" * 40,
        "data_origin": "real_project",
        "synthetic": False,
        "consented": True,
        "deidentified": True,
        "reviewers": ["qa-alice", "qa-bob"],
        "adjudicated_consensus": True,
        "predictions_frozen_before_reveal": True,
        "temporal_and_group_holdout": True,
        "incidents": _make_incidents(**inc_kw),
    }


def test_positive_valid_independent_pilot_dedupes_replays_and_computes_cis() -> None:
    manifest = _valid_manifest()
    manifest["incidents"].append(dict(manifest["incidents"][0]))
    manifest["incidents"].append({
        "incident_id": "inc-u-0",
        "true_label": "unknown",
        "pred_label": "unknown",
        "abstained": True,
        "overturned": False,
        "true_cluster": "u-0",
        "pred_cluster": "u-0",
    })
    res = qdp.evaluate_diagnosis_pilot(manifest)
    assert isinstance(res, qdp.DiagnosisPilot)
    assert res.accepted is True and res.decision == "ALLOW" and res.reasons == ()
    assert res.metrics is not None
    assert res.metrics["duplicate_replays"] == 1
    assert res.metrics["product_total"] == 100
    assert res.metrics["automation_total"] == 100
    assert res.metrics["unknown_total"] == 1
    assert res.metrics["product_precision"] >= 0.90
    assert res.metrics["automation_precision"] >= 0.90
    assert res.metrics["combined_coverage"] >= 0.70
    assert res.metrics["pairwise_cluster_f1"] == 1.0
    assert res.metrics["overturned_count"] == 3
    assert len(res.metrics["product_precision_ci95"]) == 2
    assert len(res.metrics["automation_precision_ci95"]) == 2
    assert len(res.metrics["coverage_ci95"]) == 2
    assert res.metrics["abstention_rate"] > 0.0
    with pytest.raises(FrozenInstanceError):
        res.accepted = False  # type: ignore[misc]
    as_dict = res.to_dict()
    assert as_dict["decision"] == "ALLOW"
    assert as_dict["metrics"]["product_total"] == 100

    import hashlib

    assert qdp.wilson_interval(0, 0) == (0.0, 0.0)
    assert qdp.wilson_interval(95, 100) == (0.88825, 0.978456)
    assert qdp._canonical_digest({"b": 1, "a": 2}) == qdp._canonical_digest({"a": 2, "b": 1})
    assert qdp._canonical_digest({"k": "\u00e9"}) == hashlib.sha256(b'{"k":"\\u00e9"}').hexdigest()


def test_negative_rejects_synthetic_260_and_governance_gaps() -> None:
    syn_260 = _valid_manifest(product_count=130, automation_count=130, abstain_every=0, product_fp=0, automation_fp=0)
    syn_260["synthetic"] = True
    syn_260["data_origin"] = "synthetic"
    res = qdp.evaluate_diagnosis_pilot(syn_260)
    assert res.accepted is False and res.decision == "HOLD"
    assert "synthetic_or_unverified_origin" in res.reasons

    bad = _valid_manifest()
    bad["consented"] = False
    bad["deidentified"] = False
    bad["reviewers"] = ["qa-alice", "QA-ALICE"]
    bad["adjudicated_consensus"] = False
    bad["predictions_frozen_before_reveal"] = False
    bad["temporal_and_group_holdout"] = False
    b_res = qdp.evaluate_diagnosis_pilot(bad)
    for expected in (
        "consent_missing",
        "deidentification_missing",
        "insufficient_independent_reviewers",
        "missing_adjudicated_consensus",
        "predictions_not_frozen",
        "holdout_not_separated",
    ):
        assert expected in b_res.reasons


def test_boundary_low_support_low_precision_low_coverage_and_cluster_f1() -> None:
    low = _valid_manifest(product_count=99, automation_count=99, abstain_every=2, product_fp=20, automation_fp=20)
    low["revision"] = ""
    for i, item in enumerate(low["incidents"]):
        item["pred_cluster"] = f"wrong-{i}"
    l_res = qdp.evaluate_diagnosis_pilot(low)
    for expected in (
        "missing_revision",
        "insufficient_product_incidents",
        "insufficient_automation_incidents",
        "product_precision_below_target",
        "automation_precision_below_target",
        "coverage_below_target",
        "cluster_f1_below_target",
    ):
        assert expected in l_res.reasons

    assert qdp.pairwise_cluster_f1({"a": "1"}, {"a": "1"}) == 0.0
    assert qdp.pairwise_cluster_f1({"a": "1", "b": "2"}, {"a": "x", "b": "y"}) == 1.0
    assert qdp.pairwise_cluster_f1({"a": "1", "b": "1"}, {"a": "x", "b": "y"}) == 0.0


def test_cli_flags_and_corrupt_manifest(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ok_file = tmp_path / "diag.json"
    ok_file.write_text(json.dumps(_valid_manifest()), encoding="utf-8")
    assert qdp.main(["--manifest", str(ok_file), "--json", "--require-accepted"]) == 0
    assert json.loads(capsys.readouterr().out)["accepted"] is True

    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{broken", encoding="utf-8")
    assert qdp.main(["--manifest", str(bad_file), "--json"]) == 2
    assert any(r.startswith("invalid_manifest:") for r in json.loads(capsys.readouterr().out)["reasons"])

    hold_manifest = _valid_manifest()
    hold_manifest["synthetic"] = True
    hold_file = tmp_path / "hold.json"
    hold_file.write_text(json.dumps(hold_manifest), encoding="utf-8")
    assert qdp.main(["--manifest", str(hold_file), "--require-accepted"]) == 1
    assert "HOLD" in capsys.readouterr().out


def test_w2_07a_invalid_predicted_label_excluded_from_coverage() -> None:
    """W2-07a (RC-026): positive, negative, boundary, resilience checks for invalid pred_label."""
    # Positive: valid manifest reports zero invalid predictions and stays ALLOW
    ok_res = qdp.evaluate_diagnosis_pilot(_valid_manifest())
    assert ok_res.accepted is True and ok_res.decision == "ALLOW"
    assert ok_res.metrics is not None and ok_res.metrics["invalid_predictions"] == 0

    # Negative: 30/200 bogus non-abstained predictions excluded from covered and fail closed
    bad = _valid_manifest(abstain_every=0)
    for i in range(30):
        bad["incidents"][i]["abstained"] = False
        bad["incidents"][i]["pred_label"] = "bogus_unknown_str"
    bad_res = qdp.evaluate_diagnosis_pilot(bad)
    assert bad_res.accepted is False and bad_res.decision == "HOLD"
    assert "invalid_predicted_label" in bad_res.reasons
    assert bad_res.metrics is not None
    assert bad_res.metrics["invalid_predictions"] == 30
    assert bad_res.metrics["combined_coverage"] == pytest.approx(170 / 200)

    # Boundary: single invalid prediction (1/200) still fails closed
    one = _valid_manifest()
    one["incidents"][0]["abstained"] = False
    one["incidents"][0]["pred_label"] = "mystery"
    one_res = qdp.evaluate_diagnosis_pilot(one)
    assert one_res.accepted is False and "invalid_predicted_label" in one_res.reasons
    assert one_res.metrics is not None and one_res.metrics["invalid_predictions"] == 1

    # Resilience: explicit abstentions with blank/unknown/abstain remain valid abstentions
    abst = _valid_manifest(abstain_every=0)
    abst["incidents"][0]["abstained"] = True
    abst["incidents"][0]["pred_label"] = ""
    abst["incidents"][1]["abstained"] = True
    abst["incidents"][1]["pred_label"] = "unknown"
    abst["incidents"][2]["abstained"] = True
    abst["incidents"][2]["pred_label"] = "abstain"
    abst_res = qdp.evaluate_diagnosis_pilot(abst)
    assert abst_res.accepted is True and abst_res.metrics is not None
    assert abst_res.metrics["invalid_predictions"] == 0
    assert abst_res.metrics["abstention_rate"] == pytest.approx(3 / 200)

