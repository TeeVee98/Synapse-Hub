#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario Battery for Read-Only Delivery State Projection (Plan -> Red -> Green -> Mutation -> Purple -> Review -> Ship)."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path

import pytest

from tools.orchestration.delivery_state import (
    DeliveryPhase,
    DeliveryStateDTO,
    main as delivery_main,
    resolve_delivery_state,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def test_delivery_state_positive_full_eight_phase_progression(tmp_path: Path) -> None:
    """Positive: Projects all 8 phases monotonically with accurate missing_evidence, state_version, and recommended_action."""
    # 1. UNINITIALIZED
    s0 = resolve_delivery_state(repo_root=str(tmp_path))
    assert s0["current_phase"] == DeliveryPhase.UNINITIALIZED.value
    assert s0["state_envelope"]["machine"] == "solo_delivery"
    assert s0["state_envelope"]["current_state"] == "UNINITIALIZED"
    assert s0["state_envelope"]["terminal"] is False
    assert s0["state_envelope"]["state_version"] == 1
    assert s0["state_envelope"]["blocked_reason"] is None
    assert "super_plan_engine.py" in str(s0["state_envelope"]["recommended_action"])
    assert "plan" in s0["missing_evidence"]

    # 2. PLANNED
    plan_file = tmp_path / ".synapse" / "plans" / "demo-plan.md"
    plan_file.parent.mkdir(parents=True, exist_ok=True)
    plan_file.write_text("# Valid Plan\n\n## 3. Atomic Milestones\n- Node ID: M1\n", encoding="utf-8")
    s1 = resolve_delivery_state(repo_root=str(tmp_path), plan_path=str(plan_file), milestone_id="M1")
    assert s1["current_phase"] == DeliveryPhase.PLANNED.value
    assert s1["state_envelope"]["state_version"] == 2
    assert "--red" in str(s1["state_envelope"]["recommended_action"])
    assert "red" in s1["missing_evidence"]

    # 3. CERTIFIED_RED (milestone-scoped)
    red_path = tmp_path / "reports" / "solo_receipts" / "M1_red.json"
    _write_json(red_path, {"status": "CERTIFIED_RED", "passed": True, "milestone_id": "M1"})
    s2 = resolve_delivery_state(repo_root=str(tmp_path), plan_path=str(plan_file), milestone_id="M1")
    assert s2["current_phase"] == DeliveryPhase.CERTIFIED_RED.value
    assert s2["state_envelope"]["state_version"] == 3
    assert "--green" in str(s2["state_envelope"]["recommended_action"])
    assert s2["evidence"]["red"]["certified"] is True

    # 4. CERTIFIED_GREEN
    green_path = tmp_path / "reports" / "solo_receipts" / "M1_red.green.json"
    _write_json(green_path, {"status": "CERTIFIED_GREEN", "passed": True})
    s3 = resolve_delivery_state(repo_root=str(tmp_path), plan_path=str(plan_file), milestone_id="M1")
    assert s3["current_phase"] == DeliveryPhase.CERTIFIED_GREEN.value
    assert s3["state_envelope"]["state_version"] == 4
    assert "--mutation" in str(s3["state_envelope"]["recommended_action"])
    assert s3["evidence"]["green"]["certified"] is True

    # 5. CERTIFIED_MUTATION
    mut_path = tmp_path / "reports" / "solo_receipts" / "M1_red.mutation.json"
    _write_json(mut_path, {"status": "CERTIFIED_MUTATION", "passed": True, "mutation_score": 92.0})
    s4 = resolve_delivery_state(repo_root=str(tmp_path), plan_path=str(plan_file), milestone_id="M1")
    assert s4["current_phase"] == DeliveryPhase.CERTIFIED_MUTATION.value
    assert s4["state_envelope"]["state_version"] == 5
    assert "--purple" in str(s4["state_envelope"]["recommended_action"])

    # 6. CERTIFIED_PURPLE
    purple_path = tmp_path / "reports" / "solo_receipts" / "M1_red.purple.json"
    _write_json(purple_path, {"status": "CERTIFIED_PURPLE", "passed": True})
    s5 = resolve_delivery_state(repo_root=str(tmp_path), plan_path=str(plan_file), milestone_id="M1")
    assert s5["current_phase"] == DeliveryPhase.CERTIFIED_PURPLE.value
    assert s5["state_envelope"]["state_version"] == 6
    assert "senior_code_review.py" in str(s5["state_envelope"]["recommended_action"])

    # 7. REVIEW_APPROVED
    rev_path = tmp_path / "reports" / "code_review_receipt.json"
    _write_json(rev_path, {"verdict": "APPROVED", "passed": True, "must_fix_count": 0})
    s6 = resolve_delivery_state(repo_root=str(tmp_path), plan_path=str(plan_file), milestone_id="M1")
    assert s6["current_phase"] == DeliveryPhase.REVIEW_APPROVED.value
    assert s6["state_envelope"]["state_version"] == 7
    assert s6["state_envelope"]["terminal"] is False
    assert "workflow_cli.py ship" in str(s6["state_envelope"]["recommended_action"])
    assert s6["missing_evidence"] == []

    # 8. SHIPPED (terminal)
    s7 = resolve_delivery_state(
        repo_root=str(tmp_path),
        plan_path=str(plan_file),
        milestone_id="M1",
        shipped=True,
    )
    assert s7["current_phase"] == DeliveryPhase.SHIPPED.value
    assert s7["state_envelope"]["current_state"] == "SHIPPED"
    assert s7["state_envelope"]["terminal"] is True
    assert s7["state_envelope"]["allowed_next"] == []
    assert s7["state_envelope"]["state_version"] == 8


def test_delivery_state_negative_corrupted_and_blocked_receipts(tmp_path: Path) -> None:
    """Negative: Unfilled plan placeholders, corrupted JSON receipts, and CHANGES_REQUESTED populate blocked_reason."""
    # Plan with unfilled <<FILL:...>> sentinel
    bad_plan = tmp_path / ".synapse" / "plans" / "draft.md"
    bad_plan.parent.mkdir(parents=True, exist_ok=True)
    bad_plan.write_text("# Draft Plan\n- <<FILL:target>>\n", encoding="utf-8")
    draft_state = resolve_delivery_state(repo_root=str(tmp_path), plan_path=str(bad_plan))
    assert draft_state["current_phase"] == DeliveryPhase.PLANNED.value
    assert draft_state["state_envelope"]["blocked_reason"] is not None
    assert "placeholder" in str(draft_state["state_envelope"]["blocked_reason"]).lower()

    # Corrupted Red receipt
    corrupt_red = tmp_path / "reports" / "tdd_red_receipt.json"
    corrupt_red.parent.mkdir(parents=True, exist_ok=True)
    corrupt_red.write_text("{corrupt", encoding="utf-8")
    corrupt_state = resolve_delivery_state(repo_root=str(tmp_path), receipt_path=str(corrupt_red))
    assert corrupt_state["evidence"]["red"]["exists"] is True
    assert corrupt_state["evidence"]["red"]["status"] == "CORRUPTED"
    assert corrupt_state["evidence"]["red"]["certified"] is False
    assert corrupt_state["state_envelope"]["blocked_reason"] is not None

    # Review APPROVED without passed=True must NOT be certified
    unpassed_rev = tmp_path / "reports" / "unpassed_review.json"
    _write_json(unpassed_rev, {"verdict": "APPROVED"})
    unpassed_state = resolve_delivery_state(
        repo_root=str(tmp_path),
        review_receipt_path=str(unpassed_rev),
    )
    assert unpassed_state["evidence"]["review"]["certified"] is False

    # Review CHANGES_REQUESTED blocks progression to REVIEW_APPROVED and preserves must_fix_count
    clean_plan = tmp_path / ".synapse" / "plans" / "clean.md"
    clean_plan.write_text("# Clean Plan\n", encoding="utf-8")
    _write_json(tmp_path / "reports" / "tdd_red_receipt.json", {"status": "CERTIFIED_RED", "passed": True})
    _write_json(tmp_path / "reports" / "code_review_receipt.json", {"verdict": "CHANGES_REQUESTED", "passed": False, "must_fix_count": 2})
    blocked_rev = resolve_delivery_state(repo_root=str(tmp_path), plan_path=str(clean_plan))
    assert blocked_rev["current_phase"] == DeliveryPhase.CERTIFIED_RED.value
    assert blocked_rev["evidence"]["review"]["certified"] is False
    assert blocked_rev["evidence"]["review"]["must_fix_count"] == 2
    assert "CHANGES_REQUESTED" in str(blocked_rev["state_envelope"]["blocked_reason"])

    # DeliveryStateDTO must be immutable (frozen=True)
    dto = DeliveryStateDTO(
        current_phase="PLANNED",
        milestone_id=None,
        plan_path=None,
        evidence={},
        missing_evidence=(),
        state_envelope={},
    )
    with pytest.raises(FrozenInstanceError):
        dto.current_phase = "SHIPPED"  # type: ignore[misc]


def test_delivery_state_boundary_global_receipts_and_slug_namespace(tmp_path: Path) -> None:
    """Boundary: Global receipts (tdd_mutation_receipt.json / tdd_purple_receipt.json) and plan_slug scoping work."""
    _write_json(tmp_path / "reports" / "tdd_red_receipt.json", {"status": "CERTIFIED_RED", "passed": True})
    _write_json(tmp_path / "reports" / "tdd_mutation_receipt.json", {"status": "CERTIFIED_MUTATION", "passed": True})
    _write_json(tmp_path / "reports" / "tdd_purple_receipt.json", {"status": "CERTIFIED_PURPLE", "passed": True})

    global_state = resolve_delivery_state(repo_root=str(tmp_path))
    assert global_state["current_phase"] == DeliveryPhase.CERTIFIED_PURPLE.value
    assert global_state["evidence"]["mutation"]["certified"] is True
    assert global_state["evidence"]["purple"]["certified"] is True
    assert global_state["milestone_id"] is None

    # Plan-slug-namespaced milestone Red receipt
    slug_red = tmp_path / "reports" / "solo_receipts" / "wave2__M4_red.json"
    _write_json(slug_red, {"status": "CERTIFIED_RED", "passed": True, "milestone_id": "M4"})
    slug_state = resolve_delivery_state(repo_root=str(tmp_path), milestone_id="M4", plan_slug="wave2")
    assert slug_state["evidence"]["red"]["exists"] is True
    assert slug_state["evidence"]["red"]["certified"] is True
    assert slug_state["milestone_id"] == "M4"
    assert slug_state["current_phase"] == DeliveryPhase.CERTIFIED_RED.value


def test_delivery_state_cli_json_and_human_output(tmp_path: Path, capsys) -> None:
    """CLI/Resilience: delivery_state.py --repo-root <dir> --json and human mode return exit code 0."""
    rc_json = delivery_main(["--repo-root", str(tmp_path), "--json"])
    assert rc_json == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["current_phase"] == DeliveryPhase.UNINITIALIZED.value
    assert payload["state_envelope"]["machine"] == "solo_delivery"

    rc_text = delivery_main(["--repo-root", str(tmp_path)])
    assert rc_text == 0
    out_text = capsys.readouterr().out
    assert "UNINITIALIZED" in out_text
