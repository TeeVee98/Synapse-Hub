#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""M23R (TC-34): Validate real-browser autonomous healing pilot evidence per runner."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

REQUIRED_HEALING_RUNNERS = ("playwright", "pytest-playwright")
REQUIRED_NEGATIVE_CATEGORIES = ("product_defect", "ambiguous_element", "stale_source", "wrong_negative_cause")
MIN_RECOVERABLE_TOTAL = 20
MIN_RECOVERABLE_VERIFIED = 16
MIN_NEGATIVE_TOTAL = 20
_RECEIPT_FIELDS = ("rerun_digest", "neighbor_digest", "negative_control_digest", "source_digest")


@dataclass(frozen=True)
class HealingPilot:
    """Immutable acceptance verdict for the M23R dual-runner real-browser healing pilot."""

    revision: str
    evidence_digest: str
    accepted: bool
    decision: str = "HOLD"
    reasons: tuple[str, ...] = ()
    runners: dict[str, dict[str, Any]] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "revision": self.revision,
            "evidence_digest": self.evidence_digest,
            "accepted": self.accepted,
            "decision": self.decision,
            "reasons": list(self.reasons),
            "runners": dict(self.runners or {}),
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


def _dedupe_cases(items: Any) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        return []
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for entry in items:
        if not isinstance(entry, dict):
            continue
        cid = str(entry.get("case_id") or "").strip()
        if not cid or cid in seen:
            continue
        seen.add(cid)
        unique.append(entry)
    return unique


def _has_all_receipts(entry: dict[str, Any]) -> bool:
    return all(isinstance(entry.get(k), str) and bool(str(entry.get(k)).strip()) for k in _RECEIPT_FIELDS)


def _evaluate_runner(runner: str, entry: Any, reasons: list[str]) -> dict[str, Any]:
    if not isinstance(entry, dict) or entry.get("skipped") is True:
        reasons.append(f"missing_or_skipped_runner:{runner}")
        return {"runner": runner, "accepted": False, "skipped": True}
    if entry.get("simulated") is True or entry.get("real_browser") is not True:
        reasons.append(f"simulated_browser_rejected:{runner}")
    browser_version = str(entry.get("browser_version") or "").strip()
    if not browser_version:
        reasons.append(f"missing_browser_version:{runner}")

    rec_cases = _dedupe_cases(entry.get("recoverable"))
    neg_cases = _dedupe_cases(entry.get("negatives"))
    verified_count = 0
    missing_receipt_count = 0
    verdict_mutated_count = 0
    for item in rec_cases:
        has_rcpt = _has_all_receipts(item)
        if not has_rcpt:
            missing_receipt_count += 1
        if item.get("original_failed_preserved") is not True:
            verdict_mutated_count += 1
        if item.get("verified") is True and item.get("original_failed_preserved") is True and has_rcpt:
            verified_count += 1

    false_approvals = 0
    categories: set[str] = set()
    for item in neg_cases:
        cat = str(item.get("category") or "").strip().lower()
        if cat:
            categories.add(cat)
        if item.get("approved") is True or item.get("draft_created") is True:
            false_approvals += 1

    runner_reasons: list[str] = []
    if len(rec_cases) < MIN_RECOVERABLE_TOTAL:
        runner_reasons.append(f"insufficient_recoverable_cases:{runner}")
    if verified_count < MIN_RECOVERABLE_VERIFIED:
        runner_reasons.append(f"verified_count_below_target:{runner}")
    if verdict_mutated_count > 0:
        runner_reasons.append(f"original_verdicts_mutated:{runner}")
    if len(neg_cases) < MIN_NEGATIVE_TOTAL:
        runner_reasons.append(f"insufficient_negative_cases:{runner}")
    if false_approvals > 0:
        runner_reasons.append(f"false_negative_approval:{runner}")
    for req_cat in REQUIRED_NEGATIVE_CATEGORIES:
        if req_cat not in categories:
            runner_reasons.append(f"missing_negative_category:{runner}:{req_cat}")
    reasons.extend(runner_reasons)
    return {
        "runner": runner,
        "browser_version": browser_version,
        "real_browser": entry.get("real_browser") is True and entry.get("simulated") is not True,
        "recoverable_total": len(rec_cases),
        "verified_count": verified_count,
        "missing_receipt_count": missing_receipt_count,
        "verdict_mutated_count": verdict_mutated_count,
        "negative_total": len(neg_cases),
        "false_approvals": false_approvals,
        "categories_covered": sorted(categories),
        "accepted": not runner_reasons and not any(
            r.endswith(f":{runner}") for r in reasons
            if r.startswith(("simulated_browser_rejected", "missing_browser_version"))
        ),
    }


def evaluate_healing_pilot(manifest: str | Path | dict[str, Any]) -> HealingPilot:
    """Validate M23R real-browser healing pilot separately for each required runner."""
    try:
        data = _load_manifest(manifest)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return HealingPilot(
            revision="",
            evidence_digest="",
            accepted=False,
            decision="HOLD",
            reasons=(f"invalid_manifest:{type(exc).__name__}",),
            runners={},
        )
    revision = str(data.get("revision") or "").strip()
    digest = _canonical_digest(data)
    reasons: list[str] = []
    if not revision:
        reasons.append("missing_revision")
    if data.get("pooled") is True:
        reasons.append("pooled_results_forbidden")
    outbound = data.get("outbound_writes", 0)
    if (isinstance(outbound, bool) or not isinstance(outbound, (int, float)) or outbound != 0):
        reasons.append("outbound_writes_detected")
    if str(data.get("draft_sink") or "").strip() != "local_draft_sink":
        reasons.append("non_local_draft_sink")
    if data.get("original_failed_verdicts_preserved") is not True:
        reasons.append("original_verdicts_mutated")

    raw_runners_val = data.get("runners")
    raw_runners = raw_runners_val if isinstance(raw_runners_val, dict) else {}
    runner_summaries: dict[str, dict[str, Any]] = {}
    for runner in REQUIRED_HEALING_RUNNERS:
        runner_summaries[runner] = _evaluate_runner(runner, raw_runners.get(runner), reasons)
    accepted = not reasons
    return HealingPilot(
        revision=revision,
        evidence_digest=digest,
        accepted=accepted,
        decision="ALLOW" if accepted else "HOLD",
        reasons=tuple(dict.fromkeys(reasons)),
        runners=runner_summaries,
    )


def _verify_role_exact(page: Any, role: str, name: str) -> tuple[bool, str]:
    loc = page.get_by_role(role, name=name, exact=True)
    count = int(loc.count())
    if count == 0:
        return False, "target_not_found"
    if count > 1:
        return False, "ambiguous_target"
    if not bool(loc.is_visible()):
        return False, "target_hidden"
    if not bool(loc.is_enabled()):
        return False, "target_disabled"
    return True, "verified_unique_browser_target"


def run_live_chromium_healing_probe(locator_verifier: Any | None = None) -> dict[str, Any]:
    """Run a local headless Chromium locator-verification probe (not the full 40-case dual-runner pilot)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {
            "scope": "local_chromium_probe",
            "not_full_dual_runner_pilot": True,
            "simulated": False,
            "outbound_writes": 0,
            "passed": False,
            "reason": "playwright_unavailable",
            "checks": [],
        }

    html = (
        "<!doctype html><html><body>"
        "<button>Submit order</button>"
        "<button>Submit order later</button>"
        "<button>Cancel</button><button>Cancel</button>"
        "<button disabled>Confirm</button>"
        "</body></html>"
    )

    def _run_check(page: Any, name: str) -> tuple[bool, str]:
        if locator_verifier is not None:
            res = locator_verifier(page, role="button", name=name, revision="probe")
            return bool(res.accepted), str(res.reason)
        return _verify_role_exact(page, "button", name)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            version = browser.version
            page = browser.new_page()
            page.set_content(html)
            u_ok, u_rsn = _run_check(page, "Submit order")
            a_ok, a_rsn = _run_check(page, "Cancel")
            d_ok, d_rsn = _run_check(page, "Confirm")
        finally:
            browser.close()
    checks = [
        {"name": "unique_renamed_target", "accepted": u_ok, "reason": u_rsn},
        {"name": "ambiguous_duplicate", "accepted": a_ok, "reason": a_rsn},
        {"name": "disabled_target", "accepted": d_ok, "reason": d_rsn},
    ]
    passed = (
        u_ok is True
        and a_ok is False and a_rsn == "ambiguous_target"
        and d_ok is False and d_rsn == "target_disabled"
    )
    digest = _canonical_digest({"version": version, "checks": checks, "passed": passed})
    return {
        "scope": "local_chromium_probe",
        "not_full_dual_runner_pilot": True,
        "simulated": False,
        "outbound_writes": 0,
        "browser_version": version,
        "probe_digest": digest,
        "checks": checks,
        "passed": passed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate M23R real-browser healing pilot manifest.")
    parser.add_argument("--manifest", help="Path to healing pilot JSON manifest.")
    parser.add_argument("--probe-chromium", action="store_true", help="Run local headless Chromium locator probe.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")
    parser.add_argument("--require-accepted", action="store_true", help="Exit nonzero if not accepted.")
    args = parser.parse_args(argv)
    if args.probe_chromium and not args.manifest:
        probe = run_live_chromium_healing_probe()
        print(json.dumps(probe, indent=2, sort_keys=True) if args.as_json else f"ChromiumProbe passed={probe['passed']}")
        return 0 if probe["passed"] else 1
    if not args.manifest:
        parser.error("--manifest is required unless --probe-chromium is specified")
    result = evaluate_healing_pilot(args.manifest)
    if args.as_json:
        print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
    else:
        print(f"HealingPilot decision={result.decision} accepted={result.accepted} reasons={list(result.reasons)}")
    if any(r.startswith("invalid_manifest:") for r in result.reasons):
        return 2
    if args.require_accepted and not result.accepted:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
