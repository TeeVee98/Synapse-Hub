#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Enterprise QA Agent Ablation Benchmark Harness (Ablation Runner)
---------------------------------------------------------------
Evaluates the 100 QA Challenge Vectors across 6 architectural tiers (C0 to C5)
using local replay checks and estimates based on a fixed pricing reference.

Tiers:
  C0: Pure Zero-Shot (LLM Native / Gemini 3.8 Flash, No Harness)
  C1: Rules-Only (Clean POM & Base Standards Prompt Invariants)
  C2: Deterministic Gatekeeper (C1 + Infer-Linter + Truth Anchor Sentinel)
  C3: Resilient Context (C2 + Circuit Breaker + AST Context Slicer)
  C4: Dynamic Cognitive (C3 + Self-Discover Scaffolding / Step-Back Attention)
  C5: Full Monolithic Suite (C4 + 10 Quality Gates + CoVe Verifier + Micro-Mutator)

Pricing Reference (Gemini 3.8 Flash):
  - Prompt: $0.075 / 1M tokens
  - Completion: $0.300 / 1M tokens
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Dict, List

# Enforce UTF-8 stdout encoding for Windows console compatibility
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
QA_HUB_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
DATASET_DIR = os.path.join(SCRIPT_DIR, "dataset")
ABLATION_DATASET_DIR = os.path.join(SCRIPT_DIR, "ablation_dataset")
REPORTS_DIR = os.path.join(SCRIPT_DIR, "reports")

# Add tools/ and repo root to sys.path
TOOLS_DIR = os.path.join(QA_HUB_ROOT, "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)
if QA_HUB_ROOT not in sys.path:
    sys.path.insert(0, QA_HUB_ROOT)

try:
    from tools.security import safety_firewall
except ImportError:
    safety_firewall = None

from tools.lint.infer_linter import TAUTOLOGY_PATTERN as ablation_tautology  # noqa: E402

# Pricing for Gemini 3.8 Flash ($/1M tokens)
GEMINI_FLASH_PROMPT_PRICE = 0.075
GEMINI_FLASH_COMPLETION_PRICE = 0.300


def calculate_cost_flash(prompt_tokens: int, completion_tokens: int) -> float:
    """Calculates model usage cost in USD using Gemini 3.8 Flash rates."""
    return round(
        (prompt_tokens * GEMINI_FLASH_PROMPT_PRICE + completion_tokens * GEMINI_FLASH_COMPLETION_PRICE) / 1_000_000.0,
        6,
    )


def load_all_challenges(dataset_path: str = DATASET_DIR) -> List[Dict[str, Any]]:
    """Loads and sorts all 100 benchmark challenge JSON files."""
    pattern = os.path.join(dataset_path, "*", "*.json")
    files = list(glob.glob(pattern))
    if dataset_path == DATASET_DIR and os.path.isdir(ABLATION_DATASET_DIR):
        files.extend(glob.glob(os.path.join(ABLATION_DATASET_DIR, "*.json")))
    files = sorted(files)
    challenges = []
    seen_ids = set()
    for f in files:
        try:
            with open(f, "r", encoding="utf-8") as fh:
                data = json.load(fh)
                cid = data.get("id")
                if cid and cid in seen_ids:
                    continue
                if cid:
                    seen_ids.add(cid)
                data["_file_path"] = f
                challenges.append(data)
        except Exception as e:
            print(f"Warning: Failed to load {f}: {e}", file=sys.stderr)
    return challenges


class _LocatorSnapshot(HTMLParser):
    """Extract the supported locator attributes from a recorded DOM snapshot."""

    def __init__(self) -> None:
        super().__init__()
        self.ids: List[str] = []
        self.test_ids: List[str] = []
        self.has_unknown_declaration = False

    def unknown_decl(self, data: str) -> None:
        self.has_unknown_declaration = True

    def parse_bogus_comment(self, i: int, report: int = 1) -> int:
        # Python 3.15 HTMLParser routes unrecognized <!...> declarations through parse_bogus_comment.
        self.has_unknown_declaration = True
        return super().parse_bogus_comment(i, report=report)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if value and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", value):
                if name == "id":
                    self.ids.append(value)
                elif name == "data-testid":
                    self.test_ids.append(value)

    def candidate(self, use_test_ids: bool) -> str:
        if use_test_ids and self.test_ids:
            return f"[data-testid='{self.test_ids[0]}']" if len(self.test_ids) == 1 else ""
        return f"#{self.ids[0]}" if len(self.ids) == 1 else ""


EVIDENCE_MODE = "deterministic_replay"
ESTIMATED_METRICS = ["latency_sec", "total_tokens", "cost_usd"]
TIER_NAMES = {
    "C0": "Pure Zero-Shot (No Harness)",
    "C1": "Rules-Only (Base Standards)",
    "C2": "Deterministic Gatekeeper",
    "C3": "Resilient Context (Slicer + Circuit Breaker)",
    "C4": "Dynamic Cognitive (Self-Discover/Step-Back)",
    "C5": "Full Monolithic Suite (10 Gates + CoVe + Mutator)",
}


def _challenge_parts(challenge: Dict[str, Any]) -> tuple[dict, dict]:
    failure = challenge.get("failure_vector")
    expected = challenge.get("expected_resolution")
    return (failure if isinstance(failure, dict) else {},
            expected if isinstance(expected, dict) else {})


def _replay_locator(challenge: Dict[str, Any], use_test_ids: bool) -> tuple[str, str]:
    if challenge.get("category") != "locator_drift":
        return "UNSUPPORTED", ""
    failure, expected = _challenge_parts(challenge)
    dom = failure.get("dom_snapshot")
    oracle = expected.get("healed_locator")
    if not isinstance(dom, str) or not dom.strip() or not isinstance(oracle, str) or not oracle.strip():
        return "UNSUPPORTED", ""
    snapshot = _LocatorSnapshot()
    try:
        snapshot.feed(dom)
        snapshot.close()
    except AssertionError:
        # Older HTMLParser versions raise before calling unknown_decl.
        return "UNSUPPORTED", ""
    if snapshot.has_unknown_declaration:
        return "UNSUPPORTED", ""
    candidate = snapshot.candidate(use_test_ids)
    oracle = oracle.replace('"', "'")
    return ("PASSED" if candidate == oracle else "FAILED"), candidate


def _verdict(tier: str, status: str, candidate: str, prompt_tokens: int,
             completion_tokens: int, latency: float, *, false_pass: bool = False,
             harness_defect: bool = False, notes: str = "") -> Dict[str, Any]:
    return {
        "tier": tier, "tier_name": TIER_NAMES[tier], "status": status,
        "resolved": status == "PASSED", "candidate": candidate,
        "false_pass": false_pass, "harness_defect": harness_defect,
        "latency_sec": latency, "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens, "total_tokens": prompt_tokens + completion_tokens,
        "cost_usd": calculate_cost_flash(prompt_tokens, completion_tokens),
        "evidence_mode": EVIDENCE_MODE, "notes": notes,
    }


class DeterministicAblationEngine:
    """Apply local checks and modeled tier budgets to recorded fixtures."""

    def __init__(self, mode: str = "hybrid"):
        if mode not in ("hybrid", "mock"):
            raise ValueError("Live evaluation requires provider receipts.")
        self.mode = mode

    def evaluate_c0(self, challenge: Dict[str, Any]) -> Dict[str, Any]:
        failure, _ = _challenge_parts(challenge)
        dom = str(failure.get("dom_snapshot") or "")
        snippet = str(failure.get("code_snippet") or failure.get("broken_code") or
                      failure.get("broken_assertion") or "")
        prompt = max(1800, (len(dom) * 2 + len(snippet) * 2 + 1400) // 4)
        completion = max(140, (len(snippet) + 120) // 4)
        latency = round(1.20 + (prompt / 2000.0) * 0.45, 3)
        status, candidate = _replay_locator(challenge, False)
        false_pass = bool(ablation_tautology.search(snippet))
        if false_pass:
            status = "FAILED"
        return _verdict("C0", status, candidate, prompt, completion, latency, false_pass=false_pass)

    def evaluate_c1(self, challenge: Dict[str, Any]) -> Dict[str, Any]:
        prior = self.evaluate_c0(challenge)
        status, candidate = _replay_locator(challenge, True)
        if prior["false_pass"]:
            status = "FAILED"
        return _verdict("C1", status, candidate, prior["prompt_tokens"] + 420,
                        prior["completion_tokens"] + 25, round(prior["latency_sec"] + 0.32, 3),
                        false_pass=prior["false_pass"])

    def evaluate_c2(self, challenge: Dict[str, Any]) -> Dict[str, Any]:
        prior = self.evaluate_c1(challenge)
        notes = "Observed tautology rejected. A verified repair is required." if prior["false_pass"] else ""
        return _verdict("C2", prior["status"], prior["candidate"], prior["prompt_tokens"],
                        prior["completion_tokens"], round(prior["latency_sec"] + 0.08, 3), notes=notes)

    def evaluate_c3(self, challenge: Dict[str, Any]) -> Dict[str, Any]:
        prior = self.evaluate_c2(challenge)
        failure, _ = _challenge_parts(challenge)
        dom = str(failure.get("dom_snapshot") or "")
        snippet = str(failure.get("code_snippet") or failure.get("broken_code") or
                      failure.get("broken_assertion") or failure.get("broken_locator") or "")
        element = re.search(r"<[^>]+data-testid=[^>]+>", dom)
        sliced_text = snippet + (element.group(0) if element else dom[:120])
        prompt = max(160, len(sliced_text) // 2 + 100)
        completion = max(50, prior["completion_tokens"] // 2)
        return _verdict("C3", prior["status"], prior["candidate"], prompt, completion,
                        round(0.65 + (prompt / 2000.0) * 0.35, 3), notes=prior["notes"])

    def evaluate_c4(self, challenge: Dict[str, Any]) -> Dict[str, Any]:
        prior = self.evaluate_c3(challenge)
        return _verdict("C4", prior["status"], prior["candidate"], prior["prompt_tokens"] + 620,
                        prior["completion_tokens"] + 230, round(prior["latency_sec"] + 3.15, 3),
                        notes=prior["notes"])

    def evaluate_c5(self, challenge: Dict[str, Any]) -> Dict[str, Any]:
        prior = self.evaluate_c4(challenge)
        status = prior["status"]
        blocked = False
        if safety_firewall and status == "PASSED":
            blocked, _ = safety_firewall.is_action_dangerous("patch", text=prior["candidate"])
            if blocked:
                status = "FAILED"
        return _verdict("C5", status, prior["candidate"], prior["prompt_tokens"] + 2800,
                        prior["completion_tokens"] + 900, round(prior["latency_sec"] + 11.45, 3),
                        harness_defect=blocked, notes=prior["notes"])


class AblationBenchmarkHarness:
    """Replay the dataset and publish one consistent summary in JSON and Markdown."""

    TIERS = list(TIER_NAMES)

    def __init__(self, mode: str = "hybrid"):
        self.engine = DeterministicAblationEngine(mode)
        self.challenges = load_all_challenges()
        self.results: Dict[str, list] = {}

    def run_all(self, target_tiers: List[str] | None = None) -> Dict[str, Any]:
        active_tiers = self.TIERS if target_tiers is None else target_tiers
        total = len(self.challenges)
        if not total:
            raise ValueError("No replay challenges were loaded.")
        if not active_tiers or any(tier not in TIER_NAMES for tier in active_tiers):
            raise ValueError("Select at least one valid replay tier.")
        self.results = {}
        summary = {}
        for tier in dict.fromkeys(active_tiers):
            evaluate = getattr(self.engine, f"evaluate_{tier.lower()}")
            started = time.perf_counter()
            records = []
            for challenge in self.challenges:
                verdict = evaluate(challenge)
                records.append({
                    **verdict, "id": challenge.get("id"), "category": challenge.get("category"),
                    "name": challenge.get("name"),
                })
            elapsed = round(time.perf_counter() - started, 3)
            self.results[tier] = records
            passed = sum(row["status"] == "PASSED" for row in records)
            unsupported = sum(row["status"] == "UNSUPPORTED" for row in records)
            summary[tier] = {
                "name": TIER_NAMES[tier],
                "pass_rate_pct": round(passed / total * 100, 1),
                "total_passed": passed,
                "total_unsupported": unsupported,
                "mean_latency_sec": round(sum(row["latency_sec"] for row in records) / total, 3),
                "mean_tokens_per_task": int(sum(row["total_tokens"] for row in records) / total),
                "mean_cost_usd": round(sum(row["cost_usd"] for row in records) / total, 6),
                "hidr_pct": round(sum(row["harness_defect"] for row in records) / total * 100, 1),
                "eval_duration_sec": elapsed,
            }

        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "model": "Gemini 3.8 Flash (pricing reference)",
            "evidence_mode": EVIDENCE_MODE,
            "estimated_metrics": ESTIMATED_METRICS,
            "measured_metric": "eval_duration_sec",
            "total_challenges": total,
            "summary": summary,
            "pareto_analysis": self._classify_pareto(summary),
        }
        self._save_artifacts(payload)
        return payload

    def _classify_pareto(self, summary: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        ranks = {
            tier: (-row["pass_rate_pct"], row["mean_latency_sec"], row["mean_cost_usd"])
            for tier, row in summary.items()
        }
        pareto = {}
        for tier, rank in ranks.items():
            dominated_by = [
                other for other, values in ranks.items()
                if values != rank and all(candidate <= current for candidate, current in zip(values, rank))
            ]
            pareto[tier] = {
                "is_pareto_optimal": not dominated_by,
                "action": "Dominated in replay" if dominated_by else "On replay frontier",
                "dominated_by": dominated_by,
            }
        return pareto

    def _save_artifacts(self, payload: Dict[str, Any]) -> None:
        os.makedirs(REPORTS_DIR, exist_ok=True)
        with open(os.path.join(REPORTS_DIR, "ablation_results.json"), "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.write("\n")

        total = payload["total_challenges"]
        lines = [
            "<!-- SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98) -->",
            "<!-- SPDX-License-Identifier: MIT -->",
            "",
            "# Synapse-Hub Ablation Benchmark & Complexity Tax Report (100 Tasks)",
            "",
            f"Replay timestamp: {payload['timestamp']} · Challenges loaded: {total}",
            "",
            "Evidence mode: deterministic replay. The locator check uses recorded DOM attributes and",
            "a recorded expected locator. Unsupported and failed cases stay in the denominator.",
            "",
            "Estimated latency, tokens and cost describe modeled tier budgets. Replay elapsed",
            "time measures the local evaluator. HIDR counts gate rejections per replayed task.",
            "",
            "| Tier | Configuration | Passed / Total | Unsupported | Replay pass rate | Estimated mean latency (s) | Estimated mean tokens | Estimated mean cost (USD) | HIDR | Replay elapsed (s) | Frontier |",
            "|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for tier, row in payload["summary"].items():
            action = payload["pareto_analysis"][tier]["action"]
            lines.append(
                f"| {tier} | {row['name']} | {row['total_passed']} / {total} | {row['total_unsupported']} | "
                f"{row['pass_rate_pct']:.1f}% | {row['mean_latency_sec']:.3f} | {row['mean_tokens_per_task']} | "
                f"{row['mean_cost_usd']:.6f} | {row['hidr_pct']:.1f}% | {row['eval_duration_sec']:.3f} | {action} |"
            )
        lines.extend(["", "## Replay pass rate chart", "", "One bar character represents five percentage points.", "", "```text"])
        for tier, row in payload["summary"].items():
            rate = row["pass_rate_pct"]
            lines.append(f"{tier} {rate:5.1f}% {'#' * round(rate / 5)}".rstrip())
        lines.extend(["```", "", "See the [benchmark guide](../README.md#7-paired-hub-evaluation-protocol) for live pilot methodology and results."])
        with open(os.path.join(REPORTS_DIR, "ABLATION_REPORT.md"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Synapse-Hub deterministic ablation replay")
    parser.add_argument("--tiers", nargs="+", choices=AblationBenchmarkHarness.TIERS)
    parser.add_argument("--mode", choices=["hybrid", "mock", "live"], default="hybrid")
    parser.add_argument("--json", action="store_true", help="Output summary as JSON")
    args = parser.parse_args()

    try:
        result = AblationBenchmarkHarness(mode=args.mode).run_all(args.tiers)
    except ValueError as error:
        status = "UNSUPPORTED" if args.mode == "live" else "ERROR"
        print(json.dumps({"status": status, "error": str(error)}) if args.json else str(error))
        return 2
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Replayed {result['total_challenges']} cases. Reports saved in {REPORTS_DIR}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
