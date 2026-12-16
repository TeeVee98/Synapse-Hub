# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""Unit tests for tools/fsm_enforcer.py (Enterprise 5-Stage QA Multi-Agent FSM Enforcer)."""

import os
import sys
import tempfile
import shutil
import pytest
from tests.helpers.cli_harness import run_cli_inprocess

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_DIR = os.path.join(ROOT_DIR, "tools")
sys.path.insert(0, TOOLS_DIR)

from fsm_enforcer import FsmEnforcer


@pytest.fixture
def temp_fsm_state():
    tmp_dir = tempfile.mkdtemp()
    state_file = os.path.join(tmp_dir, "fsm_session.json")
    yield state_file
    shutil.rmtree(tmp_dir, ignore_errors=True)


def test_fsm_linear_workflow_success(temp_fsm_state):
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    start_res = enforcer.start_session("TEST_SESS_01")
    assert start_res["status"] == "PASS"

    # Stage 1: DISCOVERY
    r1 = enforcer.advance_stage("DISCOVERY", "live-explorer", {"selectors": ["#login-btn"]})
    assert r1["status"] == "PASS"
    assert r1["next_required_stage"] == "CODE_SYNTHESIS"

    # Stage 2: CODE_SYNTHESIS
    r2 = enforcer.advance_stage("CODE_SYNTHESIS", "pom-crafter", {"pages": ["LoginPage.ts"]})
    assert r2["status"] == "PASS"
    assert r2["next_required_stage"] == "HEADLESS_EXEC"

    # Stage 3: HEADLESS_EXEC
    r3 = enforcer.advance_stage("HEADLESS_EXEC", "test-runner", {"exit_code": 0, "tests_run": 5})
    assert r3["status"] == "PASS"
    assert r3["next_required_stage"] == "AUTOPSY_HEAL"

    # Stage 4: AUTOPSY_HEAL
    r4 = enforcer.advance_stage("AUTOPSY_HEAL", "failure-analyst", {"verdict": "PASSED_NO_HEAL_NEEDED"})
    assert r4["status"] == "PASS"
    assert r4["next_required_stage"] == "ACCEPTANCE_DOD"

    # Stage 5: ACCEPTANCE_DOD
    r5 = enforcer.advance_stage("ACCEPTANCE_DOD", "quality-gatekeeper", {"gates_passed": 10})
    assert r5["status"] == "PASS"
    assert r5["workflow_completed"] is True

    # Final compliance check
    comp = enforcer.verify_compliance()
    assert comp["status"] == "PASS"
    assert comp["compliant"] is True
    assert len(comp["proof_tokens"]) == 5


def test_fsm_rejects_stage_jumping(temp_fsm_state):
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session()

    # Attempt to jump straight from start to HEADLESS_EXEC (skipping DISCOVERY & SYNTHESIS)
    bad_res = enforcer.advance_stage("HEADLESS_EXEC", "test-runner", {"exit_code": 0})
    assert bad_res["status"] == "REJECTED"
    assert "preceding stage" in bad_res["error"].lower()

    # Attempt to jump directly to DoD gatekeeper
    bad_dod = enforcer.advance_stage("ACCEPTANCE_DOD", "quality-gatekeeper", {"gates": 10})
    assert bad_dod["status"] == "REJECTED"


def test_fsm_rejects_unauthorized_actor(temp_fsm_state):
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session()

    # Unauthorized actor attempting DISCOVERY signoff
    bad_actor = enforcer.advance_stage("DISCOVERY", "unauthorized-hacker", {"data": 123})
    assert bad_actor["status"] == "REJECTED"
    assert "not authorized" in bad_actor["error"].lower()


def test_fsm_rejects_orchestrator_bypass_strict_separation(temp_fsm_state):
    """Verifies that orchestrator bypass is strictly blocked across all 5 execution stages."""
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session("STRICT_ACTOR_TEST")

    # Orchestrator cannot sign off on DISCOVERY
    r1 = enforcer.advance_stage("DISCOVERY", "orchestrator", {"selectors": ["#btn"]})
    assert r1["status"] == "REJECTED"
    assert "not authorized" in r1["error"].lower()

    # Legitimate actor signs off DISCOVERY
    r1_ok = enforcer.advance_stage("DISCOVERY", "live-explorer", {"selectors": ["#btn"]})
    assert r1_ok["status"] == "PASS"

    # Orchestrator cannot sign off on CODE_SYNTHESIS
    r2 = enforcer.advance_stage("CODE_SYNTHESIS", "orchestrator", {"pages": ["Page.ts"]})
    assert r2["status"] == "REJECTED"
    assert "not authorized" in r2["error"].lower()

    # Legitimate actor signs off CODE_SYNTHESIS
    r2_ok = enforcer.advance_stage("CODE_SYNTHESIS", "pom-crafter", {"pages": ["Page.ts"]})
    assert r2_ok["status"] == "PASS"

    # Orchestrator cannot sign off on HEADLESS_EXEC
    r3 = enforcer.advance_stage("HEADLESS_EXEC", "orchestrator", {"exit_code": 0})
    assert r3["status"] == "REJECTED"
    assert "not authorized" in r3["error"].lower()

    # Legitimate actor signs off HEADLESS_EXEC
    r3_ok = enforcer.advance_stage("HEADLESS_EXEC", "test-runner", {"exit_code": 0})
    assert r3_ok["status"] == "PASS"

    # Orchestrator cannot sign off on AUTOPSY_HEAL
    r4 = enforcer.advance_stage("AUTOPSY_HEAL", "orchestrator", {"status": "PASSED"})
    assert r4["status"] == "REJECTED"
    assert "not authorized" in r4["error"].lower()

    # Legitimate actor signs off AUTOPSY_HEAL
    r4_ok = enforcer.advance_stage("AUTOPSY_HEAL", "failure-analyst", {"status": "PASSED"})
    assert r4_ok["status"] == "PASS"

    # Orchestrator cannot sign off on ACCEPTANCE_DOD
    r5 = enforcer.advance_stage("ACCEPTANCE_DOD", "orchestrator", {"gates": 10})
    assert r5["status"] == "REJECTED"
    assert "not authorized" in r5["error"].lower()

    # Legitimate actor signs off ACCEPTANCE_DOD
    r5_ok = enforcer.advance_stage("ACCEPTANCE_DOD", "quality-gatekeeper", {"gates": 10})
    assert r5_ok["status"] == "PASS"
    assert r5_ok["workflow_completed"] is True


def test_fsm_verify_compliance_blocked_when_incomplete(temp_fsm_state):
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session()

    enforcer.advance_stage("DISCOVERY", "live-explorer", {"element": "input"})
    enforcer.advance_stage("CODE_SYNTHESIS", "pom-crafter", {"file": "Page.ts"})

    # Compliance check when only 2 stages done
    comp = enforcer.verify_compliance()
    assert comp["status"] == "BLOCKED"
    assert comp["compliant"] is False
    assert "HEADLESS_EXEC" in comp["missing_stages"]


def test_fsm_evidence_schema_validation_rejection(temp_fsm_state):
    """Verifies that evidence failing the stage schema contract is rejected."""
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session()

    # DISCOVERY requires selectors / locators / target
    r_bad_disc = enforcer.advance_stage("DISCOVERY", "live-explorer", {"unrelated_field": 123})
    assert r_bad_disc["status"] == "REJECTED"
    assert "missing required context" in r_bad_disc["error"].lower()

    # Valid DISCOVERY
    r_ok_disc = enforcer.advance_stage("DISCOVERY", "live-explorer", {"selectors": ["#btn"]})
    assert r_ok_disc["status"] == "PASS"

    # SYNTHESIS requires pages / files / scripts
    r_bad_syn = enforcer.advance_stage("CODE_SYNTHESIS", "pom-crafter", {"random": True})
    assert r_bad_syn["status"] == "REJECTED"

    # Valid SYNTHESIS
    r_ok_syn = enforcer.advance_stage("CODE_SYNTHESIS", "pom-crafter", {"pages": ["Page.ts"]})
    assert r_ok_syn["status"] == "PASS"

    # HEADLESS_EXEC requires exit_code as int
    r_bad_exec = enforcer.advance_stage("HEADLESS_EXEC", "test-runner", {"summary": "all good"})
    assert r_bad_exec["status"] == "REJECTED"
    assert "missing mandatory field 'exit_code'" in r_bad_exec["error"]

    r_bad_type = enforcer.advance_stage("HEADLESS_EXEC", "test-runner", {"exit_code": "0"})
    assert r_bad_type["status"] == "REJECTED"
    assert "must be of type int" in r_bad_type["error"]


def test_fsm_cryptographic_tamper_detection(temp_fsm_state):
    """Verifies that tampering with serialized state file invalidates proof tokens."""
    import json
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session("TAMPER_TEST_SESS")

    enforcer.advance_stage("DISCOVERY", "live-explorer", {"selectors": ["#btn"]})
    enforcer.advance_stage("CODE_SYNTHESIS", "pom-crafter", {"pages": ["Page.ts"]})
    enforcer.advance_stage("HEADLESS_EXEC", "test-runner", {"exit_code": 0})
    enforcer.advance_stage("AUTOPSY_HEAL", "failure-analyst", {"verdict": "PASSED_NO_HEAL_NEEDED"})
    enforcer.advance_stage("ACCEPTANCE_DOD", "quality-gatekeeper", {"gates_passed": 10})

    # Legitimate state passes
    comp = enforcer.verify_compliance()
    assert comp["status"] == "PASS"
    assert comp["compliant"] is True

    # Tamper with the evidence on disk
    with open(temp_fsm_state, "r", encoding="utf-8") as f:
        state_data = json.load(f)

    # Tamper with DISCOVERY evidence maliciously
    state_data["completed_stages"]["DISCOVERY"]["evidence"]["malicious_injection"] = "hacked"
    with open(temp_fsm_state, "w", encoding="utf-8") as f:
        json.dump(state_data, f, indent=2)

    # New enforcer instance audits tampered state
    auditor = FsmEnforcer(state_file=temp_fsm_state)
    tampered_comp = auditor.verify_compliance()
    assert tampered_comp["status"] == "BLOCKED"
    assert tampered_comp["compliant"] is False
    assert "DISCOVERY" in tampered_comp["tampered_stages"]


def test_fsm_artifact_hashing_and_tamper_detection(temp_fsm_state):
    """Verifies that physical files on disk have their SHA-256 hashes recorded and verified."""
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session("TEST_ARTIFACT_SESS")

    tmp_dir = os.path.dirname(temp_fsm_state)
    dummy_page = os.path.join(tmp_dir, "LoginPage.ts")
    with open(dummy_page, "w", encoding="utf-8") as f:
        f.write("export class LoginPage {}")

    enforcer.advance_stage("DISCOVERY", "live-explorer", {"selectors": ["#login"]})
    adv = enforcer.advance_stage("CODE_SYNTHESIS", "pom-crafter", {"pages": [dummy_page]})
    assert adv["status"] == "PASS"

    # Verify SHA-256 hash was embedded
    rec = enforcer.state["completed_stages"]["CODE_SYNTHESIS"]
    assert "artifact_hashes" in rec["evidence"]
    assert dummy_page in rec["evidence"]["artifact_hashes"]
    original_hash = rec["evidence"]["artifact_hashes"][dummy_page]
    assert len(original_hash) == 64

    # Advance remaining stages
    enforcer.advance_stage("HEADLESS_EXEC", "test-runner", {"exit_code": 0})
    enforcer.advance_stage("AUTOPSY_HEAL", "failure-analyst", {"status": "PASSED"})
    enforcer.advance_stage("ACCEPTANCE_DOD", "quality-gatekeeper", {"gates": 10})

    # Integrity passes while file is untouched
    comp = enforcer.verify_compliance()
    assert comp["status"] == "PASS"

    # Tamper with the physical file on disk
    with open(dummy_page, "a", encoding="utf-8") as f:
        f.write("\n// Malicious injection after signoff")

    tampered_comp = enforcer.verify_compliance()
    assert tampered_comp["status"] == "BLOCKED"
    assert "Artifact integrity verification failed" in tampered_comp["error"]


def test_perf_engineer_headless_exec_stage(temp_fsm_state):
    """Verifies that perf-engineer can advance HEADLESS_EXEC stage with performance test evidence."""
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session("PERF_TEST_SESS")

    enforcer.advance_stage("DISCOVERY", "live-explorer", {"target_url": "https://api.staging.example.com"})
    enforcer.advance_stage("CODE_SYNTHESIS", "pom-crafter", {"scripts": ["load_plan.jmx"]})

    # Stage 3: HEADLESS_EXEC with perf-engineer actor
    r3 = enforcer.advance_stage(
        "HEADLESS_EXEC",
        "perf-engineer",
        {"exit_code": 0, "vus": 50, "p95_ms": 320, "error_rate": 0.0}
    )
    assert r3["status"] == "PASS"
    assert r3["next_required_stage"] == "AUTOPSY_HEAL"
    assert enforcer.state["completed_stages"]["HEADLESS_EXEC"]["actor"] == "perf-engineer"


def test_test_designer_discovery_stage(temp_fsm_state):
    """Verifies that test-designer can advance DISCOVERY stage with manual test matrix evidence."""
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session("MANUAL_DESIGN_SESS")

    r1 = enforcer.advance_stage(
        "DISCOVERY",
        "test-designer",
        {"matrix": "Login_Traceability_Matrix.xlsx", "test_cases": 15}
    )
    assert r1["status"] == "PASS"
    assert r1["next_required_stage"] == "CODE_SYNTHESIS"
    assert enforcer.state["completed_stages"]["DISCOVERY"]["actor"] == "test-designer"


def test_api_engineer_stages(temp_fsm_state):
    """Verifies that api-engineer can synthesize API matrices and execute API tests in FSM."""
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session("API_TEST_SESS")

    enforcer.advance_stage("DISCOVERY", "live-explorer", {"target_url": "https://api.staging.example.com"})

    # Stage 2: CODE_SYNTHESIS with api-engineer
    r2 = enforcer.advance_stage(
        "CODE_SYNTHESIS",
        "api-engineer",
        {"api_matrix": "orders_api_matrix.json", "endpoints": ["/api/v1/orders"]}
    )
    assert r2["status"] == "PASS"
    assert r2["next_required_stage"] == "HEADLESS_EXEC"

    # Stage 3: HEADLESS_EXEC with api-engineer
    r3 = enforcer.advance_stage(
        "HEADLESS_EXEC",
        "api-engineer",
        {"exit_code": 0, "tests_run": 12, "failed": 0}
    )
    assert r3["status"] == "PASS"
    assert r3["next_required_stage"] == "AUTOPSY_HEAL"
    assert enforcer.state["completed_stages"]["HEADLESS_EXEC"]["actor"] == "api-engineer"


def test_fsm_state_envelope_and_unified_timestamps_positive(temp_fsm_state):
    """Positive: get_status emits additive state_envelope and stage records unify timestamp & signed_at."""
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session("ENV_SESS_01")

    st_in_progress = enforcer.get_status()
    assert "state_envelope" in st_in_progress
    env = st_in_progress["state_envelope"]
    assert env["machine"] == "fsm_session"
    assert env["current_state"] == "IN_PROGRESS"
    assert env["allowed_next"] == ["COMPLETED"]
    assert env["terminal"] is False
    assert env["recommended_action"] == "Advance stage 'DISCOVERY'"
    assert env["state_version"] == 1

    enforcer.advance_stage("DISCOVERY", "live-explorer", {"selectors": ["#submit"]})
    disc_rec = enforcer.state["completed_stages"]["DISCOVERY"]
    assert disc_rec["timestamp"] == disc_rec["signed_at"]
    assert isinstance(disc_rec["signed_at"], str) and len(disc_rec["signed_at"]) > 0
    assert enforcer.get_status()["state_envelope"]["state_version"] == 2

    enforcer.advance_stage("CODE_SYNTHESIS", "pom-crafter", {"pages": ["SubmitPage.ts"]})
    enforcer.advance_stage("HEADLESS_EXEC", "test-runner", {"exit_code": 0})
    enforcer.advance_stage("AUTOPSY_HEAL", "failure-analyst", {"verdict": "PASSED"})
    enforcer.advance_stage("ACCEPTANCE_DOD", "quality-gatekeeper", {"gates_passed": 10})

    st_done = enforcer.get_status()
    assert st_done["state_envelope"]["current_state"] == "COMPLETED"
    assert st_done["state_envelope"]["terminal"] is True
    assert st_done["state_envelope"]["allowed_next"] == []
    assert st_done["state_envelope"]["state_version"] == 6


def test_fsm_sop_unified_timestamp_and_legacy_fallback(temp_fsm_state):
    """Verifies SOP stage records persist both signed_at and timestamp, and legacy timestamp-only records verify."""
    import json

    sop_path = os.path.join(os.path.dirname(temp_fsm_state), "mini_sop.json")
    sop_doc = {
        "sop_id": "mini_sop_v1",
        "version": "1.0.0",
        "title": "Mini SOP",
        "description": "Two-stage SOP",
        "initial_stage": "PLAN",
        "final_stage": "DONE",
        "stages": {
            "PLAN": {
                "actor_role": "planner",
                "description": "Plan",
                "required_evidence_fields": ["spec"],
                "transitions": ["DONE"],
            },
            "DONE": {
                "actor_role": "reviewer",
                "description": "Done",
                "required_evidence_fields": ["ok"],
                "transitions": [],
            },
        },
    }
    with open(sop_path, "w", encoding="utf-8") as fh:
        json.dump(sop_doc, fh)

    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    started = enforcer.start_session("SOP_SESS_01", sop_file=sop_path)
    assert started["status"] == "PASS"
    r1 = enforcer.advance_stage("PLAN", "planner", {"spec": "v1"})
    assert r1["status"] == "PASS"
    assert len(enforcer.state["stage_history"]) == 1
    assert enforcer.state["completed_stages"]["PLAN"]["timestamp"] == enforcer.state["completed_stages"]["PLAN"]["signed_at"]
    r2 = enforcer.advance_stage("DONE", "reviewer", {"ok": True})
    assert r2["status"] == "PASS"
    assert len(enforcer.state["stage_history"]) == 2
    assert enforcer.verify_compliance()["status"] == "PASS"

    # Simulate legacy record lacking signed_at (timestamp only)
    enforcer.state["completed_stages"]["DONE"].pop("signed_at")
    enforcer._save_state()
    assert enforcer.verify_compliance()["status"] == "PASS"


def test_fsm_middleware_rejects_phantom_active_status_negative(temp_fsm_state):
    """Negative: FsmMiddleware ignores phantom 'ACTIVE' status when session has no real progress."""
    from fsm_middleware import FsmMiddleware

    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    middleware = FsmMiddleware(enforcer=enforcer)

    assert middleware.is_workflow_active({
        "status": "ACTIVE",
        "completed_stages": [],
        "current_stage": None,
    }) is False
    assert middleware.is_workflow_active({
        "status": "IN_PROGRESS",
        "completed_stages": [],
        "current_stage": None,
    }) is True


def test_fsm_uninitialized_envelope_boundary(temp_fsm_state):
    """Boundary: Uninitialized session exposes INITIALIZED envelope with IN_PROGRESS as next state."""
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    st_init = enforcer.get_status()
    assert st_init["status"] == "INITIALIZED"
    assert st_init["state_envelope"]["current_state"] == "INITIALIZED"
    assert st_init["state_envelope"]["allowed_next"] == ["IN_PROGRESS"]
    assert st_init["state_envelope"]["terminal"] is False


def test_fsm_status_cli_json_resilience(temp_fsm_state):
    """Resilience & CLI Contract: fsm_enforcer.py status outputs state_envelope with exit code 0."""
    import json

    script = os.path.join(ROOT_DIR, "tools", "core", "fsm_enforcer.py")
    env = os.environ.copy()
    env["FSM_STATE_FILE"] = temp_fsm_state
    proc = run_cli_inprocess(
        [sys.executable, script, "status"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["state_envelope"]["machine"] == "fsm_session"
    assert payload["state_envelope"]["current_state"] == "INITIALIZED"


def test_orthogonal_auditor_positive_cross_family_and_specialist_hooks(temp_fsm_state):
    """Positive: Cross-family auditor passes and all 6 specialists are bound to FSM specialist_hooks."""
    from fsm_enforcer import enforce_orthogonal_auditor, load_specialist_hooks

    hooks = load_specialist_hooks()
    bound_specialists = {sid for items in hooks.values() for sid in items}
    expected_specialists = {
        "build-error-resolver",
        "code-simplifier",
        "database-reviewer",
        "pr-test-analyzer",
        "silent-failure-hunter",
        "spec-miner",
    }
    assert expected_specialists.issubset(bound_specialists), f"Missing specialist hooks: {expected_specialists - bound_specialists}"

    verdict = enforce_orthogonal_auditor(
        actor_id="quality-gatekeeper",
        stage="ACCEPTANCE_DOD",
        builder_model="gemini-4-neon",
        auditor_model="claude-opus-5.5",
    )
    assert verdict.allowed is True
    assert verdict.builder_family == "gemini"
    assert verdict.auditor_family == "anthropic"
    assert verdict.error_code is None

    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session("ORTHO_POS_01")
    assert enforcer.advance_stage("DISCOVERY", "live-explorer", {"selectors": ["#go"]})["status"] == "PASS"
    assert enforcer.advance_stage("CODE_SYNTHESIS", "pom-crafter", {"pages": ["Home.ts"]})["status"] == "PASS"
    assert enforcer.advance_stage("HEADLESS_EXEC", "test-runner", {"exit_code": 0})["status"] == "PASS"
    assert enforcer.advance_stage(
        "AUTOPSY_HEAL",
        "failure-analyst",
        {"status": "PASSED"},
        builder_model="gemini-4-neon",
        auditor_model="claude-opus-5.5",
    )["status"] == "PASS"
    res = enforcer.advance_stage(
        "ACCEPTANCE_DOD",
        "quality-gatekeeper",
        {"gates": 11},
        builder_model="gemini-4-neon",
        auditor_model="claude-opus-5.5",
    )
    assert res["status"] == "PASS"
    assert "pr-test-analyzer" in res.get("specialist_hooks", [])


def test_orthogonal_auditor_negative_blocks_same_family_self_certification(temp_fsm_state):
    """Negative: Same-family builder/auditor on requires_orthogonal_auditor stage is fail-closed rejected."""
    from fsm_enforcer import enforce_orthogonal_auditor

    verdict = enforce_orthogonal_auditor(
        actor_id="quality-gatekeeper",
        stage="ACCEPTANCE_DOD",
        builder_model="gemini-4-neon",
        auditor_model="gemini-4-carbon",
    )
    assert verdict.allowed is False
    assert verdict.error_code == "ORTHOGONAL_AUDITOR_VIOLATION"
    assert verdict.builder_family == "gemini"
    assert verdict.auditor_family == "gemini"

    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session("ORTHO_NEG_01")
    enforcer.advance_stage("DISCOVERY", "live-explorer", {"selectors": ["#go"]})
    enforcer.advance_stage("CODE_SYNTHESIS", "pom-crafter", {"pages": ["Home.ts"]})
    enforcer.advance_stage("HEADLESS_EXEC", "test-runner", {"exit_code": 0})
    blocked = enforcer.advance_stage(
        "AUTOPSY_HEAL",
        "failure-analyst",
        {"status": "PASSED"},
        builder_model="gemini-4-neon",
        auditor_model="gemini-4-carbon",
    )
    assert blocked["status"] == "REJECTED"
    assert blocked.get("error_code") == "ORTHOGONAL_AUDITOR_VIOLATION"


def test_orthogonal_auditor_boundary_empty_models_and_non_auditor_actor(temp_fsm_state):
    """Boundary: Empty model strings fail closed for orthogonal actors; non-orthogonal actors pass; waiver overrides."""
    from fsm_enforcer import enforce_orthogonal_auditor

    non_ortho = enforce_orthogonal_auditor(
        actor_id="pom-crafter",
        stage="CODE_SYNTHESIS",
        builder_model="gemini-4-neon",
        auditor_model="gemini-4-neon",
    )
    assert non_ortho.allowed is True

    blank_models = enforce_orthogonal_auditor(
        actor_id="quality-gatekeeper",
        stage="ACCEPTANCE_DOD",
        builder_model="",
        auditor_model="",
    )
    assert blank_models.allowed is False
    assert blank_models.error_code == "ORTHOGONAL_MODEL_UNSPECIFIED"

    waived = enforce_orthogonal_auditor(
        actor_id="quality-gatekeeper",
        stage="ACCEPTANCE_DOD",
        builder_model="gemini-4-neon",
        auditor_model="gemini-4-carbon",
        waiver_reason="Single-provider host (only GEMINI_API_KEY configured)",
    )
    assert waived.allowed is True
    assert waived.waived is True


def test_orthogonal_auditor_resilience_waiver_advance_and_legacy_compat(temp_fsm_state):
    """Resilience: Legacy 3-argument advance_stage calls remain backward-compatible and waiver receipt is recorded."""
    enforcer = FsmEnforcer(state_file=temp_fsm_state)
    enforcer.start_session("ORTHO_RES_01")
    assert enforcer.advance_stage("DISCOVERY", "spec-miner", {"spec": "checkout-v1"})["status"] == "PASS"
    assert enforcer.advance_stage("CODE_SYNTHESIS", "pom-crafter", {"pages": ["Home.ts"]})["status"] == "PASS"
    assert enforcer.advance_stage("HEADLESS_EXEC", "build-error-resolver", {"exit_code": 0})["status"] == "PASS"
    assert enforcer.advance_stage("AUTOPSY_HEAL", "failure-analyst", {"status": "PASSED"})["status"] == "PASS"
    res = enforcer.advance_stage(
        "ACCEPTANCE_DOD",
        "quality-gatekeeper",
        {"gates": 11},
        builder_model="gemini-4-neon",
        auditor_model="gemini-4-carbon",
        waiver_reason="Single-provider host waiver",
    )
    assert res["status"] == "PASS"
    assert res["orthogonal_audit"]["waived"] is True


