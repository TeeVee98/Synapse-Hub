#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/context/paired_provider_benchmark.py — 5-Category Paired-Provider Token Benchmark Harness
-----------------------------------------------------------------------------------------------
Evaluates single-variable token optimizations across 5 diverse QA/engineering task categories:
  1. code_navigation   (optimization_toggle: context_slice)
  2. ci_log_triage     (optimization_toggle: log_distill)
  3. tool_heavy_flow   (optimization_toggle: cache_prefix)
  4. long_conversation (optimization_toggle: trajectory_masking)
  5. retrieval         (optimization_toggle: dynamic_budget)

Strictly enforces scientific provenance:
  - `--live`: invokes `execute_stdlib_gateway_call` with `network_opt_in=True` and captures
    immutable SHA-256 hashed raw usage receipts (`provider_observed=True`).
  - `--replay-receipts <dir>`: re-verifies immutable raw provider receipts offline (`provider_observed=True`).
  - `--dry-run` (default offline): exercises workload transforms & estimator contracts locally with
    `provider_observed=False` and `measurement_kind="offline_dry_run"`.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace as dc_replace
from datetime import datetime, timezone
import hashlib
import importlib
import json
import logging
import os
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_logger = logging.getLogger(__name__)

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.core.provider_usage_adapter import (
    CacheEconomicsDTO,
    ProviderUsageRecord,
    TokenSavingsTaxonomyDTO,
    compare_paired_provider_runs,
    get_repo_version_and_commit,
)
from tools.core.token_estimator import estimate_with_provenance, get_estimator_info

DEFAULT_CATEGORIES: Tuple[str, ...] = (
    "code_navigation",
    "ci_log_triage",
    "tool_heavy_flow",
    "long_conversation",
    "retrieval",
)

DEFAULT_RECEIPTS_DIR = os.path.join(_REPO_ROOT, ".synapse", "benchmarks", "receipts")


@dataclass(frozen=True)
class QualityEvaluationDTO:
    passed: bool
    correctness_score: float
    assertion_coverage: float
    localization_accuracy: float
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PairedBenchmarkTrialDTO:
    trial_id: str
    category: str
    optimization_toggle: str
    provider: str
    model: str
    commit_sha: str
    context_hash: str
    decoding_config_hash: str
    tool_schema_hash: str
    baseline_quality: QualityEvaluationDTO
    optimized_quality: QualityEvaluationDTO
    taxonomy: TokenSavingsTaxonomyDTO
    latency_delta_ms: float
    cost_delta_usd: Optional[float]
    receipt_path: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


CATEGORY_WORKLOADS: Dict[str, Dict[str, Any]] = {
    "code_navigation": {
        "optimization_toggle": "context_slice",
        "baseline_prompt": (
            "Locate the authentication retry guard and return its exact symbol name.\n"
            + "\n".join(f"def helper_{i}(value: int) -> int:\n    return value + {i}" for i in range(45))
            + "\ndef verify_auth_retry_guard(attempts: int) -> bool:\n    return attempts < 3\n"
        ),
        "optimized_prompt": (
            "Locate the authentication retry guard and return its exact symbol name.\n"
            "AST Skeleton:\n- def verify_auth_retry_guard(attempts: int) -> bool [L91-L92]\n"
        ),
        "expected_marker": "verify_auth_retry_guard",
        "required_assertions": ["verify_auth_retry_guard", "attempts"],
        "localization_anchors": ["verify_auth_retry_guard"],
        "forbidden_markers": ["symbol not found"],
    },
    "ci_log_triage": {
        "optimization_toggle": "log_distill",
        "baseline_prompt": (
            "Identify the root cause test failure.\n"
            + "\n".join(f"[INFO] Running step {i}: status=OK latency=12ms" for i in range(60))
            + "\nFAILED tests/test_checkout.py::test_refund_idempotency - AssertionError: expected 200 got 409\n"
        ),
        "optimized_prompt": (
            "Identify the root cause test failure.\n"
            "Distilled failure block (60 INFO lines omitted):\n"
            "FAILED tests/test_checkout.py::test_refund_idempotency - AssertionError: expected 200 got 409\n"
        ),
        "expected_marker": "test_refund_idempotency",
        "required_assertions": ["AssertionError", "409"],
        "localization_anchors": ["tests/test_checkout.py", "test_refund_idempotency"],
        "forbidden_markers": ["ALL TESTS PASSED"],
    },
    "tool_heavy_flow": {
        "optimization_toggle": "cache_prefix",
        "baseline_prompt": (
            "System Policy:\n" + ("Always enforce strict UTF-8 and Truth Anchor invariants.\n" * 80)
            + "\nTask: Validate schema contract for invoice endpoint."
        ),
        "optimized_prompt": (
            "System Policy:\n" + ("Always enforce strict UTF-8 and Truth Anchor invariants.\n" * 80)
            + "\n<!-- DYNAMIC_PROMPT_BOUNDARY -->\nTask: Validate schema contract for invoice endpoint."
        ),
        "expected_marker": "invoice",
        "required_assertions": ["schema contract", "invoice"],
        "localization_anchors": ["invoice"],
        "forbidden_markers": [],
    },
    "long_conversation": {
        "optimization_toggle": "trajectory_masking",
        "baseline_prompt": (
            "Turn 1 tool output:\n"
            + "\n".join(f"row_{i}: status=PASSED elapsed=5ms" for i in range(55))
            + "\nTurn 4 question: Which single row failed?\nrow_56: ERROR timeout on payment gateway"
        ),
        "optimized_prompt": (
            "[Observation Masked: run_suite -> 55 lines. Summary: Execution passed. Full log: file://turn_1.log]\n"
            "Turn 4 question: Which single row failed?\nrow_56: ERROR timeout on payment gateway"
        ),
        "expected_marker": "row_56",
        "required_assertions": ["ERROR", "timeout"],
        "localization_anchors": ["row_56"],
        "forbidden_markers": ["no row failed"],
    },
    "retrieval": {
        "optimization_toggle": "dynamic_budget",
        "baseline_prompt": (
            "Retrieve the exact invariant number governing UTF-8 No BOM in AGENTS.md.\n"
            + "\n".join(f"Section note {i}: standard operational guideline." for i in range(30))
            + "\nInvariant 1: 100% UTF-8 No BOM across all repo/test files."
        ),
        "optimized_prompt": (
            "Retrieve the exact invariant number governing UTF-8 No BOM in AGENTS.md.\n"
            "Invariant 1: 100% UTF-8 No BOM across all repo/test files."
        ),
        "expected_marker": "Invariant 1",
        "required_assertions": ["UTF-8 No BOM", "Invariant 1"],
        "localization_anchors": ["AGENTS.md"],
        "forbidden_markers": ["unknown invariant"],
    },
}


def compute_percentile(values: Sequence[float], pct: float) -> float:
    """Computes deterministic linear-interpolated percentile (e.g., p50 or p95)."""
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return round(ordered[0], 4)
    rank = (max(0.0, min(100.0, pct)) / 100.0) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(len(ordered) - 1, lo + 1)
    frac = rank - lo
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * frac, 4)


def _canonical_hash(payload: Dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def save_immutable_receipt(payload: Dict[str, Any], out_dir: str, trial_id: str) -> str:
    """Writes a SHA-256 sealed immutable receipt JSON file and returns its path."""
    os.makedirs(out_dir, exist_ok=True)
    digest = _canonical_hash(payload)
    envelope = {
        "schema_version": "1.0.0",
        "receipt_sha256": digest,
        "payload": payload,
    }
    safe_name = "".join(c if (c.isalnum() or c in ("-", "_")) else "_" for c in trial_id)
    out_path = os.path.join(out_dir, f"{safe_name}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(envelope, f, indent=2, ensure_ascii=False)
    return out_path


def load_verified_receipt(file_path: str) -> Dict[str, Any]:
    """Loads a receipt JSON envelope and verifies its SHA-256 integrity hash fail-closed."""
    with open(file_path, "r", encoding="utf-8") as f:
        envelope = json.load(f)
    if not isinstance(envelope, dict) or "payload" not in envelope or "receipt_sha256" not in envelope:
        raise ValueError(f"Malformed receipt envelope in {file_path}")
    payload = envelope["payload"]
    expected = str(envelope["receipt_sha256"])
    actual = _canonical_hash(payload)
    if actual != expected:
        raise ValueError(
            f"Receipt integrity verification failed for {file_path}: expected={expected} actual={actual}"
        )
    return dict(payload)


def _record_from_dict(data: Dict[str, Any]) -> ProviderUsageRecord:
    return ProviderUsageRecord(
        provider=str(data["provider"]),
        model=str(data["model"]),
        measurement_kind=str(data["measurement_kind"]),
        provider_reported_input_tokens=int(data["provider_reported_input_tokens"]),
        provider_reported_output_tokens=int(data["provider_reported_output_tokens"]),
        provider_cached_tokens=data.get("provider_cached_tokens"),
        total_provider_tokens=int(data["total_provider_tokens"]),
        timestamp=str(data["timestamp"]),
        version=str(data["version"]),
        commit=str(data["commit"]),
        raw_usage=dict(data.get("raw_usage", {})),
        cache_creation_input_tokens=data.get("cache_creation_input_tokens"),
        latency_ms=data.get("latency_ms"),
        cost_usd=data.get("cost_usd"),
        context_hash=data.get("context_hash"),
        workload_id=data.get("workload_id"),
        decoding_config_hash=data.get("decoding_config_hash"),
        tool_schema_hash=data.get("tool_schema_hash"),
        quality_score=data.get("quality_score"),
        quality_passed=data.get("quality_passed"),
    )


def _quality_from_dict(data: Optional[Dict[str, Any]]) -> QualityEvaluationDTO:
    d = data or {}
    return QualityEvaluationDTO(
        passed=bool(d.get("passed", True)),
        correctness_score=float(d.get("correctness_score", 1.0)),
        assertion_coverage=float(d.get("assertion_coverage", 1.0)),
        localization_accuracy=float(d.get("localization_accuracy", 1.0)),
        notes=str(d.get("notes", "")),
    )


def evaluate_completion_quality(
    output_text: str,
    required_assertions: Sequence[str],
    localization_anchors: Sequence[str],
    forbidden_markers: Sequence[str] = (),
) -> QualityEvaluationDTO:
    """
    Multi-criteria quality scorer computing assertion coverage, localization accuracy,
    forbidden hallucination/false-pass guard, and composite correctness score.
    """
    haystack = (output_text or "").lower()
    req_list = [str(m) for m in required_assertions if str(m).strip()]
    loc_list = [str(m) for m in localization_anchors if str(m).strip()]
    forb_list = [str(m) for m in forbidden_markers if str(m).strip()]

    req_hits = [m for m in req_list if m.lower() in haystack]
    loc_hits = [m for m in loc_list if m.lower() in haystack]
    forb_hits = [m for m in forb_list if m.lower() in haystack]

    assertion_cov = round(len(req_hits) / max(1, len(req_list)), 4) if req_list else 1.0
    loc_acc = round(len(loc_hits) / max(1, len(loc_list)), 4) if loc_list else 1.0
    composite = 0.0 if forb_hits else round((0.5 * assertion_cov) + (0.5 * loc_acc), 4)
    passed = (not forb_hits) and (composite >= 0.80)

    notes_parts: List[str] = []
    if forb_hits:
        notes_parts.append(f"forbidden_hit:{','.join(forb_hits)}")
    missing_req = [m for m in req_list if m not in req_hits]
    if missing_req:
        notes_parts.append(f"missing_assertions:{','.join(missing_req)}")
    missing_loc = [m for m in loc_list if m not in loc_hits]
    if missing_loc:
        notes_parts.append(f"missing_anchors:{','.join(missing_loc)}")
    return QualityEvaluationDTO(
        passed=passed,
        correctness_score=composite,
        assertion_coverage=assertion_cov,
        localization_accuracy=loc_acc,
        notes="; ".join(notes_parts) if notes_parts else "rubric_passed",
    )


def _score_completion_quality(output_text: str, workload: Dict[str, Any]) -> QualityEvaluationDTO:
    return evaluate_completion_quality(
        output_text=output_text,
        required_assertions=workload.get("required_assertions") or [str(workload.get("expected_marker", ""))],
        localization_anchors=workload.get("localization_anchors") or [str(workload.get("expected_marker", ""))],
        forbidden_markers=workload.get("forbidden_markers") or (),
    )


def _aggregate_statistics(trials: List[Dict[str, Any]]) -> Dict[str, Any]:
    in_pcts = [float(t.get("input_reduction_pct", 0.0)) for t in trials]
    out_pcts = [float(t.get("output_reduction_pct", 0.0)) for t in trials]
    cache_pcts = [float(t.get("cache_hit_ratio_pct", 0.0)) for t in trials]
    latencies = [float(t.get("latency_delta_ms", 0.0)) for t in trials]
    accepted_count = sum(1 for t in trials if t.get("accepted"))
    total = len(trials)
    return {
        "input_reduction_p50_pct": compute_percentile(in_pcts, 50.0),
        "input_reduction_p95_pct": compute_percentile(in_pcts, 95.0),
        "input_reduction_min_pct": round(min(in_pcts), 4) if in_pcts else 0.0,
        "input_reduction_max_pct": round(max(in_pcts), 4) if in_pcts else 0.0,
        "output_reduction_p50_pct": compute_percentile(out_pcts, 50.0),
        "output_reduction_p95_pct": compute_percentile(out_pcts, 95.0),
        "cache_hit_ratio_p50_pct": compute_percentile(cache_pcts, 50.0),
        "cache_hit_ratio_p95_pct": compute_percentile(cache_pcts, 95.0),
        "latency_delta_p50_ms": compute_percentile(latencies, 50.0),
        "latency_delta_p95_ms": compute_percentile(latencies, 95.0),
        "quality_parity_pass_rate": round(accepted_count / max(1, total), 4),
    }


def _persist_to_telemetry(telemetry_db_path: Optional[str], trials: List[Dict[str, Any]]) -> None:
    if not telemetry_db_path:
        return
    try:
        from tools.context.token_telemetry import TokenTelemetryStore

        store = TokenTelemetryStore(db_path=telemetry_db_path)
        if hasattr(store, "record_paired_receipt"):
            for trial in trials:
                store.record_paired_receipt(trial)
    except Exception as err:
        _logger.warning("Failed to persist paired benchmark receipts to %s: %s", telemetry_db_path, err)


def _default_live_gateway_executor(req_kwargs: Dict[str, Any]) -> Any:
    """Adapter resolving the stdlib gateway dynamically to preserve context->orchestration acyclicity."""
    gw = importlib.import_module("tools.orchestration.multi_model_gateway")
    req = gw.StdlibGatewayRequestDTO(**req_kwargs)
    return gw.execute_stdlib_gateway_call(req)


def evaluate_paired_benchmark(
    categories: Tuple[str, ...] = DEFAULT_CATEGORIES,
    runs_per_category: int = 3,
    live: bool = False,
    replay_receipts_dir: Optional[str] = None,
    receipts_out_dir: Optional[str] = None,
    telemetry_db_path: Optional[str] = None,
    max_quality_drop: float = 0.05,
) -> Dict[str, Any]:
    """
    Executes or replays paired A/B token benchmarks across diverse categories with
    median/p95 statistics, quality non-regression gating, and 5-bucket taxonomy reporting.
    """
    return _evaluate_paired_benchmark_impl(
        categories=categories,
        runs_per_category=runs_per_category,
        live=live,
        replay_receipts_dir=replay_receipts_dir,
        receipts_out_dir=receipts_out_dir,
        telemetry_db_path=telemetry_db_path,
        max_quality_drop=max_quality_drop,
        model_id=os.environ.get("SYNAPSE_BENCHMARK_MODEL", "gemini-4-neon"),
        gateway_executor=None,
    )


def _evaluate_paired_benchmark_impl(
    categories: Tuple[str, ...] = DEFAULT_CATEGORIES,
    runs_per_category: int = 3,
    live: bool = False,
    replay_receipts_dir: Optional[str] = None,
    receipts_out_dir: Optional[str] = None,
    telemetry_db_path: Optional[str] = None,
    max_quality_drop: float = 0.05,
    model_id: str = "gemini-4-neon",
    gateway_executor: Optional[Callable[[Dict[str, Any]], Any]] = None,
) -> Dict[str, Any]:
    """
    Executes or replays paired A/B token benchmarks across diverse categories with
    median/p95 statistics, quality non-regression gating, and 5-bucket taxonomy reporting.
    """
    invalid = [c for c in categories if c not in CATEGORY_WORKLOADS]
    if invalid:
        raise ValueError(f"Unsupported benchmark categories: {invalid}. Valid: {list(DEFAULT_CATEGORIES)}")
    if runs_per_category < 1:
        raise ValueError(f"runs_per_category must be >= 1, got {runs_per_category}")

    version, commit = get_repo_version_and_commit(_REPO_ROOT)
    est_info = get_estimator_info()
    now_iso = datetime.now(timezone.utc).isoformat()
    category_set = set(categories)
    trial_dicts: List[Dict[str, Any]] = []

    # Mode 1: Replay verified immutable provider receipts
    if replay_receipts_dir is not None:
        if not os.path.isdir(replay_receipts_dir):
            raise ValueError(f"Replay receipts directory does not exist: {replay_receipts_dir}")
        json_files = sorted(
            os.path.join(replay_receipts_dir, name)
            for name in os.listdir(replay_receipts_dir)
            if name.endswith(".json")
        )
        if not json_files:
            raise ValueError(f"No receipt JSON files found in {replay_receipts_dir}")

        for fpath in json_files:
            payload = load_verified_receipt(fpath)
            cat = str(payload.get("category", ""))
            if category_set and cat not in category_set:
                continue
            base_rec = _record_from_dict(payload["baseline"])
            opt_rec = _record_from_dict(payload["optimized"])
            comp = compare_paired_provider_runs(
                base_rec,
                opt_rec,
                enforce_parity=True,
                max_quality_drop=max_quality_drop,
            )
            base_q = _quality_from_dict(payload.get("baseline_quality"))
            opt_q = _quality_from_dict(payload.get("optimized_quality"))
            tax_dict = comp["taxonomy"]
            ce_dict = tax_dict.get("cache_economics")
            cache_econ = (
                CacheEconomicsDTO(
                    prefix_tokens=int(ce_dict["prefix_tokens"]),
                    provider_cached_tokens=int(ce_dict["provider_cached_tokens"]),
                    cache_creation_tokens=int(ce_dict["cache_creation_tokens"]),
                    cache_hit_ratio_pct=float(ce_dict["cache_hit_ratio_pct"]),
                    estimated_cache_discount_usd=ce_dict.get("estimated_cache_discount_usd"),
                )
                if ce_dict
                else None
            )
            tax_dto = TokenSavingsTaxonomyDTO(
                measurement_kind="paired_provider_observed",
                provider_observed=True,
                input_tokens_avoided=int(tax_dict["input_tokens_avoided"]),
                cache_economics=cache_econ,
                output_thinking_tokens_avoided=int(tax_dict["output_thinking_tokens_avoided"]),
                avoided_disk_io_bytes=int(tax_dict["avoided_disk_io_bytes"]),
                offline_estimated_tokens_saved=0,
            )
            trial_dto = PairedBenchmarkTrialDTO(
                trial_id=str(payload["trial_id"]),
                category=cat,
                optimization_toggle=str(payload["optimization_toggle"]),
                provider=base_rec.provider,
                model=base_rec.model,
                commit_sha=str(payload.get("commit_sha", commit)),
                context_hash=str(payload.get("context_hash", "")),
                decoding_config_hash=str(payload.get("decoding_config_hash", "")),
                tool_schema_hash=str(payload.get("tool_schema_hash", "")),
                baseline_quality=base_q,
                optimized_quality=opt_q,
                taxonomy=tax_dto,
                latency_delta_ms=float(comp["latency_delta_ms"] or 0.0),
                cost_delta_usd=comp["cost_delta_usd"],
                receipt_path=fpath,
            )
            row = trial_dto.to_dict()
            row.update(
                {
                    "input_reduction_pct": comp["input_reduction_pct"],
                    "output_reduction_pct": comp["output_reduction_pct"],
                    "cache_hit_ratio_pct": comp["cache_hit_ratio_pct"],
                    "quality_parity_passed": comp["quality_parity_passed"],
                    "accepted": comp["accepted"],
                }
            )
            trial_dicts.append(row)

        if not trial_dicts:
            raise ValueError(f"No matching category receipts found in {replay_receipts_dir} for {categories}")

        stats = _aggregate_statistics(trial_dicts)
        total_in_avoided = sum(int(t["taxonomy"]["input_tokens_avoided"]) for t in trial_dicts)
        total_out_avoided = sum(int(t["taxonomy"]["output_thinking_tokens_avoided"]) for t in trial_dicts)
        total_cached = sum(int((t["taxonomy"].get("cache_economics") or {}).get("provider_cached_tokens", 0)) for t in trial_dicts)
        total_prefix = sum(int((t["taxonomy"].get("cache_economics") or {}).get("prefix_tokens", 0)) for t in trial_dicts)
        total_cache_create = sum(int((t["taxonomy"].get("cache_economics") or {}).get("cache_creation_tokens", 0)) for t in trial_dicts)
        summary_tax = TokenSavingsTaxonomyDTO(
            measurement_kind="paired_provider_observed",
            provider_observed=True,
            input_tokens_avoided=total_in_avoided,
            cache_economics=CacheEconomicsDTO(
                prefix_tokens=total_prefix,
                provider_cached_tokens=total_cached,
                cache_creation_tokens=total_cache_create,
                cache_hit_ratio_pct=stats["cache_hit_ratio_p50_pct"],
            ),
            output_thinking_tokens_avoided=total_out_avoided,
            avoided_disk_io_bytes=0,
            offline_estimated_tokens_saved=0,
        )
        _persist_to_telemetry(telemetry_db_path, trial_dicts)
        return {
            "timestamp": now_iso,
            "version": version,
            "commit": commit,
            "measurement_kind": "paired_provider_observed",
            "provider_observed": True,
            "mode": "replay_receipts",
            "categories": list(categories),
            "trials_count": len(trial_dicts),
            "accepted_trials_count": sum(1 for t in trial_dicts if t["accepted"]),
            "statistics": stats,
            "taxonomy_summary": summary_tax.to_dict(),
            "estimator_info": est_info,
            "trials": trial_dicts,
        }

    # Mode 2: Live paired provider execution via injected or dynamically resolved gateway adapter
    if live:
        executor = gateway_executor or _default_live_gateway_executor
        out_dir = receipts_out_dir or DEFAULT_RECEIPTS_DIR
        for cat in categories:
            wl = CATEGORY_WORKLOADS[cat]
            toggle = wl["optimization_toggle"]
            dec_hash = hashlib.sha256(f"{model_id}:temp=0".encode("utf-8")).hexdigest()[:12]
            sch_hash = hashlib.sha256(f"tools:{cat}".encode("utf-8")).hexdigest()[:12]
            for run_i in range(runs_per_category):
                trial_id = f"live_{cat}_{toggle}_r{run_i + 1}"
                base_resp = executor(
                    {
                        "model_id": model_id,
                        "system_prefix": "You are a concise QA verification assistant.",
                        "user_prompt": wl["baseline_prompt"],
                        "network_opt_in": True,
                        "enable_cache_prefix": False,
                        "enable_dynamic_budget": False,
                        "enable_trajectory_masking": False,
                        "workload_id": f"wl_{cat}",
                        "decoding_config_hash": dec_hash,
                        "tool_schema_hash": sch_hash,
                    }
                )
                opt_resp = executor(
                    {
                        "model_id": model_id,
                        "system_prefix": "You are a concise QA verification assistant.",
                        "user_prompt": wl["optimized_prompt"],
                        "network_opt_in": True,
                        "enable_cache_prefix": (toggle == "cache_prefix"),
                        "enable_dynamic_budget": (toggle == "dynamic_budget"),
                        "enable_trajectory_masking": (toggle == "trajectory_masking"),
                        "workload_id": f"wl_{cat}",
                        "decoding_config_hash": dec_hash,
                        "tool_schema_hash": sch_hash,
                    }
                )
                if not base_resp.success or base_resp.usage_record is None:
                    raise RuntimeError(f"Live baseline call failed for {trial_id}: {base_resp.error_code}")
                if not opt_resp.success or opt_resp.usage_record is None:
                    raise RuntimeError(f"Live optimized call failed for {trial_id}: {opt_resp.error_code}")

                base_q = _score_completion_quality(base_resp.content, wl)
                opt_q = _score_completion_quality(opt_resp.content, wl)
                base_rec = dc_replace(base_resp.usage_record, quality_score=base_q.correctness_score, quality_passed=base_q.passed)
                opt_rec = dc_replace(opt_resp.usage_record, quality_score=opt_q.correctness_score, quality_passed=opt_q.passed)
                comp = compare_paired_provider_runs(base_rec, opt_rec, enforce_parity=True, max_quality_drop=max_quality_drop)

                receipt_payload = {
                    "trial_id": trial_id,
                    "category": cat,
                    "optimization_toggle": toggle,
                    "provider": base_rec.provider,
                    "model": base_rec.model,
                    "commit_sha": commit,
                    "context_hash": opt_rec.context_hash or "",
                    "decoding_config_hash": dec_hash,
                    "tool_schema_hash": sch_hash,
                    "baseline": base_rec.to_dict(),
                    "optimized": opt_rec.to_dict(),
                    "baseline_quality": base_q.to_dict(),
                    "optimized_quality": opt_q.to_dict(),
                }
                receipt_path = save_immutable_receipt(receipt_payload, out_dir, trial_id)
                row = {
                    "trial_id": trial_id,
                    "category": cat,
                    "optimization_toggle": toggle,
                    "provider": base_rec.provider,
                    "model": base_rec.model,
                    "commit_sha": commit,
                    "context_hash": opt_rec.context_hash or "",
                    "decoding_config_hash": dec_hash,
                    "tool_schema_hash": sch_hash,
                    "baseline_quality": base_q.to_dict(),
                    "optimized_quality": opt_q.to_dict(),
                    "taxonomy": comp["taxonomy"],
                    "latency_delta_ms": float(comp["latency_delta_ms"] or 0.0),
                    "cost_delta_usd": comp["cost_delta_usd"],
                    "receipt_path": receipt_path,
                    "input_reduction_pct": comp["input_reduction_pct"],
                    "output_reduction_pct": comp["output_reduction_pct"],
                    "cache_hit_ratio_pct": comp["cache_hit_ratio_pct"],
                    "quality_parity_passed": comp["quality_parity_passed"],
                    "accepted": comp["accepted"],
                }
                trial_dicts.append(row)

        stats = _aggregate_statistics(trial_dicts)
        _persist_to_telemetry(telemetry_db_path, trial_dicts)
        return {
            "timestamp": now_iso,
            "version": version,
            "commit": commit,
            "measurement_kind": "paired_provider_observed",
            "provider_observed": True,
            "mode": "live",
            "categories": list(categories),
            "trials_count": len(trial_dicts),
            "accepted_trials_count": sum(1 for t in trial_dicts if t["accepted"]),
            "statistics": stats,
            "estimator_info": est_info,
            "trials": trial_dicts,
        }

    # Mode 3: Offline Dry-Run (explicitly provider_observed=False)
    for cat in categories:
        wl = CATEGORY_WORKLOADS[cat]
        toggle = wl["optimization_toggle"]
        base_prov = estimate_with_provenance(wl["baseline_prompt"])
        opt_prov = estimate_with_provenance(wl["optimized_prompt"])
        saved = max(0, base_prov.token_count - opt_prov.token_count)
        in_pct = round((saved / max(1, base_prov.token_count)) * 100.0, 2)
        base_q = _score_completion_quality(wl["baseline_prompt"], wl)
        opt_q = _score_completion_quality(wl["optimized_prompt"], wl)
        quality_ok = opt_q.passed and (base_q.correctness_score - opt_q.correctness_score) <= max_quality_drop
        dec_hash = hashlib.sha256(f"{model_id}:offline_dry_run".encode("utf-8")).hexdigest()[:12]
        sch_hash = hashlib.sha256(f"tools:{cat}".encode("utf-8")).hexdigest()[:12]
        ctx_hash = hashlib.sha256(wl["optimized_prompt"].encode("utf-8")).hexdigest()[:16]

        for run_i in range(runs_per_category):
            trial_id = f"dry_{cat}_{toggle}_r{run_i + 1}"
            tax = TokenSavingsTaxonomyDTO(
                measurement_kind="offline_dry_run",
                provider_observed=False,
                input_tokens_avoided=0,
                cache_economics=None,
                output_thinking_tokens_avoided=0,
                avoided_disk_io_bytes=0,
                offline_estimated_tokens_saved=saved,
            )
            dto = PairedBenchmarkTrialDTO(
                trial_id=trial_id,
                category=cat,
                optimization_toggle=toggle,
                provider="offline_dry_run",
                model=model_id,
                commit_sha=commit,
                context_hash=ctx_hash,
                decoding_config_hash=dec_hash,
                tool_schema_hash=sch_hash,
                baseline_quality=base_q,
                optimized_quality=opt_q,
                taxonomy=tax,
                latency_delta_ms=0.0,
                cost_delta_usd=None,
                receipt_path=None,
            )
            row = dto.to_dict()
            row.update(
                {
                    "input_reduction_pct": in_pct,
                    "output_reduction_pct": 0.0,
                    "cache_hit_ratio_pct": 0.0,
                    "quality_parity_passed": quality_ok,
                    "accepted": quality_ok,
                }
            )
            trial_dicts.append(row)

    stats = _aggregate_statistics(trial_dicts)
    total_offline_saved = sum(int(t["taxonomy"]["offline_estimated_tokens_saved"]) for t in trial_dicts)
    summary_tax = TokenSavingsTaxonomyDTO(
        measurement_kind="offline_dry_run",
        provider_observed=False,
        input_tokens_avoided=0,
        cache_economics=None,
        output_thinking_tokens_avoided=0,
        avoided_disk_io_bytes=0,
        offline_estimated_tokens_saved=total_offline_saved,
    )
    return {
        "timestamp": now_iso,
        "version": version,
        "commit": commit,
        "measurement_kind": "offline_dry_run",
        "provider_observed": False,
        "mode": "dry_run",
        "note": "Offline dry-run verifies paired harness contracts and offline token deltas; does NOT represent live provider billing usage.",
        "categories": list(categories),
        "trials_count": len(trial_dicts),
        "accepted_trials_count": sum(1 for t in trial_dicts if t["accepted"]),
        "statistics": stats,
        "taxonomy_summary": summary_tax.to_dict(),
        "estimator_info": est_info,
        "trials": trial_dicts,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="5-Category Paired-Provider Token Benchmark Harness")
    parser.add_argument(
        "--categories",
        nargs="+",
        default=list(DEFAULT_CATEGORIES),
        help="Task categories to evaluate",
    )
    parser.add_argument("--runs", type=int, default=3, help="Repetitions per category")
    parser.add_argument("--live", action="store_true", help="Execute real opt-in live provider calls")
    parser.add_argument("--dry-run", action="store_true", help="Run offline dry-run contract verification")
    parser.add_argument("--replay-receipts", default=None, help="Directory of immutable raw provider receipts to replay")
    parser.add_argument("--receipts-out", default=None, help="Output directory for saved receipts")
    parser.add_argument("--telemetry-db", default=None, help="Optional SQLite telemetry.db path")
    parser.add_argument("--model", default="gemini-4-neon", help="Target model ID for live runs")
    parser.add_argument("--max-quality-drop", type=float, default=0.05, help="Maximum tolerated quality drop")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    result = _evaluate_paired_benchmark_impl(
        categories=tuple(args.categories),
        runs_per_category=args.runs,
        live=bool(args.live and not args.dry_run),
        replay_receipts_dir=args.replay_receipts,
        receipts_out_dir=args.receipts_out,
        telemetry_db_path=args.telemetry_db,
        max_quality_drop=args.max_quality_drop,
        model_id=args.model,
    )
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(
            f"[Paired Benchmark] mode={result['mode']} provider_observed={result['provider_observed']} "
            f"trials={result['trials_count']} accepted={result['accepted_trials_count']} "
            f"p50_in_red={result['statistics']['input_reduction_p50_pct']}% "
            f"p50_cache_hit={result['statistics']['cache_hit_ratio_p50_pct']}%"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
