#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Unit tests for tools/core/telemetry.py (Structured Observability & OpenTelemetry W3C)
"""

import json
import logging

import pytest

from tools.core import telemetry
import unittest
from tools.core.telemetry import (
    generate_trace_id,
    generate_span_id,
    format_traceparent,
    parse_traceparent,
    inject_traceparent,
    extract_traceparent,
    create_trace_context,
    get_current_trace_context,
    set_current_trace_context,
    StructuredJsonFormatter,
    log_event,
    trace_span,
    TRACEPARENT_HEADER,
)


class TestTelemetry(unittest.TestCase):
    def setUp(self):
        set_current_trace_context(None)

    def tearDown(self):
        set_current_trace_context(None)

    def test_generate_ids(self):
        trace_id = generate_trace_id()
        self.assertEqual(len(trace_id), 32)
        self.assertTrue(all(c in "0123456789abcdef" for c in trace_id))

        span_id = generate_span_id()
        self.assertEqual(len(span_id), 16)
        self.assertTrue(all(c in "0123456789abcdef" for c in span_id))

    def test_w3c_traceparent_format_and_parse(self):
        t_id = "4bf92f3577b34da6a3ce929d0e0e4736"
        s_id = "00f067aa0ba902b7"
        tp = format_traceparent(t_id, s_id, sampled=True)
        self.assertEqual(tp, f"00-{t_id}-{s_id}-01")

        parsed = parse_traceparent(tp)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.trace_id, t_id)
        self.assertEqual(parsed.span_id, s_id)
        self.assertTrue(parsed.sampled)

        # Invalid traceparent tests
        self.assertIsNone(parse_traceparent(""))
        self.assertIsNone(parse_traceparent("invalid"))
        self.assertIsNone(parse_traceparent("00-short-short-01"))
        # All zeros are illegal in W3C
        self.assertIsNone(parse_traceparent("00-00000000000000000000000000000000-0000000000000000-01"))

    def test_inject_and_extract_traceparent(self):
        ctx = create_trace_context()
        headers = {}
        inject_traceparent(headers, context=ctx)
        self.assertIn(TRACEPARENT_HEADER, headers)
        self.assertEqual(headers[TRACEPARENT_HEADER], ctx.traceparent)

        extracted = extract_traceparent(headers)
        self.assertIsNotNone(extracted)
        self.assertEqual(extracted.trace_id, ctx.trace_id)
        self.assertEqual(extracted.span_id, ctx.span_id)

    def test_child_context_creation(self):
        parent = create_trace_context()
        child = create_trace_context(parent=parent)
        self.assertEqual(child.trace_id, parent.trace_id)
        self.assertNotEqual(child.span_id, parent.span_id)
        self.assertEqual(child.parent_span_id, parent.span_id)

    def test_trace_span_context_manager(self):
        parent_ctx = create_trace_context()
        set_current_trace_context(parent_ctx)

        with trace_span("unit_test_operation", module="test_module", custom_attr="val") as span:
            self.assertEqual(span.trace_id, parent_ctx.trace_id)
            self.assertEqual(span.parent_span_id, parent_ctx.span_id)
            self.assertEqual(get_current_trace_context().span_id, span.span_id)

        # Context restored after exit
        self.assertEqual(get_current_trace_context().span_id, parent_ctx.span_id)

    def test_structured_json_formatter(self):
        formatter = StructuredJsonFormatter()
        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=10,
            msg="User %s logged in",
            args=("alice",),
            exc_info=None,
        )
        record.module_name = "auth"
        record.event = "user_login"
        record.duration_ms = 42.5

        formatted_json = formatter.format(record)
        data = json.loads(formatted_json)
        self.assertIn("timestamp", data)
        self.assertEqual(data["level"], "INFO")
        self.assertEqual(data["module"], "auth")
        self.assertEqual(data["event"], "user_login")
        self.assertEqual(data["duration_ms"], 42.5)

    def test_log_event_direct(self):
        res = log_event(
            level="WARN",
            event="disk_space_low",
            module="infra",
            duration_ms=12.3,
            free_gb=1.5,
        )
        self.assertEqual(res["level"], "WARN")
        self.assertEqual(res["event"], "disk_space_low")
        self.assertEqual(res["module"], "infra")
        self.assertEqual(res["duration_ms"], 12.3)
        self.assertEqual(res["free_gb"], 1.5)

    def test_w3c_version_ff_rejected(self):
        # Version ff is explicitly forbidden by W3C specification
        self.assertIsNone(parse_traceparent("ff-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"))
        # Non-hex characters in version should also be rejected
        self.assertIsNone(parse_traceparent("zz-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"))

    def test_tracestate_extraction_roundtrip(self):
        ctx = create_trace_context()
        ctx.trace_state = "congo=t61rcWkgMzE,rojo=00f067aa0ba"
        headers = {}
        inject_traceparent(headers, context=ctx)
        self.assertIn("tracestate", headers)

        extracted = extract_traceparent(headers)
        self.assertIsNotNone(extracted)
        self.assertEqual(extracted.trace_state, "congo=t61rcWkgMzE,rojo=00f067aa0ba")

    def test_inject_traceparent_none_headers(self):
        # Passing None for headers should safely return a new dict without crashing
        headers = inject_traceparent(headers=None)
        self.assertIsInstance(headers, dict)
        self.assertIn("traceparent", headers)

    def test_reserved_keys_schema_protection(self):
        """Validates that caller extra_payload cannot overwrite core schema fields."""
        res = log_event(
            level="INFO",
            event="user_checkout",
            module="billing",
            # Attempt to overwrite core schema fields:
            level_override="HACKED",
            trace_id="fake_trace_id_override",
            event_override="hacked_event",
            custom_order_id="ORD-999"
        )
        self.assertEqual(res["level"], "INFO")
        self.assertEqual(res["event"], "user_checkout")
        self.assertEqual(res["module"], "billing")
        self.assertEqual(res["custom_order_id"], "ORD-999")
        self.assertIn("attributes", res)
        self.assertEqual(res["attributes"]["custom_order_id"], "ORD-999")

    def test_formatter_reserved_keys_protection(self):
        formatter = StructuredJsonFormatter()
        record = logging.LogRecord(
            name="test",
            level=logging.WARNING,
            pathname=__file__,
            lineno=10,
            msg="Warning message",
            args=(),
            exc_info=None
        )
        record.extra_payload = {
            "level": "CRITICAL_SPOOFED",
            "trace_id": "00000000000000000000000000000000",
            "tenant_id": "cust_123"
        }
        data = json.loads(formatter.format(record))
        self.assertEqual(data["level"], "WARNING")  # Not spoofed!
        self.assertEqual(data["tenant_id"], "cust_123")
        self.assertEqual(data["attributes"]["level"], "CRITICAL_SPOOFED")


LEGACY_ARGS = ("session", "now", "model", "platform", "qa", "python", 1, 2, 3, 4,
               0.5, 6, 7, 0.8, "PASS", False, 9, 10.0)


class TestSessionRecord:
    def test_boundary_legacy_positional_defaults(self):
        row = telemetry.SessionTelemetryRecord(*LEGACY_ARGS).to_dict()
        assert tuple(row.values())[:18] == LEGACY_ARGS
        for key in ("skill_id", "skill_version", "release_window"):
            assert row[key] is None
        for key in ("skill_recommended", "skill_read", "output_check_completed", "skill_outcome"):
            assert row[key] == "unobserved"

    def test_positive_json_round_trip(self):
        record = telemetry.SessionTelemetryRecord(
            *LEGACY_ARGS, skill_id="solo", skill_version="2", release_window="w4",
            skill_recommended="observed_true", skill_read="observed_false",
            output_check_completed="observed_true", skill_outcome="FAIL",
        )
        encoded = json.loads(json.dumps(record.to_dict()))
        assert encoded["skill_read"] == "observed_false"
        assert telemetry.SessionTelemetryRecord(**encoded) == record

    @pytest.mark.parametrize("key", ["skill_read", "skill_recommended", "output_check_completed", "skill_outcome"])
    @pytest.mark.parametrize("invalid", [None, True, "unknown"])
    def test_negative_invalid_enum(self, key, invalid):
        with pytest.raises(ValueError, match=key):
            telemetry.SessionTelemetryRecord(*LEGACY_ARGS, **{key: invalid})


def test_skill_window_mixed_observations(tmp_path):
    ledger = tmp_path / "ledger.json"
    base = {"skill_id": "solo", "skill_version": "1", "release_window": "spring",
            "skill_recommended": "observed_true"}
    rows = [
        dict(base, skill_read="observed_true", output_check_completed="observed_true", skill_outcome="PASS"),
        dict(base, skill_read="observed_false", output_check_completed="observed_true", skill_outcome="FAIL"),
        base, dict(base, skill_version="2", skill_recommended="unobserved"),
        dict(base, release_window="summer", skill_read="observed_true"),
        {"session_id": "legacy"},
    ]
    ledger.write_text(json.dumps(rows), encoding="utf-8")
    report = telemetry.get_skill_usage_report(str(ledger), "spring")
    assert report["total_sessions"] == 4
    assert report["sessions_with_skill_telemetry"] == 3
    assert report["observation_coverage"] == 0.75
    assert (report["overall_used_numerator"], report["overall_applicable_denominator"],
            report["overall_usage_rate"]) == (1, 2, 0.5)
    assert (report["overall_pass_numerator"], report["overall_checked_denominator"],
            report["overall_output_pass_rate"]) == (1, 2, 0.5)
    one, two = report["per_skill"]
    assert (one["skill_id"], one["skill_version"], one["used_tasks"],
            one["applicable_observed_tasks"], one["usage_rate"]) == ("solo", "1", 1, 2, 0.5)
    assert (one["output_passed_runs"], one["output_checked_runs"], one["output_pass_rate"]) == (1, 2, 0.5)
    assert (one["unobserved_steps_count"], one["observation_coverage"]) == (3, 1.0)
    assert two["skill_version"] == "2" and two["usage_rate"] is None
    assert report["unobserved_steps_count"] == 7
    overall = telemetry.get_skill_usage_report(str(ledger))
    assert overall["total_sessions"] == 6
    assert overall["observation_coverage"] == 4 / 6
    assert telemetry.get_telemetry_summary(str(ledger))["skill_usage"]["overall_usage_rate"] == 2 / 3


def test_skill_window_boundary_zero_denominators(tmp_path):
    report = telemetry.get_skill_usage_report(str(tmp_path / "missing"))
    assert report["overall_usage_rate"] is None
    assert report["overall_output_pass_rate"] is None
    assert report["observation_coverage"] == 0.0


if __name__ == "__main__":
    unittest.main()
