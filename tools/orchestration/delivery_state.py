#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/orchestration/delivery_state.py — Unified Read-Only Delivery State Projection
-----------------------------------------------------------------------------------
Projects persisted /super-plan, /solo (Red/Green/Mutation/Purple), /review, and /ship
evidence on disk into a single deterministic DeliveryStateDTO + StateEnvelopeDTO with
zero side effects. Powers UX progress steppers, DX diagnostics, and AX single-call
post-/compact recovery.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from enum import Enum
import json
import os
from pathlib import Path
import sys
from typing import Dict, List, Optional, Sequence, Tuple

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.state_machine import build_state_envelope
from tools.orchestration.solo_contracts import (
    resolve_active_plan_path,
    resolve_red_receipt_path,
)


class DeliveryPhase(str, Enum):
    """Canonical phases across the Super-Plan -> Solo -> Review -> Ship delivery pipeline."""

    UNINITIALIZED = "UNINITIALIZED"
    PLANNED = "PLANNED"
    CERTIFIED_RED = "CERTIFIED_RED"
    CERTIFIED_GREEN = "CERTIFIED_GREEN"
    CERTIFIED_MUTATION = "CERTIFIED_MUTATION"
    CERTIFIED_PURPLE = "CERTIFIED_PURPLE"
    REVIEW_APPROVED = "REVIEW_APPROVED"
    SHIPPED = "SHIPPED"


DELIVERY_PHASE_TRANSITIONS: Dict[str, Tuple[str, ...]] = {
    DeliveryPhase.UNINITIALIZED.value: (
        DeliveryPhase.PLANNED.value,
        DeliveryPhase.CERTIFIED_RED.value,
    ),
    DeliveryPhase.PLANNED.value: (DeliveryPhase.CERTIFIED_RED.value,),
    DeliveryPhase.CERTIFIED_RED.value: (
        DeliveryPhase.CERTIFIED_GREEN.value,
        DeliveryPhase.CERTIFIED_RED.value,
    ),
    DeliveryPhase.CERTIFIED_GREEN.value: (
        DeliveryPhase.CERTIFIED_MUTATION.value,
        DeliveryPhase.CERTIFIED_PURPLE.value,
        DeliveryPhase.CERTIFIED_RED.value,
    ),
    DeliveryPhase.CERTIFIED_MUTATION.value: (
        DeliveryPhase.CERTIFIED_PURPLE.value,
        DeliveryPhase.REVIEW_APPROVED.value,
        DeliveryPhase.CERTIFIED_RED.value,
    ),
    DeliveryPhase.CERTIFIED_PURPLE.value: (
        DeliveryPhase.REVIEW_APPROVED.value,
        DeliveryPhase.CERTIFIED_RED.value,
    ),
    DeliveryPhase.REVIEW_APPROVED.value: (
        DeliveryPhase.SHIPPED.value,
        DeliveryPhase.CERTIFIED_RED.value,
    ),
    DeliveryPhase.SHIPPED.value: (),
}

_PHASE_VERSION: Dict[str, int] = {
    DeliveryPhase.UNINITIALIZED.value: 1,
    DeliveryPhase.PLANNED.value: 2,
    DeliveryPhase.CERTIFIED_RED.value: 3,
    DeliveryPhase.CERTIFIED_GREEN.value: 4,
    DeliveryPhase.CERTIFIED_MUTATION.value: 5,
    DeliveryPhase.CERTIFIED_PURPLE.value: 6,
    DeliveryPhase.REVIEW_APPROVED.value: 7,
    DeliveryPhase.SHIPPED.value: 8,
}


@dataclass(frozen=True)
class DeliveryStateDTO:
    """Read-only projection unifying Super-Plan, Solo, Review, and Ship evidence."""

    current_phase: str
    milestone_id: Optional[str]
    plan_path: Optional[str]
    evidence: Dict[str, Dict[str, object]]
    missing_evidence: Tuple[str, ...]
    state_envelope: Dict[str, object]

    def to_dict(self) -> Dict[str, object]:
        return {
            "current_phase": self.current_phase,
            "milestone_id": self.milestone_id,
            "plan_path": self.plan_path,
            "evidence": self.evidence,
            "missing_evidence": list(self.missing_evidence),
            "state_envelope": self.state_envelope,
        }


def _read_receipt_status(path: Path, expected_status: str, is_review: bool = False) -> Dict[str, object]:
    if not path.is_file():
        return {"exists": False, "path": str(path), "status": "MISSING", "certified": False}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Receipt root must be a JSON object")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return {
            "exists": True,
            "path": str(path),
            "status": "CORRUPTED",
            "certified": False,
            "error": str(exc),
        }

    if is_review:
        verdict = str(data.get("verdict") or "UNKNOWN")
        certified = verdict == "APPROVED" and bool(data.get("passed", False))
        return {
            "exists": True,
            "path": str(path),
            "status": verdict,
            "certified": certified,
            "must_fix_count": int(data.get("must_fix_count", 0) or 0),
        }

    status = str(data.get("status") or "UNKNOWN")
    certified = status == expected_status
    return {
        "exists": True,
        "path": str(path),
        "status": status,
        "certified": certified,
    }


def _resolve_phase_receipt(
    red_path: Path,
    repo_root: Path,
    phase: str,
    milestone_id: Optional[str],
) -> Path:
    scoped = red_path.with_name(f"{red_path.stem}.{phase}.json")
    if scoped.is_file() or milestone_id:
        return scoped
    return repo_root / "reports" / f"tdd_{phase}_receipt.json"


def _recommended_next_command(
    phase: str,
    plan_path: Optional[str],
    milestone_id: Optional[str],
) -> str:
    ms_flag = f" --milestone {milestone_id}" if milestone_id else ""
    plan_flag = f" --plan {plan_path}" if plan_path else ""
    commands = {
        DeliveryPhase.UNINITIALIZED.value: "python tools/design/super_plan_engine.py route --task \"<task>\" --json",
        DeliveryPhase.PLANNED.value: f"python tools/orchestration/solo_runner.py --red{ms_flag} --require-four-scenarios --test-cmd \"pytest <test>\" --json",
        DeliveryPhase.CERTIFIED_RED.value: f"python tools/orchestration/solo_runner.py --green{ms_flag} --test-cmd \"pytest <test>\" --json",
        DeliveryPhase.CERTIFIED_GREEN.value: "python tools/orchestration/solo_runner.py --mutation --target <src> --test-cmd \"pytest <test>\" --threshold 80.0 --json",
        DeliveryPhase.CERTIFIED_MUTATION.value: f"python tools/orchestration/solo_runner.py --purple{ms_flag} --json",
        DeliveryPhase.CERTIFIED_PURPLE.value: f"python tools/orchestration/senior_code_review.py{plan_flag} --strict-solo --json",
        DeliveryPhase.REVIEW_APPROVED.value: f"python tools/orchestration/workflow_cli.py ship{plan_flag} --json",
        DeliveryPhase.SHIPPED.value: "Delivery completed and shipped.",
    }
    return commands[phase]


def _determine_delivery_phase(
    shipped: bool,
    plan_ev: Dict[str, object],
    red_ev: Dict[str, object],
    green_ev: Dict[str, object],
    mutation_ev: Dict[str, object],
    purple_ev: Dict[str, object],
    review_ev: Dict[str, object],
) -> str:
    checks = (
        (shipped, DeliveryPhase.SHIPPED.value),
        (bool(review_ev["certified"]), DeliveryPhase.REVIEW_APPROVED.value),
        (bool(purple_ev["certified"]), DeliveryPhase.CERTIFIED_PURPLE.value),
        (bool(mutation_ev["certified"]), DeliveryPhase.CERTIFIED_MUTATION.value),
        (bool(green_ev["certified"]), DeliveryPhase.CERTIFIED_GREEN.value),
        (bool(red_ev["certified"]), DeliveryPhase.CERTIFIED_RED.value),
        (bool(plan_ev["exists"]), DeliveryPhase.PLANNED.value),
    )
    for condition, phase in checks:
        if condition:
            return phase
    return DeliveryPhase.UNINITIALIZED.value


def add_delivery_status_args(parser: argparse.ArgumentParser) -> None:
    """Attaches standard delivery-status CLI flags to an argparse parser."""
    parser.add_argument("--repo-root", default=".", help="Repository root directory")
    parser.add_argument("--plan", default=None, help="Explicit Super-Plan path")
    parser.add_argument("--milestone", default=None, help="Milestone Node ID (e.g. M1)")
    parser.add_argument("--plan-slug", default=None, help="Optional plan slug namespace")
    parser.add_argument("--receipt-path", default=None, help="Explicit Red receipt path")
    parser.add_argument("--review-receipt", default=None, help="Explicit review receipt path")
    parser.add_argument("--json", action="store_true", help="Emit JSON payload")
def resolve_delivery_state(
    repo_root: str = ".",
    plan_path: Optional[str] = None,
    milestone_id: Optional[str] = None,
    plan_slug: Optional[str] = None,
    receipt_path: Optional[str] = None,
    review_receipt_path: Optional[str] = None,
    shipped: bool = False,
) -> Dict[str, object]:
    """Projects persisted plan and receipt files into a unified DeliveryStateDTO dictionary."""
    root = Path(os.path.abspath(repo_root or "."))
    ms_clean = str(milestone_id).strip() if milestone_id and str(milestone_id).strip() else None

    resolved_plan = resolve_active_plan_path(str(root), explicit_path=plan_path)
    plan_ev: Dict[str, object] = {"exists": False, "path": resolved_plan, "status": "MISSING", "certified": False}
    blocked_reason: Optional[str] = None

    if resolved_plan and os.path.isfile(resolved_plan):
        plan_text = Path(resolved_plan).read_text(encoding="utf-8", errors="replace")
        has_placeholder = "<<FILL:" in plan_text or "NEEDS_REFINEMENT" in plan_text
        plan_ev = {
            "exists": True,
            "path": resolved_plan,
            "status": "DRAFT_PLACEHOLDERS" if has_placeholder else "READY",
            "certified": not has_placeholder,
        }
        if has_placeholder:
            blocked_reason = "Active plan contains unfilled <<FILL:...>> placeholders or NEEDS_REFINEMENT markers."

    red_path = Path(
        resolve_red_receipt_path(
            str(root),
            milestone_id=ms_clean,
            explicit_path=receipt_path,
            plan_slug=plan_slug,
        )
    )
    red_ev = _read_receipt_status(red_path, expected_status="CERTIFIED_RED")
    green_ev = _read_receipt_status(
        _resolve_phase_receipt(red_path, root, "green", ms_clean),
        expected_status="CERTIFIED_GREEN",
    )
    mutation_ev = _read_receipt_status(
        _resolve_phase_receipt(red_path, root, "mutation", ms_clean),
        expected_status="CERTIFIED_MUTATION",
    )
    purple_ev = _read_receipt_status(
        _resolve_phase_receipt(red_path, root, "purple", ms_clean),
        expected_status="CERTIFIED_PURPLE",
    )

    if review_receipt_path and str(review_receipt_path).strip():
        rev_p = Path(review_receipt_path)
        rev_path = rev_p if rev_p.is_absolute() else (root / rev_p)
    else:
        rev_path = root / "reports" / "code_review_receipt.json"
    review_ev = _read_receipt_status(rev_path, expected_status="APPROVED", is_review=True)

    for label, ev in (
        ("red", red_ev),
        ("green", green_ev),
        ("mutation", mutation_ev),
        ("purple", purple_ev),
        ("review", review_ev),
    ):
        if ev["status"] == "CORRUPTED" and blocked_reason is None:
            blocked_reason = f"Corrupted {label} receipt at '{ev['path']}': {ev.get('error', 'invalid JSON')}."

    if review_ev["exists"] and not review_ev["certified"] and review_ev["status"] != "CORRUPTED":
        blocked_reason = f"Review receipt verdict is '{review_ev['status']}' (must be APPROVED before shipping)."

    current_phase = _determine_delivery_phase(
        shipped=shipped,
        plan_ev=plan_ev,
        red_ev=red_ev,
        green_ev=green_ev,
        mutation_ev=mutation_ev,
        purple_ev=purple_ev,
        review_ev=review_ev,
    )

    evidence = {
        "plan": plan_ev,
        "red": red_ev,
        "green": green_ev,
        "mutation": mutation_ev,
        "purple": purple_ev,
        "review": review_ev,
    }
    missing: List[str] = [name for name, ev in evidence.items() if not ev["certified"]]
    envelope = build_state_envelope(
        machine="solo_delivery",
        current_state=current_phase,
        transitions=DELIVERY_PHASE_TRANSITIONS,
        terminal_states=(DeliveryPhase.SHIPPED.value,),
        blocked_reason=blocked_reason,
        recommended_action=_recommended_next_command(current_phase, resolved_plan, ms_clean),
        state_version=_PHASE_VERSION[current_phase],
    ).to_dict()

    return DeliveryStateDTO(
        current_phase=current_phase,
        milestone_id=ms_clean,
        plan_path=resolved_plan,
        evidence=evidence,
        missing_evidence=tuple(missing),
        state_envelope=envelope,
    ).to_dict()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-Only Unified Delivery State Projection")
    add_delivery_status_args(parser)
    args = parser.parse_args(argv)

    payload = resolve_delivery_state(
        repo_root=args.repo_root,
        plan_path=args.plan,
        milestone_id=args.milestone,
        plan_slug=args.plan_slug,
        receipt_path=args.receipt_path,
        review_receipt_path=args.review_receipt,
    )
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        env = payload["state_envelope"]
        if isinstance(env, dict):
            print(f"Delivery Phase: {payload['current_phase']} (v{env['state_version']})")
            print(f"Recommended Next: {env['recommended_action']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
