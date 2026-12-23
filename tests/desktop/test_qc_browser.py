# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Behavioral, bounds, assertion-gate, and grant tests for desktop/qc_browser.py."""
from dataclasses import FrozenInstanceError
import time

import pytest


def _grant(project_id: str, digest: str, *, ttl_ms: int = 60_000, purpose: str = "browse"):
    from desktop import qc_browser
    return qc_browser.BrowserGrant(
        purpose=purpose,
        project_id=project_id,
        digest=digest,
        expires_at_ms=int(time.time() * 1000) + ttl_ms,
        nonce="bg-1",
    )


def test_prepare_replay_approved_case_bounds_and_assertion_gate():
    from desktop import qc_browser, qc_store

    scope = qc_store.WorkScope("prj_b1", "B1", "staging", 1)
    approved = qc_store.CaseRevision(
        scope=scope,
        case_id="TC-B1",
        revision=1,
        status="approved",
        steps=(
            qc_store.StepDraft(1, "navigate https://example.test/login", "Page shows Sign in", None),
            qc_store.StepDraft(2, "click #submit", "Banner visible", None),
        ),
        requirement_refs=("AC-01",),
    )
    digest = qc_browser.case_digest(approved)
    plan = qc_browser.prepare_replay(approved, _grant("prj_b1", digest))
    assert isinstance(plan, qc_browser.BrowserPlan)
    assert plan.case_id == "TC-B1" and plan.revision == 1
    assert plan.assertion_present is True
    assert len(plan.steps) == 2
    assert plan.digest == digest
    with pytest.raises(FrozenInstanceError):
        plan.assertion_present = False  # type: ignore[misc]

    # Five-column Markdown export matches testcase_executor schema & keeps Unicode
    vn_case = qc_store.CaseRevision(
        scope=scope, case_id="TC-VN", revision=1, status="approved",
        steps=(qc_store.StepDraft(1, "click #btn", "Hiển thị thành công", "SAVE10"),),
    )
    vn_plan = qc_browser.prepare_replay(vn_case, _grant("prj_b1", qc_browser.case_digest(vn_case)))
    vn_json = qc_browser.render_direct_batch_json(vn_plan)
    assert "Hiển thị thành công" in vn_json and "SAVE10" in vn_json

    g = _grant("prj_b1", digest)
    with pytest.raises(FrozenInstanceError):
        g.nonce = "tamper"  # type: ignore[misc]

    # Direct validate_case_plan_payload happy path checks exact normalized fields
    res_plan = qc_browser.validate_case_plan_payload({
        "case_id": "TC-DIRECT",
        "revision": 3,
        "status": "approved",
        "steps": [{"action": "click #ok", "expected": "Saved"}, {"action": "Review mood", "expected": "Happy"}],
    })
    assert res_plan == {
        "case_id": "TC-DIRECT",
        "revision": 3,
        "step_count": 2,
        "requires_mapping": True,
        "unsupported_steps": [2],
    }

    md = qc_browser.render_direct_batch_json(plan)
    assert "TC-B1" in md and "Banner visible" in md

    # Draft case rejected
    draft = qc_store.CaseRevision(scope, "TC-B1", 2, "draft", approved.steps)
    with pytest.raises(ValueError, match="approved"):
        qc_browser.prepare_replay(draft, _grant("prj_b1", qc_browser.case_digest(draft)))

    # > 8 steps rejected rather than silently splitting across sessions
    nine_steps = tuple(qc_store.StepDraft(i, f"click #b{i}", f"ok {i}") for i in range(1, 10))
    big = qc_store.CaseRevision(scope, "TC-BIG", 1, "approved", nine_steps)
    with pytest.raises(ValueError, match="8|limit"):
        qc_browser.prepare_replay(big, _grant("prj_b1", qc_browser.case_digest(big)))

    # Missing assertion rejected
    no_exp = qc_store.CaseRevision(scope, "TC-NOEXP", 1, "approved", (qc_store.StepDraft(1, "click #a", "   "),))
    with pytest.raises(ValueError, match="assertion|expected"):
        qc_browser.prepare_replay(no_exp, _grant("prj_b1", qc_browser.case_digest(no_exp)))

    # Natural prose step flagged as requires_mapping without silent guessing
    prose = qc_store.CaseRevision(scope, "TC-PROSE", 1, "approved", (qc_store.StepDraft(1, "Verify the user feels happy about checkout", "Checkout looks fine"),))
    prose_plan = qc_browser.prepare_replay(prose, _grant("prj_b1", qc_browser.case_digest(prose)))
    assert prose_plan.requires_mapping is True
    assert len(prose_plan.unsupported_steps) == 1

    # Expired / wrong-project / wrong-digest / wrong-purpose grant rejected
    with pytest.raises(ValueError, match="expired"):
        qc_browser.prepare_replay(approved, _grant("prj_b1", digest, ttl_ms=-1000))
    with pytest.raises(ValueError, match="project"):
        qc_browser.prepare_replay(approved, _grant("prj_other", digest))
    with pytest.raises(ValueError, match="digest"):
        qc_browser.prepare_replay(approved, _grant("prj_b1", "0" * 64))
    with pytest.raises(ValueError, match="purpose"):
        qc_browser.prepare_replay(approved, _grant("prj_b1", digest, purpose="import"))


def test_workspace_dispatch_validates_qc_case_plan(tmp_path):
    from desktop import workspace

    state = workspace.ChatState(tmp_path, None, None)
    try:
        # Missing assertion in qc_case_plan fails closed even with allow_browser=True
        with pytest.raises(ValueError, match="assertion|expected"):
            workspace.dispatch(state, {
                "op": "run",
                "allow_browser": True,
                "body": {
                    "backend": "deterministic_only",
                    "goal": "Run case",
                    "qc_case_plan": {"case_id": "TC-1", "revision": 1, "status": "approved", "steps": [{"ordinal": 1, "action": "click #x", "expected": ""}]},
                },
            })
        # > 8 steps rejected in workspace dispatch too
        with pytest.raises(ValueError, match="8|limit"):
            workspace.dispatch(state, {
                "op": "run",
                "allow_browser": True,
                "body": {
                    "backend": "deterministic_only",
                    "goal": "Run big case",
                    "qc_case_plan": {
                        "case_id": "TC-BIG",
                        "revision": 1,
                        "status": "approved",
                        "steps": [{"ordinal": i, "action": f"click #{i}", "expected": "ok"} for i in range(1, 10)],
                    },
                },
            })
        # Live drive requires explicit approval flag
        with pytest.raises(PermissionError):
            workspace.dispatch(state, {
                "op": "run",
                "allow_browser": False,
                "body": {
                    "backend": "deterministic_only",
                    "mode": "drive",
                    "goal": "Run case",
                },
            })
    finally:
        state.close_workspace()


def test_workspace_record_start_stop_discard_never_emits_pass(tmp_path):
    from desktop import workspace

    state = workspace.ChatState(tmp_path, None, None)
    try:
        # Missing allow_browser or opt_in fails closed
        with pytest.raises(PermissionError):
            workspace.dispatch(state, {"op": "record-start", "body": {"opt_in": True}})
        with pytest.raises(ValueError, match="opt_in"):
            workspace.dispatch(state, {"op": "record-start", "allow_browser": True, "body": {"opt_in": False}})

        started = workspace.dispatch(state, {"op": "record-start", "allow_browser": True, "body": {"opt_in": True}})
        assert started["recording"] is True and started["verified"] is False and started["exportable"] is False

        stopped = workspace.dispatch(state, {"op": "record-stop", "body": {"steps": [
            {"action": "click", "target": "#ok", "is_trusted": True},
            {"action": "fill", "target": "#user", "value": "secret-val", "is_trusted": True},
        ]}})
        assert stopped["verified"] is False and stopped["exportable"] is False
        assert len(stopped["steps"]) == 2
        assert stopped["steps"][1]["value"] == "{{INPUT_1}}"
        assert "secret-val" not in str(stopped)

        discarded = workspace.dispatch(state, {"op": "record-discard"})
        assert discarded["discarded"] is True

        # Unknown record op rejected
        with pytest.raises(ValueError):
            workspace.dispatch(state, {"op": "record-eval"})
    finally:
        state.close_workspace()
