#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""M23P (TC-32): Validate adaptive learning pilot evidence on real project history."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any

MIN_TRAINING_LABELS = 500
MIN_TRAINING_POSITIVES = 50
MIN_FUTURE_WINDOWS = 3
MIN_WINDOW_POSITIVES = 10
MIN_RECALL_LIFT_AT_20 = 0.05
_EPS = 1e-12


@dataclass(frozen=True)
class LearningPilot:
    """Immutable acceptance verdict for the M23P real-history learning pilot."""

    revision: str
    evidence_digest: str
    accepted: bool
    mode: str = "shadow"
    decision: str = "HOLD"
    reasons: tuple[str, ...] = ()
    window_summaries: tuple[dict[str, Any], ...] = ()
    exclusions: dict[str, int] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "revision": self.revision,
            "evidence_digest": self.evidence_digest,
            "accepted": self.accepted,
            "mode": self.mode,
            "decision": self.decision,
            "reasons": list(self.reasons),
            "window_summaries": list(self.window_summaries),
            "exclusions": dict(self.exclusions or {}),
        }


def _canonical_digest(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _load_manifest(manifest: str | Path | dict[str, Any]) -> dict[str, Any]:
    if isinstance(manifest, dict):
        return manifest
    path = Path(manifest)
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError("manifest root must be a JSON object")
    return loaded


def _as_non_neg_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    if not math.isfinite(float(value)):
        return -1
    return int(value) if value >= 0 else -1


def _as_unit_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    fval = float(value)
    if math.isfinite(fval) and 0.0 <= fval <= 1.0:
        return fval
    return None


def _check_origin_and_splits(data: dict[str, Any], reasons: list[str]) -> None:
    origin = str(data.get("data_origin") or "").strip().lower()
    if data.get("synthetic") is True or origin != "real_project":
        reasons.append("synthetic_or_unverified_origin")
    if data.get("consented") is not True:
        reasons.append("consent_missing")
    if data.get("deidentified") is not True:
        reasons.append("deidentification_missing")
    if data.get("cohorts_validated") is not True:
        reasons.append("cohorts_not_validated")
    if data.get("splits_disjoint") is not True:
        reasons.append("splits_not_validated")
    train_builds = {str(b) for b in (data.get("train_builds") or []) if str(b)}
    val_builds = {str(b) for b in (data.get("val_builds") or []) if str(b)}
    train_revs = {str(r) for r in (data.get("train_revisions") or []) if str(r)}
    val_revs = {str(r) for r in (data.get("val_revisions") or []) if str(r)}
    if not train_builds or not val_builds or not train_revs or not val_revs:
        reasons.append("empty_split_provenance")
    if (train_builds & val_builds) or (train_revs & val_revs):
        reasons.append("split_overlap_detected")
    comparator_digest = str(data.get("rules_comparator_digest") or "").strip()
    if not comparator_digest:
        reasons.append("missing_rules_comparator_digest")


def _evaluate_window(entry: Any, idx: int, reasons: list[str]) -> dict[str, Any]:
    if not isinstance(entry, dict):
        reasons.append(f"invalid_window_entry:{idx}")
        return {"window_id": f"window-{idx}", "verifiable": False, "accepted": False}
    wid = str(entry.get("window_id") or f"window-{idx}").strip() or f"window-{idx}"
    verifiable = entry.get("verifiable") is True
    total = _as_non_neg_int(entry.get("denominator", entry.get("total", 0)), -1)
    positives = _as_non_neg_int(entry.get("positives", 0), -1)
    dropped = _as_non_neg_int(entry.get("dropped_tests", 0), -1)
    overlap = _as_non_neg_int(entry.get("overlap_count", 0), 0)
    m_rec = _as_unit_float(entry.get("model_recall_at_20"))
    r_rec = _as_unit_float(entry.get("rules_recall_at_20"))
    m_brier = _as_unit_float(entry.get("model_brier"))
    r_brier = _as_unit_float(entry.get("rules_brier"))
    win_reasons: list[str] = []
    if not verifiable:
        win_reasons.append(f"unverifiable_window:{wid}")
    if total <= 0:
        win_reasons.append(f"empty_denominator:{wid}")
    if positives < MIN_WINDOW_POSITIVES or positives > total:
        win_reasons.append(f"insufficient_window_positives:{wid}")
    if dropped != 0:
        win_reasons.append(f"dropped_tests:{wid}")
    if overlap > 0:
        win_reasons.append(f"split_overlap_detected:{wid}")
    lift: float | None = None
    if m_rec is None or r_rec is None:
        win_reasons.append(f"missing_recall_metrics:{wid}")
    else:
        lift = round(m_rec - r_rec, 6)
        if (m_rec - r_rec) < (MIN_RECALL_LIFT_AT_20 - _EPS):
            win_reasons.append(f"recall_lift_below_target:{wid}")
    if m_brier is None or r_brier is None:
        win_reasons.append(f"missing_brier_metrics:{wid}")
    elif m_brier > (r_brier + _EPS):
        win_reasons.append(f"brier_worse_than_rules:{wid}")
    reasons.extend(win_reasons)
    return {
        "window_id": wid,
        "verifiable": verifiable,
        "denominator": total,
        "positives": positives,
        "dropped_tests": dropped,
        "model_recall_at_20": m_rec,
        "rules_recall_at_20": r_rec,
        "recall_lift_at_20": lift,
        "model_brier": m_brier,
        "rules_brier": r_brier,
        "accepted": not win_reasons,
    }


def evaluate_learning_pilot(manifest: str | Path | dict[str, Any]) -> LearningPilot:
    """Validate M23P real-history learning pilot criteria; hold in shadow on any shortfall."""
    try:
        data = _load_manifest(manifest)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return LearningPilot(
            revision="",
            evidence_digest="",
            accepted=False,
            mode="shadow",
            decision="HOLD",
            reasons=(f"invalid_manifest:{type(exc).__name__}",),
            exclusions={},
        )
    revision = str(data.get("revision") or "").strip()
    digest = _canonical_digest(data)
    reasons: list[str] = []
    if not revision:
        reasons.append("missing_revision")
    _check_origin_and_splits(data, reasons)
    train_labels = _as_non_neg_int(data.get("training_labels", 0), -1)
    train_pos = _as_non_neg_int(data.get("training_positives", 0), -1)
    if train_labels < MIN_TRAINING_LABELS:
        reasons.append("insufficient_training_labels")
    if train_pos < MIN_TRAINING_POSITIVES or (train_labels >= 0 and train_pos > train_labels):
        reasons.append("insufficient_training_positives")
    raw_windows = data.get("windows")
    windows = raw_windows if isinstance(raw_windows, list) else []
    if len(windows) < MIN_FUTURE_WINDOWS:
        reasons.append("insufficient_future_windows")
    summaries = tuple(_evaluate_window(win, idx, reasons) for idx, win in enumerate(windows))
    raw_excl_val = data.get("exclusions")
    exclusions: dict[str, int] = {}
    if raw_excl_val is not None and not isinstance(raw_excl_val, dict):
        reasons.append("invalid_exclusions")
    elif isinstance(raw_excl_val, dict):
        for k, v in raw_excl_val.items():
            parsed = _as_non_neg_int(v, -1)
            exclusions[str(k)] = parsed
            if parsed < 0:
                reasons.append(f"invalid_exclusion_count:{k}")
    accepted = not reasons
    return LearningPilot(
        revision=revision,
        evidence_digest=digest,
        accepted=accepted,
        mode="active_eligible" if accepted else "shadow",
        decision="ALLOW" if accepted else "HOLD",
        reasons=tuple(dict.fromkeys(reasons)),
        window_summaries=summaries,
        exclusions=exclusions,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate M23P / R95 real-history pilot manifest.")
    parser.add_argument("--manifest", required=True, help="Path to pilot JSON manifest.")
    parser.add_argument("--r95", action="store_true", help="Validate R95 risk-based regression pilot manifest.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")
    parser.add_argument("--require-accepted", action="store_true", help="Exit nonzero if not accepted.")
    args = parser.parse_args(argv)
    result = evaluate_r95_regression_pilot(args.manifest) if args.r95 else evaluate_learning_pilot(args.manifest)
    if args.as_json:
        print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
    else:
        print(f"Pilot decision={result.decision} mode={result.mode} accepted={result.accepted} reasons={list(result.reasons)}")
    if any(r.startswith("invalid_manifest:") for r in result.reasons):
        return 2
    if args.require_accepted and not result.accepted:
        return 1
    return 0


@dataclass(frozen=True)
class SelectionPilotVerdict:
    """Immutable R95 real-project shadow regression pilot acceptance verdict."""

    revision: str
    evidence_digest: str
    accepted: bool
    mode: str = "shadow"
    decision: str = "HOLD"
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "revision": self.revision,
            "evidence_digest": self.evidence_digest,
            "accepted": self.accepted,
            "mode": self.mode,
            "decision": self.decision,
            "reasons": list(self.reasons),
        }


def evaluate_r95_regression_pilot(manifest: str | Path | dict[str, Any]) -> SelectionPilotVerdict:
    """Validate an R95 shadow-mode regression manifest; synthetic evidence stays HOLD."""
    try:
        data = _load_manifest(manifest)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return SelectionPilotVerdict(
            revision="",
            evidence_digest="",
            accepted=False,
            mode="shadow",
            decision="HOLD",
            reasons=(f"invalid_manifest:{type(exc).__name__}",),
        )
    revision = str(data.get("revision") or "").strip()
    digest = _canonical_digest(data)
    reasons: list[str] = []
    if not revision:
        reasons.append("missing_revision")
    origin = str(data.get("data_origin") or "").strip().lower()
    if data.get("synthetic") is True or origin != "real_project":
        reasons.append("synthetic_or_unverified_origin")
    if data.get("independent_oracle") is not True:
        reasons.append("missing_independent_oracle")
    if _as_non_neg_int(data.get("pair_count", 0), -1) < 20:
        reasons.append("insufficient_pairs")
    if _as_non_neg_int(data.get("project_count", 0), -1) < 2:
        reasons.append("insufficient_projects")
    if _as_non_neg_int(data.get("confirmed_defects", 0), -1) < 10:
        reasons.append("insufficient_defects")
    if data.get("critical_permission_defect_included") is not True:
        reasons.append("missing_critical_permission_defect")
    missed_crit = _as_non_neg_int(data.get("missed_critical", -1), -1)
    if missed_crit != 0:
        reasons.append("critical_defect_missed")
    recall = _as_unit_float(data.get("overall_recall"))
    if recall is None or recall < (0.95 - _EPS):
        reasons.append("overall_recall_below_target")
    saving = _as_unit_float(data.get("median_time_saving"))
    if saving is None or saving < (0.25 - _EPS):
        reasons.append("time_saving_below_target")
    pair_count = _as_non_neg_int(data.get("pair_count", 0), -1)
    if _as_non_neg_int(data.get("full_receipts_retained", 0), -1) < max(pair_count, 20):
        reasons.append("missing_full_receipts")
    for key, code in (
        ("includes_test_only", "missing_test_only_case"),
        ("includes_deleted_path", "missing_deleted_path_case"),
        ("includes_unknown_dependency", "missing_unknown_dependency_case"),
    ):
        if data.get(key) is not True:
            reasons.append(code)
    accepted = not reasons
    return SelectionPilotVerdict(
        revision=revision,
        evidence_digest=digest,
        accepted=accepted,
        mode="opt_in_eligible" if accepted else "shadow",
        decision="ALLOW" if accepted else "HOLD",
        reasons=tuple(dict.fromkeys(reasons)),
    )


if __name__ == "__main__":
    sys.exit(main())
