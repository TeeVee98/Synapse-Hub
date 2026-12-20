#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
4-Scenario Mocked-Transport Unit & CLI Tests for Milestone 6:
Opt-In Stdlib HTTP Multi-Provider Gateway (`tools/orchestration/multi_model_gateway.py`).
Strictly mocks `urllib.request.urlopen` — zero live external sockets opened in pytest.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import io
import json
import os
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import urllib.error
import pytest

from tools.core.model_registry import ProviderFamily
from tools.orchestration.multi_model_gateway import (
    StdlibGatewayRequestDTO,
    StdlibGatewayResponseDTO,
    build_provider_http_request,
    execute_stdlib_gateway_call,
    scrub_gateway_secrets,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class _MockHttpResponse:
    def __init__(self, payload: dict, status: int = 200) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_MockHttpResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


def test_gateway_positive_five_providers_and_failover(monkeypatch):
    """Positive (TC-ADV-02): Verifies all 5 provider wire formats, usage telemetry, and 429/503 failover."""
    monkeypatch.setenv("GEMINI_API_KEY", "gem-test-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant-test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "oai-test-key")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-test-key")
    monkeypatch.setenv("SYNAPSE_LOCAL_LLM_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("SYNAPSE_LOCAL_API_KEY", "local-test-token")

    default_dto = StdlibGatewayRequestDTO(
        model_id="gemini-4-neon",
        system_prefix="Immutable QA Rules",
        user_prompt="Verify LoginPage",
    )
    assert default_dto.network_opt_in is False

    req_dto = StdlibGatewayRequestDTO(
        model_id="gemini-4-neon",
        system_prefix="Immutable QA Rules",
        user_prompt="Verify LoginPage",
        fsm_stage="CODE_SYNTHESIS",
        timeout_sec=15.0,
        max_tokens=512,
        thinking_budget=1024,
        network_opt_in=True,
    )
    with pytest.raises(FrozenInstanceError):
        req_dto.max_tokens = 999  # type: ignore[misc]

    # Verify wire payload builders, auth headers, and thinking blocks across all 5 provider families
    gem_url, gem_hdr, gem_body = build_provider_http_request(req_dto)
    assert "generativelanguage.googleapis.com" in gem_url
    assert "gemini-4-neon" in gem_url
    assert gem_hdr["x-goog-api-key"] == "gem-test-key"
    assert gem_body["generationConfig"]["thinkingConfig"]["thinkingBudget"] == 1024

    ant_url, ant_hdr, ant_body = build_provider_http_request(
        StdlibGatewayRequestDTO(
            model_id="claude-sonnet-5.5",
            system_prefix="Sys",
            user_prompt="Hello",
            thinking_budget=1024,
            network_opt_in=True,
        )
    )
    assert "api.anthropic.com/v1/messages" in ant_url
    assert ant_hdr["x-api-key"] == "ant-test-key"
    assert ant_body["thinking"] == {"type": "enabled", "budget_tokens": 1024}

    oai_url, oai_hdr, oai_body = build_provider_http_request(
        StdlibGatewayRequestDTO(
            model_id="gpt-6.2-sol",
            system_prefix="Sys",
            user_prompt="Hello",
            max_tokens=300,
            thinking_budget=1024,
            network_opt_in=True,
        )
    )
    assert "api.openai.com/v1/chat/completions" in oai_url
    assert oai_hdr["Authorization"] == "Bearer oai-test-key"
    assert oai_body["max_completion_tokens"] == 300

    ds_url, ds_hdr, ds_body = build_provider_http_request(
        StdlibGatewayRequestDTO(
            model_id="deepseek-r1",
            system_prefix="Sys",
            user_prompt="Hello",
            thinking_budget=1024,
            network_opt_in=True,
        )
    )
    assert "api.deepseek.com/chat/completions" in ds_url
    assert ds_hdr["Authorization"] == "Bearer ds-test-key"
    assert ds_body["thinking"] == {"type": "enabled"}

    loc_url, loc_hdr, loc_body = build_provider_http_request(
        StdlibGatewayRequestDTO(
            model_id="ollama-qwen3-coder",
            system_prefix="Sys",
            user_prompt="Hello",
            network_opt_in=True,
        )
    )
    assert "127.0.0.1:11434/v1/chat/completions" in loc_url
    assert loc_hdr["Authorization"] == "Bearer local-test-token"
    assert loc_body["model"] == "ollama-qwen3-coder"

    # Simulate HTTP 429 on Gemini -> HTTP 503 on Anthropic -> HTTP 200 on OpenAI
    calls = []

    def _fake_urlopen(http_req, timeout=30.0):
        url = http_req.full_url
        calls.append((url, timeout))
        if "googleapis.com" in url:
            raise urllib.error.HTTPError(url, 429, "Rate limit exceeded", hdrs=None, fp=io.BytesIO(b"quota"))
        if "anthropic.com" in url:
            raise urllib.error.HTTPError(url, 503, "Overloaded", hdrs=None, fp=io.BytesIO(b"busy"))
        return _MockHttpResponse(
            {
                "model": "gpt-6.2-astra",
                "choices": [{"message": {"content": "Verified clean POM output"}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 40, "total_tokens": 160},
            }
        )

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
    resp = execute_stdlib_gateway_call(
        req_dto,
        available_providers=(ProviderFamily.GEMINI, ProviderFamily.ANTHROPIC, ProviderFamily.OPENAI),
    )
    assert isinstance(resp, StdlibGatewayResponseDTO)
    assert resp.success is True
    assert resp.provider == "openai"
    assert resp.content == "Verified clean POM output"
    assert resp.http_status == 200
    assert resp.failover_attempts == 2
    assert resp.error_code is None
    assert len(calls) == 3

    # Also verify Anthropic response parser directly
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda http_req, timeout=30.0: _MockHttpResponse(
            {
                "content": [{"type": "text", "text": "Anthropic audit verified"}],
                "usage": {"input_tokens": 50, "output_tokens": 10},
            }
        ),
    )
    ant_resp = execute_stdlib_gateway_call(
        StdlibGatewayRequestDTO(
            model_id="claude-opus-5.5",
            system_prefix="Sys",
            user_prompt="Review diff",
            network_opt_in=True,
        ),
        available_providers=(ProviderFamily.ANTHROPIC,),
    )
    assert ant_resp.success is True
    assert ant_resp.provider == "anthropic"
    assert ant_resp.content == "Anthropic audit verified"


def _make_socket_spy():
    calls = []

    def _forbid_socket(*args, **kwargs):
        calls.append(args)
        raise AssertionError("urlopen must NEVER be called when network_opt_in=False")

    return calls, _forbid_socket


def test_gateway_negative_and_security(monkeypatch):
    """TC-03 Negative & Security: Fail-closed offline default, missing credentials, and API key redaction."""
    monkeypatch.delenv("SYNAPSE_GATEWAY_ENABLED", raising=False)
    monkeypatch.delenv("AGENT_QA_OFFLINE", raising=False)
    monkeypatch.delenv("SYNAPSE_OFFLINE", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    spy_calls, _forbid_socket = _make_socket_spy()
    monkeypatch.setattr("urllib.request.urlopen", _forbid_socket)

    # 1. Offline guard refuses network execution when network_opt_in=False
    blocked = execute_stdlib_gateway_call(
        StdlibGatewayRequestDTO(
            model_id="gemini-4-neon",
            system_prefix="Sys",
            user_prompt="Audit",
            network_opt_in=False,
        )
    )
    assert blocked.success is False
    assert blocked.error_code == "GATEWAY_OPT_IN_REQUIRED"
    assert len(spy_calls) == 0

    # 2. Missing cloud API key fails cleanly before network socket open
    no_creds = execute_stdlib_gateway_call(
        StdlibGatewayRequestDTO(
            model_id="gpt-6.2-astra",
            system_prefix="Sys",
            user_prompt="Audit",
            network_opt_in=True,
        ),
        available_providers=(ProviderFamily.OPENAI,),
    )
    assert no_creds.success is False
    assert no_creds.error_code == "MISSING_PROVIDER_CREDENTIALS"
    assert len(spy_calls) == 0

    # 3. Secret redaction scrubs bearer tokens, x-api-key, and URL query keys
    leaked_raw = "Error calling https://generativelanguage.googleapis.com/v1beta?key=AIzaSecret999 Authorization: Bearer sk-proj-secret123"
    scrubbed = scrub_gateway_secrets(leaked_raw, extra_secrets=("AIzaSecret999", "sk-proj-secret123"))
    assert "AIzaSecret999" not in scrubbed
    assert "sk-proj-secret123" not in scrubbed
    assert "***REDACTED***" in scrubbed


def test_gateway_boundary_timeout_clamping_and_non_thinking_strip(monkeypatch):
    """Boundary (TC-ADV-03): Empty prompt rejected, timeout clamped <= 30s, thinking stripped on lite models."""
    monkeypatch.setenv("GEMINI_API_KEY", "gem-key-boundary")

    empty_resp = execute_stdlib_gateway_call(
        StdlibGatewayRequestDTO(
            model_id="gemini-3.8-flash",
            system_prefix="Sys",
            user_prompt="   ",
            network_opt_in=True,
        )
    )
    assert empty_resp.success is False
    assert empty_resp.error_code == "EMPTY_USER_PROMPT"

    # Non-thinking model strips thinkingConfig even when thinking_budget > 0
    _, _, lite_body = build_provider_http_request(
        StdlibGatewayRequestDTO(
            model_id="gemini-3.8-flash",
            system_prefix="Sys",
            user_prompt="Ping",
            thinking_budget=2048,
            network_opt_in=True,
        )
    )
    assert "thinkingConfig" not in lite_body.get("generationConfig", {})

    captured_timeout = []

    def _capture_timeout(http_req, timeout=30.0):
        captured_timeout.append(timeout)
        return _MockHttpResponse(
            {
                "candidates": [{"content": {"parts": [{"text": "pong"}]}}],
                "usage_metadata": {"prompt_token_count": 10, "candidates_token_count": 2},
            }
        )

    monkeypatch.setattr("urllib.request.urlopen", _capture_timeout)
    ok_resp = execute_stdlib_gateway_call(
        StdlibGatewayRequestDTO(
            model_id="gemini-3.8-flash",
            system_prefix="Sys",
            user_prompt="Ping",
            timeout_sec=120.0,  # Exceeds 30s ceiling -> must clamp to 30.0s
            network_opt_in=True,
        ),
        available_providers=(ProviderFamily.GEMINI,),
    )
    assert ok_resp.success is True
    assert ok_resp.content == "pong"
    assert captured_timeout == [30.0]


def test_gateway_cli_json_dry_run_and_offline_guard():
    """CLI & Resilience: Verifies --dry-run --json and fail-closed offline CLI invocation."""
    script = os.path.join(REPO_ROOT, "tools", "orchestration", "multi_model_gateway.py")
    child_env = dict(os.environ)
    child_env.pop("SYNAPSE_GATEWAY_ENABLED", None)
    child_env.pop("AGENT_QA_OFFLINE", None)
    child_env.pop("SYNAPSE_OFFLINE", None)
    child_env["DEEPSEEK_API_KEY"] = "ds-cli-secret-xyz"

    # 1. Offline CLI invocation without --enable-network refuses live socket cleanly
    proc_offline = run_cli_inprocess(
        [sys.executable, script, "--model", "deepseek-r1", "--prompt", "Check POM", "--json"],
        cwd=REPO_ROOT,
        env=child_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_offline.returncode == 0, proc_offline.stderr
    off_data = json.loads(proc_offline.stdout)
    assert off_data["success"] is False
    assert off_data["error_code"] == "GATEWAY_OPT_IN_REQUIRED"
    assert "ds-cli-secret-xyz" not in proc_offline.stdout

    # 2. Dry-run builds wire preview without opening network sockets
    proc_dry = run_cli_inprocess(
        [sys.executable, script, "--model", "deepseek-r1", "--prompt", "Check POM", "--dry-run", "--json"],
        cwd=REPO_ROOT,
        env=child_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_dry.returncode == 0, proc_dry.stderr
    dry_data = json.loads(proc_dry.stdout)
    assert dry_data["dry_run"] is True
    assert "api.deepseek.com" in dry_data["endpoint_url"]
    assert "ds-cli-secret-xyz" not in proc_dry.stdout


# ==============================================================================
# Phase 2 Milestone 3: SSE Streaming, Stop Pruning & Normalized Tool Calls
# ==============================================================================


class _MockSseHttpResponse:
    def __init__(self, lines: list[bytes], status: int = 200) -> None:
        self._lines = list(lines)
        self._idx = 0
        self.status = status

    def readline(self) -> bytes:
        if self._idx >= len(self._lines):
            return b""
        line = self._lines[self._idx]
        self._idx += 1
        return line

    def __enter__(self) -> "_MockSseHttpResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


def test_gateway_sse_and_tools_positive(monkeypatch):
    """TC-02 Positive: SSE streaming accumulates deltas, prunes trailing chatter at stop-sequence, and normalizes ToolCallDTOs."""
    from tools.orchestration.multi_model_gateway import (
        GatewayStreamChunkDTO,
        NormalizedToolCallDTO,
        stream_stdlib_gateway_call,
    )
    from tools.reasoning.dynamic_budget_engine import DynamicBudgetEngine

    monkeypatch.setenv("OPENAI_API_KEY", "oai-sse-key")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-sse-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant-sse-key")

    trimmed, hit = DynamicBudgetEngine.detect_partial_stop_sequence(
        "<tool_call>run</tool_call>\nTrailing chatter",
        ["</tool_call>"],
    )
    assert hit is True
    assert trimmed == "<tool_call>run</tool_call>"

    tool_schema = json.dumps(
        {
            "name": "run_pytest",
            "description": "Execute pytest",
            "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
        }
    )

    sse_lines_oai = [
        b'data: {"choices":[{"delta":{"content":"Checking "}}]}\n',
        b'data: {"choices":[{"delta":{"tool_calls":[{"id":"call_1","function":{"name":"run_pytest","arguments":"{\\"path\\":\\"tests/\\"}"}}]}}]}\n',
        b'data: {"choices":[{"delta":{"content":"</tool_call>IGNORED_CHATTER"}}]}\n',
        b"data: [DONE]\n",
    ]
    captured_req = []

    def _fake_oai_sse(http_req, timeout=30.0):
        captured_req.append(json.loads(http_req.data.decode("utf-8")))
        return _MockSseHttpResponse(sse_lines_oai)

    monkeypatch.setattr("urllib.request.urlopen", _fake_oai_sse)
    chunks = stream_stdlib_gateway_call(
        model_id="gpt-6.2-sol",
        system_prefix="Sys",
        user_prompt="Run suite",
        stop_sequences=("</tool_call>",),
        tool_schemas_json=(tool_schema,),
        network_opt_in=True,
        timeout_sec=12.0,
    )
    assert len(chunks) >= 2
    assert isinstance(chunks[0], GatewayStreamChunkDTO)
    assert chunks[0].pruned_by_stop_seq is False
    with pytest.raises(FrozenInstanceError):
        chunks[0].done = True  # type: ignore[misc]
    assert chunks[-1].done is True
    assert chunks[-1].pruned_by_stop_seq is True
    joined_text = "".join(c.delta_text for c in chunks)
    assert "Checking" in joined_text
    assert "</tool_call>" in joined_text
    assert "IGNORED_CHATTER" not in joined_text
    all_calls = [tc for c in chunks for tc in c.tool_calls]
    assert len(all_calls) == 1
    assert isinstance(all_calls[0], NormalizedToolCallDTO)
    with pytest.raises(FrozenInstanceError):
        all_calls[0].tool_name = "mutated"  # type: ignore[misc]
    assert all_calls[0].tool_name == "run_pytest"
    assert "tests/" in all_calls[0].arguments_json
    assert "tools" in captured_req[0]
    assert captured_req[0]["stream"] is True

    # Verify Anthropic & Gemini SSE + tool normalization
    gem_reqs = []

    def _fake_gem_sse(req, timeout=30.0):
        gem_reqs.append(json.loads(req.data.decode("utf-8")))
        return _MockSseHttpResponse(
            [
                b'data: {"candidates":[{"content":{"parts":[{"functionCall":{"name":"run_pytest","args":{"path":"tests/a.py"}}}]}}]}\n',
                b'data: {"candidates":[{"content":{"parts":[{"text":"Done gemini"}]}}]}\n',
            ]
        )

    monkeypatch.setattr("urllib.request.urlopen", _fake_gem_sse)
    gem_chunks = stream_stdlib_gateway_call(
        model_id="gemini-4-neon",
        system_prefix="Sys",
        user_prompt="Ping",
        tool_schemas_json=(tool_schema,),
        network_opt_in=True,
    )
    gem_calls = [tc for c in gem_chunks for tc in c.tool_calls]
    assert len(gem_calls) == 1 and gem_calls[0].tool_name == "run_pytest"
    assert "functionDeclarations" in gem_reqs[0]["tools"][0]
    assert any("Done gemini" in c.delta_text for c in gem_chunks)

    ant_reqs = []

    def _fake_ant_sse(req, timeout=30.0):
        ant_reqs.append(json.loads(req.data.decode("utf-8")))
        return _MockSseHttpResponse(
            [
                b'data: {"type":"content_block_start","content_block":{"type":"tool_use","id":"toolu_1","name":"run_pytest","input":{"path":"tests/b.py"}}}\n',
                b'data: {"type":"content_block_delta","delta":{"text":"Claude done"}}\n',
            ]
        )

    monkeypatch.setattr("urllib.request.urlopen", _fake_ant_sse)
    ant_chunks = stream_stdlib_gateway_call(
        model_id="claude-sonnet-5.5",
        system_prefix="Sys",
        user_prompt="Ping",
        tool_schemas_json=(tool_schema,),
        network_opt_in=True,
    )
    assert any(tc.call_id == "toolu_1" for c in ant_chunks for tc in c.tool_calls)
    assert any("Claude done" in c.delta_text for c in ant_chunks)
    assert "input_schema" in ant_reqs[0]["tools"][0]


def test_gateway_sse_negative_opt_in_and_network_error(monkeypatch):
    """Negative: Offline default refuses streaming network sockets and network error yields clean error chunk."""
    from tools.orchestration.multi_model_gateway import stream_stdlib_gateway_call

    monkeypatch.delenv("SYNAPSE_GATEWAY_ENABLED", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "oai-neg-key")

    blocked = stream_stdlib_gateway_call(
        model_id="gpt-6.2-sol",
        system_prefix="Sys",
        user_prompt="Ping",
    )
    assert len(blocked) == 1
    assert blocked[0].done is True
    assert blocked[0].error_code == "GATEWAY_OPT_IN_REQUIRED"

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=30.0: (_ for _ in ()).throw(urllib.error.URLError("endpoint unreachable")),
    )
    net_err = stream_stdlib_gateway_call(
        model_id="gpt-6.2-sol",
        system_prefix="Sys",
        user_prompt="Ping",
        network_opt_in=True,
    )
    assert len(net_err) == 1
    assert net_err[0].done is True
    assert net_err[0].error_code == "NETWORK_TRANSPORT_ERROR"


def test_gateway_sse_boundary_empty_prompt_and_eof_stream(monkeypatch):
    """Boundary: Empty user_prompt returns EMPTY_USER_PROMPT and EOF stream with only [DONE] returns clean done chunk."""
    from tools.orchestration.multi_model_gateway import stream_stdlib_gateway_call

    empty_chunks = stream_stdlib_gateway_call(
        model_id="gpt-6.2-sol",
        system_prefix="Sys",
        user_prompt="   ",
        network_opt_in=True,
    )
    assert len(empty_chunks) == 1
    assert empty_chunks[0].error_code == "EMPTY_USER_PROMPT"

    monkeypatch.setenv("OPENAI_API_KEY", "oai-eof-key")
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=30.0: _MockSseHttpResponse([b"\n", b"data: [DONE]\n"]),
    )
    eof_chunks = stream_stdlib_gateway_call(
        model_id="gpt-6.2-sol",
        system_prefix="Sys",
        user_prompt="Hello",
        network_opt_in=True,
    )
    assert len(eof_chunks) == 1
    assert eof_chunks[0].done is True
    assert eof_chunks[0].pruned_by_stop_seq is False


@pytest.mark.skipif(
    os.environ.get("SYNAPSE_LIVE_LLM") != "1",
    reason="Opt-in live LLM gateway smoke test (set SYNAPSE_LIVE_LLM=1 to execute against local Ollama/cloud).",
)
def test_gateway_live_llm_opt_in_smoke():
    """Opt-in Live Transport Smoke: Disabled by default; verifies live request round-trip when SYNAPSE_LIVE_LLM=1."""
    resp = execute_stdlib_gateway_call(
        StdlibGatewayRequestDTO(
            model_id="ollama-qwen3-coder",
            system_prefix="Reply with OK.",
            user_prompt="Ping",
            max_tokens=16,
            network_opt_in=True,
        ),
        available_providers=(ProviderFamily.LOCAL_OPENAI,),
    )
    assert isinstance(resp, StdlibGatewayResponseDTO)


def test_m4_positive_gateway_opt_in_optimizations_and_usage_record_surfaced(monkeypatch, tmp_path):
    """Positive: Opt-in cache prefix, dynamic budget, and trajectory masking wire cleanly and surface usage_record + cost."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant-m4-key")
    long_prefix = "Invariant block.\n" * 400 + "\n<!-- DYNAMIC_PROMPT_BOUNDARY -->\nDynamic turn detail."
    history = (
        {"role": "tool", "name": "pytest", "args": {"file": "a.py"}, "content": "\n".join(f"line {i}: ok" for i in range(40))},
        {"role": "user", "content": "check"},
        {"role": "assistant", "content": "checked"},
        {"role": "user", "content": "final"},
    )
    req = StdlibGatewayRequestDTO(
        model_id="claude-sonnet-5.5",
        system_prefix=long_prefix,
        user_prompt="Summarize failure",
        fsm_stage="AUTOPSY_RCA",
        network_opt_in=True,
        enable_cache_prefix=True,
        enable_dynamic_budget=True,
        enable_trajectory_masking=True,
        conversation_history=history,
        workload_id="wl_m4_01",
        decoding_config_hash="dec_m4",
        tool_schema_hash="sch_m4",
    )

    _, headers, body = build_provider_http_request(req)
    assert isinstance(body["system"], list)
    assert body["system"][0].get("cache_control") == {"type": "ephemeral"}
    assert body["thinking"]["budget_tokens"] >= 2048
    assert any("[Observation Masked:" in str(m.get("content", "")) for m in body["messages"])

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda http_req, timeout=30.0: _MockHttpResponse(
            {
                "model": "claude-sonnet-5.5",
                "content": [{"type": "text", "text": "Root cause isolated."}],
                "usage": {
                    "input_tokens": 3000,
                    "output_tokens": 200,
                    "cache_read_input_tokens": 2100,
                    "cache_creation_input_tokens": 0,
                },
            }
        ),
    )
    resp = execute_stdlib_gateway_call(req, available_providers=(ProviderFamily.ANTHROPIC,))
    assert resp.success is True
    assert resp.usage_record is not None
    assert resp.usage_record.provider_reported_input_tokens == 3000
    assert resp.usage_record.provider_cached_tokens == 2100
    assert resp.usage_record.workload_id == "wl_m4_01"
    assert resp.usage_record.cost_usd is not None and resp.usage_record.cost_usd > 0.0
    assert resp.latency_ms >= 0.0
    assert resp.cache_prefix_sha256 is not None and len(resp.cache_prefix_sha256) == 64
    assert "cache_prefix" in resp.applied_optimizations
    assert "dynamic_budget" in resp.applied_optimizations
    assert "trajectory_masking" in resp.applied_optimizations


def test_m4_negative_default_flags_enabled_and_opt_out_disables_with_fence_stop_guard():
    """Negative: Optimizations default to True (enabled automatically), explicit False disables them, and code-fenced stop marker does not prematurely truncate."""
    from tools.reasoning.dynamic_budget_engine import DynamicBudgetEngine

    default_req = StdlibGatewayRequestDTO(
        model_id="claude-sonnet-5.5",
        system_prefix="Legacy system string",
        user_prompt="Hello",
    )
    assert default_req.enable_cache_prefix is True
    assert default_req.enable_dynamic_budget is True
    assert default_req.enable_trajectory_masking is True
    # Short (< 1024 tokens) system prefix stays plain string without unnecessary cache_control overhead
    _, _, short_body = build_provider_http_request(default_req)
    assert short_body["system"] == "Legacy system string"

    # Explicit opt-out (False) keeps long prefix untouched as plain string
    long_prefix = "Invariant block.\n" * 400
    opt_out_req = StdlibGatewayRequestDTO(
        model_id="claude-sonnet-5.5",
        system_prefix=long_prefix,
        user_prompt="Hello",
        enable_cache_prefix=False,
        enable_dynamic_budget=False,
        enable_trajectory_masking=False,
    )
    _, _, opt_out_body = build_provider_http_request(opt_out_req)
    assert opt_out_body["system"] == long_prefix
    assert opt_out_body["max_tokens"] == 2048

    fenced_text = (
        "Here is an example snippet:\n"
        "```xml\n"
        "<tool_call>demo()</tool_call>\n"
        "```\n"
        "Actual explanation continues here.\n"
        "</tool_call>\n"
        "Trailing chatter to prune."
    )
    trimmed, hit, saved = DynamicBudgetEngine.truncate_stream(
        fenced_text, ["</tool_call>"], respect_code_fences=True
    )
    assert hit is True
    assert "Actual explanation continues here." in trimmed
    assert "Trailing chatter to prune." not in trimmed
    assert saved > 0


def test_m4_boundary_only_fenced_stop_marker_does_not_truncate():
    """Boundary: If stop marker appears solely inside a fenced code block, respect_code_fences=True does not truncate."""
    from tools.reasoning.dynamic_budget_engine import DynamicBudgetEngine

    only_fenced = "Example:\n```text\n</tool_call>\n```\nFinal answer stays intact."
    trimmed, hit, saved = DynamicBudgetEngine.truncate_stream(
        only_fenced, ["</tool_call>"], respect_code_fences=True
    )
    assert hit is False
    assert saved == 0
    assert trimmed == only_fenced


def test_m4_resilience_gateway_missing_usage_payload_still_succeeds_cleanly(monkeypatch):
    """Resilience: Provider response without usage metadata keeps usage_record=None without crashing."""
    monkeypatch.setenv("OPENAI_API_KEY", "oai-m4-key")
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda http_req, timeout=30.0: _MockHttpResponse(
            {"choices": [{"message": {"content": "ok-no-usage"}}]}
        ),
    )
    resp = execute_stdlib_gateway_call(
        StdlibGatewayRequestDTO(
            model_id="gpt-6.2-sol",
            system_prefix="Sys",
            user_prompt="Check",
            network_opt_in=True,
        ),
        available_providers=(ProviderFamily.OPENAI,),
    )
    assert resp.success is True
    assert resp.content == "ok-no-usage"
    assert resp.usage_record is None
    assert resp.latency_ms >= 0.0


def test_wave2_gemini_cached_content_and_fence_safe_stop_in_gateway(monkeypatch):
    """Verifies Gemini cachedContents REST builder, cachedContent wire payload, and fence-safe stop truncation in both non-stream & SSE stream."""
    from tools.orchestration.multi_model_gateway import (
        build_gemini_cache_create_request,
        stream_stdlib_gateway_call,
    )

    monkeypatch.setenv("GEMINI_API_KEY", "gem-cache-key")
    c_url, c_hdr, c_body = build_gemini_cache_create_request("gemini-4-neon", "Immutable rules", ttl_seconds=1800)
    assert c_url.endswith("/v1beta/cachedContents")
    assert c_hdr["x-goog-api-key"] == "gem-cache-key"
    assert c_body["model"] == "models/gemini-4-neon"
    assert c_body["ttl"] == "1800s"

    _, _, g_body = build_provider_http_request(
        StdlibGatewayRequestDTO(
            model_id="gemini-4-neon",
            system_prefix="Ignored when cachedContent set",
            user_prompt="Analyze trace",
            gemini_cached_content="cachedContents/synapse_123",
        )
    )
    assert g_body["cachedContent"] == "cachedContents/synapse_123"
    assert "systemInstruction" not in g_body

    # Non-stream stop sequence respects code fences and sets stop_sequence_hit=True outside fence
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda http_req, timeout=30.0: _MockHttpResponse(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": "Example:\n```xml\n</tool_call>\n```\nReal output.\n</tool_call>\nExtra chatter"
                                }
                            ]
                        }
                    }
                ],
                "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 40, "cachedContentTokenCount": 400},
            }
        ),
    )
    ns_resp = execute_stdlib_gateway_call(
        StdlibGatewayRequestDTO(
            model_id="gemini-4-neon",
            system_prefix="Rules",
            user_prompt="Run",
            network_opt_in=True,
            stop_sequences=("</tool_call>",),
        ),
        available_providers=(ProviderFamily.GEMINI,),
    )
    assert ns_resp.success is True
    assert ns_resp.stop_sequence_hit is True
    assert "Real output." in ns_resp.content
    assert "Extra chatter" not in ns_resp.content
    assert ns_resp.usage_record is not None
    assert ns_resp.usage_record.provider_cached_tokens == 400

    # SSE stream stop sequence also ignores fenced stop markers
    monkeypatch.setenv("OPENAI_API_KEY", "oai-stream-fence")
    sse_lines = [
        b'data: {"choices":[{"delta":{"content":"Code:\\n```xml\\n</tool_call>\\n```\\n"}}]}\n',
        b'data: {"choices":[{"delta":{"content":"After fence </tool_call> trailing noise"}}]}\n',
        b"data: [DONE]\n",
    ]
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=30.0: _MockSseHttpResponse(sse_lines))
    chunks = stream_stdlib_gateway_call(
        model_id="gpt-6.2-sol",
        system_prefix="Sys",
        user_prompt="Emit",
        stop_sequences=("</tool_call>",),
        network_opt_in=True,
    )
    combined = "".join(c.delta_text for c in chunks)
    assert "After fence" in combined
    assert "trailing noise" not in combined
    assert any(c.pruned_by_stop_seq for c in chunks)


def test_execute_escalated_gateway_call_4_scenarios(monkeypatch):
    """Wave 2 M5: opt-in Tier 13 gateway escalation (fast-pass, escalate, guards, transport fail, boundaries)."""
    from tools.core.token_estimator import count_tokens
    from tools.core.provider_usage_adapter import ProviderUsageRecord
    from tools.orchestration import multi_model_gateway as gw
    from tools.reasoning.logprob_branching_engine import EscalationDecisionDTO

    def _mk_usage(model_id: str, in_tok: int, out_tok: int) -> ProviderUsageRecord:
        return ProviderUsageRecord(
            provider="gemini",
            model=model_id,
            measurement_kind="provider_observed",
            provider_reported_input_tokens=in_tok,
            provider_reported_output_tokens=out_tok,
            provider_cached_tokens=0,
            total_provider_tokens=in_tok + out_tok,
            timestamp="2026-12-20T00:00:00+00:00",
            version="test",
            commit="test",
            raw_usage={},
            cost_usd=0.0,
            latency_ms=10.0,
        )

    def _mk_resp(
        model_id: str,
        *,
        success: bool = True,
        content: str = "ok",
        error_code=None,
        usage=None,
        applied=(),
        http_status: int = 200,
    ) -> gw.StdlibGatewayResponseDTO:
        return gw.StdlibGatewayResponseDTO(
            success=success,
            provider="gemini",
            model_id=model_id,
            content=content,
            http_status=http_status,
            failover_attempts=0,
            error_code=error_code,
            usage_record=usage,
            applied_optimizations=applied,
        )

    base_req = gw.StdlibGatewayRequestDTO(
        model_id="gemini-3.8-flash",
        system_prefix="Rules",
        user_prompt="Fix locator",
        network_opt_in=True,
    )

    # 1. Positive: fast tier passes verifier -> 1 call, no escalation, optimization tag added
    calls_pass = []

    def _fake_pass(req, available_providers=None):
        calls_pass.append(req.model_id)
        return _mk_resp(
            req.model_id,
            content="PASS_PATCH",
            usage=_mk_usage(req.model_id, 1000, 300),
            applied=("cache_prefix", "dynamic_budget"),
        )

    monkeypatch.setattr(gw, "execute_stdlib_gateway_call", _fake_pass)
    resp_p, dec_p = gw.execute_escalated_gateway_call(
        base_req,
        verifier=lambda text: text == "PASS_PATCH",
        escalation_model_id="gemini-4-neon",
    )
    assert calls_pass == ["gemini-3.8-flash"]
    assert resp_p.success is True
    assert "test_driven_escalation" in resp_p.applied_optimizations
    assert "cache_prefix" in resp_p.applied_optimizations
    assert isinstance(dec_p, EscalationDecisionDTO)
    assert dec_p.escalated is False
    assert dec_p.attempts == 1
    assert dec_p.verifier_passed is True
    assert dec_p.resolved_model_id == "gemini-3.8-flash"

    # 2. Positive: fast tier fails verifier -> escalates once to escalation_model_id
    calls_esc = []

    def _fake_esc(req, available_providers=None):
        calls_esc.append(req.model_id)
        if req.model_id == "gemini-3.8-flash":
            return _mk_resp(
                req.model_id,
                content="BAD_PATCH",
                usage=_mk_usage(req.model_id, 1000, 300),
                applied=("cache_prefix",),
            )
        return _mk_resp(
            req.model_id,
            content="GOOD_PATCH",
            usage=_mk_usage(req.model_id, 1000, 400),
            applied=("cache_prefix", "test_driven_escalation"),
        )

    monkeypatch.setattr(gw, "execute_stdlib_gateway_call", _fake_esc)
    resp_e, dec_e = gw.execute_escalated_gateway_call(
        base_req,
        verifier=lambda text: text == "GOOD_PATCH",
        escalation_model_id="gemini-4-neon",
    )
    assert calls_esc == ["gemini-3.8-flash", "gemini-4-neon"]
    assert resp_e.success is True
    assert resp_e.model_id == "gemini-4-neon"
    assert resp_e.applied_optimizations.count("test_driven_escalation") == 1
    assert dec_e.escalated is True
    assert dec_e.attempts == 2
    assert dec_e.verifier_passed is True
    assert dec_e.resolved_model_id == "gemini-4-neon"

    # 3. Negative: non-retryable guard rejections stop immediately after 1 call
    for guard_code in (
        "EMPTY_USER_PROMPT",
        "OFFLINE_MODE_ACTIVE",
        "GATEWAY_OPT_IN_REQUIRED",
        "MISSING_PROVIDER_CREDENTIALS",
    ):
        guard_calls = []

        def _fake_guard(req, available_providers=None, _code=guard_code):
            guard_calls.append(req.model_id)
            return _mk_resp(req.model_id, success=False, content="", error_code=_code, http_status=0)

        monkeypatch.setattr(gw, "execute_stdlib_gateway_call", _fake_guard)
        resp_g, dec_g = gw.execute_escalated_gateway_call(
            base_req,
            verifier=lambda text: bool(text),
            escalation_model_id="gemini-4-neon",
        )
        assert guard_calls == ["gemini-3.8-flash"]
        assert resp_g.success is False
        assert resp_g.error_code == guard_code
        assert "test_driven_escalation" not in resp_g.applied_optimizations
        assert dec_g.escalated is False
        assert dec_g.attempts == 1
        assert dec_g.verifier_passed is False
        assert dec_g.total_tokens == 0
        assert dec_g.reason == guard_code

    # 4. Negative: transient transport failure escalates cleanly to flagship
    calls_net = []

    def _fake_net(req, available_providers=None):
        calls_net.append(req.model_id)
        if len(calls_net) == 1:
            return _mk_resp(
                req.model_id,
                success=False,
                content="",
                error_code="NETWORK_TRANSPORT_ERROR",
                http_status=503,
            )
        return _mk_resp(req.model_id, content="RECOVERED", usage=None)

    monkeypatch.setattr(gw, "execute_stdlib_gateway_call", _fake_net)
    resp_n, dec_n = gw.execute_escalated_gateway_call(
        base_req,
        verifier=lambda text: text == "RECOVERED",
        escalation_model_id="gemini-4-neon",
    )
    assert calls_net == ["gemini-3.8-flash", "gemini-4-neon"]
    assert resp_n.success is True
    assert "test_driven_escalation" in resp_n.applied_optimizations
    assert dec_n.escalated is True
    assert dec_n.attempts == 2
    assert dec_n.verifier_passed is True
    # Fallback token estimate used when usage_record is None
    assert dec_n.total_tokens >= count_tokens("RECOVERED")

    # 5. Boundary: explicit escalation_model_id == request.model_id -> single-tier chain, 1 call
    calls_same = []

    def _fake_same(req, available_providers=None):
        calls_same.append(req.model_id)
        return _mk_resp(req.model_id, content="NO_MATCH", usage=None)

    monkeypatch.setattr(gw, "execute_stdlib_gateway_call", _fake_same)
    resp_s, dec_s = gw.execute_escalated_gateway_call(
        base_req,
        verifier=lambda text: text == "YES",
        escalation_model_id="gemini-3.8-flash",
    )
    assert calls_same == ["gemini-3.8-flash"]
    assert dec_s.escalated is False
    assert dec_s.attempts == 1
    assert dec_s.verifier_passed is False

    # 6. Boundary: default escalation resolution (escalation_model_id=None) uses registry flagship
    calls_auto = []

    def _fake_auto(req, available_providers=None):
        calls_auto.append(req.model_id)
        return _mk_resp(req.model_id, content="OK" if len(calls_auto) == 2 else "BAD", usage=None)

    monkeypatch.setattr(gw, "execute_stdlib_gateway_call", _fake_auto)
    resp_a, dec_a = gw.execute_escalated_gateway_call(
        base_req,
        verifier=lambda text: text == "OK",
        escalation_model_id=None,
    )
    assert len(calls_auto) == 2
    assert calls_auto[0] == "gemini-3.8-flash"
    assert calls_auto[1] != "gemini-3.8-flash"
    assert resp_a.success is True
    assert dec_a.escalated is True
    assert dec_a.verifier_passed is True
