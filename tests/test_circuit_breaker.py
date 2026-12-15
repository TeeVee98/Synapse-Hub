#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Unit tests for tools/core/circuit_breaker.py (In-Flight Token Circuit Breaker & Cascades)
"""

import time
import unittest
from tools.core.circuit_breaker import (
    TokenCircuitBreaker,
    LocatorRetryCircuitBreaker,
    CircuitBreakerState,
    TokenBudgetExceededError,
    RateLimitExceededError,
    CircuitBreakerError,
)


class TestCircuitBreaker(unittest.TestCase):
    def test_record_tokens_normal(self):
        cb = TokenCircuitBreaker(task_token_budget=10_000, session_token_budget=50_000)
        used = cb.record_tokens(1500)
        self.assertEqual(used, 1500)
        self.assertEqual(cb.state, CircuitBreakerState.CLOSED)

    def test_token_budget_cascade_and_trip(self):
        # 3 fallback models
        cb = TokenCircuitBreaker(
            task_token_budget=1_000,
            session_token_budget=100_000,
            fallback_models=["tier-1", "tier-2", "tier-3"]
        )
        self.assertEqual(cb.get_active_model(), "tier-1")

        # Exceed first budget -> cascades to tier-2
        cb.record_tokens(1_200)
        self.assertEqual(cb.state, CircuitBreakerState.FALLBACK)
        self.assertEqual(cb.get_active_model(), "tier-2")

        # Exceed second budget -> cascades to tier-3
        cb.record_tokens(2_000)
        self.assertEqual(cb.state, CircuitBreakerState.FALLBACK)
        self.assertEqual(cb.get_active_model(), "tier-3")

        # Exceed last model budget -> trips breaker to OPEN
        with self.assertRaises(TokenBudgetExceededError):
            cb.record_tokens(5_000)
        self.assertEqual(cb.state, CircuitBreakerState.OPEN)

        # Subsequent execution blocked
        allowed, reason = cb.can_execute()
        self.assertFalse(allowed)
        self.assertIn("OPEN", reason)

    def test_session_budget_exceeded(self):
        cb = TokenCircuitBreaker(task_token_budget=100_000, session_token_budget=2_000)
        with self.assertRaises(TokenBudgetExceededError):
            cb.record_tokens(3_000)
        self.assertEqual(cb.state, CircuitBreakerState.OPEN)

    def test_http_429_cascade_and_trip(self):
        cb = TokenCircuitBreaker(
            rate_limit_threshold=2,
            fallback_models=["model-a", "model-b"]
        )
        self.assertEqual(cb.get_active_model(), "model-a")

        # First 429
        cb.record_http_status(429)
        # Second 429 -> cascades to model-b
        new_model = cb.record_http_status(429)
        self.assertEqual(new_model, "model-b")
        self.assertEqual(cb.get_active_model(), "model-b")

        # 429 on last model -> trips to OPEN
        cb.record_http_status(429)
        with self.assertRaises(RateLimitExceededError):
            cb.record_http_status(429)
        self.assertEqual(cb.state, CircuitBreakerState.OPEN)

    def test_half_open_cooldown_recovery(self):
        cb = TokenCircuitBreaker(cooldown_seconds=0.05)
        cb.trip("Manual test trip")
        self.assertEqual(cb.state, CircuitBreakerState.OPEN)

        cb.tripped_timestamp = time.time() - 1.0
        # Should transition to HALF_OPEN
        allowed, model = cb.can_execute()
        self.assertTrue(allowed)
        self.assertEqual(cb.state, CircuitBreakerState.HALF_OPEN)

        # Successful request heals to CLOSED
        cb.record_http_status(200)
        self.assertEqual(cb.state, CircuitBreakerState.CLOSED)

    def test_protect_execution_context(self):
        cb = TokenCircuitBreaker(task_token_budget=5_000)
        with cb.protect_execution(estimated_tokens=500) as active_model:
            self.assertEqual(active_model, cb.fallback_models[0])
        self.assertEqual(cb.task_tokens, 500)

        cb.trip("Emergency stop")
        with self.assertRaises(CircuitBreakerError):
            with cb.protect_execution():
                pass

    def test_reset_and_status(self):
        cb = TokenCircuitBreaker()
        cb.record_tokens(500)
        status = cb.get_status()
        self.assertEqual(status["task_tokens"], 500)
        self.assertEqual(status["state"], "CLOSED")

        cb.reset()
        status_after = cb.get_status()
        self.assertEqual(status_after["task_tokens"], 0)

    def test_record_tokens_rejected_when_open(self):
        cb = TokenCircuitBreaker()
        cb.trip("Forced trip")
        self.assertEqual(cb.state, CircuitBreakerState.OPEN)
        with self.assertRaises(CircuitBreakerError):
            cb.record_tokens(100)

    def test_half_open_trips_immediately_on_429(self):
        cb = TokenCircuitBreaker(rate_limit_threshold=3)
        cb.state = CircuitBreakerState.HALF_OPEN
        with self.assertRaises(RateLimitExceededError):
            cb.record_http_status(429, error_message="Rate limit hit during probe")
        self.assertEqual(cb.state, CircuitBreakerState.OPEN)

    def test_protect_execution_exception_safety(self):
        cb = TokenCircuitBreaker(task_token_budget=1_000)
        with self.assertRaises(ValueError):
            with cb.protect_execution(estimated_tokens=500):
                raise ValueError("Model inference connection failed")
        # Failed execution should not charge estimated tokens
        self.assertEqual(cb.task_tokens, 0)

    def _isolated_locator_breaker(self):
        import os
        import tempfile

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return LocatorRetryCircuitBreaker(max_failures=3, state_file=os.path.join(tmp.name, "breaker.json"))

    def test_locator_circuit_breaker_trips_at_three_failures(self):
        lcb = self._isolated_locator_breaker()
        res1 = lcb.record_failure("//btn[@id='save']", "Timeout waiting for element")
        self.assertFalse(res1["tripped"])
        self.assertEqual(res1["failure_count"], 1)

        res2 = lcb.record_failure("//btn[@id='save']", "Timeout waiting for element")
        self.assertFalse(res2["tripped"])
        self.assertEqual(res2["failure_count"], 2)

        res3 = lcb.record_failure("//btn[@id='save']", "Timeout waiting for element")
        self.assertTrue(res3["tripped"])
        self.assertEqual(res3["failure_count"], 3)
        self.assertEqual(res3["action"], "ESCALATE_TO_HUMAN")
        self.assertIn("data-testid", res3["recommendation"])
        self.assertTrue(lcb.is_tripped("//btn[@id='save']"))

    def test_locator_circuit_breaker_resets_on_success(self):
        lcb = self._isolated_locator_breaker()
        lcb.record_failure("//btn[@id='save']", "Fail 1")
        self.assertEqual(lcb.failure_history["//btn[@id='save']"], 1)
        lcb.record_success("//btn[@id='save']")
        self.assertFalse(lcb.is_tripped("//btn[@id='save']"))
        self.assertNotIn("//btn[@id='save']", lcb.failure_history)
        reloaded = LocatorRetryCircuitBreaker(max_failures=3, state_file=lcb.state_file)
        self.assertNotIn("//btn[@id='save']", reloaded.failure_history)

    def test_locator_breaker_cooldown_positive_half_open_to_closed(self):
        """Positive: OPEN transitions to HALF_OPEN after cooldown TTL and heals to CLOSED on success."""
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, "breaker.json")
            lcb = LocatorRetryCircuitBreaker(max_failures=2, state_file=state_path, cooldown_seconds=10.0)
            target = "//button[@id='checkout']"

            self.assertEqual(lcb.get_target_state(target), CircuitBreakerState.CLOSED)
            res1 = lcb.record_failure(target, "Timeout 1")
            self.assertEqual(res1["state"], CircuitBreakerState.CLOSED.value)
            self.assertEqual(res1["state_envelope"]["current_state"], "CLOSED")
            self.assertIsNone(res1["state_envelope"]["blocked_reason"])
            self.assertIn("OPEN", res1["state_envelope"]["allowed_next"])

            res2 = lcb.record_failure(target, "Timeout 2")
            self.assertTrue(res2["tripped"])
            self.assertEqual(res2["state"], CircuitBreakerState.OPEN.value)
            self.assertEqual(res2["state_envelope"]["current_state"], "OPEN")
            self.assertIsNotNone(res2["state_envelope"]["blocked_reason"])
            self.assertIn("HALF_OPEN", res2["state_envelope"]["allowed_next"])
            self.assertTrue(lcb.is_tripped(target))

            # Second instance observes persisted OPEN state via _load_state()
            observer = LocatorRetryCircuitBreaker(max_failures=2, state_file=state_path, cooldown_seconds=10.0)
            self.assertEqual(observer.get_target_state(target), CircuitBreakerState.OPEN)

            # Advance past cooldown window deterministically without sleeping
            from datetime import datetime, timezone
            lcb.tripped_timestamps[target] = datetime.now(timezone.utc).timestamp() - 25.0
            lcb._save_state()

            self.assertEqual(lcb.get_target_state(target), CircuitBreakerState.HALF_OPEN)
            # Persisted HALF_OPEN state survives reload from disk
            reloaded = LocatorRetryCircuitBreaker(max_failures=2, state_file=state_path, cooldown_seconds=10.0)
            self.assertEqual(reloaded.target_states.get(target), CircuitBreakerState.HALF_OPEN.value)
            self.assertFalse(lcb.is_tripped(target))
            guard = lcb.evaluate_retry_guard(target)
            self.assertEqual(guard["state"], CircuitBreakerState.HALF_OPEN.value)
            self.assertFalse(guard["tripped"])
            self.assertIsNone(guard["state_envelope"]["blocked_reason"])
            self.assertEqual(guard["state_envelope"]["current_state"], "HALF_OPEN")
            self.assertEqual(guard["state_envelope"]["allowed_next"], ["CLOSED", "OPEN"])

            # Recovery probe succeeds -> transitions to CLOSED
            lcb.record_success(target)
            self.assertEqual(lcb.get_target_state(target), CircuitBreakerState.CLOSED)
            guard_after = lcb.evaluate_retry_guard(target)
            self.assertEqual(guard_after["state"], CircuitBreakerState.CLOSED.value)
            self.assertEqual(guard_after["failure_count"], 0)
            status = lcb.get_status()
            self.assertEqual(status["cooldown_seconds"], 10.0)
            self.assertIn("target_states", status)

    def test_locator_breaker_negative_half_open_probe_failure_retrips_open(self):
        """Negative: Failing a probe in HALF_OPEN immediately re-trips to OPEN with fresh timestamp."""
        import json
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, "breaker.json")
            lcb = LocatorRetryCircuitBreaker(max_failures=2, state_file=state_path, cooldown_seconds=5.0)
            target = "//input[@name='otp']"

            lcb.record_failure(target, "Fail 1")
            lcb.record_failure(target, "Fail 2")
            from datetime import datetime, timezone
            old_ts = datetime.now(timezone.utc).timestamp() - 30.0
            lcb.tripped_timestamps[target] = old_ts
            lcb._save_state()

            self.assertEqual(lcb.get_target_state(target), CircuitBreakerState.HALF_OPEN)
            re_trip = lcb.record_failure(target, "Probe failed")
            self.assertTrue(re_trip["tripped"])
            self.assertEqual(re_trip["state"], CircuitBreakerState.OPEN.value)
            self.assertEqual(re_trip["state_envelope"]["current_state"], "OPEN")
            self.assertTrue(lcb.is_tripped(target))
            self.assertGreater(lcb.tripped_timestamps[target], old_ts)

            # Verify legacy JSON file without target_states / tripped_timestamps loads cleanly
            legacy_path = os.path.join(tmp, "legacy_breaker.json")
            with open(legacy_path, "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "max_failures": 2,
                        "failure_history": {"legacy_btn": 2},
                        "tripped_targets": {"legacy_btn": "Legacy trip"},
                    },
                    fh,
                )
            legacy_cb = LocatorRetryCircuitBreaker(max_failures=2, state_file=legacy_path, cooldown_seconds=300.0)
            self.assertEqual(legacy_cb.target_states.get("legacy_btn"), CircuitBreakerState.OPEN.value)
            self.assertEqual(legacy_cb.get_target_state("legacy_btn"), CircuitBreakerState.OPEN)
            self.assertEqual(legacy_cb.get_target_state("unseen_target"), CircuitBreakerState.CLOSED)
            self.assertTrue(legacy_cb.is_tripped("legacy_btn"))

            # Sub-second positive cooldown_seconds (0.5s) must still trigger OPEN -> HALF_OPEN
            sub_path = os.path.join(tmp, "sub_cooldown.json")
            sub_cb = LocatorRetryCircuitBreaker(max_failures=1, state_file=sub_path, cooldown_seconds=0.5)
            sub_cb.record_failure("fast_btn", "Timeout")
            sub_cb.tripped_timestamps["fast_btn"] = datetime.now(timezone.utc).timestamp() - 2.0
            sub_cb._save_state()
            self.assertEqual(sub_cb.get_target_state("fast_btn"), CircuitBreakerState.HALF_OPEN)

    def test_locator_breaker_boundary_zero_cooldown_and_reset(self):
        """Boundary: cooldown_seconds=0.0 disables auto-HALF_OPEN and reset() clears all maps."""
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, "breaker_zero.json")
            lcb = LocatorRetryCircuitBreaker(max_failures=1, state_file=state_path, cooldown_seconds=0.0)
            target = "#submit"
            res = lcb.record_failure(target, "Immediate failure")
            self.assertTrue(res["tripped"])
            self.assertEqual(res["state"], CircuitBreakerState.OPEN.value)

            from datetime import datetime, timezone
            lcb.tripped_timestamps[target] = datetime.now(timezone.utc).timestamp() - 9999.0
            lcb._save_state()
            self.assertEqual(lcb.get_target_state(target), CircuitBreakerState.OPEN)
            self.assertTrue(lcb.is_tripped(target))

            lcb.reset()
            self.assertEqual(lcb.get_target_state(target), CircuitBreakerState.CLOSED)
            self.assertEqual(lcb.tripped_timestamps, {})
            self.assertEqual(lcb.target_states, {})

    def test_fsm_middleware_breaker_resilience_envelope_alignment(self):
        """Resilience: FsmMiddleware emergency circuit breaker emits CircuitBreakerState and state_envelope."""
        import os
        import tempfile
        from tools.core.fsm_enforcer import FsmEnforcer
        from tools.core.fsm_middleware import FsmMiddleware

        with tempfile.TemporaryDirectory() as tmp:
            state_file = os.path.join(tmp, "fsm_session.json")
            enforcer = FsmEnforcer(state_file=state_file)
            mw = FsmMiddleware(enforcer=enforcer)

            tripped = mw.trip_circuit_breaker("CDP timeout during live probe")
            self.assertTrue(tripped["tripped"])
            self.assertEqual(tripped["state"], CircuitBreakerState.OPEN.value)
            self.assertEqual(tripped["state_envelope"]["machine"], "fsm_emergency_circuit_breaker")
            self.assertEqual(tripped["state_envelope"]["current_state"], "OPEN")
            self.assertIn("CLOSED", tripped["state_envelope"]["allowed_next"])
            self.assertEqual(tripped["state_envelope"]["blocked_reason"], "CDP timeout during live probe")

            reset_res = mw.reset_circuit_breaker()
            self.assertFalse(reset_res["tripped"])
            self.assertEqual(reset_res["state"], CircuitBreakerState.CLOSED.value)
            self.assertEqual(reset_res["state_envelope"]["current_state"], "CLOSED")
            self.assertIsNone(reset_res["state_envelope"]["blocked_reason"])


if __name__ == "__main__":
    unittest.main()
