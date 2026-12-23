# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Adapter binding one approved manual CaseRevision to the browser engine.

Enforces the 8-step direct-batch bound (never silently splitting a case across
sessions), requires an explicit expected assertion, flags prose steps that
need manual mapping, and binds run receipts to the exact case digest.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
import time
from typing import Any, Mapping, Sequence

from desktop.qc_store import CaseRevision, StepDraft

MAX_DIRECT_STEPS = 8
_ACTION_VERB_RE = re.compile(r"^(?:navigate|goto|open|click|fill|type|select|check|press|hover|wait|assert)\b", re.IGNORECASE)

__all__ = [
    "MAX_DIRECT_STEPS",
    "BrowserGrant",
    "BrowserPlan",
    "case_digest",
    "prepare_replay",
    "validate_case_plan_payload",
    "render_direct_batch_json",
]


@dataclass(frozen=True)
class BrowserGrant:
    purpose: str
    project_id: str
    digest: str
    expires_at_ms: int
    nonce: str


@dataclass(frozen=True)
class BrowserPlan:
    case_id: str
    revision: int
    steps: tuple[StepDraft, ...]
    unsupported_steps: tuple[int, ...]
    requires_mapping: bool
    assertion_present: bool
    digest: str


def case_digest(case_rev: CaseRevision) -> str:
    """Compute canonical SHA-256 digest of a CaseRevision for replay binding."""
    payload = json.dumps(
        {
            "project_id": case_rev.scope.project_id,
            "case_id": case_rev.case_id,
            "revision": case_rev.revision,
            "status": case_rev.status,
            "steps": [
                {"ordinal": s.ordinal, "action": s.action, "expected": s.expected, "input_ref": s.input_ref}
                for s in case_rev.steps
            ],
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _validate_steps_common(steps: Sequence[StepDraft]) -> tuple[tuple[int, ...], bool]:
    if not steps:
        raise ValueError("Case must contain at least one step for browser replay")
    if len(steps) > MAX_DIRECT_STEPS:
        raise ValueError(f"Direct browser batch limit is {MAX_DIRECT_STEPS} steps; refusing silent split")
    has_assertion = all(bool((s.expected or "").strip()) for s in steps)
    if not has_assertion:
        raise ValueError("Explicit expected assertion is required on every step")
    unsupported = tuple(
        s.ordinal for s in steps if not _ACTION_VERB_RE.match((s.action or "").strip())
    )
    return unsupported, has_assertion


def prepare_replay(case_rev: CaseRevision, grant: BrowserGrant) -> BrowserPlan:
    """Validate grant and adapt one approved CaseRevision into a BrowserPlan."""
    if case_rev.status != "approved":
        raise ValueError(f"Only approved case revisions can run in browser (got {case_rev.status})")
    if grant.purpose != "browse":
        raise ValueError(f"Invalid browser grant purpose: {grant.purpose}")
    if grant.project_id != case_rev.scope.project_id:
        raise ValueError("Browser grant project mismatch")
    if grant.expires_at_ms <= int(time.time() * 1000):
        raise ValueError("Browser grant expired")
    if not (grant.nonce or "").strip():
        raise ValueError("Browser grant nonce required")
    digest = case_digest(case_rev)
    if grant.digest != digest:
        raise ValueError("Browser grant digest mismatch")
    unsupported, has_assertion = _validate_steps_common(case_rev.steps)
    return BrowserPlan(
        case_id=case_rev.case_id,
        revision=case_rev.revision,
        steps=case_rev.steps,
        unsupported_steps=unsupported,
        requires_mapping=bool(unsupported),
        assertion_present=has_assertion,
        digest=digest,
    )


def validate_case_plan_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a serialized `qc_case_plan` sent through workspace `run` op."""
    if not isinstance(payload, dict):
        raise ValueError("qc_case_plan must be an object")
    if payload.get("status") != "approved":
        raise ValueError("Only approved cases can run in browser")
    raw_steps = payload.get("steps")
    if not isinstance(raw_steps, list):
        raise ValueError("qc_case_plan steps must be a list")
    steps = tuple(
        StepDraft(
            ordinal=int(s.get("ordinal", idx + 1)),
            action=str(s.get("action") or ""),
            expected=str(s.get("expected") or ""),
            input_ref=s.get("input_ref"),
        )
        for idx, s in enumerate(raw_steps)
        if isinstance(s, dict)
    )
    unsupported, _ = _validate_steps_common(steps)
    return {
        "case_id": str(payload.get("case_id") or ""),
        "revision": int(payload.get("revision") or 0),
        "step_count": len(steps),
        "requires_mapping": bool(unsupported),
        "unsupported_steps": list(unsupported),
    }


def render_direct_batch_json(plan: BrowserPlan) -> str:
    """Serialize a validated BrowserPlan into direct JSON step batch format."""
    rows = [
        {
            "id": plan.case_id,
            "step": s.ordinal,
            "action": s.action,
            "data": s.input_ref or "",
            "expected": s.expected,
        }
        for s in plan.steps
    ]
    return json.dumps(rows, ensure_ascii=False, indent=2)
