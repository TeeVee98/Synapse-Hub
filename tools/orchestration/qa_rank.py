# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Deterministic regularized logistic regression ranking, shadow gating, and rollback."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Sequence

from tools.orchestration.qa_case import canonical_project_id
from tools.orchestration import qa_dataset

MODEL_SCHEMA_VERSION = 1
MIN_LABELED_SAMPLES = 500
MIN_POSITIVES = 50
REQUIRED_WINDOWS = 3
MIN_WINDOW_POSITIVES = 10
MIN_RECALL_LIFT_PP = 0.05
MAX_DEGRADED_WINDOWS = 2
DEFAULT_BUDGET_FRACTION = 0.20
VALID_MODES: frozenset[str] = frozenset({"disabled", "shadow", "active"})
_MODELS_REL = ".synapse/runtime/qa/models"
_SAFE_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")


@dataclass(frozen=True)
class ModelCard:
    """Compact evaluation summary governing shadow-to-active promotion."""

    model_id: str
    lift: float
    brier: float
    eligible: bool


@dataclass(frozen=True)
class BudgetRecall:
    """Frozen achievable-order recall receipt bounded strictly by observed completion time."""

    revision: str
    order_digest: str
    accepted: bool
    recall: float | None = None
    total_time_ms: int = 0
    budget_ms: float = 0.0
    reason: str = ""


@dataclass(frozen=True)
class ModelArtifact:
    """Data-only JSON-serializable logistic regression model artifact."""

    schema: int
    model_id: str
    project: str
    feature_schema: str
    feature_names: tuple[str, ...]
    weights: dict[str, float]
    bias: float
    feature_means: dict[str, float]
    feature_stds: dict[str, float]
    l2_penalty: float
    mode: str
    training_window: dict[str, Any]
    metrics: dict[str, Any]
    rollback_model_id: str | None
    created_utc: str
    artifact_digest: str


def _sigmoid(z: float) -> float:
    if z >= 35.0:
        return 1.0 - 1e-15
    if z <= -35.0:
        return 1e-15
    return 1.0 / (1.0 + math.exp(-z))


def _is_finite_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _compute_artifact_digest(payload: dict[str, Any]) -> str:
    clean = {k: v for k, v in payload.items() if k != "artifact_digest"}
    raw = json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")
    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        pending = Path(staging) / target.name
        pending.write_bytes(raw)
        os.replace(pending, target)


def brier_score(probs: Sequence[float], labels: Sequence[int]) -> float:
    """Compute mean squared probability error between predicted probabilities and binary labels."""
    if not probs or len(probs) != len(labels):
        return 0.0
    total = sum((float(p) - float(y)) ** 2 for p, y in zip(probs, labels))
    return round(total / len(probs), 6)


def recall_at_time_budget(
    scored: Sequence[tuple[float, int, int | None, str]],
    budget_fraction: float = DEFAULT_BUDGET_FRACTION,
) -> float | None:
    """Measure confirmed-defect recall completed strictly within budget_fraction of total time."""
    if not _is_finite_num(budget_fraction) or not (0.0 < float(budget_fraction) <= 1.0):
        raise ValueError("budget_fraction must be in (0, 1]")
    positives = sum(1 for _, label, _, _ in scored if int(label) == 1)
    if positives == 0:
        return None
    normalized: list[tuple[float, int, int, str]] = []
    for score, label, d, cid in scored:
        if d is None or isinstance(d, bool) or not _is_finite_num(d) or int(d) <= 0:
            return None
        normalized.append((float(score), int(label), int(d), str(cid)))
    total_time = sum(item[2] for item in normalized)
    budget = total_time * float(budget_fraction)
    ordered = sorted(normalized, key=lambda x: (-x[0], x[3]))
    spent = 0
    found = 0
    for _, label, dur, _ in ordered:
        if spent + dur > budget:
            break
        spent += dur
        if label == 1:
            found += 1
        if spent >= budget:
            break
    return round(found / positives, 6)


def file_dispatch_recall_at_budget(
    samples: Sequence[qa_dataset.DatasetSample],
    scores: Sequence[float],
    *,
    budget_fraction: float = DEFAULT_BUDGET_FRACTION,
    revision: str = "",
) -> BudgetRecall:
    """Evaluate achievable file-dispatch recall using observed completion times and frozen order."""
    if not _is_finite_num(budget_fraction) or not (0.0 < float(budget_fraction) <= 1.0):
        raise ValueError("budget_fraction must be in (0, 1]")
    if len(samples) != len(scores):
        raise ValueError("samples and scores must have equal length")
    if not samples:
        return BudgetRecall(revision=revision, order_digest="", accepted=False, reason="empty_denominator")
    if any(s.duration_ms is None or not _is_finite_num(s.duration_ms) or int(s.duration_ms) <= 0 for s in samples):
        return BudgetRecall(revision=revision, order_digest="", accepted=False, reason="missing_timing")
    by_file: dict[str, list[tuple[float, qa_dataset.DatasetSample]]] = {}
    for sample, score in zip(samples, scores):
        by_file.setdefault(sample.file_path, []).append((float(score), sample))
    file_order = sorted(
        by_file.keys(),
        key=lambda fp: (-max(sc for sc, _ in by_file[fp]), fp),
    )
    # Freeze dispatch order digest strictly from predictions before inspecting labels
    order_digest = hashlib.sha256(
        json.dumps(file_order, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()[:24]
    positives = sum(1 for s in samples if int(s.label or 0) == 1)
    if positives == 0:
        return BudgetRecall(revision=revision, order_digest=order_digest, accepted=False, reason="empty_denominator")
    total_time = sum(int(s.duration_ms or 0) for s in samples)
    budget_ms = total_time * float(budget_fraction)
    elapsed = 0
    found = 0
    for fp in file_order:
        for _, sample in sorted(by_file[fp], key=lambda item: (item[1].case_id, item[1].run_id)):
            elapsed += int(sample.duration_ms or 0)
            if elapsed <= budget_ms and int(sample.label or 0) == 1:
                found += 1
    return BudgetRecall(
        revision=revision,
        order_digest=order_digest,
        accepted=True,
        recall=round(found / positives, 6),
        total_time_ms=total_time,
        budget_ms=round(budget_ms, 4),
        reason="verified_file_dispatch_recall",
    )


def _compute_feature_stats(
    samples: Sequence[qa_dataset.DatasetSample],
    feature_names: tuple[str, ...],
) -> tuple[dict[str, float], dict[str, float]]:
    n = len(samples)
    if n == 0:
        return {k: 0.0 for k in feature_names}, {k: 1.0 for k in feature_names}
    means: dict[str, float] = {}
    stds: dict[str, float] = {}
    for name in feature_names:
        vals = [float(s.features.get(name, 0.0)) for s in samples]
        mean = sum(vals) / n
        var = sum((v - mean) ** 2 for v in vals) / n
        std = math.sqrt(var)
        means[name] = round(mean, 6)
        stds[name] = round(std if std > 1e-8 else 1.0, 6)
    return means, stds


def fit_logistic_regression(
    samples: Sequence[qa_dataset.DatasetSample],
    *,
    l2_penalty: float = 1.0,
    max_iter: int = 200,
    lr: float = 0.2,
) -> dict[str, Any]:
    """Fit deterministic L2-regularized logistic regression using pure stdlib gradient descent."""
    if not _is_finite_num(l2_penalty) or float(l2_penalty) <= 0.0:
        raise ValueError("l2_penalty must be a positive finite number")
    feature_names = qa_dataset.FEATURE_NAMES
    n = len(samples)
    if n == 0:
        return {
            "weights": {k: 0.0 for k in feature_names},
            "bias": 0.0,
            "feature_means": {k: 0.0 for k in feature_names},
            "feature_stds": {k: 1.0 for k in feature_names},
        }
    labels = [int(s.label or 0) for s in samples]
    pos_count = sum(labels)
    means, stds = _compute_feature_stats(samples, feature_names)
    if pos_count == 0 or pos_count == n:
        base_p = 1e-4 if pos_count == 0 else 1.0 - 1e-4
        return {
            "weights": {k: 0.0 for k in feature_names},
            "bias": round(math.log(base_p / (1.0 - base_p)), 6),
            "feature_means": means,
            "feature_stds": stds,
        }
    xs = [[(float(s.features.get(k, 0.0)) - means[k]) / stds[k] for k in feature_names] for s in samples]
    w = [0.0] * len(feature_names)
    b = 0.0
    lam = float(l2_penalty)
    step = float(lr)
    for _ in range(max(1, int(max_iter))):
        gw = [0.0] * len(feature_names)
        gb = 0.0
        for row, y in zip(xs, labels):
            z = b + sum(wj * xj for wj, xj in zip(w, row))
            err = _sigmoid(z) - y
            gb += err
            for j, xj in enumerate(row):
                gw[j] += err * xj
        inv_n = 1.0 / n
        b -= step * (gb * inv_n)
        for j in range(len(feature_names)):
            w[j] -= step * (gw[j] * inv_n + lam * inv_n * w[j])
    return {
        "weights": {k: round(wj, 6) for k, wj in zip(feature_names, w)},
        "bias": round(b, 6),
        "feature_means": means,
        "feature_stds": stds,
    }


def fit_rules_calibrator(samples: Sequence[qa_dataset.DatasetSample]) -> tuple[float, float]:
    """Calibrate baseline rules_score to a probability on the training partition only."""
    n = len(samples)
    if n == 0:
        return (0.0, 0.0)
    labels = [int(s.label or 0) for s in samples]
    pos_count = sum(labels)
    if pos_count == 0 or pos_count == n:
        base_p = 1e-4 if pos_count == 0 else 1.0 - 1e-4
        return (0.0, round(math.log(base_p / (1.0 - base_p)), 6))
    xs = [float(s.rules_score) / 100.0 for s in samples]
    a = 0.0
    b = 0.0
    for _ in range(200):
        ga = 0.0
        gb = 0.0
        for x, y in zip(xs, labels):
            err = _sigmoid(a * x + b) - y
            ga += err * x
            gb += err
        inv_n = 1.0 / n
        a -= 0.2 * (ga * inv_n + 0.5 * inv_n * a)
        b -= 0.2 * (gb * inv_n)
    return (round(a, 6), round(b, 6))


def _score_with_fit(fit: dict[str, Any], features: dict[str, float]) -> tuple[float, dict[str, float]]:
    contribs: dict[str, float] = {}
    z = float(fit["bias"])
    for name in qa_dataset.FEATURE_NAMES:
        mean = float(fit["feature_means"].get(name, 0.0))
        std = float(fit["feature_stds"].get(name, 1.0))
        safe_std = std if std > 1e-8 else 1.0
        weight = float(fit["weights"].get(name, 0.0))
        val = (float(features.get(name, 0.0)) - mean) / safe_std
        c = round(weight * val, 6)
        contribs[name] = c
        z += weight * val
    return (round(_sigmoid(z), 6), contribs)


def predict_probability(artifact: ModelArtifact, features: dict[str, float]) -> tuple[float, dict[str, float]]:
    """Predict confirmed-defect probability and per-feature log-odds contributions."""
    fit = {
        "weights": artifact.weights,
        "bias": artifact.bias,
        "feature_means": artifact.feature_means,
        "feature_stds": artifact.feature_stds,
    }
    return _score_with_fit(fit, features)


def _evaluate_forward_windows(
    snapshot: qa_dataset.DatasetSnapshot,
    *,
    l2_penalty: float,
    required_windows: int,
    min_window_positives: int,
    budget_fraction: float = DEFAULT_BUDGET_FRACTION,
) -> dict[str, Any]:
    splits = qa_dataset.split_forward_windows(snapshot, num_windows=max(1, required_windows))
    window_reports: list[dict[str, Any]] = []
    lifts: list[float] = []
    model_briers: list[float] = []
    rules_briers: list[float] = []
    degraded = 0
    empty_denoms = 0
    unverifiable = 0
    missing_timing = 0
    for sp in splits:
        if not sp.verifiable:
            unverifiable += 1
        fit = fit_logistic_regression(sp.train, l2_penalty=l2_penalty)
        cal_a, cal_b = fit_rules_calibrator(sp.train)
        m_probs = [_score_with_fit(fit, s.features)[0] for s in sp.val]
        r_probs = [round(_sigmoid(cal_a * (s.rules_score / 100.0) + cal_b), 6) for s in sp.val]
        labels = [int(s.label or 0) for s in sp.val]
        win_rev = str(sp.val[0].revision) if sp.val else ""
        m_fd = file_dispatch_recall_at_budget(sp.val, m_probs, budget_fraction=budget_fraction, revision=win_rev)
        r_fd = file_dispatch_recall_at_budget(sp.val, [s.rules_score for s in sp.val], budget_fraction=budget_fraction, revision=win_rev)
        has_missing_timing = m_fd.reason == "missing_timing" or r_fd.reason == "missing_timing"
        if has_missing_timing:
            missing_timing += 1
            m_rec: float | None = None
            r_rec: float | None = None
            win_reason = "missing_timing"
        elif not m_fd.accepted or not r_fd.accepted:
            m_rec = None
            r_rec = None
            win_reason = m_fd.reason if not m_fd.accepted else r_fd.reason
        else:
            m_rec = m_fd.recall
            r_rec = r_fd.recall
            win_reason = m_fd.reason
        m_brier = brier_score(m_probs, labels)
        r_brier = brier_score(r_probs, labels)
        if m_rec is None or r_rec is None:
            if not has_missing_timing:
                empty_denoms += 1
            lift = None
        else:
            lift = round(m_rec - r_rec, 6)
            if sp.val_positives >= min_window_positives and sp.verifiable:
                lifts.append(lift)
                model_briers.append(m_brier)
                rules_briers.append(r_brier)
                if lift < 0.0 or m_brier > r_brier:
                    degraded += 1
        window_reports.append({
            "window_index": sp.window_index,
            "train_samples": len(sp.train),
            "val_samples": len(sp.val),
            "val_positives": sp.val_positives,
            "verifiable": sp.verifiable,
            "model_recall_20": m_rec,
            "rules_recall_20": r_rec,
            "model_order_digest": m_fd.order_digest,
            "rules_order_digest": r_fd.order_digest,
            "lift": lift,
            "model_brier": m_brier,
            "rules_brier": r_brier,
            "reason": win_reason,
        })
    return {
        "windows": window_reports,
        "valid_windows": len(lifts),
        "empty_denominators": empty_denoms,
        "missing_timing_windows": missing_timing,
        "unverifiable_windows": unverifiable,
        "mean_lift": round(sum(lifts) / len(lifts), 6) if lifts else 0.0,
        "mean_model_brier": round(sum(model_briers) / len(model_briers), 6) if model_briers else 1.0,
        "mean_rules_brier": round(sum(rules_briers) / len(rules_briers), 6) if rules_briers else 1.0,
        "degraded_windows": degraded,
    }


def _check_promotion_eligibility(
    snapshot: qa_dataset.DatasetSnapshot,
    ev: dict[str, Any],
    *,
    min_samples: int,
    min_positives: int,
    required_windows: int,
    min_lift_pp: float,
) -> list[str]:
    reasons: list[str] = []
    if snapshot.window.samples < min_samples:
        reasons.append(f"insufficient_samples:{snapshot.window.samples}<{min_samples}")
    if snapshot.window.positives < min_positives:
        reasons.append(f"insufficient_positives:{snapshot.window.positives}<{min_positives}")
    if ev.get("missing_timing_windows", 0) > 0:
        reasons.append(f"missing_timing:{ev['missing_timing_windows']}")
    if ev["empty_denominators"] > 0:
        reasons.append(f"empty_positive_denominator:{ev['empty_denominators']}")
    if ev.get("unverifiable_windows", 0) > 0:
        reasons.append(f"unverifiable_windows:{ev['unverifiable_windows']}")
    if ev["valid_windows"] < required_windows:
        reasons.append(f"insufficient_windows:{ev['valid_windows']}<{required_windows}")
    if ev["mean_lift"] < min_lift_pp:
        reasons.append(f"lift_below_threshold:{ev['mean_lift']}<{min_lift_pp}")
    if ev["mean_model_brier"] > ev["mean_rules_brier"]:
        reasons.append(f"brier_worse_than_rules:{ev['mean_model_brier']}>{ev['mean_rules_brier']}")
    if ev["degraded_windows"] >= MAX_DEGRADED_WINDOWS:
        reasons.append(f"degraded_windows:{ev['degraded_windows']}>={MAX_DEGRADED_WINDOWS}")
    return reasons


def train_and_evaluate(
    root: Path,
    snapshot: qa_dataset.DatasetSnapshot,
    *,
    mode: str = "shadow",
    l2_penalty: float = 1.0,
    min_samples: int = MIN_LABELED_SAMPLES,
    min_positives: int = MIN_POSITIVES,
    required_windows: int = REQUIRED_WINDOWS,
    min_window_positives: int = MIN_WINDOW_POSITIVES,
    min_lift_pp: float = MIN_RECALL_LIFT_PP,
    rollback_model_id: str | None = None,
    source_digest: str | None = None,
) -> tuple[ModelArtifact, ModelCard]:
    """Train on snapshot, evaluate forward windows, and enforce shadow-before-promotion gates."""
    if mode not in VALID_MODES:
        raise ValueError(f"Unsupported model mode: {mode!r}")
    if not _is_finite_num(l2_penalty) or float(l2_penalty) <= 0.0:
        raise ValueError("l2_penalty must be a positive finite number")
    project = canonical_project_id(Path(root).resolve())
    ev = _evaluate_forward_windows(
        snapshot,
        l2_penalty=float(l2_penalty),
        required_windows=required_windows,
        min_window_positives=min_window_positives,
    )
    ineligible_reasons = _check_promotion_eligibility(
        snapshot,
        ev,
        min_samples=min_samples,
        min_positives=min_positives,
        required_windows=required_windows,
        min_lift_pp=min_lift_pp,
    )
    eligible = len(ineligible_reasons) == 0
    eff_mode = "shadow" if (mode == "active" and not eligible) else mode
    fit = fit_logistic_regression(snapshot.labeled, l2_penalty=float(l2_penalty))
    id_seed = (
        f"{project}:{qa_dataset.FEATURE_SCHEMA_VERSION}:{snapshot.window.digest}:"
        f"{snapshot.window.samples}:{snapshot.window.positives}:{float(l2_penalty)}"
    )
    model_id = f"lr-{hashlib.sha256(id_seed.encode('utf-8')).hexdigest()[:16]}"
    metrics = {**ev, "eligible": eligible, "ineligible_reasons": ineligible_reasons}
    train_win = asdict(snapshot.window)
    if source_digest:
        train_win["source_digest"] = source_digest
    payload: dict[str, Any] = {
        "schema": MODEL_SCHEMA_VERSION,
        "model_id": model_id,
        "project": project,
        "feature_schema": qa_dataset.FEATURE_SCHEMA_VERSION,
        "feature_names": list(qa_dataset.FEATURE_NAMES),
        "weights": fit["weights"],
        "bias": fit["bias"],
        "feature_means": fit["feature_means"],
        "feature_stds": fit["feature_stds"],
        "l2_penalty": float(l2_penalty),
        "mode": eff_mode,
        "training_window": train_win,
        "metrics": metrics,
        "rollback_model_id": rollback_model_id,
        "created_utc": snapshot.window.cutoff,
    }
    digest = _compute_artifact_digest(payload)
    artifact = ModelArtifact(
        schema=MODEL_SCHEMA_VERSION,
        model_id=model_id,
        project=project,
        feature_schema=qa_dataset.FEATURE_SCHEMA_VERSION,
        feature_names=qa_dataset.FEATURE_NAMES,
        weights=fit["weights"],
        bias=fit["bias"],
        feature_means=fit["feature_means"],
        feature_stds=fit["feature_stds"],
        l2_penalty=float(l2_penalty),
        mode=eff_mode,
        training_window=train_win,
        metrics=metrics,
        rollback_model_id=rollback_model_id,
        created_utc=snapshot.window.cutoff,
        artifact_digest=digest,
    )
    card = ModelCard(
        model_id=model_id,
        lift=float(ev["mean_lift"]),
        brier=float(ev["mean_model_brier"]),
        eligible=eligible,
    )
    return artifact, card


def is_model_stale_for_labels(root: Path, artifact: ModelArtifact) -> bool:
    """Return True when a model's training window digest or label source_digest is missing or stale."""
    bound_digest = str(artifact.training_window.get("digest") or "").strip()
    if not bound_digest:
        return True
    bound_src = str(artifact.training_window.get("source_digest") or "").strip()
    try:
        reconciled = qa_dataset.reconcile_effective_labels(root)
        if bound_src:
            return bound_src != reconciled.source_digest
        from tools.orchestration import qa_diagnosis

        return bool(qa_diagnosis.load_triage_ledger(root))
    except (OSError, ValueError, json.JSONDecodeError):
        return True


def _models_dir(root: Path) -> Path:
    return Path(root).resolve() / _MODELS_REL


def _default_registry_slot() -> dict[str, Any]:
    return {
        "mode": "disabled",
        "active_model_id": None,
        "previous_model_id": None,
        "shadow_model_id": None,
        "updated_utc": "",
    }


def _default_registry() -> dict[str, Any]:
    return {"schema": MODEL_SCHEMA_VERSION, **_default_registry_slot(), "envs": {}}


def _normalize_slot(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or raw.get("mode") not in VALID_MODES:
        return _default_registry_slot()
    return {
        "mode": str(raw["mode"]),
        "active_model_id": raw.get("active_model_id"),
        "previous_model_id": raw.get("previous_model_id"),
        "shadow_model_id": raw.get("shadow_model_id"),
        "updated_utc": str(raw.get("updated_utc") or ""),
    }


def _load_raw_registry(root: Path) -> dict[str, Any]:
    reg_path = _models_dir(root) / "registry.json"
    if not reg_path.is_file():
        return _default_registry()
    try:
        data = json.loads(reg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _default_registry()
    if not isinstance(data, dict) or data.get("mode") not in VALID_MODES:
        return _default_registry()
    raw_envs = data.get("envs")
    envs: dict[str, dict[str, Any]] = {}
    if isinstance(raw_envs, dict):
        for k, v in raw_envs.items():
            if isinstance(k, str) and k and isinstance(v, dict) and v.get("mode") in VALID_MODES:
                envs[k] = _normalize_slot(v)
    return {"schema": MODEL_SCHEMA_VERSION, **_normalize_slot(data), "envs": envs}


def load_model_registry(root: Path, *, env: str | None = None) -> dict[str, Any]:
    """Read model registry read-only; default to disabled rules baseline if absent or corrupt."""
    raw = _load_raw_registry(root)
    if isinstance(env, str) and env and env in raw["envs"]:
        return {"schema": MODEL_SCHEMA_VERSION, **raw["envs"][env], "envs": raw["envs"]}
    return raw


def _validate_artifact_dict(data: Any, expected_project: str) -> ModelArtifact | None:
    if not isinstance(data, dict):
        return None
    if data.get("schema") != MODEL_SCHEMA_VERSION:
        return None
    if data.get("project") != expected_project:
        return None
    if data.get("feature_schema") != qa_dataset.FEATURE_SCHEMA_VERSION:
        return None
    declared_digest = str(data.get("artifact_digest") or "")
    if not declared_digest or _compute_artifact_digest(data) != declared_digest:
        return None
    weights = data.get("weights")
    means = data.get("feature_means")
    stds = data.get("feature_stds")
    if not isinstance(weights, dict) or not isinstance(means, dict) or not isinstance(stds, dict):
        return None
    if not _is_finite_num(data.get("bias")) or not _is_finite_num(data.get("l2_penalty")):
        return None
    for name in qa_dataset.FEATURE_NAMES:
        if not _is_finite_num(weights.get(name)) or not _is_finite_num(means.get(name)) or not _is_finite_num(stds.get(name)):
            return None
        if float(stds[name]) <= 0.0:
            return None
    return ModelArtifact(
        schema=MODEL_SCHEMA_VERSION,
        model_id=str(data["model_id"]),
        project=str(data["project"]),
        feature_schema=str(data["feature_schema"]),
        feature_names=tuple(str(x) for x in data.get("feature_names") or qa_dataset.FEATURE_NAMES),
        weights={k: float(weights[k]) for k in qa_dataset.FEATURE_NAMES},
        bias=float(data["bias"]),
        feature_means={k: float(means[k]) for k in qa_dataset.FEATURE_NAMES},
        feature_stds={k: float(stds[k]) for k in qa_dataset.FEATURE_NAMES},
        l2_penalty=float(data["l2_penalty"]),
        mode=str(data.get("mode") or "shadow"),
        training_window=dict(data.get("training_window") or {}),
        metrics=dict(data.get("metrics") or {}),
        rollback_model_id=data.get("rollback_model_id"),
        created_utc=str(data.get("created_utc") or ""),
        artifact_digest=declared_digest,
    )


def _update_slot_for_save(
    slot: dict[str, Any],
    artifact: ModelArtifact,
    *,
    target_mode: str,
    persist_mode: str | None,
    now_utc: str,
) -> dict[str, Any]:
    current_id = slot.get("active_model_id")
    if target_mode == "shadow":
        explicit_demote = persist_mode == "shadow" and current_id == artifact.model_id
        if slot.get("mode") == "active" and current_id and not explicit_demote:
            return {**slot, "shadow_model_id": artifact.model_id, "updated_utc": now_utc}
        return {
            "mode": "shadow",
            "active_model_id": artifact.model_id,
            "previous_model_id": current_id if (current_id and current_id != artifact.model_id) else slot.get("previous_model_id"),
            "shadow_model_id": artifact.model_id,
            "updated_utc": now_utc,
        }
    prev_id = current_id if (current_id and current_id != artifact.model_id) else artifact.rollback_model_id or slot.get("previous_model_id")
    return {
        "mode": target_mode,
        "active_model_id": artifact.model_id,
        "previous_model_id": prev_id,
        "shadow_model_id": slot.get("shadow_model_id"),
        "updated_utc": now_utc,
    }


def save_model_artifact(
    root: Path,
    artifact: ModelArtifact,
    *,
    persist_mode: str | None = None,
    env: str | None = None,
) -> Path:
    """Atomically write data-only JSON model artifact and update registry metadata."""
    if not _SAFE_MODEL_ID_RE.fullmatch(artifact.model_id):
        raise ValueError(f"Invalid model_id: {artifact.model_id!r}")
    target_mode = persist_mode if persist_mode is not None else artifact.mode
    if target_mode not in VALID_MODES:
        raise ValueError(f"Unsupported model mode: {target_mode!r}")
    resolved = Path(root).resolve()
    models_dir = _models_dir(resolved)
    art_path = models_dir / f"{artifact.model_id}.json"
    payload = asdict(artifact)
    payload["feature_names"] = list(artifact.feature_names)
    payload["mode"] = target_mode
    payload["artifact_digest"] = _compute_artifact_digest(payload)
    _atomic_write_json(art_path, payload)

    raw_reg = _load_raw_registry(resolved)
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(env, str) and env:
        existing_slot = raw_reg["envs"].get(env) or _default_registry_slot()
        raw_reg["envs"][env] = _update_slot_for_save(existing_slot, artifact, target_mode=target_mode, persist_mode=persist_mode, now_utc=now_utc)
        new_reg = raw_reg
    else:
        updated_slot = _update_slot_for_save(raw_reg, artifact, target_mode=target_mode, persist_mode=persist_mode, now_utc=now_utc)
        new_reg = {"schema": MODEL_SCHEMA_VERSION, **updated_slot, "envs": raw_reg["envs"]}
    _atomic_write_json(models_dir / "registry.json", new_reg)
    return art_path


def load_model_artifact(root: Path, model_id: str | None = None, *, env: str | None = None) -> ModelArtifact | None:
    """Load and cryptographically verify a project-scoped model artifact read-only."""
    resolved = Path(root).resolve()
    eff_id = model_id
    if eff_id is None:
        eff_id = load_model_registry(resolved, env=env).get("active_model_id")
    if not isinstance(eff_id, str) or not _SAFE_MODEL_ID_RE.fullmatch(eff_id):
        return None
    art_path = _models_dir(resolved) / f"{eff_id}.json"
    if not art_path.is_file():
        return None
    try:
        raw = json.loads(art_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return _validate_artifact_dict(raw, canonical_project_id(resolved))


def rollback_model(root: Path, *, env: str | None = None) -> dict[str, Any]:
    """Roll back to the previous verified valid model, or disable ranking to rules baseline."""
    resolved = Path(root).resolve()
    raw_reg = _load_raw_registry(resolved)
    target_slot = raw_reg["envs"].get(env, _default_registry_slot()) if (isinstance(env, str) and env and env in raw_reg["envs"]) else raw_reg
    prev_id = target_slot.get("previous_model_id")
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(prev_id, str) and load_model_artifact(resolved, prev_id) is not None:
        new_slot = {"mode": "active", "active_model_id": prev_id, "previous_model_id": None, "shadow_model_id": None, "updated_utc": now_utc}
    else:
        new_slot = {"mode": "disabled", "active_model_id": None, "previous_model_id": None, "shadow_model_id": None, "updated_utc": now_utc}
    if isinstance(env, str) and env:
        raw_reg["envs"][env] = new_slot
        _atomic_write_json(_models_dir(resolved) / "registry.json", raw_reg)
        return {"rolled_back": True, "schema": MODEL_SCHEMA_VERSION, **new_slot, "envs": raw_reg["envs"]}
    new_reg = {"schema": MODEL_SCHEMA_VERSION, **new_slot, "envs": raw_reg["envs"]}
    _atomic_write_json(_models_dir(resolved) / "registry.json", new_reg)
    return {"rolled_back": True, **new_reg}


def evaluate_drift_and_rollback(
    root: Path,
    artifact: ModelArtifact,
    window_lifts: Sequence[float],
    window_brier_deltas: Sequence[float],
) -> dict[str, Any]:
    """Detect >= 2 degraded forward windows and automatically roll back to prior model or rules."""
    degraded = sum(
        1 for lift, bdelta in zip(window_lifts, window_brier_deltas)
        if float(lift) < 0.0 or float(bdelta) > 0.0
    )
    if degraded >= MAX_DEGRADED_WINDOWS:
        rb = rollback_model(root)
        return {"drifted": True, "degraded_windows": degraded, "model_id": artifact.model_id, **rb}
    return {"drifted": False, "degraded_windows": degraded, "model_id": artifact.model_id, "rolled_back": False}


@dataclass(frozen=True)
class ShadowRankComparison:
    """Equal-budget comparison between leakage-free shadow ordering and deterministic rules."""

    candidate_sha: str
    evidence_digest: str
    status: str
    mode: str
    model_version: str
    env: str
    training_cutoff: str
    budget_ms: float
    shadow_order: tuple[str, ...]
    baseline_order: tuple[str, ...]
    recall: float | None
    baseline_recall: float | None
    recall_lift: float | None
    fallback_to_deterministic: bool
    fallback_reason: str
    exclusions: dict[str, int]


def _recall_at_exact_budget(
    samples: Sequence[qa_dataset.DatasetSample],
    scores: Sequence[float],
    budget_ms: float,
) -> tuple[float | None, tuple[str, ...]]:
    ordered_pairs = sorted(
        zip(samples, scores),
        key=lambda pair: (-float(pair[1]), pair[0].file_path, pair[0].case_id),
    )
    order = tuple(s.file_path for s, _ in ordered_pairs)
    positives = sum(1 for s in samples if int(s.label or 0) == 1)
    if positives == 0 or budget_ms <= 0:
        return None, order
    if any(s.duration_ms is None or not _is_finite_num(s.duration_ms) or int(s.duration_ms) <= 0 for s in samples):
        return None, order
    spent = 0.0
    found = 0
    for s, _ in ordered_pairs:
        dur = float(s.duration_ms or 0)
        if spent + dur > budget_ms:
            break
        spent += dur
        if int(s.label or 0) == 1:
            found += 1
    return round(found / positives, 6), order


def _shadow_digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def evaluate_shadow_ranking(
    root: Path,
    *,
    snapshot: qa_dataset.DatasetSnapshot | None = None,
    eval_samples: Sequence[qa_dataset.DatasetSample] | None = None,
    candidate_sha: str = "",
    env: str = "",
    budget_ms: float | None = None,
    budget_fraction: float = DEFAULT_BUDGET_FRACTION,
    model_artifact: ModelArtifact | None = None,
    min_samples: int = MIN_LABELED_SAMPLES,
    min_positives: int = MIN_POSITIVES,
) -> ShadowRankComparison:
    """Compare shadow ordering against deterministic baseline at identical elapsed-time budget."""
    resolved = Path(root).resolve()
    snap = snapshot if snapshot is not None else qa_dataset.build_chronological_dataset(resolved, env=env or None)
    cutoff_utc = snap.window.cutoff
    cutoff_ns = qa_dataset.parse_utc_ns(cutoff_utc) if cutoff_utc else 0
    eval_rows = tuple(eval_samples or ())
    excl_keys = {(str(s.revision), str(s.case_id)) for s in eval_rows}
    clean_train, excl = qa_dataset.filter_leakage_free_training(
        snap.labeled,
        cutoff_ns=cutoff_ns,
        env=env or None,
        excluded_failure_keys=excl_keys,
    )
    positives = sum(1 for s in clean_train if int(s.label or 0) == 1)
    baseline_scores = [float(s.rules_score) for s in eval_rows]
    total_eval_ms = sum(float(s.duration_ms or 0) for s in eval_rows if s.duration_ms and s.duration_ms > 0)
    eff_budget = float(budget_ms) if budget_ms is not None else round(total_eval_ms * float(budget_fraction), 4)
    base_rec, base_order = _recall_at_exact_budget(eval_rows, baseline_scores, eff_budget)

    fallback_reason = ""
    if model_artifact is not None and is_model_stale_for_labels(resolved, model_artifact):
        fallback_reason = "stale_labels"
    elif len(clean_train) < min_samples or positives < min_positives:
        fallback_reason = "sparse_labels"

    if fallback_reason:
        model_ver = model_artifact.model_id if model_artifact is not None else "rules_baseline"
        status = "deterministic_fallback"
        payload = {
            "candidate_sha": candidate_sha, "env": env, "training_cutoff": cutoff_utc,
            "model_version": model_ver, "budget_ms": eff_budget, "status": status,
            "fallback_reason": fallback_reason, "exclusions": excl, "baseline_order": list(base_order),
        }
        return ShadowRankComparison(
            candidate_sha=candidate_sha, evidence_digest=_shadow_digest(payload), status=status,
            mode="deterministic_fallback", model_version=model_ver, env=env, training_cutoff=cutoff_utc,
            budget_ms=eff_budget, shadow_order=base_order, baseline_order=base_order,
            recall=base_rec, baseline_recall=base_rec, recall_lift=0.0 if base_rec is not None else None,
            fallback_to_deterministic=True, fallback_reason=fallback_reason, exclusions=excl,
        )

    if model_artifact is not None:
        shadow_scores = [predict_probability(model_artifact, s.features)[0] for s in eval_rows]
        model_ver = model_artifact.model_id
    else:
        fit = fit_logistic_regression(clean_train)
        shadow_scores = [_score_with_fit(fit, s.features)[0] for s in eval_rows]
        model_ver = f"shadow-{snap.window.digest[:12]}"

    shadow_rec, shadow_order = _recall_at_exact_budget(eval_rows, shadow_scores, eff_budget)
    status = "insufficient_eval" if (not eval_rows or eff_budget <= 0 or shadow_rec is None or base_rec is None) else "shadow_scored"
    lift = round(shadow_rec - base_rec, 6) if (shadow_rec is not None and base_rec is not None) else None
    payload = {
        "candidate_sha": candidate_sha, "env": env, "training_cutoff": cutoff_utc,
        "model_version": model_ver, "budget_ms": eff_budget, "status": status,
        "recall": shadow_rec, "baseline_recall": base_rec, "exclusions": excl,
        "shadow_order": list(shadow_order), "baseline_order": list(base_order),
    }
    return ShadowRankComparison(
        candidate_sha=candidate_sha, evidence_digest=_shadow_digest(payload), status=status,
        mode="shadow", model_version=model_ver, env=env, training_cutoff=cutoff_utc,
        budget_ms=eff_budget, shadow_order=shadow_order, baseline_order=base_order,
        recall=shadow_rec, baseline_recall=base_rec, recall_lift=lift,
        fallback_to_deterministic=False, fallback_reason="", exclusions=excl,
    )
