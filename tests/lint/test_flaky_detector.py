#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""4-Scenario Verification Battery for M5: FlakyDetector Probation & Recovery FSM."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import pytest

from tools.lint import flaky_detector as fd


def test_m5_positive_quarantine_probation_recovery_and_untag(tmp_path):
    """M5 Positive: QUARANTINED -> PROBATION -> RECOVERED -> STABLE progression and safe tag removal."""
    assert fd.QuarantineLifecycleState.QUARANTINED == "QUARANTINED"
    assert fd.QuarantineLifecycleState.PROBATION == "PROBATION"
    assert fd.QuarantineLifecycleState.RECOVERED == "RECOVERED"

    # Initial flaky runs trigger QUARANTINED
    flaky_tr = fd.evaluate_quarantine_transition("STABLE", [True, False, True, False, True])
    assert flaky_tr.previous_state == "STABLE"
    assert flaky_tr.next_state == "QUARANTINED"
    assert flaky_tr.unquarantine_recommended is False
    assert flaky_tr.state_envelope["machine"] == "flaky_quarantine"
    assert flaky_tr.state_envelope["current_state"] == "QUARANTINED"
    assert "PROBATION" in flaky_tr.state_envelope["allowed_next"]
    assert flaky_tr.state_envelope["blocked_reason"] is not None

    with pytest.raises(FrozenInstanceError):
        flaky_tr.next_state = "STABLE"  # type: ignore[misc]

    # 3 consecutive passes promote QUARANTINED -> PROBATION
    prob = fd.evaluate_quarantine_transition("QUARANTINED", [False, True, True, True], probation_threshold=3, recovery_threshold=5)
    assert prob.next_state == "PROBATION"
    assert prob.consecutive_passes == 3
    assert prob.unquarantine_recommended is False
    assert "RECOVERED" in prob.state_envelope["allowed_next"]

    # 5 consecutive passes promote PROBATION -> RECOVERED
    rec = fd.evaluate_quarantine_transition("PROBATION", [True, True, True, True, True], probation_threshold=3, recovery_threshold=5)
    assert rec.next_state == "RECOVERED"
    assert rec.consecutive_passes == 5
    assert rec.unquarantine_recommended is True
    assert "remove_quarantine_tag" in (rec.state_envelope["recommended_action"] or "")
    assert rec.to_dict()["unquarantine_recommended"] is True

    # Direct fast-track QUARANTINED -> RECOVERED on 5 consecutive passes
    fast = fd.evaluate_quarantine_transition("QUARANTINED", [True] * 5, probation_threshold=3, recovery_threshold=5)
    assert fast.next_state == "RECOVERED"
    assert fast.unquarantine_recommended is True

    # RECOVERED -> STABLE on clean run
    stable = fd.evaluate_quarantine_transition("RECOVERED", [True, True, True])
    assert stable.next_state == "STABLE"
    assert stable.unquarantine_recommended is False

    # Inject & remove quarantine tags across Python, TS, and Groovy
    py_file = tmp_path / "test_login_flake.py"
    py_file.write_text("def test_login_flake():\n    assert 1 == 1\n", encoding="utf-8")
    ts_file = tmp_path / "checkout.spec.ts"
    ts_file.write_text("test('checkout_flake', async () => {\n  expect(1).toBe(1);\n});\n", encoding="utf-8")
    gr_file = tmp_path / "OrderSpec.groovy"
    gr_file.write_text("void orderFlake() {\n    assert true\n}\n", encoding="utf-8")

    assert fd.auto_quarantine_test_file("test_login_flake", target_dir=str(tmp_path)) is True
    assert "@pytest.mark.quarantine" in py_file.read_text(encoding="utf-8")
    assert fd.remove_quarantine_tag("test_login_flake", target_dir=str(tmp_path)) is True
    assert "@pytest.mark.quarantine" not in py_file.read_text(encoding="utf-8")
    assert "def test_login_flake():" in py_file.read_text(encoding="utf-8")

    assert fd.auto_quarantine_test_file("checkout_flake", target_dir=str(tmp_path)) is True
    assert "test.fixme('checkout_flake'" in ts_file.read_text(encoding="utf-8")
    assert fd.remove_quarantine_tag("checkout_flake", target_dir=str(tmp_path)) is True
    ts_restored = ts_file.read_text(encoding="utf-8")
    assert "@quarantine" not in ts_restored
    assert "test('checkout_flake'" in ts_restored

    assert fd.auto_quarantine_test_file("orderFlake", target_dir=str(tmp_path)) is True
    assert "@Tag('quarantine')" in gr_file.read_text(encoding="utf-8")
    assert fd.remove_quarantine_tag("orderFlake", target_dir=str(tmp_path)) is True
    gr_restored = gr_file.read_text(encoding="utf-8")
    assert "@quarantine" not in gr_restored
    assert "@Tag('quarantine')" not in gr_restored
    assert "void orderFlake()" in gr_restored


def test_m5_negative_probation_demotion_and_invalid_inputs(tmp_path):
    """M5 Negative: Any failure during PROBATION demotes back to QUARANTINED; invalid state/thresholds raise ValueError."""
    demoted = fd.evaluate_quarantine_transition("PROBATION", [True, True, False, True, True], probation_threshold=3, recovery_threshold=5)
    assert demoted.next_state == "QUARANTINED"
    assert demoted.unquarantine_recommended is False
    assert demoted.consecutive_passes == 2

    relapsed = fd.evaluate_quarantine_transition("RECOVERED", [True, False, True, False])
    assert relapsed.next_state == "QUARANTINED"
    assert relapsed.unquarantine_recommended is False

    with pytest.raises(ValueError, match="Unknown quarantine lifecycle state"):
        fd.evaluate_quarantine_transition("BOGUS_STATE", [True])

    with pytest.raises(ValueError, match="probation_threshold"):
        fd.evaluate_quarantine_transition("QUARANTINED", [True], probation_threshold=0, recovery_threshold=5)

    with pytest.raises(ValueError, match="recovery_threshold"):
        fd.evaluate_quarantine_transition("QUARANTINED", [True], probation_threshold=4, recovery_threshold=3)

    assert fd.remove_quarantine_tag("nonexistent_test_id", target_dir=str(tmp_path)) is False


def test_m5_boundary_empty_runs_and_exact_thresholds():
    """M5 Boundary: Empty runs preserve state; threshold N-1 stays put while N advances."""
    empty_q = fd.evaluate_quarantine_transition("QUARANTINED", [])
    assert empty_q.next_state == "QUARANTINED"
    assert empty_q.consecutive_passes == 0
    assert empty_q.unquarantine_recommended is False

    stay_q = fd.evaluate_quarantine_transition("QUARANTINED", [True, True], probation_threshold=3, recovery_threshold=5)
    assert stay_q.next_state == "QUARANTINED"
    assert stay_q.consecutive_passes == 2

    stay_p = fd.evaluate_quarantine_transition("PROBATION", [True, True, True, True], probation_threshold=3, recovery_threshold=5)
    assert stay_p.next_state == "PROBATION"
    assert stay_p.consecutive_passes == 4
    assert stay_p.unquarantine_recommended is False

    det_fail = fd.evaluate_quarantine_transition("STABLE", [False, False, False])
    assert det_fail.next_state == "DETERMINISTIC_FAIL"
    assert det_fail.unquarantine_recommended is False

    rec_det_fail = fd.evaluate_quarantine_transition("RECOVERED", [False, False])
    assert rec_det_fail.next_state == "DETERMINISTIC_FAIL"


def test_m5_resilience_calculate_flakiness_legacy_keys_and_envelope():
    """M5 Resilience: calculate_flakiness preserves all 8 legacy keys plus additive state_envelope."""
    empty = fd.calculate_flakiness([])
    for key in ("total", "passes", "failures", "pass_rate", "flips", "flaky_ratio", "status", "quarantine"):
        assert key in empty
    assert empty["status"] == "NO_DATA"
    assert empty["state_envelope"]["machine"] == "flaky_quarantine"
    assert empty["state_envelope"]["current_state"] == "NO_DATA"

    stable = fd.calculate_flakiness([True, True, True])
    assert stable["status"] == "STABLE"
    assert stable["quarantine"] is False
    assert stable["state_envelope"]["current_state"] == "STABLE"
    assert stable["state_envelope"]["blocked_reason"] is None

    severe = fd.calculate_flakiness([True, False, True, False])
    assert severe["status"] == "SEVERE_FLAKE"
    assert severe["quarantine"] is True
    assert severe["state_envelope"]["current_state"] == "SEVERE_FLAKE"
    assert severe["state_envelope"]["blocked_reason"] is not None
    assert "quarantine" in (severe["state_envelope"]["recommended_action"] or "").lower()
