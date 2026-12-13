#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Wave 1 behavioral & CLI coverage suite (ADR-0055).

Exercises Positive, Negative, Boundary, and CLI execution paths for:
- tools/core/count_tokens.py
- tools/core/cache_resolver.py
- tools/contrib/generate_jmx_plan.py
- tools/core/macro_cache.py
- tools/perf/jtl_analyzer.py
- tools/contrib/export_postman_collection.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from tools.contrib import export_postman_collection as postman_mod
from tools.contrib import generate_jmx_plan as jmx_mod
from tools.core import cache_resolver, count_tokens, macro_cache
from tools.perf import jtl_analyzer


# ---------------------------------------------------------------------------
# 1. tools/core/count_tokens.py
# ---------------------------------------------------------------------------


def test_count_tokens_estimation_shorthand_and_budget_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert count_tokens.estimate_tokens("") == 0
    assert count_tokens.estimate_tokens("hello world") >= 1
    assert count_tokens.estimate_tokens("Kiểm thử tự động tiếng Việt") > count_tokens.estimate_tokens("test")

    assert count_tokens.parse_token_shorthand("500K") == 500_000
    assert count_tokens.parse_token_shorthand("2.5M") == 2_500_000
    assert count_tokens.parse_token_shorthand("1B") == 1_000_000_000
    assert count_tokens.parse_token_shorthand("1234") == 1234

    assert count_tokens.format_token_shorthand(2_000_000_000) == "2B"
    assert count_tokens.format_token_shorthand(1_500_000_000) == "1.5B"
    assert count_tokens.format_token_shorthand(5_000_000) == "5M"
    assert count_tokens.format_token_shorthand(5_400_000) == "5.4M"
    assert count_tokens.format_token_shorthand(2_000) == "2K"
    assert count_tokens.format_token_shorthand(2_500) == "2.5K"
    assert count_tokens.format_token_shorthand(42) == "42"

    cfg_file = tmp_path / ".synapse" / "budget.json"
    monkeypatch.setattr(count_tokens, "BUDGET_CONFIG_FILE", str(cfg_file))
    default_cfg = count_tokens.get_budget_config()
    assert default_cfg["budget_5h"] > 0 and default_cfg["budget_7d"] > 0

    count_tokens.save_budget_config(budget_5h=2_000_000, budget_7d=25_000_000)
    reloaded = count_tokens.get_budget_config()
    assert reloaded == {"budget_5h": 2_000_000, "budget_7d": 25_000_000}

    # Corrupt JSON boundary falls back gracefully
    cfg_file.write_text("{corrupt", encoding="utf-8")
    fallback = count_tokens.get_budget_config()
    assert fallback["budget_5h"] == count_tokens.DEFAULT_5H_BUDGET


def test_count_tokens_adapters_cost_savings_otel_and_formatting(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Platform detection + adapter factory
    ag_file = tmp_path / "ag.jsonl"
    ag_file.write_text(
        json.dumps({"role": "USER_INPUT", "content": "Run suite", "input_tokens": 1200, "cache_read_tokens": 800, "output_tokens": 300}) + "\n"
        + json.dumps({"role": "ASSISTANT", "tool_name": "pytest", "input_tokens": 900, "cache_read_tokens": 700, "output_tokens": 450}) + "\n",
        encoding="utf-8",
    )
    cursor_file = tmp_path / "cursor.jsonl"
    cursor_file.write_text(
        json.dumps({"role": "user", "message": {"content": [{"type": "text", "text": "<user_query>Audit selectors</user_query>"}]}}) + "\n"
        + json.dumps({"role": "assistant", "message": {"content": [{"type": "text", "text": "Audited 5 selectors cleanly."}, {"type": "tool_use", "name": "read_file"}]}}) + "\n"
        + json.dumps({"role": "user", "message": {"content": [{"type": "tool_result", "content": "def foo(): pass"}]}}) + "\n",
        encoding="utf-8",
    )
    claude_file = tmp_path / "claude.jsonl"
    claude_file.write_text(
        json.dumps({"role": "user", "model": "claude-3-7-sonnet", "message": {"content": [{"type": "text", "text": "<user_query>claude check tests</user_query>"}]}}) + "\n"
        + json.dumps({
            "role": "assistant",
            "message": {
                "content": [{"type": "text", "text": "All checks passed cleanly"}, {"type": "tool_use", "name": "bash"}],
            },
        }) + "\n",
        encoding="utf-8",
    )

    assert count_tokens.detect_platform_from_file(str(ag_file)) == "antigravity"
    assert count_tokens.detect_platform_from_file(str(cursor_file)) == "cursor"
    assert count_tokens.detect_platform_from_file(str(tmp_path / "missing.jsonl")) == "antigravity"
    claude_sniff = tmp_path / "claude_sniff.jsonl"
    claude_sniff.write_text('{"model": "claude-3-7-sonnet"}\n', encoding="utf-8")
    assert count_tokens.detect_platform_from_file(str(claude_sniff)) == "claude"

    assert count_tokens.get_adapter("cursor") is count_tokens.CursorAdapter
    assert count_tokens.get_adapter("claude") is count_tokens.ClaudeCodeAdapter
    assert count_tokens.get_adapter("antigravity") is count_tokens.AntigravityAdapter

    parsed_cursor = count_tokens.CursorAdapter.parse_transcript(str(cursor_file))
    assert parsed_cursor["platform"] == "cursor"
    assert parsed_cursor["total_tokens"] > 0

    parsed_claude = count_tokens.ClaudeCodeAdapter.parse_transcript(str(claude_file))
    assert parsed_claude["platform"] == "claude"
    assert parsed_claude["total_tokens"] > 0

    cost = count_tokens.calculate_cost(10_000, 50_000, 2_000, "gemini-flash")
    assert cost["total_cost_usd"] >= 0.0 and "model_name" in cost

    savings = count_tokens.calculate_hub_savings(10_000, 50_000, 2_000, "gemini-flash", turns_count=4)
    assert savings["tokens_saved"] > 0
    assert savings["measurement_kind"] == "counterfactual_model_estimate"
    savings_no_turns = count_tokens.calculate_hub_savings(0, 0, 0, "gemini-flash")
    assert savings_no_turns["tokens_saved"] == 0

    rolling = {
        "window_5h": {"steps": 10, "billable_tokens": 5000, "budget": 100000, "pct_used": 5.0, "remaining_tokens": 95000, "cache_read_tokens": 20000, "cache_hit_rate_pct": 80.0, "total_tokens": 25000},
        "window_7d": {"steps": 40, "billable_tokens": 20000, "budget": 1000000, "pct_used": 2.0, "remaining_tokens": 980000, "cache_read_tokens": 80000, "cache_hit_rate_pct": 80.0, "total_tokens": 100000},
    }
    count_tokens.print_rolling_quota(rolling)
    count_tokens.print_savings_card(savings)

    sample_parsed = {
        "platform": "claude",
        "detected_model": "claude-3-7-sonnet",
        "turns_count": 2,
        "steps_count": 4,
        "input_tokens": 1500,
        "cache_read_tokens": 5000,
        "output_tokens": 600,
        "total_tokens": 7100,
        "cache_hit_rate_pct": 76.9,
        "turns": [
            {"turn_index": 1, "steps": 2, "input_tokens": 700, "cache_read_tokens": 2000, "output_tokens": 250, "prompt": "First turn prompt " + "x" * 70, "tools_called": ["read_file"]},
            {"turn_index": 2, "steps": 2, "input_tokens": 800, "cache_read_tokens": 3000, "output_tokens": 350, "prompt": "Second turn prompt", "tools_called": ["pytest", "ruff"]},
        ],
    }
    count_tokens.format_table(sample_parsed, "Session Test", show_turns=True)
    count_tokens.format_table(sample_parsed, "Session Test", last_task_only=True)
    count_tokens.list_sessions([{"id": "conv-1", "platform": "claude", "title": "Sample", "mtime": 1700000000.0, "size_kb": 12.5}])
    out_text = capsys.readouterr().out
    assert "TOKEN & COST AUDITOR" in out_text
    assert "ROLLING TOKEN QUOTA" in out_text

    otel = count_tokens.export_opentelemetry_genai_spans(sample_parsed, session_id="sess_unit_1")
    spans = otel["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert len(spans) == 5  # 2 turns + 3 tool spans

    # CLI execution on direct transcript file (--json, --otel, --savings, --turns, --last-task)
    with patch.object(sys, "argv", ["count_tokens.py", "--file", str(claude_file), "--platform", "claude", "--json"]):
        count_tokens.main()
    cli_json = json.loads(capsys.readouterr().out)
    assert cli_json["total_tokens"] > 0

    with patch.object(sys, "argv", ["count_tokens.py", "--file", str(claude_file), "--platform", "claude", "--otel"]):
        count_tokens.main()
    otel_cli = json.loads(capsys.readouterr().out)
    assert "resourceSpans" in otel_cli

    with patch.object(sys, "argv", ["count_tokens.py", "--file", str(claude_file), "--platform", "claude", "--savings", "--turns"]):
        count_tokens.main()
    assert "TOKEN & COST AUDITOR" in capsys.readouterr().out

    with patch.object(sys, "argv", ["count_tokens.py", "--file", str(claude_file), "--platform", "claude", "--last-task"]):
        count_tokens.main()
    assert "TARGET TASK" in capsys.readouterr().out

    # AntigravityAdapter.parse_transcript on synthetic multi-turn transcript
    ag_transcript = tmp_path / "ag_session.jsonl"
    ag_transcript.write_text(
        json.dumps({"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "Model Selection from old to claude-sonnet-5.5. Fix flaky login test", "timestamp": "2026-12-12T00:00:00Z"}) + "\n"
        + json.dumps({"type": "MODEL_RESPONSE", "usage": {"input_tokens": 2000, "cache_read_input_tokens": 8000, "output_tokens": 400}, "tool_calls": [{"name": "read_file"}]}) + "\n"
        + json.dumps({"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "Model Selection from claude to gemini-4-hydrogen. Verify suite", "timestamp": "2026-12-12T00:01:00Z"}) + "\n"
        + json.dumps({"type": "MODEL_RESPONSE", "input_tokens": 1200, "cache_read_tokens": 4500, "output_tokens": 300}) + "\n",
        encoding="utf-8",
    )
    parsed_ag = count_tokens.AntigravityAdapter.parse_transcript(str(ag_transcript))
    assert parsed_ag["platform"] == "antigravity"
    assert parsed_ag["total_tokens"] > 0 and parsed_ag["turns_count"] >= 1


# ---------------------------------------------------------------------------
# 2. tools/core/cache_resolver.py
# ---------------------------------------------------------------------------


def test_cache_resolver_lifecycle_and_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    db_file = tmp_path / "synapse_cache.db"
    monkeypatch.setenv("SYNAPSE_CACHE_DB", str(db_file))
    monkeypatch.setattr(cache_resolver, "GLOBAL_DB", str(tmp_path / "global_cache.db"))
    monkeypatch.setattr(cache_resolver, "LOCAL_DB", str(db_file))
    monkeypatch.setattr(cache_resolver, "DB_FILE", str(db_file))

    # Sanitization & fingerprinting
    assert "[REDACTED_TOKEN]" in cache_resolver.sanitize_text("Bearer ghp_" + "A" * 36) or "ghp_" not in cache_resolver.sanitize_text("ghp_" + "A" * 36)
    fp1 = cache_resolver.compute_error_fingerprint("TimeoutError", "Failed at 0x7fff1234 after 3000ms on line 42", "tests/login.py:42")
    fp2 = cache_resolver.compute_error_fingerprint("TimeoutError", "Failed at 0xdeadbeef after 1200ms on line 99", "tests/login.py:99")
    assert fp1 == fp2 and fp1.startswith("fp_")

    grouped = cache_resolver.group_errors_by_fingerprint(
        [
            {"error_type": "TimeoutError", "error_message": "Wait failed 100ms", "file": "a.py:1"},
            {"error_type": "TimeoutError", "error_message": "Wait failed 200ms", "file": "a.py:2"},
            {"error_type": "TimeoutError", "error_message": "Wait failed 300ms", "file": "a.py:3"},
            {"error_type": "ValueError", "error_message": "Bad input", "file": "b.py:5"},
        ],
        repeat_threshold=3,
    )
    assert len(grouped) == 2
    assert any(v["is_repeated"] and v["count"] == 3 for v in grouped.values())

    # DB init, learn, query, failed fixes, lessons, telemetry, stats, export, purge
    cache_resolver.init_db(seed=True, target_db=str(db_file))
    cache_resolver.learn_solution(
        error_signature="ElementClickInterceptedException modal backdrop",
        module_name="checkout",
        symptom="Overlay intercepts submit button",
        root_cause="Toast overlay animation",
        groovy_patch="clickJS(btnSubmit)",
        code_patch="await page.getByRole('button').click()",
    )
    hit = cache_resolver.query_solution("ElementClickInterceptedException modal backdrop", module_name="checkout", threshold=0.2)
    assert hit is not None
    assert "checkout" in str(hit).lower() or "submit" in str(hit).lower()

    cache_resolver.record_failed_fix("ElementClickInterceptedException modal backdrop", "hardcoded_delay(5)", "Static delay rejected", agent_role="tester")
    failed = cache_resolver.get_failed_fixes("ElementClickInterceptedException modal backdrop")
    assert len(failed) >= 1

    cache_resolver.record_lesson("CheckoutPage", "TimeoutError", "Missing await", "btn.click()", "await btn.click()", "Always await locator actions")
    lessons = cache_resolver.query_lessons("CheckoutPage")
    assert len(lessons) >= 1

    for idx in range(5):
        cache_resolver.record_test_telemetry(
            "tests/test_checkout.py::test_pay",
            status="FAIL" if idx % 2 == 0 else "PASS",
            is_retry=(idx == 2),
            duration_ms=120 + idx * 10,
            error_signature="TimeoutError" if idx % 2 == 0 else "",
            context="ci",
            target_db=str(db_file),
        )
    flaky = cache_resolver.get_flaky_telemetry(days=30, min_runs=3, threshold=0.1, target_db=str(db_file))
    assert isinstance(flaky, list) and len(flaky) >= 1

    stats = cache_resolver.get_stats()
    assert stats["total_solutions"] >= 1
    exported = cache_resolver.export_cache(target_db=str(db_file))
    assert len(exported["healing_cache"]) >= 1
    assert len(exported["failed_fixes"]) >= 1
    assert len(exported["lessons_learned"]) >= 1

    purged = cache_resolver.purge_cache(keep_seeds=True, target_db=str(db_file))
    assert purged is True

    # CLI subcommands (stats, fingerprint, query, get-lessons, get-flaky, export)
    with patch.object(sys, "argv", ["cache_resolver.py", "stats"]):
        cache_resolver.main()
    assert capsys.readouterr().out.strip() != ""

    with patch.object(sys, "argv", ["cache_resolver.py", "fingerprint", "--type", "TimeoutError", "--msg", "Timed out at line 10"]):
        cache_resolver.main()
    assert capsys.readouterr().out.strip() != ""

    with patch.object(sys, "argv", ["cache_resolver.py", "query", "--error", "ElementClickInterceptedException", "--module", "checkout"]):
        cache_resolver.main()
    assert capsys.readouterr().out.strip() != ""

    with patch.object(sys, "argv", ["cache_resolver.py", "get-lessons", "--context", "CheckoutPage"]):
        cache_resolver.main()
    assert capsys.readouterr().out.strip() != ""

    with patch.object(sys, "argv", ["cache_resolver.py", "export"]):
        cache_resolver.main()
    exp_out = json.loads(capsys.readouterr().out)
    assert "healing_cache" in exp_out


# ---------------------------------------------------------------------------
# 3. tools/contrib/generate_jmx_plan.py
# ---------------------------------------------------------------------------


def test_generate_jmx_plan_builders_parsers_and_cli(tmp_path: Path) -> None:
    assert jmx_mod._xml_attr('a&b<"c">') == "a&amp;b&lt;&quot;c&quot;&gt;"
    assert jmx_mod._extract_hostname("https://api.staging.local:8443/v1") == "api.staging.local"
    assert jmx_mod._is_production_host("api.prod.company.com") is True
    assert jmx_mod._is_production_host("api.staging.local") is False

    for profile in ("linear", "step", "spike", "soak", "scalability"):
        stages = jmx_mod.compute_workload_stages(profile, vus=40, ramp_up=10, duration=120)
        assert len(stages) >= 1

    openapi_spec = {
        "openapi": "3.0.3",
        "info": {"title": "Orders API"},
        "servers": [{"url": "https://api.staging.local:8443"}],
        "paths": {
            "/api/v1/orders": {
                "get": {"summary": "List orders"},
                "post": {
                    "summary": "Create order",
                    "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"sku": {"type": "string"}, "qty": {"type": "integer"}}}}}},
                },
            },
            "/api/v1/orders/{id}": {"delete": {"summary": "Delete order"}},
        },
    }
    plan_name, host, proto, port, samplers = jmx_mod.parse_openapi_for_jmeter(openapi_spec)
    assert len(samplers) == 3 and host == "api.staging.local" and proto == "https" and port == "8443"

    xml_full = jmx_mod.build_jmx_xml(
        plan_name=plan_name,
        base_host=host,
        protocol=proto,
        port=port,
        vus=25,
        ramp_up=10,
        duration=60,
        loop_count=-1,
        sla_p95=450,
        samplers=samplers,
        csv_file="users.csv",
        group_transactions=True,
        weighted_mix="60:Read,40:Write",
        deep_correlation=True,
        workload_profile="step",
        jsr223_hmac=True,
        influxdb_url="http://influx.local:8086/write",
        perfmon_server="10.0.0.5:4444",
        target_rps=50.0,
        abort_on_fail=True,
        jdbc_config={"url": "jdbc:postgresql://localhost:5432/test", "driver": "org.postgresql.Driver", "query": "SELECT 1"},
        ws_config={"server": "localhost", "port": 8080, "path": "/ws"},
        grpc_config={"host": "localhost", "port": 50051, "service": "svc/Call"},
        kafka_config={"brokers": "localhost:9092", "topic": "orders"},
        jms_config={"queue": "q.orders"},
    )
    assert "<jmeterTestPlan" in xml_full
    assert "JSR223PreProcessor" in xml_full
    assert "ConstantThroughputTimer" in xml_full

    locust_code = jmx_mod.generate_locustfile(plan_name, host, proto, port, samplers, weighted_mix="70,30")
    assert "class " in locust_code and "HttpUser" in locust_code

    # Postman & HAR parsing
    pm_data = {
        "info": {"name": "Shop PM"},
        "item": [
            {"name": "Get Items", "request": {"method": "GET", "url": {"raw": "https://shop.staging.local/items"}}},
            {"name": "Create Item", "request": {"method": "POST", "url": "https://shop.staging.local/items", "body": {"mode": "raw", "raw": '{"sku":"A1"}'}}},
        ],
    }
    pm_name, pm_host, _, _, pm_samplers = jmx_mod.parse_postman_for_jmeter(pm_data)
    assert pm_name == "Shop PM" and len(pm_samplers) == 2

    har_data = {
        "log": {
            "entries": [
                {"request": {"method": "GET", "url": "https://shop.staging.local/api/health", "headers": []}},
                {"request": {"method": "POST", "url": "https://shop.staging.local/api/cart", "postData": {"text": '{"id":1}'}}},
            ]
        }
    }
    _, _, _, _, har_samplers = jmx_mod.parse_har_for_jmeter(har_data)
    assert len(har_samplers) == 2

    # CLI sample + locust + multi-protocol modes
    out_jmx = tmp_path / "plan.jmx"
    out_locust = tmp_path / "locustfile.py"
    with patch.object(sys, "argv", ["generate_jmx_plan.py", "--sample", "--output", str(out_jmx), "--emit-locust", str(out_locust), "--workload", "spike", "--group-transactions"]):
        jmx_mod.main()
    assert out_jmx.exists() and out_locust.exists()

    for flag in ("--ws-sample", "--grpc-sample", "--kafka-sample", "--jms-sample", "--jdbc-sample"):
        proto_out = tmp_path / f"{flag.strip('-')}.jmx"
        with patch.object(sys, "argv", ["generate_jmx_plan.py", flag, "--output", str(proto_out)]):
            jmx_mod.main()
        assert proto_out.exists()


# ---------------------------------------------------------------------------
# 4. tools/core/macro_cache.py
# ---------------------------------------------------------------------------


def test_macro_cache_transforms_engine_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert "[REDACTED_SECRET]" in macro_cache.scrub_secrets("Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9")
    scrubbed = macro_cache.scrub_data_dict({"header": "Bearer secret_token_value_12345678", "nested": ["api_key=my_super_secret_key_123"]})
    assert "[REDACTED_SECRET]" in scrubbed["header"]
    assert "[REDACTED_SECRET]" in scrubbed["nested"][0]

    # ParameterizedMacro all 4 action types
    m_colon = macro_cache.ParameterizedMacro("m1", "ctx1", "SYNTAX_COLON", "syntax", "insert_token", {"token": ":", "line_no": 1})
    ok, fixed = m_colon.apply("def login(user)\n    return True")
    assert ok is True and fixed.startswith("def login(user):")

    m_remap = macro_cache.ParameterizedMacro("m2", "ctx2", "SCHEMA_KEY", "schema_drift", "remap_key", {"old_key": "usr", "new_key": "username"})
    ok_d, fixed_d = m_remap.apply({"usr": "alice"})
    assert ok_d is True and fixed_d == {"username": "alice"}
    ok_s, fixed_s = m_remap.apply('{"usr": "bob"}')
    assert ok_s is True and json.loads(fixed_s) == {"username": "bob"}

    m_cast = macro_cache.ParameterizedMacro("m3", "ctx3", "TYPE_INT", "type_mismatch", "cast_type", {"field_name": "timeout", "target_type": "int"})
    ok_c, fixed_c = m_cast.apply({"timeout": "30"})
    assert ok_c is True and fixed_c["timeout"] == 30

    m_regex = macro_cache.ParameterizedMacro("m4", "ctx4", "REGEX_FIX", "syntax", "regex_replace", {"pattern": r"waitForTimeout\(\d+\)", "replacement": "waitForLoadState()"})
    ok_r, fixed_r = m_regex.apply("await page.waitForTimeout(500)")
    assert ok_r is True and "waitForLoadState()" in fixed_r

    # Negative: unknown action returns False
    m_bad = macro_cache.ParameterizedMacro("m5", "ctx5", "UNK", "syntax", "nonexistent_op", {})
    assert m_bad.apply("abc") == (False, "abc")

    # Engine store -> lookup -> feedback -> zero-token repair -> CLI
    db_path = str(tmp_path / "macro.db")
    engine = macro_cache.MacroCacheEngine(db_path=db_path)
    ctx_code = "def checkout(order)\n    return order"
    try:
        compile(ctx_code, "<test>", "exec")
    except SyntaxError as syn_err:
        sig_info = engine.extract_error_signature(syn_err, ctx_code)
        sig_str = sig_info["signature"]
        ctx_hash = engine.compute_context_hash(ctx_code)
        mid = engine.store_macro(ctx_hash, sig_str, "insert_token", {"token": ":", "line_no": 1}, error_category="syntax")
        found = engine.lookup_macro(ctx_hash, sig_str)
        assert found is not None and found.macro_id == mid
        repaired_res = engine.execute_zero_token_repair(ctx_code, syn_err)
        assert repaired_res["repaired"] is True and repaired_res["tokens_consumed"] == 0
        engine.record_feedback(mid, success=True)
        engine.record_feedback(mid, success=False)

    # Auto-synthesized seed macro on a brand new syntax error + schema drift + type mismatch
    fresh_code = "if ready\n    go()"
    try:
        compile(fresh_code, "<fresh>", "exec")
    except SyntaxError as fresh_err:
        auto_res = engine.execute_zero_token_repair(fresh_code, fresh_err)
        assert auto_res["tokens_consumed"] == 0

    sd_sig = engine.extract_error_signature({"category": "schema_drift", "message": "KeyError: 'usr'", "unexpected_key": "usr", "expected_keys": ["username"]}, {"usr": "a"})
    assert "SCHEMA" in sd_sig["signature"].upper() or sd_sig["category"] == "schema_drift"
    tm_sig = engine.extract_error_signature({"category": "type_mismatch", "message": "expected int", "field_name": "timeout", "expected_type": "int"}, {"timeout": "30"})
    assert tm_sig["category"] == "type_mismatch"
    tm_res = engine.execute_zero_token_repair({"timeout": "30"}, {"category": "type_mismatch", "message": "expected int", "field_name": "timeout", "expected_type": "int"})
    assert tm_res["tokens_consumed"] == 0

    # CLI empty context + syntax repair
    with patch.object(sys, "argv", ["macro_cache.py", "--db-path", db_path, "--context", "", "--json"]):
        assert macro_cache.main() == 0
    assert json.loads(capsys.readouterr().out)["status"] == "empty_context"

    with patch.object(sys, "argv", ["macro_cache.py", "--db-path", db_path, "--error-type", "syntax", "--context", ctx_code, "--repair", "--json"]):
        assert macro_cache.main() == 0
    assert json.loads(capsys.readouterr().out)["repaired"] is True


# ---------------------------------------------------------------------------
# 5. tools/perf/jtl_analyzer.py
# ---------------------------------------------------------------------------


def test_jtl_analyzer_csv_xml_sla_reports_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert jtl_analyzer.calculate_percentile([], 95) == 0.0
    assert jtl_analyzer.calculate_percentile([10, 20, 30, 40, 50], 95) >= 40

    # XML JTL parsing + warmup/cooldown trimming
    xml_jtl = tmp_path / "results.jtl"
    xml_jtl.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<testResults version="1.2">\n'
        '  <httpSample t="120" ts="1700000000000" s="true" lb="[GET] /api/items" rc="200" by="512" lt="110"/>\n'
        '  <httpSample t="260" ts="1700000005000" s="true" lb="[POST] /api/orders" rc="201" by="1024" lt="250"/>\n'
        '  <httpSample t="1800" ts="1700000010000" s="false" lb="[POST] /api/orders" rc="500" rm="Timeout" by="256" lt="1790"/>\n'
        '</testResults>\n',
        encoding="utf-8",
    )
    per_s, agg = jtl_analyzer.parse_jtl(str(xml_jtl))
    assert len(per_s) == 2
    agg_data = agg.compute()
    per_list = [s.compute() for s in per_s.values()]

    passed, violations = jtl_analyzer.evaluate_sla(agg_data, sla_p95=500.0, sla_p99=1000.0, sla_avg=400.0, max_error_rate=1.0)
    assert passed is False and len(violations) >= 1

    tiered_ok, tiered_viols = jtl_analyzer.evaluate_tiered_sampler_sla(per_list, max_error_rate=1.0)
    assert tiered_ok is False and len(tiered_viols) >= 1

    table = jtl_analyzer.format_table(per_list, agg_data)
    assert "[GET] /api/items" in table
    md = jtl_analyzer.generate_markdown_report(str(xml_jtl), per_list, agg_data, passed, violations, {"sla_p95": 500.0, "max_error_rate": 1.0})
    assert "Performance" in md or "SLA" in md

    # CLI --sample with --markdown, --json, --tiered-sla
    md_out = tmp_path / "perf.md"
    json_out = tmp_path / "perf.json"
    with patch.object(sys, "argv", ["jtl_analyzer.py", "--sample", "--tiered-sla", "--sla-p95", "2000", "--max-error-rate", "10", "--markdown", str(md_out), "--json", str(json_out)]):
        with pytest.raises(SystemExit) as exc_info:
            jtl_analyzer.main()
        assert exc_info.value.code in (0, 1)
    assert md_out.exists() and json_out.exists()


# ---------------------------------------------------------------------------
# 6. tools/contrib/export_postman_collection.py
# ---------------------------------------------------------------------------


def test_export_postman_collection_all_domains_har_and_cli(tmp_path: Path) -> None:
    assert len(postman_mod.generate_uuid()) == 36
    assert len(postman_mod.build_pre_request_script()) > 0
    tests_js = postman_mod.build_test_script(201, 800, {"type": "object", "properties": {"id": {"type": "integer"}}})
    assert any("201" in line for line in tests_js)

    mocked = postman_mod.mock_schema_payload(
        {
            "type": "object",
            "properties": {
                "email": {"type": "string", "format": "email"},
                "count": {"type": "integer", "minimum": 5},
                "active": {"type": "boolean"},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
        }
    )
    assert isinstance(mocked, dict) and mocked["email"] == "{{$randomEmail}}" and mocked["count"] >= 5

    for domain in ("ecommerce", "banking", "saas"):
        spec = postman_mod.get_domain_spec(domain)
        col = postman_mod.parse_openapi_spec(spec, base_url_override="https://api.test.local")
        assert col["info"]["schema"].endswith("v2.1.0/collection.json")
        assert len(col["item"]) >= 1
        ddt = postman_mod.generate_ddt_dataset(domain)
        assert len(ddt) == 5

    env = postman_mod.generate_postman_environment("QA-Env", "https://api.test.local")
    assert env["_postman_variable_scope"] == "environment"

    har_path = tmp_path / "capture.har"
    har_path.write_text(
        json.dumps({
            "log": {
                "entries": [
                    {
                        "request": {
                            "method": "POST",
                            "url": "https://api.test.local/v1/login",
                            "headers": [{"name": "Content-Type", "value": "application/json"}],
                            "postData": {"mimeType": "application/json", "text": '{"user":"qa"}'},
                        },
                        "response": {"status": 200},
                    }
                ]
            }
        }),
        encoding="utf-8",
    )
    out_col = tmp_path / "out_collection.json"
    out_env = tmp_path / "out_env.json"
    out_ddt = tmp_path / "out_ddt.csv"
    with patch.object(sys, "argv", ["export_postman_collection.py", "--domain", "banking", "--sample", "--output", str(out_col), "--env-output", str(out_env), "--ddt-output", str(out_ddt)]):
        postman_mod.main()
    assert out_col.exists() and out_env.exists() and out_ddt.exists()

    har_col = tmp_path / "har_collection.json"
    with patch.object(sys, "argv", ["export_postman_collection.py", "--har", str(har_path), "--output", str(har_col)]):
        postman_mod.main()
    assert har_col.exists()


def test_domain_specs_are_isolated_and_have_matching_required_properties():
    for domain in ("banking", "saas", "ecommerce"):
        spec = postman_mod.get_domain_spec(domain)
        assert sum(map(len, spec["paths"].values())) == 4
        for path in spec["paths"].values():
            for operation in path.values():
                assert len(operation["responses"]) == 1
                if "requestBody" in operation:
                    schema = operation["requestBody"]["content"]["application/json"]["schema"]
                    assert set(schema["required"]).issubset(schema["properties"])
        spec["paths"].clear()
        assert len(postman_mod.get_domain_spec(domain)["paths"]) >= 3
    assert postman_mod.get_domain_spec("unknown") == postman_mod.get_domain_spec()
