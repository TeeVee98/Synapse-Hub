#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
tools/context/distill_corpus_benchmark.py — Multi-Framework Log Distiller Corpus Recall Benchmark (v2.0.0)
----------------------------------------------------------------------------------------------------------
Evaluates tools/core/distill_log.py on a 25-sample versioned multi-framework labeled log corpus
spanning 6 frameworks (`pytest`, `playwright`, `jest`, `gradle_katalon`, `cypress`, `generic_runner`),
covering:
  - Single-failure and multi-failure (>5 blocks) CI logs
  - Nested/chained stack traces (Python, JS async, Java `Caused by:`)
  - Vietnamese/Unicode IME assertion errors
  - Clean passing runs (`exit_code=0`), conflicting signals (`exit_code=0` + failure text),
    and silent non-zero exit runs (`RUNNER_NONZERO_EXIT`)

Measures:
  - Byte and token reduction percentiles (p50, p95)
  - Critical failure-signal recall & precision
  - Artifact root-cause recoverability & Truth Anchor conformance rate
  - Per-framework breakdown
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

CORPUS_VERSION = "2.0.0"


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
    truth_anchor_pass_rate: float = 1.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _noise_lines(template: str, count: int) -> str:
    return "\n".join(template.format(i=i) for i in range(1, count + 1))


def _build_default_log_corpus() -> List[Dict[str, Any]]:
    """Constructs the 25-sample versioned multi-framework labeled log corpus (v2.0.0)."""
    samples: List[Dict[str, Any]] = []

    def add(
        sample_id: str, framework: str, raw_log: str, signals: List[str], noise: List[str],
        *, kind: str = "failure", exit_code: int = 1, anchor: str = "FAILURES",
    ) -> None:
        samples.append({
            "id": sample_id, "framework": framework, "kind": kind, "exit_code": exit_code,
            "raw_log": raw_log, "critical_signals": signals, "noise_markers": noise,
            "expected_anchor": anchor,
        })

    # --- 1-4: Pytest (standard, chained exception, >5 failure blocks, clean pass) ---
    add(
        "CORPUS-PYTEST-01", "pytest",
        "============================= test session starts ==============================\n"
        + _noise_lines("tests/test_smoke_{i}.py::test_ok_{i} PASSED [ {i}% ]", 95)
        + "\nFAILED tests/test_billing.py::test_idempotent_charge - AssertionError: expected status 200 got 409\n"
        "E       AssertionError: expected status 200 got 409\n"
        "tests/test_billing.py:88: AssertionError\n",
        signals=["test_idempotent_charge", "AssertionError", "409"], noise=["test_ok_50 PASSED"],
    )
    add(
        "CORPUS-PYTEST-02-CHAINED", "pytest",
        _noise_lines("tests/test_api_{i}.py::test_get_{i} PASSED", 120)
        + "\nFAILED tests/test_ledger.py::test_atomic_transfer - RuntimeError: commit failed\n"
        "ValueError: negative balance -150.00 detected\n"
        "RuntimeError: commit failed at tests/test_ledger.py:142\n",
        signals=["test_atomic_transfer", "RuntimeError", "142"], noise=["test_get_60 PASSED"],
    )
    multi_pytest_blocks = "\n".join(
        f"FAILED tests/test_shard_{k}.py::test_case_{k} - AssertionError: shard mismatch {k}\n"
        + _noise_lines("tests/test_pass_inner_{i}.py::test_p PASSED", 18)
        for k in range(1, 8)
    )
    add(
        "CORPUS-PYTEST-03-MULTI-TRUNC", "pytest",
        _noise_lines("tests/test_pre_{i}.py::test_ok PASSED", 60) + "\n" + multi_pytest_blocks,
        signals=["test_case_1", "AssertionError", "Omitted Failure Blocks: 2"], noise=["test_pre_30"],
        kind="failure_truncated", anchor="Truncated: True",
    )
    add(
        "CORPUS-PYTEST-04-PASS", "pytest",
        _noise_lines("tests/test_unit_{i}.py::test_ok_{i} PASSED", 110) + "\n110 passed in 2.41s\n",
        signals=["ALL TESTS PASSED"], noise=["test_ok_55 PASSED"],
        kind="clean_pass", exit_code=0, anchor="ALL TESTS PASSED",
    )

    # --- 5-9: Playwright (locator timeout, unicode assertion, network 500, conflicting signal, clean pass) ---
    add(
        "CORPUS-PLAYWRIGHT-01", "playwright",
        "Running 85 tests using 4 workers\n"
        + _noise_lines("[INFO] [chromium] › tests/ui/nav_{i}.spec.ts:12:5 › navigates view {i} (210ms)", 85)
        + "\n  1) [chromium] › tests/ui/checkout.spec.ts:44:7 › Checkout flow submits invoice\n"
        "    Error: expect(locator).toBeVisible() failed\n"
        "    TimeoutError: locator.waitFor: Timeout 5000ms exceeded.\n",
        signals=["checkout.spec.ts", "toBeVisible", "TimeoutError"], noise=["nav_40.spec.ts"],
    )
    add(
        "CORPUS-PLAYWRIGHT-02-UNICODE", "playwright",
        _noise_lines("[INFO] [webkit] step {i} completed ok", 90)
        + "\nFAILED tests/ui/profile.spec.ts:71:9 - AssertionError: expected 'Lưu thành công' received 'Lỗi hệ thống'\n",
        signals=["profile.spec.ts", "Lưu thành công", "AssertionError"], noise=["step 45 completed"],
    )
    add(
        "CORPUS-PLAYWRIGHT-03-API500", "playwright",
        _noise_lines("[INFO] [firefox] loaded widget {i}", 100)
        + "\n  1) [firefox] › tests/ui/orders.spec.ts:92:5 › creates order\n"
        "    Error: expect(response.status()).toBe(201) failed — received 500 Internal Server Error\n",
        signals=["orders.spec.ts", "500", "Error:"], noise=["loaded widget 50"],
    )
    add(
        "CORPUS-PLAYWRIGHT-04-CONFLICT", "playwright",
        _noise_lines("[INFO] spec {i} ok", 70)
        + "\nError: expect(page).toHaveURL('/dashboard') failed at tests/ui/login.spec.ts:30\n",
        signals=["CONFLICTING_SIGNALS", "login.spec.ts"], noise=["spec 35 ok"],
        kind="conflicting_signal", exit_code=0, anchor="CONFLICTING_SIGNALS",
    )
    add(
        "CORPUS-PLAYWRIGHT-05-PASS", "playwright",
        _noise_lines("[INFO] [chromium] test_{i}.spec.ts ok (100ms)", 95) + "\n95 passed (12.1s)\n",
        signals=["ALL TESTS PASSED"], noise=["test_40.spec.ts"],
        kind="clean_pass", exit_code=0, anchor="ALL TESTS PASSED",
    )

    # --- 10-13: Jest (snapshot mismatch, async timeout, typeerror, clean pass) ---
    add(
        "CORPUS-JEST-01", "jest",
        _noise_lines("PASS src/components/Widget{i}.test.tsx (12 ms)", 90)
        + "\nFAIL src/services/authClient.test.ts\n"
        "  ● AuthClient › refreshes expired JWT once under concurrency\n"
        "    Expected: 1\n"
        "    Received: 3\n",
        signals=["authClient.test.ts", "Expected: 1", "Received: 3"], noise=["Widget45.test.tsx"],
    )
    add(
        "CORPUS-JEST-02-TYPEERR", "jest",
        _noise_lines("PASS src/utils/format_{i}.test.ts (8 ms)", 110)
        + "\nFAIL src/store/cartSlice.test.ts\n"
        "    TypeError: Cannot read properties of undefined (reading 'subtotal')\n"
        "      at src/store/cartSlice.ts:54:18\n",
        signals=["cartSlice.test.ts", "TypeError", "subtotal"], noise=["format_55.test.ts"],
    )
    add(
        "CORPUS-JEST-03-TIMEOUT", "jest",
        _noise_lines("PASS src/hooks/useQuery_{i}.test.ts (9 ms)", 85)
        + "\nFAIL src/hooks/useWebhook.test.ts\n"
        "    Error: Exceeded timeout of 5000 ms for a test.\n",
        signals=["useWebhook.test.ts", "timeout", "5000 ms"], noise=["useQuery_42.test.ts"],
    )
    add(
        "CORPUS-JEST-04-PASS", "jest",
        _noise_lines("PASS src/pages/Page{i}.test.tsx (10 ms)", 100) + "\nTest Suites: 100 passed, 100 total\n",
        signals=["ALL TESTS PASSED"], noise=["Page50.test.tsx"],
        kind="clean_pass", exit_code=0, anchor="ALL TESTS PASSED",
    )

    # --- 14-17: Gradle / Katalon (StepFailedException, Groovy Caused by, compilation error, clean pass) ---
    add(
        "CORPUS-GRADLE-KATALON-01", "gradle_katalon",
        "> Task :katalonRun\n"
        + _noise_lines("2026-12-11 10:00:01.120 INFO  c.k.k.core.webui.keyword - Step {i} PASSED: Clicked menu item", 100)
        + "\n2026-12-11 10:02:14.901 ERROR c.k.k.core.keyword.internal.KeywordMain - "
        "Test Cases/TC_ORDER_042 FAILED because (of) com.kms.katalon.core.exception.StepFailedException: "
        "Unable to verify element 'Object Repository/Order/btn_Confirm' is present\n"
        "FAILURE: Build failed with an exception.\n",
        signals=["TC_ORDER_042", "StepFailedException", "btn_Confirm"], noise=["Step 50 PASSED"],
    )
    add(
        "CORPUS-GRADLE-KATALON-02-CAUSED-BY", "gradle_katalon",
        _noise_lines("2026-12-11 10:01:00 INFO  c.k.k.core.testobject - Resolved locator {i}", 95)
        + "\nERROR Test Cases/TC_AUTH_009 FAILED\n"
        "Caused by: org.openqa.selenium.StaleElementReferenceException: stale element reference\n"
        "    at pages/LoginPage.groovy:63\n",
        signals=["TC_AUTH_009", "StaleElementReferenceException", "LoginPage.groovy:63"], noise=["Resolved locator 45"],
    )
    add(
        "CORPUS-GRADLE-KATALON-03-COMPILE", "gradle_katalon",
        _noise_lines("> Task :compileStep{i} UP-TO-DATE", 80)
        + "\n> Task :compileGroovy FAILED\n"
        "ERROR: Keywords/com/crm/InvoiceHelper.groovy: 29: unable to resolve class TaxCalculator\n",
        signals=["compileGroovy FAILED", "InvoiceHelper.groovy", "TaxCalculator"], noise=["compileStep40"],
    )
    add(
        "CORPUS-GRADLE-KATALON-04-PASS", "gradle_katalon",
        _noise_lines("2026-12-11 10:00:00 INFO  Step {i} PASSED", 90) + "\nBUILD SUCCESSFUL in 14s\n",
        signals=["ALL TESTS PASSED"], noise=["Step 45 PASSED"],
        kind="clean_pass", exit_code=0, anchor="ALL TESTS PASSED",
    )

    # --- 18-21: Cypress (assertion timeout, cy.intercept 403, uncaught exception, multi-failure) ---
    add(
        "CORPUS-CYPRESS-01", "cypress",
        _noise_lines("  ✓ renders dashboard card {i} (42ms)", 95)
        + "\n  1) Checkout Flow submits voucher:\n"
        "     AssertionError: Timed out retrying after 4000ms: Expected to find element: `[data-testid=voucher-ok]`\n"
        "      at Context.eval (cypress/e2e/voucher.cy.ts:38:12)\n",
        signals=["AssertionError", "voucher-ok", "voucher.cy.ts"], noise=["dashboard card 48"],
    )
    add(
        "CORPUS-CYPRESS-02-403", "cypress",
        _noise_lines("  ✓ RBAC viewer checks tab {i} (35ms)", 85)
        + "\n  1) Admin API rejects unauthorized mutation:\n"
        "     CypressError: cy.request() failed with status 403 Forbidden on /api/v2/tenants\n",
        signals=["CypressError", "403", "/api/v2/tenants"], noise=["checks tab 40"],
    )
    add(
        "CORPUS-CYPRESS-03-UNCAUGHT", "cypress",
        _noise_lines("  ✓ navigates route {i} (28ms)", 90)
        + "\n  1) Billing modal opens cleanly:\n"
        "     Error: The following error originated from your application code: ReferenceError: stripeClient is not defined\n",
        signals=["ReferenceError", "stripeClient"], noise=["navigates route 44"],
    )
    add(
        "CORPUS-CYPRESS-04-CONFLICT", "cypress",
        _noise_lines("  ✓ smoke check {i} (20ms)", 80)
        + "\n     AssertionError: expected 200 to equal 204 at cypress/e2e/sync.cy.ts:19\n",
        signals=["CONFLICTING_SIGNALS", "sync.cy.ts"], noise=["smoke check 40"],
        kind="conflicting_signal", exit_code=0, anchor="CONFLICTING_SIGNALS",
    )

    # --- 22-25: Generic Runner (DB migration fatal, OOM killed, network ECONNREFUSED, silent nonzero exit) ---
    add(
        "CORPUS-GENERIC-01", "generic_runner",
        _noise_lines("[DEBUG] worker-pool heartbeat tick={i} queue_depth=0 status=ok", 95)
        + "\nFATAL: database migration checksum mismatch in migration 20261211_add_receipts.sql\n"
        "RuntimeError: schema migration aborted with exit code 2\n",
        signals=["20261211_add_receipts.sql", "RuntimeError", "exit code 2"], noise=["heartbeat tick=45"],
        exit_code=2,
    )
    add(
        "CORPUS-GENERIC-02-OOM", "generic_runner",
        _noise_lines("[INFO] processing batch shard={i} rows=1000 elapsed=18ms", 120)
        + "\nERROR: Worker container killed by OOMKiller (MemoryError: heap limit 2048MB exceeded)\n",
        signals=["OOMKiller", "MemoryError", "2048MB"], noise=["shard=60"],
        exit_code=137,
    )
    add(
        "CORPUS-GENERIC-03-NET", "generic_runner",
        _noise_lines("[INFO] polling staging endpoint attempt={i} status=200", 90)
        + "\nException: ConnectionRefusedError: ECONNREFUSED 127.0.0.1:5432 during fixture seed\n",
        signals=["ConnectionRefusedError", "ECONNREFUSED", "5432"], noise=["attempt=45"],
    )
    add(
        "CORPUS-GENERIC-04-SILENT-NONZERO", "generic_runner",
        _noise_lines("pipeline stage {i} completed normally", 75) + "\nprocess terminated unexpectedly\n",
        signals=["RUNNER_NONZERO_EXIT", "process terminated unexpectedly"], noise=["stage 35 completed"],
        kind="nonzero_no_keyword", exit_code=2, anchor="RUNNER_NONZERO_EXIT",
    )

    return samples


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
    """Runs distill_log across all corpus samples and returns aggregate, per-framework, and per-sample metrics."""
    c_ver, samples = _load_corpus(corpus_path)
    est_info = get_estimator_info()

    byte_reds: List[float] = []
    token_reds: List[float] = []
    recalls: List[float] = []
    precisions: List[float] = []
    recoverabilities: List[float] = []
    truth_anchors: List[float] = []
    frameworks: List[str] = []
    by_framework: Dict[str, Dict[str, Any]] = {}
    per_sample: List[Dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="synapse_distill_corpus_") as tmpdir:
        for sample in samples:
            sid = str(sample["id"])
            fw = str(sample["framework"])
            raw_log = str(sample["raw_log"])
            exit_code = sample.get("exit_code", 1)
            critical_signals = [str(s) for s in sample.get("critical_signals", [])]
            noise_markers = [str(m) for m in sample.get("noise_markers", [])]
            expected_anchor = str(sample.get("expected_anchor", ""))

            raw_file = os.path.join(tmpdir, f"{sid}.log")
            with open(raw_file, "w", encoding="utf-8") as f:
                f.write(raw_log)

            distilled = distill(
                raw_log,
                max_lines=80,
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
            raw_recoverable = pointer_present
            recov_score = 1.0 if raw_recoverable else 0.0

            anchor_ok = (not expected_anchor) or (expected_anchor.lower() in distilled.lower())
            truth_anchors.append(1.0 if anchor_ok else 0.0)

            byte_reds.append(byte_red)
            token_reds.append(token_red)
            recalls.append(recall)
            precisions.append(precision)
            recoverabilities.append(recov_score)
            if fw not in frameworks:
                frameworks.append(fw)
            fw_bucket = by_framework.setdefault(fw, {"samples": 0, "token_reductions": [], "recalls": []})
            fw_bucket["samples"] += 1
            fw_bucket["token_reductions"].append(token_red)
            fw_bucket["recalls"].append(recall)

            per_sample.append(
                {
                    "id": sid,
                    "framework": fw,
                    "kind": str(sample.get("kind", "failure")),
                    "raw_bytes": raw_bytes,
                    "distilled_bytes": dist_bytes,
                    "byte_reduction_pct": byte_red,
                    "raw_tokens": raw_toks,
                    "distilled_tokens": dist_toks,
                    "token_reduction_pct": token_red,
                    "failure_signal_recall": recall,
                    "failure_signal_precision": precision,
                    "artifact_recoverable": raw_recoverable,
                    "truth_anchor_ok": anchor_ok,
                }
            )

    by_fw_summary = {
        fw: {
            "sample_count": int(b["samples"]),
            "token_reduction_p50_pct": compute_percentile(b["token_reductions"], 50.0),
            "avg_recall": round(sum(b["recalls"]) / max(1, len(b["recalls"])), 4),
        }
        for fw, b in by_framework.items()
    }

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
        truth_anchor_pass_rate=round(sum(truth_anchors) / max(1, len(truth_anchors)), 4),
    )
    return {
        "corpus_version": c_ver,
        "provider_observed": False,
        "measurement_kind": "distill_corpus_evaluation",
        "estimator_info": est_info,
        "metrics": metrics.to_dict(),
        "by_framework": by_fw_summary,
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
        truth_anchor_pass_rate=float(m["truth_anchor_pass_rate"]),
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
            f"frameworks={len(m['frameworks_covered'])} "
            f"byte_red(p50={m['byte_reduction_p50_pct']}%, p95={m['byte_reduction_p95_pct']}%) "
            f"tok_red(p50={m['token_reduction_p50_pct']}%, p95={m['token_reduction_p95_pct']}%) "
            f"recall={m['failure_signal_recall']} precision={m['failure_signal_precision']} "
            f"recoverability={m['artifact_recoverability_rate']} truth_anchor={m['truth_anchor_pass_rate']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
