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

        from types import SimpleNamespace
        from tools.computer_use.drivers.live_browser_driver import VisiblePlaywrightDriver
        from unittest.mock import Mock
        start = {"op": "record-start", "allow_browser": True, "body": {"opt_in": True}}
        with pytest.raises(ValueError, match="browser"):
            workspace.dispatch(state, start)
        driver = VisiblePlaywrightDriver()
        driver._call_rpc = Mock(side_effect=[
            {"ok": True, "recording": True},
            {"ok": True, "steps": [
                {"action": "click", "target": "#ok", "is_trusted": True},
                {"action": "fill", "target": "#user", "value": "secret-val", "is_trusted": True},
                {"action": "fill", "target": "#password", "sensitive": True, "is_trusted": True},
            ]},
            {"ok": True, "discarded": True},
        ])
        state.browser = SimpleNamespace(driver=driver, close_browser=lambda: {"ok": True})
        started = workspace.dispatch(state, start)
        assert started["recording"] is True and started["verified"] is False and started["exportable"] is False
        with pytest.raises(ValueError, match="active"):
            workspace.dispatch(state, start)
        stopped = workspace.dispatch(state, {"op": "record-stop", "body": {"steps": [
            {"action": "click", "target": "#forged", "is_trusted": True},
        ]}})
        assert stopped["steps"][0]["target"] == "#ok"
        assert "#forged" not in str(stopped)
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


def test_recording_replay_requires_original_session_review_and_explicit_assertion(tmp_path):
    import json
    from types import SimpleNamespace
    from unittest.mock import Mock
    from desktop import workspace

    state = workspace.ChatState(tmp_path, None, None)
    driver = Mock(stopped=False)
    driver.start_recording.return_value = {"recording": True}
    driver.stop_recording.return_value = SimpleNamespace(
        steps=({"action": "click", "target": "#apply", "verified": False},), paused_reason="")
    state.browser = SimpleNamespace(driver=driver, current_url="https://sample.test/cart",
                                    close_browser=Mock(return_value={"ok": True}))
    state.start_run = Mock(return_value={"ok": True})
    state.mode = "drive"
    try:
        workspace.dispatch(state, {"op": "record-start", "allow_browser": True, "body": {"opt_in": True}})
        draft = workspace.dispatch(state, {"op": "record-stop"})
        assert draft["replay_url"] == "https://sample.test/cart"
        body = dict(backend="deterministic_only", mode="drive", reviewed=True,
                    replay_id=draft["replay_id"], assertion="Discount applied")
        def replay(**changes):
            return workspace.dispatch(state, {"op": "run", "allow_browser": True,
                                               "body": {**body, **changes}})
        for invalid in ({"assertion": ""}, {"reviewed": False}, {"replay_id": "old"},
                        {"goal": "forged"}, {"mode": "dry-run"}):
            with pytest.raises(ValueError):
                replay(**invalid)
        state.mode = "dry-run"
        with pytest.raises(ValueError):
            replay()
        state.mode = "drive"
        state.browser.driver = Mock()
        with pytest.raises(ValueError):
            replay()
        state.browser.driver = driver
        state.start_run.assert_not_called()
        assert replay()["ok"]
        submitted = state.start_run.call_args.args[0]
        assert submitted["backend"] == "deterministic_only" and submitted["url"] == draft["replay_url"]
        assert json.loads(submitted["goal"]) == [{"action": "click", "target": "#apply"},
                                                 {"action": "assert_text", "target": "body", "value": "Discount applied"}]
        assert not state.exportable
        with pytest.raises(ValueError):
            replay()
        state.start_run.assert_called_once()
    finally:
        state.close_workspace()


def test_m35_positive_negative_boundary_resilience_evidence_verdict(tmp_path):
    """M35: EvidenceVerdict binds step/crop/delta/provider/timing and blocks tampered/stale/coordinate POM exports."""
    from dataclasses import FrozenInstanceError
    import json
    from tools.computer_use import evidence_collector as ec
    from tools.computer_use import _chat_ui_exec as exec_mod

    assert hasattr(ec, "EvidenceVerdict")
    assert hasattr(ec, "evaluate_evidence_verdict")
    assert hasattr(exec_mod, "evaluate_run_evidence_verdict")

    # Positive: valid hash chain + verified effect + semantic locator -> exportable
    col = ec.CuEvidenceCollector(output_dir=tmp_path / "ev_m35", session_id="s-m35")
    rec = col.attach_verified_step_evidence(
        action_id="a1",
        action="click",
        selector="button[data-testid='save']",
        value="",
        mode="drive",
        surface="playwright",
        ok=True,
        latency_ms=12.5,
        masked_crop_hash="c" * 64,
        state_delta_hash="d" * 64,
        provider_id="codex_cli",
        timing_ms={"plan_ms": 50.0, "action_ms": 12.5, "verify_ms": 10.0},
    )
    assert rec.ok is True
    assert col.verify_chain() is True

    verdict = ec.evaluate_evidence_verdict(
        run_id="r-m35",
        chain_valid=True,
        effect_verified=True,
        grant_valid=True,
        screenshot_digest_ok=True,
        assertion_passed=True,
        exported_locators=("button[data-testid='save']",),
    )
    assert isinstance(verdict, ec.EvidenceVerdict)
    assert verdict.chain_valid is True
    assert verdict.effect_verified is True
    assert verdict.exportable is True
    with pytest.raises(FrozenInstanceError):
        verdict.exportable = False  # type: ignore[misc]

    # Negative: broken chain, stale grant, tampered screenshot, missing postcondition, failed assertion block export
    for bad_kw in (
        {"chain_valid": False},
        {"effect_verified": False},
        {"grant_valid": False},
        {"screenshot_digest_ok": False},
        {"assertion_passed": False},
    ):
        kw = dict(
            run_id="r-bad",
            chain_valid=True,
            effect_verified=True,
            grant_valid=True,
            screenshot_digest_ok=True,
            assertion_passed=True,
            exported_locators=("#ok",),
        )
        kw.update(bad_kw)
        res = ec.evaluate_evidence_verdict(**kw)
        assert res.exportable is False, bad_kw
        assert res.chain_valid is kw["chain_valid"], bad_kw
        assert res.effect_verified is kw["effect_verified"], bad_kw

    # Boundary: raw coordinates must never export as a verified POM locator
    for coord_loc in ("coord:120,340", "mouse_click:10,20", "450,300"):
        c_verdict = ec.evaluate_evidence_verdict(
            run_id="r-coord",
            chain_valid=True,
            effect_verified=True,
            grant_valid=True,
            screenshot_digest_ok=True,
            assertion_passed=True,
            exported_locators=(coord_loc,),
        )
        assert c_verdict.exportable is False
        assert c_verdict.chain_valid is True
        assert c_verdict.effect_verified is True
        assert "coordinate" in c_verdict.reason

    # Resilience: _chat_ui_exec delegates directly to evidence chain verifier (missing dir -> False)
    assert exec_mod.evaluate_run_evidence_verdict(
        run_id="r-miss",
        evidence_dir=tmp_path / "does_not_exist",
        effect_verified=True,
        grant_valid=True,
        screenshot_digest_ok=True,
        assertion_passed=True,
    ).chain_valid is False
    # Valid dir -> chain_valid=True
    good = exec_mod.evaluate_run_evidence_verdict(
        run_id="r-good",
        evidence_dir=tmp_path / "ev_m35",
        effect_verified=True,
        grant_valid=True,
        screenshot_digest_ok=True,
        assertion_passed=True,
        exported_locators=("#save",),
    )
    assert good.chain_valid is True and good.exportable is True
    assert "masked_crop_hash" in col.dump_jsonl() and "state_delta_hash" in col.dump_jsonl()
    assert json.loads(col.dump_jsonl().splitlines()[-1])["payload"]["provider_id"] == "codex_cli"
