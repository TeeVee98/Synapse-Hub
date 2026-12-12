#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
tools/lint/lint_cache_prefix.py — Tier 1 Prefix Immutability Linter
-------------------------------------------------------------------
Verifies that AGENTS.md and agent rule files maintain strict Byte-Level Immutability
in their static prefix sections (Sections 0 through 1.1).

Checks:
  1. Prefix Token Volume: Ensures static prefix >= 1,024 tokens to trigger provider caching.
  2. Zero Volatility: Confirms no timestamps, session IDs, or non-deterministic macros exist in prefix.
  3. Stable Anchor: Verifies Section 0 through 1.1 delimiters exist and match expected structure.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, Optional

# Ensure repository root is on sys.path
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.core.cache_prefix_enforcer import CachePrefixEnforcer
from tools.core.token_estimator import get_estimator_info


def run_prefix_lint_report(target_file: str, max_tokens: Optional[int] = None) -> Dict[str, Any]:
    """Runs strict immutability linting and returns structured report with estimator provenance."""
    est_info = get_estimator_info()
    is_exact = bool(est_info["is_exact"])
    default_ceiling = CachePrefixEnforcer.get_rule_token_ceiling(is_exact=is_exact)
    if max_tokens is not None:
        ceiling_applied = min(CachePrefixEnforcer.MAX_RULE_TOKENS_HARD_IDE, max(1, int(max_tokens)))
    else:
        ceiling_applied = default_ceiling

    base_meta: Dict[str, Any] = {
        "target_file": target_file,
        "ceiling_applied": ceiling_applied,
        "estimator_engine": est_info["engine"],
        "is_exact": is_exact,
        "exactness_label": est_info["exactness_label"],
        "error_bound_pct": est_info["error_bound_pct"],
    }

    issues: list[str] = []
    if not os.path.exists(target_file):
        issues.append(f"Target file does not exist: {target_file}")
        return {
            **base_meta,
            "passed": False,
            "issues": issues,
            "total_tokens": 0,
            "prefix_tokens": 0,
        }

    with open(target_file, "r", encoding="utf-8") as f:
        content = f.read()

    partition = CachePrefixEnforcer.partition_prompt(content, auto_isolate_volatile=False)

    # Check 1: Token volume
    if partition["prefix_tokens"] < CachePrefixEnforcer.MIN_CACHE_TOKENS:
        issues.append(
            f"Prefix token count ({partition['prefix_tokens']}) is below minimum caching threshold "
            f"({CachePrefixEnforcer.MIN_CACHE_TOKENS} tokens). Context Caching will NOT be triggered."
        )

    # Check 1b: Rule token ceiling (single source of truth exact/heuristic budget)
    total_tokens = CachePrefixEnforcer.estimate_tokens(content)
    if total_tokens > ceiling_applied:
        issues.append(
            f"Rule token count ({total_tokens}, mode={est_info['exactness_label']}) exceeds safety budget "
            f"({ceiling_applied} tokens). Risk of IDE demoting rule to path pointer!"
        )

    # Check 2: Volatile elements
    volatiles = CachePrefixEnforcer.detect_volatile_elements(partition["prefix"])
    if volatiles:
        issues.append(
            f"Found {len(volatiles)} volatile/non-deterministic elements in static prefix: {volatiles}. "
            "These will cause 100% KV-Cache misses across turns!"
        )

    # Check 3: Section 0.2 Immutable Prefix statement
    if "0.2 PROMPT CACHING & IMMUTABLE PREFIX ARCHITECTURE" not in partition["prefix"]:
        issues.append("Missing Section 0.2 Immutable Prefix declaration in prompt header.")

    return {
        **base_meta,
        "passed": len(issues) == 0,
        "issues": issues,
        "total_tokens": total_tokens,
        "prefix_tokens": int(partition["prefix_tokens"]),
    }


def run_prefix_lint(target_file: str, max_tokens: Optional[int] = None) -> tuple[bool, list[str]]:
    """Runs strict immutability linting against the target file."""
    report = run_prefix_lint_report(target_file, max_tokens=max_tokens)
    return bool(report["passed"]), list(report["issues"])


def main() -> int:
    parser = argparse.ArgumentParser(description="Tier 1 Prefix Immutability Linter")
    parser.add_argument("target", nargs="?", default=os.path.join(_REPO_ROOT, "AGENTS.md"), help="File to lint")
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=None,
        help="Optional override ceiling (clamped to <= 5000 IDE safety cap)",
    )
    parser.add_argument("--json", action="store_true", help="Emit structured JSON report with estimator provenance")
    args = parser.parse_args()

    report = run_prefix_lint_report(args.target, max_tokens=args.max_tokens)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report["passed"] else 1

    if report["passed"]:
        print(
            f"PASS: {os.path.basename(args.target)} strictly satisfies Tier 1 KV-Cache Prefix Invariant "
            f"({report['total_tokens']}/{report['ceiling_applied']} tokens, mode={report['exactness_label']})."
        )
        return 0

    print(f"FAIL: {os.path.basename(args.target)} violates Tier 1 KV-Cache Prefix Invariants:", file=sys.stderr)
    for issue in report["issues"]:
        print(f"  - [X] {issue}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
