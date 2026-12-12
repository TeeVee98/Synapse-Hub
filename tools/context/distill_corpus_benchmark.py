#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/context/distill_corpus_benchmark.py — Multi-Framework Log Distiller Corpus Recall Benchmark
-------------------------------------------------------------------------------------------------
Evaluates tools/core/distill_log.py on a versioned multi-framework labeled log corpus
(pytest, playwright, jest, gradle_katalon, generic_runner), measuring:
  - Byte and token reduction percentiles (p50, p95)
  - Critical failure-signal recall (fraction of labeled root-cause signals preserved)
  - Failure-signal precision (fraction of retained lines carrying non-noise diagnostics)
  - Artifact root-cause recoverability (whether omitted/full evidence is recoverable via raw artifact pointer)
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import os
import sys
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.context.paired_provider_benchmark import compute_percentile
from tools.core.distill_log import distill
from tools.core.token_estimator import count_tokens, get_estimator_info

CORPUS_VERSION = "1.0.0"


@dataclass(frozen=True)
class DistillCorpusMetricsDTO:
    corpus_version: str
    frameworks_covered: Tuple[str, ...]
    sample_count: int
    byte_reduction_p50_pct: float
    byte_reduction_p95_pct: float
    token_reduction_p50_pct: float
    token_reduction_p95_pct: float
    failure_signal_recall: float
    failure_signal_precision: float
    artifact_recoverability_rate: float
    estimator_exactness_label: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _build_default_log_corpus() -> List[Dict[str, Any]]:
    """Constructs the versioned multi-framework labeled log corpus."""
    pytest_noise = "\n".join(f"tests/test_smoke_{i}.py::test_ok_{i} PASSED [ {i}% ]" for i in range(1, 95))
    pytest_log = (
        "============================= test session starts ==============================\n"
        f"{pytest_noise}\n"
        "FAILED tests/test_billing.py::test_idempotent_charge - AssertionError: expected status 200 got 409\n"
        "E       AssertionError: expected status 200 got 409\n"
        "E       assert 409 == 200\n"
        "tests/test_billing.py:88: AssertionError\n"
    )

    pw_noise = "\n".join(f"[INFO] [chromium] › tests/ui/nav_{i}.spec.ts:12:5 › navigates view {i} (210ms)" for i in range(1, 85))
    playwright_log = (
        "Running 85 tests using 4 workers\n"
        f"{pw_noise}\n"
        "  1) [chromium] › tests/ui/checkout.spec.ts:44:7 › Checkout flow submits invoice\n"
        "    Error: expect(locator).toBeVisible() failed\n"
        "    Locator: getByTestId('invoice-confirmation-banner')\n"
        "    TimeoutError: locator.waitFor: Timeout 5000ms exceeded.\n"
    )

    jest_noise = "\n".join(f"PASS src/components/Widget{i}.test.tsx (12 ms)" for i in range(1, 90))
    jest_log = (
        f"{jest_noise}\n"
        "FAIL src/services/authClient.test.ts\n"
        "  ● AuthClient › refreshes expired JWT once under concurrency\n"
        "    expect(received).toBe(expected)\n"
        "    Expected: 1\n"
        "    Received: 3\n"
    )

    katalon_noise = "\n".join(
        f"2026-12-11 10:00:{i % 60:02d}.120 INFO  c.k.k.core.webui.keyword - Step {i} PASSED: Clicked menu item"
        for i in range(1, 100)
    )
    katalon_log = (
        "> Task :katalonRun\n"
        f"{katalon_noise}\n"
        "2026-12-11 10:02:14.901 ERROR c.k.k.core.keyword.internal.KeywordMain - "
        "Test Cases/TC_ORDER_042 FAILED because (of) com.kms.katalon.core.exception.StepFailedException: "
        "Unable to verify element 'Object Repository/Order/btn_Confirm' is present\n"
        "FAILURE: Build failed with an exception.\n"
    )

    generic_noise = "\n".join(f"[DEBUG] worker-pool heartbeat tick={i} queue_depth=0 status=ok" for i in range(1, 90))
    generic_log = (
        f"{generic_noise}\n"
        "FATAL: database migration checksum mismatch in migration 20261211_add_receipts.sql\n"
        "RuntimeError: schema migration aborted with exit code 2\n"
    )

    return [
        {
            "id": "CORPUS-PYTEST-01",
            "framework": "pytest",
            "exit_code": 1,
            "raw_log": pytest_log,
            "critical_signals": ["test_idempotent_charge", "AssertionError", "409"],
            "noise_markers": ["test_ok_50 PASSED"],
        },
        {
            "id": "CORPUS-PLAYWRIGHT-01",
            "framework": "playwright",
            "exit_code": 1,
            "raw_log": playwright_log,
            "critical_signals": ["checkout.spec.ts", "toBeVisible", "TimeoutError"],
            "noise_markers": ["nav_40.spec.ts"],
        },
        {
            "id": "CORPUS-JEST-01",
            "framework": "jest",
            "exit_code": 1,
            "raw_log": jest_log,
            "critical_signals": ["authClient.test.ts", "Expected: 1", "Received: 3"],
            "noise_markers": ["Widget45.test.tsx"],
        },
        {
            "id": "CORPUS-GRADLE-KATALON-01",
            "framework": "gradle_katalon",
            "exit_code": 1,
            "raw_log": katalon_log,
            "critical_signals": ["TC_ORDER_042", "StepFailedException", "btn_Confirm"],
            "noise_markers": ["Step 50 PASSED"],
        },
        {
            "id": "CORPUS-GENERIC-01",
            "framework": "generic_runner",
            "exit_code": 2,
            "raw_log": generic_log,
            "critical_signals": ["20261211_add_receipts.sql", "RuntimeError", "exit code 2"],
            "noise_markers": ["heartbeat tick=45"],
        },
    ]


def _load_corpus(corpus_path: Optional[str]) -> Tuple[str, List[Dict[str, Any]]]:
    if corpus_path is None:
        return CORPUS_VERSION, _build_default_log_corpus()
    if not os.path.isfile(corpus_path):
        raise ValueError(f"Log corpus file not found: {corpus_path}")
    with open(corpus_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    samples = data.get("samples") if isinstance(data, dict) else None
    if not isinstance(samples, list) or not samples:
        raise ValueError(f"Log corpus file contains no samples: {corpus_path}")
    return str(data.get("corpus_version", "custom")), samples


def evaluate_distill_corpus_detailed(
    corpus_path: Optional[str] = None,
    token_budget: int = 800,
) -> Dict[str, Any]:
    """Runs distill_log across all corpus samples and returns aggregate metrics plus per-sample details."""
    c_ver, samples = _load_corpus(corpus_path)
    est_info = get_estimator_info()

    byte_reds: List[float] = []
    token_reds: List[float] = []
    recalls: List[float] = []
    precisions: List[float] = []
    recoverabilities: List[float] = []
    frameworks: List[str] = []
    per_sample: List[Dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="synapse_distill_corpus_") as tmpdir:
        for sample in samples:
            sid = str(sample["id"])
            fw = str(sample["framework"])
            raw_log = str(sample["raw_log"])
            exit_code = sample.get("exit_code", 1)
            critical_signals = [str(s) for s in sample.get("critical_signals", [])]
            noise_markers = [str(m) for m in sample.get("noise_markers", [])]

            raw_file = os.path.join(tmpdir, f"{sid}.log")
            with open(raw_file, "w", encoding="utf-8") as f:
                f.write(raw_log)

            distilled = distill(
                raw_log,
                max_lines=60,
                exit_code=exit_code,
                raw_log_path=raw_file,
                token_budget=token_budget,
            )

            raw_bytes = len(raw_log.encode("utf-8"))
            dist_bytes = len(distilled.encode("utf-8"))
            raw_toks = count_tokens(raw_log)
            dist_toks = count_tokens(distilled)

            byte_red = round(((raw_bytes - dist_bytes) / max(1, raw_bytes)) * 100.0, 2)
            token_red = round(((raw_toks - dist_toks) / max(1, raw_toks)) * 100.0, 2)

            matched_signals = [sig for sig in critical_signals if sig.lower() in distilled.lower()]
            recall = round(len(matched_signals) / max(1, len(critical_signals)), 4)

            leaked_noise = [nm for nm in noise_markers if nm.lower() in distilled.lower()]
            precision_denom = max(1, len(matched_signals) + len(leaked_noise))
            precision = round(len(matched_signals) / precision_denom, 4)

            pointer_present = "[RAW LOG ARTIFACT]" in distilled and os.path.basename(raw_file) in distilled
            raw_recoverable = pointer_present and all(sig.lower() in raw_log.lower() for sig in critical_signals)
            recov_score = 1.0 if raw_recoverable else 0.0

            byte_reds.append(byte_red)
            token_reds.append(token_red)
            recalls.append(recall)
            precisions.append(precision)
            recoverabilities.append(recov_score)
            if fw not in frameworks:
                frameworks.append(fw)

            per_sample.append(
                {
                    "id": sid,
                    "framework": fw,
                    "raw_bytes": raw_bytes,
                    "distilled_bytes": dist_bytes,
                    "byte_reduction_pct": byte_red,
                    "raw_tokens": raw_toks,
                    "distilled_tokens": dist_toks,
                    "token_reduction_pct": token_red,
                    "failure_signal_recall": recall,
                    "failure_signal_precision": precision,
                    "artifact_recoverable": raw_recoverable,
                }
            )

    metrics = DistillCorpusMetricsDTO(
        corpus_version=c_ver,
        frameworks_covered=tuple(frameworks),
        sample_count=len(samples),
        byte_reduction_p50_pct=compute_percentile(byte_reds, 50.0),
        byte_reduction_p95_pct=compute_percentile(byte_reds, 95.0),
        token_reduction_p50_pct=compute_percentile(token_reds, 50.0),
        token_reduction_p95_pct=compute_percentile(token_reds, 95.0),
        failure_signal_recall=round(sum(recalls) / max(1, len(recalls)), 4),
        failure_signal_precision=round(sum(precisions) / max(1, len(precisions)), 4),
        artifact_recoverability_rate=round(sum(recoverabilities) / max(1, len(recoverabilities)), 4),
        estimator_exactness_label=str(est_info.get("exactness_label", "heuristic_fallback")),
    )
    return {
        "corpus_version": c_ver,
        "provider_observed": False,
        "measurement_kind": "distill_corpus_evaluation",
        "estimator_info": est_info,
        "metrics": metrics.to_dict(),
        "per_sample": per_sample,
    }


def evaluate_distill_corpus(
    corpus_path: Optional[str] = None,
    token_budget: int = 800,
) -> DistillCorpusMetricsDTO:
    """Evaluates distill_log.py across versioned multi-framework logs and returns aggregate metrics DTO."""
    detailed = evaluate_distill_corpus_detailed(corpus_path=corpus_path, token_budget=token_budget)
    m = detailed["metrics"]
    return DistillCorpusMetricsDTO(
        corpus_version=str(m["corpus_version"]),
        frameworks_covered=tuple(m["frameworks_covered"]),
        sample_count=int(m["sample_count"]),
        byte_reduction_p50_pct=float(m["byte_reduction_p50_pct"]),
        byte_reduction_p95_pct=float(m["byte_reduction_p95_pct"]),
        token_reduction_p50_pct=float(m["token_reduction_p50_pct"]),
        token_reduction_p95_pct=float(m["token_reduction_p95_pct"]),
        failure_signal_recall=float(m["failure_signal_recall"]),
        failure_signal_precision=float(m["failure_signal_precision"]),
        artifact_recoverability_rate=float(m["artifact_recoverability_rate"]),
        estimator_exactness_label=str(m["estimator_exactness_label"]),
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Multi-Framework Log Distiller Corpus Recall Benchmark")
    parser.add_argument("--corpus-path", default=None, help="Optional JSON log corpus override")
    parser.add_argument("--token-budget", type=int, default=800, help="Hard distiller token budget")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    detailed = evaluate_distill_corpus_detailed(corpus_path=args.corpus_path, token_budget=args.token_budget)
    if args.json:
        print(json.dumps(detailed, indent=2, ensure_ascii=False))
    else:
        m = detailed["metrics"]
        print(
            f"[Distill Corpus v{m['corpus_version']}] samples={m['sample_count']} "
            f"byte_red(p50={m['byte_reduction_p50_pct']}%, p95={m['byte_reduction_p95_pct']}%) "
            f"tok_red(p50={m['token_reduction_p50_pct']}%, p95={m['token_reduction_p95_pct']}%) "
            f"recall={m['failure_signal_recall']} precision={m['failure_signal_precision']} "
            f"recoverability={m['artifact_recoverability_rate']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
