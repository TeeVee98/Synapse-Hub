#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""M23Q (TC-33): Validate independent real-incident failure analysis pilot evidence."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any, Mapping

WILSON_Z_95 = 1.959963984540054


def wilson_interval(successes: int, total: int, z: float = WILSON_Z_95) -> tuple[float, float]:
    """Compute the two-sided Wilson score 95% confidence interval."""
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    spread = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total) / denom
    return (round(max(0.0, min(1.0, center - spread)), 6), round(max(0.0, min(1.0, center + spread)), 6))

MIN_GROUP_INCIDENTS = 100
MIN_GROUP_PRECISION = 0.90
MIN_COMBINED_COVERAGE = 0.70
MIN_CLUSTER_F1 = 0.85
MIN_REVIEWERS = 2
_EPS = 1e-12


@dataclass(frozen=True)
class DiagnosisPilot:
    """Immutable acceptance verdict for the M23Q independent failure analysis pilot."""

    revision: str
    evidence_digest: str
    accepted: bool
    decision: str = "HOLD"
    reasons: tuple[str, ...] = ()
    metrics: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "revision": self.revision,
            "evidence_digest": self.evidence_digest,
            "accepted": self.accepted,
            "decision": self.decision,
            "reasons": list(self.reasons),
            "metrics": dict(self.metrics or {}),
        }


def _canonical_digest(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _load_manifest(manifest: str | Path | dict[str, Any]) -> dict[str, Any]:
    if isinstance(manifest, dict):
        return manifest
    loaded = json.loads(Path(manifest).read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError("manifest root must be a JSON object")
    return loaded


def pairwise_cluster_f1(true_clusters: Mapping[str, str], pred_clusters: Mapping[str, str]) -> float:
    """Compute pairwise cluster F1 over unordered pairs of shared incident IDs."""
    from itertools import combinations

    keys = sorted(set(true_clusters) & set(pred_clusters))
    if len(keys) < 2:
        return 0.0
    tp = fp = fn = 0
    for left, right in combinations(keys, 2):
        same_true = true_clusters[left] == true_clusters[right]
        same_pred = pred_clusters[left] == pred_clusters[right]
        if same_true and same_pred:
            tp += 1
        elif same_pred:
            fp += 1
        elif same_true:
            fn += 1
    if tp == 0 and fp == 0 and fn == 0:
        return 1.0
    denom = 2 * tp + fp + fn
    return round((2.0 * tp) / denom, 6) if denom > 0 else 0.0


def _dedupe_incidents(raw_incidents: Any) -> tuple[list[dict[str, Any]], int]:
    if not isinstance(raw_incidents, list):
        return [], 0
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    dups = 0
    for item in raw_incidents:
        if not isinstance(item, dict):
            continue
        iid = str(item.get("incident_id") or "").strip()
        if not iid:
            continue
        if iid in seen:
            dups += 1
            continue
        seen.add(iid)
        unique.append(item)
    return unique, dups


def _score_incidents(incidents: list[dict[str, Any]], duplicate_replays: int) -> dict[str, Any]:
    total = len(incidents)
    product_true = automation_true = unknown_true = 0
    abstained_count = overturned_count = invalid_pred_count = 0
    pred_counts = {"product": {"tp": 0, "fp": 0}, "automation": {"tp": 0, "fp": 0}}
    true_clusters: dict[str, str] = {}
    pred_clusters: dict[str, str] = {}

    for item in incidents:
        iid = str(item["incident_id"])
        t_lbl = str(item.get("true_label") or "").strip().lower()
        p_lbl = str(item.get("pred_label") or "").strip().lower()
        abstained = item.get("abstained") is True or p_lbl in ("", "unknown", "abstain")
        if t_lbl == "product":
            product_true += 1
        elif t_lbl == "automation":
            automation_true += 1
        else:
            unknown_true += 1
        if item.get("overturned") is True:
            overturned_count += 1
        if abstained:
            abstained_count += 1
        elif p_lbl in pred_counts:
            bucket = pred_counts[p_lbl]
            bucket["tp" if t_lbl == p_lbl else "fp"] += 1
        else:
            invalid_pred_count += 1
        tc = str(item.get("true_cluster") or "").strip()
        pc = str(item.get("pred_cluster") or "").strip()
        if tc and pc:
            true_clusters[iid] = tc
            pred_clusters[iid] = pc

    p_tp, p_fp = pred_counts["product"]["tp"], pred_counts["product"]["fp"]
    a_tp, a_fp = pred_counts["automation"]["tp"], pred_counts["automation"]["fp"]
    p_pred = p_tp + p_fp
    a_pred = a_tp + a_fp
    covered = p_pred + a_pred
    prod_prec = round(p_tp / p_pred, 6) if p_pred > 0 else 0.0
    auto_prec = round(a_tp / a_pred, 6) if a_pred > 0 else 0.0
    coverage = round(covered / total, 6) if total > 0 else 0.0
    abstention_rate = round(abstained_count / total, 6) if total > 0 else 0.0
    overturn_rate = round(overturned_count / total, 6) if total > 0 else 0.0
    cluster_f1 = pairwise_cluster_f1(true_clusters, pred_clusters)
    return {
        "total_incidents": total,
        "duplicate_replays": duplicate_replays,
        "product_total": product_true,
        "automation_total": automation_true,
        "unknown_total": unknown_true,
        "product_predicted": p_pred,
        "automation_predicted": a_pred,
        "product_precision": prod_prec,
        "product_precision_ci95": list(wilson_interval(p_tp, p_pred)),
        "automation_precision": auto_prec,
        "automation_precision_ci95": list(wilson_interval(a_tp, a_pred)),
        "combined_coverage": coverage,
        "coverage_ci95": list(wilson_interval(covered, total)),
        "abstention_rate": abstention_rate,
        "overturned_count": overturned_count,
        "overturn_rate": overturn_rate,
        "invalid_predictions": invalid_pred_count,
        "pairwise_cluster_f1": cluster_f1,
    }


def _check_governance(data: dict[str, Any], reasons: list[str]) -> None:
    origin = str(data.get("data_origin") or "").strip().lower()
    if data.get("synthetic") is True or origin != "real_project":
        reasons.append("synthetic_or_unverified_origin")
    if data.get("consented") is not True:
        reasons.append("consent_missing")
    if data.get("deidentified") is not True:
        reasons.append("deidentification_missing")
    raw_reviewers_val = data.get("reviewers")
    raw_reviewers = raw_reviewers_val if isinstance(raw_reviewers_val, list) else []
    distinct_reviewers = {str(r).strip().lower() for r in raw_reviewers if str(r).strip()}
    if len(distinct_reviewers) < MIN_REVIEWERS:
        reasons.append("insufficient_independent_reviewers")
    if data.get("adjudicated_consensus") is not True:
        reasons.append("missing_adjudicated_consensus")
    if data.get("predictions_frozen_before_reveal") is not True:
        reasons.append("predictions_not_frozen")
    if data.get("temporal_and_group_holdout") is not True:
        reasons.append("holdout_not_separated")


def evaluate_diagnosis_pilot(manifest: str | Path | dict[str, Any]) -> DiagnosisPilot:
    """Validate M23Q independent failure analysis pilot criteria; reject synthetic results."""
    try:
        data = _load_manifest(manifest)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return DiagnosisPilot(
            revision="",
            evidence_digest="",
            accepted=False,
            decision="HOLD",
            reasons=(f"invalid_manifest:{type(exc).__name__}",),
            metrics={},
        )
    revision = str(data.get("revision") or "").strip()
    digest = _canonical_digest(data)
    reasons: list[str] = []
    if not revision:
        reasons.append("missing_revision")
    _check_governance(data, reasons)
    incidents, dup_replays = _dedupe_incidents(data.get("incidents"))
    metrics = _score_incidents(incidents, dup_replays)
    if metrics["product_total"] < MIN_GROUP_INCIDENTS:
        reasons.append("insufficient_product_incidents")
    if metrics["automation_total"] < MIN_GROUP_INCIDENTS:
        reasons.append("insufficient_automation_incidents")
    if metrics["product_predicted"] == 0 or metrics["product_precision"] < (MIN_GROUP_PRECISION - _EPS):
        reasons.append("product_precision_below_target")
    if metrics["automation_predicted"] == 0 or metrics["automation_precision"] < (MIN_GROUP_PRECISION - _EPS):
        reasons.append("automation_precision_below_target")
    if metrics["combined_coverage"] < (MIN_COMBINED_COVERAGE - _EPS):
        reasons.append("coverage_below_target")
    if metrics["invalid_predictions"] > 0:
        reasons.append("invalid_predicted_label")
    if metrics["pairwise_cluster_f1"] < (MIN_CLUSTER_F1 - _EPS):
        reasons.append("cluster_f1_below_target")
    accepted = not reasons
    return DiagnosisPilot(
        revision=revision,
        evidence_digest=digest,
        accepted=accepted,
        decision="ALLOW" if accepted else "HOLD",
        reasons=tuple(dict.fromkeys(reasons)),
        metrics=metrics,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate M23Q independent failure analysis pilot manifest.")
    parser.add_argument("--manifest", required=True, help="Path to diagnosis pilot JSON manifest.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")
    parser.add_argument("--require-accepted", action="store_true", help="Exit nonzero if not accepted.")
    args = parser.parse_args(argv)
    result = evaluate_diagnosis_pilot(args.manifest)
    if args.as_json:
        print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
    else:
        print(f"DiagnosisPilot decision={result.decision} accepted={result.accepted} reasons={list(result.reasons)}")
    if any(r.startswith("invalid_manifest:") for r in result.reasons):
        return 2
    if args.require_accepted and not result.accepted:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
